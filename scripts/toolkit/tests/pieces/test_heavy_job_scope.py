"""Tests for the own scope of attached jobs (`heavy-job run|hold` through `systemd-run --user --scope`) and for the
parent-death signal of `run`.

Everything is synthetic: `systemd-run` is a fake shell script that records its arguments and, like the real one, execs
the command after `--` in the same pid (or exits 1 without running it, to stand for a scope that cannot be created).
HOME, the config directory and the state directory are temporary. No real systemd unit is created.
"""
import fcntl
import importlib.machinery
import importlib.util
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

# The safety defaults of the suite (scripts/toolkit/tests/__init__.py: no real systemd scope or unit, no read of the
# machine's pressure, no change to a real oomd preference) also apply when this file runs as a loose script.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.paths import REPO_ROOT

SCRIPT = str(REPO_ROOT / 'global/scripts/heavy-job')

FAKE_SYSTEMD_RUN = r'''#!/bin/sh
# fake systemd-run: record the call, then behave like `systemd-run --scope` (exec the command after `--`)
printf '%s\n' "$*" >> "$FAKE_SYSTEMD_RUN_LOG"
while [ $# -gt 0 ]; do a=$1; shift; [ "$a" = "--" ] && break; done
if [ -n "$FAKE_SYSTEMD_RUN_HANG" ] && { [ "$*" != "true" ] || [ -n "$FAKE_SYSTEMD_RUN_HANG_PROBE" ]; }; then
  # a systemd-run that never answers (the user bus is stuck): record its pid, then wait for good
  echo $$ >> "$FAKE_SYSTEMD_RUN_HANG"; exec sleep 300
fi
if [ -n "$FAKE_SYSTEMD_RUN_FAIL" ]; then
  echo "Failed to start transient scope unit: fake" >&2; exit 1
fi
if [ -n "$FAKE_SYSTEMD_RUN_FAIL_PROBE" ] && [ "$*" = "true" ]; then
  echo "Failed to start transient scope unit: fake probe" >&2; exit 1
fi
exec "$@"
'''


class ScopeCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='hjscope-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, 'home')
        self.config = os.path.join(self.tmp, 'config')
        self.runtime = os.path.join(self.tmp, 'runtime')
        for path in (self.home, self.config, self.runtime):
            os.makedirs(path)
        self.fake = os.path.join(self.tmp, 'systemd-run')
        with open(self.fake, 'w') as handle:
            handle.write(FAKE_SYSTEMD_RUN)
        os.chmod(self.fake, 0o755)
        self.log = os.path.join(self.tmp, 'systemd-run.log')
        self.env = dict(os.environ, HOME=self.home, CLAUDE_TOOLKIT_CONFIG_DIR=self.config,
                        HEAVY_JOB_DIR=os.path.join(self.tmp, 'state'), HEAVY_JOB_SLOTS='1', HEAVY_JOB_LIGHT_SLOTS='0',
                        HEAVY_JOB_SCAN='0', HEAVY_JOB_POLL='0.1', HEAVY_JOB_REAP_GRACE='1',
                        HEAVY_JOB_SCOPE_LAUNCHER='systemd', HEAVY_JOB_SYSTEMD_RUN=self.fake,
                        FAKE_SYSTEMD_RUN_LOG=self.log, XDG_RUNTIME_DIR=self.runtime,
                        PROJECT_PAUSE_BIN=os.path.join(self.tmp, 'none'), CLOUD_TESTS_BIN=os.path.join(self.tmp, 'none'),
                        HEAVY_JOB_INTERVENTIONS_LOG=os.path.join(self.tmp, 'i.log'),
                        HEAVY_JOB_SESSION_NAME='no-such-session-process')
        for key in ('HEAVY_JOB_ID', 'HEAVY_JOB_SLOT', 'HEAVY_JOB_OWNER', 'HEAVY_JOB_STATE', 'FAKE_SYSTEMD_RUN_FAIL',
                    'FAKE_SYSTEMD_RUN_FAIL_PROBE', 'FAKE_SYSTEMD_RUN_HANG', 'FAKE_SYSTEMD_RUN_HANG_PROBE'):
            self.env.pop(key, None)

    def hj(self, *args, env=None, timeout=60):
        return subprocess.run([sys.executable, SCRIPT, *args], env=env or self.env, capture_output=True, text=True,
                              timeout=timeout, cwd=self.tmp)

    def calls(self):
        try:
            with open(self.log) as handle:
                return [line.rstrip('\n') for line in handle]
        except OSError:
            return []

    def write_config(self, **values):
        with open(os.path.join(self.config, 'heavy-job.json'), 'w') as handle:
            json.dump(values, handle)

    def py(self, code):
        return [sys.executable, '-c', code]

    @staticmethod
    def wait_dead(pid, seconds=10.0):
        """True when the process is gone or a zombie (our own child that nobody collected yet)."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                with open(f'/proc/{pid}/stat') as handle:
                    if handle.read().split(')')[-1].split()[0] in ('Z', 'X'):
                        return True
            except OSError:
                return True
            time.sleep(0.05)
        return False


REPORT = ('import os, sys; print("ppid", os.getppid(), "owner", os.environ.get("HEAVY_JOB_OWNER", "").split(":")[0], '
          '"id", os.environ.get("HEAVY_JOB_ID", "")); sys.exit(3)')


class RunScopeTest(ScopeCase):
    def test_run_goes_through_a_scope_and_keeps_output_code_mark_and_pid(self):
        out = self.hj('run', '--kind', 'tests', '--label', 'unit', '--', *self.py(REPORT))
        self.assertEqual(out.returncode, 3, out.stderr)
        words = out.stdout.split()
        self.assertEqual(words[0], 'ppid')
        self.assertEqual(words[1], words[3], 'the command is the wrapper\'s own child: same pid through the exec chain')
        self.assertTrue(words[5], 'the job mark reaches the command')
        calls = self.calls()
        self.assertEqual(len(calls), 1, calls)
        self.assertIn('--user --scope --quiet --collect', calls[0])
        self.assertIn(f'--unit=heavy-job-run-{words[5]}.scope', calls[0])
        for prop in ('CPUWeight=20', 'MemoryHigh=70%', 'IOWeight=20'):
            self.assertIn(f'--property={prop}', calls[0])
        self.assertIn('--description=heavy-job unit', calls[0])

    def test_a_scope_that_cannot_be_created_falls_back_and_runs_the_command_once(self):
        counter = os.path.join(self.tmp, 'count')
        code = f'open({counter!r}, "a").write("x"); raise SystemExit(5)'
        out = self.hj('run', '--', *self.py(code), env=dict(self.env, FAKE_SYSTEMD_RUN_FAIL='1'))
        self.assertEqual(out.returncode, 5, out.stderr)
        with open(counter) as handle:
            self.assertEqual(handle.read(), 'x')
        self.assertIn('no se pudo crear el scope', out.stderr)
        self.assertEqual(len(self.calls()), 1)

    def test_a_systemd_run_that_hangs_is_stopped_and_the_command_runs_once(self):
        """The start signal has a limit: with a stuck user bus `run` neither waits for ever with the slot held nor runs
        the command twice."""
        counter = os.path.join(self.tmp, 'count')
        hung = os.path.join(self.tmp, 'hung.pids')
        self.write_config(scope_start_timeout_s=1)
        code = f'open({counter!r}, "a").write("x"); raise SystemExit(5)'
        began = time.monotonic()
        out = self.hj('run', '--', *self.py(code), env=dict(self.env, FAKE_SYSTEMD_RUN_HANG=hung), timeout=40)
        self.assertEqual(out.returncode, 5, out.stderr)
        self.assertLess(time.monotonic() - began, 20, 'it did not wait for the stuck systemd-run')
        with open(counter) as handle:
            self.assertEqual(handle.read(), 'x', 'the command ran exactly once')
        self.assertIn('no creó el scope propio', out.stderr)
        self.assertIn('en 1 s', out.stderr)
        with open(hung) as handle:
            stuck = [int(word) for word in handle.read().split()]
        self.assertEqual(len(stuck), 1, 'one systemd-run was started')
        self.assertTrue(self.wait_dead(stuck[0]), 'the stuck systemd-run was stopped by its pid')
        self.assertEqual(json.loads(self.hj('status', '--json').stdout)['free_effective'], 1, 'the slot was released')

    def test_the_start_limit_can_be_turned_off_and_a_bad_value_keeps_the_default(self):
        self.write_config(scope_start_timeout_s='soon')
        out = self.hj('run', '--', *self.py('pass'))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(self.calls()), 1)
        self.write_config(scope_start_timeout_s=0)
        out = self.hj('run', '--', *self.py('pass'))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(self.calls()), 2)

    def test_switched_off_by_the_variable(self):
        out = self.hj('run', '--', *self.py('pass'), env=dict(self.env, HEAVY_JOB_SCOPE_LAUNCHER='none'))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.calls(), [])

    def test_auto_needs_the_config_and_the_user_bus(self):
        env = dict(self.env, HEAVY_JOB_SCOPE_LAUNCHER='auto')
        self.assertEqual(self.hj('run', '--', *self.py('pass'), env=env).returncode, 0)
        self.assertEqual(self.calls(), [], 'no user bus socket: no scope')
        open(os.path.join(self.runtime, 'bus'), 'w').close()
        self.assertEqual(self.hj('run', '--', *self.py('pass'), env=env).returncode, 0)
        self.assertEqual(len(self.calls()), 1, 'bus present and scope on by default')
        self.write_config(scope=False)
        self.assertEqual(self.hj('run', '--', *self.py('pass'), env=env).returncode, 0)
        self.assertEqual(len(self.calls()), 1, 'scope false in the config piece: no scope')

    def test_an_unknown_command_keeps_the_usual_error(self):
        out = self.hj('run', '--', 'no-such-command-for-heavy-job-tests')
        self.assertEqual(out.returncode, 127, out.stderr)
        self.assertIn('no encuentro el comando', out.stderr)
        self.assertEqual(self.calls(), [])

    def test_a_nested_run_is_not_scoped_again(self):
        inner = f'{sys.executable} {SCRIPT} run -- {sys.executable} -c pass'
        out = self.hj('run', '--', 'sh', '-c', inner)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('dentro del hueco', out.stderr)
        self.assertEqual(len(self.calls()), 1, self.calls())

    def test_a_detached_job_is_not_scoped(self):
        env = dict(self.env, HEAVY_JOB_DETACHED_DIR=os.path.join(self.tmp, 'detached'), HEAVY_JOB_DETACH_LAUNCHER='setsid')
        out = self.hj('run', '--detach', '--', *self.py('print("hecho")'), env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        job_id = out.stdout.split()[0]
        waited = self.hj('wait', '--timeout', '30', job_id, env=env)
        self.assertEqual(waited.returncode, 0, waited.stderr)
        self.assertIn('hecho', waited.stdout)
        self.assertEqual(self.calls(), [])


class HoldScopeTest(ScopeCase):
    def test_hold_probes_then_execs_through_a_scope(self):
        out = self.hj('hold', '--kind', 'emulator', '--', *self.py(REPORT))
        self.assertEqual(out.returncode, 3, out.stderr)
        calls = self.calls()
        self.assertEqual(len(calls), 2, calls)
        self.assertTrue(calls[0].endswith('-- true') and '-probe.scope' in calls[0], calls[0])
        self.assertIn('--user --scope', calls[1])
        self.assertIn('--unit=heavy-job-run-', calls[1])
        words = out.stdout.split()
        self.assertTrue(words[5])

    def test_hold_with_a_probe_that_hangs_falls_back_after_the_limit(self):
        hung = os.path.join(self.tmp, 'hung.pids')
        self.write_config(scope_start_timeout_s=1)
        env = dict(self.env, FAKE_SYSTEMD_RUN_HANG=hung, FAKE_SYSTEMD_RUN_HANG_PROBE='1')
        began = time.monotonic()
        out = self.hj('hold', '--', *self.py(REPORT), env=env, timeout=40)
        self.assertEqual(out.returncode, 3, out.stderr)
        self.assertLess(time.monotonic() - began, 20)
        self.assertIn('no contestó a tiempo', out.stderr)
        with open(hung) as handle:
            stuck = [int(word) for word in handle.read().split()]
        self.assertTrue(all(self.wait_dead(pid) for pid in stuck), 'the stuck probe was killed')

    def test_hold_without_a_scope_when_the_probe_fails(self):
        out = self.hj('hold', '--', *self.py(REPORT), env=dict(self.env, FAKE_SYSTEMD_RUN_FAIL_PROBE='1'))
        self.assertEqual(out.returncode, 3, out.stderr)
        self.assertEqual(len(self.calls()), 1, 'only the probe')
        self.assertIn('no se pudo crear el scope', out.stderr)


class ParentDeathTest(ScopeCase):
    def start(self, env):
        pidfile = os.path.join(self.tmp, 'child.pid')
        code = f'import os, time; open({pidfile!r}, "w").write(str(os.getpid())); time.sleep(60)'
        wrapper = subprocess.Popen([sys.executable, SCRIPT, 'run', '--', *self.py(code)], env=env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=self.tmp)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                with open(pidfile) as handle:
                    text = handle.read()
                if text:
                    return wrapper, int(text)
            except OSError:
                pass
            time.sleep(0.05)
        wrapper.kill()
        self.fail('the command did not start')

    @staticmethod
    def alive(pid):
        try:
            with open(f'/proc/{pid}/stat') as handle:
                return handle.read().split(')')[-1].split()[0] not in ('Z', 'X')
        except OSError:
            return False

    def test_the_command_stops_when_the_wrapper_dies(self):
        wrapper, child = self.start(dict(self.env, HEAVY_JOB_SCOPE_LAUNCHER='none'))
        wrapper.kill()          # our own subprocess, by its pid
        wrapper.wait()
        deadline = time.monotonic() + 5
        while self.alive(child) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(self.alive(child))

    def test_switched_off_the_command_survives(self):
        self.write_config(pdeathsig=False)
        wrapper, child = self.start(dict(self.env, HEAVY_JOB_SCOPE_LAUNCHER='none'))
        self.addCleanup(lambda: self.alive(child) and os.kill(child, signal.SIGKILL))   # the test's own grandchild
        wrapper.kill()
        wrapper.wait()
        time.sleep(1.0)
        self.assertTrue(self.alive(child))


def alive(pid):
    try:
        with open(f'/proc/{pid}/stat') as handle:
            return handle.read().split(')')[-1].split()[0] not in ('Z', 'X')
    except OSError:
        return False


def wait_until(check, seconds=15.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return check()


def guards_of(job_id):
    """Pids of the `_guard` helpers of a job, read from /proc."""
    found = []
    for name in os.listdir('/proc'):
        if name.isdigit():
            try:
                with open(f'/proc/{name}/cmdline', 'rb') as handle:
                    words = handle.read().split(b'\0')
            except OSError:
                continue
            if b'_guard' in words and job_id.encode() in words:
                found.append(int(name))
    return found


TREE = ('import os, subprocess, sys, time; d = sys.argv[1]; '
        'sleeper = subprocess.Popen(["sleep", "60"]); '
        'open(d + "/sleep.pid", "w").write(str(sleeper.pid)); open(d + "/main.pid", "w").write(str(os.getpid())); '
        'open(d + "/job.id", "w").write(os.environ["HEAVY_JOB_ID"]); sleeper.wait()')


class GuardTest(ScopeCase):
    """The whole scope of a job dies with its launcher: PR_SET_PDEATHSIG only reaches the command itself, so a child of
    the command (`sleep` under `sh`) used to stay in the scope with the slot. The guard (`_guard`) stops it."""

    def tree_dir(self):
        path = os.path.join(self.tmp, 'tree')
        os.makedirs(path, exist_ok=True)
        return path

    def start_run(self, env, *extra):
        directory = self.tree_dir()
        wrapper = subprocess.Popen([sys.executable, SCRIPT, 'run', *extra, '--', *self.py(TREE), directory], env=env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, cwd=self.tmp)
        self.addCleanup(self.finish, wrapper)
        pids = {}
        for name in ('sleep.pid', 'main.pid', 'job.id'):
            path = os.path.join(directory, name)
            self.assertTrue(wait_until(lambda: os.path.exists(path) and os.path.getsize(path) > 0, 20),
                            f'the command did not start ({name})')
            with open(path) as handle:
                pids[name] = handle.read()
        self.addCleanup(self.kill_quietly, int(pids['sleep.pid']), int(pids['main.pid']))
        return wrapper, int(pids['sleep.pid']), int(pids['main.pid']), pids['job.id']

    @staticmethod
    def finish(wrapper):
        if wrapper.poll() is None:
            wrapper.kill()      # our own subprocess
        wrapper.wait()
        if wrapper.stderr:
            wrapper.stderr.close()

    @staticmethod
    def kill_quietly(*pids):
        for pid in pids:       # grandchildren this test started itself, by pid
            if alive(pid):
                os.kill(pid, signal.SIGKILL)

    def test_killing_the_wrapper_takes_the_children_and_frees_the_slot(self):
        wrapper, sleeper, main, job = self.start_run(self.env)
        guards = guards_of(job)
        self.assertEqual(len(guards), 1, 'one guard watches the job')
        def holds_slot():
            try:
                return any('slot-' in os.readlink(f'/proc/{guards[0]}/fd/{n}') for n in os.listdir(f'/proc/{guards[0]}/fd'))
            except OSError:
                return True
        self.assertTrue(wait_until(lambda: not holds_slot(), 10), 'the guard must not hold the slot')
        busy = self.hj('run', '--no-wait', '--', *self.py('pass'))
        self.assertEqual(busy.returncode, 75, 'the slot is taken while the job runs')
        began = time.monotonic()
        wrapper.kill()
        wrapper.wait()
        self.assertTrue(wait_until(lambda: not alive(sleeper), 10), 'the child of the command was stopped')
        # the command itself dies of its own signal, in no fixed order with its child: both share the 8 s limit below
        self.assertTrue(wait_until(lambda: not alive(main), 10), 'the command itself was stopped')
        stopped_after = time.monotonic() - began
        self.assertTrue(wait_until(lambda: self.hj('run', '--no-wait', '--', *self.py('pass')).returncode == 0, 10),
                        'the slot is free again')
        self.assertTrue(wait_until(lambda: not guards_of(job), 10), 'the guard left')
        self.assertLess(stopped_after, 8)
        with open(os.path.join(self.tmp, 'state', 'guard.log')) as handle:
            self.assertIn('el lanzador murió', handle.read())

    def test_a_job_that_ends_on_its_own_leaves_no_guard_and_no_complaint(self):
        directory = self.tree_dir()
        code = ('import os, sys; open(sys.argv[1] + "/job.id", "w").write(os.environ["HEAVY_JOB_ID"])')
        out = self.hj('run', '--', *self.py(code), directory)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn('dejó', out.stderr, 'the guard is not reported as a leftover')
        with open(os.path.join(directory, 'job.id')) as handle:
            job = handle.read()
        self.assertTrue(wait_until(lambda: not guards_of(job), 10), 'the guard leaves when the job ends')
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'state', 'guard.log')), 'it stopped nothing')

    def test_switched_off_there_is_no_guard_and_the_children_stay(self):
        self.write_config(pdeathsig=False)
        wrapper, sleeper, main, job = self.start_run(self.env)
        self.assertEqual(guards_of(job), [])
        wrapper.kill()
        wrapper.wait()
        time.sleep(1.5)
        self.assertTrue(alive(sleeper), 'before this change: the child outlives the wrapper')
        self.assertTrue(alive(main))

    def test_a_detached_job_has_no_guard(self):
        env = dict(self.env, HEAVY_JOB_DETACHED_DIR=os.path.join(self.tmp, 'detached'), HEAVY_JOB_DETACH_LAUNCHER='setsid')
        directory = self.tree_dir()
        code = ('import os, sys, time; open(sys.argv[1] + "/job.id", "w").write(os.environ["HEAVY_JOB_ID"]); time.sleep(1)')
        out = self.hj('run', '--detach', '--', *self.py(code), directory, env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        path = os.path.join(directory, 'job.id')
        self.assertTrue(wait_until(lambda: os.path.exists(path) and os.path.getsize(path) > 0, 20))
        with open(path) as handle:
            self.assertEqual(guards_of(handle.read()), [])
        self.assertEqual(self.hj('wait', '--timeout', '30', out.stdout.split()[0], env=env).returncode, 0)

    def test_hold_dies_with_the_session_that_launched_it(self):
        """`hold` has no wrapper: the watched launcher is the nearest ancestor named like the session process (here a
        stand-in copy of sh). Everything the command left in its scope stops when that session dies."""
        directory = self.tree_dir()
        stand_in = os.path.join(self.tmp, 'fakesession')
        shutil.copy('/bin/sh', stand_in)
        env = dict(self.env, HEAVY_JOB_SESSION_NAME='fakesession')
        line = ' '.join(shlex.quote(part) for part in
                        [sys.executable, SCRIPT, 'hold', '--kind', 'emulator', '--', *self.py(TREE), directory])
        session = subprocess.Popen([stand_in, '-c', f'{line}; echo ended'], env=env, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, cwd=self.tmp)
        self.addCleanup(self.finish, session)
        pids = {}
        for name in ('sleep.pid', 'main.pid', 'job.id'):
            path = os.path.join(directory, name)
            self.assertTrue(wait_until(lambda: os.path.exists(path) and os.path.getsize(path) > 0, 20), name)
            with open(path) as handle:
                pids[name] = handle.read()
        sleeper, main, job = int(pids['sleep.pid']), int(pids['main.pid']), pids['job.id']
        self.addCleanup(self.kill_quietly, sleeper, main)
        self.assertTrue(wait_until(lambda: len(guards_of(job)) == 1, 10), 'the hold has its guard')
        time.sleep(1.0)
        self.assertTrue(alive(sleeper) and alive(main), 'nothing is stopped while the session lives')
        session.kill()
        session.wait()
        self.assertTrue(wait_until(lambda: not alive(sleeper) and not alive(main), 10),
                        'the command and its child stopped with the session')
        self.assertTrue(wait_until(lambda: self.hj('run', '--no-wait', '--', *self.py('pass')).returncode == 0, 10))
        self.assertTrue(wait_until(lambda: not guards_of(job), 10))

    def test_hold_whose_command_ends_leaves_no_guard_behind(self):
        directory = self.tree_dir()
        stand_in = os.path.join(self.tmp, 'fakesession')
        shutil.copy('/bin/sh', stand_in)
        env = dict(self.env, HEAVY_JOB_SESSION_NAME='fakesession')
        code = 'import os, sys; open(sys.argv[1] + "/job.id", "w").write(os.environ["HEAVY_JOB_ID"])'
        line = ' '.join(shlex.quote(part) for part in [sys.executable, SCRIPT, 'hold', '--', *self.py(code), directory])
        done = subprocess.run([stand_in, '-c', f'{line}; echo ended'], env=env, capture_output=True, text=True,
                              cwd=self.tmp, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(os.path.join(directory, 'job.id')) as handle:
            job = handle.read()
        self.assertTrue(wait_until(lambda: not guards_of(job), 10), 'the guard retires with the job')

    def test_hold_outside_a_session_watches_nothing(self):
        directory = self.tree_dir()
        code = 'import os, sys, time; open(sys.argv[1] + "/job.id", "w").write(os.environ["HEAVY_JOB_ID"]); time.sleep(1.5)'
        process = subprocess.Popen([sys.executable, SCRIPT, 'hold', '--', *self.py(code), directory], env=self.env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=self.tmp)
        self.addCleanup(self.finish, process)
        path = os.path.join(directory, 'job.id')
        self.assertTrue(wait_until(lambda: os.path.exists(path) and os.path.getsize(path) > 0, 20))
        with open(path) as handle:
            self.assertEqual(guards_of(handle.read()), [])
        process.wait(timeout=30)
        self.assertEqual(process.returncode, 0)


class GuardStartTest(unittest.TestCase):
    """2027-01-01: a test that asked for the slot right after `hold -- true` found it locked. The guard was forked with
    the slot's lock and let go of it when it first ran, and the command could end before that."""

    @staticmethod
    def program():
        loader = importlib.machinery.SourceFileLoader('hj_guard_start', SCRIPT)
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader('hj_guard_start', loader))
        loader.exec_module(module)
        return module

    def test_the_lock_is_free_as_soon_as_the_command_ends_however_late_the_guard_runs(self):
        module = self.program()
        with tempfile.NamedTemporaryFile(prefix='hjguard-') as lock:
            held = module.single_digit_fd(os.open(lock.name, os.O_RDWR))
            self.assertLessEqual(held, 9, 'sh can only name these')
            fcntl.flock(held, fcntl.LOCK_EX)
            late = 'sleep 5 >/dev/null 2>&1 </dev/null'   # a guard that has not come to close anything yet
            shim = subprocess.run(['sh', '-c', f'{module.guard_start([held])}; shift; exec "$@"', 'shim', late, 'true'],
                                  pass_fds=(held,), timeout=30)
            os.close(held)
            self.assertEqual(shim.returncode, 0)
            with open(lock.name) as other:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)   # raises while anybody still holds it

    def test_without_a_lock_to_close_the_guard_starts_the_same(self):
        module = self.program()
        self.assertEqual(module.guard_start(), '( eval "exec $1" & )')
        self.assertEqual(module.guard_start([12, 2]), '( eval "exec $1" & )', 'sh has no word for 12, and 2 is its stderr')


class GuardIdleTest(unittest.TestCase):
    """2026-12-06 (review of memory-guard): once the command of a `hold` ended and left a child alive, the guard scanned
    /proc every 2 s for as long as that child lived. Now it reads one small file (the scope's process list), and the
    look-ups get further apart. The guard runs here in a throwaway interpreter with its intervals shortened and its two
    probes replaced by counters; nothing real is scanned, stopped or created."""

    DRIVER = r'''
import argparse, importlib.machinery, importlib.util, json, os, sys, time
loader = importlib.machinery.SourceFileLoader('hj_guard_idle', sys.argv[1])
module = importlib.util.module_from_spec(importlib.util.spec_from_loader('hj_guard_idle', loader))
loader.exec_module(module)
log, flag, main_pid = sys.argv[2], sys.argv[3], int(sys.argv[4])
module.GUARD_IDLE_START_S, module.GUARD_IDLE_MAX_S = 0.05, 0.4
start = time.monotonic()
events = []
def busy(unit):
    events.append(('cgroup', round(time.monotonic() - start, 3)))
    return not os.path.exists(flag)
def scan(*args, **kwargs):
    events.append(('scan', round(time.monotonic() - start, 3)))
    return []
module.job_cgroup_busy, module.processes_of_job = busy, scan
args = argparse.Namespace(job_id='j', state=os.path.dirname(log), unit='u.scope', grace=1.0, fd=None,
                          watch_mark=None, main_pid=main_pid)
code = module.cmd_guard(args)
with open(log, 'w') as handle:
    json.dump({'code': code, 'events': events, 'took': time.monotonic() - start}, handle)
'''

    def test_a_busy_scope_costs_a_small_read_with_growing_gaps_and_no_scan(self):
        tmp = tempfile.mkdtemp(prefix='hjidle-')
        self.addCleanup(shutil.rmtree, tmp, True)
        log, flag = os.path.join(tmp, 'events.json'), os.path.join(tmp, 'idle')
        main = subprocess.Popen(['sleep', '0.3'])
        guard = subprocess.Popen([sys.executable, '-c', self.DRIVER, SCRIPT, log, flag, str(main.pid)],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        self.addCleanup(guard.stderr.close)
        self.addCleanup(lambda: guard.poll() is None and guard.kill())
        main.wait()
        time.sleep(1.6)                       # the command is gone, the scope still holds something
        self.assertIsNone(guard.poll(), 'the guard waits while the scope is busy')
        open(flag, 'w').close()               # now the scope is empty
        guard.wait(timeout=10)
        self.assertEqual(guard.returncode, 0, guard.stderr.read())
        with open(log) as handle:
            data = json.load(handle)
        self.assertEqual(data['code'], 0)
        kinds = [kind for kind, _ in data['events']]
        self.assertEqual(kinds.count('scan'), 1, 'one scan, only after the scope was empty')
        self.assertEqual(kinds[-1], 'scan')
        checks = [at for kind, at in data['events'] if kind == 'cgroup']
        gaps = [b - a for a, b in zip(checks, checks[1:])]
        self.assertLess(len(checks), 14, f'looked {len(checks)} times in 1.6 s: it must not keep a steady pace')
        self.assertGreater(max(gaps[:-1]), 4 * min(gaps[:3]) - 0.02, f'the gaps grow: {gaps}')

    def test_without_a_readable_scope_it_still_leaves_when_nothing_of_the_job_remains(self):
        """`job_cgroup_busy` answers None when the guard is not in its scope (a fake launcher): the scan decides."""
        tmp = tempfile.mkdtemp(prefix='hjidle-')
        self.addCleanup(shutil.rmtree, tmp, True)
        out = subprocess.run([sys.executable, '-c', 'import importlib.machinery as m, importlib.util as u, sys, os\n'
                              'l = m.SourceFileLoader("hj", sys.argv[1]); mod = u.module_from_spec(u.spec_from_loader("hj", l))\n'
                              'l.exec_module(mod); print(mod.job_cgroup_busy("no-such.scope"), mod.job_cgroup_busy(""))', SCRIPT],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(out.stdout.strip(), 'None None', out.stderr)


class DocumentedTest(ScopeCase):
    """2026-12-06 (review, point 6): `pdeathsig` true is the default, so a job dies with the session that launched it;
    where a developer reads about heavy-job it says so, and says that `--detach` survives."""

    def test_the_default_is_on(self):
        with open(REPO_ROOT / 'global/config/heavy-job.json') as handle:
            self.assertIs(json.load(handle)['pdeathsig'], True)

    def test_help_the_rule_and_the_readme_say_that_detach_survives(self):
        out = self.hj('--help')
        self.assertIn('sobrevive', out.stdout)
        rule = (REPO_ROOT / 'global/rules/trabajos-pesados.md').read_text(encoding='utf-8')
        self.assertIn('`--detach` es la forma de que sobreviva', rule)
        self.assertIn('muere con la sesión que lo lanzó', rule)
        readme = (REPO_ROOT / 'README.md').read_text(encoding='utf-8')
        self.assertIn('with the session that launched them, while `--detach` survives', readme)

    def test_no_text_says_that_the_command_still_gets_a_signal_with_pdeathsig_off(self):
        """With `pdeathsig: false` there is no PR_SET_PDEATHSIG and no guard: nobody receives a signal."""
        files = ('global/scripts/heavy-job', 'global/rules/trabajos-pesados.md',
                 'openspec/changes/memory-guard/specs/memory-guard/spec.md', 'openspec/changes/memory-guard/design.md')
        for name in files:
            text = (REPO_ROOT / name).read_text(encoding='utf-8')
            for false_claim in ('only the command gets the signal', 'only the command receives SIGTERM',
                                'solo el comando recibe la señal'):
                self.assertNotIn(false_claim, text, f'{name} says something false about pdeathsig: false')
        rule = (REPO_ROOT / 'global/rules/trabajos-pesados.md').read_text(encoding='utf-8')
        self.assertIn('al morir el lanzador no se para nada', rule)
        self.assertIn('nothing is stopped when the launcher dies', (REPO_ROOT / 'global/scripts/heavy-job').read_text(encoding='utf-8'))


class LooseScriptProtectionTest(unittest.TestCase):
    """2026-12-06 (review, point 7): the safety defaults live in scripts/toolkit/tests/__init__.py, which only runs when a
    test module is imported as part of the package. A test file started as a script (`python3 path/to/test_x.py`) would
    skip it and could create real scopes. Each file of this change imports the package itself, before anything else of
    the repository, and the package sets the detached launcher to setsid."""

    FILES = ('test_cloud_tests', 'test_heavy_job', 'test_heavy_job_io', 'test_heavy_job_oom_avoid',
             'test_heavy_job_orphans', 'test_heavy_job_pressure', 'test_heavy_job_samples', 'test_heavy_job_scope', 'test_supervisor_memory_gate')

    def test_each_file_imports_the_protection_before_other_repository_imports(self):
        for name in self.FILES:
            text = (REPO_ROOT / 'scripts/toolkit/tests/pieces' / f'{name}.py').read_text(encoding='utf-8')
            guard = text.find('import scripts.toolkit.tests  # noqa')
            first = text.find('from scripts.')
            self.assertGreater(guard, 0, f'{name} does not import the protection')
            self.assertLess(guard, first, f'{name} imports the repository before the protection')

    def test_the_package_defaults_cover_scopes_units_pressure_and_oomd(self):
        text = (REPO_ROOT / 'scripts/toolkit/tests/__init__.py').read_text(encoding='utf-8')
        for key in ('HEAVY_JOB_SCOPE_LAUNCHER', 'HEAVY_JOB_DETACH_LAUNCHER', 'HEAVY_JOB_USER_PRESSURE',
                    'HEAVY_JOB_CGROUP_ROOT', 'SUPERVISOR_MEMORY_GATE', 'HEAVY_JOB_SYSTEMCTL', 'HEAVY_JOB_HISTORY',
                    'HEAVY_JOB_JOURNAL_FILE', 'HEAVY_JOB_IO_PRESSURE', 'HEAVY_JOB_DISK_FAKE'):
            self.assertIn(f"setdefault('{key}'", text)

    def test_started_as_a_script_a_file_gets_the_defaults(self):
        """A loose run of a file of this change that does start jobs, with a marked fake systemd-run in the environment: no scope is
        asked for. (Without the import the same run asks for dozens.)"""
        marker = os.path.join(tempfile.mkdtemp(prefix='hjloose-'), 'marker.log')
        self.addCleanup(shutil.rmtree, os.path.dirname(marker), True)
        fake = os.path.join(os.path.dirname(marker), 'fake-systemd-run')
        with open(fake, 'w') as handle:
            handle.write('#!/bin/sh\nprintf "%s\\n" "$*" >> "$MARKER_LOG"\nwhile [ $# -gt 0 ]; do a=$1; shift; '
                         '[ "$a" = "--" ] && break; done\nexec "$@"\n')
        os.chmod(fake, 0o755)
        env = {k: v for k, v in os.environ.items() if not k.startswith('HEAVY_JOB_') and k != 'SUPERVISOR_MEMORY_GATE'}
        env.update(HEAVY_JOB_SYSTEMD_RUN=fake, MARKER_LOG=marker)
        out = subprocess.run([sys.executable, str(REPO_ROOT / 'scripts/toolkit/tests/pieces/test_heavy_job_orphans.py')],
                             env=env, capture_output=True, text=True, timeout=170, cwd=os.path.dirname(marker))
        self.assertEqual(out.returncode, 0, out.stderr[-2000:])
        self.assertFalse(os.path.exists(marker) and os.path.getsize(marker), 'a loose run asked for a real scope')


if __name__ == '__main__':
    unittest.main()
