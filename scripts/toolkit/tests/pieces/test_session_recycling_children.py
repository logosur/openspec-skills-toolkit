"""Session recycling, children (task 6.2): a child is recycled only when enabled and only at a verified boundary."""
import os
import subprocess

from scripts.toolkit.tests.pieces import test_session_recycling_apply as ap


def git(cwd, *args):
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *args], cwd=cwd, check=True, capture_output=True)


class ChildBase(ap.ApplyBase):
    def setUp(self):
        super().setUp()
        self.write_config(roles=['supervisor', 'questions', 'closer', 'child'], max_context_tokens=0)
        self.child_dir = os.path.join(self.tmp_dir(), 'child-wt')
        git(self.repo_dir, 'commit', '--allow-empty', '-q', '-m', 'init')
        git(self.repo_dir, 'worktree', 'add', '-q', '-b', 'child-branch', self.child_dir)
        remote = os.path.join(self.tmp_dir(), 'remote.git')
        subprocess.run(['git', 'init', '--bare', '-q', remote], check=True, capture_output=True)
        git(self.repo_dir, 'remote', 'set-url', 'origin', remote)
        git(self.child_dir, 'push', '-q', '-u', 'origin', 'child-branch')    # pushed and clean: nothing holds it
        self.record('local_child', 'demo · tarea', titleSource='tool', cliSessionId='cli-child', cwd=self.child_dir,
                    spawnedFrom={'sessionId': 'local_sup'})
        self.set_context(260000, who='child', idle_min=90)

    def tmp_dir(self):
        return self.mkdir('children')

    def apply_child(self):
        return self.apply('local_child')


class ChildTest(ChildBase):
    def test_a_clean_idle_child_is_applied_with_a_message_and_no_clear_call(self):
        r = self.apply_child()
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        self.assertTrue(lines[0].startswith('APPLIED local_child child T1'), lines)
        self.assertTrue(lines[1].startswith('[reciclar sesión]'))
        self.assertIsNone(self.marker('local_child')['baton_path'])

    def test_the_brief_text_points_to_the_last_message_and_the_open_tasks(self):
        self.assertEqual(self.apply_child().returncode, 0)
        r = self.recycle('--wake-text', 'local_child')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('tasks.md', r.stdout)

    def test_a_dirty_worktree_refuses(self):
        with open(os.path.join(self.child_dir, 'loose.txt'), 'w') as handle:
            handle.write('x')
        r = self.apply_child()
        self.assertEqual(r.returncode, 7)
        self.assertIn('held=dirty-worktree', r.stderr)
        self.assertIsNone(self.marker('local_child'))

    def test_an_unpushed_commit_refuses_when_the_project_has_a_remote(self):
        self.assertIsNone(self.marker('local_child'))
        git(self.child_dir, 'commit', '--allow-empty', '-q', '-m', 'local only')
        r = self.apply_child()
        self.assertEqual(r.returncode, 7)
        self.assertIn('held=unpushed-commits', r.stderr)

    def test_without_child_in_roles_it_is_never_due_or_applied(self):
        self.write_config(roles=['supervisor', 'questions', 'closer'])
        self.assertNotIn('local_child', self.rows())
        r = self.apply_child()
        self.assertEqual((r.returncode, 'held=B12' in r.stderr), (7, True))

    def test_a_child_the_developer_started_is_not_listed(self):
        self.record('local_child', 'demo · tarea', titleSource='tool', cliSessionId='cli-child', cwd=self.child_dir)
        self.assertNotIn('local_child', self.rows())

    def test_a_busy_child_is_held(self):
        self.set_context(260000, who='child', idle_min=0)
        row = self.rows().get('local_child')
        self.assertTrue(row is None or not row['runnable'], row)

    def test_a_branch_never_pushed_counts_as_unpushed(self):
        git(self.child_dir, 'checkout', '-q', '-b', 'never-pushed')
        r = self.apply_child()
        self.assertEqual((r.returncode, 'held=unpushed-commits' in r.stderr), (7, True))

    def test_a_project_without_a_remote_has_nothing_to_push(self):
        git(self.repo_dir, 'remote', 'remove', 'origin')
        git(self.child_dir, 'commit', '--allow-empty', '-q', '-m', 'local only')
        self.assertEqual(self.apply_child().returncode, 0)
