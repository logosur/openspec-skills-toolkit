"""Refutation of «the sessions found late are news once an hour»: another fact is never held, and a session held is told.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_refutation_late_brake -v   (from the repository root)
"""
import unittest

from scripts.toolkit.tests.pieces import test_account_switch_refutation_log_state as log_state
from scripts.toolkit.tests.pieces.test_account_switch_hard_cases import HOUR
from scripts.toolkit.tests.pieces.test_account_switch_refutation_wakes import MIN, sid


class Helpers(log_state.LogState):
    """Only its helpers."""


for name in [n for n in dir(Helpers) if n.startswith('test_')]:
    setattr(Helpers, name, None)


class LateBrake(Helpers):

    def setUp(self):
        super().setUp()
        self.use()
        self.lose()

    def row(self, n, why='w'):
        return {'id': sid(n), 'name': f'T{n} ({sid(n)})', 'stop': 0, 'why': why}

    def check(self, name, *rows):
        return {'check': name, 'title': name, 'status': 'difference' if rows else 'ok', 'details': [r['name'] for r in rows],
                'rows': list(rows), 'wrong': name}

    def tell(self, *checks):
        before = len(self.notes)
        self.mod.audit_notify(self.event(), list(checks))
        return str(self.notes[before:])

    @unittest.expectedFailure      # as in main
    def test_another_fact_in_the_same_hour_is_told(self):
        self.closed()
        self.notes.clear()
        self.assertIn(sid(10), self.tell(self.check('found_late', self.row(10))))
        self.clock(self.now + 10 * MIN)
        for other, n in (('unanswered', 20), ('remote_control', 21), ('supervisors', 22)):
            with self.subTest(other=other):
                said = self.tell(self.check('found_late', self.row(10), self.row(11)), self.check(other, self.row(n)))
                self.assertIn(sid(n), said)
                self.assertNotIn(f'found_late:{sid(11)}', self.mod.audit_told(self.event()))
        self.clock(self.now + 61 * MIN)
        self.assertIn(sid(11), self.tell(self.check('found_late', self.row(10), self.row(11))))

    @unittest.expectedFailure      # as in main
    def test_two_reasons_and_more_than_five(self):
        self.closed()
        self.notes.clear()
        said = self.tell(self.check('found_late', *(self.row(n, 'ab'[n % 2]) for n in range(10, 18))))
        self.assertEqual(list(range(10, 15)), [n for n in range(10, 18) if sid(n) in said])
        self.assertIn('y 3 más', said)

    def test_one_that_arrives_when_the_switch_is_about_to_end(self):
        """The life of the switch ends inside the hour of the one before: it is still told."""
        for n in (10, 11):
            self.half_done(n, (20 + n * 10) * MIN)
        one, two = self.hidden(10), self.hidden(11)
        self.closed()
        self.notes.clear()
        self.passes(5 * HOUR + 10 * MIN)
        one()
        self.passes(5 * HOUR + 30 * MIN)
        self.assertIn(sid(10), str(self.notes))
        two()
        self.passes(9 * HOUR)
        self.assertIn(sid(11), str(self.notes), self.mod.found_late())


if __name__ == '__main__':
    unittest.main()
