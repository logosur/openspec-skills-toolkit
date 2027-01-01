"""ASKDUE: the questions of the project's queue that must reach the developer before the final batch.

`ask-queue` decides what is blocking-due and whether the project's partial batch may be sent now
(`partial_batch_state`); this module only tells the lock owner, from the watcher (`wait --owner`, also on guard) and
from `beat`. The supervisor then sends the due items to its questions session, the way it sends a radical question.
Reading the queue is advisory: any failure gives no line and never changes what the caller prints or returns.
"""
import traceback

from . import census, cloud, lock, providers, subprojects, util

ASKDUE_POLL_S = 300                 # the watcher reads the queue at most this often
ASKDUE_REANNOUNCE_S = 6 * 3600      # an unchanged set of due ids is announced again after this long


def askdue_state(project):
    """ask-queue's partial batch state for the project's checkout, or None when the queue cannot be read."""
    try:
        queue = providers.ask_queue_module()
    except (OSError, ImportError):
        return None  # no queue installed (a bare HOME, a partial install): nothing to say
    try:
        scope = subprojects.queue_scope(project)
        root = queue.project_root(project['checkout'])
        # a scoped supervisor reads only its own scope's items: another scope's due entry is never its ASKDUE
        return queue.partial_batch_state(root) if scope is None else queue.partial_batch_state(root, subproject=scope)
    except Exception:
        try:
            util.hook_log('askdue-errors.log', traceback.format_exc().rstrip())
        except OSError:
            pass
        return None


def askdue_line(project, state=None):
    """`ASKDUE <n> <ids> (…)` when the project's partial batch may be sent now, else None."""
    state = askdue_state(project) if state is None else state
    if not isinstance(state, dict) or not state.get('allowed') or not state.get('due'):
        return None
    ids = [str(i.get('id')) for i in state['due']]
    orders = sum(1 for i in state['due'] if i.get('due_reason') == 'order')
    why = (f'{orders} por bloquear una orden del desarrollador' if orders
           else 'todas por llevar tiempo bloqueando trabajo')
    scope = subprojects.queue_scope(project)
    flag = '' if scope is None else f' --subproject {scope}'
    return (f'ASKDUE {len(ids)} {",".join(ids)} (tanda parcial: {len(ids)} pregunta(s) de la cola sin presentar, {why}. '
            f'Míralas con `~/.claude/scripts/ask-queue list --due --project "{project["checkout"]}"{flag}`, márcalas con '
            f'`ask-queue asked <ids> --to <sesión de preguntas>{flag}` y mándalas juntas a tu sesión de preguntas, como un '
            f'radical; lo afectado se aparca y lo demás sigue. Mientras no se le presenten, nada dice que espera su '
            f'respuesta (f5-decisiones.md, «Antes del final»))')


def long_questions(owner):
    """[(batch id, line)] of the questions about stopped sessions that wait for a fresh questions session: the registered one is
    stopped with a long thread, so no notice reopens it and only its supervisor can open the one that takes over."""
    box = (owner or {}).get('mailbox')
    if not box:
        return []
    try:
        import resume_batch
        import resume_cost
        if not resume_cost.load()['enabled']:
            return []
        waiting = sorted(resume_batch.blocked_for(census.session_aliases(box)))
    except Exception:
        util.hook_log('askdue-errors.log', traceback.format_exc().rstrip())
        return []
    return [(bid, f'ASKDUE {bid} (hay sesiones paradas que esperan su visto bueno y la pregunta no le ha llegado: tu sesión de '
                  f'preguntas tiene un hilo largo y ningún aviso la reabre. Ejecuta ahora `~/.claude/scripts/supervisor-lock '
                  f'handoff --questions --session {owner.get("session_id")}` y abre la que indica: toma el relevo y se lo '
                  'pregunta)') for bid in waiting]


def askdue_events(project, now=None):
    """The ASKDUE lines through announce_once: once per set of due ids, again after ASKDUE_REANNOUNCE_S."""
    long = long_questions(lock.Store().read(project['key']))
    return (cloud.announce_once(project['key'], 'longquestion', long, ASKDUE_REANNOUNCE_S, now) if long else []) \
        + _due_events(project, now)


def _due_events(project, now):
    state = askdue_state(project)
    line = askdue_line(project, state) if state else None
    if not line:
        return []
    pair = ','.join(sorted(str(i.get('id')) for i in state['due']))
    return cloud.announce_once(project['key'], 'askdue', [(pair, line)], ASKDUE_REANNOUNCE_S, now)
