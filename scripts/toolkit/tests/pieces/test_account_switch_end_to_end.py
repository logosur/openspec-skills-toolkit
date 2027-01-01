"""End to end (change account-switch-wakes, item H): the real admission of a switch, the real approval, the real queue and the
real question. Every supervisor is woken or is in a question its owner sees; damaged state is never "nothing waits".

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_end_to_end -v   (from the repository root)
"""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces._no_units import no_units
from scripts.toolkit.tests.pieces.test_resume_approval import SCRIPT as APPROVAL
from scripts.toolkit.tests.pieces.test_resume_approval_batch import BatchHarness, HOUR, NOW, batches, cost, ledger

import resume_desk as desk   # noqa: E402  (the harness put its folder on the path)

SWITCH = str(REPO_ROOT / 'global' / 'scripts' / 'account-switch')
SUPERVISORS = 6


class SwitchWorld(BatchHarness):
    def setUp(self):
        super().setUp()
        no_units(self)
        self.now, self.pct, self.sent = NOW, 0, []
        self.env = mock.patch.dict(os.environ, {
            'ACCOUNT_SWITCH_APP_SESSIONS': self.dirs['app'], 'ACCOUNT_SWITCH_PROJECTS': self.dirs['projects'],
            'SUPERVISOR_RESUME_APPROVAL': APPROVAL})
        self.env.start()
        self.addCleanup(self.env.stop)
        loader = importlib.machinery.SourceFileLoader('account_switch_e2e', SWITCH)
        self.mod = importlib.util.module_from_spec(importlib.util.spec_from_loader('account_switch_e2e', loader))
        loader.exec_module(self.mod)
        self.real_settled = self.mod.settled
        for name, value in (('now', lambda: self.now), ('cli_profile', lambda *a, **k: ({'uuid': 'o2', 'organization_type': 'claude_pro'}, 'x')),
                            ('usage', lambda *a, **k: {'five_hour': {'utilization': self.pct}}),
                            ('wake_budget', lambda ids: None),
                            ('settled', lambda s, since: s['sessionId'] in self.sent)):
            patch = mock.patch.object(self.mod, name, side_effect=value)
            patch.start()
            self.addCleanup(patch.stop)
        os.makedirs(os.path.join(self.dirs['locks'], 'locks'))
        rows, self.sups = [], []
        for i in range(3):      # the workers sort before every supervisor by title
            rows.append(self.stopped(f'work{i}', f'A build {i}', 'proj-0'))
        for i in range(SUPERVISORS):
            rows.append(self.stopped(f'sup{i}', f'Supervision {i}', f'proj-{i}', ctx=60000 if i == 5 else 240000))
            self.sups.append(f'local_sup{i}')
            with open(os.path.join(self.dirs['locks'], 'locks', f'proj-{i}.json'), 'w') as fh:
                json.dump({'key': f'proj-{i}', 'project': f'proj-{i}', 'session_id': f'local_sup{i}',
                           'heartbeat': self.iso(NOW - 17 * HOUR)}, fh)
        self.event = {'id': 'sw1', 'at': NOW - 60, 'from': ['a', 'o1'], 'to': ['b', 'o2'], 'claimed_by': 'caller',
                      'claimed_at': NOW - 60, 'done': False, 'sessions': rows, 'admission': {}}
        self.mod.save(self.mod.EVENT, self.event)

    def iso(self, at):
        return datetime.fromtimestamp(at, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

    def stopped(self, cli, title, project, ctx=240000):
        self.seed_stopped(cli, ctx, model='claude-opus-5-5', cwd=self.project(project))
        return {'sessionId': 'local_' + cli, 'cliSessionId': cli, 'title': title, 'kind': 'hard', 'cwd': self.project(project)}

    def tick(self, minutes=11):
        """One pass of the task: admission, then each send through the check that the message gate makes."""
        self.now += minutes * 60
        os.environ['RESUME_APPROVAL_NOW'] = str(self.now)
        self.mod.admit_resume(self.event)
        self.mod.save(self.mod.EVENT, self.event)
        wave = [s['sessionId'] for s in self.event['sessions']
                if not s.get('resume_deferred') and s['sessionId'] not in self.sent]
        for sid in wave:
            result = ledger.admit('account-switch', [sid], text='t', now=self.now, switch='sw1')['results'][0]
            self.assertIn(result['verdict'], ledger.GRANTED, f'the admission let {sid} through and the gate did not')
        self.sent += wave
        return wave

    def asked(self):
        """What the question he sees in a session of each project, when he types there, names: {project number: sessions}."""
        batches.sync(now=self.now)
        seen = {}
        for i in range(SUPERVISORS):
            folder = self.project(f'proj-{i}')
            subprocess.run(['git', 'init', '-q', folder], check=True)
            self.registry(f'here{i}', host=f'local_here{i}', cwd=folder)
            os.environ['CLAUDE_CODE_SESSION_ID'] = f'here{i}'
            desk.take(f'here{i}', self.now)
            seen[i] = {s['session'] for s in batches.dialog('desk', now=self.now)['sessions']}
        os.environ.pop('CLAUDE_CODE_SESSION_ID')
        return seen


class SwitchEndToEnd(SwitchWorld):
    def test_every_supervisor_is_woken_or_in_the_question_and_his_yes_wakes_the_rest(self):
        self.assertEqual(['local_sup5'], [s for s in self.tick() if s in self.sups], 'the cheap one goes at once')
        self.tick()
        seen = self.asked()
        asked = set().union(*seen.values())
        self.assertEqual(set(self.sups), (asked | set(self.sent)) & set(self.sups))
        for i, own in seen.items():
            self.assertLessEqual(own & set(self.sups), {f'local_sup{i}'}, 'each project is asked about its own')
            self.transcript(f'here{i}', [{'type': 'user', 'origin': {'kind': 'human'}, 'timestamp': self.iso(self.now - 5),
                                          'message': {'content': 'todas'}}],
                            cwd=self.project(f'proj-{i}'))
            os.environ['CLAUDE_CODE_SESSION_ID'] = f'here{i}'
            if own:
                batches.answer('desk', approve=sorted(own), now=self.now)
        os.environ.pop('CLAUDE_CODE_SESSION_ID')
        waves = [self.tick() for _ in range(5)]
        self.assertTrue(all(len(w) <= 2 for w in waves), waves)
        self.assertEqual(set(self.sups), set(self.sent) & set(self.sups))
        wave_of = {sid: n for n, wave in enumerate(waves) for sid in wave}
        self.assertLessEqual(max(n for s, n in wave_of.items() if s in self.sups),
                             min(n for s, n in wave_of.items() if s not in self.sups), 'the supervisors go first')

    def test_with_the_pass_on_all_of_them_wake_in_waves_and_only_the_others_ask(self):
        self.set_piece({'after_switch_supervisors': True})
        self.mod.supervisors_pass = lambda: True
        waves = [self.tick() for _ in range(3)]
        self.assertEqual(set(self.sups), set(self.sent))
        self.assertTrue(all(len(w) <= 2 for w in waves), waves)
        self.tick()
        self.assertEqual({'local_work0', 'local_work1', 'local_work2'}, set().union(*self.asked().values()))

    def test_a_full_window_stops_the_waves_and_each_one_is_reported(self):
        self.pct = 61
        self.assertEqual([], self.tick(25))
        self.assertEqual(set(self.sups), {r['sessionId'] for r in self.mod.supervisors_stopped(self.event)})
        self.pct = 5
        self.assertTrue(self.tick())

    # -- damaged state ----------------------------------------------------------------------------------------------

    def damage(self, path):
        with open(path, 'w') as fh:
            fh.write('{"half')

    def store(self, name):
        return os.path.join(self.dirs['piece'], name)

    def test_a_damaged_list_of_waiting_resumes_is_not_an_empty_one(self):
        log = self.notifier()
        self.tick(), self.tick()
        waiting = set(ledger.pending())
        self.assertTrue(waiting)
        self.damage(self.store('pending.json'))
        self.assertTrue(set(ledger.pending()), 'the last good copy is read')
        self.assertTrue(set(ledger.pending()) <= waiting)
        self.assertEqual('{"half', open(self.store('pending.json.damaged')).read(), 'and the damaged one is kept')
        ledger.pending()
        self.assertEqual(1, len([n for n in self.notified(log) if 'pending.json' in n]), 'he is told, once')
        self.tick()
        self.assertEqual(waiting, set(ledger.pending()), 'the next pass writes them all again')

    def test_damaged_decisions_never_let_a_resume_through(self):
        self.tick()
        ledger.record_decision('local_sup0', 'approve', at=self.now)
        ask = lambda: ledger.admit('account-switch', ['local_sup0'], now=self.now)['results'][0]['verdict']  # noqa: E731
        self.assertEqual(ledger.GRANT, ask())
        self.damage(self.store('approvals.json'))
        self.assertEqual(ledger.WAIT, ask(), 'the copy knows that his yes was used')
        self.assertTrue(os.path.exists(self.store('approvals.json.damaged')))

    def test_a_damaged_switch_is_read_from_its_last_good_copy(self):
        self.tick()
        self.damage(self.mod.EVENT)
        self.assertEqual('sw1', (self.mod.load(self.mod.EVENT, None) or {}).get('id'))
        out = subprocess.run([sys.executable, SWITCH, 'status'], capture_output=True, text=True, env=dict(os.environ))
        self.assertNotIn('Ningún cambio registrado', out.stdout, out.stderr)
        self.assertIn('dañado', out.stdout)
        with open(self.mod.EVENT) as fh:
            self.assertEqual('sw1', json.load(fh)['id'], 'the hooks read the file itself')


if __name__ == '__main__':
    import unittest
    unittest.main()
