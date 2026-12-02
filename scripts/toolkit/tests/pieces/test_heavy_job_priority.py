"""Tests for the low CPU and disk priority of the commands heavy-job launches (run, hold, run --detach).

Same sandbox as test_heavy_job.py: temporary HEAVY_JOB_DIR, one slot, scan off. The heavy-job config piece is read
from a temporary CLAUDE_TOOLKIT_CONFIG_DIR, so the real ~/.claude/toolkit/config never matters.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_heavy_job import HJ, SCRIPT, SlotTestCase

HAS_IONICE = shutil.which('ionice') is not None


def expected_nice(target):
    """heavy-job raises the niceness to the configured value and never lowers it. A suite that itself runs under
    heavy-job (nice 10, as the machine's rules ask for a full suite) already sits there, so it keeps its own."""
    return max(os.nice(0), min(19, target))


def expected_ionice(level):
    """Same rule for the disk: a test process already idle, or best-effort at `level` or lower (heavy-job gives
    level 7), keeps its own class; anything else gets best-effort `level`."""
    parent = subprocess.run(['ionice', '-p', str(os.getpid())], capture_output=True, text=True).stdout.strip()
    if parent.startswith('idle'):
        return parent
    if parent.startswith('best-effort: prio ') and int(parent.rsplit(' ', 1)[1]) >= level:
        return parent
    return f'best-effort: prio {level}'


class PriorityTestCase(SlotTestCase):
    def setUp(self):
        super().setUp()
        self.config_dir = os.path.join(self.dir, 'config')
        os.makedirs(self.config_dir)
        self.env['CLAUDE_TOOLKIT_CONFIG_DIR'] = self.config_dir

    def configure(self, **values):
        with open(os.path.join(self.config_dir, 'heavy-job.json'), 'w') as handle:
            json.dump(values, handle)

    def printed_nice(self, *args):
        out = self.hj(*args, '--', 'sh', '-c', 'nice')
        self.assertEqual(out.returncode, 0, out.stderr)
        return int(out.stdout.strip().splitlines()[-1])


class NicenessTest(PriorityTestCase):
    def test_default_lowers_cpu_priority_by_ten(self):
        self.assertEqual(self.printed_nice('run'), expected_nice(10))

    def test_nice_zero_leaves_it_untouched(self):
        self.configure(nice=0)
        self.assertEqual(self.printed_nice('run'), os.nice(0))

    def test_configured_value_is_used(self):
        self.configure(nice=5)
        self.assertEqual(self.printed_nice('run'), expected_nice(5))

    def test_nice_by_kind_replaces_the_default_for_that_kind(self):
        self.configure(nice_by_kind={'emulator': 0})
        self.assertEqual(self.printed_nice('hold', '--kind', 'emulator'), os.nice(0))
        self.assertEqual(self.printed_nice('run', '--kind', 'build'), expected_nice(10))
        self.assertEqual(self.printed_nice('run', '--kind', 'emulator'), os.nice(0))

    def test_niceness_never_goes_down(self):
        out = subprocess.run(['nice', '-n', '15', sys.executable, SCRIPT, 'run', '--', 'sh', '-c', 'nice'],
                             capture_output=True, text=True, env=self.env, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(int(out.stdout.strip()), min(19, os.nice(0) + 15))

    def test_children_of_the_job_inherit_it(self):
        out = self.hj('run', '--', 'sh', '-c', 'sh -c nice')
        self.assertEqual(int(out.stdout.strip()), expected_nice(10))

    def test_hold_gets_the_default_too(self):
        self.assertEqual(self.printed_nice('hold'), expected_nice(10))


@unittest.skipUnless(HAS_IONICE, 'ionice is not installed')
class IoPriorityTest(PriorityTestCase):
    def ionice_of_job(self, *args):
        out = self.hj(*args, '--', 'sh', '-c', 'ionice -p $$')
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.strip()

    def test_default_is_best_effort_level_seven(self):
        self.assertEqual(self.ionice_of_job('run'), expected_ionice(7))

    def test_hold_gets_it_too(self):
        self.assertEqual(self.ionice_of_job('hold'), expected_ionice(7))

    def test_configured_level_is_used(self):
        self.configure(io_priority=5)
        self.assertEqual(self.ionice_of_job('run'), expected_ionice(5))

    def test_null_leaves_it_untouched(self):
        self.configure(io_priority=None, nice=0)
        parent = subprocess.run(['ionice', '-p', str(os.getpid())], capture_output=True, text=True).stdout.strip()
        self.assertEqual(self.ionice_of_job('run'), parent)


class DetachPriorityTest(PriorityTestCase):
    """The setsid back end; the systemd unit runs the same runner, which launches the command through cmd_run."""

    def setUp(self):
        super().setUp()
        self.env.update(HEAVY_JOB_DETACHED_DIR=os.path.join(self.dir, 'detached'), HEAVY_JOB_DETACH_LAUNCHER='setsid')

    def test_detached_job_runs_with_lowered_priority(self):
        out = self.hj('run', '--detach', '--', 'sh', '-c', 'nice; ionice -p $$ 2>/dev/null || true')
        self.assertEqual(out.returncode, 0, out.stderr)
        job_id = out.stdout.strip().splitlines()[0]
        done = self.hj('wait', job_id)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.splitlines()[0], str(expected_nice(10)))
        if HAS_IONICE:
            self.assertIn(expected_ionice(7), done.stdout)
        self.assertEqual(self.hj('logs', job_id).stdout.splitlines()[0], str(expected_nice(10)))


class InvalidConfigTest(PriorityTestCase):
    def check_falls_back(self, **values):
        self.configure(**values)
        out = self.hj('run', '--', 'sh', '-c', 'nice; exit 7')
        self.assertEqual(out.returncode, 7, out.stderr)
        self.assertEqual(int(out.stdout.strip().splitlines()[0]), expected_nice(10))
        self.assertEqual(len([line for line in out.stderr.splitlines() if 'heavy-job' in line]), 1, out.stderr)

    def test_text_nice_falls_back_to_the_default(self):
        self.check_falls_back(nice='fast')

    def test_out_of_range_nice_falls_back_to_the_default(self):
        self.check_falls_back(nice=40)

    def test_bad_nice_by_kind_entry_falls_back_to_the_default(self):
        self.check_falls_back(nice_by_kind={'job': 99})

    @unittest.skipUnless(HAS_IONICE, 'ionice is not installed')
    def test_bad_io_priority_falls_back_to_the_default(self):
        self.configure(io_priority=12)
        out = self.hj('run', '--', 'sh', '-c', 'ionice -p $$')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), expected_ionice(7))
        self.assertEqual(len([line for line in out.stderr.splitlines() if 'heavy-job' in line]), 1, out.stderr)


class CgroupLimitsTest(unittest.TestCase):
    """A detached job is its own systemd unit, so nice does not protect the desktop from it: the unit itself gets
    CPUWeight, MemoryHigh (never MemoryMax) and IOWeight from the `cgroup` object of the config piece."""

    def setUp(self):
        self.config_dir = tempfile.mkdtemp(prefix='hj-cgroup-')
        self.addCleanup(shutil.rmtree, self.config_dir, True)
        patcher = mock.patch.dict(os.environ, {'CLAUDE_TOOLKIT_CONFIG_DIR': self.config_dir, 'HEAVY_JOB_DETACH_LAUNCHER': 'systemd'})
        patcher.start()
        self.addCleanup(patcher.stop)

    def configure(self, **values):
        with open(os.path.join(self.config_dir, 'heavy-job.json'), 'w') as handle:
            json.dump(values, handle)

    def properties(self):
        calls = []

        def fake_run(argv, **kwargs):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0, '', '')
        with mock.patch.object(HJ.subprocess, 'run', fake_run):
            self.assertEqual(HJ.start_runner('20261202-101010-abcdef', self.config_dir, 'build'), 'systemd')
        self.assertEqual(len(calls), 1)
        argv = calls[0]
        self.assertEqual(argv[0], 'systemd-run')
        return [a for a in argv if a.startswith('--property=')], argv

    def test_defaults_are_a_low_cpu_and_io_weight_and_a_memory_high(self):
        props, argv = self.properties()
        self.assertEqual(props, ['--property=KillMode=control-group', '--property=CPUWeight=20',
                                 '--property=MemoryHigh=70%', '--property=IOWeight=20'])
        self.assertFalse([a for a in argv if 'MemoryMax' in a], 'a hard cap would kill a build half way')
        self.assertIn('--unit=heavy-job-20261202-101010-abcdef', argv)
        self.assertEqual(argv[-4:], [sys.executable, os.path.realpath(SCRIPT), '_detached', '20261202-101010-abcdef'])

    def test_values_come_from_the_config_piece(self):
        self.configure(cgroup={'cpu_weight': 5, 'memory_high': '6G', 'io_weight': 100})
        props, _ = self.properties()
        self.assertEqual(props[1:], ['--property=CPUWeight=5', '--property=MemoryHigh=6G', '--property=IOWeight=100'])

    def test_null_leaves_a_property_out_and_a_missing_key_keeps_its_default(self):
        self.configure(cgroup={'cpu_weight': None, 'memory_high': None})
        props, _ = self.properties()
        self.assertEqual(props[1:], ['--property=IOWeight=20'])
        self.configure(cgroup={'memory_high': 'infinity'})
        props, _ = self.properties()
        self.assertEqual(props[1:], ['--property=CPUWeight=20', '--property=MemoryHigh=infinity', '--property=IOWeight=20'])

    def test_all_null_adds_nothing(self):
        self.configure(cgroup={'cpu_weight': None, 'memory_high': None, 'io_weight': None})
        props, _ = self.properties()
        self.assertEqual(props, ['--property=KillMode=control-group'])

    def test_a_wrong_value_falls_back_to_its_default_with_one_line(self):
        self.configure(cgroup={'cpu_weight': 0, 'memory_high': 'lots', 'io_weight': 'x'})
        err = mock.MagicMock()
        with mock.patch.object(HJ.sys, 'stderr', err):
            props, _ = self.properties()
        self.assertEqual(props[1:], ['--property=CPUWeight=20', '--property=MemoryHigh=70%', '--property=IOWeight=20'])
        printed = ''.join(c.args[0] for c in err.write.call_args_list)
        self.assertEqual(printed.count('config invalida'), 1, printed)

    def test_a_cgroup_that_is_not_an_object_uses_the_defaults(self):
        self.configure(cgroup='fast')
        props, _ = self.properties()
        self.assertEqual(len(props), 4)

    def test_memory_max_cannot_be_configured_in(self):
        self.configure(cgroup={'memory_max': '2G', 'memory_high': '4G'})
        props, argv = self.properties()
        self.assertFalse([a for a in argv if 'MemoryMax' in a])
        self.assertIn('--property=MemoryHigh=4G', props)

    def test_the_setsid_back_end_adds_no_unit_properties(self):
        with mock.patch.dict(os.environ, {'HEAVY_JOB_DETACH_LAUNCHER': 'setsid'}), \
                mock.patch.object(HJ.subprocess, 'Popen') as popen, \
                mock.patch.object(HJ.subprocess, 'run') as run:
            self.assertEqual(HJ.start_runner('20261202-101010-abcdef', self.config_dir, 'x'), 'setsid')
        run.assert_not_called()
        popen.assert_called_once()


if __name__ == '__main__':
    unittest.main()
