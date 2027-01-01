"""The account that long work gives (R16d): what it produced, where its time goes and at what hour it ends. What the
supervisor is told of it are facts, never that it hangs. It is kept in `acc`, inside the clock of the goal."""
import time

from .. import settings, util
from . import exits, overdue
from .limits import cap, longest

DECISIONS = ('justified', 'relieved', 'stopped')
CALLED = {'relieved': 'se dio por relevada', 'stopped': 'se dio por parada'}


def clock_time(ts):
    return time.strftime('%H:%M', time.localtime(ts))


def hour(text, now, ahead=12 * 3600):
    """The next moment in which the wall says `text`, or None when that hour is not one, or is more than `ahead` from now."""
    try:
        parts = time.strptime(text.strip(), '%H:%M')
    except (ValueError, AttributeError):
        return None
    day = time.localtime(now)
    at = time.mktime((day.tm_year, day.tm_mon, day.tm_mday, parts.tm_hour, parts.tm_min, 0, 0, 0, -1))
    if at <= now - (86400 - ahead):
        at += 86400
    return at if now < at <= now + ahead else None


def limit(view, now):
    """{at: the moment in which the work got to the limit from which it accounts for itself, `last`: the latest hour it can
    give} or None while it is below it."""
    first = view['limit'] if view['mode'] == 'test' else max(cap(settings.TASK_HARD_LIMIT_MIN), view.get('given') or 0)
    if view['aside'] or view['counted'] < first and not view.get('third'):
        return None
    grace = cap(settings.SERVICE_MAX_MIN - settings.TASK_MAX_MIN) if view['mode'] == 'service' else 0
    last = now - view['counted'] + cap(settings.TASK_MAX_MIN) + grace
    if not view['queued']:                      # queued work is told of its age without the grace (R8b)
        last += cap(settings.TASK_REVIEW_GRACE_MIN)
    if view['mode'] != 'service':
        last = min(last, now + cap(settings.TASK_HARD_LIMIT_MIN))
    return {'at': now - max(0, view['counted'] - first), 'last': last}


def owed(acc, view, now):
    """Since when the work owes an account, or None."""
    edge = limit(view, now)
    if not edge:
        return None
    if acc.get('at', 0) < edge['at'] - 1 or acc.get('bare'):
        return edge['at']                       # no account was accepted since it got there
    passed = acc.get('until')
    if passed and passed <= now:
        return passed
    again = acc['at'] + cap(settings.TASK_REVIEW_MIN)
    return again if view['mode'] != 'test' and again <= now else None


def refused(args, acc, view, now):
    """Why the account of an answer is not one, or ''. What it gives is written in `acc`."""
    edge = limit(view, now)
    if not edge:
        return ''
    if view['mode'] != 'service':
        for name, text in (('--produced', args.produced), ('--time-in', args.time_in)):
            if not text or exits.vague(text):
                return (f'pasa de su límite y falta {name}: di qué ha producido desde la revisión anterior (--produced), en '
                        'qué se le va el tiempo y a quién espera (--time-in) y a qué hora acaba (--until HH:MM)')
    until = None
    if args.until:
        until = hour(args.until, now)
        if until is None:
            return f'--until {args.until} no es una hora que esté por venir'
        last = edge['last']
        if view.get('allowed'):                 # within the hour that was given it answers as at any other time (R16e)
            last = view['allowed'] if view['mode'] == 'service' else min(view['allowed'], now + cap(settings.TASK_HARD_LIMIT_MIN))
        until = max(now + 60, min(until, last))
    elif not (view['queued'] and view['moving'] and args.position):
        return 'pasa de su límite y falta a qué hora acaba: --until HH:MM' + (
            ', o su puesto en la cola: --position N' if view['queued'] and view['moving'] else '')
    hours = acc.setdefault('hours', [])
    if until and not any(abs(until - h['at']) < 60 for h in hours):
        hours.append({'at': until})
    del hours[:-6]
    acc.update(at=now, until=until, place=args.position, bare=False,
               said={'produced': util.clip(args.produced or '', 160), 'time_in': util.clip(args.time_in or '', 160)})
    acc.pop('told', None)
    return ''


def reviewed(acc, measured):
    """Count the reviews in a row in which the program measured nothing."""
    acc['empty'] = 0 if measured else acc.get('empty', 0) + 1


def ruled(acc, how, until, now):
    """Keep until when a decision holds. Saying that it is over puts the notice off once."""
    if how == 'justified':
        acc['edge'] = until
        acc.pop('off', None)
    elif not acc.get('off'):
        acc['edge'] = acc['off'] = now + cap(settings.TASK_REVIEW_MIN)


def facts(acc, view, now, missing=True):
    """What the supervisor is to be told now, in words. Each hour is told once. With `missing`, also what the one rule
    of the supervisor does not tell yet: no account in the grace, and two reviews with nothing."""
    edge = limit(view, now)
    if not edge:
        return []
    decided, every = acc.get('decided') or {}, cap(settings.TASK_REVIEW_MIN)
    told, out = acc.get('told'), []
    came = [h for h in acc.get('hours', []) if h['at'] <= now and not h.get('told')]
    for h in came:
        h['told'] = True
    if decided.get('how') == 'justified':
        if now < decided['until']:
            return []
        out.append(f'se dio por justificada hasta las {clock_time(decided["until"])} y sigue')
        acc.pop('decided')
    elif decided:
        if now - decided['at'] < every:
            return []
        out.append(CALLED[decided['how']]
                   + f' a las {clock_time(decided["at"])} y sigue')
        acc.pop('decided')
    if came:
        later = [h for h in acc['hours'] if h['at'] > now]
        out.append(f'dijo que acababa a las {" y a las ".join(clock_time(h["at"]) for h in acc["hours"] if h["at"] <= now)} '
                   'y sigue' + (f'; ahora dice las {clock_time(later[-1]["at"])}' if later else ''))
    if missing and view['old']:
        # the rule of the supervisor says when: here only since when it is owed, and the notices of it that were given
        most = now - view['counted'] + longest(view['mode'])
        if overdue.due({'due': most, 'ruled': acc.get('ruled')}, view, now):
            acc['ruled'] = now
            out.append(f'lleva {util.span(view["counted"])} ' + ('en cola' if view['queued'] else 'y es lo más que se admite'))
    elif missing and not out:
        silent = acc.get('empty', 0) >= 2 and view['mode'] == 'other' and not (view['queued'] and view['moving'])
        if silent and acc.get('silent') != acc.get('until', 0) and not acc.get('bare'):
            acc['silent'] = acc.get('until', 0)
            out.append('dos revisiones seguidas sin que el programa haya medido nada')
        since = owed(acc, view, now)
        # with an accepted hour that has not come, its session is asked again and the supervisor hears nothing
        kept = not acc.get('bare') and (acc.get('until') or 0) > now
        again = told is None or now - told >= every
        if view['queued'] and told is not None:
            again = again and not view['moving'] and now >= view['still'] + cap(settings.TASK_HARD_LIMIT_MIN)
        if since is not None and not kept and now - since >= cap(settings.TASK_REVIEW_GRACE_MIN) and again:
            out.append('nadie ha dicho qué ha producido, en qué se le va el tiempo ni a qué hora acaba')
    if out:
        acc['told'] = now
    return out


def words(acc, seen):
    """The account as the supervisor reads it."""
    said, bits = acc.get('said'), []
    if said and (said['produced'] or said['time_in']):
        bits.append(f'según su sesión: ha producido «{said["produced"]}» y el tiempo se le va en «{said["time_in"]}»')
    if acc.get('place'):
        bits.append(f'puesto {acc["place"]} en la cola')
    if seen.get('result'):
        bits.append(f'último resultado a las {clock_time(seen["result"])}')
    elif seen.get('advanced') and seen.get('lines'):
        bits.append('lee y escribe, sin resultado todavía')
    elif not seen.get('measured'):
        bits.append('no se puede ver si avanza')
    return '; '.join(bits)
