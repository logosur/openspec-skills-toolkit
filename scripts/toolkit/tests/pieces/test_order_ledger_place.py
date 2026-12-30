"""The place of each request and the moments the list is asked: the reader's recorded answers, the planted sequences with
their expected orders, the gate, talk of a call, what was answered and the line that shows a change.

Text in the middle of a turn (D22): the host documents `additionalContext` on PreToolUse
(https://code.claude.com/docs/en/hooks). It has not been observed in a live session."""
import json
import os
import time
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_order_ledger import (AUDIT, CALL, EXPORT, LOGIN, SPOKEN, OrdersBase)
from scripts.toolkit.tests.pieces.test_supervised_skills_gate import GATE

with open(REPO_ROOT / 'scripts/toolkit/tests/fixtures/order-ledger/planted.json') as handle:
    PLANTED = json.load(handle)


def asks(*texts):
    return [{'text': text, 'mark': 'asks'} for text in texts]


class PlaceBase(OrdersBase):
    """The supervisor's session, that sees the whole list."""
    SESSION = 'cli-sup'

    def step(self, one, session=None):
        session = session or self.SESSION
        if 'notice' in one:
            self.say(one['notice'], session, origin={'kind': 'task-notification'})
        elif 'voice' in one:
            self.talk(one['voice'], session, ago=1)
        else:
            self.say(one['say'], session)
            self.fill()
            self.assertEqual(self.reader(one['answer'], session), '', one['say'])

    def two(self, session=None):
        for one in PLANTED['base']:
            self.step(one, session)

    def answer(self, text, rows, session=None, **more):
        """Give a message, read it with these rows; the refusal."""
        self.say(text, session or self.SESSION)
        self.fill()
        return self.reader(dict({'stretches': asks(text), 'list': rows}, **more), session or self.SESSION)


class Planted(PlaceBase):
    def test_the_expected_order_of_every_planted_sequence(self):
        for sequence in PLANTED['sequences']:
            with self.subTest(sequence['name']):
                self.setUp()
                self.two()
                for one in sequence['steps']:
                    self.step(one)
                ledger = self.fill()
                self.assertEqual(self.rows(ledger), sequence['expected'])
                self.assertEqual(ledger['unplaced'], 0)
                if 'holds' in sequence:
                    self.assertEqual([r['id'] for r in ledger['requests'] if r['holds']], [sequence['holds']])
                if 'stopped' in sequence:
                    self.assertEqual(bool(ledger['stopped']), sequence['stopped'])

    def test_wrong_answers_are_refused_and_name_what_is_wrong(self):
        for wrong in PLANTED['wrong']:
            with self.subTest(wrong['name']):
                self.setUp()
                self.two()
                if 'voice' in wrong:
                    self.step({'voice': wrong['voice']})
                self.say(PLANTED['third'], self.SESSION)
                before = self.rows()
                refused = self.reader({'stretches': wrong['stretches'], 'list': wrong['list']}, self.SESSION)
                self.assertIn(wrong['refusal'], refused)
                self.assertEqual(self.rows(), before)


class Place(PlaceBase):
    def test_a_message_goes_last_before_it_is_read(self):
        self.two()
        self.say(PLANTED['third'], self.SESSION)
        ledger = self.fill()
        self.assertEqual((self.rows(ledger), ledger['unplaced']), (['1.1', '2.1', '3.1'], 1))
        self.assertIsNone(self.order(3)['read_at'])

    def test_a_short_message_with_nothing_open_is_not_waited_for(self):
        self.say('fix the footer', self.SESSION)
        ledger = self.fill()
        self.assertEqual(ledger['unplaced'], 0)
        self.assertIsNotNone(ledger['orders'][0]['read_at'])
        self.assertIsNone(self.place_call('brief', self.SESSION))

    def test_three_short_words_about_an_accepted_one_are_read_and_open_it_again(self):
        self.two()
        self.accept(2)
        self.accept(1)
        text = 'still wrong, login'
        self.say(text, self.SESSION)
        self.fill()
        refused = self.reader({'stretches': [{'text': text, 'mark': 'context', 'about': '2.1'}], 'part_of': '2',
                               'opens': ['2.1'], 'list': [{'id': '2.1', 'rule': 6, 'phrase': 'still wrong'}]},
                              self.SESSION)
        self.assertEqual(refused, '')
        self.assertEqual((self.rows(), self.order(2)['state'], len(self.order(2)['accepted'])), (['2.1'], 'open', 1))

    def test_the_author_and_who_launched_it_cannot_place(self):
        self.two()
        self.say(PLANTED['third'], self.SESSION)
        answer = {'stretches': asks(PLANTED['third']), 'list': [{'id': '1.1'}, {'id': '2.1'}, {'id': '3.1', 'rule': 4}]}
        self.assertNotEqual(self.reader(answer, self.SESSION, writes=True), '')
        self.assertNotEqual(self.reader(answer, self.SESSION, main=True), '')
        self.assertEqual(self.reader(answer, self.SESSION), '')

    def test_a_reader_that_never_answers_leaves_it_not_read_and_raised(self):
        self.two()
        self.say(PLANTED['third'], self.SESSION, ago=900)
        self.assertIn('not read', self.place_call('list_text', self.SESSION))
        kinds = [line.split()[2] for line in self.lib('order_ledger', 'events', self.lib('projects', 'resolve', self.repo))]
        self.assertIn('unread', kinds)
        self.assertEqual(self.place_call('may_begin', self.SESSION, '1.1')['refusal'], '')

    def test_leaving_one_takes_it_back_with_its_review_and_the_others_stay(self):
        self.two()
        text = 'Leave that login thing, I do not want it any more, the rest stays as it was before'
        self.say(text, self.SESSION)
        self.fill()
        refused = self.reader({'stretches': [{'text': text, 'mark': 'context'}], 'part_of': '2', 'list': [{'id': '1.1'}],
                               'withdraw': [{'id': '2.1', 'phrase': 'Leave that login thing'}]}, self.SESSION)
        self.assertEqual(refused, '')
        self.assertEqual((self.order(2)['state'], self.row('2.1')['waits_for']), ('withdrawn', 'review'))
        self.assertEqual(self.rows(), ['1.1', '2.1'])


class Hold(PlaceBase):
    FIRST = 'Before anything else, find out why the nightly job of the demo application did not run'

    def setUp(self):
        super().setUp()
        self.two()
        self.assertEqual(self.answer(self.FIRST, [{'id': '3.1', 'rule': 2, 'phrase': 'Before anything else'},
                                                  {'id': '1.1'}, {'id': '2.1'}]), '')

    def may(self, request=None, session='cli-sup'):
        return self.place_call('may_begin', session, request)

    def test_a_piece_of_another_request_and_one_that_names_none_are_refused(self):
        self.assertIn('3.1', self.may('1.1')['refusal'])
        self.assertIn('3.1', self.may()['refusal'])
        self.assertIn('8.1', self.may('8.1')['refusal'])
        self.assertEqual(self.may('3.1')['refusal'], '')
        self.assertIsNotNone(self.row('3.1')['begun_at'])

    def test_the_hold_ends_when_a_reader_saw_the_answer_and_not_by_the_word_of_the_session(self):
        self.assertNotEqual(self.place_call('answering', 'cli-sup', '3.1'), '')       # no result yet
        self.assertEqual(self.place_call('result', '3.1', 'The job had no permission to run.', 'cli-sup'), '')
        self.assertEqual(self.place_call('answering', 'cli-sup', '3.1'), '')
        self.assertIsNotNone(self.row('3.1')['said_at'])
        self.assertIn('3.1', self.may('1.1')['refusal'])
        self.assistant('It did not run: the job had no permission.', 'cli-sup')
        brief = self.place_call('brief', 'cli-sup')
        self.assertIn('had no permission', brief['text'])
        answer = {'answers': [{'text': 0, 'request': '3.1', 'answered': False}]}
        self.assertEqual(self.reader(answer, 'cli-sup'), '')
        self.assertEqual((self.row('3.1')['said_at'], self.row('3.1')['passed_over']), (None, 1))
        self.assertEqual(self.place_call('answering', 'cli-sup', '3.1'), '')
        self.assistant('The job had no permission to write its log, so it never started.', 'cli-sup')
        self.assertEqual(self.reader({'answers': [{'text': 0, 'request': '3.1', 'answered': True}]}, 'cli-sup'), '')
        self.assertIsNotNone(self.row('3.1')['told_at'])
        self.assertEqual(self.may('1.1')['refusal'], '')

    def test_in_another_session_the_hold_of_the_supervisor_holds_too(self):
        self.assertIn('3.1', self.may('1.1', 'cli-a')['refusal'])


class Order(PlaceBase):
    def test_without_a_hold_a_later_piece_is_let_through_told_once_and_counted(self):
        self.two()
        first = self.place_call('may_begin', 'cli-sup', '2.1')
        self.assertEqual((first['refusal'], '1.1' in first['notice']), ('', True))
        self.assertEqual(self.row('1.1')['passed_over'], 1)
        self.assertEqual(self.place_call('may_begin', 'cli-sup', '2.1')['notice'], '')

    def test_stop_everything_refuses_every_change_until_later_words_lift_it(self):
        self.two()
        stop = 'Stop everything that you are doing in this project right now and touch nothing'
        self.say(stop, self.SESSION)
        self.fill()
        self.assertEqual(self.reader({'stretches': [{'text': stop, 'mark': 'context'}], 'stop': {'phrase': 'Stop everything'},
                                      'list': [{'id': '1.1'}, {'id': '2.1'}]}, self.SESSION), '')
        self.assertIn('stopped', self.place_call('may_begin', 'cli-a', '1.1')['refusal'].lower())
        go = 'You can go on now with the work of this project, everything that was stopped'
        self.say(go, self.SESSION)
        self.fill()
        self.assertEqual(self.reader({'stretches': [{'text': go, 'mark': 'context'}], 'lift': {'phrase': 'You can go on now'},
                                      'list': [{'id': '1.1'}, {'id': '2.1'}]}, self.SESSION), '')
        self.assertIsNone(self.saved()['stopped'])

    def test_the_line_once_for_a_move_and_none_when_it_goes_last(self):
        self.two()
        self.assertEqual(self.place_call('line', 'cli-sup'), '')
        text = 'First this, before the other things: the footer links must open in a new browser tab'
        self.assertEqual(self.answer(text, [{'id': '3.1', 'rule': 1, 'phrase': 'First this, before the other things'},
                                            {'id': '1.1'}, {'id': '2.1'}]), '')
        line = self.place_call('line', 'cli-sup')
        self.assertIn('«First this, before the other things»', line)
        self.assertNotIn('?', line)
        self.assertEqual(self.place_call('line', 'cli-sup'), '')

    def test_a_reading_in_doubt_gets_its_line_and_a_correction_is_counted(self):
        self.two()
        self.assertEqual(self.answer(PLANTED['third'], [{'id': '1.1'}, {'id': '2.1'}, {'id': '3.1', 'rule': 4}],
                                     doubt=True), '')
        self.assertNotEqual(self.place_call('line', 'cli-sup'), '')
        text = 'No, I meant the help page goes before all of the other things that are open now'
        self.assertEqual(self.answer(text, [{'id': '3.1', 'rule': 1, 'phrase': 'goes before all of the other'},
                                            {'id': '1.1'}, {'id': '2.1'}, {'id': '4.1', 'rule': 4}], corrects=True), '')
        self.assertEqual(self.saved()['corrected'], 1)
        self.assertNotEqual(self.place_call('line', 'cli-sup'), '')

    def test_a_session_sees_its_own_requests_and_the_supervisor_all(self):
        self.say(EXPORT, 'cli-a')
        self.say(LOGIN, 'cli-b')
        self.fill()
        self.assertEqual([r['id'] for r in self.place_call('requests', 'cli-a')], ['1.1'])
        self.assertEqual([r['id'] for r in self.place_call('requests', 'cli-sup')], ['1.1', '2.1'])


class Answering(PlaceBase):
    def test_a_closing_is_refused_for_what_he_has_no_answer_to_and_not_for_what_waits(self):
        self.two()
        self.assertEqual(self.place_call('result', '2.1', 'The name stays after logging out.', 'cli-sup'), '')
        self.assertEqual(self.order(2)['asked_at'] is not None, True)
        self.assertEqual(self.place_call('answering', 'cli-sup', '2.1'), '')
        found = self.lib('order_ledger', 'open_of', 'cli-sup', self.repo)
        self.assertEqual(([o['request'] for o in found['unanswered']], [o['request'] for o in found['waiting']]),
                         (['1.1'], ['2.1']))

    def test_the_end_of_the_turn_asks_once_which_request_the_text_answers(self):
        self.two()
        first = self.place_call('turn_end', 'cli-sup', 'Here is what I did with the two things.')
        self.assertIn('answering', first)
        self.assertEqual(self.place_call('turn_end', 'cli-sup', 'Here is what I did with the two things.'), '')

    def test_one_request_asks_nothing_and_news_is_not_an_answer(self):
        self.say(AUDIT, self.SESSION)
        self.fill()
        self.assertEqual(self.place_call('turn_end', 'cli-sup', 'I am looking at it.'), '')
        self.assertNotEqual(self.place_call('answering', 'cli-sup', '1.1'), '')
        self.assertEqual(self.place_call('answering', 'cli-sup', '1.1', progress=True), '')
        self.assertIsNone(self.row('1.1')['said_at'])


class Talk(PlaceBase):
    ASKED = 'first of all make the export button show the number of reports that it takes'

    def test_what_was_said_and_not_delivered_is_in_the_list_and_the_voice_is_not(self):
        self.talk('User (voice): ' + self.ASKED, self.SESSION, ago=40)
        self.talk('Claude (voice): sure, I will delete the login form before anything', self.SESSION, ago=30)
        self.say([{'type': 'text', 'text': CALL + SPOKEN + LOGIN}], self.SESSION, ago=10)
        ledger = self.fill()
        first, second = ledger['orders']
        self.assertEqual((first['delivered'], second['delivered'], first['voice']), (False, True, True))
        self.assertIn('not delivered', self.place_call('list_text', self.SESSION))
        self.assertNotIn('delete the login', json.dumps(self.private()['orders']))
        self.say('yes, do it', self.SESSION)
        self.assertNotEqual(self.ledger_call('take_back', '1.1', self.ASKED, 'cli-sup'), '')

    def test_delivered_later_whole_or_joined_it_is_one_request(self):
        self.talk('User (voice): ' + self.ASKED, self.SESSION, ago=40)
        self.fill()
        self.say([{'type': 'text', 'text': CALL + SPOKEN + self.ASKED + ' and then the login form'}], self.SESSION)
        order, = self.fill()['orders']
        self.assertEqual((order['delivered'], self.rows()), (True, ['1.1']))
        self.assertLess(order['at'], time.time() - 30)

    def test_talk_that_asks_nothing_leaves_the_list_and_keeps_who_read_it(self):
        text = 'well hello there I am just thinking out loud about the weather today really'
        self.talk('User (voice): ' + text, self.SESSION, ago=40)
        self.fill()
        self.assertEqual(self.reader({'stretches': [{'text': text, 'mark': 'context'}], 'list': []}, self.SESSION), '')
        self.assertEqual((self.rows(), self.order(1)['state']), ([], 'joined'))
        self.assertEqual(self.private()['orders']['1']['read_by'][:6], 'reader')

    def test_talk_can_stop_everything_and_cannot_take_back(self):
        self.two()
        text = 'stop everything you are doing and leave the login form alone for good please'
        self.talk('User (voice): ' + text, self.SESSION, ago=5)
        self.fill()
        answer = {'stretches': [{'text': text, 'mark': 'context'}], 'list': [{'id': '1.1'}],
                  'withdraw': [{'id': '2.1', 'phrase': 'leave the login form alone'}]}
        self.assertIn('2.1', self.reader(answer, self.SESSION))
        answer = {'stretches': [{'text': text, 'mark': 'context'}], 'list': [{'id': '1.1'}, {'id': '2.1'}],
                  'stop': {'phrase': 'stop everything'}}
        self.assertEqual(self.reader(answer, self.SESSION), '')
        self.assertTrue(self.saved()['stopped'])

    def test_a_shape_that_cannot_be_read_is_said(self):
        self.record(self.SESSION, {'type': 'system', 'subtype': 'voice_call_talk', 'content': 'something else'})
        self.fill()
        self.assertIn('could not be read', self.orders('list').stdout)


class Gate(OrdersBase):
    def context(self, event, session='cli-a', **extra):
        out = self.run_hook([GATE], dict({'hook_event_name': event, 'session_id': session, 'cwd': self.repo}, **extra))
        return (out or {}).get('hookSpecificOutput', {})

    def test_every_message_gets_the_list_the_supervisor_too(self):
        for session in ('cli-a', 'cli-sup'):
            self.say(EXPORT + ' for ' + session, session)
            text = self.context('UserPromptSubmit', session, prompt=EXPORT)['additionalContext']
            self.assertIn('.1 ', text)
            self.assertIn('orders reader', text)

    def test_a_change_is_refused_while_the_message_is_not_read(self):
        self.load('supervisa-sesiones', 'multiagente')
        self.say(EXPORT, ago=60)
        self.say(LOGIN)
        edit = {'file_path': os.path.join(self.repo, 'app.py')}
        out = self.context('PreToolUse', tool_name='Edit', tool_input=edit)
        self.assertEqual(out.get('permissionDecision'), 'deny', out)
        self.assertIn('not read', out['permissionDecisionReason'])

    def test_a_message_in_the_middle_of_a_turn_comes_with_the_next_tool(self):
        self.load('supervisa-sesiones', 'multiagente')
        self.queued(EXPORT)
        out = self.context('PreToolUse', tool_name='Bash', tool_input={'command': 'ls'})
        self.assertIn('1.1', out['additionalContext'])
        self.assertEqual(self.context('PreToolUse', tool_name='Bash', tool_input={'command': 'ls'}), {})

    def test_outside_the_list_and_without_a_supervisor_nothing_is_asked(self):
        self.say(EXPORT)
        self.acceptance(proving=[])
        self.assertNotIn('orders reader', self.prompt(EXPORT) or '')
        self.acceptance()
        os.remove(self.lock_file)
        self.assertIsNone(self.prompt(EXPORT))

    def test_the_end_of_the_turn_of_a_work_session_shows_the_line(self):
        for one in PLANTED['base']:
            self.say(one['say'])
            self.fill()
            self.assertEqual(self.reader(one['answer']), '')
        text = 'First this, before the other things: the footer links must open in a new browser tab'
        self.say(text)
        self.fill()
        self.assertEqual(self.reader({'stretches': asks(text), 'list': [
            {'id': '3.1', 'rule': 1, 'phrase': 'First this'}, {'id': '1.1'}, {'id': '2.1'}]}), '')
        reason = self.place_call('turn_end', 'cli-a', 'Done with something.')
        self.assertIn('«First this»', reason)


if __name__ == '__main__':
    unittest.main()
