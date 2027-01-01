"""One live place in each project for the approvals its questions session cannot ask about (change account-switch-wakes).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_resume_desk -v   (from the repository root)
"""
import json
import os
import shutil
import subprocess
import sys
import time
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_resume_approval_batch import ASK_QUEUE, BatchHarness, NOW, batches, cost, ledger

try:
    import resume_desk as desk   # noqa: E402
except ImportError:
    desk = None
HOOK = os.path.join(REPO_ROOT, 'global', 'hooks', 'ask-queue-prompt')
APPROVAL = os.path.join(REPO_ROOT, 'global', 'scripts', 'resume-approval')
LOCK_BIN = os.path.join(REPO_ROOT, 'global', 'scripts', 'supervisor-lock')


class DeskTests(BatchHarness):
    def setUp(self):
        super().setUp()
        self.set_piece({'notify': False})
        self.a, self.b = self.waiting('proj-a', 'aaa'), self.waiting('proj-b', 'bbb')
        batches.sync(now=NOW)
        self.of = {b['project']: bid for bid, b in batches.open_batches().items()}

    def project(self, name):
        new = name not in self.projects
        folder = super().project(name)
        if new:
            subprocess.run(['git', 'init', '-q', folder], check=True)
        return folder

    def worktree(self, name):
        folder, path = self.project(name), os.path.join(self.tmp, 'trees', name)
        git = ['git', '-C', folder, '-c', 'user.name=x', '-c', 'user.email=x@example.invalid']
        subprocess.run([*git, 'commit', '-q', '--allow-empty', '-m', 'x'], check=True)
        subprocess.run([*git, 'worktree', 'add', '-q', '--detach', path], check=True)
        return path

    def awake(self, cli, project='proj-a', cwd=None):
        self.registry(cli, host='local_' + cli, cwd=cwd or self.project(project))
        return cli

    def gone(self, cli):
        for name in os.listdir(self.dirs['sessions']):
            path = os.path.join(self.dirs['sessions'], name)
            if f'"{cli}"' in open(path).read():
                os.remove(path)

    def caller(self, cli):
        os.environ['CLAUDE_CODE_SESSION_ID'] = cli

    def said(self, cli, at, project='proj-a'):
        self.transcript(cli, [{'type': 'user', 'origin': {'kind': 'human'}, 'timestamp': self.stamp(at), 'message': {'content': 'sí'}}],
                        cwd=self.project(project))

    def stamp(self, at):
        from datetime import datetime, timezone
        return datetime.fromtimestamp(at, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

    def asks_itself(self, project='proj-a'):
        """A live questions session of the project that can ask."""
        self.questions_session('local_q', project)
        self.registry('cli-local_q', host='local_q', cwd=self.project(project))
        batches.sync(now=NOW)

    # -- whose batches ------------------------------------------------------------------------------------------------

    def test_a_session_is_asked_about_its_own_project_only_and_once(self):
        self.awake('one'), self.awake('two')
        self.assertEqual([self.of['proj-a']], desk.take('one', NOW))
        self.assertEqual([], desk.take('two', NOW + 60), 'a second place would ask the same question')
        self.assertEqual([self.of['proj-a']], desk.take('one', NOW + 60))

    def test_two_projects_have_their_place_at_once(self):
        self.awake('one'), self.awake('other', 'proj-b')
        desk.take('one', NOW), desk.take('other', NOW)
        for cli, project in (('one', 'proj-a'), ('other', 'proj-b')):
            self.assertEqual([self.of[project]], desk.held_by([cli], NOW))
            self.assertEqual(set(self.of.values()) - {self.of[project]}, desk.held_elsewhere([cli], NOW))

    def test_a_project_with_nothing_of_its_own_is_told_nothing(self):
        self.awake('one', 'proj-c')
        self.assertEqual([], desk.take('one', NOW))
        self.assertEqual([], desk.held_by(['one'], NOW))

    def test_a_worktree_is_its_checkout(self):
        self.awake('one', cwd=self.worktree('proj-a'))
        self.assertEqual([self.of['proj-a']], desk.take('one', NOW))

    def test_a_session_without_a_project_takes_none(self):
        home = os.path.join(self.tmp, 'folder')
        os.makedirs(home)
        self.awake('plain', cwd=home), self.awake('lost', cwd=os.path.join(self.tmp, 'deleted'))
        for cli in ('plain', 'lost', 'unknown'):
            self.assertEqual([], desk.take(cli, NOW), cli)

    def test_an_order_about_a_batch_of_another_project_does_not_open_it_here(self):
        self.awake('one')
        self.assertEqual([self.of['proj-a']], desk.take('one', NOW, only=self.of['proj-b']))
        self.assertEqual([self.of['proj-a']], desk.held_by(['one'], NOW))

    def test_a_paused_project_and_one_asleep_by_order_do_not_ask(self):
        self.awake('one')
        desk.take('one', NOW)
        with mock.patch.object(cost.supervisor_module('providers'), 'pause_of', return_value={'since': 1}):
            self.assertEqual(([], []), (desk.take('one', NOW), desk.held_by(['one'], NOW)))
        with mock.patch.object(cost.supervisor_module('asleep'), 'holds', return_value=True):
            self.assertEqual([], desk.take('one', NOW))
        self.assertEqual([self.of['proj-a']], desk.take('one', NOW))

    def twin(self):
        """Another project in a folder with the same name, and its stopped session."""
        folder = os.path.join(self.tmp, 'more', 'proj-a')
        os.makedirs(folder)
        subprocess.run(['git', 'init', '-q', folder], check=True)
        target = self.seed_stopped('ccc', 240000, model='claude-opus-5-5', cwd=folder)
        self.admit('revive', [target])
        return folder, target

    def batch_of(self, target):
        (found,) = [bid for bid, b in batches.open_batches().items() if target in b['targets']]
        return found

    def test_two_projects_with_one_name_are_not_mixed(self):
        """The path of its folder tells a project from another one, not its name."""
        folder, target = self.twin()
        batches.sync(now=NOW)
        self.assertEqual(self.of['proj-a'], self.batch_of(self.a), 'the first one keeps its batch')
        self.awake('one'), self.awake('two', cwd=folder)
        self.assertEqual(([self.batch_of(self.a)], [self.batch_of(target)]), (desk.take('one', NOW), desk.take('two', NOW)))
        first, second = (batches.find_batch(self.batch_of(t)) for t in (self.a, target))
        self.assertEqual('resume:proj-a', batches.notice_key(first))
        self.assertNotEqual('resume:proj-a', batches.notice_key(second))
        self.assertIn(folder, batches.where(second), 'the same name twice says nothing')
        self.assertNotIn(folder, batches.where(first))

    def test_a_batch_an_older_version_mixed_is_read_and_split(self):
        folder, target = self.twin()
        batches.sync(now=NOW)
        mine, its = self.batch_of(self.a), self.batch_of(target)
        stored = batches._batches()
        stored.pop(its)
        stored[mine]['targets'] = sorted([self.a, target])
        for one in stored.values():
            one.pop('notice', None)
        stored['closed'] = dict(stored[mine], id='closed', status='closed', cwd=folder, targets=[])
        ledger._write_json('batches.json', stored)
        self.assertEqual({self.a}, {s['session'] for s in batches.dialog(mine, now=NOW)['sessions']}, 'before the next pass too')
        batches.sync(now=NOW + 60)
        self.assertEqual(mine, self.batch_of(self.a))
        self.assertNotEqual(mine, self.batch_of(target))
        self.awake('two', cwd=folder)
        self.assertEqual([self.batch_of(target)], desk.take('two', NOW + 60))
        key = batches.notice_key(batches.find_batch(self.batch_of(target)))
        self.assertEqual('resume:proj-a', batches.notice_key(batches.find_batch(mine)))
        self.assertEqual(2, len({key, 'resume:proj-a'}))
        batches.answer(self.batch_of(target), deny=[target], now=NOW + 60)
        self.admit('revive', [self.seed_stopped('eee', 240000, model='claude-opus-5-5', cwd=folder)])
        batches.sync(now=NOW + 90)
        again = next(b for b in batches.open_batches().values() if b['cwd'] == folder)
        self.assertEqual(key, batches.notice_key(again), 'its next batch is the same matter')

    def test_the_questions_session_of_the_other_project_with_that_name_never_asks(self):
        folder, target = self.twin()
        self.asks_itself()
        named = [[s['local'] for s in batches.find_batch(self.batch_of(t))['questions_sessions']] for t in (self.a, target)]
        self.assertEqual([['local_q'], []], named)
        shutil.rmtree(folder)
        batches.sync(now=NOW + 60)
        self.assertEqual([], batches.find_batch(self.batch_of(target))['questions_sessions'], 'nor when its folder is gone')

    def test_a_folder_without_a_project_asks_in_itself_only(self):
        folder, inside = (os.path.join(self.tmp, 'plain', *more) for more in ((), ('inside',)))
        os.makedirs(inside)
        target = self.seed_stopped('ppp', 240000, model='claude-opus-5-5', cwd=folder)
        self.admit('revive', [target])
        batches.sync(now=NOW)
        self.awake('in', cwd=inside), self.awake('here', cwd=folder), self.awake('one')
        self.assertEqual(([], [self.batch_of(target)], [self.of['proj-a']]), tuple(desk.take(c, NOW) for c in ('in', 'here', 'one')))

    def test_what_no_session_can_ask_says_where_it_is_answered(self):
        """Its folder is gone, or its project is paused: a promise of the first session he types in would be false."""
        batch = batches.find_batch(self.of['proj-a'])
        os.environ['SUPERVISOR_NOTIFY'] = ''
        self.assertIn('primera sesión', batches.where(batch))
        with mock.patch.object(cost.supervisor_module('providers'), 'pause_of', return_value={'since': 1}):
            self.assertIn('pausa', batches.where(batch))
            self.assertNotIn('primera sesión', batches.where(batch))
            self.assertIn('al reanudarlo', batches.where(batch))
        shutil.rmtree(batch['cwd'])
        self.assertIn('ya no existe', batches.where(batch))
        self.assertIn('orden tuya', batches.where(batch), 'nothing groups the notices here, so none has options')
        with mock.patch.object(batches.notice_client, 'grouped', return_value=True):
            self.assertIn('en su aviso del escritorio', batches.where(batch))
        log = self.notifier()
        self.set_piece({'notify': True})
        target = self.seed_stopped('ggg', 240000, model='claude-opus-5-5', cwd=os.path.join(self.tmp, 'left', 'proj-g'))
        self.admit('revive', [target])
        batches.sync(now=NOW)
        (line,) = [x for x in self.notified(log) if 'proj-g' in x]
        self.assertNotIn('primera sesión', line)
        self.assertIn('ya no existe', line)

    def test_the_file_of_an_older_version_gives_each_session_only_its_own(self):
        """It held one place, with the batches of every project."""
        self.awake('one'), self.awake('two'), self.awake('other', 'proj-b')
        ledger._write_json('desk.json', {'session': 'one', 'ids': ['one', 'local_one'], 'batches': sorted(self.of.values()), 'at': NOW})
        self.assertEqual([self.of['proj-a']], desk.held_by(['one'], NOW))
        self.assertEqual([], desk.take('two', NOW + 60))
        self.assertEqual([self.of['proj-b']], desk.take('other', NOW + 60))
        self.assertEqual([self.of['proj-a']], desk.held_by(['one'], NOW + 60), 'and it keeps its place')

    # -- when the place passes on ---------------------------------------------------------------------------------------

    def test_the_place_passes_on_when_its_session_is_gone(self):
        self.awake('one'), self.awake('two')
        desk.take('one', NOW)
        self.gone('one')
        self.assertEqual(1, len(desk.take('two', NOW + 60)))

    def test_a_question_on_screen_keeps_the_place_and_one_never_asked_does_not(self):
        self.awake('one'), self.awake('two')
        desk.take('one', NOW)
        self.assertEqual(1, len(desk.take('two', NOW + 2 * desk.HOLD_S)))
        self.transcript('two', [{'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'id': 't1', 'name': 'AskUserQuestion', 'input': {}}]}}], cwd=self.project('proj-a'))
        self.assertEqual([], desk.take('one', NOW + 9 * desk.HOLD_S))

    # -- the questions session of the project goes first ------------------------------------------------------------------

    def test_a_batch_its_own_questions_session_can_ask_about_stays_there(self):
        self.asks_itself()
        self.awake('one'), self.awake('other', 'proj-b')
        self.assertEqual([], desk.take('one', NOW + 60))
        self.assertEqual([self.of['proj-b']], desk.take('other', NOW + 60))

    def test_a_wake_nobody_delivers_for_minutes_frees_the_question(self):
        self.asks_itself()
        self.awake('one')
        self.assertEqual(1, len(desk.take('one', NOW + desk.OWED_S + 60)))

    def test_a_questions_session_that_is_itself_in_the_batch_cannot_ask(self):
        self.asks_itself()
        stored = batches._batches()
        stored[self.of['proj-a']]['targets'].append('local_q')
        ledger._write_json('batches.json', stored)
        self.awake('one')
        self.assertEqual(1, len(desk.take('one', NOW + 60)))

    def test_while_the_place_is_held_no_other_wake_is_owed_in_its_project(self):
        self.questions_session('local_q', 'proj-a'), self.questions_session('local_r', 'proj-b')
        batches.sync(now=NOW)
        self.assertEqual(2, len(batches.pending_wakes()))
        self.awake('one')
        desk.take('one', NOW)
        self.assertEqual(['proj-b'], [w['project'] for w in batches.pending_wakes()])

    # -- the question and the answer ------------------------------------------------------------------------------------

    def test_the_question_and_the_answer_are_about_the_sessions_of_the_project(self):
        self.awake('one')
        desk.take('one', NOW)
        self.caller('one')
        view = batches.dialog('desk', now=NOW)
        self.assertIn('proj-a', view['text'])
        self.assertNotIn('proj-b', view['text'])
        self.assertEqual({self.a}, {s['session'] for s in view['sessions']})
        self.said('one', NOW - 30)
        with self.assertRaises(batches.AnswerError):
            batches.answer('desk', approve=[self.a, self.b], now=NOW)
        self.assertEqual([self.a], batches.answer('desk', approve=[self.a], now=NOW)['approved'])
        self.assertEqual(['proj-b'], [b['project'] for b in batches.open_batches().values()])

    def test_his_no_given_where_he_is_asked_counts(self):
        other = self.waiting('proj-a', 'aab')
        batches.sync(now=NOW)
        self.awake('one'), self.caller('one')
        desk.take('one', NOW)
        self.said('one', NOW - 30)
        done = batches.answer('desk', approve=[other], deny=[self.a], now=NOW)
        self.assertEqual(([other], [self.a], []), (done['approved'], done['denied'], done['left']))
        self.assertEqual('DENIED', self.admit('revive', [self.a])['results'][0]['verdict'])
        self.assertEqual(['proj-b'], [b['project'] for b in batches.open_batches().values()])

    def test_the_place_cannot_approve_without_his_message(self):
        self.awake('one')
        desk.take('one', NOW)
        self.caller('one')
        self.said('one', NOW - 7200)
        with self.assertRaises(batches.AnswerError):
            batches.answer('desk', approve=[self.a], now=NOW)
        self.assertIn(self.a, ledger.pending())

    def typed(self, at, **marks):
        return [{'type': 'user', 'timestamp': self.stamp(at), 'message': {'content': 'sí, esa'}, **marks}]

    def dialog(self, at):
        asked = {'type': 'tool_use', 'id': 'toolu_1', 'name': 'AskUserQuestion', 'input': {'questions': []}}
        return [{'type': 'assistant', 'timestamp': self.stamp(at - 5), 'message': {'content': [asked]}},
                {'type': 'user', 'timestamp': self.stamp(at), 'toolUseResult': {'answers': {'¿La reanudo?': 'Sí'}},
                 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'toolu_1', 'content': 'Sí'}]}}]

    def program(self, *args):
        env = dict(os.environ, SUPERVISOR_LOCK_BIN=LOCK_BIN, CLAUDE_CODE_SESSION_ID='one')
        return subprocess.run([sys.executable, APPROVAL, *args], env=env, cwd=self.project('proj-a'), capture_output=True,
                              text=True, timeout=60)

    def test_the_real_program_approves_on_his_answer_and_on_what_he_typed(self):
        """What an approval grants rests on a record that is his for certain: one without `origin` may be a program's."""
        now = time.time()
        for name, command, at, no in (
                ('answer', ('answer', 'desk', '--approve', self.a, '--now', str(NOW)), NOW, 2),
                ('approve', ('approve', '--target', self.a, '--order', 'sí, esa'), now, 3)):
            for how, records, code in (('no origin', self.typed(at - 30), no),
                                       ('a dialog', self.dialog(at - 30), 0),
                                       ('typed', self.typed(at - 30, origin={'kind': 'human'}), 0)):
                with self.subTest(command=name, how=how):
                    self.tearDown()
                    self.doCleanups()
                    self.setUp()
                    self.awake('one')
                    desk.take('one', NOW)
                    self.transcript('one', records, cwd=self.project('proj-a'))
                    done = self.program(*command)
                    self.assertEqual(done.returncode, code, done.stdout + done.stderr)
                    self.assertEqual(self.a in ledger.pending(), code != 0)

    def test_a_batch_of_another_project_is_not_shown_and_it_says_where(self):
        self.awake('one'), self.caller('one')
        self.said('one', NOW - 30)
        view = batches.dialog(self.of['proj-b'], now=NOW)
        self.assertEqual(([], []), (view['sessions'], view['choices']))
        self.assertIn('primera sesión de «proj-b» en la que escribas', view['text'])
        with self.assertRaisesRegex(batches.AnswerError, 'proj-b'):
            batches.answer(self.of['proj-b'], approve=[self.b], now=NOW)
        self.assertTrue(batches.dialog(self.of['proj-a'], now=NOW)['sessions'], 'its own, as always')
        os.environ.pop('CLAUDE_CODE_SESSION_ID')
        self.assertTrue(batches.dialog(self.of['proj-b'], now=NOW)['sessions'], 'a terminal of his has no project')

    def test_a_session_that_does_not_ask_approves_nothing_and_none_approves_itself(self):
        for cli in ('other', 'aaa'):
            self.caller(cli)
            with self.subTest(caller=cli), self.assertRaises(batches.AnswerError):
                batches.answer(self.of['proj-a'], approve=[self.a], now=NOW)
        self.assertIn(self.a, ledger.pending())

    # -- the real hook --------------------------------------------------------------------------------------------------

    def hook(self, cli, prompt='hola', cwd=None):
        """What the session gets when he types there. Its folder is the one it is known by."""
        env = dict(os.environ, SUPERVISOR_LOCK_BIN=LOCK_BIN, ASK_QUEUE_BIN=ASK_QUEUE, PROJECT_PAUSE_BIN='/nonexistent',
                   RESUME_APPROVAL_NOW=str(NOW + 60))
        out = subprocess.run([sys.executable, HOOK], env=env, capture_output=True, text=True, input=json.dumps(
            {'session_id': cli, 'prompt': prompt, 'cwd': cwd or self.project('proj-a'), 'hook_event_name': 'UserPromptSubmit'}))
        return json.loads(out.stdout)['hookSpecificOutput']['additionalContext'] if out.stdout.strip() else ''

    def shown(self, cli):
        """The sessions the question of `cli` names, by the command its text gives."""
        out = subprocess.run([sys.executable, APPROVAL, 'show', 'desk', '--json', '--now', str(NOW + 60)], capture_output=True,
                             text=True, env=dict(os.environ, CLAUDE_CODE_SESSION_ID=cli))
        return {s['session'] for s in json.loads(out.stdout)['sessions']}

    def test_his_prompt_in_a_project_brings_only_its_own_question(self):
        self.awake('one'), self.awake('two')
        self.assertNotIn('desk', self.hook('one', '<task-notification>x</task-notification>'))
        text = self.hook('one')
        self.assertIn('resume-approval show desk --dialog', text)
        self.assertIn('este proyecto', text)
        self.assertIn('Mientras tanto', text)
        self.assertEqual({self.a}, self.shown('one'))
        self.assertNotIn('show desk', self.hook('two'))
        self.assertNotIn('show desk', self.hook('one'), 'told once, not at every prompt')

    def test_his_prompt_in_a_project_with_nothing_waiting_brings_nothing(self):
        self.awake('one', 'proj-c')
        self.assertEqual('', self.hook('one', cwd=self.project('proj-c')))
        self.assertEqual(set(), self.shown('one'))
        self.assertEqual('', self.hook('one', cwd=self.project('proj-a')), 'nor while it works for a moment in another folder')

    def test_his_prompt_in_a_worktree_brings_the_question_of_its_project(self):
        tree = self.worktree('proj-a')
        self.awake('one', cwd=tree)
        self.assertIn('show desk', self.hook('one', cwd=tree))
        self.assertEqual({self.a}, self.shown('one'))

    def test_the_questions_session_of_a_project_gets_its_batch_as_always(self):
        self.asks_itself('proj-b')
        text = self.hook('cli-local_q', cwd=self.project('proj-b'))
        self.assertIn("resume-approval show", text)
        self.assertIn(self.of['proj-b'], text)
        self.assertNotIn(self.of['proj-a'], text)
        self.assertNotIn('show desk', text)

    def test_the_questions_session_of_another_project_gets_nothing_while_it_works_in_this_one(self):
        """Both projects have their supervisor, and the folder of the prompt is in the other one."""
        self.asks_itself('proj-b')
        with cost.supervisor_module('lock').Store() as store:
            for name, asks in (('proj-a', 'local_z'), ('proj-b', 'local_q')):
                owner = dict(cost.supervisor_module('projects').resolve(self.project(name)), project=name, session_id='local_' + name,
                             mailbox=asks, started='a', state='running', phase='F2', round=1,
                             heartbeat=cost.supervisor_module('util').now_iso())
                store.write(owner['key'], owner)
        text = self.hook('cli-local_q', cwd=self.project('proj-a'))
        self.assertNotIn(self.of['proj-a'], text)
        self.assertNotIn('resume-approval', text)
        self.assertEqual(set(), self.shown('cli-local_q'))

    def test_nobody_of_a_project_to_ask_leaves_its_batch_open_and_its_notice_says_where(self):
        log = self.notifier()
        self.set_piece({'notify': True})
        target = self.waiting('proj-d', 'ddd')
        batches.sync(now=NOW)
        (line,) = [x for x in self.notified(log) if 'proj-d' in x]
        self.assertIn('primera sesión de «proj-d» en la que escribas', line)
        self.awake('one')
        self.hook('one')
        self.assertEqual({self.a}, self.shown('one'))
        self.assertIn(target, ledger.pending())
        self.assertIn('proj-d', {b['project'] for b in batches.open_batches().values()})

    def test_one_desktop_notice_for_all_the_projects(self):
        log = self.notifier()
        self.set_piece({'notify': True})
        self.waiting('proj-d', 'ddd'), self.waiting('proj-e', 'eee')
        batches.sync(now=NOW)
        lines = [line for line in open(log).read().splitlines() if line.strip()]
        self.assertEqual(1, len(lines), lines)
        for name in ('proj-d', 'proj-e'):
            self.assertIn(name, lines[0])
