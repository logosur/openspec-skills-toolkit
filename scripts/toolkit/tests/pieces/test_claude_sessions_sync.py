"""claude-sessions-sync: its self-test passes from the repo copy, and it never reaches past a sandbox HOME."""
import importlib.machinery
import importlib.util
import os
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT

SCRIPT = REPO_ROOT / 'global/scripts/claude-sessions-sync'


class ClaudeSessionsSync(unittest.TestCase):
    def run_script(self, *args, **env):
        with tempfile.TemporaryDirectory() as home:
            proc = subprocess.run([sys.executable, '-I', str(SCRIPT), *args], capture_output=True, text=True,
                                  timeout=60, env=dict(os.environ, HOME=home, **env), cwd=home)
            left = sorted(os.listdir(home))
        return proc, left

    def test_self_test_passes_and_leaves_home_untouched(self):
        proc, left = self.run_script('self-test')
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn(' 0 failures', proc.stdout)
        self.assertNotIn('FAIL:', proc.stdout)
        self.assertEqual(left, [], 'the self-test wrote into HOME')

    def test_status_without_the_app_folder(self):
        proc, _ = self.run_script('status')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('deleted (not copied again): 0', proc.stdout)


def load_script():
    loader = importlib.machinery.SourceFileLoader('claude_sessions_sync_script', str(SCRIPT))
    spec = importlib.util.spec_from_loader('claude_sessions_sync_script', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class WaiterTest(unittest.TestCase):
    """D-10: events through `inotifywait` when it is installed, else a 10 s interval; SIGUSR1 and SIGHUP scan at once."""

    def setUp(self):
        self.mod = load_script()
        self.tmp = tempfile.mkdtemp(prefix='sessions-sync-waiter-')
        self.addCleanup(__import__('shutil').rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, 'sessions')
        os.makedirs(self.root)

    def waiter(self, **kw):
        w = self.mod.Waiter(self.root, **kw)
        self.addCleanup(w.close)
        return w

    def fake_inotifywait(self, body):
        bindir = os.path.join(self.tmp, 'bin')
        os.makedirs(bindir, exist_ok=True)
        path = os.path.join(bindir, 'inotifywait')
        with open(path, 'w') as fh:
            fh.write('#!/bin/sh\n' + body + '\n')
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        patcher = mock.patch.dict(os.environ, {'PATH': bindir + os.pathsep + os.environ.get('PATH', '')})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_default_poll_is_ten_seconds_not_two(self):
        self.assertEqual(self.mod.POLL_SECONDS, 10.0)

    def test_without_inotifywait_it_polls_at_the_interval(self):
        with mock.patch.object(self.mod.shutil, 'which', return_value=None):
            w = self.waiter(interval=0.3)
            started = time.monotonic()
            self.assertEqual(w.wait(), 'timeout')
        self.assertGreaterEqual(time.monotonic() - started, 0.28)
        self.assertIsNone(w.proc)

    def test_no_inotify_switch_polls_even_when_the_program_exists(self):
        self.fake_inotifywait('echo /x/local_a.json; exec sleep 30')
        w = self.waiter(interval=0.3, use_inotify=False)
        self.assertEqual(w.wait(), 'timeout')
        self.assertIsNone(w.proc)

    def test_a_signal_scans_at_once_while_polling(self):
        for sig in (signal.SIGUSR1, signal.SIGHUP):
            with mock.patch.object(self.mod.shutil, 'which', return_value=None):
                w = self.waiter(interval=30)
                timer = threading.Timer(0.1, os.kill, (os.getpid(), sig))
                timer.start()
                started = time.monotonic()
                self.assertEqual(w.wait(), 'signal', sig)
                timer.join()
            self.assertLess(time.monotonic() - started, 5)
            w.close()

    def test_an_event_wakes_it_before_the_heartbeat(self):
        self.fake_inotifywait('sleep 0.2; echo "$@" > "$0.args"; echo /x/local_a.json; exec sleep 30')
        w = self.waiter(interval=30, heartbeat=30, settle=0.05)
        started = time.monotonic()
        self.assertEqual(w.wait(), 'event')
        self.assertLess(time.monotonic() - started, 10)
        self.assertIsNotNone(w.proc)
        w.close()
        self.assertIsNone(w.proc)

    def test_its_own_temporary_files_do_not_wake_it(self):
        self.fake_inotifywait(f'echo /x/{self.mod.TMP_PREFIX}local_a.json.1.part; exec sleep 30')
        w = self.waiter(interval=30, heartbeat=0.4, settle=0.05)
        self.assertEqual(w.wait(), 'timeout')

    def test_a_signal_wakes_it_while_watching(self):
        self.fake_inotifywait('exec sleep 30')
        w = self.waiter(interval=30, heartbeat=30)
        timer = threading.Timer(0.2, os.kill, (os.getpid(), signal.SIGUSR1))
        timer.start()
        self.assertEqual(w.wait(), 'signal')
        timer.join()

    def test_a_dead_inotifywait_falls_back_to_the_interval(self):
        self.fake_inotifywait('exit 1')
        w = self.waiter(interval=0.4, heartbeat=30)
        started = time.monotonic()
        self.assertEqual(w.wait(), 'timeout')
        self.assertLess(time.monotonic() - started, 5)       # not the 30 s heartbeat
        self.assertIsNone(w.proc)

    def test_the_signal_handlers_are_put_back(self):
        before = signal.getsignal(signal.SIGUSR1)
        w = self.mod.Waiter(self.root, interval=1)
        self.assertNotEqual(signal.getsignal(signal.SIGUSR1), before)
        w.close()
        self.assertEqual(signal.getsignal(signal.SIGUSR1), before)


if __name__ == '__main__':
    unittest.main()
