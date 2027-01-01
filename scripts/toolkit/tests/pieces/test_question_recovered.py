"""An answer he gave in a dialog and that nobody recorded is not asked again (change supervision-hierarchy, I16).

The queue is the real command as a separate process, over a transcript written here; whether the session is gone is the double of
`test_question_reopened`."""
import itertools
import json
import os
import subprocess
import sys
import time
import unittest
from datetime import datetime

from scripts.toolkit.tests.pieces import test_ask_queue, test_question_queue as queue
from scripts.toolkit.tests.pieces.test_question_reopened import GoneBase, NEW, OLD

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


class WalkAwayTest(RecoveredBase):
    """A question opens in a free session while he is there, and he leaves without answering (the risk of the three tests that
    copied an open dialog to the queue): no dialog opens without an item, and the item comes back by its clock."""
    def opens(self, source):
        event = {'hook_event_name': 'PreToolUse', 'tool_name': 'AskUserQuestion', 'session_id': 'cli-new', 'cwd': self.project,
                 'tool_use_id': 'toolu_w', 'transcript_path': self.conversation,
                 'tool_input': {'questions': [{'question': Q + '\n\nMientras tanto: nada, porque falta el dato.',
                                               'options': [{'label': 'Leave the gap'}, {'label': 'Preguntarme más tarde'}]}], **source}}
        done = subprocess.run([sys.executable, self.command, 'hook'], input=json.dumps(event), capture_output=True, text=True,
                              env=self.env, timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        self.said = done.stdout
        return not done.stdout

    def setUp(self):
        super().setUp()
        self.command = self.lock_command()
        self.edit(status='open', asked_ts=None, asked_to=None, asked_not_opened=None, ts=self.stamp(1))
        self.conversation = self.talk(self.typed('publish it today', 1), session='cli-new')

    def test_no_dialog_opens_without_its_item(self):
        self.assertFalse(self.opens({}))
        self.assertFalse(self.opens({'metadata': {'source': 'ask-queue:q-not-there'}}))
        self.assertTrue(self.opens({'metadata': {'source': f'ask-queue:{self.item}'}}), self.said)

    def test_the_one_he_left_comes_back(self):
        for marked in (True, False):
            with self.subTest(marked=marked):
                self.edit(status='open', asked_ts=None, asked_to=None, asked_n=None, asked_not_opened=None, asked_lost_ts=None)
                if marked:
                    self.assertEqual(self.run_cli('asked', self.item, '--to', NEW).returncode, 0)
                self.assertTrue(self.opens({'metadata': {'source': f'ask-queue:{self.item}'}}))
                if marked:          # his dialog is in front of him
                    self.edit(asked_not_opened=None, asked_ts=self.stamp(60 * 20))
                    self.assertIn('(no items)', self.due())
                    self.edit(asked_ts=self.stamp(60 * 25))
                self.assertIn(self.item, self.due())
                if marked:
                    self.edit(status='asked', asked_ts=self.stamp(30), asked_lost_ts=None)
                    self.gone({NEW: True})      # the session was closed with the dialog open
                    self.assertIn(self.item, self.due())

    def test_one_he_put_off_or_that_was_noted_keeps_its_return(self):
        for why in ('put off', 'noted'):
            with self.subTest(why):
                self.edit(status='asked', asked_to=NEW, asked_ts=self.stamp(60 * 3), asked_lost_ts=None, asked_not_opened=None,
                          came_back=None, put_off_ts=self.stamp(60 * 2) if why == 'put off' else None)
                if why == 'noted':
                    os.unlink(self.conversation)        # a note is kept only when nobody can read what he said
                    self.run_cli('answer', self.item, '--text', 'The blue one')
                else:
                    self.edit(status='open')
                self.assertIn(self.item, self.due())
                self.assertEqual(self.run_cli('asked', self.item, '--to', NEW).returncode, 0)
                self.edit(asked_not_opened=None, asked_ts=self.stamp(60 * 25))
                self.assertIn(self.item, self.due())

    def test_another_session_brings_it_back_only_with_a_message_of_his(self):
        """Once for each message that he typed there after the last showing, and never for the words of an order."""
        def again(order):
            done = self.put('--reason', 'datum', '--tried', 'looked in the site and the notes', '--looked', self.rule, '--order', order)
            self.assertEqual(done.stdout.strip(), self.item, done.stderr)
            return done.stderr

        def left(minutes):
            self.edit(status='asked', asked_to=OLD, asked_ts=self.stamp(minutes), asked_not_opened=None, asked_lost_ts=None, came_back=True)
        self.gone({OLD: False})
        self.env['CLAUDE_CODE_SESSION_ID'] = 'cli-other'
        left(60 * 25)
        said = [self.typed('hello', 60 * 30)]
        self.talk(*said, session='cli-other')
        for order in ('print it today', 'print it now'):
            self.assertIn('waits for the final batch', again(order))
            self.assertNotIn(self.item, self.due())
        said.append(dict(self.typed('print the leaflet today', 60), uuid='m1'))
        self.talk(*said, session='cli-other')
        self.assertNotIn('final batch', again('print it'))
        self.assertIn(self.item, self.due())
        self.assertIn('cli-other', self.stored()['also'])
        left(60 * 2)
        self.assertIn('waits for the final batch', again('print the leaflet'))      # that message was already used
        said.append(dict(self.typed('and the poster', 30), uuid='m2'))
        self.talk(*said, session='cli-other')
        again('the poster')
        self.assertIn(self.item, self.due())

    def test_the_order_that_brought_it_back_is_its_answer_only_when_it_is_named(self):
        """Nor is what he types after it: another order looks the same. The refusal lists both."""
        order = dict(self.typed('print the leaflet today', 30), uuid='m1-order')
        for more, named, answer in (([], (), None), ([dict(self.typed('The blue one', 5), uuid='m2-reply')], (), None),
                                    ([dict(self.typed('The blue one', 5), uuid='m2-reply')], ('--message', 'm2'), 'The blue one'),
                                    ([], ('--message', 'm1'), 'print the leaflet today')):
            with self.subTest(named=named, more=len(more)):
                self.edit(status='asked', asked_to='cli-other', asked_ts=self.stamp(60 * 25), asked_not_opened=None, asked_lost_ts=None,
                          came_back=True, returned_for=None, answer=None, ts=self.stamp(60 * 30))
                self.talk(order, session='cli-other')
                self.env['CLAUDE_CODE_SESSION_ID'] = 'cli-other'
                self.put('--reason', 'datum', '--tried', 'looked in the site and the notes', '--looked', self.rule)
                self.assertEqual(self.stored()['returned_for'], ['m1-order'])
                self.talk(order, *more, session='cli-other')
                done = self.run_cli('answer', self.item, *named)
                self.assertEqual((done.returncode == 0, self.stored().get('answer')), (answer is not None, answer), done.stderr)
                if answer is None:
                    for one in (order, *more):
                        self.assertIn(one['uuid'], done.stderr)

    def test_it_comes_back_by_its_clock_once(self):
        """The second time he leaves it, it waits for the final batch, or for him to write where it was queued."""
        def shown(opened=True):
            self.assertEqual(self.run_cli('asked', self.item, '--to', NEW).returncode, 0)
            if opened:
                self.edit(asked_not_opened=None)
            self.edit(asked_ts=self.stamp(60 * 25))
            return self.item in self.due()
        self.assertTrue(shown())
        self.assertTrue(shown(opened=False), 'a dialog that did not open uses nothing up')
        self.assertFalse(shown())
        self.assertIn(self.item, self.run_cli('list', '--project', self.project, '--open', '--unasked').stdout)
        self.assertIn('it waits for the final batch', self.run_cli('list', '--project', self.project).stdout)
        self.gone({NEW: True})
        self.assertIn(self.item, self.due(), 'nor one that was cut with its session')


class NoneIsLostTest(RecoveredBase):
    """Past its clock no question is in a place that nobody reads: it is due, in the final batch or closed with his answer."""
    def test_every_state_is_in_one_of_the_three(self):
        self.edit(asked_ts=self.stamp(60 * 25), ts=self.stamp(60 * 26), asked_not_opened=None)
        base = self.stored()
        cases = list(itertools.product(('open', 'asked'), (OLD, None), (None, True)))
        ids = [f'{self.item}{n}' for n in range(len(cases))]
        says = {'yes': self.dialog((Q, 'The blue one'), ids=ids), 'no': [self.typed('hello', 60)], 'not here': None,
                'which one?': self.dialog(('Shall we open on Monday?', 'yes'), ('Is the colour right?', 'no'), ids=ids)}
        for answer, gone in itertools.product(says, (True, False, None)):
            with open(self.store(), 'w') as fh:
                for name, (status, where, back) in zip(ids, cases):
                    fh.write(json.dumps({**base, 'id': name, 'status': status, 'asked_to': where, 'came_back': back}) + '\n')
            self.left(*(says[answer] or says['no']))
            if says[answer] is None:
                os.unlink(self.path)
            self.gone({OLD: gone})
            due, batch, listed = self.due(), self.run_cli('list', '--project', self.project, '--open', '--unasked', '--json').stdout, \
                self.run_cli('list', '--project', self.project).stdout
            for name, (status, where, back) in zip(ids, cases):
                with self.subTest(answer=answer, gone=gone, status=status, where=where, back=back):
                    answered = self.stored(name)['status'] == 'answered'
                    unread = where is None or answer not in ('yes', 'no')
                    self.assertTrue(answered or name in due or f'"{name}"' in batch)
                    if status == 'open':
                        self.assertIn(name, due)
                        continue
                    self.assertEqual(answered, not unread and answer == 'yes')
                    if answered:
                        continue
                    self.assertEqual(name in due, not back or gone is True and not unread)
                    line = listed.split(f'\n{name}  ' if name != ids[0] else f'{name}  ')[1].split(f'\n{self.item}')[0]
                    self.assertIn('not read: he may' if unread and not back else 'not known whether he answered' if unread
                                  else 'shown twice and not answered' if back and gone is not True else '(again: ', line)


class SourceTest(RecoveredBase):
    """An answer is the result of its dialog, or a message of his named by its id: never the text that an agent passes (I21)."""
    def record(self, *flags, text='what the agent says', session=CLI):
        self.env['CLAUDE_CODE_SESSION_ID'] = session
        return self.run_cli('answer', self.item, '--text', text, *flags)

    def says(self, *typed, answer=None):
        """His conversation where it was asked: a dialog of an hour ago, when he answered it, and what he typed: (text, minutes)."""
        records = [self.typed(*one) for one in typed]
        self.left(*(self.dialog((Q, answer), ids=(self.item,)) if answer else ()), *records)
        return [one['uuid'] for one in records]

    def raw(self):
        with open(self.store()) as fh:
            return fh.read()

    def refused(self, *flags, told=(), **more):
        before, done = self.raw(), self.record(*flags, **more)
        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertNotIn('Traceback', done.stderr)
        for one in told:
            self.assertIn(one, done.stderr)
        self.assertEqual(self.raw(), before)
        return done.stderr

    def test_the_dialog_is_the_answer_whatever_the_agent_writes(self):
        for text in ('He said no', 'The blue one', ''):
            self.edit(status='asked', answer=None, source=None, answered_by=None)
            self.says(answer='The blue one')
            self.assertEqual(self.record(text=text).returncode, 0)
            self.assertEqual((self.stored()['status'], self.stored()['answer']), ('answered', 'The blue one'))
            self.assertAlmostEqual(self.minutes_ago(self.stored()['answered_ts']), 60, delta=1)
            self.assertNotIn('He said no', self.raw())

    def test_the_only_message_after_it_was_shown_is_named_and_taken_whole(self):
        _, message = self.says(('hello', 170), ('Blue.\nAnd bigger, please', 30))
        self.refused(text='Blue', told=(message, f'ask-queue answer {self.item} --message <id>'))
        self.assertEqual(self.record('--message', message, text='Blue').returncode, 0)
        self.assertEqual(self.stored()['answer'], 'Blue.\nAnd bigger, please')

    def test_several_messages_are_listed_and_one_is_named(self):
        first, second = self.says(('Blue, and bigger', 30), ('And how is the other page?', 30))
        self.refused(told=(first, second, 'Blue, and bigger', '--message'))
        self.assertEqual(self.record('--message', first, '--read-up-to', second).returncode, 0)
        self.assertEqual(self.stored()['answer'], 'Blue, and bigger')

    def test_what_he_said_in_the_chat_without_a_dialog_is_always_named(self):
        self.edit(status='open', asked_ts=None, asked_to=None, asked_not_opened=None)
        message, = self.says(('Blue', 30))
        self.refused(told=(message,))
        self.assertEqual(self.record('--message', message[:12]).returncode, 0)
        self.assertEqual(self.stored()['answer'], 'Blue')

    def test_what_he_typed_afterwards_is_read_before_it_is_recorded(self):
        one, two = self.says(('Mejor no publicar todavía, hay un error.', 20), ('Otra cosa: el menú.\nCambia el color', 10), answer='Publicar')
        for flags in ((), ('--read-up-to', one), ('--read-up-to', 'zzz')):
            self.refused(*flags, told=('Mejor no publicar todavía, hay un error.', 'Otra cosa: el menú.\nCambia el color', two))
        self.assertEqual(self.record('--read-up-to', two).returncode, 0)
        item = self.stored()
        self.assertEqual((item['answer'], [m['id'] for m in item['later']]), ('Publicar', [one, two]))
        self.assertNotIn('later_unread', item)
        self.assertIn('Mejor no publicar', self.run_cli('list', '--project', self.project).stdout)

    def test_the_later_of_two_sources_stands_in_any_order(self):
        for named_first in (True, False):
            with self.subTest(named_first=named_first):
                self.edit(status='asked', answer=None, source=None, answered_by=None, formerly=None, later=None)
                message, = self.says(('No, stop it', 20), answer='Publish it')
                if not named_first:
                    done = self.record('--read-up-to', message)
                    self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(self.record('--message', message).returncode, 0)
                self.assertEqual(self.record('--message', message).returncode, 0)       # again: nothing changes
                item = self.stored()
                self.assertEqual((item['answer'], [one['answer'] for one in item['formerly']]), ('No, stop it', ['Publish it']))

    def test_a_message_from_before_the_dialog_does_not_replace_it(self):
        message, = self.says(('Publish it', 100), answer='No')
        self.assertEqual(self.record('--message', message).returncode, 0)
        item = self.stored()
        self.assertEqual((item['answer'], item['formerly'][0]['answer']), ('No', 'Publish it'))

    def test_without_a_source_nothing_changes(self):
        self.says(('hello', 170))
        self.refused(text='He said no')
        self.refused('--message', 'no-such-message')
        self.says(('hello', 170), answer='Publish it')
        self.assertEqual(self.record().returncode, 0)
        before = self.raw()
        self.record(text='He said no', session='cli-slow')
        self.assertEqual(self.raw(), before)

    def test_a_damaged_line_is_skipped_and_counted(self):
        self.says(('hello', 170))
        with open(self.path, 'a') as fh:
            fh.write('{"toolUseResult":{"answers":{\n')
        self.refused(told=('1 damaged',))

    def test_a_conversation_that_cannot_be_read_is_told_and_tried_again(self):
        self.says(answer='Publish it')
        os.rename(self.path, self.path + '.kept')
        os.mkdir(self.path)
        self.refused(told=('cannot be read',))
        os.rmdir(self.path)
        os.rename(self.path + '.kept', self.path)
        self.assertEqual(self.record().returncode, 0)
        self.assertEqual(self.stored()['answer'], 'Publish it')

    def test_a_conversation_that_is_not_here_leaves_a_note_beside_the_question(self):
        for where in ('elsewhere', 'an old client'):
            with self.subTest(where):
                self.edit(reported=None, status='asked', asked_ts=self.stamp(120))
                self.says(('hello', 170))
                if where == 'elsewhere':
                    os.unlink(self.path)
                else:
                    old = self.typed('Blue', 30)
                    del old['origin']
                    self.left(old)
                for _ in range(2):
                    done = self.record(text='He chose blue')
                    self.assertEqual(done.returncode, 2)
                item = self.stored()
                self.assertNotIn('answer', item)
                self.assertEqual([(one['by'], one['text']) for one in item['reported']], [(CLI, 'He chose blue')])
                for listed in (self.due(), self.run_cli('list', '--project', self.project).stdout):      # it blocks an order of his
                    self.assertIn(self.item, listed)
                    self.assertIn('not proven', listed)
                    self.assertIn('He chose blue', listed)

    def test_a_noted_question_is_shown_once_more_and_his_reply_closes_it(self):
        self.says(('hello', 170))
        os.unlink(self.path)
        self.record(text='He chose blue')
        self.assertIn(self.item, self.due())
        self.assertEqual(self.run_cli('asked', self.item, '--to', queue.SESSION).returncode, 0)
        self.edit(asked_not_opened=None, asked_ts=self.stamp(50))
        self.assertIn('(no items)', self.due())                 # asked: no batch shows it again
        self.record(text='He chose blue, I say')                 # a second note does not bring it back
        self.assertEqual(self.stored()['status'], 'asked')
        self.assertIn('(no items)', self.due())
        self.talk(*self.dialog((Q, 'Green'), ids=(self.item,), minutes=40), session=queue.SESSION)
        self.assertEqual(self.record(session=queue.SESSION).returncode, 0)
        item = self.stored()
        self.assertEqual((item['status'], item['answer'], item['proved']), ('answered', 'Green', True))

    def test_a_recovered_answer_is_not_ready_while_nobody_read_what_came_after(self):
        message, = self.says(('better not yet', 20), answer='Publish')
        self.assertIn('(no items)', self.due())
        self.assertEqual(self.stored()['status'], 'answered')
        for said in (self.run_cli('pending', self.item).stdout, self.run_cli('list', '--project', self.project).stdout):
            self.assertIn('not ready to apply', said)
        self.assertIn('better not yet', self.run_cli('list', '--project', self.project).stdout)
        self.refused(told=('better not yet',))
        self.assertEqual(self.record('--read-up-to', message).returncode, 0)
        self.assertEqual((self.stored()['answer'], self.stored().get('later_unread')), ('Publish', None))
        self.assertNotIn('not ready', self.run_cli('pending', self.item).stdout)

    def test_only_an_answered_batch_closes_its_item_without_a_dialog(self):
        self.edit(resume=True)
        for status in (None, 'open'):
            if status:
                self.batch(self.item, ['local_a'], status)
            self.refused(told=('resume-approval',))
        self.batch(self.item, [], 'answered')
        self.assertEqual(self.record(text='2 approved').returncode, 0)
        self.assertEqual((self.stored()['status'], self.stored()['answer']), ('answered', '2 approved'))


if __name__ == '__main__':
    unittest.main()
