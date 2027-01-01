"""What survives between two passes, in one file, under one lock (design D7).

It keeps rows, alarms, who was told and, in shadow, who would have been: no words of the owner and no text of a
transcript. `merge` is a function of what was kept and what a pass saw."""
import contextlib
import fcntl
import json
import os
import time

from .. import util
from . import rules

FORMAT = 1
OWN_DEADLINE = ('quiet', 'no-product', 'approval', 'no-watcher')   # the others are told from the second pass
GAP_MIN, REPEAT_MIN, OWNER_REPEAT_MIN, LOST_MIN = 25, 120, 240, 240
WOULD_KEPT = 200
TOGETHER_MIN, TOGETHER_WINDOW_MIN = 3, 5
LOCK_WAIT_S = 5
STUCK_S = 300       # a pass ends within its budget: one that has kept the lock this long hangs, and is passed over


def folder():
    return os.path.join(os.path.dirname(util.home().rstrip('/')), 'state', 'supervision')


def path():
    return os.path.join(folder(), 'inventory.json')


def _seen_mark():
    return os.path.join(folder(), 'inventory.seen')


def _lock_path():
    return os.path.join(folder(), 'inventory.lock')


def _same(fh):
    """Whether `fh` is still the file of the lock: a pass that was passed over holds one that no longer is."""
    try:
        return os.fstat(fh.fileno()).st_ino == os.stat(_lock_path()).st_ino
    except OSError:
        return False


def _stuck():
    try:
        return time.time() - os.stat(_lock_path()).st_mtime > STUCK_S
    except OSError:
        return False


def _pass_over():
    """Put the lock of a hung pass aside, one taker at a time; its process keeps a file that nobody else looks at."""
    with open(_lock_path() + '.takeover', 'a') as guard:
        with contextlib.suppress(OSError):
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if _stuck():
                os.unlink(_lock_path())


_HELD = []


@contextlib.contextmanager
def locked():
    """One writer at a time; OSError when another one keeps it. The system frees the lock of a process that dies, and
    one that hangs with it is passed over after `STUCK_S`."""
    os.makedirs(folder(), exist_ok=True)
    give_up = time.monotonic() + LOCK_WAIT_S
    while True:
        fh = open(_lock_path(), 'a')
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if _same(fh):
                break
        except OSError:
            if _stuck():
                _pass_over()
            elif time.monotonic() > give_up:
                fh.close()
                raise
        fh.close()
        time.sleep(0.1)
    os.utime(_lock_path())
    _HELD.append(fh)
    try:
        yield
    finally:
        _HELD.remove(fh)
        fh.close()


def empty():
    return {'format': FORMAT, 'makers': {}, 'rows': {}, 'together': {}, 'would': [], 'complete_at': None}


def read():
    """(memory, why it was lost or ''). Never raises: a damaged file is kept aside."""
    try:
        with open(path()) as fh:
            data = json.load(fh)
        if isinstance(data, dict) and isinstance(data.get('rows'), dict):
            return dict(empty(), **data), ''
        raise ValueError('not the memory of the inventory')
    except FileNotFoundError:
        return empty(), 'the file is gone' if os.path.exists(_seen_mark()) else ''
    except (OSError, ValueError) as exc:
        with contextlib.suppress(OSError):
            os.replace(path(), path() + '.damaged')
        return empty(), f'damaged, kept aside: {type(exc).__name__}'


def write(data):
    if _HELD and not _same(_HELD[-1]):
        return                          # passed over: what a later pass wrote stays
    os.makedirs(folder(), exist_ok=True)
    util.write_json_atomic(path(), data)
    with open(_seen_mark(), 'a'):
        pass


def _fresh(ident, kind):
    return {'id': ident, 'kind': kind, 'state': '', 'project': '', 'label': '', 'answers': 'machine', 'source': '',
            'started': None, 'step_at': None, 'alarm': None, 'seen_at': None, 'tell': [], 'told': [], 'held': [],
            'stale_since': None, 'fails': 0, 'looked_at': None}


def _tell(row, now, config):
    """Who is due for this row now. An alarm without a deadline of its own waits for a second pass."""
    alarm = row['alarm']
    if not alarm or alarm['reason'] not in OWN_DEADLINE and row['seen_at'] >= now:
        return []
    since = alarm['since'] if alarm['reason'] in OWN_DEADLINE else row['seen_at']
    if row.get('group'):
        since = row['group']['since']             # one alarm for all of them, as old as the first
    thing = _Held(row['kind'], {mark: True for mark in row['held']})
    return rules.party(thing, since, now, config)


class _Held:
    def __init__(self, kind, marks):
        self.kind, self.marks = kind, marks


def _alarm(row, reason, since, now):
    """The age of an alarm is its first one, whatever its reason becomes."""
    if not reason:
        row.update(alarm=None, seen_at=None, told=[], tell=[])
        row.pop('would', None)
        return
    old = row['alarm']
    row['alarm'] = {'reason': reason, 'since': min(old['since'], since) if old else since}
    row['seen_at'] = row['seen_at'] or now


def _cluster(alarmed, window):
    """The most rows whose deadlines passed within `window` seconds, and when the first did."""
    ordered = sorted(alarmed, key=lambda ident: alarmed[ident]['alarm']['since'])
    best, first = [], None
    for ident in ordered:
        since = alarmed[ident]['alarm']['since']
        found = [i for i in ordered if 0 <= alarmed[i]['alarm']['since'] - since <= window]
        if len(found) > len(best):
            best, first = found, since
    return best, first


def _together(before, rows, config):
    """{kind: {since, of, members}} (`together`): at least `together_min` rows of a kind, and more than half of those
    not at rest, that stopped within `together_window_min`. It stays, with its first age, while one of them is in
    alarm; `of` is how many it had."""
    size = config.get('together_min', TOGETHER_MIN)
    window = config.get('together_window_min', TOGETHER_WINDOW_MIN) * 60
    groups = {}
    for row in rows.values():
        row.pop('group', None)
    for kind in rules.KINDS:
        alarmed = {i: r for i, r in rows.items() if r['kind'] == kind and r['alarm'] and not r['held']}
        old = before.get(kind)
        if old:
            since = old['since']
            members = [i for i, r in alarmed.items()
                       if i in old['members'] or 0 <= r['alarm']['since'] - since <= window]
            count = old['of'] + len(set(members) - set(old['members']))
        else:
            working = sum(r['kind'] == kind and (bool(r['alarm']) or r['state'] != 'rest') for r in rows.values())
            members, since = _cluster(alarmed, window)
            if len(members) < size or 2 * len(members) <= working:
                members = []
            count = len(members)
        if members:
            groups[kind] = {'since': since, 'of': count, 'members': sorted(members)}
            for ident in members:
                rows[ident]['group'] = {'since': since, 'of': count}
    return groups


def merge(data, seen, now, config):
    """The rows of a pass into the memory. `seen` is what `run.one_pass` found:
    {things: [(source name, Thing, Verdict, owner)], failed: {source name: error}, not_looked: [ids], lost: str}."""
    old, rows = data['rows'], {}
    gap = data['complete_at'] and now - data['complete_at'] > (config or {}).get('gap_min', GAP_MIN) * 60
    table = rules.limits(config)[0]
    for source, thing, verdict, answers in seen['things']:
        row = dict(old.get(thing.id) or _fresh(thing.id, thing.kind), source=source, looked_at=now)
        if thing.error:
            row['fails'] += 1
            row.update(stale_since=row['stale_since'] or now, project=row['project'] or thing.project,
                       answers=answers, label=row['label'] or thing.error)
            if row['fails'] >= 2:
                _alarm(row, 'unread', now, now)
        else:
            row.update(kind=thing.kind, state=thing.state, project=thing.project, label=thing.label or row['label'],
                       answers=answers, started=thing.started, step_at=thing.step_at, stale_since=None, fails=0,
                       held=[mark for mark in rules.HELD_BACK if thing.marks.get(mark)])
            reason = verdict.reason
            if gap and reason and not row['alarm']:       # coming back is not being late: one quiet limit from now
                minutes = table.get(f'{thing.kind}.{thing.state}', (None,))[0] or 14
                row['grace_until'] = now + minutes * 60
            if now < row.get('grace_until', 0) and not row['alarm']:
                reason = None
            _alarm(row, reason, verdict.since, now)
        rows[thing.id] = row
    for ident, row in old.items():
        if ident in rows or row['kind'] in ('source', 'memory'):
            continue
        if row['source'] in seen['failed'] or ident in seen['not_looked']:      # kept, and said to be old
            rows[ident] = dict(row, stale_since=row['stale_since'] or now)
    for name, error in seen['failed'].items():
        ident = f'source:{name}'
        row = dict(old.get(ident) or _fresh(ident, 'source'), label=error, source=name, looked_at=now)
        _alarm(row, 'unreadable', now, now)
        rows[ident] = row
    lost = old.get('memory:lost')
    if seen['lost'] or lost and now - lost['seen_at'] < LOST_MIN * 60:
        row = lost or dict(_fresh('memory:lost', 'memory'), label=seen['lost'])
        _alarm(row, 'memory-lost', now, now)
        rows['memory:lost'] = row
    data['together'] = _together(data.get('together') or {}, rows, config or {})
    for row in rows.values():
        row['tell'] = _tell(row, now, config)
    data['rows'] = rows
    return data


def told_at(row, party):
    return max((t['at'] for t in row['told'] if t['party'] == party), default=None)


def mark_told(row, party, now):
    row['told'] = [t for t in row['told'] if t['party'] != party] + [
        {'party': party, 'at': now, 'reason': (row['alarm'] or {}).get('reason')}]


def due(row, party, now, config):
    """Whether `party` has to hear of this row now: never told, its time to repeat has passed or, for its supervisor,
    its reason changed."""
    if party not in row['tell']:
        return False
    if party == 'supervisor' and any(t['party'] == party and t.get('reason') not in (None, row['alarm']['reason'])
                                     for t in row['told']):
        return True
    last = told_at(row, party)
    key, default = ('owner_repeat_min', OWNER_REPEAT_MIN) if party == 'owner' else ('repeat_min', REPEAT_MIN)
    return last is None or now - last >= (config or {}).get(key, default) * 60
