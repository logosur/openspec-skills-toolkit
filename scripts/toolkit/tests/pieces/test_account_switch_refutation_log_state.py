"""Refutation of «the log that was read once says "stopped", and the one that shows nothing says "unread"».

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_refutation_log_state -v   (from the repository root)
"""
import json
import os
import unittest

from scripts.toolkit.tests.pieces import test_account_switch_refutation_recent as recent
from scripts.toolkit.tests.pieces import test_account_switch_refutation_work_sessions as work
from scripts.toolkit.tests.pieces.test_account_switch_hard_cases import HOUR, NOW
from scripts.toolkit.tests.pieces.test_account_switch_refutation_recent import call, result
from scripts.toolkit.tests.pieces.test_account_switch_refutation_wakes import MIN, sid

DAY = 24 * HOUR


class Helpers(recent.RunningAtTheSwitch, work.WorkSessions):
    """Only the helpers of both: their own tests are not run twice."""


for name in [n for n in dir(Helpers) if n.startswith('test_')]:
    setattr(Helpers, name, None)


class LogState(Helpers):

    def begin(self, *log, hide=False):
        """Forty minutes into a command at the switch, which is carried out and closed. `log`: (session, when the app closed it)."""
        self.use()
        self.lose()
        self.make(0, False, [result(NOW - 41 * MIN), call(NOW - 40 * MIN)])
        arrive = self.hidden(0) if hide else None
        for line in log:
            self.closes(*line)
        self.closed()
        self.sends.clear()
        self.notes.clear()
        return arrive

    def lose(self):
        open(self.log, 'w').close()

    def states(self):
        return [s.get('unproven') for s in self.mod.found_late()]

    def test_read_and_then_lost(self):
        self.begin((8, NOW - 2))
        self.lose()
        self.passes(4 * HOUR)
        self.assertEqual((['stopped'], []), (self.states(), self.notes))

    def test_lost_and_then_read(self):
        """He was told once; what the log says later takes it away, and nothing else is told."""
        self.begin()
        self.passes(50 * MIN)
        self.assertEqual((['unread'], 1), (self.states(), len(self.notes)))
        self.closes(8, NOW - 2)
        self.passes(3 * HOUR)
        self.assertEqual((['stopped'], 1), (self.states(), len(self.notes)))
        self.assertEqual([], self.mod.audit_found_late(self.event()))

    def test_lost_and_then_it_names_the_session(self):
        self.begin()
        self.passes(50 * MIN)
        self.closes(0, NOW - 2)
        self.passes(3 * HOUR)
        self.assertEqual(([], [sid(0)], 1), (self.states(), self.sends, len(self.notes)))

    def test_one_rotation_before_its_record_arrives(self):
        arrive = self.begin((8, NOW - 2), (0, NOW - 2), hide=True)
        os.rename(self.log, self.log[:-4] + '1.log')
        self.lose()
        self.passes(20 * MIN)
        arrive()
        self.passes(2 * HOUR)
        self.assertEqual([sid(0)], self.sends)

    @unittest.expectedFailure
    def test_the_log_named_it_and_was_lost_before_its_record_arrived(self):
        """The switch remembers that it read the log, not whom it named: the audit says that the app did not close it, and it did."""
        arrive = self.begin((8, NOW - 2), (0, NOW - 2), hide=True)
        self.lose()
        self.passes(20 * MIN)
        arrive()
        self.passes(2 * HOUR)
        self.assertNotEqual(['stopped'], self.states())

    def test_fifteen_half_done_sessions_are_one_notice_and_the_old_ones_none(self):
        self.use()
        self.lose()
        for n in range(10, 15 + 10):
            self.half_done(n, (20 + n * 10) * MIN)
        for n, days in enumerate((2, 5, 30, 90, 200), 30):
            self.half_done(n, days * DAY)
        self.closed()
        self.notes.clear()
        self.passes(5 * HOUR)
        self.assertEqual(1, len(self.notes), self.notes)
        self.assertEqual(list(range(10, 25)), [n for n in (*range(10, 25), *range(30, 35)) if sid(n) in str(self.notes)])
        self.assertEqual([], [s for s in self.sends if s != sid(9)])

    def half_done(self, n, before):
        """Nothing of it is newer than `before`, but for its record, just copied to the new account."""
        self.make(n, False)
        with open(self.path(n), 'w') as fh:
            for entry in (result(NOW - before - 60), call(NOW - before)):
                fh.write(json.dumps(entry, separators=(',', ':')) + '\n')
        os.utime(self.path(n), (NOW - before, NOW - before))
        self.record(n, lastActivityAt=(NOW - before) * 1000)

    def test_an_event_of_the_version_before(self):
        """`unproven` was True and nothing said whether the log had been read."""
        self.begin((8, NOW - 2))
        self.passes(20 * MIN)
        event = self.event()
        event.pop('log_read')
        for s in event['found_late']:
            s['unproven'] = True
        self.mod.save(self.mod.EVENT, event)
        self.assertNotEqual('difference', self.mod.audit_resumed(event)['status'])
        self.passes(2 * HOUR)
        self.assertEqual((['stopped'], []), (self.states(), self.notes))


if __name__ == '__main__':
    unittest.main()
