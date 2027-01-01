"""Eighth attempt to break the control of questions: a question comes back once by its clock, and a presence that cannot be read in
time counts as away. The tests that fail are findings; the ones marked `holds` passed when they were written."""
import json
import os
import subprocess
import sys
import unittest

from scripts.toolkit.tests.pieces import test_question_queue as queue, test_question_recovered as recovered
from scripts.toolkit.tests.pieces import test_question_refuted_signing as signing
from scripts.toolkit.tests.pieces.test_question_reopened import OLD

Q, DAY = recovered.Q, 60 * 25


class OnceBase(recovered.RecoveredBase):
    def setUp(self):
        super().setUp()
        self.gone({OLD: False})
        self.edit(ts=self.stamp(DAY * 3), asked_ts=self.stamp(DAY), asked_not_opened=None)

    def lives(self, *records):
        self.path = self.talk(*(records or [self.typed('hello', DAY * 3)]), session=recovered.CLI)

    def shows(self, minutes=DAY):
        """It is shown in the same session, its dialog opens, and this long passes."""
        self.assertEqual(self.run_cli('asked', self.item, '--to', OLD).returncode, 0)
        self.assertEqual(self.stored()['status'], 'asked')
        self.edit(asked_ts=self.stamp(minutes), asked_not_opened=None)

    def prompted(self, session):
        """What a session is told of the queue when he writes in it."""
        event = {'hook_event_name': 'UserPromptSubmit', 'session_id': session, 'cwd': self.project, 'prompt': 'sigue con la web'}
        done = subprocess.run([sys.executable, str(signing.signing.REPO_ROOT / 'global/hooks/ask-queue-prompt')], input=json.dumps(event),
                              capture_output=True, text=True, timeout=60, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def is_due(self):
        return self.item in self.due()


class OnceTest(OnceBase):
    def test_it_comes_back_once_and_then_the_session_that_queued_it_is_told(self):        # holds
        self.lives()
        self.assertTrue(self.is_due())
        self.shows()
        self.assertFalse(self.is_due())
        self.assertIn('final batch', self.run_cli('list', '--project', self.project).stdout)
        self.assertIn(self.item, self.prompted(queue.SESSION))

    def test_one_he_put_off_has_its_return_left(self):        # holds
        self.edit(asked_ts=self.stamp(DAY * 2))
        self.lives(*self.dialog((Q, signing.LATER), ids=(self.item,), minutes=DAY * 2 - 5))
        self.assertTrue(self.is_due())
        self.shows()
        self.assertTrue(self.is_due())
        self.shows()
        self.assertFalse(self.is_due())

    def test_one_reopened_by_a_note_has_its_return_left(self):        # holds
        self.lives()
        os.unlink(self.path)
        self.edit(asked_ts=self.stamp(60))
        self.run_cli('answer', self.item, '--text', 'The blue one')
        self.assertTrue(self.is_due())
        self.shows()
        self.assertTrue(self.is_due())

    def test_a_second_showing_that_he_did_not_see_does_not_end_it(self):        # holds
        self.lives()
        self.assertTrue(self.is_due())
        self.assertEqual(self.run_cli('asked', self.item, '--to', OLD).returncode, 0)
        self.edit(asked_ts=self.stamp(DAY))         # nobody confirmed that it opened
        self.assertTrue(self.is_due())
        self.shows(60 * 5)
        cut = self.dialog((Q, ''), ids=(self.item,), minutes=120, error=True)
        cut[1]['message']['content'][0]['content'] = "The user doesn't want to proceed with this tool use."
        cut[1]['toolDenialKind'] = 'user-rejected'
        self.lives(*cut)                            # he dismissed it two hours ago: later is not never
        self.assertTrue(self.is_due())

    def test_an_answer_to_the_second_showing_of_one_that_was_not_read_is_his(self):        # holds
        self.lives()
        os.unlink(self.path)
        self.assertIn('not read', self.due())
        self.shows()
        self.lives(*self.dialog((Q, 'Green'), ids=(self.item,), minutes=60))
        self.assertFalse(self.is_due())
        self.assertEqual(self.stored().get('answer'), 'Green')

    def test_a_new_order_of_his_that_it_blocks_brings_it_back(self):
        """Shown twice and left; days later he orders something else, and the same question stops it. He is told of it
        neither by a batch nor where he gave the order: the item keeps the session that queued it first."""
        self.lives()
        self.assertTrue(self.is_due())
        self.shows()
        self.assertFalse(self.is_due())
        self.talk(self.typed('print the leaflet today', 5), session='cli-new')
        self.env['CLAUDE_CODE_SESSION_ID'] = 'cli-new'
        again = self.admitted('--order', 'print the leaflet today')
        self.assertEqual(again, self.item)
        self.assertEqual(self.stored()['order'], 'print the leaflet today')
        self.assertTrue(self.is_due() or self.item in self.prompted('cli-new'), self.run_cli('list', '--project', self.project).stdout)
        self.assertIn(self.item, self.prompted('cli-new'))

    def test_nothing_but_a_later_message_of_his_there_brings_it_back(self):        # holds
        """Without one, an agent would show him the question again as often as it writes an order."""
        order = 'print the leaflet today'
        older, later = self.typed(order, 60 * 40), self.typed(order, 5)
        agent = dict(later, origin={'kind': 'task-notification'})
        relayed = dict(self.typed(f'<agent-message from="a1">\n{order}\n</agent-message>', 5), origin={'kind': 'peer'})
        cases = {'an older message': ('cli-new', [older]), 'a notice': ('cli-new', [older, agent]),
                 'another agent': ('cli-new', [older, relayed]), 'of a subagent': ('cli-new', [older, dict(later, isSidechain=True)]),
                 'typed in another session': ('cli-third', [later]), 'no conversation': (None, [])}
        for name, (session, records) in cases.items():
            with self.subTest(name):
                self.lives()
                self.edit(status='asked', asked_ts=self.stamp(DAY), asked_to=OLD, asked_lost_ts=None, came_back=True,
                          order='publish it today')
                self.talk(self.typed('hello', DAY * 2), session='cli-new')
                if session:
                    self.talk(*records, session=session)
                self.env['CLAUDE_CODE_SESSION_ID'] = 'cli-new'
                self.add_again(order)
                self.assertFalse(self.is_due())

    @unittest.expectedFailure
    def test_a_session_cannot_name_another_one_where_he_typed(self):
        """`add --session` of a session where he wrote of something else (a gap: a real message of his, and not there)."""
        self.lives()
        self.edit(came_back=True)
        self.talk(self.typed('hello', DAY * 2), session='cli-new')
        self.talk(self.typed('the menu, in blue', 5), session='cli-third')
        self.env['CLAUDE_CODE_SESSION_ID'] = 'cli-new'
        self.put('--reason', 'datum', '--tried', 'looked in the site and the notes', '--looked', self.rule, '--session', 'cli-third')
        self.assertFalse(self.is_due())

    def add_again(self, order):
        return self.put('--reason', 'datum', '--tried', 'looked in the site and the notes', '--looked', self.rule, '--order', order)

    def test_one_message_of_his_brings_it_back_once(self):        # holds
        self.lives()
        self.edit(came_back=True)
        self.talk(self.typed('print the leaflet today', 60), session='cli-new')
        self.env['CLAUDE_CODE_SESSION_ID'] = 'cli-new'
        self.add_again('print the leaflet today')
        self.shows(30)
        self.add_again('print the leaflet today, he says')
        self.assertFalse(self.is_due())

    def test_the_order_that_brought_it_back_is_not_taken_as_its_answer(self):
        """It was shown in this session, and the only thing he typed afterwards is the order. Nobody has shown it again yet."""
        self.lives(self.typed('hello', DAY * 3), self.typed('print the leaflet today', 5))
        self.edit(came_back=True)
        self.env['CLAUDE_CODE_SESSION_ID'] = recovered.CLI
        self.add_again('print the leaflet today')
        self.assertTrue(self.is_due())
        done = self.run_cli('answer', self.item, '--text', 'Leave the gap')
        self.assertNotEqual(self.stored().get('answer'), 'print the leaflet today', done.stdout + done.stderr)


class UnreadPresenceTest(OnceBase):
    """He is here, his conversation is not read in time, and the session repeats the question as it was told to: the
    denied dialog took its mark of `asked` away, and the denial says to mark it again."""
    def opens(self, records):
        path = self.talk(*records, session='cli-new')
        if not records[1:]:
            with open(path, 'a') as fh:
                fh.write(json.dumps({'type': 'x', 'timestamp': self.stamp(0), 'x': 'x' * (97 << 20)}) + '\n')
        event = {'hook_event_name': 'PreToolUse', 'tool_name': 'AskUserQuestion', 'session_id': 'cli-new', 'cwd': self.project,
                 'tool_use_id': 'toolu_w', 'transcript_path': path,
                 'tool_input': {'metadata': {'source': f'ask-queue:{self.item}'}, 'questions': [
                     {'question': Q + '\n\nMientras tanto: nada, porque falta el dato.',
                      'options': [{'label': 'Leave the gap'}, {'label': 'Preguntarme más tarde'}]}]}}
        done = subprocess.run([sys.executable, self.command, 'hook'], input=json.dumps(event), capture_output=True, text=True,
                              env=self.env, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return done.stdout

    def setUp(self):
        super().setUp()
        self.command = self.lock_command()
        self.edit(status='open', asked_ts=None, asked_to=None)

    def test_the_repeated_dialog_is_marked_as_shown(self):
        self.assertEqual(self.run_cli('asked', self.item, '--to', 'cli-new').returncode, 0)
        said = self.opens([self.typed('publish it today', 1)])
        self.assertIn('Repite la pregunta una vez', said)
        self.assertIn('ask-queue asked', said)
        self.assertEqual(self.run_cli('asked', self.item, '--to', 'cli-new').returncode, 0)      # the denial says so
        self.assertEqual(self.opens([self.typed('publish it today', 1), self.typed('go on', 1)]), '')
        self.assertFalse(self.is_due(), 'his dialog is on the screen, and it is due for another session')


if __name__ == '__main__':
    unittest.main()
