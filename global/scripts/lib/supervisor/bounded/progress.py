"""When something last advanced (R4 to R4d): a counter of a file above its last one, a new result of a test that executes, or news in
what a thread writes, runs or reads. Each measure is a table that its caller keeps, filled from where the last look
stopped. Times are kept as they are and hashes as negative numbers, so that a clock that goes back moves only the times."""
import json
import os
import re
import zlib

from .. import stalls, util
from . import goals, programs

OUTPUT_BYTES = 256 << 10
TRANSCRIPT_BYTES = 8 << 20
BEFORE_S = 60                   # the start of a task is known to the minute
KEPT = 4000                     # lines remembered of each thread
ORDERS = 200
LABELS = 200                    # counters remembered of each file
SAME = 3                        # from the third time, the same result or the same error is a repetition
BACK_S = 15 * 60                # an error that does not come back in this time is over
COUNTER = re.compile(r'(?<![\d/.])(\d{1,7})\s*(?:/|of|de)\s*(\d{1,7})(?![\d/])|(?<![\d.])(\d{1,3}(?:\.\d+)?)\s?%')
WAITING = re.compile(r'\b(?:retry(?:ing)?|attempts?|timed? ?out|waiting|refused|denied|reint\w*|esper\w+|queued?|pending|'
                     r'pendientes?|not (?:yet|ready|found)|no such|in[ _]progress|en (?:curso|cola)|cola|puesto|position|'
                     r'todav[ií]a|a[uú]n no|unavailable|does not exist|no existe)\b', re.I)
FAILING = re.compile(r'error|exception|traceback|\bfail(?:ed|ure|s)?\b|\bfatal\b|\bfall[oó]\b', re.I)
RESULT = re.compile(r'\b(?:pass(?:ed|es)?|ok|fail(?:ed)?|success\w*|compiled|built)\b|[✓✔✗✘]', re.I)
NOTES = re.compile(r'^\S*(?:supervisor-lock|vault-search|ask-queue|cloud-tests|heavy-job["\']?\s+(?!run\b|hold\b))')
NUMBER = re.compile(r'\d[\d:.,]*')
IDENTIFIER = re.compile(r'\b(?=[0-9a-f-]*\d)[0-9a-f]{7,}(?:-[0-9a-f]{4,})*\b', re.I)
PATH = re.compile(r'(?<![\w/])(?:~|\.{1,2})?/?(?:[\w.@+-]+/)+[\w.@+-]*|(?<![\w/])/[\w.@+-]+')
WORD = re.compile(r'[^\W\d_]{2,}')
TICKED = re.compile(r'^\s*[-*] \[x\]', re.M | re.I)


def mark_of(text):
    """A number for a text, below zero: never to be taken for a time."""
    return -1 - zlib.crc32(text.encode('utf-8', 'replace'))


def clean(line):
    """A line without what changes alone: numbers, times, paths and identifiers."""
    line = NUMBER.sub('#', IDENTIFIER.sub('#', PATH.sub('/', line)))
    return re.sub(r'\s+', ' ', line).strip().lower()


def news(table, text, order='', plain=False, key='lines'):
    """True when a text has a line that this thread had not seen. Lines that come in the order itself, and, unless
    `plain` (what is written or read), those of an error or of a wait are not news. Every line is remembered."""
    asked, found = clean(order), False
    known = table.setdefault(key, [])
    seen = set(known)
    for raw in text.splitlines():
        line = clean(raw)
        if not WORD.search(line):
            continue
        mark = mark_of(line)
        if mark in seen:
            continue
        seen.add(mark)
        known.append(mark)
        if line in asked or not plain and (WAITING.search(raw) or FAILING.search(raw)):
            continue
        found = True
    del known[:-KEPT]
    return found


def errors(text):
    """The mark of the set of error lines of a result, or None without one."""
    lines = {clean(line) for line in text.splitlines() if FAILING.search(line)}
    lines = {line for line in lines if WORD.search(re.sub(r'\b(?:exit|code|error|traceback)\b', '', line))} or lines
    if not lines:
        last = [clean(line) for line in text.splitlines() if WORD.search(line) and not stalls.EXIT_CODE.match(line.strip())]
        lines = set(last[-1:])
    return mark_of('\n'.join(sorted(lines))) if lines else None


def advance(seen, at, product=False):
    """Something advanced. While something repeats it only waits its turn: it counts when the repetition ends."""
    seen['measured'] = True
    where = seen['loop']['held'] if seen.get('loop') else seen
    for key, moved in (('advanced', True), ('product', product)):
        if moved:
            where[key] = max(at, where.get(key) or 0)


# ---------------------------------------------------------------- what a command says

def writing(pids, snap):
    """The files the processes of a task hold open to write to them."""
    paths = set()
    for pid in pids:
        base = os.path.join(snap.root, str(pid))
        try:
            names = os.listdir(os.path.join(base, 'fd'))
        except OSError:
            continue
        for name in names:
            try:
                target = os.readlink(os.path.join(base, 'fd', name))
                if not (target.startswith('/') and os.path.isfile(target)):
                    continue
                with open(os.path.join(base, 'fdinfo', name)) as fh:
                    flags = re.search(r'^flags:\s*([0-7]+)', fh.read(), re.M)
            except OSError:
                continue
            if flags and int(flags[1], 8) & 3:
                paths.add(os.path.realpath(target))
    return paths


def output(seen, paths, now, test=False, start=0, own=None):
    """Read what the files of a task gained. `own` is the file of its output, where all is of the task. In another one that it
    holds open, what was there at the first look may be of before: it is where its counters begin, and only when the file was
    written after `start` also something that the task did."""
    offsets, own = seen.setdefault('pos', {}), own and os.path.realpath(own)
    for path in sorted({os.path.realpath(p) for p in paths}):
        try:
            stat = os.stat(path)
            at = offsets.get(path, 0)
            again = stat.st_size < at
            at = 0 if again else max(at, stat.st_size - OUTPUT_BYTES)
            if stat.st_size == at:
                continue
            with open(path, 'rb') as fh:
                fh.seek(at)
                data = fh.read(stat.st_size - at)
        except OSError:
            continue
        text, when = data.decode('utf-8', 'replace'), min(now, stat.st_mtime)
        if path in offsets or path == own:
            said(seen, text, when, test, path, again)
        else:
            held(seen, text, when, test, path, stat.st_mtime >= start - BEFORE_S)
        offsets[path] = stat.st_size


def read_lines(text, test):
    """({label: its counters, in order}, [the lines with the result of a test]) of what a file says. The label of a counter is what
    the line says around it, and its total."""
    counters, results = {}, []
    for line in re.split(r'[\r\n]+', text):
        line = line.strip()
        if not line or WAITING.search(line):
            continue
        counted = COUNTER.search(line)
        if counted:
            label = mark_of(f'{clean(line[:counted.start()])} {counted[2] or "%"} {clean(line[counted.end():])}')
            counters.setdefault(str(label), []).append([float(counted[1] or counted[3]), counted[2] or '%'])
        elif test and RESULT.search(line):
            results.append(line)
    return counters, results


def remember(seen, path, counters):
    """The last counter of each label of a file, and those that the last look read."""
    known = seen.setdefault('counts', {}).setdefault(path, {})
    for label, values in counters.items():
        known.pop(label, None)
        known[label] = values[-1]
    seen['counts'][path] = dict(list(known.items())[-LABELS:])
    if counters:
        seen.setdefault('latest', {})[path] = [values[-1] for values in counters.values()][-LABELS:]


def held(seen, text, at, test, path, written):
    """The first look at a file that was there before. Its results are not remembered: the task may write the same ones."""
    counters, results = read_lines(text, test)
    remember(seen, path, counters)
    if written and (counters or results):
        advance(seen, at)


def said(seen, text, at, test=False, path='', again=False):
    """What a file gained since the last look: a counter with another number than the last one of its label, or the result of a test
    while one executes. A label that is new says something only with a number that the last look did not read: the same counter
    with other words is not progress. Of a file that was written `again` from its beginning only the last numbers count."""
    counters, results = read_lines(text, test)
    known, latest = (seen.get('counts') or {}).get(path) or {}, (seen.get('latest') or {}).get(path) or []
    for label, values in counters.items():
        values = values[-1:] if again else values
        if values[0] != known[label] if label in known else values[0] not in latest:
            advance(seen, at)
        elif any(a != b for a, b in zip(values, values[1:])):
            advance(seen, at)
    remember(seen, path, counters)
    known = seen.get('results', [])
    fresh_ones = list(dict.fromkeys(m for m in map(mark_of, results) if m not in known))
    if fresh_ones:
        seen['results'] = (known + fresh_ones)[-KEPT:]
        advance(seen, at)


def ended_with_news(seen, text, command):
    """True when the output that a command left says something that its goal had not said."""
    return news(seen, text, command)


# ---------------------------------------------------------------- what a thread does

def thread(seen, path, now):
    """What a session or a helper produced or read since the last look."""
    follow(seen, appended(seen, path), now)


def follow(seen, records, now):
    for record in records:
        at = util.parse_ts(record.get('timestamp'))
        content = (record.get('message') or {}).get('content')
        if at is None or at > now or not isinstance(content, list):
            continue
        for item in content:
            if not isinstance(item, dict):
                continue
            if item.get('type') == 'tool_use':
                seen.setdefault('open', {})[item.get('id')] = [item.get('name'), item.get('input') or {}, at]
            elif item.get('type') == 'tool_result' and item.get('tool_use_id') in seen.get('open', {}):
                ended(seen, *seen['open'].pop(item['tool_use_id']), item, at)


def appended(seen, path):
    """The whole records a transcript gained since the last look."""
    size = os.path.getsize(path)
    start = seen.get('at', max(0, size - TRANSCRIPT_BYTES))
    start = 0 if size < start else start
    with open(path, 'rb') as fh:
        fh.seek(start)
        data = fh.read(size - start)
    whole = data[:data.rfind(b'\n') + 1]
    seen['at'] = start + len(whole)
    records = []
    for line in whole.split(b'\n'):
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            records.append(record)
    return records


def text_of(content):
    if isinstance(content, str):
        return content
    return '\n'.join(str(c.get('text') or '') for c in content or [] if isinstance(c, dict))


def writes(name, args):
    """What a call that writes puts in its file."""
    parts = [args.get(k) for k in ('content', 'new_string', 'new_source')]
    parts += [e.get('new_string') for e in args.get('edits') or [] if isinstance(e, dict)]
    return '\n'.join(p for p in parts if isinstance(p, str))


def ended(seen, name, args, started, item, at):
    """A call of a thread that got its result."""
    result, text = stalls.result_of(item), text_of(item.get('content'))
    if name in stalls.WRITERS:
        if not result['error'] and news(seen, writes(name, args), plain=True):
            fresh(seen)
            advance(seen, at, product=True)
            if TICKED.search(writes(name, args)):
                seen['result'] = at
    elif name == 'Bash' and isinstance(args.get('command'), str):
        command = args['command']
        if NOTES.match(command) or result['background'] or result['refused'] or result['code'] in stalls.QUEUE_EXITS:
            return
        ran(seen, command, text, result['error'], stalls.kind_of(name, args, at - started)[0], at)
    elif name not in stalls.AGENT_TOOLS and name not in stalls.WAIT_TOOLS and not result['error']:
        if news(seen, text, json.dumps(args, ensure_ascii=False), plain=name == 'Read'):
            fresh(seen)
            advance(seen, at)


def fresh(seen):
    """There is news: the same result of an order may be news again, and a loop of results is over. The same error is
    not."""
    for order in seen.get('orders', {}).values():
        if not order[2]:
            order[1] = 0
    if (seen.get('loop') or {}).get('kind') == 'result':
        over(seen)


def over(seen):
    """The repetition ended: what was produced since it began counts."""
    held = seen.pop('loop')['held']
    for key, at in held.items():
        seen[key] = max(at, seen.get(key) or 0)


def settle(seen, now):
    """A loop of errors is over when the error does not come back."""
    loop = seen.get('loop')
    if loop and loop['kind'] == 'error' and now - loop['last'] >= BACK_S:
        over(seen)


def ran(seen, command, text, error, kind, at):
    """An order that ended. `orders`: order -> [result, times running, is an error]."""
    settle(seen, at)
    orders, order = seen.setdefault('orders', {}), goals.alike(command)
    if error:
        again(seen, command, order, text, at)
    elif (seen.get('loop') or {}).get('order') == order and seen['loop']['kind'] == 'error':
        over(seen)
    told = not error and news(seen, text, command)
    if told:
        fresh(seen)
    mark, last = mark_of(clean(text)), orders.pop(order, None)
    times = last[1] + 1 if last and last[0] == mark else 1
    orders[order] = [mark, times, bool(error)]
    while len(orders) > ORDERS:
        del orders[next(iter(orders))]
    if not error and times >= SAME and not seen.get('loop'):
        seen['loop'] = {'kind': 'result', 'order': order, 'last': at, 'held': {}, 'times': times, 'command': util.clip(command, 60)}
    elif not error and times >= SAME and seen['loop'].get('order') == order:
        seen['loop'].update(times=times, last=at)
    if told:
        advance(seen, at, product=kind not in ('read', 'wait'))
        if re.search(r'\bgit\b[^|;&]*\scommit\b', command) or programs.is_test(programs.simple(command) or []):
            seen['result'] = at


def again(seen, command, order, text, at):
    """The same set of error lines, whatever the order that gives it."""
    mark = errors(text)
    if mark is None:
        return
    table = seen.setdefault('errors', {})
    times, last = table.pop(str(mark), [0, 0])
    times = times + 1 if at - last < BACK_S * 4 else 1
    table[str(mark)] = [times, at]
    while len(table) > ORDERS:
        del table[next(iter(table))]
    loop = seen.get('loop')
    if loop and loop.get('error') == mark:
        loop.update(times=times, last=at, order=order, command=util.clip(command, 60))
    elif times >= SAME and not loop:
        seen['loop'] = {'kind': 'error', 'error': mark, 'order': order, 'last': at, 'held': {}, 'times': times,
                        'command': util.clip(command, 60)}


def stuck(seen):
    """What the thread repeats, in words, or ''."""
    loop = seen.get('loop')
    if not loop:
        return ''
    what = f'el mismo error {loop["times"]} veces' if loop['kind'] == 'error' \
        else f'repite {loop["times"]} veces la misma orden con el mismo resultado'
    return f'posible bucle: {what} («{loop["command"]}»)'
