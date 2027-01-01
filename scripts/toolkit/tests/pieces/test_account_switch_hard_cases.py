"""What an independent review broke in the wakes of an account switch (change account-switch-wakes): the real admission and the
real approval, with sessions cut again, claimants that die before sending, damaged records and an ordinary cut days later.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_hard_cases -v   (from the repository root)
"""
import argparse
import contextlib
import glob
import importlib.machinery
import importlib.util
import io
import json
import os
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces._no_units import no_units
from scripts.toolkit.tests.pieces.test_resume_approval import SCRIPT as APPROVAL, iso
from scripts.toolkit.tests.pieces.test_resume_approval_batch import BatchHarness, HOUR, NOW, ledger

SWITCH = str(REPO_ROOT / 'global' / 'scripts' / 'account-switch')
GATE = str(REPO_ROOT / 'global' / 'hooks' / 'cross-project-message-gate')
BIG = 300000
DAMAGES = ('{"half', '', 'null', '[]', '"x"', None)     # None: the file is gone


class World(BatchHarness):
    """Only the plan, the usage, the clock and the notices are stand-ins."""

    ACCOUNT = True      # False: the plan and the usage come from the credentials file, see StaleAccountTests

    def setUp(self):
        super().setUp()
        no_units(self)
        self.now, self.pct, self.notes, self.rows = NOW, 0, [], []
        env = mock.patch.dict(os.environ, {
            'ACCOUNT_SWITCH_APP_SESSIONS': self.dirs['app'], 'ACCOUNT_SWITCH_PROJECTS': self.dirs['projects'],
            'SUPERVISOR_RESUME_APPROVAL': APPROVAL, 'ACCOUNT_SWITCH_HEAVY_JOB': '/nonexistent'})
        env.start()
        self.addCleanup(env.stop)
        self.set_piece({'after_switch_supervisors': True})
        loader = importlib.machinery.SourceFileLoader('account_switch_hard', SWITCH)
        self.mod = importlib.util.module_from_spec(importlib.util.spec_from_loader('account_switch_hard', loader))
        loader.exec_module(self.mod)
        for where, name, value in (
                (self.mod, 'now', lambda: self.now),
                *(((self.mod, 'cli_profile', lambda *a, **k: ({'uuid': 'o2', 'organization_type': 'claude_pro'}, 'x')),
                   (self.mod, 'usage', lambda *a, **k: self.windows() or None)) if self.ACCOUNT else ()),
                (self.mod, 'wake_budget', lambda ids, source='': None),
                (self.mod, 'notify', lambda *a, **k: self.notes.append(a)),
                (self.mod, 'schedule_late_audit', lambda *a: None),
                (ledger.calibration, 'current_account', lambda: ('acct', self.windows(), None))):
            patch = mock.patch.object(where, name, side_effect=value)
            patch.start()
            self.addCleanup(patch.stop)
        os.makedirs(os.path.join(self.dirs['locks'], 'locks'), exist_ok=True)

    def windows(self):
        return {} if self.pct is None else {'five_hour': {'utilization': self.pct}}

    def clock(self, at):
        self.now = at
        os.environ['RESUME_APPROVAL_NOW'] = str(at)
        self.mod._TAILS.clear()

    def say(self, cli, at, limit=False):
        """One answer in the session's transcript, or the limit's refusal."""
        rec = {'type': 'assistant', 'timestamp': iso(at), 'message': {'model': 'claude-opus-5-5', 'usage': {}, 'content': [
            {'type': 'text', 'text': "You've hit your session limit" if limit else 'ok'}]}}
        if limit:
            rec.update(isApiErrorMessage=True, error='rate_limit')
        path = os.path.join(self.dirs['projects'], self.project('p-' + cli).replace('/', '-').strip('-'), cli + '.jsonl')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'a') as fh:
            fh.write(json.dumps(rec, separators=(',', ':')) + '\n')
        os.utime(path, (at, at))
        self.mod._TAILS.clear()

    def session(self, cli, supervisor=True):
        cwd = self.project('p-' + cli)
        self.seed_stopped(cli, BIG, model='claude-opus-5-5', cwd=cwd)
        self.say(cli, NOW - 600, limit=True)
        folder = os.path.join(self.dirs['app'], 'b', 'o2')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, f'local_{cli}.json'), 'w') as fh:
            json.dump({'sessionId': 'local_' + cli, 'cliSessionId': cli, 'title': 'Title ' + cli, 'cwd': cwd,
                       'isArchived': False, 'lastActivityAt': (NOW - 600) * 1000}, fh)
        if supervisor:
            with open(os.path.join(self.dirs['locks'], 'locks', f'p-{cli}.json'), 'w') as fh:
                json.dump({'key': 'p-' + cli, 'project': 'p-' + cli, 'session_id': 'local_' + cli,
                           'heartbeat': iso(NOW - 17 * HOUR)}, fh)
        self.rows.append({'sessionId': 'local_' + cli, 'cliSessionId': cli, 'title': 'Title ' + cli, 'kind': 'hard', 'cwd': cwd})

    def start(self, supervisors=0, workers=0):
        for i in range(supervisors):
            self.session(f'sup{i}')
        for i in range(workers):
            self.session(f'work{i}', supervisor=False)
        self.mod.save(self.mod.EVENT, {
            'id': 'sw1', 'at': NOW - 60, 'from': ['a', 'o1'], 'to': ['b', 'o2'], 'claimed_by': None, 'claimed_at': None,
            'done': False, 'sessions': self.rows, 'admission': {}})

    def event(self):
        with open(self.mod.EVENT) as fh:
            return json.load(fh)

    def claim(self, sid='caller'):
        self.mod.claim(sid, 'bypassPermissions')
        return self.sendable()

    def mine(self, sid='caller'):
        with contextlib.redirect_stdout(io.StringIO()):
            self.mod.cmd_mine(argparse.Namespace(session=sid, force=False, wait=0))
        return self.sendable()

    def sendable(self):
        event = self.event()
        return [r['sessionId'] for r in event['sessions'] if r.get('kind') != 'remote' and not r.get('resume_deferred')
                and not self.mod.settled(r, event['at'])]

    def gate(self, sid, switch='sw1'):
        """What the message gate asks when the notice is about to be sent."""
        return ledger.admit('gate', [sid], text='t', now=self.now, switch=switch)['results'][0]

    def wake(self, sids):
        """Send to each and let it work."""
        for sid in sids:
            self.assertIn(self.gate(sid)['verdict'], ledger.GRANTED, sid)
            self.say(sid.removeprefix('local_'), self.now + 1)

    def store(self, name):
        return os.path.join(self.dirs['piece'], name)

    def break_file(self, path, how):
        if how is None:
            os.remove(path)
        else:
            with open(path, 'w') as fh:
                fh.write(how)


class PassTests(World):
    def test_a_supervisor_cut_again_goes_in_a_later_wave_without_asking(self):
        self.start(supervisors=3)
        self.wake(self.claim())
        for cli in ('sup0', 'sup1'):
            self.say(cli, NOW + 1400, limit=True)
        for hours in (5.5, 6, 7):
            self.clock(NOW + hours * HOUR)
            wave = self.claim(f'claimer-{hours}')
            self.assertLessEqual(len(wave), 2)
            self.wake(wave)
        self.assertEqual([], self.mod.supervisors_stopped(self.event()))
        self.assertEqual({}, ledger.pending(), 'he was asked nothing')

    def test_ten_supervisors_cut_by_a_full_window_all_come_back_in_waves_of_two(self):
        """The real thing: every session a wave woke was cut again minutes later because the 5-hour window filled."""
        self.start(supervisors=10)
        woken, hours = [], 0
        for n in range(12):
            hours += 0.25
            self.clock(NOW + hours * HOUR)
            wave = self.claim(f'claimer-{n}')
            self.assertLessEqual(len(wave), 2)
            self.wake(wave)
            woken += wave
            if n == 1:                      # four are working when it fills: all cut, and five hours without a wave
                for sid in woken:
                    self.say(sid.removeprefix('local_'), self.now + 60, limit=True)
                self.pct, hours = 100, hours + 4
                self.clock(NOW + hours * HOUR)
                self.assertEqual([], self.claim('full'))
                self.pct, hours = 10, hours + 1
        self.assertEqual(14, len(woken), woken)
        self.assertEqual([], self.mod.supervisors_stopped(self.event()))
        self.assertEqual({}, ledger.pending())

    def test_the_passes_of_one_switch_run_out_and_he_is_told_by_name(self):
        log = self.notifier()
        self.start(supervisors=1)
        for n in range(3):
            self.clock(NOW + n * 5 * HOUR)
            self.wake(self.claim(f'claimer-{n}') or self.mine(f'claimer-{n}'))
            self.say('sup0', self.now + 600, limit=True)
            self.pct = 100      # the task looks again while the window is full
            self.clock(self.now + 1800)
            self.assertEqual([], self.claim(f'between-{n}'))
            self.pct = 0
        self.clock(NOW + 15 * HOUR)
        self.assertEqual([], self.claim('last'))
        self.assertEqual(ledger.WAIT, self.gate('local_sup0')['verdict'])
        self.gate('local_sup0')
        self.assertIn('local_sup0', ledger.pending(), 'now he is asked')
        self.assertEqual(1, len([n for n in self.notified(log) if 'sup0' in n and '3 veces' in n]), self.notified(log))

    def test_a_send_that_failed_uses_nothing(self):
        self.start(supervisors=1)
        self.claim()
        for n in range(5):
            self.clock(NOW + 90 * n)
            self.assertEqual(ledger.GRANT, self.gate('local_sup0')['verdict'], n)
        self.say('sup0', self.now + 1)
        self.clock(self.now + 2 * HOUR)
        self.assertEqual(ledger.WAIT, self.gate('local_sup0')['verdict'], 'it worked: it is back')

    def test_an_ordinary_cut_days_later_is_not_the_switch(self):
        self.start(supervisors=1, workers=1)
        self.claim()
        self.say('sup0', NOW + 30)
        self.clock(NOW + 72 * HOUR)
        self.say('sup0', self.now - 6 * HOUR)
        self.say('sup0', self.now - 5 * HOUR, limit=True)
        self.claim('later')
        self.assertEqual(ledger.WAIT, self.gate('local_sup0')['verdict'])
        self.assertIn('local_sup0', ledger.pending())

    def test_a_cut_the_same_day_after_working_for_hours_is_not_the_switch(self):
        self.start(supervisors=1, workers=1)
        self.wake(['local_sup0'] if 'local_sup0' in self.claim() else [])
        self.say('sup0', NOW + 9 * HOUR)
        self.say('sup0', NOW + 10 * HOUR, limit=True)
        self.clock(NOW + 15 * HOUR)
        self.claim('later')
        self.assertEqual(ledger.WAIT, self.gate('local_sup0')['verdict'])

    def test_one_that_never_woke_keeps_the_pass_through_several_resets_and_not_for_ever(self):
        self.start(supervisors=1, workers=1)
        self.pct = 90
        self.claim()
        self.pct = 10
        for hours, verdict in ((30, ledger.GRANT), (49, ledger.WAIT)):
            self.clock(NOW + hours * HOUR)
            self.claim(f'claimer-{hours}')
            self.assertEqual(verdict, self.gate('local_sup0')['verdict'], hours)


class WaveTests(World):
    def test_claimants_that_die_do_not_pile_up_waves(self):
        self.start(supervisors=8)
        seen = []
        for n in range(4):
            self.clock(NOW + n * 1000)
            wave = self.claim(f'claimer-{n}')
            self.assertEqual(2, len(wave), (n, wave))
            seen += wave
        self.assertEqual(8, len(set(seen)), 'each new wave is for the ones that have not had a place')

    def test_the_stop_applies_at_the_moment_of_sending(self):
        self.start(supervisors=4)
        wave = self.claim()
        self.pct = 85
        self.assertEqual({ledger.WAIT}, {self.gate(sid)['verdict'] for sid in wave})
        self.assertEqual({}, ledger.pending(), 'it waits for its wave, not for him')
        self.assertEqual([], self.mine())
        self.pct = 10
        self.clock(NOW + 700)
        self.assertEqual(2, len(self.mine()))

    def test_a_use_that_cannot_be_read_opens_no_wave_and_says_so(self):
        self.start(supervisors=2)
        self.pct = None
        self.assertEqual([], self.claim())
        self.assertIn('no se puede leer el uso', self.mod.supervisors_stopped(self.event())[0]['why'])
        self.pct = 59
        wave = self.mine()
        self.assertEqual(2, len(wave))
        self.pct = None
        self.assertEqual(ledger.WAIT, self.gate(wave[0])['verdict'])

    def test_two_that_never_get_their_notice_do_not_hold_the_places_of_the_others(self):
        self.start(supervisors=2, workers=3)
        self.set_piece({'after_switch_supervisors': True, 'ask_from_tokens': 10 ** 9, 'ask_from_pct': 1000, 'burst_tokens': 10 ** 9})
        self.claim()
        for n in range(1, 12):
            self.clock(NOW + n * 700)
            for sid in self.claim(f'claimer-{n}') or self.mine(f'claimer-{n}'):
                if 'work' in sid:
                    self.say(sid.removeprefix('local_'), self.now + 1)
        self.assertEqual({'local_sup0', 'local_sup1'}, {r['sessionId'] for r in self.event()['sessions']
                                                        if not self.mod.settled(r, NOW - 60)})


class AccountWorld(World):
    """The app changes account before the CLI's credentials do: what they answer until then is the previous account's."""

    ACCOUNT = False
    OLD = ({'uuid': 'o1', 'organization_type': 'claude_pro'}, {'five_hour': {'utilization': 100}, 'seven_day': {'utilization': 40}})
    LARGE = ({'uuid': 'o2', 'organization_type': 'claude_max'}, {'five_hour': None, 'seven_day': {'utilization': 20}})

    def setUp(self):
        super().setUp()
        self.credentials = self.mod.CLI_CREDENTIALS = os.path.join(self.tmp, 'credentials.json')
        self.accounts, self.asked, self.arrive_at = {'old': self.OLD, 'new': self.LARGE}, [], None
        self.login('old')
        for name, value in (('http_json', self.answer), ('pause', self.pause)):
            patch = mock.patch.object(self.mod, name, side_effect=value)
            patch.start()
            self.addCleanup(patch.stop)

    def login(self, token):
        with open(self.credentials, 'w') as fh:
            json.dump({'claudeAiOauth': {'accessToken': token}}, fh)

    def answer(self, url, token, *_args, **_kw):
        org, use = self.accounts[token]
        self.asked.append((token, url.rsplit('/', 1)[1]))
        if url.endswith('/profile'):
            return {}, {'organization': org, 'account': {'email_address': 'x'}}
        return {}, use

    def pause(self, seconds):
        self.clock(self.now + max(1, seconds))
        if self.arrive_at and self.now >= self.arrive_at:
            self.login('new')

    def windows(self):
        """What the ledger reads at the send: nothing while the CLI is in another organization, as `current_account`."""
        if self.mod.cli_org() != 'o2':
            return {}
        return {k: v for k, v in (self.mod.usage() or {}).items() if v}

    def remote(self, *names):
        event = self.event()
        event['sessions'] += [{'sessionId': 'local_' + n, 'cliSessionId': n, 'title': n, 'kind': 'remote', 'wake': 'queued',
                               'cwd': self.project('p-' + n), 'active_at': NOW - 700} for n in names]
        event['remote_had'] = ['local_' + n for n in names]
        self.mod.save(self.mod.EVENT, event)

    def next_remote(self, sid='caller', wait=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(self.mod, 'refresh_remote', lambda e, *a: self.mod.admit_remote(e)), \
                mock.patch.object(self.mod, 'remote_memory', lambda *a: 'GO'), \
                mock.patch.object(self.mod, 'remote_approval', lambda rows: (rows, False)):
            self.mod.cmd_remote_next(argparse.Namespace(session=sid, json=True, wait=wait))
        return json.loads(out.getvalue())


class StaleAccountTests(AccountWorld):
    """The new account's credentials arrive late, or its plan has no 5-hour window."""

    def test_the_previous_account_is_never_stored_as_the_new_one(self):
        self.start(supervisors=3)
        self.claim()
        admission = self.event()['admission']
        self.assertIsNone(admission['five_hour_pct'])
        self.assertIsNone(admission['plan'])
        self.assertIn('no consta que el CLI', self.mod.supervisors_stopped(self.event())[0]['why'])

    def test_the_credentials_arrive_while_the_list_is_being_read(self):
        self.start(supervisors=3, workers=1)
        self.assertEqual([], [s for s in self.claim() if 'sup' in s])
        self.arrive_at = NOW + 34
        sent = self.mine()
        self.assertEqual(2, len([s for s in sent if 'sup' in s]), sent)
        self.assertLess(self.now, NOW + 60)
        self.assertEqual('claude_max', self.event()['admission']['plan'])
        self.wake([s for s in sent if 'sup' in s])

    def test_the_credentials_change_between_the_plan_and_the_usage(self):
        self.start(supervisors=2)
        real = self.answer

        def change(url, token, *args, **kw):
            found = real(url, token, *args, **kw)
            if url.endswith('/profile') and token == 'old':
                self.login('new')
            return found
        self.accounts['old'] = (dict(self.OLD[0], uuid='o2'), self.OLD[1])     # the same organization: only the token tells
        self.mod.http_json.side_effect = change
        quota = self.mod.destination_quota(self.event())
        self.assertEqual(('claude_max', None, True), (quota.plan, quota.five_hour_pct, quota.known))

    def test_it_waits_a_little_and_not_for_ever(self):
        self.start(supervisors=2)
        self.claim()
        self.mine()
        self.assertLessEqual(self.now, NOW + 60)
        self.clock(NOW + 3600)
        self.asked.clear()
        self.mine('caller')
        self.assertEqual(NOW + 3600, self.now, 'an hour later the CLI is simply in another account')

    def test_a_stored_stop_is_worked_out_again_by_every_step(self):
        for step in ('mine', 'remote', 'rescue'):
            with self.subTest(step=step):
                self.rows = []
                self.clock(NOW)
                self.start(supervisors=3)
                self.remote('r1')
                event = self.event()
                event['claimed_by'], event['claimed_at'] = 'caller', NOW
                event['admission'] = {'enabled': True, 'low_cap': True, 'plan': 'claude_pro', 'five_hour_pct': 100.0,
                                      'pct_blocked': True, 'wave': 0, 'wave_at': 0, 'admitted': [], 'wave_admitted': []}
                for s in event['sessions'][:3]:
                    s.update(resume_deferred=True, resume_why='cupo')
                self.mod.save(self.mod.EVENT, event)
                self.login('new')
                if step == 'mine':
                    self.assertEqual(2, len([s for s in self.mine() if 'sup' in s]))
                elif step == 'remote':
                    self.assertEqual('mine', self.next_remote()['status'])
                    self.assertEqual(2, len([s for s in self.sendable() if 'sup' in s]))
                    self.assertEqual('wait', self.next_remote()['status'], 'said once, and one still waits for its wave')
                else:
                    self.clock(NOW + 1900)
                    self.assertTrue(self.mod.rescue_due())
                    self.assertEqual(2, len([s for s in self.claim('scheduled-task:other') if 'sup' in s]))

    def test_a_remote_notice_never_goes_before_a_supervisor_that_waits_for_its_wave(self):
        self.start(supervisors=2)
        self.remote('r1')
        self.accounts['new'] = (self.LARGE[0], {'five_hour': {'utilization': 70}})
        self.login('new')
        self.claim()
        self.assertEqual('wait', self.next_remote()['status'])
        self.clock(NOW + 1000)
        self.assertEqual('none', self.next_remote()['status'], 'the loop of the task has an end')
        self.assertEqual('queued', self.event()['sessions'][-1]['wake'], 'and the notice is not lost')
        self.accounts['new'] = self.LARGE
        self.clock(NOW + 2000)
        self.assertEqual(2, len([s for s in self.claim('later') if 'sup' in s]))
        self.assertEqual('send', self.next_remote('later')['status'])

    def test_a_large_plan_without_a_five_hour_window_is_a_large_plan(self):
        self.login('new')
        self.start(supervisors=3, workers=2)
        sent = self.claim()
        self.assertEqual(['local_sup0', 'local_sup1'], sent)
        why = {s['sessionId']: s.get('resume_why') for s in self.event()['sessions']}
        self.assertEqual({'aprobación'}, {why['local_work0'], why['local_work1']}, 'no wave for them: only what they cost')
        self.assertEqual('cupo', why['local_sup2'], 'two supervisors in each wave, on every plan')
        self.wake([s for s in sent if 'sup' in s])
        self.assertEqual((None, None), self.mod.revive_admission_cap(NOW))
        self.clock(NOW + 601)
        self.assertEqual(['local_sup2'], self.mine())

    def test_only_an_answer_that_can_be_read_says_that_there_is_no_window(self):
        self.login('new')
        self.start(supervisors=2)
        for use in (None, [], {}, {'five_hour': None}, {'error': 'x'}, {'five_hour': None, 'extra_usage': {'utilization': 0}}, {'five_hour': {'utilization': 'x'}, 'seven_day': {'utilization': 1}}):
            with self.subTest(use=use):
                self.accounts['new'] = (self.LARGE[0], use)
                for path in glob.glob(self.mod.USAGE_CACHE):
                    os.remove(path)
                self.assertTrue(self.mod.destination_quota(self.event()).low_cap)
        self.accounts['new'] = (dict(self.LARGE[0], organization_type='claude_pro'), self.LARGE[1])
        os.remove(self.mod.USAGE_CACHE)
        self.assertFalse(self.mod.destination_quota(self.event()).low_cap, 'the waves are for a 5-hour window')


class RefusalTests(AccountWorld):
    """His no for a session stands until he says otherwise, whatever the switch or the clock add afterwards."""

    def setUp(self):
        super().setUp()
        self.login('new')

    def refuse(self, sid, at=None):
        ledger.record_decision(sid, 'deny', at=at or self.now)

    def verdict(self, sid, now):
        return ledger.admit('account-switch', [sid], text='t', now=now, peek=True, switch='sw1')['results'][0]['verdict']

    def test_a_refusal_outlives_the_idle_mark_and_a_switch(self):
        for when, refused in (('before the switch', NOW - 300), ('after it', NOW + 60)):
            with self.subTest(refused=when):
                self.rows = []
                self.clock(NOW)
                self.start(supervisors=2)
                self.refuse('local_sup0', refused)
                for minutes in (2, 20, 31, 35, 120, 24 * 60):
                    self.assertEqual(ledger.DENIED, self.verdict('local_sup0', NOW + minutes * 60), minutes)
                self.clock(NOW + 120)
                self.assertEqual(['local_sup1'], self.claim())
                self.clock(NOW + 40 * 60)
                self.assertNotIn('local_sup0', self.claim('scheduled-task:rescue'))
                rows = {r['sessionId']: r for r in self.mod.supervisors_stopped(self.event())}
                self.assertTrue(rows['local_sup0']['denied'])
                self.assertIn('la rechazó él', rows['local_sup0']['why'])

    def test_a_spent_account_does_not_hide_that_he_refused_it(self):
        self.accounts['new'] = (self.LARGE[0], {'five_hour': None, 'seven_day': {'utilization': 100}})
        self.start(supervisors=2)
        self.refuse('local_sup0')
        self.claim()
        self.accounts['new'] = self.LARGE
        os.remove(self.mod.USAGE_CACHE)
        self.mine()
        self.accounts['new'] = (self.LARGE[0], {'five_hour': None, 'seven_day': {'utilization': 100}})
        os.remove(self.mod.USAGE_CACHE)
        self.mine()
        self.assertIn('la rechazó él', next(r['why'] for r in self.mod.supervisors_stopped(self.event()) if r['sessionId'] == 'local_sup0'))

    def test_only_he_ends_it_by_answering_again_or_by_working_there(self):
        self.start(supervisors=2)
        self.refuse('local_sup0', NOW)
        ledger.record_decision('local_sup0', 'approve', at=NOW + 10, estimate={'tokens': BIG})
        self.assertNotEqual(ledger.DENIED, self.verdict('local_sup0', NOW + 20))
        self.refuse('local_sup1', NOW)
        self.say('sup1', NOW + 100)                      # he wrote there: it ran a turn after his no
        self.say('sup1', NOW + 200, limit=True)
        self.assertNotEqual(ledger.DENIED, self.verdict('local_sup1', NOW + 300))

    def test_a_refusal_is_never_pruned_while_it_is_his_last_word(self):
        self.refuse('local_old', NOW - 90 * 86400)
        self.refuse('local_changed', NOW - 90 * 86400)
        ledger.record_decision('local_changed', 'approve', at=NOW - 80 * 86400)
        ledger.record_decision('local_other', 'deny', at=NOW)
        left = {(a['target'], a['decision']) for a in ledger._read_approvals()}
        self.assertEqual({('local_old', 'deny'), ('local_other', 'deny')}, left)


class SpentAccountTests(AccountWorld):
    """An account at 100 % answers nobody: a wake sent then is lost. His 60 % is the stop of the 5-hour window alone."""

    def setUp(self):
        super().setUp()
        self.timers = []
        for name in ('schedule_after_reset', 'schedule_early_check'):
            patch = mock.patch.object(self.mod, name, side_effect=lambda *a, name=name: self.timers.append((name, *a)))
            patch.start()
            self.addCleanup(patch.stop)
        self.login('new')

    def use(self, week, five=None, reset=None, plan='claude_max', **more):
        def window(used):
            return None if used is None else {'utilization': used, 'resets_at': reset and iso(reset).replace('Z', '+00:00')}
        self.accounts['new'] = ({'uuid': 'o2', 'organization_type': plan},
                                {'five_hour': window(five), 'seven_day': window(week), **more})
        for path in glob.glob(self.mod.USAGE_CACHE):
            os.remove(path)

    def whys(self):
        return [r['why'] for r in self.mod.supervisors_stopped(self.event())]

    def test_no_wake_of_any_kind_goes_while_the_week_is_spent_and_it_goes_on_when_it_resets(self):
        for reset in (NOW + 5 * HOUR, None):
            for plan in ('claude_max', 'claude_pro'):
                with self.subTest(reset=reset, plan=plan):
                    self.rows, self.timers[:], self.notes[:] = [], [], []
                    self.clock(NOW)
                    for path in glob.glob(self.store('*.json*')):
                        os.remove(path)
                    self.set_piece({'after_switch_supervisors': True, 'ask_from_tokens': 10 ** 9, 'ask_from_pct': 1000,
                                    'burst_tokens': 10 ** 9})
                    self.use(100, None if plan == 'claude_max' else 10, reset, plan)
                    self.start(supervisors=3, workers=2)
                    self.remote('r1')
                    self.assertEqual([], self.claim('scheduled-task:task'))
                    self.assertEqual([], self.mine('task'))
                    self.assertNotEqual('send', self.next_remote('task')['status'])
                    self.assertEqual(3, len(self.whys()))
                    for why in self.whys():
                        self.assertIn('no tiene uso', why)
                        self.assertIn('semanal', why)
                    self.assertEqual((0, True), (self.mod.revive_admission_cap(NOW)[0], bool(self.mod.revive_admission_cap(NOW)[1])))
                    self.clock(NOW + 4 * HOUR)
                    self.assertIsNone(self.mod.rescue_due(), 'a rescue would send nothing')
                    self.clock(NOW + 5 * HOUR + 1900)
                    self.use(1, None if plan == 'claude_max' else 1, NOW + 9 * HOUR, plan)
                    self.assertTrue(self.mod.rescue_due())
                    self.assertTrue([s for s in self.claim('scheduled-task:rescue') if 'sup' in s])

    def test_the_task_that_claims_by_force_does_not_lift_a_limit_that_holds(self):
        self.use(100, reset=NOW + 30 * HOUR)
        self.start(supervisors=3)
        self.mod.claim('scheduled-task:task', 'bypassPermissions', force=True)
        self.assertEqual([], self.sendable())
        self.assertEqual(NOW + 30 * HOUR, self.event()['not_before'])
        self.mine('task')
        self.mine('task')
        self.assertEqual([('schedule_after_reset', 'sw1', NOW + 30 * HOUR), ('schedule_early_check', 'sw1')], self.timers)
        self.assertEqual(1, len([n for n in self.notes if 'no tiene uso' in n[0]]), 'he is told once')

    def test_the_week_fills_between_the_list_and_the_send(self):
        self.set_piece({'after_switch_supervisors': True, 'ask_from_tokens': 10 ** 9, 'ask_from_pct': 1000, 'burst_tokens': 10 ** 9})
        self.use(20, 10)
        self.start(supervisors=2, workers=1)
        sent = self.claim()
        self.assertIn('local_work0', sent)
        for five in (None, 10):
            self.use(100, five, NOW + HOUR)
            for sid in sent:
                answer = self.gate(sid)
                self.assertEqual(ledger.WAIT, answer['verdict'], sid)
                self.assertIn('no usage', answer['reason'])
        self.assertEqual({}, ledger.pending(), 'nothing for him to decide')
        self.use(20, 10)
        self.wake(sent)

    def test_below_the_end_the_weekly_window_stops_nothing(self):
        self.use(99, reset=NOW + HOUR)
        self.start(supervisors=2)
        self.assertEqual(2, len(self.claim()))

    def test_paid_extra_usage_is_not_a_spent_account_and_still_asks(self):
        self.use(100, 100, NOW + HOUR, extra_usage={'is_enabled': True, 'utilization': 1})
        self.start(supervisors=2)
        self.claim()
        self.assertIsNone(self.event()['admission'].get('spent'))
        self.use(100, 100, NOW + HOUR, extra_usage={'is_enabled': True, 'spend_limit_reached': True})
        self.mine()
        self.assertEqual('seven_day', self.event()['admission']['spent']['what'])

    def test_a_model_window_alone_does_not_spend_the_account(self):
        self.use(20, seven_day_opus={'utilization': 100, 'resets_at': None})
        self.start(supervisors=2)
        self.assertEqual(2, len(self.claim()))

    def test_a_remote_notice_alone_waits_and_comes_back(self):
        self.use(100)
        self.start()
        self.remote('r1')
        self.claim('task')
        self.assertEqual('none', self.next_remote('task')['status'])
        self.assertEqual('limit', self.event()['sessions'][0]['why'])
        self.assertIsNone(self.mod.rescue_due())
        self.clock(NOW + 2000)
        self.use(1)
        self.assertTrue(self.mod.rescue_due())
        with mock.patch.object(self.mod, 'refresh_remote', lambda e, *a: self.mod.admit_remote(e)):
            self.claim('scheduled-task:rescue')
        self.assertEqual('send', self.next_remote('rescue')['status'])


class DamagedTests(World):
    def test_lost_decisions_never_erase_his_no(self):
        for copy in (True, False):
            for how in ('{"half', '', None):
                with self.subTest(copy=copy, how=how):
                    self.rows = []
                    self.start(supervisors=1)
                    self.claim()
                    ledger.record_decision('local_sup0', 'deny', at=self.now)
                    self.assertEqual(ledger.DENIED, self.gate('local_sup0')['verdict'])
                    if not copy:
                        os.remove(self.store('approvals.json.last-good'))
                    self.break_file(self.store('approvals.json'), how)
                    self.clock(self.now + 660)
                    self.mine()
                    self.assertEqual(ledger.DENIED if copy else ledger.WAIT, self.gate('local_sup0')['verdict'])
                    for path in glob.glob(self.store('*.json*')) + glob.glob(self.store('decisions.log')):
                        if os.path.isfile(path):
                            os.remove(path)
                    self.set_piece({'after_switch_supervisors': True})

    def test_lost_decisions_never_give_a_pass_back_and_he_is_told(self):
        log = self.notifier()
        self.start(supervisors=1)
        self.wake(self.claim())
        self.say('sup0', NOW + 60, limit=True)
        os.remove(self.store('approvals.json.last-good'))
        self.break_file(self.store('approvals.json'), '{"half')
        self.clock(NOW + 700)
        self.assertEqual([ledger.WAIT] * 2, [self.gate('local_sup0')['verdict'] for _ in range(2)])
        self.assertIn('local_sup0', ledger.pending(), 'he can still say yes')
        self.assertEqual(1, len([n for n in self.notified(log) if 'approvals.json' in n]))
        ledger.record_decision('local_sup0', 'approve', at=self.now)
        self.assertEqual(ledger.GRANT, self.gate('local_sup0')['verdict'])

    def test_a_first_use_is_not_a_loss(self):
        self.start(workers=1)
        self.set_piece({'ask_from_tokens': 10 ** 9, 'ask_from_pct': 1000, 'burst_tokens': 10 ** 9})
        self.assertEqual(ledger.BELOW, self.gate('local_work0', None)['verdict'])

    def test_a_damaged_switch_never_makes_a_cold_wake_cheap(self):
        """The cost of a cold start was not counted without the record of the switch."""
        self.start(workers=1)
        self.assertEqual(ledger.WAIT, self.gate('local_work0', None)['verdict'])
        for copy in (True, False):
            for how in DAMAGES if copy else DAMAGES[:-1]:
                with self.subTest(copy=copy, how=how):
                    self.mod.save(self.mod.EVENT, json.loads(self.good()))
                    if not copy:
                        os.remove(self.mod.EVENT + '.last-good')
                    self.break_file(self.mod.EVENT, how)
                    self.assertEqual(ledger.WAIT, self.gate('local_work0', None)['verdict'])

    def good(self):
        return json.dumps({'id': 'sw1', 'at': NOW - 60, 'from': ['a', 'o1'], 'to': ['b', 'o2'], 'claimed_by': None,
                           'claimed_at': None, 'done': False, 'sessions': self.rows, 'admission': {}})

    def test_a_record_of_another_shape_is_damage_not_no_switch(self):
        self.start(supervisors=1)
        for copy in (True, False):
            for how in DAMAGES if copy else DAMAGES[:-1]:
                with self.subTest(copy=copy, how=how):
                    for path in glob.glob(self.mod.EVENT + '*'):
                        os.remove(path)
                    self.mod.save(self.mod.EVENT, json.loads(self.good()))
                    if not copy:
                        os.remove(self.mod.EVENT + '.last-good')
                    self.break_file(self.mod.EVENT, how)
                    self.notes.clear()
                    with contextlib.redirect_stdout(io.StringIO()) as out:
                        self.mod.cmd_status(argparse.Namespace())
                    self.assertIn('dañado', out.getvalue())
                    self.assertNotIn('Ningún cambio registrado', out.getvalue())
                    self.assertEqual(copy, bool(self.mod.rescue_due()))
                    self.assertEqual(1, len(self.notes), 'he is told, once')

    def test_a_damaged_record_of_the_relays_neither_stops_the_wakes_nor_passes_for_none(self):
        handoff = ledger.cost.supervisor_module('handoff')
        self.start(supervisors=2)
        self.claim()
        ticket = {'n1': {'old': 'local_gone', 'cli': 'gone', 'to': 'local_new', 'expires': NOW}}
        for copy in (True, False):
            for how in (*DAMAGES, '{"n1": null}', '{"n1": {"to": "local_new"}}') if copy else DAMAGES[:-1]:
                with self.subTest(copy=copy, how=how):
                    for path in glob.glob(self.store('handoffs.json*')):
                        os.remove(path)
                    handoff.save(ticket)
                    if not copy:
                        os.remove(self.store('handoffs.json.last-good'))
                    self.break_file(self.store('handoffs.json'), how)
                    with mock.patch.object(ledger, '_say_damaged') as said:
                        self.assertEqual(copy, handoff.redirected(handoff.read(), ['gone']))
                        self.assertEqual(ledger.GRANT, ledger.admit('t', ['local_sup0'], now=NOW, peek=True, switch='sw1')['results'][0]['verdict'])
                    self.assertEqual([('handoffs.json', copy)], [c.args[:2] for c in said.call_args_list], 'he is told, once')

    def test_his_decisions_with_both_copies_damaged_are_unknown_not_none(self):
        damages = [d for d in DAMAGES if d != '[]']      # which is what nothing decided looks like
        for how, other in ((a, b) for a in damages for b in damages[:-1]):
            with self.subTest(how=how, copy=other):
                self.rows = []
                self.clock(NOW)
                for path in glob.glob(self.store('*.json*')) + glob.glob(self.store('decisions.log')):
                    os.remove(path)
                self.set_piece({'after_switch_supervisors': True})
                self.start(supervisors=1)
                self.claim()                             # its place in the wave is there: only his no holds it
                ledger.record_decision('local_sup0', 'deny', at=NOW)
                self.assertEqual(ledger.DENIED, self.gate('local_sup0')['verdict'])
                self.break_file(self.store('approvals.json'), how)
                self.break_file(self.store('approvals.json.last-good'), other)
                for minutes in (1, 40, 24 * 60):         # nor does the idle mark make it known again
                    self.clock(NOW + minutes * 60)
                    self.assertEqual(ledger.WAIT, self.gate('local_sup0')['verdict'], minutes)
                ledger.record_decision('local_sup0', 'approve', at=self.now, estimate={'tokens': BIG})
                self.assertEqual(ledger.GRANT, self.gate('local_sup0')['verdict'])

    def test_a_switch_is_recorded_although_the_account_before_it_cannot_be_read(self):
        os.makedirs(os.path.join(self.dirs['app'], 'b', 'o2'), exist_ok=True)
        state = {'account': 'a', 'org': 'o1', 'since': NOW - 9000}
        for how in (*DAMAGES, '{"account": 3}'):
            for before in ('copy', 'event', None):
                with self.subTest(how=how, before=before):
                    for path in glob.glob(self.mod.STATE + '*') + glob.glob(self.mod.EVENT + '*'):
                        os.remove(path)
                    self.notes.clear()
                    self.mod.save(self.mod.STATE, state)
                    if before == 'event':
                        self.mod.save(self.mod.EVENT, {'id': 'old', 'at': NOW - 9000, 'from': ['b', 'o2'], 'to': ['a', 'o1'],
                                                       'sessions': [], 'done': True})
                    if before != 'copy':
                        os.remove(self.mod.STATE + '.last-good')
                        if how is None:
                            continue        # nothing says that there ever was one: a first use
                    self.break_file(self.mod.STATE, how)
                    with mock.patch.object(self.mod.subprocess, 'Popen'):
                        self.mod.cmd_detect(argparse.Namespace(account='b', org='o2'))
                    event = self.mod.load(self.mod.EVENT, None)
                    with contextlib.redirect_stdout(io.StringIO()) as out:
                        self.mod.cmd_status(argparse.Namespace())
                    if before:
                        self.assertEqual((['a', 'o1'], ['b', 'o2'], False), (event['from'], event['to'], event['done']))
                    else:
                        self.assertIsNone(event)
                        self.assertNotIn('Ningún cambio registrado', out.getvalue())
                    self.assertIn('dañado', out.getvalue())
                    self.assertEqual(1, len(self.notes), 'he is told, once')


class GateWordsTests(World):
    """What the message gate tells who sends: it speaks of a question of his only when there is one."""

    def words(self, rule, **row):
        loader = importlib.machinery.SourceFileLoader('message_gate_words', GATE)
        gate = importlib.util.module_from_spec(importlib.util.spec_from_loader('message_gate_words', loader))
        loader.exec_module(gate)
        with contextlib.redirect_stdout(io.StringIO()) as out, mock.patch.object(gate, 'log'):
            gate.explain_resume_denial('me', 'local_x', 'X', ['local_x'], dict(row, rule=rule, tokens=BIG), 'WAIT approval')
        return json.loads(out.getvalue())['hookSpecificOutput']['permissionDecisionReason']

    def test_it_names_what_holds_the_wake(self):
        for rule, says in (('switch', 'account-switch mine'), ('spent', 'no tiene uso'), ('handoff', 'no se reabre')):
            with self.subTest(rule=rule):
                text = self.words(rule)
                self.assertIn(says, text)
                self.assertNotIn('esperando su decisión', text)
        self.assertIn('esperando su decisión', self.words('tokens'))


if __name__ == '__main__':
    import unittest
    unittest.main()
