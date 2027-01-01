"""Refutation of «the owner is left alone only by effect: a line given to a supervisor after the switch, one that is due, or a hold»:
who hears when her watcher, her lock, the clock or the record of the lines fails, and what the look costs.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_refutation_by_effect -v   (from the repository root)
"""
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces import test_account_switch_refutation_hers as hers
from scripts.toolkit.tests.pieces import test_account_switch_refutation_recent as recent
from scripts.toolkit.tests.pieces import test_supervisor_lock as api
from scripts.toolkit.tests.pieces.test_account_switch_hard_cases import NOW, iso
from scripts.toolkit.tests.pieces.test_account_switch_refutation_recent import call, result
from scripts.toolkit.tests.pieces.test_account_switch_refutation_wakes import HOUR, MIN, cli, sid
from scripts.toolkit.tests.pieces.test_asleep_by_order import declare


class ByEffect(recent.Recent):
    lock, repo, cut, unanswered, she_hears = (getattr(hers.WhoHears, n) for n in ('lock', 'repo', 'cut', 'unanswered', 'she_hears'))

    def setUp(self):
        super().setUp()
        for key, value in (('SUPERVISOR_APP_SESSIONS_GLOB', os.path.join(self.dirs['app'], '*', '*', '*.json')),
                           ('SUPERVISOR_SESSIONS_DIR', self.dirs['sessions']), ('SUPERVISOR_USAGE', 'yes')):
            os.environ[key] = value
            self.addCleanup(os.environ.pop, key, None)

    def look(self, minutes):
        self.clock(NOW + minutes * MIN)
        with mock.patch.object(self.mod, 'catch_up', lambda: None):
            self.mod.supervisors_notice()
        return sum(sid(0) in str(n) for n in self.notes)

    def lines(self, owner, minutes, lost=False):
        self.clock(NOW + minutes * MIN)
        return self.she_hears(owner, lost=lost)

    def file(self, name='hers', kind='locks'):
        return os.path.join(self.dirs['locks'], kind, name + '.json')

    def start(self, **lock):
        cwd = self.repo(self.cut())
        owner = self.lock(cwd, **lock)
        self.unanswered()
        return cwd, owner

    # (a) nobody hears

    def heard_early(self, then):
        """The limit had stopped it, and she gets that line minutes after the switch; only later do the two notices fail."""
        cwd = self.repo(self.cut())
        self.say(cli(0), NOW - 280, limit=True)
        owner = self.lock(cwd)
        self.answers, self.app = False, recent.TAKEN
        self.switch()
        said = []
        with mock.patch.object(self, 'only_land', lambda s: None):
            self.whole(until=40 * MIN, events=[(3 * MIN, lambda: said.extend(self.she_hears(owner)))])
        self.assertEqual([f'CUT {sid(0)} limit'], said)
        self.assertEqual(2, len(self.sends), self.trace)
        then(cwd)
        return owner

    def test_told_early_then_her_lock_is_gone(self):
        self.heard_early(lambda cwd: os.remove(self.file()))
        self.assertEqual(1, [self.look(at) for at in (50, 80, 600)][-1], 'nobody hears that it did not come back')

    def test_told_early_then_a_pause(self):
        self.heard_early(lambda cwd: None)
        with mock.patch.object(self.mod, 'paused_project', lambda folder: True):
            self.assertEqual(1, [self.look(at) for at in (50, 80, 600)][-1], 'nobody hears that it did not come back')

    def test_told_early_then_asleep_by_order(self):
        self.heard_early(lambda cwd: declare(cwd, ['local_hers']))
        self.assertEqual(1, [self.look(at) for at in (50, 80, 600)][-1], 'nobody hears that it did not come back')

    def test_told_early_and_alive_somebody_hears_of_the_notices(self):
        """Her watcher calls it `limit` while the conversation ends in that error, so the pair is the same one and is not given again."""
        owner = self.heard_early(lambda cwd: None)
        self.look(50)
        self.assertTrue(self.lines(owner, 51) or self.look(120), 'neither of them hears that the two notices failed')

    def test_a_line_that_nobody_read(self):
        """The watcher wrote down the line and its reader was dead (`LostLine`). The next watcher does not give it again."""
        _, owner = self.start()
        self.look(45)
        self.lines(owner, 46, lost=True)
        again = self.lines(owner, 50)
        self.assertTrue(again or self.look(600), 'nobody hears of it')

    @unittest.expectedFailure      # as in main
    def test_she_goes_within_the_wait(self):
        for name, happens in (('released', lambda cwd: os.remove(self.file())),
                              ('no heartbeat', lambda cwd: self.lock(cwd, heartbeat=iso(NOW - 30 * HOUR))),
                              ('unreadable lock', lambda cwd: open(self.file(), 'w').write('{')),
                              ('asleep', lambda cwd: declare(cwd, ['local_hers']))):      # the last one: it stays written
            with self.subTest(name):
                self.again()
                self.sends, self.trace = [], []
                self.notes.clear()
                cwd, _ = self.start()
                self.assertEqual(0, self.look(50))
                happens(cwd)
                self.assertEqual([1, 1], [self.look(55), self.look(90)])

    @unittest.expectedFailure      # as in main
    def test_the_worktree_goes_within_the_wait(self):
        main = self.repo(self.project('big'))
        tree = os.path.join(main, '.claude', 'worktrees', 'w1')
        subprocess.run(['git', '-C', main, 'worktree', 'add', '-q', '--detach', tree], check=True)
        self.cut(cwd=tree)
        owner = self.lock(main)
        self.unanswered()
        self.assertEqual(0, self.look(50))
        shutil.rmtree(tree)
        self.assertEqual([1, 1], [self.look(55), self.look(90)])
        self.assertEqual([], self.lines(owner, 91))

    def two_scopes(self):
        main = self.repo(self.project('big'))
        folder = os.path.join(main, '.claude', 'toolkit-override')
        os.makedirs(folder)
        os.makedirs(os.path.join(main, 'shop'))
        with open(os.path.join(folder, 'supervision.json'), 'w') as fh:
            json.dump({'subprojects': {'shop': {'label': 'Shop', 'paths': ['shop'], 'changes': []}}}, fh)
        self.cut(cwd=main)
        return self.lock(main, 'shop', subproject='shop'), self.lock(main, 'whole', subproject='main')

    @unittest.expectedFailure      # as in main
    def test_two_scopes_of_one_checkout(self):
        shop, whole = self.two_scopes()
        self.unanswered()
        self.assertEqual(0, self.look(50))
        self.assertEqual(([], [f'CUT {sid(0)} switch']), (self.lines(shop, 51), self.lines(whole, 52)))
        self.assertEqual(0, self.look(90))

    def test_two_scopes_and_hers_is_gone(self):
        self.two_scopes()
        self.unanswered()
        os.remove(self.file('whole'))
        self.assertEqual([1, 1], [self.look(50), self.look(90)])

    @unittest.expectedFailure      # as in main
    def test_the_record_of_the_lines_is_damaged(self):
        for name, raw in (('empty', b''), ('half', b'{"local_'), ('a list', b'[1]'), ('not text', b'\xff\xfe\x00'),
                          ('strange values', json.dumps({sid(0): 5, f'{sid(0)}@x': None, '@': [], f'{sid(0)}@1': {}}).encode())):
            with self.subTest(name):
                self.again()
                self.sends, self.trace = [], []
                self.notes.clear()
                _, owner = self.start()
                os.makedirs(os.path.dirname(self.file(kind='cuts')), exist_ok=True)
                with open(self.file(kind='cuts'), 'wb') as fh:
                    fh.write(raw)
                self.assertEqual([0, 0, 1, 1], [self.look(at) for at in (50, 60, 70, 80)])
                self.assertEqual([f'CUT {sid(0)} switch'], self.lines(owner, 81))

    @unittest.expectedFailure      # as in main
    def test_the_clock_goes_back_an_hour_within_the_wait(self):
        self.start()
        self.assertEqual(0, self.look(100))
        self.assertEqual(1, [self.look(at) for at in range(45, 145, 15)][-1])

    @unittest.expectedFailure      # as in main
    def test_a_hold_of_before_the_switch_runs_out_with_nobody_there(self):
        cwd, _ = self.start()
        path = self.file(kind='holds')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as fh:
            json.dump({sid(0): {'reason': 'x', 'until': iso(NOW + 11 * HOUR), 'until_epoch': NOW + 11 * HOUR, 'first_epoch': NOW - HOUR}}, fh)
        self.assertEqual([0, 0, 1], [self.look(at) for at in (50, 11 * 60 + 1, 11 * 60 + 25)])

    # (b) he hears what he should not

    def test_of_one_that_is_over(self):
        for name, happens in (('archived', lambda: self.record(isArchived=True)),
                              ('answered', lambda: self.write(0, [recent.block(NOW + 49 * MIN, 'text', 'end_turn')])),
                              ('a prompt of his', lambda: self.write(0, [
                                  {'type': 'user', 'timestamp': iso(NOW + 48 * MIN), 'message': {'content': 'go on'}},
                                  recent.block(NOW + 49 * MIN, 'text', 'end_turn')]))):
            with self.subTest(name):
                self.again()
                self.sends, self.trace = [], []
                self.notes.clear()
                self.start()
                self.clock(NOW + 49 * MIN)
                happens()
                self.assertEqual([0, 0, 0], [self.look(at) for at in (50, 75, 300)])

    def record(self, **more):
        path = os.path.join(self.dirs['app'], 'b', 'o2', sid(0) + '.json')
        with open(path) as fh:
            rec = json.load(fh)
        rec.update(more)
        with open(path, 'w') as fh:
            json.dump(rec, fh)
        return rec

    def copies(self, **first):
        """The record of the app in the folders of the three accounts."""
        rec = self.record()
        for n, folder in enumerate((('a', 'o1'), ('c', 'o3'), ('c', 'o4'))):
            os.makedirs(os.path.join(self.dirs['app'], *folder), exist_ok=True)
            with open(os.path.join(self.dirs['app'], *folder, sid(0) + '.json'), 'w') as fh:
                json.dump(dict(rec, **(first if n == 0 else {})), fh)

    @unittest.expectedFailure      # as in main
    def test_in_the_folders_of_the_three_accounts(self):
        _, owner = self.start()
        self.copies()
        self.assertEqual([0, 0, 1, 1, 1], [self.look(at) for at in (50, 60, 70, 80, 400)])
        self.assertEqual([f'CUT {sid(0)} switch'], self.lines(owner, 401))

    def test_archived_in_one_folder_only(self):
        self.start()
        self.copies(isArchived=True)
        self.assertEqual([0, 0, 0], [self.look(at) for at in (50, 75, 300)])

    @unittest.expectedFailure      # as in main
    def test_one_census_that_fails_is_not_the_end_of_the_wait(self):
        from supervisor import interrupted
        _, owner = self.start()
        self.assertEqual(0, self.look(50))
        with mock.patch.object(interrupted, 'hers_to_hear', side_effect=OSError('busy')):
            self.look(55)
        said = self.lines(owner, 56)
        self.assertEqual((0, [f'CUT {sid(0)} switch']), (self.look(57), said), 'both are told')

    # (c) what it costs

    def test_thirty_sessions_and_five_locks(self):
        cwd, _ = self.start()
        with open(os.path.join(self.dirs['app'], 'b', 'o2', sid(0) + '.json')) as fh:
            rec = json.load(fh)
        for n in range(1, 31):
            with open(os.path.join(self.dirs['app'], 'b', 'o2', sid(n) + '.json'), 'w') as fh:
                json.dump(dict(rec, sessionId=sid(n), cliSessionId=cli(n)), fh)
        for n in range(5):
            self.lock(self.repo(self.project(f'other{n}')), f'other{n}')
        self.look(49)
        at = time.monotonic()
        self.look(50)
        self.assertLess(time.monotonic() - at, 10)      # 0.35 s on 7fac3b31

    def test_a_git_that_does_not_answer_holds_nothing_for_ever(self):
        """`projects.git` has no time limit: who is told of a stopped supervisor meanwhile?"""
        cwd, _ = self.start()
        folder = os.path.join(self.tmp, 'slow')
        os.makedirs(folder)
        with open(os.path.join(folder, 'git'), 'w') as fh:
            fh.write('#!/bin/sh\nexec sleep 25\n')
        os.chmod(os.path.join(folder, 'git'), 0o755)
        self.clock(NOW + 50 * MIN)
        at = time.monotonic()
        with mock.patch.dict(os.environ, PATH=folder + ':' + os.environ['PATH']), mock.patch.object(self.mod, 'catch_up', lambda: None):
            self.mod.supervisors_notice()
        self.assertLess(time.monotonic() - at, 20)

    # rows without ids

    def test_they_are_counted_once(self):
        self.use()
        for n in range(2):
            self.make(n, n == 0, [call(NOW - 300), result(NOW - 290)])
        self.switch()
        event = self.event()
        bad = [{}, {'sessionId': None}, None]
        event['sessions'] = bad + event['sessions']
        event['found_late'] = [{}] + (event.get('found_late') or [])
        for path in (self.mod.EVENT, self.mod.EVENT + '.last-good'):
            with open(path, 'w') as fh:
                json.dump(event, fh)
        self.whole(until=60 * MIN)
        self.assertEqual(sorted((sid(0), sid(1))), sorted(self.sends))
        self.look(70)
        self.assertEqual(4, self.event().get('left_out'))


class LostLine(api.ApiErrorBase):

    def watcher(self, stdout):
        return subprocess.Popen([sys.executable, api.ENTRY, 'wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--interval', '0.1',
                                 '--timeout', '2', '--all-idle-after', '0'], stdout=stdout, stderr=subprocess.PIPE, text=True,
                                env=self.env, cwd=self.tmp)

    @unittest.expectedFailure      # as in main
    def test_a_line_whose_reader_was_dead(self):
        """The real watcher: the line is written down before it is printed, and its reader is gone."""
        self.take_lock()
        self.session('local_child', 'cli-child', self.repo_dir, 'demo · child', [self.error(300, error='invalid_request', text='bad')])
        reader, writer = os.pipe()
        os.close(reader)
        first = self.watcher(writer)
        os.close(writer)
        self.assertIn('BrokenPipe', first.communicate(timeout=60)[1])
        self.assertIn('CUT local_child', self.watcher(subprocess.PIPE).communicate(timeout=60)[0], 'given to nobody, and not given again')

    def test_a_git_that_is_silent_for_a_while_does_not_end_the_watcher(self):
        """Whose a new session is cannot be known while git hangs: the next round looks again."""
        self.take_lock()
        folder, flag = os.path.join(self.tmp, 'slow'), os.path.join(self.tmp, 'silent')
        os.makedirs(folder)
        with open(os.path.join(folder, 'git'), 'w') as fh:
            fh.write(f'#!/bin/sh\n[ -e {flag} ] && exec sleep 25\nexec {shutil.which("git")} "$@"\n')
        os.chmod(os.path.join(folder, 'git'), 0o755)
        ready = os.path.join(self.tmp, 'ready')
        self.env.update(PATH=folder + ':' + os.environ['PATH'], SUPERVISOR_WAIT_READY=ready)
        running = subprocess.Popen([sys.executable, api.ENTRY, 'wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--interval', '0.1',
                                    '--timeout', '40', '--all-idle-after', '0'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                   env=self.env, cwd=self.tmp)
        self.addCleanup(running.kill)
        while not os.path.exists(ready):
            time.sleep(0.05)
        open(flag, 'w').close()
        where = os.path.join(self.repo_dir, 'part')
        os.makedirs(where)
        self.session('local_new', 'cli-new', where, 'demo · new', [self.said(1)])
        time.sleep(7)      # one round has met the silence
        self.assertIsNone(running.poll(), 'it ended')
        os.remove(flag)
        said, errors = running.communicate(timeout=60)
        self.assertIn('NEW local_new', said, errors)


if __name__ == '__main__':
    unittest.main()
