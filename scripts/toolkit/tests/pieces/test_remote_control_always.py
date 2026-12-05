"""Remote Control always on for the sessions of a supervision (option `remote_control_always` of the piece `supervision`).

`supervisor-lock rc` lists the sessions that must have it and keeps what the app's scheduled task reported; `wait` ends
with `RCOFF <n> <ids>` for the sessions that stay off past `rc_off_grace_min`, and the Stop hook blocks the end of the
supervisor's turn at most twice per set. Everything runs in a throwaway HOME with synthetic app records; nothing reads
the machine's own state, and no script can switch Remote Control on (only the app can).
"""
import json
import os
import subprocess
import sys
import time

from scripts.toolkit.tests.pieces import test_supervisor_lock as sl


class Base(sl.TitlesBase):
    def setUp(self):
        super().setUp()
        self.pause_home = self.mkdir('pause')
        self.env.update(SUPERVISOR_SESSIONS_DIR=self.mkdir('cli-sessions'), SUPERVISOR_SELFTEST_NO_REPORT='1',
                        SUPERVISOR_SELFTEST_NO_TITLES='1', SUPERVISOR_SELFTEST_NO_ACTIONS='1',
                        PROJECT_PAUSE_BIN=str(sl.REPO_ROOT / 'global/scripts/project-pause'),
                        PROJECT_PAUSE_HOME=self.pause_home)
        self.record('local_sup', 'Supervisora de demo', titleSource='tool', cliSessionId='cli-sup')
        self.record('local_box', 'Sesión de preguntas de demo', titleSource='tool', cliSessionId='cli-box')
        self.record('local_closer', 'Cierre de sesiones de demo', titleSource='tool', cliSessionId='cli-closer')
        self.record('local_child', 'demo · tarea', titleSource='tool', cliSessionId='cli-child',
                    spawnedFrom={'sessionId': 'local_sup'})
        self.write_config(remote_control_always=True)
        self.take_lock()

    def write_config(self, **values):
        with open(os.path.join(self.config, 'supervision.json'), 'w') as handle:
            json.dump(values, handle)

    def rc(self, *args, check=True):
        r = self.run_cli('rc', *args)
        if check:
            self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def wanted(self):
        return {row['session_id']: row for row in json.loads(self.rc('--json').stdout)['sessions']}

    def report(self, sid, state, *extra):
        return self.rc('--report', sid, '--state', state, *extra, check=False)

    def state_path(self):
        return os.path.join(self.home, '.claude', 'supervisor', 'rc.json')

    def backdate(self, sid, minutes):
        """The session has been off for `minutes` minutes."""
        with open(self.state_path()) as handle:
            data = json.load(handle)
        data['sessions'][sid]['off_since'] = time.time() - minutes * 60
        with open(self.state_path(), 'w') as handle:
            json.dump(data, handle)

    def pause(self):
        with open(os.path.join(self.pause_home, 'demo.json'), 'w') as handle:
            json.dump({'key': 'demo', 'name': 'demo', 'checkout': os.path.realpath(self.repo_dir),
                       'paused_at': '2026-12-01T10:00:00+00:00', 'blocked': []}, handle)


class WantedTest(Base):
    def test_the_option_is_off_by_default(self):
        self.write_config()
        out = json.loads(self.rc('--json').stdout)
        self.assertEqual((out['enabled'], out['sessions']), (False, []))
        self.assertIn('remote_control_always is off', out['notes'][0])
        self.assertIn('NONE', self.rc().stdout)

    def test_every_session_of_the_supervision_is_listed_with_its_role(self):
        rows = self.wanted()
        self.assertEqual({sid: row['role'] for sid, row in rows.items()},
                         {'local_sup': 'supervisor', 'local_box': 'questions', 'local_closer': 'closer',
                          'local_child': 'child'})
        self.assertTrue(all(row['state'] == 'unknown' and not row['declined'] for row in rows.values()))
        self.assertIn('RC local_child child ', self.rc().stdout)

    def test_a_session_that_is_not_of_this_supervision_is_not_listed(self):
        self.record('local_other', 'otra cosa', cliSessionId='cli-other')                       # nobody opened it
        self.record('local_run', 'tarea', cliSessionId='cli-run', scheduledTaskId='reanimar-supervisoras',
                    spawnedFrom={'sessionId': 'local_sup'})                                      # a scheduled run
        self.record('local_old', 'vieja', cliSessionId='cli-old', isArchived=True,
                    spawnedFrom={'sessionId': 'local_sup'})                                      # archived
        self.assertEqual(sorted(self.wanted()), ['local_box', 'local_child', 'local_closer', 'local_sup'])

    def test_a_paused_project_has_nothing_to_turn_on(self):
        self.pause()
        self.assertEqual(self.wanted(), {})

    def test_the_census_shows_what_was_reported(self):
        self.report('local_child', 'off')
        self.report('local_sup', 'on')
        rows = {r['id']: r for r in json.loads(self.run_cli('sessions', '--dir', self.repo_dir, '--json').stdout)}
        self.assertEqual((rows['local_sup']['rc'], rows['local_child']['rc'], rows['local_box']['rc']), ('on', 'off', '?'))
        line = self.run_cli('sessions', '--dir', self.repo_dir).stdout
        self.assertIn('rc=off', line)

    def test_the_census_is_unchanged_with_the_option_off(self):
        self.write_config()
        rows = json.loads(self.run_cli('sessions', '--dir', self.repo_dir, '--json').stdout)
        self.assertTrue(rows and all('rc' not in r for r in rows))
        self.assertNotIn('rc=', self.run_cli('sessions', '--dir', self.repo_dir).stdout)


class ReportTest(Base):
    def test_a_report_records_the_state_and_when_it_went_off(self):
        self.assertEqual(self.report('local_child', 'off').returncode, 0)
        row = self.wanted()['local_child']
        self.assertEqual((row['state'], row['needs_wake']), ('off', False))
        first = row['off_since']
        self.assertIsNotNone(first)
        self.report('local_child', 'off', '--wake')
        row = self.wanted()['local_child']
        self.assertEqual((row['off_since'], row['needs_wake']), (first, True))   # still off since the first time
        self.report('local_child', 'on')
        row = self.wanted()['local_child']
        self.assertEqual((row['state'], row['off_since'], row['needs_wake']), ('on', None, False))

    def test_an_unknown_session_is_refused(self):
        r = self.report('local_nobody', 'off')
        self.assertEqual(r.returncode, 1)
        self.assertIn('NOT-WANTED local_nobody', r.stderr)

    def test_a_report_needs_its_state(self):
        r = self.rc('--report', 'local_child', check=False)
        self.assertEqual(r.returncode, 2)

    def test_a_refusal_is_remembered_for_24_hours_and_cleared_by_an_on(self):
        self.report('local_child', 'off')
        self.assertEqual(self.rc('--declined', 'local_child').returncode, 0)
        self.assertTrue(self.wanted()['local_child']['declined'])
        self.assertIn('declined', self.rc().stdout)
        with open(self.state_path()) as handle:
            data = json.load(handle)
        data['sessions']['local_child']['declined_at'] = time.time() - 25 * 3600
        with open(self.state_path(), 'w') as handle:
            json.dump(data, handle)
        self.assertFalse(self.wanted()['local_child']['declined'])

    def test_a_session_that_is_no_longer_wanted_is_forgotten(self):
        self.report('local_child', 'off')
        self.record('local_child', 'demo · tarea', titleSource='tool', cliSessionId='cli-child', isArchived=True,
                    spawnedFrom={'sessionId': 'local_sup'})
        self.rc('--json')
        with open(self.state_path()) as handle:
            self.assertNotIn('local_child', json.load(handle)['sessions'])


class SignalAndGateTest(Base):
    def setUp(self):
        super().setUp()
        self.write_config(remote_control_always=True, rc_off_grace_min=10)

    def wait(self):
        r = self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--timeout', '3', '--interval', '0.2')
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def stop(self):
        payload = {'hook_event_name': 'Stop', 'session_id': 'cli-sup', 'cwd': self.repo_dir, 'stop_hook_active': False,
                   'last_assistant_message': 'Sigo con la supervisión.',
                   'background_tasks': [{'status': 'running', 'command':
                                         '~/.claude/scripts/supervisor-lock wait --owner local_sup --timeout 600'}]}
        r = self.run_cli('hook', stdin=json.dumps(payload))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        reason = json.loads(r.stdout)['reason'] if r.stdout.strip() else ''
        # the other Stop blocks (a finished child to close, ...) are not this piece's: only its own text counts here
        return reason if 'set_remote_control' in reason else ''

    def off(self, sid, minutes, *extra):
        self.assertEqual(self.report(sid, 'off', *extra).returncode, 0)
        self.backdate(sid, minutes)

    def test_nothing_is_signalled_before_the_grace(self):
        self.off('local_child', 5)
        self.assertNotIn('RCOFF', self.wait())
        self.assertEqual(self.stop(), '')

    def test_a_session_off_past_the_grace_ends_the_wait_with_rcoff_once(self):
        self.off('local_child', 20)
        self.assertIn('RCOFF 1 local_child', self.wait())
        self.assertNotIn('RCOFF', self.wait())   # the same set is announced once
        self.off('local_closer', 20)
        self.assertIn('RCOFF 2 local_child,local_closer', self.wait())

    def test_a_session_that_went_on_again_is_not_signalled(self):
        self.off('local_child', 20)
        self.report('local_child', 'on')
        self.assertNotIn('RCOFF', self.wait())

    def test_a_refused_session_is_not_signalled(self):
        self.off('local_child', 20)
        self.rc('--declined', 'local_child')
        self.assertNotIn('RCOFF', self.wait())
        self.assertEqual(self.stop(), '')

    def test_a_paused_project_is_not_signalled(self):
        self.off('local_child', 20)
        self.pause()
        # a paused project's watcher holds still until the pause ends: it never reports anything
        proc = subprocess.Popen([sys.executable, sl.ENTRY, 'wait', '--dir', self.repo_dir, '--owner', 'local_sup',
                                 '--interval', '0.1', '--timeout', '1'], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, env=self.env, cwd=self.tmp)
        try:
            out, _ = proc.communicate(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, _ = proc.communicate()
        self.assertNotIn('RCOFF', out)
        self.assertEqual(self.stop(), '')   # a pause lets the supervisor end its turn

    def test_the_option_off_signals_and_blocks_nothing(self):
        self.off('local_child', 20)
        self.write_config(remote_control_always=False)
        self.assertNotIn('RCOFF', self.wait())
        self.assertEqual(self.stop(), '')

    def test_the_stop_hook_blocks_twice_per_set_and_names_the_way_out(self):
        self.off('local_child', 20, '--wake')
        first = self.stop()
        self.assertIn('responsabilidad tuya', first)
        self.assertIn('local_child', first)
        self.assertIn('set_remote_control', first)
        self.assertIn('sin proceso', first)
        self.assertIn('supervisor-lock rc --report <id> --state on', first)
        self.assertIn('supervisor-lock rc --declined <id>', first)
        self.assertIn('local_child', self.stop())
        self.assertEqual(self.stop(), '')   # the third time it lets the turn end: the task keeps trying
        self.off('local_closer', 20)
        self.assertIn('local_closer', self.stop())   # another set blocks again

    def test_reporting_it_on_lifts_the_block(self):
        self.off('local_child', 20)
        self.report('local_child', 'on')
        self.assertEqual(self.stop(), '')
