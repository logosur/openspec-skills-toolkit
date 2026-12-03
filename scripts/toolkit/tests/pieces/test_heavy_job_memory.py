"""Tests for `heavy-job memory`: the memory admission before a memory-hungry local step.

Everything is synthetic: meminfo, pressure and loadavg are temporary files named by HEAVY_JOB_MEMINFO,
HEAVY_JOB_PRESSURE and HEAVY_JOB_LOADAVG, the holders come from a fake /proc (HEAVY_JOB_PROC_ROOT), HOME and the
config directory are temporary, and the orphan scan is mocked where a test needs it. The real machine is never read
for a verdict.
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT

SCRIPT = str(REPO_ROOT / 'global/scripts/heavy-job')
SANDBOX = tempfile.mkdtemp(prefix='heavy-job-memory-home-')
SANDBOX_ENV = {'HOME': SANDBOX, 'CLAUDE_TOOLKIT_CONFIG_DIR': os.path.join(SANDBOX, 'config'),
               'HEAVY_JOB_DIR': os.path.join(SANDBOX, 'state'),
               'PROJECT_PAUSE_BIN': os.path.join(SANDBOX, 'none'), 'CLOUD_TESTS_BIN': os.path.join(SANDBOX, 'none')}


def load_module():
    loader = importlib.machinery.SourceFileLoader('heavy_job_memory', SCRIPT)
    spec = importlib.util.spec_from_loader('heavy_job_memory', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


with mock.patch.dict(os.environ, SANDBOX_ENV):
    HJ = load_module()


def setUpModule():
    patcher = mock.patch.dict(os.environ, SANDBOX_ENV)
    patcher.start()
    unittest.addModuleCleanup(shutil.rmtree, SANDBOX, True)
    unittest.addModuleCleanup(patcher.stop)


GIB = 1048576  # KiB


def meminfo(total_gib, avail_gib, swap_total_gib=8, swap_free_gib=8):
    return (f'MemTotal: {int(total_gib * GIB)} kB\nMemFree: 1000 kB\nMemAvailable: {int(avail_gib * GIB)} kB\n'
            f'SwapTotal: {int(swap_total_gib * GIB)} kB\nSwapFree: {int(swap_free_gib * GIB)} kB\n')


def pressure(some, full=0.0):
    return (f'some avg10={some:.2f} avg60=0.00 avg300=0.00 total=1\n'
            f'full avg10={full:.2f} avg60=0.00 avg300=0.00 total=1\n')


class MemoryCase(unittest.TestCase):
    """A temporary directory with the three synthetic files, an empty fake /proc and the scan off."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='hjmem-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.proc = os.path.join(self.tmp, 'proc')
        os.makedirs(self.proc)
        self.env = {'HEAVY_JOB_MEMINFO': self.write('meminfo', meminfo(32, 20)),
                    'HEAVY_JOB_PRESSURE': self.write('pressure', pressure(0.5)),
                    'HEAVY_JOB_LOADAVG': self.write('loadavg', '4.00 3.00 2.00 1/100 1\n'),
                    'HEAVY_JOB_CPUS': '8', 'HEAVY_JOB_PROC_ROOT': self.proc, 'HEAVY_JOB_SCAN': '0'}
        patcher = mock.patch.dict(os.environ, self.env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.config_patch = mock.patch.dict(HJ.CONFIG, {'memory_reserve_pct': 15, 'memory_psi_some_max_pct': 10,
                                                        'memory_top_holders': 10})
        self.config_patch.start()
        self.addCleanup(self.config_patch.stop)

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, 'w') as handle:
            handle.write(text)
        return path

    def fake_process(self, pid, name, rss_kib=0, swap_kib=0, ppid=500, state='S (sleeping)', argv=None, env=None,
                     cgroup='0::/user.slice/app.slice/app-x.scope\n'):
        base = os.path.join(self.proc, str(pid))
        os.makedirs(base, exist_ok=True)
        lines = [f'Name:\t{name}', f'State:\t{state}', f'PPid:\t{ppid}']
        if rss_kib:
            lines.append(f'VmRSS:\t{rss_kib} kB')
        if swap_kib or rss_kib:
            lines.append(f'VmSwap:\t{swap_kib} kB')
        with open(os.path.join(base, 'status'), 'w') as handle:
            handle.write('\n'.join(lines) + '\n')
        with open(os.path.join(base, 'cmdline'), 'wb') as handle:
            handle.write(b'\0'.join(a.encode() for a in (argv or [name])) + b'\0')
        with open(os.path.join(base, 'environ'), 'wb') as handle:
            handle.write(b'\0'.join(f'{k}={v}'.encode() for k, v in (env or {}).items()))
        with open(os.path.join(base, 'cgroup'), 'w') as handle:
            handle.write(cgroup)

    def run_memory(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = HJ.main(['memory', *argv])
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()


class VerdictTest(MemoryCase):

    def test_go_when_ram_covers_need_plus_reserve_and_psi_is_low(self):
        code, out, _ = self.run_memory('--need', '30')  # 62.5 % available >= 45 %
        self.assertEqual(code, 0)
        self.assertTrue(out.strip().splitlines()[-1].startswith('GO: '))

    def test_wait_when_ram_is_short(self):
        self.write('meminfo', meminfo(32, 12))  # 37.5 % < 45 %
        code, out, _ = self.run_memory('--need', '30')
        self.assertEqual(code, 75)
        last = out.strip().splitlines()[-1]
        self.assertTrue(last.startswith('WAIT: '))
        self.assertIn('37.5 % < 45 %', last)

    def test_boundary_is_inclusive(self):
        self.write('meminfo', meminfo(100, 45))
        self.assertEqual(self.run_memory('--need', '30')[0], 0)

    def test_wait_when_pressure_is_high_even_with_free_ram(self):
        self.write('pressure', pressure(25.0))
        code, out, _ = self.run_memory('--need', '30')
        self.assertEqual(code, 75)
        self.assertIn('PSI some avg10) 25 % > 10 %', out)

    def test_swap_never_decides(self):
        self.write('meminfo', meminfo(32, 20, swap_total_gib=8, swap_free_gib=0.1))  # swap 99 % used
        code, out, _ = self.run_memory('--need', '30')
        self.assertEqual(code, 0)
        self.assertIn('la swap no decide', out)
        self.write('meminfo', meminfo(32, 12, swap_total_gib=8, swap_free_gib=8))  # swap empty, RAM short
        self.assertEqual(self.run_memory('--need', '30')[0], 75)

    def test_load_never_decides(self):
        self.write('loadavg', '64.00 64.00 64.00 1/100 1\n')  # 8 per core
        code, out, _ = self.run_memory('--need', '30')
        self.assertEqual(code, 0)
        self.assertIn('Carga por núcleo: 8', out)

    def test_no_psi_decides_on_ram_alone_and_says_so(self):
        os.environ['HEAVY_JOB_PRESSURE'] = os.path.join(self.tmp, 'missing')
        code, out, _ = self.run_memory('--need', '30')
        self.assertEqual(code, 0)
        self.assertIn('sin PSI en este kernel: decide solo la RAM', out)
        self.write('meminfo', meminfo(32, 12))
        self.assertEqual(self.run_memory('--need', '30')[0], 75)

    def test_unreadable_meminfo_is_unknown_never_go(self):
        os.environ['HEAVY_JOB_MEMINFO'] = os.path.join(self.tmp, 'missing')
        code, out, _ = self.run_memory('--need', '0')
        self.assertEqual(code, 3)
        self.assertTrue(out.strip().splitlines()[-1].startswith('UNKNOWN: '))

    def test_need_out_of_range_is_a_usage_error(self):
        for value in ('-1', '101'):
            code, _, err = self.run_memory('--need', value)
            self.assertEqual(code, 2, value)
            self.assertIn('entre 0 y 100', err)

    def test_need_plus_reserve_above_100_is_a_usage_error(self):
        code, _, err = self.run_memory('--need', '90')
        self.assertEqual(code, 2)
        self.assertIn('nunca sería GO', err)

    def test_reserve_and_psi_come_from_the_config_piece(self):
        with mock.patch.dict(HJ.CONFIG, {'memory_reserve_pct': 40, 'memory_psi_some_max_pct': 0.1}):
            code, out, _ = self.run_memory('--need', '30')  # needs 70 %, PSI 0.5 > 0.1
        self.assertEqual(code, 75)
        self.assertIn('< 70 %', out)
        self.assertIn('> 0.1 %', out)

    def test_wrong_config_values_fall_back_to_defaults_with_a_warning(self):
        err = io.StringIO()
        with mock.patch.dict(HJ.CONFIG, {'memory_reserve_pct': 150, 'memory_psi_some_max_pct': 'x',
                                         'memory_top_holders': 0}), contextlib.redirect_stderr(err):
            settings = HJ.memory_settings()
        self.assertEqual(err.getvalue().count('no es válido'), 3)
        self.assertEqual(settings, {'memory_reserve_pct': 15, 'memory_psi_some_max_pct': 10,
                                    'memory_top_holders': 10})

    def test_json_carries_the_figures(self):
        self.write('meminfo', meminfo(32, 12, swap_total_gib=8, swap_free_gib=6))
        code, out, _ = self.run_memory('--need', '30', '--json')
        data = json.loads(out)
        self.assertEqual(code, 75)
        self.assertEqual(data['verdict'], 'WAIT')
        self.assertEqual(data['available_pct'], 37.5)
        self.assertEqual(data['required_pct'], 45)
        self.assertEqual(data['psi']['some']['avg10'], 0.5)
        self.assertEqual(data['load_per_core'], 0.5)
        self.assertEqual(data['swap_used_kib'], 2 * GIB)
        self.assertNotIn('swap_pct', json.dumps(data))


class HoldersTest(MemoryCase):

    def test_biggest_holders_ranked_by_rss_plus_swap_with_flags(self):
        self.fake_process(500, 'systemd', rss_kib=10_000, ppid=1)
        self.fake_process(600, 'server', rss_kib=900_000, swap_kib=400_000, ppid=500)
        self.fake_process(601, 'editor', rss_kib=1_000_000, ppid=700)
        self.fake_process(602, 'node', rss_kib=300_000, ppid=700, env={'CLAUDE_CODE_SESSION_ID': 's-1'})
        self.fake_process(603, 'pytest', rss_kib=200_000, ppid=700, env={'HEAVY_JOB_ID': 'j-1'})
        self.fake_process(604, 'db', rss_kib=100_000, ppid=700,
                          cgroup='0::/system.slice/docker-abc.scope\n')
        self.fake_process(700, 'shell', rss_kib=5_000, ppid=1)
        self.fake_process(2, 'kthreadd', ppid=0)  # no memory: skipped
        rows, zombies = HJ.memory_holders(5, [])
        self.assertEqual([r['pid'] for r in rows], [600, 601, 602, 603, 604])
        by_pid = {r['pid']: r for r in rows}
        self.assertEqual(by_pid[600]['swap_kib'], 400_000)
        self.assertIn('reparented', by_pid[600]['flags'])
        self.assertNotIn('kill', by_pid[600])  # reparented is data, never a kill line
        self.assertEqual(by_pid[601]['flags'], [])
        self.assertEqual(by_pid[602]['session'], 's-1')
        self.assertEqual(by_pid[603]['job'], 'j-1')
        self.assertIn('container', by_pid[604]['flags'])
        self.assertEqual(zombies, [])

    def test_zombies_are_listed_apart_and_hold_no_ram(self):
        self.fake_process(800, 'parent', rss_kib=50_000, ppid=1)
        self.fake_process(801, 'defunct', state='Z (zombie)', ppid=800)
        rows, zombies = HJ.memory_holders(10, [])
        self.assertEqual([r['pid'] for r in rows], [800])
        self.assertEqual(zombies, [{'pid': 801, 'ppid': 800, 'name': 'defunct'}])

    def test_only_scan_orphans_get_a_kill_line(self):
        self.fake_process(900, 'node', rss_kib=700_000, ppid=1)
        self.fake_process(901, 'node', rss_kib=600_000, ppid=1)
        self.fake_process(902, 'leftover', rss_kib=500_000, ppid=1)
        orphan = {'pid': 900, 'pids': [900, 901], 'orphan': True, 'rss_kib': 1_300_000,
                  'reason': 'worker de un runner que ya no existe'}
        rows, _ = HJ.memory_holders(10, [orphan])
        by_pid = {r['pid']: r for r in rows}
        self.assertEqual(by_pid[900]['kill'], 'kill 900 901')
        self.assertIn('orphan', by_pid[901]['flags'])
        self.assertNotIn('kill', by_pid[902])

    def test_report_prints_orphans_zombies_and_the_verdict_last(self):
        self.fake_process(900, 'node', rss_kib=700_000, ppid=1)
        self.fake_process(950, 'parent', rss_kib=10_000, ppid=1)
        self.fake_process(951, 'defunct', state='Z (zombie)', ppid=950)
        orphan = {'pid': 900, 'pids': [900], 'orphan': True, 'rss_kib': 700_000, 'reason': 'trabajo ya terminado'}
        self.write('meminfo', meminfo(32, 12))
        with mock.patch.object(HJ, 'memory_orphans', return_value=[orphan]):
            code, out, _ = self.run_memory('--need', '30')
        self.assertEqual(code, 75)
        self.assertIn('se puede parar con `kill 900`', out)
        self.assertIn('kill 900 (0.7 GiB): trabajo ya terminado', out)
        self.assertIn('Procesos zombi: 1', out)
        self.assertTrue(out.strip().splitlines()[-1].startswith('WAIT: '))

    def test_fake_proc_never_runs_the_real_scan(self):
        os.environ['HEAVY_JOB_SCAN'] = '1'
        with mock.patch.object(HJ, 'scan_unwrapped', side_effect=AssertionError('real scan')):
            self.assertEqual(HJ.memory_orphans(), [])


class WaitTest(MemoryCase):

    def test_wait_returns_go_once_memory_is_freed(self):
        self.write('meminfo', meminfo(32, 12))
        calls = {'n': 0}
        real = HJ.read_meminfo

        def freeing():
            calls['n'] += 1
            if calls['n'] == 3:
                self.write('meminfo', meminfo(32, 20))
            return real()

        with mock.patch.object(HJ, 'read_meminfo', side_effect=freeing):
            code, out, _ = self.run_memory('--need', '30', '--wait', '--interval', '0.01', '--max-wait', '30')
        self.assertEqual(code, 0)
        self.assertIn('Esperando a que se libere memoria', out)
        self.assertTrue(out.strip().splitlines()[-1].startswith('GO: '))

    def test_wait_is_bounded_by_max_wait(self):
        self.write('meminfo', meminfo(32, 12))
        code, out, _ = self.run_memory('--need', '30', '--wait', '--interval', '0.01', '--max-wait', '0.1')
        self.assertEqual(code, 75)
        self.assertIn('Plazo agotado', out)
        self.assertTrue(out.strip().splitlines()[-1].startswith('WAIT: '))

    def test_wait_with_go_returns_at_once(self):
        code, out, _ = self.run_memory('--need', '30', '--wait', '--interval', '5', '--max-wait', '1')
        self.assertEqual(code, 0)
        self.assertNotIn('Esperando', out)


class BriefAndDocsTest(MemoryCase):

    def test_brief_fills_the_need_and_limits_what_may_be_killed(self):
        code, out, _ = self.run_memory('--brief', '--need', '30')
        self.assertEqual(code, 0)
        self.assertIn('heavy-job memory --need 30', out)
        self.assertIn('heavy-job scan', out)
        self.assertIn('VEREDICTO: JUSTIFICADA | NO JUSTIFICADA | PARCIAL', out)
        for forbidden in ('pkill', 'killall', 'swapoff', 'sudo', 'drop_caches'):
            self.assertIn(forbidden, out)  # named only as forbidden
        self.assertIn('Prohibido', out)
        self.assertNotRegex(out, r'(?i)swap[^\n]{0,40}\d+\s*%')  # no swap percentage anywhere
        self.assertIn('project-pause free --dry-run', out)
        self.assertIn('no la esquivas', out)

    def test_help_carries_the_waiting_procedure(self):
        help_text = HJ.memory_help()
        self.assertIn('The waiting procedure', help_text)
        self.assertIn('--brief', help_text)
        self.assertIn('5. UNKNOWN (3)', help_text)

    def test_no_swap_threshold_in_the_config_piece(self):
        with open(REPO_ROOT / 'global/config/heavy-job.json') as handle:
            config = json.load(handle)
        self.assertEqual({k: config[k] for k in HJ.MEMORY_DEFAULTS}, HJ.MEMORY_DEFAULTS)
        self.assertFalse([k for k in config if 'swap' in k])

    def test_the_gate_treats_the_memory_check_as_light(self):
        lib = str(REPO_ROOT / 'global/scripts/lib')
        result = subprocess.run([sys.executable, '-c', 'import sys; sys.path.insert(0, sys.argv[1]); '
                                 'import heavy_job_classifier as c; '
                                 'print(c.classify_outside_semaphore(sys.argv[2]))', lib,
                                 'heavy-job memory --need 30 --wait --max-wait 600'],
                                capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.strip(), 'None')


if __name__ == '__main__':
    unittest.main()
