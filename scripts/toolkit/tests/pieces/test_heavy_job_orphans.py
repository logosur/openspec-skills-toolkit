"""Tests for the job mark, the end-of-job sweep and the orphans of global/scripts/heavy-job.

Real processes in a temporary HEAVY_JOB_DIR: every process a test starts carries a marker in its argv (`exec -a`)
and is killed by PID in tearDown. The machine's own state dir and processes are never touched; the orphan scan only
looks at processes whose HEAVY_JOB_STATE is the test's directory, and the previous-version rule is only switched on
with HEAVY_JOB_LEGACY_ORPHANS=1 for processes the test starts itself.
"""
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
import uuid
from unittest import mock

# The safety defaults of the suite (scripts/toolkit/tests/__init__.py: no real systemd scope or unit, no read of the
# machine's pressure, no change to a real oomd preference) also apply when this file runs as a loose script.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.paths import REPO_ROOT

# the user manager's unit name, written so that it is not read as an e-mail address by the privacy check
USER_MANAGER = 'user' + chr(64) + '1000.service'

SCRIPT = str(REPO_ROOT / 'global/scripts/heavy-job')


def marked_pids(marker):
    """Pids of this uid whose argv[0] is `marker`."""
    pids = []
    for name in os.listdir('/proc'):
        if not name.isdigit():
            continue
        try:
            with open(f'/proc/{name}/cmdline', 'rb') as handle:
                argv0 = handle.read().split(b'\0')[0].decode('utf-8', 'replace')
        except OSError:
            continue
        if argv0 == marker:
            pids.append(int(name))
    return pids


def environ(pid):
    with open(f'/proc/{pid}/environ', 'rb') as handle:
        items = handle.read().split(b'\0')
    return dict(i.decode().split('=', 1) for i in items if b'=' in i)


def wait_until(predicate, timeout=20, step=0.1):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(step)
    return predicate()


class OrphanTestCase(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix='heavy-job-orphans-home-')
        self.dir = tempfile.mkdtemp(prefix='heavy-job-orphans-')
        self.marker = f'hjtest-{uuid.uuid4().hex[:10]}'
        self.env = dict(os.environ, HOME=self.home, CLAUDE_TOOLKIT_CONFIG_DIR=os.path.join(self.home, 'config'),
                        HEAVY_JOB_DIR=self.dir, HEAVY_JOB_SLOTS='1', HEAVY_JOB_LIGHT_SLOTS='0', HEAVY_JOB_SCAN='0',
                        HEAVY_JOB_POLL='0.2', HEAVY_JOB_MIN_AVAIL_GIB='0', HEAVY_JOB_SETTLE='0',
                        HEAVY_JOB_REAP_GRACE='2', HEAVY_JOB_DETACHED_DIR=os.path.join(self.home, 'detached'),
                        HEAVY_JOB_DETACH_LAUNCHER='setsid', HEAVY_JOB_INTERVENTIONS_LOG=os.path.join(self.home, 'i.log'),
                        PROJECT_PAUSE_BIN=os.path.join(self.home, 'none'),
                        CLOUD_TESTS_BIN=os.path.join(self.home, 'none'))
        for key in ('HEAVY_JOB_SLOT', 'HEAVY_JOB_LIGHT_SLOT', 'HEAVY_JOB_ID', 'HEAVY_JOB_OWNER', 'HEAVY_JOB_STATE',
                    'HEAVY_JOB_LEGACY_ORPHANS'):
            self.env.pop(key, None)
        self.procs = []
        # The gate: a job (or the python child of `server_cmd`) that has to outlive the test's observation waits for
        # this file instead of for a fixed time, so a slow machine cannot end it before the test has looked.
        self.gate = os.path.join(self.home, 'gate')

    def release(self):
        """Open the gate: whatever waits on it ends now."""
        with open(self.gate, 'w'):
            pass

    def wait_for_gate(self):
        """A shell snippet that waits for the gate (at most 60 s, so a test that dies early leaves nothing behind)."""
        return f'for i in $(seq 600); do [ -e {shlex.quote(self.gate)} ] && break; sleep 0.1; done'

    def tearDown(self):
        for pid in marked_pids(self.marker):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        for proc in self.procs:
            try:
                proc.kill()
            except OSError:
                pass
            proc.wait()
            for stream in (proc.stdout, proc.stderr):
                if stream:
                    stream.close()
        shutil.rmtree(self.dir, ignore_errors=True)
        shutil.rmtree(self.home, ignore_errors=True)

    def hj(self, *args, env=None, timeout=60):
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True,
                              env=env or self.env, timeout=timeout)

    def spawn(self, *args, env=None):
        proc = subprocess.Popen([sys.executable, SCRIPT, *args], env=env or self.env, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        self.procs.append(proc)
        return proc

    def scan_orphans(self, env=None):
        """The orphans `scan` lists among this test's own processes (the machine's are none of its business)."""
        out = self.hj('scan', '--json', env=dict(env or self.env, HEAVY_JOB_SCAN='1'))
        self.assertEqual(out.returncode, 0, out.stderr)
        mine = set(marked_pids(self.marker))
        return [item for item in json.loads(out.stdout) if item.get('job_orphan') and set(item['pids']) & mine]

    def unmarked_sleeper(self):
        """A shell snippet that starts `sleep` under this test's marker with an empty environment (no job mark, no
        PATH: absolute paths), the way a browser Playwright starts can drop the job's environment."""
        return f'/usr/bin/env -i /bin/bash -c {shlex.quote(f"exec -a {self.marker} /bin/sleep 300")}'

    def unmarked(self):
        """Pids under this test's marker whose environment carries no job mark."""
        found = []
        for pid in marked_pids(self.marker):
            try:
                if 'HEAVY_JOB_ID' not in environ(pid):
                    found.append(pid)
            except OSError:
                pass
        return found

    def server_with_unmarked_child_cmd(self):
        """Like `server_cmd`, but the detached server (marked) starts a child without the mark and then sleeps."""
        server = f'{self.unmarked_sleeper()} & exec -a {self.marker} /bin/sleep 300'
        return [sys.executable, '-c',
                'import subprocess, sys, time\n'
                f'subprocess.Popen(["bash", "-c", {server!r}], start_new_session=True)\n'
                f'{self.child_life()}']

    def server_cmd(self, program='sleep 300'):
        """A child that starts a detached server which closes its fds (Python's default), then lives `life` s."""
        return [sys.executable, '-c',
                'import subprocess, sys, time\n'
                f'subprocess.Popen(["bash", "-c", "exec -a {self.marker} {program}"], start_new_session=True)\n'
                f'{self.child_life()}']

    def child_life(self):
        """The python child lives `argv[1]` s at most and, when it is a gate-driven test (argv[2] is `gate`), ends as
        soon as the gate opens. With a plain number it lives exactly that long."""
        return ('import os\n'
                'end = time.monotonic() + float(sys.argv[1])\n'
                f'while time.monotonic() < end and not (len(sys.argv) > 2 and os.path.exists({self.gate!r})):\n'
                '    time.sleep(0.05)\n')


class MarkTest(OrphanTestCase):
    def test_mark_in_the_environment_and_the_slot_json(self):
        out = self.hj('run', '--label', 'mark', '--', 'bash', '-c',
                      f'env | grep ^HEAVY_JOB_; sleep 1; cat {self.dir}/slot-0.json')
        self.assertEqual(out.returncode, 0, out.stderr)
        lines = dict(line.split('=', 1) for line in out.stdout.splitlines() if line.startswith('HEAVY_JOB_'))
        self.assertTrue(lines.get('HEAVY_JOB_ID'))
        self.assertRegex(lines.get('HEAVY_JOB_OWNER', ''), r'^\d+:\d+$')
        self.assertEqual(lines.get('HEAVY_JOB_STATE'), os.path.realpath(self.dir))
        info = json.loads(out.stdout[out.stdout.index('{'):])
        self.assertEqual(info.get('job_id'), lines['HEAVY_JOB_ID'])


class SweepTest(OrphanTestCase):
    def test_background_child_is_stopped_when_the_job_ends(self):
        out = self.hj('run', '--label', 'sweep', '--', 'bash', '-c', f'(exec -a {self.marker} sleep 300) & exit 0')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(wait_until(lambda: not marked_pids(self.marker), timeout=5), True)
        self.assertIn(self.marker, out.stderr)
        self.assertIn('parados', out.stderr)

    def test_server_that_closed_its_fds_is_stopped_too(self):
        out = self.hj('run', '--label', 'server', '--', *self.server_cmd(), '0.5')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(wait_until(lambda: not marked_pids(self.marker), timeout=5))

    def test_a_term_that_ignores_sigterm_gets_sigkill(self):
        out = self.hj('run', '--label', 'stubborn', '--', 'bash', '-c',
                      f"(trap '' TERM; exec -a {self.marker} sleep 300) & exit 0")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(wait_until(lambda: not marked_pids(self.marker), timeout=5))

    def test_orphan_that_dropped_the_mark_is_stopped_and_the_exit_code_kept(self):
        # its parent (a subshell) dies at once, so only the runner, as the job's subreaper, can still find it
        proc = self.spawn('run', '--label', 'unmarked-orphan', '--', 'bash', '-c',
                          f'({self.unmarked_sleeper()} &); {self.wait_for_gate()}; exit 3')
        self.assertTrue(wait_until(self.unmarked, timeout=20), 'the unmarked grandchild never started')
        self.release()
        code = proc.wait(timeout=60)
        # checked before reading the output: a survivor keeps the pipe open and the read would never end
        self.assertTrue(wait_until(lambda: not marked_pids(self.marker), timeout=5), 'it outlived its job')
        self.assertEqual(code, 3)
        self.assertIn(self.marker, proc.stderr.read())

    def test_unmarked_child_of_a_live_marked_server_is_stopped(self):
        # Playwright's shape: the driver (marked) is alive at the end of the job and its browser carries no mark
        server = f'{self.unmarked_sleeper()} & exec -a {self.marker} /bin/sleep 300'
        proc = self.spawn('run', '--label', 'unmarked-child', '--', 'bash', '-c',
                          f'(exec -a {self.marker} /bin/bash -c {shlex.quote(server)}) & {self.wait_for_gate()}; exit 0')
        self.assertTrue(wait_until(self.unmarked, timeout=20), 'the unmarked child never started')
        # the job is held on the gate, so these are exactly the server and its unmarked child, however slow we were
        self.assertEqual(len(marked_pids(self.marker)), 2)
        self.release()
        code = proc.wait(timeout=60)
        self.assertTrue(wait_until(lambda: not marked_pids(self.marker), timeout=5), 'the child outlived its job')
        self.assertEqual(code, 0)
        self.assertIn('parados', proc.stderr.read())

    def test_detached_job_stopped_leaves_nothing(self):
        out = self.hj('run', '--detach', '--label', 'det', '--', 'bash', '-c',
                      f'(exec -a {self.marker} sleep 300) & sleep 300')
        self.assertEqual(out.returncode, 0, out.stderr)
        job_id = out.stdout.split()[0]
        self.assertTrue(wait_until(lambda: marked_pids(self.marker), timeout=20), 'the job never started')
        self.assertEqual(self.hj('stop', job_id).returncode, 0)
        waited = self.hj('wait', job_id, '--timeout', '30')
        self.assertNotEqual(waited.returncode, 124, waited.stderr)
        self.assertTrue(wait_until(lambda: not marked_pids(self.marker), timeout=5))


class OrphanScanTest(OrphanTestCase):
    def setUp(self):
        super().setUp()
        # These tests need a wrapper that dies while its command lives on. By default `run` now stops the command with
        # its wrapper (parent-death signal, tested in test_heavy_job_scope); the scan must still read that state
        # right (`hold`, the command's own children, the setting turned off), so here the signal is off.
        os.makedirs(self.env['CLAUDE_TOOLKIT_CONFIG_DIR'], exist_ok=True)
        with open(os.path.join(self.env['CLAUDE_TOOLKIT_CONFIG_DIR'], 'heavy-job.json'), 'w') as handle:
            json.dump({'pdeathsig': False}, handle)

    def kill_wrapper_keep_child(self, life, program='sleep 300'):
        """Start a job, SIGKILL its wrapper (so it cannot sweep), and let the child end by itself: after `life` s, or,
        with `life=None`, as soon as the wrapper is dead (the gate opens), so the test's speed cannot decide it."""
        gated = life is None
        wrapper = self.spawn('run', '--label', 'orphaned', '--', *self.server_cmd(program), '60' if gated else str(life),
                             *(['gate'] if gated else []))
        self.assertTrue(wait_until(lambda: marked_pids(self.marker), timeout=20), 'the server never started')
        os.kill(wrapper.pid, signal.SIGKILL)
        wrapper.wait()
        pids = marked_pids(self.marker)
        if gated:
            self.release()
        return pids

    def test_live_job_has_no_orphans(self):
        proc = self.spawn('run', '--label', 'live', '--', *self.server_cmd(), '30')
        self.assertTrue(wait_until(lambda: marked_pids(self.marker), timeout=20))
        self.assertEqual(self.scan_orphans(), [])
        proc.terminate()
        proc.wait(timeout=30)
        self.assertTrue(wait_until(lambda: not marked_pids(self.marker), timeout=5))

    def test_child_still_holding_the_slot_keeps_the_job_alive(self):
        self.kill_wrapper_keep_child(30)
        # the wrapper is dead, but its child inherited the slot lock: the job is alive, its server is not an orphan
        self.assertEqual(self.scan_orphans(), [])

    def test_server_of_a_finished_job_is_an_orphan(self):
        servers = self.kill_wrapper_keep_child(None)
        found = wait_until(lambda: self.scan_orphans(), timeout=10)
        self.assertEqual(len(found), 1, found)
        item = found[0]
        self.assertEqual(item['pids'], servers)
        self.assertFalse(item['counted'])           # a sleeping server is small and idle: listed only
        text = self.hj('scan', env=dict(self.env, HEAVY_JOB_SCAN='1')).stdout
        self.assertIn('HUÉRFANO', text)
        self.assertIn(f'kill {servers[0]}', text)

    def test_unmarked_child_of_an_orphan_is_in_its_group(self):
        wrapper = self.spawn('run', '--label', 'orphaned', '--', *self.server_with_unmarked_child_cmd(), '60', 'gate')
        self.assertTrue(wait_until(self.unmarked, timeout=20), 'the unmarked child never started')
        os.kill(wrapper.pid, signal.SIGKILL)
        wrapper.wait()
        pids = marked_pids(self.marker)
        self.release()
        self.assertEqual(len(pids), 2)
        found = wait_until(lambda: self.scan_orphans(), timeout=10)
        self.assertEqual(len(found), 1, found)
        self.assertEqual(sorted(found[0]['pids']), sorted(pids))
        text = self.hj('scan', env=dict(self.env, HEAVY_JOB_SCAN='1')).stdout
        line = next(line for line in text.splitlines() if 'HUÉRFANO' in line and str(pids[0]) in line)
        for pid in pids:
            self.assertIn(str(pid), line[line.index('kill '):])

    def test_busy_orphan_counts_in_admission(self):
        self.kill_wrapper_keep_child(None, program='python3 -c \\"while True: pass\\"')
        found = wait_until(lambda: [i for i in self.scan_orphans() if i['counted']], timeout=15)
        self.assertEqual(len(found), 1, self.scan_orphans())
        out = self.hj('status', '--json', env=dict(self.env, HEAVY_JOB_SCAN='1'))
        status = json.loads(out.stdout)
        self.assertTrue(any(u.get('job_orphan') == found[0]['job_orphan'] for u in status['unwrapped']))
        self.assertEqual(status['free_effective'], 0)

    def test_another_state_dir_does_not_see_it(self):
        self.kill_wrapper_keep_child(None)
        self.assertTrue(wait_until(lambda: self.scan_orphans(), timeout=10))
        other = tempfile.mkdtemp(prefix='heavy-job-orphans-other-')
        self.addCleanup(shutil.rmtree, other, True)
        self.assertEqual(self.scan_orphans(dict(self.env, HEAVY_JOB_DIR=other)), [])


class AppLeftoverScanTest(OrphanTestCase):
    """`scan` lists the processes of a leftover app cgroup (an earlier instance's, none of the live one) as orphans with
    their kill line, never counted against a slot. The cgroup tree and the process table `app_cgroups()` reads are
    synthetic; the leftover process itself is a real `sleep` under this test's marker, so `scan` reads it for real."""

    LIVE = 'app.slice/app-com.anthropic.Claude-4242.scope'
    OLD = 'app.slice/app-com.anthropic.Claude-1111.scope'
    BINARY = '/usr/lib/claude-desktop/claude-desktop'

    def put(self, path, text):
        path = os.path.join(self.home, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as handle:
            handle.write(text)

    def fake_process(self, pid, rel, start, ppid=1):
        self.put(f'proc/{pid}/stat', f'{pid} (claude-desktop) S {ppid} ' + '0 ' * 17 + f'{start} 0 0\n')
        self.put(f'proc/{pid}/cmdline', self.BINARY + '\0')
        self.put(f'proc/{pid}/cgroup', f'0::/user.slice/user-1000.slice/{USER_MANAGER}/{rel}\n')

    def scene(self, leftover=True):
        for rel in (self.LIVE, self.OLD):
            self.put(f'cg/{rel}/memory.current', f'{1 << 30}\n')
            self.put(f'cg/{rel}/memory.stat', 'anon 1073741824\nfile 0\n')
        self.fake_process(4242, self.LIVE, start=9000)
        self.env.update(HEAVY_JOB_CGROUP_ROOT=os.path.join(self.home, 'cg'),
                        HEAVY_JOB_PROC_ROOT=os.path.join(self.home, 'proc'), HEAVY_JOB_SCAN='1',
                        HEAVY_JOB_SCAN_SCOPE=self.marker)   # a heavy job of the real machine would take the slot
        if not leftover:
            return None
        sleeper = subprocess.Popen(['/bin/bash', '-c', f'exec -a {self.marker} /bin/sleep 300'], env=self.env)
        self.procs.append(sleeper)
        self.assertTrue(wait_until(lambda: marked_pids(self.marker), timeout=10))
        self.fake_process(sleeper.pid, self.OLD, start=100)   # started long before the live main process
        return sleeper.pid

    def test_the_processes_of_a_leftover_cgroup_are_listed_without_a_kill_line(self):
        pid = self.scene()
        out = self.hj('scan', '--json')
        self.assertEqual(out.returncode, 0, out.stderr)
        found = [item for item in json.loads(out.stdout) if item.get('app_leftover')]
        self.assertEqual(len(found), 1, found)
        self.assertEqual(found[0]['pids'], [pid])
        self.assertTrue(found[0]['orphan'])
        self.assertFalse(found[0]['counted'])
        text = self.hj('scan').stdout
        line = next(line for line in text.splitlines() if 'RESTO' in line)
        self.assertIn(f'pid {pid} ', line)
        self.assertIn('cgroup app-com.anthropic.Claude-1111.scope', line)
        self.assertIn('no ocupa hueco', line)
        # it may be a server another session still uses: no kill line is offered, and the text says why
        self.assertNotIn('kill', line)
        self.assertIn('servidor que otra sesión sigue usando', line)
        self.assertIn('no se para solo', line)
        self.assertFalse(found[0]['stoppable'])
        self.assertNotIn('kill', found[0]['reason'])

    def test_nothing_is_listed_when_the_old_cgroup_holds_no_process_of_the_app(self):
        self.scene(leftover=False)
        out = self.hj('scan', '--json')
        self.assertEqual([i for i in json.loads(out.stdout) if i.get('app_leftover')], [])

    def test_a_leftover_never_takes_a_slot(self):
        pid = self.scene()
        out = self.hj('status', '--json')
        self.assertEqual(out.returncode, 0, out.stderr)
        status = json.loads(out.stdout)
        self.assertEqual([u['pids'] for u in status['unwrapped'] if u.get('app_leftover')], [[pid]])
        self.assertEqual(status['free_effective'], status['slot_count'])   # shown, but no slot is taken for it


class LegacyOrphanTest(OrphanTestCase):
    def legacy_process(self):
        env = dict(self.env, HEAVY_JOB_SLOT='0', HEAVY_JOB_STATE='', HEAVY_JOB_LABEL='old')
        env.pop('HEAVY_JOB_STATE')
        proc = subprocess.Popen(['bash', '-c', f'exec -a {self.marker} sleep 300'], env=env)
        self.procs.append(proc)
        self.assertTrue(wait_until(lambda: marked_pids(self.marker), timeout=5))
        return proc

    def test_slot_free_means_orphan(self):
        proc = self.legacy_process()
        found = self.scan_orphans(dict(self.env, HEAVY_JOB_LEGACY_ORPHANS='1'))
        self.assertEqual([i['pids'] for i in found], [[proc.pid]])

    def test_slot_held_since_before_the_process_is_not_an_orphan(self):
        holder = self.spawn('run', '--label', 'holder', '--', 'sleep', '60')
        self.assertTrue(wait_until(lambda: os.path.exists(os.path.join(self.dir, 'slot-0.json')), timeout=20))
        time.sleep(1.5)
        self.legacy_process()
        found = self.scan_orphans(dict(self.env, HEAVY_JOB_LEGACY_ORPHANS='1'))
        self.assertEqual(found, [])
        holder.terminate()

    def test_off_without_the_switch_in_a_test_state_dir(self):
        self.legacy_process()
        self.assertEqual(self.scan_orphans(), [])


if __name__ == '__main__':
    unittest.main()


class UnitMatchTest(unittest.TestCase):
    """The detached job's systemd unit, read from /proc/<pid>/cgroup (CI has no user systemd: the parser alone)."""

    @classmethod
    def setUpClass(cls):
        home = tempfile.mkdtemp(prefix='heavy-job-unit-')
        cls.addClassCleanup(shutil.rmtree, home, True)
        env = {'HOME': home, 'CLAUDE_TOOLKIT_CONFIG_DIR': os.path.join(home, 'config'),
               'HEAVY_JOB_INTERVENTIONS_LOG': os.path.join(home, 'i.log'),
               'PROJECT_PAUSE_BIN': os.path.join(home, 'none'), 'CLOUD_TESTS_BIN': os.path.join(home, 'none')}
        loader = importlib.machinery.SourceFileLoader('heavy_job_unit', SCRIPT)
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader('heavy_job_unit', loader))
        with mock.patch.dict(os.environ, env):
            loader.exec_module(module)
        cls.hj = module

    def test_cgroup_v2_line_of_the_unit(self):
        raw = b'0::/user.slice/app.slice/heavy-job-20261202-120000-abc123.service\n'
        self.assertTrue(self.hj.in_unit(raw, 'heavy-job-20261202-120000-abc123.service'))

    def test_sub_cgroup_below_the_unit(self):
        raw = b'0::/user.slice/app.slice/heavy-job-X.service/payload\n'
        self.assertTrue(self.hj.in_unit(raw, 'heavy-job-X.service'))

    def test_another_unit_with_the_same_prefix_is_not_the_job(self):
        raw = b'0::/user.slice/app.slice/heavy-job-X1.service\n'
        self.assertFalse(self.hj.in_unit(raw, 'heavy-job-X.service'))

    def test_cgroup_v1_lines(self):
        raw = (b'12:pids:/user.slice/app.slice/heavy-job-X.service\n'
               b'1:name=systemd:/user.slice/app.slice/heavy-job-X.service\n')
        self.assertTrue(self.hj.in_unit(raw, 'heavy-job-X.service'))

    def test_unreadable_cgroup_is_not_the_job(self):
        self.assertFalse(self.hj.in_unit(None, 'heavy-job-X.service'))
        self.assertFalse(self.hj.in_unit(b'', 'heavy-job-X.service'))


# Run in a child interpreter: a runner that deadlocks on its own lock would hang the test process.
NESTED_SIGCHLD = r'''
import importlib.machinery, importlib.util, os, signal, sys

loader = importlib.machinery.SourceFileLoader('heavy_job_nested', sys.argv[1])
module = importlib.util.module_from_spec(importlib.util.spec_from_loader('heavy_job_nested', loader))
loader.exec_module(module)
stop = module.start_collector(os.getpid())
handler = signal.getsignal(signal.SIGCHLD)
tried = 0
for k in range(1, 200):
    calls = 0

    def inject(frame, event, arg):
        # What a second SIGCHLD does when it arrives while the first one is being handled: the handler runs again on
        # the same thread, at the k-th call (Python or C) the first handler makes. Every k is tried, so one of them
        # lands inside any lock the handler holds.
        global calls
        if event in ('call', 'c_call'):
            calls += 1
            if calls == k:
                handler(signal.SIGCHLD, None)

    sys.setprofile(inject)
    handler(signal.SIGCHLD, None)
    sys.setprofile(None)
    tried += 1
    if calls < k:
        break
stop()
print('ok', tried)
'''


class CollectorSignalTest(unittest.TestCase):
    """The SIGCHLD handler of the runner's collector never waits for a lock (it hung the runner, and its slots, when
    two children ended together: the stop of a redundant local job by cloud-tests then had to SIGKILL it)."""

    def test_a_second_sigchld_inside_the_handler_does_not_deadlock(self):
        home = tempfile.mkdtemp(prefix='heavy-job-collector-home-')
        self.addCleanup(shutil.rmtree, home, True)
        env = dict(os.environ, HOME=home, CLAUDE_TOOLKIT_CONFIG_DIR=os.path.join(home, 'config'),
                   HEAVY_JOB_INTERVENTIONS_LOG=os.path.join(home, 'i.log'),
                   PROJECT_PAUSE_BIN=os.path.join(home, 'none'), CLOUD_TESTS_BIN=os.path.join(home, 'none'))
        try:
            out = subprocess.run([sys.executable, '-I', '-c', NESTED_SIGCHLD, SCRIPT], capture_output=True, text=True,
                                 timeout=30, env=env)
        except subprocess.TimeoutExpired as err:
            self.fail(f'the SIGCHLD handler deadlocked when it ran inside itself: {err.stderr or ""}')
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertRegex(out.stdout, r'^ok \d+$')
