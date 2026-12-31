"""After an account switch every stopped supervisor wakes up, or is in a question its owner sees (change
account-switch-wakes).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_wakes -v   (from the repository root)

The event is shaped like a real one: sixteen stopped sessions, a plan with little quota, and an account that had been at
its limit for seventeen hours, so the supervisors' heartbeats are that old. Every home, lock, transcript and record is
synthetic: no real session is read or written to.
"""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import tempfile
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces._fake_approval import FakeApproval

SCRIPT = str(REPO_ROOT / 'global' / 'scripts' / 'account-switch')
HOUR = 3600
LOW_CAP = ({'organization_type': 'claude_pro'}, 'someone')
LARGE = ({'organization_type': 'claude_max'}, 'someone')


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


class SwitchWorld(unittest.TestCase):
    SUPERVISORS = 10
    QUESTIONS = 2
    WORKERS = 4

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='switch-wakes-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = os.path.join(self.tmp, 'state')
        self.home = os.path.join(self.tmp, 'home')
        self.locks = os.path.join(self.tmp, 'supervisor')
        self.config = os.path.join(self.tmp, 'config')
        for path in (self.state, self.home, self.config, os.path.join(self.locks, 'locks')):
            os.makedirs(path)
        self.fake = FakeApproval(self.tmp)
        self.pct = 0
        self.plan = LOW_CAP
        env = mock.patch.dict(os.environ, {
            'HOME': self.home, 'ACCOUNT_SWITCH_STATE': self.state, 'SUPERVISOR_LOCK_HOME': self.locks,
            'CLAUDE_TOOLKIT_CONFIG_DIR': self.config, 'SUPERVISOR_RESUME_APPROVAL': self.fake.path,
            'ACCOUNT_SWITCH_APP_SESSIONS': os.path.join(self.tmp, 'app'), 'SUPERVISOR_NOTIFY': '',
            'RESUME_APPROVAL_STATE': os.path.join(self.tmp, 'approval')})
        env.start()
        self.addCleanup(env.stop)
        self.mod = self.module()
        self.settled = set()
        for name, value in (('cli_profile', lambda *a, **k: self.plan),
                            ('usage', lambda *a, **k: {'five_hour': {'utilization': self.pct}}),
                            ('settled', lambda s, since: s['sessionId'] in self.settled)):
            patch = mock.patch.object(self.mod, name, side_effect=value)
            patch.start()
            self.addCleanup(patch.stop)
        self.event = self.write_event()

    def module(self):
        loader = importlib.machinery.SourceFileLoader('account_switch_wakes', SCRIPT)
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader('account_switch_wakes', loader))
        loader.exec_module(mod)
        return mod

    def lock(self, key, beat, **fields):
        with open(os.path.join(self.locks, 'locks', key + '.json'), 'w') as fh:
            json.dump(dict({'key': key, 'project': key, 'heartbeat': iso(beat)}, **fields), fh)

    def row(self, name, kind, title, **more):
        return dict({'sessionId': 'local_' + name, 'cliSessionId': 'cli_' + name, 'title': title, 'kind': kind,
                     'cwd': self.tmp}, **more)

    def write_event(self):
        """The titles sort the questions sessions and the workers before every supervisor."""
        at = time.time() - 60
        rows = [self.row(f'q{i}', 'questions', f'Ask {i}', asked=[f'item{i}']) for i in range(self.QUESTIONS)]
        rows += [self.row(f'w{i}', 'hard', f'Build {i}') for i in range(self.WORKERS)]
        for i in range(self.SUPERVISORS):
            rows.append(self.row(f'sup{i}', 'hard', f'Supervision {i}'))
            self.lock(f'project{i}', at - 17 * HOUR, session_id=f'local_sup{i}',
                      mailbox=f'local_q{i}' if i < self.QUESTIONS else None)
        event = {'id': 'switch-1', 'at': at, 'from': ['a', 'o1'], 'to': ['b', 'o2'], 'claimed_by': 'caller',
                 'claimed_at': at, 'done': False, 'sessions': rows, 'admission': {}}
        self.save(event)
        return event

    def save(self, event):
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(event, fh)

    def admit(self):
        self.mod.admit_resume(self.event)
        return self.sendable()

    def sendable(self):
        return [s['sessionId'] for s in self.event['sessions']
                if not s.get('resume_deferred') and s['sessionId'] not in self.settled]

    def why(self):
        return {s['sessionId']: s.get('resume_why') for s in self.event['sessions']}

    def next_wave(self):
        self.event['admission']['wave_at'] -= 11 * 60

    def supervisors(self):
        return [f'local_sup{i}' for i in range(self.SUPERVISORS)]


class OrderTests(SwitchWorld):
    """A. Supervisors first, then the questions sessions that owe a dialog, then the rest."""

    def test_a_supervisor_whose_heartbeat_is_as_old_as_the_limit_goes_first(self):
        self.assertEqual(['local_sup0', 'local_sup1'], self.admit())

    def test_every_supervisor_goes_before_any_questions_session_and_those_before_the_rest(self):
        order = []
        for _ in range(8):
            now = self.admit()
            order += now
            self.settled |= set(now)
            self.next_wave()
        self.assertEqual(set(self.supervisors()), set(order[:10]))
        self.assertEqual({'local_q0', 'local_q1'}, set(order[10:12]))
        self.assertEqual(4, len(order[12:]))

    def test_a_lock_that_names_nobody_in_the_list_changes_nothing(self):
        for i in range(self.SUPERVISORS):
            self.lock(f'project{i}', time.time(), session_id='local_other')
        self.assertEqual(['local_q0', 'local_q1'], self.admit())


class SlotTests(SwitchWorld):
    """B. A row he has not approved, or refused, never takes a place in a wave."""

    def hold(self, names, verdict='WAIT'):
        self.fake.verdicts({'local_' + n: [verdict, 'tokens'] for n in names})

    def test_the_next_candidates_take_the_places_of_the_rows_that_wait_for_approval(self):
        self.hold(['sup0', 'sup1', 'sup2'])
        self.assertEqual(['local_sup3', 'local_sup4'], self.admit())
        self.assertEqual({'aprobación'}, {self.why()[f'local_sup{i}'] for i in range(3)})
        self.assertEqual(['local_sup3', 'local_sup4'], self.event['admission']['admitted'])

    def test_a_refused_row_takes_no_place_either(self):
        self.hold(['sup0'], 'DENIED')
        self.assertEqual(['local_sup1', 'local_sup2'], self.admit())
        self.assertEqual('denegada', self.why()['local_sup0'])

    def test_when_everything_waits_for_approval_the_wave_stays_open_and_the_first_yes_uses_it(self):
        everyone = [s['sessionId'][len('local_'):] for s in self.event['sessions']]
        self.hold(everyone)
        self.assertEqual([], self.admit())
        self.assertEqual({'aprobación'}, set(self.why().values()))
        self.hold([n for n in everyone if n != 'sup7'])
        self.assertEqual(['local_sup7'], self.admit())

    def test_a_place_given_before_the_approval_was_asked_is_given_back(self):
        self.assertEqual(['local_sup0', 'local_sup1'], self.admit())
        self.hold(['sup0'])
        self.assertEqual(['local_sup1', 'local_sup2'], self.admit())

    def test_a_wave_never_grows_beyond_its_size(self):
        self.hold(['sup0', 'sup1', 'sup2'])
        self.admit()
        self.fake.verdicts({})   # he said yes to the three: they wait for the next wave
        self.assertEqual(['local_sup3', 'local_sup4'], self.admit())
        self.assertEqual('cupo', self.why()['local_sup0'])
        self.settled |= {'local_sup3', 'local_sup4'}
        self.next_wave()
        self.assertEqual(['local_sup0', 'local_sup1'], self.admit())

    def test_no_new_wave_at_the_stop_percentage(self):
        self.admit()
        self.settled |= {'local_sup0', 'local_sup1'}
        self.next_wave()
        self.pct = 60
        self.assertEqual([], self.admit())


if __name__ == '__main__':
    unittest.main()
