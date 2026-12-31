"""The optional pass of the supervisors after an account switch (change account-switch-wakes, `after_switch_supervisors` of
the `resume-approval` piece, off by default).

With the key on, the owner of a supervisor lock that the live switch lists is resumed without the cost approval, in its own
conversation, once per supervisor and switch. Everything else about the approval stays: his refusal wins, a wake that would
bill extra usage still asks, and so does every session that is not a supervisor.

`verdict` answers for one target the ledger would make wait:
- None: the pass does not apply, the ledger's own verdict stands;
- 'grant': the caller named this switch and, when it spends, the session holds a place of a wave;
- 'wave': it will get the pass from the switch, in its wave. Whoever asked waits, and no question is opened for it.

A damaged or missing event, lock or record of the pass gives None: it then waits for his approval as always.
"""
import glob
import json
import os

import switch_event

DECISION = 'switch'      # what a spent pass is called in approvals.json


def _load(path):
    try:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def live_event(now):
    """The account switch that is still open, or {}."""
    base = os.environ.get('ACCOUNT_SWITCH_STATE') or os.path.expanduser('~/.claude/state/account-switch')
    event = _load(os.path.join(base, 'event.json'))
    ttl = 21600
    try:
        from toolkit_config import load_checked
        ttl = load_checked('supervision', {'account_switch_ttl_s': ttl})['account_switch_ttl_s']
    except Exception:
        pass
    if not event.get('id') or event.get('done') or not isinstance(event.get('sessions'), list) \
            or switch_event.expired(event, now, ttl):
        return {}
    return event


def supervises(ids):
    """True when one of `ids` owns a supervisor lock, however old its heartbeat: the limit kept it from beating."""
    base = os.path.expanduser(os.environ.get('SUPERVISOR_LOCK_HOME') or '~/.claude/supervisor')
    return any(_load(path).get('session_id') in ids for path in glob.glob(os.path.join(base, 'locks', '*.json')))


def bills_extra(windows, extra, cfg):
    """True when a window is so full that the wake would be paid as extra usage."""
    return bool((extra or {}).get('enabled')) and any(
        isinstance((w or {}).get('utilization'), (int, float)) and w['utilization'] >= cfg['extra_usage_from_pct']
        for w in (windows or {}).values())


def verdict(target, ids, switch, peek, approvals, windows, extra, cfg, now):
    """(None | 'grant' | 'wave', the switch's id)."""
    if not cfg.get('after_switch_supervisors'):
        return None, None
    ids = {i for i in (*ids, target) if i}
    event = live_event(now)
    listed = any(isinstance(s, dict) and s.get('kind') != 'remote' and ids & {s.get('sessionId'), s.get('cliSessionId')}
                 for s in event.get('sessions') or [])
    if not listed or not supervises(ids) or bills_extra(windows, extra, cfg):
        return None, None
    if any(a.get('decision') == DECISION and a.get('event') == event['id'] and a.get('target') in ids
           for a in approvals if isinstance(a, dict)):
        return None, None
    admission = event.get('admission') if isinstance(event.get('admission'), dict) else {}
    placed = ids & set(admission.get('admitted') or [])
    return ('grant' if switch == event['id'] and (peek or placed) else 'wave'), event['id']


def spent(target, event, now, tokens):
    """The record that uses the pass up."""
    return {'target': target, 'decision': DECISION, 'event': event, 'at': now, 'spent_at': now, 'expires': now,
            'estimate': {'tokens': tokens}}
