"""The steps of a change are owed by whoever changes the product: the supervisor and its helpers too (SW1 to SW5 of
steps-whoever-launches)."""
import os
import subprocess

from scripts.toolkit.tests.pieces.test_supervised_skills_gate import ENTRY
from scripts.toolkit.tests.pieces.test_work_gate import GateBase

BARE = {'verify': False, 'gaps': False, 'ready': False}


class SupervisorTest(GateBase):
    """`cli-sup` owns the lock of the project."""

    def source(self, top, **extra):
        return self.file(os.path.join(top, 'src/a.py'), session='cli-sup', **extra)

    def test_a_helper_of_the_supervisor_without_the_steps(self):
        tree = self.feature_tree(**BARE)
        reason = self.source(tree, agent_id='s')
        self.assertIn('prepara-tarea', reason)
        self.assertIn('Termina', reason)

    def test_a_helper_of_the_supervisor_with_the_steps(self):
        self.assertEqual(self.source(self.feature_tree(), agent_id='s'), '')

    def test_the_supervisor_itself(self):
        tree = self.feature_tree(**BARE)
        self.assertIn('prepara-tarea', self.source(tree))
        self.assertIn('src/a.py', self.shell('echo x > src/a.py', session='cli-sup', cwd=tree))
        self.prepare(tree, 'mine')
        self.assertEqual(self.source(tree), '')

    def test_two_helpers_in_two_worktrees_answer_each_for_its_own_change(self):
        ready, bare = self.feature_tree(), self.worktree('feature/y')
        self.prepare(bare, 'other-one', **BARE)
        self.assertEqual(self.source(ready, agent_id='s'), '')
        self.assertIn('other-one', self.source(bare, agent_id='t'))
        self.assertEqual(self.source(ready, agent_id='s'), '')

    def test_a_worktree_where_nothing_was_declared(self):
        self.assertIn('role support --why', self.source(self.tree))
        self.assertIn('Termina', self.source(self.tree, agent_id='s'))

    def test_a_small_fix_is_declared_for_one_worktree_only(self):
        said = self.role('support', '--why', 'a typo in a message', session='cli-sup', cwd=self.tree)
        self.assertEqual(said.returncode, 0, said.stderr)
        self.assertEqual(self.source(self.tree, agent_id='s'), '')
        self.assertTrue(self.source(self.repo, agent_id='s'))

    def test_the_supervisor_does_not_free_itself_from_a_feature(self):
        tree = self.feature_tree(**BARE)
        said = self.role('support', '--why', 'it is only a fix', session='cli-sup', cwd=tree)
        self.assertNotEqual(said.returncode, 0)
        self.assertTrue(self.source(tree, agent_id='s'))

    def test_coordinating_needs_no_steps(self):
        for command in ('git status', 'git -C . log', 'supervisor-lock sessions', 'python3 -m unittest x'):
            self.assertEqual(self.shell(command, session='cli-sup'), '', command)
        self.assertEqual(self.file(os.path.join(self.repo, 'openspec/changes/x/proposal.md'), session='cli-sup'), '')
        self.assertIsNone(self.tool('Agent', session='cli-sup', tool_input={'prompt': 'x'}))


class IntegrateTest(GateBase):
    def setUp(self):
        super().setUp()
        self.git('config', 'user.name', 't')
        self.git('config', 'user.email', 't@example.test')

    def integrate(self, *command):
        return subprocess.run([ENTRY, 'integrate', '--dir', self.repo, '--session', 'local_sup', '--', *command],
                              cwd=self.repo, env=self.env, capture_output=True, text=True)

    def branch_with(self, **parts):
        tree = self.feature_tree(**parts)
        self.write(os.path.join(tree, 'src/a.py'), '2\n')
        self.commit('work', cwd=tree)
        return self.git('rev-parse', 'HEAD').strip()

    def test_a_change_without_its_steps_is_not_integrated(self):
        before = self.branch_with(**BARE)
        done = self.integrate('git', 'merge', '--no-ff', '-m', 'm', 'feature/x')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('mine', done.stderr)
        self.assertIn('repasa-spec', done.stderr)
        self.assertEqual(self.git('rev-parse', 'HEAD').strip(), before)
