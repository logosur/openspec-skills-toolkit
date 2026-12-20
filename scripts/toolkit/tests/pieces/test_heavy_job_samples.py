"""Tests for `heavy-job sample` (one memory sample per watchdog pass, rotated) and `heavy-job samples` (the summary).

Everything is synthetic: meminfo, the user's pressure file, a fake user service cgroup tree with an app scope and a
heavy-job scope, and a fake /proc with session processes. HOME, config and state are temporary.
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


class SamplesCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='hjsamples-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, 'user-service')
        self.proc = os.path.join(self.tmp, 'proc')
        self.config = os.path.join(self.tmp, 'config')
        os.makedirs(self.config)
        self.write(f'user-service/{APP}/memory.current', f'{3 * GIB}\n')
        self.write(f'user-service/{APP}/memory.stat', f'anon {2 * GIB}\nfile 0\n')
        self.write(f'user-service/{APP}/memory.swap.current', f'{GIB}\n')
        os.makedirs(os.path.join(self.root, 'app.slice', 'heavy-job-run-abc.scope'))
        self.write('user-service/memory.pressure', 'some avg10=12.50 avg60=0 avg300=0 total=1\n'
                                                   'full avg10=4.00 avg60=0 avg300=0 total=1\n')
        self.write('meminfo', f'MemTotal: {10 * GIB // 1024} kB\nMemAvailable: {4 * GIB // 1024} kB\n'
                              f'SwapTotal: {8 * GIB // 1024} kB\nSwapFree: {6 * GIB // 1024} kB\n')
        uid = os.getuid()
        for pid, name, owner, rss in ((101, 'claude', uid, 400000), (102, 'claude', uid, 600000),
                                      (103, 'bash', uid, 1000), (104, 'claude', uid + 1, 999999)):
            self.write(f'proc/{pid}/status', f'Name:\t{name}\nUid:\t{owner}\t{owner}\t{owner}\t{owner}\n'
                                             f'VmRSS:\t{rss} kB\n')
        self.samples = os.path.join(self.tmp, 'state', 'memory-samples.jsonl')
        self.env = dict(os.environ, HOME=os.path.join(self.tmp, 'home'), CLAUDE_TOOLKIT_CONFIG_DIR=self.config,
                        HEAVY_JOB_DIR=os.path.join(self.tmp, 'slots'), HEAVY_JOB_SLOTS='2', HEAVY_JOB_LIGHT_SLOTS='1',
                        HEAVY_JOB_SCAN='0', HEAVY_JOB_CGROUP_ROOT=self.root,
                        HEAVY_JOB_USER_PRESSURE=os.path.join(self.root, 'memory.pressure'),
                        HEAVY_JOB_MEMINFO=os.path.join(self.tmp, 'meminfo'), HEAVY_JOB_PROC_ROOT=self.proc,
                        HEAVY_JOB_SAMPLES=self.samples)

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as handle:
            handle.write(text)
        return path

    def hj(self, *args, env=None):
        return subprocess.run([sys.executable, SCRIPT, *args], env=env or self.env, capture_output=True, text=True,
                              timeout=60, cwd=self.tmp)

    def lines(self, path=None):
        with open(path or self.samples) as handle:
            return [json.loads(line) for line in handle]


class SampleTest(SamplesCase):
    def test_one_line_per_pass_with_every_reading(self):
        for _ in range(2):
            out = self.hj('sample')
            self.assertEqual(out.returncode, 0, out.stderr)
        rows = self.lines()
        self.assertEqual(len(rows), 2)
        row = rows[0]
        self.assertEqual(row['psi_some'], 12.5)
        self.assertEqual(row['psi_full'], 4.0)
        self.assertEqual(row['psi_source'], 'user')
        self.assertEqual(row['app_scope_kib'], 3 * GIB // 1024)
        self.assertEqual(row['app_scope_anon_kib'], 2 * GIB // 1024)
        self.assertEqual(row['app_scope_swap_kib'], GIB // 1024)
        self.assertEqual(row['session_procs'], 2, 'only this uid\'s processes named claude')
        self.assertEqual(row['session_rss_kib'], 1000000)
        self.assertEqual(row['swap_used_kib'], 2 * GIB // 1024)
        self.assertEqual(row['mem_available_kib'], 4 * GIB // 1024)
        self.assertEqual(row['jobs'], 0)
        self.assertEqual(row['job_scopes'], ['heavy-job-run-abc.scope'])

    def test_rotation_keeps_one_generation(self):
        with open(os.path.join(self.config, 'heavy-job.json'), 'w') as handle:
            json.dump({'samples_max_lines': 3}, handle)
        for _ in range(3):
            self.hj('sample')
        self.assertEqual(len(self.lines()), 3)
        self.assertEqual(self.hj('sample').returncode, 0)
        self.assertEqual(len(self.lines()), 1)
        self.assertEqual(len(self.lines(self.samples + '.1')), 3)

    def test_unreadable_sources_still_exit_zero_with_nulls(self):
        env = dict(self.env, HEAVY_JOB_CGROUP_ROOT=os.path.join(self.tmp, 'missing'),
                   HEAVY_JOB_USER_PRESSURE=os.path.join(self.tmp, 'missing', 'p'),
                   HEAVY_JOB_PRESSURE=os.path.join(self.tmp, 'missing', 'sp'),
                   HEAVY_JOB_MEMINFO=os.path.join(self.tmp, 'missing', 'm'),
                   HEAVY_JOB_PROC_ROOT=os.path.join(self.tmp, 'missing', 'proc'))
        out = self.hj('sample', env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        row = self.lines()[0]
        for key in ('psi_some', 'app_scope_kib', 'session_procs', 'mem_total_kib'):
            self.assertIsNone(row[key], key)

    def test_an_unwritable_file_still_exits_zero(self):
        blocker = self.write('blocker', 'x')
        out = self.hj('sample', env=dict(self.env, HEAVY_JOB_SAMPLES=os.path.join(blocker, 'samples.jsonl')))
        self.assertEqual(out.returncode, 0)
        self.assertIn('no se pudo escribir la muestra', out.stderr)

    def test_no_command_allowed(self):
        self.assertEqual(self.hj('sample', '--', 'true').returncode, 2)


class OomdKillsTest(SamplesCase):
    """The oomd kills of the user journal since the previous sample (design D10), from a fake `journalctl`."""

    SESSION = 'claude-session-0123456789ab-1700000000.scope'
    JOB = 'heavy-job-run-abc.scope'
    APPSCOPE = 'app-com.anthropic.Claude-4242.scope'
    OTHER = 'app-org.chromium.Chromium-340710.scope'

    def fake_journal(self, kills, fail=False):
        """A journalctl that prints one `systemd-oomd killed` line per (seconds ago, unit), and records its argv."""
        now = time.time()
        lines = ''.join(f'{now - ago:.6f} host systemd[3400]: {unit}: systemd-oomd killed some process(es) in this unit.\n'
                        for ago, unit in kills)
        data = self.write('journal-lines', lines)
        script = self.write('journalctl', f'#!/bin/sh\necho "$*" >> {self.tmp}/journal-calls\n'
                                          + ('exit 3\n' if fail else f'cat {data}\nexit 0\n'))
        os.chmod(script, 0o755)
        self.env['HEAVY_JOB_JOURNALCTL'] = script

    def test_a_session_and_a_job_killed(self):
        self.write('state/session-scopes.json', json.dumps([{'unit': self.SESSION, 'session': 'x'}]))
        self.env['HEAVY_JOB_DIR'] = os.path.join(self.tmp, 'state')
        self.fake_journal([(40, self.SESSION), (30, self.JOB), (20, self.APPSCOPE), (10, self.OTHER)])
        out = self.hj('sample')
        self.assertEqual(out.returncode, 0, out.stderr)
        row = self.lines()[0]
        self.assertEqual({k['unit']: k['kind'] for k in row['oomd_kills']},
                         {self.SESSION: 'session', self.JOB: 'job', self.APPSCOPE: 'app', self.OTHER: 'browser-or-other'})
        summary = json.loads(self.hj('samples', '--json').stdout)
        today = time.strftime('%Y-%m-%d')
        self.assertEqual(summary['oomd_kills_by_day'][today],
                         {'session': 1, 'job': 1, 'app': 1, 'browser-or-other': 1})
        text = self.hj('samples').stdout
        self.assertIn('Cierres por falta de memoria', text)
        self.assertIn('sesión 1', text)

    def test_a_session_scope_is_known_by_its_name_without_the_record_file(self):
        self.fake_journal([(30, self.SESSION)])
        self.hj('sample')
        self.assertEqual([k['kind'] for k in self.lines()[0]['oomd_kills']], ['session'])

    def test_a_kill_is_stored_once_and_the_journal_is_read_from_the_previous_sample(self):
        self.fake_journal([(30, self.JOB)])
        self.hj('sample')
        self.hj('sample')
        first, second = self.lines()
        self.assertEqual(len(first['oomd_kills']), 1)
        self.assertEqual(second['oomd_kills'], [])
        summary = json.loads(self.hj('samples', '--json').stdout)
        self.assertEqual(sum(sum(kinds.values()) for kinds in summary['oomd_kills_by_day'].values()), 1)
        with open(os.path.join(self.tmp, 'journal-calls')) as handle:
            calls = handle.read().splitlines()
        self.assertTrue(all(call.startswith('--user ') and '-g systemd-oomd killed' in call for call in calls), calls)

    def test_a_journal_that_cannot_be_read_leaves_the_field_absent_not_empty(self):
        self.fake_journal([(30, self.JOB)], fail=True)
        out = self.hj('sample')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn('oomd_kills', self.lines()[0])
        summary = json.loads(self.hj('samples', '--json').stdout)
        self.assertIsNone(summary['oomd_kills_by_day'])
        self.assertNotIn('Cierres por falta de memoria', self.hj('samples').stdout)

    def test_no_journalctl_at_all_is_the_same(self):
        out = self.hj('sample')                   # the suite's default points HEAVY_JOB_JOURNALCTL at a path that is not there
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn('oomd_kills', self.lines()[0])

    def test_a_readable_journal_with_no_kills_says_none(self):
        self.fake_journal([])
        self.hj('sample')
        self.assertEqual(self.lines()[0]['oomd_kills'], [])
        self.assertEqual(json.loads(self.hj('samples', '--json').stdout)['oomd_kills_by_day'], {})
        self.assertIn('ninguno en estas muestras', self.hj('samples').stdout)


class IoSamplesTest(SamplesCase):
    """R5.2: a sample carries the I/O pressure and the free disk of $HOME, and the summary says how the disk and the I/O
    behaved."""

    def put(self, rows):
        os.makedirs(os.path.dirname(self.samples), exist_ok=True)
        with open(self.samples, 'w') as handle:
            for row in rows:
                handle.write(json.dumps(row) + '\n')

    def fakes(self, full=37.5, some=61.0, free_gib=12, total_gib=100):
        io = self.write('io.pressure', f'some avg10=1 avg60={some:.2f} avg300=1 total=1\n'
                                       f'full avg10=1 avg60={full:.2f} avg300=1 total=1\n')
        os.makedirs(self.env['HOME'], exist_ok=True)
        disk = self.write('disk.json', json.dumps({os.path.realpath(self.env['HOME']): {
            'avail_bytes': free_gib * GIB, 'total_bytes': total_gib * GIB, 'dev': 1}}))
        return dict(self.env, HEAVY_JOB_IO_PRESSURE=io, HEAVY_JOB_DISK_FAKE=disk)

    def test_samples_carry_the_disk_and_the_io(self):
        self.assertEqual(self.hj('sample', env=self.fakes()).returncode, 0)
        row = self.lines()[0]
        self.assertEqual((row['io_full_avg60'], row['io_some_avg60']), (37.5, 61.0))
        self.assertEqual((row['disk_home_free_gib'], row['disk_home_free_pct']), (12.0, 12.0))

    def test_unreadable_readings_are_null(self):
        self.assertEqual(self.hj('sample').returncode, 0)
        row = self.lines()[0]
        for key in ('io_full_avg60', 'io_some_avg60', 'disk_home_free_gib', 'disk_home_free_pct'):
            self.assertIn(key, row)
            self.assertIsNone(row[key], key)

    def test_the_summary_has_the_percentiles_the_minimum_and_the_share_above_the_limit(self):
        with open(os.path.join(self.config, 'heavy-job.json'), 'w') as handle:
            json.dump({'admission_io_full_max_pct': 30}, handle)
        now = time.time()
        values = [10, 20, 30, 40, 50]
        self.put([{'ts': now - 60 * (5 - i), 'io_full_avg60': v, 'disk_home_free_gib': 20 - 3 * i,
                   'disk_home_free_pct': 20.0 - 3 * i} for i, v in enumerate(values)])
        data = json.loads(self.hj('samples', '--json').stdout)
        self.assertEqual((data['io_full_p50'], data['io_full_p90'], data['io_full_max']), (30, 46.0, 50))
        self.assertEqual(data['disk_home_free_min_gib'], 8)
        self.assertEqual(data['disk_home_free_min_pct'], 8.0)
        self.assertEqual(data['io_above_limit_share'], 0.4)
        self.assertEqual(data['io_limit_pct'], 30)
        text = self.hj('samples').stdout
        self.assertIn('E/S', text)
        self.assertIn('40 %', text)
        self.assertIn('8 GiB', text)

    def test_the_summary_without_io_data_says_so(self):
        self.put([{'ts': time.time() - 60, 'session_procs': 3, 'psi_some': 5.0}])
        data = json.loads(self.hj('samples', '--json').stdout)
        self.assertIsNone(data['io_full_p50'])
        self.assertIsNone(data['io_above_limit_share'])
        self.assertIsNone(data['disk_home_free_min_gib'])
        self.assertNotIn('E/S', self.hj('samples').stdout)


class SummaryTest(SamplesCase):
    def put(self, rows):
        os.makedirs(os.path.dirname(self.samples), exist_ok=True)
        with open(self.samples, 'w') as handle:
            for row in rows:
                handle.write(json.dumps(row) + '\n')

    def test_buckets_by_sessions_and_what_fits(self):
        now = time.time()
        rows = [{'ts': now - 600 * i, 'session_procs': 4, 'psi_some': 5.0, 'app_scope_kib': 3000000} for i in range(3)]
        rows += [{'ts': now - 60 * i, 'session_procs': 9, 'psi_some': 40.0, 'app_scope_kib': 7000000} for i in range(2)]
        self.put(sorted(rows, key=lambda r: r['ts']))
        data = json.loads(self.hj('samples', '--json').stdout)
        self.assertEqual(data['samples'], 5)
        self.assertEqual([(b['sessions'], b['samples'], b['psi_some_max']) for b in data['buckets']],
                         [(4, 3, 5.0), (9, 2, 40.0)])
        self.assertEqual(data['psi_limit_pct'], 25.0)
        self.assertEqual(data['fits'], 4)
        self.assertEqual(data['psi_some_max'], 40.0)
        self.assertEqual(data['app_scope_max_kib'], 7000000)
        text = self.hj('samples').stdout
        self.assertIn('5 muestras', text)
        self.assertIn('Caben: 4 sesiones', text)

    def test_the_window_drops_old_samples_and_reads_the_rotated_file(self):
        now = time.time()
        os.makedirs(os.path.dirname(self.samples), exist_ok=True)
        with open(self.samples + '.1', 'w') as handle:
            handle.write(json.dumps({'ts': now - 7200, 'session_procs': 2, 'psi_some': 1.0}) + '\n')
            handle.write(json.dumps({'ts': now - 30 * 86400, 'session_procs': 2, 'psi_some': 1.0}) + '\n')
        self.put([{'ts': now - 60, 'session_procs': 3, 'psi_some': 2.0}, 'not a row'])
        self.assertEqual(json.loads(self.hj('samples', '--json').stdout)['samples'], 2)
        self.assertEqual(json.loads(self.hj('samples', '--json', '--hours', '1').stdout)['samples'], 1)
        self.assertEqual(json.loads(self.hj('samples', '--json', '--hours', '0').stdout)['samples'], 3)

    def test_empty(self):
        out = self.hj('samples')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('no hay muestras', out.stdout)
        self.assertIsNone(json.loads(self.hj('samples', '--json').stdout)['fits'])


if __name__ == '__main__':
    unittest.main()
