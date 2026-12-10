"""Session recycling, the fixes of the independent review (tasks 10.x): each test reproduces one finding first."""
import json
import os
import shlex
import subprocess
import sys
import time
import unittest

from scripts.toolkit.tests.pieces import test_session_recycling_apply as ap
from scripts.toolkit.tests.pieces import test_session_recycling_detector as det
from scripts.toolkit.tests.pieces import test_session_recycling_hook as hk
from scripts.toolkit.tests.pieces import test_supervisor_lock as sl


def as_bash_tool(test, *args, stdin=None):
    """Run `supervisor-lock <args>` the way a session's Bash tool runs a command: a `bash -c` child of the session's CLI
    process (here the test process) that runs the command and then returns its exit code."""
    command = ' '.join(shlex.quote(a) for a in (sys.executable, sl.ENTRY, *args))
    return subprocess.run(['bash', '-c', f'cd {shlex.quote(test.tmp)} && {command}; exit $?'], capture_output=True,
                          text=True, env=test.env, timeout=120, input=stdin)


spawn, reap = det.spawn, det.reap


class CliProcessMixin:
    def cli_process(self, pid, session='local_sup', cli='cli-sup', started=None):
        with open(os.path.join(self.env['SUPERVISOR_SESSIONS_DIR'], f'{session}.json'), 'w') as handle:
            json.dump({'sessionId': cli, 'hostSessionId': session, 'pid': pid, 'cwd': self.repo_dir, 'status': 'idle',
                       'startedAt': int((started or time.time() - 3600) * 1000),
                       'updatedAt': int(time.time() * 1000)}, handle)

    def background(self, text):
        job = spawn(['bash', '-c', f'sleep 30; true # {text}'])
        self.addCleanup(reap, job)
        time.sleep(0.3)
        return job

    def watcher(self, owner='local_sup'):
        """A live process that looks like `supervisor-lock wait --owner <owner>` (a script of that name that sleeps)."""
        folder = self.mkdir('fake-bin')
        script = os.path.join(folder, 'supervisor-lock')
        with open(script, 'w') as handle:
            handle.write('#!/bin/sh\nsleep 30\n')
        os.chmod(script, 0o755)
        job = spawn(['/bin/sh', script, 'wait', '--owner', owner, '--timeout', '600'], env=self.env)
        self.addCleanup(reap, job)
        time.sleep(0.2)
        return job


class OwnCommandIsNotInFlightTest(CliProcessMixin, hk.HookBase):
    """Defect 1: the command chain that runs the detector (the Bash tool's shell, the hook's shell) is not work in flight."""

    def setUp(self):
        super().setUp()
        self.cli_process(os.getpid())   # this test process stands for the CLI of the supervisor's session

    def test_recycle_run_from_the_sessions_own_shell_is_not_held_by_b6(self):
        r = as_bash_tool(self, 'recycle', '--dir', self.repo_dir, '--session', 'local_sup', '--json')
        row = {x['session']: x for x in json.loads(r.stdout)['sessions']}['local_sup']
        self.assertEqual((row['due'], row['held']), (True, None), r.stderr)

    def test_apply_from_the_sessions_own_shell_is_accepted(self):
        self.watcher()
        r = as_bash_tool(self, 'recycle', '--dir', self.repo_dir, '--session', 'local_sup', '--apply', '--target', 'self')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('APPLIED local_sup', r.stdout)

    def test_the_baton_lint_from_the_sessions_own_shell_finds_nothing_in_flight(self):
        r = as_bash_tool(self, 'baton', '--dir', self.repo_dir, '--session', 'local_sup', '--lint')
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'BATON-OK'), r.stderr)

    def test_another_background_command_of_the_session_still_holds_it(self):
        self.background('heavy-job wait 123')
        r = as_bash_tool(self, 'recycle', '--dir', self.repo_dir, '--session', 'local_sup', '--json')
        row = {x['session']: x for x in json.loads(r.stdout)['sessions']}['local_sup']
        self.assertEqual(row['held'], 'B6')
        r = as_bash_tool(self, 'baton', '--dir', self.repo_dir, '--session', 'local_sup', '--lint')
        self.assertIn('BATON in-flight-unlisted', r.stdout)

    def test_the_stop_hook_run_by_the_sessions_shell_still_asks_for_the_recycle(self):
        payload = {'hook_event_name': 'Stop', 'session_id': 'cli-sup', 'cwd': self.repo_dir, 'stop_hook_active': False,
                   'last_assistant_message': 'Sigo con la supervisión.',
                   'background_tasks': [{'status': 'running', 'command': hk.WATCHER}]}
        r = as_bash_tool(self, 'hook', stdin=json.dumps(payload))
        self.assertIn('recycle --apply --session local_sup --target self', json.loads(r.stdout or '{}').get('reason', ''),
                      r.stderr)


class BackgroundSubagentTest(CliProcessMixin, ap.ApplyBase):
    """Defect 6: a background subagent whose launch result already arrived («Async agent launched») is still in flight
    while its `meta.json` has no `finished`, as long as the session's current CLI process wrote it."""

    def setUp(self):
        super().setUp()
        self.cli_process(os.getpid(), started=time.time() - 3600)
        slug = ''.join(c if c.isalnum() or c == '-' else '-' for c in self.repo_dir)
        self.subagents = self.mkdir(os.path.join('projects', slug, 'cli-sup', 'subagents'))

    def subagent(self, name='agent-a1', finished=None, age_s=10):
        meta = {'agentType': 'general-purpose', 'requestShape': 'background', 'toolUseId': 'toolu_x'}
        if finished is not None:
            meta['finished'] = finished
        for suffix, text in (('.meta.json', json.dumps(meta)), ('.jsonl', '{"type":"user"}\n')):
            path = os.path.join(self.subagents, name + suffix)
            with open(path, 'w') as handle:
                handle.write(text)
            stamp = time.time() - age_s
            os.utime(path, (stamp, stamp))

    def held(self):
        return self.rows()['local_sup']['held']

    def test_a_running_background_subagent_holds_b6_and_the_lint(self):
        self.subagent()
        self.assertEqual(self.held(), 'B6')
        code, lines, _ = self.lint()
        self.assertIn('BATON in-flight-unlisted 1', lines)
        r = self.apply()
        self.assertEqual(r.returncode, 7)
        self.assertIn('held=B6', r.stderr)

    def test_a_finished_subagent_does_not(self):
        self.subagent(finished=True)
        self.assertIsNone(self.held())

    def test_a_subagent_of_a_previous_process_is_dead(self):
        self.subagent(age_s=2 * 3600)          # written before the current CLI process started: it died with the old one
        self.assertIsNone(self.held())

    def test_without_a_live_cli_process_no_subagent_runs(self):
        self.subagent()
        os.unlink(os.path.join(self.env['SUPERVISOR_SESSIONS_DIR'], 'local_sup.json'))
        self.assertIsNone(self.held())


BIG = 300 << 20                 # the size of a transcript of a long-lived session (the review measured up to 1 GB)
MEASURE = '''
import builtins, json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(sys.argv[1])), 'lib'))
opened, real_open = [], builtins.open
def spy(file, *args, **kwargs):
    if isinstance(file, str) and file.endswith('.jsonl'):
        opened.append(os.path.basename(file))
    return real_open(file, *args, **kwargs)
builtins.open = spy
def rchar():
    with real_open('/proc/self/io') as fh:
        return int(next(line for line in fh if line.startswith('rchar')).split()[1])
from supervisor import ctxread, lock as lock_mod, recycle
before, start = rchar(), time.monotonic()
'''


def big_transcript(path, head=(), tail=(), size=BIG):
    """A sparse transcript of `size` bytes: `head` records, then a hole with a newline every MB (cheap on disk, but every
    byte of it is read by a scan from byte 0), then `tail` records at its end."""
    with open(path, 'wb') as handle:
        for rec in head:
            handle.write(json.dumps(rec).encode() + b'\n')
        end = b''.join(json.dumps(rec).encode() + b'\n' for rec in tail)
        for mark in range(1 << 20, size - len(end) - (1 << 20), 1 << 20):
            handle.seek(mark)
            handle.write(b'\n')
        handle.seek(size - len(end) - 1)
        handle.write(b'\n' + end)
    return path


class BoundedReadTest(det.Base):
    """Defect 2: the context of a session is read from the end of its transcript within a byte cap, never from byte 0,
    and the Stop hook's recycle block reads no other session's transcript."""

    def big(self, cli, ctx, compact_first=True):
        path = self.transcript(cli)
        head = [self.compact('2026-12-01T10:00:00Z')] if compact_first else []
        return big_transcript(path, head, [self.call(ctx)])

    def measure(self, code):
        return json.loads(self.python(MEASURE + code + '''
print(json.dumps(dict(out, spent=time.monotonic() - start, read=rchar() - before, opened=sorted(set(opened)))))
''', env={'T_PATH': getattr(self, 't_path', '')}))

    def test_a_cold_read_of_a_300_mb_transcript_takes_the_tail_only(self):
        self.t_path = self.big('cli-sup', 250000)
        got = self.measure("info = ctxread.read(os.environ['T_PATH']); out = {'ctx': info['ctx_now'], "
                           "'partial': info.get('partial')}")
        self.assertLess(got['read'], 8 << 20, got)
        self.assertLess(got['spent'], 0.5, got)
        self.assertEqual((got['ctx'], got['partial']), (250000, True))

    def test_the_next_process_reads_only_what_was_appended(self):
        self.t_path = self.big('cli-sup', 250000)
        self.measure("ctxread.read(os.environ['T_PATH']); out = {}")
        with open(self.t_path, 'a') as handle:
            handle.write(json.dumps(self.compact()) + '\n' + json.dumps(self.call(120000)) + '\n')
        got = self.measure("info = ctxread.read(os.environ['T_PATH']); out = {'ctx': info['ctx_now'], "
                           "'post': info['post_compact'], 'compactions': len(info['compactions'])}")
        self.assertEqual((got['ctx'], got['post'], got['compactions']), (120000, 120000, 1))
        self.assertLess(got['read'], 64 << 10, got)

    def test_a_scan_over_its_budget_is_no_data_with_its_reason(self):
        self.t_path = self.big('cli-sup', 250000)
        got = self.measure("info, reason = ctxread.read_info(os.environ['T_PATH'], budget_s=-1); "
                           "out = {'info': info, 'reason': reason}")
        self.assertEqual((got['info'], got['reason']), (None, 'budget'))

    @unittest.skipIf(os.geteuid() == 0, 'root reads any file')
    def test_an_unreadable_transcript_is_a_visible_no_data_row(self):
        self.set_context(100000)
        path = self.set_context(250000, who='closer', idle_min=61)
        os.chmod(path, 0)
        self.addCleanup(os.chmod, path, 0o644)
        rows = self.rows()
        self.assertEqual((rows['local_closer']['due'], rows['local_closer']['no_data']), (False, 'unreadable'))
        self.assertEqual((rows['local_box']['due'], rows['local_box']['no_data']), (False, 'no-transcript'))
        self.assertIsNone(rows['local_sup']['no_data'])
        self.assertIn('NO-DATA local_closer closer unreadable', self.recycle().stdout)

    def twelve(self):
        self.write_config(roles=['supervisor', 'questions', 'closer', 'child'])
        for n in range(2, 10):
            self.record(f'local_child{n}', f'demo · tarea {n}', titleSource='tool', cliSessionId=f'cli-child{n}',
                        spawnedFrom={'sessionId': 'local_sup'})
        clis = ['cli-sup', 'cli-box', 'cli-closer', 'cli-child'] + [f'cli-child{n}' for n in range(2, 10)]
        self.assertEqual(len(clis), 12)
        return clis

    def test_the_stop_block_with_twelve_sessions_reads_only_its_own_transcript(self):
        for cli in self.twelve():
            self.big(cli, 250000 if cli == 'cli-sup' else 100000)
        got = self.measure("owner = lock_mod.read_locks()['local_sup']; "
                           "out = {'text': recycle.stop_block(owner, 'local_sup')}")
        self.assertIn('--target self', got['text'])
        self.assertEqual(got['opened'], ['cli-sup.jsonl'], got)
        self.assertLess(got['spent'], 1.0, got)

    def test_a_helper_due_in_the_last_full_evaluation_blocks_without_reading_it_again(self):
        self.twelve()
        self.set_context(100000)
        self.set_context(250000, who='closer', idle_min=61)
        self.assertTrue(self.rows()['local_closer']['runnable'])       # the full evaluation (`wait`, `recycle`)
        got = self.measure("owner = lock_mod.read_locks()['local_sup']; "
                           "out = {'text': recycle.stop_block(owner, 'local_sup')}")
        self.assertIn('--target local_closer', got['text'])
        self.assertNotIn('cli-closer.jsonl', got['opened'])



class FreshPresenceTest(det.Base):
    """Defect 5: B2 holds only while the developer's input here is fresher than `fresh_min` (the same short threshold as
    «he is driving it»); an answered dialog with `dialog_presence_min: no-limit` does not hold it for ever. B3 still
    holds an unanswered message of any age."""

    @staticmethod
    def iso(ago):
        return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - ago))

    def said(self, ago, text='hola'):
        return {'type': 'user', 'timestamp': self.iso(ago), 'message': {'role': 'user', 'content': text}}

    def held(self):
        return self.rows()['local_sup']['held']

    def test_a_message_two_minutes_old_holds_b2(self):
        self.transcript('cli-sup', self.said(120), self.call(260000, self.iso(110)))
        self.assertEqual(self.held(), 'B2')

    def test_a_message_four_minutes_old_no_longer_holds(self):
        self.transcript('cli-sup', self.said(240), self.call(260000, self.iso(230)))
        self.assertIsNone(self.held())

    def test_an_answered_dialog_with_no_limit_does_not_hold_for_ever(self):
        self.env['ASK_GATE_DIALOG_PRESENCE_MIN'] = 'no-limit'
        ask = {'type': 'assistant', 'timestamp': self.iso(3600), 'message': {'model': 'm', 'role': 'assistant', 'content': [
            {'type': 'tool_use', 'id': 'q1', 'name': 'AskUserQuestion', 'input': {}}]}}
        answer = {'type': 'user', 'timestamp': self.iso(3590), 'message': {'role': 'user', 'content': [
            {'type': 'tool_result', 'tool_use_id': 'q1', 'content': 'Sí'}]}}
        self.transcript('cli-sup', ask, answer, self.call(260000, self.iso(3500)))
        self.assertIsNone(self.held())

    def test_an_unanswered_message_still_holds_b3(self):
        self.transcript('cli-sup', self.call(260000, self.iso(3 * 3600)), self.said(2 * 3600))
        self.assertEqual(self.held(), 'B3')


class ExpiredRecycleTest(CliProcessMixin, hk.HookBase):
    """Defect 3 (and 11): an apply whose clear was never queued does not exempt the Stop, and a recycle with neither a clear
    nor a pick-up after `pickup_deadline_min` fails by itself: B11 lifts, the watcher is demanded, `wait` signals it and
    the revival task names a supervisor left without a watcher."""

    def queued(self, target='self'):
        self.assertEqual(self.recycle('--done', target, '--result', 'queued').returncode, 0)

    def age_marker(self, sid='local_sup', minutes=21):
        marker = self.marker(sid)
        for field in ('applied_at', 'queued_at', 'exempt_at'):
            if marker.get(field):
                marker[field] -= minutes * 60
        self.put_marker(sid, **marker)

    def test_an_apply_whose_clear_was_never_queued_does_not_exempt_the_stop(self):
        self.assertEqual(self.apply().returncode, 0)
        self.assertIn('sin vigilante', self.stop())
        self.assertNotIn('recycle-exempt', self.hook_log())

    def test_a_queued_clear_exempts_exactly_one_stop(self):
        self.assertEqual(self.apply().returncode, 0)
        self.queued()
        self.assertEqual(self.stop(), '')
        self.assertIn('sin vigilante', self.stop())

    def test_past_the_deadline_the_episode_fails_by_itself_and_b11_lifts(self):
        self.assertEqual(self.apply().returncode, 0)
        self.queued()
        self.assertEqual(self.rows()['local_sup']['due'], False)   # its episode is served while the recycle runs
        self.age_marker()
        row = self.rows()['local_sup']
        self.assertEqual((row['due'], row['held']), (True, None))
        self.assertIn('expired_at', self.marker())
        self.assertIn('expired local_sup', self.read(os.path.join(self.supervisor, 'recycle.log')))

    def test_an_apply_whose_clear_was_never_queued_also_fails_by_itself(self):
        self.assertEqual(self.apply().returncode, 0)
        self.assertEqual((self.rows()['local_sup']['due'], self.marker().get('expired_at')), (False, None))   # not yet
        self.age_marker()
        row = self.rows()['local_sup']
        self.assertEqual((row['due'], row['held']), (True, None))
        self.assertIn('expired_at', self.marker())

    def test_past_the_deadline_the_stop_demands_the_watcher(self):
        self.assertEqual(self.apply().returncode, 0)
        self.queued()
        self.age_marker()
        self.assertIn('sin vigilante', self.stop())

    def test_wait_signals_an_expired_recycle_once(self):
        self.set_context(100000)
        self.write_config(max_context_tokens=0)
        self.set_context(140000, who='closer', idle_min=61)
        self.assertEqual(self.apply('local_closer').returncode, 0)
        self.age_marker('local_closer')
        out = self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--timeout', '3', '--interval', '0.2')
        self.assertIn('RECYCLE-EXPIRED local_closer closer', out.stdout)
        again = self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--timeout', '2', '--interval', '0.2')
        self.assertNotIn('RECYCLE-EXPIRED', again.stdout)

    def test_a_guard_watcher_exits_with_the_expired_line_too(self):
        self.write_config(max_context_tokens=0)
        self.set_context(140000, who='closer', idle_min=61)
        self.assertEqual(self.apply('local_closer').returncode, 0)
        self.age_marker('local_closer')
        out = self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--timeout', '3', '--interval', '0.2',
                           '--guard')
        self.assertIn('RECYCLE-EXPIRED local_closer closer', out.stdout)

    def test_the_revival_task_names_an_expired_supervisor_without_a_watcher(self):
        self.assertEqual(self.apply().returncode, 0)
        self.queued()
        self.age_marker()
        r = self.run_cli('revive', '--json')
        self.assertEqual(r.returncode, 0, r.stderr)
        targets = [t for t in json.loads(r.stdout)['targets'] if t['reason'] == 'recycled']
        self.assertEqual([t['session_id'] for t in targets], ['local_sup'])
        self.assertIn('wait --owner local_sup', targets[0]['message'])
        os.unlink(os.path.join(self.supervisor, 'revive.json'))           # a new run, past the retry window
        self.assertIn('RECYCLE-EXPIRED local_sup', self.run_cli('revive').stdout)
        os.unlink(os.path.join(self.supervisor, 'revive.json'))
        self.watcher()                                                      # its watcher runs again: nobody to wake
        self.assertEqual([t for t in json.loads(self.run_cli('revive', '--json').stdout)['targets']
                          if t['reason'] == 'recycled'], [])

    def test_a_helper_stop_before_its_clear_is_queued_is_not_exempt(self):
        self.write_config(max_context_tokens=0)
        self.set_context(140000, who='closer', idle_min=61)
        self.assertEqual(self.apply('local_closer').returncode, 0)
        self.hook('Stop', session='cli-closer', last_assistant_message='Listo.')
        self.assertNotIn('recycle-exempt', self.hook_log())
        self.queued('local_closer')
        self.hook('Stop', session='cli-closer', last_assistant_message='Listo.')
        self.assertEqual(self.hook_log().count('recycle-exempt'), 1)


class HelperRoleTextTest(hk.HookBase):
    """Defect 4: a cleared helper always gets its role text, whatever SessionStart does: detector (`role_text_due`),
    signal (`RECYCLE-ROLE` in `wait`, the order in `--apply`'s output) and gate (the supervisor's Stop, at most
    `stop_blocks_max` times) until `--wake-text` delivers it after the clear."""

    def setUp(self):
        super().setUp()
        self.write_config(max_context_tokens=0)
        self.set_context(100000)
        self.set_context(140000, who='closer', idle_min=61)
        self.applied = self.apply('local_closer')
        self.assertEqual(self.applied.returncode, 0, self.applied.stderr)

    def clear_closer(self):
        self.record('local_closer', 'Cierre de sesiones de demo', titleSource='tool', cliSessionId='cli-closer-2')

    def wake_text(self):
        return self.recycle('--wake-text', 'local_closer')

    def test_the_apply_output_tells_the_supervisor_to_start_with_the_wake_text(self):
        self.assertIn('--wake-text local_closer', self.applied.stdout)

    def test_the_detector_and_wait_name_a_cleared_helper_without_its_text_once(self):
        self.clear_closer()
        self.assertTrue(self.rows()['local_closer']['role_text_due'])
        self.assertIn('ROLE-TEXT local_closer closer', self.recycle().stdout)
        out = self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--timeout', '3', '--interval', '0.2')
        self.assertIn('RECYCLE-ROLE local_closer closer', out.stdout)
        again = self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--timeout', '2', '--interval', '0.2')
        self.assertNotIn('RECYCLE-ROLE', again.stdout)

    def test_the_supervisor_stop_blocks_at_most_stop_blocks_max_times(self):
        self.clear_closer()
        for _ in range(2):
            self.assertIn('--wake-text local_closer', self.stop(armed=True))
        self.assertEqual(self.stop(armed=True), '')

    def test_the_text_delivered_after_the_clear_ends_the_gate(self):
        self.clear_closer()
        self.assertEqual(self.wake_text().returncode, 0)
        self.assertEqual(self.stop(armed=True), '')
        self.assertFalse(self.rows()['local_closer']['role_text_due'])

    def test_a_text_printed_before_the_clear_is_printed_again_after_it(self):
        self.assertEqual(self.wake_text().returncode, 0)
        self.assertEqual(self.wake_text().returncode, 7)
        self.clear_closer()
        self.assertTrue(self.rows()['local_closer']['role_text_due'])
        again = self.wake_text()
        self.assertEqual(again.returncode, 0)
        self.assertIn('wait-closer', again.stdout)
        self.assertEqual(self.wake_text().returncode, 7)

    def test_a_startup_or_resume_after_the_clear_gets_the_role_text(self):
        self.clear_closer()
        self.assertIn('wait-closer', self.start('startup', session='cli-closer-2'))
        self.assertFalse(self.rows()['local_closer']['role_text_due'])

    def test_a_guard_watcher_exits_with_the_role_text_line_too(self):
        self.clear_closer()
        out = self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--timeout', '3', '--interval', '0.2',
                           '--guard')
        self.assertIn('RECYCLE-ROLE local_closer closer', out.stdout)

    def test_with_the_option_off_nothing_asks_for_the_text(self):
        self.clear_closer()
        self.write_config(enabled=False)
        self.assertEqual(self.stop(armed=True), '')
        self.assertNotIn('ROLE-TEXT', self.recycle().stdout)


class WokenSupervisorTest(ap.ApplyBase):
    """Defect 7: once the wake reached a recycled supervisor (its app record shows a CLI session again), the scheduled task
    does not send it the pick-up text again while the pick-up is not confirmed."""

    def cleared(self, cli=None):
        self.put_marker(applied_at=time.time() - 300, cleared_at=time.time() - 60, role='supervisor', trigger='T7',
                        ctx_before=260000, cli_before='cli-sup', transcript_before=None,
                        baton_path=os.path.join(self.folder, 'BATON-supervisor.md'))
        self.record('local_sup', 'Supervisora de demo', titleSource='tool', cliSessionId=cli)

    def targets(self):
        r = self.run_cli('revive', '--json')
        self.assertEqual(r.returncode, 0, r.stderr)
        return [t for t in json.loads(r.stdout)['targets'] if t['reason'] == 'recycled']

    def test_a_cleared_supervisor_nobody_woke_is_named(self):
        self.cleared()
        self.assertEqual([t['session_id'] for t in self.targets()], ['local_sup'])

    def test_a_woken_supervisor_is_not_named_again_before_its_pickup(self):
        self.cleared(cli='cli-new')            # the wake reached it: a process of the session exists, pick-up pending
        self.assertEqual(self.targets(), [])

    def test_a_session_whose_process_left_after_the_wake_is_named_again(self):
        self.cleared(cli='cli-new')
        self.assertEqual(self.targets(), [])
        self.cleared()                         # no process of the session: nobody would wake it but the task
        self.assertEqual(len(self.targets()), 1)


class BatonNotOverlookedTest(hk.HookBase):
    """Defect 8: after a clear, every re-entry text of the owner names the baton (the Stop block that asks for the skill,
    and a SessionStart that is not a `clear`), so a message of another session cannot make it skip the open orders."""

    BATON = 'BATON-supervisor.md'

    def skill_unread(self):
        skill = self.skill_file()
        path = os.path.join(self.supervisor, 'locks', self.key + '.json')
        with open(path) as handle:
            lock = json.load(handle)
        lock.update(skill_seen=os.path.getmtime(skill), skill_seen_at=time.time() - 3600)
        with open(path, 'w') as handle:
            json.dump(lock, handle)

    def cleared(self, observed=True):
        """A recycle applied 5 minutes ago whose clear happened 2 minutes ago; `observed` False leaves it for the hook to see."""
        fields = {'applied_at': time.time() - 300, 'role': 'supervisor', 'trigger': 'T7', 'cli_before': 'cli-sup',
                  'baton_path': os.path.join(self.folder, self.BATON), 'exempt_at': time.time() - 200}
        if observed:
            fields['cleared_at'] = time.time() - 120
        self.put_marker(**fields)

    def test_the_skill_block_after_a_clear_names_the_baton(self):
        self.skill_unread()
        self.cleared()
        reason = self.stop(armed=True)
        self.assertIn('no consta que hayas cargado la skill', reason)
        self.assertIn(self.BATON, reason)
        self.assertIn('recycle --picked-up --session local_sup', reason)

    def test_the_skill_block_without_a_clear_names_no_baton(self):
        self.skill_file()
        path = os.path.join(self.supervisor, 'locks', self.key + '.json')
        with open(path) as handle:
            lock = json.load(handle)
        lock.pop('skill_seen', None)                           # the skill was never read in this lock: the same block
        with open(path, 'w') as handle:
            json.dump(lock, handle)
        reason = self.stop(armed=True)
        self.assertIn('no consta que hayas cargado la skill', reason)
        self.assertNotIn(self.BATON, reason)

    def test_a_startup_after_the_clear_gets_the_pickup_text(self):
        self.cleared()
        text = self.start('startup')
        self.assertIn(self.BATON, text)
        self.assertIn('recycle --picked-up', text)
        self.assertEqual(self.recycle('--picked-up').returncode, 0)
        self.assertNotIn(self.BATON, self.start('resume'))     # picked up: today's text

    def test_the_hook_sees_the_clear_itself_when_no_detector_ran(self):
        self.cleared(observed=False)
        self.assertNotIn(self.BATON, self.start('startup'))    # the record still shows the old CLI session
        self.record('local_sup', 'Supervisora de demo', titleSource='tool', cliSessionId='cli-new')
        self.assertIn(self.BATON, self.start('resume', session='cli-new'))
        self.assertIn('cleared_at', self.marker())

    def test_a_startup_without_a_clear_keeps_todays_text(self):
        plain = self.start('startup')
        self.cleared(observed=False)                            # applied, but the record still shows the old CLI session
        self.assertEqual(self.start('startup'), plain)


class OffOutputTest(det.Base):
    """Defect 9: `recycle --json` with the option off says why (the `RECYCLE-OFF` line of the text output) and names the
    ceiling in force; with the option on the ceiling is at the top of the document too (D13b)."""

    def test_off_json_names_the_reason_and_the_ceiling(self):
        self.write_config(enabled='yes')
        r = self.recycle('--json')
        self.assertEqual((r.returncode, r.stderr.split()[0]), (0, 'RECYCLE-OFF'))
        self.assertEqual(json.loads(r.stdout), {'enabled': False, 'off': 'RECYCLE-OFF', 'max_context_tokens': 200000,
                                                'sessions': []})

    def test_on_json_carries_the_ceiling_at_the_top(self):
        self.write_config(max_context_tokens=150000)
        out = json.loads(self.recycle('--json').stdout)
        self.assertEqual((out['enabled'], out['max_context_tokens']), (True, 150000))


class SelfRecycleBlockTest(hk.HookBase):
    """Defect 12: the block that asks the owner to recycle itself starts with the rewrite of the registry's state
    sections, so the baton lint does not reject the baton as older than the registry or the registry as stale."""

    def test_the_block_starts_with_the_registry_and_then_the_baton(self):
        reason = self.stop(armed=True)
        self.assertLess(reason.index('secciones de estado del registro'), reason.index('recycle --baton-path'))
        self.assertLess(reason.index('baton --lint'), reason.index('recycle --apply'))
