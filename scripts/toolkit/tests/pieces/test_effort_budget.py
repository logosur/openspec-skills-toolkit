"""R1 and R8 of proportionate-effort: the budget `mission open` writes, and what it learns from the ones that ended."""
import importlib
import unittest

from scripts.toolkit.tests.pieces.test_mission_cmd import CommandBase, command, missions
from scripts.toolkit.tests.pieces.test_work_role import library

effort = importlib.import_module(f'{library().__name__}.effort')


class BudgetTest(CommandBase):
    def open_support(self, *extra, code=0):
        return self.open('--finish', 'commit', *extra, slug=None, code=code, raw=True)

    def last(self):
        return max(missions.all(self.key), key=lambda rec: rec['history'][0]['at'] if rec.get('history') else '')

    def test_support_takes_the_default_and_prints_the_line(self):
        text = self.open_support()
        budget = missions.all(self.key)[0]['budget']
        self.assertEqual((budget['size'], budget['damage'], budget['check'], budget['minutes'], budget['tokens'],
                          budget['from']), ('small', 'low', 'touched', 45, 40_000_000, 'default'))
        self.assertIn('Budget: 45 min, 40 Mtok, check touched (small, damage low)', text)

    def test_full_check_on_low_damage_needs_a_reason(self):
        text = self.open_support('--check', 'full', code=command.missions.EXIT_REFUSED)
        self.assertIn('`small`', text)
        self.assertIn('`touched`', text)
        self.assertEqual(missions.all(self.key), [])
        self.open_support('--check', 'full', '--why', 'the order names the whole suite')
        budget = missions.all(self.key)[0]['budget']
        self.assertEqual((budget['check'], budget['from']), ('full', 'root: the order names the whole suite'))

    def test_high_damage_is_full_without_a_reason_and_is_not_lowered(self):
        self.open_support('--damage', 'high', '--check', 'touched', code=command.missions.EXIT_REFUSED)
        self.open_support('--damage', 'high')
        self.assertEqual(missions.all(self.key)[0]['budget']['check'], 'full')

    def test_a_larger_size_needs_a_reason(self):
        self.open_support('--size', 'large', code=command.missions.EXIT_REFUSED)
        self.open_support('--size', 'answer')
        self.assertEqual(missions.all(self.key)[0]['budget']['minutes'], 15)

    def ended(self, minutes, times=6):
        for number in range(times):
            made = self.open('--finish', 'commit', slug=None)
            missions.update(self.key, made['id'], lambda rec: rec['budget'].update(
                spent={'minutes': minutes, 'tokens': 40_000_000, 'at': f'2027-01-01T0{number}:00:00+00:00'}))

    def test_it_learns_from_the_ones_that_ended(self):
        self.ended(30)
        self.assertEqual(effort.default(self.key, 'small'), (30, 40_000_000, 'learned'))

    def test_waste_does_not_teach(self):
        self.ended(300)
        self.assertEqual(effort.default(self.key, 'small')[0], 67)

    def test_the_line_of_a_launch(self):
        self.assertEqual(effort.from_brief('Do it.\nBudget: 20 min, 5 Mtok, check full\n'),
                         {'minutes': 20, 'tokens': 5_000_000, 'check': 'full'})
        self.assertEqual(effort.from_brief('Do it.'), {'minutes': 30, 'tokens': 10_000_000, 'check': 'touched'})


if __name__ == '__main__':
    unittest.main()
