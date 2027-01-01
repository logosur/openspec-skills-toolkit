"""Third pass: a static analysis inside a script that is not shell, and what the second look costs."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import scripts.toolkit.tests  # noqa: F401
from scripts.toolkit.tests.pieces.test_heavy_job import load_module


class NotShellTest(unittest.TestCase):
    def setUp(self):
        self.classifier = load_module().classifier
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def kind(self, text, name='tool.py', command='python3 {}'):
        path = os.path.join(self.folder, name)
        Path(path).write_text(text)
        found = self.classifier.classify_outside_semaphore(command.format(path), self.folder)
        return found and found[0]

    def test_a_python_script_that_searches_for_the_word_is_not_an_analysis(self):
        for text in ("for line in open('log'):\n    if 'phpstan' in line:\n        print(line)\n",
                     "TOOLS = {\n    'phpstan': 1,\n    'psalm': 2,\n}\n", "print('phpstan analyse')\n",
                     "import re\nre.search('phpstan analyse', 'x')\n", "run = 'phpstan analyse'\n",
                     "import subprocess\nsubprocess.run(['grep', 'phpstan', 'log'])\n",
                     "import subprocess\nsubprocess.run(['phpstan', '--version'])\n", "if 'phpstan' in line\n"):
            for shebang in ('', '#!/usr/bin/env python3\n'):
                with self.subTest(text=text, shebang=shebang):
                    self.assertIsNone(self.kind(shebang + text))

    def test_a_python_script_that_runs_it_is_one(self):
        for call in ("subprocess.run(['vendor/bin/phpstan', 'analyse'])", "subprocess.check_call(('php', 'vendor/bin/psalm', '-c', 'x'))",
                     "subprocess.run('cd api && vendor/bin/phpstan analyse', shell=True)", "os.system('phpstan analyse src')",
                     "os.execlp('phpstan', 'phpstan', 'analyse')", "subprocess.Popen(['ddev', 'exec', 'phpstan', 'analyse', path])"):
            for shebang in ('', '#!/usr/bin/env python3\n'):
                with self.subTest(call=call, shebang=shebang):
                    self.assertEqual('lint', self.kind(f'{shebang}import os, subprocess\ndef main(path):\n    {call}\n'))
        both = "subprocess.run(['phpstan', 'analyse'])\nsubprocess.run(['phpunit'])\n"
        self.assertEqual('tests', self.kind('import subprocess\n' + both), 'the suite beside it gives the kind')

    def test_the_suites_are_judged_as_before(self):
        """Only the analyses are told apart: nothing that was heavy for the word of a suite is light now."""
        self.assertEqual('tests', self.kind("for line in open('log'):\n    if 'pytest' in line:\n        print(line)\n"))

    @unittest.expectedFailure  # a false stop costs a retry; letting a real suite through costs more (places-from-memory, GAPS)
    def test_a_python_script_that_searches_for_the_name_of_a_suite_is_not_one(self):
        self.assertIsNone(self.kind("for line in open('log'):\n    if 'pytest' in line:\n        print(line)\n"))

    def test_what_it_sends_to_heavy_job_is_covered(self):
        self.assertIsNone(self.kind("import subprocess\nsubprocess.run(['heavy-job', 'run', '--kind', 'lint', '--', 'phpstan', 'analyse'])\n"))

    def test_the_text_of_another_language_is_not_shell_either(self):
        self.assertIsNone(self.kind("<?php\nreturn [\n    'phpstan' => 'analyse',\n];\n", 'config.php', 'php {}'))
        self.assertIsNone(self.kind("switch (x) {\n  case 1: return\n  'phpstan' + y\n}\n", 'tool.js', 'node {}'))
        self.assertEqual('lint', self.kind('vendor/bin/phpstan analyse\n', 'checks.sh', 'bash {}'), 'a shell one still is')


class CostTest(unittest.TestCase):
    def setUp(self):
        self.classifier = load_module().classifier

    def looks(self, judge, *args):
        with mock.patch.object(self.classifier, '_look_for_analyses', wraps=self.classifier._look_for_analyses) as again:
            judge(*args)
        return again.call_count

    def test_a_text_that_names_no_analysis_is_looked_at_once(self):
        judge = self.classifier.classify_outside_semaphore
        self.assertEqual(0, self.looks(judge, 'cd api && ls; docker run --rm x sh -c "ls"'))
        self.assertEqual(0, self.looks(self.classifier.classify_argv, ['bash', '-c', 'ls']))
        self.assertEqual(1, self.looks(judge, 'docker run --rm x sh -c "grep phpstan log"'))
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'checks.sh').write_text('vendor/bin/phpstan analyse\n')
            self.assertEqual(1, self.looks(judge, f'bash {folder}/checks.sh'), 'named in a script')
        self.assertEqual(0, self.looks(judge, 'ls'), 'and not remembered for the next one')

    def test_the_second_look_does_not_split_the_text_again(self):
        line = 'echo phpstan; ' * 50
        with mock.patch.object(self.classifier.shlex, 'shlex', wraps=self.classifier.shlex.shlex) as split:
            self.classifier.classify_outside_semaphore(line)
        self.assertEqual(1, split.call_count)


if __name__ == '__main__':
    unittest.main()
