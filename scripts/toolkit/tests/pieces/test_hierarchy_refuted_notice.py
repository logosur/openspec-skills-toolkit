"""Cases against two rules: what he typed is his answer only when it is named, and a question that nobody else read says so to
him. «holds» marks the ones that passed when they were written.
"""
import json
import os
import re
import shlex
import unittest

from scripts.toolkit.tests.pieces import test_hierarchy_refuted_last as last
from scripts.toolkit.tests.pieces import test_hierarchy_refuted_tip as tip
from scripts.toolkit.tests.pieces import test_question_queue as queue
from scripts.toolkit.tests.pieces import test_question_recovered as recovered
from scripts.toolkit.tests.pieces import test_question_refuted as refuted
from scripts.toolkit.tests.pieces import test_question_refuted_signing as signer
from scripts.toolkit.tests.pieces import test_question_wrapper as wrapper
from scripts.toolkit.tests.pieces import test_supervisor_archive as archive
from scripts.toolkit.tests.pieces.test_question_recovered import Q

NOTICE, ORDER = tip.NOTICE, tip.ORDER
PRICE, DOOR = 'May the price go up to 30 euros?', 'May the door be painted green?'


class NamedTest(recovered.RecoveredBase):
    """`answer` and the command that its refusal prints, run letter by letter."""
    def says(self, *typed, session='cli-old'):
        self.talk(*(dict(self.typed(text, minutes), uuid=f'm{n}-{session}') for n, (text, minutes) in enumerate(typed)), session=session)

    def answer(self, *flags, item=None):
        done = self.run_cli('answer', item or self.item, *flags)
        return done.returncode, self.stored(item).get('answer'), done.stderr

    def printed(self, message):
        """What happens with the printed command and that message."""
        code, told, error = self.answer()
        self.assertEqual((code, told), (2, None))
        command = re.search(r'`ask-queue (answer [^`]*)`', error).group(1).replace('<id>', message)
        done = self.run_cli(*shlex.split(command))
        return done.returncode, self.stored().get('answer'), done.stderr

    def test_the_printed_command_records_it_however_many_he_typed(self):        # holds
        for many in (1, 2, 5, 20):
            for which in {0, many - 1}:
                with self.subTest(many=many, which=which):
                    self.edit(status='asked', answer=None, source=None, answered_ts=None, answered_by=None, formerly=None)
                    self.says(*((f'message {n}', 60 - n) for n in range(many)))
                    code, told, error = self.printed(f'm{which}-cli-old')
                    self.assertEqual((code, told), (0, f'message {which}'), error)

    @unittest.expectedFailure       # GAPS Q20
    def test_an_answer_with_more_than_twenty_messages_after_it_can_be_found(self):
        """The list has the last twenty; the id of an older one is nowhere."""
        self.says(('The blue one', 100), *((f'message {n}', 60 - n) for n in range(22)))
        self.assertIn('m0-cli-old', self.answer()[2])

    def test_one_of_the_last_of_more_than_twenty(self):        # holds
        self.says(*((f'message {n}', 60 - n) for n in range(25)))
        code, _, error = self.printed('m20-cli-old')
        self.assertEqual(code, 2)
        last = re.search(r'--read-up-to (\S+?),', error).group(1)
        self.assertEqual(self.answer('--message', 'm20-cli-old', '--read-up-to', last)[:2], (0, 'message 20'))

    def test_a_long_one_is_kept_whole(self):        # holds
        long = 'The blue one, and ' + 'more words ' * 20000
        self.says((long, 60))
        self.assertEqual(self.printed('m0-cli-old')[1].split(), long.split())

    def test_one_message_that_answers_two_questions(self):        # holds
        other = self.admitted(question='What colour has the door of the shop?')
        self.asked(other)
        self.says(('The blue one, and the door green', 1))
        self.edit(asked_ts=self.stamp(120), ts=self.stamp(180))
        for item in (self.item, other):
            self.assertEqual(self.answer('--message', 'm0', item=item)[:2], (0, 'The blue one, and the door green'), item)

    def test_typed_in_the_questions_session_where_it_was_shown(self):        # holds
        self.edit(asked_to='cli-questions')
        self.says(('The blue one', 60), session='cli-questions')
        for recorder in ('cli-questions', 'cli-sup'):
            with self.subTest(recorder):
                self.edit(status='asked', answer=None, source=None, answered_ts=None, answered_by=None)
                self.env['CLAUDE_CODE_SESSION_ID'] = recorder
                self.assertEqual(self.printed('m0-cli-questions')[:2], (0, 'The blue one'))

    def test_a_conversation_that_was_deleted_leaves_the_question_and_the_note(self):        # holds
        """Nothing proves it: he is asked again, with what the session says beside it."""
        self.says(('The blue one', 60))
        self.gone({'local_old': True})
        os.unlink(self.talk(session='cli-old'))
        self.assertEqual(self.answer('--message', 'm0')[:2], (2, None))
        self.assertEqual(self.answer('--text', 'The blue one')[:2], (2, None))
        self.assertEqual((self.stored()['status'], self.stored()['reported'][0]['text']), ('open', 'The blue one'))

    def test_no_state_takes_an_order_that_is_not_named(self):        # holds
        for status in ('open', 'asked', 'closed', 'answered'):
            for more in ({}, {'came_back': True}, {'asked_lost_ts': self.stamp(90)}, {'answered_by': 'cli-other', 'answer': 'an old note'}):
                for flags in ((), ('--text', ORDER), ('--read-up-to', 'm0-cli-old'), ('--message', ''), ('--message', 'zz')):
                    with self.subTest(status=status, more=list(more), flags=flags):
                        self.edit(**{'status': status, 'answer': None, 'source': None, 'came_back': None, 'asked_lost_ts': None,
                                     'answered_by': None, 'reported': None, **more})
                        self.says((ORDER, 60))
                        self.assertNotEqual(self.answer(*flags)[1], ORDER)

    def test_nor_one_of_another_by_its_id(self):        # holds
        notice = dict(self.typed(ORDER, 60), uuid='m0-notice', origin={'kind': 'task-notification'})
        self.talk(notice, session='cli-old')
        self.assertEqual(self.answer('--message', 'm0-notice')[:2], (2, None))


class NoticeDialogTest(refuted.RefuteBase):
    """The dialog of questions that nobody else read, through the real hook."""
    def add(self, question=PRICE, sign=False, told=True, **more):
        item = self.put(*self.authorization(), question=question, default='Not done', **more).stdout.strip()
        if sign:
            self.assertEqual(self.sign(item).returncode, 0)
        elif told:
            rows = self.items()
            with open(self.store(), 'w') as fh:
                fh.writelines(json.dumps({**one, **({'sign_told': self.now()} if one['id'] == item else {})}) + '\n' for one in rows)
        return item

    now = staticmethod(tip.DialogNoticeTest.iso_now)

    def test_however_it_is_laid_out(self):        # holds
        item, half = self.add(), NOTICE.index(' nadie')
        for name, text in {'under it': f'{PRICE}\n\n{NOTICE}.', 'same line': f'{PRICE} {NOTICE}', 'before it': f'{NOTICE}.\n\n{PRICE}',
                           'two lines': f'{PRICE}\n\n{NOTICE[:half]}\n{NOTICE[half + 1:]}', 'quoted': f'{PRICE}\n\n«{NOTICE}»',
                           'two spaces': f'{PRICE}\n\n{NOTICE.replace(" ", "  ")}', 'bold': f'{PRICE}\n\n**{NOTICE}**.',
                           'a hard space': f'{PRICE}\n\n{NOTICE.replace(": ", ":" + chr(160))}'}.items():
            with self.subTest(name):
                self.assertEqual(self.dialog(item, text), '')

    @unittest.expectedFailure       # GAPS Q21
    def test_in_bold_with_the_full_stop_inside(self):
        self.assertEqual(self.dialog(self.add(), f'{PRICE}\n\n**{NOTICE}.**'), '')

    def test_under_the_line_of_what_goes_on(self):        # holds
        item = self.add()
        self.assertEqual(self.dialog(item, PRICE, line=f'{refuted.MEANWHILE}\n\n{NOTICE}.'), '')
        self.assertEqual(self.dialog(item, PRICE, line=f'{refuted.MEANWHILE} {NOTICE}.'), '')

    def test_other_words_are_refused_with_the_sentence(self):        # holds
        item = self.add()
        for text in ('', 'Nadie más la ha leído.', NOTICE.upper(), NOTICE[:-3], 'No es cierto lo de «Aviso»'):
            with self.subTest(text):
                self.assertNotEqual(self.dialog(item, f'{PRICE}\n\n{text}'), '')

    def test_several_in_one_dialog_and_only_one_unread(self):        # holds
        unread, read = self.add(), self.add(DOOR, sign=True)
        ids, said = f'{unread},{read}', f'\n\n{NOTICE}.'
        self.assertNotEqual(self.dialog(ids, PRICE, DOOR), '')
        self.assertNotEqual(self.dialog(ids, PRICE, DOOR + said), '', 'said beside the other one')
        self.assertNotEqual(self.dialog(ids, PRICE + said, DOOR + said), '', 'false for one of them')
        self.assertEqual(self.dialog(ids, PRICE + said, DOOR), '')
        self.assertEqual(self.dialog(f'{read},{unread}', DOOR, PRICE + said), '')

    def test_a_signature_that_arrives_before_the_dialog(self):        # holds
        item = self.add()
        self.assertIn(NOTICE, self.dialog(item, PRICE))
        self.assertEqual(self.sign(item).returncode, 0)
        told = self.dialog(item, f'{PRICE}\n\n{NOTICE}.')
        self.assertIn('quita ese aviso', told)
        self.assertEqual(self.dialog(item, PRICE), '')

    def test_one_whose_own_text_has_the_sentence_can_be_shown(self):        # holds
        written = f'{PRICE}\n\n{NOTICE}.'
        self.assertEqual(self.dialog(self.add(written), written), '')
        item = self.add(f'{DOOR}\n\n{NOTICE}.', sign=True)
        self.assertEqual(self.dialog(item, DOOR), '')

    def test_one_with_options(self):        # holds
        item = self.put(*self.authorization(), '--option', 'Leave it', '--option', 'Up to 30', question=PRICE,
                        default='Not done').stdout.strip()
        options = [{'label': one, 'description': ''} for one in ('Leave it', 'Up to 30')]
        rows = self.items()
        with open(self.store(), 'w') as fh:
            fh.writelines(json.dumps({**one, 'sign_told': self.now()}) + '\n' for one in rows)
        self.assertEqual(self.dialog(item, f'{PRICE}\n\n{NOTICE}.', options=options), '')

    def test_his_answer_to_one_with_the_notice_is_recorded(self):        # holds
        item = self.add()
        shown = f'{PRICE}{refuted.MEANWHILE}\n\n{NOTICE}.'
        self.assertEqual(self.run_cli('asked', item).returncode, 0)
        for ids in ({'metadata': {'source': f'ask-queue:{item}'}}, {}):
            with self.subTest(ids=bool(ids)):
                call, done = self.answered(shown, 'yes', 0)
                call['message']['content'][0]['input'].update(ids)
                self.talk(call, done)
                self.run_cli('answer', item)
                self.assertEqual(next(one for one in self.items() if one['id'] == item).get('answer'), 'yes')

    def ends(self, text, again=False):
        event = {'hook_event_name': 'Stop', 'session_id': queue.SESSION, 'cwd': self.project, 'stop_hook_active': again,
                 'last_assistant_message': text, 'transcript_path': self.path}
        return not self.run_raw(json.dumps(event)).strip()

    def test_in_prose_without_a_supervisor(self):        # holds
        self.add()
        self.add(DOOR, sign=True)
        self.assertFalse(self.ends(PRICE))
        self.assertTrue(self.ends(PRICE, again=True), 'repeated, it reaches him without the sentence')
        self.assertTrue(self.ends(f'{NOTICE}.\n\n{PRICE}'))
        self.assertTrue(self.ends(DOOR))
        self.assertTrue(self.ends(f'Done.\n\n{NOTICE}.\n\n{PRICE}'))

    def test_one_that_nobody_was_told_of_does_not_pass_with_the_sentence(self):        # holds
        item = self.add(told=False)
        self.assertNotEqual(self.dialog(item, f'{PRICE}\n\n{NOTICE}.'), '')
        self.assertFalse(self.ends(f'{NOTICE}.\n\n{PRICE}'))

    def test_whoever_opens_it_with_a_supervisor_alive(self):        # holds
        item = self.add()
        for name, owner in {'a work session': 'cli-root', 'the supervisor': queue.SESSION}.items():
            with self.subTest(name):
                self.write_lock('demo', self.project, heartbeat=queue.iso(0), session_id=owner, title='the root')
                self.assertIn(NOTICE, self.dialog(item, PRICE))

    def test_a_closing_card(self):        # holds
        item = self.add()
        for text, told in ((PRICE, True), (f'{PRICE} {NOTICE}.', False)):
            out = self.run_raw(self.event(wrapper.WRAP_UP, {'recap': 'Done.', 'ask': f'{text} [{item}]'}, transcript_path=self.path))
            self.assertEqual(bool(out), told, out)
            self.assertIn(NOTICE, self.reason(out) if out else NOTICE)

    def test_in_prose_a_question_of_no_queue_does_not_pass_with_the_sentence(self):        # holds
        self.add()
        self.assertFalse(self.ends(f'{NOTICE}.\n\nShall I go on with the second part?'))


class UnreadableTest(last.HeldTest):
    def test_as_root_too(self):        # holds
        """The two cases with a closed file are skipped as root: a folder in its place cannot be read by anybody."""
        self.idle('local_over', archive.IDLE_LONG)
        self.said('local_over', ('it', 'Sí, puedes cerrar. Todo quedó verificado.'), age=archive.IDLE_LONG)

        def folder(path):
            os.unlink(path)
            os.mkdir(path)
        self.assertFalse(self.case({'asked_ts': tip.iso(tip.DAY * 3)}, tip.ASK, edit=folder))
        self.assertIn('cannot be read', {e['id']: e['why'] for e in self.seen['kept']}['local_work'])
        self.assertEqual([e['id'] for e in self.seen['closable']], ['local_over'])


class NoticeToldTest(signer.ToldBase):
    def test_the_notice_falls_with_the_signature_and_comes_back_with_a_new_text(self):        # holds
        item = self.asks()
        self.edit(sign_told=queue.iso(1))
        self.assertIn(NOTICE, self.told(queue.SESSION))
        self.sign(item)
        self.env['ASK_QUEUE_SEEN_H'] = '0'
        self.assertNotIn(NOTICE, self.told(queue.SESSION))
        self.assertIn(item, self.told(queue.SESSION))


def load_tests(loader, _tests, _pattern):
    """Only the cases written here: the ones that come with the helpers run in their own file."""
    suite = unittest.TestSuite()
    for one in (NamedTest, NoticeDialogTest, UnreadableTest, NoticeToldTest):
        suite.addTests(one(name) for name in loader.getTestCaseNames(one) if name in vars(one))
    return suite


if __name__ == '__main__':
    unittest.main()
