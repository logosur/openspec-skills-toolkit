"""R2, R3 and R6 of proportionate-effort: the helpers and checks of a carrier against their budget.

Synthetic machine only, with a clock the tests move.
"""
import importlib
import json
import os
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_effort_measure import RUN, EffortBase, effort
from scripts.toolkit.tests.pieces.test_work_role import library

reviews = importlib.import_module(f'{library().__name__}.reviews')
BATCH = 'python3 -m unittest ' + ' '.join(f'tests.test_{n}' for n in range(15))


class TaskTest(EffortBase):
    def carrier(self, check='touched', **budget):
        return self.budgeted(self.worker(), check=check, **budget)

    def command(self, command, age_min, name='t1'):
        return {'id': name, 'type': 'command', 'title': command[:40], 'start': self.now - age_min * 60,
                'commands': [(101, command)], 'testing': True}

    def told(self, *tasks, later=0):
        return effort.of_tasks('cli-w', self.repo, list(tasks), self.now + later * 60, True)

    def cloud(self, minutes):
        folder = os.path.join(self.home, 'cloud')
        os.makedirs(folder, exist_ok=True)
        run = {'suite': 'all', 'result': {'exit': 0, 'duration_s': minutes * 60}}
        with open(os.path.join(folder, 'demo.json'), 'w') as fh:
            json.dump({'runs': {RUN: {'suite': 'all'}, 'b': run, 'c': run, 'd': run}}, fh)
        patch = mock.patch.dict(os.environ, {'CLOUD_TESTS_STATE': folder})
        patch.start()
        self.addCleanup(patch.stop)
        return f'cloud-tests wait {RUN} --timeout 3600'

    def test_a_suite_over_the_level_is_told_at_the_first_look_and_once(self):
        rec = self.carrier()
        wait = self.command(self.cloud(29), 0)
        self.assertIn(f'BUDGET {rec["id"]} task t1 it usually takes 29 min', self.told(wait))
        self.assertEqual(self.told(wait, later=5), '')

    def test_what_else_the_folder_of_the_ledgers_holds_is_left_alone(self):
        wait = self.cloud(29)
        folder = os.environ['CLOUD_TESTS_STATE']
        for name, text in (('demo.pump.lock', '4321\n'), ('a.json', '7'), ('b.json', '{"runs": 3}')):
            with open(os.path.join(folder, name), 'w') as fh:
                fh.write(text)
        self.assertEqual(effort.usual_of(wait, self.repo, self.now), 29 * 60)

    def test_a_suite_its_level_allows_is_not_told_within_one_and_a_half_times(self):
        self.carrier('full', damage='high')
        self.assertEqual(self.told(self.command(self.cloud(29), 35)), '')

    def test_many_test_files_in_one_process(self):
        self.carrier()
        self.assertIn('15 test files in one process: split them in parallel', self.told(self.command(BATCH, 0)))
        self.assertEqual(effort.serial_files(BATCH + ' -n 4'), 0)
        self.assertEqual(effort.serial_files('pytest tests/test_one.py'), 1)

    def test_a_check_over_its_budget_and_at_twice_it_goes_up(self):
        rec = self.carrier()
        self.assertIn('12 of 10 min of a check', self.told(self.command('make build', 12)))
        self.assertEqual(effort._up(self.key, self.now), [])
        self.told(self.command('make build', 21))
        [[subject, facts, text]] = effort._up(self.key, self.now)
        self.assertEqual((subject, facts), (f'{rec["id"]} task t1', ['t1', effort.HOLDS]))
        self.assertIn('twice its budget', text)
        self.told(later=1)                          # it ended
        self.assertEqual(effort._up(self.key, self.now), [])

    def test_a_helper_takes_the_budget_line_of_its_launch(self):
        self.carrier()
        path = os.path.join(self.home, 'helper.jsonl')
        with open(path, 'w') as fh:
            fh.write(json.dumps({'type': 'user', 'message': {'content': 'Do it.\nBudget: 5 min, 2 Mtok'}}) + '\n')
        helper = {'id': 'a1', 'type': 'agent', 'title': 'piece', 'start': self.now - 360, 'commands': [],
                  'thread': {'path': path}}
        self.assertIn('6 of 5 min', self.told(helper))

    def test_a_session_without_a_mission_is_told_nothing(self):
        self.assertEqual(effort.of_tasks('cli-sup', self.repo, [self.command(BATCH, 90)], self.now, True), '')

    def test_the_review_carries_it_and_a_fault_costs_nothing(self):
        self.carrier()
        self.assertIn('BUDGET', reviews.budgets('cli-w', self.repo, [self.command(BATCH, 0)], self.now, False))
        with mock.patch.object(effort, 'of_tasks', side_effect=ValueError('boom')):
            self.assertEqual(reviews.budgets('cli-w', self.repo, [], self.now, True), '')


if __name__ == '__main__':
    unittest.main()
