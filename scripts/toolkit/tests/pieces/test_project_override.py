"""The project's own override: `global/scripts/lib/project_override.py` and the `project-override` command.

Everything runs in a temp HOME with throwaway repositories: the library is loaded from the repository, the command as a
subprocess, and the approval state and the machine config point into the temp folder.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT

LIB = REPO_ROOT / 'global/scripts/lib/project_override.py'
CLI = str(REPO_ROOT / 'global/scripts/project-override')
spec = importlib.util.spec_from_file_location('project_override', LIB)
po = importlib.util.module_from_spec(spec)
spec.loader.exec_module(po)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='project-override-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = os.path.join(self.tmp, 'home')
        self.repo = os.path.join(self.home, 'projects', 'demo')
        os.makedirs(self.repo)
        self.git_env = dict(os.environ, HOME=self.home, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
                            GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.com', GIT_COMMITTER_NAME='t',
                            GIT_COMMITTER_EMAIL='t@example.com')
        self.git('init', '-q', self.repo, cwd=self.tmp)
        self.env = {'HOME': self.home, 'CLAUDE_PROJECT_OVERRIDE_STATE': os.path.join(self.tmp, 'state'),
                    'CLAUDE_TOOLKIT_CONFIG_DIR': os.path.join(self.tmp, 'config')}
        patcher = mock.patch.dict(os.environ, self.env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def git(self, *args, cwd=None):
        subprocess.run(['git', *args], cwd=cwd or self.repo, check=True, env=self.git_env, capture_output=True)

    def write(self, piece, content, base=None):
        folder = os.path.join(base or self.repo, po.DIR)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f'{piece}.json')
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write(content if isinstance(content, str) else json.dumps(content))
        return path

    def approve(self, piece, base=None):
        found = po.locate(piece, base or self.repo)
        po.approve(found[2], piece, found[1], 'test')

    def cli(self, *args, cwd=None):
        return subprocess.run([sys.executable, CLI, *args], cwd=cwd or self.repo, capture_output=True, text=True,
                              env=dict(os.environ, **self.env), timeout=30)


class Reading(Base):
    def test_no_file_gives_the_default(self):
        self.assertFalse(po.flag('cloud-tests', 'excluded', self.repo))
        self.assertEqual(po.get('supervision', 'subprojects', self.repo, {'d': 1}), {'d': 1})

    def test_a_restriction_is_in_force_as_written(self):
        self.write('cloud-tests', {'excluded': True})
        self.assertTrue(po.flag('cloud-tests', 'excluded', self.repo))
        self.assertTrue(po.flag('cloud-tests', 'excluded', os.path.join(self.repo, po.DIR)), 'from a subfolder')

    def test_a_declaration_is_in_force_as_written(self):
        self.write('supervision', {'subprojects': {'web': {'paths': ['web']}}})
        self.assertEqual(po.get('supervision', 'subprojects', self.repo), {'web': {'paths': ['web']}})

    def test_a_grant_needs_the_approval_of_these_exact_bytes(self):
        path = self.write('supervision', {'free_messages': True})
        self.assertFalse(po.flag('supervision', 'free_messages', self.repo), 'not approved yet')
        self.approve('supervision')
        self.assertTrue(po.flag('supervision', 'free_messages', self.repo))
        with open(path, 'a', encoding='utf-8') as handle:
            handle.write('\n')
        self.assertFalse(po.flag('supervision', 'free_messages', self.repo), 'any edit needs a new approval')

    def test_an_approval_of_one_project_does_not_serve_another(self):
        other = os.path.join(self.home, 'projects', 'other')
        os.makedirs(other)
        self.git('init', '-q', other, cwd=self.tmp)
        self.write('mail-send-gate', {'exempt': True})
        self.write('mail-send-gate', {'exempt': True}, base=other)
        self.approve('mail-send-gate')
        self.assertTrue(po.flag('mail-send-gate', 'exempt', self.repo))
        self.assertFalse(po.flag('mail-send-gate', 'exempt', other), 'same bytes, another project')

    def test_approved_only_asks_for_the_approval_of_a_restriction_too(self):
        self.write('cloud-tests', {'excluded': True})
        self.assertFalse(po.flag('cloud-tests', 'excluded', self.repo, approved_only=True))
        self.approve('cloud-tests')
        self.assertTrue(po.flag('cloud-tests', 'excluded', self.repo, approved_only=True))

    def test_what_a_file_says_wrongly_counts_as_absent(self):
        for piece, key, content in (
                ('cloud-tests', 'excluded', '{broken'),
                ('cloud-tests', 'excluded', '[true]'),
                ('cloud-tests', 'excluded', {'excluded': 'true'}),
                ('cloud-tests', 'excluded', {'excluded': 1}),
                ('cloud-tests', 'excluded', {'other': True}),
                ('supervision', 'subprojects', {'subprojects': True}),
                ('supervision', 'subprojects', {'subprojects': ['a']})):
            self.write(piece, content)
            self.assertIsNone(po.get(piece, key, self.repo), content)
        self.write('not-a-piece', {'excluded': True})
        self.assertIsNone(po.get('not-a-piece', 'excluded', self.repo))
        self.assertIsNone(po.get('cloud-tests', 'not-a-key', self.repo))
        self.assertIsNone(po.get('../cloud-tests', 'excluded', self.repo))

    def test_false_is_a_value_and_not_a_flag(self):
        self.write('cloud-tests', {'excluded': False})
        self.assertFalse(po.flag('cloud-tests', 'excluded', self.repo))
        self.assertIs(po.get('cloud-tests', 'excluded', self.repo), False)

    def test_a_link_that_leaves_the_project_is_not_read(self):
        outside = os.path.join(self.tmp, 'outside.json')
        with open(outside, 'w') as handle:
            handle.write('{"excluded": true}')
        os.makedirs(os.path.join(self.repo, po.DIR))
        os.symlink(outside, os.path.join(self.repo, po.DIR, 'cloud-tests.json'))
        self.assertFalse(po.flag('cloud-tests', 'excluded', self.repo))

    def test_a_file_that_is_too_large_is_not_read(self):
        self.write('cloud-tests', '{"excluded": true}' + ' ' * (po.MAX_BYTES + 1))
        self.assertFalse(po.flag('cloud-tests', 'excluded', self.repo))


class Projects(Base):
    def worktree(self):
        with open(os.path.join(self.repo, 'a.txt'), 'w') as handle:
            handle.write('a')
        self.git('add', 'a.txt')
        self.git('commit', '-q', '-m', 'a')
        linked = os.path.join(self.tmp, 'linked')
        self.git('worktree', 'add', '-q', '-b', 'side', linked)
        return linked

    def test_a_linked_worktree_reads_the_main_checkout_file(self):
        linked = self.worktree()
        self.write('worktree-location', {'no_worktrees': True})
        self.assertEqual(po.project_of(linked), (linked, self.repo))
        self.assertTrue(po.flag('worktree-location', 'no_worktrees', linked))

    def test_the_working_tree_file_wins_and_shares_the_project_approval(self):
        linked = self.worktree()
        self.write('supervision', {'free_messages': False})
        self.write('supervision', {'free_messages': True}, base=linked)
        self.assertFalse(po.flag('supervision', 'free_messages', linked), 'the worktree file is not approved')
        self.approve('supervision', base=linked)
        self.assertTrue(po.flag('supervision', 'free_messages', linked))
        self.assertIs(po.get('supervision', 'free_messages', self.repo), None, 'the main file has other bytes')

    def test_a_folder_that_is_not_a_repository_is_a_project_when_it_has_the_folder(self):
        plain = os.path.join(self.home, 'notes')
        inner = os.path.join(plain, 'a', 'b')
        os.makedirs(inner)
        self.assertIsNone(po.project_of(inner))
        self.write('test-account', {'forbidden': True}, base=plain)
        self.assertEqual(po.project_of(inner), (plain, plain))
        self.assertTrue(po.flag('test-account', 'forbidden', inner))

    def test_the_home_directory_is_never_a_project(self):
        self.write('cloud-tests', {'excluded': True}, base=self.home)
        loose = os.path.join(self.home, 'loose')
        os.makedirs(loose)
        self.assertIsNone(po.project_of(loose))
        self.assertIsNone(po.project_of(self.home))
        self.assertFalse(po.flag('cloud-tests', 'excluded', loose))
        self.git('init', '-q', self.home, cwd=self.tmp)
        self.assertIsNone(po.project_of(loose), 'a repository at the home directory is not a project either')

    def test_checkout_of_outside_a_repository_is_the_folder_itself(self):
        loose = os.path.join(self.home, 'loose')
        os.makedirs(loose)
        self.assertEqual(po.checkout_of(loose), (loose, loose))
        self.assertEqual(po.checkout_of(os.path.join(self.repo, '.git')), (self.repo, self.repo))


REASON = 'builds the cloud test image when the lock file changes'
DECIDED = {'actions_auto_allowed': [{'workflow': 'deps.yml', 'why': REASON}]}


def seal(state, epoch=1.0):
    """A baseline whose cutoff is long past: every file written by a test is newer, so nothing is kept from before."""
    os.makedirs(state, exist_ok=True)
    with open(os.path.join(state, 'entries-baseline.json'), 'w', encoding='utf-8') as handle:
        json.dump({'cutoff_epoch': epoch, 'cutoff': 'test', 'projects': {}}, handle)


class Decided(Base):
    """`actions_auto_allowed` (class `grant-each`): the supervisor declares each entry, the owner approves each one,
    and a change to it never withdraws the file's other approvals."""

    def setUp(self):
        super().setUp()
        seal(os.path.join(self.tmp, 'state'))

    def test_a_new_entry_waits_for_the_owner_and_his_approval_puts_it_in_force(self):
        self.write('supervision', DECIDED)
        self.assertEqual(po.KEYS['supervision']['actions_auto_allowed'][1], po.GRANT_EACH)
        self.assertIsNone(po.get('supervision', 'actions_auto_allowed', self.repo))
        state = po.entries_state('supervision', 'actions_auto_allowed', self.repo)
        self.assertEqual((state['in_force'], state['pending']), ([], DECIDED['actions_auto_allowed']))
        self.approve('supervision')
        self.assertEqual(po.get('supervision', 'actions_auto_allowed', self.repo), DECIDED['actions_auto_allowed'])

    def test_a_filler_reason_is_a_problem_and_the_key_counts_as_absent(self):
        for why in ('', '   ', 'x', 'needed', 'TODO', 'n/a', '<reason>', 'the <motivo> goes here please', 'CI', 'needed for CI',
                    'required by the build'[:19], None, 3, 'todo todo todo todo todo', 'x x x x x x x x x x x x',
                    'Needed needed NEEDED needed needed', 'the the the build build build'):
            with self.subTest(why=why):
                entry = {'workflow': 'deps.yml'} if why is None else {'workflow': 'deps.yml', 'why': why}
                self.write('supervision', {'actions_auto_allowed': [entry]})
                values, problems = po.parse('supervision', po.locate('supervision', self.repo)[1])
                self.assertNotIn('actions_auto_allowed', values)
                self.assertEqual(len(problems), 1, problems)
                self.assertRegex(problems[0], r"^'actions_auto_allowed': deps\.yml: (needs a non-empty \"why\"|\"why\" is )")
                self.assertIsNone(po.get('supervision', 'actions_auto_allowed', self.repo))

    def test_a_bad_entry_voids_only_itself_and_is_named(self):
        good = {'workflow': 'deps.yml', 'why': REASON}
        for bad in ({'workflow': 'ios.yml', 'why': 'todo todo todo todo todo'}, {'workflow': 'ios.yml'}, 'ios.yml',
                    {'workflow': 'docs/ios.yml', 'why': REASON}, {'why': REASON}):
            with self.subTest(bad=bad):
                self.write('supervision', {'actions_auto_allowed': [bad, good]})
                values, problems = po.parse('supervision', po.locate('supervision', self.repo)[1])
                self.assertEqual(values, {'actions_auto_allowed': [good]})
                self.assertEqual(len(problems), 1, problems)
                self.assertTrue(problems[0].startswith("'actions_auto_allowed': "), problems)
                self.approve('supervision')
                self.assertEqual(po.get('supervision', 'actions_auto_allowed', self.repo), [good])
                self.assertEqual(self.cli('check').returncode, 1, 'the bad entry is still a problem of the file')
        self.write('supervision', {'actions_auto_allowed': [
            {'workflow': 'ios.yml', 'why': 'x'}, {'workflow': 'mac.yml'}, good]})
        values, problems = po.parse('supervision', po.locate('supervision', self.repo)[1])
        self.assertEqual(values['actions_auto_allowed'], [good])
        self.assertEqual([p.split(': ')[1] for p in problems], ['ios.yml', 'mac.yml'], 'each bad entry is named')

    def test_a_short_honest_reason_passes(self):
        for why in (REASON, 'the iOS build runs only on macOS', 'publishes the docs site on release tags'):
            self.assertEqual(po.reason_problem(why), '', why)

    def test_declaring_a_workflow_keeps_an_approved_grant(self):
        path = self.write('supervision', {'free_messages': True})
        self.approve('supervision')
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump(dict({'free_messages': True}, **DECIDED), handle, indent=2)
        self.assertTrue(po.flag('supervision', 'free_messages', self.repo), 'only a decided key changed')
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump({'free_messages': True, 'actions_auto_allowed': [{'workflow': 'other.yml', 'why': REASON}]}, handle)
        self.assertTrue(po.flag('supervision', 'free_messages', self.repo), 'the supervisor changes its mind again')

    def test_changing_the_grant_or_only_the_formatting_withdraws_it(self):
        path = self.write('supervision', dict({'free_messages': True}, **DECIDED))
        self.approve('supervision')
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump(dict({'free_messages': False}, **DECIDED), handle)
        self.assertIsNone(po.get('supervision', 'free_messages', self.repo), 'unapproved: the default, not the value')
        self.assertFalse(po.flag('supervision', 'free_messages', self.repo))
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump(dict({'free_messages': True, 'deploy_excluded': True}, **DECIDED), handle)
        self.assertFalse(po.flag('supervision', 'free_messages', self.repo), 'another non-decided key changed')
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump(dict({'free_messages': True}, **DECIDED), handle, indent=4)
        self.assertFalse(po.flag('supervision', 'free_messages', self.repo), 'formatting only: a new approval')

    def test_an_approval_recorded_before_keeps_working_and_is_upgraded(self):
        path = self.write('supervision', {'free_messages': True})
        raw = po.locate('supervision', self.repo)[1]
        state = os.path.join(self.tmp, 'state')
        os.makedirs(state, exist_ok=True)
        with open(os.path.join(state, 'approved.json'), 'w', encoding='utf-8') as handle:
            json.dump({self.repo: {'supervision': {'sha256': po.digest(raw), 'ts': 'x', 'note': 'old'}}}, handle)
        self.assertTrue(po.flag('supervision', 'free_messages', self.repo))
        with open(os.path.join(state, 'approved.json'), encoding='utf-8') as handle:
            entry = json.load(handle)[self.repo]['supervision']
        self.assertEqual((entry['note'], entry['sha256']), ('old', po.digest(raw)))
        self.assertIn('grants_sha256', entry)
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump(dict({'free_messages': True}, **DECIDED), handle)
        self.assertTrue(po.flag('supervision', 'free_messages', self.repo))

    def test_a_legacy_approval_of_other_bytes_is_not_upgraded(self):
        self.write('supervision', {'free_messages': True})
        state = os.path.join(self.tmp, 'state')
        os.makedirs(state, exist_ok=True)
        with open(os.path.join(state, 'approved.json'), 'w', encoding='utf-8') as handle:
            json.dump({self.repo: {'supervision': {'sha256': 'f' * 64, 'ts': 'x'}}}, handle)
        self.assertFalse(po.flag('supervision', 'free_messages', self.repo))
        with open(os.path.join(state, 'approved.json'), encoding='utf-8') as handle:
            self.assertNotIn('grants_sha256', json.load(handle)[self.repo]['supervision'])

    def test_show_and_keys_say_who_approves(self):
        self.write('supervision', DECIDED)
        out = self.cli('show').stdout
        self.assertIn("1 entry waits for the owner's approval", out)
        self.assertIn('[grant-each] NOT in force: no entry is approved yet', out)
        self.assertIn("- deps.yml: NOT in force: waits for the owner's approval", out)
        self.assertEqual(self.cli('check').returncode, 0, 'waiting is not a mistake of the file')
        table = json.loads(self.cli('keys', '--json').stdout)
        self.assertEqual(table['supervision']['actions_auto_allowed']['class'], 'grant-each')
        self.assertEqual(table['supervision']['actions_auto_allowed']['shape'], 'list')
        self.assertEqual(table['supervision']['wait_max_bound_min']['shape'], 'whole number')
        approve = self.cli('approve', '--note', 'his order', 'supervision')
        self.assertEqual(approve.returncode, 0, approve.stdout + approve.stderr)
        self.assertIn('now in force: actions_auto_allowed: deps.yml', approve.stdout)
        out = self.cli('show').stdout
        self.assertIn('- deps.yml: in force (approved by the owner)', out)
        self.write('supervision', dict({'free_messages': True}, **DECIDED))
        out = self.cli('show').stdout
        self.assertIn('not approved', out)
        self.assertIn('[grant] NOT in force', out)
        self.assertIn('- deps.yml: in force (approved by the owner)', out, 'its own approval, not the file\'s')


OTHER = {'workflow': 'nightly.yml', 'why': 'rebuilds the search index every night from the dump'}
ENTRY = DECIDED['actions_auto_allowed'][0]


class EntryByEntry(Base):
    """Each entry of `actions_auto_allowed` on its own approval, and the baseline that keeps the ones declared before."""

    def state(self):
        return po.entries_state('supervision', 'actions_auto_allowed', self.repo)

    def in_force(self):
        return [(item['workflow'], source) for item, source in self.state()['in_force']]

    def pending(self):
        return [item['workflow'] for item in self.state()['pending']]

    def baseline(self):
        with open(os.path.join(self.tmp, 'state', 'entries-baseline.json'), encoding='utf-8') as handle:
            return json.load(handle)

    def test_adding_changing_or_removing_one_entry_leaves_the_others_alone(self):
        seal(os.path.join(self.tmp, 'state'))
        self.write('supervision', {'actions_auto_allowed': [ENTRY]})
        self.approve('supervision')
        self.write('supervision', {'actions_auto_allowed': [ENTRY, OTHER]})
        self.assertEqual((self.in_force(), self.pending()), ([('deps.yml', 'approval')], ['nightly.yml']))
        self.assertEqual(po.get('supervision', 'actions_auto_allowed', self.repo), [ENTRY])
        self.approve('supervision')
        self.assertEqual(self.pending(), [])
        changed = dict(OTHER, why='rebuilds the search index every hour from the dump')
        self.write('supervision', {'actions_auto_allowed': [ENTRY, changed]})
        self.assertEqual(self.pending(), ['nightly.yml'], 'a changed reason is a new entry')
        self.write('supervision', json.dumps({'actions_auto_allowed': [OTHER, ENTRY]}, indent=3))
        self.assertEqual(self.pending(), [], 'another order or format is the same entries')
        self.write('supervision', {'actions_auto_allowed': [OTHER]})
        self.assertEqual(self.in_force(), [('nightly.yml', 'approval')], 'removing one is removing its line')

    def test_approving_one_entry_approves_nothing_else(self):
        seal(os.path.join(self.tmp, 'state'))
        self.write('supervision', {'free_messages': True})
        self.approve('supervision')
        self.write('supervision', {'free_messages': False, 'actions_auto_allowed': [ENTRY, OTHER]})
        out = self.cli('approve', '--note', 'his order', '--entry', 'deps.yml', 'supervision')
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn('approved actions_auto_allowed: deps.yml (only these entries', out.stdout)
        self.assertEqual((self.in_force(), self.pending()), ([('deps.yml', 'approval')], ['nightly.yml']))
        self.assertIsNone(po.get('supervision', 'free_messages', self.repo), 'the changed grant is still unapproved')
        self.write('supervision', {'free_messages': True, 'actions_auto_allowed': [ENTRY, OTHER]})
        self.assertTrue(po.flag('supervision', 'free_messages', self.repo), 'the earlier approval is left as it was')
        again = self.cli('approve', '--note', 'his order', '--entry', 'deps.yml', 'supervision')
        self.assertEqual(again.returncode, 0, 'approving it twice changes nothing and is not an error')
        missing = self.cli('approve', '--note', 'his order', '--entry', 'ghost.yml', 'supervision')
        self.assertEqual(missing.returncode, 1)
        self.assertIn('no well formed entry named ghost.yml', missing.stderr)

    def test_show_says_when_entries_are_in_force_only_from_before(self):
        path = self.write('supervision', {'actions_auto_allowed': [ENTRY]})
        os.utime(path, (1000, 1000))
        out = self.cli('show').stdout
        self.assertIn("(" + path + "; in force: declared before each entry needed the owner's approval)", out)
        self.assertNotIn('; approved)', out)

    def test_an_entry_never_withdraws_an_approved_grant_of_the_file(self):
        seal(os.path.join(self.tmp, 'state'))
        self.write('supervision', {'free_messages': True, 'actions_auto_allowed': [ENTRY]})
        self.approve('supervision')
        self.write('supervision', {'free_messages': True, 'actions_auto_allowed': [ENTRY, OTHER]})
        self.assertTrue(po.flag('supervision', 'free_messages', self.repo))
        self.assertEqual(self.pending(), ['nightly.yml'])

    def test_entries_declared_before_the_cutoff_keep_working_and_new_ones_wait(self):
        path = self.write('supervision', {'actions_auto_allowed': [ENTRY]})
        os.utime(path, (1000, 1000))
        self.assertEqual(self.in_force(), [('deps.yml', 'baseline')], 'declared before: in force, nobody approved it')
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'state', 'approved.json')), 'nothing was approved')
        self.write('supervision', {'actions_auto_allowed': [ENTRY, OTHER]})
        self.assertEqual((self.in_force(), self.pending()), ([('deps.yml', 'baseline')], ['nightly.yml']))
        self.write('supervision', {'actions_auto_allowed': [OTHER]})
        self.write('supervision', {'actions_auto_allowed': [ENTRY, OTHER]})
        self.assertEqual(self.pending(), ['nightly.yml'], 'the snapshot is taken once, never again')
        self.assertIsInstance(self.baseline()['cutoff_epoch'], float)

    def test_a_file_written_after_the_cutoff_keeps_nothing(self):
        seal(os.path.join(self.tmp, 'state'), epoch=1000.0)
        self.write('supervision', {'actions_auto_allowed': [ENTRY]})
        self.assertEqual((self.in_force(), self.pending()), ([], ['deps.yml']))
        self.assertEqual(self.baseline()['projects'][self.repo]['supervision']['actions_auto_allowed']['digests'], [])

    def test_a_linked_worktree_shares_the_baseline_of_its_checkout(self):
        path = self.write('supervision', {'actions_auto_allowed': [ENTRY]})
        os.utime(path, (1000, 1000))
        self.git('commit', '-q', '--allow-empty', '-m', 'init')
        tree = os.path.join(self.tmp, 'tree')
        self.git('worktree', 'add', '-q', tree)
        state = po.entries_state('supervision', 'actions_auto_allowed', tree)
        self.assertEqual([item['workflow'] for item, _ in state['in_force']], ['deps.yml'])
        self.assertEqual(list(self.baseline()['projects']), [self.repo])

    def test_revoke_forgets_the_baseline_too_and_it_is_not_taken_again(self):
        path = self.write('supervision', {'actions_auto_allowed': [ENTRY]})
        os.utime(path, (1000, 1000))
        self.assertEqual(self.in_force(), [('deps.yml', 'baseline')])
        out = self.cli('revoke', 'supervision')
        self.assertIn('supervision: approval removed', out.stdout)
        self.assertEqual(self.pending(), ['deps.yml'])

    def test_a_baseline_that_cannot_be_read_keeps_nothing_and_is_not_overwritten(self):
        state = os.path.join(self.tmp, 'state')
        os.makedirs(state)
        with open(os.path.join(state, 'entries-baseline.json'), 'w', encoding='utf-8') as handle:
            handle.write('{broken')
        path = self.write('supervision', {'actions_auto_allowed': [ENTRY]})
        os.utime(path, (1000, 1000))
        self.assertEqual(self.pending(), ['deps.yml'])
        with open(os.path.join(state, 'entries-baseline.json'), encoding='utf-8') as handle:
            self.assertEqual(handle.read(), '{broken')
        self.approve('supervision')
        self.assertEqual(self.in_force(), [('deps.yml', 'approval')], 'his approval does not need the baseline')

    def test_a_file_without_the_key_or_without_a_file_takes_no_snapshot(self):
        self.write('supervision', {'free_messages': True})
        self.assertEqual((self.in_force(), self.pending()), ([], []))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'state', 'entries-baseline.json')))


class ApprovalRobustness(Base):
    """What a hostile or unlucky file or state cannot do to approvals: break the digests, silence them, lose them."""

    def approvals_path(self):
        return os.path.join(self.tmp, 'state', 'approved.json')

    def put_approvals(self, text):
        os.makedirs(os.path.dirname(self.approvals_path()), exist_ok=True)
        with open(self.approvals_path(), 'w', encoding='utf-8') as handle:
            handle.write(text)

    def read_approvals(self):
        with open(self.approvals_path(), 'rb') as handle:
            return handle.read()

    def test_a_lone_surrogate_never_breaks_the_digests_or_the_commands(self):
        text = ('{"free_messages": true, "actions_auto_allowed": '
                '[{"workflow": "deps.yml", "why": "\\ud800 builds the cloud test image when the lock file changes"}]}')
        self.write('supervision', text)
        self.approve('supervision')          # must not raise
        self.assertTrue(po.flag('supervision', 'free_messages', self.repo), 'approved and still in force')
        values, problems = po.parse('supervision', po.locate('supervision', self.repo)[1])
        self.assertNotIn('actions_auto_allowed', values, 'text that cannot be printed is not a reason')
        self.assertEqual(len(problems), 1, problems)
        for command in ('show', 'check', 'keys', 'approve --note x supervision'):
            r = self.cli(*command.split())
            self.assertNotIn('Traceback', r.stderr, (command, r.stderr))
        self.write('supervision', '{"free_messages": true, "subprojects": {"web": {"paths": ["\\ud800"]}}}')
        shown = self.cli('show')
        self.assertNotIn('Traceback', shown.stderr, 'a surrogate in any other value is shown escaped, not a crash')
        self.assertIn('\\ud800', shown.stdout)
        self.write('supervision', text)
        self.write('supervision', text.replace('deps.yml', 'other.yml'))
        self.assertTrue(po.flag('supervision', 'free_messages', self.repo), 'a decided key changed: still approved')
        self.write('supervision', text.replace('true', 'false', 1))
        self.assertIsNone(po.get('supervision', 'free_messages', self.repo), 'a grant changed: withdrawn')

    def test_an_uncomputable_digest_never_counts_as_approved(self):
        text = '{"free_messages": true}'
        self.write('supervision', text)
        self.approve('supervision')
        with mock.patch.object(po.json, 'dumps', side_effect=ValueError('boom')):
            self.assertEqual(po._content_digests('supervision', text.encode()), (None, None))
        self.write('supervision', '{"free_messages": true, "actions_auto_allowed": []}')
        with mock.patch.object(po, '_content_digests', return_value=(None, None)):
            self.assertFalse(po.flag('supervision', 'free_messages', self.repo))

    def test_a_deeply_nested_file_is_a_problem_not_a_crash(self):
        raw = ('{"free_messages": true, "x": ' + '[' * 60000 + ']' * 60000 + '}').encode()
        values, problems = po.parse('supervision', raw)
        self.assertEqual(values, {})
        self.assertTrue(problems)
        self.assertEqual(po._content_digests('supervision', raw), (None, None))

    def test_accented_text_keeps_the_stored_canonical_form(self):
        data = {'free_messages': True, 'actions_auto_allowed': [{'workflow': 'deps.yml', 'why': REASON + ' — acción'}]}
        canon = lambda obj: po.hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':'),
                                                         ensure_ascii=False).encode('utf-8')).hexdigest()
        self.assertEqual(po._content_digests('supervision', json.dumps(data, ensure_ascii=False).encode()),
                         (canon(data), canon({'free_messages': True})))
        path = self.write('supervision', json.dumps(data, ensure_ascii=False))
        self.approve('supervision')
        self.assertTrue(po.flag('supervision', 'free_messages', self.repo))
        data['actions_auto_allowed'][0]['why'] = 'publica la documentación al etiquetar una versión'
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump(data, handle, ensure_ascii=False)
        self.assertTrue(po.flag('supervision', 'free_messages', self.repo), 'accented text, a decided key changed')

    def test_removing_the_decided_key_with_other_formatting_withdraws_the_grant(self):
        """The written rule: a change of format only (the approved content, other bytes) needs a new approval."""
        path = self.write('supervision', {'free_messages': True})
        self.approve('supervision')
        original = open(path, encoding='utf-8').read()
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump(dict({'free_messages': True}, **DECIDED), handle)
        self.assertTrue(po.flag('supervision', 'free_messages', self.repo))
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write(original)
        self.assertTrue(po.flag('supervision', 'free_messages', self.repo), 'the very bytes approved are back')
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump({'free_messages': True}, handle, indent=2)
        self.assertFalse(po.flag('supervision', 'free_messages', self.repo), 'same content, other bytes: re-approve')

    def legacy_state(self, raw):
        self.put_approvals(json.dumps({self.repo: {'supervision': {'sha256': po.digest(raw), 'ts': 'x'}}}))

    def test_a_read_never_rewrites_a_broken_or_unreadable_approvals_file(self):
        self.write('supervision', {'free_messages': True})
        found = po.locate('supervision', self.repo)
        for broken in ('{not json', '', '[]', '"x"'):
            with self.subTest(broken=broken):
                self.put_approvals(broken)
                before = self.read_approvals()
                po._upgrade(found[2], 'supervision', found[1])
                self.assertFalse(po.approved(found[2], 'supervision', found[1]))
                self.assertEqual(self.read_approvals(), before, 'nothing was written')
        os.chmod(self.approvals_path(), 0o000)
        self.addCleanup(os.chmod, self.approvals_path(), 0o600)
        if os.access(self.approvals_path(), os.R_OK):
            self.skipTest('the file is readable anyway (running as root)')
        po._upgrade(found[2], 'supervision', found[1])
        os.chmod(self.approvals_path(), 0o600)
        self.assertEqual(self.read_approvals(), b'"x"')

    def test_a_failed_read_between_the_check_and_the_upgrade_loses_nothing(self):
        self.write('supervision', {'free_messages': True})
        found = po.locate('supervision', self.repo)
        self.legacy_state(found[1])
        before = self.read_approvals()
        real = po._read_approvals
        calls = []

        def flaky(*args, **kwargs):
            calls.append(1)
            if len(calls) > 1:
                raise po.ApprovalsError('the file could not be read')
            return real(*args, **kwargs)
        with mock.patch.object(po, '_read_approvals', flaky):
            self.assertTrue(po.approved(found[2], 'supervision', found[1]), 'the first read saw the approval')
        self.assertGreater(len(calls), 1)
        self.assertEqual(self.read_approvals(), before, 'the second read failed: nothing was written')

    def test_a_missing_file_is_empty_and_an_approval_creates_it(self):
        self.write('supervision', {'free_messages': True})
        found = po.locate('supervision', self.repo)
        po._upgrade(found[2], 'supervision', found[1])
        self.assertFalse(os.path.exists(self.approvals_path()), 'an upgrade with nothing to upgrade writes nothing')
        po.approve(found[2], 'supervision', found[1], 'n')
        self.assertTrue(po.approved(found[2], 'supervision', found[1]))

    def test_an_explicit_approval_keeps_a_broken_file_aside_and_revoke_refuses_it(self):
        self.write('supervision', {'free_messages': True})
        found = po.locate('supervision', self.repo)
        self.put_approvals('{not json')
        with self.assertRaises(po.ApprovalsError):
            po.revoke(found[2], 'supervision')
        self.assertEqual(self.read_approvals(), b'{not json')
        r = self.cli('revoke', 'supervision')
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertNotIn('Traceback', r.stderr)
        r = self.cli('approve', '--note', 'owner order', 'supervision')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(po.flag('supervision', 'free_messages', self.repo))
        aside = [n for n in os.listdir(os.path.dirname(self.approvals_path())) if n.startswith('approved.json.broken')]
        self.assertEqual(len(aside), 1, aside)
        with open(os.path.join(os.path.dirname(self.approvals_path()), aside[0]), 'rb') as handle:
            self.assertEqual(handle.read(), b'{not json')

    def test_the_write_is_atomic_and_leaves_no_temporary_file(self):
        self.write('supervision', {'free_messages': True})
        found = po.locate('supervision', self.repo)
        po.approve(found[2], 'supervision', found[1], 'first')
        before = self.read_approvals()
        with mock.patch.object(po.json, 'dump', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                po.approve(found[2], 'supervision', found[1], 'second')
        self.assertEqual(self.read_approvals(), before)
        self.assertEqual([n for n in os.listdir(os.path.dirname(self.approvals_path())) if n.endswith('.tmp')], [])


class RunnerOnly(Base):
    """The workflows a project says only a runner can check: always approved one by one, however old the file looks."""

    def test_an_entry_counts_only_once_approved_even_in_an_old_file(self):
        path = self.write('actions-launch', {'runner_only': [ENTRY], 'checks': {'a.yml': {'command': 'make a'}}})
        os.utime(path, (1000, 1000))
        self.assertEqual(po.get('actions-launch', 'runner_only', self.repo, []), [])
        self.assertEqual(po.get('actions-launch', 'checks', self.repo), {'a.yml': {'command': 'make a'}})
        self.assertEqual(po.entries_state('actions-launch', 'runner_only', self.repo)['pending'], [ENTRY])
        self.assertEqual(self.cli('approve', '--entry', ENTRY['workflow'], '--note', 'test').returncode, 0)
        self.assertEqual(po.get('actions-launch', 'runner_only', self.repo, []), [ENTRY])

    def test_an_entry_without_a_reason_is_not_an_entry(self):
        self.write('actions-launch', {'runner_only': [{'workflow': 'a.yml', 'why': 'needed'}, ENTRY]})
        self.assertEqual(po.entries_state('actions-launch', 'runner_only', self.repo)['pending'], [ENTRY])


class Table(unittest.TestCase):
    def test_every_key_has_a_shape_a_class_and_a_meaning(self):
        for piece, keys in po.KEYS.items():
            for key, (shape, kind, meaning) in keys.items():
                self.assertIn(shape, (bool, int, str, dict, list), (piece, key))
                self.assertIn(kind, (po.RESTRICT, po.DECLARE, po.DECIDE, po.GRANT, po.GRANT_EACH), (piece, key))
                self.assertTrue(meaning.strip(), (piece, key))

    def test_every_machine_key_maps_to_a_project_key(self):
        for piece, keys in po.MACHINE_KEYS.items():
            for machine_key, project_key in keys.items():
                self.assertIn(project_key, po.KEYS[piece], (piece, machine_key))

    def test_every_piece_has_a_config_piece_of_the_toolkit(self):
        for piece in po.KEYS:
            self.assertTrue((REPO_ROOT / 'global/config' / f'{piece}.json').is_file(), piece)

    def test_the_readme_names_every_key(self):
        text = (REPO_ROOT / 'README.md').read_text(encoding='utf-8')
        for piece, keys in po.KEYS.items():
            self.assertIn(f'{piece}.json', text, piece)
            for key in keys:
                self.assertIn(f'`{key}`', text, (piece, key))


class Command(Base):
    def test_show_says_what_is_in_force(self):
        self.write('supervision', {'free_messages': True, 'deploy_excluded': True, 'nope': 1})
        out = self.cli('show')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('deploy_excluded = true  [restrict] in force', out.stdout)
        self.assertIn('free_messages = true  [grant] NOT in force', out.stdout)
        self.assertIn("! unknown key 'nope'", out.stdout)
        data = json.loads(self.cli('show', '--json').stdout)
        self.assertEqual(data['project'], self.repo)
        self.assertFalse(data['files'][0]['keys']['free_messages']['effective'])

    def test_check_fails_on_a_wrong_file_and_passes_on_a_right_one(self):
        self.write('cloud-tests', {'excluded': True})
        self.assertEqual(self.cli('check').returncode, 0)
        self.write('supervision', {'free_messages': 'yes'})
        out = self.cli('check')
        self.assertEqual(out.returncode, 1)
        self.assertIn("'free_messages' must be true or false", out.stdout)

    def test_approve_puts_a_grant_in_force_until_the_file_changes(self):
        path = self.write('supervision', {'free_messages': True})
        self.assertEqual(self.cli('approve').returncode, 2, 'a note is required')
        self.assertEqual(self.cli('approve', '--note', ' ').returncode, 2)
        out = self.cli('approve', '--note', 'the owner said so')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('supervision: approved (now in force: free_messages)', out.stdout)
        self.assertIn('[grant] in force', self.cli('show').stdout)
        with open(os.path.join(self.tmp, "state", "approved.json"), encoding="utf-8") as handle:
            state = json.load(handle)
        self.assertEqual(state[self.repo]['supervision']['note'], 'the owner said so')
        with open(path, 'w') as handle:
            handle.write('{"free_messages": true, "deploy_excluded": true}')
        self.assertIn('[grant] NOT in force', self.cli('show').stdout)

    def test_approve_refuses_a_wrong_file_and_an_absent_piece(self):
        self.write('supervision', {'free_messages': True, 'nope': 1})
        out = self.cli('approve', '--note', 'x')
        self.assertEqual(out.returncode, 1)
        self.assertIn('not approved, fix the file first', out.stdout)
        self.assertEqual(self.cli('approve', '--note', 'x', 'stores').returncode, 1)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'state', 'approved.json')))

    def test_revoke_takes_the_grant_back(self):
        self.write('supervision', {'free_messages': True})
        self.cli('approve', '--note', 'x')
        out = self.cli('revoke', 'supervision')
        self.assertIn('supervision: approval removed', out.stdout)
        self.assertIn('[grant] NOT in force', self.cli('show').stdout)
        self.assertIn('was not approved', self.cli('revoke', 'supervision').stdout)

    def test_outside_a_project_it_says_so(self):
        loose = os.path.join(self.home, 'loose')
        os.makedirs(loose)
        for command in ('show', 'check', 'path'):
            out = self.cli(command, cwd=loose)
            self.assertEqual(out.returncode, 1, command)
            self.assertIn('is not inside a project', out.stderr)

    def test_path_and_keys(self):
        self.assertEqual(self.cli('path').stdout.strip(), os.path.join(self.repo, po.DIR))
        self.assertEqual(self.cli('path', 'stores').stdout.strip(), os.path.join(self.repo, po.DIR, 'stores.json'))
        table = json.loads(self.cli('keys', '--json').stdout)
        self.assertEqual(table['supervision']['free_messages']['class'], 'grant')
        self.assertEqual(table['fallback-mode']['stay_on_plan']['class'], 'grant')
        self.assertEqual(table['fallback-mode']['stay_on_plan']['shape'], 'true/false')
        self.assertEqual(self.cli().returncode, 2)

    def test_machine_lists_the_entries_that_select_one_project(self):
        os.makedirs(os.path.join(self.tmp, 'config'))
        with open(os.path.join(self.tmp, 'config', 'cloud-tests.json'), 'w') as handle:
            json.dump({'excluded_paths': [self.repo], 'excluded_names': ['by-name'], 'excluded_owners': ['an-owner']},
                      handle)
        with open(os.path.join(self.tmp, 'config', 'supervision.json'), 'w') as handle:
            json.dump({'free_message_projects': [self.repo], 'subprojects': {'by-name': {}}}, handle)
        rows = json.loads(self.cli('machine', '--json').stdout)
        by_entry = {(row['piece'], row['machine_key'], row['entry']): row for row in rows}
        self.assertEqual(by_entry[('cloud-tests', 'excluded_paths', self.repo)]['file'],
                         os.path.join(self.repo, po.DIR, 'cloud-tests.json'))
        self.assertIsNone(by_entry[('cloud-tests', 'excluded_names', 'by-name')]['file'])
        self.assertEqual(by_entry[('supervision', 'free_message_projects', self.repo)]['class'], 'grant')
        self.assertNotIn('an-owner', json.dumps(rows), 'an owner is a policy of the machine, not one project')
        text = self.cli('machine').stdout
        self.assertIn('then `project-override approve` there', text)
        self.assertIn('names no project folder', text)

    def test_machine_with_nothing_to_say(self):
        self.assertIn('selects no single project', self.cli('machine').stdout)


if __name__ == '__main__':
    unittest.main()
