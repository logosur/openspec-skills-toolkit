"""The cold-wake budget of `heavy-job` (change app-survives-memory-pressure, design D6).

A cold wake is a message or notice that makes a session with no live process start one. Every waker on the machine
(the account switch, the end of a fallback episode, revival, Remote Control, a hand-written message) asks the same
ledger before it wakes anybody, so the total is paced and not only each waker on its own.

The ledger is one JSON file (`wakes.json`) with the grants and the last refusals, read and rewritten under an `flock` of
its neighbour `wakes.json.lock`, so concurrent callers share one window. This module has no knowledge of memory or of
`heavy-job`'s configuration file: the caller hands it the checked settings and a `memory_go(need_pct)` function.

Rules, in order, for each target (the order given is the priority; a caller puts supervisors first):
  1. a target granted less than `grant_valid_min` ago is granted again and spends nothing (a retry never counts twice);
  2. the window: at most `per_window` grants in the last `window_min` minutes, and at most `cooldown_per_window` while
     `cooldown` is true (the app was killed by the out-of-memory killer less than `cooldown_min` ago);
  3. memory: grants younger than `warmup_s` count as in flight, and the new one passes only if `memory_go` answers true
     for `need_pct` times (in flight + 1). An unreadable memory is never true.
Once a rule stops a target, the targets after it that have no valid grant wait for the same reason.

Off (`enabled` false, the default) grants every target with the reason `off` and neither reads nor writes anything.
"""
import fcntl
import json
import os
import time

DEFAULTS = {'enabled': False, 'per_window': 2, 'window_min': 2, 'need_pct': 3, 'warmup_s': 120,
            'grant_valid_min': 10, 'cooldown_min': 30, 'cooldown_per_window': 1}
LEDGER_NAME = 'wakes.json'
KEEP_S = 24 * 3600          # grants and refusals older than a day are dropped
REFUSALS_KEPT = 20
REASONS = ('budget', 'memory', 'cooldown')
# the keys that are counts (whole numbers >= 1), percentages (0-100) or non-negative durations
_COUNTS = ('per_window', 'cooldown_per_window')
_DURATIONS = ('window_min', 'warmup_s', 'grant_valid_min', 'cooldown_min')


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value \
        and value not in (float('inf'), float('-inf'))


def settings(raw):
    """(values, warnings): the `wake_budget` object of the config piece with every key checked. A wrong or missing value
    keeps its default and adds one line to the warnings; `raw` that is not an object is all defaults."""
    values, warnings = dict(DEFAULTS), []
    if raw is None:
        return values, warnings
    if not isinstance(raw, dict):
        return values, [f'wake_budget={raw!r} is not an object; using the defaults']
    for key, default in DEFAULTS.items():
        if key not in raw:
            continue
        value = raw[key]
        if key == 'enabled':
            ok = isinstance(value, bool)
        elif key in _COUNTS:
            ok = _number(value) and value >= 1 and int(value) == value
        elif key == 'need_pct':
            ok = _number(value) and 0 <= value <= 100
        else:
            ok = _number(value) and value >= 0
        if ok:
            values[key] = int(value) if key in _COUNTS else value
        else:
            warnings.append(f'wake_budget.{key}={value!r} is not valid; using {default!r}')
    return values, warnings


def ledger_path(directory):
    return os.path.join(directory, LEDGER_NAME)


def read(path):
    """The ledger as {'grants': [...], 'refusals': [...]}; an unreadable or missing file is an empty ledger."""
    try:
        with open(path, encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    grants = [g for g in data.get('grants') or [] if isinstance(g, dict) and isinstance(g.get('target'), str)
              and _number(g.get('at'))]
    refusals = [r for r in data.get('refusals') or [] if isinstance(r, dict) and _number(r.get('at'))]
    return {'grants': grants, 'refusals': refusals}


def _write(path, data):
    tmp = f'{path}.tmp{os.getpid()}'
    with open(tmp, 'w', encoding='utf-8') as handle:
        json.dump(data, handle, separators=(',', ':'))
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _prune(data, now):
    data['grants'] = [g for g in data['grants'] if 0 <= now - g['at'] < KEEP_S]
    data['refusals'] = [r for r in data['refusals'] if 0 <= now - r['at'] < KEEP_S][-REFUSALS_KEPT:]


def valid_grant(data, target, now, cfg):
    """The newest grant of `target` younger than `grant_valid_min`, or None."""
    limit = cfg['grant_valid_min'] * 60
    found = [g for g in data['grants'] if g['target'] == target and 0 <= now - g['at'] < limit]
    return max(found, key=lambda g: g['at']) if found else None


def has_grant(path, target, cfg, now=None):
    """Whether the ledger at `path` holds a valid grant for `target`. Read only: the gate at the sender uses it."""
    return valid_grant(read(path), target, time.time() if now is None else now, cfg) is not None


def _counts(data, now, cfg):
    in_window = sum(1 for g in data['grants'] if 0 <= now - g['at'] < cfg['window_min'] * 60)
    in_flight = sum(1 for g in data['grants'] if 0 <= now - g['at'] < cfg['warmup_s'])
    return in_window, in_flight


def admit(path, source, targets, cfg, memory_go, cooldown=False, now=None):
    """Ask the budget for each of `targets` in order. Returns [{'target', 'verdict': GRANT|WAIT, 'reason'}] where the
    reason of a GRANT is `ok`, `reused` or `off` and that of a WAIT one of REASONS. With the budget off nothing is read
    or written. The ledger is read, decided and rewritten under one lock."""
    now = time.time() if now is None else now
    targets = [t for t in dict.fromkeys(targets) if isinstance(t, str) and t]
    if not cfg['enabled']:
        return [{'target': t, 'verdict': 'GRANT', 'reason': 'off'} for t in targets]
    if not targets:
        return []
    os.makedirs(os.path.dirname(path) or '.', mode=0o700, exist_ok=True)
    with open(path + '.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = read(path)
        _prune(data, now)
        results, stopped, changed = [], None, False
        for target in targets:
            if valid_grant(data, target, now, cfg):
                results.append({'target': target, 'verdict': 'GRANT', 'reason': 'reused'})
                continue
            reason = stopped
            if reason is None:
                in_window, in_flight = _counts(data, now, cfg)
                if in_window >= cfg['per_window']:
                    reason = 'budget'
                elif cooldown and in_window >= cfg['cooldown_per_window']:
                    reason = 'cooldown'
                else:
                    try:
                        go = bool(memory_go(cfg['need_pct'] * (in_flight + 1)))
                    except Exception:   # noqa: BLE001 - an unreadable memory is never a grant
                        go = False
                    if not go:
                        reason = 'memory'
            if reason is not None:
                stopped = reason
                data['refusals'].append({'target': target, 'source': source, 'at': now, 'reason': reason})
                results.append({'target': target, 'verdict': 'WAIT', 'reason': reason})
                changed = True
                continue
            data['grants'].append({'target': target, 'source': source, 'at': now})
            results.append({'target': target, 'verdict': 'GRANT', 'reason': 'ok'})
            changed = True
        if changed:
            _prune(data, now)
            _write(path, data)
    return results


def status(path, cfg, cooldown_until=None, now=None):
    """What `heavy-job wakes` shows: the window, the grants in flight and the last refusals."""
    now = time.time() if now is None else now
    data = read(path)
    in_window, in_flight = _counts(data, now, cfg)
    return {'enabled': cfg['enabled'], 'per_window': cfg['per_window'], 'window_min': cfg['window_min'],
            'used_in_window': in_window,
            'in_flight': [g for g in data['grants'] if 0 <= now - g['at'] < cfg['warmup_s']],
            'cooldown_until': cooldown_until if cooldown_until and cooldown_until > now else None,
            'cooldown_per_window': cfg['cooldown_per_window'],
            'grants': [g for g in data['grants'] if 0 <= now - g['at'] < KEEP_S][-10:],
            'refusals': data['refusals'][-10:]}


def last_oomd_death(home=None):
    """The epoch of the newest death `app-relaunch` recorded with the cause `oomd`, or None (no record, or unreadable).
    Read only; `home` is its state directory ($APP_RELAUNCH_HOME, else ~/.claude/state/app-relaunch)."""
    home = home or os.environ.get('APP_RELAUNCH_HOME') or '~/.claude/state/app-relaunch'
    try:
        with open(os.path.join(os.path.expanduser(home), 'state.json'), encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    found = [d['at'] for d in (data.get('deaths') if isinstance(data, dict) else None) or []
             if isinstance(d, dict) and d.get('cause') == 'oomd' and _number(d.get('at'))]
    return max(found) if found else None
