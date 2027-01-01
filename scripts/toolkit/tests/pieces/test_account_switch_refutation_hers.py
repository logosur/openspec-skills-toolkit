"""Refutation of «a session that answered neither notice is told to its supervisor, and to the owner only where there is none», and of
«one entry that cannot be read holds back nobody else»: whole switches, every send judged by the real message gate, and what she
hears taken from the census and the signal of her own watcher.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_refutation_hers -v   (from the repository root)
"""
import json
import os
import shutil
import subprocess
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces import test_account_switch_refutation_recent as recent
from scripts.toolkit.tests.pieces.test_account_switch_hard_cases import NOW, iso
from scripts.toolkit.tests.pieces.test_account_switch_refutation_recent import TAKEN, call, result
from scripts.toolkit.tests.pieces.test_account_switch_refutation_wakes import HOUR, MIN, cli, sid
from scripts.toolkit.tests.pieces.test_asleep_by_order import declare


class WhoHears(recent.Recent):
    """A work session, `sid(0)`, that answers neither of its two notices."""

    def lock(self, checkout, name='hers', **more):
        owner = dict({'key': name, 'project': name, 'session_id': 'local_' + name, 'checkout': checkout,
                      'heartbeat': iso(NOW - MIN), 'state': 'running'}, **more)
        with open(os.path.join(self.dirs['locks'], 'locks', name + '.json'), 'w') as fh:
            json.dump(owner, fh)
        return owner

    def repo(self, path):
        for args in (['init', '-q'], ['-c', 'user.name=x', '-c', 'user.email=x@example.invalid', 'commit', '-q', '--allow-empty', '-m', 'x']):
            subprocess.run(['git', '-C', path, *args], check=True)
        return path

    def cut(self, cwd=None, title=None):
        self.use()
        self.make(0, False, [call(NOW - 300), result(NOW - 290)])
        path = os.path.join(self.dirs['app'], 'b', 'o2', sid(0) + '.json')
        with open(path) as fh:
            rec = json.load(fh)
        rec.update({k: v for k, v in (('cwd', cwd), ('title', title)) if v})
        with open(path, 'w') as fh:
            json.dump(rec, fh)
        return rec['cwd']

    def unanswered(self):
        self.answers, self.app = False, TAKEN
        self.switch()
        self.whole(until=40 * MIN)
        self.assertEqual([sid(0)] * 2, self.sends, self.trace)

    def he_hears(self):
        self.clock(NOW + 50 * MIN)
        with mock.patch.object(self.mod, 'catch_up', lambda: None):
            lines = [' '.join(self.mod.supervisors_notice()) for _ in range(2)]
        return sum(sid(0) in str(n) for n in self.notes), sid(0) in lines[0]

    def she_hears(self, owner, paused=False, lost=False):
        """The `CUT` lines of her watcher, twice; one of a paused project says nothing (`watch.hold_while_paused`). A `lost` one could
        not be written, so the watcher ended there (`watch.emit`)."""
        from supervisor import closable, interrupted, projects, providers
        if paused:
            return []
        os.environ['SUPERVISOR_APP_SESSIONS_GLOB'] = os.path.join(self.dirs['app'], '*', '*', '*.json')
        os.environ['SUPERVISOR_SESSIONS_DIR'] = self.dirs['sessions']
        self.addCleanup(os.environ.pop, 'SUPERVISOR_APP_SESSIONS_GLOB', None)
        self.addCleanup(os.environ.pop, 'SUPERVISOR_SESSIONS_DIR', None)
        project = projects.resolve_supervision(owner['checkout'], owner.get('subproject') or 'main') if 'subproject' in owner \
            else projects.resolve_supervision(owner['checkout'])
        lines = []
        with mock.patch.object(providers, 'account_switch_module', lambda: self.mod):
            for _ in range(2):
                cut = closable.closable_report(project, owner, kids={}, now=self.now)[3]
                lines += interrupted.announce_cuts(owner['key'], interrupted.resumable_cuts(cut, self.now), self.now)
        return [line for line in lines if sid(0) in line]

    def heard(self, owner=None, paused=False):
        notes, line = self.he_hears()
        return notes, self.she_hears(owner, paused) if owner else []

    @unittest.expectedFailure      # as in main
    def test_a_live_supervisor_hears_once_and_he_does_not(self):
        cwd = self.repo(self.cut())
        owner = self.lock(cwd)
        self.unanswered()
        self.assertEqual((0, [f'CUT {sid(0)} switch']), self.heard(owner))

    def look(self, minutes):
        """The watchdog looks then: how many notices have named it up to now."""
        self.clock(NOW + minutes * MIN)
        with mock.patch.object(self.mod, 'catch_up', lambda: None):
            self.mod.supervisors_notice()
        return sum(sid(0) in str(n) for n in self.notes)

    @unittest.expectedFailure      # as in main
    def test_a_live_supervisor_whose_watcher_never_says_it(self):
        """Her line is due and does not come: he waits for it `HERS_WAIT` from the first look, and is told once."""
        cwd = self.repo(self.cut())
        owner = self.lock(cwd)
        self.unanswered()
        self.assertEqual([0, 0, 1, 1, 1], [self.look(at) for at in (50, 60, 70, 80, 24 * 60)])
        self.assertEqual([f'CUT {sid(0)} switch'], self.she_hears(owner), 'and she still hears')
        self.assertEqual(1, self.look(24 * 60 + 10))
        self.assertIn('decide la supervisora', str(self.mod.audit_resumed(self.event())))

    @unittest.expectedFailure      # as in main
    def test_once_she_has_heard_he_is_never_told(self):
        """Not even when her lock is gone, or when the record of what she was told forgets it, two days later."""
        cwd = self.repo(self.cut())
        owner = self.lock(cwd)
        self.unanswered()
        self.clock(NOW + 45 * MIN)
        self.assertEqual([f'CUT {sid(0)} switch'], self.she_hears(owner))
        os.remove(os.path.join(self.dirs['locks'], 'locks', 'hers.json'))
        self.assertEqual(0, self.look(50))
        shutil.rmtree(os.path.join(self.dirs['locks'], 'cuts'))
        self.assertEqual([0, 0], [self.look(at) for at in (60, 3 * 24 * 60)])

    def cut_by_the_limit(self):
        """The limit stopped it before the switch, and neither notice arrived: her watcher calls it `limit`."""
        cwd = self.repo(self.cut())
        self.say(cli(0), NOW - 280, limit=True)
        owner = self.lock(cwd)
        with mock.patch.object(self, 'only_land', lambda s: None):
            self.unanswered()
        return owner

    def use_again(self):
        os.environ['SUPERVISOR_USAGE'] = 'yes'
        self.addCleanup(os.environ.pop, 'SUPERVISOR_USAGE', None)

    @unittest.expectedFailure      # as in main
    def test_the_switch_is_what_she_is_told_whatever_it_ends_in(self):
        self.use_again()
        owner = self.cut_by_the_limit()
        self.assertEqual(0, self.look(50), 'her line is due')
        self.assertEqual([f'CUT {sid(0)} switch'], self.she_hears(owner))
        self.assertEqual([0, 0], [self.look(at) for at in (80, 24 * 60)])

    @unittest.expectedFailure      # as in main
    def test_the_line_of_one_that_ends_in_the_limit_does_not_come(self):
        self.use_again()
        self.cut_by_the_limit()
        self.assertEqual([0, 0, 1, 1], [self.look(at) for at in (50, 60, 70, 80)])

    @unittest.expectedFailure      # as in main
    def test_a_line_of_the_limit_says_nothing_of_the_switch(self):
        """Whenever she got it: before the switch, or after it and before the two notices failed."""
        for minutes in (-1, 3):
            with self.subTest(minutes):
                self.again()
                self.sends, self.trace = [], []
                self.notes.clear()
                shutil.rmtree(os.path.join(self.dirs['locks'], 'cuts'), ignore_errors=True)
                self.use_again()
                cwd = self.repo(self.cut())
                self.say(cli(0), NOW - 280, limit=True)
                owner = self.lock(cwd)
                from supervisor import interrupted
                self.clock(NOW + minutes * MIN)
                interrupted.announce_cuts('hers', [{'id': sid(0), 'since': NOW - 280, 'reason': 'limit'}], self.now)
                with mock.patch.object(self, 'only_land', lambda s: None):
                    self.unanswered()
                self.assertEqual([0, 0, 1, 1], [self.look(at) for at in (50, 60, 70, 80)])
                self.assertEqual([f'CUT {sid(0)} switch'], self.she_hears(owner))

    @unittest.expectedFailure      # as in main
    def test_an_error_of_after_her_line_is_told_to_her(self):
        """She wrote to it and the API refused: that is a new stop, and the line of the switch does not hide it."""
        cwd = self.repo(self.cut())
        owner = self.lock(cwd)
        self.unanswered()
        self.clock(NOW + 45 * MIN)
        self.assertEqual([f'CUT {sid(0)} switch'], self.she_hears(owner))
        self.write(0, [{'type': 'assistant', 'timestamp': iso(NOW + 50 * MIN), 'isApiErrorMessage': True, 'error': 'invalid_request',
                        'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': 'bad'}]}}])
        self.clock(NOW + 60 * MIN)
        self.assertEqual([f'CUT {sid(0)} api'], self.she_hears(owner))
        self.assertEqual(0, self.look(100))

    def hold(self, until):
        from supervisor import closable
        path = closable.holds_path('hers')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as fh:
            json.dump({sid(0): {'reason': 'later', 'until': iso(until), 'until_epoch': until}}, fh)

    @unittest.expectedFailure      # as in main
    def test_one_she_has_parked(self):
        """Nobody tells him while it lasts. Then her line is due, and he waits for it as for any other."""
        cwd = self.repo(self.cut())
        self.lock(cwd)
        self.unanswered()
        self.hold(NOW + 5 * HOUR)
        self.assertEqual([0, 0, 0], [self.look(at) for at in (50, 80, 290)])
        self.assertEqual([0, 0, 1, 1], [self.look(at) for at in (301, 311, 321, 400)])

    @unittest.expectedFailure      # as in main
    def test_one_parked_by_a_supervisor_that_is_gone(self):
        cwd = self.repo(self.cut())
        self.lock(cwd)
        self.unanswered()
        self.hold(NOW + 5 * HOUR)
        self.assertEqual(0, self.look(50))
        os.remove(os.path.join(self.dirs['locks'], 'locks', 'hers.json'))
        self.assertEqual([1, 1], [self.look(at) for at in (60, 70)])

    @unittest.expectedFailure      # as in main
    def test_a_hold_that_had_run_out(self):
        cwd = self.repo(self.cut())
        self.lock(cwd)
        self.unanswered()
        self.hold(NOW + 30 * MIN)
        self.assertEqual([0, 0, 1], [self.look(at) for at in (50, 60, 70)])

    def test_none_he_hears_once(self):
        self.cut()
        self.unanswered()
        self.assertEqual((1, []), self.heard())

    def test_asleep_by_order_he_hears(self):
        cwd = self.repo(self.cut())
        self.lock(cwd)
        declare(cwd, ['local_hers'])
        self.unanswered()
        self.assertEqual(1, self.heard()[0])

    def test_dead_for_days_somebody_hears(self):
        """Her lock is there, her process is not, and the switch did not stop her: she was dead before it."""
        cwd = self.repo(self.cut())
        self.lock(cwd, heartbeat=iso(NOW - 6 * 24 * HOUR))
        self.unanswered()
        notes, line = self.he_hears()
        self.assertTrue(notes or line or 'local_hers' in str(self.notes), f'nobody hears of it, nor of her: {self.notes}')

    def test_a_paused_project_somebody_hears(self):
        """He may order work in a session of a paused project, and the switch brings that one back."""
        cwd = self.repo(self.cut())
        owner = self.lock(cwd)
        with mock.patch.object(self.mod, 'paused_project', lambda folder: True), \
                mock.patch.object(self.mod, 'paused_since', lambda folder: NOW - 24 * HOUR):
            self.unanswered()
            notes, hers = self.heard(owner, paused=True)
            self.assertTrue(notes or hers, 'nobody hears of it while the pause lasts')

    @unittest.expectedFailure      # as in main
    def test_when_the_pause_ends_she_hears(self):
        cwd = self.repo(self.cut())
        owner = self.lock(cwd)
        with mock.patch.object(self.mod, 'paused_project', lambda folder: True), \
                mock.patch.object(self.mod, 'paused_since', lambda folder: NOW - 24 * HOUR):
            self.unanswered()
        self.clock(NOW + 20 * HOUR)
        self.assertEqual([f'CUT {sid(0)} switch'], self.she_hears(owner))

    def test_a_questions_session_somebody_hears(self):
        """It is a helper of hers: her census leaves it out (`closing.is_helper_row`)."""
        cwd = self.repo(self.cut(title='Preguntas de la supervisión de p-' + cli(0)))
        owner = self.lock(cwd, mailbox=sid(0), project='p-' + cli(0))
        self.unanswered()
        notes, hers = self.heard(owner)
        self.assertTrue(notes or hers, 'nobody hears of it')

    def test_a_worktree_that_is_gone_somebody_hears(self):
        main = self.repo(self.project('big'))
        tree = os.path.join(main, '.claude', 'worktrees', 'w1')
        subprocess.run(['git', '-C', main, 'worktree', 'add', '-q', '--detach', tree], check=True)
        self.cut(cwd=tree)
        owner = self.lock(main)
        self.unanswered()
        shutil.rmtree(tree)
        notes, hers = self.heard(owner)
        self.assertTrue(notes or hers, 'nobody hears of it')

    @unittest.expectedFailure      # as in main
    def test_a_worktree_she_hears(self):
        main = self.repo(self.project('big'))
        tree = os.path.join(self.tmp, 'worktrees', 'big', 'w1')
        subprocess.run(['git', '-C', main, 'worktree', 'add', '-q', '--detach', tree], check=True)
        self.cut(cwd=tree)
        owner = self.lock(main)
        self.unanswered()
        self.assertEqual((0, [f'CUT {sid(0)} switch']), self.heard(owner))

    def test_the_supervisor_of_another_scope_of_the_repository(self):
        """Only one part of the repository has a supervisor, and the session is of the other: her census leaves it out."""
        main = self.repo(self.project('big'))
        folder = os.path.join(main, '.claude', 'toolkit-override')
        os.makedirs(folder)
        os.makedirs(os.path.join(main, 'shop'))
        with open(os.path.join(folder, 'supervision.json'), 'w') as fh:
            json.dump({'subprojects': {'shop': {'label': 'Shop', 'paths': ['shop'], 'changes': []}}}, fh)
        self.cut(cwd=main)
        owner = self.lock(main, subproject='shop')
        self.unanswered()
        notes, hers = self.heard(owner)
        self.assertTrue(notes or hers, 'nobody hears of it')


BAD = (None, 'x', 7, ['x'])
NO_IDS = ({}, {'sessionId': None}, {'sessionId': 'local_x'})
PARTIAL = ({'sessionId': 'local_x', 'cliSessionId': None, 'kind': 'hard'},
           {'sessionId': 'local_x', 'cliSessionId': 'x'}, {'sessionId': 'local_x', 'cliSessionId': 'x', 'kind': 'hard', 'sent': 'y'})


class BadEntries(recent.Recent):

    def with_bad(self, bad, lists=('sessions',)):
        """Three sessions; the entry is put in the record before the claim, as it would be found on the disk."""
        self.again()
        self.sends, self.trace = [], []
        self.use()
        for n, supervisor in enumerate((True, False, True)):
            self.make(n, supervisor, [call(NOW - 300), result(NOW - 290)])
        self.switch()
        event = self.event()
        for name in lists:
            rows = event.get(name) or []
            event[name] = rows[:1] + list(bad) + rows[1:]
        for path in (self.mod.EVENT, self.mod.EVENT + '.last-good'):
            with open(path, 'w') as fh:
                json.dump(event, fh)
        status = self.whole(until=60 * MIN)
        self.assertEqual(sorted(sid(n) for n in range(3)), sorted(self.sends), (status, self.trace))

    def test_what_is_not_an_object(self):
        for lists in (('sessions',), ('sessions', 'woken', 'found_late')):
            with self.subTest(lists):
                self.with_bad(BAD, lists)

    def test_an_object_with_wrong_fields(self):
        for bad in PARTIAL:
            with self.subTest(json.dumps(bad)):
                self.with_bad([bad])

    def test_an_object_without_its_ids(self):
        for bad in NO_IDS:
            self.with_bad([bad])

    def test_a_process_with_a_used_again_number_is_not_the_session(self):
        """The record of the process carries its start; another program lives now with that number."""
        for start, sends_by in (('1', 10), (None, 30)):
            with self.subTest(start=start):
                self.again()
                self.sends, self.trace = [], []
                self.use()
                self.make(0, False, [call(NOW - 20), result(NOW - 3)])
                with open(os.path.join(self.dirs['sessions'], '0.json'), 'w') as fh:
                    json.dump({'pid': os.getpid(), 'procStart': start, 'sessionId': cli(0), 'startedAt': (NOW + 5) * 1000}, fh)
                self.switch()
                self.whole(20, 60 * MIN, [(10, lambda: self.write(0, [result(NOW + 10)]))])
                self.assertEqual([sid(0)], self.sends, self.trace)
                (at,) = [at for at, _, said in self.trace if said is None]
                self.assertLess(at, sends_by * MIN)


if __name__ == '__main__':
    unittest.main()
