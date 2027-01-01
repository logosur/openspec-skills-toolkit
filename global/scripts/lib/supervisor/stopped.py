"""One definition of a stopped session (change resume-cost-approval, D1).

Every waker (D7) and the sender gate (D8) ask the same function, as `cold_wake.py` is the one definition of a cold
session for the memory budget. A session in a turn now (busy in the CLI status, its process alive) is never stopped:
a message to it is read at its next tool round and starts nothing. A session not in a turn is stopped when any of
these holds:

- `no-process`: no live process answers to its ids (`cold_wake.alive`, the budget change's definition, reused);
- `idle`: its last activity (the newest of its last usage-watch call and its transcripts' mtime) is older than
  `stale_after_min` of the `resume-approval` config piece. After a stop of the recovery, and until the model
  answers again, its last answer before the stop is what counts (recover-hung-supervisor R10);
- `limit-cut`: its last turn ended on a usage-limit error (the newest transcript record is an assistant API-error
  record with `error` `rate_limit`, the same detection `session-nudge` uses for its LIMIT kind);
- `account-changed`: an account transition (the account-switch event) is newer than its last activity;
- `paused`: its project is paused (the optional project-pause marker of its cwd, or a fallback episode holding it:
  the same pause sites every other supervision reader honors).

`stopped_info` also returns when the stop is known to have begun (`event`), so the approval ledger can tell a denial
of this stop from a denial of an older one, and the ids the session answers to. Nothing here writes.
"""
import os
import sys
import time

from . import census, cold_wake, providers, transcripts, util
from .recovery import after_stop

REASONS = ('no-process', 'idle', 'limit-cut', 'account-changed', 'paused')
# D2 of the change: these reasons mean the prompt cache is gone, so the first call of a wake writes it cold.
COLD_REASONS = ('no-process', 'idle', 'account-changed')

_LIB = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))   # scripts/lib: resume_cost, toolkit_config


def _resume_config():
    """The `resume-approval` piece, for `stale_after_min`. A missing, corrupt or partial piece gives the default."""
    try:
        if _LIB not in sys.path:
            sys.path.insert(0, _LIB)
        from toolkit_config import load_checked
        return load_checked('resume-approval', {'stale_after_min': 60.0})
    except Exception:
        return {'stale_after_min': 60.0}


def stale_after_s():
    """The idle window of `stale_after_min` in seconds (the piece's default when it cannot be read)."""
    value = _resume_config().get('stale_after_min')
    return float(value) * 60 if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 \
        else 60.0 * 60


def account_transition_at():
    """Epoch of the newest account transition (the account-switch event, its `at`), or None when there is none. A damaged or
    lost record is read from its good copy; with no copy, the transition counts as late as it can have been, so that a wake
    that may be cold is not priced as a warm one. An app-log line is not re-read here."""
    try:
        if _LIB not in sys.path:
            sys.path.insert(0, _LIB)
        import switch_event
    except Exception:
        return None
    event = switch_event.read()
    return util.num(event.get('at')) if event is not None else switch_event.unknown_since()


def _last_call_ts(ids):
    """Epoch of the newest usage-watch call of `ids`, or None (no records, or the usage-watch library is absent)."""
    try:
        if _LIB not in sys.path:
            sys.path.insert(0, _LIB)
        import resume_cost
        return resume_cost.last_call_ts(ids)
    except Exception:
        return None


def _busy(rows):
    """True when a registry record of the session says it is in a turn now (CLI status busy, its process alive).
    A busy status of a process that is gone is a stale record: `cold_wake` then reads the session as cold."""
    return any(rec.get('status') == 'busy' and census.process_alive(rec) for rec in rows)


def _limit_cut_at(paths):
    """Epoch of the usage-limit error that ended the last turn, or None. The same tail detection `session-nudge`
    uses for its LIMIT kind: the newest record is an assistant API-error record with `error` `rate_limit`."""
    for path in paths:
        recs = transcripts.conv_records(path)
        if recs and recs[-1]['type'] == 'assistant' and recs[-1].get('isApiErrorMessage') \
                and recs[-1].get('error') == 'rate_limit':
            return recs[-1]['_ts']
    return None


def _last_turn_at(paths):
    """Epoch of the last answer that is not an API error, in the end of the transcripts that is read, or None."""
    found = [rec['_ts'] for path in paths for rec in transcripts.conv_records(path)
             if rec['type'] == 'assistant' and not rec.get('isApiErrorMessage') and rec.get('_ts')]
    return max(found) if found else None


def _paused_marker(cwd):
    """The pause marker of the project `cwd` belongs to, {} when a fallback episode holds the project (the same pause
    sites every other supervision reader honors), or None when neither: not paused. The optional pieces, never a
    raise."""
    try:
        marker, held = (providers.pause_of(cwd), providers.fallback_of(project=cwd) if cwd else None)
        if isinstance(marker, dict):
            return marker
        return {} if held else None
    except Exception:
        return None


def _app_record(session):
    """The desktop app's record of a session (its newest copy across the account folders) by app id or CLI id, or
    None. A session whose process is gone has no row in the CLI registry; the app's own record still names its CLI id,
    its folder and its title."""
    try:
        if _LIB not in sys.path:
            sys.path.insert(0, _LIB)
        import resume_cost
        return resume_cost.app_record_of(session)
    except Exception:
        return None


def identity(session, rows):
    """(ids, cwd, title) a session answers to: the CLI registry rows `rows` that carry it first, and the app's record
    for what the registry does not say (every row of a dead process is missing, so is its folder and CLI id)."""
    ids = [session]
    for rec in rows:
        for key in ('sessionId', 'hostSessionId'):
            value = rec.get(key)
            if isinstance(value, str) and value and value not in ids:
                ids.append(value)
    cwd = next((rec.get('cwd') for rec in rows if isinstance(rec.get('cwd'), str) and rec.get('cwd')), None)
    title = next((rec.get('name') for rec in rows if isinstance(rec.get('name'), str) and rec.get('name')), None)
    if not rows or not cwd:
        app = _app_record(session)
        if app:
            for key in ('sessionId', 'cliSessionId'):
                value = app.get(key)
                if isinstance(value, str) and value and value not in ids:
                    ids.append(value)
            if not cwd and isinstance(app.get('cwd'), str) and app['cwd']:
                cwd = app['cwd']
            if not title and isinstance(app.get('title'), str) and app['title']:
                title = app['title']
    return ids, cwd, title


def stopped_info(session, rows=None, now=None, as_stopped=False):
    """The full judgement for one session id (a CLI id or an app `local_…` id): {session, ids, busy, cwd, title,
    stopped, reasons, event, last_activity}. `event` is the epoch the stop is known to have begun (the newest evidence
    of the reasons that hold, the last activity when only `idle` holds, None when nothing dates it); `rows` is an
    already-collected CLI registry (census.read_json_files of `~/.claude/sessions/*.json`), read once per caller. A
    session without a registry row takes its CLI id, folder and title from the app's record (`identity`).
    `as_stopped` judges it as if its process had ended, in a turn or not: never a more lenient answer."""
    now = time.time() if now is None else now
    rows = cold_wake.matching(cold_wake.registry_rows() if rows is None else rows, [session])
    ids, cwd, title = identity(session, rows)
    info = {'session': session, 'ids': ids, 'busy': _busy(rows), 'cwd': cwd, 'title': title,
            'stopped': False, 'reasons': [], 'event': None, 'last_activity': None, 'limit_cut': None, 'last_turn': None,
            'paused_at': None}
    if info['busy'] and not as_stopped:
        return info   # in a turn: a message is read at its next tool round and starts nothing

    paths = []
    for cli in [i for i in ids if not i.startswith('local_')] or ids:   # transcripts are named by the CLI id
        main, _ = transcripts.session_files(cli, cwd)
        if main and main not in paths:
            paths.append(main)
    last_call = _last_call_ts(ids)
    newest = [t for t in [last_call] + [util.file_mtime(path) for path in paths] if t]
    activity = max(newest) if newest else None
    silenced = after_stop.counted(ids, paths)   # a stop of the recovery wrote in the transcript (R10)
    if silenced is not None:
        activity = silenced[0]
    info['last_activity'] = activity

    reasons, events = [], []
    if as_stopped or not cold_wake.alive(rows):
        reasons.append('no-process')
    if activity is not None and now - activity > stale_after_s():
        reasons.append('idle')
        events.append(activity + stale_after_s())
    elif activity is None and silenced is not None:
        reasons.append('idle')      # no answer is known: cold
    info['limit_cut'] = cut = _limit_cut_at(paths)
    if cut is not None:
        reasons.append('limit-cut')
        events.append(cut)
    info['last_turn'] = _last_turn_at(paths)
    transition = account_transition_at()
    if transition is not None and (activity is None or transition > activity):
        reasons.append('account-changed')
        events.append(transition)
    marker = _paused_marker(cwd)
    if marker is not None:
        reasons.append('paused')
        info['paused_at'] = at = util.parse_ts(marker.get('paused_at')) if marker else None
        if at is not None:
            events.append(at)
    info['reasons'] = [r for r in REASONS if r in reasons]
    info['event'] = max(events) if events else activity
    info['stopped'] = bool(info['reasons'])
    return info


def stopped(session, rows=None, now=None):
    """(stopped, reasons): the one definition every waker and the sender gate use (D1). Reasons are a subset of
    `REASONS`, in its order; a session in a turn is never stopped."""
    info = stopped_info(session, rows=rows, now=now)
    return info['stopped'], tuple(info['reasons'])
