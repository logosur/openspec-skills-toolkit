"""Fixes found by the independent review of sections 5-7 of the change supervisor-subprojects.

The integration wrapper must keep the repository mutex for as long as its command lives (also when the wrapper is
signalled) and must be told apart from the command by its stderr; account-switch must map a session to the scope of a
live lock only.
"""
import os
import signal
import subprocess
import sys
import time
import unittest

from scripts.toolkit.tests.pieces import test_supervisor_subprojects_s5 as s5

PREFIX = 'supervisor-lock integrate:'


def state_of(pid):
    """The process state letter, or None when the process does not exist (a zombie counts as gone)."""
    try:
        with open(f'/proc/{pid}/stat') as fh:
            state = fh.read().rsplit(')', 1)[1].split()[0]
    except (FileNotFoundError, ProcessLookupError):
        return None
    return None if state in ('Z', 'X') else state


class IntegrateSignalTest(s5.IntegrationBase):
    def sleeper(self, ignore_term=False):
        """A command that records its own pid and its grandchild's, then sleeps; optionally ignoring SIGTERM."""
        self.pids = os.path.join(self.tmp, 'pids.log')
        if os.path.exists(self.pids):
            os.remove(self.pids)
        script = ('import os, signal, subprocess, sys, time\n'
                  + ('signal.signal(signal.SIGTERM, signal.SIG_IGN)\n' if ignore_term else '')
                  + f'grand = subprocess.Popen(["sleep", "300"])\n'
                  f'open({self.pids!r}, "w").write("%d %d" % (os.getpid(), grand.pid))\n'
                  f'time.sleep(300)\n')
        return [sys.executable, '-c', script]

    def child_pids(self, seconds=20):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                with open(self.pids) as fh:
                    text = fh.read().split()
                if len(text) == 2:
                    return [int(x) for x in text]
            except FileNotFoundError:
                pass
            time.sleep(0.02)
        self.fail('the command never recorded its pids')

    def kill_leftovers(self, pids):
        for pid in pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def assert_mutex_follows_the_command(self, signum, expected_code, ignore_term=False, patience=60):
        wrapper = self.integrate('app-web', self.sleeper(ignore_term))
        pids = self.child_pids()
        self.addCleanup(self.kill_leftovers, pids)
        os.kill(wrapper.pid, signum)
        released_while_alive = None
        deadline = time.monotonic() + patience
        while time.monotonic() < deadline:
            other = self.finish(self.integrate('marketing', self.writer('marketing'), timeout=0))
            if other[0] == 0:
                released_while_alive = [pid for pid in pids if state_of(pid)]
                break
            self.assertEqual(other[0], 10, other[2])
            time.sleep(0.1)
        else:
            self.fail('the mutex was never released')
        self.assertEqual(released_while_alive, [], 'the mutex was free while the command or its group still lived')
        code, _, err = self.finish(wrapper)
        self.assertEqual(code, expected_code)
        self.assertIn(PREFIX, err)

    def test_sigterm_to_the_wrapper_stops_the_command_group_before_the_mutex_is_free(self):
        self.assert_mutex_follows_the_command(signal.SIGTERM, 143)

    def test_sighup_and_sigint_are_forwarded_too(self):
        self.assert_mutex_follows_the_command(signal.SIGHUP, 129)
        self.assert_mutex_follows_the_command(signal.SIGINT, 130)

    def test_a_command_that_ignores_sigterm_is_killed_and_only_then_the_mutex_is_released(self):
        self.assert_mutex_follows_the_command(signal.SIGTERM, 143, ignore_term=True, patience=90)


class IntegrateExitCodeTest(s5.IntegrationBase):
    def stderr_of(self, *args, **kw):
        code, _, err = self.finish(self.integrate(*args, **kw))
        return code, err

    def test_a_command_that_exits_with_a_wrapper_code_by_itself_prints_no_wrapper_line(self):
        for own in (2, 5, 10, 127):
            code, err = self.stderr_of('app-web', self.writer('app-web', code=own))
            self.assertEqual(code, own)
            self.assertNotIn(PREFIX, err)

    def test_every_failure_of_the_wrapper_prints_the_prefixed_line(self):
        holder = self.integrate('app-web', self.writer('app-web', hold=2.0))
        self.wait_for_mark('app-web start')
        cases = {
            'timeout': (self.stderr_of('marketing', self.writer('marketing'), timeout=0.3), 10),
        }
        self.finish(holder)
        cases.update({
            'no command': (self.stderr_of('app-web', []), 2),
            'not owner': (self.stderr_of('app-web', self.writer('x'), session='local_marketing'), 5),
            'wrong scope': (self.stderr_of('app-web', self.writer('x'), directory=self.mkt_dir), 2),
            'not startable': (self.stderr_of('app-web', ['/nonexistent/binary']), 127),
        })
        for name, ((code, err), expected) in cases.items():
            self.assertEqual(code, expected, name)
            self.assertEqual([line for line in err.splitlines() if line.startswith(PREFIX)].__len__(), 1, (name, err))

    def test_an_unknown_scope_is_a_wrapper_failure_too(self):
        proc = self.popen(['integrate', '--dir', self.repo_path, '--session', 'local_x', '--subproject', 'nope', '--',
                           *self.writer('x')])
        code, _, err = self.finish(proc)
        self.assertEqual(code, 2)
        self.assertIn(PREFIX, err)

    def test_help_tells_the_caller_how_to_tell_the_wrapper_from_the_command(self):
        r = self.run_cli('integrate', '--help')
        self.assertEqual(r.returncode, 0, r.stderr)
        text = ' '.join(r.stdout.split())
        self.assertIn(PREFIX, text)
        self.assertIn('SIGTERM', text)


if __name__ == '__main__':
    unittest.main()
