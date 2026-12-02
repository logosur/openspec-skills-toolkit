"""Tests for scripts/ci-shard.py. Run: python3 -m unittest scripts/test_ci_shard.py"""
from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('ci_shard', HERE / 'ci-shard.py')
cs = importlib.util.module_from_spec(spec)
sys.modules['ci_shard'] = cs
spec.loader.exec_module(cs)


def fake_ids(spec_: dict[str, int]) -> list[str]:
    """{'pkg.mod.ClassA': 3} -> three ids of that class."""
    return [f'{cls}.test_{i}' for cls, count in spec_.items() for i in range(count)]


UNEVEN = {
    'p.m1.Big': 40, 'p.m1.Mid': 12, 'p.m2.A': 9, 'p.m2.B': 9, 'p.m3.C': 7,
    'p.m3.D': 5, 'p.m4.E': 3, 'p.m4.F': 2, 'p.m5.G': 1, 'p.m5.H': 1,
}


class PartitionTest(unittest.TestCase):
    def test_every_id_lands_in_exactly_one_shard_for_every_count(self):
        ids = fake_ids(UNEVEN)
        for n in range(1, 13):
            with self.subTest(n=n):
                shards = cs.partition(ids, n)
                self.assertEqual(len(shards), n)
                self.assertEqual(cs.exact_cover(ids, shards), [])
                self.assertEqual(sorted(t for s in shards for t in s), sorted(ids))

    def test_a_class_is_never_split(self):
        shards = cs.partition(fake_ids(UNEVEN), 4)
        for cls in UNEVEN:
            holders = [i for i, s in enumerate(shards) if any(cs.class_of(t) == cls for t in s)]
            self.assertEqual(len(holders), 1, cls)

    def test_is_deterministic_and_independent_of_input_order(self):
        ids = fake_ids(UNEVEN)
        first = cs.partition(ids, 5)
        self.assertEqual(first, cs.partition(ids, 5))
        self.assertEqual(first, cs.partition(list(reversed(ids)), 5))

    def test_balances_by_weight_not_by_count(self):
        ids = fake_ids({'p.m.Slow': 2, 'p.m.Fast1': 30, 'p.m.Fast2': 30})
        weights = {'p.m.Slow': {'seconds': 100, 'tests': 2}, 'p.m.Fast1': {'seconds': 10, 'tests': 30},
                   'p.m.Fast2': {'seconds': 10, 'tests': 30}}
        shards = cs.partition(ids, 2, weights)
        slow_shard = next(s for s in shards if any(cs.class_of(t) == 'p.m.Slow' for t in s))
        self.assertEqual({cs.class_of(t) for t in slow_shard}, {'p.m.Slow'})
        self.assertEqual(cs.shard_loads(shards, weights), [100.0, 20.0] if slow_shard is shards[0] else [20.0, 100.0])

    def test_stale_weights_never_lose_or_duplicate_a_test(self):
        ids = fake_ids(UNEVEN)
        stale = {'gone.Class': {'seconds': 999, 'tests': 3}, 'p.m1.Big': {'seconds': 1, 'tests': 40}}
        shards = cs.partition(ids, 4, stale)
        self.assertEqual(cs.exact_cover(ids, shards), [])

    def test_an_unknown_class_gets_the_median_measured_rate(self):
        groups = {'new.Class': ['new.Class.test_a', 'new.Class.test_b']}
        weights = {'a.A': {'seconds': 2, 'tests': 4}, 'b.B': {'seconds': 9, 'tests': 3}, 'c.C': {'seconds': 1, 'tests': 1}}
        self.assertEqual(cs.class_weights(groups, weights), {'new.Class': 2.0})  # median rate 1.0 s/test

    def test_rejects_a_shard_count_below_one(self):
        with self.assertRaises(ValueError):
            cs.partition(['a.B.test_c'], 0)

    def test_more_shards_than_classes_leaves_some_empty_but_covers_everything(self):
        ids = fake_ids({'p.m.Only': 3})
        shards = cs.partition(ids, 4)
        self.assertEqual(cs.exact_cover(ids, shards), [])
        self.assertEqual(sum(1 for s in shards if s), 1)


class ExactCoverTest(unittest.TestCase):
    def test_reports_a_lost_test(self):
        problems = cs.exact_cover(['a.B.test_1', 'a.B.test_2'], [['a.B.test_1']])
        self.assertEqual(problems, ['lost: a.B.test_2'])

    def test_reports_a_duplicated_test(self):
        problems = cs.exact_cover(['a.B.test_1'], [['a.B.test_1'], ['a.B.test_1']])
        self.assertEqual(problems, ['duplicated: a.B.test_1 (shards 1 and 2)'])

    def test_reports_a_test_that_is_not_in_the_suite(self):
        problems = cs.exact_cover(['a.B.test_1'], [['a.B.test_1', 'a.B.test_9']])
        self.assertEqual(problems, ['unexpected: a.B.test_9'])

    def test_passes_on_an_exact_cover(self):
        self.assertEqual(cs.exact_cover(['x.Y.t1', 'x.Y.t2'], [['x.Y.t2'], ['x.Y.t1']]), [])


class RealSuiteTest(unittest.TestCase):
    """The shards of the real suite, discovered as CI discovers it, are an exact cover for the counts CI may use."""

    @classmethod
    def setUpClass(cls):
        cls.ids = [t.id() for t in cs.discover()]
        cls.weights = cs.load_weights()

    def test_discovery_finds_the_suite_without_repeats(self):
        self.assertGreater(len(self.ids), 1000)
        self.assertEqual(len(self.ids), len(set(self.ids)))

    def test_exact_cover_for_one_to_eight_shards(self):
        for n in range(1, 9):
            with self.subTest(n=n):
                self.assertEqual(cs.exact_cover(self.ids, cs.partition(self.ids, n, self.weights)), [])

    def test_the_weights_file_is_well_formed(self):
        for cls, entry in self.weights.items():
            self.assertGreater(entry['tests'], 0, cls)
            self.assertGreaterEqual(entry['seconds'], 0, cls)


class CheckReportsTest(unittest.TestCase):
    def run_check(self, n: int, reports: dict[str, dict], weights_out: str | None = None) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in reports.items():
                (Path(tmp) / name).write_text(json.dumps(data), encoding='utf-8')
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                code = cs.cmd_check_reports(type('A', (), {'shards': n, 'directory': tmp, 'weights_out': weights_out})())
            return code, err.getvalue()

    def reports_for(self, n: int) -> dict[str, dict]:
        ids = [t.id() for t in cs.discover()]
        shards = cs.partition(ids, n, cs.load_weights())
        return {f'shard-{i}.json': {'shard': i, 'of': n, 'ran': s} for i, s in enumerate(shards, 1)}

    def test_accepts_the_reports_of_a_complete_run(self):
        code, err = self.run_check(3, self.reports_for(3))
        self.assertEqual((code, err), (0, ''))

    def test_writes_the_measured_seconds_of_every_class_when_asked(self):
        reports = self.reports_for(2)
        reports['shard-1.json']['classes'] = {'a.A': {'seconds': 1.5, 'tests': 2}}
        reports['shard-2.json']['classes'] = {'b.B': {'seconds': 4.0, 'tests': 3}}
        with tempfile.TemporaryDirectory() as out:
            target = Path(out) / 'weights.json'
            code, err = self.run_check(2, reports, str(target))
            self.assertEqual((code, err), (0, ''))
            self.assertEqual(json.loads(target.read_text(encoding='utf-8')),
                             {'a.A': {'seconds': 1.5, 'tests': 2}, 'b.B': {'seconds': 4.0, 'tests': 3}})

    def test_fails_when_a_shard_report_is_missing(self):
        reports = self.reports_for(3)
        del reports['shard-2.json']
        code, err = self.run_check(3, reports)
        self.assertEqual(code, 1)
        self.assertIn('missing reports for shards: [2]', err)

    def test_fails_when_a_shard_ran_one_test_fewer(self):
        reports = self.reports_for(3)
        reports['shard-1.json']['ran'].pop()
        code, err = self.run_check(3, reports)
        self.assertEqual(code, 1)
        self.assertIn('lost:', err)

    def test_fails_when_a_test_ran_twice(self):
        reports = self.reports_for(3)
        reports['shard-1.json']['ran'].append(reports['shard-2.json']['ran'][0])
        code, err = self.run_check(3, reports)
        self.assertEqual(code, 1)
        self.assertIn('duplicated:', err)

    def test_infers_the_shard_count_from_the_reports(self):
        code, err = self.run_check(None, self.reports_for(4))
        self.assertEqual((code, err), (0, ''))

    def test_fails_without_any_report(self):
        code, err = self.run_check(None, {})
        self.assertEqual(code, 1)
        self.assertIn('no shard reports', err)

    def test_fails_when_the_same_shard_reported_twice(self):
        reports = self.reports_for(2)
        reports['again.json'] = dict(reports['shard-1.json'])
        code, err = self.run_check(2, reports)
        self.assertEqual(code, 1)
        self.assertIn('reported twice', err)

    def test_fails_when_the_reports_were_made_for_another_shard_count(self):
        code, err = self.run_check(4, self.reports_for(3))
        self.assertEqual(code, 1)
        self.assertIn('expected 4', err)


class RunTest(unittest.TestCase):
    def test_run_rejects_an_index_outside_the_range(self):
        for index in (0, 4):
            with self.subTest(index=index), redirect_stderr(io.StringIO()):
                self.assertEqual(cs.main(['run', '3', str(index)]), 2)


if __name__ == '__main__':
    unittest.main()
