"""The pieces that read a project's own override (`<project>/.claude/toolkit-override/<piece>.json`).

For each piece: nothing declared keeps the behaviour (and the machine's key keeps working); a declaration is honoured;
a grant key is honoured only while the file is approved; a value of the wrong shape counts as absent. Everything runs
in a temp HOME with throwaway repositories; the approval state and the machine config point into the temp folder.
"""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_project_override import Base as OverrideBase

SCRIPTS = REPO_ROOT / 'global/scripts'
LIB = str(SCRIPTS / 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)


def load_script(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Base(OverrideBase):
    def machine(self, piece, data):
        os.makedirs(self.env['CLAUDE_TOOLKIT_CONFIG_DIR'], exist_ok=True)
        with open(os.path.join(self.env['CLAUDE_TOOLKIT_CONFIG_DIR'], f'{piece}.json'), 'w', encoding='utf-8') as handle:
            json.dump(data, handle)

    def edit(self, path):
        with open(path, 'a', encoding='utf-8') as handle:
            handle.write('\n')

    def run_script(self, name, *args, cwd=None, extra=None):
        env = dict(os.environ, **self.env, **(extra or {}))
        return subprocess.run([sys.executable, str(SCRIPTS / name), *args], cwd=cwd or self.repo,
                              capture_output=True, text=True, env=env, timeout=60)

    def commit(self):
        self.git('commit', '-q', '--allow-empty', '-m', 'init')


# ------------------------------------------------------------------------------------------------ 1. cloud-tests

class CloudTestsWiring(Base):
    def setUp(self):
        super().setUp()
        self.env_extra = {'CLOUD_TESTS_STATE': os.path.join(self.tmp, 'cloud-state')}
        os.environ.update(self.env_extra)
        self.ct = load_script('cloud_tests_wiring', SCRIPTS / 'cloud-tests')

    def tearDown(self):
        for key in self.env_extra:
            os.environ.pop(key, None)

    def excluded(self):
        return self.ct.excluded(self.ct.Project(self.repo))

    def test_nothing_declared_changes_nothing(self):
        self.assertFalse(self.excluded())

    def test_a_declared_exclusion_is_honoured_without_approval(self):
        self.write('cloud-tests', {'excluded': True})
        self.assertTrue(self.excluded())

    def test_declared_false_or_wrong_shape_is_ignored(self):
        for value in (False, 'yes', 1, ['x']):
            with self.subTest(value=value):
                self.write('cloud-tests', {'excluded': value})
                self.assertFalse(self.excluded())

    def test_the_machine_keys_keep_working(self):
        self.ct.EXCLUDED_NAMES.add('demo')
        self.addCleanup(self.ct.EXCLUDED_NAMES.discard, 'demo')
        self.assertTrue(self.excluded())

    def test_a_linked_worktree_follows_the_main_checkouts_file(self):
        self.commit()
        self.write('cloud-tests', {'excluded': True})        # untracked file in the main checkout
        linked = os.path.join(self.tmp, 'linked')
        self.git('worktree', 'add', '-q', '--detach', linked)
        self.assertTrue(self.ct.excluded(self.ct.Project(linked)))

    def test_the_eligibility_says_excluded(self):
        self.write('cloud-tests', {'excluded': True})
        proj = self.ct.Project(self.repo)
        proj.slug = 'acme/demo'
        self.assertIn('excluded project', self.ct.eligibility(proj))


class AppBuildPolicyWiring(Base):
    def setUp(self):
        super().setUp()
        self.policy = load_script('app_build_policy_wiring', SCRIPTS / 'lib/app_build_policy.py')
        self.cfg = dict(self.policy.DEFAULTS)

    def excluded(self):
        return self.policy.excluded(self.repo, self.cfg)

    def test_nothing_declared_keeps_the_refusal_to_the_cloud(self):
        self.assertFalse(self.excluded())
        text = self.policy.refusal(self.repo, 'Gradle :app:assembleRelease')
        self.assertNotIn('project-override', text)
        self.assertIn('nube', text)

    def test_declared_but_not_approved_is_refused_and_says_what_to_approve(self):
        self.write('cloud-tests', {'excluded': True})
        self.assertFalse(self.excluded())
        text = self.policy.refusal(self.repo, 'Gradle :app:assembleRelease')
        self.assertIn('~/.claude/scripts/project-override approve', text)
        self.assertNotIn('cloud-tests build', text)

    def test_approved_may_build_locally_and_an_edit_takes_it_back(self):
        path = self.write('cloud-tests', {'excluded': True})
        self.approve('cloud-tests')
        self.assertTrue(self.excluded())
        self.edit(path)
        self.assertFalse(self.excluded())

    def test_wrong_shape_is_ignored(self):
        self.write('cloud-tests', {'excluded': 'true'})
        self.approve('cloud-tests')
        self.assertFalse(self.excluded())
        self.assertNotIn('project-override', self.policy.refusal(self.repo, 'x'))

    def test_the_machine_keys_keep_working(self):
        self.cfg['excluded_names'] = ['demo']
        self.assertTrue(self.excluded())

    def test_checkout_of_is_the_librarys_and_stays_importable(self):
        self.assertEqual(self.policy.checkout_of(self.repo), (self.repo, self.repo))
        self.assertEqual(self.policy.checkout_of.__module__, 'project_override')


# ------------------------------------------------------------------------------------------------ 2. fallback-mode

class FallbackWiring(Base):
    def setUp(self):
        super().setUp()
        os.environ.pop('CLAUDE_FALLBACK_RUN', None)
        from fallback_mode import plan, runs
        self.plan = plan
        self.runs = runs
        self.cfg = {'excluded_projects': []}

    def excluded(self):
        return self.runs.excluded(self.repo, self.cfg)

    def test_nothing_declared_changes_nothing(self):
        self.assertFalse(self.excluded())
        self.assertFalse(self.plan.plan_project(self.repo, []))

    def test_a_declared_exclusion_is_honoured_without_approval(self):
        self.write('fallback-mode', {'excluded': True})
        self.assertTrue(self.excluded())

    def test_wrong_shape_is_ignored(self):
        for value in ('true', 1, None):
            with self.subTest(value=value):
                self.write('fallback-mode', {'excluded': value})
                self.assertFalse(self.excluded())

    def test_the_machine_list_keeps_working(self):
        self.cfg['excluded_projects'] = ['demo']
        self.assertTrue(self.excluded())

    def test_stay_on_plan_declared_and_approved_is_honoured_and_survives_machine_list_edits(self):
        path = self.write('fallback-mode', {'stay_on_plan': True})
        self.assertFalse(self.plan.plan_project(self.repo, []), 'not approved yet')
        self.approve('fallback-mode')
        self.assertTrue(self.plan.plan_project(self.repo, []))
        self.machine('fallback-mode', {'plan_projects': ['other']})
        self.assertTrue(self.plan.plan_project(self.repo))
        self.edit(path)
        self.assertFalse(self.plan.plan_project(self.repo, []), 'any edit withdraws the grant')

    def test_stay_on_plan_wrong_shape_and_machine_list_alone(self):
        for value in (False, 'true', 1, None):
            with self.subTest(value=value):
                self.write('fallback-mode', {'stay_on_plan': value})
                self.approve('fallback-mode')
                self.assertFalse(self.plan.plan_project(self.repo, []))
        self.assertTrue(self.plan.plan_project(self.repo, ['demo']))


# ------------------------------------------------------------------------------------------------ 3. worktree-location

class WorktreeWiring(Base):
    def setUp(self):
        super().setUp()
        self.commit()
        self.extra = {'CLAUDE_WORKTREES_ROOT': os.path.join(self.tmp, 'worktrees'),
                      'CLAUDE_WORKTREES_STATE': os.path.join(self.tmp, 'wt-state')}

    def add(self, branch='feature-x'):
        return self.run_script('worktree-location', 'add', '--repo', self.repo, branch, extra=self.extra)

    def test_nothing_declared_creates_the_worktree(self):
        done = self.add()
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_declared_no_worktrees_refuses_and_says_where(self):
        self.write('worktree-location', {'no_worktrees': True})
        done = self.add()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('.claude/toolkit-override/worktree-location.json', done.stderr)

    def test_false_or_wrong_shape_is_ignored(self):
        for value in (False, 'true', 1):
            with self.subTest(value=value):
                self.write('worktree-location', {'no_worktrees': value})
                self.assertEqual(self.add(f'feature-{value}'.replace(' ', '')).returncode, 0)

    def test_the_machine_list_keeps_working(self):
        self.machine('worktree-location', {'no_worktrees': [self.repo]})
        done = self.add()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('no_worktrees', done.stderr)
        self.assertNotIn('toolkit-override', done.stderr)


# ------------------------------------------------------------------------------------------------ 4. test-account

class TestAccountWiring(Base):
    def setUp(self):
        super().setUp()
        with open(os.path.join(self.repo, '.gitignore'), 'w') as handle:
            handle.write('creds.env\n')
        self.extra = {'TEST_ACCOUNTS_DIR': os.path.join(self.tmp, 'accounts')}
        added = self.run_script('test-account', 'add', '--role', 'e2e', '--email', 'tester@example.com',
                                '--project', self.repo, extra=self.extra)
        self.assertEqual(added.returncode, 0, added.stderr)
        self.out = os.path.join(self.repo, 'creds.env')

    def env_file(self):
        return self.run_script('test-account', 'env-file', '--role', 'e2e', '--project', self.repo, '--out', self.out,
                               extra=self.extra)

    def test_nothing_declared_writes_the_file(self):
        done = self.env_file()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(os.path.isfile(self.out))

    def test_a_declared_forbidden_project_is_refused(self):
        self.write('test-account', {'forbidden': True})
        done = self.env_file()
        self.assertEqual(done.returncode, 2)
        self.assertIn('refused', done.stderr)
        self.assertIn('toolkit-override/test-account.json', done.stderr)
        self.assertFalse(os.path.exists(self.out))

    def test_false_or_wrong_shape_is_ignored(self):
        for value in (False, 'true', 1):
            with self.subTest(value=value):
                self.write('test-account', {'forbidden': value})
                self.assertEqual(self.env_file().returncode, 0)

    def test_the_machine_folders_keep_working(self):
        self.machine('test-account', {'forbidden_dirs': [self.repo]})
        done = self.env_file()
        self.assertEqual(done.returncode, 2)
        self.assertIn('notes vault', done.stderr)


# ------------------------------------------------------------------------------------------------ 5. routines

class RoutinesWiring(Base):
    def setUp(self):
        super().setUp()
        self.machine('routines', {'profiles': {'machine': ['Bash(machine-tool:*)']}})
        self.prompt = os.path.join(self.tmp, 'prompt.md')
        with open(self.prompt, 'w') as handle:
            handle.write('do nothing\n')
        self.count = 0

    def add(self, *profiles, cwd=None):
        self.count += 1
        args = ['add', '--id', f'r{self.count}', '--cron', '0 9 * * *', '--cwd', cwd or self.repo,
                '--prompt-file', self.prompt]
        for name in profiles:
            args += ['--profile', name]
        done = self.run_script('routines', *args)
        return f'r{self.count}', done

    def perms(self, rid):
        done = self.run_script('routines', 'perms', rid)
        self.assertEqual(done.returncode, 0, done.stderr)
        allow, _, deny = done.stdout.partition('\nDENY\n')
        return allow, deny, done.stderr

    def test_nothing_declared_keeps_the_machine_tables_and_the_error(self):
        rid, done = self.add('machine')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('Bash(machine-tool:*)', self.perms(rid)[0])
        _, bad = self.add('nope')
        self.assertEqual(bad.returncode, 2)
        self.assertIn('invalid choice', bad.stderr)
        self.assertIn('.claude/toolkit-override/routines.json', bad.stderr)

    def test_a_project_profile_needs_the_approval_of_these_bytes(self):
        path = self.write('routines', {'profiles': {'proj': ['Bash(proj-tool:*)']}})
        _, refused = self.add('proj')
        self.assertEqual(refused.returncode, 2)
        self.assertIn('not approved', refused.stderr)
        self.assertNotIn('invalid choice', refused.stderr)
        self.approve('routines')
        rid, done = self.add('proj', 'machine')
        self.assertEqual(done.returncode, 0, done.stderr)
        allow, _, err = self.perms(rid)
        self.assertIn('Bash(proj-tool:*)', allow)
        self.assertIn('Bash(machine-tool:*)', allow)
        self.assertEqual(err, '')
        self.edit(path)                                        # edited after the approval: not in force again
        allow, _, err = self.perms(rid)
        self.assertNotIn('Bash(proj-tool:*)', allow)
        self.assertIn('not approved', err)
        self.assertNotIn('not defined', err)

    def test_the_project_wins_for_the_same_name(self):
        self.write('routines', {'profiles': {'machine': ['Bash(project-tool:*)']}})
        self.approve('routines')
        rid, done = self.add('machine')
        self.assertEqual(done.returncode, 0, done.stderr)
        allow = self.perms(rid)[0]
        self.assertIn('Bash(project-tool:*)', allow)
        self.assertNotIn('Bash(machine-tool:*)', allow)

    def test_the_tables_apply_only_to_routines_of_that_project(self):
        self.write('routines', {'profiles': {'proj': ['Bash(proj-tool:*)']}})
        self.approve('routines')
        other = os.path.join(self.home, 'projects', 'other')
        os.makedirs(other)
        self.git('init', '-q', other, cwd=self.tmp)
        _, done = self.add('proj', cwd=other)
        self.assertEqual(done.returncode, 2)

    def test_profile_deny_is_a_restriction_and_counts_without_approval(self):
        self.write('routines', {'profile_deny': {'machine': ['Bash(forbidden-tool:*)']}})
        rid, _ = self.add('machine')
        self.assertIn('Bash(forbidden-tool:*)', self.perms(rid)[1])

    def test_a_project_deny_adds_to_the_machines_and_never_replaces_it(self):
        self.machine('routines', {'profiles': {'machine': ['Bash(machine-tool:*)']},
                                  'profile_deny': {'machine': ['Bash(machine-forbidden:*)']}})
        self.write('routines', {'profile_deny': {'machine': ['Bash(project-forbidden:*)']}})
        rid, _ = self.add('machine')
        deny = self.perms(rid)[1]
        self.assertIn('Bash(machine-forbidden:*)', deny)
        self.assertIn('Bash(project-forbidden:*)', deny)

    def test_profile_lift_is_a_grant(self):
        rid, _ = self.add('machine')
        self.assertIn('Bash(git push:*)', self.perms(rid)[1])
        path = self.write('routines', {'profile_lift': {'machine': ['Bash(git push:*)']}})
        self.assertIn('Bash(git push:*)', self.perms(rid)[1], 'not approved yet')
        self.approve('routines')
        self.assertNotIn('Bash(git push:*)', self.perms(rid)[1])
        self.edit(path)
        self.assertIn('Bash(git push:*)', self.perms(rid)[1])

    def test_wrong_shapes_are_ignored(self):
        self.write('routines', {'profiles': ['proj'], 'profile_deny': 'x', 'profile_lift': 3})
        self.approve('routines')
        _, bad = self.add('proj')
        self.assertEqual(bad.returncode, 2)
        self.assertIn('invalid choice', bad.stderr)
        rid, _ = self.add('machine')
        self.assertIn('Bash(git push:*)', self.perms(rid)[1])

    def test_a_malformed_rule_list_drops_only_that_profile(self):
        self.write('routines', {'profiles': {'good': ['Bash(a:*)'], 'bad': 'Bash(b:*)'}})
        self.approve('routines')
        _, good = self.add('good')
        _, bad = self.add('bad')
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual(bad.returncode, 2)


# ------------------------------------------------------------------------------------------------ 6. stores

class StoresWiring(Base):
    MACHINE = {'apps': {'shared': {'provider': 'play', 'id': 'com.example.machine', 'name': 'Machine'},
                        'only-machine': {'provider': 'play', 'id': 'com.example.only', 'name': 'Only'}}}
    PROJECT = {'apps': {'shared': {'provider': 'play', 'id': 'com.example.project', 'name': 'Project'},
                        'extra': {'provider': 'ios', 'id': 'com.example.extra', 'name': 'Extra'}}}

    def setUp(self):
        super().setUp()
        self.machine('stores', self.MACHINE)

    def apps(self):
        done = self.run_script('stores', 'apps', '--json')
        self.assertEqual(done.returncode, 0, done.stderr)
        return {row['alias']: row for row in json.loads(done.stdout)['apps']}, done.stderr

    def test_nothing_declared_lists_the_machine_apps_only(self):
        rows, err = self.apps()
        self.assertEqual(sorted(rows), ['only-machine', 'shared'])
        self.assertEqual({row['source'] for row in rows.values()}, {'machine'})
        self.assertEqual(err, '')

    def test_declared_but_not_approved_is_ignored_and_says_so(self):
        self.write('stores', self.PROJECT)
        rows, err = self.apps()
        self.assertEqual(sorted(rows), ['only-machine', 'shared'])
        self.assertEqual(rows['shared']['id'], 'com.example.machine')
        self.assertIn('not approved', err)
        self.assertIn('project-override approve', err)

    def test_approved_apps_are_laid_over_the_machines_and_marked(self):
        path = self.write('stores', self.PROJECT)
        self.approve('stores')
        rows, err = self.apps()
        self.assertEqual(sorted(rows), ['extra', 'only-machine', 'shared'])
        self.assertEqual(rows['shared']['id'], 'com.example.project')
        self.assertEqual(rows['shared']['source'], 'project')
        self.assertEqual(rows['extra']['source'], 'project')
        self.assertEqual(rows['only-machine']['source'], 'machine')
        self.assertEqual(err, '')
        text = self.run_script('stores', 'apps').stdout
        self.assertIn("from this project's override", text)
        doctor = self.run_script('stores', 'doctor', 'play').stdout
        self.assertIn("from this project's override", doctor)
        self.assertIn('extra', doctor)
        self.edit(path)
        rows, err = self.apps()
        self.assertEqual(rows['shared']['id'], 'com.example.machine')
        self.assertIn('not approved', err)

    def test_the_apps_of_another_folder_are_not_seen(self):
        self.write('stores', self.PROJECT)
        self.approve('stores')
        done = self.run_script('stores', 'apps', '--json', cwd=self.tmp)
        self.assertEqual(sorted(row['alias'] for row in json.loads(done.stdout)['apps']),
                         ['only-machine', 'shared'])

    def test_entries_are_checked_like_the_machines(self):
        self.write('stores', {'apps': {'text': 'not an object', 'ok': {'provider': 'play', 'id': 'com.example.ok'}}})
        self.approve('stores')
        rows, _ = self.apps()
        self.assertIn('ok', rows)
        self.assertNotIn('text', rows)

    def test_a_placeholder_entry_is_listed_but_not_usable(self):
        self.write('stores', {'apps': {'todo': {'provider': 'play', 'id': '__FILL_IN__'}}})
        self.approve('stores')
        done = self.run_script('stores', 'tracks', 'todo', '--json')
        self.assertEqual(done.returncode, 5, done.stdout + done.stderr)
        self.assertIn('not_configured', done.stdout)

    def test_wrong_shape_is_ignored(self):
        self.write('stores', {'apps': ['shared']})
        self.approve('stores')
        rows, err = self.apps()
        self.assertEqual(sorted(rows), ['only-machine', 'shared'])
        self.assertEqual(rows['shared']['source'], 'machine')


if __name__ == '__main__':
    unittest.main()
