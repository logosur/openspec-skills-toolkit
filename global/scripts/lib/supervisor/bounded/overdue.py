"""When the supervisor is told about work past its limit, and with which words, and what holds the end of its turn
(R8b, R9 to R9c, R13)."""
import re

from .. import settings, util
from . import goals
from .limits import cap, longest

CHANGE = ('Haz que cambie ahora: llevarla a la nube, pararla y rehacerla de otra forma, o dar otro trabajo a esa sesión. '
          'Una respuesta no la cierra; si tienes una salida, regístrala con `supervisor-lock review --session {session} '
          '--task <id> … --exit …`.')
DECIDE = ('Decide sobre cada una, con `~/.claude/scripts/supervisor-lock review --session {session} --task <id> --decide '
          'justified --until HH:MM --reason "…"`, `--decide relieved` (otra la sustituye) o `--decide stopped` (la has parado). '
          'Hasta entonces sigue abierta.')

SPENT = 'ha gastado todo el tiempo que se le puede dar'
MENTIONS = 'su orden o su nombre menciona '
HOW = ('Antes guarda lo que ha hecho (sus commits, la lista de lo que falta y el error exacto); después parte lo que queda o dáselo a otro nuevo, con eso y '
       'nada más. El mismo encargo relanzado sigue con este reloj. Regístralo con `~/.claude/scripts/supervisor-lock review --session '
       '{session} --task <id> --decide relieved|stopped`.')
CUT = f'La que ha gastado todo el tiempo que se le puede dar se corta ahora: nadie le da más, lo firme quien lo firme. ' \
      f'Antes de parar nada, mira que no esté a mitad de un despliegue o un merge que su orden no nombra: si lo está, déjalo acabar. {HOW}'
LOOK = ('La que pasó de su total y menciona un despliegue, un merge o un rebase: mira ahora si hay uno en curso. Si lo hay, déjalo acabar y '
        f'decide después; si no lo hay, se corta ahora. {HOW}')
UNDER_WAY = 'La que está en medio de un merge, un rebase o un despliegue no se corta, sea la hora que sea: espera a que acabe y entonces decide.'
GONE = ('La que ya no vive no admite `--decide`: ciérrala con `~/.claude/scripts/supervisor-lock review --session {session} '
        '--task <id> --exit not-needed --reason "<por qué nadie la necesita>"` o `--exit replaced --by <id>`.')
ENDS = re.compile('|'.join(re.escape(text.split('{')[0][:30]) for text in (CHANGE, DECIDE, CUT, LOOK, UNDER_WAY, GONE)))


def ends(items, session):
    """What is to be done about those items, each thing once."""
    free = [i for i in items if not i.get('over') and not i.get('under_way')]
    spent = [i for i in items if i.get('over') and not i.get('under_way')]
    return ' '.join(text for text, wanted in (
        (CHANGE, any(not i.get('account') and not i.get('gone') for i in free)), (DECIDE, any(i.get('live') for i in free)),
        (GONE, any(i.get('gone') for i in items)),
        (CUT, any(not i.get('mentions') for i in spent)), (LOOK, any(i.get('mentions') for i in spent)),
        (UNDER_WAY, any(i.get('under_way') for i in items))) if wanted
    ).replace('{session}', session)


def every():
    return settings.TASK_REVIEW_MIN * 60


def due(clock, view, now):
    """True when the one rule tells the supervisor now: the review has been owed for the grace, and the work is past its
    limit or nothing was recorded since it became due; then again every `task_review_min`. In a queue, once at its limit,
    and again only while the queue stands still or from the most of age."""
    owed, told = clock.get('due'), clock.get('ruled')       # an hour that passed is told apart, and moves nothing here
    if owed is None:
        return False
    if now - clock.get('lapsed', 0) < cap(settings.TASK_REVIEW_GRACE_MIN):      # it was set aside until now (R8)
        return False
    if view['queued'] and view['counted'] >= longest('other') and not view['aside']:
        return told is None or now - told >= every()
    if told is not None:
        if view['queued'] and (view['moving'] or now < view['still'] + cap(settings.TASK_HARD_LIMIT_MIN)):
            return False
        return now - told >= every()
    return now - owed >= cap(settings.TASK_REVIEW_GRACE_MIN) and (view['past'] or clock.get('answered', 0) < owed)


def case_due(found, clock, now):
    """The same for a case whose task is gone: after the grace, or a step after a cut of the environment."""
    case, told = found['case'], clock.get('told')
    if told is not None:
        return now - told >= every()
    grace = every() if case['env'] else cap(settings.TASK_REVIEW_GRACE_MIN)
    return now - min(clock.get('due') or case['at'], case['at']) >= grace


def line(session, row, items, now):
    """One line for one session, with every task of it that is due in this poll. Each item is {clock, name, age, tries,
    facts, account}; its clock keeps the text for the end of the turn."""
    told = []
    for item in items:
        clock = item['clock']
        clock.update(told=now, n=clock.get('n', 0) + 1, **({} if item.get('account') and not item.get('over') else {'ruled': now}))
        clock.pop('held', None)
        clock['cut'] = ('look' if item.get('mentions') else 'now') if item.get('over') and not item.get('under_way') else ''
        tries = f', {item["tries"]} intentos' if item['tries'] > 1 else ''
        text = f'{item["name"]}: {int(item["age"] // 60)} min de trabajo{tries}, aviso {clock["n"]}; {item["facts"]}.'
        clock.update(session=session, line=f'TASKOVERDUE {row} {text}')
        told.append(text)
    return (f'TASKOVERDUE {row} {len(items)} tarea(s) por encima de su límite: {" ".join(told)} '
            f'{ends(items, session)}')


def told(table):
    """The sessions with work that was told and is still open."""
    return {e['clock']['session'] for e in table.values() if open_line(e)}


def open_line(found):
    clock = found.get('clock') or {}
    return bool(clock.get('told') and clock.get('line') and clock.get('session'))


def hold(table):
    """The lines that hold the end of the supervisor's turn, `waits_stop_blocks_max` times for each notice."""
    lines, cut, gone = [], {}, []
    for found in table.values():
        clock = found['clock']
        if open_line(found) and clock.get('held', 0) < settings.WAITS_STOP_BLOCKS_MAX:
            clock['held'] = clock.get('held', 0) + 1
            lines.append(clock['line'])
            if found.get('case'):                   # it no longer lives: what was said to do about it does not work
                gone.append(clock['session'])
            elif clock.get('cut'):
                cut.setdefault(clock['cut'], clock['session'])
    return ' '.join(lines + [text.replace('{session}', cut[how]) for how, text in (('now', CUT), ('look', LOOK)) if how in cut]
                    + [GONE.replace('{session}', session) for session in gone[:1]])


def failed(seen, row, error, now):
    """The line for a session whose work could not be looked at two polls in a row (R13), or ''. `seen` is the table
    of that session."""
    seen['polls'] = seen.get('polls', 0) + 1
    if seen['polls'] < 2 or now - seen.get('told', 0) < every():
        return ''
    seen['told'] = now
    return (f'TASKOVERDUE {row} no se puede mirar su trabajo en segundo plano: {util.clip(error, 200)}. Míralo tú: '
            'nada vigila ahora sus límites.')
