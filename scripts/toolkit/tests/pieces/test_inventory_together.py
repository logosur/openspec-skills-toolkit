"""Many rows that stop at once are one alarm, `together` (V-39, V-40). Functions of their arguments: no machine."""
import sys
import unittest

from scripts.toolkit.paths import REPO_ROOT

sys.path[:0] = [str(REPO_ROOT / 'global/scripts/lib')]
from supervisor.inventory import memory, rules, run  # noqa: E402
from supervisor.inventory.sources import Thing  # noqa: E402

M = 60
NOW = 1_800_000_000


class TogetherTest(unittest.TestCase):
    def merge(self, data, at, late, well=(), resting=0):
        """One pass at minute `at`: `late` is {id: minute its deadline passed}."""
        now = NOW + at * M
        seen = {'things': [], 'failed': {}, 'not_looked': [], 'lost': ''}
        rows = [(name, 'turn', rules.Verdict('quiet', NOW + since * M)) for name, since in late.items()]
        rows += [(name, 'turn', rules.Verdict()) for name in well]
        rows += [(f'rest{n}', 'rest', rules.Verdict()) for n in range(resting)]
        for name, state, verdict in rows:
            thing = Thing(id=f'session:{name}', kind='session', state=state, project='/p', label=name)
            seen['things'].append(('sessions', thing, verdict, 'sup'))
        return memory.merge(data, seen, now, {})

    def line(self, data):
        return run._line([r for r in data['rows'].values() if r['alarm']])

    def test_many_at_once_are_one_alarm_that_keeps_its_first_age(self):          # V-39
        eight = {f'a{n}': 0 for n in range(8)}
        data = self.merge(memory.empty(), 1, eight, resting=30)
        line = self.line(data)
        self.assertTrue(line.startswith('1 not advancing: 8 sessions of 8 that stopped together since'), line)
        self.assertIn('common cause', line)
        self.assertTrue(all(f'session:a{n}' in line for n in range(8)), line)
        since = data['together']['session']['since']
        data = self.merge(data, 40, {'a0': 0}, well=[f'a{n}' for n in range(1, 8)])
        self.assertTrue(self.line(data).startswith('1 not advancing: 1 session of 8 that stopped together'), self.line(data))
        self.assertEqual(data['together']['session']['since'], since)
        self.assertEqual(data['rows']['session:a0']['tell'], ['supervisor', 'owner'])
        data = self.merge(data, 50, {}, well=eight)
        self.assertEqual(data['together'], {})

    def test_two_of_six_are_two_alarms(self):                                   # V-40
        data = self.merge(memory.empty(), 1, {'a': 0, 'b': 0}, well='cdef')
        self.assertEqual(data['together'], {})
        self.assertTrue(self.line(data).startswith('2 not advancing: session:a'), self.line(data))

    def test_three_that_are_not_most_or_far_apart_are_not_together(self):
        self.assertEqual(self.merge(memory.empty(), 1, {'a': 0, 'b': 0, 'c': 0}, well='defg')['together'], {})
        self.assertEqual(self.merge(memory.empty(), 30, {'a': 0, 'b': 10, 'c': 20})['together'], {})


if __name__ == '__main__':
    unittest.main()
