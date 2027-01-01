"""`limits-check --replay`: the records that the watchers would have written in the last days, rebuilt from what this machine
kept: the transcripts, the history of `heavy-job` and the ledgers of the cloud (R16b, D15).

The rule is the one of the watchers (`share.rule`), one look a minute, with what was recorded by that minute. What a command
printed is mostly gone: one whose output no thread read has no measure, and it counts as told from its limit to its end.
What it said at its end is not known either: an end with 0 is taken for a result.
A queue is only believed when one job of the history fits the command; a service cannot be told from the rest."""
import bisect
import glob
import heapq
import json
import os
import re
import time

from .. import settings, stalls, transcripts, util, waits
from . import goals, limits, programs, progress, record, share, worklist

LAUNCHED = re.compile(r'\bwith ID:\s*([\w-]+)')
OUTPUT = re.compile(r'/tasks/([\w-]+)\.output')
TASK = re.compile(rb'<task-id>([\w-]+)</task-id>')
LABEL = re.compile(r'--label[= ]+(?:"([^"]*)"|\'([^\']*)\'|(\S+))')
NEAR_S = 120                    # a job asks for its place soon after its command begins


def midnight(now, before=0):
    day = time.localtime(now)
    return time.mktime((day.tm_year, day.tm_mon, day.tm_mday - before, 0, 0, 0, 0, 0, -1))


# ---------------------------------------------------------------- what is read

class Days:
    """Which of the days had records, and which cannot count."""

    def __init__(self, since, until):
        self.since, self.until, self.seen, self.bad = since, until, set(), {}

    def saw(self, at):
        if self.since <= at < self.until:
            self.seen.add(record.day_of(at))

    def spoil(self, name, first, last):
        at = max(first, self.since)
        while at <= last + 86400 and at < self.until:
            if record.day_of(at) <= record.day_of(last):
                self.bad.setdefault(record.day_of(at), set()).add(name)
            at += 43200


def lines_of(path, name, days):
    """(time, line) of each whole line of a transcript. One that is broken spoils its day, and one that cannot be read, all
    of them until it was last written."""
    last = None
    try:
        with open(path, 'rb') as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                at = transcripts._line_ts(line)
                if not (line.startswith(b'{') and line.endswith(b'}')):
                    at = at or last or os.path.getmtime(path)
                    days.spoil(name, at, at)
                    continue
                last = at or last
                if at is not None:
                    days.saw(at)
                    yield at, line
    except OSError:
        days.spoil(name, days.since, os.path.getmtime(path) if os.path.exists(path) else days.until)


def parsed(line, name, at, days):
    try:
        found = json.loads(line)
        return found if isinstance(found, dict) else {}
    except ValueError:
        days.spoil(name, at, at)
        return {}


def commands_in(path, session, days):
    """The commands that a thread left in the background: [task], with what was read of their output and how they ended."""
    calls, tasks, reads, ends = {}, {}, {}, {}
    for at, line in lines_of(path, session, days):
        for found in TASK.finditer(line):
            code, status = re.search(rb'exit code (\d+)', line), re.search(rb'<status>(\w+)</status>', line)
            how = 'owner' if re.search(rb'(?:stopped|killed|cancell?ed) by (?:the )?user', line) else status[1].decode() if status else ''
            ends.setdefault(found[1].decode(), (int(code[1]) if code else None, how, at))
        if b'"tool_use"' not in line and b'"tool_result"' not in line:
            continue
        row = parsed(line, session, at, days)
        for item in transcripts.content_items(row):
            args = item.get('input') if isinstance(item.get('input'), dict) else {}
            if item.get('type') == 'tool_use':
                if item.get('name') == 'Bash' and isinstance(args.get('command'), str):
                    calls[item.get('id')] = args['command'], at, row.get('cwd') or ''
                named = {str(args.get(k)) for k in ('task_id', 'bash_id', 'shell_id') if args.get(k)}
                named |= set(OUTPUT.findall(json.dumps(args)))
                if named & set(tasks):
                    reads[item.get('id')] = named & set(tasks)
            elif item.get('type') == 'tool_result':
                text, call = progress.text_of(item.get('content')), item.get('tool_use_id')
                for name in reads.pop(call, ()):
                    tasks[name]['read'].append((at, text))
                new = LAUNCHED.search(text[:400]) if call in calls and stalls.result_of(item)['background'] else None
                if new:
                    command, start, cwd = calls[call]
                    tasks[new[1]] = {'id': new[1], 'type': 'command', 'command': command, 'cwd': cwd, 'start': start,
                                     'session': session, 'read': [], 'thread': path}
                calls.pop(call, None)
    for name, task in tasks.items():
        task['end'] = ends.get(name)
    return [t for t in tasks.values() if not programs.waited_job(t['command']) and programs.toolkit_order(
        programs.unwrapped(programs.simple(t['command'])))[0] != 'supervisor-lock']


def helper_in(path, session, now, days):
    """A helper, once for each time that it was woken: [task]."""
    agent = os.path.basename(path)[len('agent-'):-len('.jsonl')]
    rows, runs, closed = [], [], False
    for at, line in lines_of(path, session, days):
        if b'"assistant"' not in line and b'"user"' not in line:
            continue
        row = parsed(line, session, at, days)
        if row.get('type') not in ('assistant', 'user') or row.get('isMeta'):
            continue
        said = (row.get('message') or {}).get('id')
        # what woke it may not be kept: another answer after the one that closed is also another time
        if closed and rows and (row['type'] == 'user' or said != (rows[-1][1].get('message') or {}).get('id')):
            runs.append(rows)
            rows = []
        rows.append((at, row))
        closed = row['type'] == 'assistant' and (row.get('message') or {}).get('stop_reason') in ('end_turn', 'stop_sequence')
    runs += [rows] if rows else []
    title = stalls.meta_of(path)[0].get('description') or ''
    out = []
    for n, rows in enumerate(runs):
        how = ('result', rows[-1][0])
        if n == len(runs) - 1:
            try:
                how = worklist.helper_end(path, agent, now)
            except OSError:
                how = None
        cwd = next((row.get('cwd') for _, row in rows if row.get('cwd')), '')
        out.append({'id': agent, 'type': 'agent', 'title': title, 'command': '', 'cwd': cwd, 'start': rows[0][0], 'session': session,
                    'rows': rows, 'end': how and (0 if how[0] == 'result' else None, how[0], how[1])})
    return out


class Queues:
    """The jobs of `heavy-job` and when something moved in each pool."""

    def __init__(self):
        path = os.path.expanduser(os.environ.get('HEAVY_JOB_HISTORY') or '~/.local/state/heavy-job/history.jsonl')
        self.jobs, self.moves = {}, {}
        for name in (path + '.1', path):
            try:
                with open(name, encoding='utf-8', errors='replace') as fh:
                    for line in fh:
                        self.add(line)
            except OSError:
                continue
        for times in self.moves.values():
            times.sort()

    def add(self, line):
        try:
            event = json.loads(line)
            job, kind, at = self.jobs.setdefault(event['job'], {'id': event['job']}), event['event'], float(event['t'])
        except (ValueError, KeyError, TypeError):
            return
        if kind == 'queued':
            job.update({k: event[k] for k in ('pool', 'label', 'mode') if event.get(k)})
            job.setdefault('queued', at)
        elif kind in ('admitted', 'ended'):
            job.setdefault(kind, at)
            self.moves.setdefault(job.get('pool') or 'heavy', []).append(at)

    def of(self, command, start):
        """The one job that a command asked for, or None when none or more than one fits."""
        if not goals.QUEUE.match(command):
            return None
        label = LABEL.search(command)
        label = label and next(filter(None, label.groups()), '')
        fit = [j for j in self.jobs.values() if -5 <= j.get('queued', 0) - start <= NEAR_S
               and (not label or not j.get('label') or j['label'] == label)]
        return fit[0] if len(fit) == 1 else None

    def moved(self, pool, at):
        times = self.moves.get(pool, [])
        n = bisect.bisect_right(times, at)
        return times[n - 1] if n else 0


def cloud(queues, since):
    """The runs of the cloud, from the ledger of each project: [task]."""
    out = []
    for path in glob.glob(os.path.join(waits.cloud_state_dir(), '*.json')):
        data = util.read_json(path, {})
        table = data.get('runs') if isinstance(data, dict) else None
        key = os.path.basename(path)[:-len('.json')]
        for run, row in (table if isinstance(table, dict) else {}).items():
            if not isinstance(row, dict):
                continue
            start, sent, end = (worklist.when(row.get(k)) for k in ('created', 'dispatched', 'finished'))
            queues.moves.setdefault('nube ' + key, []).extend(t for t in (sent, end) if t)
            if not start or (end or start) < since:
                continue
            good = row.get('state') in ('done', 'mismatch', 'local')
            result = row.get('result') if isinstance(row.get('result'), dict) else {}
            out.append({'id': run, 'type': 'run', 'title': run, 'command': worklist.cloud_work(row), 'cwd': '', 'project': key, 'start': start,
                        'session': str(row.get('requester') or ''), 'job': {'queued': start, 'admitted': sent, 'pool': 'nube ' + key},
                        'end': end and (result.get('exit', 0) if good else None, 'completed' if good else 'killed', end)})
        queues.moves.get('nube ' + key, []).sort()
    return out


# ---------------------------------------------------------------- the rule, minute by minute

def view_of(task, found, clock, seen, queues, now):
    """What the watchers would have seen of a task at one minute."""
    job, facts = task.get('job'), {'queued': False, 'moving': False, 'still': 0, 'pool': ''}
    began = job.get('admitted') if job else task['start']
    if job and not (began and began <= now):
        moved = queues.moved(job.get('pool') or 'heavy', now)
        still = max(moved, job['queued'])
        facts.update(queued=True, still=still, pool=job.get('pool') or 'heavy',
                     moving=bool(moved) and now - still < limits.cap(settings.TASK_HARD_LIMIT_MIN))
    mode = 'test' if task['test'] and not facts['queued'] else 'other'
    view = limits.measure(found, clock, task['start'], now, mode, now - began if mode == 'test' else 0, seen.get('advanced'),
                          progress.stuck(seen))
    view.update(facts, given=clock.get('given'), third=goals.too_many(found, clock))
    return view


def play(task, found, clock, queues, now):
    """What the watchers would have written about a task while it ran."""
    seen, rows, read, at = {}, [], 0, task['start'] + 60
    until = task['end'][2] if task['end'] else min(now, task['last'])
    rec = {'id': task['id'], 'type': task['type'], 'goal': '', 'start': task['start'], 'project': task['project'], 'seen': seen}
    kept = task.get('rows') or task.get('read') or []
    while at < until:
        while read < len(kept) and kept[read][0] <= at:
            if task['type'] == 'agent':
                progress.follow(seen, [kept[read][1]], at)
            else:
                progress.said(seen, kept[read][1], kept[read][0], task['test'])
            read += 1
        progress.settle(seen, at)
        view = view_of(task, found, clock, seen, queues, at)
        told = share.rule(found, clock, view, seen, task['start'], progress.stuck(seen), '', at)
        if told:
            what = share.facts(task['session'], {'rec': rec, 'seen': seen, 'command': task['command']}, view)
            rows += [dict(what, t=at, rule=record.RULE, **row) for row in told]
        at += 60
    task['rec'] = rec
    return rows


def finish(task, found):
    """Close a try in the ledger of its goal, and say how it ended."""
    code, status, at = task['end']
    if task['type'] == 'agent':
        how = status
    else:
        how = 'owner' if status == 'owner' else 'cut' if goals.was_killed(code, status) and code != 0 else 'result'
        code = 0 if code is None and how == 'result' else code
    rec = dict(task['rec'], session=task['session'])
    if how in ('result', 'owner'):
        began = (task.get('job') or {}).get('admitted') or task['start']
        goals.finished(found, at - began if code == 0 and how == 'result' and task['type'] != 'agent' else None, task['session'], at, how)
    else:
        goals.cut(found, rec, at, how)
    found['at'] = at
    return dict(share.name(task['session'], rec), t=at, e='ended', rule=record.RULE, at=at, code=code, how=how,
                measured=share.measured(rec, rec['seen']))


def rebuilt(now, count):
    """(rows, days that count, what has to be said about the rest) of the last `count` whole days."""
    until, since = midnight(now), midnight(now, count)
    days, queues, tasks = Days(since, until), Queues(), []
    root = transcripts.projects_dir()
    for path in sorted(glob.glob(os.path.join(root, '*', '*.jsonl'))):
        if util.file_mtime(path) >= since:
            tasks += commands_in(path, os.path.basename(path)[:-len('.jsonl')], days)
    for path in sorted(glob.glob(os.path.join(root, '*', '*', 'subagents', '**', 'agent-*.jsonl'), recursive=True)):
        if util.file_mtime(path) >= since:
            session = os.path.relpath(path, root).split(os.sep)[1]
            tasks += commands_in(path, session, days) + helper_in(path, session, now, days)
    tasks += cloud(queues, since)
    tables, rows, open_ones = {}, [], []

    def close(before):
        while open_ones and open_ones[0][0] <= before:
            _, _, task, found = heapq.heappop(open_ones)
            found['running'] -= 1
            if task['end']:
                rows.append(finish(task, found))
    for n, task in enumerate(sorted(tasks, key=lambda t: t['start'])):
        close(task['start'])
        task.setdefault('project', goals.key_of(task['cwd']) if task['cwd'] else '')
        task.setdefault('title', task['command'])
        task['job'] = task.get('job') or queues.of(task['command'], task['start'])
        words = programs.simple(goals.QUEUE.sub('', task['command'])) if task['command'] else None
        task['test'] = task['type'] == 'run' or bool(words and programs.is_test(words))
        # without an end, what is known of it reaches to the last record that names it
        task['last'] = max([task['start']] + [at for at, _ in task.get('rows') or task.get('read') or []])
        goal = goals.goal_of(dict(task, work=task['command'] if task['type'] == 'run' else ''))
        found = goals.entry(tables.setdefault(task['project'], {}), goal)
        if not found.get('running') and task['start'] - found.get('at', 0) > settings.GOAL_MEMORY_MIN * 60:
            found.update(cuts=[], shadow={})
        clock = {} if found.get('running') else found['shadow']
        rows += play(task, found, clock, queues, now)
        found['running'] = found.get('running', 0) + 1
        heapq.heappush(open_ones, (task['end'][2] if task['end'] else task['last'], n, task, found))
    close(now)
    whole = {record.day_of(since + 86400 * n + 43200) for n in range(count)}
    notes = [f'el {day} no cuenta: no se pudo leer entero el registro de {", ".join(sorted(names))}'
             for day, names in sorted(days.bad.items())]
    notes += [f'el {day} no cuenta: no queda ningún registro de ese día' for day in sorted(whole - days.seen - set(days.bad))]
    rows = [r for r in rows if since <= r['t'] < until]
    return sorted(rows, key=lambda r: r['t']), sorted(whole & days.seen - set(days.bad)), notes
