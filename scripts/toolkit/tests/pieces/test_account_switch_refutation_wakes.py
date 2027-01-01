"""Independent refutation of the wakes of an account switch: whole switches where every send is judged by the real message gate.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_refutation_wakes -v   (from the repository root)
"""
import argparse
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import subprocess
import sys
import time
from unittest import mock

from scripts.toolkit.tests.pieces import test_account_switch_hard_cases as hard
from scripts.toolkit.tests.pieces import test_account_switch_whole_waves as whole
from scripts.toolkit.tests.pieces.test_account_switch_hard_cases import GATE, HOUR, NOW, ledger
from scripts.toolkit.tests.pieces.test_asleep_by_order import declare
from scripts.toolkit.tests.pieces.test_revive_look import ReviveWorld

MIN = 60
SIZES = (40000, 120000, 199999, 200001, 228000, 265000, 310000, 420000, 505000, 620000, 800000, 960000)


def cli(n):
    return f'00000000-0000-4000-8000-{n:012x}'


def hard_load(path):
    with open(path) as fh:
        return json.load(fh)


def sid(n):
    return 'local_' + cli(n)


class Real(whole.Followed):
    """`Followed`, with the gate the machine runs in front of every send (its own clock and usage are this world's)."""

    PLANS = ['pro', 'max']
    FRESH = 0

    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(self.mod.RESUME_ADMISSION, {'low_cap_plans': self.PLANS})
        patch.start()
        self.addCleanup(patch.stop)
        os.environ['CROSS_PROJECT_GATE_REGISTRY'] = self.dirs['sessions']
        os.environ['CROSS_PROJECT_GATE_APP_SESSIONS'] = self.dirs['app']
        os.environ['CROSS_PROJECT_GATE_STATE'] = os.path.join(self.tmp, 'gate-state')
        os.environ['SUPERVISOR_HEAVY_JOB'] = 'off'
        os.environ['CROSS_PROJECT_GATE_HEAVY_JOB'] = '/nonexistent'
        with open(os.path.join(self.dirs['config'], 'account-switch.json'), 'w') as fh:
            json.dump({'resume_admission': {'low_cap_plans': self.PLANS}}, fh)
        with open(os.path.join(self.dirs['config'], 'supervision.json'), 'w') as fh:   # the exceptions of a real machine
            json.dump({'message_exceptions': ['project_resume', 'skill_reload', 'supervisor_revive', 'account_switch']}, fh)
        loader = importlib.machinery.SourceFileLoader('gate_refutation', GATE)
        self.hook = importlib.util.module_from_spec(importlib.util.spec_from_loader('gate_refutation', loader))
        loader.exec_module(self.hook)
        clock = mock.Mock(wraps=self.hook.time)
        clock.time = lambda: self.now
        patch = mock.patch.object(self.hook, 'time', clock)
        patch.start()
        self.addCleanup(patch.stop)
        self.refusals = []

    def set_piece(self, values):
        super().set_piece({'fresh_context_tokens': self.FRESH, **values})

    def supervisors(self, sizes):
        for n, size in enumerate(sizes):
            with mock.patch.object(hard, 'BIG', size):
                self.session(cli(n))
        self.start()

    def reality(self):
        """The account the ledger of the gate (another process) reads."""
        org, use = self.accounts['new']
        os.environ['SUPERVISOR_ACCOUNT_SWITCH'] = self.fake_account_switch(org['uuid'], use if use is not None else 'unreadable')
        self.set_account({'account': 'acct', 'org': org['uuid']})

    def notice(self, target):
        """The exact text `account-switch mine` prints for this session."""
        row = next((r for r in self.event()['sessions'] if target in (r['sessionId'], r['cliSessionId'])), {})
        return self.mod.row_text(row)

    def send(self, caller, target, text=None, cwd=None):
        """None when the gate lets it go, else what it answers."""
        text = text or self.notice(target)
        self.reality()
        payload = {'tool_name': 'mcp__ccd_session_mgmt__send_message', 'session_id': caller, 'transcript_path': '',
                   'cwd': cwd or self.tmp, 'permission_mode': 'bypassPermissions', 'tool_input': {'session_id': target, 'message': text}}
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(sys, 'stdin', io.StringIO(json.dumps(payload))):
            self.hook.main()
        if not out.getvalue():
            return None
        return json.loads(out.getvalue())['hookSpecificOutput']['permissionDecisionReason']

    def land(self, target, at=None):
        """The message and the first answer in the transcript of the recipient."""
        name, at = target.removeprefix('local_'), at or self.now + 1
        path = os.path.join(self.dirs['projects'], self.project('p-' + name).replace('/', '-').strip('-'), name + '.jsonl')
        with open(path, 'a') as fh:
            fh.write(json.dumps({'type': 'user', 'isMeta': True, 'timestamp': hard.iso(at),
                                 'origin': {'kind': 'peer', 'body': '[cambio de cuenta] sigue'}}, separators=(',', ':')) + '\n')
        self.say(name, at + 1)

    def send_all(self, caller):
        sent = self.mine(caller)
        for s in sent:
            said = self.send(caller, s)
            if said is None:
                self.land(s)
                self.woken[s] = self.now - NOW
            else:
                self.refusals.append((self.now - NOW, s, said))
        return sent


class WholeSwitch(Real):
    def check(self, count):
        at = sorted(self.woken.values())
        self.assertEqual(count, len(at), self.refusals[:3])
        for first, third in zip(at, at[2:]):
            self.assertGreaterEqual(third - first, 10 * MIN)
        self.assertEqual({}, ledger.pending(), 'he was asked nothing')
        self.assertEqual([], self.supervisors_left())

    def test_twelve_of_all_sizes(self):
        for fresh in (0, 200000):
            for five, plan in ((None, 'claude_max'), (10, 'claude_max'), (59, 'claude_pro')):
                with self.subTest(fresh=fresh, five=five, plan=plan):
                    self.FRESH = fresh
                    self.again()
                    self.use(five=five, plan=plan)
                    self.supervisors(SIZES)
                    self.assertEqual('none', self.follow())
                    self.check(len(SIZES))

    def test_usage_stops(self):
        for five in (60, 100):
            with self.subTest(five=five):
                self.again()
                self.use(five=five)
                self.supervisors(SIZES[-3:])
                self.follow()
                self.assertEqual({}, self.woken)
                self.assertEqual({}, ledger.pending())
                self.use(five=5)
                self.clock(NOW + 5 * HOUR)
                self.follow(sid='later', claim='later', until=8 * HOUR)
                self.check(3)

    def test_usage_unreadable_all_the_time(self):
        """Nobody goes in the first ten minutes; then one alone, and the rest once it has answered."""
        self.accounts['new'] = ({'uuid': 'o2', 'organization_type': 'claude_max'}, None)
        self.supervisors(SIZES[-3:])
        self.mod.save(self.mod.EVENT, dict(self.event(), at=NOW))   # the ten minutes count from the switch, as the times below do
        self.follow()
        first, second, _ = sorted(self.woken.values())
        self.assertGreaterEqual(first, 10 * MIN)
        self.assertGreaterEqual(second - first, 10 * MIN)
        self.check(3)


class Steps(Real):
    """What one claimant does, step by step."""

    def done(self, caller='task'):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.mod.cmd_done(argparse.Namespace(session=caller, force=False))
        return out.getvalue()

    def detect(self, account='b', org='o2', came_from=('a', 'o1')):
        """The real start of a switch: the list is built from the app's records, as on the machine."""
        with open(self.mod.STATE, 'w') as fh:
            json.dump({'account': came_from[0], 'org': came_from[1], 'since': NOW - 90000}, fh)
        with mock.patch.object(self.mod.subprocess, 'Popen'):
            self.mod.cmd_detect(argparse.Namespace(account=account, org=org))
        return self.event()

    def take(self, caller='task', force=True):
        return self.mod.claim(('scheduled-task:' if force else '') + caller, 'bypassPermissions', force=force)

    def approve(self, n):
        ledger.record_decision(sid(n), 'approve', at=self.now, estimate={'tokens': 300000})


class Broken(Steps):
    """Each test is one case of the refutation."""

    # 1. the week of the new account is spent for longer than two days
    def week_spent(self, force):
        self.use(week=100)
        self.accounts['new'][1]['seven_day']['resets_at'] = hard.iso(NOW + 60 * HOUR)
        self.supervisors([300000, 300000])
        self.take()
        self.assertEqual([], self.mine('task'))
        self.clock(NOW + 61 * HOUR)
        self.use(week=1)
        self.assertTrue(self.take('later', force))
        self.send_all('later')
        self.assertEqual((2, {}), (len(self.woken), ledger.pending()), (self.refusals, self.supervisors_left()))

    def test_week_spent_for_sixty_hours_then_the_rescue(self):
        self.week_spent(False)

    def test_week_spent_for_sixty_hours_then_the_task(self):
        self.week_spent(True)

    # 2. everybody was sent, the task closed the switch, and then the 5-hour window of the new account fills
    def test_cut_again_after_the_switch_was_closed(self):
        self.use(five=10)
        self.supervisors([300000, 300000])
        self.take()
        self.send_all('task')
        self.assertEqual(2, len(self.woken))
        self.clock(NOW + 3 * MIN)
        said = self.done()
        self.assertTrue(self.event()['done'], said)
        for n in range(2):
            self.say(cli(n), NOW + 40 * MIN, limit=True)
        self.clock(NOW + 5.5 * HOUR)
        self.take('later', False)
        self.reality()
        for n in range(2):
            self.gate(sid(n), None)
        self.assertEqual({}, ledger.pending(), 'he is asked about them')

    # 4. he changes the account while a supervisor is in the middle of a turn
    def cut_in_a_turn(self, claim_after):
        self.use()
        with mock.patch.object(hard, 'BIG', 300000):
            self.session(cli(0))
        name = cli(0)
        path = os.path.join(self.dirs['projects'], self.project('p-' + name).replace('/', '-').strip('-'), name + '.jsonl')
        with open(path, 'w') as fh:
            fh.write(json.dumps({'type': 'assistant', 'timestamp': hard.iso(NOW - 5), 'message': {
                'model': 'claude-opus-5-5', 'usage': {}, 'stop_reason': 'tool_use',
                'content': [{'type': 'tool_use', 'id': 't', 'name': 'Bash', 'input': {}}]}}, separators=(',', ':')) + '\n')
        os.utime(path, (NOW - 5, NOW - 5))
        record = os.path.join(self.dirs['app'], 'b', 'o2', f'local_{name}.json')
        rec = hard_load(record)
        with open(record, 'w') as fh:
            json.dump(dict(rec, lastActivityAt=(NOW - 5) * 1000), fh)
        event = self.detect()
        self.assertEqual([sid(0)], [s['sessionId'] for s in event['sessions']], event)
        self.clock(NOW + claim_after)
        with mock.patch.object(self.mod, 'transcript_age', lambda c: self.now - os.stat(path).st_mtime):
            self.take()
            if self.event().get('claimed_by'):
                self.send_all('task')
            for n in range(1, 8):
                self.clock(NOW + claim_after + n * 5 * MIN)
                if self.take(f'later{n}', False):
                    self.send_all(f'later{n}')
        self.assertEqual(1, len(self.woken), (self.event()['done'], self.event()['sessions'], self.supervisors_left()))

    def test_cut_in_a_turn_claimed_a_minute_later(self):
        self.cut_in_a_turn(60)

    def test_cut_in_a_turn_claimed_five_minutes_later(self):
        self.cut_in_a_turn(300)

    # 5. the clock
    def test_the_clock_goes_back_an_hour_after_the_claim(self):
        self.use()
        self.supervisors([300000] * 4)
        self.take()
        self.send_all('task')
        self.clock(NOW - 50 * MIN)
        for n in range(1, 30):
            self.clock(self.now + 11 * MIN)
            if self.take(f'later{n}', False):
                self.send_all(f'later{n}')
        self.assertEqual(4, len(self.woken))

    def test_the_clock_jumps_forward_two_days_and_comes_back(self):
        self.use()
        self.supervisors([300000] * 4)
        self.take()
        self.clock(NOW + 47 * HOUR)
        self.send_all('task') or (self.take('x', False) and self.send_all('x'))
        self.clock(NOW + 5 * MIN)
        for n in range(1, 8):
            self.clock(self.now + 11 * MIN)
            if self.take(f'later{n}', False):
                self.send_all(f'later{n}')
        self.assertEqual(4, len(self.woken), (self.refusals, self.supervisors_left()))

    # 6. who is left asleep
    def paused_supervisor(self, asleep):
        self.use()
        with mock.patch.object(hard, 'BIG', 300000):
            self.session(cli(0))
        with mock.patch.object(self.mod, 'paused_project', lambda cwd: True):
            if asleep:
                declare(self.project('p-' + cli(0)), ['*'])
            self.detect()
            self.take()
            self.send_all('task')

    def test_a_pause_alone_wakes_its_supervisor_only_to_rearm_its_watcher(self):
        """A pause is not an order to leave it asleep: it gets the notice that says the pause holds."""
        self.paused_supervisor(False)
        self.assertEqual({sid(0)}, set(self.woken), self.refusals)
        self.assertIn('sigue en pausa', self.notice(sid(0)))

    def test_a_paused_supervisor_left_asleep_by_order_is_not_woken(self):
        self.paused_supervisor(True)
        self.assertEqual({}, self.woken)

    def test_asleep_with_a_damaged_file(self):
        self.use()
        self.supervisors([300000] * 2)
        where = self.project('p-' + cli(0))
        declare(where, ['*'])
        self.take()
        self.assertNotIn(sid(0), self.mine('task'))
        with open(os.path.join(where, '.claude', 'toolkit-override', 'supervision.json'), 'w') as fh:
            fh.write('{"asleep": ["*"')
        self.clock(NOW + 11 * MIN)
        self.send_all('task')
        self.assertNotIn(sid(0), self.woken)

    def test_asleep_and_cheap_is_not_sent_by_anybody(self):
        self.use()
        self.supervisors([40000] * 2)
        declare(self.project('p-' + cli(0)), ['*'])
        self.take()
        self.send_all('task')
        self.assertNotIn(sid(0), self.woken)
        self.assertIsNotNone(self.send('task', sid(0)))

    def test_archived_is_not_sent_and_does_not_block(self):
        self.use()
        self.supervisors([300000] * 3)
        self.take()
        record = os.path.join(self.dirs['app'], 'b', 'o2', sid(0) + '.json')
        rec = hard_load(record)
        with open(record, 'w') as fh:
            json.dump(dict(rec, isArchived=True), fh)
        self.send_all('task')
        self.clock(NOW + 11 * MIN)
        self.send_all('task')
        self.assertEqual({sid(1), sid(2)}, set(self.woken))
        self.done()
        self.assertTrue(self.event()['done'])

    def test_duplicate_titles(self):
        self.use()
        self.supervisors([300000] * 2)
        for n in range(2):
            record = os.path.join(self.dirs['app'], 'b', 'o2', sid(n) + '.json')
            rec = hard_load(record)
            with open(record, 'w') as fh:
                json.dump(dict(rec, title='Same'), fh)
        self.take()
        self.send_all('task')
        self.assertEqual({sid(0), sid(1)}, set(self.woken))

    def test_replaced_supervisor(self):
        """Its lock belongs to the new session: the old one is not woken and the new one is."""
        self.use()
        self.supervisors([300000] * 2)
        handoff = ledger.cost.supervisor_module('handoff')
        handoff.save({'n1': {'old': sid(0), 'cli': cli(0), 'to': sid(1), 'done': NOW - 100, 'expires': NOW + HOUR}})
        os.remove(os.path.join(self.dirs['locks'], 'locks', f'p-{cli(0)}.json'))
        self.take()
        self.send_all('task')
        self.assertEqual({sid(1)}, set(self.woken), self.refusals)

    # 7. damaged files
    def test_a_damaged_lock(self):
        for how in ('{"half', '', None):
            with self.subTest(how=how):
                self.again()
                self.use()
                self.supervisors([300000] * 2)
                self.break_file(os.path.join(self.dirs['locks'], 'locks', f'p-{cli(0)}.json'), how)
                self.take()
                for n in range(3):
                    self.clock(NOW + n * 11 * MIN)
                    self.send_all('task')
                self.assertTrue(sid(0) in self.woken or self.supervisors_left() or sid(0) in ledger.pending(),
                                'asleep and named nowhere')

    def test_a_damaged_app_record(self):
        self.use()
        with mock.patch.object(hard, 'BIG', 300000):
            self.session(cli(0))
            self.session(cli(1))
        with open(os.path.join(self.dirs['app'], 'b', 'o2', sid(0) + '.json'), 'w') as fh:
            fh.write('{"half')
        self.detect()
        self.take()
        self.send_all('task')
        # its title was only in the damaged record: the lock says whose supervisor it is
        self.assertTrue(sid(0) in self.woken or 'p-' + cli(0) in str(self.supervisors_left()), (self.woken, self.supervisors_left()))

    def test_the_record_is_not_in_the_new_account_yet(self):
        """The records are copied between accounts by another program, which may end after the switch was noticed."""
        self.use()
        with mock.patch.object(hard, 'BIG', 300000):
            self.session(cli(0))
            self.session(cli(1))
        late = os.path.join(self.dirs['app'], 'b', 'o2', sid(0) + '.json')
        old = os.path.join(self.dirs['app'], 'a', 'o1', sid(0) + '.json')
        os.makedirs(os.path.dirname(old))
        text = json.dumps(hard_load(late))
        with open(old, 'w') as fh:
            fh.write(text)
        os.remove(late)
        self.detect()
        with open(late, 'w') as fh:
            fh.write(text)
        self.clock(NOW + 60)
        self.take()
        for n in range(3):
            self.clock(NOW + 60 + n * 11 * MIN)
            self.send_all('task')
        self.assertTrue(sid(0) in self.woken or self.supervisors_left(), (self.woken, self.supervisors_left()))

    # 8. a second switch while the first one is under way
    def test_a_second_switch_in_the_middle_and_back(self):
        self.use()
        with mock.patch.object(hard, 'BIG', 300000):
            for n in range(5):
                self.session(cli(n))
        self.detect()
        self.take()
        self.send_all('task')
        self.assertEqual(2, len(self.woken))
        folder = os.path.join(self.dirs['app'], 'c', 'o3')
        os.makedirs(folder)
        for n in range(5):
            with open(os.path.join(self.dirs['app'], 'b', 'o2', sid(n) + '.json')) as fh, \
                    open(os.path.join(folder, sid(n) + '.json'), 'w') as out:
                out.write(fh.read())
        self.clock(NOW + 5 * MIN)
        self.accounts['new'] = ({'uuid': 'o3', 'organization_type': 'claude_max'}, self.accounts['new'][1])
        for path in hard.glob.glob(self.mod.USAGE_CACHE):
            os.remove(path)
        self.detect('c', 'o3', ('b', 'o2'))
        self.assertIsNotNone(self.send('task', sid(2)), 'the first claimant has no say any more')
        self.take('second')
        for n in range(4):
            self.clock(NOW + 5 * MIN + n * 11 * MIN)
            self.send_all('second')
        self.assertEqual({sid(n) for n in range(5)}, set(self.woken), (self.refusals, self.supervisors_left()))
        self.assertEqual({}, ledger.pending())

    # 9. his yes
    def test_a_yes_before_during_and_after_with_the_key_off(self):
        self.set_piece({'after_switch_supervisors': False})
        self.use()
        self.supervisors([300000] * 3)
        self.approve(0)
        self.take()
        self.send_all('task')
        self.assertEqual({sid(0)}, set(self.woken))
        self.approve(1)
        self.clock(NOW + 30)
        self.send_all('task')
        self.assertEqual({sid(0), sid(1)}, set(self.woken))
        self.mod.cmd_done(argparse.Namespace(session=None, force=True))
        self.approve(2)
        self.assertIn(sid(2), [r['target'] for r in ledger.approved_unspent(now=self.now)], 'the revive task delivers it')

    # 10. more than one sender
    def test_two_claimants_never_send_twice(self):
        self.use()
        self.supervisors([300000] * 4)
        self.take()
        wave = self.mine('task')
        self.clock(NOW + 16 * MIN)
        self.assertTrue(self.take('rescuer', False))
        self.assertIsNotNone(self.send('task', wave[0]))
        other = self.mine('rescuer')
        self.assertEqual(2, len(other))
        for s in other:
            self.assertIsNone(self.send('rescuer', s))
            self.land(s)
            self.assertIsNotNone(self.send('rescuer', s), 'a repeat is refused')

    def test_the_use_passes_the_stop_between_the_list_and_the_send_of_any_size(self):
        """No new wave from 60 %: whatever the size of the conversation."""
        for size in (40000, 300000):
            with self.subTest(size=size):
                self.again()
                self.use(five=10)
                self.supervisors([size] * 2)
                self.take()
                wave = self.mine('task')
                self.use(five=85)
                self.assertEqual([True, True], [self.send('task', s) is not None for s in wave])



class Longer(Steps):
    """Whole days: who polls is the revive task, every 15 minutes, and every claimant ends with `done`, as its prompt says."""

    def polls(self, until, every=15 * MIN, hook=None):
        n = 0
        while self.now - NOW < until:
            n += 1
            if hook:
                hook()
            if self.take(f'r{n}', False):
                for _ in range(2):
                    self.send_all(f'r{n}')
                self.done(f'r{n}')
            self.clock(self.now + every)

    def window(self, pct, resets):
        self.use(five=pct)
        self.accounts['new'][1]['five_hour']['resets_at'] = hard.iso(resets)

    def test_the_window_fills_twice_with_six_supervisors(self):
        self.window(10, NOW + 4.9 * HOUR)
        self.supervisors([300000] * 6)
        self.take()
        self.send_all('task')
        first = set(self.woken)
        self.clock(NOW + 8 * MIN)
        self.window(100, NOW + 4.9 * HOUR)
        for s in first:
            self.say(s.removeprefix('local_'), self.now, limit=True)
        self.woken.clear()
        fresh = [False]

        def hook():
            if self.now > NOW + 4.9 * HOUR and not fresh[0]:
                fresh[0] = True
                self.window(5, NOW + 9.9 * HOUR)
        self.polls(8 * HOUR, hook=hook)
        self.assertEqual({sid(n) for n in range(6)}, set(self.woken), (self.refusals[-3:], self.supervisors_left()))
        self.assertEqual({}, ledger.pending())

    def test_everybody_was_woken_and_then_the_window_fills(self):
        """12 supervisors at work fill the window of a small plan: the ordinary day after a switch."""
        self.window(10, NOW + 4.9 * HOUR)
        self.supervisors([300000] * 2)
        self.polls(40 * MIN)
        self.assertEqual(2, len(self.woken))
        self.assertTrue(self.event()['done'])
        self.window(100, NOW + 4.9 * HOUR)
        for n in range(2):
            self.say(cli(n), self.now, limit=True)
        self.woken.clear()
        self.clock(NOW + 5 * HOUR)
        self.window(5, NOW + 10 * HOUR)
        self.polls(7 * HOUR)
        verdicts = [ledger.admit('revive', [sid(n)], text='t', now=self.now)['results'][0]['verdict'] for n in range(2)]
        self.assertTrue(len(self.woken) == 2 or all(v in ledger.GRANTED for v in verdicts), (self.woken, verdicts))

    def test_a_wake_that_landed_in_a_process_that_died_before_answering(self):
        self.use()
        self.supervisors([300000] * 2)
        self.take()
        wave = self.mine('task')
        for s in wave:
            self.assertIsNone(self.send('task', s))
            name = s.removeprefix('local_')
            path = os.path.join(self.dirs['projects'], self.project('p-' + name).replace('/', '-').strip('-'), name + '.jsonl')
            with open(path, 'a') as fh:
                fh.write(json.dumps({'type': 'user', 'isMeta': True, 'timestamp': hard.iso(NOW + 1),
                                     'origin': {'kind': 'peer', 'body': '[cambio de cuenta] sigue'}}, separators=(',', ':')) + '\n')
        self.clock(NOW + 2 * MIN)
        self.assertEqual([], self.mine('task'))
        self.clock(NOW + 16 * MIN)
        self.polls(3 * HOUR)
        verdicts = [ledger.admit('revive', [s], text='t', now=self.now)['results'][0]['verdict'] for s in wave]
        self.assertTrue(len(self.woken) == 2 or all(v in ledger.GRANTED for v in verdicts), (self.woken, verdicts))

    def test_three_passes_then_his_yes(self):
        self.window(10, NOW + 2 * HOUR)
        self.supervisors([300000])
        self.take()
        for n in range(3):
            base = NOW + n * 2.1 * HOUR
            if n:
                self.clock(base)
                self.window(10, base + 2 * HOUR)
                self.assertTrue(self.take(f'c{n}', False), n)
            who = f'c{n}' if n else 'task'
            self.assertEqual([sid(0)], self.send_all(who), (n, self.event()))
            self.clock(base + 20 * MIN)
            self.say(cli(0), self.now, limit=True)
            self.window(100, base + 2 * HOUR)
            self.take(f'x{n}', False)
            self.mine(f'x{n}')
        self.clock(NOW + 6.4 * HOUR)
        self.window(10, NOW + 11 * HOUR)
        self.take('last', False)
        self.assertEqual([], self.mine('last'))
        self.assertIn(sid(0), ledger.pending())
        self.approve(0)
        self.woken.clear()
        self.clock(self.now + 60)
        self.send_all('last')
        self.assertEqual({sid(0)}, set(self.woken), (self.refusals, self.event()))

    def test_every_other_sender_waits_for_the_wave_of_the_switch(self):
        self.use(five=10)
        self.supervisors([300000] * 4)
        self.take()
        self.mine('task')
        for source in ('revive', 'nudge-limit', 'gate', 'fallback', 'rc'):
            for n in range(4):
                self.assertNotIn(ledger.admit(source, [sid(n)], text='t', now=self.now)['results'][0]['verdict'], ledger.GRANTED, source)
        self.assertEqual({}, ledger.pending())

    def test_a_small_supervisor_past_the_stop_waits_for_its_wave_whoever_asks(self):
        """70 % of the window used and four supervisors still to go: the revive task does not wake them either."""
        self.use(five=70)
        self.supervisors([120000] * 4)
        self.take()
        self.assertEqual([], self.mine('task'))
        self.clock(NOW + 45 * MIN)
        self.take('later', False)
        granted = [n for n in range(4) if ledger.admit('revive', [sid(n)], text='t', peek=True, now=self.now)['results'][0]['verdict']
                   in ledger.GRANTED]
        self.assertEqual([], granted)

    def test_damaged_and_missing_state_files(self):
        for name in ('event.json', 'approvals.json', 'pending.json', 'log.jsonl', 'state.json'):
            for how in ('{"half', '', None):
                with self.subTest(name=name, how=how):
                    self.again()
                    self.use()
                    self.supervisors([300000] * 4)
                    self.take()
                    self.send_all('task')
                    path = {'event.json': self.mod.EVENT, 'state.json': self.mod.STATE}.get(name, self.store(name))
                    if os.path.exists(path):
                        self.break_file(path, how)
                    for n in range(1, 5):
                        self.clock(NOW + n * 16 * MIN)
                        try:
                            self.mine('task') or self.take(f'z{n}', False)
                            self.send_all(f'z{n}')
                            self.send_all('task')
                        except (ValueError, TypeError, KeyError, AttributeError) as exc:
                            self.fail(repr(exc))
                    self.assertEqual(4, len(self.woken), self.refusals[-1:])


class Revive(ReviveWorld):
    """The real `supervisor-lock revive` beside a switch that is still sending its waves."""

    def test_forty_five_minutes_after_the_switch_with_the_window_past_the_stop(self):
        state = self.mkdir('switch-state')
        rows = []
        for n in range(6):
            said, cwd = self.supervisor(n)
            rows.append({'sessionId': said, 'cliSessionId': f'cli-s{n}', 'title': f'T{n}', 'kind': 'watcher', 'cwd': cwd,
                         'resume_deferred': True, 'resume_why': 'cupo'})
        locks = os.path.join(self.home, '.claude', 'supervisor', 'locks')
        for name in os.listdir(locks):
            if name.endswith('.json'):
                lock = hard_load(os.path.join(locks, name))
                with open(os.path.join(locks, name), 'w') as fh:
                    json.dump(dict(lock, heartbeat=hard.iso(time.time() - 3 * HOUR)), fh)
        at = time.time() - 45 * MIN
        with open(os.path.join(state, 'event.json'), 'w') as fh:
            json.dump({'id': 'sw1', 'at': at, 'from': ['a', 'o1'], 'to': ['b', 'o2'], 'done': False, 'sessions': rows,
                       'claimed_by': 'task', 'claimed_at': time.time() - 60,
                       'admission': {'enabled': True, 'low_cap': True, 'plan': 'claude_pro', 'five_hour_pct': 70, 'stop_at': 60}}, fh)
        self.env.update(ACCOUNT_SWITCH_STATE=state, SUPERVISOR_ACCOUNT_SWITCH=hard.SWITCH)
        self.supervision(revive_max_per_pass=2)   # as the machine has it
        plan = self.plan()
        self.assertEqual(0, len(plan['targets']), [t['session_id'] for t in plan['targets']])



if __name__ == '__main__':
    import unittest
    unittest.main()
