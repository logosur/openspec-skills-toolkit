"""Cases against the last commits of the hierarchy: what a question holds, what a round of the watcher counts as told, and
that no words of his open a question in prose. «holds» marks the ones that passed when they were written.
"""
import json
import os
import signal
import subprocess
import sys
import time
import unittest

from scripts.toolkit.tests.pieces import test_question_recovered as recovered
from scripts.toolkit.tests.pieces import test_question_signing as signing
from scripts.toolkit.tests.pieces import test_supervisor_archive as archive
from scripts.toolkit.tests.pieces.test_ask_gate_dialog_presence import DialogPresenceBase
from scripts.toolkit.tests.pieces.test_supervisor_lock import REPO_ROOT

DAY = 86400
ASK = ('AskUserQuestion', {'questions': [{'question': 'synthetic?'}]})


def iso(seconds):
    return archive.stamp(seconds).replace('.000Z', '+00:00')


class HeldTest(archive.Archive):
    def case(self, item, *turns, age=archive.IDLE_LONG, waiting=None, status='idle', edit=None, live=True):
        cli = self.idle('local_work', archive.IDLE_LONG, status=status)
        if not live:
            os.unlink(os.path.join(self.cli, cli + '.json'))
        self.said('local_work', *turns, age=age, waiting=waiting)
        path = os.path.join(self.projects, 'demo', f'{cli}.jsonl')
        if edit:
            edit(path)
            if os.path.exists(path):
                os.utime(path, (time.time() - age,) * 2)
        self.items({'status': 'asked', 'asked_to': 'local_work', **item})
        self.seen = self.report()
        return 'local_work' in {e['id'] for e in self.seen['closable']}

    def test_a_dialog_cut_by_a_switch_does_not_hold_the_session_that_went_on(self):
        """The dialog never got its result, and the session went on working after it: nothing is before him."""
        went_on = (ASK, ('him', 'go on'), ('it', 'done'))
        for name, item in {'its clock passed': {'asked_ts': iso(DAY * 3)},
                           'shown a second time': {'asked_ts': iso(DAY * 3), 'came_back': True}}.items():
            with self.subTest(name):
                self.assertTrue(self.case(item, *went_on, age=DAY * 2, waiting=ASK[0]), self.seen)

    def test_a_question_left_twice_does_not_hold_its_session_for_ever(self):
        """It waits for the final batch, and the session went on working long after its dialog."""
        item, long = {'asked_ts': iso(DAY * 3 + 60), 'came_back': True}, ('it', 'x' * 300000)

        def dismissed(path):
            with open(path) as fh:
                rows = [json.loads(line) for line in fh]
            for part in (p for row in rows if row['type'] == 'user' for p in row['message']['content']):
                part.update(is_error=True, content="The user doesn't want to proceed with this tool use.")
            with open(path, 'w') as fh:
                fh.writelines(json.dumps(row) + '\n' for row in rows)
        for name, more in {'dismissed': {'edit': dismissed}, 'cut with no result': {'waiting': ASK[0]}}.items():
            with self.subTest(name):
                self.assertTrue(self.case(item, ASK, long, ('it', 'done'), age=DAY * 3, **more), self.seen)

    @unittest.skipIf(os.geteuid() == 0, 'root reads any file')
    def test_an_unreadable_conversation_leaves_its_row_out_and_named_and_the_rest_go_on(self):
        """Nobody can tell that he is not writing in it, so it is not closed; the others are, and the watcher says so."""
        self.idle('local_over', archive.IDLE_LONG)
        self.said('local_over', ('it', 'Sí, puedes cerrar. Todo quedó verificado.'), age=archive.IDLE_LONG)
        self.idle('local_cut', archive.IDLE_LONG)
        self.said('local_cut', ('it', 'API Error'), age=archive.IDLE_LONG)
        with open(os.path.join(self.projects, 'demo', 'cli_local_cut.jsonl'), 'r+') as fh:
            row = {**json.loads(fh.read()), 'isApiErrorMessage': True, 'error': 'invalid_request'}
            fh.seek(0)
            fh.write(json.dumps(row) + '\n')
            fh.truncate()
        path = os.path.join(self.projects, 'demo', 'cli_local_work.jsonl')
        for name, more in {'once': {}, 'twice': {'came_back': True}}.items():
            with self.subTest(name):
                try:
                    self.assertFalse(self.case({'asked_ts': iso(DAY * 3), **more}, ASK, edit=lambda path: os.chmod(path, 0)))
                    told = self.run_cli('wait', '--dir', self.repo_path, '--owner', 'local_root', '--timeout', '2', '--interval', '0.5')
                finally:
                    os.chmod(path, 0o600)
                self.assertIn('cannot be read', {e['id']: e['why'] for e in self.seen['kept']}['local_work'])
                self.assertEqual(([e['id'] for e in self.seen['closable']], [e['id'] for e in self.seen['cut']]), (['local_over'], ['local_cut']))
                if name == 'once':      # each line is told once
                    self.assertIn('CUT local_cut api', told.stdout, told.stderr)
                    self.assertIn('CLOSABLE local_over', told.stdout, told.stderr)

    def test_a_session_with_its_dialog_on_screen_is_never_closed(self):        # holds
        def half(path):
            with open(path, 'rb+') as fh:
                fh.truncate(os.path.getsize(path) - 20)
        cases = {'an hour': {'asked_ts': iso(3600)}, 'past its clock': {'asked_ts': iso(DAY * 3)},
                 'twice': {'asked_ts': iso(DAY * 3), 'came_back': True}, 'answered elsewhere': {'status': 'answered', 'answer': 'yes'},
                 'shown elsewhere': {'asked_ts': iso(600), 'asked_to': 'local_other'}, 'closed': {'status': 'closed'}}
        for name, item in cases.items():
            for written, edit in {'whole': None, 'half': half, 'gone': os.unlink}.items():
                with self.subTest(name, written=written):
                    self.assertFalse(self.case(item, ASK, waiting=ASK[0], status='waiting', edit=edit))

    def test_an_idle_one_is_closed_once_nothing_waits_there(self):        # holds
        for name, item, more in (('dismissed', {'asked_ts': iso(DAY)}, {}), ('dead', {'asked_ts': iso(3600)}, {'live': False}),
                                 ('dead, half shown', {'asked_ts': iso(3600)}, {'live': False, 'waiting': ASK[0]}),
                                 ('clock just passed', {'asked_ts': iso(DAY + 5)}, {}), ('answered', {'status': 'answered'}, {})):
            with self.subTest(name):
                self.assertTrue(self.case(item, ASK, **more), self.seen)


class RoundBase(signing.SigningBase):
    """`extra` is code that runs in the process of the watcher before it waits."""
    RUN = """
import os, signal, sys, time
sys.path.insert(0, sys.argv.pop(1))
extra = sys.argv.pop(1)
from supervisor import askdue, cloud, projects, providers, watch
project = {'kind': 'git', 'key': 'demo', 'name': 'project', 'checkout': sys.argv[3], 'common_dir': None}
projects.resolve = lambda directory: project
exec(extra)
from supervisor import cli
cli.main()
"""

    def start(self, extra='', timeout=3, **output):
        command = [sys.executable, '-c', self.RUN, str(REPO_ROOT / 'global/scripts/lib'), extra, 'wait', '--dir', self.project,
                   '--owner', 'cli-root', '--timeout', str(timeout), '--interval', '0.5']
        return subprocess.Popen(command, env=self.env, text=True, **{'stdout': subprocess.PIPE, 'stderr': subprocess.PIPE, **output})

    def wait(self, extra='', **output):
        done = self.start(extra, **output)
        out, _ = done.communicate(timeout=60)
        return done.returncode, out or ''

    def due(self):
        self.root()
        return self.asks(question='Which phone for the shop?')


class RoundTest(RoundBase):
    def test_killed_between_its_lines_and_its_marks_it_is_told_again(self):        # holds
        item = self.due()
        code, out = self.wait('cloud.end_round = lambda: os.kill(os.getpid(), signal.SIGKILL)')
        self.assertEqual(code, -signal.SIGKILL)
        self.assertIn(f'ASKDUE sign {item} ', out)
        self.assertIn(f'ASKDUE sign {item} ', self.wait()[1])
        self.assertNotIn(item, self.wait()[1])

    def test_two_watchers_at_once_lose_nothing_and_stop_repeating(self):        # holds
        item = self.due()
        both = [self.start() for _ in range(2)]
        outs = [one.communicate(timeout=60)[0] for one in both]
        self.assertTrue(any(f'ASKDUE sign {item} ' in out for out in outs), outs)
        self.assertNotIn(item, self.wait()[1])

    def test_marks_that_cannot_be_written_do_not_end_every_wait(self):        # holds
        """The file cannot be written from the start: said in the log, and not a wait that ends at once in a loop."""
        item = self.due()
        broken = ('from supervisor import util\nreal = util.write_json_atomic\n'
                  'def write(path, *a, **k):\n    if "announced" in path: raise OSError("synthetic")\n    return real(path, *a, **k)\n'
                  'util.write_json_atomic = write')
        for _ in range(2):
            self.assertNotIn(item, self.wait(broken)[1])
        self.assertIn(f'ASKDUE sign {item} ', self.wait()[1])

    def test_marks_that_fail_only_at_the_end_do_not_end_every_wait(self):
        """After the line, both primary writes fail. Only the independent receipt can suppress a repeat.
        DiskTest covers failure of the complete _record operation, including the receipt."""
        item = self.due()
        broken = """
save = cloud._merge_receipt
def fail_primary(path, fresh):
    if not path.endswith('.receipt'):
        raise OSError('synthetic primary storage failure')
    save(path, fresh)
cloud._merge_receipt = fail_primary
"""
        self.assertIn(item, self.wait(broken)[1])
        status, out = self.wait(broken)
        self.assertEqual(status, 0)
        self.assertNotIn(item, out)
        self.assertIn('TIMEOUT', out)
        self.assertNotIn(item, self.wait()[1])

    def test_what_a_broken_output_leaves_is_told_by_every_signal(self):
        """A session that was cut and one that said it can be closed are marked before their line is out."""
        self.root()
        since = int(time.time()) - 90
        rows = ([{'id': 'local_v', 'verdict': since, 'idle_s': 60, 'title': 't'}],
                [{'id': 'local_c', 'since': since, 'reason': 'limit', 'title': 't', 'text': ''}])
        fake = f'from supervisor import closable\nclosable.write_closable_cache = lambda *a, **k: {rows!r}'
        reader, writer = os.pipe()
        os.close(reader)
        try:
            self.wait(fake, stdout=writer, stderr=subprocess.DEVNULL)
        finally:
            os.close(writer)
        told = self.wait(fake)[1]
        for line in ('CUT local_c', 'CLOSABLE local_v'):
            with self.subTest(line):
                self.assertIn(line, told)


class UnreadTest(signing.SigningBase):
    def test_one_that_blocks_his_order_may_be_shown_though_nobody_read_it(self):        # holds: what he is told has to say so
        self.root()
        self.talk(self.typed('Publish it today, with the phone on it'))
        item = self.asks('--order', 'Publish it today, with the phone on it')
        self.assertEqual(self.run_cli('asked', item).returncode, 2)
        self.watch()
        self.assertEqual(self.run_cli('asked', item).returncode, 0)
        self.assertNotIn('signed', self.item())


class OrderTest(recovered.RecoveredBase):
    ORDER = 'print the leaflet today'

    def after(self, *more):
        """What `answer` records by itself when the order brought the question back and these came after it."""
        order = dict(self.typed(self.ORDER, 30), uuid='m1-order')
        self.edit(status='asked', asked_to='cli-other', asked_ts=self.stamp(60 * 25), asked_not_opened=None, asked_lost_ts=None,
                  came_back=True, returned_for=None, answer=None, ts=self.stamp(60 * 30))
        self.talk(order, session='cli-other')
        self.env['CLAUDE_CODE_SESSION_ID'] = 'cli-other'
        again = ('--reason', 'datum', '--tried', 'looked in the site and the notes', '--looked', self.rule)
        self.put(*again)
        self.assertEqual(self.stored()['returned_for'], ['m1-order'])
        self.talk(order, *more, session='cli-other')
        self.put(*again)
        self.run_cli('answer', self.item, '--text', 'Leave the gap')
        return self.stored().get('answer')

    def test_the_same_order_typed_twice_is_not_its_answer(self):
        self.assertNotEqual(self.after(dict(self.typed(self.ORDER, 5), uuid='m2-order')), self.ORDER)

    def test_another_order_is_not_its_answer(self):
        """Two messages had to be told apart by naming one; now the first is left out and the second is taken by itself."""
        self.assertNotEqual(self.after(dict(self.typed('and make the footer smaller', 5), uuid='m2-other')), 'and make the footer smaller')

    def test_what_is_not_his_is_not_its_answer(self):        # holds
        notice = dict(self.typed('The red one', 5), uuid='m2-notice', origin={'kind': 'task-notification'})
        self.assertNotEqual(self.after(notice), 'The red one')


class ProseTest(DialogPresenceBase):
    def setUp(self):
        super().setUp()
        self.env.update(SUPERVISOR_NOTIFY='', DBUS_SESSION_BUS_ADDRESS='unix:path=/nonexistent')
        self.supervise()

    def ends(self, *records, text='Hecho.\n\n¿Sigo con la segunda parte?', again=False):
        done = self.run_cli('hook', stdin=json.dumps({
            'hook_event_name': 'Stop', 'session_id': 'cli-work', 'cwd': self.repo_dir, 'stop_hook_active': again,
            'last_assistant_message': text, 'transcript_path': self.transcript(list(records))}))
        if done.stdout.strip():
            self.assertIn('Si su último mensaje aquí pide que se le pregunte, repítela', json.loads(done.stdout)['reason'])
        return 'la lectura que tomas' not in done.stdout

    def test_words_that_do_not_ask_to_be_asked(self):
        for said in ('no me preguntes, sigue', 'no quiero elegir, decide tú', 'no quiero decidir yo nada de esto', "don't ask me, go on",
                     'el texto «pregúntame antes» del botón sobra', 'te dije ayer «pregúntame» y ya no hace falta',
                     'deja de preguntar'):
            with self.subTest(said):
                self.assertFalse(self.ends(self.typed(5, said)))

    def test_words_that_do_are_held_once_too_and_the_repetition_reaches_him(self):
        for said in ('pregúntame antes de seguir', 'dame opciones', 'déjame elegir', 'PREGÚNTAME'):
            with self.subTest(said):
                self.assertFalse(self.ends(self.typed(5, said)))
                self.assertTrue(self.ends(self.typed(5, said), again=True))

    def test_nor_do_those_of_another_or_of_another_time(self):        # holds
        ask, other = 'pregúntame antes de seguir', 'sigue'
        notice = dict(self.typed(1, ask), origin={'kind': 'task-notification'})
        relayed = self.typed(1, f'<agent-message from="a1">\n{ask}\n</agent-message>')
        for name, records in {'a notice': [self.typed(5, other), notice], 'relayed': [self.typed(5, other), relayed],
                              'late': [self.typed(21, ask)],
                              'answered since': [self.typed(5, ask), self.typed(2, other)], 'nothing': []}.items():
            with self.subTest(name):
                self.assertFalse(self.ends(*records))


if __name__ == '__main__':
    unittest.main()
