"""The checks that may hold the end of a turn of the root, inside the time its caller gives the run.

A run that the stop gate kills answers nothing, so each check runs against the deadline of the run. One that does not fit
is cut or not started, kept for the next turn, which begins with it, and noted in hook.log. What a check had already found
is answered."""
import os
import signal
import threading
import time

from . import util

SHARE = 0.5         # of the time of the run: the most one check takes while others are still to run
LEAST_S = 0.1       # with less than this nothing is started
AGAIN_S = 0.2       # the timer rings again, for a check that swallows every exception
_ARMED = False
_KEPT = ''


class OutOfTime(BaseException):
    """Raised by the timer inside a check. Not an Exception: a check that survives its own errors does not swallow it."""


def keep(text):
    """What the running check has found so far: it is the answer if the check is cut after this."""
    global _KEPT
    _KEPT = text


def seal():
    """The running check is about to record that it said something: from here on it is not cut."""
    if _ARMED:
        signal.setitimer(signal.ITIMER_REAL, 0)


def _ring(*_):
    raise OutOfTime()


def bounded(check, seconds):
    """(done, reason) of `check()` with `seconds` to run; not done, the reason is what it had kept."""
    global _ARMED, _KEPT
    _KEPT = ''
    if threading.current_thread() is not threading.main_thread():
        return True, check()
    before = signal.signal(signal.SIGALRM, _ring)
    try:
        try:
            _ARMED = True
            signal.setitimer(signal.ITIMER_REAL, seconds, AGAIN_S)
            return True, check()
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            _ARMED = False
    except OutOfTime:
        return False, _KEPT
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        _ARMED = False
        signal.signal(signal.SIGALRM, before)


def _path(key):
    return os.path.join(util.home(), 'stop-turns', f'{key}.json')


def first_reason(blocks, key, deadline, guarded):
    """The first non-empty reason of `blocks` ((name, thunk) pairs) by `deadline` (time.monotonic()). `guarded(name,
    thunk)` runs one and answers '' for one that fails. The checks that an earlier turn left out go first, with all the
    time that is left; one that does not fit even so goes back to its place for a turn, so that it never starves the rest."""
    stored = util.read_json(_path(key), {})
    cuts = {name: count for name, count in stored.items() if isinstance(count, int)} if isinstance(stored, dict) else {}
    order = sorted(blocks, key=lambda block: cuts.get(block[0], 0) % 2 == 0)      # stable: the odd ones first
    total = deadline - time.monotonic()
    found, late = '', []
    for index, (name, check) in enumerate(order):
        left = deadline - time.monotonic()
        if left < LEAST_S:
            cuts[name] = cuts.get(name, 0) | 1
            late.append(name)
            continue
        alone = cuts.get(name, 0) % 2 == 1 or index == len(order) - 1
        done, found = bounded(lambda name=name, check=check: guarded(name, check),
                              left if alone else min(left, total * SHARE))
        if done:
            cuts.pop(name, None)
        else:
            cuts[name] = cuts.get(name, 0) + 1
            late.append(name)
        if found:
            break
    if late:
        util.hook_log('hook.log', f'{key} stop-deferred {" ".join(late)}')
    if cuts != stored:
        try:
            if cuts:
                util.write_json_atomic(_path(key), cuts)
            elif os.path.exists(_path(key)):
                os.remove(_path(key))
        except OSError:
            util.hook_log('hook-errors.log', f'stop-turns: what was left out of {key} was not kept')
    return found
