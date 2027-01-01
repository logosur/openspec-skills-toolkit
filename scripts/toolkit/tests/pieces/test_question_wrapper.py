"""`supervisor-stop-gate`, the hook that Claude Code runs, around a question gate that answers, crashes, hangs or says
nothing (change supervision-hierarchy, I11): only a question that the gate let through opens.

`GateDoubleTest` puts a double in the place of `supervisor-lock`; `RealGateTest` uses the repository's pieces, installed in
a throw-away home, and measures them."""
import json
import os
import shutil
import statistics
import subprocess
import time
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_question_queue import SESSION, QuestionBase

WRAPPER = str(REPO_ROOT / 'global/hooks/supervisor-stop-gate')
ASK, WRAP_UP = 'AskUserQuestion', 'mcp__ccd_turn__wrap_up'
OFFER = 'mcp__ccd_session__start_session'
RECEIPT = "import os\nif os.environ.get('ASK_GATE_RECEIPT'): print('ask-gate: allowed')\n"
QUESTIONS = ((ASK, {'questions': [{'question': 'Spend 12 dollars?'}]}), (WRAP_UP, {'recap': 'r', 'ask': 'Spend 12 dollars?'}),
             (WRAP_UP, {'recap': 'r', 'actions': [{'label': 'Go on'}]}), ('ExitPlanMode', {'plan': 'p'}),
             (OFFER, {'initiation': 'offer', 'prompt': 'p'}))
NOT_QUESTIONS = ((WRAP_UP, {'recap': 'All done.'}), (WRAP_UP, {'recap': 'r', 'ask': ' ', 'actions': []}),
                 (OFFER, {'initiation': 'user_asked', 'prompt': 'p'}), ('Bash', {'command': 'ls'}))


class WrapperBase(QuestionBase):
    def setUp(self):
        super().setUp()
        self.gate = self.mkdir('gate')
        self.scripts = os.path.join(self.env['HOME'], '.claude', 'scripts')
        os.makedirs(self.scripts)
        self.env.update(ASK_GATE_DIR=self.gate, ASK_GATE_XPROJECT_LOG=os.path.join(self.tmp, 'none.log'))

    def run_raw(self, text, **env):
        began = time.monotonic()
        done = subprocess.run(['bash', WRAPPER], input=text, capture_output=True, text=True, timeout=60,
                              env={**self.env, **env}, cwd=self.project)
        self.took = time.monotonic() - began
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        self.assertNotIn('ask-gate: allowed', done.stdout)
        return done.stdout

    def event(self, tool, tool_input, **more):
        return json.dumps({'hook_event_name': 'PreToolUse', 'tool_name': tool, 'session_id': SESSION, 'cwd': self.project,
                           'tool_use_id': 'toolu_1', 'tool_input': tool_input, **more})

    def reason(self, out):
        said = json.loads(out)['hookSpecificOutput']
        self.assertEqual(said['permissionDecision'], 'deny')
        return said['permissionDecisionReason']

    def log(self, name='decisions.log'):
        path = os.path.join(self.gate, name)
        if not os.path.exists(path):
            return ''
        with open(path) as fh:
            return fh.read()


class GateDoubleTest(WrapperBase):
    def double(self, code, name='supervisor-lock'):
        with open(os.path.join(self.scripts, name), 'w') as fh:
            fh.write(code)

    def test_a_question_that_was_let_through_opens_and_nothing_is_printed(self):
        self.double(RECEIPT)
        for tool, args in QUESTIONS:
            self.assertEqual(self.run_raw(self.event(tool, args)), '', tool)

    def test_a_gate_that_crashes_hangs_or_says_nothing_denies_every_kind_of_question(self):
        for name, code, told in (('crash', 'raise SystemExit(3)', 'código 3'), ('silent', 'pass', 'código 0'),
                                 ('hang', 'import time; time.sleep(30)', 'sin respuesta en 0.5 s')):
            self.double(code)
            for tool, args in QUESTIONS:
                with self.subTest(gate=name, tool=tool):
                    reason = self.reason(self.run_raw(self.event(tool, args), SUPERVISOR_STOP_GATE_TIMEOUT='0.5'))
                    self.assertIn(told, reason)
                    self.assertIn('Aplica la opción por defecto', reason)
                    line = self.log().splitlines()[-1].split('\t')
                    self.assertEqual((line[1], line[2], line[3]), (SESSION[:8], 'deny-error', tool))
                    self.assertEqual(line[5], os.path.realpath(self.project))
        self.assertIn('Spend 12 dollars?', self.log())
        self.assertIn('Spend 12 dollars?', self.log('errors.log'))

    def test_what_is_not_a_question_passes_whatever_the_gate_does(self):
        for code in ('raise SystemExit(3)', 'pass'):
            self.double(code)
            for tool, args in NOT_QUESTIONS:
                self.assertEqual(self.run_raw(self.event(tool, args)), '', tool)
            for text in ('', 'not json', '[1]', '"PreToolUse"', '{"hook_event_name": "PreToolUse"}',
                         '{"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion"',
                         json.dumps({'hook_event_name': 'Stop', 'session_id': 's', 'last_assistant_message': '¿Sigo?'})):
                self.assertEqual(self.run_raw(text), '', text)
        self.assertEqual(self.log(), '')

    def test_strange_questions_are_still_questions(self):
        self.double('pass')
        for args in (None, [], 'x', {}, {'questions': 'x'}, {'questions': [None, {'question': None}]}):
            self.assertTrue(self.run_raw(self.event(ASK, args)), args)

    def test_a_control_switched_off_is_silent(self):
        self.double('raise SystemExit(3)')
        self.assertEqual(self.run_raw(self.event(*QUESTIONS[0]), ASK_GATE='off'), '')
        open(os.path.join(self.gate, 'disabled'), 'w').close()
        self.assertEqual(self.run_raw(self.event(*QUESTIONS[0])), '')

    def test_a_log_that_cannot_be_written_does_not_open_it(self):
        self.double('pass')
        blocked = os.path.join(self.tmp, 'a-file')
        open(blocked, 'w').close()
        self.assertTrue(self.run_raw(self.event(*QUESTIONS[0]), ASK_GATE_DIR=os.path.join(blocked, 'gate')))

    def test_without_the_supervision_installed_it_is_silent(self):
        self.assertEqual(self.run_raw(self.event(*QUESTIONS[0])), '')

    def test_the_answer_of_the_gate_goes_through_and_the_second_control_still_runs(self):
        self.double("print('{\"a\": 1}')")
        self.assertEqual(json.loads(self.run_raw(self.event(*QUESTIONS[0]))), {'a': 1})
        self.double(RECEIPT)
        self.double("print('{\"b\": 2}')", 'handoff-guard')
        self.assertEqual(json.loads(self.run_raw(self.event(*QUESTIONS[0]))), {'b': 2})
        self.double('import time; time.sleep(30)')
        self.double('import time; time.sleep(30)', 'handoff-guard')
        self.reason(self.run_raw(self.event(*QUESTIONS[0]), SUPERVISOR_STOP_GATE_TIMEOUT='1'))
        self.assertLess(self.took, 2)       # one limit, not two


class RealGateTest(WrapperBase):
    def setUp(self):
        super().setUp()
        for name in ('supervisor-lock', 'handoff-guard', 'ask-queue', 'lib'):
            os.symlink(REPO_ROOT / 'global/scripts' / name, os.path.join(self.scripts, name))
        self.env.pop('SUPERVISOR_LOCK_BIN')
        self.env.pop('ASK_QUEUE_BIN')
        self.env['HANDOFF_GUARD_HOME'] = self.mkdir('guard')
        self.path = self.talk(self.typed('sigue', 1))

    def dialog(self, item_id=None, text='Which phone goes on the page?'):
        args = {'questions': [{'question': text + '\n\nMientras tanto: nada, porque todo está hecho.', 'options': []}]}
        if item_id:
            args['metadata'] = {'source': f'ask-queue:{item_id}'}
        return self.event(ASK, args, transcript_path=self.path)

    def test_admitted_opens_and_the_rest_does_not_however_often_it_is_repeated(self):
        self.assertEqual(self.run_raw(self.dialog(self.admitted())), '')
        for _ in range(3):
            self.assertIn('sin un motivo admitido', self.reason(self.run_raw(self.dialog())))

    def test_his_part_of_a_piece_of_work_opens_when_its_item_is_admitted(self):
        text = 'Saca tú la foto real y prueba con tu iPhone'      # what handoff-guard stops in a dialog without an item
        self.assertEqual(self.run_raw(self.dialog(self.admitted(question=text), text)), '')

    def test_a_gate_whose_code_is_broken_denies(self):
        lib = os.path.join(self.scripts, 'lib')
        os.unlink(lib)
        os.unlink(os.path.join(self.scripts, 'supervisor-lock'))
        shutil.copytree(REPO_ROOT / 'global/scripts/lib', lib)
        shutil.copy(REPO_ROOT / 'global/scripts/supervisor-lock', self.scripts)
        with open(os.path.join(lib, 'supervisor', 'question_hook.py'), 'a') as fh:
            fh.write('\nthis is not python\n')
        self.assertIn('Aplica la opción por defecto', self.reason(self.run_raw(self.dialog(self.admitted()))))

    def test_it_answers_well_inside_the_limit_of_the_application(self):
        good, times = self.admitted(), {}
        for name, text in (('admitted', self.dialog(good)), ('denied', self.dialog()),
                           ('recap only', self.event(WRAP_UP, {'recap': 'Done.'}))):
            runs = []
            for _ in range(5):
                self.run_raw(text)
                runs.append(self.took)
            times[name] = statistics.median(runs)
        print('seconds per call (median of 5):', {k: round(v, 2) for k, v in times.items()})
        self.assertLess(max(times.values()), 4)


if __name__ == '__main__':
    unittest.main()
