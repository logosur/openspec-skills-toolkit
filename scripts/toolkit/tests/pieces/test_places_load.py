"""Tests for `scripts/cloud/places-load.py`: what it says of its own figures, a try of a few seconds, and where it refuses to run."""
import importlib.util
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.paths import REPO_ROOT

SCRIPT = str(REPO_ROOT / 'scripts/cloud/places-load.py')
spec = importlib.util.spec_from_file_location('places_load', SCRIPT)
LOAD = importlib.util.module_from_spec(spec)
spec.loader.exec_module(LOAD)


def run(places, last, median, beside):
    return {'places': places, 'last_s': last, 'median_s': median, 'mean_s': median, 'beside_threads': beside}


class PlacesLoadTest(unittest.TestCase):
    def test_the_most_places_are_held_against_the_best_of_the_others(self):
        _mean, ratio = LOAD.compare({3: [run(3, 90, 60, 9), run(3, 110, 60, 9)], 4: [run(4, 80, 50, 8)], 6: [run(6, 88, 45, 6)]})
        self.assertAlmostEqual(ratio['last'], 88 / 80)
        self.assertAlmostEqual(ratio['median'], 45 / 50)
        self.assertAlmostEqual(ratio['beside'], 9 / 6)

    def test_a_part_of_a_thread_is_a_process_that_rests(self):
        self.assertEqual(LOAD.spread(2.5), [1.0, 1.0, 0.5])
        self.assertEqual(LOAD.spread(0.25), [0.25])

    def test_a_try_without_load_runs_both_batches(self):
        out = subprocess.run([sys.executable, SCRIPT, '--tiny'], capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        for line in ('mix: 6 places: last', 'worst: 6 places: last'):
            self.assertIn(line, out.stdout)

    def test_it_does_not_load_a_developers_machine(self):
        env = {k: v for k, v in os.environ.items() if k != 'CLAUDE_CODE_REMOTE'}
        out = subprocess.run([sys.executable, SCRIPT], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 2)
        self.assertIn('cloud session only', out.stderr)


if __name__ == '__main__':
    unittest.main()
