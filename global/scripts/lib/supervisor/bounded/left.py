"""The processes that a command left on its own and that outlive `service_max_min` (R0d, R16a): none stays for hours without
an hour and a reason from somebody. It is asked once for each process and each hour given, and what was said is kept by
process in the file of its session (`left`)."""
import time

from .. import settings, util
from . import account, exits, first, limits, overdue, total
from .limits import cap

ASK = ('Un proceso suelto con más de {most} h solo sigue con una hora y un motivo: regístralo con `--verdict correcto … --until HH:MM '
       '--reason "<por qué sigue>"` (24 h como mucho), o páralo. No se te vuelve a preguntar hasta esa hora.')


def old(start, now):
    return now - start >= cap(settings.SERVICE_MAX_MIN)


def began(mine, start):
    """When its time began to count: before it, when it is the same work that had spent all of it in another process."""
    return start - ((mine or {}).get('ran') or 0)


def last(start):
    """The latest hour that agents can give, one after the other (R16f)."""
    return first.since(start, time.time()) + limits.total('service')


def over(mine, start, now):
    """True when its time is spent and no order of the owner lets it go on."""
    return now >= last(start) and not (mine.get('how') == 'justified' and (mine.get('until') or 0) > now)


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
    """True when the supervisor is to be told: once for each hour, after the grace, or at once without a session to answer. And
    every `task_review_min` from the moment in which nobody can give it more."""
    if over(mine, start, now):
        return now - (mine.get('told') or 0) >= cap(settings.TASK_REVIEW_MIN) or (mine.get('told') or 0) < last(start)
    since = owed(mine, start, now)
    return since is not None and (mine.get('told') or 0) < since and \
        (not alive or now - since >= cap(settings.TASK_REVIEW_GRACE_MIN))


def item(task, mine, name, alive, now, tree, facts='', under_way='', mentions=''):
    """What the supervisor is told of one of them."""
    until = mine.get('until')
    if until is None:
        said = 'nadie ha dicho hasta qué hora sigue ni por qué'
    elif mine['how'] == 'justified':
        said = f'tenía de hora hasta las {account.clock_time(until)} («{mine["reason"]}») y sigue'
    else:
        said = f'{account.CALLED[mine["how"]]} a las {account.clock_time(mine["at"])} y sigue'
    words = [f'proceso suelto en marcha desde las {account.clock_time(task["start"])}', facts,
             f'otro proceso del mismo trabajo ya gastó {util.span(mine["ran"])}' if mine.get('ran') else '',
             '' if alive else 'la sesión que lo lanzó ya no está', said]
    start = began(mine, task['start'])
    spent = over(mine, start, now)
    words += [overdue.SPENT] if spent else []
    words += [f'está en medio de {under_way}'] if under_way else []
    words += [overdue.MENTIONS + mentions] if mentions and spent else []
    return {'clock': mine, 'name': name, 'age': now - start, 'over': spent, 'under_way': under_way, 'mentions': mentions,
            'live': True, 'left': True, 'tries': 1, 'account': True,
            'pool': '', 'tree': tree, 'start': task['start'], 'facts': '; '.join(filter(None, words))}


def give(args, how, mine, start, session, cwd, now, above=False):
    """An hour and a reason, from its session or its supervisor (`above`). '' or why not."""
    reason = args.reason
    if how != 'justified':                      # it was to be over: asked again if it goes on
        mine.update(how=how, at=now, until=now + cap(settings.TASK_REVIEW_MIN), reason=util.clip(reason or '', 160), kept=0)
        account.ruled(mine, how, None, now)
        return ''
    until = account.hour(args.until or '', now, limits.given_most('service'))
    if until is None:
        return 'un proceso suelto de más de ' + util.span(cap(settings.SERVICE_MAX_MIN)) + ' necesita su hora: --until HH:MM'
    if not (reason or '').strip() if above else exits.vague(reason or ''):
        return '--reason no dice nada concreto: di por qué sigue en marcha'
    why = total.give(args, mine, until, last(began(mine, start)), session, cwd, now)
    if why:
        return why
    mine.update(how=how, at=now, until=until, reason=util.clip(reason, 160), kept=0)
    account.ruled(mine, how, until, now)
    return ''
