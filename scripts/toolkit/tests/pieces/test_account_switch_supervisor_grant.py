"""The optional pass of the supervisors after an account switch (change account-switch-wakes, item F).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_supervisor_grant -v   (from the repository root)
"""
import json
import os
import subprocess
import sys

from scripts.toolkit.tests.pieces.test_resume_approval import HOUR, NOW, SCRIPT, Harness, iso, ledger

BIG = 300000


class GrantTests(Harness):
    def setUp(self):
        super().setUp()
        self.set_piece({'after_switch_supervisors': True, 'fresh_context_tokens': 200000})
        self.sup = self.seed_stopped('sup', BIG)
        self.work = self.seed_stopped('work', BIG)
        self.lock('p', self.sup)
        self.event()

    def lock(self, key, owner):
        os.makedirs(os.path.join(self.dirs['locks'], 'locks'), exist_ok=True)
        with open(os.path.join(self.dirs['locks'], 'locks', key + '.json'), 'w') as fh:
            json.dump({'key': key, 'session_id': owner, 'heartbeat': '2026-12-01T00:00:00Z'}, fh)

    def event(self, **more):
        rows = [{'sessionId': s, 'cliSessionId': s.replace('local_', ''), 'kind': 'hard'} for s in (self.sup, self.work)]
        data = dict({'id': 'sw1', 'at': NOW - 60, 'done': False, 'sessions': rows,
                     'admission': {'admitted': [self.sup, self.work]}}, **more)
        with open(os.path.join(self.dirs['acct'], 'event.json'), 'w') as fh:
            json.dump(data, fh)

    def ask(self, target=None, switch='sw1', source='account-switch', peek=False, at=NOW):
        target = target or self.sup
        return ledger.admit(source, [target], now=at, peek=peek, switch=switch)['results'][0]

    def test_a_supervisor_goes_without_the_approval_and_the_cost_is_logged(self):
        row = self.ask()
        self.assertEqual(ledger.GRANT, row['verdict'])
        logged = ledger.log_rows()[-1]
        self.assertEqual(('sw1', BIG, 'after an account switch'), (logged['switch'], logged['tokens'], logged['reason']))
        self.assertEqual({}, ledger.pending())

    def test_it_is_over_once_the_supervisor_works(self):
        self.assertEqual(ledger.GRANT, self.ask(peek=True)['verdict'])
        self.assertEqual(ledger.GRANT, self.ask()['verdict'])
        self.transcript('sup', [{'type': 'assistant', 'timestamp': iso(NOW + 1), 'message': {
            'model': 'claude-opus-5-5', 'usage': {}}}], mtime=NOW + 1)
        self.assertEqual(ledger.WAIT, self.ask(at=NOW + 2 * HOUR)['verdict'])
        self.assertIn(self.sup, ledger.pending())
        self.event(id='sw2', at=NOW + 2 * HOUR)
        self.assertEqual(ledger.GRANT, self.ask(switch='sw2', at=NOW + 2 * HOUR + 60)['verdict'])

    def test_every_other_long_session_keeps_asking(self):
        self.assertEqual(ledger.WAIT, self.ask(self.work)['verdict'])
        self.assertIn(self.work, ledger.pending())

    def test_off_by_default(self):
        self.set_piece({'fresh_context_tokens': 200000})
        self.assertEqual(ledger.WAIT, self.ask()['verdict'])

    def test_only_for_the_live_switch_that_lists_it(self):
        for change in ({'id': 'other'}, {'done': True}, {'at': NOW - 7 * HOUR}, {'sessions': []}, {'at': 'x'},
                       {'sessions': None}):
            with self.subTest(change=change):
                self.event(**change)
                self.assertEqual(ledger.WAIT, self.ask()['verdict'])
        with open(os.path.join(self.dirs['acct'], 'event.json'), 'w') as fh:
            fh.write('{')
        self.assertEqual(ledger.WAIT, self.ask()['verdict'])

    def test_a_send_outside_its_wave_does_not_get_it(self):
        self.event(admission={'admitted': []})
        self.assertEqual(ledger.GRANT, self.ask(peek=True)['verdict'])   # the admission asks before it gives the place
        self.assertEqual(ledger.WAIT, self.ask()['verdict'])
        self.assertEqual({}, ledger.pending())

    def test_his_no_wins(self):
        ledger.record_decision(self.sup, 'deny', at=NOW - 1)
        self.assertEqual(ledger.DENIED, self.ask()['verdict'])

    def test_another_waker_leaves_it_to_the_switch_and_asks_nobody(self):
        row = self.ask(source='revive', switch=None)
        self.assertEqual((ledger.WAIT, 'switch'), (row['verdict'], row['rule']))
        self.assertEqual({}, ledger.pending())
        self.event(done=True)
        self.assertEqual(ledger.WAIT, self.ask(source='revive', switch=None)['verdict'])
        self.assertIn(self.sup, ledger.pending())

    def test_never_when_it_would_bill_extra_usage(self):
        os.environ['SUPERVISOR_ACCOUNT_SWITCH'] = self.fake_account_switch('org-seed', usage={
            'five_hour': {'utilization': 10}, 'seven_day': {'utilization': 97},
            'extra_usage': {'is_enabled': True, 'used_credits': 0, 'monthly_limit': 4000}})
        self.assertEqual(ledger.WAIT, self.ask()['verdict'])
        self.assertIn(self.sup, ledger.pending())

    def test_the_command_takes_the_switch(self):
        out = subprocess.run([sys.executable, SCRIPT, 'admit', '--source', 'gate', '--switch', 'sw1', '--json', '--target',
                              self.sup], capture_output=True, text=True, timeout=120)
        self.assertEqual(ledger.GRANT, json.loads(out.stdout)['results'][0]['verdict'], out.stderr)
