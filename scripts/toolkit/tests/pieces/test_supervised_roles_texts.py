"""What the texts of the supervision and of the OpenSpec flow say about the role of a work session (SR26, SR27)."""
import importlib.util
import os
import re
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
REFERENCE = os.path.join(ROOT, 'global', 'skills', 'supervisa-sesiones', 'reference')
TREES = ('.claude', '.cursor')
STEPS = ('prepara-tarea', 'repasa-spec', 'run-spec')
MARKER = '[rol de la sesión]'


def text(*parts):
    with open(os.path.join(ROOT, *parts), encoding='utf-8') as handle:
        return handle.read()


def flat(value):
    return ' '.join(value.split())


def reference(name):
    return flat(text(REFERENCE, name))


class RoleTextTest(unittest.TestCase):
    def has(self, body, *phrases):
        for phrase in phrases:
            self.assertIn(phrase, body)

    def test_the_supervised_session_knows_both_roles_and_the_steps(self):
        body = reference('cometido.md')
        self.has(body, MARKER, 'supervisor-lock role feature', 'supervisor-lock role support --why', 'supervisor-lock steps',
                 'VERIFY.md', 'GAPS.md', 'READY-TO-APPLY.md', 'RUN-LOOP.md', 'Tus subagentes heredan tu papel')
        self.assertEqual(re.findall(r'[123]\. `([a-z-]+)(?: <cambio>)?`:', body), list(STEPS))

    def test_the_brief_template_carries_the_marker_the_code_reads(self):
        sys.path.insert(0, os.path.join(ROOT, 'global', 'scripts', 'lib'))
        self.addCleanup(sys.path.remove, os.path.join(ROOT, 'global', 'scripts', 'lib'))
        spec = importlib.util.find_spec('supervisor.work_role')
        self.assertIsNotNone(spec)
        from supervisor import work_role
        lines = [line for line in text(REFERENCE, 'raiz.md').split('\n') if line.startswith(MARKER)]
        found = [work_role.marker_in(line.replace('<cambio o nueva>', 'nueva')) for line in lines]
        self.assertEqual([one and one[0] for one in found], [work_role.FEATURE, work_role.SUPPORT])

    def test_integrating_and_archiving_ask_for_the_steps(self):
        carrier = reference('cometido.md')
        integration = carrier[carrier.index('## Integrar'):carrier.index('## Desplegar y comprobar')]
        self.assertLess(integration.index('supervisor-lock steps'), integration.index('supervisor-lock integrate'))
        closing = reference('f4b-cierre-de-sesiones.md')
        self.has(closing, 'supervisor-lock steps --session <su id>', '$L steps --session <id>', 'faltan=')

    def test_the_supervisor_knows_what_each_value_of_the_column_asks(self):
        self.has(reference('vigilancia.md'), 'rol=sin declarar', 'sin-cambio', 'faltan=', 'rol=apoyo', 'por-confirmar',
                 '$L role --session <id>')
        self.has(reference('raiz.md'), 'rol=…', MARKER)
        self.has(reference('arranque.md'), MARKER)
        self.has(reference('piezas-opcionales.md'), 'session_roles', 'feature_branch_globs', 'session_role_free_paths')

    def test_a_supervisor_that_reloads_gives_each_session_its_mission(self):
        body = reference('cambios.md')
        entry = body[body.index('## 2027-01-01: la raíz ya no ejecuta'):].split(' ## ', 1)[0]
        self.has(entry, '$L mission audit', '$L mission open', '$L release --session <id> --handover', '--reason',
                 'Proyecto en pausa')

    def test_multiagente_and_the_propose_skills_send_a_feature_to_the_flow(self):
        for tree in TREES:
            for name in ('multiagente', 'opsx-propose', 'openspec/openspec-propose'):
                with self.subTest(tree=tree, skill=name):
                    self.has(flat(text(tree, 'skills', name, 'SKILL.md')), *(f'`{step}`' for step in STEPS))
            for name in ('opsx-propose', 'openspec/openspec-propose'):
                body = flat(text(tree, 'skills', name, 'SKILL.md'))
                self.has(body, 'not the flow of a feature', 'does not leave a change ready to apply')
                self.assertNotIn('Ready for implementation', body)
        self.has(flat(text('.cursor', 'rules', 'hazlo-en-modo-multiagente.mdc')), *(f'`{step}`' for step in STEPS))


class FlowTextTest(unittest.TestCase):
    def test_prepara_tarea_writes_the_verification(self):
        for tree in TREES:
            self.assertIn('Write `VERIFY.md` in that folder', text(tree, 'skills', 'prepara-tarea', 'SKILL.md'))
        prompt = text('docs', 'openspec', 'prompts', 'master-openspec-prompt.md')
        read = prompt[prompt.index('## Prompt'):prompt.index('## Mandatory closing (after VERIFY)')]
        self.assertIn('leaves `VERIFY.md` in the same folder', read)

    def test_repasa_spec_writes_it_when_missing_and_before_applying(self):
        for tree in TREES:
            body = text(tree, 'skills', 'repasa-spec', 'SKILL.md')
            phase = body[body.index('### Phase 2'):body.index('### Phase 3')]
            self.assertIn('When `VERIFY.md` is missing', phase)
            self.assertIn('Verdict: **READY TO APPLY**', phase)
        self.assertIn('`VERIFY.md` (written here when missing)', text('.cursor', 'rules', 'repasa-spec-openspec-pipeline.mdc'))

    def test_run_spec_skips_its_first_phase_only_for_a_prepared_change(self):
        for tree in TREES:
            body = text(tree, 'skills', 'run-spec', 'SKILL.md')
            phase = body[body.index('### P1'):body.index('### P2')]
            self.assertRegex(phase, r'\*\*Skip\*\*.*only when.*`VERIFY\.md` with content')
            self.assertRegex(phase, r'\*\*Exit gate:\*\*.*`VERIFY\.md`')
            self.assertNotIn('proposal exists', body)
        self.assertRegex(text('.cursor', 'rules', 'run-spec-openspec-loop.mdc'), r'P1 is skipped only.*`VERIFY\.md`')

    def test_each_command_runs_the_skill_that_writes_the_files(self):
        for tree in TREES:
            for step in STEPS:
                self.assertIn(f'Follow `{tree}/skills/{step}/SKILL.md`', text(tree, 'commands', f'{step}.md'))

    def test_the_verdict_the_text_asks_for_is_the_one_the_control_reads(self):
        code = text('global', 'scripts', 'lib', 'supervisor', 'work_steps.py')
        line = re.search(r"READY_LINE = '([^']+)'", code).group(1)
        self.assertIn(line, text('.claude', 'skills', 'repasa-spec', 'SKILL.md'))


if __name__ == '__main__':
    unittest.main()
