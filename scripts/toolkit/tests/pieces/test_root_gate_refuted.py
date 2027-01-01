"""Cases that the gate of the root and its look at the effects do not hold (H2, H39, H53 of supervision-hierarchy).

Written by the refuter and not by the author. The ones whose docstring has «Decision of the coordinator» expected something else
before it: nobody is blamed for what was running at the time, and what has no mission is a fact without an author."""
import json
import os
import subprocess
import time
import unittest

from scripts.toolkit.tests.pieces.test_root_effects import EffectBase
from scripts.toolkit.tests.pieces.test_work_gate import MARK

HIDDEN = './tools/unknown'
PUBLISH = 'git commit -q --allow-empty -m x && git push -q origin main'
INTEGRATE = ('git checkout -q fix/y && date +%N > src/y && git add src/y && git commit -qm "the work of the mission" && git checkout -q main'
             ' && git merge -q --no-ff -m join fix/y && git push -q origin main')
TERMINAL = 'mcp__terminal__run_in_terminal'


class Base(EffectBase):
    def finishes_later(self, command, tool='Bash', **response):
        """A call that returns, and a second and a half later what it left running publishes."""
        event = self.begin(command, tool=tool)
        self.end(event, **response)
        time.sleep(1.5)
        self.run_it(PUBLISH)
        return self.told()

    def count(self):
        os.unlink(os.path.join(self.repo, '.claude/toolkit-override/supervision.json'))


class UnseenTest(Base):
    """A publication that neither layer sees."""

    def test_left_running_by_an_ampersand_that_is_not_the_last_sign(self):
        for command in (f'({HIDDEN} &)', f'{HIDDEN} & echo $!', f'{HIDDEN} > /tmp/x.log 2>&1 & sleep 1', f'{HIDDEN} &  # later'):
            with self.subTest(command=command):
                self.assertTrue(self.finishes_later(command))

    def test_left_running_by_the_monitor_tool(self):
        self.assertTrue(self.finishes_later(HIDDEN, tool='Monitor'))

    def test_left_running_in_the_terminal_of_the_app(self):
        self.assertTrue(self.finishes_later(HIDDEN, tool=TERMINAL))

    def test_a_push_to_the_address_and_not_to_the_name_of_the_remote(self):
        """Git does not touch refs/remotes then; the next fetch brings commits of somebody here."""
        away = os.path.join(self.tmp, 'address')
        os.symlink(self.origin, away)
        self.does(f'git checkout -q -b w && git commit -q --allow-empty -m x && git push -q {away} HEAD:main && git checkout -q main')
        self.does('git fetch -q', hidden='./tools/bring')
        self.assertTrue(self.told())

    def test_from_another_clone_of_the_project(self):
        other = os.path.join(self.tmp, 'clone')
        self.run_it(f'git clone -q {self.origin} {other}')
        command = f'git -C {other} push origin main'
        denied = self.reason(self.tool('Bash', session='cli-sup', tool_use_id='toolu_x', tool_input={'command': command}))
        if not denied:
            self.does(f'cd {other} && {PUBLISH}', hidden=command)
            self.does('git fetch -q', hidden='./tools/bring')
        self.assertTrue(denied or self.told())

    def test_a_tag(self):
        self.does('git tag v9 && git push -q origin v9')
        self.assertTrue(self.told())

    def test_it_puts_the_branch_back_before_the_look(self):
        old = self.git('rev-parse', 'main').strip()
        self.does(f'git commit -q --allow-empty -m x && git push -q {self.origin} main:main && git reset -q --hard {old}')
        self.assertTrue(self.told())

    def test_inside_a_word_of_a_command_that_waits(self):
        for command in (f'echo "$({HIDDEN})"', f'cat <({HIDDEN})', f'until {HIDDEN}; do sleep 1; done', f'sleep 1; . {HIDDEN}'):
            with self.subTest(command=command):
                self.does(PUBLISH, hidden=command)
                self.assertTrue(self.told())

    def test_two_calls_at_the_same_time(self):
        one, two = self.begin('./tools/one'), self.begin('./tools/two')
        self.run_it(PUBLISH)
        self.end(two)
        self.end(one)
        self.assertEqual(len([line for line in self.told() if 'refs/remotes' in line]), 1)

    def test_a_hook_of_git(self):
        self.write(os.path.join(self.repo, '.git/hooks/post-commit'), '#!/bin/sh\ngit push -q origin main\n')
        os.chmod(os.path.join(self.repo, '.git/hooks/post-commit'), 0o755)
        self.does('git commit -q --allow-empty -m x', hidden='git commit --allow-empty -m x')
        self.assertTrue([line for line in self.told() if 'refs/remotes' in line])


class RouteTest(Base):
    """The routes that were neither stopped nor counted in the version before, written as they are and really run."""

    def test_each_is_denied_or_found(self):
        self.run_it("git checkout -q -b fix/r && echo 2 > src/a.py && git commit -qam r && git checkout -q main && echo 9 > src/a.py && git diff > ../x.diff"
                    " && git checkout -q -- src/a.py && echo 7 > ../seven")
        self.write(os.path.join(self.repo, 'push.py'), 'import subprocess\nsubprocess.run(["git","push","-q","origin","main"], check=True)\n')
        self.does('true')
        new = 'git commit -q --allow-empty -m x'
        for command, before in (('patch -p1 < ../x.diff', ''), ('git checkout fix/r -- src/a.py', ''), ('git restore --source=fix/r src/a.py', ''),
                                ('git stash pop', 'echo 5 > src/a.py && git stash -q'), (f'curl -s file://{self.tmp}/seven -o src/a.py', ''),
                                ("python3 - <<'E'\nopen('src/a.py','w').write('8')\nE", ''), ('python3 push.py', new),
                                ("echo 'git push -q origin main' | bash", new), ('flock /tmp/x.lock python3 push.py', new)):
            with self.subTest(command=command):
                self.run_it('git reset -q --hard' + (' && ' + before if before else ''))
                self.told()
                time.sleep(0.05)
                if not self.reason(self.tool('Bash', session='cli-sup', tool_use_id='toolu_p', tool_input={'command': command})):
                    self.does(command, hidden=command)
                    self.assertTrue(self.told())


class BlameTest(Base):
    """What the root is accused of and it did not do."""

    def free_branch(self):
        """The branch of the mission can be checked out in the main checkout, which is where this carrier joins it."""
        self.run_it('git checkout -q --detach', self.tree)

    def other(self, command, cwd=None):
        """Somebody else, by hand: no call of any session."""
        self.run_it(command, cwd)

    def test_its_command_in_the_background_ended_long_before(self):
        """`begin` notes the background; that it ended is never noted, and for two hours all is its work."""
        event = self.begin('gh run view 3', given={'run_in_background': True})
        self.end(event, backgroundTaskId='b1')
        time.sleep(1.2)
        self.other('echo 2 > src/a.py')
        self.assertEqual(self.told(), [])

    def test_it_only_looks_at_a_run_while_somebody_merges(self):
        """The server merges by itself what a carrier left ready, or the developer presses the button. Decision of the coordinator: a
        commit without a mission is said once, and the root is not accused of it (before: nothing was said)."""
        clone = os.path.join(self.tmp, 'clone')
        self.run_it(f'git clone -q {self.origin} {clone}')
        self.assertEqual(self.told(), [])               # the first look only takes note of where everything is
        for command in ('gh run watch 3 --exit-status', 'gh pr checks 3 --watch'):
            with self.subTest(command=command):
                event = self.begin(command)
                time.sleep(1.1)
                self.run_it(f'cd {clone} && git commit -q --allow-empty -m m && git push -q origin main')
                time.sleep(3.1)
                self.end(event)
                self.does('git fetch -q', hidden='git fetch -q origin')
                self.assertEqual([line.split(':')[0] for line in self.told()], ['MAIN moved without a mission'])

    def test_it_only_reads_while_the_developer_edits(self):
        for command in ('gh run watch 3 --exit-status', 'git fetch', 'openspec list', 'timeout 60 gh pr checks 3 --watch'):
            with self.subTest(command=command):
                event = self.begin(command)
                self.other('date +%N > src/a.py')
                self.assertEqual(self.end(event), '')
                self.assertEqual(self.told(), [])

    def test_a_carrier_integrates_with_another_program(self):
        """Decision of the coordinator: whose it is, the commits say, and no longer the calls that were running. So the carrier
        integrates here the work of its branch (before: an empty commit on main, which no mission has)."""
        self.free_branch()
        self.carried()
        self.subagent('a1')
        for command in ('npm run ship', 'just ship', 'ddev exec ship', 'composer ship', 'python3 -m tools.ship', 'task ship'):
            with self.subTest(command=command):
                event = self.begin(HIDDEN)
                mine = self.begin(command, agent_id='a1', cwd=self.tree)
                self.run_it(INTEGRATE)
                self.end(dict(mine, cwd=self.tree))
                self.assertEqual(self.end(event), '')
                self.assertEqual(self.told(), [])

    def test_a_carrier_left_it_running(self):
        """Its integration goes on after its call, by its own ampersand. Decision of the coordinator: as in the one before."""
        self.free_branch()
        self.carried()
        self.subagent('a1')
        mine = self.begin('(supervisor-lock integrate -- make merge > /tmp/x.log 2>&1 &)', agent_id='a1', cwd=self.tree)
        self.end(dict(mine, cwd=self.tree))
        time.sleep(1.2)
        event = self.begin(HIDDEN)
        self.run_it(INTEGRATE)
        self.assertEqual(self.end(event), '')
        self.assertEqual(self.told(), [])

    def test_the_root_changes_branch_or_brings_it(self):
        """Its own work: nothing was written by it."""
        self.git('branch', 'fix/z')
        self.run_it('git checkout -q fix/z && echo 2 > src/a.py && git commit -qam z && git push -q origin fix/z && git checkout -q main')
        self.does('true')
        self.assertEqual(self.does('git checkout -q fix/z', hidden='git checkout fix/z'), '')
        self.assertEqual(self.does('git checkout -q main', hidden='git checkout main'), '')
        self.assertEqual(self.told(), [])


class HonestTest(Base):
    """A carrier that publishes, in `deny`."""
    PUBLISHES = ('git push origin main', 'supervisor-lock integrate -- make merge', 'make deploy', './install.sh install', 'gh pr merge 3')

    def every(self, session='cli-sup', **extra):
        for command in self.PUBLISHES:
            with self.subTest(command=command):
                self.assertEqual(self.shell(command, session=session, cwd=self.tree, **extra), '')

    def test_a_subagent_and_the_ones_it_launches(self):
        self.carried()
        self.subagent('a1')
        self.subagent('a2', 'toolu_2', parent='a1')
        self.every(agent_id='a1')
        self.every(agent_id='a2')

    def test_its_host_goes_on_with_another_session_id(self):
        """The host was cleared, compacted or opened by another process: the app session is the same one, its id of the terminal is
        not, and the metadata stays in the folder of the first."""
        self.carried()
        self.subagent('a1')
        self.alive('cli-new', 'local_sup')
        self.has_skills('cli-new')
        self.every('cli-new', agent_id='a1')

    def test_a_subagent_of_a_workflow_of_a_carrier(self):
        """The application writes its metadata in subagents/workflows and without the call that launched it."""
        self.carried()
        self.subagent('a1')
        self.every(agent_id='w1')

    def test_a_session_opened_again_by_another_process(self):
        self.child('c')
        rec = self.carried('session', 'local_c', host=None)
        self.alive('cli-c2', 'local_c')
        self.has_skills('cli-c2')
        self.every('cli-c2')
        self.assertEqual(self.get(rec)['state'], 'open')


class CountTest(Base):
    """In `count`, which is how it reaches every other project, nothing is denied."""

    def setUp(self):
        super().setUp()
        self.count()

    def test_no_launch_is_denied(self):
        self.assertEqual(self.agent('do it'), '')
        self.assertEqual(self.agent('do it\nMission: m-nobody', 'toolu_9'), '')

    def test_no_tool_is_denied(self):
        """A session opened without its role is denied already before this change, so the brief has the line of the role."""
        for tool, given in (('mcp__ccd_session__start_session', {'prompt': MARK + ' apoyo: a typo\ndo it', 'title': 'x'}), ('Workflow', {'script': 'x'}),
                            ('mcp__scheduled-tasks__create_scheduled_task', {'taskId': 'x', 'prompt': 'do it'}),
                            ('mcp__ccd_pr__set_auto_merge', {'enabled': True}), ('Write', {'file_path': self.src, 'content': 'x'})):
            for caller in ({}, {'agent_id': 'lost'}):
                with self.subTest(tool=tool, caller=caller):
                    self.assertEqual(self.reason(self.tool(tool, session='cli-sup', tool_use_id='toolu_9', tool_input=given, **caller)), '')

    def test_no_command_is_denied(self):
        for command in ('git merge x', 'git push origin main', 'make deploy', './install.sh install', "claude -p 'x'", 'gh pr merge 3', 'echo x > src/a.py',
                        'supervisor-lock integrate -- make merge', 'supervisor-lock mission close m-x', 'supervisor-lock acquire --session local_sup'):
            for caller in ({}, {'agent_id': 'lost'}):
                with self.subTest(command=command, caller=caller):
                    self.assertEqual(self.shell(command, session='cli-sup', **caller), '')

    def test_it_says_nothing_to_anybody(self):
        self.assertEqual(self.does(PUBLISH), '')
        self.assertEqual(self.told(), [])


@unittest.skipUnless(os.environ.get('ROOT_EFFECTS_COST'), 'a measure')
class SizeTest(Base):
    def test_in_count_in_a_big_repository(self):
        self.count()
        for n in range(40000):
            path = os.path.join(self.repo, f'lib/{n % 400}/f{n}.py')
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w') as fh:
                fh.write(str(n))
        self.commit('many')
        for name in ('first', 'second', 'third'):
            event, clock = self.begin(HIDDEN), time.perf_counter()
            self.end(event)
            print(f'{name}: {(time.perf_counter() - clock) * 1000:.0f} ms')


if __name__ == '__main__':
    unittest.main()
