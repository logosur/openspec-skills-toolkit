"""Memory admission and a per-pass cap for `revive` (change memory-guard).

Waking a supervisor brings a session process back to life, and that costs memory. Right after the desktop app comes
back from a memory kill, the reviver used to name every dead supervisor in one pass, which re-creates the very pressure
that killed it. So:

- `hold_for_memory(lines)`: before planning, `heavy-job memory --need <revive_memory_need_pct> --json` must answer GO.
  WAIT or UNKNOWN, or no answer within $SUPERVISOR_MEMORY_GATE_TIMEOUT (60 s; a thrashing machine): the pass plans
  nothing (revive.json untouched) and says `HOLD-MEMORY`. No heavy-job (module not installed), or an answer without a
  verdict: no gate, as before, and one `NOGATE-MEMORY` note. `revive_memory_need_pct` null or
  negative turns the gate off; a value that is not a percentage keeps the default.
- `snapshot(data)` right after revive.json is loaded, and `trim(targets, data, before, lines)` after planning: at most
  `revive_max_per_pass` targets (0: no cap, the default), in the plan's own order. The entry of each target held back is
  put back as it was before the pass (no attempt spent, no plan time, no message hash), so a deferral never counts
  toward GIVEUP nor reaches the developer; the next pass names it again.

Both keys are read raw from the config piece `supervision` (not settings.DEFAULTS), so this module stays apart from the
rest of the package. $SUPERVISOR_MEMORY_GATE names the heavy-job command for the gate (`off`: no gate, the default of
the test suites), else $SUPERVISOR_HEAVY_JOB, as for `providers.heavy_job_state`.
"""
import copy
import json
import os
import shlex
import subprocess
import sys

from . import util

_LIB = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from toolkit_config import load as _load_raw
except ImportError:  # a copy of the package without the toolkit library: the defaults
    def _load_raw(piece, defaults=None):
        return dict(defaults or {})

DEFAULT_NEED_PCT = 3
TIMEOUT_S = 60
VERDICTS = ('GO', 'WAIT', 'UNKNOWN')


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def need_pct():
    """The share of the RAM (%) one pass of wake-ups needs, or None when the gate is off."""
    value = _load_raw('supervision', {}).get('revive_memory_need_pct', DEFAULT_NEED_PCT)
    if value is None or (_number(value) and value < 0):
        return None
    return float(value) if _number(value) and value <= 100 else float(DEFAULT_NEED_PCT)


def max_per_pass():
    """At most this many targets per pass; 0 (the default, or a value that is not a whole number >= 0): no cap."""
    value = _load_raw('supervision', {}).get('revive_max_per_pass', 0)
    return int(value) if _number(value) and value >= 1 and int(value) == value else 0


def verdict(need):
    """(GO|WAIT|UNKNOWN, text) from `heavy-job memory --need <need> --json`, or (None, why) without an answer."""
    cmd = os.environ.get('SUPERVISOR_MEMORY_GATE') or os.environ.get('SUPERVISOR_HEAVY_JOB', '~/.claude/scripts/heavy-job')
    if not cmd.strip():
        return None, 'heavy-job is not configured'
    argv = [os.path.expanduser(part) for part in shlex.split(cmd)] + ['memory', '--need', f'{need:g}', '--json']
    try:
        timeout = float(os.environ.get('SUPERVISOR_MEMORY_GATE_TIMEOUT') or TIMEOUT_S)
    except ValueError:
        timeout = TIMEOUT_S
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        # a machine so short of memory that the reading itself stalls: the worst moment to wake anybody
        return 'UNKNOWN', f'heavy-job memory gave no answer in {timeout:g} s'
    except (OSError, subprocess.SubprocessError) as err:
        return None, f'heavy-job did not run ({type(err).__name__})'
    try:
        data = json.loads(out.stdout)
    except ValueError:
        return None, f'heavy-job memory gave no answer (exit {out.returncode})'
    found = data.get('verdict') if isinstance(data, dict) else None
    if found not in VERDICTS:
        return None, 'heavy-job memory gave no verdict'
    return found, str(data.get('text') or '')


def hold_for_memory(lines):
    """True when this pass must wake nobody because memory is not GO; adds the note to `lines`."""
    need = need_pct()
    if need is None or os.environ.get('SUPERVISOR_MEMORY_GATE') == 'off':
        return False
    found, text = verdict(need)
    if found is None:
        lines.append(f'NOGATE-MEMORY {text}: the pass is not held for memory')
        return False
    if found == 'GO':
        return False
    lines.append(f'HOLD-MEMORY {found}: nobody is woken while `heavy-job memory --need {need:g}` is not GO ({text})')
    util.hook_log('revive.log', f'HOLD-MEMORY {found} need={need:g}')
    return True


def snapshot(data):
    return copy.deepcopy(data)


def trim(targets, data, before, lines):
    """The first `revive_max_per_pass` targets; the entries of the rest restored to `before`."""
    cap = max_per_pass()
    if not cap or len(targets) <= cap:
        return targets
    for target in targets[cap:]:
        key = target.get('key')
        if key in before:
            data[key] = copy.deepcopy(before[key])
        else:
            data.pop(key, None)
        lines.append(f'DEFER {target.get("session_id")} {key} reason={target.get("reason")}: at most {cap} wake-ups '
                     'per pass (revive_max_per_pass); named again next pass, no attempt spent')
        util.hook_log('revive.log', f'DEFER {key} {target.get("session_id")} cap={cap}')
    return targets[:cap]
