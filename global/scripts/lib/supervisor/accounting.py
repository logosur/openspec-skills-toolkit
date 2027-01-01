"""What the watcher of a supervisor, and the end of its turn, print from the inventory: its `UNACCOUNTED` line, once.
Nothing while `inventory.mode` is off, and nothing here may break or hang the one who asks."""
import os
import subprocess
import time
import traceback

from . import util

PASS_MIN = 10       # a watcher makes a pass of its own only when none, of anybody, has ended for this long
PASS_TIMEOUT_S = 60
SUPERVISOR_LOCK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                               'supervisor-lock')


def make_pass(maker):
    """One remembered pass in a process of its own, ended when it takes too long: a pass that hangs takes neither the
    watcher nor the timer with it. The one that ends it does not wait for it."""
    child = subprocess.Popen([SUPERVISOR_LOCK, 'inventory', '--pass', maker], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        child.wait(PASS_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        child.kill()
        util.hook_log('wait-errors.log', f'inventory pass of the {maker} ended after {PASS_TIMEOUT_S} s')


def line(supervisor, may_pass=True, now=None):
    try:
        from .inventory import run
        if not supervisor or run.mode() == 'off':
            return None
        if may_pass:
            from .inventory import memory
            ends = [one.get('end') or 0 for one in memory.read()[0]['makers'].values()]
            if (time.time() if now is None else now) - max(ends, default=0) >= PASS_MIN * 60:
                make_pass('watcher')
        return run.notice(supervisor)
    except Exception:
        util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
        return None
