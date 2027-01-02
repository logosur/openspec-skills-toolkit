"""When the developer last wrote in a session, told apart from automatic turns."""
import json
import os
import re
import time

from . import question_scan, settings, transcripts, util


_HUMAN_SEEN = {}


def human_seen_since(path, cutoff):
    """last_human_input with a memo per transcript state: while the file does not change, a window that only moves
    forward cannot find newer input, so a None stays None and an epoch stays valid until it leaves the window. Raises
    TimeoutError like last_human_input."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    sig = (st.st_mtime_ns, st.st_size)
    memo = _HUMAN_SEEN.get(path)
    if memo and memo[0] == sig and cutoff >= memo[1]:
        return memo[2] if memo[2] is not None and memo[2] >= cutoff else None
    seen = last_human_input(path, cutoff)
    _HUMAN_SEEN[path] = (sig, cutoff, seen)
    return seen


_TAG = re.compile(r'</?system-reminder\b[^>]*>')


def strip_reminders(text):
    """Remove <system-reminder> blocks, nested ones included (a depth counter, not a non-greedy regex)."""
    out, depth, pos = [], 0, 0
    for m in _TAG.finditer(text):
        if depth == 0:
            out.append(text[pos:m.start()])
        if m.group().startswith('</'):
            depth = max(0, depth - 1)
        else:
            depth += 1
        pos = m.end()
    if depth == 0:
        out.append(text[pos:])
    return ''.join(out).strip()


def block_text(content):
    """(text without system reminders, has_image) of a message/prompt content: a string or a list of blocks."""
    if isinstance(content, str):
        return strip_reminders(content), False
    parts, image = [], False
    for item in content if isinstance(content, list) else []:
        if isinstance(item, dict) and item.get('type') == 'text' and isinstance(item.get('text'), str):
            parts.append(strip_reminders(item['text']))
        elif isinstance(item, dict) and item.get('type') == 'image':
            image = True
    return '\n'.join(p for p in parts if p).strip(), image


# Text that arrives in the user channel without being the developer's (used only when a record has no `origin`).
NOT_HUMAN_PREFIXES = ('This session is being continued from a previous conversation', 'Background (from the session',
                      '<task-notification', '<agent-message', '[Subagent hand-back]', '<local-command',
                      'Another Claude session sent a message', settings.ACCOUNT_SWITCH_MARKER, '<side-sessions-event',
                      '<ci-monitor-event', '<cross-session-message', '[SYSTEM NOTIFICATION', settings.RC_WAKE_MARKER,
                      settings.REPORTS_MARKER)


# Who wrote a record without `origin`. The desktop app marks every prompt of his (`origin.kind` human) at least since this
# version, so there a record without the mark is a program's. No other entry point is known to mark them, and what an
# interactive terminal writes is not documented: there `promptSource`, the program's own word, decides when it says
# something, and otherwise nobody can tell. Earlier versions are not known to mark anything: the text is all there is.
MARKS_SINCE = (2, 1, 309)
MARKED_ENTRYPOINT = 'claude-desktop'
SOURCES_HIS = ('typed', 'suggestion_accepted')
SOURCES_OF_A_PROGRAM = ('sdk', 'system')
INTERRUPTED = '[Request interrupted by user'   # his Esc, or another session that stopped this one


def _unmarked(rec, text):
    """True (him), False (a program) or None (nobody can tell) for a record without `origin`."""
    entry, source, version = (str(rec.get(key) or '') for key in ('entrypoint', 'promptSource', 'version'))
    if entry.startswith('sdk') or entry == 'cli' and source in SOURCES_OF_A_PROGRAM:
        return False
    if text.startswith(INTERRUPTED):
        return None
    if entry != MARKED_ENTRYPOINT and source in SOURCES_HIS:
        return True
    number = re.match(r'(\d+)\.(\d+)\.(\d+)', version)
    if not number:
        return None
    if tuple(map(int, number.groups())) < MARKS_SINCE:
        return True
    return False if entry == MARKED_ENTRYPOINT else None


def human_input(rec):
    """True when a transcript record MAY be the developer's input (user prompt, or a mid-turn message they typed): for what
    protects him or keeps his words, where doubt is «it may be him». Before granting anything on his word, ask
    `proven_human_input`."""
    return _whose(rec) is not False


def proven_human_input(rec):
    """True only when the record is the developer's for certain: for what is granted on his word (an approval, a resume, a
    message to another project), where doubt is «not him»."""
    return _whose(rec) is True


def _whose(rec):
    """True (him), False (not him) or None (nobody can tell)."""
    kind = rec.get('type')
    if kind == 'user':
        if rec.get('isMeta') or rec.get('isCompactSummary'):
            return False
        origin, content = rec.get('origin'), (rec.get('message') or {}).get('content')
    elif kind == 'attachment':
        att = rec.get('attachment')
        if not isinstance(att, dict) or att.get('type') != 'queued_command' or att.get('isMeta'):
            return False
        origin, content = att.get('origin'), att.get('prompt')
        if origin is None and att.get('humanTurn') is True:
            origin = {'kind': 'human'}
    else:
        return False
    if isinstance(content, list) and any(isinstance(i, dict) and i.get('type') == 'tool_result' for i in content):
        return False
    text, image = block_text(content)
    if text.startswith(NOT_HUMAN_PREFIXES):
        return False
    if isinstance(origin, dict) and origin.get('kind'):
        return origin['kind'] == 'human' and bool(text or image)
    return _unmarked(rec, text) if text or image else False


def human_text(rec):
    """The text of a genuine developer record (without system reminders), '' when it has none."""
    if rec.get('type') == 'attachment':
        att = rec.get('attachment')
        content = att.get('prompt') if isinstance(att, dict) else None
    else:
        content = (rec.get('message') or {}).get('content')
    return block_text(content)[0]


_RE_TS = re.compile(rb'"timestamp"\s*:\s*"(\d{4}-\d\d-\d\dT[\d:.]+Z)"')
_RE_RESULT_ID = re.compile(rb'"tool_use_id"\s*:\s*"([^"]+)"')


def iter_lines_reverse(path, chunk=1 << 20, end=None):
    with open(path, 'rb') as fh:
        fh.seek(0, 2)
        pos, carry = fh.tell() if end is None else end, b''
        while pos > 0:
            step = min(chunk, pos)
            pos -= step
            fh.seek(pos)
            parts = (fh.read(step) + carry).split(b'\n')
            carry = parts[0]
            for line in reversed(parts[1:]):
                if line:
                    yield line
        if carry:
            yield carry


REQUEST_COPY = b'{"type":"api-request-blob"'      # the CLI writes what it sends beside the conversation: earlier messages again


def readable(path, chunk=1 << 20):
    """The same lines without the copies that the CLI keeps of what it sent, and none of a file that cannot be read: one record
    never ends the look at all the others."""
    try:
        yield from (line for line in iter_lines_reverse(path, chunk) if not line.startswith(REQUEST_COPY))
    except OSError:
        return


# A backwards scan ends when it leaves its time window, which assumes file order is time order. A compaction breaks
# that: the app appends the summary of the compacted conversation (a user record flagged `isCompactSummary`) stamped
# with the time of what it summarizes, minutes to hours before the records beside it, and in some app versions the
# attachments re-sent with it are stamped minutes old too. Ending at the first such record hid everything written
# before it (a skill load, the developer's last message). So a scan ends only after STALE_RUN_STOP stale-stamped records
# in a row, never at the summary, and any record inside the window starts the count again. The longest run seen after a
# compaction was 8 records; 64 leaves a wide margin and costs at most 63 more timestamped lines in the ordinary case.
# The run is also capped in bytes: a transcript whose old records are huge (tool outputs of a megabyte or more) would
# otherwise be read 64 lines deep, which is hundreds of megabytes and a scan over its budget instead of a plain None.
# 8 MB of stale records in a row is far more than the stale block of the compactions surveyed (the summary is 15-26 KB) and degrades to the
# old behaviour (stop at the old record) when a single record is that large.
STALE_RUN_STOP = 64
STALE_RUN_MAX_BYTES = 8 << 20
_RE_COMPACT_SUMMARY = re.compile(rb'"isCompactSummary"\s*:\s*true')
_SUMMARY_KEY = b'"isCompactSummary"'
_SUMMARY_EDGE = 2048   # the flag sits after the (long) summary text, 0.5 KB from the end of the record in every one seen


def is_compact_summary(line):
    """True for the user record the app writes with the summary of a compaction. The flag is a short key at the edge of
    the record, so only its first and last 2 KB are searched: searching a whole megabyte-long line costs a pass over it
    for each of up to STALE_RUN_STOP lines."""
    for edge in (line[-_SUMMARY_EDGE:], line[:_SUMMARY_EDGE]):
        if _SUMMARY_KEY in edge and _RE_COMPACT_SUMMARY.search(edge):
            return True
    return False


class Horizon:
    """Where a backwards scan of a transcript ends: the oldest time (`limit`, an epoch) that still matters.

    `reads(line, ts)` says what to do with a raw line stamped `ts` (None when it has no stamp, which never ends a scan unless a stale run already stands, see below):
    'keep' it (inside the window, or unstamped), 'skip' it (older than the window but not yet proof that the scan left
    it, so it cannot be what the scan looks for) or 'stop' (STALE_RUN_STOP stale records, or STALE_RUN_MAX_BYTES of them,
    in a row: the window is over).
    """

    def __init__(self, limit):
        self.limit = limit
        self.run = 0
        self.run_bytes = 0

    def reads(self, line, ts):
        if ts is None:
            # No stamp: never proof that the scan left the window, but once stale records have been read it is still
            # more distance from the last record inside it, so its bytes count toward the byte cap (not the line count:
            # unstamped records are interleaved everywhere). Without this a long unstamped stretch after a stale record
            # is read to the end of the budget.
            if self.run:
                self.run_bytes += len(line)
                if self.run_bytes >= STALE_RUN_MAX_BYTES:
                    return 'stop'
            return 'keep'
        if ts >= self.limit:
            self.run = self.run_bytes = 0
            return 'keep'
        if is_compact_summary(line):
            return 'skip'   # stamped with the time of what it summarizes, not with the time it was written
        self.run += 1
        self.run_bytes += len(line)
        return 'stop' if self.run >= STALE_RUN_STOP or self.run_bytes >= STALE_RUN_MAX_BYTES else 'skip'


def last_proven_human_input(path, cutoff, with_text=False):
    """`last_human_input` counting only what is the developer's for certain: for what is granted on his word."""
    return last_human_input(path, cutoff, with_text, proven_human_input)


def last_human_input(path, cutoff, with_text=False, counts=human_input):
    """Epoch seconds of the newest record at or after `cutoff` that may be the developer's (see `human_input`), else None.

    With `with_text` it returns (epoch, text) instead: the text of that newest message ('' for an answered dialog).

    Reads the transcript backwards and stops once it is past the window (5 min of slack for records written out of
    order; see `Horizon` for what the compaction summary does to that), so a 50 MB transcript costs only the last few
    minutes of it. An AskUserQuestion that the developer answered counts too: its non-error tool_result is the proof.
    Raises TimeoutError past the budget.
    """
    deadline = time.monotonic() + question_scan.ASK_GATE_BUDGET_S
    seen, answered = 0, {}
    horizon = Horizon(cutoff - 300)
    for line in iter_lines_reverse(path):
        seen += len(line)
        if time.monotonic() > deadline or seen > question_scan.ASK_GATE_MAX_BYTES:
            raise TimeoutError('transcript scan over budget')
        stamp = _RE_TS.findall(line[-2048:]) or _RE_TS.findall(line)
        ts = util.parse_ts(stamp[-1].decode()) if stamp else None
        verdict = horizon.reads(line, ts)
        if verdict == 'stop':
            return None
        if verdict == 'skip' or ts is None:
            continue
        if b'tool_result' in line and b'"user"' in line:
            if b'"is_error":true' not in line:
                for tid in _RE_RESULT_ID.findall(line):
                    answered.setdefault(tid.decode(), ts)
            continue
        if b'AskUserQuestion' in line and b'"tool_use"' in line and answered:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            for item in transcripts.content_items(rec):
                if item.get('type') == 'tool_use' and item.get('name') == question_scan.ASK_TOOL and item.get('id') in answered \
                        and answered[item['id']] >= cutoff:
                    return (answered[item['id']], '') if with_text else answered[item['id']]
            continue
        if ts < cutoff or not (b'"user"' in line or b'queued_command' in line):
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and counts(rec):
            return (ts, human_text(rec)) if with_text else ts
    return None


def _typed(rec):
    """True when the app itself says that a person typed this record. What it writes in his place («[Request interrupted by
    user]», a brief) has no origin, and `human_input` cannot always tell it apart."""
    att = rec.get('attachment') if rec.get('type') == 'attachment' else None
    origin = (att if isinstance(att, dict) else rec).get('origin')
    return isinstance(origin, dict) and origin.get('kind') == 'human' or isinstance(att, dict) and att.get('humanTurn') is True


def typed_since(path, cutoff):
    """The texts of `typed_records`, newest first."""
    return [human_text(rec) for _, rec in typed_records(path, cutoff)]


def typed_records(path, cutoff):
    """(time, record) of what the developer typed in a transcript at or after `cutoff`, newest first: only what the app marks as
    typed, because it is taken as his words. The answers to dialogs are not among it. Reads backwards under the budget of
    `last_human_input` (TimeoutError past it)."""
    deadline = time.monotonic() + question_scan.ASK_GATE_BUDGET_S
    seen, horizon = 0, Horizon(cutoff - 300)
    for line in iter_lines_reverse(path):
        seen += len(line)
        if time.monotonic() > deadline or seen > question_scan.ASK_GATE_MAX_BYTES:
            raise TimeoutError('transcript scan over budget')
        stamp = _RE_TS.findall(line[-2048:]) or _RE_TS.findall(line)
        ts = util.parse_ts(stamp[-1].decode()) if stamp else None
        verdict = horizon.reads(line, ts)
        if verdict == 'stop':
            break
        if verdict == 'skip' or ts is None or ts < cutoff or not (b'"user"' in line or b'queued_command' in line):
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and human_input(rec) and _typed(rec):
            yield ts, rec


def last_dialog_answer(path, cutoff):
    """Epoch seconds of the newest AskUserQuestion at or after `cutoff` that the developer answered, else None.

    Unlike `last_human_input`, a typed message newer than the dialog does not hide it: this is what the optional
    dialog-presence window needs (`dialog_presence_min`). The proof is the same: a tool_result that is not an error
    (a dialog a hook denied or the developer dismissed leaves an error result). The answer time is the time of that
    result. Reads backwards under the same budget (TimeoutError past it) and, because the dialog may have been open for
    a while before its answer, goes a quarter of an hour past the cutoff to find the matching tool_use.
    """
    deadline = time.monotonic() + question_scan.ASK_GATE_BUDGET_S
    seen, answered = 0, {}
    horizon = Horizon(cutoff - 900)
    for line in iter_lines_reverse(path):
        seen += len(line)
        if time.monotonic() > deadline or seen > question_scan.ASK_GATE_MAX_BYTES:
            raise TimeoutError('transcript scan over budget')
        stamp = _RE_TS.findall(line[-2048:]) or _RE_TS.findall(line)
        ts = util.parse_ts(stamp[-1].decode()) if stamp else None
        verdict = horizon.reads(line, ts)
        if verdict == 'stop':
            return None
        if verdict == 'skip' or ts is None:
            continue
        if b'tool_result' in line and b'"user"' in line:
            if b'"is_error":true' not in line and b'"is_error": true' not in line and ts >= cutoff:
                for tid in _RE_RESULT_ID.findall(line):
                    answered.setdefault(tid.decode(), ts)
            continue
        if b'AskUserQuestion' in line and b'"tool_use"' in line and answered:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            found = [answered[item['id']] for item in transcripts.content_items(rec)
                     if item.get('type') == 'tool_use' and item.get('name') == question_scan.ASK_TOOL
                     and item.get('id') in answered]
            if found:
                return max(found)
    return None
