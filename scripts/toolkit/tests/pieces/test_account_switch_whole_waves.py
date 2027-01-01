"""Everybody comes back (change account-switch-wakes): an agent that does to the letter what the commands print wakes every
supervisor, at the sizes of a real machine and with its settings. Only the plan, the use, the clock and the notices are made up."""
import argparse
import contextlib
import glob
import io
import os
import shutil
from unittest import mock

from scripts.toolkit.tests.pieces.test_account_switch_hard_cases import NOW, AccountWorld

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
