"""Tests for the developer's priority in heavy-job: `heavy-job priority <pid> --order '<words>'` puts a waiting job first
in its queue, and only when the developer wrote in the calling Claude session a moment ago.

The promise exists today and had no test (change heavy-job-queue-fairness, design «Facts»). The presence check is the real
one: `developer_ordered_here` reads the session's own transcript, so the sandbox holds a fake transcript under
`SUPERVISOR_PROJECTS_DIR` for the session named in `CLAUDE_CODE_SESSION_ID`. Same sandbox as test_heavy_job.py: temporary
state dir, one slot, scan off and fast polling; the jobs are real processes."""
import json
import os
import signal
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.tests.pieces.test_heavy_job import SCRIPT, SlotTestCase  # noqa: E402

SESSION = 'dev-priority-test-session'


class DeveloperPriorityTest(SlotTestCase):
    slots = '1'

    def setUp(self):
        super().setUp()
        self.home = os.path.join(self.dir, 'home')
        self.projects = os.path.join(self.dir, 'projects')
        os.makedirs(self.home)
        os.makedirs(os.path.join(self.projects, 'some-project'))
        self.order_file = os.path.join(self.dir, 'order')
        # nothing of the machine's own: its transcripts, its interventions log, its pause list and its cloud-tests
        self.env.update(HOME=self.home, SUPERVISOR_PROJECTS_DIR=self.projects, CLAUDE_CODE_SESSION_ID=SESSION,
                        CLAUDE_TOOLKIT_CONFIG_DIR=os.path.join(self.home, 'config'),
                        HEAVY_JOB_INTERVENTIONS_LOG=os.path.join(self.home, 'interventions.log'),
                        PROJECT_PAUSE_BIN=os.path.join(self.home, 'none'),
                        CLOUD_TESTS_BIN=os.path.join(self.home, 'none'))

    def write_transcript(self, seconds_ago=5):
        """A transcript of the session with one message the developer typed `seconds_ago` seconds ago."""
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - seconds_ago))
        record = {'type': 'user', 'timestamp': stamp, 'origin': {'kind': 'human'},
                  'message': {'role': 'user', 'content': 'pon primero el trabajo de las pruebas'}}
        with open(os.path.join(self.projects, 'some-project', f'{SESSION}.jsonl'), 'w') as handle:
            handle.write(json.dumps(record) + '\n')

    def queue_names(self):
        directory = os.path.join(self.dir, 'queue')
        return sorted(name for name in os.listdir(directory) if name.endswith('.ticket')) if os.path.isdir(directory) else []

    def wait_registered(self, proc, timeout=15):
        """The waiter has its ticket in the queue (`<time_ns>-<pid>.ticket`)."""
        suffix = f'-{proc.pid}.ticket'
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.assertIsNone(proc.poll(), 'the waiter ended instead of waiting')
            if any(name.endswith(suffix) for name in self.queue_names()):
                return
            time.sleep(0.05)
        self.fail(f'the waiter (pid {proc.pid}) never took its place in the queue')

    def three_waiters_behind_a_holder(self):
        holder = self.spawn('run', '--label', 'holder', '--', 'sleep', '60')
        self.wait_for_json(0)
        waiters = []
        for label in ('w1', 'w2', 'w3'):
            waiters.append(self.spawn('run', '--label', label, '--', 'sh', '-c', f'echo {label} >> {self.order_file}'))
            self.wait_registered(waiters[-1])
        return holder, waiters

    def started_order(self):
        try:
            with open(self.order_file) as handle:
                return handle.read().split()
        except OSError:
            return []

    def finish(self, holder, waiters):
        os.killpg(holder.pid, signal.SIGTERM)
        for proc in waiters:
            proc.wait(timeout=60)

    def test_priority_order_moves_a_waiter_to_the_front(self):
        holder, waiters = self.three_waiters_behind_a_holder()
        self.write_transcript()
        out = self.hj('priority', str(waiters[2].pid), '--order', 'put the third job first', timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(self.queue_names()[0].endswith(f'-{waiters[2].pid}.ticket'),
                        f'the third waiter is not first: {self.queue_names()}')
        self.finish(holder, waiters)
        self.assertEqual(self.started_order()[0], 'w3', self.started_order())
        self.assertEqual(sorted(self.started_order()), ['w1', 'w2', 'w3'])

    def test_priority_without_presence_is_refused(self):
        holder, waiters = self.three_waiters_behind_a_holder()
        before = self.queue_names()
        out = self.hj('priority', str(waiters[2].pid), '--order', 'put the third job first', timeout=60)
        self.assertEqual(out.returncode, 3, out.stderr)
        self.assertIn('solo se da por orden del desarrollador', out.stderr)
        self.assertEqual(self.queue_names(), before)
        self.assertFalse(os.path.isdir(os.path.join(self.dir, 'priority')) and os.listdir(os.path.join(self.dir, 'priority')),
                         'a priority request was written although the order was refused')
        self.finish(holder, waiters)
        self.assertEqual(self.started_order(), ['w1', 'w2', 'w3'])

    def test_an_old_message_is_not_presence(self):
        holder, waiters = self.three_waiters_behind_a_holder()
        self.write_transcript(seconds_ago=3 * 3600)
        out = self.hj('priority', str(waiters[2].pid), '--order', 'put the third job first', timeout=60)
        self.assertEqual(out.returncode, 3, out.stderr)
        self.finish(holder, waiters)
        self.assertEqual(self.started_order(), ['w1', 'w2', 'w3'])


if __name__ == '__main__':
    import unittest
    unittest.main()
