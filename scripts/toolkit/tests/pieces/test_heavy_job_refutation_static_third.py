"""Third pass: a script that only reads the names of the analysers, and the turn of a pre-check that cloud-tests asks twice."""
import importlib.machinery
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

from scripts.toolkit.tests.pieces import test_heavy_job_refutation_static_second as second

ROOT = Path(__file__).resolve().parents[4]


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(ROOT / path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


class OnlyReadsTheNameTest(unittest.TestCase):
    def test_a_python_script_that_searches_for_the_word_is_not_an_analysis(self):
        classifier = load('refuted_classifier', 'global/scripts/lib/heavy_job_classifier.py')
        with tempfile.TemporaryDirectory() as folder:
            script = os.path.join(folder, 'search.py')
            Path(script).write_text("for line in open('log'):\n    if 'phpstan' in line:\n        print(line)\n")
            self.assertIsNone(classifier.classify_outside_semaphore(f'python3 {script}'))


class TurnTest(second.Clocks):
    def test_the_pre_check_of_cloud_tests_keeps_its_turn_when_asked_again(self):
        """With the command cloud-tests builds today, only its ten minutes cut to one second."""
        cloud = load('refuted_cloud_tests', 'global/scripts/cloud-tests')
        self.set_cpu(5)
        self.env['HEAVY_JOB_LIGHT_SLOTS'] = '1'
        self.spawn('run', '--kind', 'lint', '--label', 'holder', '--', self.script('holder.sh', 'exec sleep 30'))
        self.slot_json(os.path.join(self.state, 'light'), kind='lint')
        argv = cloud.preflight_argv('x', 'npx tsc -b')[1:]
        argv[argv.index('--max-wait') + 1] = '1'
        for _ in range(2):
            done = self.hj(*argv)
            self.assertEqual(75, done.returncode, done.stderr)
        self.assertEqual(1, len(self.events('kept-turn')))


for name in [n for n in dir(second.Clocks) if n.startswith('test_')]:
    setattr(TurnTest, name, None)
del second

if __name__ == '__main__':
    unittest.main()
