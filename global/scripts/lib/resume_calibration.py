"""Percent of each limit window, calibrated from plan readings (change resume-cost-approval, D3).

Every watchdog tick stores the plan reading of the app's current account — the same source `account-switch status`
uses for the account, the same shared-cache `usage()` for the windows — as one line per window in
`<state>/readings.jsonl`: `{at, account, window, utilization, resets_at}`, plus the account's extra-usage state of
that tick (`extra: {enabled, spent, limit}`) when the answer carries it. Nothing is stored on an org-mismatch (the
CLI logged into another organisation than the app), a missing answer, or with the piece off.

The list price per percent point of one account and window comes from pairs of its readings in the same window (same
`resets_at`) whose utilization rose at least two points: the price of every call recorded on this machine between
them, over the rise. The calibration is the median of the last `calibration_samples` such pairs; fewer pairs mean the
window is uncalibrated, and an uncalibrated window says «sin calibrar» with its current use only. Nothing is guessed.

Calls of models not billed to the plan are left out (only Claude model ids count, feasibility 0.2), and a pair that
spans a known account transition is dropped: its calls cannot be attributed to one account.
"""
from __future__ import annotations

import fcntl
import json
import os
import statistics
import time

import resume_cost as cost

WINDOW_LABELS = {'five_hour': '5 h', 'seven_day': 'semanal'}
MIN_RISE_PCT = 2.0            # a pair whose utilization rose less than this is noise, never calibration
KEEP_DAYS = 30                # readings older than this are pruned at each tick
# The extra-usage fields the usage answer may carry, read tolerantly: what exists is stored, nothing is invented.
EXTRA_SPENT_KEYS = ('current_spend_usd', 'spend_usd', 'spent_usd', 'current_spend', 'spent')
EXTRA_LIMIT_KEYS = ('spend_limit_usd', 'monthly_spend_limit_usd', 'limit_usd', 'spend_limit', 'limit')


def readings_path():
    return os.path.join(cost.state_dir(), 'readings.jsonl')


def _lock():
    """Exclusive flock of the state directory, shared by every writer of the piece."""
    os.makedirs(cost.state_dir(), exist_ok=True)
    fh = open(os.path.join(cost.state_dir(), 'store.lock'), 'a')
    fcntl.flock(fh, fcntl.LOCK_EX)
    return fh


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _windows_of(answer):
    """{window: {utilization, resets_at}} of a usage answer: every key whose value carries a utilization. A 5-hour
    window that is there without its number stays, with None: that is not an account without that window."""
    out = {}
    if isinstance(answer, dict):
        for name, slot in answer.items():
            if isinstance(slot, dict) and _number(slot.get('utilization')) is not None:
                out[name] = {'utilization': _number(slot.get('utilization')), 'resets_at': slot.get('resets_at')}
        if out and answer.get('five_hour') is not None and 'five_hour' not in out:
            out['five_hour'] = {'utilization': None, 'resets_at': None}
    return out


def _extra_of(answer):
    """{enabled, spent, limit} of the extra-usage block of a usage answer, or None when there is none."""
    extra = answer.get('extra_usage') if isinstance(answer, dict) else None
    if not isinstance(extra, dict):
        return None

    def first(keys):
        for key in keys:
            if _number(extra.get(key)) is not None:
                return _number(extra.get(key))
        return None
    return {'enabled': bool(extra.get('is_enabled')), 'spent': first(EXTRA_SPENT_KEYS), 'limit': first(EXTRA_LIMIT_KEYS)}


def _account_switch():
    """The account-switch script as a module (the same one the supervision package loads), or None."""
    try:
        return cost.supervisor_module('providers').account_switch_module()
    except Exception:
        return None


def current_account():
    """The reading of `_current_account`, asked once per scope (a run that asks for many projects does not ask the
    account's usage endpoint again for each)."""
    return cost.scoped('account', 'current', _current_account)


def _current_account():
    """(account id, {window: {utilization, resets_at}}, extra or None) of the app's account, or (None, {}, None) when
    it cannot be told: no account-switch, no registered account, or the CLI logged into another organisation than
    the app (the answer would be another account's)."""
    try:
        acct = _account_switch()
        if acct is None:
            return None, {}, None
        state = acct.load(acct.STATE, {})
        if not isinstance(state, dict):
            return None, {}, None
        org, account = state.get('org'), state.get('account')
        if not org or acct.cli_org() != org:
            return None, {}, None
        answer = acct.usage()
        if not isinstance(answer, dict):
            return account, {}, None
        return account, _windows_of(answer), _extra_of(answer)
    except Exception:
        return None, {}, None


def record_reading(now=None):
    """One reading of the current account, stored by every watchdog tick. Nothing on an org-mismatch, no answer, a
    missing account-switch, or the piece off. Returns the number of lines stored."""
    now = cost.now_of(now)
    if not cost.load()['enabled']:
        return 0
    account, windows, extra = current_account()
    if not account or not windows:
        return 0
    lines = [json.dumps({'at': now, 'account': account, 'window': window, 'utilization': slot['utilization'],
                          'resets_at': slot.get('resets_at'), 'extra': extra}, sort_keys=True) + '\n'
             for window, slot in sorted(windows.items()) if slot['utilization'] is not None]
    try:
        with _lock():
            os.makedirs(cost.state_dir(), exist_ok=True)
            with open(readings_path(), 'a', encoding='utf-8') as fh:
                fh.writelines(lines)
            _prune(now)
    except OSError:
        return 0
    return len(lines)


def _prune(now):
    """Drop readings older than KEEP_DAYS (the calibration needs the last hours, not the whole history)."""
    path = readings_path()
    try:
        with open(path, encoding='utf-8') as fh:
            lines = fh.readlines()
    except OSError:
        return
    keep = [line for line in lines if _reading_at(line) is None or now - _reading_at(line) <= KEEP_DAYS * 86400]
    if len(keep) != len(lines):
        tmp = path + f'.{os.getpid()}.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            fh.writelines(keep)
        os.replace(tmp, path)


def _reading_at(line):
    try:
        return json.loads(line).get('at')
    except (ValueError, AttributeError):
        return None


def read_readings(now=None):
    """The stored readings, oldest first, each a dict; a line that cannot be read is skipped, never raised."""
    now = cost.now_of(now)
    out = []
    try:
        with open(readings_path(), encoding='utf-8') as fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict) and isinstance(rec.get('account'), str) and isinstance(rec.get('window'), str) \
                        and _number(rec.get('at')) is not None and rec['at'] <= now:
                    out.append(rec)
    except OSError:
        pass
    return out


def _plan_units_between(start, end):
    """The list price of the plan's calls recorded between two epochs (models not billed to the plan are left out),
    or None when the interval cannot be priced: no plan call in it, or one whose model has no price entry (usage-watch
    stores tokens, not prices; the price is computed here from its piece, never guessed)."""
    return cost.plan_units_between(start, end)


def pairs(account, window, now=None, cfg=None):
    """The qualifying calibration pairs of one account and window, oldest first: [{rise, units, at}] — the price of
    the plan's calls between two readings of the same window over the utilization rise. A pair that spans a known
    account transition is dropped (its calls cannot be attributed to one account)."""
    now = cost.now_of(now)
    cfg = cfg if cfg is not None else cost.load()
    same = [r for r in read_readings(now) if r['account'] == account and r['window'] == window]
    try:
        transition = cost.supervisor_module('stopped').account_transition_at()
    except Exception:
        transition = None
    out = []
    for older, newer in zip(same, same[1:]):
        if older.get('resets_at') != newer.get('resets_at'):
            continue
        rise = (_number(newer.get('utilization')) or 0) - (_number(older.get('utilization')) or 0)
        if rise < MIN_RISE_PCT:
            continue
        if transition is not None and older['at'] < transition <= newer['at']:
            continue
        units = _plan_units_between(older['at'], newer['at'])
        if units is None or units <= 0:
            continue
        out.append({'rise': rise, 'units': units, 'value': units / rise, 'at': newer['at']})
    return out


def units_per_percent(account, window, now=None, cfg=None):
    """{units, pairs, samples} — the list price of one percent point of one account and window, the median of the
    last `calibration_samples` pairs (each pair's price over its rise; `samples` is how many the median used) — or
    {units: None, …} when there are not enough pairs (uncalibrated)."""
    cfg = cfg if cfg is not None else cost.load()
    now = cost.now_of(now)

    def compute():
        found = pairs(account, window, now=now, cfg=cfg)
        if len(found) < int(cfg['calibration_samples']):
            return {'units': None, 'pairs': len(found), 'samples': 0}
        picked = found[-int(cfg['calibration_samples']):]
        return {'units': statistics.median(p['value'] for p in picked), 'pairs': len(found), 'samples': len(picked)}
    # one calibration per account, window and clock within a run (a scope); the caller gets its own copy
    return dict(cost.scoped('calibration', (account, window, now, int(cfg['calibration_samples'])), compute))


def calibrate_rows(now=None):
    """What `calibrate --show` prints: [{account, window, units (or None), pairs}] for every account and window that
    has a reading, in a stable order."""
    now = cost.now_of(now)
    cfg = cost.load()
    seen, rows = set(), []
    for rec in read_readings(now):
        key = (rec['account'], rec['window'])
        if key in seen:
            continue
        seen.add(key)
        rows.append({'account': rec['account'], 'window': rec['window'],
                    **units_per_percent(rec['account'], rec['window'], now=now, cfg=cfg)})
    return rows


def window_label(window):
    return WINDOW_LABELS.get(window, window)


def _fmt_reset(resets_at):
    """«se renueva 08:50» of a reset stamp (the local hour:minute), or nothing when it cannot be read."""
    parsed = cost.supervisor_module('util').parse_ts(resets_at) if isinstance(resets_at, str) else None
    if parsed is None and isinstance(resets_at, (int, float)) and not isinstance(resets_at, bool):
        parsed = resets_at
    if parsed is None:
        return ''
    return time.strftime('se renueva %H:%M', time.localtime(parsed))


def percent_lines(price, account=None, windows=None, extra=None, now=None, cfg=None):
    """The per-window lines of a wake or batch of price `price` (D3): «5 h: ≈ 70 % (ahora 41 %, se renueva 08:50)» for
    a calibrated window, «5 h: sin calibrar (ahora 41 %, se renueva 08:50)» for one without enough pairs — its current
    use only, never a guess. `windows`/`extra` are a live reading; without one the newest stored reading of the
    account is used."""
    now = cost.now_of(now)
    cfg = cfg if cfg is not None else cost.load()
    if account is None or windows is None:
        live_account, live_windows, live_extra = current_account()
        account = account or live_account
        if windows is None:
            windows = live_windows
        if extra is None:
            extra = live_extra
    if not account:
        return [], None
    if not windows:
        windows = _newest_windows(account, now)
    extra = extra if extra is not None else _newest_extra(account, now)
    lines = []
    for window, slot in (windows or {}).items():
        current = slot['utilization']
        if current is None:
            continue
        state = f'ahora {cost.fmt_pct(current)}'
        reset = _fmt_reset(slot.get('resets_at'))
        calibrated = units_per_percent(account, window, now=now, cfg=cfg)
        if calibrated['units'] and isinstance(price, (int, float)) and price > 0:
            pct = price / calibrated['units']
            lines.append(f'{window_label(window)}: ≈ {cost.fmt_pct(pct)} ({state}'
                         + (f', {reset}' if reset else '') + ')')
        else:
            lines.append(f'{window_label(window)}: sin calibrar ({state}' + (f', {reset}' if reset else '') + ')')
    return lines, extra


def _newest_windows(account, now):
    """{window: {utilization, resets_at}} of the newest reading of each window of `account`, for a caller with no live
    reading (no account-switch, or the CLI in another organisation)."""
    out = {}
    for rec in read_readings(now):
        if rec['account'] == account:
            out[rec['window']] = {'utilization': _number(rec.get('utilization')) or 0, 'resets_at': rec.get('resets_at')}
    return out


def _newest_extra(account, now):
    """The extra-usage state of the newest reading of `account`, or None."""
    for rec in reversed(read_readings(now)):
        if rec['account'] == account and rec.get('extra'):
            return rec['extra']
    return None


def extra_usage_line(price, windows, extra, cfg=None):
    """«≈ 6,20 $ de uso extra; gastado 0,00 $ de 40,00 $ este mes» when extra usage is enabled and a window the wake
    falls in is at or above `extra_usage_from_pct`, else None. The figure that matters near the limit is what the
    wake would bill, not the percent."""
    cfg = cfg if cfg is not None else cost.load()
    if not (extra or {}).get('enabled'):
        return None
    if not any(isinstance((w or {}).get('utilization'), (int, float))
               and w['utilization'] >= cfg['extra_usage_from_pct'] for w in (windows or {}).values()):
        return None
    if not isinstance(price, (int, float)):
        return None
    spent = cost.fmt_price(extra.get('spent')) if isinstance(extra.get('spent'), (int, float)) else 'uso extra'
    limit = cost.fmt_price(extra.get('limit')) if isinstance(extra.get('limit'), (int, float)) else '—'
    return f'≈ {cost.fmt_price(price)} de uso extra; gastado {spent} de {limit} este mes'


def max_percent(price, account=None, windows=None, now=None, cfg=None):
    """The largest percent of any calibrated window a wake of `price` costs, or None (used by the token threshold of
    D4b: an expensive model is caught even below the token figure)."""
    now = cost.now_of(now)
    cfg = cfg if cfg is not None else cost.load()
    if account is None:
        account, windows, _ = current_account()
    if not account or not isinstance(price, (int, float)) or price <= 0:
        return None
    if not windows:
        windows = _newest_windows(account, now)
    best = None
    for window, slot in (windows or {}).items():
        if slot['utilization'] is None:
            continue
        calibrated = units_per_percent(account, window, now=now, cfg=cfg)
        if calibrated['units']:
            pct = price / calibrated['units']
            best = pct if best is None else max(best, pct)
    return best
