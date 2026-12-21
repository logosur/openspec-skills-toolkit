"""Tests for the memory gate and the per-pass cap of `supervisor-lock revive` (lib/supervisor/memory_gate.py).

The sessions to wake are the ones a transient API error cut, built with the harness of test_supervisor_lock (a
throwaway HOME, app records, transcripts and a local listener for the API). heavy-job is a fake script named by
SUPERVISOR_MEMORY_GATE that records its arguments and prints the verdict the test chose; the machine's own memory is
never read.
"""
import json
import os
import subprocess
import sys
import time
import unittest

# The safety defaults of the suite (scripts/toolkit/tests/__init__.py: no real systemd scope or unit, no read of the
# machine's pressure, no change to a real oomd preference) also apply when this file runs as a loose script.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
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

    def set_verdict(self, verdict, some=None):
        data = {'verdict': verdict, 'exit': 0 if verdict == 'GO' else 75, 'text': f'{verdict}: synthetic reading'}
        if some is not None:
            data['psi'] = {'some': {'avg10': some, 'avg60': some, 'avg300': some}}
        with open(self.verdict_file, 'w') as fh:
            json.dump(data, fh)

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


class HoldCapTest(MemoryGateTest):
    """2026-12-06 (review of memory-guard): a supervisor held by memory spends no attempts, so it never reached GIVEUP and
    nothing ever let it through while memory stayed at WAIT. After `revive_memory_hold_max_min` held, one per release
    window goes through, unless the pressure is above the heavy-job limit."""

    def hold_file(self):
        return os.path.join(self.home, '.claude', 'supervisor', 'memory-hold.json')

    def held_for(self, minutes, fresh=True):
        now = time.time()
        os.makedirs(os.path.dirname(self.hold_file()), exist_ok=True)
        with open(self.hold_file(), 'w') as fh:
            json.dump({'since': now - minutes * 60, 'last': now - (0 if fresh else 3 * 3600)}, fh)

    def release_file(self):
        return os.path.join(self.home, '.claude', 'supervisor', 'memory-release.json')

    def age_release(self, seconds):
        with open(self.release_file()) as fh:
            data = json.load(fh)
        data['at'] -= seconds
        with open(self.release_file(), 'w') as fh:
            json.dump(data, fh)

    def test_the_first_held_pass_starts_the_clock_and_a_go_ends_it(self):
        self.two_cut_sessions()
        self.set_verdict('WAIT', some=2)
        self.assertEqual(self.plan()['targets'], [])
        with open(self.hold_file()) as fh:
            self.assertAlmostEqual(json.load(fh)['since'], time.time(), delta=60)
        self.set_verdict('GO')
        self.assertEqual(len(self.plan()['targets']), 2)
        self.assertFalse(os.path.exists(self.hold_file()), 'memory is back: no hold on record')

    def test_before_the_cap_nobody_goes_through(self):
        self.two_cut_sessions()
        self.held_for(10)
        self.set_verdict('WAIT', some=2)
        out = self.plan()
        self.assertEqual(out['targets'], [])
        self.assertTrue(any(n.startswith('HOLD-MEMORY WAIT') for n in out['notes']), out)
        self.assertFalse(os.path.exists(self.state_path()))

    def test_after_the_cap_exactly_one_goes_through_per_pass_and_the_rest_spend_nothing(self):
        self.two_cut_sessions()
        self.held_for(40)
        self.set_verdict('WAIT', some=2)
        first = self.plan()
        self.assertEqual(len(first['targets']), 1, first)
        self.assertTrue(any(n.startswith('RELEASE-MEMORY WAIT') and 'held by memory for 40 min' in n
                            for n in first['notes']), first['notes'])
        named = first['targets'][0]['session_id']
        other = ({'local_worker', 'local_second'} - {named}).pop()
        self.assertEqual(self.revive_state().get(f'apierr:{other}', {}).get('attempts', 0), 0)
        self.assertTrue(any(n.startswith(f'DEFER {other} ') for n in first['notes']), first['notes'])
        immediately = self.plan()
        self.assertEqual(immediately['targets'], [], 'one release per time window, not per pass')
        self.assertTrue(any(n.startswith(f'DEFER {other} ') and 'less than 10 min ago' in n
                            for n in immediately['notes']), immediately['notes'])
        self.assertEqual(self.revive_state().get(f'apierr:{other}', {}).get('attempts', 0), 0)
        self.age_release(11 * 60)
        second = self.plan()
        self.assertEqual([t['session_id'] for t in second['targets']], [other], 'the next window names the other one')

    def test_an_unwritable_release_record_is_said_in_the_notes(self):
        """Without `memory-release.json` the window cannot be kept and the cap is one per pass again; the pass must say
        so instead of looking as if the window had failed."""
        self.two_cut_sessions()
        self.held_for(40)
        self.set_verdict('WAIT', some=2)
        os.makedirs(self.release_file())   # a directory where the record should go: the write fails
        out = self.plan()
        self.assertEqual(len(out['targets']), 1, out)
        self.assertTrue(any(n.startswith('NOWINDOW-MEMORY') and 'memory-release.json' in n and 'one supervisor per pass' in n
                            for n in out['notes']), out['notes'])

    def test_a_written_release_record_adds_no_such_note(self):
        self.two_cut_sessions()
        self.held_for(40)
        self.set_verdict('WAIT', some=2)
        self.assertFalse(any(n.startswith('NOWINDOW-MEMORY') for n in self.plan()['notes']))

    def test_pressure_above_the_heavy_job_limit_keeps_it_held_and_says_so(self):
        self.two_cut_sessions()
        self.held_for(90)
        self.set_verdict('WAIT', some=40)
        out = self.plan()
        self.assertEqual(out['targets'], [])
        self.assertTrue(any(n.startswith('HOLD-MEMORY WAIT') and 'cap does not apply' in n and '40 % > 25 %' in n
                            for n in out['notes']), out['notes'])

    def test_the_pressure_limit_is_the_one_of_the_heavy_job_piece(self):
        self.two_cut_sessions()
        with open(os.path.join(self.config, 'heavy-job.json'), 'w') as fh:
            json.dump({'admission_psi_some_max_pct': 50}, fh)
        self.held_for(90)
        self.set_verdict('WAIT', some=40)
        self.assertEqual(len(self.plan()['targets']), 1, 'below 50 %: one goes through')

    def test_no_pressure_reading_lets_one_through_per_window_on_a_wait_and_on_unknown(self):
        """An unreadable memory must not keep every supervisor down for ever: after the cap, UNKNOWN also lets one go
        per release window, as a WAIT without a pressure figure does."""
        self.two_cut_sessions()
        self.held_for(90)
        self.set_verdict('WAIT')
        self.assertEqual(len(self.plan()['targets']), 1)
        self.age_plans(3600)
        self.age_release(11 * 60)
        self.set_verdict('UNKNOWN')
        out = self.plan()
        self.assertEqual(len(out['targets']), 1, out)
        self.assertTrue(any(n.startswith('RELEASE-MEMORY UNKNOWN') for n in out['notes']), out['notes'])

    def test_unknown_before_the_cap_still_holds_and_with_a_high_pressure_figure_stays_held(self):
        self.two_cut_sessions()
        self.held_for(10)
        self.set_verdict('UNKNOWN')
        out = self.plan()
        self.assertEqual(out['targets'], [])
        self.assertTrue(any(n.startswith('HOLD-MEMORY UNKNOWN') for n in out['notes']), out['notes'])
        self.held_for(90)
        self.set_verdict('UNKNOWN', some=60)
        out = self.plan()
        self.assertEqual(out['targets'], [])
        self.assertTrue(any('cap does not apply' in n for n in out['notes']), out['notes'])

    def test_an_unreadable_memory_that_never_answers_lets_one_through_after_the_cap(self):
        self.two_cut_sessions()
        with open(self.fake, 'w') as fh:
            fh.write('#!/bin/sh\nsleep 5\n')
        self.env['SUPERVISOR_MEMORY_GATE_TIMEOUT'] = '0.5'
        self.held_for(90)
        out = self.plan()
        self.assertEqual(len(out['targets']), 1, out)
        self.assertTrue(any(n.startswith('RELEASE-MEMORY UNKNOWN') for n in out['notes']), out['notes'])

    def test_unknown_since_is_kept_while_it_lasts_and_a_wait_starts_it_again(self):
        self.two_cut_sessions()
        self.held_for(5)
        self.set_verdict('UNKNOWN')
        self.plan()
        with open(self.hold_file()) as fh:
            first = json.load(fh)['unknown_since']
        self.assertAlmostEqual(first, time.time(), delta=60)
        with open(self.hold_file()) as fh:
            data = json.load(fh)
        data['unknown_since'] = first - 600
        with open(self.hold_file(), 'w') as fh:
            json.dump(data, fh)
        self.plan()
        with open(self.hold_file()) as fh:
            self.assertEqual(json.load(fh)['unknown_since'], first - 600)
        self.set_verdict('WAIT', some=2)
        self.plan()
        with open(self.hold_file()) as fh:
            self.assertNotIn('unknown_since', json.load(fh))

    def test_a_window_of_zero_releases_one_per_pass_as_before(self):
        self.two_cut_sessions()
        self.supervision(revive_memory_release_window_min=0)
        self.held_for(40)
        self.set_verdict('WAIT', some=2)
        self.assertEqual(len(self.plan()['targets']), 1)
        self.assertEqual(len(self.plan()['targets']), 1, 'no window: the next pass releases the other one')

    def test_ten_concurrent_passes_release_one_supervisor_in_the_window(self):
        """One batch of ten short processes (each one call that ends): the release is per time window, so four dead
        sessions and ten passes at once wake exactly one."""
        self.two_cut_sessions()
        self.session('local_third', 'cli-third', self.repo('proj-third'), 'proj-third · tarea', [self.error(200)])
        self.session('local_fourth', 'cli-fourth', self.repo('proj-fourth'), 'proj-fourth · tarea', [self.error(100)])
        self.held_for(40)
        self.set_verdict('WAIT', some=2)
        from scripts.toolkit.tests.pieces.test_supervisor_lock import ENTRY
        procs = [subprocess.Popen([sys.executable, ENTRY, 'revive', '--json'], stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True, env=self.env, cwd=self.tmp) for _ in range(10)]
        woken = []
        for proc in procs:
            out, err = proc.communicate(timeout=120)
            self.assertEqual(proc.returncode, 0, err)
            woken += [t['session_id'] for t in json.loads(out)['targets']]
        self.assertEqual(len(woken), 1, woken)
        spent = [key for key, entry in self.revive_state().items() if entry.get('attempts', 0) > 0]
        self.assertEqual(len(spent), 1, spent)

    def test_a_go_forgets_the_release_so_the_next_hold_starts_clean(self):
        self.two_cut_sessions()
        self.held_for(40)
        self.set_verdict('WAIT', some=2)
        self.plan()
        self.assertTrue(os.path.exists(self.release_file()))
        self.set_verdict('GO')
        self.plan()
        self.assertFalse(os.path.exists(self.release_file()))

    def test_zero_means_no_cap(self):
        self.two_cut_sessions()
        self.supervision(revive_memory_hold_max_min=0)
        self.held_for(600)
        self.set_verdict('WAIT', some=1)
        self.assertEqual(self.plan()['targets'], [])

    def test_the_cap_comes_from_the_supervision_piece(self):
        self.two_cut_sessions()
        self.supervision(revive_memory_hold_max_min=5)
        self.held_for(6)
        self.set_verdict('WAIT', some=1)
        self.assertEqual(len(self.plan()['targets']), 1)

    def test_a_hold_nobody_renewed_for_hours_starts_again(self):
        self.two_cut_sessions()
        self.held_for(600, fresh=False)
        self.set_verdict('WAIT', some=1)
        self.assertEqual(self.plan()['targets'], [], 'a stale record is not a long hold')
        with open(self.hold_file()) as fh:
            self.assertAlmostEqual(json.load(fh)['since'], time.time(), delta=60)

    def test_the_memory_cap_and_revive_max_per_pass_both_apply(self):
        for n in range(3):
            self.session(f'local_w{n}', f'cli-w{n}', self.repo(f'proj-{n}'), f'proj-{n} · tarea', [self.error(300 + 60 * n)])
        self.supervision(revive_max_per_pass=2)
        self.held_for(60)
        self.set_verdict('WAIT', some=1)
        self.assertEqual(len(self.plan()['targets']), 1)
        self.set_verdict('GO')
        self.assertEqual(len(self.plan()['targets']), 2, 'back to GO: only the per-pass cap applies')


class WakeBudgetTest(MemoryGateTest):
    """After the memory gate and the caps, each planned target is submitted to `heavy-job wake-admit --source revive`
    (the cold-wake budget); the ones it does not grant are put back like a trimmed one."""

    def setUp(self):
        super().setUp()
        self.left = os.path.join(self.tmp, 'wake-left')
        self.wake_calls = os.path.join(self.tmp, 'wake-calls.log')
        self.budget = os.path.join(self.tmp, 'fake-wake-heavy-job')
        with open(self.budget, 'w') as fh:
            fh.write('#!/usr/bin/env python3\n'
                     'import json, sys\n'
                     f'left_path, log = {self.left!r}, {self.wake_calls!r}\n'
                     'args = sys.argv[1:]\n'
                     'open(log, "a").write(" ".join(args) + "\\n")\n'
                     'targets = [t for t in args[args.index("--target") + 1:] if not t.startswith("--")]\n'
                     'left = int(open(left_path).read())\n'
                     'rows = []\n'
                     'for t in targets:\n'
                     '    ok = left > 0\n'
                     '    left -= ok\n'
                     '    rows.append({"target": t, "verdict": "GRANT" if ok else "WAIT", "reason": "ok" if ok else "budget"})\n'
                     'open(left_path, "w").write(str(left))\n'
                     'print(json.dumps({"enabled": True, "results": rows, "all_granted": all(r["verdict"] == "GRANT" for r in rows)}))\n')
        os.chmod(self.budget, 0o755)
        self.window(0)
        for n in range(5):
            self.session(f'local_w{n}', f'cli-w{n}', self.repo(f'proj-{n}'), f'proj-{n} \u00b7 tarea',
                         [self.error(300 + 60 * n)], live=False)   # a cut session whose process is gone: a cold start

    def window(self, grants):
        with open(self.left, 'w') as fh:
            fh.write(str(grants))

    def budget_plan(self):
        return self.plan(SUPERVISOR_WAKE_BUDGET=self.budget)

    def test_after_a_relaunch_the_supervisors_come_back_in_turns(self):
        self.window(2)
        first = self.budget_plan()
        named = [t['session_id'] for t in first['targets']]
        self.assertEqual(len(named), 2, first)
        deferred = [n for n in first['notes'] if n.startswith('DEFER ') and 'wake budget' in n]
        self.assertEqual(len(deferred), 3, first['notes'])
        self.assertTrue(all('no attempt spent' in n for n in deferred), deferred)
        left_out = [f'local_w{n}' for n in range(5) if f'local_w{n}' not in named]
        for sid in left_out:
            entry = self.revive_state().get(f'apierr:{sid}', {})
            self.assertEqual(entry.get('attempts', 0), 0, entry)
            self.assertNotIn('planned_at', entry)
        self.assertEqual(len(self.gate_calls()), 1, 'the memory gate still ran first')
        self.assertIn('wake-admit --source revive --target', self.wake_calls_text())
        self.window(2)   # the next window
        second = self.budget_plan()
        again = [t['session_id'] for t in second['targets']]
        self.assertEqual(len(again), 2, second)
        self.assertFalse(set(again) & set(named), 'the next two, not the same ones')
        self.assertEqual(second['targets'][0]['attempt'], 1)

    def wake_calls_text(self):
        try:
            with open(self.wake_calls) as fh:
                return fh.read()
        except OSError:
            return ''

    def test_a_live_target_neither_asks_for_a_turn_nor_spends_one(self):
        # a session that still has a process is cut by the API too: the notice starts nothing, so the budget is not asked
        self.session('local_live', 'cli-live', self.repo('proj-live'), 'proj-live \u00b7 tarea', [self.error(200)])
        self.window(2)
        out = self.budget_plan()
        named = [t['session_id'] for t in out['targets']]
        self.assertIn('local_live', named, out)
        self.assertEqual(len(named), 3, 'the live one and the two cold ones the window grants')
        asked = self.wake_calls_text()
        self.assertNotIn('local_live', asked)
        with open(self.left) as fh:
            self.assertEqual(fh.read(), '0', 'the two grants went to cold sessions only')
        self.assertEqual(self.revive_state()['apierr:local_live']['attempts'], 1)

    def test_a_cold_target_without_a_grant_is_put_back_without_spending_an_attempt(self):
        self.window(0)
        self.session('local_live', 'cli-live', self.repo('proj-live'), 'proj-live \u00b7 tarea', [self.error(200)])
        out = self.budget_plan()
        self.assertEqual([t['session_id'] for t in out['targets']], ['local_live'], out)
        deferred = [n for n in out['notes'] if n.startswith('DEFER ') and 'wake budget' in n]
        self.assertEqual(len(deferred), 5, out['notes'])
        self.assertTrue(all('no attempt spent' in n for n in deferred), deferred)
        state = self.revive_state()
        self.assertEqual({k: e.get('attempts', 0) for k, e in state.items() if k != 'apierr:local_live'}, {})

    def test_budget_off_or_absent_changes_nothing(self):
        self.assertEqual(len(self.plan()['targets']), 5, 'the default of the suites is off')
        self.assertEqual(self.wake_calls_text(), '')
        self.age_plans(3600)
        missing = self.plan(SUPERVISOR_WAKE_BUDGET=os.path.join(self.tmp, 'no-such-heavy-job'))
        self.assertEqual(len(missing['targets']), 5)

    def test_a_refusal_never_reaches_giveup(self):
        self.window(0)
        for _ in range(8):
            out = self.budget_plan()
            self.assertEqual(out['targets'], [], out)
            self.assertFalse([n for n in out['notes'] if n.startswith('GIVEUP')], out['notes'])
        self.assertEqual({k: e.get('attempts', 0) for k, e in self.revive_state().items()}, {})


class HoldNoticeTest(MemoryGateTest):
    """The watchdog's notice of a dead supervisor names the real cause when the reviver is held by memory."""

    def setUp(self):
        super().setUp()
        self.notified = os.path.join(self.tmp, 'notified.log')
        path = os.path.join(self.tmp, 'notify.sh')
        with open(path, 'w') as fh:
            fh.write(f'#!/bin/sh\necho "$@" >> {self.notified}\nexit 0\n')
        os.chmod(path, 0o755)
        self.env.update(SUPERVISOR_NOTIFY=path, SUPERVISOR_WATCHDOG_CLOUD='0')
        self.take_lock()
        folder = os.path.join(self.home, '.claude', 'supervisor', 'locks')
        for name in os.listdir(folder):
            with open(os.path.join(folder, name)) as fh:
                owner = json.load(fh)
            owner['heartbeat'] = '2020-01-01T00:00:00+00:00'
            with open(os.path.join(folder, name), 'w') as fh:
                json.dump(owner, fh)

    def notices(self):
        try:
            with open(self.notified) as fh:
                return fh.read()
        except OSError:
            return ''

    def test_held_by_memory_the_notice_says_so_and_asks_for_nothing(self):
        self.set_verdict('WAIT', some=2)
        self.plan()
        r = self.run_cli('watchdog', '--notify')
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.notices()
        self.assertIn('retenida porque la memoria', text)
        self.assertIn('se despertará sola', text)
        self.assertIn('No hace falta hacer nada', text)
        self.assertNotIn('Ábrela', text)
        self.assertNotIn('reanuda', text)
        self.assertFalse(os.path.exists(self.state_path()) and self.revive_state(), 'no attempt was spent')

    def test_held_because_the_memory_cannot_be_read_the_notice_says_so_and_since_when(self):
        self.set_verdict('UNKNOWN')
        self.plan()
        with open(os.path.join(self.home, '.claude', 'supervisor', 'memory-hold.json')) as fh:
            since = json.load(fh)['unknown_since']
        r = self.run_cli('watchdog', '--notify')
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.notices()
        self.assertIn('No se pudo leer la memoria del equipo desde las ' + time.strftime('%H:%M', time.localtime(since)), text)
        self.assertNotIn('No hace falta hacer nada', text)
        self.assertNotIn('porque la memoria del equipo no está libre', text)
        self.assertIn('despierta una sesión cada 10 min', text)
        self.assertNotIn('por pasada', text)

    def test_the_unreadable_memory_notice_says_per_pass_only_with_a_window_of_zero(self):
        self.supervision(revive_memory_release_window_min=0)
        self.set_verdict('UNKNOWN')
        self.plan()
        self.assertEqual(self.run_cli('watchdog', '--notify').returncode, 0)
        self.assertIn('despierta una sesión por pasada', self.notices())

    def test_not_held_by_memory_the_old_notice_stays(self):
        r = self.run_cli('watchdog', '--notify')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('Ábrela y escribe «reanuda»', self.notices())

    def test_once_memory_is_back_the_old_notice_returns_for_a_supervisor_that_still_does_not_wake(self):
        self.set_verdict('WAIT', some=2)
        self.plan()
        self.set_verdict('GO')
        self.plan()        # it is named now (an attempt is spent) and the hold record is gone
        self.assertFalse(os.path.exists(os.path.join(self.home, '.claude', 'supervisor', 'memory-hold.json')))
        r = self.run_cli('watchdog', '--notify')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('retenida porque la memoria', self.notices())


if __name__ == '__main__':
    unittest.main()
