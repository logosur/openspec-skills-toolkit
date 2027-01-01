"""The six acceptance scenarios of supervised-session-roles, with the real hook and the real command as processes.

Each one follows a session from its first message, over a synthetic machine: records of the app, a lock and a repository.
"""
import importlib
import json
import os
import subprocess
import sys
import unittest

from scripts.toolkit.tests.pieces.test_supervised_skills_gate import ENTRY
from scripts.toolkit.tests.pieces.test_work_gate import MARK, GateBase
from scripts.toolkit.tests.pieces.test_work_role import library

WORDS = 'Quiero que se puedan exportar los pedidos a un fichero, con un botón en la lista.'
START = 'mcp__ccd_session__start_session'


class AcceptanceTest(GateBase):
    def lock_command(self, *args, session='cli-sup'):
        done = subprocess.run([sys.executable, ENTRY, *args], capture_output=True, text=True, timeout=60, cwd=self.repo,
                              env=dict(self.env, CLAUDE_CODE_SESSION_ID=session))
        return done.returncode, done.stdout + done.stderr

    def row(self, local):
        return next(line for line in self.lock_command('sessions', '--dir', self.repo)[1].split('\n') if local in line)

    def change_by_hand(self, tree, session):
        """Every way of touching the product, all of them held."""
        target = os.path.join(tree, 'src/export.py')
        for held in (self.file(target, session=session, cwd=tree), self.file(target, 'Edit', session=session, cwd=tree),
                     self.shell(f'cat > {target} <<X\ncode\nX', session=session, cwd=tree),
                     self.shell("sed -i 's/1/2/' src/a.py", session=session, cwd=tree),
                     self.file(target, session=session, cwd=tree, agent_id='sub-1')):
            self.assertTrue(held)
        return self.file(target, session=session, cwd=tree)

    def walk_the_steps(self, tree, session):
        """From the words to the code: held until each step has left its files, then free, then owed until the run ends."""
        target = os.path.join(tree, 'src/export.py')
        self.assertEqual(self.file(os.path.join(tree, 'openspec/changes/export/proposal.md'), session=session, cwd=tree), '')
        self.prepare(tree, 'export', gaps=False, ready=False)
        held = self.file(target, session=session, cwd=tree)
        self.assertIn('repasa-spec', held)
        self.assertNotIn('prepara-tarea', held)
        self.prepare(tree, 'export')
        self.assertEqual(self.file(target, session=session, cwd=tree), '')
        self.assertEqual(self.shell('echo code > src/export.py', session=session, cwd=tree), '')
        self.assertEqual(self.file(target, session=session, cwd=tree, agent_id='sub-1'), '')

    def test_1_a_feature_told_in_words_to_a_child(self):
        self.assertIn(MARK, self.tool(START, session='cli-sup', tool_input={'cwd': self.repo, 'prompt': WORDS}) or '')
        with open(self.lock_file) as fh:
            mission = importlib.import_module(f'{library().__name__}.missions').open_(
                json.load(fh)['key'], goal='g', source={'kind': 'order', 'ref': 'r'}, kind='support', owner='root', finish=['integration'])
        brief = f'{WORDS}\n{MARK} feature nueva: exportar pedidos\nMission: {mission["id"]}'      # H4: the root opens it for one
        self.assertIsNone(self.tool(START, session='cli-sup', tool_input={'cwd': self.repo, 'prompt': brief}))
        self.session('cli-c', 'local_c', self.repo, app={'spawnedFrom': {'sessionId': 'local_sup'}})
        self.has_skills('cli-c')
        self.assertIn('prepara-tarea', self.say(brief, session='cli-c'))
        tree = self.worktree('work/export')
        self.assertIn('prepara-tarea', self.change_by_hand(tree, 'cli-c'))
        self.assertIn('rol=feature sin-cambio', self.row('local_c'))
        self.walk_the_steps(tree, 'cli-c')
        self.assertIn('rol=feature export faltan=run-spec', self.row('local_c'))
        code, said = self.lock_command('steps', '--session', 'local_c')
        self.assertEqual(code, 1, said)
        self.prepare(tree, 'export', run=True)
        code, said = self.lock_command('steps', '--session', 'local_c')
        self.assertEqual(code, 0, said)

    def opened_by_the_developer(self):
        self.say(WORDS)
        tree = self.worktree('work/export')
        held = self.change_by_hand(tree, 'cli-a')
        self.assertIn('supervisor-lock role feature', held)
        self.assertIn('supervisor-lock role support --why', held)
        self.assertEqual(self.role('feature').returncode, 0)
        self.assertIn('prepara-tarea', self.change_by_hand(tree, 'cli-a'))
        self.walk_the_steps(tree, 'cli-a')

    def test_2a_the_same_in_a_session_the_developer_opened(self):
        self.opened_by_the_developer()

    def test_2b_and_with_a_supervisor_that_is_not_alive(self):
        self.heartbeat(30)
        os.unlink(os.path.join(self.cli, 'cli-sup.json'))
        self.opened_by_the_developer()

    def test_3_a_support_child_works_as_today(self):
        self.session('cli-c', 'local_c', self.repo, app={'spawnedFrom': {'sessionId': 'local_sup'}})
        self.has_skills('cli-c')
        self.say(f'Arregla la errata.\n{MARK} apoyo: una errata en un texto', session='cli-c')
        self.assertEqual(self.file(os.path.join(self.tree, 'src/a.py'), 'Edit', session='cli-c', cwd=self.tree), '')
        self.assertEqual(self.shell("sed -i 's/1/2/' src/a.py", session='cli-c', cwd=self.tree), '')
        self.assertEqual(self.file(os.path.join(self.tree, 'src/a.py'), session='cli-c', cwd=self.tree, agent_id='s'), '')
        self.write(os.path.join(self.tree, 'src/a.py'), '2\n')
        self.assertEqual(self.shell('git commit -am fix', session='cli-c', cwd=self.tree), '')
        self.assertIn('rol=apoyo', self.row('local_c'))
        self.assertEqual(self.lock_command('steps', '--session', 'local_c')[0], 0)
        self.assertNotIn('decision', self.end(session='cli-c', cwd=self.tree))

    def test_4_declared_support_and_then_creates_a_change(self):
        self.assertEqual(self.role('support', '--why', 'un retoque').returncode, 0)
        self.assertEqual(self.file(os.path.join(self.tree, 'src/a.py'), cwd=self.tree), '')
        self.assertEqual(self.file(os.path.join(self.tree, 'openspec/changes/export/proposal.md'), cwd=self.tree), '')
        self.write(os.path.join(self.tree, 'openspec/changes/export/proposal.md'), '# Export\n')
        self.assertIn('prepara-tarea', self.change_by_hand(self.tree, 'cli-a'))
        self.assertEqual((self.record()['role'], self.record()['slug']), ('feature', 'export'))
        self.assertNotEqual(self.role('support', '--why', 'era un retoque', cwd=self.tree).returncode, 0)
        self.walk_the_steps(self.tree, 'cli-a')

    def test_5_the_role_after_a_compaction_and_an_account_switch(self):
        tree = self.worktree('feature/export')
        self.prepare(tree, 'export', gaps=False, ready=False)
        self.assertIn('repasa-spec', self.change_by_hand(tree, 'cli-a'))
        before = self.record()
        told = self.start('compact', cwd=tree)
        self.assertIn('«export»', told)
        self.assertIn('repasa-spec', told)
        self.assertEqual(self.record(), before)
        os.unlink(os.path.join(self.cli, 'cli-a.json'))          # the switch: the same app id with another process
        self.session('cli-z', 'local_a', self.repo)
        self.has_skills('cli-z')
        self.assertIn('repasa-spec', self.start('resume', session='cli-z', cwd=tree))
        self.assertIn('repasa-spec', self.change_by_hand(tree, 'cli-z'))
        self.assertIn('rol=feature export', self.row('local_a'))

    def test_6_a_required_skill_nobody_can_load(self):
        self.skill('multiagente', head='disable-model-invocation: true\n')
        self.session('cli-n', 'local_n', self.repo)
        for told in (self.start(session='cli-n'), self.lock_command('sessions', '--dir', self.repo)[1]):
            self.assertIn('`multiagente`: solo la puede iniciar una persona', told)
        self.load('supervisa-sesiones', session='cli-n')
        self.assertIsNone(self.tool(session='cli-n', tool_input={'command': 'ls'}))


if __name__ == '__main__':
    unittest.main()
