"""Tests for the checkpoint yield of heavy-job: `run --detach --resumable`, the request file, the exit 78 re-queue at the
tail, the grace after which a late job is left running and the settings.

Same sandbox as test_heavy_job.py: temporary state dir, scan off, fast polling, a temporary config folder and a temporary
detached store; the jobs are real processes and the repositories are plain temporary folders."""
import json
import os
import signal
import subprocess
import sys
import textwrap
import time

from scripts.toolkit.tests.pieces.test_heavy_job import SCRIPT, SlotTestCase
from scripts.toolkit.tests.pieces._tied import tied_popen

YIELDING = textwrap.dedent('''
    import os, sys, time
    mark, order = os.environ['YIELD_TEST_MARK'], os.environ['YIELD_TEST_ORDER']
    again = os.path.exists(mark)
    open(order, 'a').write('R2-start\\n' if again else 'R1-start\\n')
    if not again:
        open(mark, 'w').close()
        while not os.path.exists(os.environ['HEAVY_JOB_YIELD_FILE']):
            time.sleep(0.1)
        sys.exit(78)
    open(order, 'a').write('R2-done\\n')
''')


class YieldCase(SlotTestCase):
    def setUp(self):
        super().setUp()
        self.config_dir = os.path.join(self.dir, 'config')
        os.makedirs(self.config_dir)
        self.ddir = os.path.join(self.dir, 'detached')
        self.mine, self.theirs = (os.path.join(self.dir, name) for name in ('repo-a', 'repo-b'))
        os.makedirs(self.mine)
        os.makedirs(self.theirs)
        self.order = os.path.join(self.dir, 'order.log')
        self.mark = os.path.join(self.dir, 'ran-once')
        self.env.update(CLAUDE_TOOLKIT_CONFIG_DIR=self.config_dir, HEAVY_JOB_DETACHED_DIR=self.ddir,
                        HEAVY_JOB_DETACH_LAUNCHER='setsid', HEAVY_JOB_YIELD_POLL='0.2',
                        YIELD_TEST_MARK=self.mark, YIELD_TEST_ORDER=self.order)

    def tearDown(self):
        for name in (os.listdir(self.ddir) if os.path.isdir(self.ddir) else []):
            try:
                with open(os.path.join(self.ddir, name, 'runner.json')) as handle:
                    os.killpg(json.load(handle)['pid'], signal.SIGKILL)
            except (OSError, ValueError, KeyError):
                pass
        super().tearDown()

    def configure(self, **yield_values):
        with open(os.path.join(self.config_dir, 'heavy-job.json'), 'w') as handle:
            json.dump({'yield': yield_values}, handle)

    def enable(self, **extra):
        self.configure(**dict({'enabled': True, 'streak_max_min': 0.001, 'grace_min': 1}, **extra))

    def run_in(self, cwd, *args, env=None):
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, cwd=cwd,
                              env=env or self.env, timeout=30)

    def spawn_in(self, cwd, *args, env=None):
        proc = tied_popen([sys.executable, SCRIPT, *args], env=env or self.env, cwd=cwd,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.procs.append(proc)
        return proc

    def resumable(self, code, env=None, label='R'):
        out = self.run_in(self.mine, 'run', '--detach', '--resumable', '--label', label, '--', sys.executable, '-c', code,
                          env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.strip().splitlines()[0]

    def job_file(self, job_id, name):
        try:
            with open(os.path.join(self.ddir, job_id, name)) as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return None

    def log_lines(self):
        try:
            with open(self.order) as handle:
                return handle.read().split()
        except OSError:
            return []

    def wait_until(self, check, timeout=20, what='the condition'):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = check()
            if value:
                return value
            time.sleep(0.1)
        self.fail(f'{what} never came true; order log: {self.log_lines()}')

    def waiter(self, name, cwd=None, seconds=0.5):
        return self.spawn_in(cwd or self.theirs, 'run', '--', 'sh', '-c',
                             f'echo {name} >> {self.order}; sleep {seconds}')


class LaunchTest(YieldCase):
    def test_attached_resumable_is_a_usage_error(self):
        out = self.run_in(self.mine, 'run', '--resumable', '--', 'true')
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn('--detach', out.stderr)

    def test_the_job_gets_the_yield_file(self):
        job_id = self.resumable('import os; print(os.environ.get("HEAVY_JOB_YIELD_FILE"))')
        self.assertEqual(self.run_in(self.mine, 'wait', job_id).returncode, 0)
        out = self.run_in(self.mine, 'logs', job_id)
        self.assertIn(os.path.join(self.ddir, job_id, 'yield-request'), out.stdout)

    def test_a_plain_detached_job_has_none(self):
        out = self.run_in(self.mine, 'run', '--detach', '--', sys.executable, '-c',
                          'import os; print(os.environ.get("HEAVY_JOB_YIELD_FILE"))')
        job_id = out.stdout.strip().splitlines()[0]
        self.run_in(self.mine, 'wait', job_id)
        self.assertIn('None', self.run_in(self.mine, 'logs', job_id).stdout)


class OffByDefaultTest(YieldCase):
    def test_off_by_default(self):
        job_id = self.resumable('import os, time\nt = time.time() + 3\nwhile time.time() < t:\n'
                                '    assert not os.path.exists(os.environ["HEAVY_JOB_YIELD_FILE"])\n    time.sleep(0.1)')
        waiting = self.waiter('W1')
        self.assertEqual(self.run_in(self.mine, 'wait', job_id).returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.ddir, job_id, 'yield-request')))
        self.assertIsNone(self.job_file(job_id, 'yielded.json'))
        waiting.wait(timeout=20)

    def test_a_non_resumable_job_is_never_asked(self):
        self.enable()
        out = self.run_in(self.mine, 'run', '--detach', '--', sys.executable, '-c',
                          'import os, time\ntime.sleep(2)\nprint(os.environ.get("HEAVY_JOB_YIELD_FILE"))')
        job_id = out.stdout.strip().splitlines()[0]
        self.wait_until(lambda: self.job_file(job_id, 'runner.json'), what='the runner')
        waiting = self.waiter('W1')
        self.assertEqual(self.run_in(self.mine, 'wait', job_id).returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.ddir, job_id, 'yield-request')))
        waiting.wait(timeout=20)

    def test_waiters_of_the_same_repository_do_not_make_it_yield(self):
        self.enable()
        job_id = self.resumable('import os, time\nt = time.time() + 3\nwhile time.time() < t:\n'
                                '    assert not os.path.exists(os.environ["HEAVY_JOB_YIELD_FILE"])\n    time.sleep(0.1)')
        self.wait_until(lambda: (self.job_file(job_id, 'runner.json') or {}).get('admitted'), what='its admission')
        waiting = self.waiter('W1', cwd=self.mine)
        self.assertEqual(self.run_in(self.mine, 'wait', job_id).returncode, 0)
        self.assertIsNone(self.job_file(job_id, 'yielded.json'))
        waiting.wait(timeout=20)


class YieldTest(YieldCase):
    def test_yield_and_requeue_at_the_tail(self):
        self.enable(streak_max_min=0.1)                                       # long enough to queue both waiters first
        job_id = self.resumable(YIELDING)
        self.wait_until(lambda: self.log_lines() == ['R1-start'], what='the first run')
        # one after the other: two processes started together queue in whatever order they happen to reach the lock
        first = self.waiter('W1')
        self.wait_until(lambda: len(self.status()['queue']) == 1, timeout=5, what='the first waiter in the queue')
        second = self.waiter('W2')
        self.wait_until(lambda: len(self.status()['queue']) == 2, timeout=5, what='both waiters in the queue')
        self.assertEqual(self.run_in(self.mine, 'wait', job_id, '--timeout', '60').returncode, 0)
        for proc in (first, second):
            proc.wait(timeout=20)
        self.assertEqual(self.log_lines(), ['R1-start', 'W1', 'W2', 'R2-start', 'R2-done'])
        yielded = self.job_file(job_id, 'yielded.json')
        self.assertEqual(yielded['count'], 1)
        self.assertTrue(yielded['at'])
        self.assertFalse(os.path.exists(os.path.join(self.ddir, job_id, 'yield-request')))
        self.assertEqual(self.job_file(job_id, 'exit.json')['code'], 0)

    def test_a_late_yield_is_not_forced(self):
        self.enable(grace_min=0.01)
        job_id = self.resumable('import time\ntime.sleep(30)')
        self.wait_until(lambda: (self.job_file(job_id, 'runner.json') or {}).get('admitted'), what='its admission')
        waiting = self.waiter('W1')
        status = self.wait_until(lambda: [j for j in self.status()['jobs'] if j.get('yield_late')], timeout=20,
                                 what='yield-late')
        self.assertEqual(status[0]['detached'], job_id)
        self.assertEqual(self.job_file(job_id, 'exit.json'), None)           # still running
        self.assertIn('yield-late', self.run_in(self.mine, 'status').stdout)
        self.assertEqual(self.status()['yield']['enabled'], True)
        self.assertEqual(self.log_lines(), [])                                # the waiter has not got the slot
        waiting.kill()

    def test_a_job_that_exits_78_on_its_own_is_not_a_yield(self):
        self.enable()
        job_id = self.resumable('import sys; sys.exit(78)')
        self.assertEqual(self.run_in(self.mine, 'wait', job_id).returncode, 78)
        self.assertIsNone(self.job_file(job_id, 'yielded.json'))


class AdmissionTest(YieldCase):
    slots = '2'

    def test_admission_still_applies_to_the_head(self):
        self.enable()
        strict = dict(self.env, HEAVY_JOB_MIN_AVAIL_GIB='1000000')            # the yielded job is never admitted beside another
        job_id = self.resumable(YIELDING, env=strict)
        self.wait_until(lambda: self.log_lines() == ['R1-start'], what='the first run')
        sibling = self.spawn_in(self.mine, 'run', '--', 'sleep', '60')         # the same repository holds both slots
        self.wait_until(lambda: len(self.status()['jobs']) == 2, what='both slots held')
        waiting = self.waiter('W1')
        waiting.wait(timeout=30)                                              # it ran in the slot the yield freed
        self.assertEqual(self.log_lines(), ['R1-start', 'W1'])
        time.sleep(2)                                                         # the head has a free slot and does not take it
        status = self.status()
        self.assertEqual([e.get('detached') for e in status['queue']], [job_id])
        self.assertEqual(len(status['jobs']), 1)
        self.assertEqual(self.log_lines(), ['R1-start', 'W1'])
        self.assertFalse((self.job_file(job_id, 'runner.json') or {}).get('admitted'))
        sibling.kill()


class SettingsTest(YieldCase):
    def test_a_wrong_yield_value_falls_back_with_one_line(self):
        self.configure(enabled=True, streak_max_min=-5)
        out = self.run_in(self.mine, 'status', '--json')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout)['yield'], {'enabled': True, 'streak_max_min': 180, 'grace_min': 20})
        self.assertEqual(out.stderr.count('yield.streak_max_min'), 1, out.stderr)

    def test_the_defaults(self):
        out = self.run_in(self.mine, 'status', '--json')
        self.assertEqual(json.loads(out.stdout)['yield'], {'enabled': False, 'streak_max_min': 180, 'grace_min': 20})
        self.assertEqual(out.stderr, '')
