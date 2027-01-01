"""What the watcher of a supervisor, and the end of its turn, print from the inventory: its `UNACCOUNTED` line, once.
Nothing while `inventory.mode` is off, and nothing here may break or hang the one who asks."""
import os
import subprocess
import time
import traceback

from . import lock as lock_mod, util, wakes

# the signals of a watcher that already say that a session does not advance: what one of them named is not said again
SAME_THING = ('HUNG', 'MODELSTALL', 'WAITING', 'AWAITING', 'CRASH', 'CUT', 'APIERR', 'GONE', 'HANDOFF', 'IDLE',
              'NOWAKE', 'WAITLOOP', 'REVIEWLATE', 'TASKOVERDUE', 'DEADWAIT')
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


def said_by_others(supervisor, events, since):
    """The sessions that another signal names: in `events`, or in what the watcher of `supervisor` printed since."""
    lines = list(events)
    for owner in lock_mod.all_lock_files():
        if owner.get('session_id') == supervisor:
            lines += [one for record in wakes.read(owner['key']) if record.get('owner') == supervisor
                      and (wakes.parse_iso(record.get('ended')) or 0) >= since for one in record.get('events') or []]
    return {words[1] for words in map(str.split, lines) if len(words) > 1 and words[0] in SAME_THING}


def line(supervisor, may_pass=True, now=None, events=()):
    try:
        from .inventory import run
        if not supervisor or run.mode() == 'off':
            return None
        at = time.time() if now is None else now
        if may_pass:
            from .inventory import memory
            ends = [one.get('end') or 0 for one in memory.read()[0]['makers'].values()]
            if at - max(ends, default=0) >= PASS_MIN * 60:
                make_pass('watcher')
        return run.notice(supervisor, now, said=lambda window: said_by_others(supervisor, events, at - window))
    except Exception:
        util.hook_log('wait-errors.log', traceback.format_exc().rstrip())
        return None
