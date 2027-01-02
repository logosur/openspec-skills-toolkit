"""R9 and R10 of recover-hung-supervisor, asked by each caller of the reader of stopped sessions and of `admit`: after
a stop they all see a session that has been cold since the last answer of the model. Synthetic machine only."""
import importlib
import json
import os
import re
import sys
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces import test_recovery_stopped as base
from scripts.toolkit.tests.pieces.test_work_role import library

GLOBAL = os.path.join(os.path.dirname(__file__), *['..'] * 4, 'global')
LIB = os.path.realpath(os.path.join(GLOBAL, 'scripts', 'lib'))
sys.path.append(LIB)
cost, ledger, batch = (importlib.import_module(name) for name in ('resume_cost', 'resume_ledger', 'resume_batch'))
HUNG_S, stopped = base.HUNG_S, base.stopped
handoff, evidence, mission_watch = (importlib.import_module(f'{library().__name__}.{name}')
                                    for name in ('handoff', 'evidence', 'mission_watch'))

# Every call site, by file. A new one fails here until it is asked below or its reason is written.
CALLERS = {
    'hooks/cross-project-message-gate': 2,      # the send: the wrapper `stopped()`; asleep by order: folder, ids and flag
    'scripts/resume-approval': 1,               # reads only the folder
    'scripts/lib/resume_batch.py': 2,
    'scripts/lib/resume_cost.py': 1,
    'scripts/lib/resume_ledger.py': 3,
    'scripts/lib/standing_orders.py': 1,        # does his no still stand: `last_turn` of the reader, a stop is no turn
    'scripts/lib/supervisor/revival.py': 1,     # is a resume still owed: `stopped`, `busy`, `last_turn`, no cost
    'scripts/lib/supervisor/stopped.py': 1,     # the wrapper itself
    'scripts/lib/supervisor/evidence.py': 1,
    'scripts/lib/supervisor/handoff.py': 2,
    'scripts/lib/supervisor/mission_watch.py': 1,
}


class EveryCallerIsListedTest(unittest.TestCase):
    def test_the_call_sites(self):
        found = {}
        for folder, dirs, files in os.walk(os.path.realpath(GLOBAL)):
            dirs[:] = [d for d in dirs if d != '__pycache__']
            for name in files:
                path = os.path.join(folder, name)
                with open(path, encoding='utf-8', errors='replace') as fh:
                    calls = len(re.findall(r"(?<!def )\bstopped_info\(|\bstopped(?:'\))?\.stopped\(|\binfo = stopped_info\(", fh.read()))
                if calls:
                    found[os.path.relpath(path, os.path.realpath(GLOBAL))] = calls
        self.assertEqual(found, CALLERS)


class EachCallerAfterAStopTest(unittest.TestCase):
    said, attempt, hung_then_stopped = (getattr(base.StoppedAfterAStopTest, n) for n in ('said', 'attempt', 'hung_then_stopped'))

    def setUp(self):
        base.StoppedAfterAStopTest.setUp(self)
        self.state = os.path.join(self.tmp, 'ledger')
        os.makedirs(self.state)
        self.cfg = dict(cost.load(), enabled=True, fresh_context_tokens=1000)
        self.seen, real = [], stopped.stopped_info

        def spy(*args, **kwargs):
            self.seen.append(real(*args, **kwargs))
            return self.seen[-1]

        for patch in (mock.patch.dict(os.environ, {       # nothing of the machine that runs the test is read
                'RESUME_APPROVAL_STATE': self.state, 'SUPERVISOR_SESSIONS_DIR': os.path.join(self.tmp, 'cli-sessions'),
                'SUPERVISOR_APP_SESSIONS_GLOB': os.path.join(self.tmp, 'app', '*', '*', 'local_*.json')}),
                      mock.patch.object(cost, '_PKG', library().__name__),
                      mock.patch.object(cost, 'load', lambda: self.cfg),
                      mock.patch.object(stopped, 'stopped_info', spy),
                      mock.patch.object(stopped.cold_wake, 'registry_rows', lambda: [])):
            patch.start()
            self.addCleanup(patch.stop)
        self.attempt()
        self.hung_then_stopped()

    def sees_it_cold(self):
        self.assertTrue(self.seen, 'the reader was not asked')
        for info in self.seen:
            self.assertTrue(info['stopped'], info)
            self.assertIn('idle', info['reasons'])
            self.assertAlmostEqual(info['last_activity'], self.now - HUNG_S, delta=2)

    def approved(self):
        with open(os.path.join(self.state, 'approvals.json'), 'w') as fh:
            json.dump([{'target': 'local_sup', 'decision': 'approve', 'at': self.now - 30, 'expires': self.now + 3600}], fh)

    def test_the_wrapper(self):
        self.assertTrue(stopped.stopped('local_sup', rows=[], now=self.now)[0])
        self.sees_it_cold()

    def test_admit_as_stopped_and_as_the_waker_sends(self):
        for as_stopped in (True, False):
            with self.subTest(as_stopped=as_stopped):
                found = ledger.admit('revive', ['local_sup'], now=self.now, cfg=self.cfg, peek=True,
                                     as_stopped=as_stopped)['results']
                self.assertEqual([one['target'] for one in found], ['local_sup'])
                self.sees_it_cold()

    def test_the_estimate(self):
        cost.Estimator(now=self.now, cfg=self.cfg).estimate('local_sup')
        self.sees_it_cold()

    def test_the_batch(self):
        with mock.patch.object(handoff, 'protected', lambda ids: True):
            self.assertTrue(batch.cannot_be_told({'local': 'local_sup'}))
        with mock.patch.dict(os.environ, {name: '' for name in batch.CALLER_ENV}), \
                mock.patch.object(ledger, 'pending', lambda: {'local_sup': {}}), \
                mock.patch.object(ledger, 'forget_pending', lambda targets: self.fail('taken for awake')):
            self.assertEqual(batch._leave_awake(['local_sup'], self.now), ['local_sup'])
        self.sees_it_cold()

    def test_a_yes_of_his_after_the_stop_is_still_owed(self):
        self.approved()
        self.assertEqual([one['target'] for one in ledger.approved_unspent(now=self.now, cfg=self.cfg)], ['local_sup'])
        self.assertEqual([one['target'] for one in ledger.undelivered(now=self.now, cfg=self.cfg)], ['local_sup'])
        evidence._went_out({'spent_at': self.now - 7200}, 'local_sup', self.now)
        self.sees_it_cold()

    def test_the_missions(self):
        mission_watch.costly('local_sup', self.now)
        self.sees_it_cold()

    def test_the_relief(self):
        self.assertTrue(handoff.require_asleep('local_sup', True, self.now)['stopped'])
        box = {'sessionId': 'local_sup', 'cliSessionId': 'cli-sup'}
        with mock.patch.object(handoff, 'record', lambda *a, **k: box), mock.patch.object(handoff, 'protected', lambda ids: True), \
                mock.patch.object(handoff.lock, 'all_lock_files', lambda: [{'session_id': 'local_sup', 'mailbox': 'local_sup'}]), \
                mock.patch.object(handoff, 'usable_model', lambda cfg: 'm'), \
                mock.patch.object(handoff, 'reserve', lambda *a, **k: 'reserved'), \
                mock.patch.dict(os.environ, {'CLAUDE_CODE_SESSION_ID': 'cli-sup', 'CLAUDE_CODE_HOST_SESSION_ID': 'local_sup'}):
            self.assertEqual(handoff.reserve_questions('local_sup', self.now), 'reserved')
        self.sees_it_cold()


if __name__ == '__main__':
    unittest.main()
