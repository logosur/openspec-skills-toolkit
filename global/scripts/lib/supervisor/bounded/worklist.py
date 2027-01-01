"""The background work of a session (R0): its helpers at any depth, the commands of all its threads, its loose processes,
its detached jobs and its cloud runs. And what each record says about how a helper ended (R0e, R7c)."""
import contextlib
import glob
import json
import os
import re
import time

from .. import human_turns, stalls, transcripts, util, waits
from . import goals, programs, progress

TASK_FILE = re.compile(r'/tasks/([\w-]+)\.output$')
TAIL_BYTES = 4 << 20
STILL_S = 50                    # a closing text may be followed by a call of the same answer
SAW_END_S = 15 * 60             # a wait for a job that finished longer ago than this waits for nothing
HEALS = re.compile(r'limit|overload|connect|timeout|server|unavailable|internal|unknown|5\d\d|429', re.I)
_TAILS = {}


def when(value):
    """A time of a ledger: seconds, or an ISO stamp."""
    return value if util.num(value) is not None else util.parse_ts(value)


def clock(ts):
    return time.strftime('%H:%M', time.localtime(ts))


# ---------------------------------------------------------------- helpers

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


def records_of(session, cwd):
    """The records of the helpers of a session, at any depth of its folder."""
    main = transcripts.session_files(session, cwd)[0]
    base = os.path.dirname(main) if main else os.path.join(transcripts.projects_dir(), transcripts.slug_of(cwd))
    folder = os.path.join(glob.escape(base), glob.escape(session), 'subagents')
    return main, sorted(glob.glob(os.path.join(folder, '**', 'agent-*.jsonl'), recursive=True))


def tail(path):
    """{last, before, calls} of a transcript: its last two records of the conversation, and the names of the calls that the
    last one answers; {} when nothing in it can be read."""
    stat = os.stat(path)
    sign = (stat.st_mtime_ns, stat.st_size)
    if _TAILS.get(path, (None,))[0] == sign:
        return _TAILS[path][1]
    with open(path, 'rb'):
        pass                                    # one that cannot be opened is not an empty one
    found, read = {}, 0
    for line in human_turns.iter_lines_reverse(path):
        read += len(line)
        if read > TAIL_BYTES:
            break
        try:
            record = json.loads(line)
        except ValueError:
            if not found:
                break                           # its last line is broken: nothing is known of its end
            continue
        if not isinstance(record, dict) or record.get('type') not in ('assistant', 'user') or record.get('isMeta'):
            continue
        items = transcripts.content_items(record)
        if not found:
            found = {'record': record, 'items': items, 'calls': []}
            wanted = {i.get('tool_use_id') for i in items if i.get('type') == 'tool_result'}
            if not wanted:
                break
            continue
        found['calls'] += [i.get('name') for i in items if i.get('type') == 'tool_use' and i.get('id') in wanted]
        if found['calls']:
            break
    _TAILS[path] = (sign, found)
    return found


def journal_result(path, agent):
    """The time of the result of a helper in the journal of its workflow, or None."""
    name = os.path.join(os.path.dirname(path), 'journal.jsonl')
    try:
        with open(name, 'rb') as fh:
            for line in fh:
                if b'"result"' in line and agent.encode() in line:
                    record = json.loads(line)
                    if record.get('type') == 'result' and record.get('agentId') == agent:
                        return util.parse_ts(record.get('timestamp')) or os.path.getmtime(name)
    except (OSError, ValueError, AttributeError):
        pass
    return None


def helper_end(path, agent, now, noticed=False):
    """How a helper ended by its record, or None while no end is seen: (`result` | `failed` | `environment` |
    `unhealed` | `owner`, when). An `OSError` is for the caller: the record cannot be read."""
    at = journal_result(path, agent)
    if at:
        return 'result', at
    meta = stalls.meta_of(path)[0]
    seen = tail(path)
    at = os.path.getmtime(path)
    if not seen:
        raise OSError('its record cannot be read')
    record, items = seen['record'], seen['items']
    content = (record.get('message') or {}).get('content')
    text = content if isinstance(content, str) else ' '.join(str(i.get('text') or '') for i in items)
    at = util.parse_ts(record.get('timestamp')) or at
    if meta.get('stoppedByUser'):
        return 'owner', at
    if record['type'] == 'user':
        if text.startswith('[Request interrupted'):
            return 'failed', at
        if 'SubagentHandback' in seen['calls'] and not any(i.get('is_error') for i in items):
            return 'result', at
        return ('result', at) if meta.get('finished') and at <= stalls.meta_of(path)[1] + 5 and not seen['calls'] else None
    if record.get('isApiErrorMessage'):
        kind = f'{record.get("error") or ""}'
        return ('environment' if not kind or HEALS.search(kind) else 'unhealed'), at
    if any(i.get('type') == 'tool_use' for i in items):
        return None
    closed = (record.get('message') or {}).get('stop_reason') in ('end_turn', 'stop_sequence')
    if not (meta.get('finished') or noticed or closed or now - at >= STILL_S):
        return None
    return ('result' if text.strip() else 'failed'), at


def launcher_s(record, parent):
    """True for a message that whoever launched a helper wrote to it: its session, or the helper `parent` that did."""
    origin = record.get('origin') if isinstance(record.get('origin'), dict) else {}
    return origin.get('kind') == 'coordinator' or origin.get('kind') == 'peer' and bool(parent) \
        and parent in (origin.get('from'), origin.get('senderTaskId'))


def given(mine, path, now):
    """Bring `mine['start']` up to what the record of a helper says: the last message that whoever launched it wrote after it had
    finished, or its launch (R16f). A message in the middle of a turn or after a cut, and what anything else sends, move nothing; nor
    does a line that cannot be read. Of a record that lost what was read, only what is left counts."""
    parent = stalls.meta_of(path)[0].get('parentAgentId')
    if os.path.getsize(path) < mine.get('read', 0):
        mine.update(read=0, done=False, start=mine['born'])
    with open(path, 'rb') as fh:
        fh.seek(mine.setdefault('read', 0))
        for line in fh:
            if not line.endswith(b'\n'):
                break
            mine['read'] += len(line)
            if b'"tool_result"' in line:
                continue
            if b'"tool_use"' in line and b'"SubagentHandback"' not in line:
                mine['done'] = False
                continue
            try:
                record = json.loads(line)
                kind, reason = record.get('type'), (record.get('message') or {}).get('stop_reason')
            except (ValueError, AttributeError):
                mine['done'] = False
                continue
            if kind == 'assistant':
                mine['done'] = not record.get('isApiErrorMessage') and (b'"SubagentHandback"' in line or reason in ('end_turn', 'stop_sequence'))
            elif kind == 'user' and mine.get('done') and launcher_s(record, parent):
                at = util.parse_ts(record.get('timestamp'))
                if at and mine['born'] <= at <= now:
                    mine.update(start=at, done=False)


def follow(state, paths):
    """The app takes the records of a session to another folder when the session goes to another worktree. A helper is its id:
    whatever was kept under the place where its record was goes to where it is today. One that is nowhere stays as it was."""
    today, here = {os.path.basename(p): p for p in paths}, set(paths)

    def place_of(path):
        return path if path in here else today.get(os.path.basename(path or ''), path)
    known = state['helpers']
    for path in [p for p in known if place_of(p) != p]:
        old, new = known.pop(path), place_of(path)
        known[new] = {**old, **known.get(new, {})}
    state['origins'] = {mark: place_of(path) for mark, path in state.get('origins', {}).items()}
    for rec in (state.get('tasks') or {}).values():
        rec.update({key: place_of(rec[key]) for key in ('path', 'parent') if rec.get(key)})


def helpers(paths, cwd, now, known, alive_since, notices):
    """(tasks, {id: (how it ended, when)}). `known` is the table of the helpers seen before: a record that is lost leaves a task
    and not a hole."""
    found, ended = [], {}
    for path in dict.fromkeys(paths + list(known)):
        agent = re.sub(r'^agent-', '', os.path.basename(path)[:-len('.jsonl')])
        mine, broken = known.get(path), ''
        try:
            written = os.path.getmtime(path)
            if mine is None:
                start = first_record(path)[0]
                if start is None or written < alive_since:
                    continue                    # it was over before this process of its session began
                mine = known[path] = {'start': start, 'born': start, 'id': agent, 'order': goals.alike(first_record(path)[1]),
                                      'title': util.clip(stalls.meta_of(path)[0].get('description'), 50)}
            mine['written'] = written
            how = helper_end(path, agent, now, agent in notices)
        except OSError:
            how, broken, seen = None, 'no se puede leer su registro', util.file_mtime(path)
            if mine is None:
                if seen < alive_since:
                    continue
                # never read: it is in the list as one that cannot be looked at, and read again at the next look (R13)
                mine = {'start': min(seen, stalls.meta_of(path)[1] or seen), 'id': agent, 'title': util.clip(stalls.meta_of(path)[0].get('description'), 50),
                        'order': agent, 'written': seen}
            else:
                mine.update(start=mine.get('born', mine['start']), read=0, done=False)      # never fresh: read whole when it can be
        if how is None and mine.get('written', now) < alive_since and not broken:
            how = 'environment', mine['written']        # it died with the process of its session
        if how:
            ended[agent] = how
            continue
        if 'born' in mine:
            with contextlib.suppress(OSError):
                given(mine, path, now)
        found.append({'id': agent, 'type': 'agent', 'title': mine['title'], 'cwd': cwd, 'command': '', 'start': mine['start'],
                      'commands': [], 'path': path, 'output': '', 'parent': '', 'broken': broken, 'order': mine['order'],
                      'born': mine.get('born')})
    return found, ended


# ---------------------------------------------------------------- commands

def stdout_of(snap, pid):
    try:
        path = os.readlink(os.path.join(snap.root, str(pid), 'fd', '1'))
    except OSError:
        return ''
    return path if path.startswith('/') and not path.startswith('/dev/') else ''


def in_turn(path, command, since):
    """True unless the call that launched `command` in this thread asked to run it in the background."""
    for line in human_turns.readable(path):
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
    return True


def origin_of(command, start, main, paths, cache, mark):
    """'' for a command of the thread of the session, or the path of the helper that launched it."""
    if mark not in cache:
        wanted, unread = {command.strip()}, False
        cache[mark] = ''
        for path in [main] + sorted(paths, key=util.file_mtime, reverse=True):
            try:
                if path:
                    with open(path, 'rb'):
                        pass
                if path and stalls.launched(path, wanted, start - 60):
                    cache[mark] = '' if path == main else path
                    break
            except OSError:
                unread = True
        else:
            if unread:                          # it may be of the one that could not be read: asked again at the next look
                return cache.pop(mark)
    return cache[mark]


def process_id(snap, pid):
    """The name of a process without a task file. It counts from the start of the machine: the clock may go back."""
    return f'{pid}:{int(snap.procs[pid]["start"] - snap.boot)}'


def command_task(snap, pid, command, cwd, parent=''):
    output = stdout_of(snap, pid)
    named = TASK_FILE.search(output)
    start = snap.procs[pid]['start']
    return {'id': named.group(1) if named else process_id(snap, pid), 'type': 'command',
            'title': stalls.head(command, 80), 'command': command, 'cwd': snap.cwd(pid) or cwd, 'start': start,
            'commands': [(pid, command)], 'output': output, 'parent': parent}


def commands(session, cwd, snap, cli, main, paths, origins):
    """The commands below the process of a session, those that only wait for a job apart: (tasks, waits)."""
    out, waiting, marks = [], [], set()
    for pid, command in waits.commands_under(snap, cli):
        if programs.only_watcher(session, pid, snap):
            continue
        start, mark = snap.procs[pid]['start'], process_id(snap, pid)
        marks.add(mark)
        task = command_task(snap, pid, command, cwd, origin_of(command, start, main, paths, origins, mark))
        target = programs.waited_job(command)
        (waiting if target else out).append(dict(task, target=target))
    for mark in set(origins) - marks:
        del origins[mark]
    return out, waiting


def nobody_s(snap, pid, cwd):
    """True for a tree that nobody launched as work (D13)."""
    def unfinished(tool, target):
        if tool == 'heavy-job':
            return waits.detached_state(target, snap)[0] in ('queued', 'running')
        return waits.cloud_run_state(target, cwd) in ('queued', 'sent')
    return programs.nobody_s(snap, pid, unfinished)


def loose(session, cwd, snap, covered):
    """The processes that a command of the session left on their own (R0d), once for each tree."""
    out, taken = [], set()

    for pid in sorted(programs.started_by(snap).get(session, [])):
        if pid in covered or pid in taken or nobody_s(snap, pid, cwd):
            continue
        taken |= snap.subtree(pid)
        argv = snap.procs[pid]['argv']
        if not argv:
            continue
        shell = len(argv) > 2 and programs.name_of(argv[0]) in programs.SHELLS and argv[1] == '-c'
        command = waits.bash_tool_command(argv) or (argv[2] if shell else ' '.join(argv))
        if programs.only_watcher(session, pid, snap):
            continue
        out.append(dict(command_task(snap, pid, command, cwd), id=process_id(snap, pid), loose=True))
    return out


# ---------------------------------------------------------------- jobs and runs

def job_task(job, info, cwd, snap):
    root = os.path.join(waits.detached_root(), job)
    runner = (util.read_json(os.path.join(root, 'runner.json'), {}) or {}).get('pid')
    command = ' '.join(info.get('argv') or [])
    return {'id': job, 'type': 'job', 'title': stalls.head(command, 80), 'command': command, 'cwd': info.get('cwd') or cwd,
            'start': when(info.get('requested_ts')) or time.time(), 'commands': [(runner, command)] if runner in snap.procs else [],
            'jobs': [job], 'output': os.path.join(root, 'log'), 'parent': ''}


def jobs(session, cwd, snap, wanted):
    """The detached jobs that name the session, and those it waits for, while they are queued or run."""
    out, root = [], waits.detached_root()
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return out
    for job in names:
        if os.path.exists(os.path.join(root, job, 'exit.json')):
            continue
        info = util.read_json(os.path.join(root, job, 'job.json'), None)
        if isinstance(info, dict) and (job in wanted or info.get('session') == session) \
                and waits.detached_state(job, snap)[0] in ('queued', 'running'):
            out.append(job_task(job, info, cwd, snap))
    return out


def cloud_ledger(cwd):
    data = util.read_json(os.path.join(waits.cloud_state_dir(), goals.key_of(cwd) + '.json'), {})
    table = data.get('runs') if isinstance(data, dict) else None
    return {k: v for k, v in (table if isinstance(table, dict) else {}).items() if isinstance(v, dict)}


def cloud_work(record):
    """The order a run stands for, so that asking for it again is the same work."""
    return f'cloud-tests request {record.get("suite") or record.get("command") or ""}'.strip()


def run_task(run, record, cwd):
    return {'id': run, 'type': 'run', 'title': f'{cloud_work(record)} ({run})', 'command': f'cloud-tests wait {run}',
            'work': cloud_work(record), 'cwd': cwd, 'start': when(record.get('created')) or time.time(), 'commands': [],
            'runs': [run], 'output': '', 'parent': '', 'state': record.get('state'), 'sent': when(record.get('dispatched')),
            'usual': usual_run(record, cwd)}


def usual_run(record, cwd):
    """The seconds of the last good runs of the same suite."""
    good = [(when(r['finished']), when(r['finished']) - when(r['dispatched'])) for r in cloud_ledger(cwd).values()
            if r.get('suite') == record.get('suite') and r.get('state') == 'done' and when(r.get('dispatched'))
            and when(r.get('finished')) and (r.get('result') if isinstance(r.get('result'), dict) else {}).get('exit') == 0]
    return [seconds for _, seconds in sorted(good)[-goals.KEPT:]]


def cloud_runs(session, cwd, wanted):
    return [run_task(run, record, cwd) for run, record in sorted(cloud_ledger(cwd).items())
            if (run in wanted or record.get('requester') == session) and record.get('state') in ('queued', 'sent')]


def waits_for_nothing(target, cwd, snap, now):
    """True when what a wait names is not in any record, or finished long enough ago (R2e)."""
    kind, name = target
    if kind == 'job':
        state, info = waits.detached_state(name, snap)[:2]
        if state == 'finished':
            return now - (when(info.get('ended')) or 0) >= SAW_END_S
        return state in ('unknown', 'dead')
    record = cloud_ledger(cwd).get(name)
    if record is None:
        return waits.cloud_run_state(name, cwd) is None
    return record.get('state') not in ('queued', 'sent') and now - (when(record.get('finished')) or 0) >= SAW_END_S


def carries_a_run(work, cwd):
    """True for the job that executes on this machine a run of `cloud-tests`: one piece of work, and its run names it (R0c)."""
    run = work['type'] == 'job' and re.search(r' here-run (\S+)', work['command'])
    return bool(run) and (cloud_ledger(cwd).get(run[1]) or {}).get('state') in ('queued', 'sent')


# ---------------------------------------------------------------- the list

def tasks_of(session, cwd, now, machine, state):
    """(tasks, {helper id: how it ended}) of a session. `state` keeps its helpers and who launched each command."""
    snap, cli = machine.snap, machine.cli_pids.get(session)
    out, ended, waiting, covered, main = [], {}, [], set(), None
    known = state.setdefault('helpers', {})
    thread, paths = records_of(session, cwd)
    follow(state, paths)
    if cli is not None:
        main = thread
        out, ended = helpers(paths, cwd, now, known, snap.procs[cli]['start'], state.get('notices') or {})
        mine, waiting = commands(session, cwd, snap, cli, main, list(known), state['origins'])
        out += mine
        covered |= snap.subtree(cli)
    wanted = {t['target'][1] for t in waiting}
    works = jobs(session, cwd, snap, wanted) + cloud_runs(session, cwd, wanted)
    for work in works:
        for pid, _ in work['commands']:
            covered |= snap.subtree(pid)
        work['waiters'] = [(t['id'], t['parent']) for t in waiting if t['target'][1] == work['id']]
    works = [w for w in works if not carries_a_run(w, cwd)]
    followed = {w['id'] for w in works}
    for task in waiting:
        if task['target'][1] not in followed and waits_for_nothing(task['target'], cwd, snap, now):
            out.append(dict(task, nothing=True))
    return out + loose(session, cwd, snap, covered) + works, ended, main


def call_end(path, command, since):
    """(exit code, time, text) of the result of a command that a thread ran in its own turn, or None without one."""
    results = {}
    for line in human_turns.readable(path):
        ts = transcripts._line_ts(line)
        if ts is not None and ts < since:
            break
        if b'"tool_result"' not in line and b'"tool_use"' not in line:
            continue
        try:
            items = transcripts.content_items(json.loads(line))
        except ValueError:
            continue
        for item in items:
            if item.get('type') == 'tool_result':
                results.setdefault(item.get('tool_use_id'), (item, ts))
            elif item.get('type') == 'tool_use' and str((item.get('input') or {}).get('command', '')).strip() == command.strip():
                item, ts = results.get(item.get('id'), (None, None))
                seen = stalls.result_of(item) if item else None
                if not seen or seen['background'] or seen['refused']:
                    return None
                content = item.get('content')
                text = content if isinstance(content, str) else ' '.join(str(c.get('text') or '') for c in content or [])
                return (seen['code'] or 1 if seen['error'] else 0), ts, text
    return None


# ---------------------------------------------------------------- the queues

_MOVES = {}


def moves():
    """{pool: the last time a job of it began or ended}, from the history of `heavy-job`."""
    path = os.path.expanduser(os.environ.get('HEAVY_JOB_HISTORY') or '~/.local/state/heavy-job/history.jsonl')
    try:
        stat = os.stat(path)
        if _MOVES.get('sign') == (path, stat.st_mtime_ns, stat.st_size):
            return _MOVES['pools']
        with open(path, 'rb') as fh:
            fh.seek(max(0, stat.st_size - (512 << 10)))
            lines = fh.read().split(b'\n')
    except OSError:
        return {}
    pool_of, pools = {}, {}
    for line in lines:
        try:
            event = json.loads(line)
            if event.get('pool'):
                pool_of[event['job']] = event['pool']
            if event.get('event') in ('admitted', 'ended'):
                pools[pool_of.get(event['job'], 'heavy')] = float(event['t'])
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    _MOVES.update(sign=(path, stat.st_mtime_ns, stat.st_size), pools=pools, pool_of=pool_of)
    return pools


def cloud_moved(cwd):
    """The last time a run of the cloud began or ended, by the ledger of this project."""
    return max([when(r.get(k)) or 0 for r in cloud_ledger(cwd).values() for k in ('dispatched', 'finished')
                if r.get('state') != 'superseded' or k == 'dispatched'] + [0])


def place(task, pids, machine):
    """{pool, entry} of a task in the queue of the machine, {pool: 'nube'} of a run that waits for its turn, or None."""
    if task['type'] == 'run':
        return {'pool': 'nube', 'entry': None} if task.get('state') == 'queued' else None
    for entry in machine.queue():
        if entry.get('pid') in pids or task['id'] in (entry.get('detached'), entry.get('job')):
            moves()
            return {'pool': entry.get('pool') or _MOVES.get('pool_of', {}).get(entry.get('job')) or 'heavy', 'entry': entry}
    if task['type'] == 'job' and waits.detached_state(task['id'], machine.snap)[0] == 'queued':
        return {'pool': 'heavy', 'entry': None}
    return None
