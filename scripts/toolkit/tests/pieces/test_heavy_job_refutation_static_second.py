"""Second refutation of the lane of the static analyses: an escape clock for each lane, the start file of the pre-check of cloud-tests,
and the heaviest kind of a line.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_refutation_static_second -v   (from the repository root)
"""
import io
import json
import os
import stat
import tempfile
import time
import unittest
from unittest import mock

import scripts.toolkit.tests  # noqa: F401
from scripts.toolkit.tests.pieces import test_cloud_tests as cloud
from scripts.toolkit.tests.pieces import test_heavy_job_io as harness
from scripts.toolkit.tests.pieces import test_heavy_job_refutation_static as first

HJ, kind, ANALYSIS = first.HJ, first.kind, first.ANALYSIS
SUITE, REST = 'cpu-wait.json', 'cpu-wait-light.json'


class Clocks(first.Queue):
    def clock(self, name, text):
        os.makedirs(self.state, exist_ok=True)
        with open(os.path.join(self.state, name), 'w') as handle:
            handle.write(text if isinstance(text, str) else json.dumps(text))

    def both(self, program='new'):
        start = time.monotonic()
        suite = self.put('suite', './suite.sh', kind='tests', program=program)
        analysis = self.put('analysis', './' + ANALYSIS, 'analyse')
        return self.seconds(suite, start), self.seconds(analysis, start)

    def test_each_lane_opens_by_its_own(self):
        for program in ('new', 'old'):
            with self.subTest(program=program):
                if program == 'old':
                    self.before()
                for took in self.both(program):
                    self.assertIsNotNone(took)
                    self.assertGreater(took, self.AFTER - 1)
                    self.assertLess(took, self.AFTER + 4)

    def test_a_stream_of_suites_and_of_analyses(self):
        """Two of each: the second of a lane waits its own time again, and no more."""
        start = time.time()
        jobs = [self.put(f's{n}', './suite.sh', kind='tests') for n in range(2)]
        jobs += [self.put(f'a{n}', './' + ANALYSIS, 'analyse') for n in range(2)]
        self.assertNotIn(None, [self.seconds(job, time.monotonic()) for job in jobs])
        at = {e['job'].split('-')[2]: e['t'] - start for e in self.events('admitted')}
        took = [at[str(job.pid)] for job in jobs]
        self.assertTrue(all(t < 2 * self.AFTER + 5 for t in took), took)
        for pair in (took[:2], took[2:]):
            self.assertGreater(max(pair) - min(pair), self.AFTER - 2, took)

    @unittest.expectedFailure  # it runs in the short lane, exit 0: 1e680241 refuses it (2)
    def test_browsers_after_a_container_with_an_analysis_are_not_short(self):
        self.set_cpu(5)
        self.env.update(HEAVY_JOB_SHORT_SLOTS='1', PATH=self.work + os.pathsep + self.env['PATH'])
        self.script('npx')
        self.script('docker')
        line = 'docker compose run --rm api sh -c "vendor/bin/phpstan analyse && vendor/bin/phpunit" && npx playwright test'
        done = self.hj('run', '--short', '--label', 'x', '--', 'bash', '-c', line)
        self.assertEqual(2, done.returncode, (self.events('admitted'), done.stderr))

    @unittest.expectedFailure  # the command carries the path of a folder of its own, other each time: never the same job again
    def test_a_check_that_found_no_room_keeps_its_turn(self):
        """As cloud-tests asks for it twice: the second request is the same job, and gets its first stamp back."""
        self.set_cpu(5)
        self.env['HEAVY_JOB_LIGHT_SLOTS'] = '1'
        self.spawn('run', '--kind', 'lint', '--label', 'holder', '--', self.script('holder.sh', 'exec sleep 30'))
        self.slot_json(os.path.join(self.state, 'light'), kind='lint')
        for n in range(2):
            with tempfile.TemporaryDirectory(prefix='cloud-tests-preflight-') as folder:
                done = self.hj('run', '--kind', 'typecheck', '--label', 'x', '--max-wait', '1', '--', 'bash', '-c',
                               f': > {folder}/started\nnpx tsc -b')
            self.assertEqual(75, done.returncode, done.stderr)
        self.assertEqual(1, len(self.events('kept-turn')))

    def test_what_is_wrong_in_one_file_does_not_touch_the_other_lane(self):
        now = time.time()
        for wrong in ('{', '[]', '', {'since': 'x', 'last': None}, {'since': now + 9e5, 'last': now + 9e5},
                      {'since': now - 9e5, 'last': now + 9e5}):
            for name, mine, tag in ((REST, ('suite', './suite.sh'), 'tests'), (SUITE, ('analysis', './' + ANALYSIS, 'analyse'), 'lint')):
                with self.subTest(wrong=str(wrong)[:30], file=name):
                    for path in (SUITE, REST):
                        if os.path.lexists(os.path.join(self.state, path)):
                            os.unlink(os.path.join(self.state, path))
                    self.clock(name, wrong)
                    start = time.monotonic()
                    took = self.seconds(self.put(*mine, kind=tag), start)
                    self.assertIsNotNone(took)
                    self.assertGreater(took, self.AFTER - 1)
                    self.assertLess(took, self.AFTER + 4)


for name in [n for n in dir(first.Queue) if n.startswith('test_')]:
    setattr(Clocks, name, None)


class PreCheck(cloud.Base):
    """`heavy` stands for heavy-job: `ROOM=no` ends with 75 without running the command."""

    def request(self, checks, room='yes', env=None, seconds=None):
        self.checkout = repo = getattr(self, 'checkout', None) or self.repo()
        tree = self.git('rev-parse', 'HEAD^{tree}', cwd=repo)
        path = os.path.join(self.tmp, 'heavy')
        with open(path, 'w') as handle:
            handle.write('#!/bin/bash\n[ "$ROOM" = no ] && exit 75\nwhile [ "$1" != -- ]; do shift; done\nshift\n"$@" &\n'
                         'trap "kill -TERM $!" TERM\nwait $!; exit $?\n')
        os.chmod(path, 0o755)
        m = self.module(HEAVY_JOB_BIN=path)
        m.PREFLIGHT_TIMEOUT_S = seconds or m.PREFLIGHT_TIMEOUT_S
        with mock.patch.dict(os.environ, dict(env or {}, ROOM=room)), mock.patch.object(tempfile, 'tempdir', None), \
                mock.patch('sys.stdout', new_callable=io.StringIO) as out:
            try:
                m.run_preflight(m.Project(repo), {'preflight': checks}, 'ci', {}, tree, False)
                end = 0
            except SystemExit as stop:
                end = stop.code
        return end, out.getvalue()

    def test_75_with_and_without_the_file(self):
        self.assertEqual(6, self.request(['echo it broke; exit 75'])[0])
        end, said = self.request(['exit 75'], room='no')
        self.assertEqual(0, end)
        self.assertIn('PREFLIGHT_SKIPPED ci (no room here', said)

    def test_a_check_that_went_well_says_nothing_of_the_next_one(self):
        end, said = self.request(['true', 'exit 75'])
        self.assertEqual(6, end, said)

    def test_nothing_is_left_behind(self):
        folder = os.path.join(self.tmp, 'tmpdir')
        os.makedirs(folder)
        for checks, room in ((['true'], 'yes'), (['exit 75'], 'yes'), (['exit 75'], 'no')):
            self.request(checks, room, {'TMPDIR': folder})
        self.assertEqual([], os.listdir(folder))

    def test_a_check_that_dies_or_takes_too_long(self):
        self.assertEqual(6, self.request(['kill -9 $$'])[0])
        end, said = self.request(['echo started; sleep 30'], seconds=1)
        self.assertEqual(6, end)
        self.assertIn('exit=124', said)

    def test_the_command_runs_as_it_was_written(self):
        for check in ("set -e\nfalse || true\ntest -n \"$PWD\"", "# a remark\ntrue", "if true; then\n  true\nfi", "! false",
                      "cat <<X > /dev/null\n'\"\nX"):
            with self.subTest(check):
                self.assertEqual((0, ''), self.request([check]))

    @unittest.expectedFailure  # «PREFLIGHT_SKIPPED ci (no room here in 10 min)»: 1e680241 stops with 6
    def test_a_folder_that_cannot_be_written(self):
        """TMPDIR is there when the folder is made and refuses the file, as with no space left: a real 75 is a failure."""
        folder = os.path.join(self.tmp, 'shut')
        os.makedirs(folder)
        real = tempfile.TemporaryDirectory

        class Shut(real):
            def __enter__(inner):
                name = super().__enter__()
                if 'preflight' in os.path.basename(name):
                    os.chmod(name, stat.S_IRUSR | stat.S_IXUSR)
                return name
        with mock.patch.object(tempfile, 'TemporaryDirectory', Shut):
            end, said = self.request(['echo it broke; exit 75'], env={'TMPDIR': folder})
        self.assertEqual(6, end, said)

    def test_a_tmpdir_that_is_not_there(self):
        self.assertEqual(6, self.request(['exit 1'], env={'TMPDIR': os.path.join(self.tmp, 'gone')})[0])
        self.assertEqual((0, ''), self.request(['true'], env={'TMPDIR': os.path.join(self.tmp, 'gone')}))


class Heaviest(harness.IoCase):
    ANALYSES = ('vendor/bin/phpstan analyse', 'composer phpstan', 'make stan', 'symfony composer phpstan', 'ddev composer phpstan',
                'docker run --rm phpstan/phpstan analyse src')
    OTHERS = (('npx playwright test', 'e2e'), ('whisper a.mp3 --model large-v3', 'ml'), ('make video', 'render'),
              ('./gradlew assembleDebug', 'app-build'), ('npm ci', 'install'), ('vendor/bin/phpunit', 'tests'), ('make smoke', 'gate'))

    def test_before_after_and_nested(self):
        for analysis in self.ANALYSES:
            for other, want in self.OTHERS:
                for line in (f'{analysis} && {other}', f'{other}; {analysis}', f'bash -c "{analysis}; {other}"', f'({analysis}) && {other}',
                             f'for x in 1; do {analysis}; {other}; done', f'docker run --rm php sh -c "{analysis} && {other}"',
                             f'ddev exec "{analysis} && {other}"', f'{analysis}\n{other}'):
                    with self.subTest(line):
                        self.assertEqual(want, kind(line))
                        for said in (None, 'lint'):
                            self.assertIn(HJ.pool_for(['bash', '-c', line], said)[0], ('light', 'cpu') if want == 'install' else ('cpu',))

    @unittest.expectedFailure  # «tests», and so the short lane, or one place: 1e680241 says e2e and ml
    def test_what_goes_with_it_in_the_container_does_not_hide_what_comes_after(self):
        inside = 'docker compose run --rm api sh -c "vendor/bin/phpstan analyse && vendor/bin/phpunit"'
        self.assertEqual(['e2e', 'ml'], [kind(f'{inside} && npx playwright test'), kind(f'{inside} && whisper a.mp3 --model large-v3')])

    def test_honest_work(self):
        wrong = [c for c in ('composer phpstan -- --version', 'vendor/bin/phpstan analyse --generate-baseline=b.neon src/Foo.php',
                             'vendor/bin/phpstan analyse -l max src/Foo.php', 'ddev php -v', 'symfony php bin/console cache:clear',
                             'symfony composer require phpstan/phpstan', 'docker run --rm phpstan/phpstan analyse src/A.php',
                             'docker compose logs phpstan', 'vendor/bin/psalm-plugin enable x') if kind(c)]
        self.assertEqual([], wrong)

    @unittest.expectedFailure  # refused: light in 1e680241
    def test_a_name_or_an_argument_that_only_mentions_it(self):
        wrong = [c for c in ('make phpstan-docs', 'make phpstan-update', 'make help phpstan', './docs.sh psalm', './tools/update.sh phpstan',
                             './notify.sh phpstan failed', 'docker compose run --rm phpstan sh', 'vendor/bin/psalm --language-server')
                 if kind(c)]
        self.assertEqual([], wrong)


if __name__ == '__main__':
    unittest.main()
