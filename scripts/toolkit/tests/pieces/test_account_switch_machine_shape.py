"""The wakes of a switch on a machine set up like one in real use (change account-switch-wakes): the list of small plans names
`max`, the plan has no 5-hour window, the resume approval is on and every conversation is above the limit of a long thread.

Every other test of the switch runs with the defaults of the repository, and the faults that left everybody asleep were only
visible with these settings. The classes below run those same tests again under them.
"""
import contextlib
import io
import json
from unittest import mock

from scripts.toolkit.tests.pieces import test_account_switch_hard_cases as hard
from scripts.toolkit.tests.pieces import test_account_switch_whole_waves as whole
from scripts.toolkit.tests.pieces.test_account_switch_hard_cases import HOUR, NOW, ledger


class MachineShape:
    """Mixin in front of a test class of the switch. `FRESH`: the limit of a long thread (`fresh_context_tokens`), 0 is off."""

    FRESH = 0
    PLANS = ['pro', 'max']

    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(self.mod.RESUME_ADMISSION, {'low_cap_plans': self.PLANS})
        patch.start()
        self.addCleanup(patch.stop)
        if self.ACCOUNT:
            for name, value in (('cli_profile', lambda *a, **k: ({'uuid': 'o2', 'organization_type': 'claude_max'}, 'x')),
                                # the plan's answer names the window and leaves it empty; the ledger's reading has no row for it
                                ('usage', lambda *a, **k: {'five_hour': None, **self.windows()} if self.windows() else None)):
                patch = mock.patch.object(self.mod, name, side_effect=value)
                patch.start()
                self.addCleanup(patch.stop)

    def set_piece(self, values):
        super().set_piece({'fresh_context_tokens': self.FRESH, **values})

    def windows(self):
        """The week instead of the five hours: what the test fills is the only window there is."""
        if not self.ACCOUNT:
            return super().windows()
        return {} if self.pct is None else {'seven_day': {'utilization': self.pct}}


class PassOnThatMachine(MachineShape, hard.PassTests):
    pass


class WavesOnThatMachine(MachineShape, hard.WaveTests):
    def test_the_stop_applies_at_the_moment_of_sending(self):
        """The stop below 100 % is of the 5-hour window alone: a week at 85 % stops nothing, a spent one stops the send."""
        self.start(supervisors=4)
        wave = self.claim()
        self.assertEqual(2, len(wave))
        for week, verdict in ((85, ledger.GRANT), (100, ledger.WAIT)):
            self.pct = week
            self.assertEqual({verdict}, {self.gate(sid)['verdict'] for sid in wave}, week)
        self.assertEqual({}, ledger.pending(), 'it waits for its wave, not for him')
        self.assertEqual([], self.mine())
        self.pct = 10
        self.clock(NOW + 700)
        self.assertEqual(2, len(self.mine()))


class RefusalOnThatMachine(MachineShape, hard.RefusalTests):
    pass


class WholeWavesOnThatMachine(MachineShape, whole.WholeWavesTests):
    LISTS = (['pro', 'max'],)


class PassWithTheLimitOfALongThread(PassOnThatMachine):
    FRESH = 200000


class WavesWithTheLimitOfALongThread(WavesOnThatMachine):
    FRESH = 200000

    def test_two_that_never_get_their_notice_do_not_hold_the_places_of_the_others(self):
        """With the limit on, no automatic message reopens a long conversation: only the supervisors of the switch are let
        through. The others take no place and are named with what holds them."""
        self.start(supervisors=3, workers=2)
        for n in range(8):
            self.clock(NOW + n * 700)
            sent = self.claim(f'claimer-{n}') or self.mine(f'claimer-{n}')
            self.assertFalse([s for s in sent if 'work' in s])
            if 'local_sup2' in sent:
                self.wake(['local_sup2'])
        why = {s['sessionId']: s.get('resume_why') for s in self.event()['sessions']}
        self.assertEqual({'aprobación'}, {why['local_work0'], why['local_work1']})
        self.assertEqual({'local_sup0', 'local_sup1'}, {r['sessionId'] for r in self.mod.supervisors_stopped(self.event())})


class RefusalWithTheLimitOfALongThread(RefusalOnThatMachine):
    FRESH = 200000


class WholeWavesWithTheLimitOfALongThread(WholeWavesOnThatMachine):
    FRESH = 200000


class EverySupervisorTests(MachineShape, whole.Followed):
    """What the owner asks of a switch: every project with a supervisor has it working again, or named with what holds it."""

    SIZES = (200032, 210000, 228000, 240000, 255000, 265561, 285000)

    def supervise(self):
        """One supervisor per size, the last one dead for days before the switch."""
        for n, size in enumerate(self.SIZES):
            with mock.patch.object(hard, 'BIG', size):
                self.session(f'sup{n}')
        path = f"{self.dirs['locks']}/locks/p-sup{len(self.SIZES) - 1}.json"
        with open(path) as fh:
            lock = json.load(fh)
        with open(path, 'w') as fh:
            json.dump(dict(lock, heartbeat=hard.iso(NOW - 5 * 24 * HOUR)), fh)
        self.start()

    def told(self, command):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(self.mod, 'read_storage', lambda: None):
            command(hard.argparse.Namespace(json=False, notify=False, event=None, session='task', force=False))
        return out.getvalue()

    def each_shape(self, check):
        """`check` with the limit of a long thread off and on, and with and without a 5-hour window."""
        for fresh in (0, 200000):
            for five in (None, 10):
                with self.subTest(fresh_context_tokens=fresh, five_hour=five):
                    self.FRESH = fresh
                    self.again()
                    self.use(five=five)
                    self.supervise()
                    check()

    def test_every_supervisor_of_every_project_is_sent_its_wake_without_a_question(self):
        def check():
            self.assertEqual('none', self.follow())
            self.assertEqual({f'local_sup{n}' for n in range(len(self.SIZES))}, set(self.woken))
            self.assertEqual({}, ledger.pending(), 'he was asked nothing')
            self.assertEqual([], self.mod.supervisors_stopped(self.event()))
        self.each_shape(check)

    def test_one_that_is_not_sent_is_named_with_its_reason(self):
        def check():
            ledger.record_decision('local_sup3', 'deny', at=NOW - 300)
            self.follow()
            self.assertEqual(len(self.SIZES) - 1, len(self.woken))
            (left,) = self.mod.supervisors_stopped(self.event())
            self.assertEqual(('local_sup3', 'la rechazó él'), (left['sessionId'], left['why']))
            for command in (self.mod.cmd_status, self.mod.cmd_audit):
                self.assertIn('Title sup3', self.told(command))
        self.each_shape(check)

    def test_the_switch_does_not_close_while_a_supervisor_has_not_been_sent(self):
        for key in (True, False):
            for state in ('can go now', 'waits for its wave'):
                with self.subTest(after_switch_supervisors=key, state=state):
                    self.again()
                    self.set_piece({'after_switch_supervisors': key})
                    self.use(five=10)
                    count = 2 if state == 'can go now' else 3
                    self.start(supervisors=count)
                    self.mod.claim('scheduled-task:task', 'bypassPermissions', force=True)
                    if not key:      # his yes arrives when the list was already read
                        for n in range(count):
                            ledger.record_decision(f'local_sup{n}', 'approve', at=self.now, estimate={'tokens': hard.BIG})
                    sent = self.mine('task')
                    self.assertEqual(2, len(sent))
                    if state != 'can go now':
                        self.wake(sent)
                    said = self.told(self.mod.cmd_done)
                    self.assertFalse(self.event()['done'], said)
                    self.assertIn('Title sup', said)
        self.clock(NOW + 11 * whole.MIN)
        self.wake(self.mine('task'))
        self.told(self.mod.cmd_done)
        self.assertTrue(self.event()['done'])

    def test_one_he_refused_does_not_keep_it_open(self):
        self.use()
        self.start(supervisors=1)
        ledger.record_decision('local_sup0', 'deny', at=NOW - 300)
        self.mod.claim('scheduled-task:task', 'bypassPermissions', force=True)
        self.told(self.mod.cmd_done)
        self.assertTrue(self.event()['done'])

    def test_while_the_key_is_off_status_and_audit_say_that_his_order_is_not_in_force(self):
        self.use()
        self.start(supervisors=1)
        for piece, said in (({'after_switch_supervisors': False}, True), ({}, True), ({'after_switch_supervisors': True}, False),
                            ({'enabled': False}, False)):
            self.set_piece(piece)
            for command in (self.mod.cmd_status, self.mod.cmd_audit):
                with self.subTest(piece=piece, command=command.__name__):
                    lines = [x for x in self.told(command).splitlines() if 'after_switch_supervisors' in x]
                    self.assertEqual(1 if said else 0, len(lines))
        self.assertFalse(self.mod._toolkit_config('resume-approval', {'enabled': False, 'after_switch_supervisors': False})[
            'after_switch_supervisors'], 'the public default stays off')
