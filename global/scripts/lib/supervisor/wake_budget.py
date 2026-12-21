"""Client of the cold-wake budget of `heavy-job` (`heavy-job wake-admit`), for the supervision code (change
app-survives-memory-pressure, D7).

Waking a session whose process is gone starts a process and a conversation with a cold cache: a few at a time is fine, a
burst is what made `systemd-oomd` kill the desktop app. `heavy-job wake-admit --source S --target ID...` answers, for
each target in order, GRANT or WAIT with a reason (`budget`, `memory`, `cooldown`). This module is only the client:

- `admit(source, targets)` returns None when the budget is not in use (heavy-job absent or too old to know the command,
  an answer that is not JSON, or the budget off in the `heavy-job` piece): everything is granted and nothing was asked.
  Otherwise `{target: reason or None}`, in the order asked: None is a grant, a string is the reason to wait.
- `admit_one(source, target)` is the same for one target: `(True, '')` or `(False, reason)`.

$SUPERVISOR_WAKE_BUDGET names the heavy-job command (`off`: no budget, the default of the test suites), else
$SUPERVISOR_HEAVY_JOB, else `~/.claude/scripts/heavy-job`. The answer is read from `--json`, never from the exit code
alone. A call that times out is a wait (reason `unknown`): the caller asks again, and a deferral never counts as a failure.
An answer that cannot be used (an exit other than 0 and 75, an error running it, output that is not JSON) is treated as
«not in use»: everything is granted and a line goes to `wake-budget.log` in the supervisor's home.
This file is not `wakes.py`, which is the watcher's own journal.
"""
import json
import os
import shlex
import subprocess

from . import util

TIMEOUT_S = 20
REASON_TEXT = {
    'budget': 'the wake budget of this window is spent',
    'memory': 'there is not enough free memory for another cold start',
    'cooldown': 'cooling down after a close for lack of memory',
    'unknown': 'heavy-job did not answer in time',
    'approval': 'the resume waits for his approval in the project\'s questions session',
    'denied': 'he refused this resume',
}


def command():
    """The heavy-job command as an argv list, or None when there is no budget to ask (off, or the file is missing)."""
    cmd = os.environ.get('SUPERVISOR_WAKE_BUDGET') or os.environ.get('SUPERVISOR_HEAVY_JOB', '~/.claude/scripts/heavy-job')
    if not cmd.strip() or cmd.strip() == 'off':
        return None
    try:
        argv = [os.path.expanduser(part) for part in shlex.split(cmd)]
    except ValueError:
        return None
    return argv if argv and os.access(argv[0], os.X_OK) else None


def admit(source, targets, timeout=None):
    """Ask the budget for `targets`, in order. None: not in use, all granted. Else {target: None (granted) | reason}.
    `timeout` (seconds) replaces $SUPERVISOR_WAKE_BUDGET_TIMEOUT and the default for one call (the end-of-turn hook)."""
    targets = list(dict.fromkeys(t for t in targets if t))
    argv = command()
    if argv is None or not targets:
        return None
    if timeout is None:
        try:
            timeout = float(os.environ.get('SUPERVISOR_WAKE_BUDGET_TIMEOUT') or TIMEOUT_S)
        except ValueError:
            timeout = TIMEOUT_S
    try:
        out = subprocess.run(argv + ['wake-admit', '--source', source, '--target', *targets, '--json'],
                             capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {t: 'unknown' for t in targets}
    except (OSError, subprocess.SubprocessError) as exc:
        _unusable(source, targets, f'{type(exc).__name__} running it')
        return None
    if out.returncode not in (0, 75):   # a heavy-job without the command (argparse exits 2), or one that crashed
        _unusable(source, targets, f'exit {out.returncode}')
        return None
    try:
        data = json.loads(out.stdout)
    except ValueError:
        _unusable(source, targets, 'an answer that is not JSON')
        return None
    if not isinstance(data, dict) or data.get('enabled') is not True or not isinstance(data.get('results'), list):
        return None
    answer = {}
    for row in data['results']:
        if isinstance(row, dict) and isinstance(row.get('target'), str):
            answer[row['target']] = None if row.get('verdict') == 'GRANT' else str(row.get('reason') or 'budget')
    return {t: answer.get(t, 'unknown') for t in targets}


def _unusable(source, targets, why):
    """The budget could not answer: the caller treats it as not in use and every target is granted. That is failing open
    on purpose (a broken heavy-job must not stop a wake), so it is written down where `supervisor-lock` keeps its logs:
    `wake-budget.log` says when, for which source and how many targets went through unasked."""
    try:
        util.hook_log('wake-budget.log', f'unusable ({why}): {len(targets)} target(s) of {source} granted unasked')
    except OSError:
        pass


def admit_one(source, target):
    """(True, '') when `target` may be woken now, else (False, reason)."""
    answer = admit(source, [target])
    if answer is None:
        return True, ''
    reason = answer.get(target)
    return (True, '') if reason is None else (False, reason)


def reason_text(reason):
    return REASON_TEXT.get(reason, str(reason))
