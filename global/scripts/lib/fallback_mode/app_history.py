"""The app-history usage source (design D36): the desktop app's own `plan-usage-history.json`.

On a machine whose CLI is logged into another organisation than the app, account-switch's usage endpoint answers for
the wrong account and there is no trusted reading. The app keeps a history of its account's usage, one sample about
every 15 minutes: `{t: epoch ms, org: <organisation id>, u: {fh: five-hour %, sd: seven-day %, xu: extra-usage %}}`.
This module turns the newest sample of the app's organisation into a usage answer shaped like the endpoint's, without
reset times. `xu` (extra usage used, in percent) is not a counted window: it is kept as the reading's extra-usage
summary, with `enabled` unknown. It is read-only, never raises, and
never returns or logs an organisation id: the reading's key is a short hash of it.
"""
from __future__ import annotations

import hashlib
import json
import os

CLOCK_SKEW_S = 60   # a sample this far ahead of the clock is still taken as now; further ahead is distrusted
SOURCE = 'app-history'


def path_of(cfg: dict):
    """The configured history file with `~` expanded, or None when the source is disabled (empty path)."""
    value = cfg.get('app_usage_history_path')
    return os.path.expanduser(value.strip()) if isinstance(value, str) and value.strip() else None


def key_of(org: str) -> str:
    return 'org-' + hashlib.sha256(org.encode()).hexdigest()[:12]


def _num(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _seconds(t: float) -> float:
    return t / 1000.0 if t > 1e11 else t   # epoch milliseconds; a plain epoch in seconds is tolerated


def inspect(cfg: dict, org, now: float) -> dict:
    """{status, age_s, reading}. `status` is disabled, no-org, absent, unreadable, no-sample, stale or fresh; `reading`
    is the usable reading dict (only when fresh) in reader.read()'s shape. Never raises."""
    out = {'status': 'disabled', 'age_s': None, 'reading': None}
    path = path_of(cfg)
    if path is None:
        return out
    if not isinstance(org, str) or not org:
        return dict(out, status='no-org')
    try:
        with open(path) as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return dict(out, status='absent')
    except (OSError, ValueError):
        return dict(out, status='unreadable')
    samples = data.get('samples') if isinstance(data, dict) else None
    if not isinstance(samples, list):
        return dict(out, status='unreadable')
    best = None
    for sample in samples:
        if not isinstance(sample, dict) or sample.get('org') != org or not isinstance(sample.get('u'), dict):
            continue
        t, fh_pct, sd_pct = _num(sample.get('t')), _num(sample['u'].get('fh')), _num(sample['u'].get('sd'))
        if t is None or (fh_pct is None and sd_pct is None):
            continue
        if best is None or t > best[0]:
            best = (t, fh_pct, sd_pct, dict(sample['u']))
    if best is None:
        return dict(out, status='no-sample')
    at = _seconds(best[0])
    age = now - at
    out['age_s'] = age
    if age > cfg['app_usage_max_age_s'] or age < -CLOCK_SKEW_S:
        return dict(out, status='stale')
    usage = {}
    if best[1] is not None:
        usage['five_hour'] = {'utilization': best[1]}
    if best[2] is not None:
        usage['seven_day'] = {'utilization': best[2]}
    xu = _num(best[3].get('xu'))
    if xu is not None:
        # `xu` is the extra-usage percentage the app records. The history says whether it was used, not whether
        # extra usage is enabled: that field stays unknown.
        usage['extra_usage'] = {'utilization': xu}
    out['status'] = 'fresh'
    out['reading'] = {'usage': usage, 'trusted': True, 'key': key_of(org), 'at': min(at, now), 'problem': None,
                      'source': SOURCE, 'max_age_s': float(cfg['app_usage_max_age_s'])}
    return out
