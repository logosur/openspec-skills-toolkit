"""Section 7 of supervisor-subprojects: the skill reference, the multiagente workflow, the supervision manifest, the
example override and the shipped defaults.

The helpers come from test_supervisor_lock (imported as a module, so its test classes are not collected twice).
Everything runs in a throwaway directory; nothing reads or writes the machine's own supervision state.
"""
import json
import os
import re
import shutil
import unittest

import yaml

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_supervisor_lock as sl

SKILL_DIR = REPO_ROOT / 'global/skills/supervisa-sesiones'
REFERENCE = SKILL_DIR / 'reference/arranque.md'
SECTION = '## Ámbitos: cuando el proyecto declara subproyectos'


def reference_names(text):
    return sorted(set(re.findall(r'reference/([\w.-]+\.md)', text)))


class SubprojectSkillLintTest(sl.Base):
    """The real `skill-lint` over a temporary installed copy of the supervision skill."""

    def installed_copy(self):
        skills = self.mkdir('installed/skills')
        copy = os.path.join(skills, 'supervisa-sesiones')
        shutil.copytree(SKILL_DIR, copy)
        return copy

    def lint(self, copy):
        return self.run_cli('skill-lint', env={
            'SUPERVISOR_SKILL_FILE': os.path.join(copy, 'SKILL.md'), 'SUPERVISOR_LINT_ROOTS': copy})

    def test_the_new_reference_exists_and_the_core_points_to_it_within_the_limits(self):
        self.assertIn(SECTION, REFERENCE.read_text(encoding='utf-8'))
        copy = self.installed_copy()
        r = self.lint(copy)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('SKILL_LINT ok 0', r.stdout)
        core = (SKILL_DIR / 'SKILL.md').read_text(encoding='utf-8')
        rows = [line for line in core.splitlines()
                if line.startswith('| Cerrojo') and 'ámbitos' in line and 'reference/arranque.md' in line]
        self.assertEqual(len(rows), 1, rows)
        body = core.split('\n---\n', 1)[1]
        self.assertLessEqual(len(body), 17500)
        self.assertLessEqual(len(core.encode('utf-8')), 20000)

    def test_lint_fails_when_the_pointed_reference_is_absent(self):
        copy = self.installed_copy()
        os.unlink(os.path.join(copy, 'reference/arranque.md'))
        r = self.lint(copy)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('REFERENCE_MISSING reference/arranque.md', r.stdout)

    def test_the_reference_names_the_commands_the_spec_defines(self):
        text = REFERENCE.read_text(encoding='utf-8')
        section = text.split(SECTION, 1)[1].split('\n## ', 1)[0]
        for needle in ('--subproject', '$L assign --session', '$L integrate --session', 'registry-dir', '$L release --handover'):
            self.assertIn(needle, section)
        for link in reference_names(text):
            self.assertTrue((SKILL_DIR / 'reference' / link).is_file(), link)

    def test_a_scope_needs_no_supervisor_and_one_opened_for_it_has_a_mission_and_an_end(self):
        """Nobody has to: a scope needs none, and one that is opened for it has a mission and an end."""
        text = ' '.join(REFERENCE.read_text(encoding='utf-8').split(SECTION, 1)[1].split('\n## ', 1)[0].split())
        self.assertIn('**No necesita supervisora**', text)
        self.assertRegex(text, r'Primero su cometido, que nombra el ámbito y tiene su final')
        self.assertRegex(text, r'Cuando acaba, entrega .{0,40} y se archiva')
        self.assertNotIn('Supervisoras que faltan', text)

    def test_the_supervisor_of_a_scope_is_told_to_hand_over_when_it_reloads(self):
        text = (SKILL_DIR / 'reference/cambios.md').read_text(encoding='utf-8')
        entry = ' '.join(text[text.index('**Si supervisas un ámbito'):].split('**La raíz', 1)[0].split())
        for needle in ('no rearmes el vigilante', '$L release --session <id> --handover', 'la raíz lo recoge y te archiva'):
            self.assertIn(needle, entry)


class SubprojectDocumentationTest(unittest.TestCase):
    CLAUDE = REPO_ROOT / '.claude/skills/multiagente/SKILL.md'
    CURSOR = REPO_ROOT / '.cursor/skills/multiagente/SKILL.md'

    def manifest(self):
        return yaml.safe_load((REPO_ROOT / 'global/modules/supervision.yaml').read_text(encoding='utf-8'))

    def test_the_two_multiagente_copies_are_identical(self):
        self.assertEqual(self.CLAUDE.read_text(encoding='utf-8'), self.CURSOR.read_text(encoding='utf-8'))

    def test_multiagente_resolves_scope_before_acquiring_and_assigns_deliberately(self):
        text = self.CLAUDE.read_text(encoding='utf-8')
        section = text.split('## Supervision and subprojects', 1)[1].split('\n## ', 1)[0]
        for needle in ('--subproject', 'project --session', 'assign --session', 'HELD', 'reference/arranque.md',
                       'integrate --session', 'never defaults to `main`'):
            self.assertIn(needle, section)
        self.assertIn('declares no subprojects', section)

    def test_every_skill_reference_is_in_the_supervision_manifest(self):
        files = {f['dest']: f['src'] for f in self.manifest()['files']}
        on_disk = sorted(p.name for p in (SKILL_DIR / 'reference').glob('*.md'))
        self.assertIn('arranque.md', on_disk)
        for name in on_disk:
            dest = f'skills/supervisa-sesiones/reference/{name}'
            self.assertEqual(files.get(dest), f'global/skills/supervisa-sesiones/reference/{name}', name)

    def test_the_manifest_no_longer_promises_a_single_supervisor_per_project(self):
        summary = ' '.join(self.manifest()['summary'].split())
        self.assertNotIn('one live supervisor per project,', summary)
        self.assertIn('one live supervisor per project or per declared subproject', summary)
        notes = ' '.join(self.manifest()['notes'])
        self.assertIn('subprojects', notes)
        self.assertIn('private override', notes)


class SubprojectExampleTest(sl.Base):
    EXAMPLE = REPO_ROOT / 'examples/override-full/config/supervision.json'
    SHIPPED = REPO_ROOT / 'global/config/supervision.json'

    def test_the_example_declares_exactly_the_synthetic_demo_repository(self):
        declared = json.loads(self.EXAMPLE.read_text(encoding='utf-8'))['subprojects']
        self.assertEqual(list(declared), ['demo-repo'])
        self.assertEqual(list(declared['demo-repo']), ['app-web', 'marketing'])

    def test_the_real_resolver_accepts_the_example_for_demo_repo_and_only_for_it(self):
        shutil.copy(self.EXAMPLE, os.path.join(self.config, 'supervision.json'))
        demo, other = self.repo('demo-repo'), self.repo('other-repo')
        r = self.run_cli('acquire', '--dir', demo, '--session', 'local_x', '--subproject', 'nope')
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn('valid scopes: main, app-web, marketing', r.stderr)
        self.assertEqual(r.stderr.count('subprojects'), 0, r.stderr)    # no validation warning: the entry is sound
        r = self.run_cli('acquire', '--dir', other, '--session', 'local_y', '--subproject', 'app-web')
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn('valid scopes: main', r.stderr)
        self.assertNotIn('app-web, marketing', r.stderr)

    def test_the_shipped_defaults_declare_no_subprojects(self):
        self.assertEqual(json.loads(self.SHIPPED.read_text(encoding='utf-8'))['subprojects'], {})
        demo = self.repo('demo-repo')
        r = self.run_cli('acquire', '--dir', demo, '--session', 'local_x', '--subproject', 'app-web')
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertNotIn('marketing', r.stderr)

    def test_the_example_override_documents_its_one_synthetic_entry(self):
        text = (REPO_ROOT / 'examples/override-full/README.md').read_text(encoding='utf-8')
        self.assertIn('subprojects', text)
        self.assertIn('demo-repo', text)


if __name__ == '__main__':
    unittest.main()
