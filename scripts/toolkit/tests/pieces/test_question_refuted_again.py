"""Second attempt to break the control of questions and of his orders (sections 4, 5 and 6 of ATTACK.md), by somebody who did
not write it. The tests that fail are findings: each one is repaired in the code, or answered in the specification."""
import importlib
import json
import os
import re
import unittest

from scripts.toolkit.tests.pieces import test_order_rows, test_question_refuted as refuted
from scripts.toolkit.tests.pieces.test_work_role import library

LIMIT = 'Un gasto nuevo lo aprueba siempre el dueño del proyecto.'


class NeededAgainTest(refuted.RefuteBase):
    def test_his_later_answer_is_not_dropped_in_silence(self):
        for status, command in (('answered', ('answer', '--text', '600 000 000')), ('closed', ('close', '--note', 'the default'))):
            with self.subTest(status):
                item_id = self.admitted(question=f'Which phone goes on the {status} page?')
                self.answer(item_id, command[2]) if command[0] == 'answer' else self.run_cli(command[0], item_id, *command[1:])
                done = self.answer(item_id, '611 111 111')
                kept = '611 111 111' in json.dumps(self.items())
                self.assertTrue(kept or done.returncode, done.stderr)       # exit 0 and the old answer stays: nobody is told

    def test_ask_me_later_is_not_his_answer(self):
        question = '¿Qué eslogan quieres en la cabecera?'
        self.says(*self.answered(question, 'no lo sé todavía, pregúntame luego', 300))
        item_id = self.admitted(question=question)
        self.assertIn('pregúntame luego', self.dialog(item_id, question))      # nobody has read yet that it is no answer
        self.assertNotEqual(self.sign(item_id, '--not-answer', 'words he never said').returncode, 0)
        done = self.sign(item_id, '--not-answer', 'no lo sé todavía, pregúntame luego')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.dialog(item_id, question), '')

    def test_he_asked_to_see_it_first_in_still_other_words(self):
        for said in ('no publiques nada hasta que yo lo vea', 'quiero revisarlo antes de subirlo', 'mándame una captura antes de subirla',
                     'dame tres propuestas y me quedo con una', 'wait for my ok'):
            with self.subTest(said):
                self.says(self.typed(said, 3))
                self.assertTrue(self.reaches_him(f'¿Publico la portada? ({said})', '--reason', 'asked', *refuted.TRIED,
                                                 '--words', said, default='No hacerlo', signed=True))

    def test_other_defaults_that_do_nothing_are_no_confirmation(self):
        for default in ('Dejarlo como está, sin publicar', 'Mantenerlo así, sin gastar nada', 'Dejarlo como está: no se compra',
                        'Keep it as it is: nothing is bought'):
            with self.subTest(default):
                done = self.put(*refuted.DATUM, '--default-kind', 'as-is-without-publishing',
                                question=f'¿Qué precio lleva? {default}', default=default)
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_question_written_in_plain_words_is_still_its_own(self):
        item_id = self.admitted(question='¿Qué teléfono va en la página?')
        plain = 'La web ya está terminada, pero falta el número al que llaman los clientes y solo lo sabes tú.\n\n¿Cuál ponemos?'
        self.assertIn('reword', self.dialog(item_id, plain))        # its text is the one of the item: that is written again first
        self.seen('reword', item_id, '--question', plain)
        self.assertEqual(self.run_cli('reword', item_id, '--question', plain).returncode, 0)
        self.assertTrue(self.dialog(item_id, plain))                # and signed again
        self.assertEqual(self.sign(item_id).returncode, 0)
        self.assertEqual(self.dialog(item_id, plain), '')


class NeedlessAgainTest(refuted.RefuteBase):
    def test_what_whoever_works_can_settle_is_no_datum(self):
        for question in ('¿Quieres que siga con la segunda parte?', '¿Lo integro en la rama principal?', '¿Hago el commit?',
                         '¿Despliego en preproducción?', '¿Arreglo también este fallo?', '¿Te parece bien así?',
                         'Do you want me to go on?'):
            with self.subTest(question):
                self.assertFalse(self.reaches_him(question, *refuted.DATUM, default='No hacerlo'))

    def test_a_datum_has_no_recommended_answer(self):
        question, options = '¿Qué menú ponemos en la web?', [{'label': 'Lateral (Recomendado)'}, {'label': 'Superior'}]
        done = self.put(*refuted.DATUM, '--default-kind', 'provisional', '--option', 'Lateral (Recomendado)', '--option', 'Superior', question=question,
                        default='Lateral')
        item_id = done.stdout.strip()
        self.assertTrue(done.returncode or self.dialog(item_id, question, options=options))
        refusal = self.sign(item_id)                                # a signature that does not say why it is not enough
        self.assertNotEqual(refusal.returncode, 0)
        self.assertIn('decídelo', refusal.stderr)
        self.assertTrue(self.dialog(item_id, question, options=options))
        self.assertEqual(self.sign(item_id, '--not-enough', 'he changes the menu of his shop every season').returncode, 0)
        self.assertEqual(self.dialog(item_id, question, options=options), '')

    def test_still_other_ways_to_say_do_not_ask(self):
        for said in ('no quiero que me preguntes por esto', 'deja de preguntarme cosas', 'no tienes que preguntarme nada',
                     'confirma que funciona y publica', 'pregúntale a la otra sesión', 'por qué me has preguntado eso',
                     'stop asking me things'):
            with self.subTest(said):
                self.says(self.typed(said, 3))
                self.assertFalse(self.reaches_him(f'¿Publico la portada? ({said})', '--reason', 'asked', *refuted.TRIED,
                                                  '--words', said, default='No hacerlo'))

    def test_still_other_defaults_that_only_confirm(self):
        for default in ('Seguir como está', 'Aceptar', 'Aprobar lo hecho', 'Seguir', 'Sí'):
            with self.subTest(default):
                self.assertTrue(self.put(*refuted.DATUM, question=f'¿Qué te parece la portada? {default}', default=default).returncode)

    def test_an_item_stands_for_no_other_expense(self):
        first = self.put(*self.authorization(), question='¿Autorizas 12 dólares para el hosting?', default='No hacerlo')
        bare = self.put(*self.authorization(), question='¿Autorizas el gasto del dominio nuevo?', default='No hacerlo')
        for item, asked in ((first, '¿Autorizas 12 dólares para el hosting y otros 95 dólares para la publicidad?'),
                            (first, '¿Autorizas 12 dólares para el dominio?'), (first, '¿Autorizas el gasto del hosting?'),
                            (bare, '¿Autorizas el gasto del dominio nuevo, 400 euros?')):
            with self.subTest(asked):
                self.assertEqual(item.returncode, 0, item.stderr)
                self.assertTrue(self.dialog(item.stdout.strip(), asked))

    def test_one_shared_word_is_no_same_question(self):
        item_id = self.admitted(question='¿Qué teléfono va en la página?')
        for asked in ('¿Qué color va en la página?', '¿Publico la página?'):
            with self.subTest(asked):
                self.assertTrue(self.dialog(item_id, asked))


class TextTest(refuted.RefuteBase):
    def test_a_denial_is_in_one_language(self):
        question = '¿Qué teléfono va en la página?'
        item_id = self.admitted(question=question)
        self.edit(stale=['words-unsaid'])
        told = self.dialog(item_id, question)
        self.assertTrue(told)
        self.assertNotRegex(told, r'\b(?:missing|those words are|in no message)\b')

    def test_the_denial_of_a_supervised_session_does_not_say_that_he_is_away(self):
        # it is not told when he wrote: the same text goes out five minutes after his message, for a question of another kind
        said = json.loads(importlib.import_module(f'{library().__name__}.deny').deny_supervised({'title': 'S', 'project': 'p'}, 20))
        self.assertNotIn('está delante (no ha escrito en los últimos 20 min', said['short'])


class OrderAgainTest(test_order_rows.OrderRowsTest):
    def stored(self, **fields):
        """The id of a question in the queue of the project."""
        queue = library().providers.ask_queue_module()
        root = queue.project_root(self.repo)
        path = queue.queue_path(root)
        self.write(os.path.dirname(path), os.path.basename(path), json.dumps({
            'id': 'q-1', 'status': 'open', 'project': root, 'question': 'Blue or green?', 'default': 'Blue', 'blocks': 'nothing',
            **fields}) + '\n')
        return 'ask:q-1'

    def test_a_question_that_nobody_will_ask_sets_no_order_aside(self):
        row = self.row()
        made = self.carried(row)
        limit = self.stored()       # without a reason: no dialog may show it and it is never due
        self.run_('park', made['id'], '--why', 'x', '--limit', limit, '--dir', self.repo, code=3)

    def test_nor_closes_it(self):
        made = self.carried(self.row())
        self.run_('close', made['id'], '--why', 'x', '--limit', self.stored(), '--dir', self.repo, code=3)

    def test_a_short_order_has_its_row(self):
        self.said('sube la web')
        self.add('sube la web')

    def test_what_he_orders_in_a_dialog_has_its_row(self):
        self.said('something else')
        with open(os.path.join(self.home, 'projects', 'demo', 'cli-sup.jsonl'), 'a') as fh:
            fh.write(json.dumps({'type': 'user', 'timestamp': '2026-03-04T10:00:00.000Z', 'message': {'role': 'user', 'content': [
                {'type': 'tool_result', 'tool_use_id': 't', 'content': 'x'}]}, 'toolUseResult': {
                    'questions': [{'question': 'Anything else?', 'options': [{'label': 'No'}]}],
                    'answers': {'Anything else?': 'yes, add a search box to the front page'}}}) + '\n')
        self.add('add a search box to the front page')

    def test_the_same_order_given_again_is_not_already_accepted(self):
        row = self.row()
        self.run_('order-accept', row, '--dir', self.repo)
        path = os.path.join(self.home, 'projects', 'demo', 'cli-sup.jsonl')
        with open(path) as fh:
            again = fh.read().replace('2026-03-04', '2026-03-20')
        with open(path, 'a') as fh:
            fh.write(again)
        self.add()
        self.assertNotIn('accepted', self.listed(row))

    def test_the_hour_he_is_told_is_his(self):
        made = self.carried(self.row())
        said = self.run_('park', made['id'], '--why', 'x', '--minutes', '30', '--dir', self.repo)
        until = re.search(r'taken up again: (\S+)', said).group(1)
        self.assertFalse(until.endswith('+00:00'), until)


for name in dir(test_order_rows.OrderRowsTest):     # those of the base are run in their own file
    if name.startswith('test_') and name not in vars(OrderAgainTest):
        setattr(OrderAgainTest, name, None)

if __name__ == '__main__':
    unittest.main()
