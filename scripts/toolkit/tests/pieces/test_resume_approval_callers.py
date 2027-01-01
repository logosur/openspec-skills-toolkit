"""Tests for the callers of the resume approval (change resume-cost-approval, group 5): the client in
lib/supervisor/resume_admit.py, `session-nudge`, `supervisor-lock revive`, the Remote Control admission, the watcher's
end-of-episode signal and `wake-next`.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_resume_approval_callers -v   (from the repository root)

The callers are tested against a stand-in `resume-approval` (`_fake_approval.py`) that records its calls and answers
what the test chose, plus a few tests of the client against the real script over a throwaway state directory. No real
session is read or woken.
"""
import contextlib
import datetime
import io
import json
import os
import subprocess
import sys
import time
import unittest
import unittest.mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces._fake_approval import FakeApproval
from scripts.toolkit.tests.pieces.test_resume_approval import Harness, HOUR, LIB, NOW, SCRIPT
from scripts.toolkit.tests.pieces.test_session_nudge import NudgeTestCase, PARIS, N
from scripts.toolkit.tests.pieces.test_supervisor_lock import ApiErrorBase

if LIB not in sys.path:
    sys.path.insert(0, LIB)
from supervisor import resume_admit   # noqa: E402
import resume_ledger as ledger        # noqa: E402


class ClientTests(Harness):
    """`resume_admit` against the real `resume-approval` script, in the Harness's throwaway world."""

    def setUp(self):
        super().setUp()
        self._saved_env = os.environ.get('SUPERVISOR_RESUME_APPROVAL')
        os.environ['SUPERVISOR_RESUME_APPROVAL'] = f'{sys.executable} {SCRIPT}'
        self.addCleanup(self.restore_env)

    def restore_env(self):
        if self._saved_env is None:
            os.environ.pop('SUPERVISOR_RESUME_APPROVAL', None)
        else:
            os.environ['SUPERVISOR_RESUME_APPROVAL'] = self._saved_env

    def test_off_is_not_in_use(self):
        os.environ['SUPERVISOR_RESUME_APPROVAL'] = 'off'
        self.assertIsNone(resume_admit.command())
        self.assertIsNone(resume_admit.admit('revive', ['local_x']))
        self.assertEqual((True, ''), resume_admit.admit_one('revive', 'local_x'))

    def test_a_missing_command_is_not_in_use(self):
        os.environ['SUPERVISOR_RESUME_APPROVAL'] = os.path.join(self.tmp, 'nothing-here')
        self.assertIsNone(resume_admit.admit('revive', ['local_x']))

    def test_the_piece_disabled_is_not_in_use(self):
        self.set_piece({'enabled': False})
        self.assertIsNone(resume_admit.admit('revive', ['local_x']))

    def test_an_expensive_target_waits_with_its_text_and_a_cheap_one_goes(self):
        big = self.seed_stopped('big', 400000)
        small = self.seed_stopped('small', 50000)
        answer = resume_admit.admit('revive', [big, small], peek=True, text={big: 'the text for big'})
        self.assertEqual('WAIT', answer[big][0])
        self.assertIsNone(answer[small])
        self.assertEqual('the text for big', ledger.pending()[big]['text'])
        self.assertEqual((False, 'it waits for his approval (' + answer[big][1] + ')'),
                         resume_admit.admit_one('revive', big, peek=True))

    def test_a_peek_does_not_spend_an_approval_and_the_next_ask_does(self):
        big = self.seed_stopped('big', 400000)
        ledger.record_decision(big, 'approve', batch='b1', estimate={'tokens': 400000}, at=NOW, text='stored text')
        self.assertIsNone(resume_admit.admit('revive', [big], peek=True)[big])
        self.assertEqual([big], [row['target'] for row in resume_admit.approved()])
        self.assertEqual('stored text', resume_admit.approved()[0]['text'])
        self.assertIsNone(resume_admit.admit('gate', [big])[big])   # the send spends it
        self.assertEqual([], resume_admit.approved())
        self.assertEqual('WAIT', resume_admit.admit('revive', [big])[big][0])   # one yes, one wake

    def test_a_peek_and_the_gates_ask_for_one_wake_count_once_in_a_burst(self):
        # three sessions of 130k tokens each: below the threshold one by one, a burst together (500 000 in 15 min)
        ids = [self.seed_stopped(f'b{i}', 130000) for i in range(4)]
        first = [resume_admit.admit('revive', [t], peek=True)[t] for t in ids[:3]]
        self.assertEqual([None, None, None], first)
        # a look is not a wake: the fourth would still go out while nothing was delivered
        self.assertIsNone(resume_admit.admit('revive', [ids[3]], peek=True)[ids[3]])
        # the sender gate asks again for each one and that ask is the wake; its own look is not a second wake
        self.assertIsNone(resume_admit.admit('gate', [ids[0]])[ids[0]])
        self.assertIsNone(resume_admit.admit('gate', [ids[1]])[ids[1]])
        self.assertIsNone(resume_admit.admit('gate', [ids[2]])[ids[2]])
        # three went out: the fourth would be the burst
        self.assertEqual('WAIT', resume_admit.admit('revive', [ids[3]], peek=True)[ids[3]][0])

    def test_an_approval_of_a_session_woken_since_is_settled_not_listed(self):
        big = self.seed_stopped('big', 400000)
        ledger.record_decision(big, 'approve', batch='b1', estimate={'tokens': 400000}, at=NOW, text='t')
        self.calls_file([self.call('big', NOW + 60, ctx=400000)])   # he woke it himself after his yes
        self.registry('big')
        self.assertEqual([], resume_admit.approved())
        self.assertIsNone(resume_admit.admit('gate', [big])[big])   # it is not stopped any more: granted as such

    def test_a_crashing_command_waits_and_says_why(self):
        crash = os.path.join(self.tmp, 'crash')
        with open(crash, 'w') as fh:
            fh.write('#!/bin/sh\necho oops >&2\nexit 7\n')
        os.chmod(crash, 0o755)
        os.environ['SUPERVISOR_RESUME_APPROVAL'] = crash
        answer = resume_admit.admit('revive', ['local_a', 'local_b'])
        self.assertEqual({'local_a': ('WAIT', 'resume-approval-error'), 'local_b': ('WAIT', 'resume-approval-error')},
                         answer)
        self.assertEqual([], resume_admit.approved())   # fail closed: nothing is delivered without a reading

    def test_a_timeout_waits(self):
        slow = os.path.join(self.tmp, 'slow')
        with open(slow, 'w') as fh:
            fh.write('#!/bin/sh\nsleep 5\n')
        os.chmod(slow, 0o755)
        os.environ['SUPERVISOR_RESUME_APPROVAL'] = slow
        os.environ['SUPERVISOR_RESUME_APPROVAL_TIMEOUT'] = '0.3'
        self.addCleanup(os.environ.pop, 'SUPERVISOR_RESUME_APPROVAL_TIMEOUT', None)
        self.assertEqual(('WAIT', 'resume-approval-error'), resume_admit.admit('revive', ['local_a'])['local_a'])


class ApproveCommandTests(Harness):
    """`resume-approval approve` (5.6): his yes, recorded only when he typed in the calling session."""

    def lock_module(self, typed):
        """A stand-in for the `supervisor-lock` file: a module with the two readers `developer_presence` needs."""
        path = os.path.join(self.tmp, 'fake-lock.py')
        with open(path, 'w') as fh:
            fh.write("def session_files(sid, cwd):\n    return ['transcript']\n"
                     f"def last_proven_human_input(path, cutoff):\n    return {time.time() - 60 if typed else None!r}\n")
        return path

    def approve(self, typed, *extra, session='local_me'):
        env = dict(os.environ, SUPERVISOR_LOCK_BIN=self.lock_module(typed), CLAUDE_CODE_SESSION_ID=session)
        return subprocess.run([sys.executable, SCRIPT, 'approve', '--target', *extra], capture_output=True, text=True,
                              env=env, timeout=60)

    def test_a_yes_typed_in_the_session_is_recorded_once_and_spent_by_the_next_wake(self):
        big = self.seed_stopped('big', 400000)
        done = self.approve(True, big, '--order', 'reanuda todo')
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn(f'APPROVED {big}', done.stdout)
        self.assertEqual([big], [row['target'] for row in ledger.approved_unspent(now=NOW)])
        self.assertEqual('GRANT', ledger.admit('gate', [big], now=NOW)['results'][0]['verdict'].split()[0])
        self.assertEqual('WAIT approval', ledger.admit('gate', [big], now=NOW)['results'][0]['verdict'])

    def test_without_his_message_in_the_session_nothing_is_recorded(self):
        big = self.seed_stopped('big', 400000)
        done = self.approve(False, big, '--order', 'reanuda todo')
        self.assertEqual(3, done.returncode)
        self.assertIn('REFUSED', done.stderr)
        self.assertEqual([], ledger.approved_unspent(now=NOW))

    def test_an_order_is_required(self):
        big = self.seed_stopped('big', 400000)
        self.assertNotEqual(0, self.approve(True, big).returncode)
        self.assertEqual([], ledger.approved_unspent(now=NOW))

    def test_a_paused_project_is_not_approved(self):
        big = self.seed_stopped('big', 400000)
        pause = os.path.join(self.tmp, 'project-pause')
        with open(pause, 'w') as fh:
            fh.write('def paused_marker(path):\n    return {"checkout": path}\n')
        with unittest.mock.patch.dict(os.environ, PROJECT_PAUSE_BIN=pause):
            done = self.approve(True, big, '--order', 'reanuda todo')
        self.assertEqual(3, done.returncode, done.stdout)
        self.assertIn(f'PAUSED {big}', done.stderr)
        self.assertEqual([], ledger.approved_unspent(now=NOW))

    def test_the_piece_off_records_nothing(self):
        self.set_piece({'enabled': False})
        big = self.seed_stopped('big', 400000)
        done = self.approve(True, big, '--order', 'reanuda todo')
        self.assertEqual(0, done.returncode)
        self.assertIn('off', done.stdout)
        self.assertEqual([], ledger.approved_unspent(now=NOW))


class UnusedYesTests(Harness):
    """An approval is used up by the wake that reached the session, never by the clock nor by a pass that only looked."""

    MIN = 60

    def owed(self, at):
        return [row['target'] for row in ledger.approved_unspent(now=at)]

    def yes(self, cli='big', last=NOW - 50 * 60, switch=NOW - 40 * 60, **extra):
        target = self.seed_stopped(cli, 400000, at=last, **extra)
        self.switched(switch)
        ledger.record_decision(target, 'approve', at=NOW, text='sigue', estimate={'tokens': 400000})
        return target

    def switched(self, at):
        with open(os.path.join(self.dirs['acct'], 'event.json'), 'w') as fh:
            json.dump({'at': at, 'from': ['a', 'b'], 'to': ['c', 'd']}, fh)

    def test_a_session_that_goes_idle_after_his_yes_keeps_it(self):
        """It was stopped for another reason; an hour after its last turn the record also calls it idle, and that is no turn."""
        target = self.yes()
        for minutes in (0, 5, 11, 16, 55):
            self.assertEqual([target], self.owed(NOW + minutes * self.MIN), minutes)
        self.assertEqual('approval', ledger.admit('gate', [target], now=NOW + 56 * self.MIN)['results'][0]['reason'])

    def test_another_switch_of_account_after_his_yes_keeps_it(self):
        target = self.yes(last=NOW - 3 * HOUR)
        self.switched(NOW + 60)
        self.assertEqual([target], self.owed(NOW + 120))

    def test_one_that_ran_a_turn_after_his_yes_needs_no_wake(self):
        target = self.yes()
        self.calls_file([self.call('big', NOW + 60, ctx=400000)])
        self.assertEqual([], self.owed(NOW + 120))
        self.assertEqual('WAIT approval', self.admit('gate', [target], at=NOW + 3 * HOUR)['results'][0]['verdict'])

    def test_a_project_he_paused_after_his_yes_is_not_woken_and_nothing_is_used_up(self):
        target = self.yes()
        for paused, owed in ((NOW + 60, []), (NOW - 60, [target])):
            info = dict(ledger.cost.supervisor_module('stopped').stopped_info(target, now=NOW + 120), stopped=True,
                        reasons=['paused'], paused_at=paused)
            with unittest.mock.patch.object(ledger.cost.supervisor_module('stopped'), 'stopped_info', return_value=info):
                self.assertEqual(owed, self.owed(NOW + 120))
        self.assertEqual([target], self.owed(NOW + 120))

    def test_a_wake_the_gate_let_out_that_never_arrived_gives_the_yes_back(self):
        """Another control may refuse the same message, or the app may not deliver it: nothing was sent."""
        target = self.yes()
        send = lambda at: ledger.admit('gate', [target], now=at)['results'][0]['reason']
        self.assertEqual('approval', send(NOW + 60))
        self.assertEqual([], self.owed(NOW + 90), 'it is on its way')
        self.assertNotEqual('approval', send(NOW + 90))
        self.assertEqual([target], self.owed(NOW + 20 * self.MIN))
        self.assertEqual('approval', send(NOW + 20 * self.MIN))
        self.calls_file([self.call('big', NOW + 20 * self.MIN + 5, ctx=400000)])
        self.assertEqual([], self.owed(NOW + 40 * self.MIN), 'this one arrived')
        self.assertNotEqual('approval', send(NOW + 50 * self.MIN))

    def test_his_yes_still_expires(self):
        target = self.yes()
        self.assertEqual('approval', ledger.admit('gate', [target], now=NOW + 60)['results'][0]['reason'])
        self.assertEqual([], self.owed(NOW + 25 * HOUR))

    def undelivered(self, at):
        return [row['target'] for row in ledger.undelivered(now=at, after_s=30 * self.MIN)]

    def test_a_yes_is_owed_until_the_session_has_a_turn(self):
        """Sent or not, expired or not, and whatever became of the session that asked him (H27)."""
        target = self.yes()
        self.assertEqual([], self.undelivered(NOW + 29 * self.MIN))
        self.assertEqual([target], self.undelivered(NOW + 31 * self.MIN))
        self.assertEqual('approval', ledger.admit('gate', [target], now=NOW + 32 * self.MIN)['results'][0]['reason'])
        for hours in (1, 25, 200):
            self.assertEqual([target], self.undelivered(NOW + hours * HOUR), hours)
        self.calls_file([self.call('big', NOW + 201 * HOUR, ctx=400000)])
        self.assertEqual([], self.undelivered(NOW + 202 * HOUR))

    def test_what_is_owed_reads_the_call_records_once_whatever_the_number_of_yeses(self):
        """The watcher asks once a minute: one reading of the records for all the sessions, none for another project."""
        targets = [self.yes(cli=name) for name in ('big', 'second', 'third')]
        digest = ledger.cost.resume_digest
        with unittest.mock.patch.object(digest, 'load_day', wraps=digest.load_day) as loaded:
            self.assertEqual(sorted(targets), sorted(self.undelivered(NOW + HOUR)))
            days = len({call.args[0] for call in loaded.call_args_list})
            self.assertEqual(days, loaded.call_count)
            loaded.reset_mock()
            self.assertEqual([], ledger.undelivered(now=NOW + HOUR, after_s=30 * self.MIN, key='another-project'))
            self.assertEqual(0, loaded.call_count)

    def test_a_folder_that_is_not_on_this_machine_is_passed_over_without_a_word(self):
        self.yes(cli='away', cwd=os.path.join(self.tmp, 'not-here'))
        with contextlib.redirect_stderr(io.StringIO()) as said:
            ledger.undelivered(now=NOW + HOUR, after_s=30 * self.MIN, key='another-project')
            self.undelivered(NOW + HOUR)
        self.assertEqual('', said.getvalue())

    def test_nothing_is_owed_after_his_no_nor_to_what_he_left_quiet(self):
        target = self.yes()
        later, part = NOW + HOUR, ledger.cost.supervisor_module
        for name, value in (('asleep', {'holds': True}), ('providers', {'pause_of': {'checkout': 'x'}}), ('kinds', {'gone': True}),
                            ('handoff', {'redirected': True})):
            (reader, said), = value.items()
            with unittest.mock.patch.object(part(name), reader, return_value=said):
                self.assertEqual([], self.undelivered(later), name)
        self.assertEqual([target], self.undelivered(later))
        ledger.record_decision(target, 'deny', at=NOW + 60, text='no')
        self.assertEqual([], self.undelivered(later))


class NudgeApprovalTests(NudgeTestCase):
    """5.1: `session-nudge stuck --send` asks before it delivers; WAIT keeps the event, DENIED settles it."""

    def setUp(self):
        super().setUp()
        self.fake = FakeApproval(self.tmp)
        self._saved_env = os.environ.get('SUPERVISOR_RESUME_APPROVAL')
        os.environ['SUPERVISOR_RESUME_APPROVAL'] = self.fake.path
        self.addCleanup(self.restore_env)

    def restore_env(self):
        if self._saved_env is None:
            os.environ.pop('SUPERVISOR_RESUME_APPROVAL', None)
        else:
            os.environ['SUPERVISOR_RESUME_APPROVAL'] = self._saved_env

    def limited(self):
        past = datetime.datetime.fromtimestamp(time.time() - 3600, PARIS)
        text = f"You've hit your session limit · resets {past.strftime('%-I:%M%p').lower()} (Europe/Paris)"
        return self.session(status='idle', records=self.limit_records(text, hours_ago=3))

    def log_text(self):
        with open(os.path.join(self.dirs['home'], 'nudges.log')) as fh:
            return fh.read()

    def test_a_cheap_nudge_goes_and_asks_with_its_kind(self):
        s = self.limited()
        self.run_cli('stuck', '--send')
        time.sleep(0.2)
        self.assertEqual(1, len(s['inbox'].received))
        call = self.fake.admits()[0]['args']
        self.assertEqual('nudge-limit', call[call.index('--source') + 1])
        self.assertEqual([s['local']], call[call.index('--target') + 1:call.index('--target') + 2])
        self.assertNotIn('--peek', call)   # a socket nudge has no message gate: this ask spends

    def test_an_expensive_nudge_waits_and_keeps_its_event(self):
        s = self.limited()
        self.fake.verdicts({s['local']: ['WAIT', '400 000 tokens']})
        code, out, _ = self.run_cli('stuck', '--send')
        time.sleep(0.2)
        self.assertEqual(0, code)
        self.assertEqual([], s['inbox'].received)
        self.assertIn('WAIT approval LIMIT', self.log_text())
        self.assertIn('nudged 0 session(s)', out)
        self.fake.verdicts({})   # his yes came: the same event goes out on the next run
        self.run_cli('stuck', '--send')
        time.sleep(0.2)
        self.assertEqual(1, len(s['inbox'].received))

    def test_a_refused_nudge_is_settled_and_never_sent(self):
        s = self.limited()
        self.fake.verdicts({s['local']: ['DENIED', 'denied']})
        self.run_cli('stuck', '--send')
        self.fake.verdicts({})
        self.run_cli('stuck', '--send')
        time.sleep(0.2)
        self.assertEqual([], s['inbox'].received)
        self.assertIn('DENIED approval LIMIT', self.log_text())

    def test_the_approval_off_changes_nothing(self):
        os.environ['SUPERVISOR_RESUME_APPROVAL'] = 'off'
        s = self.limited()
        self.run_cli('stuck', '--send')
        time.sleep(0.2)
        self.assertEqual(1, len(s['inbox'].received))
        self.assertEqual([], self.fake.calls())


class ReviveApprovalTests(ApiErrorBase):
    """5.2 and 5.5: `supervisor-lock revive` asks before the caps; a target that waits is put back without spending an
    attempt; a wake he approved comes back as kind `approved` with the stored text."""

    def setUp(self):
        super().setUp()
        self.fake = FakeApproval(self.tmp)
        self.env['SUPERVISOR_RESUME_APPROVAL'] = self.fake.path
        for n in range(3):
            self.session(f'local_w{n}', f'cli-w{n}', self.repo(f'proj-{n}'), f'proj-{n} \u00b7 tarea',
                         [self.error(300 + 60 * n)], live=False)

    def test_every_planned_target_is_asked_once_with_its_text_and_a_peek(self):
        out = self.plan()
        self.assertEqual(3, len(out['targets']))
        calls = self.fake.admits()
        self.assertEqual(1, len(calls))
        args = calls[0]['args']
        self.assertIn('--peek', args)
        self.assertEqual('revive', args[args.index('--source') + 1])
        self.assertEqual({t['session_id']: t['message'] for t in out['targets']}, calls[0]['texts'])

    def test_a_waiting_target_is_put_back_without_spending_an_attempt(self):
        self.fake.verdicts({'local_w1': ['WAIT', '400 000 tokens']})
        out = self.plan()
        self.assertEqual({'local_w0', 'local_w2'}, {t['session_id'] for t in out['targets']})
        deferred = [n for n in out['notes'] if n.startswith('DEFER local_w1 ') and 'approval' in n]
        self.assertEqual(1, len(deferred), out['notes'])
        self.assertIn('no attempt spent', deferred[0])
        self.assertNotIn('apierr:local_w1', self.revive_state())
        self.fake.verdicts({})   # his yes came
        self.age_plans(3600)
        again = self.plan()
        self.assertIn('local_w1', {t['session_id'] for t in again['targets']})
        self.assertEqual(1, [t for t in again['targets'] if t['session_id'] == 'local_w1'][0]['attempt'])

    def test_a_refusal_never_reaches_giveup(self):
        self.fake.verdicts({f'local_w{n}': ['DENIED', 'denied'] for n in range(3)})
        for _ in range(6):
            out = self.plan()
            self.assertEqual([], out['targets'])
            self.assertFalse([n for n in out['notes'] if n.startswith('GIVEUP')], out['notes'])
        self.assertEqual({}, {k: e.get('attempts', 0) for k, e in self.revive_state().items() if e.get('attempts')})

    def test_the_piece_off_asks_nothing(self):
        self.env['SUPERVISOR_RESUME_APPROVAL'] = 'off'
        self.assertEqual(3, len(self.plan()['targets']))
        self.assertEqual([], self.fake.calls())

    def test_a_broken_answer_holds_every_target(self):
        self.fake.config(garbage=True)
        out = self.plan()
        self.assertEqual([], out['targets'])
        self.assertEqual(3, len([n for n in out['notes'] if n.startswith('DEFER') and 'could not be read' in n]))

    def test_an_approved_wake_comes_back_as_kind_approved_with_its_text(self):
        self.fake.approved([{'target': 'local_gone', 'text': 'Hola, sigue donde lo dejaste.', 'batch': 'b1',
                             'project': 'proj-x', 'decision': 'approve', 'at': 1.0}])
        out = self.plan()
        approved = [t for t in out['targets'] if t['reason'] == 'approved']
        self.assertEqual(1, len(approved), out)
        target = approved[0]
        self.assertEqual('local_gone', target['session_id'])
        self.assertEqual('approved:local_gone', target['key'])
        self.assertTrue(target['message'].endswith('Hola, sigue donde lo dejaste.'))
        entry = self.revive_state()['approved:local_gone']
        self.assertEqual('approved', entry['kind'])
        self.assertEqual(1, entry['attempts'])
        self.assertTrue(entry.get('message_sha'))
        # not again within the retry spacing, and gone once the approval is spent
        again = self.plan()
        self.assertFalse([t for t in again['targets'] if t['reason'] == 'approved'])
        self.assertTrue([n for n in again['notes'] if n.startswith('WAIT-APPROVED local_gone')])
        self.fake.approved([])
        self.age_plans(3600)
        self.plan()
        self.assertNotIn('approved:local_gone', self.revive_state())

    def fake_budget(self, grants):
        """A heavy-job whose `wake-admit` grants the first `grants` targets of every call and logs what it was asked."""
        self.budget_log = os.path.join(self.tmp, 'budget.log')
        path = os.path.join(self.tmp, 'fake-wake-heavy-job')
        with open(path, 'w') as fh:
            fh.write('#!/usr/bin/env python3\nimport json, sys\nargs = sys.argv[1:]\n'
                     f'open({self.budget_log!r}, "a").write(" ".join(args) + "\\n")\n'
                     'targets = [t for t in args[args.index("--target") + 1:] if not t.startswith("--")]\n'
                     f'rows = [{{"target": t, "verdict": "GRANT" if n < {grants} else "WAIT", "reason": "ok" if n < {grants} else "budget"}}'
                     ' for n, t in enumerate(targets)]\n'
                     'print(json.dumps({"enabled": True, "results": rows}))\n')
        os.chmod(path, 0o755)
        self.env['SUPERVISOR_WAKE_BUDGET'] = path

    def test_a_target_waiting_for_approval_never_reaches_the_wake_budget_and_one_the_budget_defers_keeps_its_yes(self):
        self.fake_budget(1)
        self.fake.verdicts({'local_w1': ['WAIT', '400 000 tokens']})
        out = self.plan()
        with open(self.budget_log) as fh:
            asked = fh.read()
        self.assertNotIn('local_w1', asked, 'the budget is asked only for the targets the approval let through')
        self.assertEqual(1, len(out['targets']), out)   # the budget granted one of the two it was asked about
        deferred = [n for n in out['notes'] if n.startswith('DEFER ')]
        self.assertEqual({'local_w0', 'local_w1', 'local_w2'} - {out['targets'][0]['session_id']},
                         {n.split()[1] for n in deferred})
        # nothing was spent: only looks (peek), and no attempt was counted for the deferred targets
        self.assertTrue(all('--peek' in c['args'] for c in self.fake.admits()))
        attempts = {k: v['attempts'] for k, v in self.revive_state().items() if isinstance(v, dict) and 'attempts' in v}
        self.assertEqual(1, sum(attempts.values()), attempts)

    def start_episode(self):
        script = os.path.join(self.home, '.claude', 'scripts', 'fallback-mode')
        os.makedirs(os.path.dirname(script), exist_ok=True)
        with open(script, 'w') as fh:
            fh.write('# test double: only its presence matters\n')
        folder = os.path.join(self.home, '.claude', 'state', 'fallback-mode')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'state.json'), 'w') as fh:
            json.dump({'mode': 'fallback', 'episode': 4, 'since': time.time() - 300, 'written_at': time.time()}, fh)

    def test_a_wake_he_approved_for_a_project_the_episode_holds_waits_for_its_end_unplanned_and_unspent(self):
        self.fake.approved([{'target': 'local_gone', 'text': 'Hola, sigue donde lo dejaste.', 'batch': 'b1',
                             'project': 'proj-0', 'cwd': self.repo('proj-held'), 'decision': 'approve', 'at': 1.0}])
        self.start_episode()
        out = self.plan()
        self.assertFalse([t for t in out['targets'] if t['reason'] == 'approved'], out)
        self.assertTrue([n for n in out['notes'] if n.startswith('HOLD-APPROVED local_gone approved:local_gone')], out)
        self.assertEqual(0, self.revive_state().get('approved:local_gone', {}).get('attempts', 0))
        self.assertEqual([], [c for c in self.fake.calls() if c['args'][0] == 'approve'], 'his yes is not spent')
        # the episode ends: the same approval is planned as before
        os.remove(os.path.join(self.home, '.claude', 'state', 'fallback-mode', 'state.json'))
        after = self.plan()
        self.assertEqual(['approved:local_gone'], [t['key'] for t in after['targets'] if t['reason'] == 'approved'])

    def test_an_approved_wake_without_a_stored_text_is_left_to_its_waker(self):
        self.fake.approved([{'target': 'local_gone', 'text': None, 'batch': 'b1', 'project': 'p', 'at': 1.0}])
        out = self.plan()
        self.assertFalse([t for t in out['targets'] if t['reason'] == 'approved'])
        self.assertTrue([n for n in out['notes'] if n.startswith('NOTEXT-APPROVED local_gone')])

    def test_the_skill_reload_notices_ask_as_skill_reload(self):
        sys.path.insert(0, os.path.join(LIB))
        from supervisor import revival
        saved = {k: os.environ.get(k) for k in ('SUPERVISOR_RESUME_APPROVAL',)}
        os.environ['SUPERVISOR_RESUME_APPROVAL'] = self.fake.path
        self.addCleanup(lambda: [os.environ.pop(k) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])
        self.fake.verdicts({'local_sup2': ['WAIT', 'tokens']})
        targets = [{'session_id': 'local_sup1', 'key': 'k1', 'reason': 'skill', 'message': 'm1'},
                   {'session_id': 'local_sup2', 'key': 'k2', 'reason': 'skill', 'message': 'm2'},
                   {'session_id': 'local_x', 'key': 'k3', 'reason': 'dead', 'message': 'm3'}]
        data, lines = {}, []
        kept = revival.approval_gate(targets, data, {}, lines)
        self.assertEqual(['local_sup1', 'local_x'], [t['session_id'] for t in kept])
        sources = [c['args'][c['args'].index('--source') + 1] for c in self.fake.admits()]
        self.assertEqual(['skill-reload', 'revive'], sources)
        self.assertTrue([n for n in lines if n.startswith('DEFER local_sup2 k2 reason=skill') and 'approval' in n])


if __name__ == '__main__':
    unittest.main()
