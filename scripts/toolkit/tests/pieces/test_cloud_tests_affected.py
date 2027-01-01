"""Tests of the affected-tests selection of global/scripts/cloud-tests (2026-12-11: only the tests a change reaches run;
the full suite only when the selector escalates, on a declared branch, in publish-first mode or with a reason).

The selector runs in-process on throwaway repositories with a local bare `origin`; the request path uses the fake
`claude` of the request tests (nothing reaches the network); the local gate runs `local-guard` and `heavy-job` as
subprocesses. Every environment is the sandbox of test_cloud_tests.Base.
"""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import time
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_cloud_tests import HEAVY_JOB, Base, BuildBase

RECIPE = {
    'suites': {'full': {'command': 'make full', 'timeout_min': 40,
                        'local_commands': ['bash run-all.sh', 'bash try.sh']},
               'other': {'command': 'make other'}},
    'affected': {
        'full_suite': 'full', 'base': 'origin/main', 'setup': 'make setup',
        'tests': ['tests/**/test_*.py'], 'run': 'python3 -m unittest {tests}',
        'always': ['make lint'],
        'full_on': ['lib/shared/**'],
        'map': [
            {'paths': ['bin/*'], 'tests': ['tests/test_{stem_}.py', 'tests/test_{stem_}_*.py'],
             'commands': ['probe {name}']},
            {'paths': ['pkg/core/**'], 'as': ['bin/core-tool']},
            {'paths': ['examples/**'], 'commands': ['bash try.sh']},
        ],
        'none': ['docs/**', '*.md'],
    },
}
FILES = {
    'bin/foo-bar': 'foo\n', 'bin/core-tool': 'core\n', 'pkg/core/mod.py': 'x = 1\n', 'lib/shared/util.py': 'u = 1\n',
    'src/other.c': 'int x;\n', 'docs/guide.md': 'guide\n', 'README.md': 'readme\n', 'conf/helper.cfg': 'k=v\n',
    'examples/demo.txt': 'demo\n', 'run-all.sh': 'touch "${RAN_MARKER:-/dev/null}"\n',
    'tests/test_foo_bar.py': '# foo-bar\n', 'tests/test_foo_bar_extra.py': '# more foo-bar\n',
    'tests/test_core_tool.py': '# core tool\n', 'tests/test_base.py': '# helpers\n',
    'tests/test_child.py': 'from tests import test_base\n',
    'tests/test_mentions.py': "GUIDE = 'docs/guide.md'\nCFG = 'helper.cfg'\n",
    'tests/test_unrelated.py': '# nothing\n',
}


class AffectedRepo(Base):
    """A project on `main`, pushed to a local bare origin (so origin/main exists), with the recipe above."""

    def setUp(self):
        super().setUp()
        self.origin = os.path.join(self.tmp, 'origin.git')
        subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', self.origin], env=self.env, check=True)
        files = dict(FILES, **{'.claude/cloud-tests.json': json.dumps(RECIPE)})
        self.proj = self.repo(remote=self.origin, files=files)
        self.git('push', '-q', '-u', 'origin', 'main', cwd=self.proj)
        self.m = self.module()

    def change(self, files=None, delete=(), branch='feat', commit=True, push=False):
        if branch and self.git('rev-parse', '--abbrev-ref', 'HEAD', cwd=self.proj) != branch:
            self.git('checkout', '-q', '-b', branch, cwd=self.proj)
        for rel, text in (files or {}).items():
            full = os.path.join(self.proj, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, 'a') as f:
                f.write(text)
        for rel in delete:
            self.git('rm', '-q', rel, cwd=self.proj)
        if commit:
            self.git('add', '-A', cwd=self.proj)
            self.git('commit', '-qm', 'change', cwd=self.proj)
        if push:
            self.git('push', '-q', '-u', 'origin', 'HEAD', cwd=self.proj)
        return self.git('rev-parse', 'HEAD', cwd=self.proj)

    def select(self, sha='HEAD', recipe=None, base=None):
        sha = None if sha is None else self.git('rev-parse', sha, cwd=self.proj)
        return self.m.select_affected(self.proj, recipe or RECIPE, sha, base)


class TestSelector(AffectedRepo):
    def test_a_piece_runs_its_own_test_modules_its_commands_and_the_always_ones(self):
        self.change({'bin/foo-bar': 'more\n'})
        sel = self.select()
        self.assertEqual(sel['scope'], 'affected', sel['reasons'])
        self.assertEqual(sel['tests'], ['tests/test_foo_bar.py', 'tests/test_foo_bar_extra.py'])
        self.assertEqual(sel['steps'], ['python3 -m unittest tests/test_foo_bar.py tests/test_foo_bar_extra.py',
                                        'probe foo-bar', 'make lint'])
        self.assertEqual(sel['base'], 'origin/main')
        self.assertTrue(sel['command'].startswith('(\nmake setup\n) || exit 97\nfailed=0\n'), sel['command'])
        for step in sel['steps']:
            self.assertIn(f'(\n{step}\n) || {{ failed=$((failed + 1));', sel['command'])
        self.assertTrue(sel['command'].endswith('[ "$failed" -eq 0 ]'))

    def test_the_command_runs_every_step_and_fails_when_one_failed(self):
        cmd = self.m.affected_command('true', ['false', 'echo second'])
        r = subprocess.run(['bash', '-c', cmd], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn('second', r.stdout)
        self.assertIn('affected: steps=2 failed=1', r.stdout)
        r = subprocess.run(['bash', '-c', self.m.affected_command('exit 3', ['echo never'])], capture_output=True,
                           text=True)
        self.assertEqual((r.returncode, r.stdout), (97, ''))
        self.assertEqual(subprocess.run(['bash', '-c', self.m.affected_command(None, ['true'])]).returncode, 0)

    def test_recipe_commands_keep_their_shell_syntax_and_odd_file_names_stay_one_word(self):
        out = os.path.join(self.tmp, 'out')
        steps = [f"echo \"${{UNSET_X:-dflt}}\" >> {out} # a trailing comment",
                 f"awk 'BEGIN {{ print \"it'\\''s\" }}' >> {out}",
                 self.m.fill(f'printf "%s|" {{path}} {{name}} >> {out}', "odd dir/it's here.txt", quote=True)]
        r = subprocess.run(['bash', '-c', self.m.affected_command('true # setup comment', steps)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('affected: steps=3 failed=0', r.stdout)
        with open(out) as f:
            self.assertEqual(f.read(), "dflt\nit's\nodd dir/it's here.txt|it's here.txt|")
        self.assertEqual(self.m.fill('t/test_{stem_}.py', 'bin/a-b.c'), 't/test_a_b.py')

    def test_an_as_path_is_mapped_like_the_file_it_stands_for(self):
        self.change({'pkg/core/mod.py': 'y = 2\n'})
        sel = self.select()
        self.assertEqual(sel['scope'], 'affected', sel['reasons'])
        self.assertEqual(sel['tests'], ['tests/test_core_tool.py'])
        self.assertIn('probe core-tool', sel['steps'])
        self.assertIn('map[1] as bin/core-tool', sel['files']['pkg/core/mod.py'])

    def test_a_test_that_names_the_path_or_a_unique_file_name_is_affected(self):
        self.change({'docs/guide.md': 'more\n'})
        self.assertEqual(self.select()['tests'], ['tests/test_mentions.py'])
        self.change({'conf/helper.cfg': 'z=1\n'}, branch='feat2')
        sel = self.select()
        self.assertEqual(sel['scope'], 'affected', sel['reasons'])
        self.assertEqual(sel['tests'], ['tests/test_mentions.py'])

    def test_a_change_that_only_needs_the_always_commands(self):
        self.change({'README.md': 'more\n'})
        sel = self.select()
        self.assertEqual((sel['scope'], sel['tests'], sel['steps']), ('affected', [], ['make lint']))
        self.assertEqual(sel['files']['README.md'], ['none: only the always-run commands'])

    def test_a_changed_test_runs_itself_and_the_tests_that_import_it(self):
        self.change({'tests/test_base.py': '# changed helpers\n'})
        self.assertEqual(self.select()['tests'], ['tests/test_base.py', 'tests/test_child.py'])

    def test_a_deleted_test_does_not_run(self):
        self.change(delete=['tests/test_unrelated.py'])
        sel = self.select()
        self.assertEqual((sel['scope'], sel['tests']), ('affected', []))
        self.assertEqual(sel['files']['tests/test_unrelated.py'], ['deleted test file'])

    def test_shared_infrastructure_escalates_to_the_full_suite(self):
        self.change({'lib/shared/util.py': 'v = 2\n', 'bin/foo-bar': 'x\n'})
        sel = self.select()
        self.assertEqual((sel['scope'], sel['steps'], sel['command']), ('full', [], None))
        self.assertIn('lib/shared/util.py is shared infrastructure (lib/shared/**)', sel['reasons'])

    def test_an_unmapped_file_escalates_and_is_named(self):
        self.change({'src/other.c': 'int y;\n', 'src/new.c': 'int z;\n'})
        sel = self.select()
        self.assertEqual(sel['scope'], 'full')
        self.assertEqual(sel['reasons'], ['no test is mapped to src/new.c, src/other.c'])
        self.assertEqual(sel['files']['src/other.c'], ['UNMAPPED'])

    def test_a_rename_maps_both_sides(self):
        self.change(commit=False)
        self.git('mv', 'bin/foo-bar', 'src/foo-bar', cwd=self.proj)
        self.git('commit', '-qm', 'move', cwd=self.proj)
        sel = self.select()
        self.assertEqual(sel['scope'], 'full')
        self.assertIn('bin/foo-bar', sel['files'])
        self.assertIn('no test is mapped to src/foo-bar', sel['reasons'])

    def test_too_many_test_files_escalate(self):
        recipe = json.loads(json.dumps(RECIPE))
        recipe['affected']['max_tests'] = 1
        self.change({'bin/foo-bar': 'more\n'})
        sel = self.select(recipe=recipe)
        self.assertEqual(sel['scope'], 'full')
        self.assertIn('more than max_tests (1)', sel['reasons'][0])
        self.assertEqual(len(sel['tests']), 2)

    def test_a_recipe_without_a_map_or_with_a_broken_one_means_the_full_suite(self):
        self.change({'bin/foo-bar': 'more\n'})
        self.assertEqual(self.select(recipe={'suites': RECIPE['suites']})['reasons'],
                         ['the recipe declares no `affected` map'])
        for broken, why in ((dict(RECIPE['affected'], run='make test'), '{tests}'),
                            (dict(RECIPE['affected'], map=[{'tests': ['x']}]), 'map[0]'),
                            (dict(RECIPE['affected'], full_suite='nope'), 'full_suite'),
                            (dict(RECIPE['affected'], tests=[]), 'tests'),
                            (dict(RECIPE['affected'], surprise=1), 'unknown key')):
            sel = self.select(recipe={'suites': RECIPE['suites'], 'affected': broken})
            self.assertEqual(sel['scope'], 'full')
            self.assertIn(why, sel['reasons'][0])

    def test_base_resolution(self):
        self.change({'bin/foo-bar': 'more\n'})
        self.change({'docs/guide.md': 'next\n'})
        self.assertEqual(len(self.select()['files']), 2)                     # merge-base with origin/main
        self.assertEqual(list(self.select(base='HEAD^')['files']), ['docs/guide.md'])
        sel = self.select(base='origin/nope')
        self.assertEqual(sel['scope'], 'full')
        self.assertIn('base origin/nope not found here', sel['reasons'][0])
        default = json.loads(json.dumps(RECIPE))
        del default['affected']['base']                                     # origin/HEAD, origin/main, origin/master
        self.assertEqual(self.select(recipe=default)['base'], 'origin/main')

    def test_on_the_base_branch_the_last_commit_is_the_change(self):
        self.git('checkout', '-q', 'main', cwd=self.proj)
        self.change({'docs/guide.md': 'merged\n'}, branch=None, push=True)
        sel = self.select()
        self.assertEqual(list(sel['files']), ['docs/guide.md'])
        self.assertIn('is already on origin/main: its last commit is the change', sel['note'])

    def test_the_working_tree_counts_uncommitted_and_untracked_files(self):
        self.change({'bin/foo-bar': 'staged later\n', 'notes/new.txt': 'untracked\n'}, branch=None, commit=False)
        sel = self.select(sha=None)
        self.assertEqual(sorted(sel['files']), ['bin/foo-bar', 'notes/new.txt'])
        self.assertIn('the uncommitted files are the change', sel['note'])
        self.assertIn('no test is mapped to notes/new.txt', sel['reasons'])

    def test_the_command_line(self):
        self.change({'bin/foo-bar': 'more\n'})
        r = self.cli('affected', cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        lines = r.stdout.splitlines()
        self.assertTrue(lines[0].startswith('AFFECTED tests=2 steps=3 files=1 base=origin/main@'), lines[0])
        self.assertIn('TEST tests/test_foo_bar.py', lines)
        self.assertIn('RUN make lint', lines)
        data = json.loads(self.cli('affected', '--json', cwd=self.proj).stdout)
        self.assertEqual((data['scope'], data['tests']), ('affected', ['tests/test_foo_bar.py',
                                                                       'tests/test_foo_bar_extra.py']))
        self.change({'lib/shared/util.py': 'w\n'})
        self.assertTrue(self.cli('affected', cwd=self.proj).stdout.startswith('FULL suite=full why="lib/shared/'))
        r = self.cli('affected', cwd=self.mkdir('plain'))
        self.assertEqual((r.returncode, r.stdout.strip()), (3, 'LOCAL not a git repository'))
        self.assertEqual(self.cli('affected', '--worktree', '--ref', 'HEAD', cwd=self.proj).returncode, 2)


class RequestBase(BuildBase):
    """The request path with a recipe that declares `affected`, on a pushed feature branch."""

    def setUp(self):
        super().setUp()
        self.push_recipe(RECIPE)
        for rel, text in FILES.items():
            full = os.path.join(self.proj, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, 'w') as f:
                f.write(text)
        self.git('add', '-A', cwd=self.proj)
        self.git('commit', '-qm', 'files', cwd=self.proj)
        self.git('push', '-q', 'origin', 'main', cwd=self.proj)
        self.git('fetch', '-q', 'origin', cwd=self.proj)
        self.git('checkout', '-q', '-b', 'feat', cwd=self.proj)

    def commit_and_push(self, files):
        for rel, text in files.items():
            with open(os.path.join(self.proj, rel), 'a') as f:
                f.write(text)
        self.git('add', '-A', cwd=self.proj)
        self.git('commit', '-qm', 'feature', cwd=self.proj)
        self.git('push', '-q', '-u', 'origin', 'feat', cwd=self.proj)

    def request(self, *args, env=None):
        return self.cli('request', *args, '--skip-preflight', cwd=self.proj, env=env)

    def entry(self, rid):
        return self.read_ledger()['runs'][rid]

    @staticmethod
    def rid_of(stdout, word='SENT'):
        line = [l for l in stdout.splitlines() if l.startswith(word + ' ')]
        assert line, stdout
        return line[0].split()[1]


class TestRequest(RequestBase):
    def test_affected_sends_only_the_selected_tests(self):
        self.commit_and_push({'bin/foo-bar': 'more\n'})
        r = self.request('--affected')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith('AFFECTED tests=2 steps=3 files=1 base=origin/main@'), r.stdout)
        rid = self.rid_of(r.stdout)
        self.assertIn('suite=affected', r.stdout)
        sent = self.requests()[-1]
        self.assertEqual((sent['run'], sent['suite']), (rid, 'affected'))
        self.assertIn('python3 -m unittest tests/test_foo_bar.py tests/test_foo_bar_extra.py', sent['command'])
        self.assertNotIn('make full', sent['command'])
        e = self.entry(rid)
        self.assertEqual(e['scope'], 'affected')
        self.assertEqual(e['selection']['tests'], ['tests/test_foo_bar.py', 'tests/test_foo_bar_extra.py'])
        self.assertIn('make lint', e['local_match'])
        self.assertIn('scope=affected tests=2', self.cli('status', cwd=self.proj).stdout)
        again = self.request('--affected')
        self.assertIn(f'WAIT {rid}', again.stdout)       # same tree, same selection: the run in flight is waited for

    def test_the_full_suite_on_a_narrow_change_is_redirected(self):
        self.commit_and_push({'bin/foo-bar': 'more\n'})
        r = self.request('--suite', 'full')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith('REDIRECTED full -> affected: this change reaches 2 test file(s)'), r.stdout)
        self.assertIn('--why', r.stdout.splitlines()[0])
        self.assertEqual(self.entry(self.rid_of(r.stdout))['suite'], 'affected')
        self.assertEqual(self.requests()[-1]['suite'], 'affected')

    def test_the_full_suite_runs_with_a_reason_and_never_reuses_an_affected_green(self):
        self.commit_and_push({'bin/foo-bar': 'more\n'})
        rid = self.rid_of(self.request('--affected').stdout)
        self.publish_result(rid, self.tree())
        self.assertIn(f'DONE {rid} exit=0', self.cli('poll', cwd=self.proj).stdout)
        r = self.request('--suite', 'full', '--why', 'release 2.0')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith('FULL_ALLOWED suite=full why="reason given: release 2.0"'), r.stdout)
        self.assertNotIn('REUSE', r.stdout)
        full = [l for l in r.stdout.splitlines() if l.startswith(('SENT ', 'QUEUED '))]
        self.assertTrue(full and 'suite=full' in full[0], r.stdout)
        e = self.entry(full[0].split()[1])
        self.assertEqual((e['scope'], e['full_why']), ('full', 'reason given: release 2.0'))

    def test_the_full_suite_runs_when_the_selector_escalates(self):
        self.commit_and_push({'lib/shared/util.py': 'v\n'})
        for args in (('--suite', 'full'), ('--affected',)):
            r = self.request(*args)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue(r.stdout.startswith('FULL_NEEDED suite=full why="lib/shared/util.py is shared'), r.stdout)
            self.assertNotIn('REDIRECTED', r.stdout)
        rid = [l for l in r.stdout.splitlines() if l.startswith(('SENT ', 'QUEUED ', 'WAIT '))][0].split()[1]
        self.assertEqual(self.entry(rid)['suite'], 'full')
        self.assertTrue(self.entry(rid)['full_why'].startswith('selector: lib/shared/util.py'))

    def test_a_declared_branch_and_publish_first_allow_the_full_suite(self):
        self.commit_and_push({'bin/foo-bar': 'more\n'})
        recipe = json.loads(json.dumps(RECIPE))
        recipe['affected']['full_allowed_on'] = ['feat']
        self.push_recipe(recipe, push=False)
        self.git('push', '-q', 'origin', 'feat', cwd=self.proj)
        r = self.request('--suite', 'full')
        self.assertTrue(r.stdout.startswith('FULL_ALLOWED suite=full why="branch feat is in affected.full_allowed_on"'),
                        r.stdout)
        self.push_recipe(RECIPE, push=False)
        self.git('push', '-q', 'origin', 'feat', cwd=self.proj)
        lock = os.path.join(self.tmp, 'fake-supervisor-lock')
        with open(lock, 'w') as f:
            f.write('#!/bin/sh\n[ "$1 $2" = "mode --get" ] && echo publish-first\n')
        os.chmod(lock, 0o755)
        r = self.request('--suite', 'full', env={'CLOUD_TESTS_SUPERVISOR_LOCK': lock})
        self.assertTrue(r.stdout.startswith('FULL_ALLOWED suite=full why="publish-first mode'), r.stdout)

    def test_other_suites_and_recipes_without_a_map_are_unchanged(self):
        self.commit_and_push({'bin/foo-bar': 'more\n'})
        r = self.request('--suite', 'other')
        self.assertTrue(r.stdout.startswith('SENT '), r.stdout)
        self.assertNotIn('scope', self.entry(self.rid_of(r.stdout)))
        self.push_recipe({'suites': RECIPE['suites']}, push=False)
        self.git('push', '-q', 'origin', 'feat', cwd=self.proj)
        r = self.request('--suite', 'full')
        self.assertTrue(r.stdout.startswith(('SENT ', 'QUEUED ')), r.stdout)
        r = self.request('--affected')
        self.assertTrue(r.stdout.startswith('FULL_NEEDED suite=full why="the recipe declares no `affected` map"'),
                        r.stdout)

    def test_suite_and_affected_exclude_each_other(self):
        self.assertEqual(self.cli('request', cwd=self.proj).returncode, 2)
        self.assertEqual(self.cli('request', '--suite', 'full', '--affected', cwd=self.proj).returncode, 2)


class TestLocalGate(AffectedRepo):
    """heavy-job asks local-guard; the full suite on a narrow change is refused with 4 (heavy-job: 79)."""

    def guard(self, *argv, env=None):
        return self.cli('local-guard', '--cwd', self.proj, '--', *argv, env=env)

    def test_the_full_suite_on_a_narrow_change_is_refused(self):
        self.change({'bin/foo-bar': 'more\n'}, commit=False)
        for argv in (['make', 'full'], ['bash', 'run-all.sh'], ['bash', '-c', 'make full 2>&1 | tail -3']):
            r = self.guard(*argv)
            self.assertEqual(r.returncode, 4, (argv, r.stdout, r.stderr))
            self.assertIn('[AFFECTED_ONLY]', r.stdout)
            self.assertIn('2 fichero(s) de test', r.stdout)

    def test_what_lets_it_run(self):
        self.change({'bin/foo-bar': 'more\n'}, commit=False)
        self.assertEqual(self.guard('make', 'full', env={'CLOUD_TESTS_FULL_WHY': 'release'}).returncode, 0)
        self.assertEqual(self.guard('make', 'other').returncode, 0)        # not the full suite
        self.assertEqual(self.guard('python3', '-m', 'unittest', 'tests/test_foo_bar.py').returncode, 0)
        self.change({'examples/demo.txt': 'x\n'}, branch=None, commit=False)
        self.assertEqual(self.guard('bash', 'try.sh').returncode, 0)       # a step of the selection itself
        self.change({'lib/shared/util.py': 'w\n'}, branch=None, commit=False)
        self.assertEqual(self.guard('make', 'full').returncode, 0)         # the selector escalates

    def test_a_recipe_without_a_map_or_outside_a_repository_runs(self):
        with open(os.path.join(self.proj, '.claude/cloud-tests.json'), 'w') as f:
            json.dump({'suites': RECIPE['suites']}, f)
        self.change({'bin/foo-bar': 'more\n'}, commit=False)
        self.assertEqual(self.guard('make', 'full').returncode, 0)
        r = self.cli('local-guard', '--cwd', self.mkdir('plain'), '--', 'make', 'full')
        self.assertEqual((r.returncode, r.stdout), (0, ''))

    def test_an_expired_full_cloud_run_of_this_code_lets_the_local_fallback_run(self):
        self.change({'bin/foo-bar': 'more\n'})
        tree = self.git('rev-parse', 'HEAD^{tree}', cwd=self.proj)
        self.assertEqual(self.guard('make', 'full').returncode, 4)
        now = time.time()
        self.write_ledger(self.proj, {'r-x': {'run': 'r-x', 'key': 'k', 'suite': 'full', 'command': 'make full',
                                              'sha': 'f' * 40, 'tree': tree, 'state': 'expired', 'created': now}})
        self.assertEqual(self.guard('make', 'full').returncode, 0)

    def test_heavy_job_refuses_it_with_79_and_does_not_run_it(self):
        self.change({'bin/foo-bar': 'more\n'}, commit=False)
        marker = os.path.join(self.tmp, 'ran')
        r = subprocess.run([HEAVY_JOB, 'run', '--kind', 'tests', '--label', 'probe', '--', 'bash', 'run-all.sh'],
                           cwd=self.proj, env=dict(self.env, RAN_MARKER=marker), capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(r.returncode, 79, r.stdout + r.stderr)
        self.assertIn('[AFFECTED_ONLY]', r.stdout + r.stderr)
        self.assertFalse(os.path.exists(marker))


class RepositoryMapTest(unittest.TestCase):
    """The map of this repository (LR29): no module of the supervision package is left without an entry, and a
    subpackage brings the tests that cross the package with its own."""

    def test_supervision_modules_and_module_manifests_are_mapped(self):
        recipe = json.loads((REPO_ROOT / '.claude/cloud-tests.json').read_text(encoding='utf-8'))
        aff = recipe['affected']
        load = importlib.machinery.SourceFileLoader('cloud_tests_map', str(REPO_ROOT / 'global/scripts/cloud-tests'))
        spec = importlib.util.spec_from_loader('cloud_tests_map', load)
        tool = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(REPO_ROOT / 'global/scripts/lib'))
        self.addCleanup(sys.path.remove, str(REPO_ROOT / 'global/scripts/lib'))
        load.exec_module(tool)
        package = REPO_ROOT / 'global/scripts/lib/supervisor'
        for module in sorted(package.rglob('*.py')):
            path = module.relative_to(REPO_ROOT).as_posix()
            entries = [e for e in aff['map'] if tool.glob_match(e['paths'], path)]
            self.assertTrue(entries, path)
            self.assertIsNone(tool.glob_match(aff['full_on'], path), path)
            if module.parent != package:
                named = [t for e in entries for t in e.get('tests', [])]
                self.assertIn('scripts/toolkit/tests/pieces/test_supervisor_lock.py', named, path)
        manifest = 'global/modules/supervision.yaml'
        self.assertIsNone(tool.glob_match(aff['full_on'], manifest))
        self.assertTrue([e for e in aff['map'] if tool.glob_match(e['paths'], manifest)])
        self.assertTrue(tool.glob_match(aff['full_on'], 'scripts/toolkit/tests/pieces/background_world.py'))


if __name__ == '__main__':
    unittest.main()
