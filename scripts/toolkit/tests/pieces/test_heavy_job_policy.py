"""Tests for global/scripts/lib/heavy_job_policy.py: the pure queue policy of heavy-job (who may pass whom, who is
reserved, how the settings fall back) and the simulator that replays a workload under the old and the new policy.

Pure data: no process, no file, no clock. Times are seconds; a ticket's `ts` and `now` use the same clock. The workload of
the acceptance test is built here from a fixed seed, in the shape of the audit that motivated the change (design D7):
two cpu slots, one short slot, 61 hours, a weight-2 class that holds both slots for about 44 % of the time under the old
policy, and about 136 weight-1 jobs of which 40 are shorter than three minutes and declared short."""
import os
import random
import statistics
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.paths import REPO_ROOT  # noqa: E402

sys.path.insert(0, str(REPO_ROOT / 'global/scripts/lib'))
import heavy_job_policy as policy  # noqa: E402

MIN = 60.0
HOUR = 3600.0
NOW = 100 * HOUR


def ticket(waited_min, weight=1, pool='cpu', priority=False, need=None, repo='r1', short=False):
    return policy.Ticket(ts=NOW - waited_min * MIN, weight=weight, pool=pool, priority=priority, need=need, repo=repo,
                         short=short)


DEFAULTS = policy.settings({})
NEVER = lambda t: False       # noqa: E731  (no ticket can start)
ALWAYS = lambda t: True       # noqa: E731


class PassableTest(unittest.TestCase):
    def test_a_fresh_waiter_passes_nobody(self):
        head = ticket(20, weight=2)
        late = ticket(1)
        self.assertFalse(policy.passable(head, late, NOW, DEFAULTS, NEVER, pool_size=2))
        self.assertFalse(policy.may_probe(late, [head], NOW, DEFAULTS, NEVER, pool_size=2))

    def test_a_long_waiter_passes_a_head_whose_weight_does_not_fit(self):
        head = ticket(20, weight=2)
        late = ticket(12)
        fits = lambda t: t.weight <= 1      # noqa: E731  (one slot free: the weight-2 head cannot start)
        self.assertTrue(policy.passable(head, late, NOW, DEFAULTS, fits, pool_size=2))
        self.assertTrue(policy.may_probe(late, [head], NOW, DEFAULTS, fits, pool_size=2))

    def test_a_long_waiter_passes_a_head_blocked_by_its_memory(self):
        head = ticket(20, need=20)
        late = ticket(12)
        memory_short = lambda t: t.need is None      # noqa: E731  (the callback applies the ticket's own rules)
        self.assertTrue(policy.passable(head, late, NOW, DEFAULTS, memory_short, pool_size=2))

    def test_a_long_waiter_passes_a_full_pool_head_that_could_start(self):
        head = ticket(20, weight=2)
        late = ticket(12)
        self.assertTrue(policy.passable(head, late, NOW, DEFAULTS, ALWAYS, pool_size=2))
        # a weight-1 head that could start is not passed: arrival order is kept
        first = ticket(20)
        self.assertFalse(policy.passable(first, late, NOW, DEFAULTS, ALWAYS, pool_size=2))

    def test_a_reserved_ticket_is_never_passed(self):
        late = ticket(50)
        just_before = ticket(44.9, weight=2)
        at_the_limit = ticket(45, weight=2)
        self.assertTrue(policy.passable(just_before, late, NOW, DEFAULTS, NEVER, pool_size=2))
        self.assertFalse(policy.reserved(just_before, NOW, DEFAULTS))
        self.assertTrue(policy.reserved(at_the_limit, NOW, DEFAULTS))
        self.assertFalse(policy.passable(at_the_limit, late, NOW, DEFAULTS, NEVER, pool_size=2))
        self.assertFalse(policy.passable(at_the_limit, late, NOW, DEFAULTS, ALWAYS, pool_size=2))

    def test_a_priority_ticket_is_never_passed(self):
        head = ticket(0.1, weight=2, priority=True)
        late = ticket(30)
        self.assertTrue(policy.reserved(head, NOW, DEFAULTS))
        self.assertFalse(policy.passable(head, late, NOW, DEFAULTS, NEVER, pool_size=2))
        self.assertFalse(policy.may_probe(late, [head], NOW, DEFAULTS, NEVER, pool_size=2))

    def test_order_is_kept_among_tickets_that_can_start(self):
        # a weight-2 head behind one free slot, then two weight-1 tickets: the older one starts, the younger waits
        head, first, second = ticket(40, weight=2), ticket(30), ticket(20)
        one_slot_free = lambda t: t.weight <= 1      # noqa: E731
        self.assertTrue(policy.may_probe(first, [head], NOW, DEFAULTS, one_slot_free, pool_size=2))
        self.assertFalse(policy.may_probe(second, [head, first], NOW, DEFAULTS, one_slot_free, pool_size=2))

    def test_the_head_always_probes(self):
        self.assertTrue(policy.may_probe(ticket(0), [], NOW, DEFAULTS, NEVER, pool_size=2))

    def test_the_light_and_short_pools_stay_fifo(self):
        for pool in ('light', 'short'):
            head = ticket(20, weight=2, pool=pool)
            late = ticket(30, pool=pool)
            self.assertFalse(policy.passable(head, late, NOW, DEFAULTS, NEVER, pool_size=2), pool)
        # a cpu ticket never passes a ticket of another pool either
        self.assertFalse(policy.passable(ticket(20, pool='light'), ticket(30), NOW, DEFAULTS, NEVER, pool_size=2))

    def test_off_when_pass_after_is_zero(self):
        off = policy.settings({'pass_after_min': 0})
        self.assertEqual(off.warnings, [])
        head = ticket(20, weight=2)
        late = ticket(30)
        self.assertFalse(policy.passable(head, late, NOW, off, NEVER, pool_size=2))
        self.assertFalse(policy.defer_full_pool(head, [late], NOW, off, ALWAYS, pool_size=2))

    def test_the_waiting_time_is_measured_in_the_same_clock_as_the_stamps(self):
        # seconds in the configuration of a test: 0.005 min = 0.3 s, 0.01 min = 0.6 s
        quick = policy.settings({'pass_after_min': 0.005, 'reserve_after_min': 0.01})
        head = policy.Ticket(ts=10.0, weight=2, pool='cpu', priority=False, need=None, repo='a', short=False)
        late = policy.Ticket(ts=10.1, weight=1, pool='cpu', priority=False, need=None, repo='b', short=False)
        self.assertFalse(policy.passable(head, late, 10.2, quick, NEVER, pool_size=2))
        self.assertTrue(policy.passable(head, late, 10.5, quick, NEVER, pool_size=2))
        self.assertFalse(policy.passable(head, late, 10.7, quick, NEVER, pool_size=2))   # the head is reserved by now


class FullPoolHeadTest(unittest.TestCase):
    def test_a_full_pool_head_that_could_start_yields_to_a_long_waiter_that_can_start(self):
        head = ticket(20, weight=2)
        late = ticket(15)
        self.assertTrue(policy.defer_full_pool(head, [late], NOW, DEFAULTS, ALWAYS, pool_size=2))

    def test_it_does_not_yield_when_nobody_behind_has_waited_long_enough(self):
        head = ticket(20, weight=2)
        self.assertFalse(policy.defer_full_pool(head, [ticket(3)], NOW, DEFAULTS, ALWAYS, pool_size=2))

    def test_it_does_not_yield_when_the_one_behind_cannot_start(self):
        head = ticket(20, weight=2)
        late = ticket(15, need=20)
        cannot = lambda t: t.need is None      # noqa: E731
        self.assertFalse(policy.defer_full_pool(head, [late], NOW, DEFAULTS, cannot, pool_size=2))

    def test_it_does_not_yield_once_reserved(self):
        head = ticket(46, weight=2)
        self.assertFalse(policy.defer_full_pool(head, [ticket(40)], NOW, DEFAULTS, ALWAYS, pool_size=2))

    def test_a_head_that_is_not_a_full_pool_job_never_yields(self):
        self.assertFalse(policy.defer_full_pool(ticket(20), [ticket(15)], NOW, DEFAULTS, ALWAYS, pool_size=2))

    def test_the_one_that_starts_is_not_blocked_by_an_older_one_that_cannot_start(self):
        head = ticket(30, weight=2)
        stuck = ticket(25, need=20)
        late = ticket(15)
        cannot = lambda t: t.need is None      # noqa: E731
        self.assertTrue(policy.defer_full_pool(head, [stuck, late], NOW, DEFAULTS, cannot, pool_size=2))


class MayEnterPartlyTest(unittest.TestCase):
    def test_only_a_reserved_job_of_the_cpu_pool_that_needs_two_or_more(self):
        off = policy.settings({'reserved_partial_after_min': 0})
        for who, s, found in ((ticket(46, weight=2), DEFAULTS, True), (ticket(1, weight=2, priority=True), DEFAULTS, True),
                              (ticket(44, weight=2), DEFAULTS, False), (ticket(46), DEFAULTS, False),
                              (ticket(46, weight=2, pool='light'), DEFAULTS, False), (ticket(46, weight=2), off, False)):
            self.assertIs(policy.may_enter_partly(who, NOW, s), found, who)


class SettingsTest(unittest.TestCase):
    def test_the_defaults(self):
        s = policy.settings({})
        self.assertEqual(s.warnings, [])
        self.assertEqual((s.short_slots, s.short_max_s, s.short_ban_h, s.pass_after_min, s.reserve_after_min),
                         (1, 300, 24, 10, 45))
        self.assertEqual(s.reserved_partial_after_min, 10)
        self.assertEqual((s.full_pool_hold_max_min, s.need_memory_max_wait_min, s.keep_turn_window_min,
                          s.keep_turn_max_restores, s.history_max_lines, s.report_journal_timeout_s),
                         (30, 30, 60, 3, 20000, 20))
        self.assertEqual(policy.settings(None).short_slots, 1)

    def test_reserve_not_above_pass_falls_back_with_one_line(self):
        s = policy.settings({'pass_after_min': 50, 'reserve_after_min': 45})
        self.assertEqual((s.pass_after_min, s.reserve_after_min), (10, 45))
        self.assertEqual(len(s.warnings), 1)
        self.assertIn('reserve_after_min', s.warnings[0])
        self.assertIn('pass_after_min', s.warnings[0])
        equal = policy.settings({'pass_after_min': 20, 'reserve_after_min': 20})
        self.assertEqual((equal.pass_after_min, equal.reserve_after_min), (10, 45))
        self.assertEqual(len(equal.warnings), 1)

    def test_wrong_type_and_negative_fall_back(self):
        s = policy.settings({'short_max_s': 'five', 'short_ban_h': -1, 'short_slots': True, 'history_max_lines': 2.5,
                             'keep_turn_window_min': None, 'full_pool_hold_max_min': [30],
                             'report_journal_timeout_s': float('nan')})
        self.assertEqual((s.short_max_s, s.short_ban_h, s.short_slots, s.history_max_lines), (300, 24, 1, 20000))
        self.assertEqual((s.keep_turn_window_min, s.full_pool_hold_max_min, s.report_journal_timeout_s), (60, 30, 20))
        self.assertEqual(len(s.warnings), 7)
        for key in ('short_max_s', 'short_ban_h', 'short_slots', 'history_max_lines', 'keep_turn_window_min',
                    'full_pool_hold_max_min', 'report_journal_timeout_s'):
            self.assertEqual(sum(key in line for line in s.warnings), 1, key)

    def test_zero_turns_a_setting_off_and_is_valid(self):
        s = policy.settings({'short_slots': 0, 'pass_after_min': 0, 'full_pool_hold_max_min': 0,
                             'need_memory_max_wait_min': 0})
        self.assertEqual(s.warnings, [])
        self.assertEqual((s.short_slots, s.pass_after_min, s.full_pool_hold_max_min, s.need_memory_max_wait_min),
                         (0, 0, 0, 0))

    def test_fractions_are_accepted(self):
        s = policy.settings({'pass_after_min': 0.005, 'reserve_after_min': 0.01, 'need_memory_max_wait_min': 0.02,
                             'short_max_s': 1.5, 'full_pool_hold_max_min': 0.01})
        self.assertEqual(s.warnings, [])
        self.assertAlmostEqual(s.pass_after_s, 0.3)
        self.assertAlmostEqual(s.reserve_after_s, 0.6)
        self.assertAlmostEqual(s.need_memory_max_wait_s, 1.2)
        self.assertAlmostEqual(s.full_pool_hold_max_s, 0.6)
        self.assertEqual(s.short_max_s, 1.5)

    def test_unknown_keys_are_ignored(self):
        s = policy.settings({'default_slots': 4, 'yield': {'enabled': True}})
        self.assertEqual(s.warnings, [])


def job(arrival, run, weight=1, kind='test', short=False, project='p1', key=None, pool='cpu'):
    return {'arrival': arrival, 'run': run, 'weight': weight, 'kind': kind, 'short': short, 'project': project,
            'key': key or f'{project}-{kind}-{int(arrival)}', 'pool': pool}


def build_workload(seed=20261212, bursts=20, spread=(-5 * MIN, 60 * MIN), ml_runs=27):
    """The audit's shape: 61 h; two cpu slots; weight-2 ML jobs holding both slots about 44 % of the time under the old
    policy; 136 weight-1 jobs (40 shorter than three minutes and declared short; the other 96 with a median near
    7.5 min and a p90 near 28 min), arriving in bursts, as sessions do."""
    rng = random.Random(seed)
    horizon = 61 * HOUR
    trace = []
    # the weight-2 job is killed and relaunched again and again: 27 runs of about an hour, 27 h of the 61 in all
    for i in range(ml_runs):
        trace.append(job(i * (61 / ml_runs) * HOUR + rng.uniform(0, 0.3 * HOUR), rng.uniform(0.8, 1.2) * HOUR * 27 / ml_runs,
                         weight=2, kind='ml', project='p1', key=f'ml-{i}'))
    centers = sorted(rng.uniform(0.5 * HOUR, horizon - 1 * HOUR) for _ in range(bursts))
    projects = ['p2', 'p3', 'p4', 'p5', 'p6', 'p7', 'p8']
    kinds = ['test', 'test', 'build', 'gate', 'e2e']
    for n in range(136):
        center = centers[n % len(centers)]
        arrival = min(horizon, max(0.0, center + rng.uniform(*spread)))
        project = rng.choice(projects)
        if n < 40:
            trace.append(job(arrival, rng.uniform(30, 170), kind='test', short=True, project=project,
                             key=f'short-{project}-{n}'))
        else:
            run = 180 + rng.lognormvariate(6.15, 1.0)     # at least three minutes; with the shorts: median near 7.5, p90 near 28 min
            trace.append(job(arrival, run, kind=rng.choice(kinds), project=project, key=f'job-{project}-{n}'))
    return sorted(trace, key=lambda item: item['arrival'])


def non_ml_waits(results):
    return [r.wait for r in results if r.kind != 'ml']


class SimulationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace = build_workload()
        cls.settings = policy.settings({})
        cls.old = policy.simulate(cls.trace, 'old', cls.settings)
        cls.new = policy.simulate(cls.trace, 'new', cls.settings)

    def test_the_workload_has_the_audits_shape(self):
        weight_one = [item for item in self.trace if item['weight'] == 1]
        runs = sorted(item['run'] for item in weight_one)
        self.assertEqual(len(weight_one), 136)
        self.assertEqual(sum(1 for item in weight_one if item['short']), 40)
        self.assertTrue(all(item['run'] < 180 for item in weight_one if item['short']))
        self.assertTrue(6 * MIN <= statistics.median(runs) <= 10 * MIN, statistics.median(runs) / MIN)
        self.assertTrue(20 * MIN <= runs[int(0.9 * len(runs))] <= 40 * MIN, runs[int(0.9 * len(runs))] / MIN)
        held = sum(r.run * 2 for r in self.old if r.kind == 'ml')
        self.assertTrue(0.40 <= held / (61 * HOUR * 2) <= 0.50, held / (61 * HOUR * 2))

    def test_old_policy_reproduces_a_real_queue(self):
        median = statistics.median(non_ml_waits(self.old)) / MIN
        self.assertGreaterEqual(median, 15, f'old non-ML median wait {median:.1f} min')
        self.assertEqual(len(self.old), len(self.trace))
        self.assertTrue(all(r.lane == 'cpu' and not r.overstay and not r.demoted for r in self.old))

    def test_new_policy_halves_the_non_ml_median_wait(self):
        old = statistics.median(non_ml_waits(self.old))
        new = statistics.median(non_ml_waits(self.new))
        print(f'\n[acceptance] non-ML median wait: old {old / MIN:.1f} min, new {new / MIN:.1f} min, '
              f'ratio {new / old:.3f}', file=sys.stderr)
        self.assertLessEqual(new, 0.5 * old, f'new {new / MIN:.1f} min against old {old / MIN:.1f} min')

    def test_the_target_also_holds_without_the_short_lane(self):
        # the lane is the biggest single gain on this workload; the bounded pass-by and the demotion alone still halve it
        old = statistics.median(non_ml_waits(self.old))
        no_lane = policy.simulate(self.trace, 'new', policy.settings({'short_slots': 0}))
        new = statistics.median(non_ml_waits(no_lane))
        print(f'\n[acceptance] without the short lane: new {new / MIN:.1f} min, ratio {new / old:.3f}', file=sys.stderr)
        self.assertLessEqual(new, 0.5 * old)

    def test_a_full_pool_job_waits_at_most_reserve_plus_longest_run(self):
        longest = max(item['run'] for item in self.trace)
        bound = self.settings.reserve_after_s + longest
        waits = [r.wait for r in self.new if r.weight == 2]
        self.assertEqual(len(waits), 27)
        self.assertLessEqual(max(waits), bound, f'{max(waits) / MIN:.1f} min against {bound / MIN:.1f} min')

    def test_short_jobs_over_the_limit_are_stopped_in_the_simulation(self):
        trace = [job(0, 900, short=True, project='a', key='slow-a'),
                 job(2000, 100, short=True, project='a', key='slow-a'),      # the key lost the lane: cpu queue
                 job(2100, 100, short=True, project='b', key='fine-b')]
        results = policy.simulate(trace, 'new', policy.settings({}))
        first, second, third = results
        self.assertTrue(first.overstay)
        self.assertEqual(first.lane, 'short')
        self.assertEqual(first.end - first.start, 300)
        self.assertEqual(first.run, 300)
        self.assertEqual((second.lane, second.overstay), ('cpu', False))
        self.assertEqual((third.lane, third.overstay), ('short', False))
        # the old policy has no lane and no limit
        old = policy.simulate(trace, 'old', policy.settings({}))
        self.assertEqual([r.lane for r in old], ['cpu', 'cpu', 'cpu'])
        self.assertFalse(any(r.overstay for r in old))
        self.assertEqual(old[0].end - old[0].start, 900)


class TicketCwdTest(unittest.TestCase):
    """R2: a ticket may carry the working directory of its job (the live admission asks the waiter's own filesystem); the
    policy and the simulator ignore it."""

    def test_the_default_is_an_empty_directory(self):
        self.assertEqual(policy.Ticket(ts=0, weight=1).cwd, '')

    def test_it_is_part_of_the_ticket_without_changing_the_decisions(self):
        plain, placed = ticket(12), policy.Ticket(ts=NOW - 12 * MIN, weight=1, cwd='/some/dir')
        head = ticket(20, weight=2)
        self.assertEqual(policy.passable(head, plain, NOW, DEFAULTS, ALWAYS, pool_size=2),
                         policy.passable(head, placed, NOW, DEFAULTS, ALWAYS, pool_size=2))
        self.assertEqual(policy.reserved(plain, NOW, DEFAULTS), policy.reserved(placed, NOW, DEFAULTS))

    def test_simulate_gives_the_same_results_with_or_without_a_cwd(self):
        trace = build_workload(bursts=3, ml_runs=2)[:25]
        placed = [dict(item, cwd=f'/work/{item["project"]}') for item in trace]
        for name in ('old', 'new'):
            self.assertEqual(policy.simulate(trace, name, DEFAULTS), policy.simulate(placed, name, DEFAULTS))


class SimulatorMechanicsTest(unittest.TestCase):
    def test_old_policy_keeps_head_of_line(self):
        trace = [job(0, 1000, project='a'), job(1, 1000, project='b'), job(2, 1000, weight=2, kind='ml', project='c'),
                 job(3, 10, project='d')]
        old = policy.simulate(trace, 'old', policy.settings({}))
        self.assertEqual(old[3].start, 2001)       # behind the weight-2 head, which starts after both slots free and runs 1000 s
        self.assertEqual(old[2].start, 1001)

    def test_a_long_waiter_passes_a_weight_two_head_in_the_new_policy(self):
        trace = [job(0, 5000, project='a'), job(1, 5000, weight=2, kind='ml', project='b'), job(2, 60, project='c')]
        new = policy.simulate(trace, 'new', policy.settings({'short_slots': 0, 'reserved_partial_after_min': 0}))
        self.assertAlmostEqual(new[2].start, 2 + 600)                         # at its pass_after_min, on the free slot
        self.assertEqual(new[1].start, 5000)                                  # the head enters when the slots drain

    def test_a_fresh_arrival_does_not_pass(self):
        trace = [job(0, 5000, project='a'), job(1, 5000, weight=2, kind='ml', project='b'), job(2, 60, project='c')]
        new = policy.simulate(trace, 'new', policy.settings({'short_slots': 0, 'pass_after_min': 0,
                                                              'full_pool_hold_max_min': 0, 'reserved_partial_after_min': 0}))
        self.assertEqual(new[2].start, 10000)

    def test_a_reserved_head_enters_with_the_slot_there_is(self):
        """Three slots, two long jobs, a weight-2 head and four of weight 1 that come when it is reserved already."""
        trace = [job(0, 20000, project='a'), job(0, 20000, project='b'), job(10, 1000, weight=2, project='c'),
                 *(job(3000 + i, 100, project='d') for i in range(4))]
        new = policy.simulate(trace, 'new', policy.settings({'short_slots': 0}), cpu_slots=3)
        entered = 10 + 45 * MIN + 10 * MIN
        self.assertEqual((new[2].start, new[2].end, new[2].demoted), (entered, entered + 1000, True))
        self.assertEqual([r.start for r in new[3:]], [entered + 1000 + 100 * i for i in range(4)])
        off = policy.simulate(trace, 'new', policy.settings({'short_slots': 0, 'reserved_partial_after_min': 0}), cpu_slots=3)
        self.assertEqual(off[2].start, 20000, 'it kept the slot empty for the other two')

    def test_a_full_pool_job_is_demoted_while_somebody_waits(self):
        trace = [job(0, 20000, weight=2, kind='ml', project='a'), job(100, 60, project='b')]
        s = policy.settings({'short_slots': 0, 'full_pool_hold_max_min': 30})
        new = policy.simulate(trace, 'new', s)
        self.assertTrue(new[0].demoted)
        self.assertEqual(new[0].end, 20000)                  # never stopped, never shortened
        self.assertTrue(1800 <= new[1].start <= 1800 + 31)    # first poll after the hold limit
        old = policy.simulate(trace, 'old', s)
        self.assertEqual(old[1].start, 20000)

    def test_a_job_of_two_slots_is_demoted_in_a_bigger_pool_too(self):
        trace = [job(0, 20000, weight=2, kind='ml', project='a'), job(1, 20000, project='b'), job(100, 60, project='c')]
        new = policy.simulate(trace, 'new', policy.settings({'short_slots': 0, 'full_pool_hold_max_min': 30}), cpu_slots=3)
        self.assertEqual([r.demoted for r in new], [True, False, False])
        self.assertTrue(1800 <= new[2].start <= 1800 + 31)

    def test_nobody_waiting_means_no_demotion(self):
        trace = [job(0, 20000, weight=2, kind='ml', project='a')]
        new = policy.simulate(trace, 'new', policy.settings({}))
        self.assertFalse(new[0].demoted)

    def test_one_short_slot_per_repository(self):
        trace = [job(0, 100, short=True, project='a', key='x1'), job(1, 100, short=True, project='a', key='x2'),
                 job(2, 100, short=True, project='b', key='y1')]
        new = policy.simulate(trace, 'new', policy.settings({'short_slots': 2}))
        self.assertEqual(new[0].start, 0)
        self.assertEqual(new[2].start, 2)       # repository b starts ahead of the second job of a
        self.assertEqual(new[1].start, 100)

    def test_other_pools_are_not_simulated(self):
        trace = [job(0, 100, pool='light'), job(0, 100)]
        self.assertEqual(len(policy.simulate(trace, 'new', policy.settings({}))), 1)

    def test_an_unknown_policy_is_refused(self):
        with self.assertRaises(ValueError):
            policy.simulate([], 'other', policy.settings({}))


if __name__ == '__main__':
    unittest.main()
