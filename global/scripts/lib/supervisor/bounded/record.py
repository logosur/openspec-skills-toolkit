"""The records of what the limits of background work tell or would tell (R16, R16c, D15): one file a day, one JSON object a
line. They hold numbers, kinds, states and identifiers; never a line of an output, a command or a title.

`look` says that the watchers looked in that hour, `answer` what the rule would have said to a `correcto`, `notice` what
the supervisor was told (`certain`) or would have been told (`recorded`), `case` and `ended` how a task ended."""
import contextlib
import fcntl
import json
import os
import re
import time

from .. import settings, util

RULE = 1                        # the version of the rule whose records are checked
KEEP_DAYS = 30
HOUR = 3600


def folder():
    return os.path.join(util.home(), 'reviews', 'limits')


def day_of(at):
    return time.strftime('%Y-%m-%d', time.localtime(at))


def path_of(day):
    return os.path.join(folder(), day + '.jsonl')


def missed_path():
    """The days in which something could not be written. Apart from the records, which are what fails."""
    return folder() + '-missed.json'


def missed(now):
    """That day does not count as measured. Nothing else notices: the controls go on."""
    days = util.read_json(missed_path(), [])
    days = days if isinstance(days, list) else []
    if day_of(now) not in days:
        with contextlib.suppress(OSError):
            util.write_json_atomic(missed_path(), (days + [day_of(now)])[-KEEP_DAYS:])


def write(now, rows):
    """Add `rows` to the file of their day."""
    if not rows:
        return
    try:
        os.makedirs(folder(), mode=0o700, exist_ok=True)
        new = not os.path.exists(path_of(day_of(now)))
        with open(path_of(day_of(now)), 'a') as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            fh.write(''.join(json.dumps(dict({'t': now, 'rule': RULE}, **row)) + '\n' for row in rows))
        if new:
            forget(now)
    except OSError:
        missed(now)


def forget(now):
    for name in os.listdir(folder()):
        if name.endswith('.jsonl') and name[:-len('.jsonl')] < day_of(now - KEEP_DAYS * 24 * HOUR):
            os.unlink(os.path.join(folder(), name))


def looked(now):
    """Once an hour, that the watchers look. What cannot be written is tried again at every look."""
    path = os.path.join(folder(), 'looked')
    hour = day_of(now) + time.strftime(' %H', time.localtime(now))
    try:
        with open(path) as fh:
            if fh.read() == hour:
                return
    except OSError:
        pass
    try:
        os.makedirs(folder(), mode=0o700, exist_ok=True)
        with open(path, 'w') as fh:
            fh.write(hour)
    except OSError:
        missed(now)
        return
    write(now, [{'e': 'look'}])


def open_path(session):
    return os.path.join(folder(), 'open', re.sub(r'[^\w.-]', '_', str(session)) + '.json')


def opened(session):
    """{mark of a goal: (when the supervisor would hear, the notice)} of the cut tries of a session that are only written
    down. Read and written under the lock of the file of that session."""
    found = util.read_json(open_path(session), {})
    return found if isinstance(found, dict) else {}


def keep_open(session, table, now):
    try:
        os.makedirs(os.path.dirname(open_path(session)), mode=0o700, exist_ok=True)
        util.write_json_atomic(open_path(session), table)
    except OSError:
        missed(now)


def read(now):
    """(rows of this version of the rule, days that were measured whole). A day counts when it is over, its file reads
    from the first line to the last, the watchers looked in it, and nothing of it was lost."""
    rows, days = [], []
    lost = util.read_json(missed_path(), [])
    try:
        names = sorted(n for n in os.listdir(folder()) if n.endswith('.jsonl'))
    except OSError:
        names = []
    for name in names:
        day, whole, mine = name[:-len('.jsonl')], True, []
        try:
            with open(os.path.join(folder(), name)) as fh:
                for line in fh:
                    try:
                        row = json.loads(line)
                        if row['rule'] == RULE and util.num(row['t']) is not None:
                            mine.append(row)
                    except (ValueError, KeyError, TypeError):
                        whole = False
        except (OSError, UnicodeDecodeError):
            whole = False
        rows += mine
        if whole and day < day_of(now) and day not in lost and any(r['e'] == 'look' for r in mine):
            days.append(day)
    return rows, days


def passed():
    found = util.read_json(os.path.join(folder(), 'passed.json'), {})
    return isinstance(found, dict) and found.get('rule') == RULE


def switch_on(now, figures):
    util.write_json_atomic(os.path.join(folder(), 'passed.json'), {'rule': RULE, 'at': now, 'figures': figures})


def speaks():
    return settings.CONFIG['limits_mode'] == 'on' and passed()
