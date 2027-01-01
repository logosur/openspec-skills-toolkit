"""Fourth attempt to break the control of questions: what was new in his answers, in «ask me later», in the signature of every kind
and in the question that nobody signs. The tests that fail are findings; the ones marked `holds` passed when they were written."""
import json
import os
import subprocess
import sys
import unittest

from scripts.toolkit.tests.pieces import test_ask_queue, test_question_queue as queue, test_question_recovered as recovered
from scripts.toolkit.tests.pieces import test_question_refuted as refuted, test_question_refuted_signing as third

Q = recovered.Q


class LastWordTest(recovered.RecoveredBase):
    """He said yes in a dialog an hour ago, and twenty minutes ago he typed the contrary in the session that records it."""
    def last_word(self, typed, recorded, yes='Publish it'):
        self.left(*self.dialog((Q, yes), ids=(self.item,), minutes=60))
        self.due()                                              # the yes is recovered with its hour
        self.assertEqual(self.stored()['answer'], yes)
        message = self.typed(typed, 20)
        self.talk(message)
        return self.run_cli('answer', self.item, '--message', message['uuid'], '--text', recorded)

    def test_a_no_of_one_word(self):
        self.last_word('No', 'No')
        self.assertEqual(self.stored()['answer'], 'No')

    def test_a_no_of_two_words_in_a_longer_message(self):
        self.last_word('No, para. He visto un error en la portada.', 'No, para')
        self.assertEqual(self.stored()['answer'], 'No, para. He visto un error en la portada.')

    def test_the_first_half_of_his_sentence(self):
        self.last_word('no la publiques, que falta el teléfono', 'no la publiques')
        self.assertIn('no la publiques', self.stored()['answer'])

    def test_a_recorded_text_that_denies_his_yes_is_told(self):
        done = self.last_word('Better wait. Do not publish it, the phone is wrong.', 'He says: do not publish it, the phone is wrong')
        item = self.stored()
        self.assertTrue(item['answer'] != 'Publish it' or item.get('reported_apart') or done.returncode, done.stdout + done.stderr)

    def test_a_short_no_that_was_recorded_is_not_undone_by_reading_an_older_yes(self):
        message = self.typed('No', 20)
        self.talk(message)
        self.run_cli('answer', self.item, '--message', message['uuid'])
        self.left(*self.dialog((Q, 'Publish it'), ids=(self.item,), minutes=60))
        self.due()
        self.assertEqual(self.stored()['answer'], 'No')

    def test_words_he_typed_about_another_matter(self):
        self.left(*self.dialog((Q, 'Do not publish it'), ids=(self.item,), minutes=60))
        self.due()
        self.talk(self.typed('The menu is fine. Yes, go on with it.', 20))
        self.run_cli('answer', self.item, '--text', 'Yes, go on with it')
        self.assertEqual(self.stored()['answer'], 'Do not publish it')

    def test_his_last_dialog_wins_over_the_former_one(self):        # holds
        self.left(*self.dialog((Q, 'Yes'), ids=(self.item,), minutes=60),
                  *self.dialog((Q, 'No'), ids=(self.item,), minutes=30, tid='toolu_e'))
        self.due()
        self.assertEqual(self.stored()['answer'], 'No')


class NotMarkedTest(refuted.RefuteBase):
    """The session opens the dialog and nobody runs `ask-queue asked`."""
    def setUp(self):
        super().setUp()
        self.question = 'Which phone goes on the page?'
        self.item_id = self.admitted('--order', 'sigue', question=self.question)
        self.assertEqual(self.dialog(self.item_id, self.question), '')

    def other(self):
        """What another session gets when it opens the same dialog."""
        self.talk(self.typed('sigue', 1), session='cli-other')
        args = {'questions': [{'question': self.question + refuted.MEANWHILE, 'options': []}],
                'metadata': {'source': f'ask-queue:{self.item_id}'}}
        event = {**json.loads(self.event('AskUserQuestion', args)), 'session_id': 'cli-other',
                 'transcript_path': os.path.join(self.transcripts, 'any', 'cli-other.jsonl')}
        out = self.run_raw(json.dumps(event))
        return self.reason(out) if out else ''

    @unittest.expectedFailure        # GAPS Q7
    def test_what_he_answered_is_not_asked_again_in_another_session(self):
        self.says(*self.answered(self.question, 'None of them', 0))
        self.assertNotIn(self.item_id, self.due())
        self.assertNotEqual(self.other(), '')

    @unittest.expectedFailure        # GAPS Q7
    def test_what_he_put_off_is_not_shown_at_once_in_another_session(self):
        self.says(*self.answered(self.question, third.LATER, 0))
        self.assertNotIn(self.item_id, self.due())
        self.assertNotEqual(self.other(), '')


class JoinedTest(refuted.RefuteBase):
    def test_two_questions_written_as_one_take_no_option_that_nobody_signed(self):
        texts = ['Which phone goes on the page?', 'Which address goes on the page?']
        ids = [self.admitted('--order', 'sigue', question=text) for text in texts]
        options = [{'label': 'Publish it all and pay the yearly plan', 'description': ''}, {'label': 'No', 'description': ''}]
        self.assertNotEqual(self.dialog(','.join(ids), ' '.join(texts), options=options), '')


class LaterTest(recovered.RecoveredBase):
    def shown(self, minutes, *records):
        self.left(*records)
        self.gone({})
        self.edit(asked_not_opened=None, asked_ts=self.stamp(minutes + 5), ts=self.stamp(50 * 60))
        return self.due()

    def test_before_the_hour_and_after_it(self):        # holds
        self.assertIn('(no items)', self.shown(50, *self.dialog((Q, third.LATER), ids=(self.item,), minutes=50)))
        self.assertIn('due now (1)', self.shown(65, *self.dialog((Q, third.LATER), ids=(self.item,), minutes=65)))

    def failed(self, text, kind):
        """A dialog that ended with an error ten minutes ago, as the application writes it."""
        records = self.dialog((Q, ''), ids=(self.item,), minutes=10, error=True)
        records[1]['message']['content'][0]['content'] = text
        records[1]['toolDenialKind'] = kind
        self.left(*records)
        self.gone({})
        self.edit(asked_not_opened=None, asked_ts=self.stamp(12))

    def test_a_dialog_that_ended_with_its_session_is_not_put_off_by_him(self):
        self.failed("[Tool call interrupted: the session ended before this call's result was recorded]", 'interrupted')
        done = self.run_cli('asked', self.item, '--to', 'local_new')
        self.assertEqual(done.returncode, 0, done.stderr)


class NobodyTest(third.ToldBase):
    def due_ids(self):
        return [i['id'] for i in self.listing('--due', '--project', self.project)]

    def test_one_that_blocks_work_without_an_order_and_without_a_root(self):
        """It has blocked work for two days, and its session was told once that nobody signed it."""
        self.env['ASK_QUEUE_SEEN_H'] = '0'
        item_id = self.asks()
        self.edit(ts=queue.iso(50))
        self.assertIn(item_id, self.told(queue.SESSION))
        self.assertTrue(item_id in self.due_ids() or item_id in self.told(queue.SESSION), 'told once, and never again')

    def test_without_a_root_it_waits_what_a_signed_one_waits_whoever_queued_it(self):
        item_id = self.asks()
        self.edit(session='cli-gone', host_session=None)
        self.assertIn(item_id, self.told('cli-other'))
        self.assertEqual(self.due_ids(), [])            # it has blocked work for a minute, signed or not
        self.edit(ts=queue.iso(50))
        self.assertEqual(self.due_ids(), [item_id])
        self.assertIn('Sin un segundo lector', self.told('cli-third'))

    def left_by_a_session_that_is_gone(self, signed):
        self.env['ASK_QUEUE_SEEN_H'] = '0'
        self.talk(self.typed('publish the page today'))
        item_id = self.asks('--order', 'publish the page today')
        if signed:
            self.sign(item_id)
        self.edit(ts=queue.iso(50), session='cli-gone', host_session=None)
        self.assertTrue(self.item().get('order_proved'))
        told = self.told('cli-other')
        return item_id in self.due_ids() or item_id in told

    def test_an_order_that_a_session_that_is_gone_left_signed(self):            # holds
        self.assertTrue(self.left_by_a_session_that_is_gone(True))

    def test_an_order_that_a_session_that_is_gone_left_without_a_signature(self):
        self.assertTrue(self.left_by_a_session_that_is_gone(False))

    def test_a_batch_that_an_agent_writes_opens_nothing_without_a_reader(self):     # holds
        done = self.run_cli('add', '--project', self.project, '--question', 'Which colour?', '--default', 'Not done', '--why', 'w',
                            '--blocks', 'b', '--resume')
        code = ('import json, sys; sys.path.insert(0, sys.argv[1]); from supervisor import interruptions, providers; '
                'q = providers.ask_queue_module(); e = {"tool_name": "AskUserQuestion", "tool_input": {"questions": [{"question": '
                '"Which colour?"}], "metadata": {"source": "ask-queue:" + sys.argv[2]}}}; '
                'print(interruptions.judge_dialog(e, q.items_for_gate))')
        out = subprocess.run([sys.executable, '-c', code, str(third.signing.REPO_ROOT / 'global/scripts/lib'), done.stdout.strip()],
                             env={**self.env, 'ASK_QUEUE_BIN': test_ask_queue.SCRIPT}, capture_output=True, text=True)
        self.assertNotEqual(out.stdout.strip(), 'None', out.stderr)


if __name__ == '__main__':
    unittest.main()
