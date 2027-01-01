"""The review of background work by the session that launched it: at 15 minutes, and every 15 minutes after.

Only a test or a build that is really running justifies a background command or an agent that lasts longer. For any
other, activity and new files prove nothing: the session that launched it has to ask it (or read its output), check
that it does what it was asked, that it is not in a loop and that it is not dead, and write the result down. What this
module measures helps that review and never stands for it.

- `watch`: a hook the CLI runs in the background (`asyncRewake`). It costs no tokens while it waits, wakes the session
  with the measurements when a review is due, and ends when nothing is alive.
- `gate`: a Stop hook. A turn does not end with a review due, a bounded number of times.
- `cmd_review`: the session lists its tasks and records its result.
- `poll`: the supervisor's watcher. Its own tasks (`TASKREVIEW`), and those another session left without review past
  the grace (`REVIEWLATE`), so that it writes to that session.

One file per session keeps what was reviewed. See the change `detect-stalled-child-agents`."""
import contextlib
import fcntl
import io
import json
import os
import re
import sys
import time
import traceback
from collections import Counter

from . import settings, stalls, transcripts, util, waits

POLL_S = 60
SAMPLE_GAP_S = 600              # two looks that saw the same test further apart than this say nothing about the middle
ARMED_S = 120                   # how long the mark of a watcher that is starting counts
KEEP_S = 48 * 3600
LOOKS_FAILED = 30                # looks in a row that may fail before the watcher of a session ends
LOCK_WAIT_S = 2
LOOP_SAME, LOOP_ERRORS = 4, 3
QUIET_S = 5 * 60
WAKE = 42           # its own code: a plain 2 is also what an argument or project error gives, and would wake in a loop
LOOP_LOOK_S = 5 * 60
EXITS = ('park', 'replaced', 'not-needed')
VERDICTS = ('correcto', 'bucle', 'zombi', 'atascada')
JOB_KINDS = ('test', 'tests', 'e2e', 'gate', 'build', 'app-build')
READERS = ('grep', 'rg', 'cat', 'tail', 'head', 'less', 'sed', 'awk', 'find', 'git', 'ls', 'echo', 'timeout', 'sleep')
SHELLS = ('bash', 'sh', 'zsh', 'dash')
RUNNERS = {'pytest', 'py.test', 'phpunit', 'jest', 'vitest', 'unittest', 'paratest', 'pest', 'maestro',
           'gradle', 'gradlew', 'javac', 'rustc', 'cc1', 'cc1plus', 'ninja', 'xcodebuild', 'webpack', 'tsc'}
RUNNER_PAIRS = {(a, b) for a in ('npm', 'run', 'yarn', 'pnpm', 'go', 'cargo', 'flutter', 'dart', 'artisan', 'manage.py',
                                 'playwright', 'mvn', 'make', 'docker', 'compose', 'buildx', 'next', 'vite', 'astro')
                for b in ('test', 'build')} | {('ddev', 'e2e'), ('run', 'e2e')}
TEST_SCRIPT = re.compile(r'^(?:test_.+|.+_test)\.py$')
STAYS_UP = ('--watch', '-w', 'serve', 'dev')
OWN_WATCHER = re.compile(r'(?:^|/)supervisor-lock["\']?\s+(?:wait|wait-closer|review)(?![\w-])')
WATCHERS = {'supervisor-lock': ('wait', 'wait-closer', 'review'), 'heavy-job': ('wait',), 'cloud-tests': ('wait', 'build-wait')}
TASK_FILE = re.compile(r'/tasks/([\w-]+)\.output$')
GENERIC = set('''sigue siguen seguir en marcha trabajando trabaja trabajo ok vale bien todo toda correcto correcta esta estan
haciendo hace lo que debe normal avanza avanzando progresa activo activa tarea task ayudante agente proceso orden comando
de del la el los las un una su sus se con por para es son va y a sin problema problemas nada mas aun still running run
working works work fine good done doing its the is are it to of and on no issue issues progress normally expected revisado
revisada comprobado comprobada mirado visto checked reviewed looked at'''.split())


def limit_s():
    return settings.TASK_REVIEW_MIN * 60


# ---------------------------------------------------------------- state of one session

def base_path(session):
    return os.path.join(util.home(), 'reviews', re.sub(r'[^\w-]', '_', str(session)))


class State:
    """The review file of a session, read and written under its own lock (never the one of the supervision)."""

    def __init__(self, session):
        self.path = base_path(session) + '.json'

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.fh = open(base_path_of(self.path) + '.lock', 'w')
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
        for name in ('tasks', 'origins'):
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


def base_path_of(path):
    return path[:-len('.json')]


# ---------------------------------------------------------------- is it really a test or a build?

def tests_in(snap, pids):
    """True when one of these processes is a test runner or a compiler. Shells, readers and the wrapper of the machine
    queue only name the command they were given: what counts is the process that runs it."""
    for pid in pids:
        argv = (snap.procs.get(pid) or {}).get('argv') or []
        if not argv or any(os.path.basename(a) == 'heavy-job' for a in argv[:3]):
            continue
        words = [os.path.basename(a) for a in argv[:14] if a and not a.startswith('-')]
        if not words or words[0] in SHELLS + READERS or any(a in STAYS_UP for a in argv[1:14]):
            continue
        if RUNNERS & set(words) or RUNNER_PAIRS & set(zip(words, words[1:])) or any(map(TEST_SCRIPT.match, words[:3])):
            return True
    return False


def testing(command, pid, machine, cwd):
    """True when a live command runs a test or a build now, or waits for one that is running (not for a queue)."""
    snap = machine.snap
    if tests_in(snap, snap.subtree(pid)):
        return True
    wait = waits.parse_wait(command)
    if wait is None:
        return False
    wait, here = waits.resolve_variable_targets(wait, pid, snap)[0], snap.cwd(pid) or cwd
    for job in wait['jobs']:
        info = util.read_json(os.path.join(waits.detached_root(), job, 'job.json'), {})
        if waits.detached_state(job, snap)[0] == 'running' and isinstance(info, dict) and info.get('kind') in JOB_KINDS:
            return True
    runs = {run: waits.cloud_run_state(run, here) for run in wait['runs']} or stalls.cloud_runs(command, here)
    if 'sent' in runs.values():
        return True
    inside = snap.subtree(pid)
    return any(tests_in(snap, set().union(*(snap.subtree(h) for h in holders))) for holders in (
        snap.holders(os.path.realpath(waits.resolve_path(path, here))) - inside for path in wait['content']) if holders)


# ---------------------------------------------------------------- the tasks of a session

def own_watcher(command, pid, snap):
    """True for a command that only waits with a watcher of the toolkit: it ends by itself and tells its result. The
    processes tell it when the command names the script through a variable."""
    if OWN_WATCHER.search(command):
        return True
    for child in snap.subtree(pid):
        argv = snap.procs[child]['argv']
        for n, arg in enumerate(argv[:4]):
            if argv[n + 1:n + 2] and argv[n + 1] in WATCHERS.get(os.path.basename(arg), ()):
                return True
    wait = waits.parse_wait(command)
    return bool(wait and not wait['works'] and wait['parts'] and all(p['canonical'] for p in wait['parts']))


def first_ts(path):
    try:
        with open(path, 'rb') as fh:
            for _ in range(5):
                ts = transcripts._line_ts(fh.readline(1 << 20))
                if ts is not None:
                    return ts
    except OSError:
        pass
    return None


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


def tasks_of(session, cwd, now, machine, origins):
    """The live background work of a session, or None when its process is gone: agents, and the commands it launched
    itself. A command of a live agent is part of that agent; one whose agent ended is the session's to look after."""
    snap, cli = machine.snap, machine.cli_pids.get(session)
    if cli is None:
        return None
    row = {'id': session, 'cli': session, 'cwd': cwd}
    main = transcripts.session_files(session, cwd)[0]
    agents = [t for t in stalls.threads(row, now, snap.procs[cli]['start']) if t['agent'] != stalls.MAIN]
    out, owned, marks = [], {}, set()
    for pid, command in waits.commands_under(snap, cli):
        start = snap.procs[pid]['start']
        mark = f'{pid}:{int(start)}'
        marks.add(mark)
        origin = os.path.basename(origin_of(command, start, main, agents, origins, mark))      # its folder may change
        if origin and origin != 'main' and any(os.path.basename(a['path']) == origin for a in agents):
            owned.setdefault(origin, []).append((pid, command))
        elif not own_watcher(command, pid, snap):
            output = stdout_of(snap, pid)
            named = TASK_FILE.search(output)
            out.append({'id': named.group(1) if named else mark, 'type': 'command', 'title': stalls.head(command, 80),
                        'start': start, 'commands': [(pid, command)], 'output': output, 'row': row})
    for mark in set(origins) - marks:
        del origins[mark]
    for agent in agents:
        start = first_ts(agent['path']) or agent['mtime']
        out.append({'id': re.sub(r'^agent-', '', agent['agent']), 'type': 'agent', 'title': agent['title'], 'start': start,
                    'commands': owned.get(os.path.basename(agent['path']), []), 'thread': agent, 'row': row})
    return out


def look(session, cwd, state, now, machine):
    """The tasks of a session with their clocks brought up to `now` in `state`, or None without a process. A review is
    due when `task_review_min` minutes outside a real test or build went by since the task started or was reviewed; it
    stays due until it is recorded or the task ends."""
    found = tasks_of(session, cwd, now, machine, state['origins'])
    if found is None:
        return None
    state['cwd'], live = cwd, {}
    for task in found:
        rec = live[task['id']] = state['tasks'].get(task['id']) or {}
        task['rec'] = rec
        task['testing'] = any(testing(cmd, pid, machine, cwd) for pid, cmd in task['commands'])
        seen, was = (rec.get('sample') or [now, False])[:2]
        if task['testing'] and was and 0 < now - seen <= SAMPLE_GAP_S:
            rec['tested'] = (rec.get('tested') or 0) + now - seen
        rec['sample'] = [now, task['testing']]
        base = max(task['start'], rec.get('reviewed') or 0)
        if rec.get('due') or now - base < limit_s():
            continue
        if task['type'] == 'agent' and not rec.get('run'):
            # its first record may be of an earlier run: an agent woken again starts to count anew
            begun = (stalls.scan(task['thread']['path'], now, since=base) or {}).get('since') or base
            rec['run'] = max(begun, base)
        base = max(base, rec.get('run') or 0)
        if now - base < limit_s():
            continue
        # a test repeated over and over is a loop, not a long test (a whole transcript to read: not at every look)
        looped = task['testing'] and now - (rec.get('loop') or 0) >= LOOP_LOOK_S
        if looped:
            rec['loop'], looped = now, bool(loop_hint(calls_since(task, base, now)))
        if looped or (not task['testing'] and now - base - (rec.get('tested') or 0) >= limit_s()):
            rec['due'] = now
    state['tasks'] = live
    return found


# ---------------------------------------------------------------- what is measured for the review

def calls_since(task, since, now):
    if task['type'] != 'agent':
        return []
    return (stalls.scan(task['thread']['path'], now, since=since) or {}).get('every') or []


def alike(text):
    """A command or an error without what changes from one try to the next: numbers, ids, blanks."""
    text = re.sub(r'\b[0-9a-f]{7,}\b|\d+', '#', stalls.LEAD.sub('', text) or text)
    return re.sub(r'\s+', ' ', text).strip()[:200]


def loop_hint(calls):
    # what only reads is the same order when it is the very same text: reading a file in parts is not a loop
    same = Counter(c['command'] if c['kind'] == 'read' else alike(c['command'])
                   for c in calls if c['name'] == 'Bash' and c['command']).most_common(1)
    if same and same[0][1] >= LOOP_SAME:
        return f'posible bucle: repite {same[0][1]} veces la misma orden, o casi («{util.clip(same[0][0], 70)}»)'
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
    silent = now - task['thread']['mtime']
    pending = task['thread']['scan']['pending']
    if silent < QUIET_S or task['commands'] or any(c['name'] in stalls.AGENT_TOOLS for c in pending):
        return ''
    if any(c['name'] == 'Bash' for c in pending):
        return f'posible zombi: su orden ya no tiene proceso y no escribe desde hace {util.span(silent)}'
    return f'posible zombi: no escribe desde hace {util.span(silent)} y no tiene ninguna orden en marcha'


def clock(ts):
    return time.strftime('%H:%M', time.localtime(ts))


def measure(task, now, machine):
    """The facts of one task for its review, as one line."""
    snap, start, bits = machine.snap, max(task['start'], task['rec'].get('run') or 0), []
    if task['type'] == 'agent':
        full = stalls.scan(task['thread']['path'], now, since=start) or task['thread']['scan']
        spent = stalls.waited(full['calls'], start, now, ('wait',))
        bits.append(f'{util.span(spent)} en esperas')
        if full['progress'] is not None:
            bits.append(f'sin avance desde las {clock(full["progress"])} (lo último: {full["how"]})')
        else:
            bits.append(f'sin ningún avance real desde las {clock(start)}')
        pending = next((c for c in task['thread']['scan']['pending']), None)
        state, why = stalls.activity(task['thread'], task['row'], machine, now)
        doing = (f'ahora «{stalls.head(pending["command"], 80) or pending["name"]}» desde hace '
                 f'{util.span(now - pending["start"])}' if pending else 'ahora entre dos órdenes')
        bits.append(doing + (f' ({why})' if state == 'queued' else ''))
        hints = [loop_hint(full['every']), zombie_hint(task, now, snap)]
    else:
        pid, command = task['commands'][0]
        wait = waits.parse_wait(command)
        target = stalls.process_state(snap.subtree(pid), machine, now) or (
            stalls.target_state(wait, pid, machine, now, task['row']['cwd'], command) if wait else None)
        if wait is not None or (target and target[0] == 'queued'):
            bits.append(f'{util.span(now - task["start"])} en esperas')
        written = util.file_mtime(task['output']) if task['output'] else 0
        bits.append(f'última salida a las {clock(written)}' if written else 'no se ve cuándo escribió por última vez')
        bits.append(f'ahora «{task["title"]}»' + (f' ({target[1]})' if target and target[0] == 'queued' else ''))
        hints = [zombie_hint(task, now, snap)]
    name = ('ayudante' if task['type'] == 'agent' else 'orden') + f' {task["id"]}' + (
        f' «{task["title"]}»' if task['type'] == 'agent' and task['title'] else '')
    how = (f'pregúntaselo con SendMessage a {task["id"]}' if task['type'] == 'agent'
           else f'lee su salida ({task["output"] or "la herramienta que lee tareas en segundo plano"})')
    return (f'{name}: {util.span(now - start)} en marcha, ' + '; '.join(bits)
            + ''.join(f'. Pista: {h}' for h in hints if h) + f'. Para revisarla, {how}.')


def notice(session, tasks, now, machine):
    """The text of one review, with every task that is due: one wake-up for all of them."""
    lines = '\n'.join('- ' + measure(t, now, machine) for t in tasks)
    return (f'Revisión de tareas en segundo plano: {len(tasks)} lleva(n) {settings.TASK_REVIEW_MIN} min o más sin revisar y '
            f'ahora no ejecuta(n) un test ni una compilación. Las lanzaste tú y solo tú respondes de ellas.\n{lines}\n'
            'Estos datos ayudan, no son la revisión, y que haya actividad no basta. Pregunta a cada ayudante qué está '
            'haciendo, o lee la salida de cada orden; comprueba que hace lo que encargaste, que no está en un bucle y que '
            'no está muerta. Si algo va mal, corrígela, párala o relánzala. Después regístralo, una vez por tarea: '
            f'`~/.claude/scripts/supervisor-lock review --session {session} --task <id> --doing "<qué está haciendo>" '
            f'--as-ordered yes|no --verdict {"|".join(VERDICTS)} --did "<qué has preguntado o leído y qué has hecho>"`. '
            f'Si sigue viva, se vuelve a pedir dentro de {settings.TASK_REVIEW_MIN} min.')


# ---------------------------------------------------------------- the hooks

def kept_still(cwd):
    """A paused project or a fallback episode: nothing is asked of any session."""
    from . import projects, providers
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            checkout = projects.resolve(cwd).get('checkout')
    except SystemExit:                      # not a git repository nor a workspace: the folder itself
        checkout = os.path.realpath(cwd)
    return bool(providers.pause_of(checkout) or providers.fallback_of(project=checkout))


def supervises(session):
    from . import census, lock as lock_mod
    locks = lock_mod.read_locks()
    return bool(locks) and census.local_owner_of(session, locks) is not None


def sweep(now):
    """Drop the files of sessions that have had no background work for two days. A folder keeps its own order, and the
    ledger of a project lasts what its entries do: never less than an open case."""
    from .bounded import first, goals, total
    folder = os.path.join(util.home(), 'reviews')
    for name in os.listdir(folder):
        path, quiet = os.path.join(folder, name), now - util.file_mtime(os.path.join(folder, name))
        if quiet <= KEEP_S or os.path.isdir(path) or name.startswith((total.USED, first.NAME)) or name.startswith('goals-') and (
                quiet <= goals.DURATIONS_S or goals.has_case(util.read_json(path, {}))):
            continue
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)


def bounded(name, default, *args):
    """What the limits of background work say (`bounded/engine.py`). While they are only recorded, a failure of theirs is
    written down and takes nothing away from this review."""
    from .bounded import engine, share
    if share.speaks():
        return getattr(engine, name)(*args)
    try:
        return getattr(engine, name)(*args)
    except (Exception, SystemExit):
        util.hook_log('hook-errors.log', f'bounded-{name}\n' + traceback.format_exc().rstrip())
        return default


def speaks():
    from .bounded import share
    return share.speaks()


def due_now(session, cwd, renew, now=None, machine=None):
    """(tasks, notice text of the due ones to tell now or ''). With `renew` a review is told once and again only after
    another `task_review_min` minutes without a record; without it every due one is told. While the limits are only
    recorded, the account that they ask for goes beside this review and takes nothing out of it (R16)."""
    now = time.time() if now is None else now
    machine = machine or stalls.Machine()
    mine, long, _ = bounded('due_now', ([], '', False), session, cwd, renew, now, machine)
    if speaks():
        return mine, '\n\n'.join(filter(None, [long, budgets(session, cwd, mine, now, renew, machine)]))
    tasks, text = review_due(session, cwd, renew, now, machine)
    known = {task['id']: task for task in [*(mine or ()), *(tasks or ())]}      # a task may be on one list only
    said = budgets(session, cwd, list(known.values()), now, renew, machine)
    return tasks if tasks or not mine else mine, '\n\n'.join(filter(None, [text, long, said]))


def budgets(session, cwd, tasks, now, renew, machine=None):
    """What `effort` says about these tasks. A failure of it is written down and takes nothing from the review."""
    from . import effort
    try:
        return effort.of_tasks(session, cwd, tasks, now, renew, machine)
    except (Exception, SystemExit):
        util.hook_log('hook-errors.log', 'effort of tasks\n' + traceback.format_exc().rstrip())
        return ''


def review_due(session, cwd, renew, now, machine):
    with State(session) as state:
        tasks = look(session, cwd, state, now, machine)
        due = [t for t in tasks or [] if t['rec'].get('due')]
        fresh = [t for t in due if now - (t['rec'].get('told') or 0) >= limit_s()]
        if not due or (renew and not fresh):
            return tasks, ''
        if renew:
            for t in due:
                t['rec']['told'] = now
        return tasks, notice(session, due, now, machine)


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
        try:
            sweep(time.time())
        except Exception:                       # the look does not depend on it
            util.hook_log('hook-errors.log', 'sweep\n' + traceback.format_exc().rstrip())
        empty = failed = 0
        while empty < 2:
            if kept_still(cwd):
                return ''
            try:
                tasks, text = due_now(session, cwd, True)
                failed = 0
            except TimeoutError:
                tasks, text = True, ''
            except Exception:                   # the watcher of its supervisor tells of a look that fails (R13)
                failed += 1
                if failed >= LOOKS_FAILED:
                    raise
                util.hook_log('hook-errors.log', 'watch\n' + traceback.format_exc().rstrip())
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
    """The reason that keeps a turn from ending with a review due, or with live work and no watcher; '' otherwise. Each
    due review holds the turn `waits_stop_blocks_max` times at most: then the supervisor's watcher is the backup."""
    now = time.time() if now is None else now
    session, cwd = str(payload.get('session_id') or ''), payload.get('cwd') or os.getcwd()
    flying = [t for t in payload.get('background_tasks') or [] if isinstance(t, dict) and t.get('status') == 'running']
    if limit_s() <= 0 or not session or payload.get('agent_id') \
            or not (flying or os.path.exists(base_path(session) + '.case')) or kept_still(cwd):
        return ''
    machine = stalls.Machine(ask=dict)      # the machine queue is a slow process: a turn does not wait for it
    mine, long, owing = bounded('gate', ([], '', False), session, cwd, now, machine)
    if long and (speaks() or not flying):
        return 'Antes de terminar el turno. ' + long
    if not flying:
        return ''
    with State(session) as state:
        tasks = (mine if speaks() else look(session, cwd, state, now, machine)) or []
        due = [] if speaks() else [t for t in tasks if t['rec'].get('due')]
        held = [t for t in due if (t['rec'].get('held') or 0) < settings.WAITS_STOP_BLOCKS_MAX]
        for t in held:
            t['rec'].update(held=(t['rec'].get('held') or 0) + 1, told=now)
        if held or long:
            return 'Antes de terminar el turno. ' + '\n\n'.join(filter(None, [
                notice(session, due, now, machine) if held else '', long]))
        if due or owing and speaks() or not tasks or armed(session, now) or supervises(session):
            return ''
        if (state.get('unarmed') or 0) >= settings.WAITS_STOP_BLOCKS_MAX:
            return ''
        state['unarmed'] = (state.get('unarmed') or 0) + 1
    return (f'Antes de terminar el turno: dejas {len(tasks)} tarea(s) en segundo plano y nada te despertará para revisarlas '
            f'a los {settings.TASK_REVIEW_MIN} min. Arma tú el vigilante, en segundo plano: '
            f'`~/.claude/scripts/supervisor-lock review --watch --session {session}`. No gasta nada mientras espera.')


# ---------------------------------------------------------------- the supervisor's watcher

QUIET_LOOK_S = 300


def _mark(row, alive):
    """What moves when a session starts something: its conversation and those of its helpers. None when it cannot be told."""
    try:
        main, subs = transcripts.session_files(row['cli'], row.get('cwd'))
        info = os.stat(main)
        return alive, info.st_mtime_ns, info.st_size, len(subs), max(map(util.file_mtime, subs), default=0)
    except (OSError, TypeError):
        return None


def poll(project, owner_id, rows, now=None, snap=None, ask=None, known=(), quiet=None):
    """One round of the supervisor's watcher: `TASKREVIEW` for its own tasks that are due, `REVIEWLATE` once for the tasks
    another session left without review for `task_review_grace_min` more minutes, and `TASKOVERDUE` for what the limits of
    background work say of them. A session that cannot be looked at twice running is told too (R13). `known` are the sessions
    of the project that are not watched: nothing is said of them either.

    `quiet` is the memory of a watcher between its polls: a session with nothing live or recorded that time can make due, of
    which nothing was said and whose conversation did not change, is looked at again only after QUIET_LOOK_S."""
    if limit_s() <= 0:
        return []
    from .bounded import engine, overdue, share
    now = time.time() if now is None else now
    lines, machine, queues = [], stalls.Machine(snap, ask), {'pools': {}, 'lines': {}}
    with engine.State('polls', ('sessions', 'queues'), now, machine.snap.boot) as polls:
        queues['pools'] = polls['queues']
        for row in rows:
            session = row.get('cli')
            alive = row.get('live') and session in machine.cli_pids
            if not session:
                continue
            try:
                if kept_still(row.get('cwd')):
                    continue
                mark = _mark(row, alive) if quiet is not None else None
                last = quiet.get(session) if mark else None
                if last and last[0] == mark and now - last[1] < QUIET_LOOK_S:
                    continue
                said = len(lines)
                if not alive:
                    lines.append(engine.lines_for(row, now, machine, queues)[0])
                elif row['id'] == owner_id:
                    text = due_now(session, row.get('cwd'), True, now, machine)[1]
                    lines.append('TASKREVIEW ' + ' '.join(text.split('\n')) if text else '')
                else:
                    try:
                        lines.append(engine.lines_for(row, now, machine, queues)[0])
                    finally:
                        if not speaks():
                            lines.append(late(row, now, machine))
                polls['sessions'].pop(session, None)
                if mark:
                    if any(lines[said:]) or session in queues.get('pending', ()):
                        quiet.pop(session, None)
                    else:
                        quiet[session] = mark, now
            except (Exception, SystemExit) as error:
                seen = polls['sessions'].setdefault(session, {})
                lines.append(overdue.failed(seen, row['id'], f'{type(error).__name__}: {error}', now))
                if lines[-1]:
                    share.blind(session, type(error).__name__, now)
        try:
            listed = {row.get('cli') for row in rows} | set(known)
            lines += engine.left_behind(project.get('key'), listed, now, machine, kept_still)
            polls['sessions'].pop('left', None)
        except (Exception, SystemExit) as error:
            lines.append(overdue.failed(polls['sessions'].setdefault('left', {}), 'sesiones cerradas',
                                        f'{type(error).__name__}: {error}', now))
    return list(filter(None, lines)) + [engine.queue_line(pool, told) for pool, told in queues['lines'].items()]


def late(row, now, machine):
    """The `REVIEWLATE` line of one session in this poll, or ''. It names also what the limits tell about (R16)."""
    with State(row['cli']) as state:
        tasks = look(row['cli'], row.get('cwd'), state, now, machine) or []
        found = [t for t in tasks if t['rec'].get('due') and not t['rec'].get('late')
                 and now - t['rec']['due'] >= settings.TASK_REVIEW_GRACE_MIN * 60]
        if not found or waits.driven_by_developer(row, now):
            return ''
        for t in found:
            t['rec']['late'] = now
        since = clock(min(t['rec']['due'] for t in found))
        return (f'REVIEWLATE {row["id"]} no ha revisado {len(found)} tarea(s) suya(s) que vencieron a las {since}: '
                + ' '.join(measure(t, now, machine) for t in found)
                + ' Escribe a esa sesión, no a su ayudante, para que las revise y lo registre.')


def held_for_supervisor(cwd, now=None):
    """What holds the end of the supervisor's turn: the told work that is still open after looking again (R9c)."""
    if limit_s() <= 0:
        return ''
    return bounded('held', '', cwd, time.time() if now is None else now, kept_still)


def covers(session, agent, now):
    """True when an agent of this session was told or reviewed in the last window: its silence is not told apart."""
    if limit_s() <= 0:
        return False
    data = util.read_json(base_path(session) + '.json', {})
    rec = ((data.get('tasks') if isinstance(data, dict) else None) or {}).get(re.sub(r'^agent-', '', agent)) or {}
    return any(now - (rec.get(k) or 0) < limit_s() for k in ('told', 'reviewed')) \
        or bounded('covers', False, session, re.sub(r'^agent-', '', agent), now, limit_s())


# ---------------------------------------------------------------- the record

def words(text):
    plain = text.lower().translate(str.maketrans('áéíóúüñ', 'aeiouun'))
    return [w for w in re.findall(r'[^\W_]{2,}', plain) if w not in GENERIC]


def vague(text):
    """True for a text that says nothing about the task: too short, or only made of words that fit any task."""
    return len(text.strip()) < 25 or len(set(words(text))) < 4


def refusal(args, rec):
    if not all((args.doing, args.as_ordered, args.verdict, args.did)):
        return 'faltan datos: hacen falta --doing, --as-ordered, --verdict y --did'
    for name, text in (('--doing', args.doing), ('--did', args.did)):
        if vague(text):
            return (f'{name} no dice nada concreto: nombra el paso, el fichero, la orden o la respuesta que has visto, con '
                    f'palabras que solo sirvan para esta tarea')
    last = (rec.get('records') or [{}])[-1]
    if words(args.doing) == words(last.get('doing') or '') and words(args.did) == words(last.get('did') or ''):
        return 'es el mismo texto que el de la revisión anterior: di qué has comprobado esta vez'
    if args.verdict == 'correcto' and args.as_ordered == 'no':
        return 'si no hace lo que encargaste, el veredicto no puede ser «correcto»'
    return ''


def answered(seen):
    """Say what became of an answer: (exit code, text, its task)."""
    print(f'review: {seen[1]}', file=sys.stderr if seen[0] else sys.stdout)
    return seen[0]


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
    from .bounded import engine, share
    now, machine = time.time(), stalls.Machine()
    if speaks():
        if not args.task:
            return engine.listing(session, cwd, now, machine, args.json)
        return answered(engine.record(args, session, cwd, now, machine))
    with State(session) as state:
        tasks = look(session, cwd, state, now, machine) or []
        if not args.task:
            if args.json:
                print(json.dumps([{'id': t['id'], 'type': t['type'], 'title': t['title'], 'start': t['start'], 'testing':
                                   t['testing'], 'due': t['rec'].get('due'), 'records': t['rec'].get('records') or [],
                                   'facts': measure(t, now, machine)} for t in tasks], indent=2, ensure_ascii=False))
                return 0
            for t in tasks:
                word = 'DUE' if t['rec'].get('due') else 'TEST' if t['testing'] else 'OK'
                print(f'{word} {measure(t, now, machine)}')
            print(f'review: {len(tasks)} tarea(s) en segundo plano')
            if share.recorded_words():
                print(share.recorded_words())
            return 0
        task = next((t for t in tasks if t['id'] == args.task or t['id'] == re.sub(r'^agent-', '', args.task)), None)
        long = args.exit or args.decide or args.expect_min
        if task is None or long:
            seen = bounded('record', (1, '', None), args, session, cwd, now, machine)
            if seen[0] != 1 or long and seen[1]:
                return answered(seen)
        if task is None:
            print(f'review: {args.task} no es una tarea viva de esta sesión; si ha terminado, no hay nada que registrar',
                  file=sys.stderr)
            return 1
        rec = task['rec']
        why = refusal(args, rec)
        if why:
            print(f'review: no se registra, {why}', file=sys.stderr)
            return 2
        seen = bounded('record', (0, '', None), args, session, cwd, now, machine)
        if seen[0] == 2:
            return answered(seen)
        entry = {'at': now, 'doing': util.clip(args.doing, 400), 'as_ordered': args.as_ordered, 'verdict': args.verdict,
                 'did': util.clip(args.did, 400)}
        rec['records'] = (rec.get('records') or [])[-9:] + [entry]
        rec['reviewed'] = now
        for name in ('due', 'told', 'held', 'late', 'tested'):
            rec.pop(name, None)
    print(f'review: registrada {task["id"]} ({args.verdict}); si sigue viva, la siguiente vence a las {clock(now + limit_s())}')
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
