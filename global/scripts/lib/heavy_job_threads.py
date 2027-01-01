"""Who keeps the threads of the machine busy: the jobs of `heavy-job`, the Claude sessions, the containers and the rest (change
places-from-memory, PM3). Read from the processor time of their cgroups and of the whole machine, without launching anything.

A figure needs two looks: `take` reads the counters once and `compare` says what was used between two of them.
"""
import os
import re

JOBS, SESSIONS, CONTAINERS = KINDS = ('jobs', 'sessions', 'containers')
# The names that heavy-job and Docker, in its two layouts, give their cgroups. What a job does in a container is not in the cgroup of the job:
# it is in the figure of the containers.
NAMES = ((JOBS, re.compile(r'^heavy-job-.+\.(service|scope)$')), (SESSIONS, re.compile(r'^claude-session-.+\.scope$')),
         (CONTAINERS, re.compile(r'^(docker-[0-9a-f]+\.scope|docker)$')))


def take(top, now):
    """One look at the cgroup tree `top`: {'at', 'busy': seconds of processor the machine has used, 'used': {cgroup: (kind, seconds)}}.
    `busy` is None when it cannot be read, and `used` when there is no tree."""
    if not os.path.isfile(os.path.join(top, 'cgroup.controllers')):
        return {'at': now, 'busy': _machine_seconds(), 'used': None}
    used = {}
    _walk(top, used)
    busy = _cgroup_seconds(top)
    return {'at': now, 'busy': _machine_seconds() if busy is None else busy, 'used': used}


def _walk(directory, used):
    """The cgroups of NAMES below `directory`. What is inside one of them is already in its figure, so it is not looked at."""
    try:
        with os.scandir(directory) as entries:
            below = [entry for entry in entries if entry.is_dir(follow_symlinks=False)]
    except OSError:                     # gone meanwhile
        return
    for entry in below:
        kind = next((kind for kind, name in NAMES if name.match(entry.name)), None)
        if kind is None:
            _walk(entry.path, used)
            continue
        seconds = _cgroup_seconds(entry.path)
        if seconds is not None:
            used[entry.path] = (kind, seconds)


def _cgroup_seconds(directory):
    try:
        with open(os.path.join(directory, 'cpu.stat')) as handle:
            return next(int(line.split()[1]) / 1e6 for line in handle if line.startswith('usage_usec '))
    except (OSError, ValueError, IndexError, StopIteration):
        return None


def _machine_seconds():
    """Everything but idle and waiting for a disk, as the root cgroup counts it."""
    try:
        with open('/proc/stat') as handle:
            user, nice, system, _idle, _iowait, irq, softirq, steal = (int(value) for value in handle.readline().split()[1:9])
    except (OSError, ValueError):
        return None
    return (user + nice + system + irq + softirq + steal) / (os.sysconf('SC_CLK_TCK') or 100)


def compare(before, after, total):
    """The threads each one kept busy between two looks, or None when that cannot be told: {'total', 'busy', 'jobs', 'sessions', 'containers',
    'rest', 'by_session': [(cgroup, threads)] from the busiest, 'seconds'}. A figure that cannot be told apart is None: it is in the rest. A
    cgroup that appeared between the looks counts all it has used; one that went away, or whose counter started again, is in the rest."""
    passed = after['at'] - before['at']
    if passed <= 0 or before['busy'] is None or after['busy'] is None or after['busy'] < before['busy']:
        return None
    found, by_session = dict.fromkeys(KINDS), []
    if before['used'] is not None and after['used'] is not None:
        found[JOBS] = 0.0               # this program names their cgroups, so none means none; there may be sessions and containers without theirs
        for path, (kind, seconds) in after['used'].items():
            threads = max(0.0, seconds - before['used'].get(path, (kind, 0.0))[1]) / passed
            found[kind] = (found[kind] or 0.0) + threads
            if kind == SESSIONS:
                by_session.append((path, threads))
    parts = sum(value or 0.0 for value in found.values())
    busy = max(parts, min(total, (after['busy'] - before['busy']) / passed))        # the counters are not read at the same instant
    return dict(found, total=total, busy=busy, rest=busy - parts, by_session=sorted(by_session, key=lambda entry: -entry[1]), seconds=passed)
