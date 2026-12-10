"""The app-get-usage source (design D37): a desktop session's live `get_usage` answer.

A PostToolUse hook passes the tool payload to `capture`. Only the two organisation-wide counted windows are kept, with
their reset times, and a summary of the extra-usage block (enabled, limit reached, utilization, monthly limit); model-scoped
windows are not. The capture is tagged with a short hash of the app's
organisation, never its id. The atomic state file is private to the user, and both capture and inspection fail closed
without raising.
"""
from __future__ import annotations

import json
import os
import tempfile

from . import app_history, paths

SOURCE = 'app-get-usage'
WINDOWS = {'5-hour limit': 'five_hour', 'Weekly · all models': 'seven_day'}


def _plan(response):
    """The plan object in any of the hook response shapes, or None."""
    if isinstance(response, str):
        try:
            response = json.loads(response)
        except (ValueError, TypeError):
            return None
    if isinstance(response, dict):
        if isinstance(response.get('plan'), dict):
            return response['plan']
        response = response.get('content')
    if isinstance(response, list):
        for block in response:
            if isinstance(block, dict) and block.get('type') == 'text':
                found = _plan(block.get('text'))
                if found is not None:
                    return found
    return None


# (the name the summary uses, [the other names the desktop answer may use]): only these four fields are kept
# (booleans and numbers); anything else in the block could be account data and is dropped. A field no name of
# which is present simply stays out: the summary then says «unknown» for it. A live desktop answer names its block
# `extraUsage` with `enabled`, `percentUsed`, `spent`, `monthlyLimit` and `currency` (design H2): the money spent and
# its currency are dropped, the limit is kept as the figure the answer gives.
EXTRA_FIELDS = (('is_enabled', 'enabled'), ('spend_limit_reached', 'limit_reached'),
                ('utilization', 'percentUsed', 'percent_used'), ('monthly_limit', 'monthlyLimit'))
EXTRA_KEYS = ('extraUsage', 'extra_usage')


def _extra_block(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for target, *aliases in EXTRA_FIELDS:
        for name in (target, *aliases):
            value = raw.get(name)
            figure = target in ('monthly_limit', 'utilization')
            ok = isinstance(value, (int, float)) and not isinstance(value, bool) if figure else isinstance(value, bool)
            if ok:
                out[target] = value
                break
    return out


def _extra(plan: dict) -> dict:
    for key in EXTRA_KEYS:
        block = _extra_block(plan.get(key))
        if block:
            return block
    return {}


def _windows(plan: dict) -> dict:
    if plan.get('status') != 'ok' or not isinstance(plan.get('windows'), list):
        return {}
    usage = {}
    for window in plan['windows']:
        if not isinstance(window, dict) or window.get('label') not in WINDOWS:
            continue
        percent = app_history._num(window.get('percentUsed'))
        resets_at = window.get('resetsAt')
        if percent is None or not isinstance(resets_at, str) or not resets_at:
            continue
        usage[WINDOWS[window['label']]] = {'utilization': percent, 'resets_at': resets_at}
    extra = _extra(plan) if usage else {}   # paid extra usage is reported, never hidden: it travels with the reading
    if extra:
        usage['extra_usage'] = extra
    return usage


def capture(payload: dict, cfg: dict, now: float) -> bool:
    """Capture a get_usage PostToolUse payload. Return True only when the state file was replaced; never raise."""
    tmp = None
    try:
        if not isinstance(payload, dict) or not str(payload.get('tool_name', '')).endswith('get_usage'):
            return False
        plan = _plan(payload.get('tool_response'))
        usage = _windows(plan) if plan is not None else {}
        if not usage:
            return False
        # Imported lazily: reader imports this module for its alternative usage source.
        from . import reader
        path = reader.account_switch_path()
        if not os.path.isfile(path):
            return False
        acct = reader.load_account_switch(path)
        org = (acct.load(acct.STATE, {}) or {}).get('org')
        key = app_history.key_of(org) if isinstance(org, str) and org else None
        os.makedirs(paths.state_dir(), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=paths.state_dir(), prefix='session-usage.')
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'w') as fh:
            json.dump({'t': now, 'key': key, 'usage': usage}, fh)
        os.replace(tmp, paths.session_usage_path())
        tmp = None
        return True
    except Exception:
        return False
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _stored_usage(value) -> dict | None:
    if not isinstance(value, dict):
        return None
    usage = {}
    for name in WINDOWS.values():
        if name not in value:
            continue
        slot = value[name]
        if not isinstance(slot, dict):
            return None
        percent = app_history._num(slot.get('utilization'))
        resets_at = slot.get('resets_at')
        if percent is None or not isinstance(resets_at, str) or not resets_at:
            return None
        usage[name] = {'utilization': percent, 'resets_at': resets_at}
    extra = _extra_block(value.get('extra_usage'))
    if extra:
        usage['extra_usage'] = extra
    return usage or None


def inspect(cfg: dict, org, now: float) -> dict:
    """{status, age_s, reading}: absent, unreadable, other-org, stale or fresh. Only fresh includes a reading."""
    out = {'status': 'absent', 'age_s': None, 'reading': None}
    try:
        with open(paths.session_usage_path()) as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return out
    except (OSError, ValueError):
        return dict(out, status='unreadable')
    if not isinstance(data, dict):
        return dict(out, status='unreadable')
    at = app_history._num(data.get('t'))
    usage = _stored_usage(data.get('usage'))
    if at is None or usage is None:
        return dict(out, status='unreadable')
    age = now - at
    out['age_s'] = age
    key = data.get('key')
    known_org = isinstance(org, str) and bool(org)
    if known_org and key != app_history.key_of(org):
        return dict(out, status='other-org')
    if age > cfg['app_usage_max_age_s'] or age < -app_history.CLOCK_SKEW_S:
        return dict(out, status='stale')
    out['status'] = 'fresh'
    out['reading'] = {'usage': usage, 'trusted': True, 'key': key, 'at': min(at, now), 'problem': None,
                      'source': SOURCE, 'max_age_s': float(cfg['app_usage_max_age_s'])}
    return out
