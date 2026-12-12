"""Tests for the queue fairness of global/scripts/heavy-job (change heavy-job-queue-fairness): the history ledger
wiring, the fairness settings, the pass-by, the reservation, the demotion and the kept turn.

Every test runs the real script in a subprocess with its own temporary HEAVY_JOB_DIR, config directory and ledger
(HEAVY_JOB_HISTORY), so the machine's queue and history are never touched; HEAVY_JOB_SCAN=0 keeps the machine's real
heavy jobs out of the slot arithmetic.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.paths import REPO_ROOT  # noqa: E402

SCRIPT = str(REPO_ROOT / 'global/scripts/heavy-job')


class FairnessCase(unittest.TestCase):
    """A temporary slot dir, config dir and ledger; fast polling; kills its own leftovers by process group."""
    slots = '1'

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='heavy-job-fair-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.dir = os.path.join(self.tmp, 'state')
        self.config_dir = os.path.join(self.tmp, 'config')
        self.ledger = os.path.join(self.tmp, 'history', 'history.jsonl')
        os.makedirs(self.dir)
        os.makedirs(self.config_dir)
        self.env = dict(os.environ, HOME=self.tmp, CLAUDE_TOOLKIT_CONFIG_DIR=self.config_dir, HEAVY_JOB_DIR=self.dir,
                        HEAVY_JOB_SLOTS=self.slots, HEAVY_JOB_SCAN='0', HEAVY_JOB_POLL='0.2',
                        HEAVY_JOB_MIN_AVAIL_GIB='0', HEAVY_JOB_SETTLE='0', HEAVY_JOB_HISTORY=self.ledger,
                        HEAVY_JOB_SCAN_SCOPE=os.path.basename(self.tmp),
                        HEAVY_JOB_INTERVENTIONS_LOG=os.path.join(self.tmp, 'interventions.log'),
                        HEAVY_JOB_DETACHED_DIR=os.path.join(self.tmp, 'detached'),
                        HEAVY_JOB_DETACH_LAUNCHER='setsid',
                        PROJECT_PAUSE_BIN=os.path.join(self.tmp, 'none'),
                        CLOUD_TESTS_BIN=os.path.join(self.tmp, 'none'))
        for name in ('HEAVY_JOB_SLOT', 'HEAVY_JOB_ID', 'HEAVY_JOB_OWNER', 'HEAVY_JOB_STATE', 'HEAVY_JOB_POOL'):
            self.env.pop(name, None)
        self.procs = []
        self.addCleanup(self.kill_leftovers)

    def kill_leftovers(self):
        ddir = self.env['HEAVY_JOB_DETACHED_DIR']
        for name in (os.listdir(ddir) if os.path.isdir(ddir) else []):
            try:
                with open(os.path.join(ddir, name, 'runner.json')) as handle:
                    os.killpg(json.load(handle)['pid'], signal.SIGKILL)
            except (OSError, ValueError, KeyError):
                pass
        for proc in self.procs:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            proc.wait()
            for stream in (proc.stdout, proc.stderr):
                if stream:
                    stream.close()

    def configure(self, **values):
        with open(os.path.join(self.config_dir, 'heavy-job.json'), 'w') as handle:
            json.dump(values, handle)

    def hj(self, *args, timeout=60, env=None):
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, env=env or self.env,
                              timeout=timeout)

    def spawn(self, *args, env=None):
        proc = subprocess.Popen([sys.executable, SCRIPT, *args], env=env or self.env, start_new_session=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.procs.append(proc)
        return proc

    def queue_dir(self, pool=''):
        return os.path.join(self.dir, pool, 'queue') if pool else os.path.join(self.dir, 'queue')

    def wait_until(self, check, timeout=20, what='the condition'):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = check()
            if value:
                return value
            time.sleep(0.05)
        self.fail(f'{what} never happened')

    def wait_registered(self, proc, pool='', timeout=20):
        suffix = f'-{proc.pid}.ticket'

        def queued():
            self.assertIsNone(proc.poll(), 'the waiter ended instead of waiting')
            directory = self.queue_dir(pool)
            return os.path.isdir(directory) and any(n.endswith(suffix) for n in os.listdir(directory))
        self.wait_until(queued, timeout, f'the ticket of pid {proc.pid}')

    def wait_held(self, slot=0):
        path = os.path.join(self.dir, f'slot-{slot}.json')

        def held():
            try:
                with open(path) as handle:
                    return json.load(handle)
            except (OSError, ValueError):
                return None
        return self.wait_until(held, what=f'slot {slot} held')

    def events(self, job=None):
        out = []
        try:
            with open(self.ledger) as handle:
                for line in handle:
                    try:
                        record = json.loads(line)
                    except ValueError:
                        continue
                    if job is None or record.get('job') == job:
                        out.append(record)
        except OSError:
            pass
        return out

    def jobs_of(self, event):
        return [e['job'] for e in self.events() if e.get('event') == event]


class LedgerWiringTest(FairnessCase):
    """D6: `queued`, `admitted`, `cancelled` and `ended` reach the ledger; the ledger never changes a job's outcome."""

    def test_one_attached_run_writes_queued_admitted_ended(self):
        out = self.hj('run', '--kind', 'test', '--label', 'una', '--', sys.executable, '-c', 'raise SystemExit(3)')
        self.assertEqual(out.returncode, 3, out.stderr)
        jobs = set(e['job'] for e in self.events())
        self.assertEqual(len(jobs), 1, self.events())
        job = jobs.pop()
        kinds = [e['event'] for e in self.events(job)]
        self.assertEqual(kinds, ['queued', 'admitted', 'ended'])
        queued, admitted, ended = self.events(job)
        self.assertEqual(queued['pool'], 'cpu')
        self.assertEqual(queued['kind'], 'test')
        self.assertEqual(queued['weight'], 1)
        self.assertEqual(queued['mode'], 'run')
        self.assertRegex(queued['key'], r'^[0-9a-f]{16}$')
        self.assertLessEqual(queued['arrival'], admitted['t'])
        self.assertEqual(admitted['slots'], [0])
        self.assertEqual(ended['code'], 3)
        self.assertIsNone(ended['signal'])

    def test_a_signalled_waiter_writes_cancelled_signal(self):
        holder = self.spawn('run', '--label', 'holder', '--', 'sleep', '30')
        self.wait_held(0)
        waiter = self.spawn('run', '--label', 'waiter', '--', 'true')
        self.wait_registered(waiter)
        os.kill(waiter.pid, signal.SIGTERM)
        self.assertEqual(waiter.wait(timeout=20), 128 + signal.SIGTERM)
        cancelled = [e for e in self.events() if e['event'] == 'cancelled']
        self.assertEqual(len(cancelled), 1, self.events())
        self.assertEqual(cancelled[0]['reason'], 'signal')
        job = cancelled[0]['job']
        self.assertEqual([e['event'] for e in self.events(job)], ['queued', 'cancelled'])
        self.assertIsNone(holder.poll())

    def test_a_detached_job_uses_its_detached_id(self):
        out = self.hj('run', '--detach', '--label', 'D', '--', sys.executable, '-c', 'raise SystemExit(4)')
        self.assertEqual(out.returncode, 0, out.stderr)
        job_id = out.stdout.strip().splitlines()[0]
        self.assertEqual(self.hj('wait', job_id, '--timeout', '60').returncode, 4)
        self.wait_until(lambda: [e for e in self.events(job_id) if e['event'] == 'ended'], what='the ended event')
        events = self.events(job_id)
        self.assertEqual([e['event'] for e in events], ['queued', 'admitted', 'ended'])
        self.assertEqual(events[0]['mode'], 'detached')
        self.assertEqual(events[-1]['code'], 4)
        self.assertEqual(set(e['job'] for e in self.events()), {job_id})

    def test_an_unwritable_ledger_does_not_change_the_exit_code(self):
        blocker = os.path.join(self.tmp, 'not-a-dir')
        with open(blocker, 'w') as handle:
            handle.write('x')
        env = dict(self.env, HEAVY_JOB_HISTORY=os.path.join(blocker, 'history.jsonl'))
        out = self.hj('run', '--label', 'x', '--', sys.executable, '-c', 'print("ok"); raise SystemExit(5)', env=env)
        self.assertEqual(out.returncode, 5, out.stderr)
        self.assertIn('ok', out.stdout)
        warnings = [line for line in out.stderr.splitlines() if 'history' in line.lower() or 'historial' in line.lower()]
        self.assertLessEqual(len(warnings), 1, out.stderr)
        self.assertEqual(self.hj('run', '--label', 'y', '--', 'true', env=env).returncode, 0)


class SettingsWiringTest(FairnessCase):
    """A wrong value of a D8 key falls back to its default, with one stderr line however many times it is read."""

    def test_a_wrong_value_falls_back_with_one_stderr_line(self):
        self.configure(short_max_s='five')
        out = self.hj('run', '--label', 'x', '--', 'true')
        self.assertEqual(out.returncode, 0, out.stderr)
        lines = [line for line in out.stderr.splitlines() if 'short_max_s' in line]
        self.assertEqual(len(lines), 1, out.stderr)
        self.assertIn('300', lines[0])
        self.assertEqual([e['event'] for e in self.events()], ['queued', 'admitted', 'ended'])


if __name__ == '__main__':
    unittest.main()
