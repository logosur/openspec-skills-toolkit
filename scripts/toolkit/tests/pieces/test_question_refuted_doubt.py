"""Fifth attempt to break the control of questions: his whole message as the answer, the doubt that applies nothing, and the
question that nobody signed. The tests that fail are findings; the ones marked `holds` passed when they were written."""
import json
import os
import unittest

from scripts.toolkit.tests.pieces import test_question_queue as queue, test_question_recovered as recovered
from scripts.toolkit.tests.pieces import test_question_refuted_signing as third

Q = recovered.Q


class WholeMessageTest(recovered.RecoveredBase):
    def chosen(self, answer='Publish it', minutes=60):
        """He chose an option in the dialog of this item, in the session where it was asked."""
        self.left(*self.dialog((Q, answer), ids=(self.item,), minutes=minutes))

    def record(self, text, *flags, session=queue.SESSION):
        self.env['CLAUDE_CODE_SESSION_ID'] = session
        return self.run_cli('answer', self.item, '--text', text, *flags)

    def applied(self):
        item = self.stored()
        return item['answer'] if item['status'] == 'answered' else 'nothing'

    def test_a_message_about_another_matter_does_not_take_the_place_of_the_option_he_chose(self):
        """The label of the option says more than what is recorded, as «(Recommended)» does in every dialog."""
        self.chosen('Publish it (Recommended)')
        self.talk(self.typed('On the other site, do not publish it yet.', 20))
        done = self.record('Publish it')
        self.assertNotIn('other site', self.applied(), done.stderr)

    def test_one_word_that_he_took_back_is_not_applied(self):
        self.chosen('Publicar')
        self.talk(self.typed('Mejor no publicar todavía, hay un error.', 20))
        self.record('Publicar')
        self.assertNotEqual(self.applied(), 'Publicar')

    def test_two_words_that_he_took_back_are_not_applied(self):         # holds
        self.chosen()
        self.talk(self.typed('Better do not publish it yet.', 20))
        self.record('Publish it')
        self.assertEqual(self.applied(), 'nothing')

    def test_what_an_agent_adds_to_his_words_does_not_ask_him_again(self):
        self.chosen()
        self.record('Publish it (he chose it in the dialog)')
        self.assertEqual(self.applied(), 'Publish it')

    def test_his_exact_words_settle_what_the_same_session_wrote_badly(self):        # holds
        self.chosen()
        self.record('He wants it on the air')
        self.record('Publish it')
        self.assertEqual(self.applied(), 'Publish it')

    def test_his_exact_words_settle_what_another_session_wrote_badly(self):
        self.chosen()
        self.record('He wants it on the air', session='cli-slow')
        self.record('Publish it')
        self.assertEqual(self.applied(), 'Publish it')

    def test_the_same_wrong_record_does_not_open_again_what_he_answered_twice(self):
        self.chosen(minutes=60)
        self.record('He said no', session='cli-slow')
        self.assertEqual(self.applied(), 'Publish it')
        self.left(*self.dialog((Q, 'Publish it'), ids=(self.item,), minutes=60),
                  *self.dialog((Q, 'Publish it'), ids=(self.item,), minutes=0, tid='toolu_2'))
        self.record('Publish it')
        self.assertEqual(self.applied(), 'Publish it')
        self.record('He said no', session='cli-slow')
        self.assertEqual(self.applied(), 'Publish it')

    def test_his_second_dialog_settles_the_doubt(self):         # holds
        self.chosen()
        self.record('He said no', session='cli-slow')
        self.left(*self.dialog((Q, 'Publish it'), ids=(self.item,), minutes=60),
                  *self.dialog((Q, 'Publish it'), ids=(self.item,), minutes=0, tid='toolu_2'))
        self.record('Publish it')
        self.assertEqual(self.applied(), 'Publish it')

    def test_a_conversation_with_a_damaged_line_still_takes_his_answer(self):
        self.chosen()
        typed = self.typed('Publish it', 20)
        with open(os.path.join(self.transcripts, 'any', queue.SESSION + '.jsonl'), 'w') as fh:
            fh.write(json.dumps(typed) + '\n')
            fh.write('{"toolUseResult":{"answers":{' + '\n')
        done = self.record('Publish it', '--read-up-to', typed['uuid'])
        self.assertEqual((done.returncode, self.applied()), (0, 'Publish it'), done.stderr[-300:])


    def test_a_conversation_too_long_to_read_still_takes_his_answer(self):
        self.chosen()
        typed = self.typed('Publish it', 20)
        path = self.talk(typed)
        line = json.dumps({'type': 'assistant', 'timestamp': self.stamp(10), 'message': {'role': 'assistant', 'content': 'x' * (1 << 20)}})
        with open(path, 'a') as fh:
            for _ in range(98):
                fh.write(line + '\n')
        done = self.record('Publish it', '--read-up-to', typed['uuid'])
        self.assertEqual((done.returncode, self.applied()), (0, 'Publish it'), done.stderr[-300:])


class RootTest(third.ToldBase):
    def due_ids(self):
        return [i['id'] for i in self.listing('--due', '--project', self.project)]

    def seen_by_him(self, **lock):
        """Whether a question that blocks work reaches a session he writes in, when its project has this root."""
        self.env['ASK_QUEUE_SEEN_H'] = '0'
        self.root(**lock)
        item_id = self.asks()
        self.edit(ts=queue.iso(50), session='cli-gone', host_session=None)
        told = [self.told('cli-other'), self.told('cli-other')]
        return item_id in told[0], item_id in told[1], item_id in self.due_ids()

    def test_with_a_dead_root(self):        # holds
        self.assertEqual(self.seen_by_him(hours_ago=30), (True, True, True))

    def test_a_signer_has_the_time_to_read_it_before_he_is_asked(self):
        """What one prompt tells to have signed is not put to him in the next one, a moment later."""
        item_id = self.asks()
        self.assertIn('nadie ha firmado', self.told(queue.SESSION))
        self.assertNotIn(item_id, self.due_ids())

    def test_a_question_that_nobody_signed_does_not_reach_him_before_a_signed_one(self):
        """The signed one blocks the same work and waits its day; to sign the other one takes it out of what is due."""
        signed = self.asks(question='Which colour has the door?')
        self.assertEqual(self.sign(signed).returncode, 0)
        unsigned = self.asks()
        self.told(queue.SESSION)
        due = self.due_ids()
        self.assertFalse(unsigned in due and signed not in due, due)

    def test_a_root_that_comes_back_signs_it_again(self):
        item_id = self.asks()
        self.told(queue.SESSION)
        self.root()
        self.assertNotIn(item_id, self.due_ids())


if __name__ == '__main__':
    unittest.main()
