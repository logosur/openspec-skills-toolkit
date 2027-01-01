"""Cases against the five corrections: an answer that came back is named, a question in prose is held once, and a dialog holds
its session only while it can be before him. «holds» marks the ones that passed when they were written.
"""
import json
import os
import time
import unittest

from scripts.toolkit.tests.pieces import test_hierarchy_refuted_last as last
from scripts.toolkit.tests.pieces import test_question_queue as queue
from scripts.toolkit.tests.pieces import test_question_refuted as refuted
from scripts.toolkit.tests.pieces import test_question_refuted_signing as signer
from scripts.toolkit.tests.pieces import test_supervisor_archive as archive
from scripts.toolkit.tests.pieces.test_question_recovered import Q

ASK, DAY, iso = last.ASK, last.DAY, last.iso
ORDER = 'print the leaflet today'
NOTICE = 'Aviso: esta pregunta no la ha leído nadie más antes de enseñártela'


class BackTest(last.recovered.RecoveredBase):
    """A question that a message of his brought back: what it takes to record its answer."""
    def setUp(self):
        super().setUp()
        self.first = dict(self.typed(ORDER, 30), uuid='m1-order')
        self.second = dict(self.typed('The blue one', 5), uuid='m2-reply')
        self.edit(status='asked', asked_to='cli-other', asked_ts=self.stamp(60 * 25), asked_not_opened=None, came_back=True,
                  ts=self.stamp(60 * 30))
        self.talk(self.first, session='cli-other')
        self.env['CLAUDE_CODE_SESSION_ID'] = 'cli-other'
        self.again()

    def again(self):
        return self.put('--reason', 'datum', '--tried', 'looked in the site and the notes', '--looked', self.rule)

    def answer(self, *flags):
        done = self.run_cli('answer', self.item, *flags)
        return done.returncode, self.stored().get('answer'), done.stderr

    def test_the_message_that_brought_it_back_is_recorded_in_one_step(self):        # holds
        code, told, error = self.answer('--text', 'Leave the gap')
        self.assertEqual((code, told), (2, None))
        self.assertIn('--message <id>', error)
        self.assertIn('m1-order', error)
        self.assertEqual(self.answer('--message', 'm1-order')[:2], (0, ORDER))

    def test_one_followed_by_another_message_is_recorded_too(self):        # holds
        self.talk(self.first, self.second, session='cli-other')
        code, told, error = self.answer('--message', 'm1-order')
        self.assertEqual((code, told), (2, None))
        self.assertIn('--read-up-to m2-reply', error)
        self.assertEqual(self.answer('--message', 'm1-order', '--read-up-to', 'm2-reply')[:2], (0, ORDER))

    def test_a_dialog_that_he_dismissed_in_between(self):        # holds
        self.edit(status='asked', asked_ts=self.stamp(21))
        self.talk(self.first, *self.dialog((Q, ''), ids=(self.item,), minutes=10, error=True), self.second, session='cli-other')
        self.assertEqual(self.answer()[:2], (2, None))
        self.assertEqual(self.answer('--message', 'm2')[:2], (0, 'The blue one'))

    def test_a_dialog_that_he_answered_needs_no_message(self):        # holds
        self.edit(status='asked', asked_ts=self.stamp(21))
        self.talk(self.first, *self.dialog((Q, 'Green'), ids=(self.item,), minutes=10), session='cli-other')
        self.assertEqual(self.answer()[:2], (0, 'Green'))

    def test_one_that_came_back_twice(self):        # holds
        self.edit(status='asked', asked_ts=self.stamp(21), asked_not_opened=None)
        self.talk(self.first, self.second, session='cli-other')
        self.again()
        self.assertEqual(self.stored()['returned_for'], ['m1-order', 'm2-reply'])
        self.assertEqual(self.answer()[:2], (2, None))
        self.assertEqual(self.answer('--message', 'm2')[:2], (0, 'The blue one'))

    @unittest.expectedFailure       # GAPS Q18
    def test_the_questions_session_can_name_a_message_of_the_session_that_queued_it_again(self):
        """He typed it where the question was added again; who records it is the session that shows the questions."""
        self.edit(status='asked', asked_to='cli-old', asked_ts=self.stamp(60 * 25), asked_lost_ts=None, returned_for=None, also=None)
        self.talk(self.typed('hello', 60 * 29), session='cli-old')
        self.again()
        self.assertEqual(self.stored()['returned_for'], ['m1-order'])
        self.env['CLAUDE_CODE_SESSION_ID'] = 'cli-questions'
        code, told, error = self.answer()
        self.assertEqual((code, told), (2, None))
        self.assertIn('m1-order', error)
        self.assertEqual(self.answer('--message', 'm1-order')[:2], (0, ORDER))

    def test_an_order_before_the_question_is_added_again_is_not_its_answer(self):
        """The same lone message, recorded by who runs `answer` before `add`."""
        self.edit(status='asked', asked_to='cli-other', asked_ts=self.stamp(60 * 25), asked_lost_ts=None, returned_for=None)
        self.assertNotEqual(self.answer()[1], ORDER)


class ProseTwiceTest(last.ProseTest):
    def test_every_turn_is_held_once_and_no_more(self):        # holds
        for _ in range(3):
            self.assertFalse(self.ends(self.typed(5, 'sigue')))
            self.assertTrue(self.ends(self.typed(5, 'sigue'), again=True))

    def test_a_rhetorical_one_ends_the_second_time(self):        # holds
        text = 'Arreglado. ¿Por qué fallaba? Un espacio de más. ¿Quién lo diría?'
        if not self.ends(self.typed(5, 'sigue'), text=text):
            self.assertTrue(self.ends(self.typed(5, 'sigue'), text=text, again=True))


class RootProseTest(last.ProseTest):
    @unittest.expectedFailure       # GAPS Q19: I8 covers the work sessions
    def test_the_session_that_supervises_is_held_once_too(self):
        """The question of the supervisor ends its turn with nothing said."""
        done = self.run_cli('hook', stdin=json.dumps({
            'hook_event_name': 'Stop', 'session_id': 'cli-sup', 'cwd': self.repo_dir, 'stop_hook_active': False,
            'last_assistant_message': 'Hecho.\n\n¿Sigo con la segunda parte?',
            'transcript_path': self.transcript([self.typed(5, 'sigue')])}))
        self.assertIn('repítela', done.stdout)


class FreeProseTest(refuted.RefuteBase):
    """No supervisor: an admitted question passes at once, and no other."""
    def ends(self, text, again=False):
        event = {'hook_event_name': 'Stop', 'session_id': queue.SESSION, 'cwd': self.project, 'stop_hook_active': again,
                 'last_assistant_message': text, 'transcript_path': self.path}
        return not self.run_raw(json.dumps(event)).strip()

    def test_only_an_admitted_and_signed_one_passes_at_once(self):        # holds
        question = 'May the price go up to 30 euros?'
        done = self.put(*self.authorization(), question=question, default='Not done')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(self.ends(question))
        self.assertTrue(self.ends(question, again=True))
        self.assertEqual(self.sign(done.stdout.strip()).returncode, 0)
        self.assertTrue(self.ends(question))
        self.assertFalse(self.ends(question + ' And shall I change the colour of the door?'))
        self.assertTrue(self.ends(question + ' And shall I change the colour of the door?', again=True))


class HeldTipTest(last.HeldTest):
    OLD = {'asked_ts': iso(DAY * 3)}

    def rows(self, change):
        def edit(path):
            with open(path) as fh:
                rows = [json.loads(line) for line in fh]
            with open(path, 'w') as fh:
                fh.writelines(json.dumps(row) + '\n' for row in change(rows))
        return edit

    def split(self, *ids, tail=()):
        """The open dialog written as its text and its call, with these ids of message, and records after them."""
        def change(rows):
            call = next(r for r in rows if r['type'] == 'assistant')
            out = []
            for one, content in zip(ids, ([{'type': 'text', 'text': 'I ask you'}], call['message']['content'],
                                          [{'type': 'tool_use', 'id': 'toolu_p', 'name': 'Bash', 'input': {'command': 'ls'}}])):
                message = {k: v for k, v in call['message'].items() if k != 'id'}
                out.append({**call, 'message': {**message, 'content': content, 'id': one}})
            return [*out, *tail]
        return self.rows(change)

    def test_a_dialog_on_screen_whatever_its_message_is_split_into(self):        # holds
        """Past its clock, and with the live status of the session read as idle too."""
        notice = {'type': 'user', 'timestamp': archive.stamp(600), 'message': {'role': 'user', 'content': 'a notice'},
                  'origin': {'kind': 'task-notification'}}
        for name, edit in {'text and call': self.split('m', 'm'), 'and a call beside it': self.split('m', 'm', 'm'),
                           'a notice after it': self.split('m', 'm', tail=[notice])}.items():
            for status in ('waiting', 'idle'):
                with self.subTest(name, status=status):
                    self.assertFalse(self.case(self.OLD, ASK, waiting=ASK[0], status=status, edit=edit), self.seen)

    def test_an_older_one_without_result_and_a_newer_one_on_screen(self):        # holds
        for status in ('waiting', 'idle'):
            with self.subTest(status):
                def change(rows):
                    calls = [r for r in rows if r['type'] == 'assistant']
                    first = json.loads(json.dumps(calls[0]))
                    first['message']['id'] = 'msg_first'
                    first['message']['content'][0]['id'] = 'toolu_first'
                    return [first, *calls]
                self.assertFalse(self.case(self.OLD, ASK, waiting=ASK[0], status=status, edit=self.rows(change)), self.seen)

    def test_an_item_without_its_hour_does_not_break_the_report(self):        # holds
        for stamp in (None, '', 'yesterday'):
            with self.subTest(stamp):
                self.assertFalse(self.case({'asked_ts': stamp}, ASK, waiting=ASK[0], status='waiting'))
                self.case({'asked_ts': stamp}, ASK)

    @unittest.skipIf(os.geteuid() == 0, 'root reads any file')
    def test_an_unreadable_one_counts_again_once_it_can_be_read(self):        # holds
        path = os.path.join(self.projects, 'demo', 'cli_local_work.jsonl')
        try:
            self.assertFalse(self.case(self.OLD, ASK, edit=lambda path: os.chmod(path, 0)))
        finally:
            os.chmod(path, 0o600)
        self.seen = self.report()
        self.assertIn('local_work', {e['id'] for e in self.seen['closable']})


class NoticeTest(signer.ToldBase):
    def test_who_shows_one_that_nobody_read_is_told_to_say_it_to_him(self):
        """The other two doubts carry «Díselo junto a la pregunta»; the texts are shown «tal cual», so what is not asked is not said."""
        item_id = self.asks()
        self.edit(session='cli-gone', host_session=None)
        self.told('cli-other')
        self.edit(ts=queue.iso(50))
        line = next(one for one in json.loads(self.told('cli-third'))['hookSpecificOutput']['additionalContext'].splitlines()
                    if item_id in one)
        self.assertIn('Sin un segundo lector', line)
        self.assertIn('íselo', line)


class DialogNoticeTest(refuted.RefuteBase):
    def test_a_dialog_that_does_not_say_it_is_stopped(self):
        question = 'May the price go up to 30 euros?'
        item_id = self.put(*self.authorization(), question=question, default='Not done').stdout.strip()
        self.assertNotEqual(self.dialog(item_id, question), '')
        self.edit(sign_told=self.iso_now())
        self.assertNotEqual(self.dialog(item_id, question), '', 'it opened with nothing that says that nobody read it')
        self.assertIn(NOTICE, self.dialog(item_id, question))
        self.assertEqual(self.dialog(item_id, f'{question}\n\n{NOTICE}.'), '')

    def test_a_signed_one_needs_no_notice_and_does_not_carry_it(self):
        question = 'May the price go up to 30 euros?'
        item_id = self.put(*self.authorization(), question=question, default='Not done').stdout.strip()
        self.sign(item_id)
        self.assertEqual(self.dialog(item_id, question), '')
        self.assertNotEqual(self.dialog(item_id, f'{question}\n\n{NOTICE}.'), '', 'it says what is not true')

    @staticmethod
    def iso_now():
        return time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime())


class DiskTest(last.RoundBase):
    def test_a_line_told_again_while_the_marks_fail_stops_once_they_are_written(self):        # holds
        item = self.due()
        broken = 'def record(*_):\n    raise OSError("synthetic")\ncloud._record = record'
        for _ in range(2):
            self.assertIn(item, self.wait(broken)[1])
        self.assertIn(item, self.wait()[1])
        self.assertNotIn(item, self.wait()[1])


def load_tests(loader, _tests, _pattern):
    """Only the cases written here: the ones that come with the helpers run in their own file."""
    suite = unittest.TestSuite()
    for one in (BackTest, ProseTwiceTest, RootProseTest, FreeProseTest, HeldTipTest, NoticeTest, DialogNoticeTest, DiskTest):
        suite.addTests(one(name) for name in loader.getTestCaseNames(one) if name in vars(one))
    return suite
