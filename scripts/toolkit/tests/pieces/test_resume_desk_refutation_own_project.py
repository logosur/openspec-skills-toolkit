"""Refutation of «no session asks him about the stopped sessions of another project, and every batch is asked about somewhere».

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_resume_desk_refutation_own_project -v   (from the repository root)
"""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces import test_resume_desk as base
from scripts.toolkit.tests.pieces.test_resume_approval_batch import NOW, batches, cost, ledger

desk = base.desk


class Helpers(base.DeskTests):
    """Only its helpers."""


for name in [n for n in dir(Helpers) if n.startswith('test_')]:
    setattr(Helpers, name, None)


class OwnProject(Helpers):

    def repo(self, *parts):
        path = os.path.join(self.tmp, *parts)
        os.makedirs(path, exist_ok=True)
        subprocess.run(['git', 'init', '-q', path], check=True)
        return path

    def stopped(self, cli, cwd):
        target = self.seed_stopped(cli, 240000, model='claude-opus-5-5', cwd=cwd)
        self.admit('revive', [target])
        batches.sync(now=NOW)
        return target

    def command(self, cli, *args):
        return subprocess.run([sys.executable, base.APPROVAL, *args, '--now', str(NOW + 60)], capture_output=True, text=True,
                              env=dict(os.environ, CLAUDE_CODE_SESSION_ID=cli, SUPERVISOR_LOCK_BIN=base.LOCK_BIN))

    def seen(self, cli, cwd):
        """What he is asked about when he types there: by the hook, and by the command its text gives."""
        text = self.hook(cli, cwd=cwd)
        return (self.shown(cli), text)

    # -- another project ----------------------------------------------------------------------------------------------

    def test_a_name_inside_another_name(self):
        short, long = self.repo('shop'), self.repo('shop.es')
        a, b = self.stopped('s1', short), self.stopped('s2', long)
        self.awake('x', cwd=short), self.awake('y', cwd=long)
        self.assertEqual(({a}, {b}), (self.seen('x', short)[0], self.seen('y', long)[0]))

    def test_the_questions_session_of_the_longer_name_when_its_folder_cannot_be_placed(self):
        short, long = self.repo('shop'), self.repo('shop.es')
        self.questions_session('local_es', 'shop.es')
        shutil.rmtree(long)
        self.stopped('s1', short)
        (batch,) = [b for b in batches.open_batches().values() if b['project'] == 'shop']
        self.assertEqual([], batch['questions_sessions'])

    def test_worktrees_inside_and_outside(self):
        main = self.project('proj-a')
        git = ['git', '-C', main, '-c', 'user.name=x', '-c', 'user.email=x@example.invalid']
        subprocess.run([*git, 'commit', '-q', '--allow-empty', '-m', 'x'], check=True)
        inside, outside = os.path.join(main, '.claude', 'worktrees', 'w1'), os.path.join(self.tmp, 'worktrees', 'proj-a', 'w2')
        for path in (inside, outside):
            subprocess.run([*git, 'worktree', 'add', '-q', '--detach', path], check=True)
        late = self.stopped('w1s', inside), self.stopped('w2s', outside)
        self.assertEqual({self.a, *late}, set(next(b for b in batches.open_batches().values() if b['project'] == 'proj-a')['targets']))
        for cli, cwd in (('in', inside), ('out', outside)):
            self.awake(cli, cwd=cwd)
            self.assertEqual({self.a, *late}, self.seen(cli, cwd)[0], cwd)
            self.gone(cli)
            ledger._write_json('desk.json', {})
        shutil.rmtree(outside)      # the worktree of a stopped session is gone
        self.awake('last')
        self.assertEqual({self.a, *late}, self.seen('last', main)[0])

    def test_it_works_for_a_moment_in_another_project(self):
        self.awake('one')
        shown, text = self.seen('one', self.project('proj-b'))
        self.assertEqual({self.a}, shown)
        self.assertNotIn(self.of['proj-b'], text)
        self.awake('none', 'proj-c')
        self.assertEqual((set(), ''), self.seen('none', self.project('proj-b')))

    def test_a_repository_inside_another(self):
        inner = self.repo('proj-a', 'packages', 'inner')
        target = self.stopped('in1', inner)
        self.awake('out'), self.awake('deep', cwd=inner)
        self.assertEqual(({self.a}, {target}), (self.seen('out', self.project('proj-a'))[0], self.seen('deep', inner)[0]))

    def test_a_folder_of_the_project(self):
        sub = os.path.join(self.project('proj-a'), 'src')
        os.makedirs(sub)
        self.awake('one', cwd=sub)
        self.assertEqual({self.a}, self.seen('one', sub)[0])

    def test_commands_of_another_project(self):
        """`show`, `answer`, `approve` and `desk` in a session that he has just typed in."""
        self.awake('one', 'proj-c')
        self.said('one', time.time(), 'proj-c')
        bid = self.of['proj-a']
        self.assertEqual('', self.command('one', 'desk').stdout)
        shown = self.command('one', 'show', bid, '--dialog')
        self.assertIn('no se le preguntan', shown.stdout)
        self.assertNotIn(self.a, shown.stdout)
        self.assertNotEqual(0, self.command('one', 'answer', bid, '--approve', self.a).returncode)
        self.assertIn(self.a, ledger.pending())
        self.awake('home')
        self.said('home', time.time())
        self.assertIn('show desk', self.command('home', 'desk').stdout)

    def test_the_old_record_of_a_session_of_another_project_that_is_still_alive(self):
        self.awake('one', 'proj-c')
        ledger._write_json('desk.json', {'session': 'one', 'ids': ['one', 'local_one'], 'batches': sorted(self.of.values()), 'at': NOW})
        self.assertEqual((set(), ''), self.seen('one', self.project('proj-c')))
        self.awake('two')
        self.assertEqual({self.a}, self.seen('two', self.project('proj-a'))[0], 'and it does not hold the place of another one')

    @unittest.expectedFailure
    def test_two_projects_with_one_name_and_the_questions_session_of_one(self):
        """His order: the questions session of one asks only about its own."""
        twin = self.repo('more', 'proj-a')
        other = self.stopped('tw', twin)
        self.asks_itself()
        (bid,) = [b for b, v in batches.open_batches().items() if self.a in v['targets']]
        self.caller('cli-local_q')
        self.assertNotIn(other, {s['session'] for s in batches.dialog(bid, now=NOW)['sessions']})

    def test_a_questions_session_without_a_project_that_works_in_this_one(self):
        folder = os.path.join(self.tmp, 'plain')
        os.makedirs(folder)
        self.questions_session('local_q', 'plain')
        self.registry('cli-local_q', host='local_q', cwd=folder)
        batches.sync(now=NOW)
        with cost.supervisor_module('lock').Store() as store:
            owner = dict(cost.supervisor_module('projects').resolve(self.project('proj-a')), project='proj-a',
                         session_id='local_sup', mailbox='local_z', started='a', state='running', phase='F2', round=1,
                         heartbeat=cost.supervisor_module('util').now_iso())
            store.write(owner['key'], owner)
        text = self.hook('cli-local_q', cwd=self.project('proj-a'))
        self.assertNotIn(self.of['proj-a'], text)
        self.assertEqual(set(), self.shown('cli-local_q'))

    def test_a_session_nobody_knows_is_given_nothing(self):
        text = self.hook('ghost', cwd=self.project('proj-a'))
        self.assertNotIn('resume-approval', text)
        self.assertNotIn(self.of['proj-a'], text)

    def test_the_switch_claimer_of_another_project(self):
        """`account-switch mine` asks `resume-approval desk` what its session may ask."""
        loader = importlib.machinery.SourceFileLoader('account_switch_refutation', os.path.join(base.REPO_ROOT, 'global', 'scripts', 'account-switch'))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
        self.awake('one', 'proj-c'), self.said('one', time.time(), 'proj-c')
        self.awake('home'), self.said('home', time.time())
        with mock.patch.dict(os.environ, SUPERVISOR_LOCK_BIN=base.LOCK_BIN, SUPERVISOR_RESUME_APPROVAL=base.APPROVAL):
            self.caller('one')
            self.assertEqual('', module.ask_here())
            self.assertEqual([], desk.held_by(['one'], time.time()))
            self.caller('home')
            self.assertIn('show desk', module.ask_here(), 'the one of the project, as always')

    def test_an_archived_questions_session_does_not_keep_the_question(self):
        self.asks_itself()
        root = self.dirs['app']
        for folder, _, files in os.walk(root):
            for name in files:
                if 'local_q' in name:
                    path = os.path.join(folder, name)
                    with open(path) as handle:
                        rec = dict(json.load(handle), isArchived=True)
                    with open(path, 'w') as handle:
                        json.dump(rec, handle)
        self.gone('cli-local_q')
        batches.sync(now=NOW)
        self.awake('one')
        self.assertEqual({self.a}, self.seen('one', self.project('proj-a'))[0])

    # -- he is asked somewhere ------------------------------------------------------------------------------------------

    @unittest.expectedFailure
    def test_two_projects_with_one_name_are_asked_somewhere(self):
        other = self.stopped('tw', self.repo('more', 'proj-a'))
        twin = os.path.join(self.tmp, 'more', 'proj-a')
        self.awake('one'), self.awake('two', cwd=twin)
        seen = self.seen('one', self.project('proj-a'))[0] | self.seen('two', twin)[0]
        self.assertEqual({self.a, other}, seen)

    def plain(self):
        folder = os.path.join(self.tmp, 'plain')
        os.makedirs(folder)
        return folder, self.stopped('pl', folder)

    @unittest.expectedFailure
    def test_a_folder_without_git_is_asked_about_in_itself(self):
        folder, target = self.plain()
        self.awake('one', cwd=folder)
        self.assertEqual({target}, self.seen('one', folder)[0])

    def test_the_questions_session_of_a_folder_without_git_still_asks(self):
        folder, target = self.plain()
        self.questions_session('local_q', 'plain')
        self.registry('cli-local_q', host='local_q', cwd=folder)
        batches.sync(now=NOW)
        (bid, batch), = [(b, v) for b, v in batches.open_batches().items() if v['project'] == 'plain']
        self.assertEqual(['local_q'], [s['local'] for s in batch['questions_sessions']])
        self.caller('cli-local_q')
        self.assertEqual({target}, {s['session'] for s in batches.dialog(bid, now=NOW)['sessions']})
        os.environ.pop('CLAUDE_CODE_SESSION_ID')
        self.assertIn(bid, self.hook('cli-local_q', cwd=folder))

    @unittest.expectedFailure
    def test_the_notice_of_two_projects_with_one_name(self):
        log = self.notifier()
        self.set_piece({'notify': True})
        self.stopped('tw', self.repo('more', 'proj-a'))
        twin = os.path.join(self.tmp, 'more', 'proj-a')
        (line,) = [x for x in self.notified(log) if 'proj-a' in x]
        self.awake('one'), self.awake('two', cwd=twin)
        if not self.seen('one', self.project('proj-a'))[0] | self.seen('two', twin)[0]:
            self.assertNotIn('se te pregunta en la primera sesión', line)

    @unittest.expectedFailure
    def test_the_notice_does_not_promise_a_question_nobody_makes(self):
        log = self.notifier()
        self.set_piece({'notify': True})
        folder, target = self.plain()
        (line,) = [x for x in self.notified(log) if 'plain' in x]
        self.awake('one', cwd=folder)
        if target not in self.seen('one', folder)[0]:
            self.assertNotIn('se te pregunta en la primera sesión', line)


if __name__ == '__main__':
    unittest.main()
