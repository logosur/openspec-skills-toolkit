"""Session recycling, the fixes of the independent review (tasks 10.x): each test reproduces one finding first."""
import json
import os
import shlex
import subprocess
import sys
import time

from scripts.toolkit.tests.pieces import test_session_recycling_apply as ap
from scripts.toolkit.tests.pieces import test_session_recycling_hook as hk
from scripts.toolkit.tests.pieces import test_supervisor_lock as sl


def as_bash_tool(test, *args, stdin=None):
    """Run `supervisor-lock <args>` the way a session's Bash tool runs a command: a `bash -c` child of the session's CLI
    process (here the test process) that runs the command and then returns its exit code."""
    command = ' '.join(shlex.quote(a) for a in (sys.executable, sl.ENTRY, *args))
    return subprocess.run(['bash', '-c', f'cd {shlex.quote(test.tmp)} && {command}; exit $?'], capture_output=True,
                          text=True, env=test.env, timeout=120, input=stdin)


class CliProcessMixin:
    def cli_process(self, pid, session='local_sup', cli='cli-sup', started=None):
        with open(os.path.join(self.env['SUPERVISOR_SESSIONS_DIR'], f'{session}.json'), 'w') as handle:
            json.dump({'sessionId': cli, 'hostSessionId': session, 'pid': pid, 'cwd': self.repo_dir, 'status': 'idle',
                       'startedAt': int((started or time.time() - 3600) * 1000),
                       'updatedAt': int(time.time() * 1000)}, handle)

    def background(self, text):
        job = subprocess.Popen(['bash', '-c', f'sleep 30; true # {text}'])
        self.addCleanup(lambda: (job.kill(), job.wait()))
        time.sleep(0.3)
        return job

    def watcher(self, owner='local_sup'):
        """A live process that looks like `supervisor-lock wait --owner <owner>` (a script of that name that sleeps)."""
        folder = self.mkdir('fake-bin')
        script = os.path.join(folder, 'supervisor-lock')
        with open(script, 'w') as handle:
            handle.write('#!/bin/sh\nsleep 30\n')
        os.chmod(script, 0o755)
        job = subprocess.Popen(['/bin/sh', script, 'wait', '--owner', owner, '--timeout', '600'])
        self.addCleanup(lambda: (job.kill(), job.wait()))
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
