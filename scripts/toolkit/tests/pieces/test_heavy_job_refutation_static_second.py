"""Second refutation of the lane of the static analyses: an escape clock for each lane, the start file of the pre-check of cloud-tests,
and the heaviest kind of a line.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_refutation_static_second -v   (from the repository root)
"""
import io
import json
import os
import stat
import subprocess
import tempfile
import time
import types
import unittest
from unittest import mock

import scripts.toolkit.tests  # noqa: F401
from scripts.toolkit.paths import REPO_ROOT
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

    def test_browsers_after_a_container_with_an_analysis_are_not_short(self):
        self.set_cpu(5)
        self.env.update(HEAVY_JOB_SHORT_SLOTS='1', PATH=self.work + os.pathsep + self.env['PATH'])
        self.script('npx')
        self.script('docker')
        line = 'docker compose run --rm api sh -c "vendor/bin/phpstan analyse && vendor/bin/phpunit" && npx playwright test'
        done = self.hj('run', '--short', '--label', 'x', '--', 'bash', '-c', line)
        self.assertEqual(2, done.returncode, (self.events('admitted'), done.stderr))

    def test_a_check_that_found_no_room_keeps_its_turn(self):
        """As cloud-tests asks for it twice: the second request is the same job, and gets its first stamp back."""
        self.set_cpu(5)
        self.env['HEAVY_JOB_LIGHT_SLOTS'] = '1'
        self.spawn('run', '--kind', 'lint', '--label', 'holder', '--', self.script('holder.sh', 'exec sleep 30'))
        self.slot_json(os.path.join(self.state, 'light'), kind='lint')
        m = cloud.load_module()
        m.PREFLIGHT_MAX_WAIT_S = 1
        for n in range(2):
            done = self.hj(*m.preflight_argv('ci', 'npx tsc -b')[1:])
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

    def test_what_goes_with_it_in_the_container_does_not_hide_what_comes_after(self):
        inside = 'docker compose run --rm api sh -c "vendor/bin/phpstan analyse && vendor/bin/phpunit"'
        self.assertEqual(['e2e', 'ml'], [kind(f'{inside} && npx playwright test'), kind(f'{inside} && whisper a.mp3 --model large-v3')])

    def test_honest_work(self):
        wrong = [c for c in ('composer phpstan -- --version', 'vendor/bin/phpstan analyse --generate-baseline=b.neon src/Foo.php',
                             'vendor/bin/phpstan analyse -l max src/Foo.php', 'ddev php -v', 'symfony php bin/console cache:clear',
                             'symfony composer require phpstan/phpstan', 'docker run --rm phpstan/phpstan analyse src/A.php',
                             'docker compose logs phpstan', 'vendor/bin/psalm-plugin enable x') if kind(c)]
        self.assertEqual([], wrong)

    @unittest.expectedFailure  # refused: light in 1e680241 (places-from-memory, GAPS)
    def test_a_name_or_an_argument_that_only_mentions_it(self):
        wrong = [c for c in ('make phpstan-docs', 'make phpstan-update', 'make help phpstan', './docs.sh psalm', './tools/update.sh phpstan',
                             './notify.sh phpstan failed', 'docker compose run --rm phpstan sh', 'vendor/bin/psalm --language-server')
                 if kind(c)]
        self.assertEqual([], wrong)


class NothingBelowWhatItWas(unittest.TestCase):
    """Every analysis with every other command, in every shape of a line: the classifier of `BEFORE`, which knows nothing of
    analyses, says the least that each line is."""
    ANALYSES = Heaviest.ANALYSES + (
        'vendor/bin/psalm --threads 16', 'bash -c "vendor/bin/phpstan analyse"', 'docker exec api vendor/bin/phpstan analyse',
        'docker compose run --rm api vendor/bin/phpstan analyse', 'docker run --rm api sh -c "composer phpstan && npx tsc -b"',
        'docker run --rm api sh -c "vendor/bin/phpstan analyse && vendor/bin/phpunit"')
    HEAVY = Heaviest.OTHERS + (
        ('whisper a.mp3 && npx playwright test', 'ml'), ('pytest', 'tests'), ('npx vitest run', 'tests'), ('ddev e2e', 'e2e'),
        ('maestro test flows/', 'e2e'), ('docker compose exec api vendor/bin/phpunit', 'tests'), ('ffmpeg -i a.mov b.mp4', 'render'),
        ('docker run --rm mcr.microsoft.com/playwright npx playwright test', 'e2e'), ('emulator -avd pixel', 'emulator'))
    LIGHT = ('npx tsc -b', 'echo done', './unknown.sh', 'vendor/bin/phpunit tests/ATest.php', 'docker run --rm api vendor/bin/phpunit')
    SHAPES = ('{a} && {o}', '{o} && {a}', '{a}; {o}', '{o}; {a}', '{a} || {o}', '{a} | tee x; {o}', '{a}\n{o}', '({a}) && {o}', '({a}; {o})',
              'for x in 1; do {a}; {o}; done', 'if {a}; then {o}; fi', 'timeout 60 {a} && nohup {o}', 'cd api && {a} && cd .. && {o}',
              'X=1 {a} && X=2 {o}', '{a} && {a} && {o}', '{a} && {o} && {a}', '{a} 2>&1; code=$?; {o}; exit $code')
    KINDS = (None, 'lint', 'typecheck', 'tests', 'gate')

    def old(self):
        done = subprocess.run(['git', '-C', str(REPO_ROOT), 'show', f'{first.BEFORE}:global/scripts/lib/heavy_job_classifier.py'],
                              capture_output=True, text=True)
        if done.returncode:
            self.skipTest(f'{first.BEFORE} is not here')
        module = types.ModuleType('classifier_before')
        exec(compile(done.stdout, 'classifier_before', 'exec'), module.__dict__)
        return module

    def lines(self, others):
        for analysis in self.ANALYSES:
            for other in others:
                for shape in self.SHAPES:
                    yield analysis, other, shape.format(a=analysis, o=other)

    def test_beside_it_nothing_heavy_loses_its_kind_or_its_group(self):
        old, wrong, seen = self.old(), [], 0
        for _, other, line in self.lines([command for command, _ in self.HEAVY] + list(self.LIGHT)):
            argv = ['bash', '-c', line]
            was, now = old.classify_command(line), HJ.classify_command(line)
            if was and now != was:
                wrong.append((line, was, now))
            for said in self.KINDS:
                seen += 1
                before, after = old.pool_for(argv, said)[0], HJ.pool_for(argv, said)[0]
                if before == 'cpu' and after != 'cpu' and other not in ('npm ci', 'npx tsc -b', 'echo done'):
                    wrong.append((line, said, before, after))
        self.assertEqual([], wrong[:5])
        self.assertGreater(seen, 15000)

    def test_the_analysis_adds_only_its_own(self):
        """Without the old program: with `true` in place of the analysis the line says the same, or said nothing."""
        wrong = []
        for analysis, other, line in self.lines([command for command, _ in self.HEAVY] + list(self.LIGHT)):
            alone, now = kind(line.replace(analysis, 'true')), kind(line)
            if now != (alone or ('tests' if 'phpunit"' in analysis else 'lint')):
                wrong.append((line, alone, now))
        self.assertEqual([], wrong[:5])

    def test_containers_inside_containers_end_soon(self):
        start = time.monotonic()
        for end, want in (('vendor/bin/phpstan analyse', 'lint'), ('true', None)):
            self.assertEqual(want, kind('docker run --rm a ' * 30 + end))
        self.assertLess(time.monotonic() - start, 2)


if __name__ == '__main__':
    unittest.main()
