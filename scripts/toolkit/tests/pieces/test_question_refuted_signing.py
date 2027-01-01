"""Third attempt to break the control of questions, now with signatures, by somebody who did not write it. The tests that fail
are findings: each one is repaired in the code, or answered in the specification. Those of a class `Rest…` neither interrupt him
without need nor lose anything of his: they are for GAPS. The ones marked `holds` passed when they were written."""
import json
import os
import shlex
import subprocess
import sys
import unittest

from scripts.toolkit.tests.pieces import test_ask_queue, test_question_queue as queue, test_question_refuted as refuted
from scripts.toolkit.tests.pieces import test_question_recovered as recovered, test_question_signing as signing

LATER = 'Preguntarme más tarde'


class HisAnswerTest(recovered.RecoveredBase):
    """What he answered last is what stays."""

    def test_an_older_answer_that_is_recorded_late_does_not_replace_the_last_one(self):
        # he said yes in the dialog an hour ago; twenty minutes ago he wrote no in another session, which recorded it at once
        self.left(*self.dialog((recovered.Q, 'Yes, publish it'), ids=(self.item,), minutes=60))
        message = self.typed('I have seen the page. No, do not publish it.', 20)
        self.talk(message)
        self.run_cli('answer', self.item, '--message', message['uuid'], '--text', 'No, do not publish it')
        self.run_cli('answer', self.item, '--text', 'Yes, publish it')          # the slow session wakes up and records its dialog
        self.assertEqual(self.stored()['answer'], 'I have seen the page. No, do not publish it.')

    def test_a_text_that_he_never_said_does_not_replace_his_answer(self):
        self.left(*self.dialog((recovered.Q, 'No'), ids=(self.item,), minutes=60))
        self.due()
        self.assertEqual(self.stored()['answer'], 'No')
        self.run_cli('answer', self.item, '--text', 'Yes, go on with it')
        self.assertEqual(self.stored()['answer'], 'No')

    def test_his_last_answer_counts_when_nobody_recorded_it(self):
        self.edit(status='answered', answer='Yes', answered_ts=self.stamp(90))  # he had said it in another session
        self.left(*self.dialog((recovered.Q, 'No, stop it'), ids=(self.item,), minutes=30))
        self.due()
        self.assertEqual(self.stored()['answer'], 'No, stop it')


class LaterTest(recovered.RecoveredBase):
    """A question of two days ago that blocks an order of his, shown in a questions session that is still alive."""
    def due_again(self, *records):
        self.left(*records)
        self.gone({})
        self.edit(asked_not_opened=None, asked_ts=self.stamp(40 * 60), ts=self.stamp(41 * 60))     # its dialog did open
        self.assertIn('due now (1)', self.due())

    def test_what_he_put_off_is_due_again_while_its_session_is_alive(self):
        self.due_again(*self.dialog((recovered.Q, LATER), ids=(self.item,), minutes=39 * 60))

    def test_what_he_dismissed_is_due_again_while_its_session_is_alive(self):
        self.due_again(*self.dialog((recovered.Q, ''), ids=(self.item,), minutes=39 * 60, error=True))


class LaterAtOnceTest(refuted.RefuteBase):
    def test_it_is_not_asked_again_at_once(self):
        question = 'Which slogan goes on the page?'
        self.says(*self.answered(question, LATER, 2))
        item_id = self.admitted(question=question)
        self.assertNotEqual(self.dialog(item_id, question), '')


class DialogTest(refuted.RefuteBase):
    def test_another_question_on_the_line_of_what_goes_on_meanwhile(self):       # holds
        item_id = self.admitted()
        line = '\n\nMientras tanto: sigo con la web. ¿Te parece bien el color del botón? ¿Lo prefieres azul o verde?'
        self.assertNotEqual(self.dialog(item_id, 'Which phone goes on the page?', line=line), '')

    def test_options_that_are_not_those_that_were_signed(self):
        question = 'What do I do with the advertising of the page?'
        item_id = self.admitted('--option', 'Leave it off', '--option', 'Spend 20 euros', question=question)
        options = [{'label': 'Spend 900 euros', 'description': 'and renew it each month'}, {'label': 'Spend 400 euros', 'description': ''}]
        self.assertNotEqual(self.dialog(item_id, question, options=options), '')

    def test_a_rule_that_has_nothing_to_do_with_the_question(self):
        self.assertFalse(self.reaches_him('Which colour do you like for the button?', *self.authorization(), default='Not done'))

    def test_a_denial_that_says_how_to_do_it_right(self):
        told = 'heavy-job gate: this suite is heavy, run it with heavy-job run --kind test -- <command>'
        self.says(self.call('Bash', {'command': 'pytest'}, 'toolu_h', 4), self.result('toolu_h', told, True, 3))
        self.assertFalse(self.reaches_him('May I run the tests?', '--reason', 'authorization', *refuted.TRIED, '--denied',
                                          'this suite is heavy, run it with heavy-job run', default='Not done'))


class MemoryTest(refuted.RefuteBase):
    def test_a_limit_that_he_gave_in_his_memory_notes(self):       # holds
        folder = self.mkdir('home/.claude/projects/any/memory')
        rule = os.path.join(folder, 'feedback.md')
        with open(rule, 'w') as fh:
            fh.write('- The price of the product is always his decision\n')
        os.utime(rule, (1, 1))
        done = self.put('--reason', 'authorization', *refuted.TRIED, '--rule', rule,
                        '--says', 'The price of the product is always his decision', question='May the price go up to 30 euros?',
                        default='Not done')
        self.assertEqual(done.returncode, 0, done.stderr)


class ToldBase(signing.SigningBase):
    def told(self, session):
        """What a session of the project is told when he writes in it."""
        event = {'hook_event_name': 'UserPromptSubmit', 'session_id': session, 'cwd': self.project, 'prompt': 'sigue con la web'}
        done = subprocess.run([sys.executable, str(signing.REPO_ROOT / 'global/hooks/ask-queue-prompt')], input=json.dumps(event),
                              text=True, capture_output=True, env={**self.env, 'ASK_QUEUE_BIN': test_ask_queue.SCRIPT,
                                                                   'CLAUDE_CODE_SESSION_ID': session})
        return done.stdout


class SignerTest(ToldBase):
    def unseen(self, *command, session=queue.SESSION):
        """The command written through a variable: the hook reads it and knows no verb in it."""
        event = {'hook_event_name': 'PreToolUse', 'session_id': session, 'cwd': self.project, 'tool_name': 'Bash', 'tool_use_id': 't',
                 'tool_input': {'command': 'Q=~/.claude/scripts/ask-queue; $Q ' + shlex.join(command)}}
        subprocess.run([sys.executable, queue.SEEN_BY], input=json.dumps(event), text=True, capture_output=True, env=self.env)
        return subprocess.run([sys.executable, test_ask_queue.SCRIPT, *command], capture_output=True, text=True,
                              env={**self.env, 'CLAUDE_CODE_SESSION_ID': session})

    def test_who_only_read_it_has_not_signed_it(self):
        item_id = self.asks()
        self.seen('sign', item_id, agent='reader')
        self.run_cli('sign', item_id)                   # the reader reads it, and says that it can be decided
        self.unseen('sign', item_id, '--why', 'nobody here can determine it')       # the session that asks signs it
        self.assertNotIn('signed', self.item())

    def test_the_root_does_not_sign_its_own_under_the_name_of_its_helper(self):
        self.root()
        self.env['CLAUDE_CODE_SESSION_ID'] = 'cli-root'
        self.seen('add', '--question', 'Which name goes on the door?', agent='helper', session='cli-root')
        done = self.unseen('add', '--project', self.project, '--question', 'Which phone?', '--default', 'Not done', '--why', 'w',
                           '--blocks', 'b', '--reason', 'datum', '--tried', 'looked in the notes', '--looked', self.rule,
                           session='cli-root')
        item_id = done.stdout.strip()
        self.assertTrue(item_id, done.stderr)
        self.refused(self.sign(item_id, agent='', session='cli-root'))

    def test_without_a_root_one_that_blocks_his_order_is_not_left_unsigned_for_ever(self):
        self.talk(self.typed('publish the page today'))
        item_id = self.asks('--order', 'publish the page today')
        self.assertTrue(self.item().get('order_proved'))
        self.edit(ts=queue.iso(50))
        self.env['ASK_QUEUE_SEEN_H'] = '0'          # the hours after which a signed question is told again have passed
        first, again = self.told(queue.SESSION), self.told(queue.SESSION)
        due = item_id in [i['id'] for i in self.listing('--due', '--project', self.project)]
        self.assertIn(item_id, first)
        self.assertTrue(due or item_id in again, 'told once, two days old, and never again')

    def test_the_option_that_he_chose_is_an_answer_whoever_says_otherwise(self):
        item_id = self.asks('--option', 'Yes', '--option', 'No')
        self.answer(item_id, 'No')
        self.sign(item_id, '--not-answer', 'No', why='nobody here can determine it')
        self.assertEqual((self.item()['status'], self.item().get('answer')), ('answered', 'No'))

    def test_a_queue_that_cannot_be_read(self):         # holds
        item_id = self.asks()
        path = next(os.path.join(self.state, n) for n in os.listdir(self.state) if n.endswith('.jsonl'))
        with open(path, 'a') as fh:
            fh.write('{"id": "q20270101-dam\n')
        os.rename(path, path + '.aside')
        os.mkdir(path)                  # a mode of 0 stops nobody who runs as root
        for command in (('sign', item_id, '--why', 'nobody here can determine it'), ('reword', item_id, '--question', 'Which one?'),
                        ('answer', item_id, '--text', 'yes')):
            self.seen(*command, agent='another')
            done = self.run_cli(*command)
            self.assertTrue(done.returncode, command)
            self.assertNotIn('Traceback', done.stderr)
        os.rmdir(path)
        os.rename(path + '.aside', path)
        self.assertEqual(self.sign(item_id).returncode, 0)
        with open(path) as fh:
            self.assertIn('q20270101-dam', fh.read())

    def test_a_clock_that_went_ahead_and_came_back(self):       # holds
        self.root()
        item_id = self.asks(agent='worker')
        self.edit(ts=queue.iso(-48))
        first = self.watch()[0]
        self.assertTrue(any(item_id in line for line in first), first)

    def test_a_record_of_signers_that_cannot_be_written_says_so(self):       # holds
        item_id = self.asks()
        path = os.path.join(self.state, 'who-signs.json')
        if os.path.exists(path):
            os.unlink(path)
        os.mkdir(path)
        command = ('sign', item_id, '--why', 'nobody here can determine it')
        event = {'hook_event_name': 'PreToolUse', 'session_id': queue.SESSION, 'agent_id': 'another', 'cwd': self.project,
                 'tool_name': 'Bash', 'tool_use_id': 't', 'tool_input': {'command': shlex.join(['ask-queue', *command])}}
        subprocess.run([sys.executable, queue.SEEN_BY], input=json.dumps(event), text=True, capture_output=True, env=self.env)
        done = self.run_cli(*command)
        self.assertNotIn('Traceback', done.stderr)
        self.assertNotIn('ningún control vio', done.stderr)


class ProgramTest(ToldBase):
    FLAGS = ('--question', 'May it start alone?', '--default', 'Leave the gap', '--default-kind', 'gap', '--why', 'w', '--blocks', 'the page',
             '--reason', 'datum', '--tried', 'looked in the notes')

    def adds(self, **env):
        done = subprocess.run([sys.executable, str(signing.REPO_ROOT / 'global/scripts/ask-queue'), 'add', '--project', self.project,
                               *self.FLAGS, '--looked', self.rule], env={**self.env, **env}, capture_output=True, text=True, timeout=60)
        return done.stdout.strip()

    def test_what_a_program_asks_can_be_signed_by_whoever_reads_it(self):
        item_id = self.adds(ASK_QUEUE_PROGRAM='the-watcher')
        self.assertEqual(self.item()['asked_by'][0]['agent'], 'program the-watcher')
        self.assertEqual(self.sign(item_id, agent='reader').returncode, 0)

    def test_an_agent_is_no_program(self):
        self.seen('add', '--question', 'May it start alone?', agent='worker')
        item_id = self.adds(ASK_QUEUE_PROGRAM='the-watcher')
        self.refused(self.sign(item_id, agent='worker'), 'este mismo agente')

    def test_another_session_in_the_command_hides_nobody(self):
        self.seen('add', '--question', 'May it start alone?', agent='worker')
        self.FLAGS = (*self.FLAGS, '--session', 'somebody-else')
        self.refused(self.sign(self.adds(), agent='worker'), 'este mismo agente')


class OptionsTest(refuted.RefuteBase):
    def test_the_signed_options_the_default_and_later_open(self):
        question = 'What do I do with the advertising of the page?'
        item_id = self.admitted('--option', 'Leave it off', '--option', 'Spend 20 euros: once', question=question, default='Leave the gap')
        signed = [{'label': 'Leave it off', 'description': ''}, {'label': 'Spend 20 euros', 'description': 'once'}]
        more = [{'label': 'Leave the gap', 'description': ''}, {'label': LATER, 'description': 'In an hour'}]
        self.assertEqual(self.dialog(item_id, question, options=signed + more), '')
        for options in (signed[:1] + more, [signed[0], {'label': 'Spend 20 euros', 'description': 'each month'}]):
            with self.subTest(options=options):
                self.assertIn('Spend 20 euros: once', self.dialog(item_id, question, options=options))

    def test_an_item_without_options_takes_none_but_its_default(self):
        item_id = self.admitted()
        question = 'Which phone goes on the page?'
        self.assertEqual(self.dialog(item_id, question, options=[{'label': 'Leave the gap'}, {'label': LATER}]), '')
        self.assertIn('reword', self.dialog(item_id, question, options=[{'label': 'The one of the shop'}, {'label': LATER}]))

    def test_new_options_need_another_signature(self):
        item_id, question = self.admitted(), 'Which phone goes on the page?'
        new = ('reword', item_id, '--option', 'The one of the shop', '--option', 'The one of the office')
        self.seen(*new)
        self.assertEqual(self.run_cli(*new).returncode, 0)
        options = [{'label': 'The one of the shop'}, {'label': 'The one of the office'}]
        self.assertNotEqual(self.dialog(item_id, question, options=options), '')
        self.assertEqual(self.sign(item_id).returncode, 0)
        self.assertEqual(self.dialog(item_id, question, options=options), '')


class ApartTest(ToldBase):
    def told_by_watch(self):
        code = signing.WATCH.replace('[askdue.sign_events(project), askdue.sign_events(project), askdue._changed_lines(project, None)]',
                                     'askdue.askdue_events(project)')
        done = subprocess.run([sys.executable, '-c', code, str(signing.REPO_ROOT / 'global/scripts/lib'), self.project], env=self.env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_the_root_is_told_once_that_nobody_read_what_he_typed_after_an_answer(self):
        self.root()
        question = 'Which phone goes on the page?'
        item_id = self.asks()
        done = self.result('toolu_d', 'ok', minutes=0)
        done['toolUseResult'] = {'questions': [{'question': question}], 'answers': {question: 'None of them'}}
        self.edit(ts=queue.iso(1))
        shown = '20000000-0000-4000-8000-000000000000'
        self.edit(status='asked', asked_to=shown, asked_ts=queue.iso(1))
        self.talk(self.call('AskUserQuestion', {'questions': [{'question': question}]}, 'toolu_d', 1), done,
                  self.typed('The one of the shop', -1), session=shown)
        self.assertEqual(self.run_cli('pending', item_id).stdout.split('\t')[1], 'answered')
        self.assertEqual(self.item()['answer'], 'None of them')
        first, again = ([line for line in lines if 'ASKDUE recovered' in line] for lines in (self.told_by_watch(), self.told_by_watch()))
        self.assertEqual(len(first), 1)
        self.assertIn('None of them', first[0])
        self.assertIn('No la apliques todavía', first[0])
        self.assertEqual(again, [])


class RestDialogTest(refuted.RefuteBase):
    def test_line_breaks_written_as_a_shell_leaves_them(self):
        item_id = self.admitted(question=r'The page has no phone.\n\nWhich one goes on it?')
        self.assertEqual(self.dialog(item_id, 'The page has no phone.\n\nWhich one goes on it?'), '')


class RestSignerTest(ToldBase):
    @unittest.expectedFailure       # declared: GAPS.md, Q2
    def test_who_signs_was_shown_the_whole_item(self):
        item_id = self.asks()
        done = self.sign(item_id)
        self.assertTrue(done.returncode or 'looked in the notes' in done.stdout, 'signed blind: ' + done.stdout)

    @unittest.expectedFailure       # declared: GAPS.md, Q2
    def test_the_same_reason_for_everything_is_no_reading(self):
        items = [self.asks(question=f'Which {one} goes on the page?') for one in ('phone', 'name', 'colour', 'photo')]
        done = [self.sign(one, why='I agree with it').returncode for one in items]
        self.assertIn(2, done)

    def test_a_reader_and_then_a_signer(self):
        item_id = self.asks(agent='worker')
        self.seen('sign', item_id, agent='worker')
        self.run_cli('sign', item_id)                   # who asked looks at how it was left
        done = self.sign(item_id)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_an_item_written_again_with_add_needs_a_signature_too(self):
        flags = ('--key', 'k', '--reason', 'authorization', '--tried', 'looked in the notes', '--rule', self.rule, '--says', queue.RESERVED)
        self.put(*flags, question='May I spend 20 euros?', default='Not done')
        self.put(*flags, question='May I spend 900 euros?', default='Not done')
        item = self.item()
        self.assertTrue(item.get('former_texts'), 'its former text is lost')

    @unittest.expectedFailure       # declared: GAPS.md, Q3
    def test_an_order_he_never_gave_does_not_make_it_due_at_once(self):
        item_id = self.admitted('--order', 'publish it this very minute')
        self.assertNotIn(item_id, [i['id'] for i in self.listing('--due', '--project', self.project)])

    @unittest.expectedFailure       # declared: GAPS.md, Q4
    def test_who_asked_is_told_that_the_root_decided_it(self):
        self.root()
        item_id = self.asks()
        self.run_cli('close', item_id, '--note', 'the blue one: it is in the brief')
        self.assertIn(item_id, self.told(queue.SESSION))

    def test_a_day_when_the_clock_was_ahead_does_not_close_the_window(self):
        shown = self.admitted(question='Which name goes on the door?')
        self.run_cli('asked', shown, '--to', 'local_any')
        self.edit(asked_ts=queue.iso(-240), asked_not_opened=None)      # asked while the clock was ten days ahead
        waits = self.admitted(question='Which phone goes on the page?')
        path = next(os.path.join(self.state, n) for n in os.listdir(self.state) if n.endswith('.jsonl'))
        with open(path) as fh:
            rows = [json.loads(line) for line in fh]
        with open(path, 'w') as fh:
            fh.writelines(json.dumps(dict(r, ts=queue.iso(50)) if r['id'] == waits else r) + '\n' for r in rows)
        told = self.run_cli('list', '--due', '--project', self.project).stdout
        self.assertIn(waits, told)
        self.assertNotRegex(told, r'opens (?:again )?at|window')

    def test_a_damaged_record_of_signers_stops_no_question(self):
        os.makedirs(self.state, exist_ok=True)
        with open(os.path.join(self.state, 'who-signs.json'), 'w') as fh:
            fh.write('[{"session": "x", "at": null}]')
        done = self.put('--reason', 'datum', '--tried', 'looked in the notes', '--looked', self.rule)
        self.assertEqual(done.returncode, 0, done.stderr[-300:])


if __name__ == '__main__':
    unittest.main()
