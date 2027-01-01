"""Seventh attempt to break the control of questions: the question that waits a whole clock in a session that is alive, and the
note of a session that says he answered. The tests that fail are findings; the ones marked `holds` passed when they were written."""
import os
import unittest

from scripts.toolkit.tests.pieces import test_question_queue as queue, test_question_recovered as recovered
from scripts.toolkit.tests.pieces.test_question_reopened import NEW, OLD

Q, DAY = recovered.Q, 60 * 25


class WalkAwayTest(recovered.RecoveredBase):
    """It was asked 25 hours ago in a session that is alive, and it blocks an order of his."""
    def setUp(self):
        super().setUp()
        self.gone({OLD: False})
        self.edit(asked_ts=self.stamp(DAY), ts=self.stamp(DAY + 60), asked_not_opened=None)

    def lives(self, *records):
        self.path = self.talk(*records, session=recovered.CLI)

    def told(self):
        """What the questions session and the supervisor can read of the queue."""
        return self.due() + self.run_cli('list', '--project', self.project).stdout

    def test_an_answer_that_nobody_recorded_is_recovered_and_not_shown(self):      # holds
        for minutes in (DAY - 5, 30):
            with self.subTest(minutes=minutes):
                self.edit(status='asked', asked_ts=self.stamp(DAY), asked_to=OLD)
                self.lives(*self.dialog((Q, 'The blue one'), ids=(self.item,), minutes=minutes, tid=f'toolu_{minutes}'))
                self.assertIn('(no items)', self.due())
                self.assertEqual(self.stored().get('answer'), 'The blue one')

    def test_one_nobody_can_read_is_not_silent(self):
        """The conversation of a live session is not here, or his dialog does not say which question it was."""
        def not_here():
            self.lives(self.typed('hello', DAY - 1))
            os.unlink(self.path)

        def unclear():
            self.lives(*self.dialog(('Shall we open on Monday?', 'yes'), ('Is the colour right?', 'no'), ids=(self.item,), minutes=90))

        def nowhere():
            self.edit(asked_to=None)
        for case in (not_here, unclear, nowhere):
            with self.subTest(case.__name__):
                self.edit(status='asked', asked_ts=self.stamp(DAY), asked_to=OLD, asked_lost_ts=None)
                case()
                due, listed = self.due(), self.run_cli('list', '--project', self.project).stdout
                self.assertTrue(self.item in due or 'not known' in listed, due + listed)

    @unittest.expectedFailure
    def test_the_first_dialog_answered_after_it_was_shown_again_is_not_lost(self):
        """Shown again in another session, he answers the first dialog, which was still on the screen, and nobody records it (GAPS Q11)."""
        self.lives(self.typed('hello', DAY + 1))
        self.assertIn(self.item, self.due())
        self.assertEqual(self.run_cli('asked', self.item, '--to', NEW).returncode, 0)
        self.talk(self.typed('hello', DAY), session='cli-new')
        self.edit(asked_not_opened=None, asked_ts=self.stamp(DAY))
        self.lives(*self.dialog((Q, 'The blue one'), ids=(self.item,), minutes=60))
        self.assertIn('(no items)', self.due())
        self.assertEqual(self.stored().get('answer'), 'The blue one')

    def test_the_first_session_records_what_he_answered_after_it_was_shown_again(self):        # holds
        self.lives(self.typed('hello', DAY + 1))
        self.due()
        self.run_cli('asked', self.item, '--to', NEW)
        self.lives(*self.dialog((Q, 'The blue one'), ids=(self.item,), minutes=60))
        self.env['CLAUDE_CODE_SESSION_ID'] = recovered.CLI
        done = self.run_cli('answer', self.item)
        self.assertEqual((done.returncode, self.stored().get('answer')), (0, 'The blue one'), done.stderr)

    def test_it_is_shown_again_once_within_the_clock(self):        # holds
        self.lives(self.typed('hello', DAY + 1))
        self.assertIn(self.item, self.due())
        self.assertEqual(self.run_cli('asked', self.item, '--to', queue.SESSION).returncode, 0)
        self.edit(asked_not_opened=None)
        for hours in (0, 2, 23):
            self.edit(asked_ts=self.stamp(60 * hours))
            self.assertIn('(no items)', self.due())

    @unittest.expectedFailure
    def test_what_he_typed_there_goes_beside_the_question(self):
        """He left the dialog and wrote the answer; the session did not record it (GAPS Q10: he is asked again and nothing says it)."""
        self.lives(dict(self.typed('Put the blue one on the page', 60), uuid='m1-0000-4000'))
        self.assertIn('The blue one'.lower(), self.told().lower())


class NoteTest(recovered.RecoveredBase):
    """A dialog about the item is on the screen of a session that is alive, and somebody notes an answer."""
    def setUp(self):
        super().setUp()
        self.gone({OLD: False})
        self.edit(asked_ts=self.stamp(10), asked_not_opened=None)

    def test_a_note_does_not_bring_back_a_dialog_that_is_on_the_screen(self):
        self.talk(self.typed('hello', 5), session=recovered.CLI)
        self.run_cli('answer', self.item, '--text', 'The blue one')
        self.assertIn('(no items)', self.due())

    def test_an_answer_of_his_after_the_note_is_kept(self):        # holds
        path = self.talk(self.typed('hello', 170), session=recovered.CLI)
        os.unlink(path)
        self.run_cli('answer', self.item, '--text', 'The blue one')
        self.assertEqual(self.stored()['status'], 'open')
        self.talk(*self.dialog((Q, 'Green'), ids=(self.item,), minutes=2), session=recovered.CLI)
        self.assertIn('(no items)', self.due())
        self.assertEqual(self.stored().get('answer'), 'Green')


if __name__ == '__main__':
    unittest.main()
