"""When something last advanced: what a command printed or wrote, and what a thread produced or read (R4, R4b). Each
measure is a table its caller keeps; it is filled from where the last look stopped."""
import json
import os
import re
import zlib

from .. import stalls, util
from . import goals

OUTPUT_BYTES = 256 << 10
TRANSCRIPT_BYTES = 8 << 20
KEPT = 400                      # lines and contents remembered
SAME = 3                        # from the third time running that an order gives the same, nothing counts
COUNTER = re.compile(r'(?<![\d/.])(\d{1,7})\s*(?:/|of|de)\s*(\d{1,7})(?![\d/])|(?<![\d.])(\d{1,3}(?:\.\d+)?)\s?%')
WAITING = re.compile(r'\b(?:retry(?:ing)?|attempt|timed? ?out|waiting|refused|denied|reintent\w*|esperando|queued?'
                     r'|cola|puesto|position)\b', re.I)
FAILING = re.compile(r'\b(?:error|fail(?:ed|ure)?)\b', re.I)
NOTES = re.compile(r'^\S*(?:supervisor-lock|vault-search|ask-queue|cloud-tests|heavy-job["\']?\s+(?!run\b|hold\b))')


def mark_of(text):
    return zlib.crc32(text.encode('utf-8', 'replace'))


def fresh(seen, key, mark):
    """True the first time `mark` is seen under `key`."""
    known = seen.setdefault(key, [])
    if mark in known:
        return False
    seen[key] = (known + [mark])[-KEPT:]
    return True


def advance(seen, at, solid=True, product=False):
    for key, moved in (('advanced', True), ('solid', solid), ('product', product)):
        if moved:
            seen[key] = max(at, seen.get(key) or 0)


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


def output(seen, paths, now):
    """A line not seen before once its numbers are taken out, or a counter higher than ever. New words alone are
    progress of a weaker kind (`advanced`, not `solid`)."""
    offsets = seen.setdefault('pos', {})
    for path in sorted({os.path.realpath(p) for p in paths}):
        try:
            stat = os.stat(path)
            start = offsets.get(path, 0)
            start = 0 if stat.st_size < start else max(start, stat.st_size - OUTPUT_BYTES)
            if stat.st_size == start:
                continue
            with open(path, 'rb') as fh:
                fh.seek(start)
                data = fh.read(stat.st_size - start)
        except OSError:
            continue
        offsets[path] = stat.st_size
        at = min(now, stat.st_mtime)
        for line in re.split(r'[\r\n]+', data.decode('utf-8', 'replace')):
            take(seen, line.strip(), at)


def take(seen, line, at):
    if not line:
        return
    seen['measured'] = True
    if WAITING.search(line):
        return
    counted = COUNTER.search(line)
    if counted:
        counts, total = seen.setdefault('counts', {}), counted[2] or '%'
        value = float(counted[1] or counted[3])
        if value > counts.get(total, -1):
            counts[total] = value
            advance(seen, at)
    elif not FAILING.search(line) and fresh(seen, 'lines', mark_of(goals.alike(line))):
        advance(seen, at, solid=False)


# ---------------------------------------------------------------- what a thread does

def thread(seen, path, now):
    """What a session or a helper produced or read: new content written, an order that did work and ended, something
    read for the first time. `loop` says what it repeats, from the third time running."""
    for record in appended(seen, path):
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
    try:
        size = os.path.getsize(path)
        start = seen.get('at', max(0, size - TRANSCRIPT_BYTES))
        start = 0 if size < start else start
        with open(path, 'rb') as fh:
            fh.seek(start)
            data = fh.read(size - start)
    except OSError:
        return []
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


def ended(seen, name, args, started, item, at):
    result = stalls.result_of(item)
    if result['refused']:
        return
    content = item.get('content')
    text = content if isinstance(content, str) else json.dumps(content)
    if name in stalls.WRITERS:
        if not result['error']:
            written(seen, mark_of(json.dumps(args, sort_keys=True)), at)
    elif name == 'Bash' and isinstance(args.get('command'), str):
        command = args['command']
        if NOTES.match(command) or result['background'] or result['code'] in stalls.QUEUE_EXITS:
            return
        kind = stalls.kind_of(name, args, at - started)[0]
        if kind != 'wait':
            ran(seen, command, text, result['error'], kind == 'read', at)
    elif name == 'Read' and not result['error'] and not seen.get('stuck'):
        if fresh(seen, 'read', mark_of(f'{args.get("file_path")}:{args.get("offset")}')):
            advance(seen, at)


def written(seen, mark, at):
    """Something was written. When it is new, the same result of an order may be news again; the same error is not."""
    if not fresh(seen, 'written', mark):
        return
    for order in seen.get('orders', {}).values():
        if not order[2]:
            order[1] = 0
    note_loop(seen)
    if not seen.get('stuck'):
        advance(seen, at, product=True)


def ran(seen, command, text, error, reads, at):
    """An order that ended. `orders`: order -> [result, times running, is an error]."""
    orders = seen.setdefault('orders', {})
    order, mark = goals.alike(command), mark_of(re.sub(r'\d+', '#', text))
    last = orders.get(order)
    times = last[1] + 1 if last and last[0] == mark else 1
    orders[order] = [mark, times, bool(error)]
    note_loop(seen, command)
    if seen.get('stuck'):
        return
    if not reads:
        advance(seen, at, product=True)
    elif fresh(seen, 'read', mark_of(command + re.sub(r'\d+', '#', text))):
        advance(seen, at)


def note_loop(seen, command=''):
    orders = seen.get('orders', {})
    if not any(order[1] >= SAME for order in orders.values()):
        seen.pop('stuck', None)
        return
    mine = orders.get(goals.alike(command)) if command else None
    if mine and mine[1] >= SAME:
        what = f'el mismo error {mine[1]} veces' if mine[2] else f'repite {mine[1]} veces la misma orden, o casi'
        seen['stuck'] = f'posible bucle: {what} («{util.clip(command, 60)}»)'
