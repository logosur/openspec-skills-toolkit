"""The age of a piece of work, its limit and whether its review is due (R2 to R2d, R3, R6, R6b).

`mode` is what the work does now: `test` (a runner or a compiler executes, or a cloud run is sent), `service` (a held
slot, or a program that listens) or `other`, a queue included. The times of a goal's `clock` are in seconds."""
from .. import settings
from . import goals


def cap(minutes):
    return minutes * 60


def usual_limit(found):
    """Of a running test or build: twice what it usually takes, or the common limit when that is not known."""
    usual = goals.usual(found)
    if usual is None:
        return cap(settings.TASK_HARD_LIMIT_MIN)
    return min(max(2 * usual, cap(settings.TASK_REVIEW_MIN)), cap(settings.TASK_MAX_MIN))


def measure(found, start, now, mode, tested, advanced, loop=''):
    """{mode, age, counted, limit, past, due, owed, tries} of the try that started at `start` and has executed tests for
    `tested` seconds. `counted` is what the limit is compared with: for a running test only the time it executed, over
    all its tries; for the rest the age without the tests that stayed within their own limit. `owed` is the moment from
    which the review has been owed: it follows from the age, not from who looked when."""
    before, clock = goals.earlier(found, start), found['clock']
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
    past = counted >= limit or goals.too_many(found)
    over = max(0, counted - limit) if past else 0
    if expired is not None:                             # not owed before the declared time ended
        over = min(over, expired)
    if past or mode == 'test' or (mode == 'service' and declared):
        due = past or bool(loop)
    else:
        every = cap(settings.TASK_RECHECK_MIN if clock.get('weak') else settings.TASK_REVIEW_MIN)
        due = counted - clock.get('since', 0) >= every
        over = max(0, counted - clock.get('since', 0) - every)
    return {'mode': mode, 'age': age, 'counted': counted, 'limit': limit, 'past': past, 'due': due, 'owed': now - over,
            'tries': goals.tries(found, start)}


def approved(found, view, progressed, now):
    """An accepted `correcto`: with measured progress it moves the limit of what is not a running test."""
    clock = found['clock']
    clock.update(since=view['counted'], weak=not progressed, before=clock.get('reviewed'), reviewed=now)
    clock.pop('due', None)
    if progressed and view['mode'] != 'test':
        moved = min(view['counted'] + cap(settings.TASK_HARD_LIMIT_MIN), cap(settings.TASK_MAX_MIN))
        clock['limit'] = max(clock.get('limit') or cap(settings.TASK_HARD_LIMIT_MIN), moved)


def declare(found, view, minutes, party, seen, now):
    """'' when `--expect-min minutes` sets the limit of the work to that many minutes in all, else why not. `party` is
    `session` (the one that launched it, supervised by another), `supervisor`, or `alone` (no other supervises it)."""
    clock, mode, asked = found['clock'], view['mode'], cap(minutes)
    advanced = seen.get('advanced') or 0
    recent = now - advanced <= cap(settings.TASK_REVIEW_MIN) and advanced > clock.get('expect_at', 0)
    service = mode == 'service'
    if party == 'session' and goals.too_many(found):
        return f'ya van {settings.GOAL_TRIES_MAX} intentos cortados: solo da más tiempo quien supervisa esta sesión'
    if party != 'supervisor' and ((mode == 'test' and recent) or (service and not clock.get('expect'))):
        top = cap(settings.SERVICE_MAX_MIN if service else settings.TASK_MAX_MIN)
    else:
        # what only another party can give: unmeasured work, what passed the longest time with progress, a service
        only = service or not seen.get('measured') and not advanced or recent and (
            party == 'supervisor' or view['counted'] >= cap(settings.TASK_MAX_MIN))
        if not only:
            return 'el programa no ha medido ningún avance nuevo (el mismo paso, el mismo error o el mismo contador no lo es)'
        if party == 'session':
            return 'su avance no se puede leer o ya pasó el tope: solo da más tiempo quien supervisa esta sesión'
        if party == 'alone':
            if clock.get('alone'):
                return 'ya diste más tiempo una vez a este trabajo'
            clock['alone'] = True
        top = view['counted'] + cap(settings.SERVICE_MAX_MIN if service else settings.TASK_HARD_LIMIT_MIN)
    if not view['counted'] < asked <= top:
        return f'--expect-min tiene que estar entre {int(view["counted"] // 60) + 1} y {int(top // 60)}'
    if mode == 'other':
        clock['limit'] = asked
    else:
        clock['expect'] = asked
    clock.update(expect_at=now, since=view['counted'], weak=False, reviewed=now)
    if party != 'session':
        clock['forgiven'] = sum(not c['env'] for c in found['cuts'])
    clock.pop('due', None)
    return ''
