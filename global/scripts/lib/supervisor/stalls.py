"""WAITLOOP: a session whose own thread only waits and makes no progress. Its agents are reviewed by the session
that launched them (`reviews.py`, which reads the transcripts with the functions of this module).

A transcript that grows is not progress: a wait cut into pieces of three minutes writes to it for hours. So a live
thread is judged by itself, by what its tool calls did:

- progress: a file written, a commit, a command that does work and ended, real work seen running by an earlier poll;
- waiting: `sleep`, poll loops, `heavy-job wait`, `cloud-tests wait`, and a job that is still in a queue;
- neither: reads, searches and the model's own time. They never raise the signal, and never clear it.

A thread is stalled when nothing progressed for `stall_window_min` minutes, at least `stall_wait_share` of that window
went into waiting, it is waiting right now, and nothing it launched or waits for is really running. The transcripts are
read backwards and only as far as the newest progress; processes and the machine queue are asked only about the
threads that pass that first test. See the change `detect-stalled-child-agents`."""
import json
import os
import re
import time

from . import human_turns, settings, told as told_memory, transcripts, util, waitparse, waits

LIVE_FILE_S = 3 * 3600          # an agent silent for longer is not looked at (the horizon of SUBAGENT_SILENT)
HORIZON_S = 2 * 3600            # how far back the newest progress is searched
SCAN_MAX_BYTES = 4 * 1024 * 1024
LAUNCH_MAX_BYTES = 16 * 1024 * 1024
CHUNK = 64 * 1024
KEEP_S = 48 * 3600
MAIN = 'main'
WRITERS = ('Write', 'Edit', 'MultiEdit', 'NotebookEdit')
WAIT_TOOLS = ('TaskOutput', 'BashOutput', 'AgentOutputTool')
AGENT_TOOLS = ('Agent', 'Task')
FILTERS = ('python', 'python3', 'node', 'perl', 'ruby')      # after a pipe they only format what they read
# a command that changes something although waitparse files its first word under readers or probes
CHANGES = re.compile(r'(?<![\w-])(?:sed\s+(?:-\w+\s+)*(?:-i|--in-place)|git\s+(?:-C\s+\S+\s+)?(?:add|am|apply|checkout|'
                     r'cherry-pick|commit|merge|mv|push|rebase|reset|restore|revert|rm|stash|switch)|docker\s+build)(?![\w-])')
WRITES = re.compile(r'(?<![<>&\d=-])>{1,2}\s*(?!/dev/null|&|\()[^\s;&|<>]|<<-?\s*[\'"]?\w+')
# a program that stays up by design: alive says nothing about progress
SERVICES = re.compile(r'(?<![\w-])(?:http\.server|runserver|vite|storybook|(?:run|yarn|pnpm|next|astro)\s+(?:dev|start|serve)|'
                      r'php\s+-S|flutter\s+run|logs\s+(?:\S+\s+){0,6}(?:-f|--follow)|heavy-job\s+hold)(?![\w-])')
BACKGROUND = re.compile(r'running in (?:the )?background|moved to the background|background with ID', re.I)
EXIT_CODE = re.compile(r'exit code (\d+)', re.I)
QUEUE_EXITS = (75, 76, 79)      # heavy-job and cloud-tests: it never got its turn
NOTICE = re.compile(rb'<tool-use-id>(\w+)</tool-use-id>')
# what comes before the words that matter: `cd <dir> &&` and `NAME=value;`
LEAD = re.compile(r'^(?:\s*(?:cd\s+\S+|\w+=(?:"[^"]*"|\'[^\']*\'|[^\s;&|"\'$]*))\s*(?:&&|;|\n)\s*)+')
_SCANS = {}
_METAS = {}


# ---------------------------------------------------------------- one command

def head(command, limit):
    return util.clip(LEAD.sub('', command) or command, limit)


def works(command):
    """True when a command without waits does something: changes files, builds, runs a script. Reads and probes do not."""
    if CHANGES.search(command) or WRITES.search(command):
        return True
    text = command.strip()
    ctx = {'bound': None, 'bound_src': None, 'direct': True, 'in_loop': False, 'top': (0, len(text)), 'sole': True,
           'depth': 0, 'variables': {}}
    scan = waits.Scan()
    try:
        for seg in waitparse.split(text, 0, len(text)):
            for n, (a, b) in enumerate(seg['stages']):
                ws = waitparse.words(text, a, b)[0]
                if n and ws and waitparse.command_name(ws[0]['v']) in FILTERS:
                    continue
                waits.analyze_stage(text, a, b, ctx, scan)
    except (RecursionError, KeyError, IndexError):
        return True
    return scan.work


def kind_of(name, args, took):
    """('wait' | 'work' | 'read', command) of one tool call that took (or has been taking) `took` seconds."""
    if name in WRITERS:
        return 'work', ''
    if name in WAIT_TOOLS:
        return ('wait' if args.get('block', True) else 'read'), name
    if name != 'Bash' or not isinstance(args.get('command'), str):
        return 'read', ''
    command = args['command']
    wait = waits.parse_wait(command)
    if wait is None:
        return ('work' if works(command) else 'read'), command
    if wait['works']:
        return 'read', command
    if wait['compound'] and wait['bound_s'] is not None and wait['bound_s'] < took / 2:
        return 'work', command              # a build with a short sleep at its end
    if CHANGES.search(command):
        return 'mixed', command
    return 'wait', command


# ---------------------------------------------------------------- one transcript

def result_of(item):
    content = item.get('content')
    if isinstance(content, list):
        content = ' '.join(str(c.get('text') or '') for c in content if isinstance(c, dict))
    text = str(content or '')
    code = EXIT_CODE.search(text[:200]) if item.get('is_error') else None
    return {'background': bool(BACKGROUND.search(text[:400])), 'code': int(code.group(1)) if code else None,
            'refused': bool(item.get('is_error')) and code is None, 'error': text[:300] if item.get('is_error') else ''}


def scan(path, now, main=False, since=None):
    """What a thread did since its newest progress, reading backwards, or None when it cannot be read:
    {ended, dialog, progress, how, last, calls, pending}. `calls` are its waits and its work without an end, newest
    first; `pending` are the calls without a result. With `since` it reads everything the thread did after that moment
    in its current run (an agent woken again after it answered starts a new one) and `every` lists all its calls."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    sig = (st.st_mtime_ns, st.st_size)
    hit = _SCANS.get(path)
    if since is None and hit and hit[0] == sig:
        return hit[1]
    limit, horizon = (SCAN_MAX_BYTES, now - HORIZON_S) if since is None else (LAUNCH_MAX_BYTES, since)
    out = {'ended': None, 'dialog': False, 'progress': None, 'how': '', 'last': None, 'calls': [], 'pending': [],
           'since': None, 'every': []}
    results, notices, seen = {}, {}, 0
    for line in human_turns.iter_lines_reverse(path, CHUNK):
        seen += len(line)
        if seen > limit:
            break
        if line.startswith(b'{"type":"api-request-blob"'):
            continue
        if b'<task-notification>' in line and b'"tool_use"' not in line and b'"tool_result"' not in line:
            for m in NOTICE.finditer(line):
                notices.setdefault(m.group(1).decode(), (transcripts._line_ts(line), line))
        if b'"assistant"' not in line and b'"user"' not in line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict) or rec.get('type') not in ('assistant', 'user') or rec.get('isCompactSummary') \
                or (main and rec.get('isSidechain')):
            continue
        ts = util.parse_ts(rec.get('timestamp'))
        if ts is None:
            continue
        items = transcripts.content_items(rec)
        kinds = {it.get('type') for it in items}
        if out['ended'] is None:
            content = (rec.get('message') or {}).get('content')
            text = content if isinstance(content, str) else ' '.join(str(it.get('text') or '') for it in items)
            out['last'] = ts
            out['ended'] = 'tool_use' not in kinds if rec['type'] == 'assistant' else text.startswith('[Request interrupted')
        elif since is not None and rec['type'] == 'assistant' \
                and (rec.get('message') or {}).get('stop_reason') in ('end_turn', 'stop_sequence'):
            break                               # the answer that closed its previous run
        if ts < horizon:
            break
        out['since'] = ts
        if rec['type'] == 'user':
            for it in items:
                if it.get('type') == 'tool_result':
                    results.setdefault(it.get('tool_use_id'), (ts, result_of(it)))
            continue
        for it in items:
            if it.get('type') == 'tool_use':
                note_call(out, it, ts, results, notices, now)
        if since is None and out['progress'] is not None:
            break
    if since is None:
        _SCANS[path] = (sig, out)
    return out


def note_call(out, item, ts, results, notices, now):
    name, args = str(item.get('name') or ''), item.get('input') if isinstance(item.get('input'), dict) else {}
    end, result = results.get(item.get('id'), (None, None))
    kind, command = kind_of(name, args, (end or now) - ts)
    call = {'id': item.get('id'), 'name': name, 'kind': kind, 'command': command, 'start': ts, 'end': end}
    out['every'].append(dict(call, error=(result or {}).get('error', '')))
    if result is None:
        if name == 'AskUserQuestion' or name.startswith(transcripts.HUMAN_TOOLS):
            out['dialog'] = True
        out['pending'].append(call)
    if kind in ('work', 'mixed'):
        if (result or {}).get('refused'):
            return                          # a hook or the CLI turned it down: it never ran
        done, code = end, (result or {}).get('code')
        if (result or {}).get('background') or args.get('run_in_background'):
            done, line = notices.get(item.get('id'), (None, b''))
            m = EXIT_CODE.search(line.decode('utf-8', 'replace'))
            code = int(m.group(1)) if m else None
        if done is not None and code not in QUEUE_EXITS:
            if out['progress'] is None or done > out['progress']:
                out['progress'], out['how'] = done, head(command, 60) or name
            return
        call['kind'] = 'wait' if code in QUEUE_EXITS else 'open' if kind == 'work' else 'wait'
    if call['kind'] in ('wait', 'open'):
        out['calls'].append(call)


def waited(calls, start, now, kinds):
    """Seconds of [start, now] inside calls of those kinds; calls that overlap count once."""
    total, reach = 0.0, start
    for a, b in sorted((max(c['start'], start), min(c['end'] or now, now)) for c in calls if c['kind'] in kinds):
        if b > reach:
            total += b - max(a, reach)
            reach = b
    return total


# ---------------------------------------------------------------- threads of a session

def meta_of(path):
    """(meta record, its mtime) the CLI keeps next to an agent's transcript; ({}, 0) without one."""
    name = path[:-len('.jsonl')] + '.meta.json'
    mtime = util.file_mtime(name)
    hit = _METAS.get(name)
    if not hit or hit[0] != mtime:
        data = util.read_json(name, {})
        hit = _METAS[name] = (mtime, data if isinstance(data, dict) else {})
    return hit[1], mtime


def threads(row, now, cli_start=None):
    """The live threads of a session: [{path, agent, title, scan}]. An agent the CLI marked finished, one whose last
    record closes its turn, and one that was writing before the CLI process started (it died with the old process) are out."""
    main, subs = transcripts.session_files(row.get('cli'), row.get('cwd'))
    out = []
    for path in subs + ([main] if main else []):
        mtime = util.file_mtime(path)
        if not mtime or now - mtime > LIVE_FILE_S or (cli_start and mtime < cli_start):
            continue
        meta = {}
        if path != main:
            meta, written = meta_of(path)
            if meta.get('finished') and mtime <= written + 5:
                continue
        found = scan(path, now, main=path == main)
        if found is None or found['ended'] is not False:
            continue
        out.append({'path': path, 'agent': MAIN if path == main else os.path.basename(path)[:-len('.jsonl')],
                    'title': util.clip(meta.get('description'), 50), 'scan': found, 'mtime': mtime})
    return out


def launched(path, wanted, since):
    """The commands of `wanted` that this thread launched after `since`, reading backwards."""
    found, seen = set(), 0
    for line in human_turns.iter_lines_reverse(path):
        seen += len(line)
        if seen > LAUNCH_MAX_BYTES or found == wanted:
            break
        if b'"tool_use"' not in line or b'"assistant"' not in line:
            continue
        ts = transcripts._line_ts(line)
        if ts is not None and ts < since:
            break
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        for it in transcripts.content_items(rec):
            command = (it.get('input') or {}).get('command') if isinstance(it.get('input'), dict) else None
            if isinstance(command, str) and command.strip() in wanted:
                found.add(command.strip())
    return found


class Machine:
    """Processes and the machine queue, read once per round and only when a thread needs them."""

    def __init__(self, snap=None, ask=None):
        self._snap, self._state, self._pids, self._ask = snap, None, None, ask

    @property
    def snap(self):
        if self._snap is None:
            self._snap = waits.snapshot()
        return self._snap

    @property
    def cli_pids(self):
        if self._pids is None:
            self._pids = waits.cli_pids(self.snap)
        return self._pids

    @property
    def state(self):
        if self._state is None:
            from . import providers
            self._state = (self._ask or providers.heavy_job_state)() or {}
        return self._state

    def pools(self):
        return [p for p in (self.state, self.state.get('light'), self.state.get('short')) if isinstance(p, dict)]

    def queue(self):
        return [e for p in self.pools() for e in p.get('queue') or [] if isinstance(e, dict)]

    def holders(self):
        """pid -> holder of every slot in use."""
        out = {}
        for pool in self.pools():
            for slot in pool.get('slots') or []:
                holder = slot.get('holder') if isinstance(slot, dict) else None
                for name in ('pid', 'wrapper_pid'):
                    if isinstance(holder, dict) and holder.get(name):
                        out[holder[name]] = holder
        return out


def queue_words(entry, now):
    since = util.parse_ts(entry.get('queued'))
    return (f'cola de heavy-job (puesto {entry.get("position", "?")}, «{util.clip(entry.get("label"), 40)}»'
            + (f', {util.span(now - since)} en cola' if since else '') + ')')


def process_state(pids, machine, now):
    """('queued', words) | ('running', words) | None for a set of processes, by the machine queue."""
    for entry in machine.queue():
        if entry.get('pid') in pids:
            return 'queued', queue_words(entry, now)
    for pid, holder in machine.holders().items():
        if pid in pids:
            return ('service' if holder.get('mode') == 'hold' else 'running'), util.clip(holder.get('label'), 40)
    return None


def cloud_runs(command, cwd):
    """{run: state} of the cloud runs in flight that a command asks about without naming them (`cloud-tests status`, with
    or without a `grep` of the end of an id), from the ledger of the project of `cwd`."""
    from . import projects
    if 'cloud-tests' not in command:
        return {}
    ledger = util.read_json(os.path.join(waits.cloud_state_dir(), projects.resolve(cwd)['key'] + '.json'), {})
    runs = ledger.get('runs') if isinstance(ledger, dict) else None
    flying = {run: e['state'] for run, e in (runs if isinstance(runs, dict) else {}).items()
              if isinstance(e, dict) and e.get('state') in ('queued', 'sent')}
    return {run: state for run, state in flying.items() if run[-4:] in command} or flying


def target_state(wait, pid, machine, now, cwd, command=''):
    """The state of what a wait waits for, when it can be told: a detached job, a cloud run, or the file it reads."""
    if pid is not None:
        wait = waits.resolve_variable_targets(wait, pid, machine.snap)[0]
        cwd = machine.snap.cwd(pid) or cwd
    for job in wait['jobs']:
        state = waits.detached_state(job, machine.snap)[0]
        if state == 'queued':
            entry = next((e for e in machine.queue() if job in (e.get('detached'), e.get('job'))), None)
            return 'queued', queue_words(entry, now) if entry else f'cola de heavy-job (trabajo {job})'
        if state == 'running':
            return 'running', job
    runs = {run: waits.cloud_run_state(run, cwd) for run in wait['runs']} or cloud_runs(command, cwd)
    for state, verdict, words in (('sent', 'running', '%s'), ('queued', 'queued', 'cola de la nube (%s)')):
        run = next((r for r, s in runs.items() if s == state), None)
        if run:
            return verdict, words % run
    inside = machine.snap.subtree(pid) if pid is not None else set()
    for path in wait['content']:
        holders = machine.snap.holders(os.path.realpath(waits.resolve_path(path, cwd))) - inside
        if holders:
            around = set().union(*(machine.snap.subtree(h) | machine.snap.ancestors(h) for h in holders))
            found = process_state(around, machine, now)
            if found and found[0] != 'service':
                return found
            return 'running', os.path.basename(path)
    return None


def activity(thread, row, machine, now):
    """('running' | 'queued' | '', words) of what a thread launched and has alive, or waits for."""
    snap, cli_pid = machine.snap, machine.cli_pids.get(row.get('cli'))
    live = [(pid, cmd.strip()) for pid, cmd in waits.commands_under(snap, cli_pid)] if cli_pid else []
    own = {c['command'].strip() for c in thread['scan']['calls'] + thread['scan']['pending'] if c['command']}
    missing = {cmd for _, cmd in live} - own
    if missing:
        since = min(snap.procs[pid]['start'] for pid, cmd in live if cmd in missing) - 60
        own |= launched(thread['path'], missing, since)
    queued = ''
    found = []
    for pid, cmd in live:
        if cmd not in own:
            continue
        state = process_state(snap.subtree(pid), machine, now)
        if state is None:
            wait = waits.parse_wait(cmd)
            if wait is not None and wait['compound'] and wait['bound_s'] is not None \
                    and now - snap.procs[pid]['start'] > 2 * wait['bound_s']:
                state = 'running', util.clip(cmd, 40)          # its own work outlasts its wait
            elif wait is not None:
                state = target_state(wait, pid, machine, now, row.get('cwd'), cmd)
            elif not SERVICES.search(cmd) and works(cmd):
                state = 'running', util.clip(cmd, 40)
        found.append(state)
    if not any(found):
        waiting = next((c for c in thread['scan']['calls'] if c['kind'] == 'wait' and c['command']), None)
        wait = waits.parse_wait(waiting['command']) if waiting else None
        if wait:
            found.append(target_state(wait, None, machine, now, row.get('cwd'), waiting['command']))
    for state in found:
        if state and state[0] == 'running':
            return state
        if state and state[0] == 'queued':
            queued = queued or state[1]
    return ('queued', queued) if queued else ('', '')


# ---------------------------------------------------------------- the verdict

def measure(thread, now, window_s, worked=None, queued=False):
    """(since, waited seconds of the window) of a thread: `since` is its newest progress, or real work an earlier
    poll saw running, or the oldest record read when there is neither."""
    found = thread['scan']
    since = max(t for t in (found['progress'], worked, found['since'], 0) if t is not None)
    kinds = ('wait', 'open') if queued else ('wait',)
    return since, waited(found['calls'], max(now - window_s, since), now, kinds)


def judge(thread, row, machine, now, worked=None, window_s=None, share=None):
    """{state, since, waited_s, why} of a live thread: `stalled`, `running` (what it waits for really runs) or `ok`."""
    window_s = window_s or settings.STALL_WINDOW_MIN * 60
    share = share or settings.STALL_WAIT_SHARE
    found = thread['scan']
    since, most = measure(thread, now, window_s, worked, queued=True)
    out = {'state': 'ok', 'since': since, 'waited_s': most, 'why': ''}
    if found['dialog'] or now - since < window_s or most < share * window_s:
        return out
    if not any(c['kind'] in ('wait', 'open', 'mixed') for c in found['pending']):
        return out                          # between two calls: the next poll sees what it does
    state, why = activity(thread, row, machine, now)
    out['why'] = why
    if state == 'running':
        return dict(out, state='running')
    out['waited_s'] = measure(thread, now, window_s, worked, queued=state == 'queued')[1]
    if out['waited_s'] >= share * window_s:
        out['state'] = 'stalled'
    return out


def name_of(row, thread):
    return f'{row["id"]} {thread["agent"]}' + (f' «{thread["title"]}»' if thread['title'] else '')


def stalled_line(row, thread, verdict, now):
    last = next((c['command'] for c in thread['scan']['calls'] if c['command']), '')
    clock = time.strftime('%H:%M', time.localtime(verdict['since']))
    return (f'WAITLOOP {name_of(row, thread)} sin avance desde las {clock} ({util.span(now - verdict["since"])}), '
            f'{util.span(verdict["waited_s"])} de los últimos {settings.STALL_WINDOW_MIN} min esperando'
            + (f' en {verdict["why"]}' if verdict['why'] else '') + f' «{head(last, 80)}»')


def survey(rows, now=None, machine=None, worked=None):
    """[(row, thread, verdict)] of every live thread of the live sessions of `rows`."""
    now = time.time() if now is None else now
    machine = machine or Machine()
    worked = worked or {}
    out = []
    for row in rows:
        pid = machine.cli_pids.get(row.get('cli')) if row.get('live') else None
        if pid is None:
            continue
        mine = threads(row, now, machine.snap.procs[pid]['start'])
        for thread in mine:
            verdict = judge(thread, row, machine, now, worked.get(thread['path']))
            if thread['agent'] == MAIN and verdict['state'] == 'stalled' and len(mine) > 1:
                verdict['state'] = 'running'        # its agents are judged by themselves: waiting for them is its job
                verdict['why'] = 'sus ayudantes'
            out.append((row, thread, verdict))
    return out


# ---------------------------------------------------------------- the watcher

def state_path(key):
    return os.path.join(util.home(), 'announced', f'{key}.stalled.json')


def read_state(key):
    data = util.read_json(state_path(key), {})
    data = data if isinstance(data, dict) else {}
    return {name: {k: v for k, v in (data.get(name) if isinstance(data.get(name), dict) else {}).items()
                   if util.num(v) is not None} for name in ('told', 'worked')}


def poll(project, owner_id, rows, now=None, snap=None, ask=None):
    """One poll of the watcher: the WAITLOOP lines due, for the own thread of each session (it cannot review itself).
    Each episode is told once, also across re-armed watchers: a thread is told again only after it progressed and
    stopped anew. `ask` answers the state of the machine queue (the watcher shares one reading a minute: each one is a
    process)."""
    from . import lock as lock_mod
    now = time.time() if now is None else now
    key = project['key']
    state = read_state(key)
    before = json.dumps(state, sort_keys=True)
    lines, due, machine = [], [], Machine(snap, ask)
    for row, thread, verdict in survey(rows, now, machine, state['worked']):
        path = thread['path']
        if row['id'] == owner_id or thread['agent'] != MAIN:
            continue
        if verdict['state'] == 'running':
            state['worked'][path] = now
            continue
        told = state['told'].get(path)
        if verdict['state'] == 'stalled' and (told is None or verdict['since'] > told) \
                and not waits.driven_by_developer(row, now):
            due.append(path)
            lines.append(stalled_line(row, thread, verdict, now))
    state = {name: {k: v for k, v in table.items() if now - v < KEEP_S} for name, table in state.items()}
    if json.dumps(state, sort_keys=True) != before:
        with lock_mod.Store():
            util.write_json_atomic(state_path(key), state)
    if due:
        told_memory.after(lambda: mark_told(key, due, now))
    return lines


def mark_told(key, paths, now):
    from . import lock as lock_mod
    with lock_mod.Store():
        state = read_state(key)
        state['told'].update(dict.fromkeys(paths, now))
        util.write_json_atomic(state_path(key), state)


def progress_lines(rows, key, now=None):
    """`waits --agents`: one line per live thread with its newest progress, for whoever is about to say it is running."""
    now = time.time() if now is None else now
    out = []
    for row, thread, verdict in survey(rows, now, None, read_state(key)['worked']):
        found = thread['scan']
        if found['progress'] is not None:
            clock = time.strftime('%H:%M', time.localtime(found['progress']))
            last = f'último avance {clock} (hace {util.span(now - found["progress"])}: {found["how"]})'
        else:
            last = f'sin avance desde hace al menos {util.span(now - verdict["since"])}'
        words = {'stalled': 'WAITLOOP', 'running': 'RUNNING'}.get(verdict['state'], 'WAITING' if any(
            c['kind'] == 'wait' for c in found['pending']) else 'DIALOG' if found['dialog'] else 'ACTIVE')
        out.append({'session': row['id'], 'agent': thread['agent'], 'title': thread['title'], 'state': words,
                    'progress_at': found['progress'], 'since': verdict['since'], 'waited_s': int(verdict['waited_s']),
                    'target': verdict['why'], 'silent_s': int(now - thread['mtime']),
                    'line': f'{words} {name_of(row, thread)} {last}; esperando {util.span(verdict["waited_s"])} de los '
                            f'últimos {settings.STALL_WINDOW_MIN} min' + (f'; {verdict["why"]}' if verdict['why'] else '')})
    return out
