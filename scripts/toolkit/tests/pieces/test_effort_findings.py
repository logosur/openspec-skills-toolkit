"""R2, R4, R5 and R6 of proportionate-effort: the `BUDGET` lines and which of them hold the turn of the root.

Synthetic machine only, with a clock the tests move and no desktop notice.
"""
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_effort_measure import RUN, EffortBase, effort
from scripts.toolkit.tests.pieces.test_hierarchy_stop import StopBase, watch
from scripts.toolkit.tests.pieces.test_mission_progress import iso


class FindingTest(StopBase, EffortBase):
    def setUp(self):
        super().setUp()
        idle = mock.patch.object(effort, 'standing_watchers', return_value=[])
        self.watchers = idle.start()
        self.addCleanup(idle.stop)

    def budget_lines(self, later=0):
        return [line for line in self.print_to_root(later) if line.startswith('BUDGET')]

    def over(self, ran_min=50, product_ago_min=40, **budget):
        rec = self.budgeted(self.worker(), ran_min * 60, **budget)
        self.says('cli-w', self.row(ran_min * 60 - 5, 'a', 3_000_000))
        return self.change(rec, progress={'print': rec['progress']['print'], 'at': iso(self.now - product_ago_min * 60)})

    def test_over_without_product_says_what_and_holds(self):
        rec = self.over()
        [line] = self.budget_lines()
        self.assertIn(f'BUDGET {rec["id"]} 50 of 45 min, 3.0 of 40 Mtok, no product since', line)
        self.assertIn(line, self.hold())
        self.assertEqual(self.budget_lines(10), [])             # once for each crossing

    def test_long_work_with_product_is_told_once_and_holds_nothing(self):
        self.over(200, 10, minutes=180)
        [line] = self.budget_lines()
        self.assertIn('advancing', line)
        self.assertNotIn('BUDGET', self.hold())

    def test_twice_the_budget_holds_whatever_its_product(self):
        self.over(95, 5)
        [line] = self.budget_lines()
        self.assertIn(line, self.hold())

    def test_enough_when_the_finish_is_proved_and_it_goes_on(self):
        rec = self.budgeted(self.worker(), 3600, minutes=180)
        self.says('cli-w', *[self.row(3600 - at * 240, f'm{at}') for at in range(15)])
        with mock.patch.object(effort.mission_progress, 'missing', return_value=[]):
            self.assertEqual(self.budget_lines(-40), [])
            [line] = self.budget_lines()
        self.assertIn(f'BUDGET {rec["id"]} enough', line)
        self.assertNotIn(line, self.hold())

    def test_the_third_time_the_same_run_is_asked_about(self):
        self.budgeted(self.worker(), minutes=180)
        ask = f'cloud-tests result {RUN}'
        self.says('cli-w', *[self.row(90 - at, f'm{at}', 2_000_000, command=ask) for at in range(3)])
        [line] = self.budget_lines()
        self.assertIn(f'asked 3 times about {RUN}', line)
        self.assertIn('6.0 Mtok read again: wait once, with a limit', line)

    def test_a_second_round_of_review(self):
        self.budgeted(self.worker(), minutes=180)
        self.says('cli-w', *[self.row(90 - at, f'm{at}', prompt='Try to break it.\nReview: the parser') for at in range(2)])
        [line] = self.budget_lines()
        self.assertIn('«the parser»: 2 of 1 rounds', line)

    def test_a_root_that_spends_and_directs_nothing(self):
        rec = self.mission(worktree=False, slug='quiet')
        self.change(rec, opened=iso(self.now - 7200), history=[{'at': iso(self.now - 7200), 'what': 'open'}],
                    state='parked', source={'kind': 'backlog', 'ref': 'r'},
                    park={'by': 'hour', 'why': 'w', 'at': iso(self.now), 'until': iso(self.now + 43200), 'times': 1})
        self.says('cli-sup', self.row(60, 'a', 21_000_000))
        with mock.patch.object(effort, '_acted', return_value=False):
            [line] = self.budget_lines()
        self.assertIn('BUDGET root 21.0 of 20 Mtok in the last hour', line)
        self.assertIn(line, self.hold())

    def test_standing_watchers_are_one_line_that_holds_nothing(self):
        self.watchers.return_value = [(900, 350)] * 9
        [line] = self.budget_lines()
        self.assertIn('9 standing watchers use 3.5 cores of the 0.45 budgeted', line)
        self.assertNotIn('BUDGET', self.hold())
        self.assertEqual(self.budget_lines(10), [])

    def test_a_turn_that_ends_measures_nothing(self):
        self.over()
        watch.findings(self.key, self.now, False, look=False)
        self.assertEqual(effort.load(self.key), {})


if __name__ == '__main__':
    unittest.main()
