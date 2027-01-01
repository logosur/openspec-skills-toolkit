"""The end of a turn on a question in a session without a supervisor, the length of the denials and what a question loads
(change supervision-hierarchy, I8 and I11)."""
import json
import os
import re
import subprocess
import sys
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_question_queue as queue, test_question_refuted as refuted, test_question_wrapper as wrapper


class TurnEndTest(refuted.RefuteBase):
    def ends(self, text, **more):
        out = self.run_raw(json.dumps({'hook_event_name': 'Stop', 'session_id': queue.SESSION, 'cwd': self.project,
                                       'stop_hook_active': False, 'last_assistant_message': text,
                                       'transcript_path': self.path, **more}))
        return json.loads(out)['reason'] if out else ''

    def test_a_question_that_is_not_his_is_held_once(self):
        self.assertIn('dile la lectura que tomas', self.ends('Hecho lo primero.\n\n¿Sigo con lo segundo?'))
        self.assertIn('hold-prose', self.log())
        self.assertEqual(self.ends('Hecho lo primero.\n\n¿Sigo con lo segundo?', stop_hook_active=True), '')

    def test_what_asks_nothing_ends(self):
        for text in ('Hecho.', 'Él preguntó «¿sigo?» y ya está contestado.', '```\nwhat?\n```\nHecho.'):
            self.assertEqual(self.ends(text), '', text)

    def test_the_question_of_an_admitted_item_ends_the_turn(self):
        text = 'Which phone goes on the page?'
        self.admitted(question=text)
        self.assertEqual(self.ends(f'The page is ready. {text}'), '')
        self.assertTrue(self.ends(f'The page is ready. {text}\n\nShall I go on with the second part?'))

    def test_when_he_asked_to_be_asked_it_is_held_once_and_told_to_repeat_it(self):
        """No words of his open it: «pregúntame» and «no me preguntes» were told apart wrongly."""
        for said in ('antes de seguir, pregúntame qué color prefiero', 'no quiero elegir, decide tú'):
            self.path = self.talk(self.typed(said, 1))
            self.assertIn('pide que se le pregunte, repítela', self.ends('Hay dos.\n\n¿Azul o verde?'), said)
        self.assertEqual(self.ends('Hay dos.\n\n¿Azul o verde?', stop_hook_active=True), '')

    def test_the_switch_frees_it(self):
        open(os.path.join(self.gate, 'disabled'), 'w').close()
        self.assertEqual(self.ends('¿Sigo?'), '')


class DenialTest(refuted.RefuteBase):
    def test_it_says_first_what_to_do_and_keeps_the_rest_behind_a_command(self):
        said = self.dialog(None, '¿Uno o dos?')
        self.assertTrue(said.startswith('Decide esta sesión'), said)
        self.assertLess(len(said), 800)
        command = re.search(r'Detalle: `(.+)`$', said).group(1)
        whole = subprocess.run(['bash', '-c', command], capture_output=True, text=True, check=True).stdout
        self.assertGreater(len(whole), 1000)
        self.assertIn('--default', whole)

    def test_the_whole_text_stays_when_it_cannot_be_kept(self):
        blocked = os.path.join(self.tmp, 'a-file')
        open(blocked, 'w').close()
        self.env['ASK_GATE_DIR'] = os.path.join(blocked, 'gate')
        said = self.dialog(None, '¿Uno o dos?')
        self.assertNotIn('Detalle', said)
        self.assertIn('--default', said)

    def test_a_slow_machine_says_to_repeat_it_once(self):
        os.unlink(os.path.join(self.scripts, 'supervisor-lock'))
        with open(os.path.join(self.scripts, 'supervisor-lock'), 'w') as fh:
            fh.write('import time; time.sleep(60)')
        self.env['SUPERVISOR_STOP_GATE_TIMEOUT'] = '1'
        self.assertIn('una sola vez', self.dialog(None, '¿Uno o dos?'))


class LoadTest(refuted.RefuteBase):
    """What a question loads is most of its time: what decides the end of a turn stays out."""

    def test_what_a_question_loads(self):
        lock = str(REPO_ROOT / 'global/scripts/supervisor-lock')
        for tool, args in (*wrapper.QUESTIONS, (wrapper.WRAP_UP, {'recap': 'Done.'})):
            said = subprocess.run([sys.executable, '-X', 'importtime', lock, 'hook'], input=self.event(tool, args), env=self.env,
                                  capture_output=True, text=True, timeout=60, check=True)
            names = set(re.findall(r'_supervisor_lock_\w+\.(\w+)$', said.stderr, re.M))
            self.assertIn('ask_gate', names)
            self.assertEqual(names & {'hook', 'cli', 'backlog', 'closing', 'recycle', 'watch', 'mission_watch'}, set(), tool)


if __name__ == '__main__':
    unittest.main()
