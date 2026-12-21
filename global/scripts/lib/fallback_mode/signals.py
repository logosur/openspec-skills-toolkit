"""What the prompt gate (`global/hooks/fallback-gate`) and the supervisor's watcher both need to agree on: the shape of
a watcher signal, the marker the gate stores for it, and the gate's per-session record where an admitted signal is
kept. The gate admits a signal once per session and episode, so a watcher asks `would_be_held` before it prints one:
a signal the gate would hold ends the watcher and leaves its supervisor without one."""
from __future__ import annotations

import hashlib
import json
import os
import re

from . import paths

# A watcher's signal in a prompt: `FALLBACK <episode>`, `FALLBACK_END <episode>` or `FALLBACK_RUN <run id>`.
WATCH_MARKER = re.compile(r'\bFALLBACK(?:_END)?\s+(\d+)\b|\bFALLBACK_RUN\s+([0-9]{8}-[0-9]{6}-[0-9a-f]{6})\b')
# The outcome the watcher prints after the run id of a signal: an ended run, or one back in the queue for credit.
RUN_OUTCOME = re.compile(r'\s+(done|failed|blocked|stopped|cancelled|pending\s+credit_refused)(?![a-z_])')


def run_episode(run_id):
    """The episode a reserve run belongs to, or None when no run of the queue has that id."""
    try:
        from . import runs
        return runs.load(run_id).get('episode')
    except Exception:
        return None


def parse(text, anchored=False, episode_of_run=run_episode):
    """(marker, episode) of the watcher's signal in `text`, or None. `anchored` requires the signal at the start of
    the text (a line of an output file); a prompt may carry it anywhere. A run signal carries the episode of its run."""
    watcher = WATCH_MARKER.match(text) if anchored else WATCH_MARKER.search(text)
    if not watcher:
        return None
    if watcher.group(1) is not None:
        marker = 'FALLBACK_END' if text[watcher.start():].startswith('FALLBACK_END') else 'FALLBACK'
        try:
            return marker, int(watcher.group(1))
        except ValueError:
            return marker, None
    # The outcome of a reserve run reaches the supervisor's turn: once per signal, in the run's episode. The watcher
    # delivers a run again when its outcome changes (back to the queue for credit, then ended). A run id with an
    # outcome the watcher does not print is not a signal: it is held like any other prompt.
    tail = RUN_OUTCOME.match(text, watcher.end())
    marker = 'FALLBACK_RUN ' + watcher.group(2) + (' ' + ' '.join(tail.groups()) if tail else '')
    return marker, (episode_of_run(watcher.group(2)) if tail else None)


def session_name(session):
    safe = re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', session or '')
    return safe.group(0) if safe else hashlib.sha256((session or 'unknown').encode()).hexdigest()[:32]


def record_path(session):
    """The gate's record of one session: <state dir>/sessions/<name>.json (its writer holds a lock next to it)."""
    return os.path.join(paths.state_dir(), 'sessions', session_name(session) + '.json')


def read_record(session):
    """The gate's record of `session`, or None. It is replaced atomically, so reading it needs no lock."""
    try:
        with open(record_path(session)) as fh:
            record = json.load(fh)
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def admitted(session, episode, marker, since=None):
    """Whether the gate already admitted `marker` for `session` in `episode`: the one that started at `since`, when
    the caller knows it. An episode number alone never says which episode it was: the counter of the numbers used to
    restart with a lost state file, so a record of an older episode with the same number must not read as this one."""
    record = read_record(session)
    if not record or record.get('episode') != episode:
        return False
    if since is not None and record.get('since') != since:
        return False
    markers = record.get('markers')
    return isinstance(markers, list) and marker in markers


def would_be_held(sessions, episode, line, since=None):
    """Whether the gate would hold the watcher signal `line` as a prompt of any of `sessions` (the CLI ids the
    supervisor answers to) in `episode`, the one that started at `since` when the caller knows it: a signal of another
    episode, or one it already admitted for that session."""
    signal = parse(line.strip(), anchored=True)
    if not signal:
        return False
    marker, marker_episode = signal
    if marker_episode != episode:
        return True
    return any(admitted(session, episode, marker, since) for session in sessions)
