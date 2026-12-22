"""Tests for the burst rule of the resume approval (change resume-cost-approval, group 9): the 15-minute sum counts
the wakes that were let out, not the looks of a waker.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_resume_approval_burst -v   (from the repository root)

A look (`--peek`) adds nothing to a later question, because a waker that delivers through a message asks again at the
send and that second, spending ask is the wake. Inside one question the targets granted so far do count against the
next ones, so one pass cannot let a crowd of cheap wakes out together. A target counts once in the window.
"""
import unittest

from scripts.toolkit.tests.pieces.test_resume_approval import Harness, NOW

import resume_ledger as ledger   # noqa: E402  (the harness has put the library on the path)


class BurstTests(Harness):

    def cheap(self, count, ctx=130000):
        return [self.seed_stopped(f'cli-burst-{i}', ctx) for i in range(count)]

    def verdicts(self, answer):
        return [r['verdict'] for r in answer['results']]

    def test_repeated_looks_at_one_session_add_nothing(self):
        looked, *others = self.cheap(4)
        self.calls_file([self.call('cli-burst-0', NOW - 3 * 3600, ctx=193705)])   # the same size as the observed case
        for minute in range(8):
            ledger.admit('revive', [looked], now=NOW - (8 - minute) * 60, peek=True)
        for target in others:
            self.assertEqual('GRANT below threshold', self.verdicts(ledger.admit('revive', [target], now=NOW,
                                                                                 peek=True))[0])

    def test_one_target_let_out_twice_counts_once(self):
        a, b, c, d = self.cheap(4)
        for minute in (9, 6, 3):
            ledger.admit('gate', [a], now=NOW - minute * 60)               # real asks of the same wake
        ledger.admit('gate', [b], now=NOW - 60)
        # a counts 130 000 once, b 130 000: the third one (130 000) is 390 000 in all, below the figure
        self.assertEqual(['GRANT below threshold'], self.verdicts(ledger.admit('gate', [c], now=NOW)))
        self.assertEqual(['WAIT approval'], self.verdicts(ledger.admit('gate', [d], now=NOW)))

    def test_a_look_and_the_ask_that_spends_it_are_one_wake(self):
        a, b, c, d = self.cheap(4)
        for target in (a, b, c):
            ledger.admit('revive', [target], now=NOW - 120, peek=True)
        for target in (a, b, c):
            ledger.admit('gate', [target], now=NOW - 60)                   # each one went out: three wakes of 130 000
        answer = ledger.admit('revive', [d], now=NOW, peek=True)
        self.assertEqual(['WAIT approval'], self.verdicts(answer))
        self.assertEqual('burst', answer['results'][0]['rule'])

    def test_ten_cheap_targets_in_one_look_stop_at_the_threshold(self):
        targets = self.cheap(10)
        answer = ledger.admit('revive', targets, now=NOW, peek=True)
        self.assertEqual(['GRANT below threshold'] * 3 + ['WAIT approval'] * 7, self.verdicts(answer))
        self.assertEqual({'burst'}, {r['rule'] for r in answer['results'][3:]})

    def test_real_asks_of_different_targets_add_up(self):
        targets = self.cheap(4)
        for minute, target in zip((8, 6, 4), targets):
            ledger.admit('nudge-limit', [target], now=NOW - minute * 60)
        answer = ledger.admit('nudge-limit', [targets[3]], now=NOW)
        self.assertEqual(['WAIT approval'], self.verdicts(answer))
        self.assertEqual({'tokens': 390000, 'count': 3}, ledger.pending()[targets[3]]['burst'])

    def test_a_wake_older_than_the_window_is_forgotten(self):
        targets = self.cheap(4)
        for target in targets[:3]:
            ledger.admit('gate', [target], now=NOW - 20 * 60)
        self.assertEqual(['GRANT below threshold'], self.verdicts(ledger.admit('gate', [targets[3]], now=NOW)))


if __name__ == '__main__':
    unittest.main()
