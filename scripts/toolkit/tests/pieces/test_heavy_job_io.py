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
                        HEAVY_JOB_MIN_AVAIL_GIB='0', HEAVY_JOB_SETTLE='0', HEAVY_JOB_SCOPE_LAUNCHER='none',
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
        proc = subprocess.Popen([sys.executable, SCRIPT, *args], env=env or self.env, cwd=cwd or self.work,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        self.procs.append(proc)
        return proc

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
                                  'admission_disk_max_wait_min': 30})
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
                                  'admission_disk_max_wait_min': 0.5})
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


if __name__ == '__main__':
    unittest.main()
