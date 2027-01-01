"""Tests for the scan shared by the waiters of heavy-job and for its CPU admission. Everything is synthetic: a temporary
state directory, a counted fake scan and a fake /proc/pressure/cpu. The machine's own load is never read."""
import json
import os
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.tests.pieces.test_heavy_job import load_module
from scripts.toolkit.tests.pieces.test_heavy_job_io import IoCase, psi

HJ = load_module()


class SharedScanTest(IoCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, {'HEAVY_JOB_DIR': self.state})
        patcher.start()
        self.addCleanup(patcher.stop)
        HJ._CLASSIFIED.clear()
        self.scans = 0
        self.items = []

        def fake(exclude_ancestors=True):
            self.scans += 1
            return [dict(i) for i in self.items]
        patched = mock.patch.object(HJ, 'scan_unwrapped', side_effect=fake)
        patched.start()
        self.addCleanup(patched.stop)

    def child(self):
        proc = subprocess.Popen(['sleep', '60'])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return proc

    def test_a_recent_scan_is_reused_and_an_old_one_is_not(self):
        HJ.shared_scan(15)
        HJ.shared_scan(15)
        self.assertEqual(self.scans, 1)
        HJ.shared_scan(0)
        self.assertEqual(self.scans, 2)

    def test_simultaneous_waiters_scan_once(self):
        real = HJ.scan_unwrapped.side_effect

        def slow(exclude_ancestors=True):
            time.sleep(0.5)
            return real(exclude_ancestors)
        HJ.scan_unwrapped.side_effect = slow
        threads = [threading.Thread(target=HJ.shared_scan, args=(15,)) for _ in range(5)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(self.scans, 1)

    def test_a_reader_drops_its_ancestors_and_what_has_ended(self):
        proc = self.child()
        self.items = [{'pid': proc.pid, 'kind': 'tests'}, {'pid': os.getpid(), 'kind': 'tests'}]
        self.assertEqual([i['pid'] for i in HJ.shared_scan(15)[0]], [proc.pid])
        proc.kill()
        proc.wait()
        self.assertEqual(HJ.shared_scan(15)[0], [])
        self.assertEqual(self.scans, 1)

    def test_verdicts_reach_a_new_process(self):
        now = time.monotonic()
        HJ._CLASSIFIED[4242] = ((7, 'digest', '/x'), now, ('tests', 'why'))
        HJ.shared_scan(0)
        HJ._CLASSIFIED.clear()
        HJ.shared_scan(0)
        self.assertEqual(HJ._CLASSIFIED[4242], ((7, 'digest', '/x'), now, ('tests', 'why')))

    def test_the_file_is_private_and_a_verdict_carries_only_a_digest_of_its_command(self):
        HJ._CLASSIFIED[4242] = ((7, 'digest', '/x'), time.monotonic(), None)
        HJ.shared_scan(0)
        path = os.path.join(self.state, HJ.SCAN_FILE)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        with open(path) as handle:
            self.assertEqual(json.load(handle)['verdicts'][0][1:4], [7, 'digest', '/x'])

    def test_a_broken_file_is_ignored(self):
        HJ.shared_scan(15)
        with open(os.path.join(self.state, HJ.SCAN_FILE), 'w') as handle:
            handle.write('{broken')
        HJ.shared_scan(15)
        self.assertEqual(self.scans, 2)


class CpuAdmissionTest(IoCase):
    def setUp(self):
        super().setUp()
        self.cpu_file = os.path.join(self.tmp, 'cpu.pressure')
        self.env['HEAVY_JOB_CPU_PRESSURE'] = self.cpu_file

    def set_cpu(self, some):
        with open(self.cpu_file, 'w') as handle:
            handle.write(psi(0.0, some))

    def run_job(self, *extra, kind='tests'):
        return self.hj('run', '--kind', kind, '--label', 'x', '--max-wait', '0.05', *extra, '--', self.script())

    def test_a_saturated_cpu_holds_a_test_job(self):
        self.config_piece(admission_cpu_some_max_pct=50)
        self.set_cpu(80)
        done = self.run_job()
        self.assertEqual(done.returncode, 75, done.stderr)
        self.assertIn('cpu-pressure', done.stderr)
        self.set_cpu(20)
        done = self.run_job()
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_static_analysis_waits_in_the_rest_lane_and_the_light_ones_go_past_it(self):
        self.env['HEAVY_JOB_LIGHT_SLOTS'] = '2'
        self.config_piece(admission_cpu_some_max_pct=50)
        self.set_cpu(80)
        os.makedirs(os.path.join(self.work, 'vendor/bin'))
        analysis = self.spawn('run', '--kind', 'lint', '--label', 'analysis', '--', self.script('vendor/bin/phpstan'), 'analyse')
        self.wait_for(lambda: (self.tickets('light').get(analysis.pid) or {}).get('reason') == 'cpu-pressure', 'the analysis')
        done = self.run_job(kind='lint')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIsNone(analysis.poll())
        self.set_cpu(20)
        self.assertEqual(analysis.wait(30), 0)

    def test_off_by_default_and_without_a_reading(self):
        self.set_cpu(99)
        self.assertEqual(self.run_job().returncode, 0)
        self.config_piece(admission_cpu_some_max_pct=50)
        os.remove(self.cpu_file)
        self.assertEqual(self.run_job().returncode, 0)

    def test_a_short_job_does_not_wait_for_the_cpu(self):
        self.config_piece(admission_cpu_some_max_pct=50, short_slots=1)
        self.set_cpu(99)
        done = self.run_job('--short')
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_escape_starts_one_job(self):
        self.config_piece(admission_cpu_some_max_pct=50, admission_cpu_escape_after_min=0.01)
        self.set_cpu(99)
        done = self.hj('run', '--kind', 'tests', '--label', 'x', '--max-wait', '1', '--', self.script())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('cpu_escape', done.stderr)

    def test_status_shows_the_reading_and_the_limit(self):
        self.config_piece(admission_cpu_some_max_pct=50)
        self.set_cpu(80)
        done = self.hj('status')
        self.assertIn('Presión de CPU del sistema (PSI some avg60): 80 %; límite 50 %', done.stdout, done.stderr)
        self.assertEqual(json.loads(self.hj('status', '--json').stdout)['cpu']['limit'], 50)


class BrowserTest(unittest.TestCase):
    def test_a_targeted_playwright_run_is_heavy_and_fits_the_short_lane(self):
        kind, reason = HJ.classify_argv(['npx', 'playwright', 'test', 'e2e/a.spec.ts'])
        self.assertEqual(kind, 'browser')
        self.assertIn('--short', reason)
        self.assertNotIn(kind, HJ.policy.SHORT_EXCLUDED_KINDS)
        self.assertEqual(HJ.pool_for(['npx', 'playwright', 'test', 'e2e/a.spec.ts'])[0], HJ.CPU_POOL)


if __name__ == '__main__':
    unittest.main()
