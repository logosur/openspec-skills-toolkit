"""Refutation of «only what the switch stopped is sent its notice, and only a notice that left counts».

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_refutation_proof -v   (from the repository root)
"""
import os
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces import test_account_switch_refutation_recent as recent
from scripts.toolkit.tests.pieces import test_account_switch_refutation_work_sessions as work
from scripts.toolkit.tests.pieces.test_account_switch_hard_cases import HOUR, NOW, ledger
from scripts.toolkit.tests.pieces.test_account_switch_refutation_recent import call, result
from scripts.toolkit.tests.pieces.test_account_switch_refutation_wakes import MIN, sid


class Running(recent.RunningAtTheSwitch):
    """Only its helpers: its own tests are not run twice."""


for name in [n for n in dir(Running) if n.startswith('test_')]:
    setattr(Running, name, None)


class Proof(Running):

    @unittest.expectedFailure      # G-09 of openspec/changes/archive/2027-01-01-account-switch-wakes/GAPS.md
    def test_closed_minutes_before_the_switch(self):
        """The app's own log says that its process had ended nine minutes before, and nothing ended at the switch."""
        for shape in ([result(NOW - 11 * MIN), call(NOW - 10 * MIN)], [call(NOW - 11 * MIN), result(NOW - 10 * MIN)]):
            with self.subTest(shape[-1]['type']):
                self.assertEqual([], self.sent(shape, (NOW - 9 * MIN,)), self.trace)

    @unittest.expectedFailure      # G-10
    def test_the_pause_stops_it_some_minutes_after_its_mark(self):
        """`project-pause pause` writes the mark first; the sessions are stopped one by one, after looking at what each is doing."""
        with mock.patch.object(self.mod, 'paused_project', lambda cwd: True), \
                mock.patch.object(self.mod, 'paused_since', lambda cwd: NOW - 12 * MIN):
            self.assertEqual([], self.sent([result(NOW - 9 * MIN), call(NOW - 8 * MIN)], (NOW - 7 * MIN,)), self.trace)

    def test_he_interrupted_it_and_its_process_lived_until_the_switch(self):
        for before in (20, 10 * MIN, 3 * HOUR):
            with self.subTest(before=before):
                turn = [result(NOW - before - 60), call(NOW - before - 30), self.stopped(NOW - before)]
                self.assertEqual([], self.sent(turn, (NOW - 2,)), self.trace)
                self.assertEqual([], self.named())


class Late(work.WorkSessions):
    """Only its helpers, too."""


for name in [n for n in dir(Late) if n.startswith('test_')]:
    setattr(Late, name, None)


class LateOnes(Late):

    def test_he_is_told_once_of_each_and_by_name(self):
        self.use()
        arrive = []
        for n in (0, 1):
            self.make(n, False, [result(NOW - 20), call(NOW - 3)])
            arrive.append(self.hidden(n))
        self.closed()
        self.notes.clear()
        self.clock(NOW + 90 * MIN)
        arrive[0]()
        self.passes(2 * HOUR)
        arrive[1]()
        self.passes(4 * HOUR)
        for n in (0, 1):
            self.assertIn(sid(n), str(self.notes))
        self.assertEqual(len(self.notes), len({str(note) for note in self.notes}), self.notes)
        self.assertLessEqual(len(self.notes), 2, self.notes)     # the second one adds its name to the notice of the first
        self.assertEqual([], [s for s in self.sends if s != sid(9)])
        self.write(0, [call(self.now)])
        told = len(self.notes)
        self.passes(5 * HOUR)
        self.assertEqual(told, len(self.notes), self.notes)

    def refused_once(self):
        """The app refuses the next send; from then on it takes them."""
        self.app = recent.REFUSED[0]
        real, self.land = self.land, lambda s: (setattr(self, 'app', recent.TAKEN), setattr(self, 'land', real))

    def late_and_refused(self):
        """A supervisor found two hours late: the hour is over, and the app refuses its only notice."""
        self.use()
        self.make(0, True, [result(NOW - 20), call(NOW - 3)])
        arrive = self.hidden(0)
        self.closed()
        self.sends.clear()
        self.clock(NOW + 2 * HOUR)
        arrive()
        self.refused_once()
        self.passes(4 * HOUR)

    def test_he_is_told_of_a_late_supervisor_whose_first_send_is_refused(self):
        self.late_and_refused()
        self.assertEqual(sid(0), self.sends[0])
        self.assertIn(sid(0), str(self.lines) + str(self.notes))

    @unittest.expectedFailure      # G-11
    def test_a_late_supervisor_whose_first_send_is_refused(self):
        self.late_and_refused()
        self.assertEqual(sid(0), self.sends[0])
        self.assertIn(sid(0), str(self.lines) + str(self.notes))
        self.assertEqual([sid(0)] * 2, self.sends, (self.trace, self.lines))

    def waits_for_his_yes(self):
        self.use()
        self.make(0, False, [result(NOW - 20), call(NOW - 3)])
        for name in ('approvals.json', 'approvals.json.last-good'):      # he has not said yes yet
            if os.path.exists(self.store(name)):
                os.remove(self.store(name))
        self.switch()
        self.clock(NOW + 30)
        self.take()
        self.send_all('task')

    def yes_and_refused(self):
        """His yes comes when the hour is over, and the app refuses the only notice."""
        self.clock(NOW + 2 * HOUR)
        ledger.record_decision(sid(0), 'approve', at=self.now, estimate={'tokens': 300000})
        self.refused_once()
        self.take('later', True)
        self.work('later', 3 * HOUR)
        self.passes(4 * HOUR)

    def test_he_is_told_of_his_late_yes_whose_first_send_is_refused(self):
        self.waits_for_his_yes()
        self.assertEqual([], self.sends)
        self.yes_and_refused()
        self.assertEqual(sid(0), self.sends[0])
        self.assertIn(sid(0), str(self.lines) + str(self.notes))

    @unittest.expectedFailure      # G-11
    def test_his_yes_after_the_hour_and_the_first_send_is_refused(self):
        self.waits_for_his_yes()
        self.assertEqual([], self.sends)
        self.yes_and_refused()
        self.assertEqual(sid(0), self.sends[0])
        self.assertIn(sid(0), str(self.lines) + str(self.notes))
        self.assertEqual([sid(0)] * 2, self.sends, (self.trace, self.mod.audit_resumed(self.event())))

    def test_a_process_that_is_told_things_and_never_answers_has_an_end(self):
        """Each ten minutes something is written in it (a task that ended, a message) and no turn comes out."""
        self.use()
        self.process(0, NOW + 5)
        self.make(0, False, [call(NOW - 20), result(NOW - 3)])
        self.switch()
        self.whole(20, 6 * HOUR, [(10 + k * 10 * MIN, lambda k=k: self.write(0, [result(NOW + 10 + k * 10 * MIN)])) for k in range(18)])
        self.assertGreaterEqual(len(self.sends), 1, (self.event()['done'], self.trace))

    def test_a_long_command_that_the_log_names_is_sent_its_notice(self):
        self.use()
        self.make(0, False, [result(NOW - 51 * MIN), call(NOW - 50 * MIN)])
        with mock.patch.object(self.mod, 'app_closed', lambda event: (NOW, {sid(0): [NOW - 2]})):
            self.switch()
            self.whole(until=40 * MIN)
        self.assertEqual([sid(0)], self.sends)

    def test_a_long_command_without_the_log_and_without_a_supervisor_is_heard_of(self):
        """Twenty minutes into a command at the switch, and the log of the app cannot be read."""
        self.use()
        self.make(0, False, [result(NOW - 21 * MIN), call(NOW - 20 * MIN)])
        self.closed()
        self.notes.clear()
        self.passes(3 * HOUR)
        self.assertEqual([], [s for s in self.sends if s == sid(0)])
        self.assertIn(sid(0), str(self.notes) + str(self.lines), self.mod.audit_resumed(self.event()))


if __name__ == '__main__':
    unittest.main()
