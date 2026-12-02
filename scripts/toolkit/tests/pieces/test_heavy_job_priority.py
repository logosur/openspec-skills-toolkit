"""Tests for the low CPU and disk priority of the commands heavy-job launches (run, hold, run --detach).

Same sandbox as test_heavy_job.py: temporary HEAVY_JOB_DIR, one slot, scan off. The heavy-job config piece is read
from a temporary CLAUDE_TOOLKIT_CONFIG_DIR, so the real ~/.claude/toolkit/config never matters.
"""
import json
import os
import shutil
import subprocess
import sys
import unittest

from scripts.toolkit.tests.pieces.test_heavy_job import SCRIPT, SlotTestCase

HAS_IONICE = shutil.which('ionice') is not None


def expected_nice(extra):
    return min(19, os.nice(0) + extra)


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
        self.assertEqual(self.ionice_of_job('run'), 'best-effort: prio 7')

    def test_hold_gets_it_too(self):
        self.assertEqual(self.ionice_of_job('hold'), 'best-effort: prio 7')

    def test_configured_level_is_used(self):
        self.configure(io_priority=5)
        self.assertEqual(self.ionice_of_job('run'), 'best-effort: prio 5')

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
            self.assertIn('best-effort: prio 7', done.stdout)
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
        self.assertEqual(out.stdout.strip(), 'best-effort: prio 7')
        self.assertEqual(len([line for line in out.stderr.splitlines() if 'heavy-job' in line]), 1, out.stderr)


if __name__ == '__main__':
    unittest.main()
