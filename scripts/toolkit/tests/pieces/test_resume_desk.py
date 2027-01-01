"""One live place for the approvals no questions session can ask about (change account-switch-wakes, item C).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_resume_desk -v   (from the repository root)
"""
import json
import os
import subprocess
import sys
import time

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_resume_approval_batch import ASK_QUEUE, BatchHarness, NOW, batches, cost, ledger

try:
    import resume_desk as desk   # noqa: E402
except ImportError:
    desk = None
HOOK = os.path.join(REPO_ROOT, 'global', 'hooks', 'ask-queue-prompt')
RESUME_BIN = os.path.join(REPO_ROOT, 'global', 'scripts', 'resume-approval')
LOCK_BIN = os.path.join(REPO_ROOT, 'global', 'scripts', 'supervisor-lock')


class DeskTests(BatchHarness):
    def setUp(self):
        super().setUp()
        self.set_piece({'notify': False})
        self.a, self.b = self.waiting('proj-a', 'aaa'), self.waiting('proj-b', 'bbb')
        batches.sync(now=NOW)

    def awake(self, cli, project='proj-c'):
        self.registry(cli, host='local_' + cli, cwd=self.project(project))
        return cli

    def caller(self, cli):
        os.environ['CLAUDE_CODE_SESSION_ID'] = cli

    def test_every_project_is_asked_in_the_first_session_he_types_in_and_nowhere_else(self):
        self.awake('one'), self.awake('two')
        self.assertEqual(sorted(batches.open_batches()), sorted(desk.take('one', NOW)))
        self.assertEqual([], desk.take('two', NOW + 60), 'a second place would ask the same question')
        self.assertEqual(sorted(batches.open_batches()), sorted(desk.take('one', NOW + 60)))

    def test_the_place_passes_on_when_its_session_is_gone(self):
        self.awake('one'), self.awake('two')
        desk.take('one', NOW)
        for name in os.listdir(self.dirs['sessions']):
            path = os.path.join(self.dirs['sessions'], name)
            if '"one"' in open(path).read():
                os.remove(path)
        self.assertEqual(2, len(desk.take('two', NOW + 60)))

    def test_a_question_on_screen_keeps_the_place_and_one_never_asked_does_not(self):
        self.awake('one'), self.awake('two')
        desk.take('one', NOW)
        self.assertEqual(2, len(desk.take('two', NOW + 2 * desk.HOLD_S)))
        self.transcript('two', [{'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'id': 't1', 'name': 'AskUserQuestion', 'input': {}}]}}], cwd=self.project('proj-c'))
        self.assertEqual([], desk.take('one', NOW + 9 * desk.HOLD_S))

    def test_a_batch_its_own_questions_session_can_ask_about_stays_there(self):
        self.questions_session('local_q', 'proj-a')
        self.registry('cli-local_q', host='local_q', cwd=self.project('proj-a'))
        batches.sync(now=NOW)
        self.awake('one')
        self.assertEqual(['proj-b'], [batches.find_batch(b)['project'] for b in desk.take('one', NOW + 60)])

    def test_a_wake_nobody_delivers_for_minutes_frees_the_question(self):
        self.questions_session('local_q', 'proj-a')
        self.registry('cli-local_q', host='local_q', cwd=self.project('proj-a'))
        batches.sync(now=NOW)
        self.awake('one')
        self.assertEqual(2, len(desk.take('one', NOW + desk.OWED_S + 60)))

    def test_a_questions_session_that_is_itself_in_the_batch_cannot_ask(self):
        self.questions_session('local_q', 'proj-a')
        self.registry('cli-local_q', host='local_q', cwd=self.project('proj-a'))
        batches.sync(now=NOW)
        stored = batches._batches()
        for batch in stored.values():
            if batch['project'] == 'proj-a':
                batch['targets'].append('local_q')
        ledger._write_json('batches.json', stored)
        self.awake('one')
        self.assertEqual(2, len(desk.take('one', NOW + 60)))

    def test_while_the_place_is_held_no_other_wake_is_owed(self):
        self.questions_session('local_q', 'proj-a')
        batches.sync(now=NOW)
        self.assertEqual(1, len(batches.pending_wakes()))
        self.awake('one')
        desk.take('one', NOW)
        self.assertEqual([], batches.pending_wakes())

    def test_one_question_with_the_total_of_every_project_and_one_answer(self):
        self.awake('one')
        desk.take('one', NOW)
        self.caller('one')
        view = batches.dialog('desk', now=NOW)
        for part in ('proj-a', 'proj-b', '2 sesiones', 'En total'):
            self.assertIn(part, view['text'])
        self.assertEqual({self.a, self.b}, {s['session'] for s in view['sessions']})
        self.transcript('one', [{'type': 'user', 'timestamp': self.stamp(NOW - 30), 'origin': {'kind': 'human'},
                                 'message': {'content': 'sí'}}],
                        cwd=self.project('proj-c'))
        done = batches.answer('desk', approve=[self.a], deny=[self.b], now=NOW)
        self.assertEqual(([self.a], [self.b], []), (done['approved'], done['denied'], done['left']))
        self.assertFalse(batches.open_batches())

    def stamp(self, at):
        from datetime import datetime, timezone
        return datetime.fromtimestamp(at, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

    def test_the_place_cannot_approve_without_his_message(self):
        self.awake('one')
        desk.take('one', NOW)
        self.caller('one')
        self.transcript('one', [{'type': 'user', 'timestamp': self.stamp(NOW - 7200), 'message': {'content': 'sí'}}],
                        cwd=self.project('proj-c'))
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
        return subprocess.run([sys.executable, RESUME_BIN, *args], env=env, cwd=self.project('proj-c'), capture_output=True,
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
                    self.transcript('one', records, cwd=self.project('proj-c'))
                    done = self.program(*command)
                    self.assertEqual(done.returncode, code, done.stdout + done.stderr)
                    self.assertEqual(self.a in ledger.pending(), code != 0)

    def test_a_session_that_does_not_ask_approves_nothing_and_none_approves_itself(self):
        (bid,) = [b for b, v in batches.open_batches().items() if v['project'] == 'proj-a']
        for cli in ('other', 'aaa'):
            self.caller(cli)
            with self.subTest(caller=cli), self.assertRaises(batches.AnswerError):
                batches.answer(bid, approve=[self.a], now=NOW)
        self.assertIn(self.a, ledger.pending())

    def hook(self, cli, prompt='hola', project='proj-c'):
        env = dict(os.environ, SUPERVISOR_LOCK_BIN=LOCK_BIN, ASK_QUEUE_BIN=ASK_QUEUE, PROJECT_PAUSE_BIN='/nonexistent')
        out = subprocess.run([sys.executable, HOOK], env=env, capture_output=True, text=True, input=json.dumps(
            {'session_id': cli, 'prompt': prompt, 'cwd': self.project(project), 'hook_event_name': 'UserPromptSubmit'}))
        return json.loads(out.stdout)['hookSpecificOutput']['additionalContext'] if out.stdout.strip() else ''

    def test_his_prompt_in_any_session_brings_the_question_and_a_notice_does_not(self):
        self.awake('one'), self.awake('two')
        self.assertNotIn('desk', self.hook('one', '<task-notification>x</task-notification>'))
        text = self.hook('one')
        self.assertIn('resume-approval show desk --dialog', text)
        self.assertIn('Mientras tanto', text)
        self.assertNotIn('show desk', self.hook('two'))
        self.assertNotIn('show desk', self.hook('one'), 'told once, not at every prompt')

    def test_one_desktop_notice_for_all_the_projects(self):
        log = self.notifier()
        self.set_piece({'notify': True})
        self.waiting('proj-d', 'ddd'), self.waiting('proj-e', 'eee')
        batches.sync(now=NOW)
        lines = [line for line in open(log).read().splitlines() if line.strip()]
        self.assertEqual(1, len(lines), lines)
        for name in ('proj-d', 'proj-e'):
            self.assertIn(name, lines[0])
