"""Nobody asks the developer which job of a queue goes first (change supervision-hierarchy): the job would end before his
answer, and the queue already has its order. Only a choice he asked for himself opens."""
import json
import os
import subprocess
import sys
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_ask_queue
from scripts.toolkit.tests.pieces.test_interruptions import CASES, NOW, TRIED, evidence
from scripts.toolkit.tests.pieces.test_question_queue import SESSION, QuestionBase

sys.path.insert(0, str(REPO_ROOT / 'global/scripts/lib'))
from supervisor import interruptions  # noqa: E402

ORDER = ('Three builds are in the queue. Which one goes first?',
         'The test suite waits in the queue behind two others. Move it ahead?',
         'Hay dos pruebas en la cola. ¿Cuál va primero?',
         '¿Adelanto la compilación en la cola de trabajos pesados?',
         'Solo queda un hueco para el emulador y hay dos trabajos. ¿A cuál le doy prioridad?',
         'In which order do I run the queued jobs?')
OTHER = ('Which phone goes on the page?',
         'Two deploys are queued. Publish before an adviser has read the contract?',
         '¿En qué orden salen las fotos de la portada?',
         'The page shows the queue of the shop. Is the first client the one who paid first?',
         'Las pruebas están en la cola y han pasado las del primer grupo. ¿Qué teléfono pongo?',
         'Which phone goes first on the page?\n\nMientras tanto: las pruebas siguen en la cola.')
ID = 'q20270101-aaaaaa'


class OrderTest(unittest.TestCase):
    def lacks(self, question, **more):
        return interruptions.missing({'default': 'No hacerlo', 'tried': TRIED, 'reason': 'datum', 'looked': ['rules.md'],
                                      'question': question, **more}, evidence({}))

    def judged(self, text, reason='datum', item_text='One thing?'):
        event = {'tool_name': 'AskUserQuestion', 'tool_input': {'metadata': {'source': f'ask-queue:{ID}'},
                                                                'questions': [{'question': text, 'options': []}]}}
        item = {'question': item_text, 'status': 'open', 'admitted': reason, 'proved_ts': NOW}
        item['signed'] = {'seal': interruptions.seal(item)}
        return interruptions.judge(event, lambda ids: {ID: item})

    def test_the_order_of_a_queue_is_no_question(self):
        for text in ORDER:
            self.assertEqual(self.lacks(text), ['queue-order'], text)
            self.assertEqual(self.judged(text)[0], 'queue-order', text)     # its item may say it in other words
        self.assertIn('sigue con lo demás', interruptions.explain(['queue-order'])[0])
        self.assertEqual(interruptions.refusals(['queue-order']), ['queue-order'])

    def test_the_rest_passes(self):
        for text in OTHER + tuple(c['text'] for c in CASES if c['want'] == 'allow'):
            self.assertEqual(self.lacks(text), [], text)
            self.assertIsNone(self.judged(text, item_text=text), text)

    def test_what_he_asked_to_choose_passes(self):
        self.assertEqual(self.lacks(ORDER[0], reason='asked', words='quiero elegir yo cada regla'), [])
        self.assertIsNone(self.judged(ORDER[0], 'asked', ORDER[0]))


class StoreTest(QuestionBase):
    def test_the_queue_does_not_take_it(self):
        done = self.put('--reason', 'datum', '--tried', 'looked in the rules of the queue', question=ORDER[0])
        self.assertEqual((done.returncode, done.stdout, self.items()), (2, '', []))
        self.assertIn('queue-order', done.stderr)

    def test_the_hook_denies_it_over_an_item_about_something_else(self):
        event = {'hook_event_name': 'PreToolUse', 'tool_name': 'AskUserQuestion', 'session_id': SESSION, 'cwd': self.project,
                 'transcript_path': self.talk(self.typed('sigue', 1)),
                 'tool_input': {'metadata': {'source': 'ask-queue:' + self.admitted()}, 'questions': [
                     {'question': ORDER[2] + '\n\nMientras tanto: nada, porque todo está hecho.'}]}}
        env = dict(self.env, ASK_GATE_DIR=self.mkdir('gate'), ASK_GATE_XPROJECT_LOG=os.path.join(self.tmp, 'none.log'))
        done = subprocess.run([sys.executable, test_ask_queue.LOCK_SCRIPT, 'hook'], input=json.dumps(event), text=True,
                              capture_output=True, env=env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('la cola ya tiene su orden', json.loads(done.stdout)['hookSpecificOutput']['permissionDecisionReason'])


if __name__ == '__main__':
    unittest.main()
