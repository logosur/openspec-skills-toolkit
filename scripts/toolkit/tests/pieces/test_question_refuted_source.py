"""Sixth attempt to break the control of questions: his answer is the dialog, or a message named by its id. The tests that fail
are findings; the ones marked `holds` passed when they were written."""
import json
import os
import unittest

from scripts.toolkit.tests.pieces import test_question_queue as queue, test_question_recovered as recovered
from scripts.toolkit.tests.pieces import test_question_refuted_signing as third

Q, HERE = recovered.Q, queue.SESSION


class SourceTest(recovered.RecoveredBase):
    """The question is asked in the session that records it, unless the test says otherwise."""
    def setUp(self):
        super().setUp()
        self.edit(asked_to=HERE)

    def asked_dialog(self, answer, minutes=60, tid='toolu_d'):
        return self.dialog((Q, answer), ids=(self.item,), minutes=minutes, tid=tid)

    def wrote(self, text, minutes, name='m1', **more):
        return dict(self.typed(text, minutes), uuid=name + '-0000-4000', **more)

    def answer(self, *flags):
        return self.run_cli('answer', self.item, *flags)

    def applied(self):
        item = self.stored()
        return item['answer'] if item['status'] == 'answered' else None

    def test_what_he_typed_after_putting_it_off_is_no_answer_unless_it_is_named(self):
        self.talk(*self.asked_dialog(third.LATER), self.wrote('Look first at the menu of the other page.', 50))
        self.answer('--text', 'later')
        self.assertIsNone(self.applied())

    def test_what_he_typed_after_dismissing_it_is_no_answer_unless_it_is_named(self):
        shut = self.dialog((Q, ''), ids=(self.item,), minutes=60, error=True)
        shut[1]['message']['content'][0]['content'] = "The user doesn't want to proceed with this tool use."
        shut[1]['toolDenialKind'] = 'user-rejected'
        self.talk(*shut, self.wrote('Look first at the menu of the other page.', 50))
        self.answer()
        self.assertIsNone(self.applied())

    def test_the_one_he_put_off_in_a_batch_is_not_answered_with_the_others(self):
        """The session records the four of its dialog, as it is told to, and by then he has typed something else."""
        other = self.admitted(question='What colour has the door of the shop?')
        self.run_cli('asked', other, '--to', HERE)
        self.edit(asked_ts=self.stamp(120), ts=self.stamp(180), asked_not_opened=None)
        self.talk(*self.dialog((Q, third.LATER), ('What colour has the door of the shop?', 'green'), ids=(self.item, other)),
                  self.wrote('Good. And now the menu, in blue.', 50))
        for item_id in (other, self.item):
            self.run_cli('answer', item_id, '--read-up-to', 'm1')
        self.assertEqual(self.stored(other)['answer'], 'green')
        self.assertIsNone(self.applied())

    def test_a_command_of_the_application_is_no_answer(self):
        self.talk(self.wrote('<command-name>/compact</command-name>\n<command-message>compact</command-message>', 50))
        self.answer('--text', 'yes, he said it')
        self.assertIsNone(self.applied())

    def test_an_image_alone_is_no_empty_answer(self):
        record = self.wrote('', 50)
        record['message']['content'] = [{'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/png', 'data': 'AAAA'}}]
        self.talk(record)
        self.answer()
        self.assertNotEqual(self.applied(), '')

    def test_a_last_dialog_that_cannot_be_read_is_told(self):
        """The line of his last answer is damaged, and a former one says the contrary."""
        last = self.asked_dialog('No, leave it', 20, 'toolu_2')
        path = self.talk(*self.asked_dialog('Publish it'), last[0])
        with open(path, 'a') as fh:
            fh.write(json.dumps(last[1], separators=(',', ':'))[:-9] + '\n')
        done = self.answer()
        self.assertTrue(done.returncode or 'damaged' in done.stderr, done.stdout + done.stderr)

    def test_a_later_no_has_to_be_read_before_his_yes_is_recorded(self):        # holds
        self.talk(*self.asked_dialog('Publish it'), self.wrote('No', 20))
        done = self.answer('--text', 'Publish it')
        self.assertEqual((done.returncode, self.applied()), (2, None))
        self.assertIn('m1-0000-4000', done.stderr)
        self.answer('--message', 'm1-0000')
        self.assertEqual(self.applied(), 'No')

    def test_a_recovered_yes_with_a_later_no_says_that_it_is_not_ready(self):       # holds
        self.edit(asked_to=recovered.OLD)
        self.left(*self.asked_dialog('Publish it'), self.wrote('No', 20))
        self.due()
        self.assertEqual(self.applied(), 'Publish it')
        self.assertIn('ot ready', self.run_cli('pending', self.item).stdout)

    def test_a_no_typed_in_another_session_is_told_when_the_yes_is_recovered(self):
        """He answers in the session of questions and takes it back in the one that queued it, where he works."""
        self.edit(asked_to=recovered.OLD)
        self.talk(self.wrote('No, do not publish it, I was wrong.', 20))
        self.left(*self.asked_dialog('Publish it'))
        self.due()
        self.assertIn('ot ready', self.run_cli('pending', self.item).stdout)

    def test_his_change_of_mind_replaces_what_was_recorded(self):       # holds
        self.talk(*self.asked_dialog('Publish it'))
        self.answer()
        self.assertEqual(self.applied(), 'Publish it')
        self.talk(*self.asked_dialog('Publish it'), self.wrote('No', 20))
        self.answer('--message', 'm1')
        self.assertEqual(self.applied(), 'No')
        self.answer()           # the slow session records its dialog again
        self.assertEqual(self.applied(), 'No')

    def test_a_conversation_of_98_mb(self):         # holds
        path = self.talk(*self.asked_dialog('Publish it'))
        line = json.dumps({'type': 'assistant', 'timestamp': self.stamp(10), 'message': {'role': 'assistant', 'content': 'x' * (1 << 20)}})
        with open(path, 'a') as fh:
            for _ in range(98):
                fh.write(line + '\n')
        self.assertEqual((self.answer().returncode, self.applied()), (0, 'Publish it'))


class NoteTest(third.ToldBase):
    """A session says that he answered, and the conversation where he was asked is not on this machine."""
    def noted(self):
        self.env['ASK_QUEUE_SEEN_H'] = '0'
        self.talk(self.typed('publish the page today'))
        item_id = self.asks('--order', 'publish the page today')
        self.assertEqual(self.sign(item_id).returncode, 0)
        self.run_cli('asked', item_id, '--to', 'local_elsewhere')
        self.edit(asked_not_opened=None, ts=queue.iso(50), asked_ts=queue.iso(49))
        done = self.run_cli('answer', item_id, '--text', 'he said yes, I think')
        self.assertIn('kept as a note', done.stderr)
        self.edit(status='open', asked_to=None, asked_ts=None)          # its session is gone: it is open again
        return item_id

    def due_ids(self):
        return [i['id'] for i in self.listing('--due', '--project', self.project)]

    def test_without_a_root_somebody_presents_it(self):
        item_id = self.noted()
        self.assertTrue(item_id in self.due_ids() or item_id in self.told(HERE) or item_id in self.told('cli-other'))

    def test_with_a_root_that_always_has_work_somebody_presents_it(self):
        item_id = self.noted()
        self.root()
        self.assertTrue(item_id in self.due_ids() or item_id in json.dumps(self.watch()) or item_id in self.told('cli-other'))

    def test_the_same_question_without_the_note_is_presented(self):       # holds
        item_id = self.noted()
        self.edit(reported=None)
        self.assertIn(item_id, self.due_ids())


if __name__ == '__main__':
    unittest.main()
