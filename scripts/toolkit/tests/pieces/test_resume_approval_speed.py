"""Tests for the speed of the resume approval (change resume-cost-approval, group 9).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_resume_approval_speed -v   (from the repository root)

One `admit` reads the usage-watch call records once, whatever the number of targets, and answers what it answered
when every target was read apart. A client that times out on several targets asks again target by target, within one
bound, and does not repeat a question that has just failed. Nothing here depends on how fast the machine is: the reads
are counted, and the slow command is a stand-in that sleeps far longer than any timeout used.
"""
import builtins
import json
import os
import random
import sys
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_resume_approval import Harness, HOUR, LIB, NOW

if LIB not in sys.path:
    sys.path.insert(0, LIB)
from supervisor import resume_admit   # noqa: E402
import resume_cost as cost            # noqa: E402
import resume_ledger as ledger        # noqa: E402


def opens_of_calls(counter):
    """A replacement of `open` that counts the readings of every day file of the call records."""
    real = builtins.open

    def counting(path, *args, **kwargs):
        mode = args[0] if args else kwargs.get('mode', 'r')
        if isinstance(path, str) and '/calls/' in path and path.endswith('.jsonl') and 'r' in mode:
            counter[path] = counter.get(path, 0) + 1
        return real(path, *args, **kwargs)
    return counting


class ReadOnceTests(Harness):

    def seed_batch(self, count, ctx=130000):
        self.seed_windows()      # readings with qualifying pairs: the calibration reads the call records too
        return [self.seed_stopped(f'cli-many-{i}', ctx) for i in range(count)]

    def test_the_call_records_are_read_once_for_any_number_of_targets(self):
        targets = self.seed_batch(6)
        reads = {}
        with mock.patch.object(builtins, 'open', opens_of_calls(reads)):
            answer = self.admit('revive', targets)
        self.assertEqual(6, len(answer['results']))
        self.assertTrue(reads, 'the records were never read')
        self.assertEqual({1}, set(reads.values()), reads)

    def test_a_scope_reads_a_file_again_only_when_it_changed(self):
        self.seed_batch(1)
        sd = cost.usage_config()['state_dir']
        reads = {}
        with mock.patch.object(builtins, 'open', opens_of_calls(reads)):
            with cost.records_scope():
                first = cost.call_records(sd)
                self.assertEqual(first, cost.call_records(sd))
                self.assertEqual({1}, set(reads.values()))
                self.calls_file([self.call('late', NOW - 60)])      # the file grew
                self.assertEqual(len(first) + 1, len(cost.call_records(sd)))
                self.assertEqual({1, 2}, set(reads.values()) | {1, 2})
        self.assertIsNone(cost._SCOPE)    # nothing is kept once the scope closes

    def test_the_usage_data_is_built_again_only_for_a_later_instant_with_a_call_between(self):
        self.seed_batch(1)
        cfg = cost.usage_config()
        built = []
        from usage_watch import data as usage_data
        original = usage_data.Data.__init__

        def counting(this, *args, **kwargs):
            built.append(args[1])
            return original(this, *args, **kwargs)
        with mock.patch.object(usage_data.Data, '__init__', counting):
            with cost.records_scope():
                first = cost.usage_data_for(cfg, NOW)
                self.assertIs(first, cost.usage_data_for(cfg, NOW))
                self.assertIs(first, cost.usage_data_for(cfg, NOW + 5))   # no call between the two instants
                self.assertEqual([NOW], built)
                self.calls_file([self.call('between', NOW + 2)])         # a call lands between NOW and NOW + 10
                self.assertIsNot(first, cost.usage_data_for(cfg, NOW + 10))
                self.assertEqual([NOW, NOW + 10], built)

    def test_one_call_for_all_the_targets_answers_what_one_call_per_target_answers(self):
        targets = self.seed_batch(4) + [self.seed_stopped('cli-big', 400000, model='claude-opus-5-5')]
        together = self.admit('revive', targets)['results']
        for name in ('decisions.log', 'pending.json', 'approvals.json'):
            os.remove(os.path.join(self.dirs['piece'], name))
        apart = []
        for target in targets:
            apart += self.admit('revive', [target])['results']
        self.assertEqual(together, apart)
        # the burst is order dependent: 130k each, the fourth small one and the big one wait
        self.assertEqual(['GRANT below threshold'] * 3 + ['WAIT approval'] * 2, [r['verdict'] for r in together])
        self.assertEqual('burst', together[3]['rule'])

    def test_the_last_call_of_a_session_is_the_same_with_or_without_a_scope(self):
        self.seed_batch(3)
        ids = ['cli-many-1']
        plain = cost.last_call_ts(ids)
        with cost.records_scope():
            self.assertEqual(plain, cost.last_call_ts(ids))
            self.assertEqual(cost.last_call_ts(['nobody']), None)
        self.assertEqual(NOW - 3 * HOUR, plain)

    def test_the_priced_interval_equals_the_reading_of_the_files_at_every_cut(self):
        rng = random.Random(7)
        rows = []
        for n in range(400):
            ident = f'm{rng.randrange(120)}'      # many ids repeat: a streamed call is written more than once
            model = rng.choice(['claude-opus-5-5', 'claude-sonnet-5-5', 'glm-5.4'])
            rows.append(self.call(f's{rng.randrange(5)}', NOW - rng.randrange(0, 20000), ctx=0, model=model,
                                  msg_id=ident, out=rng.randrange(1, 90000), in_tokens=rng.randrange(0, 5000)))
        self.calls_file(rows[:200], day='2026-12-19')
        self.calls_file(rows[200:], day='2026-12-20')
        from usage_watch import data as usage_data
        cfg = cost.usage_config()
        state_dir = cfg['state_dir']

        def oracle(start, end):
            prices = cfg.get('prices') or {}
            total, seen = 0.0, 0
            for call in usage_data.read_calls(state_dir, end).values():
                ts = call.get('ts') or 0
                if not (start < ts <= end) or not cost._is_plan_model(call.get('model')):
                    continue
                weights = cost.price_of(call.get('model'), prices)
                if weights is None:
                    return None
                total += sum(int(call.get(k) or 0) * w for k, w in zip(usage_data.TOKENS, weights)) / 1e6
                seen += 1
            return total if seen else None
        cuts = sorted(NOW - rng.randrange(0, 20000) for _ in range(30))
        with cost.records_scope():
            for start, end in zip(cuts[::2], cuts[1::2]):
                self.assertEqual(oracle(start, end), cost.plan_units_between(start, end), (start, end))
            self.assertEqual(oracle(NOW - 30000, NOW), cost.plan_units_between(NOW - 30000, NOW))
        self.assertEqual(oracle(cuts[0], cuts[5]), cost.plan_units_between(cuts[0], cuts[5]))   # no scope


# ------------------------------------------------------------------ the client: a timeout, target by target

SLOW = """#!{python}
import json, sys, time
args = sys.argv[1:]
targets = []
for a in args[args.index('--target') + 1:]:
    if a.startswith('--'):
        break
    targets.append(a)
open({log!r}, 'a').write(json.dumps(targets) + '\\n')
if any(t.startswith('slow') for t in targets):
    time.sleep(30)
print(json.dumps({{'enabled': True, 'results': [{{'target': t, 'verdict': 'WAIT approval' if t.startswith('wait') else
                  'GRANT below threshold', 'reason': 'r'}} for t in targets]}}))
"""


class TimeoutTests(Harness):

    def setUp(self):
        super().setUp()
        self.log = os.path.join(self.tmp, 'asked.log')
        path = os.path.join(self.tmp, 'fake-approval')
        with open(path, 'w') as fh:
            fh.write(SLOW.format(python=sys.executable, log=self.log))
        os.chmod(path, 0o755)
        self.saved_env = {k: os.environ.get(k) for k in ('SUPERVISOR_RESUME_APPROVAL', 'SUPERVISOR_RESUME_APPROVAL_TIMEOUT')}
        os.environ['SUPERVISOR_RESUME_APPROVAL'] = path
        os.environ['SUPERVISOR_RESUME_APPROVAL_TIMEOUT'] = '1.5'
        self.addCleanup(self.restore)

    def restore(self):
        for key, value in self.saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def asked(self):
        try:
            with open(self.log) as fh:
                return [json.loads(line) for line in fh]
        except OSError:
            return []

    def test_a_timeout_on_several_targets_still_answers_the_ones_it_can(self):
        answer = resume_admit.admit('revive', ['good-1', 'slow-1', 'wait-1', 'good-2'], peek=True)
        self.assertIsNone(answer['good-1'])
        self.assertEqual(('WAIT', 'resume-approval-error'), answer['slow-1'])
        self.assertEqual('WAIT', answer['wait-1'][0])
        self.assertEqual(['good-1', 'slow-1', 'wait-1', 'good-2'], list(answer))
        calls = self.asked()
        self.assertEqual(['good-1', 'slow-1', 'wait-1', 'good-2'], calls[0])      # the whole question first
        self.assertEqual([['good-1'], ['slow-1']], calls[1:3])                    # then one by one, in order

    def test_the_retry_is_bounded_by_one_overall_deadline(self):
        os.environ['SUPERVISOR_RESUME_APPROVAL_TIMEOUT'] = '0.6'
        answer = resume_admit.admit('revive', ['slow-1', 'slow-2', 'slow-3', 'slow-4'], peek=True)
        self.assertEqual({('WAIT', 'resume-approval-error')}, set(answer.values()))
        # the whole question, then target by target only until the one deadline: the first slow one spends it all
        self.assertEqual([['slow-1', 'slow-2', 'slow-3', 'slow-4'], ['slow-1']], self.asked())

    def test_an_unanswered_target_is_never_granted(self):
        answer = resume_admit.admit('revive', ['slow-1', 'slow-2'], peek=True)
        self.assertTrue(all(v is not None for v in answer.values()))

    def test_the_hook_does_not_retry(self):
        os.environ['SUPERVISOR_RESUME_APPROVAL_TIMEOUT'] = '0.6'
        resume_admit.admit('rc', ['good-1', 'slow-1'], peek=True, retry_each=False)
        self.assertEqual([['good-1', 'slow-1']], self.asked())

    def test_a_question_that_just_timed_out_is_not_asked_again_with_the_same_timeout(self):
        os.environ['SUPERVISOR_RESUME_APPROVAL_TIMEOUT'] = '0.6'
        self.assertEqual(('WAIT', 'resume-approval-error'), resume_admit.admit('rc', ['slow-1'], peek=True)['slow-1'])
        self.assertEqual(1, len(self.asked()))
        again = resume_admit.admit('rc', ['slow-1', 'good-1'], peek=True)
        self.assertEqual(('WAIT', 'resume-approval-error'), again['slow-1'])
        self.assertIsNone(again['good-1'])
        self.assertEqual([['good-1']], self.asked()[1:])      # only the other target was asked
        # a caller that can wait longer is allowed to try
        os.environ['SUPERVISOR_RESUME_APPROVAL_TIMEOUT'] = '0.9'
        resume_admit.admit('revive', ['slow-1'], peek=True)
        self.assertEqual([['slow-1']], self.asked()[2:3])

    def test_a_target_that_answered_is_not_held_back(self):
        os.environ['SUPERVISOR_RESUME_APPROVAL_TIMEOUT'] = '0.6'
        resume_admit.admit('revive', ['good-1', 'slow-1'], peek=True)
        self.assertIsNone(resume_admit.admit('revive', ['good-1'], peek=True)['good-1'])


if __name__ == '__main__':
    unittest.main()
