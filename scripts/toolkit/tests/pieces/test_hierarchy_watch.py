"""The watcher of the root under the supervision hierarchy (H25): in every phase it ends only with the events of guard.

Synthetic machine only: a throwaway HOME, made-up session records and no desktop notice command.
"""
import glob
import json
import os
import subprocess
import sys
import time
from datetime import datetime

from scripts.toolkit.tests.pieces.test_supervisor_lock import ENTRY, Base


class WatchBase(Base):
    """One repository, a lock held by `local_sup`, and session records this test writes."""

    def setUp(self):
        super().setUp()
        self.app = self.mkdir('app')
        self.cli = self.mkdir('cli-sessions')
        self.env.update(SUPERVISOR_NUDGE='', SUPERVISOR_NOTIFY='', SUPERVISOR_SESSIONS_DIR=self.cli,
                        SUPERVISOR_APP_SESSIONS_GLOB=os.path.join(self.app, '*', '*', 'local_*.json'))
        self.repo_dir = self.repo('proj')

    def acquire(self, *extra, session='local_sup', directory=None):
        r = self.run_cli('acquire', '--dir', directory or self.repo_dir, '--session', session, *extra)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def configure(self, **values):
        with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
            json.dump(values, fh)

    def session(self, local, turns=3, status='idle', cwd=None):
        """A live CLI record (this test's pid) and the app record with its turn count."""
        with open(os.path.join(self.cli, f'cli-{local}.json'), 'w') as fh:
            json.dump({'sessionId': f'cli-{local}', 'hostSessionId': local, 'cwd': cwd or self.repo_dir,
                       'pid': os.getpid(), 'status': status, 'name': local}, fh)
        folder = os.path.join(self.app, 'acct', 'org')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, local + '.json'), 'w') as fh:
            json.dump({'sessionId': local, 'cliSessionId': f'cli-{local}', 'cwd': cwd or self.repo_dir,
                       'lastActivityAt': int(time.time() * 1000), 'title': local, 'completedTurns': turns}, fh)

    def watch(self, *extra, owner='local_sup', during=None, timeout='3', directory=None):
        """Run the watcher; `during()` runs after its first snapshot and before its first poll. Its stdout lines."""
        ready, hold = os.path.join(self.tmp, 'ready'), os.path.join(self.tmp, 'hold')
        for path in (ready, hold):
            if os.path.exists(path):
                os.remove(path)
        args = [sys.executable, ENTRY, 'wait', '--dir', directory or self.repo_dir, '--owner', owner,
                '--interval', '0.2', '--timeout', timeout, *extra]
        open(hold, 'w').close()
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=self.tmp,
                                env=dict(self.env, SUPERVISOR_WAIT_READY=ready, SUPERVISOR_WAIT_HOLD=hold))
        try:
            deadline = datetime.now().timestamp() + 30
            while not os.path.exists(ready) and proc.poll() is None and datetime.now().timestamp() < deadline:
                subprocess.run(['sleep', '0.05'])
            if during is not None:
                during()
            os.remove(hold)
            out, err = proc.communicate(timeout=60)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        self.assertEqual(proc.returncode, 0, err)
        return out.splitlines()

    @staticmethod
    def words(lines):
        return [line.split(' ', 1)[0] for line in lines]


class RootWatcherFilterTest(WatchBase):
    def setUp(self):
        super().setUp()
        self.session('local_work', turns=3, status='busy')
        self.acquire()
        self.watch(timeout='1')     # what already belongs to no mission is told here, once

    def ends_a_turn(self):
        self.session('local_work', turns=4, status='idle')

    def test_a_turn_that_ends_does_not_wake_the_root_in_a_cycle(self):
        lines = self.watch('--all-idle-after', '0.1', during=self.ends_a_turn)
        self.assertEqual(self.words(lines), ['TIMEOUT'], lines)

    def test_an_event_of_guard_still_wakes_it_without_the_rest(self):
        def both():
            self.ends_a_turn()
            self.session('local_new')
        lines = self.watch(during=both)
        self.assertEqual(lines, ['NEW local_new', 'NOMISSION session local_new'])

    def test_events_ready_together_come_in_one_wake(self):
        def two():
            self.session('local_new')
            self.session('local_other')
        self.assertEqual(self.watch(during=two), ['NEW local_new', 'NEW local_other', 'NOMISSION session local_new',
                                                  'NOMISSION session local_other'])

    def test_off_gives_back_the_turns(self):
        self.configure(hierarchy='off')
        lines = self.watch(during=self.ends_a_turn)
        self.assertIn('TURN local_work 3->4', lines)
        self.assertIn('STATUS local_work busy->idle', lines)

    def test_a_watcher_that_holds_no_lock_is_as_before(self):
        lines = self.watch(owner='local_nobody', during=self.ends_a_turn)
        self.assertIn('TURN local_work 3->4', lines)


class RootFindingsTest(WatchBase):
    def setUp(self):
        super().setUp()
        self.session('local_work', turns=3, status='busy')
        self.acquire()

    def test_what_belongs_to_no_mission_ends_the_wait_once(self):
        self.assertEqual(self.watch(), ['NOMISSION session local_work'])
        self.assertEqual(self.words(self.watch(timeout='1')), ['TIMEOUT'])

    def test_what_the_root_did_itself_ends_the_wait_once(self):
        """H53: a finding that is already written down; how it is found is in test_root_effects."""
        self.watch(timeout='1')
        lock, = glob.glob(os.path.join(self.tmp, '**', 'locks', '*.json'), recursive=True, include_hidden=True)
        folder, key = os.path.join(os.path.dirname(os.path.dirname(lock)), 'root-gate'), os.path.basename(lock)[:-len('.json')]
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, key + '.effects.jsonl'), 'w') as fh:
            fh.write(json.dumps({'at': 1, 'what': 'file', 'ref': 'a.py', 'who': 'root', 'command': './x', 'sign': 's', 'files': 1}) + '\n')
        self.configure(root_executes='count')
        self.assertEqual(self.words(self.watch(timeout='1')), ['TIMEOUT'])
        os.unlink(os.path.join(folder, key + '.told.json'))
        self.configure(root_executes='deny')
        self.assertRegex(self.watch()[0], r'^ROOT executed file a\.py at \d\d:\d\d: \./x$')
        self.assertEqual(self.words(self.watch(timeout='1')), ['TIMEOUT'])

    def test_off_says_nothing_of_missions(self):
        self.configure(hierarchy='off')
        self.assertEqual(self.words(self.watch(timeout='1')), ['TIMEOUT'])


class ProofFindingsTest(WatchBase):
    """What was changed by hand or renewed without end comes to the root."""

    def setUp(self):
        super().setUp()
        self.session('local_work', turns=3, status='busy')
        self.acquire()

    def mission(self, goal, ref):
        r = self.run_cli('mission', 'open', '--goal', goal, '--source', ref, '--finish', 'commit', '--dir', self.repo_dir)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout.split('OPENED ')[1].split()[0]

    def edit(self, mission_id, change):
        store = os.path.join(self.home, '.claude', 'supervisor')
        path = next(os.path.join(top, name) for top, _dirs, names in os.walk(self.env.get('SUPERVISOR_LOCK_HOME', store))
                    for name in names if name == mission_id + '.json')
        with open(path) as fh:
            rec = json.load(fh)
        change(rec)
        with open(path, 'w') as fh:
            json.dump(rec, fh)

    def lines(self):
        return [line for line in self.watch(timeout='2') if not line.startswith(('TIMEOUT', 'CLOCK'))]

    def test_closed_by_hand_is_a_finding_and_closed_by_the_command_is_not(self):
        by_hand, by_command = self.mission('one', 'backlog:row 1'), self.mission('two', 'backlog:row 2')
        self.edit(by_hand, lambda rec: rec.update(state='closed'))
        r = self.run_cli('mission', 'close', by_command, '--why', 'not wanted', '--dir', self.repo_dir)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = '\n'.join(self.lines())
        self.assertIn(f'MISSION {by_hand} closed without proof', out)
        self.assertNotIn(by_command, out)

    def test_two_missions_of_one_session_and_a_wait_renewed_without_progress(self):
        first, second = self.mission('one', 'backlog:row 1'), self.mission('two', 'backlog:row 2')
        for one in (first, second):                      # only a hand can write it: the command refuses
            self.edit(one, lambda rec: rec.update(carrier={'kind': 'session', 'id': 'local_work', 'host': None}))
        self.assertIn(f'NOMISSION twice local_work {", ".join(sorted((first, second)))}', self.lines())
        other = self.mission('three', 'backlog:row 3')
        for number in (1, 2):
            r = self.run_cli('mission', 'wait', other, '--on', f'mission:{first}', '--minutes', '60', '--dir', self.repo_dir)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            said = f'MISSION {other} waited {number} times without progress'
            self.assertEqual(said in self.lines(), number == 2)

    def test_a_commit_that_changes_nothing_does_not_move_an_order(self):
        def git(*args):
            subprocess.run(['git', '-C', self.repo_dir, '-c', 'user.name=t', '-c', 'user.email=t@t', *args], check=True,
                           env=self.env, capture_output=True)
        git('branch', 'fix/order')
        made = self.mission('his order', 'order:message 1')
        ago = time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(time.time() - 5 * 3600))
        self.edit(made, lambda rec: (rec.update(opened=ago, branch='fix/order'),
                                     rec['progress'].update(at=ago, print='commit=- tasks=0 steps=- proofs=0 files=-')))
        git('checkout', '-q', 'fix/order')
        git('commit', '-q', '--allow-empty', '-m', 'look alive')
        self.assertIn(f'ORDER {made} idle', '\n'.join(self.lines()))

    def test_the_role_of_a_session_that_says_one_thing_and_does_another_and_of_one_with_none(self):
        def role(session):
            r = self.run_cli('role', '--session', session)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            return r.stdout.splitlines()[-1]
        self.session('local_none')
        self.assertIn('en el proyecto: none', role('local_none'))
        r = self.run_cli('role', 'support', '--why', 'only looking',
                         env={'CLAUDE_CODE_SESSION_ID': 'cli-local_work', 'CLAUDE_CODE_HOST_SESSION_ID': 'local_work'})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        mine = self.mission('the feature it does', 'backlog:row 1')
        self.edit(mine, lambda rec: rec.update(kind='feature',
                                               carrier={'kind': 'session', 'id': 'local_work', 'host': None}))
        said = role('local_work')                       # what it declared gives way to what it was given
        self.assertIn('en el proyecto: feature', said)
        self.assertIn(mine, said)
        self.assertIn('NOMISSION session local_none', self.lines())


class ScopeWatcherTest(WatchBase):
    def test_the_supervisor_of_a_scope_is_not_the_root(self):
        area = self.mkdir('proj/marketing')
        self.configure(subprojects={'proj': {'marketing': {'paths': ['marketing']}}})
        self.session('local_work', turns=3, status='busy', cwd=area)
        self.session('local_mkt', cwd=area)
        r = self.run_cli('mission', 'open', '--goal', 'prepare the campaign', '--source', 'order:message 1', '--kind', 'support',
                         '--finish', 'file:README.md', '--scope', 'marketing', '--dir', self.repo_dir)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.acquire('--subproject', 'marketing', session='local_mkt', directory=area)
        lines = self.watch(owner='local_mkt', directory=area,
                           during=lambda: self.session('local_work', turns=4, status='idle', cwd=area))
        self.assertIn('TURN local_work 3->4', lines)
