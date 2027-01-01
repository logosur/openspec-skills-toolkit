"""What a mission changed on disk, its waits and the parts of its finish not proved (H6, H13 of supervision-hierarchy)."""
import importlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_work_role import library

missions, progress = (importlib.import_module(f'{library().__name__}.{name}') for name in ('missions', 'mission_progress'))

KEY = 'demo-00000000'
CHANGE = os.path.join('openspec', 'changes', 'export-invoices')
VERIFY = ('# Verify\n\n| Requirement | Proof | State |\n|---|---|---|\n'
          '| X1 The export | test | {0} |\n| X2 The totals | test | {1} |\n')


def iso(at):
    return time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(at))


class Base(unittest.TestCase):
    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp(prefix='progress-'))
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        self.repo = os.path.join(self.home, 'repo')
        self.tree = os.path.join(self.home, 'trees', 'export')
        env = {'HOME': self.home, 'SUPERVISOR_LOCK_HOME': os.path.join(self.home, 'store'),
               'CLOUD_TESTS_STATE': os.path.join(self.home, 'cloud'),
               'HEAVY_JOB_DETACHED_DIR': os.path.join(self.home, 'jobs'),
               'SUPERVISOR_PROJECTS_DIR': os.path.join(self.home, 'projects'),
               'SUPERVISOR_SESSIONS_DIR': os.path.join(self.home, 'cli-sessions'),
               'SUPERVISOR_APP_SESSIONS_GLOB': os.path.join(self.home, 'app', '*.json')}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        os.makedirs(self.repo)
        self.git(self.repo, 'init', '-q', '-b', 'main')
        self.write(self.repo, 'README.md', 'demo\n')
        self.commit(self.repo, 'start')

    # ------------------------------------------------------------------------------------------------------- the disk

    def git(self, top, *args):
        return subprocess.run(['git', '-C', top, '-c', 'user.name=t', '-c', 'user.email=t@example.test', *args], check=True,
                              capture_output=True, text=True, timeout=30).stdout

    def write(self, top, name, text):
        path = os.path.join(top, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as fh:
            fh.write(text)
        return path

    def commit(self, top, message, empty=False):
        """A commit of what is there; with nothing new, of a file of its own, unless an empty one is asked for."""
        self.git(top, 'add', '-A')
        if not empty and not self.git(top, 'status', '--porcelain').strip():
            self.write(top, f'work-{os.urandom(4).hex()}.txt', message + '\n')
            self.git(top, 'add', '-A')
        self.git(top, 'commit', '-q', '--allow-empty', '-m', message)

    def branch(self):
        self.git(self.repo, 'worktree', 'add', '-q', '-b', 'feature/export', self.tree)

    def merge(self):
        self.git(self.repo, 'merge', '-q', '--no-ff', '-m', 'merge', 'feature/export')

    def retire(self):
        self.git(self.repo, 'worktree', 'remove', '--force', self.tree)

    def mission(self, finish=('steps', 'tasks', 'integration', 'deployment', 'proofs'), kind='feature',
                slug='export-invoices', **fields):
        made = missions.open_(KEY, goal='export the invoices', source={'kind': 'order', 'ref': 'r'}, kind=kind,
                              owner='root', finish=list(finish), slug=slug)
        # what `mission open` keeps, and the signature of whoever checked it (`mission sign` has its own tests)
        signed = {part: {'session': 'cli-check', 'agent': ''} for part in ('proofs', 'deployment')}
        given = dict({'repo': self.repo, 'worktree': self.tree, 'branch': 'feature/export', 'signed': signed,
                      'base': progress.main_at_open(self.repo, 'feature/export')}, **fields)
        made = missions.update(KEY, made['id'], lambda rec: rec.update(given))
        files = progress.files_at_open(made)
        return missions.update(KEY, made['id'], lambda rec: rec.update(files=files))

    def printed(self, mission):
        """The mission with the print of now recorded, as the watcher keeps it."""
        seen = progress.fingerprint(mission)
        return missions.update(KEY, mission['id'], lambda rec: rec['progress'].update(print=seen))

    def flow(self, top, ticked=True, states=('proved', 'proved'), said='DEPLOYED (pre-production)'):
        """The folder of the change with the files of its three steps, and the code a feature has to have outside it."""
        self.write(top, 'export.py', 'def export():\n    return 1\n')
        base = os.path.join(top, CHANGE)
        self.write(base, 'proposal.md', '# P\n\ntext\n')
        self.write(base, 'specs/x/spec.md', 'text\n')
        self.write(base, 'tasks.md', f'- [{"x" if ticked else " "}] 1.1 do it\n- [ ] 2 see it live [prod-verify]\n')
        self.write(base, 'VERIFY.md', VERIFY.format(*states))
        self.write(base, 'GAPS.md', 'Gaps pending (mejora + apply): 0\n')
        self.write(base, 'READY-TO-APPLY.md', '# R\n\nVerdict: **READY TO APPLY**\n')
        self.write(base, 'RUN-LOOP.md', f'| Field | Value |\n|---|---|\n| Verdict | {said} |\n')
        return base


class MissingTest(Base):
    def parts(self, mission):
        return [one.split(' (')[0] for one in progress.missing(mission)]

    def test_nothing_is_proved_before_there_is_work(self):
        made = self.mission()
        self.assertEqual(self.parts(made), ['steps', 'tasks', 'integration', 'deployment', 'proofs'])
        self.branch()
        self.assertEqual(self.parts(made), ['steps', 'tasks', 'integration', 'deployment', 'proofs'])

    def test_a_feature_carried_to_the_end_misses_nothing_and_each_part_is_named_while_it_does(self):
        made = self.mission()
        self.branch()
        self.flow(self.tree, ticked=False, states=('proved', 'pending'), said='RUNNING')
        self.commit(self.tree, 'work')
        self.assertEqual(self.parts(made), ['steps', 'tasks', 'integration', 'deployment', 'proofs'])
        said = ' | '.join(progress.missing(made))
        self.assertIn('X2 The totals', said)       # the pending requirement is named
        self.assertNotIn('X1 The export', said)
        self.assertIn('1.1', said)
        self.flow(self.tree)
        self.commit(self.tree, 'finish')
        self.assertEqual(self.parts(made), ['integration'])
        self.merge()
        self.assertEqual(progress.missing(made), [])
        self.retire()                                       # the worktree is gone: the checkout has the same
        self.assertEqual(progress.missing(made), [])

    def test_a_branch_with_no_work_of_its_own_is_not_integrated(self):
        made = self.mission(finish=['integration'])
        self.branch()
        self.assertIn('no commit of its own', progress.missing(made)[0])
        self.write(self.repo, 'other.txt', 'x\n')
        self.commit(self.repo, 'somebody else')
        self.git(self.tree, 'merge', '-q', '--no-ff', '-m', 'sync', 'main')      # bringing the main branch is not work
        self.assertIn('no commit of its own', progress.missing(made)[0])

    def test_unsaved_work_in_the_worktree_and_a_branch_that_is_gone(self):
        made = self.mission(finish=['integration'])
        self.branch()
        self.commit(self.tree, 'work')
        self.merge()
        self.assertEqual(progress.missing(made), [])
        self.write(self.tree, 'half.py', 'x\n')
        self.assertIn('half.py', progress.missing(made)[0])
        self.retire()
        self.git(self.repo, 'branch', '-q', '-D', 'feature/export')
        self.assertIn('feature/export', progress.missing(made)[0])
        self.assertIn('names no branch', progress.missing(self.mission(finish=['integration'], slug=None, branch=None,
                                                                       kind='support'))[0])

    def deleted(self, made, read=True, work=True):
        """The normal end of a branch: work, a read of the progress, merge, and the branch deleted."""
        self.branch()
        if work:
            self.commit(self.tree, 'work')
        if read:
            progress.fingerprint(made)
        if work:
            self.merge()
        self.retire()
        self.git(self.repo, 'branch', '-q', '-D', 'feature/export')
        return missions.get(KEY, made['id'])

    def test_a_deleted_branch_is_proved_by_its_commit_in_the_main_branch_of_the_remote(self):
        remote = os.path.join(self.home, 'remote.git')
        self.git(self.home, 'init', '-q', '--bare', '-b', 'main', remote)
        self.git(self.repo, 'remote', 'add', 'origin', remote)
        self.git(self.repo, 'push', '-q', 'origin', 'main')
        made = self.deleted(self.mission(finish=['integration']))
        self.assertIn('main branch of the remote', progress.missing(made)[0])       # merged, not pushed
        self.git(self.repo, 'push', '-q', 'origin', 'main')
        self.assertEqual(progress.missing(made), [])
        made = missions.update(KEY, made['id'], lambda rec: rec['progress'].update(tip='0' * 40, own=['0' * 40]))
        self.assertIn('could not be read', progress.missing(made)[0])

    def test_without_a_remote_the_local_main_branch_proves_it(self):
        self.assertEqual(progress.missing(self.deleted(self.mission(finish=['integration']))), [])

    def test_a_deleted_branch_of_which_nothing_was_kept_is_not_known(self):
        for slug, given in (('never-read', {'read': False}), ('no-work-of-its-own', {'work': False})):
            with self.subTest(slug):
                made = self.deleted(self.mission(finish=['integration'], slug=slug), **given)
                self.assertIn('not known', progress.missing(made)[0])

    def test_an_archive_from_before_the_mission_proves_nothing(self):
        base = self.flow(self.repo)
        old = os.path.join(self.repo, 'openspec', 'changes', 'archive', '2001-02-03-export-invoices')
        os.makedirs(os.path.dirname(old))
        os.rename(base, old)
        made = self.mission(finish=['steps', 'tasks', 'proofs'], worktree=None)
        self.assertEqual(self.parts(made), ['steps', 'tasks', 'proofs'])
        os.rename(old, old.replace('2001-02-03', time.strftime('%Y-%m-%d')))
        self.assertEqual(progress.missing(made), [])

    def test_a_deployment_is_proved_only_by_the_word_for_it(self):
        made = self.mission(finish=['deployment'], worktree=None)
        for said in ('READY TO DEPLOY', 'NOT DEPLOYED', 'DEPLOYED? NO, BLOCKED', '', 'BLOCKED (no key)'):
            with self.subTest(said=said):
                self.flow(self.repo, said=said)
                self.assertEqual(self.parts(made), ['deployment'])
        self.flow(self.repo)
        self.assertEqual(progress.missing(made), [])

    def test_a_proof_table_must_say_what_is_proved(self):
        made = self.mission(finish=['proofs'], worktree=None)
        base = self.flow(self.repo)
        for text in ('# Verify\n\nGIVEN x THEN y\n', '| Requirement | Proof |\n|---|---|\n| X1 | test |\n',
                     '| Requirement | State |\n|---|---|\n| X1 | |\n', '- [ ] X1 seen live\n',
                     '| Requirement | Verdict |\n|---|---|\n| X1 | FAIL |\n'):
            with self.subTest(text=text):
                self.write(base, 'VERIFY.md', text)
                self.assertEqual(self.parts(made), ['proofs'])
        for text in ('- [x] X1 seen live\n', '| Requirement | Result |\n|---|---|\n| X1 | PASS |\n'):
            with self.subTest(text=text):
                self.write(base, 'VERIFY.md', text)
                self.assertEqual(progress.missing(made), [])

    def test_a_named_result_has_to_be_new_and_have_something_in_it(self):
        self.write(self.repo, 'docs/old.md', 'written long ago\n')
        self.git(self.repo, 'add', '-A')
        with mock.patch.dict(os.environ, {'GIT_COMMITTER_DATE': '2001-01-01T00:00:00+00:00'}):
            self.git(self.repo, 'commit', '-q', '-m', 'old')
        made = self.mission(finish=['file:docs/old.md', 'file:docs/audit.md', 'commit'], kind='support', slug=None)
        self.branch()                                     # its checkout writes the old file again, today
        self.assertEqual(self.parts(made), ['file:docs/old.md', 'file:docs/audit.md', 'commit'])
        path = self.write(self.tree, 'docs/audit.md', '')
        self.assertIn('empty', progress.missing(made)[1])
        self.write(self.tree, 'docs/audit.md', 'found: nothing\n')
        self.assertEqual(self.parts(made), ['file:docs/old.md', 'commit'])
        os.utime(path, (100, 100))
        self.assertNotIn('file:docs/audit.md', self.parts(made))       # never its date
        self.commit(self.tree, 'audit')
        self.write(self.tree, 'docs/old.md', 'rewritten\n')
        self.assertEqual(progress.missing(made), [])

    def test_what_cannot_be_read_is_missing(self):
        made = self.mission()
        self.branch()
        self.flow(self.tree)
        self.commit(self.tree, 'work')
        self.merge()
        self.assertEqual(progress.missing(made), [])
        tasks = os.path.join(self.tree, CHANGE, 'tasks.md')
        os.chmod(tasks, 0)
        self.addCleanup(os.chmod, tasks, 0o600)
        if os.geteuid():
            self.assertIn('tasks', self.parts(made))
        os.chmod(tasks, 0o600)
        gone = dict(made, repo=os.path.join(self.home, 'nowhere'), worktree=None)
        self.assertEqual(self.parts(gone), ['steps', 'tasks', 'integration', 'deployment', 'proofs'])
        self.assertTrue(progress.missing(dict(made, finish=[])))
        self.assertTrue(progress.missing(dict(made, finish=['applause'])))
        self.assertTrue(progress.missing(dict(made, version=2)))

    def broken_git(self, script):
        folder = os.path.join(self.home, 'bin')
        self.write(folder, 'git', f'#!/bin/sh\n{script}\n')
        os.chmod(os.path.join(folder, 'git'), 0o700)
        return mock.patch.dict(os.environ, {'PATH': f'{folder}:{os.environ["PATH"]}'})

    def test_a_git_that_fails_or_hangs_proves_nothing_and_is_no_progress(self):
        made = self.mission(finish=['integration', 'commit'])
        self.branch()
        self.commit(self.tree, 'work')
        self.merge()
        self.assertEqual(progress.missing(made), [])
        made = self.printed(made)
        self.commit(self.tree, 'more')
        self.assertNotEqual(progress.fingerprint(made), made['progress']['print'])
        for script in ('exit 128', 'exec sleep 30'):
            with self.subTest(script=script), self.broken_git(script):
                started = time.monotonic()
                self.assertEqual(self.parts(made), ['integration', 'commit'])
                self.assertEqual(progress.fingerprint(made), made['progress']['print'])
                self.assertLess(time.monotonic() - started, 20)


class FingerprintTest(Base):
    def test_only_what_the_work_leaves_moves_it(self):
        made = self.mission(finish=['steps', 'tasks', 'proofs', 'file:docs/audit.md'])
        seen = [progress.fingerprint(made)]

        def moved(what):
            seen.append(progress.fingerprint(missions.get(KEY, made['id'])))
            self.assertEqual(seen[-1] != seen[-2], what, f'{seen[-2]} -> {seen[-1]}')

        self.branch()
        moved(False)                                        # a branch is not a commit
        self.write(self.tree, 'half.py', 'x\n')
        moved(False)                                        # nor is an uncommitted file
        self.commit(self.tree, 'work')
        moved(True)
        missions.update(KEY, made['id'], lambda rec: (rec.update(wait={'kind': 'third', 'id': 'the store'}),
                                                      missions.set_carrier(rec, 'session', 'local_b')))
        moved(False)                                        # nor a wait, nor who carries it
        base = self.flow(self.tree, ticked=False, states=('pending', 'pending'), said='RUNNING')
        moved(True)                                         # steps of the flow
        self.write(base, 'VERIFY.md', VERIFY.format('proved', 'pending'))
        moved(True)                                         # a proof that stopped being pending
        self.write(base, 'VERIFY.md', VERIFY.format('proved', 'pending') + '\nAlmost done.\n')
        moved(False)
        self.write(base, 'tasks.md', '- [x] 1.1 do it\n- [ ] 2 see it live [prod-verify]\n')
        moved(True)                                         # a ticked task
        self.write(base, 'tasks.md', '- [x] 1.1 do it\n- [ ] 1.2 and this\n- [ ] 2 see it live [prod-verify]\n')
        moved(False)                                        # a task written down is not progress
        self.write(self.tree, 'docs/audit.md', 'found: nothing\n')
        moved(True)                                         # the result it named

    def test_a_record_it_cannot_read_keeps_the_print(self):
        made = self.mission(finish=['tasks'])
        self.branch()
        base = self.flow(self.tree)
        made = self.printed(made)
        tasks = os.path.join(base, 'tasks.md')
        os.chmod(tasks, 0)
        self.addCleanup(os.chmod, tasks, 0o600)
        if os.geteuid():
            self.assertEqual(progress.fingerprint(made), made['progress']['print'])
        gone = dict(made, repo=os.path.join(self.home, 'nowhere'), worktree=None)
        self.assertEqual(progress.fingerprint(gone), made['progress']['print'])


class WaitingTest(Base):
    NOW = 1_800_000_000.0

    def held(self, kind, one, until=3600, at=0, **extra):
        return {'key': KEY, 'wait': dict({'kind': kind, 'id': one, 'until': iso(self.NOW + until),
                                          'at': iso(self.NOW + at)}, **extra)}

    def test_only_until_its_end(self):
        held = self.held('third', 'the store')
        self.assertTrue(progress.waiting(held, self.NOW + 3599))
        self.assertFalse(progress.waiting(held, self.NOW + 3601))
        self.assertTrue(progress.waiting(held, iso(self.NOW + 10)))

    def test_a_clock_that_went_back_does_not_stretch_it(self):
        self.assertFalse(progress.waiting(self.held('third', 'x'), self.NOW - 4000))
        self.assertTrue(progress.waiting(self.held('third', 'x'), self.NOW - 30))

    def test_a_wait_that_says_too_little_is_none(self):
        for wait in (None, {}, 'soon', {'kind': 'third'}, {'kind': 'third', 'id': 'x'},
                     {'kind': 'hope', 'id': 'x', 'until': iso(self.NOW + 60)},
                     {'kind': 'third', 'id': '', 'until': iso(self.NOW + 60)},
                     {'kind': 'third', 'id': 'x', 'until': 'friday'}):
            with self.subTest(wait=wait):
                self.assertFalse(progress.waiting({'key': KEY, 'wait': wait}, self.NOW))

    def test_a_cloud_run_that_ended_earlier(self):
        def ledger(state):
            self.write(os.path.join(self.home, 'cloud'), 'demo.json', json.dumps({'runs': {'run-1': {'state': state}}}))
        for state, held in (('queued', True), ('sent', True), ('done', False), ('expired', False), ('mismatch', False)):
            with self.subTest(state=state):
                ledger(state)
                self.assertIs(progress.waiting(self.held('cloud', 'run-1'), self.NOW), held)
        self.assertFalse(progress.waiting(self.held('cloud', 'run-2'), self.NOW))

    def test_a_job_that_ended_earlier(self):
        jobs = os.path.join(self.home, 'jobs', 'job-1')
        self.write(jobs, 'job.json', json.dumps({'requested_ts': time.time()}))
        self.assertTrue(progress.waiting(self.held('job', 'job-1'), self.NOW))
        self.write(jobs, 'exit.json', json.dumps({'code': 0}))
        self.assertFalse(progress.waiting(self.held('job', 'job-1'), self.NOW))
        self.assertFalse(progress.waiting(self.held('job', 'job-2'), self.NOW))

    def test_another_mission_that_ended_earlier(self):
        other = self.mission(slug='other')
        self.assertTrue(progress.waiting(self.held('mission', other['id']), self.NOW))
        missions.update(KEY, other['id'], lambda rec: rec.update(state='done'))
        self.assertFalse(progress.waiting(self.held('mission', other['id']), self.NOW))
        self.assertFalse(progress.waiting(self.held('mission', 'm-00000000'), self.NOW))
        self.write(os.path.dirname(missions.path_of(KEY, other['id'])), f'{other["id"]}.json', '{')
        self.assertFalse(progress.waiting(self.held('mission', other['id']), self.NOW))


class AnswerTest(Base):
    def said(self, *turns, carrier='cli-q'):
        """The transcript of the session that carries an answer."""
        rows = []
        for n, (who, what) in enumerate(turns):
            stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - 600 + n))
            if who == 'him':
                rows.append({'type': 'user', 'timestamp': stamp, 'origin': {'kind': 'human'},
                             'message': {'role': 'user', 'content': what}})
                continue
            part = {'type': 'text', 'text': what} if who == 'it' else \
                {'type': 'tool_use', 'id': f't{n}', 'name': who, 'input': what}
            rows.append({'type': 'assistant', 'timestamp': stamp, 'message': {'role': 'assistant', 'content': [part]}})
            if who != 'it':
                rows.append({'type': 'user', 'timestamp': stamp, 'message': {'role': 'user', 'content': [
                    {'type': 'tool_result', 'tool_use_id': f't{n}', 'content': 'ok'}]}})
        self.write(os.path.join(self.home, 'projects', 'demo'), f'{carrier}.jsonl',
                   ''.join(json.dumps(row) + '\n' for row in rows))

    def answer(self):
        made = missions.open_(KEY, goal='why is it slow', source={'kind': 'order', 'ref': 'message'}, kind='answer',
                              owner='root', finish=[])
        return missions.update(KEY, made['id'], lambda rec: (rec.update(repo=self.repo),
                                                             missions.set_carrier(rec, 'session', 'cli-q')))

    def test_a_reply_after_his_message_with_nothing_of_its_own_left(self):
        made = self.answer()
        self.assertIn('reply', progress.missing(made)[0])            # no transcript to read
        self.said(('him', 'why is it slow?'), ('it', 'the query'))
        self.assertEqual(progress.missing(made), [])
        self.said(('him', 'why is it slow?'), ('it', 'the query'), ('him', 'and now?'))
        self.assertIn('reply', progress.missing(made)[0])

    def test_work_of_its_own_on_disk_is_named(self):
        made = self.answer()
        path = self.write(self.repo, 'note.txt', 'x\n')
        self.said(('him', 'why?'), ('Write', {'file_path': path}), ('it', 'because'))
        self.assertIn('note.txt', progress.missing(made)[0])
        self.commit(self.repo, 'saved')
        self.assertEqual(progress.missing(made), [])

    def test_something_still_running(self):
        made = self.answer()
        self.said(('him', 'why?'), ('it', 'looking'))
        with open(os.path.join(self.home, 'projects', 'demo', 'cli-q.jsonl'), 'a') as fh:
            fh.write(json.dumps({'type': 'assistant', 'timestamp': iso(time.time()), 'message': {
                'role': 'assistant', 'content': [{'type': 'tool_use', 'id': 'z', 'name': 'Bash',
                                                  'input': {'command': 'sleep 600'}}]}}) + '\n')
        self.assertIn('running', ' '.join(progress.missing(made)))


class ContentTest(Base):
    """What counts is what the commits of the mission changed and where that content is now, not where the branch points."""

    def made(self, finish=('integration',)):
        made = self.mission(finish=list(finish), kind='support', slug=None)
        self.branch()
        return made

    def work(self, text='x', name='a.py', message='work'):
        self.write(self.tree, name, text + '\n')
        self.commit(self.tree, message)
        return self.git(self.tree, 'rev-parse', 'HEAD').strip()

    def squash(self):
        self.git(self.repo, 'merge', '-q', '--squash', 'feature/export')
        self.git(self.repo, 'commit', '-q', '-m', 'squashed')

    def test_work_thrown_away_is_not_integrated(self):
        made = self.made(('integration', 'commit'))
        sha = self.work()
        progress.fingerprint(made)
        self.git(self.tree, 'reset', '-q', '--hard', 'main')
        said = ' | '.join(progress.missing(missions.get(KEY, made['id'])))
        self.assertIn(f'own work not integrated: {sha[:12]}', said)
        self.work('y', 'b.py', 'other work')                        # something else merged does not bring it back
        self.merge()
        self.assertIn(sha[:12], progress.missing(missions.get(KEY, made['id']))[0])
        self.retire()                                               # nor does deleting the branch forget it
        self.git(self.repo, 'branch', '-q', '-D', 'feature/export')
        self.assertIn(sha[:12], progress.missing(missions.get(KEY, made['id']))[0])

    def test_squashed_amended_and_rebased_work_is_integrated(self):
        made = self.made()
        self.work('one')
        self.work('one\ntwo')
        self.git(self.tree, 'commit', '-q', '--amend', '-m', 'work, said better')
        self.assertIn('own work not integrated', progress.missing(made)[0])
        self.squash()
        self.assertEqual(progress.missing(made), [])
        self.write(self.repo, 'a.py', 'rewritten by somebody else\n')      # the main branch moves on over the same lines
        self.commit(self.repo, 'later')
        self.assertEqual(progress.missing(made), [])

    def test_a_rebase_with_a_conflict_solved_is_done_with_one_line_for_what_it_left(self):
        made = self.made()
        self.work('mine')
        self.write(self.repo, 'a.py', 'theirs\n')
        self.commit(self.repo, 'somebody else')
        env = dict(os.environ, GIT_EDITOR='true', GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@example.test')
        self.assertNotEqual(subprocess.run(['git', '-C', self.tree, 'rebase', '-q', 'main'], env=env,
                                           capture_output=True, timeout=30).returncode, 0)
        self.write(self.tree, 'a.py', 'theirs and mine\n')
        self.git(self.tree, 'add', 'a.py')
        subprocess.run(['git', '-C', self.tree, 'rebase', '--continue'], env=env, check=True, capture_output=True, timeout=30)
        self.merge()
        self.assertIn('--discarded', progress.missing(made)[0])
        left = progress.left_out(made)                          # the commit as it was before the rebase
        self.assertEqual([title for _sha, title in left], ['work'])
        self.assertEqual(progress.missing(dict(made, discarded={'why': 'rebased', 'commits': left})), [])

    def test_a_commit_that_changes_no_file_is_not_work(self):
        made = self.made(('integration', 'commit'))
        empty = progress.fingerprint(made)
        self.commit(self.tree, 'nothing', empty=True)
        self.assertEqual(progress.fingerprint(made), empty)
        self.merge()
        self.assertEqual([one.split(' (')[0] for one in progress.missing(made)], ['integration', 'commit'])
        self.work()
        seen = progress.fingerprint(made)
        self.assertNotEqual(seen, empty)
        self.git(self.tree, 'commit', '-q', '--amend', '-m', 'only the message')
        self.commit(self.tree, 'nothing again', empty=True)
        self.assertEqual(progress.fingerprint(made), seen)
        self.git(self.tree, 'rm', '-q', 'a.py')                     # what it added, taken out again: nothing is left
        self.commit(self.tree, 'undone')
        self.merge()
        self.assertEqual(progress.fingerprint(made), empty)
        self.assertEqual([one.split(' (')[0] for one in progress.missing(made)], ['integration', 'commit'])


if __name__ == '__main__':
    unittest.main()
