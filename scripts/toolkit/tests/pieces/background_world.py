"""A simulated machine for the limits of background work: one clock, processes, transcripts, the machine queue, the
cloud ledger and three parties that look at it (the session, its supervisor, the machine's watchdog).

It knows nothing about how the code decides. A test says what happens at each minute and how each party answers; the
result is the timeline of who was told what. Each world runs in its own forked process, so a scenario is plain Python
and the library is loaded fresh with the paths of that world."""
import contextlib
import fcntl
import io
import json
import multiprocessing
import os
import re
import shutil
import sys
import tempfile
import time
import traceback

from scripts.toolkit.tests.pieces.test_supervisor_waits import LIB, RUN_ID, bash_argv

SUITE = ['python3', '-m', 'pytest', 'tests']
COMPILER = ['gradle', 'assembleDebug']
WORKERS = {'test': SUITE, 'build': COMPILER, 'screenshots': ['node', 'capture.js'], 'deploy': ['rsync', '-a', 'x', 'y'],
           'install': ['node', 'installer.js'], 'plain': ['python3', 'crawl.py']}
# without a digit: numbers do not make a line new
WORDS = [a + b + c for a in 'bcdfglmnprst' for b in 'aeiou' for c in 'lnrst']


def simulate(case, scenario, *args):
    """What `scenario(world, *args)` returns, run in a forked process on a world built over `case` (a StallBase)."""
    return collect(start(case, scenario, *args))


def simulate_all(case, scenario, arguments, at_once=2):
    """[(arguments, result)] of the same scenario for each tuple of `arguments`, a few worlds at a time."""
    out, going = [], []
    for args in arguments:
        going.append((args, start(case, scenario, *args)))
        if len(going) >= at_once:
            first = going.pop(0)
            out.append((first[0], collect(first[1])))
    return out + [(args, collect(world)) for args, world in going]


def separate(case):
    """Its own processes, transcripts, ledgers and records for one world of `case`; the repository is shared."""
    base = tempfile.mkdtemp(prefix='world-', dir=case.tmp)
    for name, key in (('proc', 'SUPERVISOR_PROC_ROOT'), ('jobs', 'HEAVY_JOB_DETACHED_DIR'), ('cli', 'SUPERVISOR_SESSIONS_DIR'),
                      ('projects', 'SUPERVISOR_PROJECTS_DIR'), ('cloud_state_dir', 'CLOUD_TESTS_STATE')):
        path = os.path.join(base, name)
        os.makedirs(path)
        setattr(case, name, path)
        case.env[key] = path
    for key in ('SUPERVISOR_LOCK_HOME', 'CLAUDE_TOOLKIT_CONFIG_DIR'):
        shutil.copytree(case.env[key], os.path.join(base, key))
        case.env[key] = os.path.join(base, key)
    case.tmp = base
    case.env['SUPERVISOR_APP_SESSIONS_GLOB'] = os.path.join(base, 'app', '*', '*', 'local_*.json')
    case.env['HEAVY_JOB_HISTORY'] = os.path.join(base, 'history.jsonl')
    case.set_clock(case.btime, case.now)
    case.add_session(case.cli_pid, cwd=case.repo_dir)


def start(case, scenario, *args):
    ctx = multiprocessing.get_context('fork')
    ours, theirs = ctx.Pipe(False)

    def body():
        try:
            separate(case)
            answer = ('ok', scenario(World(case), *args))
        except BaseException:                            # the parent must hear about it, whatever it was
            answer = ('error', traceback.format_exc())
        theirs.send(answer)
        theirs.close()
        sys.stdout.flush()
        os._exit(0)
    proc = ctx.Process(target=body)
    proc.start()
    theirs.close()
    return proc, ours


def collect(world):
    proc, ours = world
    try:
        kind, value = ours.recv()
    except EOFError:
        kind, value = 'error', 'the simulated world died without an answer'
    proc.join(30)
    if kind == 'error':
        raise AssertionError(value)
    return value


class Work:
    """One background command of a session: its shell, the process that does the work, and its output."""

    def __init__(self, world, name, command, worker, session, visible, thread=None):
        self.world, self.name, self.command, self.session, self.visible = world, name, command, session, visible
        self.shell, self.inner, self.leaf = world.pid(), world.pid(), world.pid()
        self.worker, self.born, self.cpu_s, self.lines, self.alive = worker, world.now, 0, 0, True
        self.output = os.path.join(world.case.tmp, 'tasks', f'{name}.output')
        world.case.write(self.output, '')
        os.utime(self.output, (world.now, world.now))
        world.case.add_wait(self.shell, world.cli[session], command, age=0, cwd=world.case.repo_dir)
        self.link(self.shell)
        self.thread = thread or session                 # a helper runs it in the foreground of its own transcript
        self.call = world.call(thread, 'Bash', {'command': command}, None) if thread else world.call(
            session, 'Bash', {'command': command, 'run_in_background': True},
            result=f'Command running in background with ID: {name}')

    def link(self, pid):
        path = os.path.join(self.world.case.proc, str(pid), 'fd', '1')
        if os.path.lexists(path):
            os.unlink(path)
        os.symlink(self.output if self.visible else 'pipe:[77]', path)

    def queue(self, position=1, holder=None):
        """The command is a heavy job without a turn."""
        self.world.case.add_proc(self.inner, self.shell, ['python3', 'heavy-job', 'run', '--kind', 'e2e', '--label',
                                                          self.name, '--', *self.worker], age=0)
        self.link(self.inner)
        self.world.queue[self.name] = {'pid': self.inner, 'position': position, 'label': self.name, 'project': 'demo',
                                       'cwd': self.world.case.repo_dir, 'queued': self.world.iso(), 'pool': 'heavy'}
        self.world.case.add_proc(7, 1, ['node', 'render.js'], age=3 * 3600)
        self.world.holder = holder or {'pid': 7, 'label': 'long render', 'project': 'other', 'cwd': '/elsewhere',
                                       'started_ts': self.world.now - 3 * 3600, 'mode': 'run'}
        return self

    def run(self, worker=None):
        """The work itself executes (from a queue or from the start)."""
        self.world.queue.pop(self.name, None)
        self.worker = worker or self.worker
        parent = self.inner if os.path.isdir(os.path.join(self.world.case.proc, str(self.inner))) else self.shell
        if parent == self.inner:
            self.world.holder = {'pid': self.inner, 'label': self.name, 'project': 'demo', 'kind': 'e2e', 'mode': 'run',
                                 'cwd': self.world.case.repo_dir, 'started_ts': self.world.now}
        self.leaf = self.world.pid()
        self.world.case.add_proc(self.leaf, parent, self.worker, age=0)
        self.link(self.leaf)
        return self

    def rest(self):
        """The process that did the work ended and nothing took its place."""
        self.world.remove(self.leaf)
        self.world.remove(self.inner)
        self.world.queue.pop(self.name, None)

    def print(self, text):
        with open(self.output, 'a') as fh:
            fh.write(text + '\n')
        os.utime(self.output, (self.world.now, self.world.now))

    def advance(self):
        """One more piece of the result, as a program says it."""
        self.lines += 1
        self.print(f'PASS {WORDS[self.lines % len(WORDS)]}_{WORDS[(self.lines * 7) % len(WORDS)]}')
        self.burn(20)

    def burn(self, seconds):
        self.cpu_s += seconds
        path = os.path.join(self.world.case.proc, str(self.leaf), 'stat')
        with open(path) as fh:
            head, tail = fh.read().rsplit(') ', 1)
        fields = tail.split()
        fields[11] = str(int(self.cpu_s * os.sysconf('SC_CLK_TCK')))
        with open(path, 'w') as fh:
            fh.write(f'{head}) {" ".join(fields)}\n')

    def end(self, notify=False, code=0):
        self.alive = False
        for pid in (self.leaf, self.inner, self.shell):
            self.world.remove(pid)
        self.world.queue.pop(self.name, None)
        if self.world.holder and self.world.holder['pid'] == self.inner:
            self.world.holder = None
        if self.thread != self.session:
            self.world.answer(self.thread, self.call, f'Exit code {code}' if code else 'ok', error=bool(code))
        elif notify:
            self.world.notify(self.session, self.call, self.name, code)


class World:
    def __init__(self, case):
        self.case, self.start, self.now = case, case.now, case.now
        self.log, self.queue, self.holder, self.pids, self.calls, self.done = [], {}, None, 5000, 0, []
        self.cli = {'cli-a': case.cli_pid, 'cli-sup': os.getppid()}
        self.child, self.sup = None, None               # how each one answers what it is told; None: it does nothing
        self.child_awake = self.sup_awake = True
        self.watchdog_at = lambda minute: minute % 10 == 0
        self.rows = [{'id': 'local_a', 'cli': 'cli-a', 'cwd': case.repo_dir, 'live': True, 'title': 'Capturas',
                      'transcript': None}]
        case.add_proc(self.cli['cli-sup'], 1, ['claude'], age=9000)
        case.write(os.path.join(case.cli, 'sup.json'), json.dumps(
            {'pid': self.cli['cli-sup'], 'sessionId': 'cli-sup', 'hostSessionId': 'local_sup', 'cwd': case.repo_dir}))
        for sid, cli, title in (('local_a', 'cli-a', 'Capturas'), ('local_sup', 'cli-sup', 'Supervisión')):
            case.write(os.path.join(case.tmp, 'app', 'x', 'y', f'{sid}.json'), json.dumps(
                {'sessionId': sid, 'cliSessionId': cli, 'title': title, 'cwd': case.repo_dir}))
        for name in ('cli-a', 'cli-sup'):
            open(self.transcript(name), 'w').close()
        self.say('cli-a', 'empiezo')
        self.say('cli-sup', 'empiezo')
        for key in list(os.environ):
            if key not in case.env:
                del os.environ[key]
        os.environ.update(case.env, CLAUDE_CODE_SESSION_ID='cli-a')
        for name in [n for n in sys.modules if n.split('.')[0] == 'supervisor']:
            del sys.modules[name]
        sys.path.insert(0, LIB)
        time.time = lambda: self.now
        from supervisor import cli, providers, reviews
        self.lib_cli, self.reviews, self.providers = cli, reviews, providers
        providers.heavy_job_state = self.heavy
        providers.notify = lambda title, text: self.log.append((self.minute, 'owner', f'{title}: {text}')) or True
        self.watcher(True)
        self.project = {'key': case.key, 'checkout': case.repo_dir, 'name': 'demo'}

    def join(self, sid, cli):
        """One more session of the project, which its supervisor watches."""
        self.cli[cli] = self.pid()
        self.case.add_proc(self.cli[cli], 1, ['claude'], age=0)
        self.case.write(os.path.join(self.case.cli, f'{cli}.json'), json.dumps(
            {'pid': self.cli[cli], 'sessionId': cli, 'hostSessionId': sid, 'cwd': self.case.repo_dir}))
        self.rows.append({'id': sid, 'cli': cli, 'cwd': self.case.repo_dir, 'live': True, 'title': sid, 'transcript': None})
        self.say(cli, 'empiezo')

    def watcher(self, alive):
        """The background watcher of the session holds the lock of its file while it lives."""
        path = os.path.join(self.case.env['SUPERVISOR_LOCK_HOME'], 'reviews', 'cli-a.watch')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if alive:
            self.held = open(path, 'w')
            fcntl.flock(self.held, fcntl.LOCK_EX)
        else:
            self.held.close()
            os.utime(path, (self.now, self.now))
        self.child_awake = alive

    # ------------------------------------------------------------ the clock and the processes

    @property
    def minute(self):
        return round((self.now - self.start) / 60)

    def iso(self, at=None):
        return time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(at or self.now))

    def case_time(self, minute):
        """The minute of the simulation as the clock on the wall says it."""
        return time.strftime('%H:%M', time.localtime(self.start + minute * 60))

    def reparent(self, pid, parent):
        path = os.path.join(self.case.proc, str(pid), 'stat')
        with open(path) as fh:
            head, tail = fh.read().rsplit(') ', 1)
        fields = tail.split()
        fields[1] = str(parent)
        with open(path, 'w') as fh:
            fh.write(f'{head}) {" ".join(fields)}\n')

    def pid(self):
        self.pids += 1
        return self.pids

    def remove(self, pid):
        base = os.path.join(self.case.proc, str(pid))
        if os.path.isdir(base):
            for name in os.listdir(os.path.join(base, 'fd')):
                os.unlink(os.path.join(base, 'fd', name))
            os.rmdir(os.path.join(base, 'fd'))
            for name in os.listdir(base):
                os.unlink(os.path.join(base, name))
            os.rmdir(base)

    def heavy(self):
        slots = [{'slot': 0, 'held': bool(self.holder), 'holder': self.holder}]
        return {'slot_count': 1, 'slots': slots, 'jobs': [self.holder] if self.holder else [],
                'queue': list(self.queue.values()), 'light': {'queue': [], 'jobs': []}}

    def command(self, name, command, worker='plain', session='cli-a', visible=True, thread=None):
        return Work(self, name, command, WORKERS[worker] if isinstance(worker, str) else worker, session, visible, thread)

    def took(self, minutes, times=3, kind='e2e'):
        """The history of `heavy-job`: finished jobs of that kind that ran for `minutes`."""
        rows = []
        for n in range(times):
            job, at = f'old-{n}', self.start - 86400 - n * 7200
            rows += [{'event': 'queued', 'job': job, 't': at, 'kind': kind, 'project': 'demo', 'mode': 'run'},
                     {'event': 'admitted', 'job': job, 't': at + 5},
                     {'event': 'ended', 'job': job, 't': at + 5 + minutes * 60, 'code': 0, 'signal': None}]
        self.case.write(self.case.env['HEAVY_JOB_HISTORY'], ''.join(json.dumps(r) + '\n' for r in rows))

    def tasks(self, *argv):
        """What the read-only listing says, as rows."""
        code, out = self.cli_call('tasks', '--json', '--dir', self.case.repo_dir, *argv)
        if code:
            raise AssertionError(out)
        return json.loads(out)

    # ------------------------------------------------------------ transcripts

    def transcript(self, name):
        folder = os.path.join(self.case.projects, re.sub(r'[^A-Za-z0-9-]', '-', self.case.repo_dir))
        path = os.path.join(folder, f'{name}.jsonl')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        return path

    def record(self, name, kind, content, at=None, **extra):
        at = self.now if at is None else at
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(at)) + '.%03dZ' % (at % 1 * 1000)
        with open(self.transcript(name), 'a') as fh:
            fh.write(json.dumps(dict({'type': kind, 'timestamp': stamp,
                                      'message': {'role': kind, 'content': content}}, **extra)) + '\n')
        os.utime(self.transcript(name), (self.now, self.now))

    def say(self, name, text):
        """The last words of a turn."""
        self.record(name, 'assistant', [{'type': 'text', 'text': text}])

    def call(self, name, tool, args, result='ok', at=None, error=False):
        """One tool call; `result` None leaves it running. Returns its id."""
        self.calls += 1
        call = f'toolu_{self.calls}'
        self.record(name, 'assistant', [{'type': 'tool_use', 'id': call, 'name': tool, 'input': args}], at)
        if result is not None:
            self.answer(name, call, result, at, error)
        return call

    def answer(self, name, call, result='ok', at=None, error=False):
        item = {'type': 'tool_result', 'tool_use_id': call, 'content': result}
        self.record(name, 'user', [dict(item, is_error=True) if error else item], at)

    def notify(self, name, call, task, code):
        self.record(name, 'user', f'<task-notification><task-id>{task}</task-id><tool-use-id>{call}</tool-use-id>'
                                  f'<summary>completed (exit code {code})</summary></task-notification>')

    def notice(self, name, text):
        """A turn that a hook opens, as the CLI writes it."""
        self.record(name, 'user', '<task-notification>\n<summary>Stop hook feedback</summary>\n</task-notification>\n'
                    f'<system-reminder>\nStop hook blocking error from command "Stop": {text}</system-reminder>',
                    origin={'kind': 'task-notification', 'producer': 'session-task'})

    def exit_queue(self, work, way, reason, *extra):
        """The supervisor silences the alarm of a queued job."""
        return self.cli_call('queue-exit', '--session', 'local_sup', '--dir', self.case.repo_dir, '--job', str(work.inner),
                             '--exit', way, '--reason', reason, *extra)

    def idle(self, session='local_a'):
        """`idle_s` of the listing of sessions, in minutes."""
        code, out = self.cli_call('sessions', '--json', '--dir', self.case.repo_dir)
        return next(r['idle_s'] for r in json.loads(out) if r['id'] == session) // 60

    def helper(self, name, assignment, session='cli-a'):
        """The transcript name of a helper of the session, which has just been launched."""
        path = f'{session}/subagents/agent-{name}'
        self.record(path, 'user', assignment)
        self.case.write(self.transcript(path)[:-len('.jsonl')] + '.meta.json', json.dumps({'description': assignment}))
        return path

    # ------------------------------------------------------------ the cloud

    def cloud(self, state, run=RUN_ID, event=None, worker='running', known=True):
        """A cloud run in the ledger, and its remote session as the shared cache of the machine last saw it."""
        self.case.write(os.path.join(self.case.cloud_state_dir, f'{self.case.key}.json'), json.dumps(
            {'project': self.case.key, 'runs': {run: {'run': run, 'state': state, 'session': 'session_1', 'suite': 'all'}}}))
        rows = [{'id': 'session_1', 'worker': worker, 'last_event_at': self.iso(event)}] if known else []
        self.case.write(os.path.join(self.case.env['SUPERVISOR_LOCK_HOME'], 'cloud', 'active.json'),
                        json.dumps({'time': self.now, 'sessions': rows, 'rows': rows}))

    # ------------------------------------------------------------ the parties

    def cli_call(self, *argv):
        """(exit code, output) of one `supervisor-lock` command at this minute."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                args = self.lib_cli.build_parser().parse_args(argv)
                code = args.func(args)
            except SystemExit as e:
                code = e.code if isinstance(e.code, int) else 2
        return code or 0, out.getvalue()

    def review(self, task, doing, did, verdict='correcto', session='cli-a', ordered='yes', *extra, by=None):
        os.environ['CLAUDE_CODE_SESSION_ID'] = by or session
        self.call(session, 'Bash', {'command': f'~/.claude/scripts/supervisor-lock review --session {session} --task {task}'})
        result = self.cli_call('review', '--session', session, '--dir', self.case.repo_dir, '--task', task, '--doing',
                               doing, '--as-ordered', ordered, '--verdict', verdict, '--did', did, *extra)
        self.done.append((self.minute, 'review') + result)
        return result

    def act(self, task, action, reason, *extra, target='local_a'):
        result = self.cli_call('task-action', '--session', 'local_sup', '--dir', self.case.repo_dir, '--target', target,
                               '--task', task, '--action', action, '--reason', reason, *extra)
        self.done.append((self.minute, 'action') + result)
        return result

    def look(self):
        """One minute of the three parties, in the order in which they are responsible."""
        machine = self.reviews.stalls.Machine
        if self.child_awake:
            text = self.reviews.due_now('cli-a', self.case.repo_dir, True, self.now, machine())[1]
            if text:
                self.log.append((self.minute, 'session', text))
                if self.child:
                    self.notice('cli-a', text)
                    self.child(text)
                    self.say('cli-a', 'hecho')
        if self.sup_awake:
            lines = self.reviews.poll(self.project, 'local_sup', self.rows, self.now)
            for line in lines:
                self.log.append((self.minute, 'supervisor', line))
            if lines and self.sup:
                self.sup(lines)
        if self.watchdog_at(self.minute):
            try:
                from supervisor import overdue
            except ImportError:
                return
            overdue.machine_round(self.now)

    def run(self, until, script=None, minutes=None):
        """Go through the minutes up to `until`: first what happens (`script(minute)`), then who looks."""
        for minute in minutes or range(until + 1):
            self.now = self.case.now = self.start + minute * 60
            if script:
                script(minute)
            self.look()
        return self

    def told(self, who, word=''):
        return [m for m, party, text in self.log if party == who and word in text]
