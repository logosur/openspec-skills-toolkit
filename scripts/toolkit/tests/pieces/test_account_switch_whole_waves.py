"""Everybody comes back (change account-switch-wakes): an agent that does to the letter what the commands print wakes every
supervisor, at the sizes of a real machine and with its settings. Only the plan, the use, the clock and the notices are made up."""
import argparse
import contextlib
import glob
import io
import itertools
import json
import os
import shutil
from unittest import mock

from scripts.toolkit.tests.pieces.test_account_switch_hard_cases import BIG, NOW, AccountWorld, iso, ledger

MIN = 60


class Followed(AccountWorld):
    """`follow` is the resume task's prompt done to the letter: claim, `mine`, send, `remote-next` until NONE."""

    LISTS = (['pro'], ['pro', 'max'])

    def setUp(self):
        super().setUp()
        self.woken = {}
        self.login('new')
        for name in ('schedule_after_reset', 'schedule_early_check'):
            patch = mock.patch.object(self.mod, name)
            patch.start()
            self.addCleanup(patch.stop)

    def use(self, week=20, five=None, plan='claude_max'):
        self.accounts['new'] = ({'uuid': 'o2', 'organization_type': plan},
                                {'five_hour': None if five is None else {'utilization': five}, 'seven_day': {'utilization': week}})
        for path in glob.glob(self.mod.USAGE_CACHE):
            os.remove(path)

    def again(self):
        """A fresh switch for the next case."""
        self.rows, self.woken = [], {}
        shutil.rmtree(self.dirs['projects'])
        os.makedirs(self.dirs['projects'])
        for path in glob.glob(self.store('*.json*')) + glob.glob(self.store('decisions.log')):
            os.remove(path)
        self.set_piece({'after_switch_supervisors': True})
        self.clock(NOW)

    def lists(self, plans):
        return mock.patch.dict(self.mod.RESUME_ADMISSION, {'low_cap_plans': plans})

    def send_all(self, sid):
        """One `mine` and its sends; the sessions woken."""
        sent = self.mine(sid)
        for s in sent:
            if self.gate(s)['verdict'] in ('GRANT', 'GRANT below threshold'):
                self.say(s.removeprefix('local_'), self.now + 1)
                self.woken[s] = self.now - NOW
        return sent

    def follow(self, sid='task', claim='scheduled-task:task', until=3 * 3600):
        if not self.mod.claim(claim, 'bypassPermissions', force=True):
            return None
        self.send_all(sid)
        while self.now - NOW < until:
            answer = self.next_remote(sid, wait=100)
            if answer['status'] == 'mine':
                self.send_all(sid)
            elif answer['status'] not in ('wait', 'send'):
                return answer['status']
            self.clock(self.now + 5)
        return 'too long'

    def supervisors_left(self):
        return [r['title'] for r in self.mod.supervisors_stopped(self.event())]


class WholeWavesTests(Followed):
    def assertWavesOfTwo(self, count):
        at = sorted(self.woken.values())
        self.assertEqual(count, len(at))
        self.assertLess(at[-1], (count / 2 - 1) * 10 * MIN + 4 * MIN)
        for first, third in zip(at, at[2:]):
            self.assertGreaterEqual(third - first, 10 * MIN, 'two in each wave')

    def test_a_plan_without_a_five_hour_window_wakes_them_whatever_the_list_of_small_plans_says(self):
        for plans in self.LISTS:
            with self.subTest(low_cap_plans=plans), self.lists(plans):
                self.again()
                self.use()
                self.start(supervisors=8)
                self.assertEqual('none', self.follow())
                self.assertEqual([], self.supervisors_left())
                self.assertWavesOfTwo(8)

    def test_with_only_a_weekly_window_the_waves_stop_when_it_is_spent_and_go_on_after_its_reset(self):
        for week, woken in ((99, 4), (100, 2)):
            with self.subTest(week=week), self.lists(['pro', 'max']):
                self.again()
                self.use()
                self.start(supervisors=4)
                self.mod.claim('scheduled-task:task', 'bypassPermissions', force=True)
                self.send_all('task')
                self.assertEqual(2, len(self.woken))
                self.use(week=week)   # it fills between two waves
                self.clock(NOW + 11 * MIN)
                self.send_all('task')
                self.assertEqual(woken, len(self.woken), 'below 100 % the weekly window stops nothing')
        self.assertEqual(2, len(self.supervisors_left()), 'named while they wait')
        self.use(week=0)
        self.clock(NOW + 50 * MIN)
        self.follow(claim='later', sid='later')
        self.assertEqual(4, len(self.woken))

    def test_a_full_week_still_stops_it_on_that_list(self):
        with self.lists(['pro', 'max']):
            self.use(week=100)
            self.start(supervisors=2)
            self.follow()
            self.assertEqual({}, self.woken)

    def test_with_a_five_hour_window_one_task_opens_a_wave_of_two_every_ten_minutes_to_the_end(self):
        for plan, plans in (('claude_pro', ['pro']), ('claude_max', ['pro', 'max']), ('claude_max', ['pro'])):
            with self.subTest(plan=plan, low_cap_plans=plans), self.lists(plans):
                self.again()
                self.use(five=10, plan=plan)
                self.start(supervisors=8)
                self.remote('r1')
                self.assertEqual('none', self.follow())
                self.assertEqual([], self.supervisors_left())
                self.assertWavesOfTwo(8)

    def test_the_task_does_not_wait_for_what_only_time_or_he_can_settle(self):
        for five, workers in ((80, 0), (10, 2)):
            with self.subTest(five=five):
                self.again()
                self.use(five=five, plan='claude_pro')
                self.start(supervisors=0 if workers else 2, workers=workers)
                self.assertEqual('none', self.follow())
                self.assertLess(self.now - NOW, 20 * MIN)

    def test_the_claim_of_a_task_that_died_holds_nothing(self):
        self.use(five=10, plan='claude_pro')
        self.start(supervisors=4)
        self.mod.claim('scheduled-task:task', 'bypassPermissions', force=True)
        self.send_all('task')
        self.clock(NOW + 5)
        self.assertEqual('wait', self.next_remote('task')['status'])
        self.clock(NOW + 11 * MIN)
        for alive, rescued in ((True, False), (False, True)):
            with mock.patch.object(self.mod, 'dead_process', lambda sid: not alive):
                self.assertEqual(rescued, bool(self.mod.rescue_due()))
        with mock.patch.object(self.mod, 'dead_process', lambda sid: True):
            self.assertTrue(self.mod.claim('rescuer', 'bypassPermissions', rescue=True))

    def test_the_prompts_of_both_tasks_handle_every_answer(self):
        base = os.path.join(os.path.dirname(os.path.dirname(self.mod.SELF)), 'scheduled-tasks')
        for name in ('account-switch-resume', 'reanimar-supervisoras'):
            with open(os.path.join(base, name, 'SKILL.md')) as fh:
                text = fh.read()
            step = text[text.index('account-switch remote-next'):]
            for word in ('SEND', 'MINE', 'WAIT', 'NONE'):
                with self.subTest(task=name, answer=word):
                    self.assertIn(word, step)


class CutInsideATurnTests(Followed):
    """A session whose last entry is a tool result that nobody answered, written moments before the claim: too recent to tell."""

    def cut(self, cli, at, kind='soft'):
        path = self.mod.transcript_paths(cli)[0]
        with open(path, 'w') as fh:
            for rec in ({'type': 'assistant', 'timestamp': iso(NOW - 70), 'message': {'content': [{'type': 'tool_use', 'name': 'Bash'}]}},
                        {'type': 'user', 'timestamp': iso(at), 'message': {'content': [{'type': 'tool_result', 'content': 'ok'}]}}):
                fh.write(json.dumps(rec, separators=(',', ':')) + '\n')
        os.utime(path, (at, at))
        self.mod._TAILS.clear()
        for row in self.rows:
            if row['cliSessionId'] == cli:
                row['kind'] = kind

    def switch(self, at=NOW - 30, account=None, **who):
        """A switch a minute ago whose sessions wrote for the last time at `at`, claimed now."""
        self.again()
        for path in glob.glob(os.path.join(self.dirs['locks'], 'locks', '*.json')):
            os.remove(path)
        self.use(**(account or {}))
        self.start(**who)
        for row in self.rows:
            self.cut(row['cliSessionId'], at)
        event = self.event()
        event['sessions'] = self.rows
        self.mod.save(self.mod.EVENT, event)
        return [row['sessionId'] for row in self.rows]

    def setUp(self):
        super().setUp()
        self.sends = []

    def send_all(self, sid):
        """The notice lands and the session answers it."""
        for s in self.mine(sid):
            if self.gate(s)['verdict'] in ('GRANT', 'GRANT below threshold'):
                self.land(s)
                self.say(s.removeprefix('local_'), self.now + 1)
                self.sends.append(s)
                self.woken[s] = self.now - NOW

    def land(self, sid):
        path = self.mod.transcript_paths(sid.removeprefix('local_'))[0]
        with open(path, 'a') as fh:
            fh.write(json.dumps({'type': 'user', 'timestamp': iso(self.now), 'message': {'content': self.mod.MARKER + ' sigue'}},
                                separators=(',', ':'), ensure_ascii=False) + '\n')
        self.mod._TAILS.clear()

    def approve(self, sids):
        """His yes for a work session, which has no pass."""
        for sid in sids:
            ledger.record_decision(sid, 'approve', at=self.now, estimate={'tokens': BIG})

    def test_it_is_sent_its_wake_once_when_the_two_minutes_are_over(self):
        accounts = (('only the week', {}, ['pro']), ('a 5-hour window', {'five': 10}, ['pro']),
                    ('a small plan', {'five': 10, 'plan': 'claude_pro'}, ['pro']))
        for (name, account, small), who in itertools.product(
                accounts, ({'supervisors': 1}, {'workers': 1}, {'supervisors': 3, 'workers': 1})):
            with self.subTest(name, **who), self.lists(small):
                self.sends = []
                sids = self.switch(account=account, **who)
                self.approve(s for s in sids if 'work' in s)
                self.assertEqual('none', self.follow())
                self.assertEqual(sorted(sids), sorted(self.sends))
                self.assertGreaterEqual(min(self.woken.values()), 90, 'not while it may be working')

    def test_the_switch_is_not_closed_while_one_is_in_doubt(self):
        (sid,) = self.switch(workers=1)
        self.approve([sid])
        self.assertTrue(self.mod.claim('scheduled-task:task', 'bypassPermissions', force=True))
        self.assertEqual([], self.mine('task'))
        with mock.patch.dict(os.environ, {'CLAUDE_CODE_SESSION_ID': 'task'}), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(1, self.mod.cmd_done(argparse.Namespace(session='task', force=False)))
        self.assertFalse(self.event()['done'])
        self.assertEqual('wait', self.next_remote('task')['status'])
        self.clock(NOW + 100)
        self.assertEqual([sid], self.mine('task'))

    def test_what_was_written_before_the_switch_is_no_proof_that_it_works(self):
        (sid,) = self.switch(at=NOW - 61, supervisors=1)
        self.assertEqual([sid], self.claim('task'))

    def test_one_that_works_was_told_or_is_asleep_gets_nothing(self):
        for name in ('works', 'told', 'asleep'):
            with self.subTest(name):
                self.sends = []
                (sid,) = self.switch(supervisors=1)
                self.mod.claim('scheduled-task:task', 'bypassPermissions', force=True)
                self.assertEqual([], self.mine('task'))
                self.clock(NOW + 20)
                if name == 'works':
                    self.say(sid.removeprefix('local_'), self.now)
                elif name == 'told':
                    self.land(sid)
                asleep = (lambda s, cwd=None: s == sid) if name == 'asleep' else (lambda s, cwd=None: False)
                with mock.patch.object(self.mod, 'kept_asleep', asleep):
                    for minute in (4, 15, 30):
                        self.clock(NOW + minute * MIN)
                        self.send_all('task')
                self.assertEqual([], self.sends)

    def test_a_turn_that_ended_by_itself_was_not_cut(self):
        """Nothing is owed to a work session; a supervisor lost its watcher, so it is woken as one."""
        for who, kinds in (({'workers': 1}, []), ({'supervisors': 1}, ['watcher'])):
            with self.subTest(**who):
                (sid,) = self.switch(at=NOW - 61, **who)
                self.say(sid.removeprefix('local_'), NOW - 61)
                self.mod.claim('scheduled-task:task', 'bypassPermissions', force=True)
                self.assertEqual(kinds, [s['kind'] for s in self.event()['sessions']])

    def test_one_that_cannot_be_read_for_a_moment_is_not_lost(self):
        """An unreadable transcript says nothing."""
        (sid,) = self.switch(at=NOW - 61, supervisors=1)
        with mock.patch.object(self.mod, 'transcript_tail', lambda cli: []):
            self.mod.claim('scheduled-task:task', 'bypassPermissions', force=True)
        self.clock(NOW + 11 * MIN)
        self.assertEqual([sid], self.mine('task'))

    def test_a_row_that_left_for_a_reason_that_is_over_comes_back_at_the_next_claim(self):
        first, second = self.switch(at=NOW - 61, supervisors=2)
        with mock.patch.object(self.mod, 'kept_asleep', lambda s, cwd=None: s == first):
            self.mod.claim('scheduled-task:task', 'bypassPermissions', force=True)
        self.assertEqual([second], [s['sessionId'] for s in self.event()['sessions']])
        self.clock(NOW + 40 * MIN)
        self.mod.claim('later', 'bypassPermissions', force=True)
        self.assertIn(first, [s['sessionId'] for s in self.event()['sessions']])
