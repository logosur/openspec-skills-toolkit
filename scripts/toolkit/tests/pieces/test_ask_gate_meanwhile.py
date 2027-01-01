"""A dialog says what goes on while it waits (`supervisor/meanwhile.py`, change unattended-never-blocks).

The developer is present in every case here, so the gate would allow the question: what is under test is the last check.
Driven through `supervisor-lock hook` like test_ask_gate_dialog_presence, whose transcript builders it reuses."""
import json
import os
import time

from scripts.toolkit.tests.pieces.test_ask_gate_dialog_presence import DialogPresenceBase

WORK = 'Mientras tanto: sigue la implementación en un subagente.'
NOTHING = 'Mientras tanto: nada, porque todo lo demás ya está hecho.'


def dialog(line='', question='¿Envío el mensaje a la otra sesión?', more=()):
    text = question + ('\n\n' + line if line else '')
    return {'questions': [{'question': text, 'header': 'h', 'options': []}] + [{'question': q} for q in more]}


class MeanwhileBase(DialogPresenceBase):
    def call(self, mins, name, tid, **args):
        rec = self.tool(mins, name, tid)
        rec['message']['content'][0]['input'] = args
        return rec

    def answer(self, mins, tid, text='ok', error=False):
        rec = self.result(mins, tid, error)
        rec['message']['content'][0]['content'] = text
        return rec

    def ended(self, mins, tid, status='completed'):
        mark = f'<status>{status}</status>' if status else '<event>line</event>'
        return {'type': 'user', 'timestamp': self.stamp(mins), 'message': {
            'role': 'user', 'content': f'<task-notification><tool-use-id>{tid}</tool-use-id>{mark}</task-notification>'}}

    def agent(self, mins, tid='toolu_a1'):
        return [self.call(mins, 'Agent', tid, prompt='x'),
                self.answer(mins, tid, 'Async agent launched successfully.')]

    def asks(self, records, line='', **kw):
        return self.ask([self.typed(1.5)] + records + self.busy(), tool_input=dialog(line), **kw)

    def assertUndeclared(self, out):
        self.assertDenied(out)
        self.assertEqual(self.last_decision()[2], 'deny-undeclared')

    def assertUnlaunched(self, out):
        self.assertDenied(out)
        self.assertEqual(self.last_decision()[2], 'deny-unlaunched')


class DeclarationTest(MeanwhileBase):
    def test_a_dialog_without_the_line_is_denied_and_told_what_to_do(self):
        out = self.asks([])
        self.assertUndeclared(out)
        reason = out['permissionDecisionReason']
        for words in ('Mientras tanto:', 'segundo plano', 'desatencion-sin-preguntas.md', 'ask-queue'):
            self.assertIn(words, reason)
        self.assertNotIn('\n', reason)

    def test_it_is_denied_every_time_not_once(self):
        self.assertUndeclared(self.asks([]))
        self.assertUndeclared(self.asks([]))

    def test_a_line_that_says_nothing_is_no_line(self):
        for line in ('Mientras tanto:', 'Mientras tanto: …', 'Mientras tanto: sigo', 'Mientras tanto: nada',
                     'Mientras tanto: nada, claro', 'Mientras tanto espero tu respuesta aquí'):
            with self.subTest(line=line):
                self.assertUndeclared(self.asks(self.agent(1), line))

    def test_a_mention_inside_a_sentence_is_no_line(self):
        self.assertUndeclared(self.ask([self.typed(1.5)] + self.agent(1), tool_input=dialog(question='¿Azul? ' + WORK)))

    def test_the_line_may_come_first(self):
        self.assertIsNone(self.ask([self.typed(1.5)] + self.agent(1), tool_input=dialog(question=WORK + '\n\n¿Azul?')))

    def test_nothing_with_its_reason_passes(self):
        for line in (NOTHING, 'Meanwhile: nothing, because every open task needs the answer.',
                     '**Mientras tanto:** nada, porque no hay más trabajo.'):
            with self.subTest(line=line):
                self.assertIsNone(self.asks([], line))
                self.assertEqual(self.last_decision()[2], 'allow-fresh')

    def test_one_line_covers_a_dialog_with_several_questions(self):
        out = self.ask([self.typed(1)], tool_input=dialog(more=['¿Y el color?\n\n' + NOTHING]))
        self.assertIsNone(out)

    def test_only_a_question_with_text_is_judged(self):
        self.assertIsNone(self.ask([self.typed(1)]))
        self.assertIsNone(self.ask([self.typed(1)], tool='mcp__ccd_turn__wrap_up', tool_input={'recap': 'r', 'ask': '¿Voz?'}))

    def test_the_line_opens_nothing_while_he_is_away(self):
        self.assertDenied(self.ask([self.typed(60)] + self.busy(), tool_input=dialog(NOTHING)))
        self.assertEqual(self.last_decision()[2], 'deny-absent')

    def test_the_kill_switch_turns_it_off(self):
        self.assertIsNone(self.asks([], env={'ASK_GATE': 'off'}))

    def test_the_dialog_another_gate_asked_for_needs_it_too(self):
        # the case that started this: he orders a message to another project, that gate denies it, the dialog stops all
        with open(self.xlog, 'w') as fh:
            fh.write(time.strftime('%Y-%m-%d %H:%M:%S') + '\tcli-free\tdeny-dialog\tlocal_other\twhy\n')
        self.assertUndeclared(self.ask([self.typed(6)] + self.busy(), tool_input=dialog()))
        self.assertIsNone(self.ask([self.typed(6)] + self.agent(1) + self.busy(), tool_input=dialog(WORK)))
        self.assertEqual(self.last_decision()[2], 'allow-dialog')


class EvidenceTest(MeanwhileBase):
    def test_a_claim_with_nothing_launched_is_denied_once(self):
        self.assertUnlaunched(self.asks([], WORK))
        self.assertIsNone(self.asks([], WORK))

    def test_without_a_log_to_remember_it_the_claim_passes(self):
        os.mkdir(os.path.join(self.gate_dir, 'decisions.log'))      # a log that cannot be written
        self.assertIsNone(self.asks([], WORK))

    def test_what_counts_as_running(self):
        cases = {
            'agent': self.agent(1),
            'background command': [self.call(1, 'Bash', 'toolu_c', command='make x', run_in_background=True),
                                   self.answer(1, 'toolu_c', 'Command running in background with ID: b1.')],
            'command moved to the background': [self.call(1, 'Bash', 'toolu_c', command='make x'),
                                                self.answer(1, 'toolu_c', 'Command was moved to the background')],
            'detached job': [self.call(1, 'Bash', 'toolu_c', command='heavy-job run --detach --label x -- make'),
                             self.answer(1, 'toolu_c')],
            'another session': [self.call(1, 'mcp__ccd_session__start_session', 'toolu_c', prompt='x'),
                                self.answer(1, 'toolu_c', 'Started session')],
            'launched beside the question': [self.call(0.5, 'Agent', 'toolu_c', prompt='x', run_in_background=True)],
            'monitor that only notified an event': [self.call(1, 'Monitor', 'toolu_c'), self.answer(1, 'toolu_c'),
                                                    self.ended(0.9, 'toolu_c', status='')],
        }
        for name, records in cases.items():
            with self.subTest(name):
                self.assertIsNone(self.asks(records, WORK))

    def test_what_does_not(self):
        cases = {
            'finished': self.agent(1) + [self.ended(0.95, 'toolu_a1')],
            'refused by a hook': [self.call(1, 'SendMessage', 'toolu_s'), self.answer(1, 'toolu_s', 'denied', error=True)],
            'plain command': [self.call(1, 'Bash', 'toolu_c', command='ls'), self.answer(1, 'toolu_c')],
        }
        for name, records in cases.items():
            with self.subTest(name):
                log = os.path.join(self.gate_dir, 'decisions.log')
                if os.path.exists(log):
                    os.remove(log)          # the denial of the case before must not count as told
                self.assertUnlaunched(self.asks(records, WORK))

    def test_a_launch_of_hours_ago_proves_nothing(self):
        self.assertUnlaunched(self.ask(self.agent(200) + [self.tool(190, tid=f'toolu_{i}') for i in range(70)]
                                       + [self.typed(1)], tool_input=dialog(WORK)))

    def test_without_a_transcript_the_claim_stands(self):
        payload = {'hook_event_name': 'PreToolUse', 'tool_name': 'AskUserQuestion', 'session_id': 'cli-none',
                   'cwd': self.repo_dir, 'tool_input': self.admit('AskUserQuestion', dialog(WORK))}
        r = self.run_cli('hook', stdin=json.dumps(payload))
        self.assertEqual((r.returncode, r.stdout.strip()), (0, ''), r.stderr)


class RolesTest(MeanwhileBase):
    def test_a_supervised_session_needs_the_line_and_the_launch(self):
        self.supervise()
        self.assertUndeclared(self.asks([], session='cli-child'))
        self.assertUnlaunched(self.asks([], WORK, session='cli-child'))
        self.assertIsNone(self.asks(self.agent(1), WORK, session='cli-child'))
        self.assertEqual(self.last_decision()[2], 'allow-present-supervised')

    def test_the_supervisor_needs_only_the_line(self):
        self.supervise()
        self.assertUndeclared(self.asks([], session='cli-sup'))
        self.assertIsNone(self.asks([], WORK, session='cli-sup'))
        self.assertEqual(self.last_decision()[2], 'allow-present-owner')

    def test_the_kill_switch_frees_the_supervisor_too(self):
        self.supervise()
        away = [self.typed(60)] + self.busy()
        self.assertDenied(self.ask(away, session='cli-sup', tool_input=dialog()))
        self.assertIsNone(self.ask(away, session='cli-sup', tool_input=dialog(), env={'ASK_GATE': 'off'}))
        self.assertEqual(self.last_decision()[2], 'allow-off')

    def test_the_questions_session_needs_neither(self):
        self.supervise()
        with open(os.path.join(self.cli, 'cli-box.json'), 'w') as fh:
            json.dump({'sessionId': 'cli-box', 'hostSessionId': 'local_box', 'cwd': self.repo_dir, 'pid': 999999998,
                       'name': f'Preguntas de la supervisión de {os.path.basename(self.repo_dir)}'}, fh)
        self.assertIsNone(self.asks([], session='cli-box'))
        self.assertEqual(self.last_decision()[2], 'allow-mailbox')


class DuplicateTest(MeanwhileBase):
    def answered(self, question):
        records = self.dialog(30)
        records[0]['message']['content'][0]['input'] = {'questions': [{'question': question}]}
        return records

    def test_the_line_does_not_make_a_repeated_question_look_new(self):
        out = self.ask(self.answered('¿Pinto la portada de azul?') + [self.typed(1)],
                       tool_input=dialog(NOTHING, '¿Pinto la portada de azul?'))
        self.assertDenied(out)
        self.assertEqual(self.last_decision()[2], 'deny-duplicate')

    def test_a_repeated_question_with_the_line_first_is_caught(self):
        for asked in ('Mientras tanto:\n¿Pinto la portada de azul?', NOTHING + '\n¿Pinto la portada de azul?',
                      NOTHING + ' ¿Pinto la portada de azul?'):
            with self.subTest(asked):
                self.assertDenied(self.ask(self.answered(asked) + [self.typed(1)], tool_input=dialog(question=asked)))
                self.assertEqual(self.last_decision()[2], 'deny-duplicate')

    def test_the_words_inside_a_sentence_do_not_make_a_new_question_look_answered(self):
        text = '¿Qué hago con la portada? Mientras tanto: sigue la web. ¿La pinto de {} o la dejo como está ahora mismo?'
        out = self.ask(self.answered(text.format('un azul muy oscuro')) + [self.typed(1)],
                       tool_input=dialog(NOTHING, text.format('amarillo limón y con letras grandes')))
        self.assertIsNone(out)

    def test_a_line_wrapped_onto_others_is_left_out_whole(self):
        wrapped = ('Mientras tanto: sigue en segundo plano la revisión de los tests del módulo de pagos,\ny además la '
                   'documentación del cambio, la limpieza\nde los ficheros temporales y la subida de la rama.')
        records = self.answered('¿Azul?\n\n' + wrapped) + [self.typed(1.5)] + self.agent(1) + self.busy()
        self.assertIsNone(self.ask(records, tool_input=dialog(question='¿Precio?\n\n' + wrapped)))
        self.assertIsNone(self.ask(records, tool_input=dialog(question=wrapped + '\n\n¿Precio?')))
        self.assertDenied(self.ask(records, tool_input=dialog(question=wrapped + '\n\n¿Azul?')))
        self.assertEqual(self.last_decision()[2], 'deny-duplicate')

    def test_context_glued_under_the_line_belongs_to_the_question(self):
        wrapped = 'sigue la revisión de los tests del módulo de pagos,\ny la documentación del cambio, la limpieza y la subida.'
        contexts = ('Hay dos diseños: uno azul con foto grande y otro verde con lista.',
                    'Hay dos textos de bienvenida: el corto de siempre y uno que explica el precio.')
        for line in ('Mientras tanto: sigue la web', 'Mientras tanto: ' + wrapped):
            asked = [f'{line}\n{context}\n¿Cuál prefieres?' for context in contexts]
            records = self.answered(asked[0]) + [self.typed(1.5)] + self.agent(1) + self.busy()
            with self.subTest(line):
                self.assertIsNone(self.ask(records, tool_input=dialog(question=asked[1])))
                self.assertDenied(self.ask(records, tool_input=dialog(question=asked[0])))
                self.assertEqual(self.last_decision()[2], 'deny-duplicate')
                other = asked[0].replace(line, 'Mientras tanto: preparo la versión de prueba')
                self.assertDenied(self.ask(records, tool_input=dialog(question=other)))
                self.assertEqual(self.last_decision()[2], 'deny-duplicate')

    def test_the_context_counts_when_only_one_of_the_two_has_the_line(self):
        context = 'Hay dos diseños: uno azul con foto grande y otro verde con lista.\n¿Cuál prefieres?'
        records = self.answered(context) + [self.typed(1)]
        self.assertDenied(self.ask(records, tool_input=dialog(question=NOTHING + '\n' + context)))
        self.assertEqual(self.last_decision()[2], 'deny-duplicate')
        records = self.answered('¿Cuál prefieres?') + [self.typed(1)]
        self.assertIsNone(self.ask(records, tool_input=dialog(question=NOTHING + '\n' + context)))

    def test_the_same_line_does_not_make_two_questions_look_alike(self):
        self.assertIsNone(self.ask(self.answered('¿Azul?\n\n' + NOTHING) + [self.typed(1)], tool_input=dialog(NOTHING, '¿Rojo?')))


del DialogPresenceBase
