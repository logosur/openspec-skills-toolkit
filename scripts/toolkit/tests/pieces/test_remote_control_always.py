"""Remote Control always on for the sessions of a supervision (option `remote_control_always` of the piece `supervision`).

`supervisor-lock rc` lists the sessions that must have it and keeps what the app's scheduled task reported; `wait` ends
with `RCOFF <n> <ids>` for the sessions that stay off past `rc_off_grace_min`, and the Stop hook blocks the end of the
supervisor's turn at most twice per set. A session reported on that lost its process counts as off at once, and a wake
(a session without a process) passes the memory admission and the cap of a pass. Everything runs in a throwaway HOME
with synthetic app records, CLI process files and a fake `heavy-job`; nothing reads the machine's own state, and no
script can switch Remote Control on (only the app can).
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
        self.cli_dir = self.env['SUPERVISOR_SESSIONS_DIR']
        for sid in ('local_sup', 'local_box', 'local_closer', 'local_child'):
            self.process(sid)
        self.write_config(remote_control_always=True)
        self.take_lock()

    def process(self, sid):
        """The session has a live CLI process (the census column `live`)."""
        with open(os.path.join(self.cli_dir, sid + '.json'), 'w') as handle:
            json.dump({'pid': os.getpid(), 'hostSessionId': sid, 'sessionId': 'cli-' + sid, 'cwd': self.repo_dir,
                       'status': 'idle'}, handle)

    def kill(self, *sids):
        """The sessions lost their process (an app restart): their CLI files are gone."""
        for sid in sids:
            os.remove(os.path.join(self.cli_dir, sid + '.json'))

    def fake_heavy_job(self, code, sleep=0):
        """`heavy-job memory` answers with exit `code` (0 GO, 75 WAIT) after `sleep` s and logs its arguments."""
        self.hj_log = os.path.join(self.tmp, 'heavy-job.log')
        path = os.path.join(self.tmp, 'fake-heavy-job')
        with open(path, 'w') as handle:
            handle.write('#!/usr/bin/env python3\nimport sys, time\n'
                         'if sys.argv[1:2] != ["memory"]:\n    print("{}")\n    sys.exit(0)\n'   # status, queue: idle
                         f'open({self.hj_log!r}, "a").write(" ".join(sys.argv[1:]) + "\\n")\n'
                         f'time.sleep({sleep})\n'
                         f'sys.exit({code})\n')
        os.chmod(path, 0o755)
        self.env['SUPERVISOR_HEAVY_JOB'] = path

    def hj_calls(self):
        if not os.path.exists(self.hj_log):
            return []
        with open(self.hj_log) as handle:
            return handle.read().splitlines()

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

    def settled(self, minutes=5):
        """This supervision first noted a wake to do `minutes` minutes ago: its own first window of the admission is over
        (design D4: a lower wake waits one window after the first note)."""
        key = self.wanted()['local_sup']['lock']
        with open(self.state_path()) as handle:
            data = json.load(handle)
        data['pending'][key] = {'child': time.time()}
        data['noted'][key] = time.time() - minutes * 60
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
        # still off since the first time; --wake is accepted, but the script decides from the process, which is alive
        self.assertEqual((row['off_since'], row['needs_wake'], row['live']), (first, False, True))
        self.kill('local_child')
        self.assertTrue(self.wanted()['local_child']['needs_wake'])
        self.process('local_child')
        self.report('local_child', 'on')
        row = self.wanted()['local_child']
        self.assertEqual((row['state'], row['off_since'], row['needs_wake'], row['lost']), ('on', None, False, False))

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
        self.kill('local_child')
        self.settled()
        first = self.stop()
        self.assertIn('responsabilidad tuya', first)
        self.assertIn('solo lo observa', first)
        self.assertNotIn('lo vuelve a intentar', first)
        self.assertIn('local_child', first)
        self.assertIn('set_remote_control', first)
        self.assertIn('sin proceso', first)
        self.assertIn('supervisor-lock rc --report <id> --state on', first)
        self.assertIn('supervisor-lock rc --declined <id>', first)
        self.assertIn('local_child', self.stop())
        self.assertEqual(self.stop(), '')   # the third time it lets the turn end: RCOFF and the next set remain
        self.off('local_closer', 20)
        self.assertIn('local_closer', self.stop())   # another set blocks again

    def test_reporting_it_on_lifts_the_block(self):
        self.off('local_child', 20)
        self.report('local_child', 'on')
        self.assertEqual(self.stop(), '')


class PreviousReportsTest(Base):
    """An earlier reports session is archived, never given Remote Control (a standing rule of the supervision)."""
    wait, stop, off = SignalAndGateTest.wait, SignalAndGateTest.stop, SignalAndGateTest.off

    def setUp(self):
        super().setUp()
        self.write_config(remote_control_always=True, rc_off_grace_min=10)

    def rotate(self):
        """The reports session is rotated: `local_rold` is replaced by `local_rnew`, which becomes the registered one."""
        self.record('local_rold', 'Informes de la supervisión de demo', cliSessionId='cli-rold',
                    spawnedFrom={'sessionId': 'local_sup'})
        self.record('local_rnew', 'Informes de la supervisión de demo', cliSessionId='cli-rnew',
                    spawnedFrom={'sessionId': 'local_sup'})
        self.process('local_rold')
        self.process('local_rnew')
        for sid in ('local_rold', 'local_rnew'):
            r = self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup', '--reports', sid)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_the_previous_reports_session_is_not_wanted_but_the_current_one_is(self):
        self.rotate()
        rows = self.wanted()
        self.assertIn('local_rnew', rows)
        self.assertEqual(rows['local_rnew']['role'], 'reports')
        self.assertNotIn('local_rold', rows)
        self.assertNotIn('local_rold', self.rc().stdout)

    def test_it_is_not_taken_for_a_child_of_the_supervisor_either(self):
        self.rotate()
        self.assertNotIn('local_rold', [sid for sid, row in self.wanted().items() if row['role'] == 'child'])

    def test_a_remote_control_entry_it_had_before_the_rotation_is_never_signalled(self):
        self.record('local_rold', 'Informes de la supervisión de demo', cliSessionId='cli-rold',
                    spawnedFrom={'sessionId': 'local_sup'})
        self.process('local_rold')
        self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup', '--reports', 'local_rold')
        self.off('local_rold', 20)                      # it was the reports session, off for a long while
        self.assertIn('RCOFF 1 local_rold', self.wait())
        self.record('local_rnew', 'Informes de la supervisión de demo', cliSessionId='cli-rnew',
                    spawnedFrom={'sessionId': 'local_sup'})
        self.process('local_rnew')
        self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup', '--reports', 'local_rnew')
        self.assertNotIn('RCOFF', self.wait())
        self.assertNotIn('responsabilidad tuya', self.stop())   # the end-of-turn block of Remote Control; the archive one differs


class LostAndAdmissionTest(SignalAndGateTest):
    """Remote Control lost with the process, and the memory admission and cap of the wakes (design D3 and D4)."""

    def rc_rows(self):
        return self.wanted()

    def test_a_session_reported_on_that_lost_its_process_is_signalled_without_the_grace(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=30)
        self.report('local_box', 'on')
        self.kill('local_box')   # the app restarted: Remote Control went with the process
        row = self.rc_rows()['local_box']
        self.assertEqual((row['state'], row['lost'], row['needs_wake']), ('off', True, True))
        self.assertIn('RCOFF 1 local_box', self.wait())
        self.assertIn('la sesión de preguntas, id local_box (sin proceso', self.stop())
        rows = {r['id']: r for r in json.loads(self.run_cli('sessions', '--dir', self.repo_dir, '--json').stdout)}
        self.assertEqual(rows['local_box']['rc'], 'off')

    def test_one_he_ordered_to_leave_asleep_is_not_signalled_until_it_has_a_process(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=30)
        self.fake_heavy_job(0)
        folder = os.path.join(self.repo_dir, '.claude', 'toolkit-override')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'supervision.json'), 'w') as handle:
            json.dump({'asleep': ['local_box']}, handle)
        self.report('local_box', 'on')
        self.kill('local_box')
        self.assertNotIn('RCOFF', self.wait())
        self.assertEqual(self.stop(), '')
        self.assertEqual(self.hj_calls(), [])   # no wake of it was even considered
        self.process('local_box')   # he typed in it: a session like any other
        self.assertIn('RCOFF 1 local_box', self.wait())
        self.assertIn('local_box', self.stop())

    def test_off_written_on_a_session_without_a_process_keeps_it_lost(self):
        """The app restarts and the task writes off on every session: that restarts no grace (review defect 1)."""
        self.write_config(remote_control_always=True, rc_off_grace_min=30)
        self.fake_heavy_job(0)
        self.report('local_box', 'on')
        self.kill('local_box')
        self.assertEqual(self.report('local_box', 'off').returncode, 0)   # what the task sees in list_sessions
        row = self.rc_rows()['local_box']
        self.assertEqual((row['state'], row['lost'], row['needs_wake']), ('off', True, True))
        self.assertIn('RCOFF 1 local_box', self.wait())
        self.assertIn('local_box', self.stop())

    def test_a_session_reported_off_without_a_process_is_lost_too(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=30)
        self.fake_heavy_job(0)
        self.kill('local_closer')
        self.report('local_closer', 'off')   # never seen on: no process is enough
        self.settled()
        self.assertIn('RCOFF 1 local_closer', self.wait())

    def test_a_lost_session_woken_again_stays_lost_until_reported_on(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=30)
        self.fake_heavy_job(0)
        self.report('local_box', 'on')
        self.kill('local_box')
        self.report('local_box', 'off')
        self.process('local_box')   # its supervisor woke it; Remote Control is not on yet
        row = self.rc_rows()['local_box']
        self.assertEqual((row['state'], row['lost'], row['needs_wake']), ('off', True, False))
        self.assertIn('RCOFF 1 local_box', self.wait())
        self.assertIn('local_box', self.stop())
        self.report('local_box', 'on')
        self.assertFalse(self.rc_rows()['local_box']['lost'])
        self.assertEqual(self.stop(), '')

    def test_a_live_session_reported_on_is_not_signalled(self):
        self.report('local_box', 'on')
        self.assertNotIn('RCOFF', self.wait())

    def test_memory_wait_wakes_nobody_and_shows_them_deferred(self):
        self.fake_heavy_job(75)
        for sid in ('local_box', 'local_closer', 'local_child'):
            self.off(sid, 20)
        self.kill('local_box', 'local_closer', 'local_child')
        self.assertNotIn('RCOFF', self.wait())
        self.assertEqual(self.stop(), '')
        self.assertTrue(self.hj_calls() and all(c.startswith('memory --need ') for c in self.hj_calls()))
        rows = self.rc_rows()
        self.assertEqual({sid: rows[sid]['deferred'] for sid in ('local_box', 'local_closer', 'local_child')},
                         {'local_box': 'memory', 'local_closer': 'memory', 'local_child': 'memory'})
        self.assertIn('deferred=memory (aplazada por memoria)', self.rc().stdout)
        status = self.run_cli('status', '--dir', self.repo_dir)
        self.assertIn('RC-DEFERRED local_box questions memory: aplazada por memoria', status.stdout)
        shown = json.loads(self.run_cli('status', '--dir', self.repo_dir, '--json').stdout)
        self.assertEqual(sorted(r['session_id'] for r in shown['rc_deferred']), ['local_box', 'local_child', 'local_closer'])
        self.assertIn('rc=off(aplazada por memoria)', self.run_cli('sessions', '--dir', self.repo_dir).stdout)
        with open(self.state_path()) as handle:
            self.assertEqual(json.load(handle)['wakes'], {})   # nothing granted

    def test_memory_go_grants_the_questions_session_first_within_the_cap(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10, rc_wakes_per_pass=1)
        self.fake_heavy_job(0)
        self.off('local_child', 20)
        self.off('local_box', 20)
        self.kill('local_box', 'local_child')
        self.assertIn('RCOFF 1 local_box', self.wait())
        self.assertEqual(self.hj_calls()[0], 'memory --need 3')
        rows = self.rc_rows()
        self.assertEqual((rows['local_box']['deferred'], rows['local_child']['deferred']), (None, 'cap'))
        block = self.stop()
        self.assertIn('local_box', block)
        self.assertNotIn('local_child', block)

    def fake_wake_budget(self, grants):
        """A heavy-job whose `memory` says GO and whose `wake-admit` grants `grants` targets in all, logging its calls."""
        self.wake_left = os.path.join(self.tmp, 'wake-left')
        self.wake_log = os.path.join(self.tmp, 'wake-log')
        with open(self.wake_left, 'w') as handle:
            handle.write(str(grants))
        path = os.path.join(self.tmp, 'fake-wake-heavy-job')
        with open(path, 'w') as handle:
            handle.write('#!/usr/bin/env python3\nimport json, sys\n'
                         'args = sys.argv[1:]\n'
                         'if args[:1] == ["memory"]:\n    sys.exit(0)\n'
                         'if args[:1] != ["wake-admit"]:\n    print("{}")\n    sys.exit(0)\n'
                         f'open({self.wake_log!r}, "a").write(" ".join(args) + "\\n")\n'
                         'targets = [t for t in args[args.index("--target") + 1:] if not t.startswith("--")]\n'
                         f'left = int(open({self.wake_left!r}).read())\n'
                         'rows = []\n'
                         'for t in targets:\n'
                         '    ok = left > 0\n'
                         '    left -= ok\n'
                         '    rows.append({"target": t, "verdict": "GRANT" if ok else "WAIT", "reason": "ok" if ok else "budget"})\n'
                         f'open({self.wake_left!r}, "w").write(str(left))\n'
                         'print(json.dumps({"enabled": True, "results": rows}))\n')
        os.chmod(path, 0o755)
        self.env['SUPERVISOR_WAKE_BUDGET'] = path

    def test_the_wake_budget_grants_the_wakes_of_a_pass_in_turns(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10, rc_wakes_per_pass=5)
        self.fake_wake_budget(1)
        for sid in ('local_box', 'local_closer', 'local_child'):
            self.off(sid, 20)
        self.kill('local_box', 'local_closer', 'local_child')
        self.settled()
        self.wait()
        rows = self.rc_rows()
        granted = [sid for sid in ('local_box', 'local_closer', 'local_child') if rows[sid]['deferred'] is None]
        self.assertEqual(granted, ['local_box'], rows)   # the questions session first, the budget grants one
        self.assertEqual({rows[sid]['deferred'] for sid in ('local_closer', 'local_child')}, {'memory'})
        with open(self.state_path()) as handle:
            self.assertEqual(sorted(json.load(handle)['wakes']), ['local_box'], 'a refused wake keeps no place in the pass')
        with open(self.wake_log) as handle:
            self.assertIn('--source rc --target local_box local_closer local_child', handle.read())
        with open(self.wake_left, 'w') as handle:   # the next window of the budget
            handle.write('2')
        with open(self.state_path()) as handle:
            data = json.load(handle)
        data['wakes'] = {sid: stamp - 6 * 60 for sid, stamp in data['wakes'].items()}   # the pass of the cap is over
        with open(self.state_path(), 'w') as handle:
            json.dump(data, handle)
        self.wait()
        again = self.rc_rows()
        self.assertEqual([sid for sid in ('local_closer', 'local_child') if again[sid]['deferred'] is None],
                         ['local_closer', 'local_child'], again)

    def test_a_session_with_a_process_asks_the_budget_for_nothing_and_spends_nothing(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10, rc_wakes_per_pass=5)
        self.fake_wake_budget(1)
        self.off('local_box', 20)     # off, but its process is alive: switching it on starts nothing
        self.off('local_child', 20)
        self.kill('local_child')
        self.settled()
        self.wait()
        with open(self.wake_log) as handle:
            asked = handle.read()
        self.assertIn('--target local_child', asked)
        self.assertNotIn('local_box', asked)
        with open(self.wake_left) as handle:
            self.assertEqual(handle.read(), '0', 'the single grant went to the cold session')
        self.assertIsNone(self.rc_rows()['local_child']['deferred'])

    def test_a_cold_session_without_a_grant_is_deferred_and_a_live_one_is_not_touched(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10, rc_wakes_per_pass=5)
        self.fake_wake_budget(0)
        self.off('local_box', 20)
        self.off('local_child', 20)
        self.kill('local_child')
        self.settled()
        self.wait()
        rows = self.rc_rows()
        self.assertEqual(rows['local_child']['deferred'], 'memory')
        self.assertIsNone(rows['local_box']['deferred'])

    def fake_approval(self, verdicts):
        from scripts.toolkit.tests.pieces._fake_approval import FakeApproval
        self.approval = FakeApproval(self.tmp)
        self.approval.verdicts(verdicts)
        self.env['SUPERVISOR_RESUME_APPROVAL'] = self.approval.path

    def test_a_wake_the_resume_approval_holds_is_deferred_and_gives_back_its_place(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10, rc_wakes_per_pass=5)
        self.fake_heavy_job(0)
        self.fake_approval({'local_closer': ['WAIT approval', '400 000 tokens']})
        for sid in ('local_box', 'local_closer'):
            self.off(sid, 20)
        self.kill('local_box', 'local_closer')
        self.settled()
        self.wait()
        rows = self.rc_rows()
        self.assertIsNone(rows['local_box']['deferred'])
        self.assertEqual('approval', rows['local_closer']['deferred'])
        with open(self.state_path()) as handle:
            self.assertEqual(['local_box'], sorted(json.load(handle)['wakes']), 'a held wake keeps no place in the pass')
        call = self.approval.admits()[0]['args']
        self.assertIn('--peek', call)
        self.assertEqual('rc', call[call.index('--source') + 1])
        self.approval.verdicts({})   # his yes came
        self.wait()
        self.assertIsNone(self.rc_rows()['local_closer']['deferred'])

    def test_a_wake_waiting_for_approval_never_spends_a_grant_of_the_wake_budget(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10, rc_wakes_per_pass=5)
        self.fake_wake_budget(5)
        self.fake_approval({'local_closer': ['WAIT approval', '400 000 tokens']})
        for sid in ('local_box', 'local_closer'):
            self.off(sid, 20)
        self.kill('local_box', 'local_closer')
        self.settled()
        self.wait()
        with open(self.wake_log) as handle:
            asked = handle.read()
        self.assertIn('--target local_box', asked)
        self.assertNotIn('local_closer', asked)   # the budget is asked only for what the approval let through
        with open(self.wake_left) as handle:
            self.assertEqual('4', handle.read(), 'one grant spent, for the session he did not have to approve')
        self.assertEqual('approval', self.rc_rows()['local_closer']['deferred'])

    def test_the_end_of_turn_hook_asks_the_approval_and_names_only_the_sessions_it_grants(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10, rc_wakes_per_pass=5)
        self.fake_heavy_job(0)
        self.fake_approval({'local_box': ['WAIT approval', '400 000 tokens']})
        self.off('local_box', 20)
        self.kill('local_box')
        self.settled()
        self.assertEqual('', self.stop(), 'the hook must not name a stopped session whose resume he has not approved')
        call = self.approval.admits()[0]['args']
        self.assertIn('--peek', call)
        self.assertEqual('rc', call[call.index('--source') + 1])
        self.assertEqual('approval', self.rc_rows()['local_box']['deferred'])
        self.approval.verdicts({})   # his yes came
        self.assertIn('local_box', self.stop())

    def test_the_end_of_turn_hook_fails_closed_when_the_approval_is_broken(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10, rc_wakes_per_pass=5)
        self.fake_heavy_job(0)
        self.fake_approval({})
        self.approval.config(crash=True)
        self.off('local_box', 20)
        self.kill('local_box')
        self.settled()
        self.assertEqual('', self.stop())
        self.assertEqual('approval', self.rc_rows()['local_box']['deferred'])

    def test_the_approval_off_leaves_the_rc_wakes_alone(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10, rc_wakes_per_pass=5)
        self.fake_heavy_job(0)
        self.fake_approval({'local_box': ['WAIT approval', 'tokens']})
        self.env['SUPERVISOR_RESUME_APPROVAL'] = 'off'
        self.off('local_box', 20)
        self.kill('local_box')
        self.settled()
        self.wait()
        self.assertIsNone(self.rc_rows()['local_box']['deferred'])
        self.assertEqual([], self.approval.calls())

    def test_the_cap_is_kept_across_calls_in_the_same_pass(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10, rc_wakes_per_pass=1)
        self.fake_heavy_job(0)
        self.off('local_box', 20)
        self.kill('local_box')
        self.assertIn('RCOFF 1 local_box', self.wait())
        self.off('local_closer', 20)
        self.kill('local_closer')
        self.assertNotIn('local_closer', self.wait())   # the pass already granted its one wake
        self.assertEqual(self.rc_rows()['local_closer']['deferred'], 'cap')
        with open(self.state_path()) as handle:
            data = json.load(handle)
        data['wakes'] = {sid: stamp - 6 * 60 for sid, stamp in data['wakes'].items()}   # the pass is over
        with open(self.state_path(), 'w') as handle:
            json.dump(data, handle)
        self.process('local_box')   # meanwhile the supervisor woke the questions session and switched it on
        self.report('local_box', 'on')
        self.settled()
        block = self.stop()
        self.assertIn('local_closer', block)
        self.assertNotIn('local_box', block)

    def test_a_session_with_a_process_needs_no_memory(self):
        self.fake_heavy_job(75)
        self.off('local_child', 20)
        self.assertIn('RCOFF 1 local_child', self.wait())
        self.assertEqual(self.hj_calls(), [])

    def test_without_heavy_job_there_is_no_admission(self):
        self.env['SUPERVISOR_HEAVY_JOB'] = os.path.join(self.tmp, 'absent-heavy-job')
        self.off('local_child', 20)
        self.kill('local_child')
        self.settled()
        self.assertIn('RCOFF 1 local_child', self.wait())

    def test_the_option_off_calls_no_heavy_job(self):
        self.fake_heavy_job(75)
        self.off('local_child', 20)
        self.kill('local_child')
        self.write_config(remote_control_always=False)
        self.assertNotIn('RCOFF', self.wait())
        self.assertEqual(self.stop(), '')
        self.assertEqual(self.hj_calls(), [])
        self.assertNotIn('RC-DEFERRED', self.run_cli('status', '--dir', self.repo_dir).stdout)


ADMIT_DRIVER = sl.LOADER + """
import json, time
rc = load('sl_entry')._module('rc')
time.sleep(max(0.0, float(sys.argv[2]) - time.time()))   # every process starts its admission at the same moment
rows = [{'session_id': sid, 'role': 'child', 'needs_wake': True} for sid in sys.argv[3].split(',')]
print(json.dumps([r['session_id'] for r in rc.admit(rows)]))
"""


class AtomicCapTest(Base):
    """The machine-wide cap holds with many supervisors admitting at once (review defect 2)."""

    def test_ten_processes_at_once_grant_and_record_exactly_the_cap(self):
        cap = 3
        self.write_config(remote_control_always=True, rc_wakes_per_pass=cap)
        self.fake_heavy_job(0)
        start = time.time() + 2.0
        procs = [subprocess.Popen([sys.executable, '-c', ADMIT_DRIVER, sl.ENTRY, repr(start), f'p{n}_a,p{n}_b'],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env, cwd=self.tmp)
                 for n in range(10)]
        granted = []
        for proc in procs:
            out, err = proc.communicate(timeout=60)
            self.assertEqual(proc.returncode, 0, err)
            granted += json.loads(out)
        with open(self.state_path()) as handle:
            recorded = json.load(handle)['wakes']
        self.assertEqual(len(granted), cap, granted)
        self.assertEqual(sorted(recorded), sorted(granted))


SIMULATION = sl.LOADER + """
import json
rc = load('sl_entry')._module('rc')


def simulate(backs, aux, verdict='GO', cap=2, window=120, poll=120, turn=60, horizon=3 * 3600, since=None):
    \"\"\"Second at which each session has Remote Control on again, with the real admission (`rc.decide`) and a fake
    clock. `backs`: second each supervisor's first admission runs (then its watcher every `poll` s); `since`: second each
    supervisor has a process (default: the same second, the revive turn calls the admission at once); every supervision has a questions session and `aux[key]` auxiliaries (closing session, children), all
    without a process. A granted session is woken and switched on one turn later.\"\"\"
    data = {'sessions': {}, 'blocks': {}, 'wakes': {}, 'pending': {}, 'noted': {}}
    rows = {k: [{'session_id': f'{k}-q', 'role': 'questions', 'needs_wake': True}]
               + [{'session_id': f'{k}-a{i}', 'role': 'closer' if i == 0 else 'child', 'needs_wake': True}
                  for i in range(aux[k])] for k in backs}
    granted = {}
    for t, k in sorted((t, k) for k, b in backs.items() for t in range(b, horizon, poll)):
        left = sorted((r for r in rows[k] if r['session_id'] not in granted), key=rc.wake_order)
        if not left:
            data['pending'].pop(k, None)
            continue
        seen = rc.live_grants(data, t, window)
        covered = min(max(0, cap - len(seen)), len([r for r in left if r['session_id'] not in seen]))
        decided = rc.decide(data, left, t, verdict if covered else None, covered, cap, window, k)
        granted.update({r['session_id']: t for r in left if decided[r['session_id']] is None and r['session_id'] not in granted})
    on = {sid: t + turn for sid, t in granted.items()}
    questions = [on.get(f'{k}-q') for k in backs]
    aux_on = [on.get(f'{k}-a{i}') for k in backs for i in range(aux[k])]
    since = since or backs
    own = [on.get(f'{k}-q') - since[k] if f'{k}-q' in on else None for k in backs]
    return {'questions_min': None if None in questions else max(questions) / 60,
            'from_process_min': None if None in own else max(own) / 60,
            'aux_min': None if None in aux_on else max(aux_on) / 60, 'granted': len(granted)}


keys = [f's{i}' for i in range(10)]
aux = {k: 1 if k == 's9' else 2 for k in keys}             # 10 questions sessions and 19 auxiliaries
back_at_once = {k: 6 * i for i, k in enumerate(keys)}      # every supervisor back when the app returns
two_late = dict(back_at_once, s8=900, s9=906)              # two of them woken by the revive task at minute 15
all_late = {k: 900 + 6 * i for i, k in enumerate(keys)}    # every one woken by the task at minute 15 (known limit)
late = lambda minutes: simulate({k: b + 60 * minutes for k, b in back_at_once.items()}, aux, since=back_at_once)
print(json.dumps({'at_once': simulate(back_at_once, aux), 'two_late': simulate(two_late, aux),
                  'all_late': simulate(all_late, aux), 'wait': simulate(back_at_once, aux, verdict='WAIT'),
                  'first_pass_after': {str(m): late(m) for m in (0, 2, 3, 4, 5)}}))
"""


class PriorityTest(Base):
    """Priority across the machine and the time objective (review defect 3, design D5): about 9 minutes from the moment
    a supervisor has a process plus the time until its first admission pass, so less than 12.5 only when that pass comes
    within about 3.5 minutes; between about 10 and about 25 minutes from the return of the app, because the supervisors
    that stayed dead are woken only by the task of the app, which runs every 15 minutes. Both with `revive_max_per_pass` 0."""

    def test_the_questions_sessions_are_back_within_12_5_minutes_of_their_supervisors(self):
        out = json.loads(self.python(SIMULATION))
        # from the moment the supervisors have a process: every supervisor back at once, two woken by the task at minute
        # 15, and all of them woken by it
        self.assertLess(out['at_once']['questions_min'], 12.5)
        self.assertLess(out['two_late']['questions_min'] - 15, 12.5)
        self.assertLess(out['all_late']['questions_min'] - 15, 12.5)
        # from the return of the app: about 10 minutes at best, about 25 at worst (the task of the app runs every 15)
        self.assertLess(out['at_once']['questions_min'], 11)
        self.assertGreater(out['all_late']['questions_min'], 15 + 5)
        self.assertLess(out['all_late']['questions_min'], 26)
        self.assertIsNotNone(out['at_once']['aux_min'])   # the auxiliaries come back too, after the questions sessions
        self.assertGreater(out['at_once']['aux_min'], out['at_once']['questions_min'])
        self.assertEqual(out['wait']['granted'], 0)       # memory WAIT: nobody is woken

    def test_the_12_5_minute_bound_holds_only_while_the_first_admission_comes_soon_enough(self):
        """Third review: the bound counts from the supervisor having a process, and the count is about 9 minutes plus the
        minutes until its first admission pass (the end of its revive turn); past about 3.5 minutes it no longer holds."""
        later = json.loads(self.python(SIMULATION))['first_pass_after']
        self.assertAlmostEqual(later['0']['from_process_min'], 9.0, delta=0.5)
        for minutes in (0, 2, 3):
            self.assertLess(later[str(minutes)]['from_process_min'], 12.5, minutes)
        for minutes in (4, 5):
            self.assertGreater(later[str(minutes)]['from_process_min'], 12.5, minutes)
        self.assertAlmostEqual(later['5']['from_process_min'] - later['0']['from_process_min'], 5.0, delta=0.5)

    def test_a_lower_wake_waits_for_another_supervisions_questions_session(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10)
        self.fake_heavy_job(0)
        self.off('local_child', 20)
        self.off('local_box', 20)
        self.kill('local_child', 'local_box')
        with open(self.state_path()) as handle:
            data = json.load(handle)
        data['pending'] = {'other-project': {'questions': time.time()}}   # another supervision waits for its questions
        with open(self.state_path(), 'w') as handle:
            json.dump(data, handle)
        block = self.stop()
        self.assertIn('local_box', block)          # a questions session is never held back
        self.assertNotIn('local_child', block)
        rows = self.wanted()
        self.assertEqual(rows['local_child']['deferred'], 'priority')
        self.assertIn('antes va la sesión de preguntas de otra supervisión', self.rc().stdout)
        with open(self.state_path()) as handle:
            data = json.load(handle)
        data['pending']['other-project']['questions'] = time.time() - 7 * 60   # three windows later the note is stale
        with open(self.state_path(), 'w') as handle:
            json.dump(data, handle)
        self.settled()   # and this supervision's own first window is over too
        self.assertIn('local_child', self.stop())

    def off(self, sid, minutes):
        self.assertEqual(self.report(sid, 'off').returncode, 0)
        self.backdate(sid, minutes)

    def stop(self):
        return SignalAndGateTest.stop(self)


FIRST_PASS_DRIVER = sl.LOADER + """
import json, time
rc = load('sl_entry')._module('rc')
time.sleep(max(0.0, float(sys.argv[2]) - time.time()))   # every supervision starts its first pass at the same moment
key = sys.argv[3]
rows = [{'session_id': key + '-q', 'role': 'questions', 'needs_wake': True},
        {'session_id': key + '-c', 'role': 'closer', 'needs_wake': True}]
print(json.dumps([r['session_id'] for r in rc.admit(rows, key=key)]))
"""


class FirstPassTest(Base):
    """On the first pass of the machine no supervision takes a lower wake while the others may still have to note their
    questions sessions (second review, defect 4; design D4)."""

    def test_ten_supervisions_at_once_grant_only_questions_sessions(self):
        self.write_config(remote_control_always=True, rc_wakes_per_pass=2)
        self.fake_heavy_job(0)
        start = time.time() + 2.0
        procs = [subprocess.Popen([sys.executable, '-c', FIRST_PASS_DRIVER, sl.ENTRY, repr(start), f's{n}'],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env, cwd=self.tmp)
                 for n in range(10)]
        granted = []
        for proc in procs:
            out, err = proc.communicate(timeout=60)
            self.assertEqual(proc.returncode, 0, err)
            granted += json.loads(out)
        with open(self.state_path()) as handle:
            data = json.load(handle)
        self.assertEqual(len(granted), 2, granted)
        self.assertTrue(all(sid.endswith('-q') for sid in granted), granted)   # no closing session while questions wait
        self.assertEqual(sorted(data['wakes']), sorted(granted))
        self.assertEqual(sorted(data['noted']), sorted(f's{n}' for n in range(10)))   # all ten noted their wait

    def test_a_lone_supervision_still_wakes_its_auxiliaries_after_one_window(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10)
        self.fake_heavy_job(0)
        self.report('local_child', 'on')
        self.kill('local_child')
        self.assertNotIn('RCOFF', SignalAndGateTest.wait(self))        # first pass: it waits one window
        self.assertEqual(self.wanted()['local_child']['deferred'], 'settle')
        self.assertIn('aplazada: una pasada de espera', self.rc().stdout)
        self.assertEqual(SignalAndGateTest.stop(self), '')
        key = self.wanted()['local_sup']['lock']
        with open(self.state_path()) as handle:
            data = json.load(handle)
        data['noted'][key] = time.time() - 130                          # a window (120 s) has passed
        with open(self.state_path(), 'w') as handle:
            json.dump(data, handle)
        self.assertIn('RCOFF 1 local_child', SignalAndGateTest.wait(self))
        self.assertIsNone(self.wanted()['local_child']['deferred'])

    def test_a_questions_session_never_waits_the_window(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10)
        self.fake_heavy_job(0)
        self.report('local_box', 'on')
        self.kill('local_box')
        self.assertIn('RCOFF 1 local_box', SignalAndGateTest.wait(self))

    def test_a_pending_note_dated_in_the_future_holds_nobody_back(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10)
        self.fake_heavy_job(0)
        self.report('local_child', 'on')
        self.kill('local_child')
        self.settled()
        with open(self.state_path()) as handle:
            data = json.load(handle)
        data['pending']['other-project'] = {'questions': time.time() + 3600}   # a stamp from the future: invalid
        with open(self.state_path(), 'w') as handle:
            json.dump(data, handle)
        self.assertIn('RCOFF 1 local_child', SignalAndGateTest.wait(self))
        with open(self.state_path()) as handle:
            self.assertNotIn('other-project', json.load(handle)['pending'])    # and it is dropped


FUTURE_STAMPS = sl.LOADER + """
import json, time
rc = load('sl_entry')._module('rc')
now = time.time()
data = {'wakes': {'far': now + 3600, 'near': now + 5, 'old': now - 500, 'bad': 'x'},
        'pending': {'k': {'questions': now - 10}, 'gone': {'questions': now - 10}},
        'noted': {'k': now + 3600, 'gone': now - 10}}
live = sorted(rc.live_grants(data, now, 120))
rc.pending_notes(data, now, 120)
print(json.dumps({'live': live, 'noted': sorted(data['noted']),
                  'signal_future': rc.signal_due({'signaled_at': now + 3600}, now),
                  'signal_recent': rc.signal_due({'signaled_at': now - 60}, now),
                  'signal_never': rc.signal_due({}, now)}))
"""


class FutureStampsTest(Base):
    """Third review, minors: a stamp dated in the future (a clock that stepped back, a bad write) is invalid and holds
    nothing: not a grant that fills a place of the cap, not the date a supervision first noted its wakes, and not a
    signal that silences the next one."""

    def test_future_stamps_are_invalid(self):
        out = json.loads(self.python(FUTURE_STAMPS))
        # a grant a little ahead of now counts (another process took it a moment later); one far ahead is dropped
        self.assertEqual(out['live'], ['near'])
        # `noted` dated in the future is dropped even while the supervision has a note; a valid one stays
        self.assertEqual(out['noted'], ['gone'])
        self.assertTrue(out['signal_future'])
        self.assertFalse(out['signal_recent'])
        self.assertTrue(out['signal_never'])


class HookBudgetTest(Base):
    """The end-of-turn hook stays far under its 4 s cut with a slow `heavy-job` (review defect 4)."""

    def setUp(self):
        super().setUp()
        self.write_config(remote_control_always=True, rc_off_grace_min=10)

    off = PriorityTest.off
    stop = SignalAndGateTest.stop

    def test_a_slow_heavy_job_costs_the_hook_one_second_at_most(self):
        self.fake_heavy_job(0, sleep=6)
        self.off('local_box', 20)
        self.kill('local_box')
        started = time.monotonic()
        block = self.stop()
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 2.5)
        self.assertEqual(block, '')                       # no answer: UNKNOWN, neither a block nor a proposal
        self.assertEqual(self.wanted()['local_box']['deferred'], 'memory')
        with open(self.state_path()) as handle:
            self.assertNotIn('memory', json.load(handle))   # the short query's UNKNOWN is not cached for the watcher
        asked = len(self.hj_calls())
        for command in ('status', 'sessions'):   # they only read what the last admission stored
            started = time.monotonic()
            r = self.run_cli(command, '--dir', self.repo_dir)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertLess(time.monotonic() - started, 2.5, command)
        self.assertEqual(len(self.hj_calls()), asked)

    def test_the_hook_uses_the_watchers_fresh_verdict(self):
        self.fake_heavy_job(0, sleep=6)
        self.off('local_box', 20)
        self.kill('local_box')
        with open(self.state_path()) as handle:
            data = json.load(handle)
        data['memory'] = {'at': time.time(), 'need': 6, 'verdict': 'GO'}   # the watcher asked for two wakes a moment ago
        with open(self.state_path(), 'w') as handle:
            json.dump(data, handle)
        started = time.monotonic()
        self.assertIn('local_box', self.stop())
        self.assertLess(time.monotonic() - started, 2.5)
        self.assertEqual(self.hj_calls(), [])

    def test_one_report_call_records_several_sessions(self):
        r = self.rc('--report', 'local_box=on', 'local_child=off', 'local_closer=off')
        self.assertEqual(r.stdout.split(), ['recorded', 'local_box', 'recorded', 'local_child', 'recorded', 'local_closer'])
        rows = self.wanted()
        self.assertEqual([rows[s]['state'] for s in ('local_box', 'local_child', 'local_closer')], ['on', 'off', 'off'])
        r = self.rc('--report', 'local_box', 'local_nobody', '--state', 'off', check=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn('NOT-WANTED local_nobody', r.stderr)
        self.assertEqual(self.wanted()['local_box']['state'], 'off')   # the known one is still recorded
        self.assertEqual(self.rc('--report', 'local_box', check=False).returncode, 2)

    def test_the_task_reports_every_session_in_one_call(self):
        task = (sl.REPO_ROOT / 'global/scheduled-tasks/reanimar-supervisoras/SKILL.md').read_text(encoding='utf-8')
        self.assertIn('rc --report <session_id>=on <session_id>=off', task)


class BlockBudgetTest(Base):
    """The end-of-turn block names each session at most twice per window, whatever the set (review defect 5)."""

    def setUp(self):
        super().setUp()
        self.write_config(remote_control_always=True, rc_off_grace_min=10)

    off = PriorityTest.off
    stop = SignalAndGateTest.stop

    def edit_state(self, change):
        with open(self.state_path()) as handle:
            data = json.load(handle)
        change(data)
        with open(self.state_path(), 'w') as handle:
            json.dump(data, handle)

    def test_memory_that_goes_go_and_wait_does_not_restart_the_count(self):
        self.off('local_child', 20)               # live and off past the grace: always in the set
        self.off('local_box', 20)
        self.kill('local_box')                    # needs a wake: in the set only when memory says GO
        named = {'local_child': 0, 'local_box': 0}
        blocks = 0
        for phase in range(6):
            self.fake_heavy_job(0 if phase % 2 == 0 else 75)
            self.edit_state(lambda data: (data.pop('memory', None), data['wakes'].clear()))   # a new pass, a new verdict
            block = self.stop()
            blocks += bool(block)
            for sid in named:
                named[sid] += sid in block
        self.assertEqual(named, {'local_child': 2, 'local_box': 2})
        self.assertLessEqual(blocks, 4)

    def test_the_count_starts_again_after_the_window(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10, rc_block_window_min=30)
        self.off('local_child', 20)
        self.assertIn('local_child', self.stop())
        self.assertIn('local_child', self.stop())
        self.assertEqual(self.stop(), '')
        self.edit_state(lambda data: data['blocks'].update(
            {key: {sid: [t - 31 * 60 for t in ts] for sid, ts in kept.items()} for key, kept in data['blocks'].items()}))
        self.assertIn('2 veces cada 30 minutos', self.stop())


class EpisodeTest(Base):
    """`RCOFF` is one signal per episode of loss, not per set of sessions for 48 hours (second review, defect 1), and a
    pass takes no grant of the cap that no signal or block uses."""

    def setUp(self):
        super().setUp()
        self.write_config(remote_control_always=True, rc_off_grace_min=10, rc_wakes_per_pass=1)
        self.fake_heavy_job(0)

    off = PriorityTest.off
    stop = SignalAndGateTest.stop
    wait = SignalAndGateTest.wait
    edit_state = BlockBudgetTest.edit_state

    def grants(self):
        with open(self.state_path()) as handle:
            return json.load(handle)['wakes']

    def test_a_second_loss_of_the_same_session_signals_again_at_once(self):
        self.report('local_box', 'on')
        self.kill('local_box')                                   # the app died
        self.assertIn('RCOFF 1 local_box', self.wait())
        self.assertNotIn('RCOFF', self.wait())                   # the same episode: said once
        self.process('local_box')                                # woken and switched on by its supervisor
        self.report('local_box', 'on')
        self.assertNotIn('RCOFF', self.wait())
        self.kill('local_box')                                   # the app died again, within the 48 hours
        self.edit_state(lambda data: data['wakes'].clear())      # (the pass of the first signal is over)
        self.assertIn('RCOFF 1 local_box', self.wait())

    def test_a_session_seen_recovered_by_the_watcher_ends_its_episode(self):
        self.report('local_box', 'on')
        self.kill('local_box')
        self.assertIn('RCOFF 1 local_box', self.wait())
        self.report('local_box', 'on')                           # reported on while it still has no process: not recovered
        self.process('local_box')                                # now it has one: the watcher sees it recovered
        self.assertNotIn('RCOFF', self.wait())
        self.kill('local_box')
        self.edit_state(lambda data: data['wakes'].clear())
        self.assertIn('RCOFF 1 local_box', self.wait())

    def test_an_open_episode_is_repeated_only_after_the_resignal_period(self):
        self.report('local_box', 'on')
        self.kill('local_box')
        self.assertIn('RCOFF 1 local_box', self.wait())
        self.edit_state(lambda data: data['sessions']['local_box'].update(signaled_at=time.time() - 29 * 60))
        self.assertNotIn('RCOFF', self.wait())                   # under rc_resignal_min (30): quiet
        self.edit_state(lambda data: data['sessions']['local_box'].update(signaled_at=time.time() - 31 * 60))
        self.assertIn('RCOFF 1 local_box', self.wait())          # the episode is still open: said again
        self.assertNotIn('RCOFF', self.wait())

    def test_a_resignal_of_zero_never_repeats_it(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10, rc_wakes_per_pass=1, rc_resignal_min=0)
        self.report('local_box', 'on')
        self.kill('local_box')
        self.assertIn('RCOFF 1 local_box', self.wait())
        self.edit_state(lambda data: data['sessions']['local_box'].update(signaled_at=time.time() - 5 * 3600))
        self.assertNotIn('RCOFF', self.wait())

    def test_a_silent_pass_takes_no_place_of_the_cap(self):
        self.report('local_box', 'on')
        self.kill('local_box')
        self.assertIn('RCOFF 1 local_box', self.wait())
        self.assertEqual(sorted(self.grants()), ['local_box'])
        self.edit_state(lambda data: data['wakes'].clear())      # the pass is over; the session still has no process
        for _ in range(3):
            self.assertNotIn('RCOFF', self.wait())
            self.assertEqual(self.grants(), {})                  # nothing was granted for a signal that never came out

    def test_a_session_that_used_its_blocks_takes_no_grant_in_the_hook(self):
        self.report('local_box', 'on')
        self.kill('local_box')
        self.assertIn('local_box', self.stop())
        self.assertIn('local_box', self.stop())
        self.edit_state(lambda data: data['wakes'].clear())
        self.assertEqual(self.stop(), '')                        # its third block is not allowed in the window
        self.assertEqual(self.grants(), {})                      # so the pass took nothing for it

    def test_a_loss_right_after_an_on_report_with_a_process_signals_again(self):
        """Third review, `record()`: the report that finds the session on and with a process ends its episode at once,
        so a loss before the watcher runs again is a new episode (the watcher's own close never ran in between)."""
        self.report('local_box', 'on')
        self.kill('local_box')
        self.assertIn('RCOFF 1 local_box', self.wait())
        self.process('local_box')                                # woken, switched on and reported on, in one go
        self.report('local_box', 'on')
        self.kill('local_box')                                   # lost again before the watcher is rearmed
        self.edit_state(lambda data: data['wakes'].clear())
        self.assertIn('RCOFF 1 local_box', self.wait())

    def test_a_pass_admits_only_the_sessions_it_is_due_to_signal(self):
        """Third review, `events()`: a session signalled and never woken (its episode is open, the window is over) takes no
        grant of the cap in a pass where another one is newly lost; only the one that gets its signal does."""
        self.write_config(remote_control_always=True, rc_off_grace_min=10, rc_wakes_per_pass=2)
        self.report('local_box', 'on')
        self.kill('local_box')
        self.assertIn('RCOFF 1 local_box', self.wait())
        self.edit_state(lambda data: (data['wakes'].clear(),
                                      data['noted'].update({k: t - 200 for k, t in data['noted'].items()})))
        self.report('local_closer', 'on')
        self.kill('local_closer')
        self.settled()
        self.assertIn('local_closer', self.wait())
        self.assertEqual(sorted(self.grants()), ['local_closer'])

    def test_a_quiet_session_with_a_process_is_named_with_a_new_one(self):
        self.off('local_child', 20)
        self.assertIn('RCOFF 1 local_child', self.wait())
        self.kill('local_closer')
        self.report('local_closer', 'on')
        self.settled()
        self.assertIn('RCOFF 2 local_child,local_closer', self.wait())


class DeadSupervisorTextTest(Base):
    """The wake-up text of a dead supervisor asks for the Remote Control check in the same turn (design D5)."""

    def dead_message(self):
        self.kill('local_sup')
        folder = os.path.join(self.home, '.claude', 'supervisor', 'locks')
        (name,) = os.listdir(folder)
        path = os.path.join(folder, name)
        with open(path) as handle:
            lock = json.load(handle)
        lock['heartbeat'] = time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(time.time() - 7200))
        with open(path, 'w') as handle:
            json.dump(lock, handle)
        r = self.run_cli('revive', '--json')
        self.assertEqual(r.returncode, 0, r.stderr)
        (target,) = [t for t in json.loads(r.stdout)['targets'] if t['reason'] == 'dead']
        return target['message']

    def test_the_option_on_names_the_check(self):
        message = self.dead_message()
        self.assertIn('En este mismo turno', message)
        self.assertIn('supervisor-lock rc', message)

    def test_the_option_off_keeps_the_old_text(self):
        self.write_config()
        self.assertNotIn('supervisor-lock rc', self.dead_message())


class MinorFixesTest(Base):
    """The minor defects of the review: a deferred wake stays visible, an impossible memory ask is clamped and said, the
    declined mark as the changelog describes it, and a reused pid is not the session's process."""

    def setUp(self):
        super().setUp()
        self.write_config(remote_control_always=True, rc_off_grace_min=10)

    off = PriorityTest.off
    stop = SignalAndGateTest.stop
    wait = SignalAndGateTest.wait

    def rc_log(self):
        path = os.path.join(self.env.get('SUPERVISOR_LOCK_HOME') or os.path.join(self.home, '.claude', 'supervisor'),
                            'rc.log')
        if not os.path.exists(path):
            return ''
        with open(path) as handle:
            return handle.read()

    def test_a_deferred_wake_stays_visible_while_the_session_has_no_remote_control(self):
        self.fake_heavy_job(75)
        self.off('local_box', 20)
        self.kill('local_box')
        self.assertEqual(self.stop(), '')
        with open(self.state_path()) as handle:
            data = json.load(handle)
        data['sessions']['local_box']['deferred_at'] = time.time() - 3 * 3600   # no admission since, hours ago
        with open(self.state_path(), 'w') as handle:
            json.dump(data, handle)
        self.assertEqual(self.wanted()['local_box']['deferred'], 'memory')
        self.assertIn('RC-DEFERRED local_box questions memory', self.run_cli('status', '--dir', self.repo_dir).stdout)
        self.assertIn('rc=off(aplazada por memoria)', self.run_cli('sessions', '--dir', self.repo_dir).stdout)
        self.process('local_box')   # its supervisor woke it: no wake is deferred any more
        self.assertIsNone(self.wanted()['local_box']['deferred'])
        self.report('local_box', 'on')
        self.kill('local_box')
        self.assertIsNone(self.wanted()['local_box']['deferred'])   # the on report cleared the mark

    def test_a_cap_that_would_ask_for_more_than_the_ram_is_clamped_and_said(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10, rc_wakes_per_pass=40)
        shown = json.loads(self.rc('--json').stdout)
        self.assertEqual(shown['wakes_per_pass'], 28)   # (100 - reserve 15) // 3
        self.assertTrue(any('clamped to 28' in note for note in shown['notes']), shown['notes'])
        self.assertIn('NOTE rc_wakes_per_pass 40', self.rc().stdout)
        with open(os.path.join(self.config, 'heavy-job.json'), 'w') as handle:
            json.dump({'memory_reserve_pct': 40}, handle)   # the reserve comes from heavy-job's own piece
        self.assertEqual(json.loads(self.rc('--json').stdout)['wakes_per_pass'], 20)

    def test_a_need_heavy_job_can_never_answer_is_said_not_silent(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10, rc_wake_need_pct=90)
        self.assertIn('can never answer GO', self.rc().stdout)
        self.fake_heavy_job(2)
        self.off('local_box', 20)
        self.kill('local_box')
        self.assertNotIn('RCOFF', self.wait())
        self.assertIn('usage error (exit 2)', self.rc_log())

    def test_the_changelog_says_what_the_code_does_with_a_declined_mark(self):
        text = (sl.REPO_ROOT / 'global/skills/supervisa-sesiones/reference/cambios.md').read_text(encoding='utf-8')
        # the entry of this change by its title: there is another one of the same date (about the memory wait)
        entry = text.split('## 2026-12-06: la tarea de reanimación', 1)[1].split('\n## ', 1)[0]
        self.assertNotIn('inténtalo igual', entry)
        self.assertIn('no sale en `RCOFF`', entry)
        # a declined session without a process is woken through the same memory check, one at a time (second review)
        self.assertIn('heavy-job memory --need', entry)
        self.assertIn('de una en una', entry)
        self.assertNotIn('despiértala antes', entry)
        self.off('local_child', 20)
        self.assertEqual(self.rc('--declined', 'local_child').returncode, 0)
        self.assertNotIn('RCOFF', self.wait())                         # not in RCOFF while declined
        self.assertIn('declined', self.rc().stdout)                     # rc shows it
        self.report('local_child', 'on')
        self.assertFalse(self.wanted()['local_child']['declined'])      # an on report clears the mark

    def test_a_reused_pid_is_not_the_sessions_process(self):
        with open('/proc/self/stat') as handle:
            stat = handle.read()
        mine = stat[stat.rindex(')') + 2:].split()[19]
        path = os.path.join(self.cli_dir, 'local_box.json')
        with open(path) as handle:
            rec = json.load(handle)
        rec['procStart'] = mine
        with open(path, 'w') as handle:
            json.dump(rec, handle)
        self.assertTrue(self.wanted()['local_box']['live'])
        rec['procStart'] = str(int(mine) + 12345)   # the pid now belongs to another process
        with open(path, 'w') as handle:
            json.dump(rec, handle)
        self.assertFalse(self.wanted()['local_box']['live'])
        rows = {r['id']: r for r in json.loads(self.run_cli('sessions', '--dir', self.repo_dir, '--json').stdout)}
        self.assertFalse(rows['local_box']['live'])
