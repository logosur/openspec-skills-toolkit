"""Tests for the pressure rule of heavy-job's admission: a compile-and-test job waits while the user's memory pressure
(PSI some avg10 of the user's service cgroup) or the app's share of the RAM is above its limit.

Everything is synthetic: a fake user service cgroup tree (HEAVY_JOB_CGROUP_ROOT) with an app scope, its pressure file
(HEAVY_JOB_USER_PRESSURE), meminfo (HEAVY_JOB_MEMINFO), and a temporary HOME, config and state. The machine's own
pressure and cgroups are never read.
"""
import json
import os
import shutil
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
GIB = 1024 ** 3
APP = 'app.slice/app-com.anthropic.Claude-4242.scope'


def pressure(some, full=0.0):
    return (f'some avg10={some:.2f} avg60=0.00 avg300=0.00 total=1\n'
            f'full avg10={full:.2f} avg60=0.00 avg300=0.00 total=1\n')


class PressureCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='hjpress-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, 'user-service')
        self.config = os.path.join(self.tmp, 'config')
        os.makedirs(self.config)
        self.app_scope(3 * GIB)
        self.write('meminfo', f'MemTotal: {10 * GIB // 1024} kB\nMemAvailable: {8 * GIB // 1024} kB\n'
                              'SwapTotal: 0 kB\nSwapFree: 0 kB\n')
        self.set_pressure(1.0)
        self.env = dict(os.environ, HOME=os.path.join(self.tmp, 'home'), CLAUDE_TOOLKIT_CONFIG_DIR=self.config,
                        HEAVY_JOB_DIR=os.path.join(self.tmp, 'state'), HEAVY_JOB_SLOTS='1', HEAVY_JOB_LIGHT_SLOTS='1',
                        HEAVY_JOB_SCAN='0', HEAVY_JOB_POLL='0.1', HEAVY_JOB_SCOPE_LAUNCHER='none',
                        HEAVY_JOB_CGROUP_ROOT=self.root, HEAVY_JOB_USER_PRESSURE=os.path.join(self.root, 'memory.pressure'),
                        HEAVY_JOB_MEMINFO=os.path.join(self.tmp, 'meminfo'),
                        PROJECT_PAUSE_BIN=os.path.join(self.tmp, 'none'), CLOUD_TESTS_BIN=os.path.join(self.tmp, 'none'),
                        HEAVY_JOB_INTERVENTIONS_LOG=os.path.join(self.tmp, 'i.log'))
        for key in ('HEAVY_JOB_ID', 'HEAVY_JOB_SLOT', 'HEAVY_JOB_OWNER', 'HEAVY_JOB_STATE'):
            self.env.pop(key, None)

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as handle:
            handle.write(text)
        return path

    def app_scope(self, current, anon=None, swap=0):
        self.write(f'user-service/{APP}/memory.current', f'{current}\n')
        self.write(f'user-service/{APP}/memory.stat', f'anon {anon if anon is not None else current}\nfile 0\n')
        self.write(f'user-service/{APP}/memory.swap.current', f'{swap}\n')

    def set_pressure(self, some):
        self.write('user-service/memory.pressure', pressure(some))

    def config_piece(self, **values):
        with open(os.path.join(self.config, 'heavy-job.json'), 'w') as handle:
            json.dump(values, handle)

    def hj(self, *args, env=None, timeout=60):
        return subprocess.run([sys.executable, SCRIPT, *args], env=env or self.env, capture_output=True, text=True,
                              timeout=timeout, cwd=self.tmp)


class PressureRuleTest(PressureCase):
    def test_high_user_pressure_holds_a_test_job_even_with_nothing_else_running(self):
        self.set_pressure(40)
        out = self.hj('run', '--no-wait', '--kind', 'tests', '--', 'true')
        self.assertEqual(out.returncode, 75, out.stderr)
        self.assertIn('presión de memoria del usuario 40 % > 25 %', out.stderr)

    def test_the_app_share_holds_a_test_job_when_its_limit_is_set(self):
        self.app_scope(7 * GIB)
        self.assertEqual(self.hj('run', '--no-wait', '--kind', 'tests', '--', 'true').returncode, 0,
                         'off by default')
        self.config_piece(admission_app_scope_max_pct=60)
        out = self.hj('run', '--no-wait', '--kind', 'tests', '--', 'true')
        self.assertEqual(out.returncode, 75, out.stderr)
        self.assertIn('la app usa el 70 % de la RAM > 60 %', out.stderr)

    def test_light_jobs_never_wait_for_pressure(self):
        self.set_pressure(90)
        out = self.hj('run', '--no-wait', '--kind', 'lint', '--', 'echo', 'ligero')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('ligero', out.stdout)

    def test_limits_at_zero_turn_the_rules_off(self):
        self.set_pressure(90)
        self.app_scope(9 * GIB)
        self.config_piece(admission_psi_some_max_pct=0, admission_app_scope_max_pct=0)
        self.assertEqual(self.hj('run', '--no-wait', '--kind', 'tests', '--', 'true').returncode, 0)

    def test_the_job_starts_once_the_pressure_falls(self):
        self.set_pressure(40)
        proc = subprocess.Popen([sys.executable, SCRIPT, 'run', '--max-wait', '30', '--kind', 'tests', '--', 'echo',
                                 'admitido'], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                cwd=self.tmp)
        time.sleep(1.0)
        self.assertIsNone(proc.poll(), 'still waiting for the pressure')
        self.set_pressure(2)
        out, err = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0, err)
        self.assertIn('admitido', out)
        self.assertIn('presión de memoria del usuario', err)

    def test_without_the_user_file_it_reads_the_system_pressure(self):
        env = dict(self.env, HEAVY_JOB_PRESSURE=self.write('system-pressure', pressure(55)))
        env.pop('HEAVY_JOB_USER_PRESSURE')
        os.remove(os.path.join(self.root, 'memory.pressure'))
        out = self.hj('run', '--no-wait', '--kind', 'tests', '--', 'true', env=env)
        self.assertEqual(out.returncode, 75, out.stderr)
        self.assertIn('presión de memoria del sistema 55 %', out.stderr)


class PressureStatusTest(PressureCase):
    def test_status_says_why(self):
        self.set_pressure(40)
        out = self.hj('status')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('Presión de memoria del usuario (PSI some avg10): 40 %, límite 25 %', out.stdout)
        self.assertIn('la app: 30 % de la RAM', out.stdout)
        self.assertIn('NO se admitiría: presión de memoria del usuario', out.stdout)

    def test_status_json_carries_the_reading(self):
        self.app_scope(3 * GIB, anon=2 * GIB, swap=GIB)
        data = json.loads(self.hj('status', '--json').stdout)
        reading = data['pressure']
        self.assertEqual(reading['psi_some_avg10'], 1.0)
        self.assertEqual(reading['source'], 'user')
        self.assertEqual(reading['app_scope_pct'], 30.0)
        self.assertEqual(reading['app_scope_units'], ['app-com.anthropic.Claude-4242.scope'])
        self.assertEqual(data['admission']['reason'], None)


class PressureWaitTest(PressureCase):
    """2026-12-06 (review): the wait on pressure has no cap, and said nothing about how long it had lasted."""

    def wait_file(self):
        return os.path.join(self.tmp, 'state', 'pressure-wait.json')

    def waiter(self):
        proc = subprocess.Popen([sys.executable, SCRIPT, 'run', '--max-wait', '60', '--kind', 'tests', '--', 'echo',
                                 'admitido'], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                cwd=self.tmp)
        self.addCleanup(lambda: (proc.kill(), proc.communicate()) if proc.poll() is None else None)
        deadline = time.monotonic() + 20
        while not os.path.exists(self.wait_file()) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(os.path.exists(self.wait_file()), 'the waiter records since when it waits')
        return proc

    def backdate(self, minutes):
        with open(self.wait_file()) as handle:
            data = json.load(handle)
        data['since'] -= minutes * 60
        with open(self.wait_file(), 'w') as handle:
            json.dump(data, handle)

    def test_status_says_for_how_many_minutes_the_queue_waits_on_pressure(self):
        self.set_pressure(40)
        proc = self.waiter()
        self.backdate(7)
        time.sleep(0.5)                                        # the waiter renews `last` and keeps `since`
        self.assertIsNone(proc.poll(), 'still waiting: no cap and no skip')
        out = self.hj('status')
        self.assertIn('La cola espera por presión desde hace 7', out.stdout)
        self.assertIn('no hay tope ni salto automático', out.stdout)
        waiting = json.loads(self.hj('status', '--json').stdout)['admission']['pressure_wait']
        self.assertGreaterEqual(waiting['minutes'], 7.0)
        self.assertLess(waiting['minutes'], 8.0)
        self.assertRegex(waiting['since'], r'^\d{4}-\d\d-\d\dT')

    def test_a_wait_that_nobody_renews_is_not_reported(self):
        self.set_pressure(40)
        os.makedirs(os.path.dirname(self.wait_file()), exist_ok=True)
        with open(self.wait_file(), 'w') as handle:
            json.dump({'since': time.time() - 7200, 'last': time.time() - 3600}, handle)
        data = json.loads(self.hj('status', '--json').stdout)
        self.assertEqual(data['admission']['reason'], 'pressure')
        self.assertIsNone(data['admission']['pressure_wait'])
        self.assertNotIn('La cola espera por presión', self.hj('status').stdout)

    def test_no_pressure_no_wait_line(self):
        data = json.loads(self.hj('status', '--json').stdout)
        self.assertNotIn('pressure_wait', data['admission'])
        self.assertNotIn('La cola espera por presión', self.hj('status').stdout)

    def test_the_record_is_forgotten_when_the_pressure_falls_and_the_job_runs(self):
        self.set_pressure(40)
        proc = self.waiter()
        self.set_pressure(2)
        out, err = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0, err)
        self.assertFalse(os.path.exists(self.wait_file()))

    def test_a_new_wait_after_a_break_starts_its_own_clock(self):
        self.set_pressure(40)
        os.makedirs(os.path.dirname(self.wait_file()), exist_ok=True)
        with open(self.wait_file(), 'w') as handle:
            json.dump({'since': time.time() - 7200, 'last': time.time() - 3600}, handle)
        self.waiter()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:       # the stale record is replaced by the waiter's own
            with open(self.wait_file()) as handle:
                if json.load(handle)['since'] > time.time() - 60:
                    break
            time.sleep(0.05)
        waiting = json.loads(self.hj('status', '--json').stdout)['admission']['pressure_wait']
        self.assertLess(waiting['minutes'], 1.0)


if __name__ == '__main__':
    unittest.main()
