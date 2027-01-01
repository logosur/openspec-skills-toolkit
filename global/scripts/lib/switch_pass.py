"""The optional pass of the supervisors after an account switch (change account-switch-wakes, `after_switch_supervisors` of
the `resume-approval` piece, off by default).

With the key on, the owner of a supervisor lock that the live switch lists is resumed without the cost approval, in its own
conversation, until it is back: a wake that never reached it uses nothing, and one the limit cuts again gets another pass, up to
MAX_PASSES and with the ends below. Everything else about the approval stays: his refusal wins, a wake that would bill extra
usage still asks, and so does every session that is not a supervisor.

`verdict` answers for one target the ledger would make wait:
- None: the pass does not apply, the ledger's own verdict stands;
- 'grant': the caller named this switch and, when it spends, the session holds a place of a wave and the 5-hour window still
  has room;
- 'spent': it used its passes and the limit cut it every time: he is asked, and told by name;
- 'wave': it will get the pass from the switch, in its wave; of a closed switch, once `account-switch` opens it again for it.
  Whoever asked waits, and no question is opened for it.
`holds` says the same of a wake so cheap that the approval asks nothing: the waves are for every size.

A lock that cannot be read gives None: it then waits for his approval as always. The event is read from its good copy when it is
damaged. Whoever can write these files as this user can also write his approvals, so a forged event is out of scope.
"""
import datetime
import glob
import json
import os

import switch_event
import unread_use

REASON = 'after an account switch'   # of the verdict in the log
SPENT = 'the account has no usage left until its window resets'
DECISION = 'switch'      # what a spent pass is called in approvals.json
MAX_PASSES = 3           # wakes that reached one supervisor in one switch; after them he is asked, and told by name
BACK_S = 6 * 3600        # a cut later than this after its wake (a 5-hour window and a margin) is not the switch's
END_S = 48 * 3600        # no pass later than this after the switch could begin: about nine resets of the 5-hour window
STOP_PCT = 60            # the admission's stop, for an event that does not carry it


def _load(path):
    try:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def live_event(now):
    """The account switch that is still within its life, closed or not, or {}."""
    event = switch_event.read() or {}
    ttl = 21600
    try:
        from toolkit_config import load_checked
        ttl = load_checked('supervision', {'account_switch_ttl_s': ttl})['account_switch_ttl_s']
    except Exception:
        pass
    if not event.get('id') or not isinstance(event.get('sessions'), list) \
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


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def spent(windows, extra, now):
    """(when it resets or None, 'five_hour' | 'seven_day') when the account answers nobody: one of those two windows is at 100 %
    and not known to have reset, and no extra usage pays for more. None otherwise. 100 and no less: the stop below it is of the
    5-hour window alone (`full`)."""
    extra = extra if isinstance(extra, dict) else {}
    limit, used = _number(extra.get('limit')), _number(extra.get('spent'))
    reached = extra.get('spend_limit_reached') or limit is not None and used is not None and used >= limit
    if (extra.get('is_enabled') or extra.get('enabled')) and not reached:
        return None
    found = []
    for what in ('five_hour', 'seven_day'):
        window = (windows or {}).get(what)
        if not isinstance(window, dict) or (_number(window.get('utilization')) or 0) < 100:
            continue
        try:
            resets = datetime.datetime.fromisoformat(window['resets_at'].replace('Z', '+00:00')).timestamp()
        except (KeyError, ValueError, AttributeError):
            resets = None
        if resets is None or resets > now:
            found.append((resets or 0, what))
    until, what = max(found) if found else (None, None)
    return what and (until or None, what)


def full(windows, event):
    """True when no wave may go now: the 5-hour window reached the stop of the admission. A large plan without that window (the
    admission says so) has room while the rest of its use can be read. With a use that cannot be read there is room only for who
    got a place knowing it (`unread_use`: the one that tries, or the waves after it)."""
    admission = event.get('admission') or {}
    if not windows:
        unread = admission.get('unread')
        return not isinstance(unread, dict) or unread.get('mode') not in unread_use.GO
    if 'five_hour' not in (windows or {}) and any(k.startswith('seven_day') for k in windows or {}) and admission.get('no_five_hour') is True:
        return False
    used = ((windows or {}).get('five_hour') or {}).get('utilization')
    stop = admission.get('stop_at')
    stop = stop if isinstance(stop, (int, float)) and not isinstance(stop, bool) else STOP_PCT
    return _number(used) is None or used >= stop


def rounds(ids, event_id, approvals):
    """The passes of this supervisor in this switch, oldest first."""
    found = [a for a in approvals if isinstance(a, dict) and a.get('decision') == DECISION and a.get('event') == event_id
             and a.get('target') in ids]
    return sorted(found, key=lambda a: a.get('at') or 0)


def still_down(info, event, used, now):
    """True while the supervisor is stopped by what the switch stopped. It is back once it answered and the limit did not cut it
    again within BACK_S of its wake: a later cut is an ordinary one. END_S ends the pass whatever happened."""
    at, start = event['at'], max(event['at'], switch_event._number(event.get('not_before')))
    if now - start >= END_S:
        return False
    woken = max([at] + [a.get('at') or 0 for a in used])
    cut, turn = info.get('limit_cut'), info.get('last_turn')
    if cut is not None and cut > woken:
        return turn is None or turn < woken or cut - max(woken, start) < BACK_S
    return turn is None or turn < woken


def verdict(target, info, switch, peek, approvals, windows, extra, cfg, now):
    """(None | 'grant' | 'wave' | 'spent', the switch's id). 'spent': it used all its passes and asks him, by name."""
    if not cfg.get('after_switch_supervisors'):
        return None, None
    ids = {i for i in (*(info.get('ids') or []), target) if i}
    event = live_event(now)
    closed = bool(event.get('done'))
    listed = any(isinstance(s, dict) and s.get('kind') != 'remote' and ids & {s.get('sessionId'), s.get('cliSessionId')}
                 for s in (event.get('sessions') or []) + (closed and event.get('woken') or []))
    if closed and (info.get('limit_cut') or 0) <= max(event['at'], switch_event._number(event.get('forced_at'))):
        return None, None       # only one that the limit cut after its wake is still the switch's
    if not listed or not supervises(ids) or bills_extra(windows, extra, cfg):
        return None, None
    used = rounds(ids, event['id'], approvals)
    if not still_down(info, event, used, now):
        return None, None
    if len(used) >= MAX_PASSES and delivered(info, used[-1]):
        return 'spent', event['id']
    admission = event.get('admission') if isinstance(event.get('admission'), dict) else {}
    placed = ids & set(admission.get('admitted') or [])
    goes = not closed and switch == event['id'] and (peek or placed and not full(windows, event))
    return ('grant' if goes else 'wave'), event['id']


def holds(target, info, switch, peek, approvals, windows, extra, cfg, now):
    """The id of the switch in whose waves this session still has to wait though its wake is cheap, or None. What the waves and
    their stop protect is the window of the account, so the size of one conversation changes nothing: a supervisor with the pass
    goes when its wave does, whoever asks; any other session in waves is looked at again when it is sent, with the use of then."""
    answer, event_id = verdict(target, info, switch, peek, approvals, windows, extra, cfg, now)
    if answer == 'wave':
        return event_id
    if answer is not None or not switch or peek:
        return None
    event = live_event(now)
    admission = event.get('admission') if isinstance(event.get('admission'), dict) else {}
    used = _number(((windows or {}).get('five_hour') or {}).get('utilization'))
    return event['id'] if event and not event.get('done') and switch == event['id'] and admission.get('low_cap') \
        and used is not None and full(windows, event) else None


def delivered(info, entry):
    """Whether the wake that used this pass reached the session: it answered, or the limit cut it, after it."""
    return any(at is not None and at > (entry.get('at') or 0) for at in (info.get('limit_cut'), info.get('last_turn')))


def first_told(target, info, event, approvals, now):
    """True the first time his passes are found used up; the last one keeps the mark."""
    last = rounds({i for i in (*(info.get('ids') or []), target) if i}, event, approvals)[-1]
    if last.get('told'):
        return False
    last['told'] = now
    return True


def spend(target, info, event, approvals, now, tokens):
    """Use one pass: a new record, or the last one again when its wake never reached the session."""
    used = rounds({i for i in (*(info.get('ids') or []), target) if i}, event, approvals)
    if used and not delivered(info, used[-1]):
        used[-1].update(at=now, spent_at=now, expires=now, sends=(used[-1].get('sends') or 1) + 1)
    else:
        approvals.append({'target': target, 'decision': DECISION, 'event': event, 'at': now, 'spent_at': now, 'expires': now,
                          'estimate': {'tokens': tokens}})
