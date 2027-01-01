"""Tests for `scripts/cloud/repeat-test.py`: a test file that runs many times beside others, over made test modules."""
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.paths import REPO_ROOT


class RepeatTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='repeat-test-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = dict(os.environ, PYTHONPATH=self.tmp, CLAUDE_CODE_REMOTE='true')

    def module(self, name, body):
        """A module of one test, which adds a line to a file of its own each time it runs."""
        with open(os.path.join(self.tmp, f'{name}.py'), 'w') as handle:
            handle.write(textwrap.dedent(f'''
                import time, unittest
                class Made(unittest.TestCase):
                    def test_it(self):
                        with open({os.path.join(self.tmp, name + ".ran")!r}, 'a+') as ran:
                            ran.write('x\\n')
                            ran.seek(0)
                            times = len(ran.readlines())
                        {body}
            '''))

    def repeat(self, *args):
        return subprocess.run([sys.executable, str(REPO_ROOT / 'scripts/cloud/repeat-test.py'), *args], env=self.env, capture_output=True,
                              text=True, timeout=60)

    def test_one_failure_among_many_rounds_is_a_failure(self):
        self.module('made_race', 'self.assertNotEqual(times, 3, "lost the race")')
        out = self.repeat('4', 'made_race')
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn('made_race: 4 rounds, 1 failed', out.stdout)
        self.assertIn('round 3, exit 1', out.stdout)
        self.assertIn('lost the race', out.stdout)

    def test_the_neighbours_run_until_the_end_and_the_last_round_does_not_count(self):
        self.module('made_subject', 'time.sleep(0.5)')
        self.module('made_quick', 'pass')
        self.module('made_endless', 'time.sleep(50)')
        out = self.repeat('3', 'made_subject', 'made_quick', 'made_endless')
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn('made_subject: 3 rounds, 0 failed', out.stdout)
        self.assertRegex(out.stdout, r'made_quick: [1-9]\d* rounds, 0 failed')
        self.assertIn('made_endless: 0 rounds, 0 failed', out.stdout)

    def test_it_does_not_run_on_a_developers_machine(self):
        self.module('made_race', 'pass')
        self.env.pop('CLAUDE_CODE_REMOTE')
        out = self.repeat('1', 'made_race')
        self.assertEqual(out.returncode, 2)
        self.assertIn('cloud session only', out.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'made_race.ran')))


if __name__ == '__main__':
    unittest.main()
