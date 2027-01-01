"""The processes that a command left on its own and that outlive `service_max_min` (R0d, R16a): none stays for hours without
an hour and a reason from somebody. It is asked once for each process and each hour given, and what was said is kept by
process in the file of its session (`left`)."""
from .. import settings, util
from . import account, exits
from .limits import cap

AHEAD_S = 24 * 3600                 # the latest hour that can be given
ASK = ('Un proceso suelto con más de {most} h solo sigue con una hora y un motivo: regístralo con `--verdict correcto … --until HH:MM '
       '--reason "<por qué sigue>"` (24 h como mucho), o páralo. No se te vuelve a preguntar hasta esa hora.')


def old(start, now):
    return now - start >= cap(settings.SERVICE_MAX_MIN)


def owed(mine, start, now):
    """Since when somebody has to say until what hour it goes on, or None."""
    if not old(start, now):
        return None
    until = mine.get('until')
    if until is None:
        return start + cap(settings.SERVICE_MAX_MIN)
    return until if until <= now else None


def asks(mine, start, now):
    """True when its session is to be asked: once for each hour."""
    since = owed(mine, start, now)
    return since is not None and (mine.get('asked') or 0) < since


def due(mine, start, alive, now):
    """True when the supervisor is to be told: once for each hour, after the grace, or at once without a session to answer."""
    since = owed(mine, start, now)
    return since is not None and (mine.get('told') or 0) < since and \
        (not alive or now - since >= cap(settings.TASK_REVIEW_GRACE_MIN))


def item(task, mine, name, alive, now, tree, facts=''):
    """What the supervisor is told of one of them."""
    until = mine.get('until')
    if until is None:
        said = 'nadie ha dicho hasta qué hora sigue ni por qué'
    elif mine['how'] == 'justified':
        said = f'tenía de hora hasta las {account.clock_time(until)} («{mine["reason"]}») y sigue'
    else:
        said = f'{account.CALLED[mine["how"]]} a las {account.clock_time(mine["at"])} y sigue'
    words = [f'proceso suelto en marcha desde las {account.clock_time(task["start"])}', facts,
             '' if alive else 'la sesión que lo lanzó ya no está', said]
    return {'clock': mine, 'name': name, 'age': now - task['start'], 'live': True, 'left': True, 'tries': 1, 'account': True,
            'pool': '', 'tree': tree, 'start': task['start'], 'facts': '; '.join(filter(None, words))}


def give(mine, how, until_text, reason, now, above=False):
    """An hour and a reason, from its session or its supervisor (`above`). '' or why not."""
    if how != 'justified':                      # it was to be over: asked again if it goes on
        mine.update(how=how, at=now, until=now + cap(settings.TASK_REVIEW_MIN), reason=util.clip(reason or '', 160), kept=0)
        account.ruled(mine, how, None, now)
        return ''
    until = account.hour(until_text or '', now, AHEAD_S)
    if until is None:
        return 'un proceso suelto de más de ' + util.span(cap(settings.SERVICE_MAX_MIN)) + ' necesita su hora: --until HH:MM'
    if not (reason or '').strip() if above else exits.vague(reason or ''):
        return '--reason no dice nada concreto: di por qué sigue en marcha'
    mine.update(how=how, at=now, until=until, reason=util.clip(reason, 160), kept=0)
    account.ruled(mine, how, until, now)
    return ''
