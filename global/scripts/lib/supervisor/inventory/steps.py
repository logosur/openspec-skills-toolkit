"""What a step and a product are, read from a transcript (design D4). One function, for every reader.

A turn is what follows the last answer that closed one. A step is an order that is not a wait and that the open turn had
not given. A product is a commit, a test or build that ended, a helper that delivered, or the first change of a file
since the last commit. The start of a turn is no product here: who counts it says so (`Turn.started_at`).

Public: `read(path, now)` -> Turn, or None when the transcript cannot be read.

A supervisor's turn can hold a thousand commands and understanding one costs: `last_step` and `last_product` look from
the newest back and stop at the first, and the whole lists are only worked out when asked for."""
import hashlib
import json
import os
import re
from dataclasses import dataclass, field

from .. import human_turns, stalls, transcripts, util

MAX_BYTES = 16 * 1024 * 1024
CHUNK = 64 * 1024
CHANGERS = ('Write', 'Edit', 'MultiEdit', 'NotebookEdit')
FINISHED = ('end_turn', 'stop_sequence', 'max_tokens')
COMMIT = re.compile(r'(?:^|&&|\|\||;|\n)\s*git(?:\s+-[Cc]\s+(?:"[^"]*"|\'[^\']*\'|\S+))*\s+commit(?![\w-])')
TOOL_USE_ID = re.compile(r'<tool-use-id>\s*(\w+)\s*</tool-use-id>')


@dataclass
class Step:
    at: float
    kind: str              # the name of the tool
    command: str = ''      # the command of a shell order


@dataclass
class Order:
    """An order without a result."""
    at: float
    kind: str
    command: str
    id: str
    wait: bool


@dataclass
class Product:
    at: float
    kind: str              # commit | test | build | helper | change
    path: str = ''


@dataclass
class Turn:
    open: bool
    started_at: float = None       # None when the start is older than what was read
    ended_at: float = None         # when it is over
    last_at: float = None          # the newest record of the conversation
    pending: list = field(default_factory=list)
    last_order: Order = None       # the newest order, with or without a result
    api_error: tuple = None        # (at, error, text) when it ended on one
    first_given: list = field(default_factory=list)   # [(Step, args, took)] of orders not given before, oldest first
    again: list = field(default_factory=list)         # [(at, tool, args, took)] of the ones that had been
    plain: list = field(default_factory=list)         # the products that need no reading of a command
    commands: list = field(default_factory=list)      # [(done, command)] that may be a test or a build

    @property
    def steps(self):
        return [step for step, args, took in self.first_given if not _is_wait(step.kind, args, took)]

    @property
    def last_step(self):
        return next((step for step, args, took in reversed(self.first_given)
                     if not _is_wait(step.kind, args, took)), None)

    @property
    def repeats(self):
        """Orders since the last step that the turn had already given."""
        step = self.last_step
        return sum(1 for at, name, args, took in self.again
                   if at >= (step.at if step else 0) and not _is_wait(name, args, took))

    @property
    def products(self):
        found = (_built(at, command) for at, command in self.commands)
        return sorted(self.plain + [p for p in found if p], key=lambda p: p.at)

    @property
    def last_product(self):
        best = self.plain[-1] if self.plain else None
        for at, command in reversed(self.commands):
            if best and at <= best.at:
                break
            found = _built(at, command)
            if found:
                return found
        return best


def _is_wait(name, args, took):
    return stalls.kind_of(name, args, took)[0] == 'wait'


def _built(at, command):
    kind = _heavy(command)
    if kind is None:
        return None
    return Product(at, 'build' if kind in ('render', 'build', 'npm') else 'test')


def read(path, now, whole_closed=True):
    """The last turn of a transcript, open or closed. With `whole_closed` False a closed turn is not read back: only
    its end. A transcript without conversation is a closed turn without dates; None when the file cannot be read."""
    try:
        records, is_open, complete = _last_turn(path, whole_closed)
    except OSError:
        return None
    if records is None:
        return Turn(open=False)
    turn = Turn(open=is_open)
    turn.last_at = records[-1]['_ts']
    if complete:
        turn.started_at = records[0]['_ts']
    if not is_open:
        turn.ended_at = turn.last_at
        _note_error(turn, records[-1])
        if not whole_closed:
            turn.started_at = None
            return turn
    _walk(turn, records, now)
    return turn


# ---------------------------------------------------------------- the records of the last turn

def _last_turn(path, whole_closed):
    """(records oldest first, whether the turn is open, whether its start was reached); (None, ..) without any."""
    if not os.path.isfile(path) or not os.access(path, os.R_OK):
        raise OSError(path)
    helper = os.path.basename(os.path.dirname(path)) == 'subagents'     # all its records are a side chain
    out, is_open, seen, complete = [], None, 0, True
    for line in human_turns.iter_lines_reverse(path, CHUNK):
        seen += len(line)
        if seen > MAX_BYTES:
            complete = False
            break
        rec = _record(line)
        if rec is None or (rec.get('isSidechain') and not helper):
            continue
        newer = out[-1] if out else None
        if is_open is None:
            is_open = not _closes(rec)
            out.append(rec)
            if not is_open and not whole_closed:
                break
            continue
        if _closes(rec) and not _is_feedback(newer):
            break                                   # the end of the turn before
        out.append(rec)
    if is_open is None:
        return None, False, False
    out.reverse()
    return out, is_open, complete


def _record(line):
    """A record of the conversation, or None for everything else: bookkeeping, local commands, summaries."""
    if b'"assistant"' not in line and b'"user"' not in line and b'queue' not in line:
        return None
    if line.startswith(b'{"type":"api-request'):
        return None
    try:
        rec = json.loads(line)
    except ValueError:
        return None
    if not isinstance(rec, dict) or rec.get('type') not in ('assistant', 'user') or rec.get('isCompactSummary'):
        return None
    if rec['type'] == 'user' and '__orphan_summary__' in _text(rec):
        return None          # told when a process comes back: what its dead one left behind is not a turn
    ts = util.parse_ts(rec.get('timestamp'))
    if ts is None:
        return None
    rec['_ts'] = ts
    if rec['type'] == 'user' and _text(rec).startswith(('<local-command', '<command-name>')):
        return None          # /model, /compact and the like: nothing answers them
    return rec


def _text(rec):
    content = (rec.get('message') or {}).get('content')
    if isinstance(content, str):
        return content
    return ' '.join(str(i.get('text') or '') for i in transcripts.content_items(rec) if i.get('type') == 'text')


def _closes(rec):
    """Whether nothing is expected after this record."""
    if rec['type'] == 'user':
        return _text(rec).startswith('[Request interrupted')
    if rec.get('isApiErrorMessage'):
        return True
    if transcripts.has_item(rec, 'tool_use'):
        return False
    reason = (rec.get('message') or {}).get('stop_reason')
    return reason in FINISHED or (reason is None and transcripts.has_item(rec, 'text'))


def _is_feedback(rec):
    return bool(rec) and rec['type'] == 'user' and bool(rec.get('isMeta')) and _text(rec).startswith('Stop hook feedback')


def _note_error(turn, last):
    if last.get('isApiErrorMessage'):
        turn.api_error = (last['_ts'], str(last.get('error') or ''), util.clip(_text(last), 160))


# ---------------------------------------------------------------- orders, steps and products

def _walk(turn, records, now):
    results, notices, calls = {}, {}, []
    for rec in records:
        if rec['type'] == 'assistant':
            calls.extend((rec['_ts'], i) for i in transcripts.content_items(rec) if i.get('type') == 'tool_use')
            continue
        for item in transcripts.content_items(rec):
            if item.get('type') == 'tool_result':
                results.setdefault(item.get('tool_use_id'), (rec['_ts'], item))
        text = _text(rec)
        if '<task-notification>' in text:
            found = TOOL_USE_ID.search(text)
            if found:
                notices.setdefault(found.group(1), (rec['_ts'], text))
    given, changed = set(), set()
    for at, item in calls:
        name = str(item.get('name') or '')
        args = item.get('input') if isinstance(item.get('input'), dict) else {}
        use = item.get('id')
        end, raw = results.get(use, (None, None))
        took = (end or now) - at
        shell = args.get('command') if name == 'Bash' else ''
        shell = shell if isinstance(shell, str) else ''
        turn.last_order = Order(at, name, shell, str(use), False)
        if end is None:
            turn.pending.append(turn.last_order)
        digest = _digest(name, args)
        if digest in given:
            turn.again.append((at, name, args, took))
        else:
            given.add(digest)
            turn.first_given.append((Step(end or at, name, shell), args, took))
        product = _product(name, args, shell, end, raw, notices.get(use))
        if product is None:
            continue
        if product.kind is None:
            turn.commands.append((product.at, shell))
            continue
        if product.kind == 'commit':
            changed.clear()
        elif product.kind == 'change':
            if product.path in changed:
                continue
            changed.add(product.path)
        turn.plain.append(product)
    turn.first_given.sort(key=lambda row: row[0].at)
    turn.plain.sort(key=lambda p: p.at)
    turn.commands.sort(key=lambda row: row[0])
    for order in turn.pending + [turn.last_order] * bool(turn.last_order):
        order.wait = _is_wait(order.kind, {'command': order.command} if order.kind == 'Bash' else {}, now - order.at)


def _digest(name, args):
    """What makes two orders the same one. The words a shell order is described with are not part of it."""
    if name == 'Bash':
        args = {'command': args.get('command'), 'run_in_background': bool(args.get('run_in_background'))}
    return hashlib.sha256(json.dumps([name, args], sort_keys=True, default=str).encode()).hexdigest()


def _product(name, args, shell, end, raw, notice):
    """The product an order left, or None; with no `kind`, a command that is one if it is a test or a build. Nothing
    refused, unfinished or failed to start is one."""
    if end is None:
        return None
    result = stalls.result_of(raw)
    if result['refused']:
        return None
    done, code = end, result['code']
    if result['background'] or args.get('run_in_background'):
        if notice is None:
            return None
        done, found = notice[0], stalls.EXIT_CODE.search(notice[1])
        code = int(found.group(1)) if found else None
    if code in stalls.QUEUE_EXITS:
        return None
    failed = bool(raw.get('is_error'))
    if name in CHANGERS:
        return None if failed else Product(done, 'change', str(args.get('file_path') or args.get('notebook_path') or ''))
    if name in stalls.AGENT_TOOLS:
        return None if failed else Product(done, 'helper')
    if not shell:
        return None
    if COMMIT.search(shell):
        return None if failed else Product(done, 'commit')
    return Product(done, None)


_HEAVY = {}
# What a test or a build is called by. Reading a command with the classifier costs milliseconds and a turn can hold a
# thousand of them, so one that names none of these is neither.
RUNNERS = re.compile(r'test|e2e|\bci\b|check|smoke|gate|build|playwright|maestro|jest|npm|pnpm|yarn|emulator|avd|whisper'
                     r'|torch|accelerate|ffmpeg|remotion|video|render|gradle|assemble|bundle|heavy-job|xargs|parallel'
                     r'|\.sh\b|\.py\b', re.I)


def _heavy(command):
    """The kind `heavy-job classify` gives a command, None for a light one or without the classifier."""
    if not RUNNERS.search(command):
        return None
    if command not in _HEAVY:
        try:
            from heavy_job_classifier import classify_command   # scripts/lib: settings puts it on the path
            found = classify_command(command)
            _HEAVY[command] = found[0] if found else None
        except Exception:
            _HEAVY[command] = None
    return _HEAVY[command]
