"""After an account switch Remote Control comes back in every open session that had it (change account-switch-wakes, item G).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_remote -v   (from the repository root)
"""
import glob
import json
import os
import time
from unittest import mock

from scripts.toolkit.tests.pieces import test_account_switch as base


class RemoteBackTests(base.AccountSwitchTest):
    def scene(self, names=('a', 'b', 'c', 'd', 'e', 'f', 'g', 'h'), ago=60, **extra):
        """Open sessions that had Remote Control before a switch `ago` seconds old, all of them with a process."""
        for name in names:
            self.idle(name, ago=1800)
            self.record(name, title=name, lastActivityAt=(time.time() - 1800) * 1000)
        self.event([], at=time.time() - ago, claimed_by='claimer', claimed_at=time.time() - ago, **extra)
        self.log = [self.rc_off('local_' + name) for name in names]
        self.rc_log(*self.log)
        self.mod = self.module()
        self.live = {'local_' + name for name in names}
        self.notes = []
        for name, value in (('live_process', lambda sid, rows=None: sid in self.live),
                            ('notify', lambda *a, **k: self.notes.append(a)),
                            ('schedule_late_audit', lambda *a: None)):
            patch = mock.patch.object(self.mod, name, side_effect=value)
            patch.start()
            self.addCleanup(patch.stop)

    def status(self, sid):
        view = self.mod.rc_view(self.saved_event())
        return next((kind for kind, rows in view.items() for r in rows if r['sessionId'] == sid), None)

    def check(self, *args, sid='claimer', **env):
        with mock.patch.object(self.mod.sys, 'argv', ['account-switch', 'remote-check', *args]), \
                mock.patch.dict(os.environ, dict(env, CLAUDE_CODE_SESSION_ID=sid)), \
                mock.patch('sys.stdout', new=base.io.StringIO()) as out:
            self.mod._APP_LINES.clear()
            self.assertEqual(0, self.mod.main())
        return out.getvalue()

    def on(self, *names, ago=20):
        self.log += [self.rc_on('local_' + n, ago) for n in names]
        self.rc_log(*self.log)
        self.mod._APP_LINES.clear()

    def test_every_open_session_is_listed_at_once_without_the_quota_of_six(self):
        self.scene()
        text = self.check()
        self.assertIn('mcp__ccd_session_mgmt__set_remote_control', text)
        for sid in self.live:
            self.assertIn(sid, text)

    def test_a_resumed_session_is_still_checked(self):
        self.scene(('a',))
        event = self.saved_event()
        event['sessions'] = [{'sessionId': 'local_a', 'cliSessionId': 'a', 'title': 'a', 'cwd': '/work/demo', 'kind': 'hard'}]
        self.mod.save(self.mod.EVENT, event)
        with mock.patch.object(self.mod, 'settled', return_value=True):
            self.assertEqual('owed', self.status('local_a'))
        self.on('a')
        self.assertEqual('on', self.status('local_a'))

    def test_a_link_lost_again_after_it_came_back_is_owed_again(self):
        self.scene(('a',))
        self.on('a', ago=40)
        self.log.append(self.rc_off('local_a', ago=10))
        self.rc_log(*self.log)
        self.mod._APP_LINES.clear()
        self.assertEqual('owed', self.status('local_a'))

    def test_a_refusal_is_retried_and_stays_listed_until_it_reads_on(self):
        self.scene(('a', 'b'))
        for state in ('question', 'connecting'):
            text = self.check('--report', 'local_a', '--state', state)
            self.assertIn('WAIT', text)
            self.assertEqual('owed', self.status('local_a'))
            with mock.patch.object(self.mod, 'now', return_value=time.time() + 300):
                again = self.check()
            self.assertIn('local_a', again.split('WAIT')[0], 'after a while it is tried again')
        self.on('a')
        self.assertEqual('on', self.status('local_a'))

    def test_a_report_is_a_word_and_the_line_of_the_app_confirms_it(self):
        self.scene(('a',))
        self.check('--report', 'local_a', '--state', 'on')
        self.assertTrue(self.saved_event()['remote_state']['local_a']['reported'])
        self.assertEqual('owed', self.status('local_a'), 'the app wrote no line')
        self.assertIn('la app no lo confirma', self.check())
        self.assertEqual(1, self.run_done())
        self.on('a', ago=0)
        self.assertEqual('on', self.status('local_a'))

    def test_without_a_log_that_shows_it_the_report_is_all_there_is(self):
        self.scene(('a',), remote_had=['local_a'])
        self.check('--report', 'local_a', '--state', 'on')
        self.rc_log()
        self.mod._APP_LINES.clear()
        self.assertEqual('on', self.status('local_a'))

    def test_a_session_whose_record_cannot_be_read_stays_named(self):
        for how in ('{"half', None):
            with self.subTest(how=how):
                self.scene(('a', 'b'))
                self.on('a')
                for path in glob.glob(os.path.join(self.mod.APP_SESSIONS, '*', '*', 'local_b.json')):
                    if how is None:
                        os.remove(path)
                    else:
                        with open(path, 'w') as fh:
                            fh.write(how)
                self.assertEqual('owed', self.status('local_b'))
                self.assertIn('dañado', self.check())
                self.assertEqual(1, self.run_done())
        self.live = set()
        self.assertIsNone(self.status('local_b'), 'no account knows it and nothing runs it: deleted')

    def test_a_session_already_sent_its_notice_and_still_without_it_is_a_difference(self):
        self.scene(('a', 'b'), ago=2 * 3600, remote_had=['local_a', 'local_b'])
        event = self.saved_event()
        event['sessions'] = [{'sessionId': 'local_' + n, 'cliSessionId': n, 'title': n, 'cwd': '/work/demo', 'kind': 'remote',
                              'wake': 'sent', 'sent_at': time.time() - 7000} for n in 'ab']
        self.mod.save(self.mod.EVENT, event)
        self.on('a')
        self.assertEqual('owed', self.status('local_b'))
        check = self.mod.audit_remote(event, self.mod.app_log_since(event['at'] - 600))
        self.assertEqual('difference', check['status'])
        self.assertIn('local_b', check['details'][0])
        self.assertNotIn('local_a', check['details'][0])

    def test_a_claim_does_not_close_the_switch_while_one_is_missing(self):
        for wake in ('time', 'sent', 'cap'):
            with self.subTest(wake=wake):
                self.scene(('a', 'b'), ago=1800, remote_had=['local_a', 'local_b'])
                event = self.saved_event()
                event['sessions'] = [{'sessionId': 'local_' + n, 'cliSessionId': n, 'title': n, 'cwd': '/work/demo',
                                      'kind': 'remote', 'wake': 'sent' if wake == 'sent' else 'deferred',
                                      'why': None if wake == 'sent' else wake, 'sent_at': time.time() - 900} for n in 'ab']
                self.mod.save(self.mod.EVENT, event)
                self.assertIn('remote-check', self.hook_in(self.mod, 'first'))
                self.assertFalse(self.saved_event()['done'])
                self.assertIn('remote-check', self.hook_in(self.mod, 'second'), 'the first one may have died')
                event = dict(self.saved_event(), at=time.time() - 3700)
                self.mod.save(self.mod.EVENT, event)
                self.hook_in(self.mod, 'late')
                self.assertTrue(self.saved_event()['done'], 'the time is over: he is told and it ends')

    def test_a_session_without_a_process_is_not_given_to_the_tool(self):
        self.scene(('a', 'b'))
        self.live = {'local_a'}
        head, _, rest = self.check().partition('SIN PROCESO')
        self.assertIn('local_a', head)
        self.assertNotIn('local_b', head)
        self.assertIn('local_b', rest)

    def test_the_switch_is_not_finished_while_one_is_missing(self):
        self.scene(('a', 'b'))
        self.assertEqual(1, self.run_done())
        self.on('a', 'b')
        self.assertEqual(0, self.run_done(), self.said)

    def run_done(self):
        import argparse
        with mock.patch('sys.stdout', new=base.io.StringIO()) as out:
            code = self.mod.cmd_done(argparse.Namespace(session='claimer', force=False))
        self.said = out.getvalue()
        return code

    def test_after_the_limit_he_is_told_once_by_name_and_the_switch_can_end(self):
        self.scene(('a', 'b'), ago=60)
        self.on('a')
        self.audit()
        self.assertEqual([], self.notes, 'not before the time is over')
        event = self.saved_event()
        event['at'] -= 2 * 3600
        event['claimed_at'] = time.time()
        event['remote_had'] = ['local_a', 'local_b']
        self.mod.save(self.mod.EVENT, event)
        self.audit(), self.audit()
        self.assertEqual(1, len(self.notes), self.mod.rc_view(self.saved_event()))
        self.assertIn('local_b', self.notes[0][1])
        self.assertNotIn('local_a', self.notes[0][1])
        self.assertEqual(0, self.run_done())

    def audit(self):
        event = self.saved_event()
        self.mod._APP_LINES.clear()
        self.mod.audit_notify(event, [self.mod.audit_remote(event, self.mod.app_log_since(event['at'] - 600))])

    def test_one_without_a_process_is_reported_as_still_off_until_it_runs_a_turn(self):
        self.scene(('a', 'b'), remote_had=['local_a', 'local_b'])
        self.live = {'local_a'}
        self.on('a')
        def report():
            self.mod._APP_LINES.clear()
            event = self.saved_event()
            return self.mod.audit_remote(event, self.mod.app_log_since(event['at'] - 600))
        for age, status in ((60, 'unknown'), (2 * 3600, 'difference')):     # being given back; then his to know
            self.mod.save(self.mod.EVENT, dict(self.saved_event(), at=time.time() - age, claimed_at=time.time()))
            check = report()
            self.assertEqual(status, check['status'])
            self.assertIn('local_b', check['details'][0])
            self.assertIn('sin proceso: lo recupera en su próximo turno', check['details'][0])
            self.assertIn('1 de 2', '\n'.join(check['details']))
        self.live.add('local_b')      # its next turn starts its process, and the app links it
        self.on('b', ago=5)
        self.assertEqual('ok', report()['status'])

    def test_paused_projects_and_retired_helpers_are_out_and_said_so(self):
        self.scene(('a', 'b', 'c'))
        self.record('b', title='b', cwd='/work/paused', lastActivityAt=(time.time() - 1800) * 1000)
        self.on('a')
        with mock.patch.object(self.mod, 'paused_project', side_effect=lambda cwd: cwd == '/work/paused'), \
                mock.patch.object(self.mod, 'retired_helpers', return_value={'local_c'}):
            self.assertEqual(['on', 'out', 'out'], [self.status('local_' + n) for n in 'abc'])
            event = self.saved_event()
            check = self.mod.audit_remote(event, self.mod.app_log_since(event['at'] - 600))
            self.assertEqual('ok', check['status'])
            text = '\n'.join(check['details'])
            self.assertIn('2 fuera a propósito', text)
            self.assertIn('proyecto en pausa', text)
            self.assertNotIn('ACTIVA', self.check())

    def test_a_run_of_a_scheduled_task_never_uses_the_tool(self):
        self.scene(('a',))
        with mock.patch.object(self.mod, 'task_run_of', return_value=self.mod.TASK_ID):
            self.assertNotIn('set_remote_control con', self.check())
        self.assertIn('set_remote_control con', self.check())

    def test_every_session_he_opens_gets_what_the_task_could_not_do(self):
        self.scene(('a',))
        self.assertEqual('', self.hook_in(self.mod, 'asks', 'default'), 'there the app would ask him')
        first = self.hook_in(self.mod, 'first')
        self.assertIn('remote-check', first)
        self.assertIn('remote-check', self.hook_in(self.mod, 'second'), 'the first one may have died')
        self.on('a')
        self.assertEqual('', self.hook_in(self.mod, 'third'))

    def hook_in(self, mod, sid, mode='bypassPermissions'):
        payload = base.io.StringIO(json.dumps({'session_id': sid, 'permission_mode': mode}))
        with mock.patch('sys.stdin', payload), mock.patch('sys.stdout', new=base.io.StringIO()) as out, \
                mock.patch.dict(os.environ, CLAUDE_CODE_ENTRYPOINT='claude-desktop'):
            mod.cmd_hook(None)
        return out.getvalue()


for _name in dir(base.AccountSwitchTest):     # the scenes are reused, their tests are not run again
    if _name.startswith('test_') and _name not in vars(RemoteBackTests):
        setattr(RemoteBackTests, _name, None)
