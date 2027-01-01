"""Refutation of «the switch is for every session»: who is left without anybody knowing, and who is touched and should not be.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_refutation_work_sessions -v   (from the repository root)
"""
import json
import os
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces import test_account_switch_refutation_recent as recent
from scripts.toolkit.tests.pieces.test_account_switch_hard_cases import HOUR, NOW, ledger
from scripts.toolkit.tests.pieces.test_account_switch_refutation_recent import block, call, result
from scripts.toolkit.tests.pieces.test_account_switch_refutation_wakes import MIN, cli, sid
from scripts.toolkit.tests.pieces.test_asleep_by_order import declare


class WorkSessions(recent.Recent):

    def record(self, n, **change):
        path = os.path.join(self.dirs['app'], 'b', 'o2', f'{sid(n)}.json')
        with open(path) as fh:
            rec = json.load(fh)
        rec.update(change)
        with open(path, 'w') as fh:
            json.dump(rec, fh)
        os.utime(path, (self.now, self.now))

    def hidden(self, n):
        """Its record has not been copied to the new account yet. The return puts it there."""
        path = os.path.join(self.dirs['app'], 'b', 'o2', f'{sid(n)}.json')
        os.rename(path, path + '.later')

        def arrive():
            os.rename(path + '.later', path)
            os.utime(path, (self.now, self.now))
        return arrive

    def passes(self, until, every=5 * MIN):
        """The watchdog and the revive task, as the machine runs them, and a claimer when the switch is open."""
        n = 0
        while self.now - NOW < until:
            n += 1
            self.clock(self.now + every)
            self.mod.catch_up()
            with mock.patch.object(self.mod, 'catch_up', lambda: None):
                self.lines = self.mod.supervisors_notice()
            if not self.event()['done'] and self.take(f'p{n}', False):
                self.work(f'p{n}', self.now - NOW + 3 * MIN)

    def closed(self, *others):
        """A switch that was carried out and closed in its first minutes."""
        self.make(9, True, [call(NOW - 20), result(NOW - 3)])
        self.switch()
        self.clock(NOW + 30)
        self.take()
        self.work('task', 15 * MIN)
        self.assertTrue(self.event()['done'])

    # --- a stopped session that nobody hears of

    def test_found_late_in_a_project_without_a_supervisor_he_is_told(self):
        """`CUT <id> switch` goes to the supervisor of its project. Without one, only the owner is left."""
        self.use()
        self.make(0, False, [result(NOW - 20), call(NOW - 3)])
        arrive = self.hidden(0)
        self.closed()
        self.clock(NOW + 90 * MIN)
        arrive()
        self.passes(3 * HOUR)
        self.assertEqual([sid(0)], [s['sessionId'] for s in self.mod.found_late()])
        self.assertNotIn(sid(0), self.sends)
        self.assertIn(sid(0), str(self.notes) + str(self.lines), 'found, and nobody is told')

    def test_found_late_makes_the_audit_say_that_something_differs(self):
        self.use()
        self.make(0, False, [result(NOW - 20), call(NOW - 3)])
        arrive = self.hidden(0)
        self.closed()
        self.clock(NOW + 90 * MIN)
        arrive()
        self.passes(2 * HOUR)
        found = self.mod.audit_resumed(self.event())
        self.assertIn(sid(0), str(found))
        self.assertEqual('difference', found['status'], found)

    def test_two_sends_that_the_app_refused_are_not_two_notices(self):
        """The sender was not in Bypass permissions: the gate let both go and neither left. Then it is put right."""
        self.use()
        self.make(0, True, [call(NOW - 300), result(NOW - 290)])
        self.land = lambda s: None
        self.switch()
        self.clock(NOW + 30)
        self.take()
        self.work('task', 13 * MIN)
        self.assertEqual(2, len(self.sends))
        del self.land
        self.passes(60 * MIN)
        self.assertEqual(3, len(self.sends), (self.trace, self.lines))

    def test_supervisor_found_late_is_woken_and_told_apart(self):
        self.use()
        self.make(0, True, [result(NOW - 20), call(NOW - 3)])
        arrive = self.hidden(0)
        self.closed()
        self.clock(NOW + 90 * MIN)
        arrive()
        self.passes(3 * HOUR)
        self.assertEqual(1, self.sends.count(sid(0)), self.trace)
        self.assertTrue(self.event()['done'])

    def test_work_session_found_in_time_is_sent_once(self):
        for minute, expected in ((40, 1), (58, 1), (61, 0)):
            with self.subTest(minute=minute):
                self.again()
                self.sends, self.trace = [], []
                self.use()
                self.make(0, False, [result(NOW - 20), call(NOW - 3)])
                arrive = self.hidden(0)
                self.closed()
                self.clock(NOW + minute * MIN)
                arrive()
                self.passes(3 * HOUR, every=MIN if minute == 58 else 5 * MIN)
                self.assertEqual(expected, self.sends.count(sid(0)), self.trace)
                self.assertTrue(self.event()['done'])

    # --- a session that is touched and should not be

    def test_stopped_hours_before_the_switch_is_not_a_cut_of_the_switch(self):
        """Somebody stopped it in the middle of a command four hours before (a pause, a restart of the app)."""
        for shape in ('call', 'result'):
            with self.subTest(shape):
                self.again()
                self.sends, self.trace = [], []
                self.use()
                old = NOW - 4 * HOUR
                self.make(0, False, [result(old - 20), call(old)] if shape == 'call' else [call(old - 20), result(old)])
                self.record(0, lastActivityAt=old * 1000)
                kinds = [s['kind'] for s in self.switch()['sessions']]
                self.whole(until=40 * MIN)
                self.assertEqual([], self.sends, kinds)

    def test_what_the_pause_of_its_project_stopped_is_not_woken_by_the_switch(self):
        """He paused the project an hour before: `stop_session` left a command without its result."""
        self.use()
        old = NOW - HOUR
        self.make(0, False, [result(old - 20), call(old)])
        self.record(0, lastActivityAt=old * 1000)
        with mock.patch.object(self.mod, 'paused_project', lambda cwd: True):
            kinds = [(s['kind'], s.get('paused')) for s in self.switch()['sessions']]
            self.whole(until=40 * MIN)
        self.assertEqual([], self.sends, kinds)

    def test_he_interrupted_it_before_the_switch(self):
        self.use()
        stop = {'type': 'user', 'timestamp': recent.hard.iso(NOW - 600),
                'message': {'content': [{'type': 'text', 'text': '[Request interrupted by user for tool use]'}]}}
        self.make(0, False, [result(NOW - 640), call(NOW - 620), stop])
        self.switch()
        self.whole(until=40 * MIN)
        self.assertEqual([], self.sends)

    def test_the_doubt_of_hours_ago_is_not_the_one_of_now(self):
        """It waited for his yes since the switch. He says yes while it thinks, in a process the app opened a minute ago."""
        self.use()
        self.make(0, False, [call(NOW - 20), result(NOW - 3)])
        os.remove(self.store('approvals.json'))      # he has not said yes yet
        self.switch()
        self.clock(NOW + 8)
        self.write(0, [result(NOW + 8)])
        self.clock(NOW + 20)
        self.take()
        self.assertEqual([], self.mine('task'))
        self.assertTrue(self.event()['sessions'][0].get('doubt_at'), self.event()['sessions'])
        self.clock(NOW + 2 * HOUR)
        self.process(0, self.now - 60)
        self.write(0, [result(self.now - 30)], mtime=self.now - 30)
        ledger.record_decision(sid(0), 'approve', at=self.now, estimate={'tokens': 300000})
        self.take('later', True)
        self.assertEqual([], self.mine('later'), 'it wrote thirty seconds ago and its process lives')
        self.assertIsNotNone(self.send('later', sid(0)))

    def test_an_ended_session_that_works_again_does_not_open_the_switch(self):
        self.use()
        self.make(0, False, [call(NOW - 90), result(NOW - 80), block(NOW - 70, 'text', 'end_turn')])
        self.closed()
        self.clock(NOW + 30 * MIN)
        self.process(0, self.now)
        self.write(0, [result(self.now)])
        self.record(0, lastActivityAt=self.now * 1000)
        self.passes(3 * HOUR)
        self.assertEqual(0, self.sends.count(sid(0)), self.trace)

    def test_the_one_he_refused_does_not_open_the_switch(self):
        self.use()
        self.make(0, False, [result(NOW - 20), call(NOW - 3)])
        ledger.record_decision(sid(0), 'deny', at=self.now + 1, estimate={'tokens': 300000})
        self.closed()
        self.passes(3 * HOUR)
        self.assertEqual(0, self.sends.count(sid(0)), self.trace)
        self.assertTrue(self.event()['done'])

    def test_asleep_or_archived_is_never_touched(self):
        for supervisor in (True, False):
            for how in ('asleep', 'archived'):
                for minute in (0, 40, 90):
                    with self.subTest(supervisor=supervisor, how=how, found_at_minute=minute):
                        self.again()
                        self.sends, self.trace = [], []
                        self.use()
                        self.make(0, supervisor, [result(NOW - 20), call(NOW - 3)])
                        if how == 'asleep':
                            declare(self.project('p-' + cli(0)), ['*'])
                        else:
                            self.record(0, isArchived=True)
                        arrive = self.hidden(0) if minute else lambda: None
                        self.closed()
                        self.clock(max(self.now, NOW + minute * MIN))
                        arrive()
                        self.passes(3 * HOUR, every=10 * MIN)
                        self.assertEqual(0, self.sends.count(sid(0)), self.trace)
                        self.assertNotIn(sid(0), [s['sessionId'] for s in self.mod.found_late()])
                        self.assertTrue(self.event()['done'])

    def test_the_second_notice_opens_no_wave_from_sixty_per_cent(self):
        self.use(five=10)
        for n in range(4):
            self.make(n, True, [call(NOW - 300), result(NOW - 290)])
        self.answers = False
        self.switch()
        self.clock(NOW + 30)
        self.take()
        self.send_all('task')
        self.assertEqual(2, len(self.sends))
        self.use(five=75)
        self.work('task', 50 * MIN)
        self.assertEqual(2, len(set(self.sends)), self.trace)


if __name__ == '__main__':
    unittest.main()
