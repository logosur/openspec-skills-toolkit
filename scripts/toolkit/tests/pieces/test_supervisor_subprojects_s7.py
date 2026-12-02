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
REFERENCE = SKILL_DIR / 'reference/subproyectos.md'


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
        self.assertTrue(REFERENCE.is_file(), 'reference/subproyectos.md is missing')
        copy = self.installed_copy()
        r = self.lint(copy)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('SKILL_LINT ok 0', r.stdout)
        core = (SKILL_DIR / 'SKILL.md').read_text(encoding='utf-8')
        rows = [line for line in core.splitlines() if line.startswith('|') and 'reference/subproyectos.md' in line]
        self.assertEqual(len(rows), 1, rows)
        body = core.split('\n---\n', 1)[1]
        self.assertLessEqual(len(body), 17500)
        self.assertLessEqual(len(core.encode('utf-8')), 20000)

    def test_lint_fails_when_the_pointed_reference_is_absent(self):
        copy = self.installed_copy()
        os.unlink(os.path.join(copy, 'reference/subproyectos.md'))
        r = self.lint(copy)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('REFERENCE_MISSING reference/subproyectos.md', r.stdout)

    def test_the_reference_names_the_commands_the_spec_defines(self):
        text = REFERENCE.read_text(encoding='utf-8')
        for needle in ('--subproject', 'assign --session', 'sessions --all-subprojects', 'integrate --session',
                       'registry-dir', 'N+1', 'HELD', 'beat --session', 'wait --owner'):
            self.assertIn(needle, text)
        for link in reference_names(text):
            self.assertTrue((SKILL_DIR / 'reference' / link).is_file(), link)

    def test_the_reference_says_who_opens_the_missing_supervisors(self):
        text = REFERENCE.read_text(encoding='utf-8')
        self.assertIn('## Supervisoras que faltan', text)
        section = text.split('## Supervisoras que faltan', 1)[1].split('\n## ', 1)[0]
        for needle in ('start_session', '--subproject', 'HELD'):
            self.assertIn(needle, section)
        text = (SKILL_DIR / 'reference/cambios.md').read_text(encoding='utf-8')
        entry = text.split('\n## 2026-12-01', 1)[1].split('\n## 20', 1)[0]   # the subprojects entry, not the newest one
        self.assertIn('Supervisoras que faltan', entry)

    def test_the_subprojects_reload_entry_tells_a_running_supervisor_what_to_do(self):
        text = (SKILL_DIR / 'reference/cambios.md').read_text(encoding='utf-8')
        headings = re.findall(r'^## (20\d\d-.+)$', text, re.M)   # the template in the opening fence is not an entry
        heading = next(h for h in headings if 'subproyectos' in h.lower())   # later entries may be about something else
        entry = text.split('\n## ' + heading, 1)[1].split('\n## 20', 1)[0]
        for needle in ('subproyectos.md', 'assign', 'rearma'):
            self.assertIn(needle, entry.lower())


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
        for needle in ('--subproject', 'project --session', 'assign --session', 'HELD', 'reference/subproyectos.md',
                       'integrate --session', 'never defaults to `main`'):
            self.assertIn(needle, section)
        self.assertIn('declares no subprojects', section)

    def test_every_skill_reference_is_in_the_supervision_manifest(self):
        files = {f['dest']: f['src'] for f in self.manifest()['files']}
        on_disk = sorted(p.name for p in (SKILL_DIR / 'reference').glob('*.md'))
        self.assertIn('subproyectos.md', on_disk)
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
