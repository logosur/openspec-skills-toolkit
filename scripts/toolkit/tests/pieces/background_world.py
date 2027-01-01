"""A simulated machine for the limits of background work: one clock, processes, transcripts, the machine queue, the
cloud ledger and the two parties that look at it (the session and its supervisor).

It knows nothing about how the code decides. A test says what happens at each minute and how each party answers; the
result is the timeline of who was told what. Each world runs in its own forked process, so a scenario is plain Python
and the library is loaded fresh with the paths of that world."""
import atexit
import builtins
import contextlib
import copy
import errno
import fcntl
import functools
import glob
import io
import json
import multiprocessing
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_supervisor_stalls import StallBase
from scripts.toolkit.tests.pieces.test_supervisor_waits import LIB, RUN_ID, bash_argv

HOOK = str(REPO_ROOT / 'global/hooks/task-review')
ENTRY = str(REPO_ROOT / 'global/scripts/supervisor-lock')
SUPERVISOR_LOCK = os.path.join(os.path.abspath(__file__).split('/scripts/toolkit/')[0], 'global', 'scripts', 'supervisor-lock')
WATCHER = '~/.claude/scripts/supervisor-lock wait --owner local_sup --timeout 600'
SUITE = ['python3', '-m', 'pytest', 'tests']
COMPILER = ['gradle', 'assembleDebug']
WORKERS = {'test': SUITE, 'build': COMPILER, 'screenshots': ['node', 'capture.js'], 'deploy': ['rsync', '-a', 'x', 'y'],
           'install': ['node', 'installer.js'], 'plain': ['python3', 'crawl.py']}
# without a digit: numbers do not make a line new
WORDS = [a + b + c for a in 'bcdfglmnprst' for b in 'aeiou' for c in 'lnrst']


class WorldCase(StallBase):
    """A StallBase whose machine is prepared once for several tests. Preparing it starts the entry point three times,
    which cost more than most scenarios; each test gets it back as it was prepared, at the same paths."""

    LASTS_S = 300                       # its session is a real process that lives 600 s
    prepared = None                     # (the case that prepared it, its copy, its attributes, when)

    def setUp(self):
        if not WorldCase.prepared or time.monotonic() - WorldCase.prepared[3] > self.LASTS_S:
            WorldCase.prepare()
        owner, kept, attributes, _at = WorldCase.prepared
        shutil.rmtree(owner.tmp, ignore_errors=True)
        shutil.copytree(kept, owner.tmp, symlinks=True)
        self.__dict__.update(copy.deepcopy(attributes))
        self.child_proc = owner.child_proc

    @staticmethod
    def prepare():
        WorldCase.forget()
        owner = StallBase()
        new = set(owner.__dict__)
        owner.setUp()
        kept = tempfile.mkdtemp(prefix='prepared-')
        shutil.copytree(owner.tmp, kept, symlinks=True, dirs_exist_ok=True)
        attributes = {k: v for k, v in owner.__dict__.items() if k not in new and k != 'child_proc'}
        WorldCase.prepared = (owner, kept, attributes, time.monotonic())

    @staticmethod
    def forget():
        if WorldCase.prepared:
            WorldCase.prepared[0].doCleanups()
            shutil.rmtree(WorldCase.prepared[1], ignore_errors=True)
            WorldCase.prepared = None


atexit.register(WorldCase.forget)


def simulate(case, scenario, *args, speaks=True):
    """What `scenario(world, *args)` returns, run in a forked process on a world built over `case` (a StallBase)."""
    return collect(start(case, scenario, *args, speaks=speaks))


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


def start(case, scenario, *args, speaks=True):
    ctx = multiprocessing.get_context('fork')
    ours, theirs = ctx.Pipe(False)

    def body():
        try:
            separate(case)
            answer = ('ok', scenario(World(case, speaks), *args))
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

    def __init__(self, world, name, command, worker, session, visible, thread=None, cwd=None):
        self.cwd, self.fds = cwd or world.case.repo_dir, 2
        self.world, self.name, self.command, self.session, self.visible = world, name, command, session, visible
        self.shell, self.inner, self.leaf = world.pid(), world.pid(), world.pid()
        self.worker, self.born, self.cpu_s, self.lines, self.alive = worker, world.now, 0, 0, True
        self.output = os.path.join(world.case.tmp, 'tasks', f'{name}.output')
        world.case.write(self.output, '')
        os.utime(self.output, (world.now, world.now))
        world.case.add_wait(self.shell, world.cli[session], command, age=0, cwd=self.cwd)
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
                                       'cwd': self.cwd, 'queued': self.world.iso(), 'pool': 'heavy'}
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
                                 'cwd': self.cwd, 'started_ts': self.world.now}
        self.leaf = self.world.pid()
        self.world.case.add_proc(self.leaf, parent, self.worker, age=0, cwd=self.cwd)
        self.link(self.leaf)
        return self

    def open(self, target, flags=None):
        """One more descriptor of the process that does the work."""
        base = os.path.join(self.world.case.proc, str(self.leaf))
        os.symlink(target, os.path.join(base, 'fd', str(self.fds)))
        if flags is not None:
            self.world.case.write(os.path.join(base, 'fdinfo', str(self.fds)), f'pos:\t0\nflags:\t{flags}\n')
        self.fds += 1

    def writes(self, path):
        """It holds `path` open to write to it."""
        self.world.case.write(path, '')
        os.utime(path, (self.world.now, self.world.now))
        self.open(path, '0102001')
        return self

    def append(self, path, text):
        with open(path, 'a') as fh:
            fh.write(text + '\n')
        os.utime(path, (self.world.now, self.world.now))

    def listens(self, port):
        """It accepts connections on `port`."""
        inode = 100000 + port
        self.open(f'socket:[{inode}]')
        table = os.path.join(self.world.case.proc, 'net', 'tcp')
        if not os.path.exists(table):
            self.world.case.write(table, '  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt'
                                         '   uid  timeout inode\n')
        with open(table, 'a') as fh:
            fh.write(f'   0: 0100007F:{port:04X} 00000000:0000 0A 00000000:00000000 00:00000000 00000000  '
                     f'{os.getuid()}        0 {inode} 1 0000000000000000 100 0 0 10 0\n')
        return self

    def held(self):
        """It holds a slot of the queue for as long as it lives (`heavy-job hold`)."""
        self.world.holds.append({'pid': self.inner, 'label': self.name, 'project': 'demo', 'mode': 'hold',
                                 'cwd': self.cwd, 'started_ts': self.world.now})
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

    def end(self, notify=False, code=0, said='ok'):
        self.alive = False
        for pid in (self.leaf, self.inner, self.shell):
            self.world.remove(pid)
        self.world.queue.pop(self.name, None)
        if self.world.holder and self.world.holder['pid'] == self.inner:
            self.world.holder = None
        self.world.holds = [h for h in self.world.holds if h['pid'] != self.inner]
        if self.thread != self.session:
            self.world.answer(self.thread, self.call, f'Exit code {code}' if code else said, error=bool(code))
        elif notify:
            self.world.notify(self.session, self.call, self.name, code)


def unreadable(path):
    """Nobody in this process can open `path`, root neither: without its permissions it would read it all the same."""
    real, closed = builtins.open, os.path.abspath(path)

    def refusing(file, *args, **kw):
        if isinstance(file, (str, os.PathLike)) and os.path.abspath(file) == closed:
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), file)
        return real(file, *args, **kw)
    builtins.open = refusing


class World:
    def __init__(self, case, speaks=True):
        """With `speaks`, the check of the records passed for this version of the rule (R16b): every notice is told."""
        self.shift, self.lines_moved = 0, 0
        self.case, self.start, self.now = case, case.now, case.now
        self.log, self.queue, self.holder, self.pids, self.calls, self.done = [], {}, None, 5000, 0, []
        self.holds, self.owner, self.works = [], 'local_sup', []
        self.timer = False              # the timer of the watchdog, every 10 minutes
        self.cli = {'cli-a': case.cli_pid, 'cli-sup': os.getppid()}
        self.folders = {}               # the folder of each session that went to another one
        self.child, self.sup = None, None               # how each one answers what it is told; None: it does nothing
        self.child_awake = self.sup_awake = True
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
        if speaks:
            self.passed(case)
        from supervisor import cli, projects, providers, reviews
        # a machine that has had these limits for long; a scenario of their first round says otherwise
        case.write(os.path.join(case.env['SUPERVISOR_LOCK_HOME'], 'reviews', 'first-round.json'), '{"at": 0}')
        # which repository a folder belongs to does not change in a world: one `git` for each folder, not two a minute
        projects.common_dir_of = functools.lru_cache(None)(projects.common_dir_of)
        cli.build_parser = functools.lru_cache(None)(cli.build_parser)
        self.lib_cli, self.reviews, self.providers = cli, reviews, providers
        providers.heavy_job_state = self.heavy
        # the screen of the owner: what the notice center has open, by key; `groups`, whether there is a center at all
        self.screen, self.groups = {}, False
        self.center = {name: getattr(providers, name) for name in ('notify', 'notice_over', 'notices_grouped')}
        providers.notices_grouped = lambda: self.groups

        def notify(title, text, key, **fields):
            if key == 'supervision:reports':            # the periodic report: it comes with the hour of the day, not with the work
                return True
            self.log.append((self.minute, 'owner', f'{title}: {text}'))
            self.screen[key] = {'title': title, 'text': text, **fields}
            return True
        providers.notify = notify
        providers.notice_over = lambda *keys: [self.screen.pop(key, None) for key in keys] and True
        # the account of R16d goes with every answer: the latest hour that the program admits
        self.hours = {}
        self.accounts = '--until' in self.cli_call('review', '--help')[1]
        self.watcher(True)
        self.project = {'key': case.key, 'checkout': case.repo_dir, 'name': 'demo'}

    def passed(self, case, rule=1):
        """What `limits-check` leaves when it passes, and the setting that asks for the notices."""
        case.write(os.path.join(case.env['CLAUDE_TOOLKIT_CONFIG_DIR'], 'supervision.json'), '{"limits_mode": "on"}')
        case.write(os.path.join(case.env['SUPERVISOR_LOCK_HOME'], 'reviews', 'limits', 'passed.json'),
                   json.dumps({'rule': rule, 'at': case.now}))

    def join(self, sid, cli, cwd=None):
        """One more session of the project, which its supervisor watches."""
        self.cli[cli] = self.pid()
        self.case.add_proc(self.cli[cli], 1, ['claude'], age=0)
        self.case.write(os.path.join(self.case.cli, f'{self.cli[cli]}.json'), json.dumps(
            {'pid': self.cli[cli], 'sessionId': cli, 'hostSessionId': sid, 'cwd': cwd or self.case.repo_dir}))
        self.rows.append({'id': sid, 'cli': cli, 'cwd': cwd or self.case.repo_dir, 'live': True, 'title': sid,
                          'transcript': None})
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
        return round((self.now + self.shift - self.start) / 60)

    def back(self, seconds):
        """The clock of the machine goes back: the same processes, with the same ticks since it started."""
        self.shift += seconds
        self.now = self.case.now = self.now - seconds
        self.case.set_clock(self.case.btime - seconds, self.now)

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
        shutil.rmtree(base, ignore_errors=True)

    def heavy(self):
        jobs = ([self.holder] if self.holder else []) + self.holds
        slots = [{'slot': n, 'held': True, 'holder': job} for n, job in enumerate(jobs)] or [
            {'slot': 0, 'held': False, 'holder': None}]
        return {'slot_count': len(slots), 'slots': slots, 'jobs': jobs,
                'queue': list(self.queue.values()), 'light': {'queue': [], 'jobs': []}}

    def command(self, name, command, worker='plain', session='cli-a', visible=True, thread=None, cwd=None):
        work = Work(self, name, command, WORKERS[worker] if isinstance(worker, str) else worker, session, visible, thread,
                    cwd)
        self.works.append(work)
        return work

    def own_watcher(self, command, session='cli-a', owner='local_a', name='watch', above=()):
        """A watcher of the supervision that really executes, under an order of `session`; `above`: the words of the program that
        stays between the two, as `timeout` does."""
        work, argv = self.command(name, command, 'plain', session), ['python3', SUPERVISOR_LOCK, 'wait', '--owner', owner]
        if not above:
            return work.run(argv)
        self.case.add_proc(work.inner, work.shell, [*above, *argv], age=0, cwd=work.cwd)
        holder = self.holder
        work.run(argv)
        self.holder = holder                            # it is no job of the queue
        return work

    def loose(self, argv, exe='/usr/bin/bash', parent=1, session='cli-a', project=False, child=True):
        """A process that no longer hangs from the session that started it. Its environment says which one it was."""
        pid = self.pid()
        self.case.add_proc(pid, parent, argv, age=0, cwd=self.case.repo_dir)
        self.belongs(pid, session, exe, project, child)
        return pid

    def belongs(self, pid, session='cli-a', exe='/usr/bin/python3', project=False, child=True):
        base = os.path.join(self.case.proc, str(pid))
        names = [f'CLAUDE_CODE_SESSION_ID={session}'] + ['CLAUDE_CODE_CHILD_SESSION=1'] * child \
            + [f'CLAUDE_PROJECT_DIR={self.case.repo_dir}'] * project
        self.case.write(os.path.join(base, 'environ'), '\0'.join(['PATH=/usr/bin'] + names) + '\0')
        os.symlink(exe, os.path.join(base, 'exe'))

    def moves(self, pool='heavy'):
        """A job of the queue ends and the next one begins, by the record of `heavy-job`."""
        self.lines_moved += 1
        mine = f'other-{self.lines_moved}'
        for event in ({'event': 'queued', 'job': mine, 'pool': pool, 'kind': 'e2e', 'project': 'other', 'label': mine},
                      {'event': 'ended', 'job': f'other-{self.lines_moved - 1}', 'code': 0, 'signal': None},
                      {'event': 'admitted', 'job': mine, 'slots': [0]}):
            with open(self.case.env['HEAVY_JOB_HISTORY'], 'a') as fh:
                fh.write(json.dumps(dict(event, t=self.now)) + '\n')

    def busy(self, session='cli-a'):
        """Another process keeps the review files of a session locked; what it returns lets them go when closed."""
        folder = os.path.join(self.case.env['SUPERVISOR_LOCK_HOME'], 'reviews')
        held = []
        for name in (f'{session}.lock', f'{session}.bounded.lock'):
            held.append(open(os.path.join(folder, name), 'a'))
            fcntl.flock(held[-1], fcntl.LOCK_EX)
        return held

    def detached(self, job, argv, session='cli-a', queued=False, kind='test'):
        """A job of `heavy-job run --detach` that `session` launched: its record, its runner and the work below it."""
        base = os.path.join(self.case.jobs, job)
        runner = self.pid()
        self.case.write(os.path.join(base, 'job.json'), json.dumps(
            {'id': job, 'argv': argv, 'cwd': self.case.repo_dir, 'kind': kind, 'label': job, 'session': session,
             'project': 'demo', 'requested_ts': self.now}))
        self.case.write(os.path.join(base, 'log'), '')
        os.utime(os.path.join(base, 'log'), (self.now, self.now))
        self.case.add_proc(runner, 1, ['python3', 'heavy-job', '_detached', job], age=0, cwd=self.case.repo_dir)
        self.case.write(os.path.join(base, 'runner.json'), json.dumps({'pid': runner, 'admitted': None if queued else 'x'}))
        if queued:
            self.queue[job] = {'pid': runner, 'position': 1, 'label': job, 'project': 'demo', 'detached': job,
                               'cwd': self.case.repo_dir, 'queued': self.iso(), 'pool': 'heavy'}
            return runner
        work = self.pid()
        self.case.add_proc(work, runner, argv, age=0, cwd=self.case.repo_dir)
        return work

    def worktree(self, name):
        """One more worktree of the repository, on its own branch."""
        path = os.path.join(self.case.tmp, name)
        subprocess.run(['git', 'worktree', 'add', '-q', '-b', name, path], cwd=self.case.repo_dir, check=True,
                       capture_output=True)
        return path

    def die(self, cli='cli-a', alone=False):
        """The application closes: the process of the session and everything below it are gone. `alone`: nobody closed it, so
        the record that the CLI takes away when it ends stays."""
        for work in self.works:
            if work.session == cli and work.alive:
                work.alive = False
                for pid in (work.leaf, work.inner, work.shell):
                    self.remove(pid)
                self.queue.pop(work.name, None)
        self.remove(self.cli[cli])
        record = os.path.join(self.case.cli, f'{self.cli[cli]}.json')
        if alone:
            with open(record) as fh:
                data = dict(json.load(fh), startedAt=int(self.start * 1000))
            self.case.write(record, json.dumps(data))
        else:
            os.unlink(record)
        for row in self.rows:
            if row['cli'] == cli:
                row['live'] = False
        if cli == 'cli-a':
            self.watcher(False)

    def revive(self, cli='cli-a'):
        host, cwd = next((r['id'], r['cwd']) for r in self.rows if r['cli'] == cli)
        self.case.add_session(self.cli[cli], cli, host, cwd)
        for row in self.rows:
            if row['cli'] == cli:
                row['live'] = True
        if cli == 'cli-a':
            self.watcher(True)

    def unsupervised(self):
        """Nobody supervises the project."""
        shutil.rmtree(os.path.join(self.case.env['SUPERVISOR_LOCK_HOME'], 'locks'))
        self.sup_awake = False

    # ------------------------------------------------------------ transcripts

    def transcript(self, name):
        folder = self.folders.get(name.split('/')[0], self.case.repo_dir)
        path = os.path.join(self.case.projects, re.sub(r'[^A-Za-z0-9-]', '-', folder), f'{name}.jsonl')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        return path

    def moves_to(self, folder, session='cli-a'):
        """The session goes to another folder, and the app takes the records of it and of its helpers there."""
        old = self.transcript(session)
        self.folders[session] = next(r for r in self.rows if r['cli'] == session)['cwd'] = folder
        new = self.transcript(session)
        os.rename(old, new)
        if os.path.isdir(old[:-len('.jsonl')]):
            os.rename(old[:-len('.jsonl')], new[:-len('.jsonl')])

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

    def helper(self, name, assignment, session='cli-a', workflow='', by=''):
        """The transcript name of a helper of the session, which has just been launched; `by`: the name of the helper that did."""
        path = f'{session}/subagents/' + (f'workflows/{workflow}/' if workflow else '') + f'agent-{name}'
        self.record(path, 'user', assignment)
        self.meta(path, description=assignment, **({'inWorkflowRun': True} if workflow else {}), **({'parentAgentId': by} if by else {}))
        if workflow:
            self.journal(workflow, type='started', key=name, agentId=name)
        return path

    def meta(self, helper, **fields):
        path = self.transcript(helper)[:-len('.jsonl')] + '.meta.json'
        known = json.load(open(path)) if os.path.exists(path) else {}
        self.case.write(path, json.dumps(dict(known, **fields)))

    def journal(self, workflow, session='cli-a', **line):
        with open(os.path.join(os.path.dirname(self.transcript(f'{session}/subagents/workflows/{workflow}/x')),
                               'journal.jsonl'), 'a') as fh:
            fh.write(json.dumps(line) + '\n')

    def provider_error(self, helper, kind='rate_limit', text='API Error: the request was refused'):
        """The last record of a helper that the provider cut, as the CLI writes it."""
        self.record(helper, 'assistant', [{'type': 'text', 'text': text}], isApiErrorMessage=True, error=kind)
        self.meta(helper, finished=True)

    # ------------------------------------------------------------ the cloud

    def cloud(self, state, run=RUN_ID, event=None, worker='running', known=True, requester='cli-a', created=None):
        """A cloud run in the ledger, and its remote session as the shared cache of the machine last saw it."""
        path = os.path.join(self.case.cloud_state_dir, f'{self.case.key}.json')
        runs = json.load(open(path))['runs'] if os.path.exists(path) else {}
        before = runs.get(run) or {}
        runs[run] = {'run': run, 'state': state, 'session': 'session_1', 'suite': 'all', 'requester': requester,
                     'command': 'all', 'created': before.get('created') or self.iso(created)}
        self.case.write(path, json.dumps({'project': self.case.key, 'runs': runs}))
        rows = [{'id': 'session_1', 'worker': worker, 'last_event_at': self.iso(event)}] if known else []
        self.case.write(os.path.join(self.case.env['SUPERVISOR_LOCK_HOME'], 'cloud', 'active.json'),
                        json.dumps({'time': self.now, 'sessions': rows, 'rows': rows}))

    # ------------------------------------------------------------ the parties

    def cli_call(self, *argv, stdin=None):
        """(exit code, output) of one `supervisor-lock` command at this minute."""
        out, before = io.StringIO(), sys.stdin
        sys.stdin = before if stdin is None else io.StringIO(stdin)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                try:
                    args = self.lib_cli.build_parser().parse_args(argv)
                    code = args.func(args)
                except SystemExit as e:
                    code = e.code if isinstance(e.code, int) else 2
        finally:
            sys.stdin = before
        return code or 0, out.getvalue()

    def review(self, task, doing, did, verdict='correcto', session='cli-a', ordered='yes', *extra, by=None):
        if self.accounts and '--until' not in extra and '--expect-min' not in extra and '--exit' not in extra:
            if self.hours.get(task, 0) <= self.now:         # a new hour only when the one it gave has passed
                self.hours[task] = (self.now + 30 * 60) // 60 * 60
            extra = (*extra, '--produced', did, '--time-in', doing,
                     '--until', time.strftime('%H:%M', time.localtime(self.hours[task])))
        os.environ['CLAUDE_CODE_SESSION_ID'] = by or session
        self.call(session, 'Bash', {'command': f'~/.claude/scripts/supervisor-lock review --session {session} --task {task}'})
        result = self.cli_call('review', '--session', session, '--dir', self.rows[0]['cwd'], '--task', task, '--doing',
                               doing, '--as-ordered', ordered, '--verdict', verdict, '--did', did, *extra)
        os.environ['CLAUDE_CODE_SESSION_ID'] = 'cli-a'
        self.done.append((self.minute, 'review') + result)
        if task in self.hours and not self.accounted(self.hours[task]):
            del self.hours[task]                            # nobody had asked for an hour yet
        return result

    def accounted(self, hour):
        """Whether the ledger keeps `hour` as the one that some work gave."""
        for path in glob.glob(os.path.join(self.case.env['SUPERVISOR_LOCK_HOME'], 'reviews', 'goals-*.json')):
            with open(path) as fh:
                if any(h['at'] == hour for g in json.load(fh)['goals'].values() for name in ('clock', 'shadow')
                       for h in ((g.get(name) or {}).get('acc') or {}).get('hours', [])):
                    return True
        return False

    def case_exit(self, task, *extra, by='cli-a', session='cli-a'):
        """An answer about a task that is over: no sentences, only the way out."""
        os.environ['CLAUDE_CODE_SESSION_ID'] = by
        result = self.cli_call('review', '--session', session, '--dir', self.case.repo_dir, '--task', task, *extra)
        os.environ['CLAUDE_CODE_SESSION_ID'] = 'cli-a'
        self.done.append((self.minute, 'exit') + result)
        return result

    def listing(self, session='cli-a'):
        """What `review` prints without a task."""
        return self.cli_call('review', '--session', session, '--dir', self.rows[0]['cwd'])[1]

    def gate(self, session='cli-a', tasks=()):
        """What the Stop hook of a session says when it ends its turn with `tasks` flying."""
        return self.reviews.gate({'session_id': session, 'cwd': self.rows[0]['cwd'], 'background_tasks': list(tasks)},
                                 self.now)

    def hook_of_session(self, tasks=()):
        """The same through the real shell hook, which decides alone whether Python starts at all."""
        payload = json.dumps({'hook_event_name': 'Stop', 'session_id': 'cli-a', 'cwd': self.rows[0]['cwd'],
                              'background_tasks': list(tasks)}, separators=(',', ':'))
        return subprocess.run([HOOK, 'gate'], input=payload, capture_output=True, text=True, timeout=60,
                              env=dict(os.environ, TASK_REVIEW_LOCK=ENTRY)).stdout

    def stop(self):
        """The reason the Stop hook of the supervisor gives to hold its turn, or ''."""
        payload = {'hook_event_name': 'Stop', 'session_id': 'cli-sup', 'cwd': self.case.repo_dir, 'stop_hook_active': False,
                   'last_assistant_message': 'Sigo con ello.', 'background_tasks': [{'status': 'running', 'command': WATCHER}]}
        out = self.cli_call('hook', stdin=json.dumps(payload))[1].strip()
        return json.loads(out).get('reason', '') if out else ''

    def look(self):
        """One minute of the two parties, in the order in which they are responsible."""
        machine, cwd = self.reviews.stalls.Machine, self.rows[0]['cwd']
        if self.timer and self.minute % 10 == 0:
            self.cli_call('watchdog', '--notify')
        if self.child_awake and not self.reviews.kept_still(cwd):
            text = self.reviews.due_now('cli-a', cwd, True, self.now, machine())[1]
            if text:
                self.log.append((self.minute, 'session', text))
                if self.child:
                    self.notice('cli-a', text)
                    self.child(text)
                    self.say('cli-a', 'hecho')
        if self.sup_awake:
            lines = self.reviews.poll(self.project, self.owner, self.rows, self.now)
            for line in lines:
                self.log.append((self.minute, 'supervisor', line))
            if lines and self.sup:
                self.sup(lines)

    def run(self, until, script=None, minutes=None):
        """Go through the minutes up to `until`: first what happens (`script(minute)`), then who looks."""
        for minute in range(until + 1) if minutes is None else minutes:
            self.now = self.case.now = self.start + minute * 60 - self.shift
            if script:
                script(minute)
            self.look()
        return self

    def told(self, who, word=''):
        return [m for m, party, text in self.log if party == who and word in text]

    def text(self, who, minute):
        return ' '.join(t for m, party, t in self.log if party == who and m == minute)
