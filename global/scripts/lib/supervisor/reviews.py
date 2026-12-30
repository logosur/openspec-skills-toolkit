"""The background work of a session: what it is, what the session is asked about it, and what it answers.

A task is a helper, a background command, a wait, a detached job or a cloud run. Its clock belongs to the work, not to
the attempt: the ledger of the project keeps its tries by goal (`bounded.goals`), what advanced is measured
(`bounded.progress`), and limits, refusals and the lines of the supervisor follow from that (`bounded.limits`,
`bounded.exits`, `bounded.overdue`). The session that launched it answers first:

- `watch`: a hook the CLI runs in the background (`asyncRewake`). It costs no tokens while it waits, wakes the session
  when a review is due, and ends when nothing is left to watch.
- `gate`: a Stop hook. A turn does not end with a review owed, a bounded number of times.
- `cmd_review`: the session lists its tasks, records a review, or takes a way out.
- `poll`: the supervisor's watcher. Its own tasks (`TASKREVIEW`), and the work of others past its limit (`TASKOVERDUE`).

See the changes `detect-stalled-child-agents` and `bound-background-work`."""
import contextlib
import fcntl
import json
import os
import re
import sys
import time
from collections import Counter

from . import fairness, human_turns, settings, stalls, transcripts, util, waits
from .bounded import exits, goals, limits, overdue, progress
from .bounded.goals import alike

POLL_S = 60
SAMPLE_GAP_S = 600              # two looks that saw a cloud run sent further apart than this say nothing in between
ARMED_S = 120                   # how long the mark of a watcher that is starting counts
KEEP_S = 48 * 3600
LOCK_WAIT_S = 2
LOOP_ERRORS = 3
QUIET_S = 5 * 60
WAKE = 42           # its own code: a plain 2 is also what an argument or project error gives, and would wake in a loop
RESULTS_KEPT = 20
VERDICTS = ('correcto', 'bucle', 'zombi', 'atascada')
EXITS = ('park', 'replaced', 'not-needed')
READERS = ('grep', 'rg', 'cat', 'tail', 'head', 'less', 'sed', 'awk', 'find', 'git', 'ls', 'echo', 'timeout', 'sleep')
SHELLS = ('bash', 'sh', 'zsh', 'dash')
RUNNERS = {'pytest', 'py.test', 'phpunit', 'jest', 'vitest', 'unittest', 'paratest', 'pest', 'maestro',
           'gradle', 'gradlew', 'javac', 'rustc', 'cc1', 'cc1plus', 'ninja', 'xcodebuild', 'webpack', 'tsc'}
# `npm test`, `make build` or `ddev e2e` only launch something: the runner is the process below them
RUNNER_PAIRS = {(a, b) for a in ('go', 'cargo', 'flutter', 'dart', 'artisan', 'manage.py', 'playwright', 'mvn', 'docker',
                                 'compose', 'buildx', 'next', 'vite', 'astro') for b in ('test', 'build')}
STAYS_UP = ('--watch', '-w', 'serve', 'dev')
OWN_WATCHER = re.compile(r'(?:^|[\s/"\'])supervisor-lock["\']?\s+(?:wait|wait-closer|review)(?![\w-])')
CHAINED = re.compile(r'&&|\|\||;|\n|(?<![>\d])\|')
TASK_FILE = re.compile(r'/tasks/([\w-]+)\.output$')
CHECKS = ('Antes de parar nada, mira que no sea un límite de uso, un diálogo abierto, una herramienta larga o un merge o '
          'despliegue en curso, y guarda lo que solo exista en la tarea.')


def limit_s():
    return settings.TASK_REVIEW_MIN * 60


def minutes(seconds):
    return f'{int(seconds // 60)} min'


def clock(ts):
    return time.strftime('%H:%M', time.localtime(ts))


def when(value):
    """A time of a ledger: seconds, or an ISO stamp."""
    return value if util.num(value) is not None else util.parse_ts(value)


# ---------------------------------------------------------------- the state files

def base_path(session):
    return os.path.join(util.home(), 'reviews', re.sub(r'[^\w-]', '_', str(session)))


class State:
    """A file of this piece, read and written under its own lock (never the one of the supervision)."""

    def __init__(self, name, tables=('tasks', 'origins')):
        self.path, self.tables = base_path(name) + '.json', tables

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.fh = open(self.path[:-len('.json')] + '.lock', 'w')
        deadline = time.monotonic() + LOCK_WAIT_S
        while True:
            try:
                fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() > deadline:
                    self.fh.close()
                    raise TimeoutError('the review file is busy') from None
                time.sleep(0.05)
        data = util.read_json(self.path, {})
        self.data = data if isinstance(data, dict) else {}
        for name in self.tables:
            table = self.data.get(name)
            self.data[name] = {k: v for k, v in table.items() if name == 'origins' or isinstance(v, dict)} \
                if isinstance(table, dict) else {}
        self.before = json.dumps(self.data, sort_keys=True)
        return self.data

    def __exit__(self, kind, *exc):
        try:
            if kind is None and json.dumps(self.data, sort_keys=True) != self.before:
                util.write_json_atomic(self.path, self.data)
        finally:
            self.fh.close()


@contextlib.contextmanager
def ledger(cwd):
    """The goals of the project of `cwd`. Taken after the file of a session, never before."""
    with State('goals-' + goals.key_of(cwd), ('goals',)) as data:
        yield data['goals']


# ---------------------------------------------------------------- is it really a test or a build?

def tests_in(snap, pids):
    """Those of these processes that are a test runner or a compiler. Shells, readers, launchers and the wrapper of the
    machine queue only name the command they were given: what counts is the process that runs it."""
    found = []
    for pid in pids:
        argv = (snap.procs.get(pid) or {}).get('argv') or []
        if not argv or any(os.path.basename(a) == 'heavy-job' for a in argv[:3]):
            continue
        words = [os.path.basename(a) for a in argv[:14] if a and not a.startswith('-')]
        if not words or words[0] in SHELLS + READERS or any(a in STAYS_UP for a in argv[1:14]):
            continue
        if RUNNERS & set(words) or RUNNER_PAIRS & set(zip(words, words[1:])):
            found.append(pid)
    return found


def listening(snap, pids):
    """True when one of these processes accepts connections on a port."""
    sockets = set()
    for pid in pids:
        folder = os.path.join(snap.root, str(pid), 'fd')
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            with contextlib.suppress(OSError):
                target = os.readlink(os.path.join(folder, name))
                if target.startswith('socket:['):
                    sockets.add(target[len('socket:['):-1])
    for table in ('tcp', 'tcp6') if sockets else ():
        with contextlib.suppress(OSError):
            with open(os.path.join(snap.root, 'net', table)) as fh:
                if any(row[3:4] == ['0A'] and row[9] in sockets for row in map(str.split, fh)):
                    return True
    return False


def test_began(task, machine, cwd, pids, now):
    """(since when a test or a build of this task executes, whether in the cloud), or (None, False). A queue is not
    one."""
    snap, found, runs = machine.snap, set(tests_in(machine.snap, pids)), list(task.get('runs') or [])
    for pid, command in task['commands']:
        wait = waits.parse_wait(command)
        here = snap.cwd(pid) or cwd
        if wait:
            wait = waits.resolve_variable_targets(wait, pid, snap)[0]
            for job in wait['jobs']:
                runner = util.read_json(os.path.join(waits.detached_root(), job, 'runner.json'), {}) or {}
                if waits.detached_state(job, snap)[0] == 'running':
                    found |= set(tests_in(snap, snap.subtree(runner.get('pid'))))
            inside = snap.subtree(pid)
            for path in wait['content']:
                for holder in snap.holders(os.path.realpath(waits.resolve_path(path, here))) - inside:
                    found |= set(tests_in(snap, snap.subtree(holder)))
            runs += wait['runs']
        runs += list(stalls.cloud_runs(command, here)) if not runs else []
    if found:
        return min(snap.procs[p]['start'] for p in found), False
    if any(waits.cloud_run_state(run, cwd) == 'sent' for run in runs):
        return now, True
    return None, False


def executed(rec, began, cloud, now):
    """The seconds this try has spent executing tests, from the stretches seen."""
    spans = rec.setdefault('spans', [])
    if began is not None:
        if spans and began <= spans[-1][1] + (SAMPLE_GAP_S if cloud else 0):
            spans[-1][1] = now
        else:
            spans.append([began, now])
    return sum(b - a for a, b in spans)


# ---------------------------------------------------------------- the tasks of a session

def only_watcher(command, pid, snap):
    """True for a command that runs a watcher of the supervision and nothing else. The processes tell it when the
    command names the script through a variable."""
    text = stalls.LEAD.sub('', command.strip()) or command.strip()
    text = goals.CD.sub('', text, count=1)
    if CHAINED.search(text):
        return False
    if OWN_WATCHER.search(text):
        return True
    for child in snap.subtree(pid):
        argv = snap.procs[child]['argv']
        for n, arg in enumerate(argv[:4]):
            if os.path.basename(arg) == 'supervisor-lock' and argv[n + 1:n + 2] and argv[n + 1] in (
                    'wait', 'wait-closer', 'review'):
                return True
    return False


def first_record(path):
    """(time, text) of the first record of a transcript."""
    try:
        with open(path, 'rb') as fh:
            for _ in range(5):
                line = fh.readline(1 << 20)
                ts = transcripts._line_ts(line)
                if ts is not None:
                    with contextlib.suppress(ValueError, AttributeError):
                        content = json.loads(line)['message']['content']
                        return ts, content if isinstance(content, str) else json.dumps(content)
                    return ts, ''
    except (OSError, KeyError, TypeError):
        pass
    return None, ''


def stdout_of(snap, pid):
    try:
        path = os.readlink(os.path.join(snap.root, str(pid), 'fd', '1'))
    except OSError:
        return ''
    return path if path.startswith('/') and not path.startswith('/dev/') else ''


def origin_of(command, start, main, agents, cache, mark):
    """'main', the path of the live agent that launched a command, or '' when nobody alive did."""
    if mark not in cache:
        wanted = {command.strip()}
        cache[mark] = next((name for name, path in [('main', main)] + [(a['path'], a['path']) for a in agents]
                            if path and stalls.launched(path, wanted, start - 60)), '')
    return cache[mark]


def in_turn(path, command, since):
    """True unless the call that launched `command` in this thread asked to run it in the background."""
    for line in human_turns.iter_lines_reverse(path):
        ts = transcripts._line_ts(line)
        if ts is not None and ts < since:
            break
        if b'"tool_use"' not in line:
            continue
        try:
            items = transcripts.content_items(json.loads(line))
        except ValueError:
            continue
        for item in items:
            args = item.get('input') if isinstance(item.get('input'), dict) else {}
            if str(args.get('command', '')).strip() == command.strip():
                return not args.get('run_in_background')
    return False


def command_task(snap, pid, command, row):
    output = stdout_of(snap, pid)
    named = TASK_FILE.search(output)
    start = snap.procs[pid]['start']
    return {'id': named.group(1) if named else f'{pid}:{int(start)}', 'type': 'command',
            'title': stalls.head(command, 80), 'command': command, 'cwd': snap.cwd(pid) or row['cwd'], 'start': start,
            'commands': [(pid, command)], 'output': output, 'row': row}


def tasks_of(session, cwd, now, machine, origins):
    """The live background work of a session (R0): its helpers, its commands and those its live helpers left in the
    background, its waits, and the detached jobs and cloud runs that name it. A command a helper runs in its own turn is
    part of that helper."""
    snap, cli = machine.snap, machine.cli_pids.get(session)
    out = session_tasks(session, cwd, now, machine, origins) if cli is not None else []
    covered = {target for t in out for target in t.get('jobs', []) + t.get('runs', [])}
    return out + detached_tasks(session, cwd, snap, covered) + cloud_tasks(session, cwd, covered)


def session_tasks(session, cwd, now, machine, origins):
    snap, cli = machine.snap, machine.cli_pids[session]
    row = {'id': session, 'cli': session, 'cwd': cwd}
    main = transcripts.session_files(session, cwd)[0]
    agents = [t for t in stalls.threads(row, now, snap.procs[cli]['start'], silent_s=KEEP_S)
              if t['agent'] != stalls.MAIN]
    helpers = {a['path'] for a in agents}
    out, inside, marks = [], {}, set()
    for pid, command in waits.commands_under(snap, cli):
        start = snap.procs[pid]['start']
        mark = f'{pid}:{int(start)}'
        marks |= {mark, mark + '/turn'}
        origin = origin_of(command, start, main, agents, origins, mark)
        if origin in helpers and mark + '/turn' not in origins:
            origins[mark + '/turn'] = in_turn(origin, command, start - 60)
        if origin in helpers and origins[mark + '/turn']:
            inside.setdefault(origin, []).append((pid, command))
        elif not only_watcher(command, pid, snap):
            task = command_task(snap, pid, command, row)
            task['parent'] = origin if origin in helpers else ''
            waited_for(task, pid, snap, cwd)
            out.append(task)
    for mark in set(origins) - marks:
        del origins[mark]
    for agent in agents:
        out.append({'id': re.sub(r'^agent-', '', agent['agent']), 'type': 'agent', 'title': agent['title'], 'cwd': cwd,
                    'command': '', 'start': first_record(agent['path'])[0] or agent['mtime'],
                    'commands': inside.get(agent['path'], []), 'thread': agent, 'output': '', 'row': row})
    return out


def waited_for(task, pid, snap, cwd):
    """A wait is the same work as what it waits for, and as old as it."""
    wait = waits.parse_wait(task['command'])
    if not wait:
        return
    wait = waits.resolve_variable_targets(wait, pid, snap)[0]
    task['jobs'], task['runs'] = wait['jobs'], wait['runs']
    for job in wait['jobs']:
        info = util.read_json(os.path.join(waits.detached_root(), job, 'job.json'), None)
        if isinstance(info, dict):
            task.update(work=' '.join(info.get('argv') or []), cwd=info.get('cwd') or cwd,
                        start=min(task['start'], when(info.get('requested_ts')) or task['start']))
    runs = cloud_ledger(cwd) if wait['runs'] else {}
    for run in wait['runs']:
        if run in runs:
            task.update(work=cloud_work(runs[run]),
                        start=min(task['start'], when(runs[run].get('created')) or task['start']))


def detached_tasks(session, cwd, snap, covered):
    out, root = [], waits.detached_root()
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return out
    for job in names:
        if job in covered or os.path.exists(os.path.join(root, job, 'exit.json')):
            continue
        info = util.read_json(os.path.join(root, job, 'job.json'), None)
        if not isinstance(info, dict) or info.get('session') != session \
                or waits.detached_state(job, snap)[0] not in ('queued', 'running'):
            continue
        runner = (util.read_json(os.path.join(root, job, 'runner.json'), {}) or {}).get('pid')
        command = ' '.join(info.get('argv') or [])
        out.append({'id': job, 'type': 'job', 'title': stalls.head(command, 80), 'command': command,
                    'cwd': info.get('cwd') or cwd, 'start': when(info.get('requested_ts')) or time.time(),
                    'commands': [(runner, command)] if runner in snap.procs else [], 'jobs': [job],
                    'output': os.path.join(root, job, 'log'), 'row': {'id': session, 'cli': session, 'cwd': cwd}})
    return out


def cloud_ledger(cwd):
    data = util.read_json(os.path.join(waits.cloud_state_dir(), goals.key_of(cwd) + '.json'), {})
    runs = data.get('runs') if isinstance(data, dict) else None
    return {k: v for k, v in (runs if isinstance(runs, dict) else {}).items() if isinstance(v, dict)}


def cloud_work(record):
    """The order a run stands for, so that asking for it again is the same work."""
    return f'cloud-tests request {record.get("suite") or record.get("command") or ""}'.strip()


def run_task(run, record, session, cwd):
    return {'id': run, 'type': 'run', 'title': f'{cloud_work(record)} ({run})', 'command': f'cloud-tests wait {run}',
            'work': cloud_work(record), 'cwd': cwd, 'start': when(record.get('created')) or time.time(), 'commands': [],
            'runs': [run], 'output': '', 'row': {'id': session, 'cli': session, 'cwd': cwd}}


def cloud_tasks(session, cwd, covered):
    return [run_task(run, record, session, cwd) for run, record in sorted(cloud_ledger(cwd).items())
            if run not in covered and record.get('requester') == session and record.get('state') in ('queued', 'sent')]


# ---------------------------------------------------------------- what ended

def outcome(session, cwd, rec, machine, now):
    """(cause, exit code, end) of a task that is not listed any more, or None while its work goes on."""
    jobs = [waits.detached_state(job, machine.snap)[:2] for job in rec.get('jobs') or []]
    runs = [waits.cloud_run_state(run, cwd) for run in rec.get('runs') or []]
    if any(state in ('queued', 'running') for state, _ in jobs) or any(r in ('queued', 'sent') for r in runs):
        return None
    if rec['type'] == 'job':
        state, info = jobs[0]
        if state != 'finished':
            return 'cut', None, now
        code = info.get('code')
        return ('cut' if goals.was_killed(code, '') else 'result'), code, when(info.get('ended')) or now
    if rec['type'] == 'run':
        return ('result', 0, now) if runs[0] in ('done', 'mismatch', 'local') else ('cut', None, now)
    cli = machine.cli_pids.get(session)
    if cli is None:
        return 'environment', None, now
    paths = [transcripts.session_files(session, cwd)[0], rec.get('parent')]
    told = goals.notice([p for p in paths if p], rec['id'])
    if told:
        code, status, end = told
        return ('cut' if goals.was_killed(code, status) else 'result'), code, end or now
    if machine.snap.procs[cli]['start'] > rec.get('cli', 0) + 1:
        return 'environment', None, now
    return 'result', None, now


def clock_only(command):
    """True for a command that waits by the clock: it cannot tell whether what it waited for has come."""
    wait = waits.parse_wait(command)
    return bool(wait and not wait['jobs'] and not wait['runs']
                and re.match(r'\s*sleep\b', stalls.LEAD.sub('', command) or command))


def end(session, cwd, state, rec, table, machine, now):
    """Record in the ledger how a task that left the list ended (R1c, R7b, R7c)."""
    seen = outcome(session, cwd, rec, machine, now)
    if seen is None:
        return
    cause, code, ended_at = seen
    found = goals.entry(table, rec['goal'])
    measured = rec.get('seen') or {}
    if cause == 'result' and rec['type'] != 'agent':
        if rec.get('output'):
            progress.output(measured, [rec['output']], now)
        owed = found['clock'].get('due')
        advanced = measured.get('advanced') or 0
        if owed and advanced <= owed or clock_only(rec.get('command', '')) and not advanced:
            cause = 'cut'
    spans = rec.get('spans')
    # it was still executing its test when last seen: that stretch reaches to its end
    if spans and cause != 'environment' and spans[-1][1] >= rec.get('looked', now) and 0 < ended_at - spans[-1][1] <= SAMPLE_GAP_S:
        rec['tested'] += ended_at - spans[-1][1]
    goals.ended(found, rec, ended_at, cause, code, now)
    found['at'] = now
    if found['case']:
        found['case']['told'] = rec.get('told')
    if cause == 'result':
        state.setdefault('results', {})[rec['id']] = {'goal': rec['goal'], 'start': rec['start'], 'end': ended_at}
        state['results'] = dict(list(state['results'].items())[-RESULTS_KEPT:])


# ---------------------------------------------------------------- one look

def new_record(session, state, task, table, machine, now):
    rec = {'id': task['id'], 'type': task['type'], 'title': task['title'], 'session': session, 'start': task['start'],
           'goal': goals.goal_of(task)}
    if task['type'] == 'agent':
        path = task['thread']['path']
        # an agent woken again after it answered starts to count anew
        since = (state.get('results') or {}).get(task['id'], {}).get('end') or task['start']
        rec['start'] = (stalls.scan(path, now, since=since) or {}).get('since') or task['start']
        order = alike(first_record(path)[1])
        rec['goal'] = goals.same_order(table, rec['goal'], order, session, now)
        goals.entry(table, rec['goal'])['order'] = order
    cli = machine.cli_pids.get(session)
    if cli is not None:
        rec['cli'] = machine.snap.procs[cli]['start']
    return rec


def observe(task, rec, found, machine, cwd, now):
    """Bring the measures of a live task up to `now`: progress, test time, state, and the view of its limit."""
    snap = machine.snap
    pids = task['pids'] = set().union(set(), *(snap.subtree(pid) for pid, _ in task['commands']))
    seen = rec.setdefault('seen', {})
    paths = progress.writing(pids, snap) | ({task['output']} if task['output'] else set())
    progress.output(seen, paths, now)
    if task['type'] == 'agent':
        progress.thread(seen, task['thread']['path'], now)
    began, cloud = test_began(task, machine, cwd, pids, now)
    state = None
    if began is None:
        state = stalls.process_state(pids, machine, now)
        if not state:
            waiting = next(((waits.parse_wait(c), pid, c) for pid, c in task['commands'] if waits.parse_wait(c)), None)
            if waiting:
                state = stalls.target_state(waiting[0], waiting[1], machine, now, cwd, waiting[2])
            elif any(waits.detached_state(j, snap)[0] == 'queued' for j in task.get('jobs') or []) \
                    or any(waits.cloud_run_state(r, cwd) == 'queued' for r in task.get('runs') or []):
                state = 'queued', 'en cola'
    queued = bool(state and state[0] == 'queued')
    service = began is None and not queued and bool(state and state[0] == 'service' or listening(snap, pids))
    mode = 'test' if began is not None else 'service' if service else 'other'
    rec['tested'], rec['service'], rec['looked'] = executed(rec, began, cloud, now), service, now
    view = limits.measure(found, rec['start'], now, mode, rec['tested'], seen.get('advanced'), seen.get('stuck', ''))
    view.update(queued=queued, waiting=state[1] if state else '', inner=[])
    if task['type'] == 'agent':
        for pid, command in task['commands']:
            start = snap.procs[pid]['start']
            asked = (rec.get('inner') or {}).get(f'{pid}:{int(start)}', 0)
            if not tests_in(snap, snap.subtree(pid)) and now - max(start, asked) >= limit_s():
                view['inner'].append((f'{pid}:{int(start)}', command, start))
    return view


def settle(found, view, now):
    """Whether a review of a live task is owed, and since when."""
    mine = found['clock']
    if not view['past'] and not mine.get('bad'):
        for name in ('told', 'held', 'line'):
            mine.pop(name, None)
    if view['due'] or mine.get('bad') or view['inner']:
        mine.setdefault('due', view['owed'] if view['due'] else now)
    else:
        mine.pop('due', None)
    view['due'] = 'due' in mine


def parked(state, tasks, task, cwd, now):
    """True while a queued task waits aside: the session parked it and goes on producing something else, or a way out
    of the queue recorded for it still holds (R8)."""
    mine = task['found']['clock']
    if not task['view']['queued']:
        mine.pop('parked', None)
        return False
    since = mine.get('parked')
    if since is not None:
        if now - since < settings.QUEUED_EXIT_RENEW_MIN * 60 and other_product(state, tasks, task, now):
            return True
        del mine['parked']
    key = goals.key_of(cwd)
    return any(fairness.valid_record(key, 'exits', job, now)
               for job in list(task.get('jobs') or []) + [str(p) for p in task['pids']])


def look(session, cwd, state, table, now, machine):
    """The live tasks of a session, each with its record, the ledger entry of its goal and the view of its limit.
    What left the list is recorded as ended."""
    tasks = tasks_of(session, cwd, now, machine, state['origins'])
    state['cwd'], live = cwd, {}
    for task in tasks:
        rec = state['tasks'].get(task['id']) or new_record(session, state, task, table, machine, now)
        rec.update(output=task['output'], command=task['command'], parent=task.get('parent', ''),
                   jobs=task.get('jobs', []), runs=task.get('runs', []))
        live[task['id']] = task['rec'] = rec
    for name, rec in state['tasks'].items():
        if name not in live:
            end(session, cwd, state, rec, table, machine, now)
    state['tasks'] = live
    main = transcripts.session_files(session, cwd)[0]
    if main:
        progress.thread(state.setdefault('main', {}), main, now)
    for task in tasks:
        found = task['found'] = goals.entry(table, task['rec']['goal'])
        found['at'] = now
        if found['case']:
            goals.close(found, 'alive-again', session, now)
        task['view'] = observe(task, task['rec'], found, machine, cwd, now)
    for task in tasks:                       # after all of them: parking looks at what the others produced
        if parked(state, tasks, task, cwd, now):
            task['view'].update(past=False, due=False, inner=[])
        settle(task['found'], task['view'], now)
    goals.prune(table, now)
    mark(session, table, tasks)
    return tasks


def cases_of(session, table):
    """The entries of the ledger whose case the session is still asked about."""
    return [f for f in table.values() if f['case'] and f['case']['session'] == session and not f['case'].get('quiet')]


def mark(session, table, tasks):
    """The file the Stop hook tests to start at all: something is owed, or a case is open."""
    path = base_path(session) + '.case'
    if cases_of(session, table) or any(t['view']['due'] for t in tasks):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, 'a').close()
    else:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)


# ---------------------------------------------------------------- what the session is told

def calls_since(task, since, now):
    return (stalls.scan(task['thread']['path'], now, since=since) or {}).get('every') or []


def loop_hint(calls):
    """The same error from different orders, which the measure of one order does not see."""
    errors = Counter(alike(c['error']) for c in calls if c.get('error')).most_common(1)
    if errors and errors[0][1] >= LOOP_ERRORS:
        return f'posible bucle: el mismo error {errors[0][1]} veces («{util.clip(errors[0][0], 70)}»)'
    return ''


def zombie_hint(task, now, snap):
    if task['type'] == 'command':
        pid, command = task['commands'][0]
        if not snap.children.get(pid) and waits.parse_wait(command) is None:
            return 'posible zombi: su proceso no tiene ningún hijo vivo'
        return ''
    if task['type'] != 'agent':
        return ''
    silent = now - task['thread']['mtime']
    pending = task['thread']['scan']['pending']
    if silent < QUIET_S or task['commands'] or any(c['name'] in stalls.AGENT_TOOLS for c in pending):
        return ''
    if any(c['name'] == 'Bash' for c in pending):
        return f'posible zombi: su orden ya no tiene proceso y no escribe desde hace {util.span(silent)}'
    return f'posible zombi: no escribe desde hace {util.span(silent)} y no tiene ninguna orden en marcha'


def name_of(kind, task_id, title):
    return f'{"ayudante" if kind == "agent" else "orden"} {task_id} «{title}»'


def progress_words(rec):
    seen = rec.get('seen') or {}
    if seen.get('advanced'):
        return f'último avance medido a las {clock(seen["advanced"])}'
    if seen.get('measured'):
        return 'sin ningún avance medido'
    return 'el programa no puede medir su avance'


def measure(task, now, machine):
    """The facts of one task for its review, as one line."""
    view, rec, snap = task['view'], task['rec'], machine.snap
    bits, hints = [progress_words(rec)], [rec['seen'].get('stuck', '')]
    if task['type'] == 'agent':
        full = stalls.scan(task['thread']['path'], now, since=rec['start']) or task['thread']['scan']
        bits.append(f'{util.span(stalls.waited(full["calls"], rec["start"], now, ("wait",)))} en esperas')
        pending = next(iter(task['thread']['scan']['pending']), None)
        _, why = stalls.activity(task['thread'], task['row'], machine, now)
        doing = (f'ahora «{stalls.head(pending["command"], 80) or pending["name"]}» desde hace '
                 f'{util.span(now - pending["start"])}' if pending else 'ahora entre dos órdenes')
        bits.append(doing + (f' ({why})' if view['queued'] else ''))
        bits += [f'su orden «{stalls.head(command, 80)}» lleva {minutes(now - start)}'
                 for _, command, start in view['inner']]
        hints += [] if hints[0] else [loop_hint(full['every'])]
    else:
        if view['queued'] or waits.parse_wait(task['command']):
            bits.append(f'{util.span(now - rec["start"])} en esperas')
        written = util.file_mtime(task['output']) if task['output'] else 0
        bits.append(f'última salida a las {clock(written)}' if written else 'no se ve cuándo escribió por última vez')
        bits.append(f'ahora «{task["title"]}»' + (f' ({view["waiting"]})' if view['queued'] else ''))
    hints.append(zombie_hint(task, now, snap))
    head = f'{name_of(task["type"], task["id"], task["title"])}: {minutes(view["age"])} en marcha'
    if view['tries'] > 1:
        head += f', {view["tries"]} intentos'
    if view['past']:
        head += f', LÍMITE de {minutes(view["limit"])} superado'
    answers = [f'{a["verdict"]} a las {clock(a["at"])}' for a in (rec.get('records') or [])[-2:]]
    if answers:
        bits.append('respuestas anteriores: ' + ', '.join(answers))
    how = (f'pregúntaselo con SendMessage a {task["id"]}' if task['type'] == 'agent'
           else f'lee su salida ({task["output"] or "la herramienta que lee tareas en segundo plano"})')
    return (f'{head}; ' + '; '.join(bits) + ''.join(f'. Pista: {h}' for h in dict.fromkeys(filter(None, hints)))
            + f'. Para revisarla, {how}.')


def case_age(found):
    return sum(c['seconds'] for c in found['cuts'])


def case_line(found):
    case = found['case']
    return (f'{name_of(case["type"], case["id"], case["title"])}: {minutes(case_age(found))} de trabajo, cortada a las '
            f'{clock(case["at"])} y sin cerrar. Relánzala, o registra `--exit replaced --by <id>` o `--exit not-needed '
            '--reason "<por qué nadie la necesita>"`.')


def notice(session, items, now, machine):
    """The text of one review, with everything that is owed: one wake-up for all of it."""
    lines = '\n'.join('- ' + (measure(task, now, machine) if task else case_line(found)) for _, task, found in items)
    return (f'Revisión de tareas en segundo plano: {len(items)} lleva(n) tiempo sin una revisión válida o se cortó sin '
            f'cerrar. Las lanzaste tú y solo tú respondes de ellas.\n{lines}\n'
            'Estos datos ayudan, no son la revisión, y que haya actividad no basta. Pregunta a cada ayudante qué está '
            'haciendo, o lee la salida de cada orden; comprueba que hace lo que encargaste, que no da vueltas sobre lo mismo y que '
            f'no está muerta. Si algo va mal, corrígela, párala o relánzala. {CHECKS} Después regístralo, una vez por '
            f'tarea: `~/.claude/scripts/supervisor-lock review --session {session} --task <id> --doing "<qué está '
            f'haciendo>" --as-ordered yes|no --verdict {"|".join(VERDICTS)} --did "<qué has preguntado o leído y qué has '
            'hecho>"`. Respuestas que se admiten: `correcto` solo con avance medido y por debajo de su límite; '
            '`--expect-min <minutos en total>` para dar más tiempo a algo que avanza; `--exit park` para algo que solo '
            'espera en cola mientras haces otra cosa.')


def owed(session, tasks, table):
    """What the session is asked about: [(where `told` and `held` are kept, live task or None, ledger entry)]."""
    return [(t['rec'], t, t['found']) for t in tasks if t['view']['due']] \
        + [(f['case'], None, f) for f in cases_of(session, table)]


# ---------------------------------------------------------------- the hooks

def kept_still(cwd):
    """A paused project or a fallback episode: nothing is asked of any session, and no clock moves."""
    from . import projects, providers
    try:
        checkout = projects.resolve(cwd).get('checkout')
    except SystemExit:                      # not a git repository nor a workspace: the folder itself
        checkout = os.path.realpath(cwd or '.')
    return bool(providers.pause_of(checkout) or providers.fallback_of(project=checkout))


def supervises(session):
    from . import census, lock as lock_mod
    locks = lock_mod.read_locks()
    return bool(locks) and census.local_owner_of(session, locks) is not None


def sweep(now):
    """Drop the files of sessions that have had no background work for two days."""
    folder = os.path.join(util.home(), 'reviews')
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if not name.startswith('goals-') and now - util.file_mtime(path) > KEEP_S:
            os.unlink(path)


def due_now(session, cwd, renew, now=None, machine=None):
    """(tasks, or None when nothing of the session is left; text of what is owed to tell now, or ''). With `renew` it is
    told once, and again only after another `task_review_min` minutes without an answer."""
    now = time.time() if now is None else now
    machine = machine or stalls.Machine()
    with State(session) as state, ledger(cwd) as table:
        tasks = look(session, cwd, state, table, now, machine)
        if session not in machine.cli_pids:
            return (tasks or None), ''
        items = owed(session, tasks, table)
        if not items or renew and not any(now - (holder.get('told') or 0) >= limit_s() for holder, *_ in items):
            return tasks, ''
        if renew:
            for holder, *_ in items:
                holder['told'] = now
        return tasks, notice(session, items, now, machine)


def watch(session, cwd, interval=POLL_S):
    """Wait, spending nothing, until a review of this session is due: its text, or '' when nothing is left to watch.
    One watcher per session: a second one ends at once."""
    if limit_s() <= 0 or not session or supervises(session):
        return ''                           # the supervisor's own watcher does it (`poll`)
    os.makedirs(os.path.dirname(base_path(session)), exist_ok=True)
    with open(base_path(session) + '.watch', 'w') as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return ''
        sweep(time.time())
        empty = 0
        while empty < 2:
            if kept_still(cwd):
                return ''
            try:
                tasks, text = due_now(session, cwd, True)
            except TimeoutError:
                tasks, text = True, ''
            if text:
                return text
            if tasks is None:
                return ''
            # a task launched this second may not show yet
            empty = 0 if tasks or os.path.exists(base_path(session) + '.case') else empty + 1
            time.sleep(interval)
    return ''


def armed(session, now):
    """True when a watcher of this session is alive, or its hook started it a moment ago."""
    if now - util.file_mtime(base_path(session) + '.armed') < ARMED_S:
        return True
    try:
        with open(base_path(session) + '.watch') as fh:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def gate(payload, now=None):
    """The reason that keeps a turn from ending with a review owed, or with live work and no watcher; '' otherwise. Each
    owed review holds the turn `waits_stop_blocks_max` times at most: then the supervisor's watcher is the backup."""
    now = time.time() if now is None else now
    session, cwd = str(payload.get('session_id') or ''), payload.get('cwd') or os.getcwd()
    flying = [t for t in payload.get('background_tasks') or [] if isinstance(t, dict) and t.get('status') == 'running']
    if limit_s() <= 0 or not session or payload.get('agent_id') \
            or not (flying or os.path.exists(base_path(session) + '.case')) or kept_still(cwd):
        return ''
    machine = stalls.Machine(ask=dict)      # the machine queue is a slow process: a turn does not wait for it
    with State(session) as state, ledger(cwd) as table:
        tasks = look(session, cwd, state, table, now, machine)
        items = owed(session, tasks, table)
        held = [holder for holder, *_ in items if (holder.get('held') or 0) < settings.WAITS_STOP_BLOCKS_MAX]
        for holder in held:
            holder.update(held=(holder.get('held') or 0) + 1, told=now)
        if held:
            return 'Antes de terminar el turno. ' + notice(session, items, now, machine)
        if items or not tasks or not flying or armed(session, now) or supervises(session):
            return ''
        if (state.get('unarmed') or 0) >= settings.WAITS_STOP_BLOCKS_MAX:
            return ''
        state['unarmed'] = (state.get('unarmed') or 0) + 1
    return (f'Antes de terminar el turno: dejas {len(tasks)} tarea(s) en segundo plano y nada te despertará para revisarlas '
            f'a los {settings.TASK_REVIEW_MIN} min. Arma tú el vigilante, en segundo plano: '
            f'`~/.claude/scripts/supervisor-lock review --watch --session {session}`. No gasta nada mientras espera.')


# ---------------------------------------------------------------- the supervisor's watcher

def facts(task, found, machine, now):
    """What the supervisor is told about one piece of work: state, last progress and, when queued, who is in front."""
    if task is None:
        reason = found['case'].get('reason')
        return (f'cortada a las {clock(found["case"]["at"])} y sin cerrar'
                + (f'; su sesión dice que no hace falta: «{reason}»' if reason else ''))
    view = task['view']
    if view['queued']:
        entry = next((e for e in machine.queue() if e.get('pid') in machine.snap.procs), None)
        since = util.parse_ts(entry.get('queued')) if entry else None
        words = 'en cola' + (f' desde las {clock(since)}' if since else '') + f' ({view["waiting"]})'
        for holder in machine.holders().values():
            started = util.num(holder.get('started_ts'))
            words += (f', el hueco lo tiene «{util.clip(holder.get("label"), 40)}» del proyecto {holder.get("project")}'
                      + (f' desde las {clock(started)}' if started else ''))
            break
        if task['type'] == 'job' and task['row']['cli'] not in machine.cli_pids:
            words += ', y la sesión que lo lanzó ya no está'
    else:
        words = {'test': 'ejecutando un test o una compilación', 'service': 'sirve sin terminar',
                 'other': 'en marcha sin test ni compilación'}[view['mode']]
    return f'{words}; {progress_words(task["rec"])}'


def overdue_line(row, now, machine):
    """The `TASKOVERDUE` line of one session in this poll, or ''."""
    session, cwd = row['cli'], row.get('cwd')
    with State(session) as state, ledger(cwd) as table:
        tasks = look(session, cwd, state, table, now, machine)
        if waits.driven_by_developer(row, now):
            return ''
        items = [{'found': t['found'], 'name': name_of(t['type'], t['id'], t['title']), 'age': t['view']['age'],
                  'tries': t['view']['tries'], 'facts': facts(t, t['found'], machine, now)}
                 for t in tasks if overdue.due(t['found'], t['view']['past'], None, now)]
        for found in table.values():
            case = found['case']
            if case and case['session'] == session and overdue.due(found, False, case, now):
                items.append({'found': found, 'name': name_of(case['type'], case['id'], case['title']),
                              'age': case_age(found), 'tries': sum(not c['env'] for c in found['cuts']),
                              'facts': facts(None, found, machine, now)})
        return overdue.line(session, row['id'], items, now) if items else ''


def poll(project, owner_id, rows, now=None, snap=None, ask=None):
    """One round of the supervisor's watcher: `TASKREVIEW` for its own tasks that are owed, and `TASKOVERDUE` for the
    work of another session past its limit. A session that cannot be looked at twice running is told too (R13)."""
    if limit_s() <= 0:
        return []
    now = time.time() if now is None else now
    lines, machine = [], stalls.Machine(snap, ask)
    with State('polls', ('sessions',)) as polls:
        for row in rows:
            session = row.get('cli')
            alive = row.get('live') and session in machine.cli_pids
            if not session or not alive and not os.path.exists(base_path(session) + '.json'):
                continue
            try:
                if kept_still(row.get('cwd')):
                    continue
                if row['id'] == owner_id:
                    text = due_now(session, row.get('cwd'), True, now, machine)[1]
                    line = 'TASKREVIEW ' + ' '.join(text.split('\n')) if text else ''
                else:
                    line = overdue_line(row, now, machine)
                polls['sessions'].pop(session, None)
            except TimeoutError:
                continue
            except (Exception, SystemExit) as error:
                seen = polls['sessions'].setdefault(session, {})
                line = overdue.failed(seen, row['id'], f'{type(error).__name__}: {error}', now)
            if line:
                lines.append(line)
    return lines


def held_for_supervisor(cwd, now=None):
    """What holds the end of the supervisor's turn: the told work that is still open after looking again (R9c)."""
    if limit_s() <= 0:
        return ''
    now = time.time() if now is None else now
    with ledger(cwd) as table:
        sessions = overdue.told(table)
    machine = stalls.Machine(ask=dict) if sessions else None
    for session in sessions:
        where = (util.read_json(base_path(session) + '.json', {}) or {}).get('cwd') or cwd
        try:
            if not kept_still(where):
                with State(session) as state, ledger(where) as table:
                    look(session, where, state, table, now, machine)
        except (Exception, SystemExit):     # the turn is held with what was told; the watcher reports a failing look
            continue
    with ledger(cwd) as table:
        lines = overdue.hold(table) if sessions else ''
    return 'Antes de terminar el turno. ' + lines if lines else ''


def covers(session, agent, now):
    """True when an agent of this session was told or reviewed in the last window: its silence is not told apart."""
    if limit_s() <= 0:
        return False
    data = util.read_json(base_path(session) + '.json', {})
    rec = ((data.get('tasks') if isinstance(data, dict) else None) or {}).get(re.sub(r'^agent-', '', agent)) or {}
    return any(now - (rec.get(k) or 0) < limit_s() for k in ('told', 'reviewed'))


# ---------------------------------------------------------------- the record

def party(session, cwd):
    """Who answers: `supervisor` (holds the supervision of the session's project), `session` (supervised by another) or
    `alone` (no other session supervises it). Without the variable of the CLI it is taken for the session."""
    from . import census, lock as lock_mod
    asker = os.environ.get('CLAUDE_CODE_SESSION_ID') or session
    held = lock_mod.lock_containing(cwd, list(lock_mod.read_locks().values()), session)
    if not held:
        return 'alone'
    owner = {held['session_id']: held}
    if census.local_owner_of(session, owner):
        return 'alone'
    return 'supervisor' if asker != session and census.local_owner_of(asker, owner) else 'session'


def other_product(state, tasks, task, now):
    """True when the session, or a helper of it, produced something in something else not long ago (R8)."""
    seen = [state.get('main') or {}] + [t['rec']['seen'] for t in tasks if t['type'] == 'agent' and t is not task]
    return now - max(s.get('product') or 0 for s in seen) <= settings.OTHER_WORK_IDLE_MIN * 60


def park(state, tasks, task, now):
    found, view = task['found'], task['view']
    if not view['queued']:
        return 'solo se aparca lo que espera en una cola; lo que ejecuta tiene su límite'
    if found['clock'].get('parks'):
        return 'este trabajo ya se aparcó una vez'
    if not other_product(state, tasks, task, now):
        return (f'ni tú ni tus ayudantes habéis producido nada en otra cosa en los últimos '
                f'{settings.OTHER_WORK_IDLE_MIN} min')
    found['clock'].update(parked=now, parks=1, since=view['counted'], reviewed=now)
    return ''


def answer(args, state, tasks, task, session, cwd, now):
    """Record the review of a live task. '' or why it is refused (R5, R6, R8)."""
    rec, found, view = task['rec'], task['found'], task['view']
    mine = found['clock']
    why = exits.badly_written(args, rec.get('records'))
    if why:
        return why
    if args.exit == 'park':
        why = park(state, tasks, task, now)
    elif args.exit:
        why = f'--exit {args.exit} solo vale para una tarea cortada'
    elif args.expect_min:
        why = limits.declare(found, view, args.expect_min, party(session, cwd), rec['seen'], now)
    elif args.verdict == 'correcto':
        gone = 'ya no tiene proceso' in zombie_hint(task, now, stalls.Machine().snap)
        why = exits.untrue(found, view, rec['seen'], rec['start'], rec['seen'].get('stuck', ''), gone)
        if not why:
            before = mine.get('reviewed') or rec['start']
            limits.approved(found, view, (rec['seen'].get('advanced') or 0) > before, now)
    else:
        mine.update(bad=now, reviewed=now)
    if why:
        return why
    records = (rec.get('records') or [])[-9:]
    rec['records'] = records + [{'at': now, 'doing': util.clip(args.doing, 400), 'as_ordered': args.as_ordered,
                                 'verdict': args.verdict, 'did': util.clip(args.did, 400)}]
    rec['reviewed'] = now
    if args.exit or args.expect_min or args.verdict == 'correcto':
        for name in ('due', 'bad', 'told', 'held', 'line'):
            mine.pop(name, None)
        rec.pop('told', None)
        rec.pop('held', None)
        rec.setdefault('inner', {}).update({key: now for key, *_ in view['inner']})
    return ''


def heir_of(args, state, tasks, found, session, cwd):
    """(goal, start) of what `--by` names, or None."""
    for task in tasks:
        if task['id'] == args.by:
            return task['rec']['goal'], task['rec']['start']
    done = (state.get('results') or {}).get(args.by)
    if done:
        return done['goal'], done['start']
    record = cloud_ledger(cwd).get(args.by)
    if record and record.get('state') in ('queued', 'sent', 'done'):
        return goals.goal_of(run_task(args.by, record, session, cwd)), when(record.get('created')) or 0
    return None


def close_case(args, state, tasks, table, goal, session, cwd, now):
    """A way out for a task that was cut: replaced by another, or nobody needs it (R7d, R7e). '' or why not."""
    found = table[goal]
    case = found['case']
    if args.exit == 'replaced':
        heir = heir_of(args, state, tasks, found, session, cwd) if args.by else None
        if not heir:
            return f'--by {args.by}: no hay ninguna tarea viva, terminada bien ni pasada en la nube con ese id'
        if heir[1] < case['at'] - goals.SAME_MOMENT_S:
            return f'--by {args.by} empezó antes de que esta se cortara: no la sustituye'
        if any(e['how'] == 'replaced' and e['by'] == args.by for other in table.values() for e in other['ends']):
            return f'--by {args.by} ya sustituye a otra'
        goals.inherit(table, goal, heir[0], session, args.by, now)
    elif args.exit == 'not-needed':
        if exits.vague(args.reason or ''):
            return '--reason no dice nada concreto: di qué ha pasado para que nadie necesite este trabajo'
        if party(session, cwd) == 'session':
            case.update(quiet=True, reason=util.clip(args.reason, 300))
        else:
            goals.close(found, 'not-needed', session, now, reason=util.clip(args.reason, 300))
            found['clock'] = {}
    else:
        return 'la tarea ya no vive: registra `--exit replaced --by <id>` o `--exit not-needed --reason "…"`'
    return ''


def listing(args, tasks, session, table, now, machine):
    if args.json:
        print(json.dumps([{'id': t['id'], 'type': t['type'], 'title': t['title'], 'start': t['rec']['start'],
                           'testing': t['view']['mode'] == 'test', 'due': t['found']['clock'].get('due'),
                           'records': t['rec'].get('records') or [], 'facts': measure(t, now, machine)}
                          for t in tasks], indent=2, ensure_ascii=False))
        return 0
    for t in tasks:
        word = 'DUE' if t['view']['due'] else 'TEST' if t['view']['mode'] == 'test' else 'OK'
        print(f'{word} {measure(t, now, machine)}')
    for found in cases_of(session, table):
        print(f'CASO {case_line(found)}')
    print(f'review: {len(tasks)} tarea(s) en segundo plano')
    return 0


def cmd_review(args):
    if args.hook:
        return run_hook(args.hook)
    session = args.session or os.environ.get('CLAUDE_CODE_SESSION_ID') or ''
    if not session:
        print('review: falta --session', file=sys.stderr)
        return 2
    saved = util.read_json(base_path(session) + '.json', {})
    cwd = args.dir or (saved.get('cwd') if isinstance(saved, dict) else None) or os.getcwd()
    if args.watch:
        text = watch(session, cwd)
        print(text or 'review: no queda ninguna tarea que vigilar, o ya hay otro vigilante')
        return 0
    now, machine = time.time(), stalls.Machine()
    with State(session) as state, ledger(cwd) as table:
        tasks = look(session, cwd, state, table, now, machine)
        if not args.task:
            return listing(args, tasks, session, table, now, machine)
        wanted = (args.task, re.sub(r'^agent-', '', args.task))
        task = next((t for t in tasks if t['id'] in wanted), None)
        if task:
            why = answer(args, state, tasks, task, session, cwd, now)
        else:
            goal = next((g for g, f in table.items() if f['case'] and f['case']['id'] in wanted
                         and f['case']['session'] == session), None)
            if goal is None:
                print(f'review: {args.task} no es una tarea viva de esta sesión; si ha terminado, no hay nada que '
                      'registrar', file=sys.stderr)
                return 1
            why = close_case(args, state, tasks, table, goal, session, cwd, now)
        if why:
            print(f'review: no se registra, {why}', file=sys.stderr)
            return 2
        mark(session, table, [t for t in tasks if t['found']['clock'].get('due')])
    what = args.exit or args.verdict
    print(f'review: registrada {args.task} ({what}); si sigue viva, la siguiente vence a las {clock(now + limit_s())}')
    return 0


def run_hook(name):
    """`watch` ends with WAKE and the text on stderr, which the hook turns into the exit 2 that wakes the session; `gate`
    prints the block. Any error lets go."""
    try:
        payload = json.loads(sys.stdin.read() or '{}')
        if name == 'gate':
            reason = gate(payload)
            if reason:
                print(json.dumps({'decision': 'block', 'reason': reason}))
            return 0
        text = '' if payload.get('agent_id') else watch(str(payload.get('session_id') or ''), payload.get('cwd') or os.getcwd())
        if text:
            print(text, file=sys.stderr)
            return WAKE
    except (Exception, SystemExit):
        util.hook_log('hook-errors.log', f'review-{name}\n' + __import__('traceback').format_exc().rstrip())
    return 0
