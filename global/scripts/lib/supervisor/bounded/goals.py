"""Which work is the same, its tries and how it ended. The ledger of a project is a table by goal (design D1)."""
import contextlib
import hashlib
import io
import json
import os
import re
import shlex
import statistics

from .. import human_turns, projects, settings, stalls, transcripts, util, waits

KEPT = 10                       # ends and durations kept for each goal
DURATIONS_S = 30 * 86400
MANY_RUNS = 3                   # fewer good runs than this tell no usual duration
SAME_MOMENT_S = 60              # the notice of a kill may be written after its relaunch
QUEUE = re.compile(r'^\S*heavy-job["\']?\s+(?:run|hold)\b.*?\s--\s+', re.S)
WRAPPER = re.compile(r'^(?:(?:timeout|nice|nohup|setsid|env|stdbuf)\s+(?:-\S+\s+)*(?:\d+[smhd]?\s+)?|\w+=\S*\s+)')
REDIRECT = re.compile(r'(?:\d|&)?>{1,2}\s*(?:&\d|[^\s;&|]+)')
FILTER = re.compile(r'\|\s*(?:tail|head|tee|grep|cat|sed|awk|sort|uniq|wc)\b[^|;&]*')
IDENTIFIER = re.compile(r'^(?:\d+[smhd]?|[0-9a-f]{7,}|[0-9a-f]{8}(?:-[0-9a-f]{4,})+)$', re.I)
CD = re.compile(r'\s*cd\s+("[^"]*"|\'[^\']*\'|[^\s;&|]+)\s*(?:&&|;|\n)')
KILLED = stalls.QUEUE_EXITS + (124,)
NOTICE_BYTES = 4 << 20
_KEYS = {}


def key_of(cwd):
    """The key of the project of a folder; a folder outside any repository gets one of its own."""
    path = os.path.realpath(cwd or '.')
    if path not in _KEYS:
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                _KEYS[path] = projects.resolve(path)['key']
        except SystemExit:
            _KEYS[path] = 'folder-' + hashlib.sha1(path.encode()).hexdigest()[:12]
    return _KEYS[path]


def worktree(cwd, command=''):
    """The checkout a command runs in: the root of the worktree of its folder, or the folder itself."""
    moved = CD.match(command or '')
    into = os.path.expanduser(moved[1].strip('"\'')) if moved else '.'
    path = at = os.path.realpath(os.path.join(cwd or '.', into))
    while at != os.path.dirname(at):
        if os.path.exists(os.path.join(at, '.git')):
            return at
        at = os.path.dirname(at)
    return path


def alike(text):
    """A command, an error or an order without what changes from one try to the next: numbers, ids, blanks."""
    text = re.sub(r'\b[0-9a-f]{7,}\b|\d+', '#', stalls.LEAD.sub('', text) or text)
    return re.sub(r'\s+', ' ', text).strip()[:200]


def plain(command):
    """A command without its wrappers, options, numbers, identifiers and redirections."""
    text = (command or '').strip()
    text = QUEUE.sub('', (stalls.LEAD.sub('', text) or text).strip())
    while WRAPPER.match(text):
        text = WRAPPER.sub('', text, count=1)
    text = FILTER.sub('', REDIRECT.sub('', text))
    try:
        lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        words = list(lexer)
    except ValueError:
        words = text.split()
    return ' '.join(w for w in words if not w.startswith('-') and not IDENTIFIER.match(w))[:300]


def goal_of(task):
    """The identity of a piece of work inside one worktree: what a wait waits for, the title of a helper, or the
    command without what changes from one try to the next (R1b)."""
    if task['type'] == 'agent':
        return f'{worktree(task["cwd"])} agent {alike(task["title"])}'
    command = task.get('work') or task['command']
    wait = waits.parse_wait(command)
    targets = sorted(wait['jobs'] + wait['runs']) if wait else []
    return f'{worktree(task["cwd"], command)} {"wait " + " ".join(targets) if targets else plain(command)}'


# ---------------------------------------------------------------- the ledger of the goals

def entry(table, goal):
    """`clock` follows what was really answered, and `shadow` the rule while it is only recorded (R16)."""
    found = table.setdefault(goal, {})
    for name, empty in (('cuts', []), ('durations', []), ('ends', []), ('clock', {}), ('shadow', {}), ('case', None)):
        found.setdefault(name, empty)
    return found


def same_order(table, goal, order, session, now):
    """The goal of a helper that got the order of one its session lost a moment ago, or `goal`."""
    if goal in table or not order:
        return goal
    recent = now - settings.TASK_REVIEW_MIN * 60
    return next((g for g, e in table.items() if e.get('order') == order
                 and any(c['session'] == session and c['end'] >= recent for c in e['cuts'])), goal)


def earlier(found, start):
    """The tries of a goal that were cut before the one that started at `start`; two copies at once do not add up."""
    return [c for c in found['cuts'] if c['end'] <= start + SAME_MOMENT_S]


def tries(found, start):
    """Which try of its goal the one that started at `start` is. A cut of the environment is not a try."""
    return 1 + sum(not c['env'] for c in earlier(found, start))


def too_many(found, clock):
    """True when the third try was cut, or the second one of what no retry can heal: it is past its limit until a try
    ends by itself or somebody else gives time (R15)."""
    lost = [c for c in found['cuts'] if not c['env']]
    count = len(lost) - clock.get('forgiven', 0)
    return count >= settings.GOAL_TRIES_MAX or count >= 2 and bool(lost[-2].get('unhealed'))


def cut(found, rec, end, cause):
    """A try that did not end by itself. `soft`: it ended well and gave nothing (R1d)."""
    found['cuts'].append({'start': rec['start'], 'end': end, 'seconds': max(0, end - rec['start']), 'tested': rec.get('tested') or 0,
                          'session': rec['session'], 'env': cause in ('environment', 'neither'), 'soft': cause == 'neither',
                          'unhealed': cause == 'unhealed'})


def close(found, how, session, now, by='', reason=''):
    """The one record of how a piece of work ended."""
    found['case'] = None
    found['ends'] = (found['ends'] + [{'how': how, 'by': by, 'reason': reason, 'session': session, 'at': now}])[-KEPT:]


def finished(found, seconds, session, now, how='result'):
    """A try that ended by itself: the clock starts again. `seconds` is None when it did not end well."""
    found.update(cuts=[], clock={}, shadow={})
    if seconds is not None:
        found['durations'] = (found['durations'] + [seconds])[-KEPT:]
    close(found, how, session, now)


def leave(found, rec, program, clock):
    """What the next command of the same thread may take over (R1d)."""
    found['last'] = {'session': rec['session'], 'parent': rec.get('parent', ''), 'program': program, 'clock': clock}


def take_over(table, goal, rec, program, clock):
    """The minutes of what ended well and gave nothing go to the next command of that thread which begins soon and is the
    same work, runs the same program, or also waits by the clock. Each minute goes once."""
    for name, found in list(table.items()):
        last, soft = found.get('last') or {}, [c for c in found.get('cuts', []) if c.get('soft')]
        if not soft or last.get('session') != rec['session'] \
                or os.path.basename(last.get('parent', '')) != os.path.basename(rec.get('parent', '')):     # its folder may change
            continue
        since = rec['start'] - max(c['end'] for c in soft)
        near = -SAME_MOMENT_S <= since <= settings.TASK_REVIEW_MIN * 60
        if name == goal:
            if since > settings.TASK_REVIEW_MIN * 60:
                found.update(cuts=[c for c in found['cuts'] if not c.get('soft')], clock={}, shadow={})
        elif near and (last['program'] and last['program'] == program or last['clock'] and clock):
            heir = entry(table, goal)
            heir['cuts'] = sorted(soft + heir['cuts'], key=lambda c: c['end'])
            for which in ('clock', 'shadow'):
                heir[which] = dict(found[which], **heir[which])
            found.update(cuts=[c for c in found['cuts'] if not c.get('soft')], clock={}, shadow={})


def notice(paths, task_id, call=''):
    """(exit code, status, time) of what the CLI wrote when a background task ended, or None: its notice, by the name of the task
    or of the call that launched it, or the answer to the order of stopping it, which comes without a notice. One that names another task is not its own."""
    wanted = [f'<task-id>{task_id}</task-id>'.encode()] + ([f'<tool-use-id>{call}</tool-use-id>'.encode()] if call else [])
    halted = f'Successfully stopped task: {task_id} '
    answer = re.compile(r'\{"message":\s*"' + re.escape(halted))
    for path in filter(os.path.isfile, paths):
        read = 0
        for line in human_turns.readable(path):
            read += len(line)
            if read > NOTICE_BYTES:
                break
            if any(w in line for w in wanted) and transcripts._line_ts(line) is not None \
                    and (wanted[0] in line or ':' in task_id or b'<task-id>' not in line):     # a copy has no time
                code, status = re.search(rb'exit code (\d+)', line), re.search(rb'<status>(\w+)</status>', line)
                how = status[1].decode() if status else ''
                if re.search(rb'(?:stopped|killed|cancell?ed) by (?:the )?user', line):
                    how = 'owner'
                return int(code[1]) if code else None, how, transcripts._line_ts(line)
            if halted.encode() in line and b'"tool_result"' in line:
                with contextlib.suppress(ValueError):
                    record = json.loads(line)
                    texts = [i.get('content') for i in transcripts.content_items(record)]
                    texts = [t[0].get('text') if isinstance(t, list) and t and isinstance(t[0], dict) else t for t in texts]
                    if any(isinstance(t, str) and answer.match(t) for t in texts):
                        return None, 'stopped', util.parse_ts(record.get('timestamp'))
    return None


def was_killed(code, status):
    """True when the notice says the work was stopped and gave no answer of its own."""
    if status in ('killed', 'stopped'):
        return True
    return status == 'failed' if code is None else code in KILLED or code >= 128


def usual(found):
    """How long the work takes when it goes well, or None when too few good runs are known."""
    return statistics.median(found['durations']) if len(found['durations']) >= MANY_RUNS else None


def inherit(table, old, new, session, by, now):
    """What replaces a cut task takes its age, its tries and the notices given (R7d)."""
    lost, heir = table[old], entry(table, new)
    if heir is not lost:
        heir['cuts'] = lost['cuts'] + heir['cuts']
        for which in ('clock', 'shadow'):
            heir[which] = dict(lost[which], **heir[which])
        lost.update(cuts=[], clock={}, shadow={})
    close(lost, 'replaced', session, now, by=by)


def has_case(data):
    """True when the ledger file read as `data` keeps an open case."""
    table = data.get('goals') if isinstance(data, dict) else None
    return any(isinstance(e, dict) and e.get('case') for e in (table if isinstance(table, dict) else {}).values())


def prune(table, now):
    """Drop what has had no news for `goal_memory_min`: never an open case, and the durations only after 30 days."""
    for goal, found in list(table.items()):
        idle = now - found.get('at', now)
        if found['case'] or idle < settings.GOAL_MEMORY_MIN * 60:
            continue
        if found['durations'] and idle < DURATIONS_S:
            found.update(cuts=[], ends=[], clock={}, shadow={})
        else:
            del table[goal]
