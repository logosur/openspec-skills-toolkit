"""A question to the developer, judged by the real command and the real hook as separate processes (change
supervision-hierarchy: I2, I5, I8, I11 and `questions-session-top-level`).

`CaseSetTest` takes the collected case set through `ask-queue add` and `supervisor-lock hook`; `KindsTest` asks the same from
every kind of session, over real locks. Everything lives in a throw-away home."""
import json
import os
import subprocess
import sys
import time
import unittest

from scripts.toolkit.tests.pieces import test_ask_queue, test_interruptions as cases
from scripts.toolkit.tests.pieces.test_ask_gate_dialog_presence import ASK, WRAP_UP, DialogPresenceBase
from scripts.toolkit.tests.pieces.test_question_queue import SESSION, QuestionBase

OFFER, PLAN = 'mcp__ccd_session__start_session', 'ExitPlanMode'
MEANWHILE = '\n\nMientras tanto: nada, porque todo lo demás ya está hecho.'


def verdict(done):
    """('allow', '') or ('deny', text) of a finished hook run."""
    out = done.stdout.strip()
    return ('deny', json.loads(out)['hookSpecificOutput']['permissionDecisionReason']) if out else ('allow', '')


class CaseSetTest(QuestionBase):
    def setUp(self):
        super().setUp()
        self.gate = self.mkdir('gate')
        self.env.update(ASK_GATE_DIR=self.gate, ASK_GATE_XPROJECT_LOG=os.path.join(self.tmp, 'none.log'))
        with open(self.rule, 'w') as fh:
            fh.write(cases.RULE)

    def flags(self, fields):
        found = []
        for name, value in fields.items():
            if name == 'rule':
                found += ['--rule', self.rule, '--says', value['says']]
            elif name == 'votes':
                found += [part for vote in value for part in ('--vote', vote)]
            elif name == 'options':
                found += [part for one in value for part in ('--option', one)]
            elif name == 'looked':
                found += ['--looked', self.rule]
            elif name == 'default_kind':
                found += ['--default-kind', value]
            elif name != 'default':
                found += ['--' + name, value]
        return found

    def conversation(self, case):
        self.talk(*(self.typed(text) for text in cases.TYPED), *([] if case.get('proof') == 'no panel' else self.panel()),
                  self.call('SendMessage', {'to': 'x'}, 'toolu_s'), self.result('toolu_s', cases.DENIED[0], True),
                  self.typed('sigue', minutes=1))

    def hook(self, case, item_id, call='toolu_1'):
        event = cases.question(case, item_id)
        if event['tool_name'] == ASK:
            event['tool_input']['questions'][0]['question'] += MEANWHILE
        payload = {'hook_event_name': 'PreToolUse', 'session_id': SESSION, 'cwd': self.project, 'tool_use_id': call,
                   'transcript_path': os.path.join(self.transcripts, 'any', SESSION + '.jsonl'), **event}
        done = subprocess.run([sys.executable, test_ask_queue.LOCK_SCRIPT, 'hook'], input=json.dumps(payload), text=True,
                              capture_output=True, env=self.env)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return verdict(done)

    def run_case(self, case):
        """('allow' | 'deny', why) of a case by the two processes the real one goes through."""
        for folder in (self.state, self.resumes):
            for name in os.listdir(folder) if os.path.isdir(folder) else ():
                os.remove(os.path.join(folder, name))
        self.env.pop('PROJECT_PAUSE_BIN', None)
        self.conversation(case)
        item_id = None
        if case['reason']:
            item_id = self.stored(case)
            if not item_id:
                return 'deny', 'not admitted by the queue'
        if case.get('shown_before'):
            self.assertEqual(self.hook(case, item_id, 'toolu_0')[0], 'allow')
        if case['kind'] == 'failure':
            name = next(n for n in os.listdir(self.state) if n.endswith('.jsonl'))
            os.remove(os.path.join(self.state, name))
            os.mkdir(os.path.join(self.state, name))
            try:
                return self.hook(case, item_id)
            finally:
                os.rmdir(os.path.join(self.state, name))
        return self.hook(case, item_id)

    def stored(self, case):
        fields = cases.proof(case)
        if case['reason'] == 'cost':
            self.batch(fields['batch'], ['local_a'])
            if 'sleeps' in (case.get('setup') or ''):       # a paused project, the state of today that is nearest to it
                with open(os.path.join(self.resumes, 'pending.json'), 'w') as fh:
                    json.dump({'local_a': {'target': 'local_a', 'cwd': self.project}}, fh)
                self.env['PROJECT_PAUSE_BIN'] = os.path.join(self.tmp, 'project-pause')
                with open(self.env['PROJECT_PAUSE_BIN'], 'w') as fh:
                    fh.write('def paused_marker(path):\n    return {"checkout": path}\n')
            if 'approved' in (case.get('setup') or ''):
                with open(os.path.join(self.resumes, 'approvals.json'), 'w') as fh:
                    json.dump([{'target': 'local_a', 'decision': 'approve', 'at': time.time(), 'spent_at': None,
                                'expires': time.time() + 3600}], fh)
        if case.get('first_missing'):
            done = self.put(*self.flags(cases.proof(case, case['first_missing'])), question=case['text'],
                            default=fields['default'])
            self.assertEqual(done.returncode, 2, case['id'])
            self.assertIn('--' + case['first_missing'], done.stderr, case['id'])
        done = self.put(*self.flags(fields), question=case['text'], default=fields['default'])
        if done.returncode == 0 and 'nobody signed it' in done.stderr and case['id'] not in cases.NOT_SIGNED:
            more = ('--not-enough', 'only he knows whether it is the good one') if case.get('recommended') else ()
            self.assertEqual(self.sign(done.stdout.strip(), *more).returncode, 0, case['id'])
        return done.stdout.strip() if done.returncode == 0 else None

    def test_every_case_through_the_command_and_the_hook(self):
        wrong = []
        for case in cases.CASES:
            want = 'allow' if case['id'] in cases.SECOND_DELIVERY else case['want']
            got, why = self.run_case(case)
            if got != want:
                wrong.append((case['id'], want, got, why[:300]))
        self.assertEqual(wrong, [])

    def test_a_denied_question_and_its_error_are_in_the_log(self):
        case = next(c for c in cases.CASES if c['kind'] == 'failure')
        got, why = self.run_case(case)
        self.assertEqual(got, 'deny')
        self.assertIn('Aplica la opción por defecto', why)
        with open(os.path.join(self.gate, 'decisions.log')) as fh:
            line = fh.read().splitlines()[-1].split('\t')
        self.assertEqual(line[2], 'deny-error')
        self.assertIn(case['text'][:40], line[4])
        self.assertEqual(line[5], os.path.realpath(self.project))
        with open(os.path.join(self.gate, 'errors.log')) as fh:
            self.assertIn(case['text'][:40], fh.read())


class KindsTest(DialogPresenceBase):
    """The same question from each kind of session. `who` prepares it and gives its id and whether he is present there."""
    KINDS = ('free', 'supervised', 'owner', 'questions')

    def setUp(self):
        super().setUp()
        self.env.update(SUPERVISOR_NOTIFY='', DBUS_SESSION_BUS_ADDRESS='unix:path=/nonexistent')

    def session(self, kind, **lineage):
        if kind != 'free' and not getattr(self, 'locked', False):
            self.supervise()
            self.locked = True
        if kind == 'questions' and not getattr(self, 'asker', False):
            self.record('local_ask', 'Preguntas de la supervisión de proj', cliSessionId='cli-ask', isArchived=False,
                        cwd=self.repo_dir, **lineage)
            self.asker = True
        return {'free': 'cli-free', 'supervised': 'cli-work', 'owner': 'cli-sup', 'questions': 'cli-ask'}[kind]

    def input(self, tool, item_id=None, text='Which phone goes on the page?', **more):
        if tool == WRAP_UP:
            return {'recap': 'r', 'ask': text + (f' [{item_id}]' if item_id else ''), **more}
        source = {'metadata': {'source': f'ask-queue:{item_id}' if item_id else 'x'}}
        return {'questions': [{'question': text + MEANWHILE, 'options': [{'label': 'd'}, {'label': 'Preguntarme más tarde'}]}],
                **source, **more}

    def put(self, kind, tool=ASK, item_id=None, minutes=1, **more):
        out = self.ask([self.typed(minutes)] + self.busy(), session=self.session(kind), tool=tool,
                       tool_input=self.input(tool, item_id, **more))
        return out and out['permissionDecisionReason']

    def test_no_kind_of_session_opens_one_without_a_reason_even_if_he_is_there(self):
        for kind in self.KINDS:
            for tool in (ASK, WRAP_UP):
                with self.subTest(kind=kind, tool=tool):
                    if tool == WRAP_UP:
                        # not through `ask`, which gives an admitted item to a card that has none
                        told = self.raw(kind, {'recap': 'r', 'actions': [{'label': 'Go on', 'prompt': 'go on'}]})
                    else:
                        told = self.put(kind, tool)
                    self.assertIn('Pregunta sin un motivo admitido', told)
                    self.assertIn('ask-queue decide', told)
                    self.assertIn('ask-queue add', told)
                    self.assertEqual(self.last_decision()[2], 'deny-unnamed')
                    self.assertEqual(len(self.last_decision()), 5)

    def raw(self, kind, tool_input, tool=WRAP_UP, records=None, **more):
        payload = {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'session_id': self.session(kind), 'cwd': self.repo_dir,
                   'transcript_path': self.transcript(records or [self.typed(1)]), 'tool_input': tool_input, **more}
        done = self.run_cli('hook', stdin=json.dumps(payload))
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return verdict(done)[1]

    def test_the_identical_retry_is_denied_again(self):
        for kind in ('free', 'questions'):
            first, second = self.put(kind), self.put(kind)
            self.assertTrue(first)
            self.assertEqual(first, second)

    def test_presence_decides_only_the_place(self):
        wanted = {          # (reason, he is there): where it opens
            ('datum', True): {'free', 'questions'}, ('datum', False): {'questions'},
            ('asked', True): set(self.KINDS), ('asked', False): {'questions'},
        }
        for (reason, present), places in wanted.items():
            for kind in self.KINDS:
                with self.subTest(reason=reason, present=present, kind=kind):
                    item_id = self.stored(f'Which phone goes on the page {kind} {reason} {present}?', reason)
                    told = self.put(kind, item_id=item_id, minutes=1 if present else 200,
                                    text=f'Which phone goes on the page {kind} {reason} {present}?')
                    self.assertEqual(not told, kind in places, told)
                    if not (told and kind == 'owner'):      # the line of a denied supervisor is of the hook itself
                        self.assertIn(f'{reason} {item_id}', self.last_decision()[4])
                    if told:
                        self.assertNotIn('sin un motivo', told)

    def test_his_yes_to_what_he_ordered_here_opens_here_for_the_whole_window(self):
        for kind, mine in (('supervised', True), ('owner', True), ('supervised', False)):
            with self.subTest(kind=kind, mine=mine):
                item_id = self.stored(f'Send the message {kind} {mine}?', 'authorization', denied='he confirms it in a dialog',
                                      session=self.session(kind) if mine else 'cli-other')
                told = self.put(kind, item_id=item_id, minutes=15, text=f'Send the message {kind} {mine}?')
                self.assertEqual(not told, mine, told)

    def test_an_admitted_dialog_still_needs_the_line_of_what_goes_on(self):
        item_id = self.stored('Which phone goes on the page?', 'datum')
        out = self.ask([self.typed(1)], tool_input={'questions': [{'question': 'Which phone goes on the page?', 'options': []}],
                                                    'metadata': {'source': f'ask-queue:{item_id}'}})
        self.assertIn('Mientras tanto', out['permissionDecisionReason'])

    def test_a_closing_card_is_shown_once(self):
        item_id = self.stored('Have you signed in already?', 'authorization')
        card = {'recap': 'r', 'ask': f'Have you signed in already? [{item_id}]'}
        self.assertEqual(self.raw('free', card, tool_use_id='toolu_1', records=[self.typed(200)]), '')
        self.assertEqual(self.raw('free', card, tool_use_id='toolu_1'), '')     # the same call, judged twice
        told = self.raw('free', {**card, 'recap': 'with other words'}, tool_use_id='toolu_2')
        self.assertIn('termina el turno solo con el resumen', told)
        self.assertEqual(self.last_decision()[2], 'deny-card-repeated')

    def test_a_card_without_a_question_prints_nothing(self):
        for kind in self.KINDS:
            self.assertEqual(self.raw(kind, {'recap': 'All done.'}), '', kind)

    def test_offers_are_denied_to_all(self):
        for kind in self.KINDS:
            told = self.raw(kind, {'initiation': 'offer', 'prompt': 'p'}, OFFER)
            self.assertIn('user_asked', told, kind)
            self.assertEqual(self.raw(kind, {'initiation': 'user_asked', 'prompt': 'p'}, OFFER), '', kind)

    def test_a_plan_waits_for_him_only_if_he_chose_plan_mode(self):
        def turn(mode):
            return {**self.typed(1), 'permissionMode': mode}
        enter = self.call_record('EnterPlanMode')
        for kind in self.KINDS:
            for records, mode, opens in (([turn('default')], 'default', False), ([turn('plan')], 'plan', True),
                                         ([turn('default'), enter], 'plan', False), ([turn('default')], 'plan', True),
                                         ([turn('default')], None, False)):
                with self.subTest(kind=kind, mode=mode, records=len(records)):
                    told = self.raw(kind, {'plan': 'p'}, PLAN, records, **({'permission_mode': mode} if mode else {}))
                    self.assertEqual(not told, opens, told)
                    self.assertEqual(self.last_decision()[2], 'allow-plan' if opens else
                                     'owner-deny' if kind == 'owner' else 'deny-plan')

    def call_record(self, name):
        return self.tool(0.5, name, 'toolu_e')

    def test_a_question_in_prose_of_a_supervised_session_is_held_once_also_when_he_is_there(self):
        session = self.session('supervised')
        for active in (False, True):
            payload = {'hook_event_name': 'Stop', 'session_id': session, 'cwd': self.repo_dir, 'stop_hook_active': active,
                       'last_assistant_message': 'Hecho.\n\n¿Sigo con la segunda parte?',
                       'transcript_path': self.transcript([self.typed(1)])}
            done = self.run_cli('hook', stdin=json.dumps(payload))
            self.assertEqual('la lectura que tomas' in done.stdout, not active, done.stdout)

    def test_a_question_in_prose_of_a_supervised_session_ends_only_on_his_last_words_asking_to_be_asked(self):
        said = 'Hecho.\n\n¿Sigo con la segunda parte?'
        self.stored('¿Sigo con la segunda parte?', 'datum')
        his, other = self.typed(5, 'pregúntame antes de seguir'), self.typed(1, 'mira también el pie')
        agent = {**self.typed(1, 'pregúntame antes de seguir'), 'origin': {'kind': 'peer'}}
        for name, records, held in (('his last words', [his], False), ('an agent wrote after him', [his, {**other, 'origin': {'kind': 'peer'}}], False),
                                    ('nothing asked, an admitted item', [other], True), ('he said something else since', [his, other], True),
                                    ('another agent asks for it', [self.typed(5, 'sigue'), agent], True),
                                    ('he left', [self.typed(200, 'pregúntame antes de seguir')], True)):
            with self.subTest(name):
                done = self.run_cli('hook', stdin=json.dumps({
                    'hook_event_name': 'Stop', 'session_id': self.session('supervised'), 'cwd': self.repo_dir, 'stop_hook_active': False,
                    'last_assistant_message': said, 'transcript_path': self.transcript(records)}))
                self.assertEqual('la lectura que tomas' in done.stdout, held, done.stdout)

    def test_the_questions_session_is_told_to_detach_once_and_still_needs_a_reason(self):
        self.session('questions', spawnedFrom={'sessionId': 'local_sup'})
        good = self.stored('Which phone goes on the page?', 'datum')
        self.assertIn('sin un motivo', self.put('questions'))
        told = self.put('questions', item_id=good)
        self.assertEqual(self.last_decision()[2], 'deny-mailbox-attached')
        self.assertNotIn('sin un motivo', told)
        self.assertIsNone(self.put('questions', item_id=good))
        self.assertIn('sin un motivo', self.put('questions'))
        self.assertIn('sin un motivo', self.put('questions'))

    def test_two_at_once_get_their_own_verdict(self):
        good = self.stored('Which phone goes on the page?', 'datum')
        runs = []
        for item_id in (good, None, good, None):
            payload = {'hook_event_name': 'PreToolUse', 'tool_name': ASK, 'session_id': 'cli-free', 'cwd': self.repo_dir,
                       'transcript_path': self.transcript([self.typed(1)]), 'tool_input': self.input(ASK, item_id)}
            run = subprocess.Popen([sys.executable, test_ask_queue.LOCK_SCRIPT, 'hook'], stdin=subprocess.PIPE, text=True,
                                   stdout=subprocess.PIPE, env=self.env)
            runs.append((run, json.dumps(payload)))
        for run, text in runs:
            run.stdin.write(text)
            run.stdin.close()
        outs = [(run.stdout.read(), run.wait(60), run.stdout.close())[0] for run, _ in runs]
        self.assertEqual([bool(o) for o in outs], [False, True, False, True])
        self.assertEqual(sorted(d[2] for d in self.decisions()), ['allow-fresh'] * 2 + ['deny-unnamed'] * 2)

    def test_off_is_off(self):
        out = self.ask([self.typed(200)], env={'ASK_GATE': 'off'}, tool_input=self.input(ASK))
        self.assertIsNone(out)


if __name__ == '__main__':
    unittest.main()
