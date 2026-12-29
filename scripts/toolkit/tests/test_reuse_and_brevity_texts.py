"""The texts of reuse-panel-brevity: every stage of a change points to the same reuse contract, in both trees, and the
sections, panel sizes and rule those texts rely on exist. Only files are read."""
import unittest

from scripts.toolkit.paths import REPO_ROOT

CONTRACT = 'docs/openspec/reuse.md'
STAGES = ('prepara-tarea', 'openspec/openspec-propose', 'opsx-propose', 'mejora-tarea', 'openspec-gap-analysis',
          'opsx-apply', 'verifica-tarea', 'repasa-spec', 'run-spec')
RULES = ('openspec-gap-analysis', 'verifica-tarea-openspec-a-fondo', 'repasa-spec-openspec-pipeline',
         'run-spec-openspec-loop')


def read(path):
    return (REPO_ROOT / path).read_text(encoding='utf-8')


class ReuseContract(unittest.TestCase):
    def test_every_stage_points_to_the_contract(self):
        paths = [f'{tree}/skills/{stage}/SKILL.md' for tree in ('.claude', '.cursor') for stage in STAGES]
        paths += [f'.cursor/rules/{rule}.mdc' for rule in RULES]
        paths += ['docs/openspec/prompts/master-openspec-prompt.md', 'docs/openspec/README.md',
                  'global/skills/panel-de-decision/SKILL.md', 'global/skills/supervisa-sesiones/reference/f6-f9.md']
        for path in paths:
            with self.subTest(path=path):
                self.assertIn(CONTRACT, read(path))

    def test_the_sections_named_elsewhere_exist(self):
        contract = read(CONTRACT)
        for name in ('Review of the spec', 'Verification of the code'):
            self.assertIn(f'\n## {name}\n', contract)
            for path in ('.claude/skills/openspec-gap-analysis/SKILL.md', '.cursor/skills/openspec-gap-analysis/SKILL.md',
                         '.cursor/rules/openspec-gap-analysis.mdc'):
                self.assertIn(f'"{name}"', read(path))

    def test_the_contract_and_the_panel_name_each_other(self):
        self.assertIn('«elegir en qué proyectos basarse»', ' '.join(read(CONTRACT).split()))
        panel = read('global/skills/panel-de-decision/SKILL.md')
        self.assertIn('\n## Elegir en qué proyectos basarse\n', panel)
        self.assertIn('**Tres miembros, o cinco**', panel)
        self.assertIn('5 de 5', panel)


class BrevityRule(unittest.TestCase):
    def test_core_installs_it(self):
        self.assertIn('global/rules/contar-lo-justo.md', read('global/modules/core.yaml'))


if __name__ == '__main__':
    unittest.main()
