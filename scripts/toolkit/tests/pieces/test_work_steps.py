"""Reading the steps of an OpenSpec change from disk (SR3, SR7, SR10, SR12 of supervised-session-roles)."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LIB = Path(__file__).resolve().parents[4] / 'global' / 'scripts' / 'lib' / 'supervisor'
sys.path.insert(0, str(LIB))
import work_steps  # noqa: E402
sys.path.remove(str(LIB))

PENDING = '**Gaps pending (mejora + apply): 0**\n'
READY = '# READY TO APPLY — x\n\nVerdict: **READY TO APPLY**.\n'


def write(path, text='x\n'):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(os.path.realpath(temp.name))
        self.change = self.root / 'openspec' / 'changes' / 'x'

    def step(self, name, new=False):
        return next(step for step in work_steps.steps(str(self.change), new) if step['name'] == name)


class FindChangeTest(Base):
    def git(self, *args, cwd=None):
        env = {'HOME': str(self.root), 'PATH': os.environ['PATH'], 'GIT_CONFIG_GLOBAL': os.devnull,
               'GIT_CONFIG_NOSYSTEM': '1'}
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.test', *args], check=True, env=env,
                       cwd=str(cwd or self.repo), capture_output=True)

    def commit(self, name, cwd=None):
        self.git('add', '-A', cwd=cwd)
        self.git('commit', '-qm', name, cwd=cwd)

    def setUp(self):
        super().setUp()
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.git('init', '-q', '-b', 'main')
        write(self.repo / 'openspec/changes/old/tasks.md', '- [ ] 1\n')
        self.commit('one')
        self.git('switch', '-qc', 'develop')
        write(self.repo / 'openspec/changes/ahead/proposal.md')
        self.commit('two')
        self.tree = self.root / 'wt'
        self.git('worktree', 'add', '-q', '-b', 'feature/x', str(self.tree))

    def new(self, tree=None):
        return work_steps.new_changes(str(tree or self.tree), str(self.tree))

    def test_a_change_of_a_branch_ahead_of_the_default_one_is_not_new(self):
        self.assertEqual(self.new(), [])

    def test_a_folder_that_no_merge_base_has_is_new_committed_or_not(self):
        write(self.tree / 'openspec/changes/mine/proposal.md')
        self.assertEqual(self.new(), ['mine'])
        self.commit('three', self.tree)
        self.assertEqual(self.new(), ['mine'])

    def test_the_nearest_tree_counts(self):
        write(self.tree / 'app/openspec/changes/inner/proposal.md')
        near = work_steps.tree_of(str(self.tree / 'app/src/deep/a.py'), str(self.tree))
        self.assertEqual(near, str(self.tree / 'app'))
        self.assertEqual(self.new(near), ['inner'])
        self.assertEqual(work_steps.tree_of(str(self.tree / 'other/a.py'), str(self.tree)), str(self.tree))

    def test_no_change_and_no_openspec(self):
        import shutil
        shutil.rmtree(self.tree / 'openspec/changes')
        self.assertEqual(self.new(), [])
        shutil.rmtree(self.tree / 'openspec')
        self.assertIsNone(work_steps.tree_of(str(self.tree / 'a.py'), str(self.tree)))

    def test_a_repository_whose_branches_have_other_names(self):
        self.git('switch', '-q', 'main')
        self.git('branch', '-m', 'develop', 'next')
        self.git('branch', '-m', 'main', 'trunk')
        self.assertEqual(self.new(), ['ahead'])     # the main checkout is on trunk, which does not have it

    def test_a_folder_that_is_not_git_has_no_new_change(self):
        write(self.root / 'plain/openspec/changes/a/proposal.md')
        self.assertEqual(work_steps.new_changes(str(self.root / 'plain'), str(self.root / 'plain')), [])

    def test_the_checkout_and_its_branch(self):
        self.assertEqual(work_steps.checkout_of(str(self.tree / 'no/such/a.py')), (str(self.tree), True))
        self.assertEqual(work_steps.checkout_of(str(self.repo / 'a.py')), (str(self.repo), False))
        self.assertIsNone(work_steps.checkout_of(str(self.root / 'a.py')))
        self.assertEqual(work_steps.branch(str(self.tree)), 'feature/x')
        self.assertEqual(work_steps.branch(str(self.repo)), 'develop')

    def test_the_change_a_path_belongs_to(self):
        base = str(self.tree)
        self.assertEqual(work_steps.change_of(f'{base}/openspec/changes/a/specs/b/spec.md'), (base, 'a'))
        self.assertEqual(work_steps.change_of(f'{base}/openspec/changes/archive/a/x.md'), (base, ''))
        self.assertIsNone(work_steps.change_of(f'{base}/openspec/specs/a/spec.md'))

    def test_an_archived_change_is_followed(self):
        archive = self.repo / 'openspec/changes/archive'
        write(archive / '2026-01-02-gone/tasks.md', '- [x] 1\n')
        write(archive / '2026-02-02-gone/tasks.md', '- [x] 1\n')
        write(archive / '2026-02-03-not-gone/tasks.md', '- [x] 1\n')
        self.assertEqual(work_steps.find(str(self.repo), 'gone'), (str(archive / '2026-02-02-gone'), True))
        self.assertIsNone(work_steps.find(str(self.repo), 'nothing'))
        for bad in ('', '..', 'archive', 'a/b'):
            self.assertIsNone(work_steps.find(str(self.repo), bad))
        self.assertTrue(work_steps.finished(str(self.repo), 'gone'))

    def test_open_tasks_leave_out_what_only_production_shows(self):
        tasks = write(self.change / 'tasks.md', '- [x] 1\n- [ ] 2 `[prod-verify]` look\n')
        self.assertEqual(work_steps.open_tasks(str(self.change)), 0)
        self.assertTrue(work_steps.finished(str(self.root), 'x'))
        write(tasks, '- [x] 1\n  - [ ] 2\n')
        self.assertFalse(work_steps.finished(str(self.root), 'x'))
        write(tasks, 'no tasks yet\n')
        self.assertFalse(work_steps.finished(str(self.root), 'x'))


class PreparaTest(Base):
    def setUp(self):
        super().setUp()
        for name in ('proposal.md', 'tasks.md', 'specs/a/spec.md'):
            write(self.change / name)

    def verify(self, text):
        write(self.change / 'VERIFY.md', text)
        return self.step('prepara-tarea')

    def test_written_by_hand_without_verify(self):
        step = self.step('prepara-tarea')
        self.assertEqual((step['done'], step['blocks'], step['missing']), (False, True, ['VERIFY.md con contenido']))

    def test_headings_and_an_empty_table_are_no_verification(self):
        for text in ('', '# Verify\n\n## A\n', '# V\n\n| Req | Proof |\n|---|---|\n', '# V\n<!-- fill\nthis -->\n---\n'):
            with self.subTest(text=text):
                self.assertTrue(self.verify(text)['blocks'])

    def test_with_text_it_is_done(self):
        for text in ('# V\n\n- R1: test_a\n', '| Req | Proof |\n|---|---|\n| R1 | test_a |\n'):
            with self.subTest(text=text):
                step = self.verify(text)
                self.assertEqual((step['done'], step['blocks']), (True, False))

    def test_another_missing_file_is_told_and_does_not_block(self):
        (self.change / 'tasks.md').unlink()
        step = self.verify('- R1: test_a\n')
        self.assertEqual((step['done'], step['blocks'], step['missing']), (False, False, ['tasks.md']))


class RepasaTest(Base):
    def review(self, ready, gaps=PENDING, new=True):
        write(self.change / 'READY-TO-APPLY.md', ready)
        if gaps is not None:
            write(self.change / 'GAPS.md', gaps)
        step = self.step('repasa-spec', new)
        return step['done'], step['blocks']

    def test_verdicts(self):
        title = '# READY TO APPLY — x\n\n'
        yes = ('Verdict: **READY TO APPLY**', '## Verdict\n\n**READY TO APPLY** (2026)', '**APPLIED** — all', '| x | APLICADO |',
               '**Veredicto: listo para aplicar.**', '**Veredicto:** aplicado', 'READY-TO-APPLY', '**Verdict: READY**')
        no = ('', 'Verdict: **NEEDS HYDRATION**', '**NOT READY**', '**NOT READY TO APPLY**', 'BLOCKED (x)\n\nREADY TO APPLY',
              'UNSAFE TO APPLY', 'NOT YET READY TO APPLY', 'Estado: documentación completa, sin código aplicado.',
              'Veredicto: no listo para aplicar', 'Veredicto: aún no aplicado', 'ALREADY TO APPLYING')
        for text in yes:
            with self.subTest(text=text):
                self.assertEqual(self.review(title + text), (True, False))
        for text in no:
            with self.subTest(text=text):
                self.assertEqual(self.review(title + text), (False, True))

    def test_a_new_change_without_its_review(self):
        self.assertEqual(self.review(READY, gaps=None), (False, True))

    def test_an_older_change_without_it_goes_on(self):
        self.assertEqual(self.review(READY, gaps=None, new=False), (False, False))

    def test_the_pending_line_in_its_forms(self):
        for line in ('Gaps pending (mejora + apply): 3\n', PENDING, '> **Gaps pending (mejora + apply):** 2\n'):
            with self.subTest(line=line):
                self.assertEqual(self.review(READY, gaps='# Gaps\n\n' + line), (True, False))
        self.assertEqual(self.review(READY, gaps='# Gaps\n\nGaps pending (mejora + apply): <N>\n'), (False, True))


class RunTest(Base):
    def run_with(self, value):
        write(self.change / 'RUN-LOOP.md', f'# RUN LOOP\n\n| Key | Value |\n|---|---|\n| verdict | {value} |\n')
        step = self.step('run-spec')
        self.assertFalse(step['blocks'])
        return step['done']

    def test_the_raw_template(self):
        template = LIB.parents[3] / 'docs' / 'openspec' / 'templates' / 'RUN-LOOP-template.md'
        write(self.change / 'RUN-LOOP.md', template.read_text(encoding='utf-8'))
        self.assertFalse(self.step('run-spec')['done'])

    def test_values(self):
        for value in ('READY TO DEPLOY', '`READY TO DEPLOY`', '`DEPLOYED (pre-production)`', 'READY TO DEPLOY (not pushed)'):
            with self.subTest(value=value):
                self.assertTrue(self.run_with(value))
        for value in ('`RUNNING`', '`BLOCKED (max-iter reached)`', '`NO PROGRESS`', '', 'NOT DEPLOYED'):
            with self.subTest(value=value):
                self.assertFalse(self.run_with(value))

    def test_without_the_file(self):
        self.assertFalse(self.step('run-spec')['done'])


if __name__ == '__main__':
    unittest.main()
