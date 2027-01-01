"""When a row is late, why, who answers for it and who is told. Functions of their arguments: no clock, file or process.

`judge(things, now, config)` -> ({id: Verdict}, problems of the configuration). `config` is the `inventory` key of
`supervision.json`; its limits are `{"limits": {"supervisor.turn": {"quiet": 14, "total": 120}}}`, in minutes."""
from dataclasses import dataclass

MIN = 60
MAX_QUIET, MAX_TOTAL = 60, 240
# kind.state -> (quiet, total) in minutes (design D5)
LIMITS = {
    'session.turn': (14, 60), 'session.approval': (14, None), 'session.dialog': (60, None), 'session.limit': (14, None),
    'session.rest': (None, None), 'session.dead': (None, None),
    'supervisor.turn': (14, 120), 'supervisor.approval': (14, None), 'supervisor.dialog': (60, None),
    'supervisor.rest': (14, None), 'supervisor.limit': (14, None), 'supervisor.dead': (None, None),
    'supervisor.vacant': (None, None),
}
KINDS = ('session', 'supervisor')
AWAITED_MAX = 120          # what is waited for excuses no longer than the total limit of a command or helper
HELPER_QUIET = 14
AFTER_RENEWAL = 15
OWNER_AFTER = 30
SLACK_S = 60               # a record written a moment after the pass began is not a date of the future
HELD_BACK = ('paused', 'standby', 'owner_present')


@dataclass
class Verdict:
    reason: str = None       # None: in time
    since: float = None      # the deadline that passed
    deadline: float = None   # the next one, while in time
    excused: str = ''        # what it waits for
    repeats: bool = False


def limits(config):
    """({kind.state: (quiet, total)}, [(problem, name)]). Nothing configured raises a limit above the code's maximum."""
    table, problems = dict(LIMITS), []
    configured = (config or {}).get('limits')
    for key, value in (configured if isinstance(configured, dict) else {}).items():
        if key not in table or not isinstance(value, dict):
            problems.append(('unknown-limit', str(key)))
            continue
        pair = list(table[key])
        for n, (name, top) in enumerate((('quiet', MAX_QUIET), ('total', MAX_TOTAL))):
            if name not in value:
                continue
            minutes = value[name]
            if not isinstance(minutes, (int, float)) or isinstance(minutes, bool) or minutes <= 0:
                problems.append(('unknown-limit', f'{key}.{name}'))
            elif minutes > top:
                problems.append(('limit-over-max', f'{key}.{name}'))
                pair[n] = top
            else:
                pair[n] = minutes
        table[key] = tuple(pair)
    return table, problems


def _late(reason, since, now):
    return Verdict(reason, since) if now > since else Verdict(deadline=since)


def _excuse(thing, now):
    for wait in thing.waits:
        since = wait.get('since')
        if since is None or now - since > AWAITED_MAX * MIN:
            continue
        if wait.get('kind') in ('running', 'queue'):
            return wait['kind']
        step = wait.get('step_at')
        if wait.get('kind') == 'helper' and step is not None and now - step <= HELPER_QUIET * MIN:
            return 'helper'
    return ''


def _turn(thing, now, quiet, total):
    excused = _excuse(thing, now)
    if excused:
        return Verdict(excused=excused)
    quiet_from = max(thing.started or 0, thing.step_at or 0)
    if not quiet_from:
        return Verdict('undated', now)
    found = _late('quiet', quiet_from + quiet * MIN, now)
    if found.reason:
        found.repeats = bool(thing.marks.get('repeats'))
        return found
    if thing.kind == 'supervisor':          # deciding leaves no product: the start of a turn is one
        product = max(thing.started or 0, thing.product_at or 0)
    else:
        product = thing.product_at or thing.started
    if not product or total is None:
        return found
    spent = _late('no-product', product + total * MIN, now)
    return spent if spent.reason else Verdict(deadline=min(found.deadline, spent.deadline))


def _at_rest(thing, now, quiet):
    """A supervisor with its turn over needs its process and a watcher, or a paused project."""
    marks = thing.marks
    if marks.get('paused') or marks.get('standby') or (marks.get('alive') and marks.get('watcher')):
        return Verdict()
    ended = marks.get('ended_at') or thing.step_at
    return _late('no-watcher', ended + quiet * MIN, now) if ended else Verdict('undated', now)


def _one(thing, now, table):
    if thing.error:
        return Verdict('unread', now)
    if thing.kind not in KINDS:
        return Verdict('unknown-kind', now)
    key = f'{thing.kind}.{thing.state}'
    if key not in table:
        return Verdict('unknown-state', now)
    if any(at is not None and at > now + SLACK_S for at in (thing.started, thing.step_at, thing.product_at)):
        return Verdict('future-date', now)
    quiet, total = table[key]
    marks = thing.marks
    if thing.state == 'turn':
        return _turn(thing, now, quiet, total)
    if thing.state == 'dialog' and marks.get('questions'):
        return Verdict(excused='his answer')       # the questions session waits for the owner by design
    if thing.state in ('approval', 'dialog'):
        since = marks.get('pending_since') or thing.step_at
        return _late('approval', since + quiet * MIN, now) if since else Verdict('undated', now)
    if thing.state in ('dead', 'vacant'):       # nothing is expected of what is paused or stood by
        held = next((mark for mark in ('paused', 'standby') if marks.get(mark)), '')
        if held:
            return Verdict(excused=held)
    if thing.state == 'dead':
        return Verdict('dead', thing.step_at or thing.started or now)
    if thing.state == 'vacant':
        return Verdict('vacant', marks.get('heartbeat') or now)
    if thing.state == 'limit':
        for wait in thing.waits:
            if wait.get('kind') == 'limit' and wait.get('until') and now <= wait['until'] + AFTER_RENEWAL * MIN:
                return Verdict(excused='limit')
        if thing.kind == 'session':
            ended = marks.get('ended_at') or thing.step_at
            return _late('quiet', ended + quiet * MIN, now) if ended else Verdict('undated', now)
        return _at_rest(thing, now, quiet)
    return _at_rest(thing, now, quiet) if thing.kind == 'supervisor' else Verdict()


def _awaited(thing, known):
    return [w.get('row') for w in thing.waits if w.get('kind') == 'row' and w.get('row') in known]


def _in_cycle(start, known):
    seen, todo = set(), _awaited(known[start], known)
    while todo:
        found = todo.pop()
        if found == start:
            return True
        if found not in seen:
            seen.add(found)
            todo.extend(_awaited(known[found], known))
    return False


def judge(things, now, config):
    table, problems = limits(config)
    known = {t.id: t for t in things}
    out = {}
    for thing in things:
        if thing.state == 'turn' and _in_cycle(thing.id, known):
            out[thing.id] = Verdict('wait-cycle', thing.step_at or now)
        elif thing.state == 'turn' and not thing.error and _awaited(thing, known):
            out[thing.id] = Verdict(excused='row')       # the alarm, if any, is the awaited row's
        else:
            out[thing.id] = _one(thing, now, table)
    return out, problems


def owner(thing, things):
    """The id of the supervisor who answers for a row, or `machine` for the owner of the machine."""
    if thing.kind == 'supervisor':
        return 'machine'
    found = [t for t in things if t.kind == 'supervisor' and t.project == thing.project]
    scoped = [t for t in found if t.marks.get('scope') == thing.marks.get('scope')]
    return (scoped or found)[0].id if found else 'machine'


def party(thing, since, now, config):
    """Who has to know of an alarm that counts from `since` (design D6). A supervisor is not told of itself."""
    if any(thing.marks.get(mark) for mark in HELD_BACK):
        return []
    after = (config or {}).get('owner_after_min', OWNER_AFTER)
    out = [] if thing.kind == 'supervisor' else ['supervisor']
    return out + ['owner'] if now - since >= after * MIN else out
