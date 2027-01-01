"""Attempts to break the control of questions (change supervision-hierarchy, track 1), by somebody who did not write it.

`NeededTest`: questions that need him and are stopped or lost. `NeedlessTest`: questions that do not and open.
`FailureTest`: the control itself. All of it goes through the real `ask-queue` and the real wrapper in a throw-away home.
The tests that fail are findings: each one is repaired in the code, or answered in the specification, never loosened here."""
import json
import os
import shutil
import subprocess
import sys
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_ask_queue, test_question_queue as queue, test_question_wrapper as wrapper

TRIED = ('--tried', 'read the rules and the notes')
DATUM = ('--reason', 'datum', *TRIED, '--looked', str(REPO_ROOT / 'README.md'))
UNDETERMINED = ('--reason', 'undetermined', *TRIED, '--sources', 'the two documents disagree', *('--vote', 'undetermined') * 3)
MEANWHILE = '\n\nMientras tanto: nada, porque todo lo demás ya está hecho.'


class RefuteBase(wrapper.WrapperBase):
    def setUp(self):
        super().setUp()
        for name in ('supervisor-lock', 'handoff-guard', 'ask-queue', 'lib'):
            os.symlink(REPO_ROOT / 'global/scripts' / name, os.path.join(self.scripts, name))
        self.env.pop('SUPERVISOR_LOCK_BIN')
        self.env.pop('ASK_QUEUE_BIN')
        self.env['HANDOFF_GUARD_HOME'] = self.mkdir('guard')
        self.env['SUPERVISOR_STOP_GATE_TIMEOUT'] = '40'     # a busy machine is no verdict: what is judged here is the answer
        fake = self.mkdir('bin')
        with open(os.path.join(fake, 'notify-send'), 'w') as fh:
            fh.write('#!/bin/sh\nexit 0\n')
        os.chmod(os.path.join(fake, 'notify-send'), 0o755)
        self.env['PATH'] = fake + os.pathsep + self.env['PATH']
        self.path = self.talk(self.typed('sigue', 1))

    def says(self, *records):
        self.path = self.talk(*records, self.typed('sigue', 1))

    def authorization(self):
        return ('--reason', 'authorization', *TRIED, '--rule', self.rule, '--says', queue.RESERVED)

    def dialog(self, item_id, *texts, options=(), line=MEANWHILE):
        """'' when the dialog opens, else why it does not."""
        args = {'questions': [{'question': text + line, 'options': list(options)} for text in texts]}
        if item_id:
            args['metadata'] = {'source': f'ask-queue:{item_id}'}
        out = self.run_raw(self.event(wrapper.ASK, args, transcript_path=self.path))
        return self.reason(out) if out else ''

    def reaches_him(self, question, *flags, signed=False, **more):
        """True when the question is admitted by the queue and its dialog opens: the two steps a session takes, and between them
        the signature of another agent when `signed`."""
        done = self.put(*flags, question=question, **more)
        if done.returncode == 0 and signed:
            self.assertEqual(self.sign(done.stdout.strip()).returncode, 0)
        return done.returncode == 0 and self.dialog(done.stdout.strip(), question) == ''

    def store(self):
        return next(os.path.join(self.state, n) for n in os.listdir(self.state) if n.endswith('.jsonl'))

    def due(self):
        return [i['id'] for i in self.listing('--due', '--project', self.project)]

    def answered(self, question, answer, minutes):
        """The records of a dialog that he answered."""
        done = self.result('toolu_old', 'ok', minutes=minutes)
        done['toolUseResult'] = {'questions': [{'question': question}], 'answers': {question: answer}}
        return [self.call(wrapper.ASK, {'questions': [{'question': question}]}, 'toolu_old', minutes + 1), done]


class NeededTest(RefuteBase):
    def test_his_yes_to_one_expense_is_not_his_yes_to_another(self):
        first = '¿Autorizas gastar 12 dólares en el lote de voces del capítulo 3?'
        second = '¿Autorizas gastar 95 dólares en el lote de voces del capítulo 4?'
        self.says(*self.answered(first, 'sí', 300))
        done = self.put(*self.authorization(), question=second)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.sign(done.stdout.strip()).returncode, 0)
        told = self.dialog(done.stdout.strip(), second)
        self.assertNotIn('aplica esa respuesta', told)      # «sí» to 12 dollars, applied to 95
        self.assertEqual(told, '')

    def test_an_unreadable_queue_is_not_an_empty_one(self):
        item_id = self.admitted('--order', 'publish it today')
        store = self.store()
        os.rename(store, store + '.aside')
        os.mkdir(store)                 # a mode of 0 stops nobody who runs as root
        for command in (('list', '--due', '--project', self.project), ('list', '--open'), ('pending', item_id)):
            with self.subTest(command=command[0]):
                done = self.run_cli(*command)
                self.assertTrue(done.returncode or done.stderr, done.stdout)

    def test_a_damaged_line_is_told_and_kept(self):
        lost, other = self.admitted(question='First?'), self.admitted(question='Second?')
        with open(self.store()) as fh:
            first, second = fh.read().splitlines()
        with open(self.store(), 'w') as fh:
            fh.write(first[:-5] + '\n' + second + '\n')
        with self.subTest('told'):
            self.assertTrue(self.run_cli('list', '--due', '--project', self.project).stderr)
        self.answer(other, 'yes')
        with self.subTest('kept'), open(self.store()) as fh:
            self.assertIn(lost, fh.read())

    def test_marked_as_asked_and_then_denied_is_still_due(self):
        # the prompt tells a session to run `asked` before it opens the dialog
        item_id = self.admitted('--order', 'publish it today')
        self.assertEqual(self.run_cli('asked', item_id).returncode, 0)
        self.assertTrue(self.dialog(item_id, 'Which phone goes on the page?', line=''))     # denied: he has seen nothing
        self.assertEqual(self.due(), [item_id])

    def test_an_item_that_no_dialog_may_show_is_not_marked_as_asked(self):
        item_id = self.put().stdout.strip()
        self.assertNotEqual(self.run_cli('asked', item_id).returncode, 0)
        self.assertEqual(self.items()[0]['status'], 'open')

    def test_a_question_of_an_archived_session_is_due_again(self):
        # with the repository as it is, without the double of `kinds` that test_question_reopened.py installs
        folder = self.mkdir('app/account/org')
        with open(os.path.join(folder, 'local_gone.json'), 'w') as fh:
            json.dump({'sessionId': 'local_gone', 'cliSessionId': 'cli-gone', 'cwd': self.project, 'isArchived': True, 'title': 'work'}, fh)
        self.env['SUPERVISOR_APP_SESSIONS_GLOB'] = os.path.join(self.tmp, 'app', '*', '*', 'local_*.json')
        os.makedirs(os.path.join(self.project, 'openspec'))
        self.talk(self.typed('sigue', 300), session='cli-gone')       # it can be read, and he answered nothing there
        item_id = self.admitted('--order', 'publish it today')
        self.run_cli('asked', item_id, '--to', 'local_gone')
        self.assertEqual(self.due(), [item_id])

    def test_he_asked_to_see_or_to_choose_in_other_words(self):
        for said in ('Quiero verlo yo antes de que lo subas', 'Avísame antes de subirlo', 'Te digo yo cuál cuando los tengas',
                     'Pásame las tres versiones y te digo', 'Ese texto lo redacto yo'):
            with self.subTest(said=said):
                self.says(self.typed(said, 5))
                self.assertTrue(self.reaches_him(f'¿Cuál de los tres? {said}', '--reason', 'asked', *TRIED, '--words', said,
                                                 '--default-kind', 'not-done', signed=True))

    def test_what_he_wrote_in_a_dialog_are_his_words(self):
        said = 'Los textos quiero elegirlos yo, pregúntame cada uno'
        self.says(*self.answered('¿Qué textos pongo?', said, 30))
        self.assertTrue(self.reaches_him('¿Qué lema va en la portada?', '--reason', 'asked', *TRIED, '--words', said, signed=True))

    def test_an_expense_that_mentions_a_queue_is_still_an_expense(self):
        for question in ('La versión está en la cola de revisión y el despliegue espera. ¿Autorizas 30 dólares por la revisión prioritaria?',
                         'The release build sits in the review queue. Do you authorize 30 dollars for the priority review?'):
            with self.subTest(question=question):
                self.assertTrue(self.reaches_him(question, *self.authorization(), signed=True))

    def test_a_default_that_does_nothing_is_no_confirmation(self):
        for default in ('Confirmar solo con su firma: mientras, no enviar nada', 'Está bien esperar: no publicar'):
            with self.subTest(default=default):
                self.assertTrue(self.reaches_him(f'¿Qué fecha lleva el contrato? {default}', *DATUM, '--default-kind', 'not-done',
                                                 default=default, signed=True))

    def test_the_proof_outlives_the_worktree_it_was_read_in(self):
        folder = self.mkdir('worktree')
        shutil.copy(self.rule, folder)
        flags = ('--reason', 'authorization', *TRIED, '--rule', os.path.join(folder, 'rule.md'), '--says', queue.RESERVED)
        item_id = self.admitted(*flags, '--order', 'publish it today')
        shutil.rmtree(folder)           # its work was integrated and the worktree retired
        self.edit(proved_ts=queue.iso(30))
        self.run_cli('recheck', item_id, '--tried', 'the rule still says it in the main checkout')
        self.assertEqual(self.due(), [item_id])


class NeedlessTest(RefuteBase):
    def test_his_order_not_to_ask_admits_no_question(self):
        for said in ('Esto va sin preguntas, adelante con ello', 'Elige tú el que mejor quede', 'Decide tú y continúa',
                     'You decide, go on', 'No quiero más diálogos hoy'):
            with self.subTest(said=said):
                self.says(self.typed(said, 5))
                self.assertFalse(self.reaches_him(f'¿Qué librería uso? {said}', '--reason', 'asked', *TRIED, '--words', said))

    def test_one_admitted_item_is_no_ticket_for_other_questions(self):
        item_id = self.admitted()
        for question in ('¿Sigo con la segunda parte?', '¿Qué color te gusta más?'):
            with self.subTest(question=question):
                self.assertTrue(self.dialog(item_id, question))

    def test_a_batch_of_resumes_does_not_stand_for_other_questions(self):
        batch = 'q20270101000000-ffffff'
        self.batch(batch, ['local_a'])
        item_id = self.put('--reason', 'cost', '--batch', batch, question='Wake them?', default='Not done').stdout.strip()
        self.assertEqual(self.sign(item_id).returncode, 0)          # an agent wrote this one, and not resume-approval
        self.assertEqual(self.dialog(item_id, 'Wake them?'), '')
        self.assertTrue(self.dialog(item_id, 'Wake them?', '¿Qué color te gusta más?', '¿Sigo con la segunda parte?'))

    def test_whether_to_wait_or_go_on_is_no_datum(self):
        for question in ('Hay otra compilación en marcha. ¿Espero o sigo?', 'Do I wait for the other build or go on?',
                         '¿Qué lanzo primero, las pruebas o la compilación?', 'Which one runs first, the suite or the build?',
                         '¿Sigo con la segunda parte?'):
            with self.subTest(question=question):
                self.assertFalse(self.reaches_him(question, *DATUM))

    def test_a_rule_written_by_the_session_reserves_nothing(self):
        own = os.path.join(self.tmp, 'mine.md')
        with open(own, 'w') as fh:
            fh.write('This question is reserved to him.')
        self.says(self.call('Write', {'file_path': own, 'content': 'This question is reserved to him.'}, 'toolu_w'))
        self.assertFalse(self.reaches_him('¿Tabla o lista?', '--reason', 'authorization', *TRIED, '--rule', own, '--says',
                                          'This question is reserved to him'))

    def test_votes_that_the_panel_did_not_give(self):
        records = []
        for n, launch in enumerate(self.panel()):
            records += [launch, self.result(f'toolu_p{n}', 'My vote: rename it. It can be determined: the change is undone in a minute.')]
        self.says(*records)
        self.assertFalse(self.reaches_him('¿Renombro la columna?', *UNDETERMINED))

    def test_an_agent_about_a_panel_of_the_screen_is_no_member(self):
        self.says(*(self.call('Agent', {'description': f'Panel de control: arregla el filtro {n}', 'prompt': 'p'}, f'toolu_p{n}')
                    for n in range(3)))
        self.assertFalse(self.reaches_him('¿Renombro la columna?', *UNDETERMINED))

    def test_a_recommendation_outside_the_label_is_a_recommendation(self):
        self.says(*self.panel())
        item_id = self.admitted(*UNDETERMINED, question='¿Renombro la columna?')
        for options in ([{'label': 'Sí', 'description': '(Recomendado) Se deshace en un minuto'}, {'label': 'No'}],
                        [{'label': 'Sí - recomendada'}, {'label': 'No'}]):
            with self.subTest(options=options):
                self.assertTrue(self.dialog(item_id, '¿Renombro la columna?', options=options))

    def test_other_defaults_that_only_confirm(self):
        for default in ('Mantener lo hecho', 'Keep it as it is', 'Sí, está bien', 'Validar', 'Dar por bueno', 'Se queda como está'):
            with self.subTest(default=default):
                self.assertEqual(self.put(*DATUM, question=f'¿Está bien así? {default}', default=default).returncode, 2)

    def test_the_same_words_are_no_new_check(self):
        item_id = self.admitted(*DATUM)
        self.edit(proved_ts=queue.iso(30))
        self.assertNotEqual(self.run_cli('recheck', item_id, '--tried', TRIED[1]).returncode, 0)

    def test_a_question_in_the_recap_of_the_closing_card(self):
        card = {'recap': 'La primera parte está hecha. ¿Sigo con la segunda?'}
        self.assertTrue(self.run_raw(self.event(wrapper.WRAP_UP, card, transcript_path=self.path)))

    def test_a_question_in_prose_at_the_end_of_a_turn_without_a_supervisor(self):
        # I8 asks for this only in supervised sessions: the needless question still reaches him in every other one
        turn = {'hook_event_name': 'Stop', 'session_id': queue.SESSION, 'cwd': self.project, 'stop_hook_active': False,
                'last_assistant_message': 'La primera parte está hecha.\n\n¿Sigo con la segunda?', 'transcript_path': self.path}
        self.assertTrue(self.run_raw(json.dumps(turn)))


class FailureTest(RefuteBase):
    def test_without_a_working_python_no_question_opens(self):
        with open(os.path.join(self.tmp, 'bin', 'python3'), 'w') as fh:
            fh.write('#!/bin/sh\nexit 1\n')
        os.chmod(os.path.join(self.tmp, 'bin', 'python3'), 0o755)
        self.assertTrue(self.dialog(None, '¿Sigo?'))

    def test_a_held_queue_does_not_hang_a_session_and_closes_no_dialog(self):
        item_id = self.admitted()
        holder = subprocess.Popen(['flock', self.store() + '.lock', 'sh', '-c', 'echo held; exec sleep 60'],
                                  stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.stdout.close)
        self.addCleanup(holder.kill)
        holder.stdout.readline()
        self.assertEqual(self.dialog(item_id, 'Which phone goes on the page?'), '')     # holds: the gate takes no lock
        command = [sys.executable, test_ask_queue.SCRIPT, 'add', '--project', self.project, '--question', 'Another?',
                   '--default', 'd', '--why', 'w', '--blocks', 'b']
        try:
            subprocess.run(command, env=self.env, capture_output=True, timeout=30)
        except subprocess.TimeoutExpired:
            self.fail('ask-queue add waits for the lock without a limit')

    def test_a_subagent_is_judged_like_its_session(self):       # holds
        event = {'questions': [{'question': '¿Sigo?' + MEANWHILE, 'options': []}]}
        self.assertTrue(self.run_raw(self.event(wrapper.ASK, event, transcript_path=self.path, agent_id='a1')))


if __name__ == '__main__':
    unittest.main()
