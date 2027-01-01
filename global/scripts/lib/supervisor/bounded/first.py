"""The first round of these limits on this machine (R16g): no work is judged by a total that did not exist when it began, so the
total of what was already running counts from here. Written once; nothing deletes it nor writes it again."""
import fcntl
import glob
import os
import time

from .. import util

NAME = 'first-round'            # reviews/first-round.json: {"at": seconds}; 0, or anything else, puts nothing off
SAME_S = 60                     # a clock that was set back by less is the same moment
_KNOWN = {}


def path():
    return os.path.join(util.home(), 'reviews', NAME + '.json')


def at(now=None):
    """When the first round was, or 0 when that is not known: then every work has the clock of its own."""
    now, name = time.time() if now is None else now, path()
    if name not in _KNOWN:
        try:
            _KNOWN[name] = _read(name)
        except OSError as error:        # a full disk: asked again at the next look
            util.hook_log('hook-errors.log', f'bounded-first: {type(error).__name__}: {error}')
            return 0
    return _KNOWN[name] if _KNOWN[name] <= now + SAME_S else 0


def known():
    """False when this process could neither read nor write the mark."""
    return path() in _KNOWN


def _read(name):
    if os.path.exists(name):
        return _kept(name)
    os.makedirs(os.path.dirname(name), exist_ok=True)
    with open(name[:-len('.json')] + '.lock', 'w') as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        if os.path.exists(name):        # another process wrote it just now
            return _kept(name)
        folder = os.path.dirname(name)
        # the files of these limits are there and the mark is not: it was lost, and this is not the first round
        lost = glob.glob(os.path.join(folder, '*.bounded.json')) or glob.glob(os.path.join(folder, 'goals-*.json'))
        found = 0 if lost else time.time()          # never `now`, which the replay of old records sets in the past
        util.write_json_atomic(name, {'at': found})
        return found


def _kept(name):
    found = util.read_json(name, {})
    return max(0, util.num(found.get('at')) or 0) if isinstance(found, dict) else 0


def since(start, now):
    """From when the total of a work that began at `start` counts."""
    return max(start, at(now))
