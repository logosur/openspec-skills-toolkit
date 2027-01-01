"""The age of a piece of work, its limit and whether its review is due (R2 to R2d, R3, R6, R6b).

`mode` is what the work does now: `test` (a runner or a compiler executes, or a cloud run is sent), `service` (a held
slot, or a program that listens) or `other`, a queue included. The times of a clock are in seconds."""
from .. import settings
from . import first, goals


def cap(minutes):
    return minutes * 60


def usual_limit(found):
    """Of a running test or build: twice what it usually takes, or the common limit when that is not known."""
    usual = goals.usual(found)
    if usual is None:
        return cap(settings.TASK_HARD_LIMIT_MIN)
    return min(max(2 * usual, cap(settings.TASK_REVIEW_MIN)), cap(settings.TASK_MAX_MIN))


def longest(mode):
    """The age from which the work is told whatever is said of it (R16a)."""
    return cap(settings.SERVICE_MAX_MIN if mode == 'service' else settings.TASK_MAX_MIN)


GIVEN_H = 4                     # the hours that agents can give past the most of the work: each time, and all together
SERVICE_GIVEN_H = 24


def given_most(mode):
    return 3600 * (SERVICE_GIVEN_H if mode == 'service' else GIVEN_H)


def total(mode):
    """The age at which there is no more time that agents can give, however many they are (R16f)."""
    return longest(mode) + given_most(mode)


def allowed(clock, now):
    """The hour until which somebody with the right to give it let the work go on (R16d, R16e), or 0."""
    acc = clock.get('acc') or {}
    return acc['edge'] if acc.get('edge', 0) > now and not acc.get('off') else 0


def measure(found, clock, start, now, mode, tested, advanced, loop='', sure=False, aside=False):
    """{mode, age, counted, limit, past, due, owed, tries} of the try that started at `start` and has executed tests for
    `tested` seconds. `counted` is what the limit is compared with: for a running test only the time it executed, over
    all its tries; for the rest the age without the tests that stayed within their own limit. With `sure`, only the tries
    seen cut add up (R16a). `owed` is the moment from which the review has been owed: it follows from the age, not from
    who looked when. `aside`: it is parked."""
    before = [c for c in goals.earlier(found, start) if not (sure and c.get('soft'))]
    age = sum(c['seconds'] for c in before) + now - start
    executed = sum(c['tested'] for c in before) + tested
    declared, expired = clock.get('expect'), None
    if mode == 'test':
        counted, limit = executed, usual_limit(found)
        # time declared for a test ends when nothing advanced for a whole common limit
        if declared:
            silent = now - max(advanced or 0, clock.get('expect_at', 0)) - cap(settings.TASK_HARD_LIMIT_MIN)
            if silent < 0:
                limit = max(limit, declared)
            else:
                expired = silent
    else:
        counted = age - min(executed, usual_limit(found))
        limit = declared if mode == 'service' and declared else clock.get('limit') or cap(settings.TASK_HARD_LIMIT_MIN)
    hour = allowed(clock, now)                          # until then it is asked every step, and no limit is past
    past = not hour and (counted >= limit or goals.too_many(found, clock))
    over = max(0, counted - limit) if past else 0
    if expired is not None:                             # not owed before the declared time ended
        over = min(over, expired)
    until = mode == 'other' and counted < (clock.get('given') or 0)     # another party gave it time: nothing is asked before
    if past and not aside or mode == 'test' or until:
        due = past or bool(loop)
    else:
        every = cap(settings.TASK_RECHECK_MIN if clock.get('weak') and not hour and mode != 'service' and not aside
                    else settings.TASK_REVIEW_MIN)
        due = counted - clock.get('since', 0) >= every
        over = max(0, counted - clock.get('since', 0) - every)
    used = min(counted, now - first.at(now))            # of its total: nothing before the first round (R16g)
    return {'mode': mode, 'age': age, 'counted': counted, 'limit': limit, 'past': past and not aside, 'due': due,
            'owed': now - over, 'tries': goals.tries(found, start), 'old': counted >= longest(mode), 'aside': aside,
            'allowed': hour, 'used': used, 'spent': used >= total(mode)}


def why_past(view):
    """What put it past its limit, as it is told: its time, or the tries that were cut."""
    if view['counted'] >= view['limit']:
        return f'LÍMITE de {int(view["limit"] // 60)} min superado'
    return f'LÍMITE superado: van {view["tries"]} intentos'


def approved(clock, view, progressed, now):
    """An accepted `correcto`: with measured progress it moves the limit of what is not a running test."""
    clock.update(since=view['counted'], weak=not progressed, reviewed=now)
    attended(clock)
    if progressed and view['mode'] != 'test' and not view['aside']:
        moved = min(view['counted'] + cap(settings.TASK_HARD_LIMIT_MIN), cap(settings.TASK_MAX_MIN))
        clock['limit'] = max(clock.get('limit') or cap(settings.TASK_HARD_LIMIT_MIN), moved)


def attended(clock):
    """The review is not owed any more: nothing that was told about it stays."""
    for name in ('due', 'bad', 'answered', 'asked', 'told', 'ruled', 'kept', 'held', 'line'):
        clock.pop(name, None)


def declare(found, clock, view, minutes, party, seen, start, now):
    """'' when `--expect-min minutes` sets the limit of the work to that many minutes in all, else why not. `party` is
    `session` (the one that launched it, supervised by another), `supervisor`, or `alone` (no other supervises it)."""
    mode, asked, service = view['mode'], cap(minutes), view['mode'] == 'service'
    advanced = seen.get('advanced') or 0
    recent = now - advanced <= cap(settings.TASK_REVIEW_MIN) and advanced > clock.get('expect_at', 0)
    third = goals.too_many(found, clock)
    if view['old']:
        return ('pasado su máximo solo sigue hasta una hora firmada y con su motivo: `--decide justified --until HH:MM --reason "…"`, de quien '
                'la supervisa o, si no la supervisa nadie, de otro agente')
    own = not third and party != 'supervisor' and (mode == 'test' and recent and view['counted'] < longest(mode)
                                                   or service and not clock.get('expect'))
    if own:
        top = longest(mode)
    else:
        if third and party == 'session':
            return f'ya van {settings.GOAL_TRIES_MAX} intentos cortados: solo da más tiempo quien supervisa esta sesión'
        if third and clock.get('pardoned') == start:
            return 'ya se dio más tiempo a este intento'
        if not (third or service or recent or not seen.get('measured')):
            return 'el programa no ha medido ningún avance nuevo (el mismo paso, el mismo error o el mismo contador no lo es)'
        if party == 'session':
            return 'solo da más tiempo quien supervisa esta sesión'
        if party == 'alone' and clock.get('alone'):
            return 'ya diste más tiempo una vez a este trabajo'
        top = min(view['counted'] + cap(settings.SERVICE_MAX_MIN if service else settings.TASK_HARD_LIMIT_MIN), longest(mode))
    if not view['counted'] < asked <= top:
        return f'--expect-min tiene que estar entre {int(view["counted"] // 60) + 1} y {int(top // 60)}'
    clock['limit' if mode == 'other' else 'expect'] = clock['given'] = asked
    clock.update(expect_at=now, since=view['counted'], weak=False, reviewed=now)
    if not own:
        clock['forgiven'] = sum(not c['env'] for c in found['cuts'])
        clock.update({'pardoned': start} if third else {}, **({'alone': True} if party == 'alone' else {}))
    attended(clock)
    return ''
