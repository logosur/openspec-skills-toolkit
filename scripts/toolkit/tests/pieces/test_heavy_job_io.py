"""Tests for the I/O pressure and free-disk admission of heavy-job (openspec change heavy-job-io-admission).

Everything is synthetic: the I/O pressure comes from a file named by HEAVY_JOB_IO_PRESSURE, the free space from a JSON
file named by HEAVY_JOB_DISK_FAKE, the limits from a temporary heavy-job.json (CLAUDE_TOOLKIT_CONFIG_DIR), and every
duration is a fraction of a minute. The machine's own pressure and disks are never read.
"""
import contextlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

# The safety defaults of the suite (scripts/toolkit/tests/__init__.py) also apply when this file runs as a loose script.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_heavy_job import load_module
from scripts.toolkit.tests.pieces._tied import tied_popen

SCRIPT = str(REPO_ROOT / 'global/scripts/heavy-job')
GIB = 1024 ** 3


def psi(full, some=0.0):
    """The text of a /proc/pressure/io file with these avg60 values."""
    return (f'some avg10=0.00 avg60={some:.2f} avg300=0.00 total=1\n'
            f'full avg10=0.00 avg60={full:.2f} avg300=0.00 total=1\n')


class IoCase(unittest.TestCase):
    """A temporary HOME, config folder and state directory; the readings are files this test writes."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='hjio-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.config = os.path.join(self.tmp, 'config')
        self.home = os.path.join(self.tmp, 'home')
        self.work = os.path.join(self.tmp, 'work')
        for path in (self.config, self.home, self.work):
            os.makedirs(path)
        self.io_file = os.path.join(self.tmp, 'io.pressure')
        self.disk_file = os.path.join(self.tmp, 'disk.json')
        self.history = os.path.join(self.tmp, 'history.jsonl')
        self.state = os.path.join(self.tmp, 'state')
        self.env = dict(os.environ, HOME=self.home, CLAUDE_TOOLKIT_CONFIG_DIR=self.config, HEAVY_JOB_DIR=self.state,
                        HEAVY_JOB_SLOTS='1', HEAVY_JOB_LIGHT_SLOTS='1', HEAVY_JOB_SCAN='0', HEAVY_JOB_POLL='0.1',
                        HEAVY_JOB_MIN_AVAIL_GIB='0', HEAVY_JOB_SETTLE='0', HEAVY_JOB_LIGHT_MIN_AVAIL_GIB='0',
                        HEAVY_JOB_LIGHT_SETTLE='0', HEAVY_JOB_SCOPE_LAUNCHER='none',
                        HEAVY_JOB_IO_PRESSURE=self.io_file, HEAVY_JOB_DISK_FAKE=self.disk_file,
                        HEAVY_JOB_HISTORY=self.history, HEAVY_JOB_SAMPLES=os.path.join(self.tmp, 'samples.jsonl'),
                        HEAVY_JOB_INTERVENTIONS_LOG=os.path.join(self.tmp, 'i.log'),
                        PROJECT_PAUSE_BIN=os.path.join(self.tmp, 'none'), CLOUD_TESTS_BIN=os.path.join(self.tmp, 'none'))
        for key in ('HEAVY_JOB_ID', 'HEAVY_JOB_SLOT', 'HEAVY_JOB_LIGHT_SLOT', 'HEAVY_JOB_OWNER', 'HEAVY_JOB_STATE'):
            self.env.pop(key, None)
        self.procs = []
        self.addCleanup(self.reap)

    def reap(self):
        for proc in self.procs:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)       # its own process group: spawn() starts a new session
                except OSError:
                    proc.kill()
            proc.communicate()

    def set_io(self, full, some=0.0):
        with open(self.io_file, 'w') as handle:
            handle.write(psi(full, some))

    def set_disk(self, entries):
        """entries: {path: (free GiB, total GiB, device number)}; only these paths have a reading."""
        data = {os.path.realpath(path): {'avail_bytes': int(free * GIB), 'total_bytes': int(total * GIB), 'dev': dev}
                for path, (free, total, dev) in entries.items()}
        with open(self.disk_file, 'w') as handle:
            json.dump(data, handle)

    def config_piece(self, **values):
        with open(os.path.join(self.config, 'heavy-job.json'), 'w') as handle:
            json.dump(values, handle)

    def hj(self, *args, cwd=None, timeout=60, env=None):
        return subprocess.run([sys.executable, SCRIPT, *args], env=env or self.env, capture_output=True, text=True,
                              timeout=timeout, cwd=cwd or self.work)

    def spawn(self, *args, cwd=None, env=None):
        proc = tied_popen([sys.executable, SCRIPT, *args], env=env or self.env, cwd=cwd or self.work,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.procs.append(proc)
        return proc

    def script(self, name='job.sh', text='true'):
        """An opaque command: a script in the working directory (the classifier knows nothing about it)."""
        path = os.path.join(self.work, name)
        with open(path, 'w') as handle:
            handle.write(f'#!/bin/sh\n{text}\n')
        os.chmod(path, 0o755)
        return './' + name

    def tickets(self, pool=''):
        """The live tickets of a pool's queue (`''` the cpu pool, `'light'`, `'short'`) as {pid: info}."""
        directory = os.path.join(self.state, pool, 'queue')
        found = {}
        for name in os.listdir(directory) if os.path.isdir(directory) else []:
            if name.endswith('.ticket') and not name.startswith('.'):
                try:
                    with open(os.path.join(directory, name)) as handle:
                        info = json.load(handle)
                    found[info['pid']] = info
                except (OSError, ValueError, KeyError):
                    pass
        return found

    def wait_for(self, check, what, timeout=20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = check()
            if value:
                return value
            time.sleep(0.05)
        self.fail(f'timed out waiting for {what}')

    def slot_json(self, pool_dir, timeout=20, kind=None):
        """The json of slot 0 of a pool once it is there (and, with `kind`, once it describes a job of that kind: a killed
        wrapper leaves its json behind)."""
        path = os.path.join(pool_dir, 'slot-0.json')
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                with open(path) as handle:
                    info = json.load(handle)
                if kind is None or info.get('kind') == kind:
                    return info
            except (OSError, ValueError):
                pass
            time.sleep(0.05)
        self.fail(f'{path} never appeared')

    @staticmethod
    def number(path):
        """The number a job wrote to its marker. The shell creates the file before it writes: wait for the text."""
        deadline = time.monotonic() + 10
        while True:
            with open(path) as handle:
                text = handle.read().strip()
            if text or time.monotonic() > deadline:
                return float(text)
            time.sleep(0.02)

    def events(self, name):
        return [e for e in self.ledger() if e.get('event') == name]

    def ledger(self):
        try:
            with open(self.history) as handle:
                return [json.loads(line) for line in handle if line.strip()]
        except OSError:
            return []

    def module(self):
        """A fresh copy of heavy-job as a module, with this test's environment."""
        with mock.patch.dict(os.environ, self.env):
            return load_module()


class SandboxDefaultsTest(unittest.TestCase):
    """R7: the suite reads neither the real I/O pressure nor the real disks unless a test names its own files."""

    def test_both_readings_name_paths_that_do_not_exist(self):
        for key in ('HEAVY_JOB_IO_PRESSURE', 'HEAVY_JOB_DISK_FAKE'):
            path = os.environ.get(key)
            self.assertTrue(path, f'{key} is not set by the test package')
            self.assertTrue(path.startswith(os.path.join(os.sep, 'nonexistent', 'heavy-job-tests') + os.sep), path)
            self.assertFalse(os.path.exists(path), path)


class IoSettingsTest(IoCase):
    """Design «Settings»: five keys of the `heavy-job` config piece, all off or at their default when missing; a wrong value
    falls back to its default with one stderr line per process."""

    def settings(self, **values):
        self.config_piece(**values)
        hj = self.module()
        err = io.StringIO()
        with mock.patch.dict(os.environ, self.env), contextlib.redirect_stderr(err):
            first = hj.io_settings()
            second = hj.io_settings()
        self.assertEqual(first, second)
        return first, err.getvalue()

    def test_the_defaults_leave_both_rules_off(self):
        values, err = self.settings()
        self.assertEqual(values, {'admission_io_full_max_pct': 0, 'admission_disk_min_free_gib': 0,
                                  'admission_disk_min_free_pct': 0, 'admission_io_escape_after_min': 20,
                                  'admission_disk_max_wait_min': 30,
                                  'admission_cpu_some_max_pct': 0, 'admission_cpu_escape_after_min': 20,
                                  'admission_cpu_escape_jobs_max_pct': 25})
        self.assertEqual(err, '')

    def test_zero_and_a_string_for_the_two_durations_fall_back_with_one_line_each(self):
        values, err = self.settings(admission_io_escape_after_min=0, admission_disk_max_wait_min='soon')
        self.assertEqual((values['admission_io_escape_after_min'], values['admission_disk_max_wait_min']), (20, 30))
        lines = err.strip().splitlines()
        self.assertEqual(len(lines), 2, err)
        self.assertIn('admission_io_escape_after_min=0 is not valid; using 20', lines[0])
        self.assertIn("admission_disk_max_wait_min='soon' is not valid; using 30", lines[1])

    def test_fractions_are_accepted(self):
        values, err = self.settings(admission_io_escape_after_min=0.02, admission_disk_max_wait_min=0.5,
                                    admission_io_full_max_pct=33.5, admission_disk_min_free_gib=2.5,
                                    admission_disk_min_free_pct=7.5)
        self.assertEqual(values, {'admission_io_full_max_pct': 33.5, 'admission_disk_min_free_gib': 2.5,
                                  'admission_disk_min_free_pct': 7.5, 'admission_io_escape_after_min': 0.02,
                                  'admission_disk_max_wait_min': 0.5,
                                  'admission_cpu_some_max_pct': 0, 'admission_cpu_escape_after_min': 20,
                                  'admission_cpu_escape_jobs_max_pct': 25})
        self.assertEqual(err, '')

    def test_a_limit_out_of_range_or_of_the_wrong_type_is_off(self):
        values, err = self.settings(admission_io_full_max_pct=150, admission_disk_min_free_gib=-1,
                                    admission_disk_min_free_pct=True)
        self.assertEqual((values['admission_io_full_max_pct'], values['admission_disk_min_free_gib'],
                          values['admission_disk_min_free_pct']), (0, 0, 0))
        self.assertEqual(len(err.strip().splitlines()), 3, err)


class IoReadingTest(IoCase):
    """R1.1, R1.2, R7: the I/O reading is `/proc/pressure/io` (`$HEAVY_JOB_IO_PRESSURE` in tests), `full` and `some` avg60; a
    missing or unreadable file is no reading."""

    def reading(self):
        hj = self.module()
        with mock.patch.dict(os.environ, self.env):
            return hj.io_reading()

    def test_a_fake_file_gives_both_avg60_values_and_its_source(self):
        self.set_io(full=45.5, some=72.25)
        self.assertEqual(self.reading(), {'some_avg60': 72.25, 'full_avg60': 45.5, 'source': self.io_file})

    def test_a_missing_file_is_no_reading(self):
        self.assertIsNone(self.reading())

    def test_without_the_variable_the_system_file_is_read(self):
        self.env.pop('HEAVY_JOB_IO_PRESSURE')
        hj = self.module()
        with mock.patch.dict(os.environ, self.env), mock.patch.object(hj, 'parse_pressure_file',
                                                                      return_value=None) as parse:
            os.environ.pop('HEAVY_JOB_IO_PRESSURE', None)
            self.assertIsNone(hj.io_reading())
        parse.assert_called_once_with('/proc/pressure/io')

    def test_a_file_without_a_full_line_has_no_full_value(self):
        with open(self.io_file, 'w') as handle:
            handle.write('some avg10=1.00 avg60=3.00 avg300=0.00 total=1\n')
        self.assertEqual(self.reading(), {'some_avg60': 3.0, 'full_avg60': None, 'source': self.io_file})

    def test_a_file_that_is_not_pressure_text_is_no_reading(self):
        with open(self.io_file, 'w') as handle:
            handle.write('nothing useful\n')
        self.assertIsNone(self.reading())


class DiskReadingTest(IoCase):
    """R2, R7: free space per filesystem, each device once; `$HEAVY_JOB_DISK_FAKE` replaces the real statvfs and a path it
    does not list has no reading."""

    def readings(self, *paths):
        hj = self.module()
        with mock.patch.dict(os.environ, self.env):
            return hj.disk_reading(list(paths))

    def test_two_paths_on_one_device_give_one_entry_for_the_first(self):
        other = os.path.join(self.tmp, 'other')
        os.makedirs(other)
        self.set_disk({self.work: (6, 100, 7), self.home: (6, 100, 7), other: (50, 200, 9)})
        found = self.readings(self.work, self.home, other)
        self.assertEqual([(r['path'], r['dev']) for r in found], [(self.work, 7), (other, 9)])
        self.assertEqual((found[0]['free_gib'], found[0]['free_pct']), (6.0, 6.0))
        self.assertEqual((found[1]['free_gib'], found[1]['free_pct']), (50.0, 25.0))
        self.assertEqual((found[0]['avail_bytes'], found[0]['total_bytes']), (6 * GIB, 100 * GIB))

    def test_a_path_that_the_fake_does_not_list_has_no_reading(self):
        self.set_disk({self.work: (6, 100, 7)})
        self.assertEqual([r['path'] for r in self.readings(self.work, self.home)], [self.work])
        self.assertEqual(self.readings(self.home), [])

    def test_a_missing_or_broken_fake_file_gives_no_reading_at_all(self):
        self.assertEqual(self.readings(self.work, self.home), [])
        with open(self.disk_file, 'w') as handle:
            handle.write('{broken')
        self.assertEqual(self.readings(self.work, self.home), [])

    def test_an_entry_without_usable_numbers_is_skipped(self):
        with open(self.disk_file, 'w') as handle:
            json.dump({self.work: {'avail_bytes': 'lots', 'total_bytes': 10, 'dev': 1},
                       self.home: {'avail_bytes': 1, 'total_bytes': 0, 'dev': 2}}, handle)
        self.assertEqual(self.readings(self.work, self.home), [])

    def test_without_the_variable_the_real_calls_are_used(self):
        self.env.pop('HEAVY_JOB_DISK_FAKE')
        hj = self.module()
        fake = mock.Mock(f_bavail=25, f_frsize=GIB, f_blocks=100)
        with mock.patch.dict(os.environ, self.env), mock.patch('os.statvfs', return_value=fake) as statvfs:
            os.environ.pop('HEAVY_JOB_DISK_FAKE', None)
            found = hj.disk_reading([self.work, self.home, os.path.join(self.tmp, 'missing-dir')])
        self.assertEqual([r['path'] for r in found], [self.work])      # the same device twice; a missing path: none
        self.assertEqual((found[0]['free_gib'], found[0]['free_pct']), (25.0, 25.0))
        self.assertEqual(statvfs.call_args_list[0].args, (self.work,))


class IoAdmissionTest(IoCase):
    """R1.1, R1.2 and the first two scenarios of R2: the I/O rule and the disk rule hold a job back, whether or not another job
    runs, and each only for the groups it concerns."""

    def test_high_io_pressure_holds_a_test_job_with_nothing_else_running(self):
        self.config_piece(admission_io_full_max_pct=30)
        self.set_io(45)
        out = self.hj('run', '--max-wait', '2', '--', 'true')
        self.assertEqual(out.returncode, 75, out.stderr)
        self.assertIn('io-pressure', out.stderr)
        self.assertIn('45 %', out.stderr)
        self.assertIn('30 %', out.stderr)

    def test_the_job_starts_once_the_pressure_falls(self):
        self.config_piece(admission_io_full_max_pct=30)
        self.set_io(45)
        proc = self.spawn('run', '--max-wait', '30', '--', 'echo', 'admitido')
        time.sleep(1.0)
        self.assertIsNone(proc.poll(), 'still waiting for the pressure')
        self.set_io(10)
        out, err = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0, err)
        self.assertIn('admitido', out)
        self.assertIn('io-pressure', err)

    def test_off_by_default(self):
        self.set_io(99)
        out = self.hj('run', '--', 'true')
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_the_limit_is_exclusive(self):
        self.config_piece(admission_io_full_max_pct=30)
        self.set_io(30)
        self.assertEqual(self.hj('run', '--max-wait', '2', '--', 'true').returncode, 0)

    def test_an_install_of_the_rest_group_waits_and_a_lint_does_not(self):
        self.config_piece(admission_io_full_max_pct=30)
        self.set_io(45)
        script = self.script()
        waits = self.hj('run', '--max-wait', '2', '--kind', 'install', '--', script)
        self.assertEqual(waits.returncode, 75, waits.stderr)
        self.assertIn('io-pressure', waits.stderr)
        passes = self.hj('run', '--kind', 'lint', '--', script)
        self.assertEqual(passes.returncode, 0, passes.stderr)
        self.assertEqual({e['pool'] for e in self.events('queued')}, {'light'}, 'both were routed to the rest group')

    def test_a_typecheck_and_a_light_command_never_wait_for_io(self):
        self.config_piece(admission_io_full_max_pct=30)
        self.set_io(45)
        script = self.script()
        for kind in ('typecheck', 'light'):
            out = self.hj('run', '--kind', kind, '--', script)
            self.assertEqual(out.returncode, 0, out.stderr)

    def test_the_command_decides_not_the_kind(self):
        self.config_piece(admission_io_full_max_pct=30)
        self.set_io(45)
        bin_dir = os.path.join(self.tmp, 'bin')
        os.makedirs(bin_dir)
        with open(os.path.join(bin_dir, 'npm'), 'w') as handle:
            handle.write('#!/bin/sh\nexit 0\n')
        os.chmod(os.path.join(bin_dir, 'npm'), 0o755)
        env = dict(self.env, PATH=bin_dir + os.pathsep + self.env['PATH'])
        out = self.hj('run', '--max-wait', '2', '--kind', 'gate', '--', 'npm', 'ci', env=env)
        self.assertEqual(out.returncode, 75, out.stderr)
        self.assertIn('io-pressure', out.stderr)
        queued = self.events('queued')[-1]
        self.assertEqual((queued['pool'], queued['kind']), ('light', 'gate'))

    def test_no_reading_never_blocks(self):
        self.config_piece(admission_io_full_max_pct=30)
        self.assertFalse(os.path.exists(self.io_file))
        self.assertEqual(self.hj('run', '--', 'true').returncode, 0)

    def test_a_file_without_a_full_line_never_blocks(self):
        self.config_piece(admission_io_full_max_pct=30)
        with open(self.io_file, 'w') as handle:
            handle.write('some avg10=99.00 avg60=99.00 avg300=99.00 total=1\n')
        self.assertEqual(self.hj('run', '--', 'true').returncode, 0)

    def test_the_io_gate_is_written_in_the_slot_json_by_the_command_not_the_kind(self):
        self.set_io(10)
        light = os.path.join(self.state, 'light')
        cases = (('tests', [self.script('t.sh', 'sleep 30')], self.state, True),
                 ('install', [self.script('i.sh', 'sleep 30')], light, True),
                 ('lint', [self.script('l.sh', 'sleep 30')], light, False))
        for kind, cmd, pool_dir, gated in cases:
            with self.subTest(kind=kind):
                proc = self.spawn('run', '--kind', kind, '--', *cmd)
                info = self.slot_json(pool_dir, kind=kind)
                self.assertEqual((info['kind'], info['io_gated']), (kind, gated))
                os.killpg(proc.pid, signal.SIGKILL)
                proc.communicate()
                time.sleep(0.3)

    def test_the_io_gate_is_in_the_queue_ticket(self):
        self.config_piece(admission_io_full_max_pct=30)
        self.set_io(10)
        self.spawn('run', '--kind', 'lint', '--', self.script('hold.sh', 'sleep 60'))      # holds the only rest slot
        self.slot_json(os.path.join(self.state, 'light'), kind='lint')
        install = self.spawn('run', '--kind', 'install', '--', self.script('i.sh'))
        lint = self.spawn('run', '--kind', 'lint', '--', self.script('l.sh'))
        tickets = self.wait_for(lambda: (lambda found: found if install.pid in found and lint.pid in found else None)(
            self.tickets('light')), 'both tickets in the rest queue')
        self.assertIs(tickets[install.pid].get('io_gated'), True)
        self.assertIs(tickets[lint.pid].get('io_gated'), False)
        self.assertEqual(tickets[install.pid].get('cwd'), self.work)

    def test_low_free_space_holds_a_light_job_too(self):
        self.config_piece(admission_disk_min_free_pct=10)
        self.set_disk({self.work: (6, 100, 1), self.home: (80, 100, 2)})
        out = self.hj('run', '--max-wait', '2', '--kind', 'lint', '--', self.script())
        self.assertEqual(out.returncode, 75, out.stderr)
        self.assertIn('disk', out.stderr)
        self.assertIn(self.work, out.stderr)
        self.assertIn('6 %', out.stderr)
        self.assertIn('10 %', out.stderr)

    def test_either_half_blocks(self):
        self.config_piece(admission_disk_min_free_gib=5, admission_disk_min_free_pct=0)
        self.set_disk({self.work: (50, 100, 1), self.home: (3, 7.5, 2)})
        out = self.hj('run', '--max-wait', '2', '--', 'true')
        self.assertEqual(out.returncode, 75, out.stderr)
        self.assertIn('disk', out.stderr)
        self.assertIn(self.home, out.stderr)
        self.assertIn('3 GiB', out.stderr)
        self.assertIn('5 GiB', out.stderr)

    def test_a_filesystem_above_both_minimums_does_not_block(self):
        self.config_piece(admission_disk_min_free_gib=5, admission_disk_min_free_pct=10)
        self.set_disk({self.work: (50, 100, 1), self.home: (50, 100, 2)})
        self.assertEqual(self.hj('run', '--', 'true').returncode, 0)

    def test_without_a_reading_or_with_the_limits_at_zero_the_disk_never_blocks(self):
        self.config_piece(admission_disk_min_free_gib=5, admission_disk_min_free_pct=10)
        self.assertEqual(self.hj('run', '--', 'true').returncode, 0, 'no reading: no block')
        self.config_piece(admission_disk_min_free_gib=0, admission_disk_min_free_pct=0)
        self.set_disk({self.work: (0.1, 100, 1), self.home: (0.1, 100, 2)})
        self.assertEqual(self.hj('run', '--', 'true').returncode, 0, 'both halves off')

    def test_the_rules_apply_with_another_job_running_too(self):
        env = dict(self.env, HEAVY_JOB_SLOTS='2')
        self.set_io(10)
        running = self.spawn('run', '--', *[self.script('long.sh', 'sleep 30')], env=env)
        self.slot_json(self.state)
        self.config_piece(admission_io_full_max_pct=30)
        self.set_io(45)
        out = self.hj('run', '--no-wait', '--', 'true', env=env)
        self.assertEqual(out.returncode, 75, out.stderr)
        self.assertIn('io-pressure', out.stderr)
        os.killpg(running.pid, signal.SIGKILL)
        running.communicate()

class IoPassByTest(IoCase):
    """R2 (pass-by on the waiter's own filesystem) and R3.1: the queue policy asks the same rules, and a short job is held back
    while a reserved cpu head waits for I/O or disk."""

    def test_a_later_waiter_on_another_filesystem_passes_a_head_held_by_disk(self):
        head_dir, other_dir = (os.path.join(self.tmp, name) for name in ('head', 'other'))
        os.makedirs(head_dir)
        os.makedirs(other_dir)
        self.config_piece(admission_disk_min_free_pct=10, pass_after_min=0.01, reserve_after_min=30)
        self.set_disk({head_dir: (5, 100, 1), other_dir: (60, 100, 2), self.home: (60, 100, 2)})
        head = self.spawn('run', '--max-wait', '60', '--', 'true', cwd=head_dir)
        self.wait_for(lambda: (self.tickets().get(head.pid) or {}).get('reason') == 'disk', 'the head held by disk')
        later = self.spawn('run', '--max-wait', '60', '--', 'echo', 'adelantado', cwd=other_dir)
        out, err = later.communicate(timeout=30)
        self.assertEqual(later.returncode, 0, err)
        self.assertIn('adelantado', out)
        self.assertIsNone(head.poll(), 'the head keeps waiting')
        self.wait_for(lambda: (self.tickets().get(head.pid) or {}).get('reason') == 'disk', 'the head held by disk again')

    def test_a_waiter_on_the_same_full_filesystem_does_not_pass(self):
        head_dir, other_dir = (os.path.join(self.tmp, name) for name in ('head', 'other'))
        os.makedirs(head_dir)
        os.makedirs(other_dir)
        self.config_piece(admission_disk_min_free_pct=10, pass_after_min=0.01, reserve_after_min=30)
        self.set_disk({head_dir: (5, 100, 1), other_dir: (5, 100, 1), self.home: (60, 100, 2)})
        head = self.spawn('run', '--max-wait', '60', '--', 'true', cwd=head_dir)
        self.wait_for(lambda: (self.tickets().get(head.pid) or {}).get('reason') == 'disk', 'the head held by disk')
        later = self.spawn('run', '--max-wait', '3', '--', 'echo', 'no-pasa', cwd=other_dir)
        out, err = later.communicate(timeout=30)
        self.assertEqual(later.returncode, 75, err)
        self.assertNotIn('no-pasa', out)

    def test_a_short_job_waits_with_reason_reserved_while_a_reserved_head_waits_for_io(self):
        self.config_piece(admission_io_full_max_pct=30, pass_after_min=0.002, reserve_after_min=0.004, short_slots=1)
        self.set_io(45)
        head = self.spawn('run', '--max-wait', '60', '--', self.script('head.sh'))
        self.wait_for(lambda: (self.tickets().get(head.pid) or {}).get('reason') == 'io-pressure', 'the head on I/O')
        time.sleep(0.6)                                                   # past its reservation
        short = self.spawn('run', '--short', '--max-wait', '60', '--', self.script('short.sh'))
        self.wait_for(lambda: (self.tickets('short').get(short.pid) or {}).get('reason') == 'reserved',
                      'the short job held back by the reserved head')
        time.sleep(0.5)
        self.assertEqual(self.tickets('short')[short.pid]['reason'], 'reserved', 'and it stays held back')

    def test_a_short_job_waits_for_io_itself_when_no_reserved_head_holds_it(self):
        self.config_piece(admission_io_full_max_pct=30, short_slots=1)
        self.set_io(45)
        short = self.spawn('run', '--short', '--max-wait', '60', '--', self.script('short.sh'))
        self.wait_for(lambda: (self.tickets('short').get(short.pid) or {}).get('reason') == 'io-pressure',
                      'the short job held by I/O pressure')

    def test_a_job_with_the_developers_priority_is_still_held_by_io_pressure(self):
        self.config_piece(admission_io_full_max_pct=30)
        self.set_io(45)
        first = self.spawn('run', '--max-wait', '60', '--', self.script('first.sh'))
        self.wait_for(lambda: (self.tickets().get(first.pid) or {}).get('reason') == 'io-pressure', 'the head on I/O')
        second = self.spawn('run', '--max-wait', '60', '--', self.script('second.sh'))
        self.wait_for(lambda: second.pid in self.tickets(), 'the second ticket')
        priority = os.path.join(self.state, 'priority')
        os.makedirs(priority, exist_ok=True)
        with open(os.path.join(priority, f'{second.pid}.json'), 'w') as handle:
            json.dump({'order': 'run this first', 'at_epoch': time.time()}, handle)
        self.wait_for(lambda: (self.tickets().get(second.pid) or {}).get('priority'), 'the priority taken')
        time.sleep(1.0)
        self.assertIsNone(second.poll(), 'the priority puts the job first; it does not lift the I/O rule')
        self.assertEqual(self.tickets()[second.pid]['reason'], 'io-pressure')
        self.set_io(10)
        second.communicate(timeout=30)
        self.assertEqual(second.returncode, 0)


class IoEscapeTest(IoCase):
    """R3.1 (waiting holds no slot), R3.2 and R3.3: after `admission_io_escape_after_min` the queue lets one gated job through
    when no gated `run` job holds a slot, and an escape does not restart the clock."""

    ESCAPE_MIN = 0.03                       # 1.8 s

    def setUp(self):
        super().setUp()
        self.config_piece(admission_io_full_max_pct=30, admission_io_escape_after_min=self.ESCAPE_MIN)
        self.set_io(80)

    def admitted_with_escape(self):
        return [e.get('io_escape') for e in self.events('admitted')]

    def marker_job(self, name, sleep=0):
        marker = os.path.join(self.tmp, f'{name}.started')
        return self.script(f'{name}.sh', f'date +%s.%N > {marker}\nsleep {sleep}'), marker

    def test_waiting_holds_no_slot(self):
        self.config_piece(admission_io_full_max_pct=30, admission_io_escape_after_min=30)
        env = dict(self.env, HEAVY_JOB_SLOTS='2')
        waiter = self.spawn('run', '--max-wait', '60', '--', self.script(), env=env)
        self.wait_for(lambda: (self.tickets().get(waiter.pid) or {}).get('reason') == 'io-pressure', 'the wait')
        out = self.hj('status', '--json', env=env)
        status = json.loads(out.stdout)
        self.assertEqual(len(status['slots']), 2, status)
        self.assertEqual([slot['held'] for slot in status['slots']], [False, False])
        self.assertEqual(len(status['queue']), 1)

    def test_the_escape_admits_one_job_and_the_next_follows_it(self):
        first, first_marker = self.marker_job('a', sleep=2)
        second, second_marker = self.marker_job('b')
        begin = time.time()
        a = self.spawn('run', '--max-wait', '120', '--', first)
        self.wait_for(lambda: a.pid in self.tickets(), 'ticket A')
        b = self.spawn('run', '--max-wait', '120', '--', second)
        a_out, a_err = a.communicate(timeout=60)
        a_end = time.time()
        self.assertEqual(a.returncode, 0, a_err)
        self.assertTrue(os.path.exists(first_marker))
        started = self.number(first_marker)
        self.assertGreaterEqual(started - begin, self.ESCAPE_MIN * 60 - 0.5, 'not before the escape time')
        self.assertLess(started - begin, self.ESCAPE_MIN * 60 + 6, 'within a few seconds after it')
        self.assertEqual(len([l for l in a_err.splitlines() if 'escape' in l.lower()]), 1, a_err)
        self.assertFalse(os.path.exists(second_marker) and self.number(second_marker) < a_end - 0.2,
                         'B waits while A runs')
        b_out, b_err = b.communicate(timeout=60)
        self.assertEqual(b.returncode, 0, b_err)
        self.assertLess(self.number(second_marker) - a_end, 3, 'B follows within two polls of A ending')
        self.assertEqual(self.admitted_with_escape(), [True, True])

    def test_no_escape_while_a_run_install_holds_a_slot_of_the_rest_group(self):
        self.set_io(10)                     # let the installer in
        installer = self.spawn('run', '--kind', 'install', '--', self.script('inst.sh', 'sleep 60'))
        self.slot_json(os.path.join(self.state, 'light'), kind='install')
        self.set_io(80)
        waiter = self.spawn('run', '--max-wait', '60', '--', self.script())
        time.sleep(self.ESCAPE_MIN * 60 * 3 + 0.5)
        self.assertIsNone(waiter.poll(), 'still waiting after three times the escape time')
        self.assertEqual(self.tickets()[waiter.pid]['reason'], 'io-pressure')

    def test_a_running_lint_does_not_keep_the_escape_shut(self):
        self.set_io(10)
        self.spawn('run', '--kind', 'lint', '--', self.script('lint.sh', 'sleep 60'))
        self.slot_json(os.path.join(self.state, 'light'), kind='lint')
        self.set_io(80)
        waiter = self.spawn('run', '--max-wait', '60', '--', 'echo', 'escapado')
        out, err = waiter.communicate(timeout=40)
        self.assertEqual(waiter.returncode, 0, err)
        self.assertIn('escapado', out)
        self.assertEqual(self.admitted_with_escape()[-1], True)

    def test_a_hold_does_not_keep_the_escape_shut(self):
        self.set_io(10)
        env = dict(self.env, HEAVY_JOB_SLOTS='2')
        self.spawn('hold', '--kind', 'emulator', '--', self.script('emu.sh', 'sleep 60'), env=env)
        self.slot_json(self.state, kind='emulator')
        self.set_io(80)
        waiter = self.spawn('run', '--max-wait', '60', '--', 'echo', 'escapado', env=env)
        out, err = waiter.communicate(timeout=40)
        self.assertEqual(waiter.returncode, 0, err)
        self.assertIn('escapado', out)

    def test_the_next_waiter_escapes_as_soon_as_a_long_escaped_job_ends(self):
        """R3.3: the waiter behind an escaped job renews the clock too, so it does not expire while that job runs."""
        self.config_piece(admission_io_full_max_pct=30, admission_io_escape_after_min=0.05)      # 3 s
        env = dict(self.env, HEAVY_JOB_WAIT_FRESH_S='4')                  # the record expires 4 s after its last renewal
        first, first_marker = self.marker_job('a', sleep=9)               # runs much longer than the freshness window
        second, second_marker = self.marker_job('b')
        a = self.spawn('run', '--max-wait', '120', '--', first, env=env)
        self.wait_for(lambda: a.pid in self.tickets(), 'ticket A')
        b = self.spawn('run', '--max-wait', '120', '--', second, env=env)
        self.wait_for(lambda: os.path.exists(first_marker), 'A admitted through the escape', timeout=30)
        self.wait_for(lambda: (self.tickets().get(b.pid) or {}).get('reason') == 'slots', 'B waiting without a slot')
        a.communicate(timeout=60)
        a_end = time.time()
        self.assertEqual(a.returncode, 0)
        b.communicate(timeout=60)
        self.assertEqual(b.returncode, 0)
        self.assertLess(self.number(second_marker) - a_end, 1.5, 'B enters within two polls, not after a new clock')
        self.assertEqual(self.admitted_with_escape(), [True, True])

    def test_a_waiter_without_a_slot_does_not_create_the_record_when_the_reading_is_low(self):
        self.config_piece(admission_io_full_max_pct=30)
        self.set_io(10)
        running = self.spawn('run', '--', self.script('long.sh', 'sleep 30'))
        self.slot_json(self.state)
        waiter = self.spawn('run', '--max-wait', '60', '--', self.script())
        self.wait_for(lambda: (self.tickets().get(waiter.pid) or {}).get('reason') == 'slots', 'the wait for a slot')
        time.sleep(1.0)
        self.assertFalse(os.path.exists(os.path.join(self.state, 'io-wait.json')))
        self.assertIsNone(running.poll())

    def test_a_waiter_without_a_slot_renews_the_record_while_the_reading_is_high(self):
        self.config_piece(admission_io_full_max_pct=30, admission_io_escape_after_min=30)
        self.set_io(10)
        running = self.spawn('run', '--', self.script('long.sh', 'sleep 30'))
        self.slot_json(self.state)
        self.set_io(80)
        waiter = self.spawn('run', '--max-wait', '60', '--', self.script())
        path = os.path.join(self.state, 'io-wait.json')
        self.wait_for(lambda: os.path.exists(path), 'the record, from a waiter that has no slot to look at')
        self.assertEqual(self.tickets()[waiter.pid]['reason'], 'slots')
        self.assertIsNone(running.poll())

    def reserved_head_and_latecomer(self, *latecomer, pool, latecomer_first=False):
        """The one cpu slot is taken by a running job, a head behind it gets its turn reserved and a job of another group
        waits too (queued after the head, or before it with `latecomer_first`), past the escape time. The head polls slowly,
        so when the slot frees its ticket still says `slots` while the other job already looks. Returns the start times
        (head, other)."""
        self.config_piece(admission_io_full_max_pct=30, admission_io_escape_after_min=self.ESCAPE_MIN,
                          pass_after_min=0.002, reserve_after_min=0.004, short_slots=1)
        self.set_io(10)
        go = os.path.join(self.tmp, 'go')
        running = self.spawn('run', '--', self.script('long.sh', f'while [ ! -e {go} ]; do sleep 0.05; done'))
        self.slot_json(self.state)
        self.set_io(80)
        head_job, head_marker = self.marker_job('head', sleep=1)
        late_job, late_marker = self.marker_job('late')

        def queue_latecomer():
            proc = self.spawn('run', *latecomer, '--max-wait', '60', '--', late_job)
            self.wait_for(lambda: proc.pid in self.tickets(pool), 'the other job in its queue')
            return proc

        late = queue_latecomer() if latecomer_first else None
        head = self.spawn('run', '--max-wait', '60', '--', head_job, env=dict(self.env, HEAVY_JOB_POLL='3'))
        self.wait_for(lambda: (self.tickets().get(head.pid) or {}).get('reason') == 'slots', 'the head without a slot')
        late = late or queue_latecomer()
        time.sleep(self.ESCAPE_MIN * 60 + 0.5)
        with open(go, 'w'):
            pass
        running.communicate(timeout=30)
        for proc in (head, late):
            out, err = proc.communicate(timeout=40)
            self.assertEqual(proc.returncode, 0, err)
        return self.number(head_marker), self.number(late_marker)

    def test_a_short_job_does_not_take_the_escape_ahead_of_a_reserved_head(self):
        head, short = self.reserved_head_and_latecomer('--short', pool='short')
        self.assertLess(head, short, 'the reserved head takes the freed slot through the escape first')

    def test_an_install_does_not_take_the_escape_ahead_of_a_reserved_head(self):
        head, install = self.reserved_head_and_latecomer('--kind', 'install', pool='light')
        self.assertLess(head, install, 'the reserved head takes the freed slot through the escape first')

    def test_an_install_queued_before_the_reserved_head_is_not_held_by_it(self):
        head, install = self.reserved_head_and_latecomer('--kind', 'install', pool='light', latecomer_first=True)
        self.assertLess(install, head, 'first come, first served: it does not wait for a head that arrived after it')

    def test_a_reserved_head_without_a_free_slot_does_not_keep_the_escape_from_others(self):
        self.config_piece(admission_io_full_max_pct=30, admission_io_escape_after_min=self.ESCAPE_MIN,
                          pass_after_min=0.002, reserve_after_min=0.004, short_slots=1)
        self.set_io(10)
        self.spawn('hold', '--kind', 'emulator', '--', self.script('emu.sh', 'sleep 60'))
        self.slot_json(self.state, kind='emulator')
        self.set_io(80)
        head = self.spawn('run', '--max-wait', '60', '--', self.script('head.sh'))
        self.wait_for(lambda: (self.tickets().get(head.pid) or {}).get('reason') == 'slots', 'the head without a slot')
        short = self.spawn('run', '--short', '--max-wait', '60', '--', 'echo', 'escapado')
        out, err = short.communicate(timeout=40)
        self.assertEqual(short.returncode, 0, err)
        self.assertIn('escapado', out)
        self.assertIsNone(head.poll(), 'the head still has no slot')

    def test_a_held_slot_without_a_json_counts_as_a_gated_run(self):
        hj = self.module()
        directory = os.path.join(self.tmp, 'pool')
        os.makedirs(directory)
        import fcntl
        handle = os.open(os.path.join(directory, 'slot-0.lock'), os.O_RDWR | os.O_CREAT)
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            spec = {'name': 'cpu', 'dir': directory, 'n': 1}
            with mock.patch.dict(os.environ, self.env):
                self.assertTrue(hj.gated_run_holds_slot(spec, directory, [0]))
                with open(os.path.join(directory, 'slot-0.json'), 'w') as out:
                    json.dump({'mode': 'hold', 'io_gated': True}, out)
                self.assertFalse(hj.gated_run_holds_slot(spec, directory, [0]))
                with open(os.path.join(directory, 'slot-0.json'), 'w') as out:
                    json.dump({'mode': 'run', 'io_gated': False}, out)
                self.assertFalse(hj.gated_run_holds_slot(spec, directory, [0]))
                with open(os.path.join(directory, 'slot-0.json'), 'w') as out:
                    json.dump({'mode': 'run', 'io_gated': True}, out)
                self.assertTrue(hj.gated_run_holds_slot(spec, directory, [0]))
        finally:
            os.close(handle)

    def test_memory_pressure_has_no_escape(self):
        self.config_piece(admission_io_full_max_pct=0, admission_io_escape_after_min=self.ESCAPE_MIN,
                          admission_psi_some_max_pct=25)
        self.set_io(10)
        psi_file = os.path.join(self.tmp, 'mem.pressure')
        with open(psi_file, 'w') as handle:
            handle.write('some avg10=60.00 avg60=60.00 avg300=60.00 total=1\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=0\n')
        env = dict(self.env, HEAVY_JOB_USER_PRESSURE=psi_file)
        waiter = self.spawn('run', '--max-wait', '60', '--', self.script(), env=env)
        time.sleep(self.ESCAPE_MIN * 60 * 3 + 0.5)
        self.assertIsNone(waiter.poll())
        self.assertEqual(self.tickets()[waiter.pid]['reason'], 'pressure')

    def test_the_wait_file_is_cleared_by_an_admission_that_passed_the_rule_not_by_an_escape(self):
        path = os.path.join(self.state, 'io-wait.json')
        job, _ = self.marker_job('a', sleep=1)
        a = self.spawn('run', '--max-wait', '60', '--', job)
        self.wait_for(lambda: os.path.exists(path), 'io-wait.json')
        a.communicate(timeout=40)
        self.assertTrue(os.path.exists(path), 'an escape does not clear it')
        self.set_io(10)
        self.assertEqual(self.hj('run', '--', 'true').returncode, 0)
        self.assertFalse(os.path.exists(path), 'an admission that passed the rule does')

    def test_the_pressure_wait_file_keeps_its_name_and_behaviour(self):
        hj = self.module()
        with mock.patch.dict(os.environ, self.env):
            hj.pressure_wait_mark(True)
            self.assertTrue(os.path.exists(os.path.join(self.state, 'pressure-wait.json')))
            hj.pressure_wait_mark(True, name='io-wait.json')
            self.assertTrue(os.path.exists(os.path.join(self.state, 'io-wait.json')))
            self.assertIsNotNone(hj.pressure_wait_info({'reason': 'io-pressure'}, reason='io-pressure',
                                                       name='io-wait.json'))
            self.assertIsNone(hj.pressure_wait_info({'reason': 'io-pressure'}))
            hj.pressure_wait_mark(False, name='io-wait.json')
            self.assertFalse(os.path.exists(os.path.join(self.state, 'io-wait.json')))
            self.assertTrue(os.path.exists(os.path.join(self.state, 'pressure-wait.json')))


class DiskTimeoutTest(IoCase):
    """R3.4 and R3.5: a wait for free disk is bounded by the waiter's own clock, and both bounds must be above zero."""

    def tombstones(self):
        found = []
        for root, _dirs, files in os.walk(self.state):
            found += [os.path.join(root, f) for f in files if 'tombstone' in root or f.endswith('.tombstone')]
        return found

    def test_a_disk_wait_ends_with_exit_75_and_no_tombstone(self):
        self.config_piece(admission_disk_min_free_gib=5, admission_disk_max_wait_min=0.02)
        self.set_disk({self.work: (1, 100, 1), self.home: (80, 100, 2)})
        begin = time.monotonic()
        out = self.hj('run', '--', self.script(), timeout=60)
        took = time.monotonic() - begin
        self.assertEqual(out.returncode, 75, out.stderr)
        self.assertLess(took, 1.2 + 8)
        self.assertGreaterEqual(took, 1.0)
        self.assertIn(self.work, out.stderr)
        self.assertIn('1 GiB', out.stderr)
        self.assertIn('5 GiB', out.stderr)
        cancelled = self.events('cancelled')
        self.assertEqual([e.get('reason') for e in cancelled], ['disk-timeout'])
        self.assertEqual(self.tombstones(), [])

    def test_the_clock_restarts_when_the_wait_breaks(self):
        self.config_piece(admission_disk_min_free_gib=5, admission_disk_max_wait_min=0.05)    # 3 s
        self.set_disk({self.work: (1, 100, 1)})
        waiter = self.spawn('run', '--', self.script())
        time.sleep(2.0)
        self.set_disk({self.work: (50, 100, 1)})                      # the wait breaks...
        out, err = waiter.communicate(timeout=30)
        self.assertEqual(waiter.returncode, 0, err)                  # ...and the job starts instead of timing out

    def test_a_job_that_waits_on_io_is_not_cut_by_the_disk_clock(self):
        self.config_piece(admission_io_full_max_pct=30, admission_io_escape_after_min=30,
                          admission_disk_min_free_gib=5, admission_disk_max_wait_min=0.02)
        self.set_io(80)
        self.set_disk({self.work: (50, 100, 1)})
        waiter = self.spawn('run', '--', self.script())
        time.sleep(2.5)
        self.assertIsNone(waiter.poll())

    def test_the_wait_is_written_for_status_and_cleared_when_the_rule_passes(self):
        path = os.path.join(self.state, 'disk-wait.json')
        self.config_piece(admission_disk_min_free_gib=5, admission_disk_max_wait_min=30)
        self.set_disk({self.work: (1, 100, 1)})
        waiter = self.spawn('run', '--', self.script())
        self.wait_for(lambda: os.path.exists(path), 'disk-wait.json')
        self.set_disk({self.work: (50, 100, 1)})
        waiter.communicate(timeout=30)
        self.assertEqual(waiter.returncode, 0)
        self.assertFalse(os.path.exists(path))

    def test_a_zero_bound_falls_back_with_one_line(self):
        self.config_piece(admission_io_escape_after_min=0)
        out = self.hj('run', '--', 'true')
        self.assertEqual(out.returncode, 0, out.stderr)
        lines = [line for line in out.stderr.splitlines() if 'admission_io_escape_after_min' in line]
        self.assertEqual(len(lines), 1, out.stderr)
        self.assertIn('20', lines[0])
        self.assertRegex(lines[0], r'(?i)no es válido|not valid|inválido')

    def test_a_zero_disk_bound_falls_back_too(self):
        self.config_piece(admission_disk_max_wait_min=0)
        out = self.hj('run', '--', 'true')
        lines = [line for line in out.stderr.splitlines() if 'admission_disk_max_wait_min' in line]
        self.assertEqual(len(lines), 1, out.stderr)
        self.assertIn('30', lines[0])


class IoStatusTest(IoCase):
    """R4.1 and R4.2: `status` prints the readings and says why a job would wait and for how long."""

    def status(self, *flags, env=None):
        out = self.hj('status', *flags, env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout) if '--json' in flags else out.stdout

    def write_wait(self, name, seconds_ago):
        now = time.time()
        os.makedirs(self.state, exist_ok=True)
        with open(os.path.join(self.state, name), 'w') as handle:
            json.dump({'since': now - seconds_ago, 'last': now}, handle)

    def test_status_prints_the_reading_the_limit_and_why_a_job_would_wait(self):
        self.config_piece(admission_io_full_max_pct=30)
        self.set_io(45, 50)
        text = self.status()
        self.assertIn('45', text)
        self.assertIn('50', text)
        self.assertIn('30', text)
        admission = [line for line in text.splitlines() if 'NO se admitiría' in line]
        self.assertTrue(any('io-pressure' in line for line in admission), text)
        status = self.status('--json')
        self.assertEqual(status['admission']['reason'], 'io-pressure')
        self.assertEqual(status['io'], {'reading': {'some_avg60': 50.0, 'full_avg60': 45.0},
                                        'source': self.io_file, 'limit': 30})

    def test_the_rest_group_line_says_whether_an_install_would_wait(self):
        self.config_piece(admission_io_full_max_pct=30)
        self.set_io(45)
        status = self.status('--json')
        light = status['light']['admission']
        self.assertTrue(light['admitted'], 'a lint is not held by I/O')
        self.assertIs(light['install_waits_for_io'], True)
        self.assertRegex(self.status(), r'(?i)instalaci[oó]n.*(esperar[ií]a|espera)')
        self.set_io(10)
        self.assertIs(self.status('--json')['light']['admission']['install_waits_for_io'], False)

    def test_a_disabled_rule_is_said_so(self):
        self.set_io(45)
        text = self.status()
        self.assertIn('regla desactivada', text)
        self.assertIsNone(self.status('--json')['io']['limit'] or None)

    def test_a_missing_reading_is_sin_lectura_never_zero(self):
        self.config_piece(admission_io_full_max_pct=30, admission_disk_min_free_gib=5)
        text = self.status()
        self.assertGreaterEqual(text.count('sin lectura'), 2, text)
        status = self.status('--json')
        self.assertIsNone(status['io']['reading'])
        self.assertEqual(status['disk']['filesystems'], [])
        self.assertTrue(status['admission']['admitted'])

    def test_the_disk_section_lists_home_and_each_queued_directory_once_per_filesystem(self):
        queued = os.path.join(self.tmp, 'queued')
        os.makedirs(queued)
        self.config_piece(admission_disk_min_free_gib=5, admission_disk_min_free_pct=10)
        self.set_disk({self.work: (50, 100, 1), self.home: (3, 100, 2), queued: (50, 100, 1)})
        status = self.status('--json')
        entries = {os.path.realpath(e['path']): e for e in status['disk']['filesystems']}
        self.assertEqual(set(entries), {self.work, self.home})
        self.assertEqual((entries[self.home]['free_gib'], entries[self.home]['free_pct'], entries[self.home]['blocking']),
                         (3.0, 3.0, True))
        self.assertFalse(entries[self.work]['blocking'])
        self.assertEqual((status['disk']['min_free_gib'], status['disk']['min_free_pct']), (5, 10))
        text = self.status()
        self.assertIn('3 GiB', text)
        self.assertIn('5 GiB', text)
        self.assertEqual(status['admission']['reason'], 'disk')

    def test_status_says_for_how_long_the_queue_waits_on_io(self):
        self.config_piece(admission_io_full_max_pct=30, admission_io_escape_after_min=20)
        self.set_io(45)
        self.write_wait('io-wait.json', 120)
        status = self.status('--json')
        wait = status['admission']['io_wait']
        self.assertAlmostEqual(wait['minutes'], 2.0, delta=0.2)
        self.assertEqual(wait['escape_after_min'], 20)
        self.assertIn('since', wait)
        self.assertRegex(self.status(), r'espera por E/S desde hace 2')

    def test_status_says_how_long_the_queue_waits_on_disk(self):
        self.config_piece(admission_disk_min_free_gib=5, admission_disk_max_wait_min=30)
        self.set_disk({self.work: (1, 100, 1)})
        self.write_wait('disk-wait.json', 300)
        wait = self.status('--json')['admission']['disk_wait']
        self.assertAlmostEqual(wait['minutes'], 5.0, delta=0.2)
        self.assertEqual(wait['timeout_after_min'], 30)
        self.assertRegex(self.status(), r'espera por espacio en disco desde hace 5')

    def test_without_a_blocking_rule_no_wait_is_shown(self):
        self.config_piece(admission_io_full_max_pct=30)
        self.set_io(5)
        self.write_wait('io-wait.json', 120)
        admission = self.status('--json')['admission']
        self.assertNotIn('io_wait', admission)
        self.assertNotIn('disk_wait', admission)

    def test_a_stale_record_is_not_a_wait(self):
        self.config_piece(admission_io_full_max_pct=30)
        self.set_io(45)
        os.makedirs(self.state, exist_ok=True)
        with open(os.path.join(self.state, 'io-wait.json'), 'w') as handle:
            json.dump({'since': time.time() - 4000, 'last': time.time() - 3000}, handle)
        self.assertNotIn('io_wait', self.status('--json')['admission'])


class IoLedgerTest(IoCase):
    """R5.1: the ledger's `admitted` and `cancelled` events carry the seconds a job waited for each block reason, and
    `admitted` says when the job came in through the I/O escape."""

    def test_the_ledger_knows_why_a_job_waited(self):
        self.config_piece(admission_io_full_max_pct=30)
        self.set_io(45)
        waiter = self.spawn('run', '--', 'true')
        time.sleep(3.0)
        self.set_io(5)
        waiter.communicate(timeout=30)
        self.assertEqual(waiter.returncode, 0)
        admitted = self.events('admitted')[-1]
        self.assertGreaterEqual(admitted['waits']['io-pressure'], 2)
        self.assertLess(admitted['waits']['io-pressure'], 20)
        self.assertNotIn('io_escape', admitted)

    def test_a_cancelled_job_keeps_its_waits(self):
        self.config_piece(admission_disk_min_free_gib=5)
        self.set_disk({self.work: (1, 100, 1)})
        waiter = self.spawn('run', '--', 'true')
        self.wait_for(lambda: (self.tickets().get(waiter.pid) or {}).get('reason') == 'disk', 'the disk wait')
        time.sleep(3.0)
        os.kill(waiter.pid, signal.SIGTERM)
        waiter.communicate(timeout=30)
        cancelled = self.events('cancelled')[-1]
        self.assertEqual(cancelled['reason'], 'signal')
        self.assertGreaterEqual(cancelled['waits']['disk'], 2)

    def test_the_time_goes_to_the_reason_of_each_stretch(self):
        self.config_piece(admission_io_full_max_pct=30, admission_disk_min_free_gib=5)
        self.set_io(45)
        waiter = self.spawn('run', '--', 'true')
        time.sleep(1.5)
        self.set_io(5)
        self.set_disk({self.work: (1, 100, 1)})
        time.sleep(1.5)
        self.set_disk({self.work: (50, 100, 1)})
        waiter.communicate(timeout=30)
        waits = self.events('admitted')[-1]['waits']
        self.assertGreaterEqual(waits['io-pressure'], 1.0)
        self.assertGreaterEqual(waits['disk'], 1.0)

    def test_an_escape_is_marked_and_a_job_with_no_wait_has_no_waits(self):
        self.assertEqual(self.hj('run', '--', 'true').returncode, 0)
        self.assertNotIn('waits', self.events('admitted')[-1])
        self.config_piece(admission_io_full_max_pct=30, admission_io_escape_after_min=0.02)
        self.set_io(80)
        self.assertEqual(self.hj('run', '--', 'true', timeout=60).returncode, 0)
        admitted = self.events('admitted')[-1]
        self.assertIs(admitted['io_escape'], True)
        self.assertGreaterEqual(admitted['waits']['io-pressure'], 1)


class ImportGuardTest(IoCase):
    """R6.2 (design D10): a copy of heavy-job whose `lib/` lacks a module waits once, retries once and then exits 70 with one
    line; loaded as a module it raises the ImportError unchanged."""

    def broken_copy(self):
        target = os.path.join(self.tmp, 'broken')
        shutil.copytree(os.path.join(os.path.dirname(SCRIPT), 'lib'), os.path.join(target, 'lib'),
                        ignore=shutil.ignore_patterns('heavy_job_policy.py', '__pycache__'))
        script = os.path.join(target, 'heavy-job')
        shutil.copy(SCRIPT, script)
        return script

    def test_a_missing_module_ends_with_a_clear_message_after_one_retry(self):
        script = self.broken_copy()
        env = dict(self.env, HEAVY_JOB_IMPORT_RETRY_S='1.0')
        env.pop('HEAVY_JOB_IMPORT_RETRIED', None)
        begin = time.monotonic()
        out = subprocess.run([sys.executable, script, 'status'], env=env, capture_output=True, text=True, timeout=60)
        took = time.monotonic() - begin
        self.assertEqual(out.returncode, 70, out.stderr)
        self.assertGreaterEqual(took, 1.0, 'it waited before the retry')
        self.assertLess(took, 2.0, 'and it waited only once')
        self.assertNotIn('Traceback', out.stderr)
        lines = [line for line in out.stderr.splitlines() if line.strip()]
        self.assertEqual(len(lines), 1, out.stderr)
        self.assertIn('heavy_job_policy', lines[0])
        self.assertIn('instalación', lines[0])
        self.assertEqual(out.stdout, '')

    def test_a_retry_that_finds_the_module_runs_normally(self):
        script = self.broken_copy()
        lib = os.path.join(os.path.dirname(script), 'lib')
        env = dict(self.env, HEAVY_JOB_IMPORT_RETRY_S='1.5')
        proc = subprocess.Popen([sys.executable, script, 'status', '--json'], env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        time.sleep(0.5)                                              # the installer finishes while it waits
        shutil.copy(os.path.join(os.path.dirname(SCRIPT), 'lib', 'heavy_job_policy.py'), lib)
        out, err = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 0, err)
        self.assertIn('slot_count', json.loads(out))

    def test_the_retry_flag_does_not_reach_the_jobs(self):
        script = self.broken_copy()
        lib = os.path.join(os.path.dirname(script), 'lib')
        env = dict(self.env, HEAVY_JOB_IMPORT_RETRY_S='1.5')
        proc = subprocess.Popen([sys.executable, script, 'run', '--', 'sh', '-c',
                                 'echo flag=${HEAVY_JOB_IMPORT_RETRIED-unset}'], env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        time.sleep(0.5)
        shutil.copy(os.path.join(os.path.dirname(SCRIPT), 'lib', 'heavy_job_policy.py'), lib)
        out, err = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 0, err)
        self.assertIn('flag=unset', out)

    def test_loaded_as_a_module_it_raises_and_re_executes_nothing(self):
        import importlib.machinery
        import importlib.util
        script = self.broken_copy()
        lib = os.path.join(os.path.dirname(script), 'lib')
        loader = importlib.machinery.SourceFileLoader('heavy_job_broken_copy', script)
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        clean_path = [p for p in sys.path if os.path.realpath(p) != os.path.realpath(os.path.dirname(SCRIPT) + '/lib')]
        with mock.patch.object(sys, 'path', clean_path), mock.patch.dict(sys.modules), \
                mock.patch('os.execv') as execv, mock.patch('time.sleep') as sleep:
            sys.modules.pop('heavy_job_policy', None)
            with self.assertRaises(ImportError) as caught:
                loader.exec_module(module)
        self.assertIn('heavy_job_policy', str(caught.exception))
        execv.assert_not_called()
        sleep.assert_not_called()
        self.assertTrue(os.path.isdir(lib))


if __name__ == '__main__':
    unittest.main()
