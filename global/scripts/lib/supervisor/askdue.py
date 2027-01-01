"""ASKDUE: the questions of the project's queue that must reach the developer before the final batch.

`ask-queue` decides what is blocking-due and whether the project's partial batch may be sent now
(`partial_batch_state`); this module only tells the lock owner, from the watcher (`wait --owner`, also on guard) and
from `beat`. The supervisor then sends the due items to its questions session, the way it sends a radical question.
Reading the queue is advisory: any failure gives no line and never changes what the caller prints or returns.
"""
import os
import traceback

from . import census, cloud, kinds, lock, providers, session_roles, subprojects, util

ASKDUE_POLL_S = 300                 # the watcher reads the queue at most this often
ASKDUE_REANNOUNCE_S = 6 * 3600      # an unchanged set of due ids is announced again after this long
RECOVERED_FOR_S = 24 * 3600         # a recovered answer is news this long (`announce_once` forgets what it told after 48 h)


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


def still_to_ask(item):
    """True for what a questions session exists for: shown to him and not answered, or open with an admitted reason (H19)."""
    return item.get('status') == 'asked' or item.get('status') == 'open' and bool(item.get('admitted') or item.get('resume'))


def nothing_to_ask(owner):
    """True when the queue of this lock was read and holds nothing for a questions session: no reminder asks for one then."""
    try:
        queue = providers.ask_queue_module()
        root = queue.project_root(owner['checkout'])
        scope = subprojects.queue_scope(owner) if 'subproject' in owner else None
        return not any(still_to_ask(item) and queue.in_scope(item, scope) for item in queue.read_items(queue.queue_path(root)))
    except (Exception, SystemExit):     # no queue here, or one that cannot be read: the reminder stays
        return False


def _is_box_title(title):
    return any(util.fold_text(one) in util.fold_text(title) for one in session_roles.ASK_GATE_MAILBOX_TITLES)


def archived_box(owner):
    """The archived questions session that the root brings back instead of opening another, '' when the registered one can be
    told or when there is none (H19)."""
    box, key = owner.get('mailbox'), lock.base_key_of(owner)
    if box and not kinds.gone(box, key):
        return ''
    root, found, open_ones = os.path.realpath(owner.get('checkout') or ''), [], set()
    for rec in census.read_json_files(census.app_glob()):
        sid, title, cwd = rec.get('sessionId'), rec.get('title'), rec.get('cwd')
        if not (isinstance(sid, str) and isinstance(title, str) and isinstance(cwd, str)):
            continue
        ours = sid == box or _is_box_title(title) and session_roles.title_in_lock_scope(title, owner) \
            and (os.path.realpath(cwd) + os.sep).startswith(root + os.sep)
        if ours and not rec.get('isArchived'):
            open_ones.add(sid)         # the app copies records: one that is open anywhere is open
        elif ours:
            found.append((sid == box, util.num(rec.get('lastActivityAt')) or 0, sid))
    found = [one for one in found if one[2] not in open_ones]
    return max(found)[2] if found and not open_ones - {box} else ''


def bring_back(owner):
    """What the root does before it delivers a question or a batch, '' when its questions session can be told."""
    sid = archived_box(owner or {})
    return (f' Antes devuelve tu sesión de preguntas, no abras otra: `unarchive_session` de {sid} y `~/.claude/scripts/'
            f'supervisor-lock beat --session {owner.get("session_id")} --mailbox {sid}`. Si no vuelve, la pregunta espera en '
            f'la cola y el trabajo sigue.') if sid else ''


def askdue_line(project, state=None, owner=None):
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
            f'respuesta (f5-decisiones.md, «Antes del final»).{bring_back(owner)})')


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


def waiting_batches(owner):
    """[(batch id, line)] of the expensive resumes that wait for a questions session that is archived: the batch stays pending,
    and is delivered once the root brings the session back (H19)."""
    told = bring_back(owner)
    if not told:
        return []
    try:
        import resume_batch
        import resume_cost
        if not resume_cost.load()['enabled']:
            return []
        key = lock.base_key_of(owner)
        mine = sorted(bid for bid, batch in resume_batch.open_batches().items() if batch.get('cwd')
                      and lock.repository_of(batch['cwd']) == key)
    except (Exception, SystemExit):
        util.hook_log('askdue-errors.log', traceback.format_exc().rstrip())
        return []
    return [(bid, f'ASKDUE {bid} (una tanda de reanudaciones espera su visto bueno y no hay sesión donde preguntárselo.{told} '
                  'La tanda se entrega sola después)') for bid in mine]


def askdue_events(project, now=None):
    """The ASKDUE lines through announce_once: once per set of due ids, again after ASKDUE_REANNOUNCE_S."""
    owner = lock.Store().read(project['key'])
    long = long_questions(owner) + (waiting_batches(owner) if owner else [])
    return (cloud.announce_once(project['key'], 'longquestion', long, ASKDUE_REANNOUNCE_S, now) if long else []) \
        + _due_events(project, now, owner)


def queue_damage(project):
    """What is wrong with the file of the queue of a project, '' when it is whole, or there is none."""
    try:
        queue = providers.ask_queue_module()
        path = queue.queue_path(queue.project_root(project['checkout']))
        what = queue.damage(path)
    except (Exception, SystemExit):
        return ''
    return what and f'{path}: {what}'


def _due_events(project, now, owner):
    wrong = queue_damage(project)
    damaged = cloud.announce_once(project['key'], 'askdamaged', [(wrong, (
        f'ASKDUE damaged (la cola de preguntas no está entera: {wrong}. Puede haber preguntas para el desarrollador que no salen '
        'en ninguna lista. No la reescribas: haz una copia, recupera la línea y repite `ask-queue list --due`)'))],
        ASKDUE_REANNOUNCE_S, now) if wrong else []
    return damaged + _former_lines(project, now) + _due_lines(project, now, owner)


def _former_lines(project, now):
    """What his conversations that are gone say: each answer that was recovered from one, told once, and the questions about which
    nobody can tell."""
    try:
        queue = providers.ask_queue_module()
        scope = subprojects.queue_scope(project)
        items = [i for i in queue.read_items(queue.queue_path(queue.project_root(project['checkout']))) if queue.in_scope(i, scope)]
        unread = {i['id']: queue.unread(i) for i in items if i.get('admitted') and queue.unread(i)}
    except (Exception, SystemExit):     # no queue, or one that cannot be read: `queue_damage` says it
        return []
    told = cloud.announce_once(project['key'], 'askrecovered', [(i['id'], (
        f'ASKDUE recovered {i["id"]} (él ya la contestó el {i["answered_ts"][:16].replace("T", " ")} en {i["recovered_from"]} y nadie '
        f'lo había apuntado: «{util.clip(i["answer"])}». Ya consta; aplícala y no se la preguntes otra vez)'))
        for i in items if i.get('status') == 'answered' and i.get('recovered_ts')
        and util.age_seconds(i['recovered_ts']) < RECOVERED_FOR_S], float('inf'), now)
    return told + (cloud.announce_once(project['key'], 'askunread', [(','.join(sorted(unread)), (
        f'ASKDUE unread {len(unread)} {",".join(unread)} (preguntadas en una sesión que ya no está, y no se sabe si las contestó: '
        f'{"; ".join(dict.fromkeys(unread.values()))}. No salen como pendientes. Mira tú esa conversación: si contestó, '
        '`ask-queue answer <id> --text "<sus palabras>"`; si no, márcala con `ask-queue asked <id> --to <sesión de preguntas>` y '
        'preséntasela)'))], ASKDUE_REANNOUNCE_S, now) if unread else [])


def _due_lines(project, now, owner):
    state = askdue_state(project)
    line = askdue_line(project, state, owner) if state else None
    if not line:
        return []
    pair = ','.join(sorted(str(i.get('id')) for i in state['due']))
    return cloud.announce_once(project['key'], 'askdue', [(pair, line)], ASKDUE_REANNOUNCE_S, now)
