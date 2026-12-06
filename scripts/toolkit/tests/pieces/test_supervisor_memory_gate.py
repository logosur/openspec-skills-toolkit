"""Tests for the memory gate and the per-pass cap of `supervisor-lock revive` (lib/supervisor/memory_gate.py).

The sessions to wake are the ones a transient API error cut, built with the harness of test_supervisor_lock (a
throwaway HOME, app records, transcripts and a local listener for the API). heavy-job is a fake script named by
SUPERVISOR_MEMORY_GATE that records its arguments and prints the verdict the test chose; the machine's own memory is
never read.
"""
import json
import os
import unittest

from scripts.toolkit.tests.pieces.test_supervisor_lock import ApiErrorBase


class MemoryGateTest(ApiErrorBase):
    def setUp(self):
        super().setUp()
        self.calls = os.path.join(self.tmp, 'heavy-calls.log')
        self.verdict_file = os.path.join(self.tmp, 'verdict.json')
        self.fake = os.path.join(self.tmp, 'fake-heavy-job')
        with open(self.fake, 'w') as fh:
            fh.write(f'#!/bin/sh\nprintf "%s\\n" "$*" >> {self.calls}\ncat {self.verdict_file}\n')
        os.chmod(self.fake, 0o755)
        self.set_verdict('GO')
        self.env['SUPERVISOR_MEMORY_GATE'] = self.fake

    def set_verdict(self, verdict):
        with open(self.verdict_file, 'w') as fh:
            json.dump({'verdict': verdict, 'exit': 0 if verdict == 'GO' else 75,
                       'text': f'{verdict}: synthetic reading'}, fh)

    def supervision(self, **values):
        with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
            json.dump(values, fh)

    def gate_calls(self):
        try:
            with open(self.calls) as fh:
                return [line.strip() for line in fh]
        except OSError:
            return []

    def state_path(self):
        return os.path.join(self.home, '.claude', 'supervisor', 'revive.json')

    def two_cut_sessions(self):
        self.worker([self.error(600)])
        self.session('local_second', 'cli-second', self.repo('proj-second'), 'proj-second · tarea',
                     [self.error(300)])


class MemoryVerdictTest(MemoryGateTest):
    def test_go_plans_as_before_and_asks_for_the_default_need(self):
        self.two_cut_sessions()
        out = self.plan()
        self.assertEqual(sorted(t['session_id'] for t in out['targets']), ['local_second', 'local_worker'], out)
        self.assertEqual(self.gate_calls(), ['memory --need 3 --json'])
        self.assertFalse([n for n in out['notes'] if 'MEMORY' in n], out['notes'])

    def test_wait_wakes_nobody_and_leaves_the_state_untouched(self):
        self.two_cut_sessions()
        self.set_verdict('WAIT')
        out = self.plan()
        self.assertEqual(out['targets'], [])
        self.assertTrue(any(n.startswith('HOLD-MEMORY WAIT') and 'synthetic reading' in n for n in out['notes']), out)
        self.assertFalse(os.path.exists(self.state_path()), 'no plan, no attempt spent')
        self.set_verdict('GO')
        self.assertEqual(len(self.plan()['targets']), 2, 'memory back: both named at once')

    def test_unknown_also_holds(self):
        self.worker([self.error(300)])
        self.set_verdict('UNKNOWN')
        out = self.plan()
        self.assertEqual(out['targets'], [])
        self.assertTrue(any(n.startswith('HOLD-MEMORY UNKNOWN') for n in out['notes']), out)

    def test_wait_keeps_an_existing_state_byte_for_byte(self):
        self.worker([self.error(300)])
        self.plan()
        with open(self.state_path()) as fh:
            before = fh.read()
        self.age_plans(3600)
        with open(self.state_path()) as fh:
            aged = fh.read()
        self.assertNotEqual(before, aged)
        self.set_verdict('WAIT')
        self.assertEqual(self.plan()['targets'], [])
        with open(self.state_path()) as fh:
            self.assertEqual(fh.read(), aged)

    def test_text_output_says_hold_memory(self):
        self.worker([self.error(300)])
        self.set_verdict('WAIT')
        r = self.run_cli('revive')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('HOLD-MEMORY WAIT', r.stdout)
        self.assertIn('NONE nothing to revive', r.stdout)

    def test_a_reading_that_never_answers_holds(self):
        self.worker([self.error(300)])
        slow = os.path.join(self.tmp, 'slow-heavy-job')
        with open(slow, 'w') as fh:
            fh.write('#!/bin/sh\nexec sleep 30\n')
        os.chmod(slow, 0o755)
        out = self.plan(SUPERVISOR_MEMORY_GATE=slow, SUPERVISOR_MEMORY_GATE_TIMEOUT='0.5')
        self.assertEqual(out['targets'], [])
        self.assertTrue(any(n.startswith('HOLD-MEMORY UNKNOWN') and 'no answer in 0.5 s' in n
                            for n in out['notes']), out)
        self.assertFalse(os.path.exists(self.state_path()))

    def test_without_heavy_job_there_is_no_gate_and_one_note(self):
        self.worker([self.error(300)])
        out = self.plan(SUPERVISOR_MEMORY_GATE=os.path.join(self.tmp, 'no-such-heavy-job'))
        self.assertEqual(len(out['targets']), 1, out)
        self.assertTrue(any(n.startswith('NOGATE-MEMORY') for n in out['notes']), out)

    def test_an_answer_without_a_verdict_is_no_gate(self):
        self.worker([self.error(300)])
        with open(self.verdict_file, 'w') as fh:
            fh.write('not json')
        out = self.plan()
        self.assertEqual(len(out['targets']), 1, out)
        self.assertTrue(any(n.startswith('NOGATE-MEMORY') for n in out['notes']), out)

    def test_the_need_comes_from_the_supervision_piece_and_null_turns_the_gate_off(self):
        self.worker([self.error(300)])
        self.supervision(revive_memory_need_pct=7.5)
        self.plan()
        self.assertEqual(self.gate_calls(), ['memory --need 7.5 --json'])
        self.supervision(revive_memory_need_pct=None)
        self.set_verdict('WAIT')
        self.age_plans(3600)
        out = self.plan()
        self.assertEqual(len(self.gate_calls()), 1, 'gate off: heavy-job is not asked')
        self.assertFalse([n for n in out['notes'] if 'MEMORY' in n], out['notes'])

    def test_off_in_the_variable(self):
        self.worker([self.error(300)])
        self.set_verdict('WAIT')
        out = self.plan(SUPERVISOR_MEMORY_GATE='off')
        self.assertEqual(len(out['targets']), 1, out)
        self.assertEqual(self.gate_calls(), [])


class PerPassCapTest(MemoryGateTest):
    def test_no_cap_by_default(self):
        for n in range(4):
            self.session(f'local_w{n}', f'cli-w{n}', self.repo(f'proj-{n}'), f'proj-{n} · tarea',
                         [self.error(300 + 60 * n)])
        self.assertEqual(len(self.plan()['targets']), 4)

    def test_cap_one_defers_without_spending_an_attempt_and_names_the_rest_next_pass(self):
        self.two_cut_sessions()
        self.supervision(revive_max_per_pass=1)
        first = self.plan()
        self.assertEqual(len(first['targets']), 1, first)
        named = first['targets'][0]['session_id']
        other = ({'local_worker', 'local_second'} - {named}).pop()
        self.assertTrue(any(n.startswith(f'DEFER {other} ') and 'revive_max_per_pass' in n for n in first['notes']),
                        first['notes'])
        entry = self.revive_state().get(f'apierr:{other}', {})
        self.assertEqual(entry.get('attempts', 0), 0, entry)
        self.assertNotIn('planned_at', entry)
        self.assertNotIn('message_sha', entry)
        second = self.plan()
        self.assertEqual([t['session_id'] for t in second['targets']], [other], second)
        self.assertEqual(second['targets'][0]['attempt'], 1)

    def test_a_value_that_is_not_a_whole_number_is_no_cap(self):
        self.two_cut_sessions()
        self.supervision(revive_max_per_pass='two')
        self.assertEqual(len(self.plan()['targets']), 2)


if __name__ == '__main__':
    unittest.main()
