"""The recovery inside `revive` and the watchdog (change recover-hung-supervisor, tasks 3.1 and 3.2; R3, R5, R8). The
first cases are the worst failure of the piece: an attempt on a supervision the owner paused or ordered asleep."""
import argparse
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import types
import unittest
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_recovery_attempt import MIN, NOW, module
from scripts.toolkit.tests.pieces.test_recovery_run import RunBase


class QuietByOrderTest(RunBase):
    def test_a_paused_or_sleeping_supervision_gets_no_attempt(self):
        for why in ('pause', 'asleep', 'standby', 'reserve'):
            with self.subTest(why=why):
                self.machine.supervisors['local_a']['facts'] = {'ordered': why}
                self.assertEqual(self.run_.for_task(self.machine), [])
                self.assertEqual(self.attempts(), {})
                self.assertEqual(self.machine.notices, [])

    def test_an_order_given_after_the_plan_stops_the_stop(self):
        rid = self.run_.for_task(self.machine)[0]['id']
        self.machine.supervisors['local_a']['ordered'] = 'pause'
        done = self.run_.begin(self.machine, rid)
        self.assertEqual((done['do'], done['why']), ('none', 'pause'))
        self.assertEqual(self.attempts()[rid]['step'], 'ended')

    def test_switched_off_after_the_plan_stops_nothing(self):
        rid = self.run_.for_task(self.machine)[0]['id']
        self.config = {'mode': 'off'}
        self.assertEqual(self.run_.begin(self.machine, rid)['do'], 'none')
        self.assertEqual(self.attempts()[rid]['step'], 'ended')

    def test_the_owner_is_not_told_that_a_paused_one_is_hung(self):
        self.machine.supervisors['local_a']['ordered'] = 'pause'
        self.machine.listed = [dict(self.machine.row('local_a'), last_step={'at': int(NOW - 90 * MIN)}, told=[])]
        self.run_.for_timer(self.machine)
        self.assertEqual(self.machine.notices, [])


class WakingTaskTest(RunBase):
    def setUp(self):
        super().setUp()
        self.revival = module('revival')
        environment = mock.patch.dict(os.environ, {'SUPERVISOR_USAGE': 'yes', 'SUPERVISOR_MEMORY_GATE': 'off',
                                                   'SUPERVISOR_SESSIONS_DIR': os.path.join(self.home, 'none'),
                                                   'SUPERVISOR_RESUME_APPROVAL': os.path.join(self.home, 'none')})
        environment.start()
        self.addCleanup(environment.stop)
        self.lock_of('local_a', 'alpha')

    def lock_of(self, session, key):
        os.makedirs(os.path.join(self.home, 'locks'), exist_ok=True)
        with open(os.path.join(self.home, 'locks', key + '.json'), 'w') as fh:
            json.dump({'session_id': session, 'heartbeat': '2020-01-01T00:00:00+00:00', 'started': '2020-01-01T00:00:00+00:00',
                       'checkout': os.path.join(self.home, key), 'title': key}, fh)

    def revive(self, recovery):
        args = argparse.Namespace(text=None, sent=None, json=True, dead_after=600, stalled_after=1800, skill_after=None,
                                  recovery=recovery)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.revival.cmd_revive(args), 0)
        return json.loads(out.getvalue())

    def recovery(self, **given):
        given.setdefault('busy', lambda: set())
        given.setdefault('task_field', lambda lines: [])
        return types.SimpleNamespace(**given)

    def test_what_the_recovery_has_to_do_comes_in_a_field_of_its_own(self):
        one = {'id': 'r-1', 'session': 'local_a', 'do': 'begin', 'command': 'c'}
        said = self.revive(self.recovery(task_field=lambda lines: [one]))
        self.assertEqual(said['recover'], [one])

    def test_no_other_reason_wakes_a_session_with_an_open_attempt(self):
        self.assertEqual([t['session_id'] for t in self.revive(self.recovery())['targets']], ['local_a'])
        os.remove(os.path.join(self.home, 'revive.json'))
        said = self.revive(self.recovery(busy=lambda: {'local_a'}))
        self.assertEqual(said['targets'], [])
        with open(os.path.join(self.home, 'revive.json')) as fh:
            self.assertEqual(json.load(fh), {})                 # no attempt of the other reason was spent

    def test_the_sessions_with_an_open_attempt(self):
        rid = self.run_.for_task(self.machine)[0]['id']
        with mock.patch.object(self.run_.time, 'time', return_value=NOW):
            self.assertEqual(self.run_.busy(), {'local_a'})
        with mock.patch.object(self.run_.time, 'time', return_value=NOW + 16 * MIN):     # never begun: it lapsed
            self.assertEqual(self.run_.busy(), set())
        self.run_.begin(self.machine, rid)
        with mock.patch.object(self.run_.time, 'time', return_value=NOW + 600 * MIN):
            self.assertEqual(self.run_.busy(), {'local_a'})

    def test_a_recovery_that_breaks_does_not_break_the_task(self):
        lines = []
        with mock.patch.object(self.run_, 'for_task', side_effect=RuntimeError('broken')):
            self.assertEqual(self.run_.task_field(lines), [])
        self.assertTrue(lines[0].startswith('RECOVERY-FAILED'))

    def gate(self):
        path = os.path.join(REPO_ROOT, 'global', 'hooks', 'cross-project-message-gate')
        loader = importlib.machinery.SourceFileLoader('message_gate_for_recovery', path)
        gate = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(gate)
        return gate

    def test_the_message_of_an_attempt_passes_the_gate_of_messages_once(self):
        rid, done = self.stopped()
        self.assertEqual(done['do'], 'send', done)
        gate = self.gate()
        with mock.patch.dict(os.environ, {'CROSS_PROJECT_GATE_REVIVE': os.path.join(self.home, 'revive.json'),
                                          'CROSS_PROJECT_GATE_LOCKS': os.path.join(self.home, 'locks')}), \
                mock.patch.object(gate, '_config_sender', return_value=True):
            self.assertEqual(gate.supervisor_revive('local_a', {'message': done['text']}, '/x')[0], 'allow')
            self.assertEqual(gate.supervisor_revive('local_a', {'message': done['text'] + ' more'}, '/x')[0], 'ignore')
        # the next pass of the task keeps the entry, although its supervisor is not dead
        self.assertEqual(self.revive(self.recovery(busy=lambda: {'local_a'}))['targets'], [])
        with open(os.path.join(self.home, 'revive.json')) as fh:
            self.assertIn('recover', [entry.get('kind') for entry in json.load(fh).values()])


class TimerWiringTest(RunBase):
    def watchdog(self, notify=True, standby=False):
        watchdog, calls = module('watchdog'), []
        recovery = types.SimpleNamespace(timer_pass=lambda: calls.append('pass') or [])
        args = argparse.Namespace(notify=notify, nudge=False, recovery=recovery)
        with mock.patch.object(watchdog.providers, 'machine_standby', return_value=standby), \
                mock.patch.object(watchdog, 'cmd_watchdog', return_value=0), \
                mock.patch.object(watchdog, 'record_plan_reading'), \
                mock.patch.object(watchdog, 'resume_batch_lines', return_value=[]), \
                mock.patch.object(watchdog.titles, 'watchdog_sync'), \
                mock.patch.dict(sys.modules, {'machine_role': types.SimpleNamespace(notice=lambda *a: None)}), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(watchdog.cmd_watchdog_with_nudge(args), 0)
        return calls

    def test_the_timer_judges_only_where_it_may_tell_him(self):
        self.assertEqual(self.watchdog(), ['pass'])
        self.assertEqual(self.watchdog(notify=False), [])
        self.assertEqual(self.watchdog(standby=True), [])

    def test_the_pass_of_the_timer_looks_at_the_machine_before_it_judges(self):
        order = []
        with mock.patch.object(module('accounting'), 'make_pass', order.append), \
                mock.patch.object(module('inventory.run'), 'mode', lambda: 'on'), \
                mock.patch.object(self.run_, 'for_timer', lambda machine: order.append('judge')):
            self.assertEqual(self.run_.timer_pass(), [])
        self.assertEqual(order, ['timer', 'judge'])

    def test_a_recovery_that_breaks_does_not_break_the_watchdog(self):
        with mock.patch.object(self.run_, 'for_timer', side_effect=RuntimeError('broken')):
            self.assertTrue(self.run_.timer_pass()[0].startswith('RECOVERY-FAILED'))

    def test_the_notice_of_today_does_not_ask_him_to_type_in_one_being_recovered(self):
        watchdog, said = module('watchdog'), []
        os.makedirs(os.path.join(self.home, 'locks'), exist_ok=True)
        with open(os.path.join(self.home, 'locks', 'alpha.json'), 'w') as fh:
            json.dump({'session_id': 'local_a', 'heartbeat': '2020-01-01T00:00:00+00:00', 'title': 'Alpha'}, fh)
        live = [{'pid': os.getpid(), 'hostSessionId': 'local_a', 'sessionId': 'cli-a'}]
        for busy in ({'local_a'}, set()):
            args = argparse.Namespace(notify=True, stale_after=600, dead_after=600, realert_after=0,
                                      recovery=types.SimpleNamespace(busy=lambda: busy))
            with mock.patch.object(watchdog.census, 'read_json_files', return_value=live), \
                    mock.patch.object(watchdog, 'stale_reason', return_value=('turn', NOW, 'hung')), \
                    mock.patch.object(watchdog, 'alert_due', return_value=True), \
                    mock.patch.object(watchdog.reports, 'ensure_for'), \
                    mock.patch.object(watchdog.providers, 'notify', lambda title, text, *_, **__: said.append(text) or True), \
                    mock.patch.dict(os.environ, {'SUPERVISOR_WATCHDOG_CLOUD': '0'}), \
                    contextlib.redirect_stdout(io.StringIO()):
                watchdog.cmd_watchdog(args)
        self.assertIn('se está recuperando', said[0])
        self.assertNotIn('escrib', said[0].replace('No hace falta escribir', ''))
        self.assertNotIn('se está recuperando', said[1])


if __name__ == '__main__':
    unittest.main()
