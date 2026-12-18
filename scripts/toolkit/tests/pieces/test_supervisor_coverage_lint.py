"""The coverage lint of `supervisor-lock skill-lint`: the signals of the vigilance reference against the code, and a
detector for every deadline. It also runs the real `skill-lint` over the skill this repository ships.

The helpers come from test_supervisor_lock (imported as a module, so its test classes are not collected twice).
Everything runs on a throwaway copy of the skill; nothing reads or writes the machine's own supervision state."""
import os
import shutil
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_supervisor_lock as sl

SKILL_DIR = REPO_ROOT / 'global/skills/supervisa-sesiones'
SIGNAL_HEADER = '### Señales y qué se hace con cada una'
DEADLINE_HEADER = '### Plazos por defecto'
PROBE_CODE_SIGNAL = '''
import os, sys
entry = os.path.realpath(sys.argv[1])
sys.path.insert(0, os.path.join(os.path.dirname(entry), "lib"))
from supervisor import lint, watch
with open(os.path.join(os.path.dirname(os.path.dirname(entry)), "skills", "supervisa-sesiones", "reference", "vigilancia.md")) as fh:
    text = fh.read()
print("\\n".join(lint.signal_problems(text, tuple(watch.SIGNALS) + ("GHOST",), lint.code_sources())))
'''


class CoverageBase(sl.Base):
    def installed_copy(self):
        copy = os.path.join(self.mkdir('installed/skills'), 'supervisa-sesiones')
        shutil.copytree(SKILL_DIR, copy)
        return copy

    def reference_of(self, copy):
        return os.path.join(copy, 'reference', 'vigilancia.md')

    def edit(self, copy, change):
        path = self.reference_of(copy)
        with open(path, encoding='utf-8') as handle:
            text = handle.read()
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write(change(text))

    def lint(self, copy):
        return self.run_cli('skill-lint', env={'SUPERVISOR_SKILL_FILE': os.path.join(copy, 'SKILL.md'),
                                               'SUPERVISOR_LINT_ROOTS': copy})

    @staticmethod
    def drop_row(text, needle):
        lines = text.splitlines(keepends=True)
        kept = [line for line in lines if not (line.startswith('|') and needle in line.split('|')[1])]
        assert len(kept) == len(lines) - 1, needle
        return ''.join(kept)


class SignalCoverageTest(CoverageBase):
    def test_a_documented_signal_nobody_emits(self):
        copy = self.installed_copy()
        self.edit(copy, lambda t: t.replace(SIGNAL_HEADER + '\n\n| Señal | Qué indica | Qué se hace |\n|-------|------------|-------------|\n',
                                            SIGNAL_HEADER + '\n\n| Señal | Qué indica | Qué se hace |\n|-------|------------|-------------|\n'
                                            '| `FOO <id>` | Algo | Nada |\n', 1))
        r = self.lint(copy)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('SIGNAL_NOT_EMITTED FOO', r.stdout)
        self.assertNotIn('SIGNAL_NOT_DOCUMENTED', r.stdout)

    def test_an_emitted_signal_nobody_documents(self):
        copy = self.installed_copy()
        self.edit(copy, lambda t: self.drop_row(t, '`DEADWAIT <id>'))
        r = self.lint(copy)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('SIGNAL_NOT_DOCUMENTED DEADWAIT', r.stdout)
        self.assertNotIn('SIGNAL_NOT_EMITTED', r.stdout)

    def test_a_listed_signal_no_code_prints_is_reported(self):
        out = self.python(PROBE_CODE_SIGNAL)
        self.assertIn('SIGNAL_NOT_IN_CODE GHOST', out)
        self.assertNotIn('SIGNAL_NOT_IN_CODE DEADWAIT', out)

    def test_the_shipped_skill_has_no_signal_problem(self):
        r = self.lint(self.installed_copy())
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('SKILL_LINT ok 0', r.stdout)
        for prefix in ('SIGNAL_', 'DETECTOR_', 'DEADLINES_MISSING'):
            self.assertNotIn(prefix, r.stdout)

    def test_the_new_signals_are_documented_with_their_remedy_commands(self):
        text = (SKILL_DIR / 'reference/vigilancia.md').read_text(encoding='utf-8')
        rows = {name: line for name in ('DEADWAIT', 'QUEUESTALL', 'SLOTHELD') for line in text.splitlines()
                if line.startswith(f'| `{name}')}
        self.assertEqual(sorted(rows), ['DEADWAIT', 'QUEUESTALL', 'SLOTHELD'])
        for needle in ('waits --text', 'waits --sent'):
            self.assertIn(needle, rows['DEADWAIT'])
        self.assertIn('queue-exit', rows['QUEUESTALL'])
        self.assertIn('slot-decision', rows['SLOTHELD'])
        for field in ('vitals=', 'waiting=', 'oldest='):
            self.assertIn(field, rows['SLOTHELD'])


class ReserveSignalCoverageTest(CoverageBase):
    """The rows of an episode of the reserve mode agree with the code (supervisor-fallback-relay, 8.2)."""

    def test_the_lint_passes_on_the_shipped_skill(self):
        r = self.lint(self.installed_copy())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('SKILL_LINT ok', r.stdout)

    def test_the_lint_fails_without_the_row_of_the_run_signal(self):
        copy = self.installed_copy()
        self.edit(copy, lambda t: self.drop_row(t, '`FALLBACK_RUN <id>'))
        r = self.lint(copy)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('SIGNAL_NOT_DOCUMENTED FALLBACK_RUN', r.stdout)

    def test_the_fallback_row_describes_the_fields_of_the_signal(self):
        text = (SKILL_DIR / 'reference/vigilancia.md').read_text(encoding='utf-8')
        (row,) = [line for line in text.splitlines() if line.startswith('| `FALLBACK <')]
        for field in ('five_hour=<%>', 'seven_day=<%>', 'paid=<on\\|off\\|unknown>', 'extra=<%\\|unknown>'):
            self.assertIn(field, row)


class DeadlineCoverageTest(CoverageBase):
    def deadline_rows(self, text):
        section = text.split(DEADLINE_HEADER, 1)[1].split('\n###', 1)[0]
        return [line for line in section.splitlines() if line.startswith('|')][2:]

    def test_an_empty_detector_cell(self):
        copy = self.installed_copy()
        self.edit(copy, lambda t: t.replace('| La salida del comando | ninguno (solo texto) |', '| La salida del comando |  |', 1))
        r = self.lint(copy)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('DETECTOR_EMPTY «Espera externa (CI, despliegue)»', r.stdout)

    def test_text_only_rows_are_counted(self):
        r = self.lint(self.installed_copy())
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('DEADLINES_WITHOUT_DETECTOR 3 plazos sin detector', r.stdout)

    def test_a_cell_that_names_nothing_is_reported(self):
        copy = self.installed_copy()
        self.edit(copy, lambda t: t.replace('| Su informe | `SUBAGENT_SILENT` (solo los tuyos) |', '| Su informe | alguien mira |', 1))
        r = self.lint(copy)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('DETECTOR_UNNAMED «Subagente»', r.stdout)

    def test_a_table_without_the_column_is_reported(self):
        copy = self.installed_copy()
        self.edit(copy, lambda t: t.replace(' | Detector |\n|-----|-------|---------------|----------|',
                                            ' |\n|-----|-------|---------------|', 1))
        r = self.lint(copy)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('DETECTOR_COLUMN_MISSING', r.stdout)

    def test_background_commands_are_covered(self):
        text = (SKILL_DIR / 'reference/vigilancia.md').read_text(encoding='utf-8')
        row = next(r for r in self.deadline_rows(text) if r.split('|')[1].strip() == 'Comando en segundo plano')
        self.assertIn('`DEADWAIT`', row.split('|')[4])

    def test_a_skill_with_no_vigilance_reference_is_not_this_lints_business(self):
        copy = self.installed_copy()
        os.unlink(self.reference_of(copy))
        r = self.lint(copy)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('REFERENCE_MISSING reference/vigilancia.md', r.stdout)
        self.assertNotIn('SIGNAL_', r.stdout)


class SkillExampleTest(CoverageBase):
    def test_the_status_report_example_proves_liveness_with_job_vitals(self):
        text = (SKILL_DIR / 'reference/vigilancia.md').read_text(encoding='utf-8')
        example = text.split('Ejemplo:', 1)[1].split('```', 2)[1]
        self.assertIn('heavy-job status', example)
        self.assertIn('árbol de procesos', example)
        self.assertNotIn('ps -p', example)

    def test_the_core_did_not_grow(self):
        core = (SKILL_DIR / 'SKILL.md').read_text(encoding='utf-8')
        self.assertLessEqual(len(core.encode('utf-8')), 20000)

    def test_the_reload_entry_and_the_rule_line_exist(self):
        changes = (SKILL_DIR / 'reference/cambios.md').read_text(encoding='utf-8')
        entry = changes.split('## 2026-12-06 (3)', 1)[1].split('\n## ', 1)[0]
        for needle in ('supervisor-lock waits', 'queue-exit', 'slot-decision'):
            self.assertIn(needle, entry)
        rule = (REPO_ROOT / 'global/rules/trabajos-pesados.md').read_text(encoding='utf-8')
        self.assertIn('--resumable', rule)
        self.assertIn('Esperas acotadas', rule)

    def test_vigilance_documents_watcher_rearm_and_no_quota_timers(self):
        vigilance = (SKILL_DIR / 'reference/vigilancia.md').read_text(encoding='utf-8')
        (row,) = [line for line in vigilance.splitlines() if line.startswith('| `WATCHER_REARM`')]
        self.assertIn('no vuelvas a invocar la skill', row)
        self.assertIn('--skill-seen', row)
        self.assertIn('una llamada', row)
        self.assertIn('cuota del plan', vigilance)
        self.assertIn('basta con el vigilante', vigilance)
        changes = (SKILL_DIR / 'reference/cambios.md').read_text(encoding='utf-8')
        self.assertIn('WATCHER_REARM', changes)


if __name__ == '__main__':
    unittest.main()
