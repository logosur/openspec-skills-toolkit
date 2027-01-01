"""Independent refutation of the change account-switch-wakes, half B: Remote Control and what its owner is told.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_refute_switch_reporting -v   (from the repository root)
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import time
from unittest import mock

from scripts.toolkit.tests.pieces import test_account_switch_hard_cases as hard
from scripts.toolkit.tests.pieces import test_account_switch_remote as remote
from scripts.toolkit.tests.pieces.test_resume_approval_batch import HOUR, batches, ledger

LATE = 31 * 60      # past the half hour a switch may hold a supervisor before its owner is told


class SupervisorsTold(hard.World):
    """The supervisors a switch left stopped, and the desktop notices about them."""

    def setUp(self):
        super().setUp()
        # account-switch gives its notices to the notice center: this is its store, for this test alone
        patch = mock.patch.dict(os.environ, NOTICES_HOME=os.path.join(self.tmp, 'notices'))
        patch.start()
        self.addCleanup(patch.stop)

    def shown(self):
        """What account-switch gave to the notice center, each time that it was news."""
        out = subprocess.run([sys.executable, str(hard.REPO_ROOT / 'global/scripts/notice'), 'list', '--json'],
                             capture_output=True, text=True, timeout=30, env=dict(os.environ))
        self.assertEqual(0, out.returncode, out.stderr)
        return [f"{item['title']} {item['text']}" for item in json.loads(out.stdout) for _ in range(item['count'])]

    def tick(self):
        return self.mod.supervisors_notice()

    def told(self):
        return '\n'.join(' '.join(map(str, n)) for n in self.notes)

    def test_01_one_stopped_is_told_once_whoever_looks(self):
        self.start(supervisors=1)
        self.clock(hard.NOW + LATE)
        for _ in range(5):
            self.tick()
            event = self.event()
            self.mod.audit_notify(event, [self.mod.audit_supervisors(event)])
        self.assertEqual(1, len(self.notes), self.notes)
        self.assertIn('sup0', self.told())

    def test_02_nothing_wrong_nothing_said(self):
        self.start(supervisors=2, workers=1)
        self.wake(self.claim())
        self.clock(hard.NOW + 3 * HOUR)
        self.assertEqual([], self.tick())
        self.assertEqual([], self.notes)

    def test_03_a_second_supervisor_stopped_later_is_told_too(self):
        """sup0 waits past the half hour and he is told. Hours later sup1, which had come back, is cut again and stays stopped."""
        self.start(supervisors=2)
        self.say('sup1', hard.NOW + 30)
        self.clock(hard.NOW + LATE)
        self.tick()
        self.assertIn('sup0', self.told())
        self.assertNotIn('sup1', self.told())
        self.say('sup1', hard.NOW + 2000, limit=True)
        self.clock(hard.NOW + 3 * HOUR)
        self.assertIn('sup1', '\n'.join(self.tick()), 'the watchdog knows')
        self.assertIn('sup1', self.told(), 'and its owner never hears of it')

    def test_04_an_ordinary_cut_days_after_a_finished_switch_is_not_told_as_the_switch(self):
        self.start(supervisors=1)
        self.wake(self.claim())
        self.mod.save(self.mod.EVENT, dict(self.event(), done=True))
        self.clock(hard.NOW + 72 * HOUR)
        self.say('sup0', self.now - 6 * HOUR)
        self.say('sup0', self.now - 5 * HOUR, limit=True)
        self.tick()
        self.assertEqual([], self.notes, 'a switch closed three days ago is blamed for a cut of today')

    def test_05_eleven_stopped_are_all_named(self):
        self.start(supervisors=12)
        self.clock(hard.NOW + LATE)
        self.tick()
        missing = [n for n in range(12) if f'local_sup{n})' not in self.told()]
        self.assertEqual([], missing, 'not named to him')

    def test_06_a_refused_one_makes_no_notice(self):
        self.start(supervisors=1)
        ledger.record_decision('local_sup0', 'deny', at=self.now)
        self.claim()
        self.clock(hard.NOW + LATE)
        self.assertEqual([], self.tick())
        self.assertEqual([], self.notes)

    def listed(self, break_record):
        """Two supervisors; the record of the second in the new account is changed, and the switch makes its own list."""
        self.start(supervisors=2)
        folder = os.path.join(self.dirs['app'], 'b', 'o2')
        path = os.path.join(folder, 'local_sup1.json')
        os.makedirs(os.path.join(self.dirs['app'], 'a', 'o1'), exist_ok=True)
        with open(path) as fh:
            rec = json.load(fh)
        with open(os.path.join(self.dirs['app'], 'a', 'o1', 'local_sup1.json'), 'w') as fh:
            json.dump(rec, fh)      # the previous account knows it
        break_record(path, rec)
        self.mod.save(self.mod.EVENT, dict(self.event(), sessions=self.mod.stopped_sessions(folder)))
        self.say('sup0', hard.NOW + 30)
        self.clock(hard.NOW + LATE)
        lines = self.tick()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.mod.cmd_status(hard.argparse.Namespace(json=False))
            self.mod.cmd_audit(hard.argparse.Namespace(json=False, notify=False, event=None))
        return self.told() + '\n'.join(lines) + out.getvalue()

    def test_07_a_supervisor_without_a_record_in_the_new_account_is_named(self):
        for how in ('missing', 'damaged'):
            with self.subTest(how=how):
                self.rows, self.notes[:] = [], []
                self.clock(hard.NOW)
                text = self.listed(lambda path, rec: os.remove(path) if how == 'missing' else self.break_file(path, '{"half'))
                self.assertRegex(text, 'local_sup1|Title sup1', 'its project has no supervisor and nobody says it')

    def test_08_the_archived_owner_of_a_lock_never_released_is_named(self):
        text = self.listed(lambda path, rec: self.break_file(path, json.dumps(dict(rec, isArchived=True))))
        self.assertRegex(text, 'local_sup1|Title sup1', 'its project has no supervisor and nobody says it')

    def test_09_open_for_hours_it_stays_one_notice(self):
        self.start(supervisors=1)
        self.pct = 90
        for n in range(1, 40):
            self.clock(hard.NOW + n * 900)
            self.claim(f'c{n}')
            self.tick()
        self.assertEqual(1, len(self.notes), self.notes)
        self.assertFalse(self.event()['done'])

    def test_10_the_question_does_not_reach_him_without_any_supervisor(self):
        """Key off: every supervisor waits for his yes; status says why."""
        self.set_piece({'after_switch_supervisors': False})
        self.start(supervisors=2)
        self.claim()
        rows = self.mod.supervisors_stopped(self.event())
        self.assertEqual(2, len(rows))
        self.assertTrue(all(r['why'] for r in rows))

    def waves(self, workers=0, supervisors=6, windows=None, rounds=6):
        self.start(supervisors=supervisors, workers=workers)
        seen = []
        for n in range(rounds):
            self.clock(hard.NOW + n * 700)
            wave = [s for s in self.claim(f'c{n}') if 'sup' in s]
            self.wake(wave)
            seen.append(len(wave))
        return seen

    def test_11_waves_of_two_on_a_small_plan(self):
        self.assertEqual([2, 2, 2, 0, 0, 0], self.waves())

    def test_12_a_cheap_worker_is_not_a_supervisor_and_does_not_grow_the_wave(self):
        self.set_piece({'after_switch_supervisors': True, 'ask_from_tokens': 10 ** 9, 'ask_from_pct': 1000, 'burst_tokens': 10 ** 9})
        self.start(supervisors=3, workers=3)
        for n in range(4):
            self.clock(hard.NOW + n * 700)
            wave = self.claim(f'c{n}')
            self.assertLessEqual(len(wave), 2, wave)
            self.wake(wave)

    def watchdog(self):
        """The real watchdog of supervisor-lock, with its own notices (a stand-in command)."""
        out = subprocess.run([sys.executable, str(hard.REPO_ROOT / 'global/scripts/supervisor-lock'), 'watchdog', '--notify'],
                             capture_output=True, text=True, timeout=90, env=dict(
                                 os.environ, SUPERVISOR_WATCHDOG_CLOUD='0', SUPERVISOR_ACCOUNT_SWITCH=hard.SWITCH,
                                 CROSS_PROJECT_GATE_REVIVE=os.path.join(self.tmp, 'revive.json')))
        return out.stdout + out.stderr

    def test_17_one_stop_makes_one_notice(self):
        """One supervisor that waits since the switch: the watchdog runs three times."""
        log = self.notifier()
        self.start(supervisors=1)
        self.clock(hard.NOW + LATE)
        said = [self.watchdog() for _ in range(3)]
        notices = [n for n in self.notified(log) + self.shown() if 'sup0' in n]
        self.assertEqual(1, len(notices), (notices, said))

    def test_18_what_the_watchdog_says_of_an_archived_owner(self):
        log = self.notifier()
        self.listed(lambda path, rec: self.break_file(path, json.dumps(dict(rec, isArchived=True))))
        os.remove(os.path.join(self.dirs['sessions'], 'sup1.json'))     # archived: no process
        said = [self.watchdog() for _ in range(2)]      # on the real clock: the switch is long over
        notices = [n for n in [self.told()] + self.notified(log) + self.shown() if 'sup1' in n]
        self.assertEqual(1, len(notices), ('the look of the switch had told him already', notices, said))


class LargePlan(hard.AccountWorld):
    """A large plan, with and without the 5-hour window."""

    def run_waves(self, usage, supervisors=6, workers=0):
        self.accounts['new'] = (self.LARGE[0], usage)
        self.login('new')
        self.start(supervisors=supervisors, workers=workers)
        seen = []
        for n in range(5):
            self.clock(hard.NOW + n * 700)
            wave = [s for s in self.claim(f'c{n}') if 'sup' in s]
            self.wake(wave)
            seen.append(len(wave))
        return seen

    def test_13_two_per_wave_without_a_five_hour_window(self):
        self.assertEqual([2, 2, 2, 0, 0], self.run_waves({'five_hour': None, 'seven_day': {'utilization': 20}}))

    def test_14_two_per_wave_with_a_five_hour_window(self):
        self.assertEqual([2, 2, 2, 0, 0], self.run_waves({'five_hour': {'utilization': 3}, 'seven_day': {'utilization': 20}}))

    def test_15_no_wave_from_sixty(self):
        self.assertEqual([0] * 5, self.run_waves({'five_hour': {'utilization': 60}, 'seven_day': {'utilization': 20}}))

    def test_16_the_stop_of_sixty_is_of_the_five_hour_window_and_the_week_stops_only_when_spent(self):
        self.assertEqual([2, 2, 2, 0, 0], self.run_waves({'five_hour': None, 'seven_day': {'utilization': 97}}))

    def test_16b_a_spent_week_opens_no_wave(self):
        self.assertEqual([0] * 5, self.run_waves({'five_hour': None, 'seven_day': {'utilization': 100}}))


class RemoteTold(remote.RemoteBackTests):
    """The Remote Control that does not come back."""

    def age(self, seconds, **extra):
        event = dict(self.saved_event(), at=time.time() - seconds, claimed_at=time.time(), **extra)
        self.mod.save(self.mod.EVENT, event)
        return event

    def told(self):
        return '\n'.join(' '.join(map(str, n)) for n in self.notes)

    def test_r1_the_limit_of_sixty_minutes(self):
        self.scene(('a',), remote_had=['local_a'])
        self.age(59 * 60)
        self.mod.supervisors_notice()
        self.assertEqual([], self.notes)
        self.age(60 * 60 + 1)
        self.mod.supervisors_notice()
        self.mod.supervisors_notice()
        self.audit()
        self.assertEqual(1, len(self.notes), self.notes)

    def test_r2_one_lost_after_the_first_notice_is_told_too(self):
        self.scene(('a', 'b'), remote_had=['local_a', 'local_b'])
        self.on('a')
        self.age(2 * 3600)
        self.mod.supervisors_notice()
        self.assertIn('local_b', self.told())
        self.assertNotIn('local_a)', self.told())
        self.log.append(self.rc_off('local_a', ago=2))
        self.rc_log(*self.log)
        self.mod._APP_LINES.clear()
        self.mod.supervisors_notice()
        self.assertEqual('owed', self.status('local_a'))
        self.assertIn('local_a)', self.told(), 'its Remote Control went off and he never hears of it')

    def test_r3_the_one_asleep_by_order_is_not_in_the_notice(self):
        self.scene(('a', 'b'), remote_had=['local_a', 'local_b'])
        self.age(2 * 3600)
        with mock.patch.object(self.mod, 'kept_asleep', side_effect=lambda sid, cwd=None: sid == 'local_b'):
            self.mod.supervisors_notice()
        self.assertIn('local_a', self.told())
        self.assertNotIn('local_b', self.told(), 'the sleeping one is in the notice of what went wrong')

    def test_r4_all_back_nothing_said(self):
        self.scene(('a', 'b'), remote_had=['local_a', 'local_b'])
        self.on('a', 'b')
        self.age(2 * 3600)
        self.mod.supervisors_notice()
        self.audit()
        self.assertEqual([], self.notes)

    def test_r5_twelve_missing_are_all_named(self):
        names = [f's{n:02}' for n in range(12)]
        self.scene(names, remote_had=['local_' + n for n in names])
        self.age(2 * 3600)
        self.mod.supervisors_notice()
        self.assertEqual([], [n for n in names if f'local_{n})' not in self.told()], 'not named to him')

    def test_r6_a_supervisor_that_had_it_off_before_the_switch_is_on_after_it(self):
        """After a switch every open supervisor has Remote Control on. This one is open and has none."""
        self.scene(('a', 'sup'), remote_had=['local_a'])
        self.log = [self.rc_off('local_a')]
        self.rc_log(*self.log)
        self.mod._APP_LINES.clear()
        self.on('a')
        with mock.patch.object(self.mod, 'lock_owners', return_value={'local_sup'}):
            self.assertIsNotNone(self.status('local_sup'), 'no list, count or notice knows that it is off')

    def test_r7_back_off_while_the_account_had_no_usage(self):
        """The limit counts from the moment the account could answer."""
        self.scene(('a',), remote_had=['local_a'])
        self.age(3 * 3600, not_before=time.time() - 600)
        self.mod.supervisors_notice()
        self.assertEqual([], self.notes)


for _name in dir(remote.RemoteBackTests):
    if _name.startswith('test_') and _name not in vars(RemoteTold):
        setattr(RemoteTold, _name, None)


if __name__ == '__main__':
    import unittest
    unittest.main()
