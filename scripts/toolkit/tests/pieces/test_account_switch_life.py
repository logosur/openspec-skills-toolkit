"""How long a switch owes a wake to its supervisors: closed, cut again, or with no use in the account (change account-switch-wakes).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_life -v   (from the repository root)
"""
import argparse
import json
import os

from scripts.toolkit.tests.pieces.test_account_switch_hard_cases import BIG, HOUR, NOW, World, iso, ledger

MIN = 60


class ClosedTests(World):
    """A switch its claimant closed, and the limit of the new account afterwards."""

    def close(self, force=False):
        self.assertEqual(0, self.mod.cmd_done(argparse.Namespace(session='caller', force=force)))

    def cut(self, name, at):
        """The limit cuts it in the middle of its long work: waking it again is as expensive as the first time."""
        self.say(name, at, limit=True)
        with open(os.path.join(self.dirs['projects'], self.project('p-' + name).replace('/', '-').strip('-'), name + '.jsonl')) as fh:
            lines = [json.loads(line) for line in fh]
        for rec in lines:
            rec['message']['usage'] = {'input_tokens': 1, 'cache_read_input_tokens': BIG}
        with open(fh.name, 'w') as out:
            out.writelines(json.dumps(rec, separators=(',', ':')) + '\n' for rec in lines)
        os.utime(fh.name, (at, at))

    def woken_and_closed(self, count=2):
        self.start(supervisors=count)
        self.wake(self.claim())
        self.clock(self.now + 2 * MIN)
        self.close()

    def test_a_cut_late_in_its_life_is_kept_until_the_account_answers(self):
        self.woken_and_closed()
        for cli in ('sup0', 'sup1'):
            self.cut(cli, NOW + 5.5 * HOUR)
        self.pct = 100
        for n in range(1, 31):      # the watchdog looks every ten minutes until the window resets
            self.clock(NOW + 5.5 * HOUR + n * 10 * MIN)
            self.mod.supervisors_notice()
        self.pct = 5
        self.clock(NOW + 10.6 * HOUR)
        self.assertTrue(self.mod.rescue_due())
        self.wake(self.claim('later'))
        self.assertEqual({}, ledger.pending(), 'he was asked nothing')
        self.assertEqual([], self.mod.supervisors_stopped(self.event()))

    def test_six_cut_after_the_close_return_two_by_two(self):
        self.start(supervisors=6)
        for n in range(3):
            self.clock(NOW + n * 11 * MIN)
            self.wake(self.claim(f'c{n}'))
        self.assertEqual(0, self.mod.cmd_done(argparse.Namespace(session='c2', force=False)))
        for n in range(6):
            self.cut(f'sup{n}', self.now + 5 * MIN)
        sizes = []
        for n in range(3):
            self.clock(NOW + 5 * HOUR + n * 11 * MIN)
            wave = self.claim(f'again{n}')
            self.wake(wave)
            sizes.append(len(wave))
        self.assertEqual([2, 2, 2], sizes)
        self.assertEqual({}, ledger.pending())

    def test_while_it_is_closed_the_pass_is_only_promised(self):
        """Whoever asks before the switch is open again waits for its wave; nobody is granted and no question is opened."""
        self.woken_and_closed()
        self.cut('sup0', self.now + 5 * MIN)
        self.clock(self.now + 2 * HOUR)
        for switch in (None, 'sw1'):
            self.assertEqual(('WAIT', 'switch'), (self.gate('local_sup0', switch)['verdict'][:4], self.gate('local_sup0', switch)['rule']))
        self.assertEqual({}, ledger.pending())

    def test_a_cut_out_of_its_life_is_an_ordinary_one(self):
        self.woken_and_closed()
        self.say('sup0', NOW + 30 * HOUR)
        self.cut('sup0', NOW + 31 * HOUR)
        self.clock(NOW + 33 * HOUR)
        self.mod.supervisors_notice()
        self.assertTrue(self.event()['done'])
        self.gate('local_sup0', None)
        self.assertIn('local_sup0', ledger.pending())

    def test_one_closed_by_force_stays_closed_for_what_it_left(self):
        self.start(supervisors=2)
        self.wake(self.claim())
        self.cut('sup0', self.now + MIN)
        self.clock(self.now + 2 * MIN)
        self.close(force=True)
        self.clock(self.now + 10 * MIN)
        self.assertFalse(self.mod.catch_up())
        self.cut('sup1', self.now)
        self.clock(self.now + MIN)
        self.assertTrue(self.mod.catch_up(), 'this one was cut after it')
        self.assertEqual(['local_sup1'], [s['sessionId'] for s in self.event()['sessions'] if s.get('resume_deferred')])

    def test_one_asleep_by_order_or_with_the_pass_off_opens_nothing(self):
        self.woken_and_closed(1)
        self.cut('sup0', self.now + 5 * MIN)
        self.clock(self.now + 10 * MIN)
        self.set_piece({'after_switch_supervisors': False})
        self.assertFalse(self.mod.catch_up())
        self.set_piece({'after_switch_supervisors': True})
        self.mod.kept_asleep = lambda sid, cwd=None: True
        self.assertFalse(self.mod.catch_up())


class RecordTests(World):
    """A supervisor whose record in the app is late, damaged, archived or says no conversation."""

    def record(self, name, change):
        """Change the record of one that exists; None takes it away. Returns how it was."""
        path = os.path.join(self.dirs['app'], 'b', 'o2', f'local_{name}.json')
        with open(path) as fh:
            before = fh.read()
        if change is None:
            os.remove(path)
        else:
            with open(path, 'w') as fh:
                fh.write(change if isinstance(change, str) else json.dumps(dict(json.loads(before), **change)))
        return before

    def switched(self, change, supervisors=2):
        """The switch lists what it can read when sup1's record is `change`."""
        self.start(supervisors=supervisors)
        before = self.record('sup1', change)
        folder = os.path.join(self.dirs['app'], 'b', 'o2')
        self.mod.save(self.mod.EVENT, dict(self.event(), sessions=self.mod.stopped_sessions(folder)))
        self.assertEqual(['local_sup0'], [s['sessionId'] for s in self.event()['sessions']])
        return before

    def named(self):
        return {r['sessionId']: r['why'] for r in self.mod.supervisors_stopped(self.event())}

    def test_a_late_record_gets_its_supervisor_woken_in_the_open_switch(self):
        before = self.switched(None)
        self.assertEqual(['local_sup0'], self.claim())
        self.assertIn('no la tiene', self.named()['local_sup1'])
        self.record_back(before)
        self.assertEqual(['local_sup0', 'local_sup1'], self.mine())
        self.wake(['local_sup0', 'local_sup1'])
        self.assertEqual({}, self.named())

    def record_back(self, text):
        with open(os.path.join(self.dirs['app'], 'b', 'o2', 'local_sup1.json'), 'w') as fh:
            fh.write(text)

    def test_and_in_one_that_was_closed(self):
        for broken in (None, '{"half'):
            with self.subTest(broken=broken):
                self.rows = []
                before = self.switched(broken)
                self.wake(self.claim())
                self.assertEqual(0, self.mod.cmd_done(argparse.Namespace(session='caller', force=False)), 'nothing it can do')
                self.clock(self.now + 20 * MIN)
                self.assertFalse(self.mod.catch_up())
                self.record_back(before)
                self.assertTrue(self.mod.catch_up())
                self.assertTrue(self.mod.rescue_due())
                self.assertEqual(['local_sup1'], self.claim('later'))
                self.clock(NOW)

    def test_what_no_wake_can_reach_is_named_with_its_reason(self):
        for change, words in ((None, 'no la tiene'), ('{"half', 'dañado'), ({'cliSessionId': None}, 'a mano'),
                              ({'isArchived': True}, 'archivada')):
            with self.subTest(change=change):
                self.rows, self.notes[:] = [], []
                self.clock(NOW)
                self.switched(change)
                self.wake(self.claim())
                self.clock(NOW + 31 * MIN)
                lines = self.mod.supervisors_notice()
                self.assertEqual(1, len(lines), lines)
                self.assertIn(words, lines[0])
                self.assertIn(words, str(self.notes))

    def test_one_archived_after_its_wake_was_listed_is_named_until_its_lock_is_released(self):
        self.start(supervisors=2)
        self.record('sup1', {'isArchived': True})
        self.assertIn('archivada', self.named()['local_sup1'])
        os.remove(os.path.join(self.dirs['locks'], 'locks', 'p-sup1.json'))
        self.assertEqual(['local_sup0'], list(self.named()))

    def test_asleep_by_order_working_or_out_of_the_life_of_the_switch_is_not_missed(self):
        self.switched(None)
        self.mod.kept_asleep = lambda sid, cwd=None: sid == 'local_sup1'
        self.assertNotIn('local_sup1', self.named())
        self.mod.kept_asleep = lambda sid, cwd=None: False
        self.assertIn('local_sup1', self.named())
        self.clock(NOW + 15 * 24 * HOUR)
        self.assertNotIn('local_sup1', self.named())

    def test_a_supervisor_that_began_after_the_switch_is_not_listed(self):
        self.start(supervisors=1)
        self.session('new')
        self.say('new', NOW + 5)
        self.clock(NOW + 10)
        self.assertFalse(self.mod.catch_up())
        self.assertEqual(['local_sup0'], list(self.named()))


class SpentWeekTests(World):
    """The life of a switch does not run while the new account answers nobody."""

    def spent_until(self, hours):
        """The week of the new account is spent, and the task asks for the switch when it is not any more."""
        self.pct = 10
        reset = NOW + hours * HOUR
        normal = self.windows
        self.windows = lambda: dict(normal(), seven_day={
            'utilization': 100 if self.now < reset else 1, 'resets_at': iso(reset if self.now < reset else reset + 168 * HOUR)})
        self.start(supervisors=3)
        self.claim()
        self.assertEqual(reset, self.event()['not_before'])
        return reset

    def late_claim(self, forced):
        reset = self.spent_until(150)
        for n in range(2):
            self.clock(reset + 5 * HOUR + n * 11 * MIN)
            self.mod.claim(f'late{n}', 'bypassPermissions', force=forced)
            self.wake(self.sendable())
        self.assertEqual([], self.mod.supervisors_stopped(self.event()))
        self.assertEqual({}, ledger.pending())

    def test_the_task_hours_after_a_long_week_wakes_everybody_without_asking(self):
        self.late_claim(True)

    def test_and_so_does_any_other_session(self):
        self.late_claim(False)

    def test_nothing_goes_on_for_ever(self):
        reset = self.spent_until(150)
        self.clock(reset + 1)
        self.mod.claim('task', 'bypassPermissions', force=True)
        for days, over in ((6, False), (7.1, True)):      # a row still waits, a week after the account answers
            self.assertEqual(over, self.mod.switch_event.expired(self.event(), reset + days * 24 * HOUR, 6 * HOUR))
        late = dict(self.event(), back_at=NOW + 13 * 24 * HOUR)
        for days, over in ((13.5, False), (14, True)):
            self.assertEqual(over, self.mod.switch_event.expired(late, NOW + days * 24 * HOUR, 6 * HOUR))

    def test_a_limit_lifted_before_its_hour_counts_from_then(self):
        event = {'at': NOW, 'not_before': NOW + 90 * HOUR}
        self.mod.switch_event.lift(event, NOW + 10 * HOUR)
        self.assertEqual((None, NOW + 10 * HOUR), (event['not_before'], self.mod.switch_event.start(event)))


class NoticeTests(World):
    """What he is told of the supervisors: each stop once, with its reason, and none while the waves go on."""

    def told(self):
        return [n[1] for n in self.notes]

    def tick(self, minutes):
        self.clock(NOW + minutes * MIN)
        return self.mod.supervisors_notice()

    def test_waves_that_go_on_are_not_a_switch_that_is_held(self):
        self.start(supervisors=10)
        for n in range(5):
            self.clock(NOW + n * 11 * MIN)
            self.wake(self.claim(f'c{n}'))
            self.tick(n * 11 + 1)
        self.assertEqual([], self.notes)

    def test_and_half_an_hour_after_the_last_one_it_is(self):
        self.start(supervisors=6)
        self.wake(self.claim())
        self.tick(5)
        self.pct = 70
        self.claim('c')
        for minutes, count in ((29, 0), (32, 1), (50, 1), (300, 1)):
            self.tick(minutes)
            self.assertEqual(count, len(self.notes), minutes)
        self.assertEqual(1, self.told()[0].count('60 %'), 'the reason is said once for the four')
        for n in range(2, 6):
            self.assertIn(f'local_sup{n}', self.told()[0])

    def test_the_same_supervisor_stopped_again_is_told_again(self):
        self.start(supervisors=1)
        self.tick(31)
        self.wake(self.claim())
        self.tick(40)
        self.say('sup0', NOW + 60 * MIN, limit=True)
        self.tick(70)
        self.assertEqual(1, len(self.notes), 'not half an hour yet')
        for minutes in (91, 101, 200):
            self.tick(minutes)
        self.assertEqual(2, len(self.notes))

    def test_a_limit_he_was_told_of_with_its_hour_is_not_told_again_until_it_is_over(self):
        self.pct = 100
        self.start(supervisors=2)
        self.mod.schedule_after_reset = self.mod.schedule_early_check = lambda *a: None
        self.mod.note_limit('sw1', {'until': NOW + 4 * HOUR, 'what': 'five_hour'})
        self.tick(120)
        self.assertEqual([], self.notes)
        self.tick(4 * 60 + 31)
        self.assertEqual(1, len(self.notes))

    def test_a_limit_nobody_told_him_of_is(self):
        self.pct = 100
        self.start(supervisors=2)
        self.claim()
        self.tick(31)
        self.assertEqual(1, len(self.notes))
        self.assertIn('no tiene uso', self.told()[0])

    def test_the_last_resort_and_the_audit_do_not_repeat_the_same_stop(self):
        self.start(supervisors=2)
        self.tick(31)
        self.mod.last_resort(self.event())
        self.mod.audit_notify(self.event(), [self.mod.audit_supervisors(self.event()), self.mod.audit_resumed(dict(self.event(), done=True))])
        self.assertEqual(1, len(self.notes), self.notes)

    def test_neither_does_the_half_hour_after_the_last_resort(self):
        self.start(supervisors=2, workers=1)
        self.clock(NOW + 20 * MIN)
        self.mod.last_resort(self.event())
        self.tick(40)
        self.assertEqual(1, len(self.notes), self.notes)
        self.assertIn('3 sesiones', self.told()[0])

    def test_what_was_told_as_it_was_kept_before_is_understood(self):
        self.start(supervisors=1)
        self.mod.save(self.mod.EVENT, dict(self.event(), audit_notified={'sw1': ['sidebar']}))
        self.tick(31)
        self.assertEqual({'sidebar', 'supervisors:local_sup0'}, set(self.event()['audit_notified']['sw1']))


class StopTests(World):
    """No new wave from 60 % of the 5-hour window: for whoever asks, and until the last session of the switch is back."""

    def test_the_revive_task_keeps_the_stop_until_the_waves_are_over(self):
        self.start(supervisors=4)
        self.wake(self.claim())
        for minutes in (5, 45, 200):
            self.clock(NOW + minutes * MIN)
            for pct, cap in ((70, 0), (60, 0), (10, 2 if minutes < 30 else None)):
                with self.subTest(minutes=minutes, pct=pct):
                    self.pct = pct
                    self.assertEqual(cap, self.mod.revive_admission_cap()[0])
        self.clock(NOW + 210 * MIN)
        self.wake(self.claim('last'))
        self.mod.cmd_done(argparse.Namespace(session='last', force=False))
        self.clock(NOW + 220 * MIN)
        self.pct = 70
        self.assertEqual((None, None), self.mod.revive_admission_cap(), 'the waves are over')

    def test_it_waits_too_while_the_use_cannot_be_read(self):
        self.pct = None
        self.start(supervisors=4)
        self.claim()
        self.clock(NOW + 5 * MIN)
        self.assertEqual(0, self.mod.revive_admission_cap()[0])

    def test_a_cheap_supervisor_waits_for_its_wave_whoever_asks(self):
        self.start(supervisors=3)
        for n in range(3):
            self.seed_stopped(f'sup{n}', 3000, model='claude-opus-5-5', cwd=self.project(f'p-sup{n}'))
        self.assertEqual(['local_sup0', 'local_sup1'], self.claim())
        self.assertEqual('switch', self.gate('local_sup2', None)['rule'])
        self.assertEqual('switch', self.gate('local_sup0', None)['rule'], 'another sender has no place in the wave')
        self.assertIn(self.gate('local_sup0')['verdict'], ledger.GRANTED)
        self.assertEqual({}, ledger.pending())

    def test_the_use_is_looked_at_again_when_a_cheap_work_session_is_sent(self):
        self.start(workers=2)
        for n in range(2):
            self.seed_stopped(f'work{n}', 3000, model='claude-opus-5-5', cwd=self.project(f'p-work{n}'))
        self.assertEqual(2, len(self.claim()))
        self.assertIn(self.gate('local_work0')['verdict'], ledger.GRANTED)
        self.pct = 85
        self.assertEqual('switch', self.gate('local_work1')['rule'])
        self.assertIn(self.gate('local_work1', None)['verdict'], ledger.GRANTED, 'only the sends of the switch are its waves')
        self.assertEqual({}, ledger.pending())


if __name__ == '__main__':
    import unittest
    unittest.main()
