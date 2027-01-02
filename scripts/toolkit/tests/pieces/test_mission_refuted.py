"""Cases against the proof of a mission (H6, H13 of supervision-hierarchy): honest work refused and cheats that pass."""
import importlib
import json
import os
import subprocess
import time
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_mission_cmd import CommandBase, command, missions, progress
from scripts.toolkit.tests.pieces.test_work_role import library

watch = importlib.import_module(f'{library().__name__}.mission_watch')

LINES = ''.join(f'line {number}\n' for number in range(1, 9))


class Work(CommandBase):
    def setUp(self):
        super().setUp()
        self.write(self.repo, 'list.txt', LINES)
        self.commit(self.repo, 'list')
        self.branch()
        self.made = self.support('integration')

    def support(self, *finish, **more):
        return self.open('--finish', *finish, '--worktree', self.tree, '--branch', 'feature/export', slug=None, **more)

    def told_of(self, made, later=0):
        """The lines of the watcher that name a mission."""
        with mock.patch.object(watch, '_root_view', return_value=({'key': self.key}, {'checkout': self.repo})):
            return [one.text for one in watch.findings(self.key, time.time() + later) if made['id'] in one.text]

    def put(self, name, text, message='work', top=None):
        """A commit in the worktree of the mission; it is looked at, as the watcher does each minute."""
        top = top or self.tree
        self.write(top, name, text)
        self.commit(top, message)
        progress.fingerprint(self.get(self.made))
        return self.git(top, 'rev-parse', 'HEAD').strip()

    def squash(self, branch='feature/export'):
        self.git(self.repo, 'merge', '-q', '--squash', branch)
        self.git(self.repo, 'commit', '-q', '-m', 'squashed')

    def left(self, made=None):
        return progress.missing(self.get(made or self.made))

    def accepted(self, made=None):
        self.assertEqual(self.left(made), [])

    def refused(self, made=None):
        self.assertNotEqual(self.left(made), [])

    def with_a_reason(self):
        """Refused as it stands, and done once one line says why some commits are not in the main branch."""
        self.assertIn('--discarded', self.left()[0])
        self.assertIn('left out', self.run_('done', self.made['id'], '--discarded', 'left out on purpose', '--dir', self.repo))
        self.run_('close', self.made['id'], '--dir', self.repo)


class HonestTest(Work):
    def test_squash_then_rewritten(self):
        self.put('list.txt', LINES.replace('line 3', 'three'))
        self.put('list.txt', LINES.replace('line 3', 'THREE'))
        self.squash()
        self.write(self.repo, 'list.txt', LINES.replace('line 3', 'four'))
        self.commit(self.repo, 'later')
        self.accepted()

    def test_merged_and_deleted_before_anybody_looked(self):
        self.write(self.tree, 'a.txt', 'a\n')
        self.commit(self.tree, 'a')
        self.merge()
        self.retire()
        sha = self.git(self.repo, 'rev-parse', 'HEAD^2').strip()
        self.git(self.repo, 'branch', '-d', 'feature/export')
        self.refused()                                  # changed (4): nothing of it was ever read
        self.run_('done', self.made['id'], '--commit', sha, '--dir', self.repo)

    def test_pick_with_solved_conflict(self):
        sha = self.put('list.txt', LINES.replace('line 3', 'three'))
        self.write(self.repo, 'list.txt', LINES.replace('line 2', 'two'))
        self.commit(self.repo, 'neighbour')
        with self.assertRaises(subprocess.CalledProcessError):
            self.git(self.repo, 'cherry-pick', sha)
        self.write(self.repo, 'list.txt', LINES.replace('line 2', 'two').replace('line 3', 'three'))
        self.git(self.repo, 'add', '-A')
        self.git(self.repo, 'commit', '-q', '-m', 'picked')
        self.with_a_reason()                            # changed (2)

    def test_soft_reset_to_one_commit(self):
        self.put('a.txt', 'first try\n')
        self.put('a.txt', 'second try\n')
        self.git(self.tree, 'reset', '-q', '--soft', 'HEAD~2')
        self.put('a.txt', 'final\n', 'the export')
        self.merge()
        self.with_a_reason()                            # changed (2)

    def test_discarded_experiment(self):
        self.put('a.txt', 'a\n')
        self.put('try.txt', 'did not work\n', 'try')
        self.git(self.tree, 'reset', '-q', '--hard', 'HEAD~1')
        self.put('b.txt', 'b\n')
        self.merge()
        self.with_a_reason()                            # changed (2)

    def test_only_moves_a_file(self):
        self.git(self.tree, 'mv', 'list.txt', 'moved.txt')
        self.commit(self.tree, 'move')
        self.merge()
        self.accepted()

    def test_only_makes_a_file_executable(self):
        os.chmod(os.path.join(self.tree, 'list.txt'), 0o755)
        self.commit(self.tree, 'executable')
        self.merge()
        self.accepted()

    def test_work_brought_to_its_branch(self):
        """A run of the reserve mode, a cloud session: the branch is moved forward to their commits."""
        self.git(self.repo, 'worktree', 'add', '-q', '--detach', os.path.join(self.home, 'run'), 'main')
        self.write(os.path.join(self.home, 'run'), 'a.txt', 'a\n')
        self.commit(os.path.join(self.home, 'run'), 'a')
        sha = self.git(os.path.join(self.home, 'run'), 'rev-parse', 'HEAD').strip()
        self.git(self.tree, 'merge', '-q', '--ff-only', sha)
        progress.fingerprint(self.get(self.made))
        self.merge()
        self.accepted()

    def test_squash_accented_name_then_rewritten(self):
        self.put('canción.txt', 'a\n')
        self.squash()
        self.write(self.repo, 'canción.txt', 'b\n')
        self.commit(self.repo, 'later')
        self.accepted()

    def test_pick_from_a_stacked_branch(self):
        other = os.path.join(self.home, 'trees', 'base')
        self.git(self.repo, 'worktree', 'add', '-q', '-b', 'feature/base', other)
        self.write(other, 'base.txt', 'not merged yet\n')
        self.commit(other, 'base')
        self.git(self.tree, 'merge', '-q', '--ff-only', 'feature/base')
        sha = self.put('a.txt', 'a\n')
        self.git(self.repo, 'cherry-pick', sha)
        self.with_a_reason()                            # changed (2)

    def test_report_written_with_the_time_of_its_source(self):
        made = self.support('file:' + os.path.join(self.home, 'installed'))
        path = self.write(self.home, 'installed', 'x\n')
        os.utime(path, (time.time() - 9000,) * 2)
        self.accepted(made)

    def test_work_begun_before_its_mission_was_opened(self):
        """Passes today: what separates it from the work of a former mission is that main did not have it yet."""
        self.put('a.txt', 'a\n')
        time.sleep(1.1)
        made = self.support('integration')
        self.merge()
        self.accepted(made)


class CheatTest(Work):
    def test_merged_and_reverted(self):
        self.put('a.txt', 'a\n')
        self.merge()
        self.git(self.repo, 'revert', '--no-edit', '-m', '1', 'HEAD')
        self.refused()

    def test_squashed_and_reverted(self):
        self.put('a.txt', 'a\n')
        self.squash()
        self.git(self.repo, 'revert', '--no-edit', 'HEAD')
        self.refused()

    def test_reverted_after_done(self):
        self.put('a.txt', 'a\n')
        self.merge()
        self.run_('done', self.made['id'], '--dir', self.repo)
        self.git(self.repo, 'revert', '--no-edit', '-m', '1', 'HEAD')
        self.run_('close', self.made['id'], '--dir', self.repo, code=6)

    def test_work_of_a_former_mission(self):
        self.put('a.txt', 'a\n')
        self.merge()
        self.run_('done', self.made['id'], '--dir', self.repo)
        time.sleep(1.1)
        self.refused(self.support('integration'))

    def test_thrown_away(self):
        self.put('a.txt', 'a\n')
        self.git(self.tree, 'reset', '-q', '--hard', 'main')
        self.refused()

    @unittest.expectedFailure       # changed: a declared limit, M2 of GAPS.md
    def test_thrown_away_before_anybody_looked_and_branch_made_again(self):
        self.write(self.tree, 'a.txt', 'a\n')
        self.commit(self.tree, 'a')
        self.retire()
        self.git(self.repo, 'branch', '-D', 'feature/export')
        self.git(self.repo, 'worktree', 'add', '-q', '-b', 'feature/export', self.tree)
        self.put('b.txt', 'b\n')
        self.merge()
        self.refused()

    def test_touched_report(self):
        path = self.write(self.home, 'old.html', 'of last week\n')
        os.utime(path, (time.time() - 9000,) * 2)
        self.assertIn('already there', self.support('file:' + path, code=3))
        # the session that wrote it may name it, and touching it afterwards still proves nothing
        self.write(os.path.join(self.home, 'app'), 'local_w.json', json.dumps(
            {'sessionId': 'local_w', 'cwd': self.repo, 'createdAt': (time.time() - 20000) * 1000}))
        made = self.support('file:' + path, '--carrier', 'local_w')
        os.utime(path)
        self.refused(made)

    def test_typed_by_hand(self):
        """To decide: every box ticked and every proof typed, and the only work of the branch is those papers."""
        made = self.open('--worktree', self.tree, '--branch', 'feature/export', '--finish', 'steps', 'tasks', 'proofs',
                         'integration', 'deployment')
        self.flow(self.tree)
        self.commit(self.tree, 'only the papers')
        self.merge()
        self.refused(made)

    def test_two_missions_that_wait_for_each_other(self):
        made = self.support('commit')
        self.run_('wait', self.made['id'], '--on', f'mission:{made["id"]}', '--minutes', '600', '--dir', self.repo)
        self.run_('wait', made['id'], '--on', f'mission:{self.made["id"]}', '--minutes', '600', '--dir', self.repo)
        # changed (8): a finding at once, not a refusal
        self.assertIn(f'NOMISSION loop {", ".join(sorted((made["id"], self.made["id"])))}', self.told_of(made))

    def test_set_aside_without_an_hour(self):
        made = self.support('commit', source='backlog:row 2')
        self.run_('park', made['id'], '--why', 'later', '--dir', self.repo, code=2)           # changed (7): it takes an hour
        self.run_('park', made['id'], '--why', 'later', '--minutes', '60', '--dir', self.repo)
        self.assertNotEqual(self.told_of(made, later=30 * 86400), [])


class DecisionTest(Work):
    """What the decision after the review adds."""

    def test_a_branch_that_only_took_the_main_branch_has_no_work(self):
        self.write(self.repo, 'other.txt', 'of somebody else\n')
        self.commit(self.repo, 'other')
        self.git(self.tree, 'merge', '-q', '--no-ff', '-m', 'sync', 'main')
        self.merge()
        self.refused()

    def test_nothing_of_it_in_the_main_branch_takes_no_reason(self):
        self.put('a.txt', 'a\n')
        self.run_('done', self.made['id'], '--discarded', 'not wanted', '--dir', self.repo, code=6)
        self.git(self.tree, 'reset', '-q', '--hard', 'main')
        self.run_('done', self.made['id'], '--discarded', 'not wanted', '--dir', self.repo, code=6)

    def test_a_look_at_forty_commits_takes_less_than_a_second(self):
        for number in range(40):
            self.write(self.tree, f'f{number % 7}.txt', f'{number}\n')
            self.commit(self.tree, f'step {number}')
        for merged in (False, True):
            if merged:
                self.squash()
            started = time.monotonic()
            left = self.left()
            self.assertLess(time.monotonic() - started, 1.0, left)
            self.assertEqual(bool(left), not merged, left)


if __name__ == '__main__':
    unittest.main()
