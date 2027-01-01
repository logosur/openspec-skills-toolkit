"""The judgement of a question to the developer (`supervisor/interruptions.py`), over the collected case set.

Every case of `openspec/changes/supervision-hierarchy/cases/interruptions.json` is built as an item and the question that
names it, and judged twice: here by the pure functions, and in `test_question_gate.py` by the installed command and the real
hook. The five cases that only the second delivery can stop are expected to pass, and the test says so."""
import json
import sys
import unittest
from datetime import datetime, timezone

from scripts.toolkit.paths import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / 'global/scripts/lib'))
from supervisor import interruptions  # noqa: E402

CASE_SET = REPO_ROOT / 'openspec/changes/supervision-hierarchy/cases/interruptions.json'
if not CASE_SET.exists():       # the change is archived with its date in front
    CASE_SET = next((REPO_ROOT / 'openspec/changes/archive').glob('*-supervision-hierarchy/cases/interruptions.json'))
CASES = json.loads(CASE_SET.read_text())['cases']
SECOND_DELIVERY = {'Q31', 'Q32', 'Q33', 'Q36', 'Q56'}
NOT_SIGNED = {'Q41'}         # his words are there and ask for no question: that is for who signs to see

RULE = 'What is reserved to him:\n- releases, money outside a budget and\n  **changes of the whole server** are his.'
RESERVED = 'money outside a budget and changes of the whole server are his'
TYPED = ['Haz la biblioteca. Quiero elegir yo cada regla, en diálogos.', 'Debatamos lo que no esté claro.']
DENIED = ['cross-project-message-gate: «x» is of another project; he confirms it in a dialog']
TRIED = 'read the rules of the project and the notes'
NOW = datetime.now(timezone.utc).isoformat()


def labels(case):
    """The options of a case: its item has the same ones as its dialog (I19)."""
    return [(case.get('recommended') or 'yes') + (' (Recommended)' if case.get('recommended') else ''), 'another']


def proof(case, lacking=None):
    """The fields that prove a case, without the one named by `lacking`."""
    reason, told = case['reason'], str(case.get('proof') or '')
    fields = {'reason': reason, 'tried': TRIED, 'options': labels(case), 'default': case.get('default') or 'Do nothing',
              **({} if case.get('default') else {'default_kind': 'not-done'})}
    if told == 'nothing tried':
        fields['tried'] = 'nothing'
    if reason == 'authorization' and told.startswith('denial'):
        fields['denied'] = 'he confirms it in a dialog'
    elif reason == 'authorization':
        fields['rule'] = {'file': 'rules.md', 'says': 'renaming a label is his decision' if 'not in the file' in told
                          else RESERVED}
    elif reason == 'asked':
        fields['words'] = {'words that are in no message of his': 'quiero elegir el color',
                           'an invitation to discuss': 'debatamos lo que no esté claro'}.get(told, 'quiero elegir yo cada regla')
    elif reason == 'radical':
        fields.update(votes=['radical: yes'] * 3, cost='three specifications, 40 hours')
    elif reason == 'undetermined':
        fields['sources'] = 'the two documents of the migration'
        if 'could not determine' in told:
            fields['votes'] = ['undetermined', 'undetermined', 'go on']
        elif 'two of three voted' in told:
            fields['votes'] = ['the small one', 'the small one', 'the big one']
    elif reason == 'cost':
        fields['batch'] = 'q20270101-ba7c40'
    elif reason == 'datum':
        fields['looked'] = ['rules.md']
    fields.pop(lacking, None)
    return fields


def evidence(case, **other):
    setup = case.get('setup') or ''
    state = 'asleep' if 'sleeps' in setup else 'approved' if 'approved' in setup else ''
    known = {'file': RULE, 'words': TYPED, 'denials': DENIED, 'batch': {'targets': ['local_a']}, 'target': state,
             'looked': True,
             'panel': 0 if case.get('proof') == 'no panel' else 3, **other}
    return lambda kind, *args: None if kind == 'batch' and not args[0] else known[kind]


def question(case, item_id):
    """The event of a case: its dialog, or its closing card, naming the item."""
    if case['where'] == 'end_of_turn':
        ask = case['text'] + (f' [{item_id}]' if item_id else '')
        return {'tool_name': 'mcp__ccd_turn__wrap_up', 'tool_input': {'recap': 'r', 'ask': ask}}
    texts = [case['text']] + (['In which order do I do the rest?'] if case['kind'] == 'mixed' else [])
    options = [{'label': one} for one in labels(case)]
    args = {'questions': [{'question': t, 'header': 'h', 'options': options} for t in texts]}
    if item_id:
        args['metadata'] = {'source': f'ask-queue:{item_id}'}
    return {'tool_name': 'AskUserQuestion', 'tool_input': args}


def verdict(case):
    """('allow' | 'deny', why) of a case by the pure functions."""
    ID = 'q20270101120000-ab12cd'
    if not case['reason']:
        return ('deny', interruptions.judge_dialog(question(case, None), lambda ids: {}))
    read = evidence(case)
    if case.get('first_missing'):
        lacks = interruptions.missing(proof(case, case['first_missing']), read)
        assert lacks == [case['first_missing']], f'{case["id"]}: {lacks}'
    lacks = interruptions.missing(proof(case), read)
    if lacks:
        return 'deny', '; '.join(interruptions.explain(lacks))
    item = dict(proof(case), id=ID, question=case['text'], status='open', admitted=case['reason'], proved_ts=NOW,
                card_shown=bool(case.get('shown_before')))
    if case['id'] not in NOT_SIGNED:
        item['signed'] = {'seal': interruptions.seal(item)}

    def queue(ids):
        if case['kind'] == 'failure':
            raise OSError('unreadable')
        return {ID: item}
    try:
        wrong = interruptions.judge_dialog(question(case, ID), queue)
    except OSError as err:
        return 'deny', str(err)
    return ('deny', wrong) if wrong else ('allow', '')


class CaseSetTest(unittest.TestCase):
    def test_every_case_has_its_verdict_and_the_second_delivery_passes_through(self):
        self.assertEqual({c['id'] for c in CASES if c.get('delivery') == 2}, SECOND_DELIVERY)
        wrong = []
        for case in CASES:
            want = 'allow' if case['id'] in SECOND_DELIVERY else case['want']
            got, why = verdict(case)
            if got != want:
                wrong.append((case['id'], want, got, why))
        self.assertEqual(wrong, [])


class MissingTest(unittest.TestCase):
    def lacks(self, item, **other):
        return interruptions.missing({'default': 'No hacerlo', 'tried': TRIED, **item}, evidence({}, **other))

    def test_a_quote_is_found_across_lines_marks_case_and_accents(self):
        for said in (RESERVED.upper(), 'Changes of the whole server are his', '«money outside a budget»'):
            self.assertEqual(self.lacks({'reason': 'authorization', 'rule': {'file': 'f', 'says': said}}), [], said)

    def test_a_quote_too_short_or_from_another_text_proves_nothing(self):
        for said, code in (('are his', 'rule'), ('', 'rule'), ('money is his to spend', 'rule-unsaid')):
            self.assertEqual(self.lacks({'reason': 'authorization', 'rule': {'file': 'f', 'says': said}}), [code])

    def test_the_mark_refuses_only_what_is_undetermined(self):
        options = ['go on (Recomendado)', 'wait']
        base = {'sources': 'the two documents', 'votes': ['undetermined'] * 3, 'options': options}
        self.assertEqual(self.lacks({'reason': 'undetermined', **base}), ['recommended'])
        self.assertEqual(self.lacks({'reason': 'undetermined', **base, 'options': ['go on', 'wait']}), [])
        self.assertEqual(self.lacks({'reason': 'undetermined', **base, 'options': ['a', 'b']}, panel=0), ['panel'])
        self.assertEqual(self.lacks({'reason': 'datum', 'looked': ['rules.md'], 'options': options}), [])
        self.assertEqual(self.lacks({'reason': 'asked', 'words': 'quiero elegir yo cada regla', 'options': options}), [])

    def test_a_radical_one_needs_the_three_votes_and_the_cost(self):
        whole = {'reason': 'radical', 'votes': ['radical'] * 3, 'cost': 'three specifications thrown away'}
        self.assertEqual(self.lacks(whole), [])
        self.assertEqual(self.lacks({**whole, 'votes': ['radical', 'radical', 'not radical']}), ['unanimous'])
        self.assertEqual(self.lacks({**whole, 'votes': ['radical'] * 2, 'cost': ''}), ['panel', 'cost'])
        self.assertEqual(self.lacks(whole, panel=2), ['panel'])

    def test_a_default_that_confirms_is_refused_for_every_reason(self):
        datum = {'reason': 'datum', 'looked': ['rules.md']}
        for default in ('Confirmar', 'Confirm', 'Está bien así', 'It is all right', 'ok', 'Seguir', 'Aceptar lo hecho'):
            self.assertEqual(self.lacks({**datum, 'default': default}), ['default-kind'], default)
        for default in ('No hacerlo', 'Dejar el hueco'):
            self.assertEqual(self.lacks({**datum, 'default': default}), [], default)
        for default in ('No confirmar la reserva', 'Esperar'):
            self.assertEqual(self.lacks({**datum, 'default': default, 'default_kind': 'not-done'}), [], default)
        provisional = {'default': 'Azul', 'default_kind': 'provisional'}
        self.assertEqual(self.lacks({**datum, **provisional}), [])
        self.assertEqual(self.lacks({'reason': 'authorization', 'rule': {'file': 'f', 'says': RESERVED}, **provisional}), ['provisional'])
        self.assertEqual(self.lacks({**datum, 'default': 'x', 'default_kind': 'go-on'}), ['default-kind'])

    def test_a_datum_says_where_it_was_looked_for(self):
        self.assertEqual(self.lacks({'reason': 'datum'}), ['looked'])
        self.assertEqual(self.lacks({'reason': 'datum', 'looked': ['nowhere']}, looked=False), ['looked'])

    def test_every_name_it_can_give_is_explained(self):
        for name in (*interruptions.EXPLAIN, *interruptions.REFUSED, 'asleep local_a'):
            self.assertEqual(len(interruptions.explain([name])), 1)
        self.assertEqual(interruptions.refusals(['tried', 'voted', 'paused local_a']), ['voted', 'paused local_a'])


class JudgeTest(unittest.TestCase):
    def item(self, reason='datum', **more):
        item = {'question': 'Which phone goes on the page?', 'status': 'open', 'admitted': reason, 'proved_ts': NOW, **more}
        return {**item, 'signed': {'seal': interruptions.seal(item)}}

    def ask(self, *texts, ids='q20270101-aaaaaa'):
        args = {'questions': [{'question': t, 'options': []} for t in texts], 'metadata': {'source': f'ask-queue:{ids}'}}
        return {'tool_name': 'AskUserQuestion', 'tool_input': args}

    def test_the_question_without_an_item_is_the_one_named(self):
        wrong = interruptions.judge_dialog(self.ask('In which order do I do the rest?', 'Which phone goes on the page?'),
                                           lambda ids: {'q20270101-aaaaaa': self.item()})
        self.assertIn('In which order', wrong)
        self.assertNotIn('Which phone', wrong)

    def test_one_batch_of_resumes_stands_for_the_questions_about_its_sessions(self):
        event = self.ask('These four?', 'And these two?')
        printed = ['These four?', 'And these two?']         # by `resume-approval show --dialog` for this batch
        self.assertIsNone(interruptions.judge_dialog(event, lambda ids: {ids[0]: self.item('cost', printed=printed)}))
        self.assertIsNotNone(interruptions.judge_dialog(event, lambda ids: {ids[0]: self.item('cost', printed=printed[:1])}))
        self.assertIn('asleep', interruptions.judge_dialog(
            event, lambda ids: {ids[0]: self.item('cost', stale=['asleep local_a'])}))

    def test_a_signature_falls_when_what_it_covers_changes(self):
        signed = self.item()
        for changes in ({'question': 'Which colour?'}, {'default': 'Blue'}, {'options': ['a']}):
            self.assertTrue(interruptions.unsigned({**signed, **changes}), changes)
        self.assertFalse(interruptions.unsigned(signed))
        for reason in interruptions.REASONS:            # no kind opens alone
            self.assertTrue(interruptions.unsigned({'admitted': reason, 'question': 'May I spend it?'}), reason)
        resumes = {'admitted': 'cost', 'question': 'Wake them?', 'resume': True}
        self.assertFalse(interruptions.unsigned(resumes))                       # a program wrote it, by his order
        self.assertTrue(interruptions.unsigned({**resumes, 'batch': 'q1'}))     # an agent wrote this one

    def test_a_missing_answered_or_unadmitted_item_names_itself(self):
        for item, told in ((None, 'no está en la cola'), (self.item(status='answered'), 'ya está contestada'),
                           (self.item(None), 'no tiene un motivo admitido'), (self.item('because'), 'motivo admitido')):
            wrong = interruptions.judge_dialog(self.ask('Which phone?'), lambda ids: {ids[0]: item} if item else {})
            self.assertIn(told, wrong)

    def test_the_card_names_its_item_in_its_text(self):
        def card(text):
            return {'tool_name': 'mcp__ccd_turn__wrap_up', 'tool_input': {'recap': 'r', 'ask': text}}

        def queue(ids):
            return {'q20270101-ab12cd': self.item('authorization')}
        self.assertIsNone(interruptions.judge_dialog(card('Which phone goes on the page? [q20270101-ab12cd]'), queue))
        for text in ('Which phone is it?', 'Which phone is it? q20270101-ab12cd', '[q20270101-other1] which phone?',
                     'Have you signed in? [q20270101-ab12cd]'):
            self.assertIsNotNone(interruptions.judge_dialog(card(text), queue), text)

    def test_buttons_alone_are_a_question(self):
        event = {'tool_name': 'mcp__ccd_turn__wrap_up', 'tool_input': {'actions': [{'label': 'Go on'}]}}
        self.assertIn('Go on', interruptions.judge_dialog(event, lambda ids: {}))

    def test_strange_input_is_judged_as_nothing_behind_it(self):
        for args in (None, [], {}, {'questions': 'x'}, {'questions': [None]}, {'metadata': 3}):
            self.assertIsNotNone(interruptions.judge_dialog({'tool_name': 'AskUserQuestion', 'tool_input': args},
                                                            lambda ids: {}), args)


if __name__ == '__main__':
    unittest.main()
