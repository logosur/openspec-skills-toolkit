"""`supervisor-lock integrate` by who carries a mission (H9 of supervision-hierarchy, and subproject-work)."""
import json
import os
import subprocess
import sys
import time

from scripts.toolkit.tests.pieces.test_carriers import CarrierBase, missions
from scripts.toolkit.tests.pieces.test_supervised_skills_gate import ENTRY

LINE = 'print("ran")'


class IntegrateBase(CarrierBase):
    def start(self, program=LINE, session='cli-a', folder=None, timeout=90):
        return subprocess.Popen([sys.executable, ENTRY, 'integrate', '--dir', folder or self.tree, '--session', session, '--timeout',
                                 str(timeout), '--', sys.executable, '-c', program], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, env=self.env, cwd=self.tmp)

    def end(self, process):
        out, err = process.communicate(timeout=100)
        return process.returncode, out.strip(), err

    def runs(self, *args, **kw):
        code, out, err = self.end(self.start(*args, **kw))
        self.assertEqual((code, out), (0, 'ran'), err)

    def refused(self, code, *words, **kw):
        found, out, err = self.end(self.start(**kw))
        self.assertEqual((found, out), (code, ''), err)
        for one in (*words, 'the command did not start'):
            self.assertIn(one, err)

    def holder(self, session='local_sup', folder=None):
        """(process, how to end it) of one that holds the turn until it is told."""
        began, go = os.path.join(self.tmp, 'began'), os.path.join(self.tmp, 'go')
        process = self.start(f'import os, time\nopen({began!r}, "w").close()\nwhile not os.path.exists({go!r}): time.sleep(.05)\n'
                             'print("held")', session, folder or self.repo)
        self.until(lambda: os.path.exists(began))
        return process, lambda: open(go, 'w').close()

    def until(self, what, seconds=80):
        end = time.monotonic() + seconds
        while not what():
            self.assertLess(time.monotonic(), end, 'it never happened')
            time.sleep(.05)

    def waiting(self, **kw):
        """One that has said that it waits for its turn."""
        process = self.start(**kw)
        said = process.stderr.readline()
        self.assertIn('INTEGRATE', said)
        return process


class WhoTest(IntegrateBase):
    def test_a_session_that_carries_it(self):
        self.carried('session', 'cli-a', host=None)
        self.runs()
        self.runs(session='local_a')
        self.runs(folder=os.path.join(self.tree, 'src'))

    def test_a_subagent_hosted_by_the_session(self):
        """Its command says the identifier of the session, whichever of the two it knows."""
        self.carried(host='cli-a')
        self.runs()
        self.runs(session='local_a')

    def test_a_launch_not_seen_yet(self):
        rec = self.mission()
        missions.update(self.key, rec['id'], lambda one: missions.set_pending(one, 'toolu_1', host='cli-a', alive=None, started=True,
                                                                              now=time.time()))
        self.runs()

    def test_another_folder(self):
        rec = self.carried('session', 'cli-a', host=None)
        for folder in (self.repo, self.worktree('fix/z')):
            self.refused(2, 'WRONG SCOPE', rec['id'], self.tree, folder=folder)

    def test_neither_the_lock_nor_a_mission(self):
        self.refused(5, 'NOT OWNER', 'needs a mission')
        self.carried('session', 'cli-other', host=None)
        self.refused(5, 'NOT OWNER', 'nor carries')

    def test_a_mission_that_is_not_open(self):
        rec = self.carried('session', 'cli-a', host=None)
        missions.update(self.key, rec['id'], lambda one: one.update(state='done'))
        self.refused(5, 'needs a mission')

    def test_the_owner_of_the_lock_as_before(self):
        self.runs(session='local_sup', folder=self.repo)
        self.runs(session='local_sup')

    def test_a_store_that_cannot_be_read(self):
        """Nobody is taken for a carrier, and who owns the lock goes on."""
        self.carried('session', 'cli-a', host=None)
        path = os.path.join(self.sup, 'missions', self.key)
        for name in os.listdir(path):
            if name.endswith('.json'):
                self.write(os.path.join(path, name), '{')
        self.refused(5, 'NOT OWNER')
        self.runs(session='local_sup', folder=self.repo)


class TurnTest(IntegrateBase):
    def test_one_waits_for_the_other(self):
        """What was accepted before the wait is accepted after it."""
        self.carried('session', 'cli-a', host=None)
        first, go = self.holder()
        second = self.waiting()
        self.assertIsNone(second.poll())
        go()
        self.assertEqual(self.end(first)[:2], (0, 'held'))
        self.assertEqual(self.end(second)[:2], (0, 'ran'))

    def test_the_mission_ends_while_it_waits(self):
        rec = self.carried('session', 'cli-a', host=None)
        first, go = self.holder()
        second = self.waiting()
        missions.update(self.key, rec['id'], lambda one: one.update(state='done'))
        go()
        self.end(first)
        code, out, err = self.end(second)
        self.assertEqual((code, out), (5, ''))
        self.assertIn('lost its right to integrate while waiting', err)

    def test_the_code_of_the_command_and_the_turn_after_it(self):
        self.carried('session', 'cli-a', host=None)
        self.assertEqual(self.end(self.start('raise SystemExit(7)'))[0], 7)
        self.runs(timeout=1)

    def test_the_tip_of_the_branch_is_kept_before_it_is_deleted(self):
        rec = self.carried('session', 'cli-a', host=None)
        self.write(os.path.join(self.tree, 'src/new.py'), '1\n')
        self.commit('work', cwd=self.tree)
        tip = self.git('rev-parse', 'fix/y').strip()
        git = ['git', '-C', self.repo]
        program = f'import subprocess\nfor one in ({git + ["merge", "-q", "--ff-only", "fix/y"]!r}, ' \
                  f'{git + ["worktree", "remove", "--force", self.tree]!r}, {git + ["branch", "-D", "-q", "fix/y"]!r}):\n' \
                  '    subprocess.run(one, check=True)'
        code, _out, err = self.end(self.start(program))
        self.assertEqual(code, 0, err)
        self.assertEqual(self.git('branch', '--list', 'fix/y'), '')
        progress = self.get(rec).get('progress') or {}
        self.assertEqual((progress.get('tip'), progress.get('own')), (tip, [tip]))
