"""The role of a work session: its record, who it concerns, what is a product file, the signals, and who may change the
role (SR1, SR3, SR6 to SR9, SR12, SR21, SR22, SR24 of supervised-session-roles)."""
import importlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_supervised_skills_gate import ENTRY, LIB, SkillsBase

PENDING = 'Gaps pending (mejora + apply): 0\n'


def library(name='_roles_under_test'):
    """The supervision package under a name of its own, with the toolkit's defaults and not this machine's configuration."""
    if name not in sys.modules:
        where = os.path.join(LIB, 'supervisor')
        with tempfile.TemporaryDirectory() as empty, mock.patch.dict(os.environ, {'CLAUDE_TOOLKIT_CONFIG_DIR': empty}):
            spec = importlib.util.spec_from_file_location(name, os.path.join(where, '__init__.py'), submodule_search_locations=[where])
            sys.modules[name] = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(sys.modules[name])
            importlib.import_module(name + '.settings')
            importlib.import_module(name + '.work_role')
    return sys.modules[name]


work_role = library().work_role
work_steps = library().work_steps


def work_role_cmd():
    return importlib.import_module(library().__name__ + '.work_role_cmd')


class RoleBase(SkillsBase):
    """The project `demo` on the branch main, with a prepared change `old` integrated, and a linked worktree on `fix/y`."""

    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ, self.env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.git('branch', '-M', 'main')
        self.write(os.path.join(self.repo, '.gitignore'), 'build/\n.claude/worktrees/\n')
        self.write(os.path.join(self.repo, 'src/a.py'), '1\n')
        self.prepare(self.repo, 'old', run=False)
        self.commit('start')
        self.tree = self.worktree('fix/y')

    def git(self, *args, cwd=None, ok=(0,)):
        done = subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.test', *args], cwd=cwd or self.repo,
                              env=self.env, capture_output=True, text=True)
        self.assertIn(done.returncode, ok, done.stderr)
        return done.stdout

    def commit(self, text, cwd=None):
        self.git('add', '-A', cwd=cwd)
        self.git('commit', '-qm', text, cwd=cwd)

    def worktree(self, branch, *base):
        path = os.path.join(self.tmp, 'trees', branch.replace('/', '-'))
        self.git('worktree', 'add', '-q', '-b', branch, path, *base)
        return path

    def prepare(self, top, slug, verify=True, gaps=True, ready=True, run=False, tasks='- [x] 1\n- [ ] 2\n'):
        """A change with the files its steps leave."""
        files = {'proposal.md': '# p\n', 'specs/a/spec.md': '# s\n', 'tasks.md': tasks}
        files.update({'VERIFY.md': '# v\n\n| R1 | test |\n'} if verify else {})
        files.update({'GAPS.md': PENDING} if gaps else {})
        files.update({'READY-TO-APPLY.md': f'# READY\n\n{work_steps.READY_LINE}\n'} if ready else {})
        files.update({'RUN-LOOP.md': '| Field | Value |\n|---|---|\n| Verdict | `READY TO DEPLOY` |\n'} if run else {})
        for name, text in files.items():
            self.write(os.path.join(top, 'openspec/changes', slug, name), text)

    def known(self, cli='cli-a', cwd=None):
        return work_role.Session(cli, cwd or self.repo)

    def place(self, path):
        return work_role.place_of(work_steps.real(path), work_role.locks())

    def record(self, session='local_a'):
        return work_role.read(session)

    def role(self, *args, session='cli-a', cwd=None):
        """`supervisor-lock role …` typed in a session."""
        return subprocess.run([sys.executable, ENTRY, 'role', *args], capture_output=True, text=True, timeout=60,
                              cwd=cwd or self.repo, env=dict(self.env, CLAUDE_CODE_SESSION_ID=session))

    def typed(self, text='otra cosa', session='cli-a', cwd=None, ago_s=5):
        """The developer writes in the session: a transcript where the readers look for it."""
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - ago_s))
        folder = ''.join(c if c.isalnum() else '-' for c in (cwd or self.repo))
        self.write(os.path.join(self.env['SUPERVISOR_PROJECTS_DIR'], folder, f'{session}.jsonl'),
                   json.dumps({'type': 'user', 'timestamp': stamp, 'uuid': 'u1', 'origin': {'kind': 'human'},
                               'sessionId': session, 'message': {'role': 'user', 'content': text}}) + '\n')


class StoreTest(RoleBase):
    def test_twenty_writers_lose_nothing(self):
        script = ('import sys; sys.path.insert(0, sys.argv[1]); from supervisor import work_role as w\n'
                  'w.change(["local_a", "cli-a"], lambda r: r.setdefault("n", {}).update({sys.argv[2]: 1}))')
        runs = [subprocess.Popen([sys.executable, '-c', script, LIB, str(n)], env=self.env, stderr=subprocess.PIPE)
                for n in range(20)]
        for run in runs:
            self.assertEqual((run.communicate()[1], run.returncode), (b'', 0))
        self.assertEqual(set(self.record()['n']), {str(n) for n in range(20)})

    def test_a_record_moves_to_the_app_id_and_survives_another_cli_id(self):
        work_role.change(['cli-a'], lambda rec: rec.update(role='feature'))
        self.assertIsNone(self.record('local_a'))
        work_role.change(['local_a', 'cli-a'], lambda rec: rec.update(slug='x'))
        self.assertEqual((self.record('local_a'), self.record('cli-a')), ({'role': 'feature', 'slug': 'x'}, None))
        self.session('cli-new', 'local_a', self.repo)
        self.assertEqual(work_role.read(*self.known('cli-new').ids)['slug'], 'x')

    def test_nothing_is_written_when_nothing_changed(self):
        work_role.change(['local_a'], lambda rec: None)
        self.assertIsNone(self.record())
        work_role.change(['local_a'], lambda rec: rec.update(role='support'))
        path = os.path.join(work_role.folder(), 'local_a.json')
        before = os.stat(path).st_mtime_ns
        work_role.change(['local_a'], lambda rec: rec.update(role='support'))
        self.assertEqual(os.stat(path).st_mtime_ns, before)

    def test_an_unreadable_record_is_none_and_an_unreadable_store_is_an_error(self):
        for text in ('{', '[]', '', '"x"'):
            self.write(os.path.join(work_role.folder(), 'local_a.json'), text)
            self.assertIsNone(self.record(), text)
        work_role.change(['local_a'], lambda rec: rec.update(role='support'))
        self.assertEqual(self.record(), {'role': 'support'})
        os.unlink(os.path.join(work_role.folder(), 'local_a.json'))
        os.mkdir(os.path.join(work_role.folder(), 'local_a.json'))
        with self.assertRaises(OSError):
            self.record()

    def test_an_id_that_is_not_a_file_name_is_never_used(self):
        self.assertIsNone(work_role.read('../locks/x', None, 3, ''))
        self.assertEqual(work_role.change(['../x', None], lambda rec: rec.update(role='support')), {})

    def test_a_busy_store_gives_up(self):
        with mock.patch.object(work_role, 'LOCK_WAIT_S', 0.05), work_role._Locked():
            with self.assertRaises(TimeoutError):
                work_role.change(['local_a'], lambda rec: rec.update(role='support'))

    def test_old_records_go(self):
        for name, days in (('local_old', 181), ('local_kept', 179)):
            work_role.change([name], lambda rec: rec.update(role='support'))
            os.utime(os.path.join(work_role.folder(), name + '.json'), (time.time() - days * 86400,) * 2)
        work_role.change(['local_new'], lambda rec: rec.update(role='support'))
        self.assertEqual([bool(self.record(n)) for n in ('local_old', 'local_kept', 'local_new')], [False, True, True])


class WhoTest(RoleBase):
    def concerned(self, cli='cli-a', path=None, cwd=None):
        place = self.place(path or os.path.join(self.repo, 'src/a.py'))
        shutil.rmtree(os.path.join(work_role.folder(), 'who'), ignore_errors=True)
        return place is not None and self.known(cli, cwd).concerns(place.lock)

    def test_a_work_session_whoever_opened_it(self):
        self.assertTrue(self.concerned())
        self.session('cli-c', 'local_c', self.repo, app={'spawnedFrom': {'sessionId': 'local_sup'}})
        self.assertTrue(self.concerned('cli-c'))
        self.assertTrue(self.concerned('cli-nobody-knows'))

    def test_the_project_is_the_one_of_the_file(self):
        self.session('cli-o', 'local_o', self.elsewhere, app={'spawnedFrom': {'sessionId': 'local_sup'}})
        self.assertTrue(self.concerned('cli-o', cwd=self.elsewhere))
        self.assertFalse(self.concerned('cli-o', os.path.join(self.elsewhere, 'a.py')))      # the child of a supervisor too
        self.assertTrue(self.concerned(path=os.path.join(self.tree, 'src/new/b.py')))
        self.assertFalse(self.concerned(path=os.path.join(self.tmp, 'note.md')))

    def test_a_lock_of_any_age_and_no_lock(self):
        self.heartbeat(hours_ago=30 * 24)
        self.assertTrue(self.concerned())
        self.assertFalse(self.concerned('cli-sup'))
        os.unlink(self.lock_file)
        self.assertFalse(self.concerned())

    def test_a_folder_without_git(self):
        folder = self.mkdir('plain/openspec')[:-len('/openspec')]
        self.lock(checkout=folder, common_dir=None)
        self.assertTrue(self.concerned(path=os.path.join(folder, 'a.txt')))
        self.assertFalse(self.concerned())
        inner = self.repository('plain/inner')
        self.assertEqual(self.place(os.path.join(inner, 'a.py')).top, inner)

    def test_who_is_outside(self):
        self.lock(mailbox='local_q', closer='local_c', reports='local_r')
        for local in ('local_q', 'local_c', 'local_r'):
            self.session(local.replace('local_', 'cli-'), local, self.repo)
            self.assertFalse(self.concerned(local.replace('local_', 'cli-')), local)
        self.session('cli-h', 'local_h', self.repo, entrypoint='sdk-cli')
        self.assertFalse(self.concerned('cli-h'))
        with mock.patch.dict(os.environ, CLAUDE_CODE_ENTRYPOINT='sdk-cli'):
            self.assertFalse(self.concerned())
        self.write(os.path.join(self.sup, 'usage-role.json'), {'session_id': 'local_a', 'cli_session_id': 'cli-a'})
        self.assertFalse(self.concerned())

    def test_a_project_in_fallback_mode(self):
        self.write(os.path.join(self.home, '.claude/scripts/fallback-mode'), '#!/bin/sh\n')
        self.write(os.path.join(self.home, '.claude/state/fallback-mode/state.json'),
                   {'mode': 'fallback', 'episode': 1, 'written_at': time.time()})
        self.assertFalse(self.concerned())

    def test_the_answer_is_kept_until_a_lock_changes_hands(self):
        place = self.place(os.path.join(self.repo, 'src/a.py'))
        self.assertTrue(self.known().concerns(place.lock))
        with mock.patch.object(work_role.Session, '_look', side_effect=AssertionError('read again')):
            self.assertTrue(self.known().concerns(place.lock))
            self.heartbeat(hours_ago=1)
            self.assertTrue(self.known().concerns(place.lock))
        self.lock(session_id='local_a')
        self.assertFalse(self.known().concerns(place.lock))

    def test_who_opened_it_is_known_after_detaching_and_archiving(self):
        app = {'spawnedFrom': {'sessionId': 'local_p'}, 'lineageDetached': True}
        self.session('cli-c', 'local_c', self.repo, app=app)
        self.assertEqual((self.known('cli-c').parent, self.known('cli-c').app), ('local_p', 'local_c'))
        os.unlink(os.path.join(self.app, 'local_c.json'))
        os.unlink(os.path.join(self.cli, 'cli-c.json'))
        self.lock(mailbox='local_new')
        self.assertEqual((self.known('cli-c').parent, self.known('cli-c').app), ('local_p', 'local_c'))


class ProductFileTest(RoleBase):
    def product(self, path):
        place = self.place(path)
        return place is not None and work_role.is_product(place)

    def test_files_of_a_checkout(self):
        for path, expected in (('src/a.py', True), ('src/new/deep/b.py', True), ('README.md', True), ('openspec/specs/a/spec.md', True),
                               ('openspec/changes/x/proposal.md', False), ('openspec/changes', False),
                               ('openspec/changes/archive/2026-01-01-x/tasks.md', False), ('build/out.js', False),
                               ('.git/config', False), ('', False)):
            for top in (self.repo, self.tree):
                self.assertEqual(self.product(os.path.join(top, path)), expected, path)

    def test_the_checkout_is_the_one_of_the_file(self):
        place = self.place(os.path.join(self.tree, 'src/new.py'))
        self.assertEqual((place.top, place.linked, place.tree), (self.tree, True, self.tree))
        inside = os.path.join(self.repo, '.claude/worktrees/z')
        self.git('worktree', 'add', '-q', '--detach', inside)
        self.assertEqual(self.place(os.path.join(inside, 'src/a.py')).top, inside)
        self.assertTrue(self.product(os.path.join(inside, 'src/a.py')))

    def test_a_link_is_judged_where_it_is_and_through_its_folder(self):
        os.symlink(os.path.join(self.repo, 'src'), os.path.join(self.tmp, 'link'))
        self.assertTrue(self.product(os.path.join(self.tmp, 'link', 'a.py')))
        self.assertFalse(self.product(os.path.join(self.tmp, 'link')))

    def test_a_nested_openspec(self):
        self.mkdir('demo/app/openspec/changes/x')
        self.assertFalse(self.product(os.path.join(self.repo, 'app/openspec/changes/x/proposal.md')))
        self.assertEqual(self.place(os.path.join(self.repo, 'app/src/z.py')).tree, os.path.join(self.repo, 'app'))
        self.assertEqual(self.place(os.path.join(self.repo, 'src/z.py')).tree, self.repo)

    def test_free_paths(self):
        with mock.patch.dict(library().settings.CONFIG, session_role_free_paths=['docs/notes/*']):
            self.assertFalse(self.product(os.path.join(self.repo, 'docs/notes/a.md')))
            self.assertTrue(self.product(os.path.join(self.repo, 'docs/a.md')))

    def test_outside(self):
        self.assertFalse(self.product(os.path.join(self.tmp, 'x.py')))
        self.assertFalse(self.product(os.path.join(self.elsewhere, 'x.py')))


class SignalTest(RoleBase):
    def found(self, top, rec=None):
        return [(one['kind'], os.path.basename(one['value']) if one['kind'] == 'change' else one['value'])
                for one in work_role.signals(rec or {}, self.place(os.path.join(top, 'src/a.py')))]

    def test_the_branch(self):
        self.assertEqual(self.found(self.tree), [])
        self.assertEqual(self.found(self.worktree('feature/x')), [('branch', 'feature/x')])
        self.assertEqual(self.found(self.worktree('feat/x')), [('branch', 'feat/x')])
        self.git('switch', '-q', '-c', 'feature/main-checkout')
        self.assertEqual(self.found(self.repo), [('branch', 'feature/main-checkout')])

    def test_a_new_change_of_a_worktree(self):
        self.prepare(self.tree, 'mine')
        self.assertEqual(self.found(self.tree), [('change', 'mine')])
        self.commit('mine', cwd=self.tree)
        self.assertEqual(self.found(self.tree), [('change', 'mine')])
        self.git('merge', '-q', 'fix/y')
        shutil.rmtree(os.path.join(work_role.folder(), 'who'))                 # the answer lasts five minutes
        self.assertEqual(self.found(self.tree), [])

    def test_a_change_that_another_integration_branch_has(self):
        self.git('switch', '-q', '-c', 'develop')
        self.prepare(self.repo, 'ahead')
        self.commit('ahead')
        self.assertEqual(self.found(self.worktree('fix/z', 'develop')), [])

    def test_the_main_checkout_counts_only_what_this_session_created(self):
        self.prepare(self.repo, 'theirs')
        self.assertEqual(self.found(self.repo), [])
        rec = {}
        place = self.place(os.path.join(self.repo, 'openspec/changes/mine/proposal.md'))
        work_role.note_created(rec, place, 'mine')
        self.assertEqual(self.found(self.repo, rec), [])                       # not on disk yet
        self.prepare(self.repo, 'mine')
        self.assertEqual(self.found(self.repo, rec), [('change', 'mine')])

    def test_a_folder_without_git_counts_what_this_session_created(self):
        folder = self.mkdir('plain/openspec/changes/mine')[:-len('/openspec/changes/mine')]
        self.lock(checkout=folder, common_dir=None)
        rec = {'created_changes': [os.path.join(folder, 'openspec/changes/mine')]}
        self.assertEqual((self.found(folder), self.found(folder, rec)), ([], [('change', 'mine')]))

    def test_what_was_released_is_silent(self):
        tree = self.worktree('feature/x')
        self.prepare(tree, 'mine')
        rec = {'released': [{'kind': 'branch', 'value': '*'}]}
        self.assertEqual(self.found(tree, rec), [('change', 'mine')])
        rec['released'].append({'kind': 'change', 'value': os.path.join(tree, 'openspec/changes/mine')})
        self.assertEqual(self.found(tree, rec), [])


class TransitionTest(RoleBase):
    def setUp(self):
        super().setUp()
        self.rec = {}
        self.feature = self.worktree('feature/x')

    def judge(self, top=None, rec=None):
        return work_role.judge(self.rec if rec is None else rec, self.place(os.path.join(top or self.tree, 'src/a.py')))

    def state(self, top=None):
        found = self.judge(top)
        return found.state, self.rec.get('role')

    def test_no_role(self):
        self.assertEqual(self.state(), ('none', None))
        self.assertEqual(self.rec, {})

    def test_support_stays_without_a_signal(self):
        work_role.set_role(self.rec, 'support', 'self', 'small')
        self.assertEqual(self.state(), ('support', 'support'))
        self.assertEqual((self.rec['by'], self.rec['why'], self.rec['history'][0]['role']), ('self', 'small', 'support'))

    def test_a_branch_forces_a_feature_from_none_and_from_support(self):
        self.assertEqual(self.state(self.feature), ('nochange', 'feature'))
        self.assertEqual(self.rec['signal'], {'kind': 'branch', 'value': 'feature/x'})
        self.rec = {}
        work_role.set_role(self.rec, 'support', 'self', 'small')
        self.assertEqual(self.state(self.feature), ('nochange', 'feature'))
        self.assertEqual(self.rec['by'], 'signal')

    def test_a_new_change_forces_a_feature_and_is_its_change(self):
        work_role.set_role(self.rec, 'support', 'self', 'small')
        self.prepare(self.tree, 'mine', gaps=False)
        found = self.judge()
        self.assertEqual((found.state, found.slug, work_steps.missing(found.steps), found.forced['kind']),
                         ('blocked', 'mine', ['repasa-spec', 'run-spec'], 'change'))
        self.assertEqual(self.rec['signal']['kind'], 'change')
        self.prepare(self.tree, 'mine')
        self.assertEqual(self.state(), ('ready', 'feature'))

    def test_the_release_of_a_wrong_feature_and_a_signal_after_it(self):
        self.judge(self.feature)
        work_role.grant_support(self.rec, 'supervisor', 'a typo', 'local_sup')
        self.assertEqual(self.state(self.feature), ('support', 'support'))
        one, = self.rec['released']
        self.assertEqual((one['kind'], one['value'], one['by'], one['why']), ('branch', 'feature/x', 'supervisor', 'a typo'))
        self.assertEqual(self.rec['by_id'], 'local_sup')
        self.prepare(self.feature, 'mine', verify=False)
        self.assertEqual(self.state(self.feature), ('blocked', 'feature'))

    def test_a_release_covers_what_stands_now_and_nothing_later(self):
        self.prepare(self.feature, 'mine', verify=False)
        place = self.place(os.path.join(self.feature, 'src/a.py'))
        self.assertEqual(self.state(self.feature), ('blocked', 'feature'))
        work_role.grant_support(self.rec, 'developer', 'x', place=place)
        self.assertEqual({one['kind'] for one in self.rec['released']}, {'branch', 'change'})
        self.assertEqual(self.state(self.feature), ('support', 'support'))
        self.prepare(self.feature, 'later', verify=False)
        self.assertEqual(self.state(self.feature), ('blocked', 'feature'))

    def test_support_given_beforehand_covers_one_branch_and_no_change(self):
        work_role.grant_support(self.rec, 'supervisor', 'a small one')
        self.assertEqual(self.state(self.feature), ('support', 'support'))
        self.assertEqual([one['value'] for one in self.rec['released']], ['feature/x'])
        self.assertEqual(self.state(self.worktree('feature/z')), ('nochange', 'feature'))
        self.rec = {}
        work_role.grant_support(self.rec, 'supervisor', 'a small one')
        self.prepare(self.feature, 'mine', verify=False)
        self.assertEqual(self.state(self.feature), ('blocked', 'feature'))

    def test_a_new_order_leaves_support_to_be_confirmed(self):
        work_role.set_role(self.rec, 'support', 'self', 'small')
        work_role.new_order(self.rec)
        found = self.judge()
        self.assertEqual((found.state, found.why, self.rec['role']), ('none', 'order', 'support'))
        work_role.set_role(self.rec, 'support', 'self', 'the next one')
        self.assertEqual(self.state(), ('support', 'support'))

    def test_a_new_order_leaves_an_unfinished_feature_alone(self):
        work_role.set_role(self.rec, 'feature', 'self', slug='old')
        self.assertEqual(self.state(), ('ready', 'feature'))
        work_role.new_order(self.rec)
        self.assertEqual(self.state(), ('ready', 'feature'))

    def finish(self):
        """The change `mine` is worked on in feature/x until its last task."""
        self.prepare(self.feature, 'mine')
        self.judge(self.feature)
        work_role.remember_home(self.rec, self.place(os.path.join(self.feature, 'src/a.py')))
        self.write(os.path.join(self.feature, 'openspec/changes/mine/tasks.md'), '- [x] 1\n- [ ] 2 [prod-verify]\n')

    def test_a_finished_feature_covers_its_last_fixes_until_another_order(self):
        self.finish()
        self.assertEqual(self.state(self.feature), ('ready', 'feature'))
        work_role.new_order(self.rec)
        found = self.judge(self.feature)
        self.assertEqual((found.state, found.why), ('none', 'order'))

    def test_a_small_fix_after_the_feature_on_its_branch(self):
        self.finish()
        work_role.new_order(self.rec)
        work_role.set_role(self.rec, 'support', 'self', 'a fix')
        self.assertEqual({(one['kind'], one['by']) for one in self.rec['released']}, {('branch', 'finished'), ('change', 'finished')})
        self.assertEqual(self.state(self.feature), ('support', 'support'))

    def test_a_second_feature_owes_the_steps_of_another_change(self):
        self.finish()
        work_role.new_order(self.rec)
        work_role.set_role(self.rec, 'feature', 'self', 'another')
        self.assertIsNone(self.rec.get('slug'))
        self.assertEqual(self.state(self.feature), ('nochange', 'feature'))
        self.prepare(self.feature, 'second', verify=False)
        found = self.judge(self.feature)
        self.assertEqual((found.state, found.slug), ('blocked', 'second'))

    def test_an_archived_feature_is_finished(self):
        self.finish()
        changes = os.path.join(self.feature, 'openspec/changes')
        os.makedirs(os.path.join(changes, 'archive'))
        os.rename(os.path.join(changes, 'mine'), os.path.join(changes, 'archive/2026-01-02-mine'))
        self.assertEqual(self.state(self.feature), ('ready', 'feature'))
        work_role.new_order(self.rec)
        self.assertEqual(self.judge(self.feature).state, 'none')

    def test_a_support_given_by_a_feature_session(self):
        def parent(rec):
            work_role.set_role(rec, 'feature', 'self', slug='mine')
            work_role.remember_home(rec, self.place(os.path.join(self.feature, 'src/a.py')))
        self.prepare(self.feature, 'mine', verify=False)
        work_role.change(['local_p'], parent)
        work_role.set_role(self.rec, 'support', 'brief', 'a piece', 'local_p', under='local_p')
        found = self.judge()
        self.assertEqual((found.state, found.slug, found.under), ('blocked', 'mine', 'local_p'))
        self.prepare(self.feature, 'mine')
        self.assertEqual(self.state(), ('support', 'support'))
        self.prepare(self.feature, 'mine')
        work_role.change(['local_p'], lambda rec: rec.update(under='local_p', role='support'))      # a loop ends
        self.assertEqual(self.state(), ('support', 'support'))


class WhichChangeTest(RoleBase):
    """SR12."""

    def judge(self, rec, top=None):
        return work_role.judge(rec, self.place(os.path.join(top or self.tree, 'src/a.py')))

    def test_several_new_ones_are_asked_about_and_one_is_enough(self):
        self.prepare(self.tree, 'one'), self.prepare(self.tree, 'two')
        rec = {}
        work_role.set_role(rec, 'feature', 'self')
        found = self.judge(rec)
        self.assertEqual((found.state, found.options), ('choose', ['one', 'two']))
        work_role.set_role(rec, 'feature', 'self', slug='two')
        self.assertEqual(self.judge(rec).state, 'ready')

    def test_another_one_that_appears_is_asked_about(self):
        rec = {}
        work_role.set_role(rec, 'feature', 'self', slug='old')
        self.assertEqual(self.judge(rec).state, 'ready')
        self.prepare(self.tree, 'second')
        found = self.judge(rec)
        self.assertEqual((found.state, found.options), ('choose', ['old', 'second']))
        work_role.set_role(rec, 'feature', 'self', slug='second')
        self.assertEqual(self.judge(rec).state, 'ready')

    def test_another_one_created_before_the_first_edit_too(self):
        rec = {}
        work_role.set_role(rec, 'feature', 'self', slug='old')
        work_role.note_created(rec, self.place(os.path.join(self.tree, 'openspec/changes/second/proposal.md')), 'second')
        self.prepare(self.tree, 'second')
        self.assertEqual(self.judge(rec).state, 'choose')

    def test_an_integrated_one_with_open_tasks_needs_no_gaps_file(self):
        rec = {}
        self.prepare(self.repo, 'plain', gaps=False)
        os.unlink(os.path.join(self.repo, 'openspec/changes/old/GAPS.md'))
        self.commit('no gaps')
        work_role.set_role(rec, 'feature', 'self', slug='old')
        self.assertEqual(self.judge(rec, self.worktree('fix/w', 'main')).state, 'ready')

    def test_one_that_is_nowhere_and_none(self):
        rec = {}
        work_role.set_role(rec, 'feature', 'self', slug='ghost')
        found = self.judge(rec)
        self.assertEqual((found.state, found.why, work_steps.missing(found.steps)),
                         ('blocked', 'missing', ['prepara-tarea', 'repasa-spec', 'run-spec']))
        rec = {}
        work_role.set_role(rec, 'feature', 'self')
        self.assertEqual(self.judge(rec).state, 'nochange')

    def test_no_openspec_no_steps(self):
        shutil.rmtree(os.path.join(self.tree, 'openspec'))
        rec = {}
        work_role.set_role(rec, 'feature', 'self')
        self.assertEqual(self.judge(rec).state, 'nosteps')


class RoleCommandTest(RoleBase):
    def ok(self, *args, **where):
        done = self.role(*args, **where)
        self.assertEqual((done.returncode, done.stderr), (0, ''), done.stdout)
        return done.stdout

    def refused(self, *args, **where):
        done = self.role(*args, **where)
        self.assertEqual((done.returncode, done.stdout), (3, ''), done.stderr)
        return done.stderr

    def test_without_a_role_it_shows_the_record(self):
        self.assertIn('sin declarar', self.ok())
        self.assertIsNone(self.record())
        self.ok('support', '--why', 'a small fix')
        self.assertIn('a small fix', self.ok())
        self.assertEqual(json.loads(self.ok('--json'))['role'], 'support')

    def test_what_a_session_declares_for_itself(self):
        self.assertEqual(self.role('support').returncode, 2)
        self.assertEqual(self.role('support', '--why', ' ').returncode, 2)
        self.ok('support', '--why', 'small')
        self.assertEqual((self.record()['role'], self.record()['by']), ('support', 'self'))
        self.ok('feature')
        self.assertIn('--session', self.refused('support', '--why', 'small'))
        self.assertEqual(self.record()['role'], 'feature')

    def test_the_new_order_is_covered(self):
        self.ok('support', '--why', 'small')
        work_role.change(['local_a'], work_role.new_order)
        self.assertIn('por confirmar', self.ok())
        self.ok('support', '--why', 'the next one')
        self.assertNotIn('por confirmar', self.ok())

    def test_support_with_a_signal_in_sight(self):
        tree = self.worktree('feature/x')
        self.assertIn('feature/x', self.refused('support', '--why', 'small', cwd=tree))
        self.prepare(self.tree, 'mine')
        self.assertIn('mine', self.refused('support', '--why', 'small', cwd=self.tree))
        self.assertIsNone(self.record())

    def test_the_slug(self):
        self.ok('feature', '--slug', 'old')
        self.assertEqual(self.record()['slug'], 'old')
        self.refused('feature', '--slug', 'ghost')
        self.assertEqual(self.role('feature', '--slug', '../x').returncode, 3)
        self.assertEqual(self.role('support', '--slug', 'old', '--why', 'x').returncode, 2)
        self.prepare(self.tree, 'mine')
        self.ok('feature', '--slug', 'mine')                       # in another worktree of the project
        self.prepare(self.repo, 'done', tasks='- [x] 1\n- [ ] 2 [prod-verify]\n')
        self.assertIn('done', self.refused('feature', '--slug', 'done'))
        self.assertEqual(self.record()['slug'], 'mine')

    def test_the_supervisor_gives_and_releases(self):
        tree = self.worktree('feature/x')
        work_role.settle(self.known(), self.place(os.path.join(tree, 'src/a.py')),
                         lambda rec, found: work_role.remember_home(rec, self.place(os.path.join(tree, 'src/a.py'))))
        self.assertEqual(self.record()['role'], 'feature')
        self.assertEqual(self.role('support', '--session', 'local_a', session='cli-sup').returncode, 2)
        self.ok('support', '--session', 'local_a', '--why', 'a typo', session='cli-sup')
        rec = self.record()
        self.assertEqual((rec['role'], rec['by'], rec['by_id'], rec['why']), ('support', 'supervisor', 'local_sup', 'a typo'))
        self.assertEqual(rec['released'][0]['value'], 'feature/x')
        self.ok('feature', '--session', 'cli-a', '--slug', 'old', session='cli-sup')
        self.assertEqual((self.record()['by'], self.record()['slug']), ('supervisor', 'old'))

    def test_the_owner_counts_at_any_age_and_only_for_its_project(self):
        self.heartbeat(hours_ago=24 * 30)
        self.ok('support', '--session', 'local_a', '--why', 'x', session='cli-sup')
        self.session('cli-b', 'local_b', self.repo)
        self.refused('support', '--session', 'local_a', '--why', 'x', session='cli-b')
        self.refused('feature', '--session', 'local_a', session='cli-b')
        self.session('cli-o', 'local_o', self.elsewhere)
        self.refused('support', '--session', 'local_o', '--why', 'x', session='cli-sup')

    def test_the_words_of_the_developer(self):
        self.ok('feature')
        self.assertIn('no encuentro', self.refused('support', '--order', 'es de apoyo'))
        self.typed('Esto es de apoyo', ago_s=3 * 3600)
        self.refused('support', '--order', 'es de apoyo')
        self.typed('Oye: esto  es de\napoyo, no una feature. Sigue')
        self.ok('support', '--order', 'Es de apoyo, no una feature')
        self.assertEqual((self.record()['by'], self.record()['why']), ('developer', 'Es de apoyo, no una feature'))

    def test_words_he_did_not_write_are_not_his(self):
        self.ok('feature')
        self.typed('Haz la feature completa de facturas con soporte de PDF, y ok')
        for words in ('es de apoyo', 'soporte', 'soporte de', 'con soporte PDF', 'facturas con soporte de PD', 'apoyo …'):
            self.assertIn('no aparecen', self.refused('support', '--order', words), words)
        self.assertEqual(self.record()['role'], 'feature')
        self.typed('Es apoyo.')                     # a short quote is his when it is all he wrote
        self.ok('support', '--order', 'es apoyo')

    def test_words_that_do_not_name_support_grant_none(self):
        self.ok('feature')
        self.typed('Haz la feature. Es un arreglo pequeño')
        for words in ('Haz la feature', 'es un arreglo pequeño', 'Haz la feature. Es un arreglo pequeño', '…'):
            self.assertIn('apoyo, soporte o support', self.refused('support', '--order', words), words)
        self.assertEqual(self.record()['role'], 'feature')
        self.ok('feature', '--order', 'haz la feature')
        for said in ('Pásala a soporte ya', 'make it support now'):
            self.typed(said)
            self.ok('support', '--order', said)
            self.ok('feature')

    def test_what_the_app_writes_is_not_his(self):
        self.ok('feature')
        self.typed('hola')                          # he is here
        path = work_role_cmd().transcripts.session_files('cli-a', self.repo)[0]
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - 5))
        texts = ('[Request interrupted by user]', '[Request interrupted by user for tool use]', 'A brief: this is support work')
        with open(path, 'a', encoding='utf-8') as fh:
            for text in texts:                      # none of them says that a person typed it
                fh.write(json.dumps({'type': 'user', 'timestamp': stamp, 'uuid': text, 'sessionId': 'cli-a',
                                     'message': {'role': 'user', 'content': [{'type': 'text', 'text': text}]}}) + '\n')
        for text in texts:
            self.refused('support', '--order', text)
        self.assertEqual(work_role_cmd().human_turns.typed_since(path, time.time() - 60), ['hola'])

    def test_the_words_may_be_in_an_older_message_of_the_window(self):
        self.ok('feature')
        self.typed('Pásala a apoyo, que es un arreglo', ago_s=120)
        path = work_role_cmd().transcripts.session_files('cli-a', self.repo)[0]
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - 5))
        with open(path, 'a', encoding='utf-8') as fh:
            for origin, text in (({'kind': 'human'}, '¿cómo vas?'), ({'kind': 'peer'}, 'the supervisor says it is support work')):
                fh.write(json.dumps({'type': 'user', 'timestamp': stamp, 'uuid': text, 'origin': origin, 'sessionId': 'cli-a',
                                     'message': {'role': 'user', 'content': text}}) + '\n')
        self.assertIn('no aparecen', self.refused('support', '--order', 'it is support work'))
        self.ok('support', '--order', 'pásala a apoyo')

    def test_who_needs_none_and_who_cannot_be_told(self):
        self.assertIn('no necesita', self.refused('feature', session='cli-sup'))
        env = {k: v for k, v in self.env.items() if k != 'CLAUDE_CODE_SESSION_ID'}
        done = subprocess.run([sys.executable, ENTRY, 'role', 'feature'], capture_output=True, text=True, env=env, cwd=self.repo)
        self.assertEqual(done.returncode, 2)

    def test_declared_from_a_folder_of_another_project(self):
        self.session('cli-o', 'local_o', self.elsewhere)
        self.ok('support', '--why', 'x', session='cli-o', cwd=self.elsewhere)
        self.assertEqual(self.record('local_o')['role'], 'support')


class StepsCommandTest(RoleBase):
    def steps(self, *args, session='cli-a', cwd=None):
        return subprocess.run([sys.executable, ENTRY, 'steps', *args], capture_output=True, text=True, timeout=60,
                              cwd=cwd or self.repo, env=dict(self.env, CLAUDE_CODE_SESSION_ID=session))

    def test_nothing_declared_and_support(self):
        self.assertEqual(self.steps().returncode, 1)
        self.role('support', '--why', 'small')
        done = self.steps()
        self.assertEqual(done.returncode, 0)
        self.assertIn('apoyo', done.stdout)

    def test_artefacts_written_by_hand(self):
        tree = self.worktree('feature/x')
        self.prepare(tree, 'mine')
        self.role('feature', '--slug', 'mine', cwd=tree)
        self.load('prepara-tarea')
        done = self.steps(cwd=tree)
        self.assertEqual(done.returncode, 1)
        self.assertIn('prepara-tarea: hecho | iniciado en esta sesión', done.stdout)
        self.assertIn('repasa-spec: hecho | no iniciado en esta sesión', done.stdout)
        self.assertIn('run-spec: falta', done.stdout)

    def test_the_supervisor_before_integrating(self):
        tree = self.worktree('feature/x')
        self.prepare(tree, 'mine')
        self.role('feature', '--slug', 'mine', cwd=tree)
        done = self.steps('--session', 'local_a', '--json', session='cli-sup')
        data = json.loads(done.stdout)
        self.assertEqual((done.returncode, data['missing'], data['complete'], data['slug']), (1, ['run-spec'], False, 'mine'))
        self.prepare(tree, 'mine', run=True)
        self.assertEqual(self.steps('--session', 'local_a', session='cli-sup').returncode, 0)

    def test_a_session_outside_the_control_and_an_unknown_one(self):
        self.assertEqual(self.steps(session='cli-sup').returncode, 0)
        self.assertEqual(self.steps('--session', 'local_nobody').returncode, 3)


class ListingTest(RoleBase):
    def listing(self, command='sessions', *args):
        done = self.lock_cli(command, '--dir', self.repo, *args)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done

    def row(self, local='local_a'):
        return next(line for line in self.listing().stdout.splitlines() if line.startswith(local))

    def test_the_round_of_the_supervisor(self):
        self.assertTrue(self.row().endswith(' | trabajo | SINSKILL'))
        self.role('support', '--why', 'small')
        self.assertTrue(self.row().endswith(' | trabajo | rol=apoyo ficheros=0 | SINSKILL'), self.row())
        tree = self.worktree('feature/x')
        self.prepare(tree, 'mine', gaps=False, ready=False)
        self.role('feature', '--slug', 'mine', cwd=tree)
        self.load('supervisa-sesiones', 'multiagente')
        self.assertTrue(self.row().endswith(' | rol=feature mine faltan=repasa-spec,run-spec'), self.row())
        self.prepare(tree, 'mine', run=True)
        self.assertTrue(self.row().endswith(' | rol=feature mine'), self.row())
        self.assertNotIn('rol=', self.row('local_sup'))
        self.assertNotIn('rol=', self.listing('sessions', '--json').stdout)

    def test_denied_without_a_role(self):
        work_role.change(['local_a'], lambda rec: rec.update(denied=1))
        self.assertIn(' | rol=sin declarar', self.row())
        self.supervision(session_roles=False)
        self.assertNotIn('rol=', self.row())

    def test_a_broken_record_costs_the_columns_and_not_the_listing(self):
        self.write(os.path.join(self.sup, 'session-roles'), 'a file where the folder goes')
        self.assertIn('trabajo', self.row())

    def test_a_candidate_to_close_says_what_it_owes(self):
        old = {'lastActivityAt': int((time.time() - 5 * 3600) * 1000)}
        for name in 'ab':
            self.session(f'cli-{name}', f'local_{name}', self.repo, app=old)
        tree = self.worktree('feature/x')
        self.prepare(tree, 'mine', gaps=False)
        self.role('feature', '--slug', 'mine', cwd=tree)
        self.role('support', '--why', 'small', session='cli-b')
        lines = {line.split()[1]: line for line in self.listing('closable').stdout.splitlines() if line.startswith('CLOSABLE')}
        self.assertTrue(lines['local_a'].endswith('| trabajo | rol=feature mine faltan=repasa-spec,run-spec'), lines)
        self.assertTrue(lines['local_b'].endswith('| trabajo'), lines)


class LoadableTest(SkillsBase):
    PERSON = 'disable-model-invocation: true\n'

    def command(self, base, name, head=''):
        self.write(os.path.join(base, '.claude/commands', f'{name}.md'), f'---\ndescription: x\n{head}---\nx\n')

    def test_a_command_of_the_same_name(self):
        self.skill('multiagente', head=self.PERSON)
        self.load('supervisa-sesiones')
        self.assertIsNone(self.tool())
        shutil.rmtree(os.path.join(self.sup, 'child-skills/cli-a'))
        self.load('supervisa-sesiones')
        self.command(self.home, 'multiagente')
        self.assertIn('Skill, `multiagente`.', self.tool())
        self.command(self.home, 'multiagente', head=self.PERSON)
        self.assertIsNone(self.tool())

    def test_one_of_the_project(self):
        self.supervision(supervised_session_skills=['house-style'])
        self.assertIsNone(self.tool())
        shutil.rmtree(os.path.join(self.sup, 'child-skills/cli-a'))
        self.write(os.path.join(self.repo, '.claude/skills/house-style/SKILL.md'), '---\nname: house-style\n---\n')
        inside = os.path.join(self.repo, 'src/deep')
        os.makedirs(inside)
        self.assertIn('Skill, `house-style`.', self.tool(cwd=inside))
        # a folder above the checkout is not the project's
        self.write(os.path.join(self.tmp, '.claude/skills/other/SKILL.md'), '---\nname: other\n---\n')
        self.supervision(supervised_session_skills=['other'])
        self.assertIsNone(self.tool())


class UnloadableWarningTest(SkillsBase):
    def sessions(self, *args):
        done = self.lock_cli('sessions', '--dir', self.repo, *args)
        self.assertEqual(done.returncode, 0)
        return done

    def test_it_is_said_with_its_reason_and_holds_nobody(self):
        self.assertEqual(self.sessions().stderr, '')
        self.skill('multiagente', head='disable-model-invocation: true\n')
        self.supervision(supervised_session_skills=['supervisa-sesiones', 'multiagente', 'gone'])
        for text in (self.start(), self.sessions().stderr):
            self.assertIn('`multiagente`: solo la puede iniciar una persona', text)
            self.assertIn('`gone`: no está instalada', text)
            self.assertNotIn('`supervisa-sesiones`:', text)
        self.load('supervisa-sesiones')
        self.assertIsNone(self.tool())
        self.assertIn('`multiagente`: solo', self.start('compact'))
        json.loads(self.sessions('--json').stdout)

    def test_not_even_one_can_be_loaded(self):
        for name in ('supervisa-sesiones', 'multiagente'):
            shutil.rmtree(os.path.join(self.home, '.claude/skills', name))
        self.assertIsNone(self.tool())
        self.assertIn('`multiagente`: no está instalada', self.start())

    def test_who_is_not_told(self):
        self.supervision(supervised_session_skills=['gone'])
        self.assertNotIn('gone', self.start(session='cli-sup') or '')
        self.session('cli-e', 'local_e', self.elsewhere)
        self.assertIsNone(self.start(session='cli-e', cwd=self.elsewhere))
        os.unlink(self.lock_file)
        self.assertIsNone(self.start())
        self.assertEqual(self.sessions().stderr, '')


if __name__ == '__main__':
    unittest.main()
