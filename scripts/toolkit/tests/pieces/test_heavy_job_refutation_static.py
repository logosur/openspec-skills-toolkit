"""Refutation of «a static analysis is heavy however it is launched, takes the rest lane and waits there only while the processor is
full; everything else is as before»: the classifier, the hook, the pre-check of cloud-tests and real `heavy-job` processes that only
sleep, over a private state folder.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_refutation_static -v   (from the repository root)
The cases with both programs need the commit of `BEFORE` in the repository (REFUTE_BEFORE=<folder> names it unpacked).
"""
import io
import os
import subprocess
import sys
import tarfile
import time
import unittest

import scripts.toolkit.tests  # noqa: F401
from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_cloud_tests as cloud
from scripts.toolkit.tests.pieces import test_heavy_job_io as harness
from scripts.toolkit.tests.pieces.test_heavy_job import load_module
from scripts.toolkit.tests.pieces.test_heavy_job_gate import GateHelpers

HJ = load_module()
BEFORE = '1e680241'
ANALYSIS = 'vendor/bin/phpstan'


def kind(command, cwd=None):
    hit = HJ.classify_command(command, cwd=cwd)
    return hit[0] if hit else None


class WhatItIs(harness.IoCase):
    def test_a_mention_is_not_a_run(self):
        for command in ('grep -rn phpstan .', 'cat phpstan.neon', 'composer require --dev phpstan/phpstan', 'git diff -- phpstan.neon',
                        'git commit -m "run phpstan analyse over src"', "git log --grep 'vendor/bin/phpstan analyse'", 'make -n phpstan',
                        'echo vendor/bin/phpstan analyse', 'ls vendor/bin/phpstan', 'pgrep -f "phpstan analyse"',
                        'docker pull phpstan/phpstan', 'docker build -t phpstan .', 'composer why phpstan/phpstan'):
            with self.subTest(command):
                self.assertIsNone(kind(command))

    @unittest.expectedFailure  # refused, and told to wait for the processor: light in 1e680241
    def test_what_analyses_nothing_or_a_single_file_is_not_held(self):
        wrong = [c for c in ('make phpstan-install', 'make psalm-install', 'composer phpstan --help', './tools/install.sh psalm',
                             'vendor/bin/phpstan analyse -b b.neon src/Foo.php') if kind(c)]
        self.assertEqual([], wrong)

    @unittest.expectedFailure  # not seen: also in 1e680241, which saw none
    def test_however_it_is_launched(self):
        self.script('stan.sh', 'vendor/bin/phpstan analyse src')
        missed = [c for c in ('vendor/bin/psalm --threads 16', 'symfony php vendor/bin/phpstan analyse', 'symfony composer phpstan',
                              'ddev php vendor/bin/phpstan analyse', 'bash stan.sh') if kind(c, self.work) != 'lint']
        self.assertEqual([], missed)

    @unittest.expectedFailure  # «lint» for all: 1e680241 says tests, e2e, ml, render
    def test_what_goes_with_it_decides(self):
        wrong = {c: k for c, k, was in ((c, kind(c), was) for c, was in (
            ('vendor/bin/phpstan analyse && vendor/bin/phpunit', 'tests'), ('composer phpstan; npx playwright test', 'e2e'),
            ('composer phpstan && whisper talk.mp3 --model large-v3', 'ml'))) if k != was}
        self.assertEqual({}, wrong)

    def test_a_suite_beside_it_keeps_the_lane_of_the_tests(self):
        for command in ('composer phpstan && vendor/bin/phpunit', 'make test phpstan', 'vendor/bin/phpunit; make phpstan',
                        'docker run --rm -v $PWD:/app phpstan/phpstan analyse && vendor/bin/phpunit'):
            for said in (None, 'lint', 'typecheck'):
                with self.subTest(command, said=said):
                    self.assertEqual('cpu', HJ.pool_for(['bash', '-c', command], said)[0])

    @unittest.expectedFailure  # the rest lane: 1e680241 sends it to the lane of the tests
    def test_a_suite_beside_it_in_a_container_keeps_the_lane_of_the_tests(self):
        command = 'docker run --rm -v $PWD:/app php:8.3 sh -c "vendor/bin/phpstan analyse && vendor/bin/phpunit"'
        self.assertEqual('cpu', HJ.pool_for(['bash', '-c', command], None)[0])


class TheHook(GateHelpers, unittest.TestCase):
    @unittest.expectedFailure  # «--kind lint … no compila apps ni corre tests»: 1e680241 says --kind e2e
    def test_an_e2e_suite_after_the_analysis_is_named_as_such(self):
        self.assertIn('--kind e2e', self.assert_denied(self.bash('composer phpstan; npx playwright test')))


class Queue(harness.IoCase):
    """Two places for the tests and four for the rest; the pressure of the processor is a file. The escape opens after 6 s."""
    AFTER = 6.0

    def setUp(self):
        super().setUp()
        self.cpu_file = os.path.join(self.tmp, 'cpu.pressure')
        self.env.update(HEAVY_JOB_CPU_PRESSURE=self.cpu_file, HEAVY_JOB_SLOTS='2', HEAVY_JOB_LIGHT_SLOTS='4')
        self.config_piece(admission_cpu_some_max_pct=50, admission_cpu_escape_after_min=self.AFTER / 60)
        self.set_cpu(90)
        os.makedirs(os.path.join(self.work, 'vendor/bin'))
        self.script(ANALYSIS)
        self.script('suite.sh')
        self.programs = {'new': harness.SCRIPT}

    def set_cpu(self, some):
        with open(self.cpu_file, 'w') as handle:
            handle.write(harness.psi(0.0, some))

    def before(self):
        folder = os.environ.get('REFUTE_BEFORE')
        if not folder:
            folder = os.path.join(self.tmp, 'before')
            done = subprocess.run(['git', '-C', str(REPO_ROOT), 'archive', BEFORE, 'global/scripts'], capture_output=True)
            if done.returncode:
                self.skipTest(f'{BEFORE} is not here')
            with tarfile.open(fileobj=io.BytesIO(done.stdout)) as tar:
                tar.extractall(folder, filter='data')
        self.programs['old'] = os.path.join(folder, 'global/scripts/heavy-job')

    def put(self, label, *cmd, kind='lint', program='new', **env):
        proc = subprocess.Popen([sys.executable, self.programs[program], 'run', '--kind', kind, '--label', label, '--', *cmd],
                                env=dict(self.env, **env), cwd=self.work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        self.procs.append(proc)
        pool = '' if kind == 'tests' else 'light'
        self.wait_for(lambda: proc.poll() is not None or 'reason' in (self.tickets(pool).get(proc.pid) or {}), label)
        return proc

    def seconds(self, proc, start, limit=40):
        try:
            self.assertEqual(0, proc.wait(limit))
        except subprocess.TimeoutExpired:
            return None
        return time.monotonic() - start

    @unittest.expectedFailure  # it runs in the short lane: 1e680241 refuses it (2), an e2e suite is never short
    def test_an_e2e_suite_after_the_analysis_does_not_take_the_short_lane(self):
        self.set_cpu(5)
        self.env.update(HEAVY_JOB_SHORT_SLOTS='1', PATH=self.work + os.pathsep + self.env['PATH'])
        self.script('npx')
        done = self.hj('run', '--short', '--label', 'x', '--', 'bash', '-c', ANALYSIS + ' analyse; npx playwright test')
        self.assertEqual(2, done.returncode, self.events('admitted'))

    @unittest.expectedFailure  # weight 1: 1e680241 gives a model two places
    def test_a_model_after_the_analysis_keeps_its_two_places(self):
        self.set_cpu(5)
        self.env['PATH'] = self.work + os.pathsep + self.env['PATH']
        self.script('whisper')
        done = self.hj('run', '--label', 'x', '--', 'bash', '-c', ANALYSIS + ' analyse && whisper talk.mp3 --model large-v3')
        self.assertEqual((0, 2), (done.returncode, len(self.events('admitted')[-1]['slots'])), done.stderr)

    def test_a_processor_full_for_ever_lets_it_in_by_the_escape(self):
        start = time.monotonic()
        took = self.seconds(self.put('analysis', './' + ANALYSIS, 'analyse'), start)
        self.assertIsNotNone(took)
        self.assertGreater(took, self.AFTER - 1)
        self.assertIs(self.events('admitted')[-1]['cpu_escape'], True)

    def test_two_of_them_and_what_is_behind(self):
        held = [self.put(f'analysis {n}', './' + ANALYSIS, 'analyse') for n in range(2)]
        for what in ('install', 'lint', 'typecheck'):
            start = time.monotonic()
            self.assertLess(self.seconds(self.put(what, './suite.sh', kind=what), start), self.AFTER - 2, what)
        self.assertEqual([None, None], [p.poll() for p in held])

    @unittest.expectedFailure  # one clock for both lanes, and each analysis that goes in sets it to zero: some 6 s more for each
    def test_they_do_not_take_the_escape_of_the_tests(self):
        """A suite that came first, and three analyses after it in the other lane. Whoever looks first takes the escape: the suite
        looks once a second here, so that the order is always the same one."""
        start = time.monotonic()
        suite = self.put('suite', './suite.sh', kind='tests', HEAVY_JOB_POLL='1')
        self.assertIsNone(suite.poll())
        for n in range(3):
            self.put(f'analysis {n}', './' + ANALYSIS, 'analyse')
        took = self.seconds(suite, start)
        self.assertIsNotNone(took)
        self.assertLess(took, self.AFTER + 4)

    def test_an_old_waiter_behind_a_new_one(self):
        self.before()
        held = self.put('analysis', './' + ANALYSIS, 'analyse')
        start = time.monotonic()
        took = self.seconds(self.put('types', './suite.sh', kind='typecheck', program='old'), start)
        self.assertIsNotNone(took)
        self.assertLess(took, self.AFTER * 2)
        del held

    def test_a_new_waiter_behind_an_old_one(self):
        self.before()
        start = time.monotonic()
        self.assertLess(self.seconds(self.put('analysis', './' + ANALYSIS, 'analyse', program='old'), start), 5)
        self.assertLess(self.seconds(self.put('types', './suite.sh', kind='typecheck'), start), 10)


class PreCheck(cloud.Base):
    def run_it(self, code):
        from unittest import mock
        repo = self.repo()
        tree = self.git('rev-parse', 'HEAD^{tree}', cwd=repo)
        path = os.path.join(self.tmp, 'heavy')
        with open(path, 'w') as handle:     # there was room: the check runs and ends with its own code
            handle.write('#!/bin/sh\nwhile [ "$1" != -- ]; do shift; done\nshift\nexec "$@"\n')
        os.chmod(path, 0o755)
        m = self.module(HEAVY_JOB_BIN=path)
        with mock.patch('sys.stdout', new_callable=io.StringIO) as out:
            try:
                m.run_preflight(m.Project(repo), {'preflight': [f'echo it broke; exit {code}']}, 'ci', {}, tree, False)
                end = 0
            except SystemExit as stop:
                end = stop.code
        return end, out.getvalue()

    def test_a_check_that_fails_stops_it(self):
        self.assertEqual(6, self.run_it(1)[0])

    @unittest.expectedFailure  # goes on: «PREFLIGHT_SKIPPED ci (no room here in 10 min)»; 1e680241 stops with 6
    def test_a_check_that_ran_and_failed_with_75_stops_it(self):
        end, said = self.run_it(75)
        self.assertEqual(6, end, said)


if __name__ == '__main__':
    unittest.main()
