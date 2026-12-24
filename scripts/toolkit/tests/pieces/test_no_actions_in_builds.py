"""Shipped texts about app builds: Android builds run in the Claude cloud runner, load tests go to `cloud-tests`, and
GitHub Actions is named only in sentences about iOS (the one use of Actions that remains). Reads files only."""
import ast
import re
import unittest

from scripts.toolkit.paths import REPO_ROOT

RULE = REPO_ROOT / 'global/rules/trabajos-pesados.md'
CAMBIOS = REPO_ROOT / 'global/skills/supervisa-sesiones/reference/cambios.md'
FILES = [RULE, REPO_ROOT / 'global/modules/heavy-jobs.yaml',
         REPO_ROOT / 'global/skills/supervisa-sesiones/reference/piezas-opcionales.md',
         REPO_ROOT / 'scripts/cloud/README.md', REPO_ROOT / 'README.md']
SCRIPTS = [REPO_ROOT / 'global/scripts/cloud-tests', REPO_ROOT / 'global/scripts/heavy-job']
WORDS = re.compile(r'github actions|workflow_dispatch|un workflow', re.I)


def sentences(text):
    """Rough sentences: bullets and blank lines split, line breaks join, a full stop followed by a capital splits."""
    out = []
    for block in re.split(r'\n\s*\n|\n\s*(?:[-*]|\d+\.)\s+|\n\s*\|', text):
        block = re.sub(r'\s+', ' ', block)
        out += re.split(r'(?<=[.!?])\s+(?=[A-Z`*(])', block)
    return out


def entry_with_heading(text, pattern):
    """The dated entry of cambios.md whose `## 20…` heading matches `pattern`: from that heading to the next one.
    Found by heading, not by position, so a newer entry added on top does not break the lookup."""
    heads = [m for m in re.finditer(r'^## 20.*$', text, re.M)]
    for i, head in enumerate(heads):
        if re.search(pattern, head.group(0)):
            end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
            return text[head.start():end]
    raise AssertionError(f'no entry of cambios.md has a heading matching {pattern!r}')


def docstring(path):
    """The text a script assigns to `__doc__`: its first statement is the line a shell runs, not its docstring."""
    body = ast.parse(path.read_text(encoding='utf-8')).body
    return next(node.value.value for node in body
                if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', None) == '__doc__')


class NoActionsOutsideIosTest(unittest.TestCase):
    def check(self, name, text):
        hits = [s for s in sentences(text) if WORDS.search(s)]
        for sentence in hits:
            self.assertRegex(sentence, r'iOS', f'{name}: Actions named outside an iOS sentence: {sentence[:160]!r}')
        self.assertNotIn('ci del proyecto', text.lower(), name)
        return hits

    def test_each_shipped_text_names_actions_only_in_ios_sentences(self):
        for path in FILES:
            with self.subTest(file=str(path.relative_to(REPO_ROOT))):
                self.check(path.name, path.read_text(encoding='utf-8'))

    def test_the_docstrings_of_the_scripts(self):
        for path in SCRIPTS:
            with self.subTest(file=path.name):
                self.check(path.name, docstring(path))

    def test_the_android_cloud_build_entry_of_the_supervisor_changes_file(self):
        entry = entry_with_heading(CAMBIOS.read_text(encoding='utf-8'), r'apps Android se compilan en el corredor')
        self.assertIn('cloud-tests build', entry)
        self.check('cambios.md (Android cloud-build entry)', entry)

    def test_the_heavy_jobs_note_and_the_supervisor_reference_describe_the_cloud_runner(self):
        note = (REPO_ROOT / 'global/modules/heavy-jobs.yaml').read_text(encoding='utf-8')
        reference = (REPO_ROOT / 'global/skills/supervisa-sesiones/reference/piezas-opcionales.md').read_text(encoding='utf-8')
        for name, text in (('heavy-jobs.yaml', note), ('piezas-opcionales.md', reference)):
            with self.subTest(file=name):
                self.assertIn('cloud-tests', text)
                self.assertRegex(text, r'iOS')


class RuleBulletsTest(unittest.TestCase):
    def bullet(self, start):
        text = RULE.read_text(encoding='utf-8')
        lines = text.splitlines()
        begin = next(i for i, line in enumerate(lines) if line.startswith(start))
        end = next((i for i in range(begin + 1, len(lines)) if lines[i].startswith('- ')), len(lines))
        return ' '.join(lines[begin:end])

    def test_the_first_bullet_keeps_its_enforcement_facts_and_describes_both_routes(self):
        bullet = self.bullet('- **Compilar apps no se hace en esta máquina')
        for needle in ('cloud-tests build', 'build-wait', 'build-fetch', '77', 'excluded_names', 'firma', 'builds'):
            self.assertIn(needle, bullet)
        self.assertRegex(bullet, r'(?i)aparca')
        self.assertRegex(bullet, r'(?i)supervisor')
        for needle in ('iOS', 'GitHub Actions', 'macOS', 'a mano', 'publicar', 'certificados de Apple'):
            self.assertIn(needle, bullet)

    def test_actions_in_the_first_bullet_are_only_in_the_ios_sentences(self):
        bullet = self.bullet('- **Compilar apps no se hace en esta máquina')
        hits = [s for s in re.split(r'(?<=[.!?])\s+(?=[A-Z`*(])', bullet) if WORDS.search(s)]
        self.assertTrue(hits)
        for sentence in hits:
            self.assertIn('iOS', sentence)

    def test_the_load_test_bullet_sends_load_to_cloud_tests_and_names_no_ci_or_workflow(self):
        bullet = self.bullet('- **Una prueba de carga')
        self.assertIn('cloud-tests', bullet)
        self.assertIn('heavy-job', bullet)
        self.assertNotRegex(bullet, r'\bCI\b')
        self.assertNotIn('workflow', bullet.lower())


if __name__ == '__main__':
    unittest.main()
