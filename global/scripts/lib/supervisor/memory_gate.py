"""Memory admission and a per-pass cap for `revive` (change memory-guard).

Waking a supervisor brings a session process back to life, and that costs memory. Right after the desktop app comes
back from a memory kill, the reviver used to name every dead supervisor in one pass, which re-creates the very pressure
that killed it. So:

- `hold_for_memory(lines)`: before planning, `heavy-job memory --need <revive_memory_need_pct> --json` must answer GO.
  WAIT or UNKNOWN, or no answer within $SUPERVISOR_MEMORY_GATE_TIMEOUT (60 s; a thrashing machine): the pass plans
  nothing (revive.json untouched) and says `HOLD-MEMORY`. No heavy-job (module not installed), or an answer without a
  verdict: no gate, as before, and one `NOGATE-MEMORY` note. `revive_memory_need_pct` null or
  negative turns the gate off; a value that is not a percentage keeps the default.
- **The hold has a cap** (`revive_memory_hold_max_min`, 30; 0 = no cap). The first pass held by memory writes
  `memory-hold.json` (`since`, and `last` on every held pass); a pass that finds memory GO, or the gate off or silent,
  deletes it. Once held that long, a pass lets through at most ONE supervisor despite WAIT (`RELEASE-MEMORY`, the
  entry planned as any other: it spends an attempt only if it is named), unless the pressure (PSI some avg10 of the
  verdict) is above `admission_psi_some_max_pct` of the `heavy-job` piece (25): then it stays held and the note says
  so (`HOLD-MEMORY … the cap does not apply`). A verdict without an answer (UNKNOWN: the reading itself stalled) has
  no pressure to compare, so the cap lets one through per release window as well (below): a memory reading that fails
  for good must not keep every supervisor down for ever. A held pass spends no attempts, so a supervisor held by memory never reaches
  GIVEUP.
- `held_for_min()`: minutes the revive has been held by memory (None when it is not), read by the watchdog so that its
  notice of a dead supervisor names that cause instead of asking the developer to open the app. `held_state()` adds
  the last verdict and, while the verdict has been UNKNOWN without a break, since when (`unknown_since` in the hold
  file): the notice then says the memory could not be read, and since when.
- **The release is per time window, not per pass** (`revive_memory_release_window_min`, 10; 0 = per pass): the memory
  cap lets one supervisor through, `memory-release.json` records when, and until the window passes the other passes
  defer every target (`DEFER`, no attempt spent). Read and written inside the `revive.json` lock, so concurrent passes
  cannot each release one. A GO deletes the record.
- `snapshot(data)` right after revive.json is loaded, and `trim(targets, data, before, lines)` after planning: at most
  `revive_max_per_pass` targets (0: no cap, the default), in the plan's own order. The entry of each target held back is
  put back as it was before the pass (no attempt spent, no plan time, no message hash), so a deferral never counts
  toward GIVEUP nor reaches the developer; the next pass names it again.

The keys are read raw from the config piece `supervision` (not settings.DEFAULTS), so this module stays apart from the
rest of the package. $SUPERVISOR_MEMORY_GATE names the heavy-job command for the gate (`off`: no gate, the default of
the test suites), else $SUPERVISOR_HEAVY_JOB, as for `providers.heavy_job_state`.
"""
import copy
import json
import os
import shlex
import subprocess
import sys
import time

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
DEFAULT_HOLD_MAX_MIN = 30
DEFAULT_PSI_MAX_PCT = 25
HOLD_FILE = 'memory-hold.json'
RELEASE_FILE = 'memory-release.json'   # when the memory cap last let a supervisor through
DEFAULT_RELEASE_WINDOW_MIN = 10
HOLD_FRESH_S = 45 * 60      # `last` older than this: nobody revives any more, the hold is not current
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


def hold_max_min():
    """Minutes held by memory after which one supervisor per release window goes through; 0 = no cap."""
    value = _load_raw('supervision', {}).get('revive_memory_hold_max_min', DEFAULT_HOLD_MAX_MIN)
    return float(value) if _number(value) and value >= 0 else float(DEFAULT_HOLD_MAX_MIN)


def release_window_min():
    """Minutes between two releases of the memory cap; 0 = one per pass, as before."""
    value = _load_raw('supervision', {}).get('revive_memory_release_window_min', DEFAULT_RELEASE_WINDOW_MIN)
    return float(value) if _number(value) and value >= 0 else float(DEFAULT_RELEASE_WINDOW_MIN)


def psi_limit():
    """`admission_psi_some_max_pct` of the heavy-job piece: above it the cap does not let anyone through."""
    value = _load_raw('heavy-job', {}).get('admission_psi_some_max_pct', DEFAULT_PSI_MAX_PCT)
    return float(value) if _number(value) and 0 <= value <= 100 else float(DEFAULT_PSI_MAX_PCT)


def hold_path():
    return os.path.join(util.home(), HOLD_FILE)


def held_for_min():
    """Minutes the revive has been held by memory, or None when it is not (no file, or one nobody has renewed)."""
    data = util.read_json(hold_path(), {})
    since, last = (data.get('since'), data.get('last')) if isinstance(data, dict) else (None, None)
    if not (_number(since) and _number(last)) or time.time() - last > HOLD_FRESH_S:
        return None
    return max(0.0, (time.time() - since) / 60)


def held_state():
    """{'minutes', 'verdict', 'unknown_since'} of a current hold (`unknown_since`: epoch seconds, only while the last
    passes could not read the memory), or None when the revive is not held by memory."""
    minutes = held_for_min()
    if minutes is None:
        return None
    data = util.read_json(hold_path(), {})
    unknown = data.get('unknown_since') if data.get('verdict') == 'UNKNOWN' else None
    return {'minutes': minutes, 'verdict': data.get('verdict'), 'unknown_since': unknown if _number(unknown) else None}


def _hold_note(found):
    """Record that this pass is held by memory; returns the minutes held so far (0 on the first pass)."""
    now = time.time()
    data = util.read_json(hold_path(), {})
    data = data if isinstance(data, dict) else {}
    since, last = data.get('since'), data.get('last')
    current = _number(since) and _number(last) and now - last <= HOLD_FRESH_S
    if not current:
        since = now
    record = {'since': since, 'last': now, 'verdict': found}
    if found == 'UNKNOWN':   # kept while the readings keep failing; a WAIT or a GO in between starts it again
        before = data.get('unknown_since') if current and data.get('verdict') == 'UNKNOWN' else None
        record['unknown_since'] = before if _number(before) else now
    try:
        util.write_json_atomic(hold_path(), record)
    except OSError:
        pass
    return (now - since) / 60


def _hold_clear():
    if util.looking():
        return
    for path in (hold_path(), _release_path()):
        try:
            os.unlink(path)
        except OSError:
            pass


def verdict(need):
    """(GO|WAIT|UNKNOWN, text) from `heavy-job memory --need <need> --json`, or (None, why) without an answer."""
    return _verdict(need)[:2]


def _verdict(need):
    """(verdict, text, some avg10 or None): the same, with the pressure reading of the answer."""
    cmd = os.environ.get('SUPERVISOR_MEMORY_GATE') or os.environ.get('SUPERVISOR_HEAVY_JOB', '~/.claude/scripts/heavy-job')
    if not cmd.strip():
        return None, 'heavy-job is not configured', None
    argv = [os.path.expanduser(part) for part in shlex.split(cmd)] + ['memory', '--need', f'{need:g}', '--json']
    try:
        timeout = float(os.environ.get('SUPERVISOR_MEMORY_GATE_TIMEOUT') or TIMEOUT_S)
    except ValueError:
        timeout = TIMEOUT_S
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        # a machine so short of memory that the reading itself stalls: the worst moment to wake anybody
        return 'UNKNOWN', f'heavy-job memory gave no answer in {timeout:g} s', None
    except (OSError, subprocess.SubprocessError) as err:
        return None, f'heavy-job did not run ({type(err).__name__})', None
    try:
        data = json.loads(out.stdout)
    except ValueError:
        return None, f'heavy-job memory gave no answer (exit {out.returncode})', None
    found = data.get('verdict') if isinstance(data, dict) else None
    if found not in VERDICTS:
        return None, 'heavy-job memory gave no verdict', None
    some = ((data.get('psi') or {}).get('some') or {}).get('avg10') if isinstance(data.get('psi'), dict) else None
    return found, str(data.get('text') or ''), float(some) if _number(some) else None


def hold_for_memory(lines):
    """(held, cap): held is True when this pass must wake nobody because memory is not GO; cap is the number of
    supervisors this pass may wake despite it (1 once the hold passed `revive_memory_hold_max_min`), or None. Adds the
    notes to `lines`."""
    need = need_pct()
    if need is None or os.environ.get('SUPERVISOR_MEMORY_GATE') == 'off':
        _hold_clear()
        return False, None
    found, text, some = _verdict(need)
    if found is None:
        _hold_clear()
        lines.append(f'NOGATE-MEMORY {text}: the pass is not held for memory')
        return False, None
    if found == 'GO':
        _hold_clear()
        return False, None
    minutes = _hold_note(found)
    cap_min = hold_max_min()
    if cap_min > 0 and minutes >= cap_min:
        limit = psi_limit()
        if some is not None and limit > 0 and some > limit:
            why = f'pressure {some:g} % > {limit:g} % (some avg10)'
        else:
            lines.append(f'RELEASE-MEMORY {found}: held by memory for {int(minutes)} min (revive_memory_hold_max_min '
                         f'{cap_min:g}): at most one supervisor is woken this pass ({text})')
            util.hook_log('revive.log', f'RELEASE-MEMORY {found} held_min={int(minutes)} need={need:g}')
            return False, 1
        lines.append(f'HOLD-MEMORY {found}: held by memory for {int(minutes)} min and the cap does not apply: {why} '
                     f'({text})')
        util.hook_log('revive.log', f'HOLD-MEMORY {found} held_min={int(minutes)} capped=no {why}')
        return True, None
    lines.append(f'HOLD-MEMORY {found}: nobody is woken while `heavy-job memory --need {need:g}` is not GO ({text})')
    util.hook_log('revive.log', f'HOLD-MEMORY {found} need={need:g}')
    return True, None


def snapshot(data):
    return copy.deepcopy(data)


def _release_path():
    return os.path.join(util.home(), RELEASE_FILE)


def _release_wait_min():
    """Minutes until the memory cap may let another supervisor through (None: now). One release per window, however many
    passes run in it: the record is read and written inside the caller's `revive.json` lock."""
    window = release_window_min()
    if window <= 0:
        return None
    data = util.read_json(_release_path(), {})
    at = data.get('at') if isinstance(data, dict) else None
    if not _number(at):
        return None
    age = (time.time() - at) / 60
    return window - age if 0 <= age < window else None


def _restore(target, data, before, lines, why):
    key = target.get('key')
    if key in before:
        data[key] = copy.deepcopy(before[key])
    else:
        data.pop(key, None)
    lines.append(f'DEFER {target.get("session_id")} {key} reason={target.get("reason")}: {why}; named again next '
                 'pass, no attempt spent')
    util.hook_log('revive.log', f'DEFER {key} {target.get("session_id")} {why}')


def trim(targets, data, before, lines, extra_cap=None):
    """The first `revive_max_per_pass` targets (or `extra_cap`, the memory cap, when lower); the entries of the rest
    restored to `before`. The memory cap also lets through one release per `revive_memory_release_window_min` (a time
    window, not a pass: ten concurrent passes release one supervisor, not ten); call it inside the `revive.json` lock."""
    cap = max_per_pass()
    if extra_cap and (not cap or extra_cap < cap):
        cap = extra_cap
    if extra_cap and targets:
        wait = _release_wait_min()
        if wait is not None:
            for target in targets:
                _restore(target, data, before, lines, f'the memory cap released one supervisor less than '
                         f'{release_window_min():g} min ago, the next goes through in {max(1, int(wait + 0.999))} min')
            return []
    if cap and len(targets) > cap:
        for target in targets[cap:]:
            _restore(target, data, before, lines,
                     f'at most {cap} wake-ups per pass (revive_max_per_pass or the memory hold cap)')
        targets = targets[:cap]
    if extra_cap and targets:
        try:
            util.write_json_atomic(_release_path(), {'at': time.time()})
        except OSError as err:
            # Without the record the window cannot be kept: the next pass releases one again. Say so, so that nobody
            # reads the stream of wake-ups as the window failing.
            lines.append(f'NOWINDOW-MEMORY the release record {RELEASE_FILE} cannot be written ({err.strerror or type(err).__name__}): '
                         'the memory cap falls back to one supervisor per pass')
            util.hook_log('revive.log', f'NOWINDOW-MEMORY {type(err).__name__}')
    return targets
