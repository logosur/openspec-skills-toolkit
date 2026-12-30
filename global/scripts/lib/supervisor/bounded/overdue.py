"""What the supervisor is told about work past its limit, again until the program sees the case closed, and the end of
its turn held for what it was told (R9 to R9c, R13)."""
from .. import settings, util
from . import goals

CHANGE = ('Haz que cambie ahora: llevarla a la nube, pararla y rehacerla de otra forma, o dar otro trabajo a esa sesión. '
          'Una respuesta no la cierra; si tienes una salida, regístrala con `supervisor-lock review --session {session} '
          '--task <id> … --exit …`.')


def every():
    return settings.TASK_REVIEW_MIN * 60


def due(found, past, case, now):
    """True when the next notice about this work is due: past its limit with the review owed for the grace, then every
    `task_review_min`. A case whose task is gone is told from the next step."""
    clock = found['clock']
    open_ = case or past or clock.get('bad')
    if clock.get('told'):
        return bool(open_) and now - clock['told'] >= every()
    grace = settings.TASK_REVIEW_GRACE_MIN * 60
    if case:
        if goals.too_many(found):
            return now - case['at'] >= grace
        return now - (clock.get('due') or case['at']) >= every()
    return past and clock.get('due') is not None and now - clock['due'] >= grace


def line(session, row, items, now):
    """One line for one session, with every task of it that is due in this poll. Each item is {found, name, age, tries,
    facts}; its clock keeps the text for the end of the turn."""
    told = []
    for item in items:
        clock = item['found']['clock']
        clock.update(told=now, n=clock.get('n', 0) + 1)
        clock.pop('held', None)
        tries = f', {item["tries"]} intentos' if item['tries'] > 1 else ''
        text = f'{item["name"]}: {int(item["age"] // 60)} min de trabajo{tries}, aviso {clock["n"]}; {item["facts"]}.'
        clock.update(session=session, line=f'TASKOVERDUE {row} {text}')
        told.append(text)
    return (f'TASKOVERDUE {row} {len(items)} tarea(s) por encima de su límite: {" ".join(told)} '
            f'{CHANGE.format(session=session)}')


def told(table):
    """The sessions with work that was told and is still open."""
    return {e['clock']['session'] for e in table.values() if e['clock'].get('told')}


def hold(table):
    """The lines that hold the end of the supervisor's turn, `waits_stop_blocks_max` times for each notice."""
    lines = []
    for found in table.values():
        clock = found['clock']
        if clock.get('told') and clock.get('held', 0) < settings.WAITS_STOP_BLOCKS_MAX:
            clock['held'] = clock.get('held', 0) + 1
            lines.append(clock['line'])
    return ' '.join(lines)


def failed(seen, row, error, now):
    """The line for a session whose work could not be looked at two polls in a row (R13), or ''. `seen` is the table
    of that session."""
    seen['polls'] = seen.get('polls', 0) + 1
    if seen['polls'] < 2 or now - seen.get('told', 0) < every():
        return ''
    seen['told'] = now
    return (f'TASKOVERDUE {row} no se puede mirar su trabajo en segundo plano: {util.clip(error, 200)}. Míralo tú: '
            'nada vigila ahora sus límites.')
