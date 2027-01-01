"""What the watcher of a supervisor, and the end of its turn, print from the inventory: its `UNACCOUNTED` line, once.
Nothing while `inventory.mode` is off, and nothing here may break the one who asks."""
import time
import traceback

from . import util

PASS_MIN = 10       # a watcher makes a pass of its own only when none, of anybody, has ended for this long


def line(supervisor, may_pass=True, now=None):
    try:
        from .inventory import run
        notice = getattr(run, 'notice', None)
        if not supervisor or notice is None or run.mode() == 'off':
            return None
        if may_pass:
            from .inventory import memory
            ends = [one.get('end') or 0 for one in memory.read()[0]['makers'].values()]
            if (time.time() if now is None else now) - max(ends, default=0) >= PASS_MIN * 60:
                run.one_pass(maker='watcher')
        return notice(supervisor)
    except Exception:
        util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
        return None
