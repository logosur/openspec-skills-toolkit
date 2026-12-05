"""Context size and compactions of a session, read from its main transcript (session recycling, detector input).

The context of a session is `input + cache_creation + cache_read` tokens of the `usage` of its newest main-chain
assistant record. A compaction is a user record with `isCompactSummary` true; the context right after one is the first
assistant record after it. Subagent work (`isSidechain`) never counts. The file is scanned forward once and then only
from where the last scan stopped, so a poll every few minutes costs one small read; the scan has a time budget, and a
file that cannot be read in time or at all gives None (the caller treats that as «not due», never as due).
"""
import json
import os
import time

from . import util

SCAN_BUDGET_S = 20
_CHUNK = 1 << 20
_STATE = {}   # path -> (offset, inode, state): the incremental scan of a transcript


def _fresh():
    return {'ctx_now': None, 'ctx_ts': None, 'post_compact': None, 'compactions': [], 'await_post': False}


def _usage_tokens(rec):
    usage = (rec.get('message') or {}).get('usage')
    if not isinstance(usage, dict):
        return None
    total = 0
    for key in ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'):
        value = usage.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            if value is not None:
                return None
            continue
        total += int(value)
    return total if total > 0 else None


def _take(state, line):
    """Fold one transcript line into the scan state."""
    has_compact = b'"isCompactSummary"' in line
    if not has_compact and b'"usage"' not in line:
        return
    try:
        rec = json.loads(line)
    except ValueError:
        return
    if not isinstance(rec, dict) or rec.get('isSidechain') is True:
        return
    if rec.get('type') == 'user' and rec.get('isCompactSummary') is True:
        ts = util.parse_ts(rec.get('timestamp'))
        state['compactions'].append(ts if ts is not None else 0.0)
        state['await_post'] = True
        state['post_compact'] = None
        return
    if rec.get('type') != 'assistant' or (rec.get('message') or {}).get('model') == '<synthetic>':
        return
    tokens = _usage_tokens(rec)
    if tokens is None:
        return
    state['ctx_now'] = tokens
    state['ctx_ts'] = util.parse_ts(rec.get('timestamp'))
    if state['await_post']:
        state['post_compact'] = tokens
        state['await_post'] = False


def read(path, budget_s=SCAN_BUDGET_S):
    """{ctx_now, ctx_ts, post_compact, compactions: [epoch of each compact summary]} or None when unreadable/over budget.

    `ctx_now` is None while the transcript has no usable assistant record yet."""
    try:
        st = os.stat(path)
    except (OSError, TypeError):
        return None
    cached = _STATE.get(path)
    if cached and cached[1] == st.st_ino and cached[0] <= st.st_size:
        offset, _, state = cached
    else:
        offset, state = 0, _fresh()
    deadline = time.monotonic() + budget_s
    try:
        with open(path, 'rb') as fh:
            fh.seek(offset)
            tail = b''
            while True:
                if time.monotonic() > deadline:
                    return None
                chunk = fh.read(_CHUNK)
                if not chunk:
                    break
                data = tail + chunk
                lines = data.split(b'\n')
                tail = lines.pop()   # an unfinished last line waits for the next read
                for line in lines:
                    _take(state, line)
                offset += len(data) - len(tail)
            if tail:   # a last line with no newline yet: read it, but resume before it
                probe = {k: (list(v) if isinstance(v, list) else v) for k, v in state.items()}
                _take(probe, tail)
                result = probe
            else:
                result = state
    except OSError:
        return None
    _STATE[path] = (offset, st.st_ino, state)
    return {'ctx_now': result['ctx_now'], 'ctx_ts': result['ctx_ts'], 'post_compact': result['post_compact'],
            'compactions': list(result['compactions'])}


def compactions_since(info, since):
    """Number of compactions at or after epoch `since` (0 or None means since the start of the transcript)."""
    floor = since or 0
    return sum(1 for ts in info['compactions'] if ts >= floor)


def forget(path=None):
    """Drop the cached scan of one transcript, or of all (tests)."""
    if path is None:
        _STATE.clear()
    else:
        _STATE.pop(path, None)
