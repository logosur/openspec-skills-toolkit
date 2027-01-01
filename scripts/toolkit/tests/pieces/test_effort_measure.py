"""R2 and R7 of proportionate-effort: what a mission and the root spent, read by offset and kept on disk.

Synthetic machine only, with a clock the tests move.
"""
import importlib
import json
import os
import time
import unittest

from scripts.toolkit.tests.pieces.test_hierarchy_findings import FindingsBase
from scripts.toolkit.tests.pieces.test_work_role import library

effort = importlib.import_module(f'{library().__name__}.effort')
RUN = '20270101-101010-ab12'


class EffortBase(FindingsBase):
    def row(self, ago_s, message='m1', tokens=1000, tool=None, command=None, prompt=None):
        content = [{'type': 'text', 'text': 'working'}]
        if command or prompt:
            name, given = ('Bash', {'command': command}) if command else ('Agent', {'prompt': prompt})
            content = [{'type': 'tool_use', 'id': tool or message, 'name': name, 'input': given}]
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(self.now - ago_s))
        return json.dumps({'type': 'assistant', 'timestamp': stamp,
                           'message': {'id': message, 'role': 'assistant', 'content': content,
                                       'usage': {'input_tokens': tokens, 'output_tokens': 0}}}) + '\n'

    def says(self, cli, *rows):
        path = os.path.join(self.env['SUPERVISOR_PROJECTS_DIR'], 'demo', f'{cli}.jsonl')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'a') as fh:
            fh.write(''.join(rows))
        return path

    def budgeted(self, rec, since_ago_s=3600, **budget):
        given = {'size': 'small', 'damage': 'low', 'check': 'touched', 'minutes': 45, 'tokens': 40_000_000,
                 'since': effort._stamp(self.now - since_ago_s), 'from': 'default', 'exits': [], **budget}
        return self.change(rec, budget=given, opened=effort._stamp(self.now - since_ago_s))


class MeasureTest(EffortBase):
    def test_tokens_of_the_carrier_since_the_budget_started(self):
        rec = self.budgeted(self.worker(), 600)
        self.says('cli-w', self.row(900, 'old'), self.row(300, 'a'), self.row(300, 'a'), self.row(200, 'b', 500))
        got = effort.spent(self.key, rec, {}, self.now)
        self.assertEqual(got['tokens'], 1500)       # one message once, and nothing from before

    def test_minutes_are_those_of_its_clock(self):
        rec = self.budgeted(self.worker(), 600)
        self.assertEqual(effort.spent(self.key, rec, {}, self.now)['minutes'], 10)

    def test_a_second_look_reads_nothing(self):
        rec = self.budgeted(self.worker())
        path = self.says('cli-w', self.row(300, 'a'))
        state = {}
        effort.spent(self.key, rec, state, self.now)
        effort.save(self.key, state)
        again = effort.load(self.key)
        self.assertFalse(effort.read(path, again['paths'][path]))
        self.assertEqual(effort.spent(self.key, rec, again, self.now)['tokens'], 1000)

    def test_a_mission_opened_before_counts_from_the_first_look(self):
        rec = self.worker()
        self.says('cli-w', self.row(3000, 'old'))
        state = {}
        got = effort.spent(self.key, rec, state, self.now)
        self.assertEqual((got['budget']['minutes'], got['tokens'], got['minutes']), (45, 0, 0))
        self.assertEqual(effort.spent(self.key, rec, state, self.now + 300)['minutes'], 5)

    def test_the_same_wait_asked_again_until_other_work(self):
        seen, ask = {}, f'cloud-tests result {RUN}'
        path = self.says('cli-w', self.row(90, 'a', command=ask), self.row(60, 'b', command=ask))
        effort.read(path, seen)
        self.assertEqual(seen['asks'][RUN], [2, 2000])
        self.says('cli-w', self.row(30, 'c', command='make build'))
        effort.read(path, seen)
        self.assertNotIn('asks', seen)

    def test_only_an_id_of_a_job_or_of_a_run_counts_as_asked_about(self):
        folder, number = '057010660457', '18264850377'
        seen = {'asks': {folder: [9, 9000]}}
        self.assertEqual(effort.asked_ids(f'heavy-job status > /tmp/s/{folder}/scratchpad/{number}.log'), set())
        self.assertEqual(effort.asked_ids(f'gh run view {number} --log > /tmp/s/{folder}/run.log'), {number})
        self.assertEqual(effort.asked_ids(f'cloud-tests wait {RUN}'), {RUN})
        self.assertEqual(effort.asks_of(seen), [])

    def test_the_root_by_the_last_hour(self):
        self.says('cli-sup', self.row(7200, 'old'), self.row(60, 'a', 700))
        self.assertEqual(effort.root_spent('local_sup', {}, self.now), 700)

    def test_a_damaged_file_is_logged(self):
        os.makedirs(os.path.dirname(effort.state_path(self.key)), exist_ok=True)
        with open(effort.state_path(self.key), 'w') as fh:
            fh.write('{')
        self.assertEqual(effort.load(self.key), {})
        with open(os.path.join(effort.util.home(), 'hook-errors.log')) as fh:
            self.assertIn('the file of spending', fh.read())


if __name__ == '__main__':
    unittest.main()
