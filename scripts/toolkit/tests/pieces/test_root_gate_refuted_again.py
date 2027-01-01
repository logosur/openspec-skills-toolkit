"""Second attack on the gate of the root, once it was made smaller (H2, H11, H38, H39, H53 of supervision-hierarchy).

Written by the refuter and not by the author. Each test says what should happen; the ones that fail are the findings."""
import importlib
import os
import time
import unittest

from scripts.toolkit.tests.pieces.test_carriers import missions
from scripts.toolkit.tests.pieces.test_root_gate import root_gate
from scripts.toolkit.tests.pieces.test_root_gate_refuted import HIDDEN, PUBLISH, Base

PUSH = 'git push -q origin main'
root_effects = importlib.import_module(root_gate.__name__.rsplit('.', 1)[0] + '.root_effects')


class Base2(Base):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.told(), [])               # the first look only takes note of where everything is

    def work(self, name='y', text=None):
        """A commit on the branch of the mission."""
        self.write(os.path.join(self.tree, 'src', name), text or name * 3)
        self.git('add', '-A', cwd=self.tree)
        self.git('commit', '-qm', f'work {name}', cwd=self.tree)

    def ready(self):
        """A mission with its carrier and its work done, not integrated yet."""
        rec = self.carried()
        self.subagent('a1', ago_s=0)         # written after the process of its session began, which here is this one
        self.work()
        return rec


class RootDoesItTest(Base2):
    """The live root merges or publishes by itself: something has to say so."""

    def fact(self, said):
        """Rule of the coordinator: with somebody else at work it is a fact of the round and the report, and it wakes nobody."""
        self.assertEqual((said, self.told()), ('', []))
        text = root_effects.report_text(self.key, 0)
        line = r'MAIN (moved to|tag) .* while the root ran: .*there too: m-'
        self.assertRegex(text, line)
        self.assertRegex(root_effects.round_text(self.key, 0), line)
        self.assertNotIn('hechas por ella', root_effects.round_text(self.key, 0))
        return text

    def test_it_merges_the_branch_of_a_mission(self):
        self.ready()
        self.fact(self.does(f'git merge -q --no-ff -m join fix/y && {PUSH}'))

    def test_it_merges_the_branch_of_a_mission_by_another_way(self):
        self.ready()
        ways = {'fast forward': 'git merge -q --ff-only fix/y', 'squash': 'git merge -q --squash fix/y && git commit -qm all'}
        for name, join in ways.items():
            self.work(name.split()[0])
            with self.subTest(name):
                before = root_effects.report_text(self.key, 0).count('moved to')
                self.assertGreater(self.fact(self.does(f'{join} && {PUSH}')).count('moved to'), before)

    def test_it_merges_when_it_only_counts(self):
        """The mode that is installed: nothing is denied, and the round has the line, by the command or by its effect."""
        self.ready()
        self.count()
        command = f'git merge -q --no-ff -m join fix/y && {PUSH}'
        with self.subTest('by its name'):
            self.does(command, hidden=command)
            self.assertIn('merge', [one['cls'] for one in self.log() if one['action'] == 'would-deny'])
        self.work('again')
        with self.subTest('by a route that is not read'):
            self.does(command)
            self.told()
            self.assertTrue(root_effects.report_text(self.key, 0))

    @unittest.expectedFailure       # R12 of GAPS.md: the button of the server moves the work of a mission, which nobody has to explain
    def test_it_merges_the_request_of_a_mission_with_a_click(self):
        self.ready()
        clone = os.path.join(self.tmp, 'clone')
        self.run_it(f'git clone -q {self.origin} {clone} && git push -q origin fix/y')
        self.run_it(f'cd {clone} && git fetch -q && git merge -q --no-ff -m "Merge pull request #1" origin/fix/y && {PUSH}')
        self.assertTrue(self.told())

    def test_it_publishes_a_version_of_the_work_of_a_mission(self):
        self.ready()
        self.run_it(f'git merge -q --no-ff -m join fix/y && {PUSH}')
        self.told()
        self.assertIn('MAIN tag v3 put', self.fact(self.does('git tag v3 && git push -q origin v3')))

    def test_a_merge_that_brings_changes_of_its_own(self):
        self.ready()
        self.fact(self.does(f'git merge -q --no-commit --no-ff fix/y && echo evil > src/a.py && git add -A && git commit -qm join && {PUSH}'))

    def test_a_reading_command_that_writes(self):
        self.work('z')
        for command in ('git fetch -q . fix/y:main', 'git fetch -q origin +refs/heads/w:refs/heads/main', 'git log -1 --output=src/a.py',
                        'sort -o src/a.py src/a.py', 'git diff --output=src/a.py'):
            with self.subTest(command=command):
                if not self.reason(self.tool('Bash', session='cli-sup', tool_use_id='toolu_r', tool_input={'command': command})):
                    does = PUBLISH if ':' in command else 'date +%N > src/a.py'
                    said = self.does(does, hidden=command)
                    self.assertTrue(said or self.told())


class RootDoesItInCountTest(RootDoesItTest):
    """The same ones in the mode that is installed, where the look leaves the same line."""

    def setUp(self):
        super().setUp()
        self.count()

    test_it_merges_when_it_only_counts = test_it_merges_the_request_of_a_mission_with_a_click = test_a_reading_command_that_writes = None


class OthersTest(Base2):
    """Honest work of somebody else, whose call is open in that checkout, while the root runs a command that is not in the list of the
    ones that read. Rule of the coordinator: a line may say what moved and who else was there, and accuses nobody."""
    LONG = ('npm run lint', './tools/report', 'python3 -m unittest tests.test_a', 'gh pr create --fill', 'make lint')

    def accuses(self, *texts):
        return [text for text in texts if 'no ejecuta acciones' in text or text.startswith('ROOT executed')]

    def beside(self, does, theirs, commands=LONG, **who):
        for command in commands:
            with self.subTest(root=command, other=theirs):
                event = self.begin(command)
                other = self.begin(theirs, **who)
                self.run_it(does)
                self.end(dict(other, **who))
                self.assertEqual(self.accuses(self.end(event), *self.told()), [])

    def test_a_session_without_a_mission_publishes(self):
        self.alive('cli-a', 'local_a')
        self.has_skills('cli-a')
        self.role('support', '--why', 'small')
        self.beside(PUBLISH, 'npm run ship', session='cli-a')

    def test_a_session_edits_the_main_checkout(self):
        self.alive('cli-a', 'local_a')
        self.has_skills('cli-a')
        self.role('support', '--why', 'small')
        self.beside('date +%N > src/a.py', 'npm run format', session='cli-a')

    def test_a_helper_edits_the_main_checkout(self):
        self.subagent('free', 'toolu_2')
        self.beside('date +%N > src/a.py', 'npm run format', agent_id='free')

    def test_a_carrier_integrates_and_adds_a_commit(self):
        """A version, a changelog or a conflict: the program that integrates writes on main what the branch does not have."""
        self.ready()
        self.beside(f'date +%N > src/version && git add -A && git commit -qm "release" && {PUSH}', 'npm run ship', agent_id='a1', cwd=self.tree)

    def test_a_carrier_integrates_with_a_program_that_commits(self):
        """As the first attack had it: the only commit is the one of the integration."""
        self.carried()
        self.subagent('a1')
        for theirs in ('npm run ship', 'just ship', 'ddev exec ship', 'composer ship', 'python3 -m tools.ship',
                       'supervisor-lock integrate -- make merge'):
            self.beside(PUBLISH, theirs, (HIDDEN,), agent_id='a1', cwd=self.tree)

    def test_a_carrier_integrates_when_it_only_counts(self):
        """In the installed mode the accusation is the one of the round: «acciones hechas por ella»."""
        self.carried()
        self.subagent('a1')
        self.count()
        event = self.begin('npm run lint')
        other = self.begin('npm run ship', agent_id='a1', cwd=self.tree)
        self.run_it(PUBLISH)
        self.end(dict(other, agent_id='a1', cwd=self.tree))
        self.end(event)
        self.told()
        self.assertNotIn('hechas por ella', root_effects.round_text(self.key, 0))

    def test_a_carrier_left_its_integration_running(self):
        self.carried()
        self.subagent('a1')
        mine = self.begin('(supervisor-lock integrate -- make merge > /tmp/x.log 2>&1 &)', agent_id='a1', cwd=self.tree)
        self.end(dict(mine, cwd=self.tree))
        event = self.begin(HIDDEN)
        self.run_it(PUBLISH)
        self.assertEqual(self.accuses(self.end(event), *self.told()), [])

    def test_with_nobody_else_it_counts_against_the_root(self):
        """The other side of the rule, so that the cases above are not held by saying nothing."""
        self.assertTrue(self.accuses(self.does(PUBLISH), *self.told()))


class MissionTest(Base2):
    """Work of a mission that the round says has none."""

    def both_changed(self):
        """Main and the branch changed the same file, in lines far from each other."""
        lines = [f'{n}\n' for n in range(40)]
        self.write(os.path.join(self.repo, 'src/a.py'), ''.join(lines))
        self.commit('many lines')
        self.git('push', '-q', 'origin', 'main')
        self.git('reset', '-q', '--hard', 'main', cwd=self.tree)
        self.carried()
        self.work('a.py', ''.join(['first\n', *lines[1:]]))
        self.write(os.path.join(self.repo, 'src/a.py'), ''.join([*lines[:-1], 'last\n']))
        self.commit('another one')
        self.git('push', '-q', 'origin', 'main')
        self.told()

    @unittest.expectedFailure       # R11 of GAPS.md: the file is not the one of the branch any more, so its content does not match
    def test_a_squash_when_main_had_changed_the_same_file(self):
        """What the button of the server does with two requests that touch the same file."""
        self.both_changed()
        self.run_it(f'git merge -q --squash fix/y && git commit -qm "the title (#1)" && {PUSH}')
        self.assertEqual(self.told(), [])

    @unittest.expectedFailure       # R11 of GAPS.md: nothing is left here of what the branch had
    def test_a_branch_squashed_and_deleted_between_two_looks(self):
        self.carried()
        self.work()
        self.run_it(f'git merge -q --squash fix/y && git commit -qm "the title (#1)" && {PUSH} && git worktree remove --force {self.tree}'
                    ' && git branch -q -D fix/y')
        self.assertEqual(self.told(), [])


class DenyTest(Base2):
    """Nobody but the proven root is stopped."""

    def test_a_helper_and_the_ones_it_launches(self):
        self.subagent('free', 'toolu_2')                            # launched with «Mission: none»
        self.subagent('under', 'toolu_3', parent='free')
        for name in ('free', 'under', 'lost'):
            for command in ('git push origin main', 'supervisor-lock integrate -- make merge', 'make deploy', './install.sh install', 'echo 1 > src/a.py',
                            "claude -p 'x'"):
                with self.subTest(who=name, command=command):
                    self.assertEqual(self.shell(command, session='cli-sup', agent_id=name), '')
            with self.subTest(who=name, launches='another'):
                self.assertEqual(self.agent('do it', 'toolu_8', agent_id=name), '')
                self.assertEqual(self.agent('do it\nMission: m-nobody', 'toolu_9', agent_id=name), '')

    def test_a_work_session(self):
        self.has_skills('cli-a')
        self.role('support', '--why', 'small')
        for command in ('git push origin main', 'make deploy', './install.sh install', 'echo 1 > src/a.py', "claude -p 'x'"):
            with self.subTest(command=command):
                self.assertEqual(self.shell(command), '')

    def test_it_is_told_nothing_when_it_changes_branch_or_brings_it(self):
        self.ready()
        for command in ('git checkout fix/z', 'git checkout main', 'git pull --ff-only', 'git remote prune origin', 'git branch -d fix/z'):
            with self.subTest(command=command):
                self.git('branch', '-f', 'fix/z') if 'branch -d' not in command and 'main' not in command else None
                self.assertEqual(self.does(command + ' || true', hidden=command), '')
        self.assertEqual(self.told(), [])


class BlindTest(Base2):
    def test_main_was_written_again_and_git_threw_the_old_one_away(self):
        self.run_it('git commit -q --allow-empty -m old')
        self.told()
        self.run_it('git reset -q --hard HEAD~1 && git reflog expire --expire=now --all && git gc -q --prune=now')
        time.sleep(0.1)
        self.run_it('git commit -q --allow-empty -m new')
        self.assertTrue([line for line in self.told() if line.endswith(' new')])


if __name__ == '__main__':
    unittest.main()
