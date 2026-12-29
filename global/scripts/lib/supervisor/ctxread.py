"""Context size and compactions of a session, read from its main transcript (session recycling, detector input).

The context of a session is `input + cache_creation + cache_read` tokens of the `usage` of its newest main-chain
assistant record. A compaction is a user record with `isCompactSummary` true; the context right after one is the first
assistant record after it. Subagent work (`isSidechain`) never counts.

The app stamps a compaction's summary with the time of what it summarizes, not with the moment of the compaction, so a
summary is counted at the newest of three lower bounds of that moment: its own stamp, the stamp of the newest
`compact_boundary` record read before it (written when the compaction happens) and the stamp of the newest assistant
record read before it. The summary's own stamp stays available as `compaction_stamps`: it is what identifies the
compaction (change `count-compactions-at-their-real-time`).

Transcripts reach 1 GB, and the Stop hook has a 10 s limit, so a read never starts at byte 0 of a big file (review
defect 2). A cold read takes only the last `TAIL_BYTES` (aligned to the next line); what was learned is kept on disk
(`<supervisor home>/ctxcache/`, one small file per transcript, valid for the same inode, a size not smaller than the
one read and the same bytes just before the point read), so the next read of any process only scans what was appended since. When more than `TAIL_BYTES` were appended
since the cached read, only the new tail is read and the compactions in between are unknown (`partial`). Compactions
before the window of a cold read are unknown too: `partial` says so, and an unknown compaction can only make a session
less due, never more. A file that cannot be read gives no data; a scan over its time budget gives no data with the
reason `budget`; a window with no usable assistant record gives `ctx_now` None with the reason `no-usage-in-tail`.
"""
import hashlib
import json
import os
import time

from . import transcripts, util

TAIL_BYTES = 4 << 20       # the most a read takes from a transcript (a cold read, or a gap since the cached one)
SCAN_BUDGET_S = 2          # a 4 MB window parses in tens of milliseconds; past this the reading is «no data»
_CHUNK = 1 << 20
CACHE_DIR = 'ctxcache'
CACHE_VERSION = 2          # 1 (no `v`) held the summary's stamp as the time of a compaction: it is never reused


def _fresh():
    return {'ctx_now': None, 'ctx_ts': None, 'post_compact': None, 'compactions': [], 'compaction_stamps': [],
            'seen_ts': None, 'await_post': False, 'partial': False}


def _see(state, ts):
    """`seen_ts` is the newest stamp of a main-chain boundary or assistant record read so far."""
    if ts is not None and (state['seen_ts'] is None or ts > state['seen_ts']):
        state['seen_ts'] = ts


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
    if not has_compact and b'"usage"' not in line and b'"compact_boundary"' not in line:
        return
    try:
        rec = json.loads(line)
    except ValueError:
        return
    if not isinstance(rec, dict) or rec.get('isSidechain') is True:
        return
    if rec.get('type') == 'system':
        if rec.get('subtype') == 'compact_boundary':
            _see(state, util.parse_ts(rec.get('timestamp')))
        return
    if rec.get('type') == 'user' and rec.get('isCompactSummary') is True:
        ts = util.parse_ts(rec.get('timestamp'))
        bounds = [t for t in (ts, state['seen_ts']) if t is not None]
        state['compactions'].append(max(bounds) if bounds else 0.0)
        state['compaction_stamps'].append(ts if ts is not None else 0.0)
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
    _see(state, state['ctx_ts'])
    if state['await_post']:
        state['post_compact'] = tokens
        state['await_post'] = False


# ------------------------------------------------------------------------------------------------------- disk cache

def cache_path(path):
    digest = hashlib.sha1(os.path.realpath(path).encode('utf-8', 'replace')).hexdigest()[:24]
    return os.path.join(util.home(), CACHE_DIR, digest + '.json')


SIG_BYTES = 256


def _signature(path, offset):
    """Digest of the bytes just before `offset`: a file rewritten in place (same inode, not shorter) does not match."""
    try:
        with open(path, 'rb') as fh:
            fh.seek(max(0, offset - SIG_BYTES))
            return hashlib.sha1(fh.read(min(offset, SIG_BYTES))).hexdigest()
    except OSError:
        return None


def _cache_load(path, st):
    """(offset, state) of the cached scan of this very file, else None (another inode, a shorter file, other bytes
    before the cached offset, no cache)."""
    data = util.read_json(cache_path(path), None)
    if not isinstance(data, dict) or data.get('v') != CACHE_VERSION:
        return None
    if data.get('path') != os.path.realpath(path) or data.get('inode') != st.st_ino:
        return None
    offset, state = data.get('offset'), data.get('state')
    if not isinstance(offset, int) or offset > st.st_size or not isinstance(state, dict):
        return None
    if data.get('sig') != _signature(path, offset):
        return None
    base = _fresh()
    for key in base:
        if key in state:
            base[key] = state[key]
    if not isinstance(base['compactions'], list) or not isinstance(base['compaction_stamps'], list) \
            or len(base['compactions']) != len(base['compaction_stamps']):
        return None
    return offset, base


def _cache_save(path, st, offset, state):
    try:
        target = cache_path(path)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        util.write_json_atomic(target, {'v': CACHE_VERSION, 'path': os.path.realpath(path), 'inode': st.st_ino, 'offset': offset,
                                        'sig': _signature(path, offset), 'state': state, 'at': time.time()})
    except OSError:
        pass   # a cache that cannot be written only costs a tail read next time


# ---------------------------------------------------------------------------------------------------------- reading

def read_info(path, budget_s=SCAN_BUDGET_S, max_bytes=TAIL_BYTES):
    """(info, reason). `info` is {ctx_now, ctx_ts, post_compact, compactions: [epoch each compaction is counted at],
    compaction_stamps: [the stamp of each compact summary itself, 0.0 without one], partial, bytes_read} or None; `reason` is None, 'unreadable', 'budget' or 'no-usage-in-tail' (`ctx_now` is None)."""
    try:
        st = os.stat(path)
    except (OSError, TypeError):
        return None, 'unreadable'
    cached = _cache_load(path, st)
    if cached and st.st_size - cached[0] <= max_bytes:
        offset, state, align = cached[0], cached[1], False
    else:
        offset = max(0, st.st_size - max_bytes)
        align = offset > 0
        state = cached[1] if cached else _fresh()
        if cached:   # more was appended than one window: what lies in between is unknown
            state['await_post'] = False
        state['partial'] = bool(state['partial'] or align)
    deadline = time.monotonic() + budget_s
    read_bytes = 0
    try:
        with open(path, 'rb') as fh:
            fh.seek(offset)
            tail = b''
            while True:
                if time.monotonic() > deadline:
                    if not align:   # keep the progress (from a line boundary): the next read goes on from here
                        _cache_save(path, st, offset, state)
                    return None, 'budget'
                chunk = fh.read(min(_CHUNK, max(0, st.st_size - offset - len(tail))) or _CHUNK)
                if not chunk:
                    break
                read_bytes += len(chunk)
                data = tail + chunk
                lines = data.split(b'\n')
                tail = lines.pop()   # an unfinished last line waits for the next read
                if align:
                    if not lines:
                        tail = b''   # no line boundary yet: drop the cut line we started in
                        offset += len(data)
                        continue
                    cut = lines.pop(0)
                    offset += len(cut) + 1
                    data = data[len(cut) + 1:]
                    align = False
                for line in lines:
                    _take(state, line)
                offset += len(data) - len(tail)
                if offset + len(tail) >= st.st_size:
                    break
            if tail:   # a last line with no newline yet: read it, but resume before it
                probe = {k: (list(v) if isinstance(v, list) else v) for k, v in state.items()}
                _take(probe, tail)
                result = probe
            else:
                result = state
    except OSError:
        return None, 'unreadable'
    _cache_save(path, st, offset, state)
    info = {'ctx_now': result['ctx_now'], 'ctx_ts': result['ctx_ts'], 'post_compact': result['post_compact'],
            'compactions': list(result['compactions']), 'compaction_stamps': list(result['compaction_stamps']),
            'partial': bool(result['partial']), 'bytes_read': read_bytes}
    return info, (None if info['ctx_now'] is not None else 'no-usage-in-tail')


def read(path, budget_s=SCAN_BUDGET_S, max_bytes=TAIL_BYTES):
    """The `info` of `read_info`, or None when the transcript is unreadable or its scan ran over the budget.

    `ctx_now` is None while the transcript (or the window read of it) has no usable assistant record."""
    return read_info(path, budget_s, max_bytes)[0]


def _opens_a_turn(rec):
    """True for a user record that somebody or something sent: not a tool result, a summary or what the app injects into
    a turn that goes on (a skill's text, a Stop hook's feedback: meta records with no `origin`)."""
    if rec.get('type') != 'user' or rec.get('isCompactSummary') is True or (rec.get('isMeta') and not rec.get('origin')):
        return False
    return not any(item.get('type') == 'tool_result' for item in transcripts.content_items(rec))


def first_turn(path, max_bytes=TAIL_BYTES):
    """The context at the end of the first turn of a transcript (what a fresh conversation held once it had loaded what it
    needs), else None while that turn is not over or the file cannot be read. At most `max_bytes` are read from the start:
    a longer first turn counts with what it held there."""
    return first_turn_state(path, max_bytes)[0]


def first_turn_state(path, max_bytes=TAIL_BYTES):
    """(`first_turn`, running). `running` is True while that turn is visibly still going: no turn has ended and the
    newest main-chain assistant record asks for a tool. It tells a measure that does not exist yet from one that cannot
    be taken (an unreadable file, records that do not say how their turn ended), which gives (None, False)."""
    ctx, ended, asks_tool, read_bytes = None, False, False, 0
    try:
        with open(path, 'rb') as fh:
            for line in fh:
                read_bytes += len(line)
                if read_bytes > max_bytes:
                    return ctx, False
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(rec, dict) or rec.get('isSidechain') is True:
                    continue
                message = rec.get('message') or {}
                if rec.get('type') == 'assistant' and message.get('model') != '<synthetic>':
                    ctx = _usage_tokens(rec) or ctx
                    ended = message.get('stop_reason') in ('end_turn', 'stop_sequence')
                    asks_tool = message.get('stop_reason') == 'tool_use'
                elif ended and ctx is not None and _opens_a_turn(rec):
                    return ctx, False
    except (OSError, TypeError):
        return None, False
    return (ctx, False) if ended else (None, asks_tool)


def compactions_since(info, since):
    """Number of compactions at or after epoch `since` (0 or None means since the start of the transcript)."""
    floor = since or 0
    return sum(1 for ts in info['compactions'] if ts >= floor)


def forget(path=None):
    """Drop the cached scan of one transcript, or of every transcript (tests)."""
    folder = os.path.join(util.home(), CACHE_DIR)
    targets = [cache_path(path)] if path else ([os.path.join(folder, n) for n in os.listdir(folder)]
                                               if os.path.isdir(folder) else [])
    for target in targets:
        try:
            os.unlink(target)
        except OSError:
            pass
