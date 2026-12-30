"""Our own texts ask for no visible progress in a turn the developer did not open (quiet-automatic-turns, QT1.7, QT4.4, QT5).

`StopTest` runs the real Stop hooks over a transcript. `ReadsTest` only reads texts a model follows: it proves that they do not
ask for the line any more, not that a model obeys."""
import json
import os
import re
import time
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_quiet_turns import NOTICE, Transcript
from scripts.toolkit.tests.pieces.test_supervised_skills_gate import BOTH, ENTRY, SkillsBase

HANDOFF = str(REPO_ROOT / 'global/scripts/handoff-guard')
ENDING = 'cierra con una sola palabra como mucho'
ENGLISH = ('The suite is still running and it has not failed so far, but there is one job that was queued for a long time and '
           'it will be started when the other one is done, so there is nothing to do for now and I will check it again later.')
ANSWER = 'el desarrollador te ha escrito'


class StopTest(SkillsBase):
    def setUp(self):
        super().setUp()
        self.supervision(status_report_min=0)
        self.log = Transcript(os.path.join(self.home, '.claude/projects/-demo/cli.jsonl'))
        self.load(*BOTH)

    def tearDown(self):
        self.assertEqual(self.errors(), '')

    def end(self, text='Hecho.', session='cli-a', entry=(ENTRY, 'hook'), watcher=True, **extra):
        tasks = [{'status': 'running', 'command': 'supervisor-lock wait --owner local_sup'}] if watcher else []
        out = self.run_hook(list(entry), dict({
            'hook_event_name': 'Stop', 'session_id': session, 'cwd': self.repo, 'stop_hook_active': False,
            'last_assistant_message': text, 'transcript_path': self.log.path, 'background_tasks': tasks}, **extra))
        return out['reason'] if out else ''

    def test_an_english_closing_is_sent_back_only_in_his_turn(self):
        self.lock(skill_seen=time.time() + 60)
        for session in ('cli-a', 'cli-sup'):
            self.log.opened().said(ENGLISH)
            self.assertNotIn('inglés', self.end(ENGLISH, session), session)
            self.log.opened().said('Fallo: ' + ENGLISH)
            self.assertNotIn('inglés', self.end('Fallo: ' + ENGLISH, session), session)
            self.log.his(at=time.time() - 90000).said(ENGLISH)      # old: the unanswered-message block does not hide it
            self.assertIn('inglés', self.end(ENGLISH, session), session)
            self.log.now = time.time() - 3000

    def test_an_unknown_opener_keeps_the_english_control(self):
        self.assertIn('inglés', self.end(ENGLISH))
        self.assertIn('inglés', self.end(ENGLISH, transcript_path=None))

    def test_an_ordinary_block_ends_with_the_closing_order_only_in_automatic_turns(self):
        self.lock(skill_seen=time.time() + 60)
        cases = (('cli-sup', 'Hecho.', {'watcher': False}, 'sin vigilante'), ('cli-a', '¿Sigo con la otra pieza?', {}, 'pregunta'))
        for session, text, kw, part in cases:
            self.log.opened().said(text)
            got = self.end(text, session, **kw)
            self.assertIn(part, got)
            self.assertTrue(got.rstrip('.').endswith(ENDING), got)
            self.assertIn('«Fallo:»', got)
            self.log.his(at=time.time() - 90000).said(text)
            got = self.end(text, session, **kw)
            self.assertIn(part, got)
            self.assertNotIn(ENDING, got)
            self.log.now = time.time() - 3000

    def test_his_unanswered_message_is_still_asked_for_without_a_line_of_progress(self):
        self.lock(skill_seen=time.time() + 60)
        self.log.his('¿Cuánto falta para la entrega?')
        self.log.opened().said('Hecho.')
        got = self.end(session='cli-sup')
        self.assertIn(ANSWER, got)
        self.assertIn('¿Cuánto falta para la entrega?', got)
        self.assertIn('Un mensaje del desarrollador sin contestar es una orden ignorada', got)
        self.assertNotIn('lo que estás haciendo', got.split('no otra cosa que estés haciendo')[-1])
        self.assertNotIn(ENDING, got)

    def test_the_periodic_report_is_still_asked_for(self):
        self.supervision(status_report_min=30)
        self.lock(skill_seen=time.time() + 60, last_report='2026-01-01T00:00:00+00:00',
                  acquired_at='2026-01-01T00:00:00+00:00')
        self.log.opened().said('Hecho.')
        got = self.end(session='cli-sup')
        self.assertIn('toca parte de estado', got)
        self.assertNotIn(ENDING, got)

    def test_the_hand_back_guard_decides_as_before_and_asks_for_no_repetition(self):
        text = 'He terminado. Dime si quieres que lo despliegue.'
        guard = (HANDOFF, 'hook')
        self.log.opened().said(text)
        got = self.end(text, 'cli-f', guard)
        self.assertIn('parece devolverle trabajo', got)
        self.assertIn('sin escribir el mensaje otra vez', got)
        self.assertTrue(got.rstrip('.').endswith(ENDING), got)
        self.log.his().said(text + ' ')
        self.assertNotIn(ENDING, self.end(text + ' Avísame.', 'cli-f', guard))
        self.assertEqual(self.end('Hecho.', 'cli-f', guard), '')

    def test_the_control_survives_without_the_library_of_the_turns(self):
        # the ending is an extra: a transcript that cannot be read leaves the block as it was
        got = self.end('¿Sigo con la otra pieza?', transcript_path=os.path.join(self.tmp, 'none.jsonl'))
        self.assertIn('termina en una pregunta', got)
        self.assertNotIn(ENDING, got)


class ReadsTest(unittest.TestCase):
    def read(self, path):
        return ' '.join((REPO_ROOT / path).read_text(encoding='utf-8').split())

    def test_the_rule_asks_for_what_ended_and_not_for_what_comes_next(self):
        rule = self.read('global/rules/contar-lo-justo.md')
        self.assertNotIn('qué viene', rule)
        for part in ('no ha abierto él', 'una palabra', '«Terminado:»', '«Fallo:»', '«Decisión:»', 'Un fallo que le afecte'):
            self.assertIn(part, rule)

    def test_the_watch_reference_writes_nothing_without_a_due_report(self):
        text = self.read('global/skills/supervisa-sesiones/reference/vigilancia.md')
        self.assertNotIn('en el primer tick de cada espera', text)
        self.assertNotIn('solo escribe la línea de espera', text)
        self.assertIn('El hook de fin de turno te lo pide cuando toca', text)

    def test_nothing_else_asks_for_a_visible_line_in_an_automatic_turn(self):
        for path, gone in {
                'global/scripts/account-switch': r'[Tt]ermina con una línea|Díselo en una línea\.|dile al desarrollador en una línea',
                'global/scheduled-tasks/account-switch-resume/SKILL.md': r'Resume en dos líneas|termina con una sola línea|en una línea',
                'global/scheduled-tasks/reanimar-supervisoras/SKILL.md': r'Termina con una sola línea',
                'global/scripts/lib/supervisor/recycle_hook.py': r'en una línea en tu primer parte',
                'global/scripts/lib/supervisor/developer.py': r'una línea con lo que estás haciendo'}.items():
            source = re.sub(r"'\s*\n\s*f?'|\"\s*\n\s*f?\"", '', (REPO_ROOT / path).read_text(encoding='utf-8'))
            self.assertIsNone(re.search(gone, source), path)

    def test_the_notices_to_him_go_to_the_register_in_an_automatic_turn(self):
        for path in ('global/hooks/cross-project-message-gate', 'global/hooks/spawn-task-duplicate-gate'):
            source = re.sub(r"'\s*\n\s*f?'|\"\s*\n\s*f?\"", '', (REPO_ROOT / path).read_text(encoding='utf-8'))
            self.assertIn('si este turno no lo ha abierto él, al registro', source, path)


if __name__ == '__main__':
    unittest.main()
