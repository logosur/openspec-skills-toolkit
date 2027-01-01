"""An answer he gave in a dialog and that nobody recorded is not asked again (change supervision-hierarchy, I16).

The queue is the real command as a separate process, over a transcript written here; whether the session is gone is the double of
`test_question_reopened`."""
import json
import os
import subprocess
import sys
import time
import unittest
from datetime import datetime

from scripts.toolkit.tests.pieces import test_ask_queue
from scripts.toolkit.tests.pieces.test_question_reopened import GoneBase, OLD

CLI, Q = 'cli-old', 'Which phone goes on the page?'


class RecoveredBase(GoneBase):
    def setUp(self):
        super().setUp()
        self.item = self.admitted('--order', 'publish it today')
        self.asked(self.item)
        self.edit(asked_ts=self.stamp(120), ts=self.stamp(180))

    def dialog(self, *pairs, ids=(), minutes=60, error=False, tid='toolu_d', **result):
        """The records of a dialog: pairs of (question, answer)."""
        args = {'questions': [{'question': q} for q, _ in pairs]}
        if ids:
            args['metadata'] = {'source': 'ask-queue:' + ','.join(ids)}
        done = self.result(tid, error=error, minutes=minutes)
        if not error:
            done['toolUseResult'] = {'questions': args['questions'], 'answers': dict(pairs), **result}
        return [self.call('AskUserQuestion', args, tid, minutes + 1), done]

    def left(self, *records):
        """What the conversation of the session that is gone says."""
        self.path = self.talk(*records, session=CLI)
        self.gone({OLD: True})

    def stored(self, item=None):
        with open(self.store()) as fh:
            return next(one for one in map(json.loads, fh) if one['id'] == (item or self.item))

    @staticmethod
    def minutes_ago(stamp):
        return (time.time() - datetime.fromisoformat(stamp).timestamp()) / 60

    def store(self):
        return next(os.path.join(self.state, n) for n in os.listdir(self.state) if n.endswith('.jsonl'))


class RecoveredTest(RecoveredBase):
    def test_it_is_recorded_with_his_words_and_their_hour_and_is_not_due(self):
        for ids in ((self.item,), ()):          # named by the dialog, or the same question with no name
            with self.subTest(ids=ids):
                self.edit(status='asked', asked_ts=self.stamp(120))
                self.left(*self.dialog((Q, 'The blue one'), ids=ids))
                self.assertIn('(no items)', self.due())
                item = self.stored()
                self.assertEqual((item['status'], item['answer'], item['recovered_from']), ('answered', 'The blue one', OLD))
                self.assertEqual(item['answered_ts'][:10], self.stamp(60)[:10])
                self.assertAlmostEqual(self.minutes_ago(item['answered_ts']), 60, delta=1)
                self.assertEqual(self.run_cli('pending', self.item).stdout.split('\t')[3].strip(), 'The blue one')

    def test_each_question_of_a_batch_gets_its_own_answer(self):
        other = self.admitted(question='What colour has the door of the shop?')
        self.asked(other)
        self.edit(asked_ts=self.stamp(120))
        self.left(*self.dialog((Q, 'The blue one'), ('What colour has the door of the shop?', 'green'), ids=(self.item, other)))
        self.due()
        self.assertEqual([self.stored(i)['answer'] for i in (self.item, other)], ['The blue one', 'green'])

    def test_one_that_names_it_without_saying_which_question_is_told_and_not_guessed(self):
        self.left(*self.dialog(('Shall we open on Monday?', 'yes'), ('Is the colour right?', 'no'), ids=(self.item,)))
        self.assertIn('(no items)', self.due())
        self.assertEqual(self.stored()['status'], 'asked')

    def test_what_is_not_an_answer_of_his_leaves_it_due(self):
        call, done = self.dialog((Q, 'The blue one'), ids=(self.item,))
        cases = {'dismissed': self.dialog((Q, ''), error=True, ids=(self.item,)), 'never answered': [call],
                 'empty': self.dialog((Q, '  '), ids=(self.item,)), 'no dialog of that result': [done],
                 'a subagent': [dict(call, isSidechain=True), dict(done, isSidechain=True)],
                 'the call brought its answer': [json.loads(json.dumps(call).replace('"metadata"', '"answers": {"a": "b"}, "metadata"')), done],
                 'it ended by itself': self.dialog((Q, 'The blue one'), ids=(self.item,), afkTimeoutMs=60000),
                 'another question': self.dialog(('Shall we open on Monday?', 'yes')),
                 'before it was asked': self.dialog((Q, 'The red one'), ids=(self.item,), minutes=150),
                 'quoted in a command': [self.call('Bash', {'command': json.dumps(done)}, 'toolu_b'), self.result('toolu_b', json.dumps(done))]}
        for name, records in cases.items():
            with self.subTest(case=name):
                self.left(self.typed('hello', 200), *records, self.typed('bye', 5))
                self.assertIn('due now (1)', self.due())
                self.assertEqual(self.stored()['status'], 'asked')

    def test_a_conversation_that_cannot_be_read_leaves_it_asked_and_says_so(self):
        self.left(*self.dialog((Q, 'The blue one'), ids=(self.item,)))
        os.unlink(self.path)
        for read in (lambda: None, lambda: os.mkdir(self.path)):
            read()
            self.assertIn('(no items)', self.due())
            self.assertEqual(self.status(self.item), 'asked')
            listed = self.run_cli('list', '--project', self.project).stdout
            self.assertIn('not known whether he answered', listed)

    def test_the_conversation_is_read_once_while_it_does_not_change(self):
        self.left(self.typed('hello', 200))
        self.assertIn('due now (1)', self.due())
        kept = os.stat(self.path)
        with open(self.path, 'r+') as fh:       # same size and time: whoever reads it again finds garbage
            fh.write('x' * kept.st_size)
        os.utime(self.path, ns=(kept.st_atime_ns, kept.st_mtime_ns))
        os.chmod(self.path, 0)
        self.assertIn('due now (1)', self.due())
        os.chmod(self.path, 0o600)
        self.left(*self.dialog((Q, 'The blue one'), ids=(self.item,)))
        self.assertIn('(no items)', self.due())

    def test_what_he_typed_afterwards_is_his_answer(self):
        self.left(*self.dialog((Q, 'The blue one'), ids=(self.item,)), self.typed('Blue, and bigger', 30))
        self.assertEqual(self.run_cli('answer', self.item, '--text', 'Blue, and bigger').returncode, 0)
        self.assertEqual(self.stored()['answer'], 'Blue, and bigger')
        self.assertAlmostEqual(self.minutes_ago(self.stored()['answered_ts']), 30, delta=1)
        self.assertNotIn('recovered_from', self.stored())

    def test_what_is_recorded_by_hand_and_he_never_said_is_kept_apart(self):
        self.left(*self.dialog((Q, 'The blue one'), ids=(self.item,)))
        done = self.run_cli('answer', self.item, '--text', 'Blue, and bigger')
        self.assertEqual(done.returncode, 2)
        self.assertIn('The blue one', done.stderr)
        self.assertEqual(self.stored()['answer'], 'The blue one')
        self.assertEqual([one['answer'] for one in self.stored()['reported_apart']], ['Blue, and bigger'])
        listed = self.run_cli('list', '--project', self.project).stdout
        self.assertIn('Blue, and bigger', listed)

    def test_a_piece_of_what_he_typed_that_says_the_contrary_is_not_his(self):
        self.left(*self.dialog((Q, 'The blue one'), ids=(self.item,)), self.typed('Do not put the red one', 30))
        self.run_cli('answer', self.item, '--text', 'put the red one')
        self.assertEqual(self.stored()['answer'], 'Do not put the red one')

    def test_what_nobody_can_find_answers_what_has_no_answer_and_says_it(self):
        self.left(self.typed('hello', 200))
        done = self.run_cli('answer', self.item, '--text', 'The green one')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('not proved', done.stderr)
        self.assertIn('not proved', self.run_cli('pending', self.item).stdout)
        self.left(self.typed('hello', 200), *self.dialog((Q, 'The blue one'), ids=(self.item,), minutes=10))
        self.due()
        self.assertEqual(self.stored()['answer'], 'The blue one')

    def test_showing_it_again_is_refused_while_its_session_is_alive_too(self):
        self.left(*self.dialog((Q, 'The blue one'), ids=(self.item,)))
        self.gone({})
        self.assertEqual(self.status(self.item), 'answered')
        self.assertIn('already answered', self.run_cli('asked', self.item, '--to', 'local_new').stdout)
        self.assertEqual(self.stored()['answer'], 'The blue one')

    def test_no_dialog_about_it_opens_in_another_session(self):
        self.left(*self.dialog((Q, 'The blue one'), ids=(self.item,)))
        command = self.lock_command()
        for gone in ({OLD: True}, {}):
            self.edit(status='asked', answer=None)
            self.gone(gone)
            event = {'hook_event_name': 'PreToolUse', 'tool_name': 'AskUserQuestion', 'cwd': self.project, 'tool_use_id': 't',
                     'session_id': '20000000-0000-4000-8000-000000000000',
                     'tool_input': {'questions': [{'question': Q + '\n\nMientras tanto: nada, porque falta el dato.',
                                                   'options': [{'label': 'a'}, {'label': 'b'}]}],
                                    'metadata': {'source': f'ask-queue:{self.item}'}}}
            done = subprocess.run([sys.executable, command, 'hook'], input=json.dumps(event), capture_output=True,
                                  text=True, env=self.env, timeout=30)
            self.assertEqual((done.returncode, done.stderr), (0, ''))
            self.assertIn('The blue one', json.loads(done.stdout)['hookSpecificOutput']['permissionDecisionReason'])


class DoubtTest(RecoveredBase):
    """What he said in a dialog an hour ago, and something that says another thing since."""
    def record(self, text, session='cli-one'):
        self.env['CLAUDE_CODE_SESSION_ID'] = session
        self.env.pop('CLAUDE_CODE_HOST_SESSION_ID', None)
        return self.run_cli('answer', self.item, '--text', text)

    def said(self, answer, *typed, question=Q):
        self.left(*self.dialog((question, answer), ids=(self.item,)), *(self.typed(*one) for one in typed))

    def ends(self):
        item = self.stored()
        return item['status'], item['answer'], bool(item.get('doubt'))

    def test_a_paraphrase_ends_with_his_exact_words_from_the_same_session(self):
        self.said('The blue one')
        done = self.record('he wants the blue one')
        self.assertEqual(done.returncode, 2)
        self.assertIn('«The blue one»', done.stderr)
        self.assertIn('exact words', done.stderr)
        self.assertEqual(self.ends(), ('open', 'The blue one', True))
        self.assertEqual(self.record('The blue one', session='cli-two').returncode, 2)
        self.assertEqual(self.ends(), ('open', 'The blue one', True))
        self.assertEqual(self.record('The blue one').returncode, 0)
        self.assertEqual(self.ends(), ('answered', 'The blue one', False))

    def test_while_it_is_in_doubt_it_is_due_and_its_default_goes_on(self):
        self.said('Publish it')
        done = self.record('do it all and pay')
        self.assertIn('go on with the default', done.stderr)
        self.assertNotIn('Apply his', done.stderr)
        self.assertIn('due now (1)', self.due())

    def test_his_newer_answer_ends_it(self):
        self.said('Publish it')
        self.record('do it all and pay')
        self.said('Publish it', ('Leave it for Monday', 5))
        self.assertEqual(self.record('Leave it for Monday').returncode, 0)
        self.assertEqual(self.ends(), ('answered', 'Leave it for Monday', False))

    def test_a_newer_message_with_those_words_and_more(self):
        self.said('Publish it', ('Wait, do not publish it yet', 10))
        self.assertEqual(self.record('Publish it').returncode, 2)
        self.assertEqual(self.ends(), ('open', 'Publish it', True))
        self.assertEqual(self.record('Publish it').returncode, 2)
        self.record('do not publish it yet')
        self.assertEqual(self.ends(), ('answered', 'Wait, do not publish it yet', False))

    def test_what_he_answered_after_that_message_is_not_in_doubt(self):
        self.left(self.typed('Publish it', 50), self.typed('Wait, do not publish it yet', 45), *self.dialog((Q, 'Yes, all of it'), ids=(self.item,), minutes=30))
        self.assertEqual(self.record('Publish it').returncode, 2)
        self.assertEqual(self.ends(), ('answered', 'Yes, all of it', False))

    def test_a_no_in_a_message_about_another_thing_is_not_his_answer(self):
        self.said('No', ('This does not work, no idea why', 10), ('No idea why it fails', 8))
        self.assertEqual(self.record('No').returncode, 0)
        self.assertEqual(self.ends(), ('answered', 'No', False))


if __name__ == '__main__':
    unittest.main()
