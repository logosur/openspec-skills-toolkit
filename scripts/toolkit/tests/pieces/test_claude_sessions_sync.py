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


def has_inotify():
    return load_script().watch_mode() == 'inotify'


class WaiterTest(unittest.TestCase):
    """Events from the kernel's inotify, with no program to install; without it, a 2 s interval. SIGUSR1 and SIGHUP
    scan at once. (For one day the events came from `inotifywait` and the fallback was 10 s: on a machine without
    that program the service polled every 10 s and nobody noticed.)"""

    ACCOUNT = '11111111-1111-4111-8111-111111111111'
    ORG = '22222222-2222-4222-8222-222222222222'

    def setUp(self):
        self.mod = load_script()
        self.tmp = tempfile.mkdtemp(prefix='sessions-sync-waiter-')
        self.addCleanup(__import__('shutil').rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, 'sessions')
        self.folder = os.path.join(self.root, self.ACCOUNT, self.ORG)
        os.makedirs(self.folder)

    def waiter(self, **kw):
        w = self.mod.Waiter(self.root, **kw)
        self.addCleanup(w.close)
        return w

    def started(self, **kw):
        """A waiter whose watch is already running (the first wait only starts it and asks for a pass)."""
        w = self.waiter(**kw)
        self.assertEqual(w.wait(), 'event')
        self.assertEqual(w.mode, 'inotify')
        return w

    def later(self, delay, fn, *args):
        timer = threading.Timer(delay, fn, args)
        timer.start()
        self.addCleanup(timer.join)

    def write(self, name, folder=None):
        with open(os.path.join(folder or self.folder, name), 'w') as fh:
            fh.write('{}')

    def test_the_fallback_poll_is_two_seconds_again(self):
        self.assertEqual(self.mod.POLL_SECONDS, 2.0)

    def test_it_needs_no_program_on_the_path(self):
        """The regression of 2026-12-02: the events depended on a program that was not installed."""
        source = SCRIPT.read_text()
        self.assertNotIn('shutil.which', source)
        self.assertNotIn('"inotifywait"', source)

    def test_without_inotify_it_polls_at_the_interval(self):
        with mock.patch.object(self.mod, 'KernelWatch', side_effect=OSError(38, 'no inotify')):
            w = self.waiter(interval=0.3)
            started = time.monotonic()
            self.assertEqual(w.wait(), 'timeout')
        self.assertGreaterEqual(time.monotonic() - started, 0.28)
        self.assertEqual(w.mode, 'polling')

    def test_no_inotify_switch_polls_even_where_inotify_works(self):
        w = self.waiter(interval=0.3, use_inotify=False)
        self.later(0.05, self.write, 'local_a.json')
        self.assertEqual(w.wait(), 'timeout')
        self.assertEqual(w.mode, 'polling')

    def test_a_signal_scans_at_once_while_polling(self):
        for sig in (signal.SIGUSR1, signal.SIGHUP):
            w = self.waiter(interval=30, use_inotify=False)
            self.later(0.1, os.kill, os.getpid(), sig)
            started = time.monotonic()
            self.assertEqual(w.wait(), 'signal', sig)
            self.assertLess(time.monotonic() - started, 5)
            w.close()

    def test_the_signal_handlers_are_put_back(self):
        before = signal.getsignal(signal.SIGUSR1)
        w = self.mod.Waiter(self.root, interval=1)
        self.assertNotEqual(signal.getsignal(signal.SIGUSR1), before)
        w.close()
        self.assertEqual(signal.getsignal(signal.SIGUSR1), before)

    def test_a_missing_folder_polls_and_is_watched_once_it_exists(self):
        root = os.path.join(self.tmp, 'not-yet')
        w = self.mod.Waiter(root, interval=0.2)
        self.addCleanup(w.close)
        self.assertEqual(w.wait(), 'timeout')
        self.assertEqual(w.mode, 'polling')
        if not has_inotify():
            return
        os.makedirs(root)
        w.next_try = 0.0          # the retry is every INOTIFY_RETRY_SECONDS
        self.assertEqual(w.wait(), 'event')
        self.assertEqual(w.mode, 'inotify')


@unittest.skipUnless(has_inotify(), 'this kernel has no inotify')
class KernelWatchTest(WaiterTest):
    """What only runs where inotify exists (every Linux)."""

    def test_the_first_wait_starts_the_watch_and_asks_for_a_pass(self):
        w = self.waiter(interval=30, heartbeat=30)
        started = time.monotonic()
        self.assertEqual(w.wait(), 'event')      # records written before the watch existed need a pass
        self.assertLess(time.monotonic() - started, 1)
        self.assertEqual(w.mode, 'inotify')

    def test_a_record_written_in_place_wakes_it_at_once(self):
        w = self.started(interval=30, heartbeat=30, settle=0.05)
        self.later(0.2, self.write, 'local_a.json')
        started = time.monotonic()
        self.assertEqual(w.wait(), 'event')
        self.assertLess(time.monotonic() - started, 2)

    def test_a_record_renamed_into_place_wakes_it(self):
        """The app (and this script) write a temporary file and rename it over the record."""
        w = self.started(interval=30, heartbeat=30, settle=0.05)
        staging = os.path.join(self.tmp, 'staging.json')
        with open(staging, 'w') as fh:
            fh.write('{}')
        self.later(0.2, os.replace, staging, os.path.join(self.folder, 'local_a.json'))
        self.assertEqual(w.wait(), 'event')

    def test_a_deleted_record_wakes_it(self):
        self.write('local_a.json')
        w = self.started(interval=30, heartbeat=30, settle=0.05)
        self.later(0.2, os.unlink, os.path.join(self.folder, 'local_a.json'))
        self.assertEqual(w.wait(), 'event')

    def test_its_own_temporary_files_do_not_wake_it(self):
        w = self.started(interval=30, heartbeat=0.6, settle=0.05)
        self.later(0.1, self.write, f'{self.mod.TMP_PREFIX}local_a.json.1.part')
        self.assertEqual(w.wait(), 'timeout')

    def test_without_events_it_rescans_at_the_heartbeat(self):
        w = self.started(interval=30, heartbeat=0.3)
        started = time.monotonic()
        self.assertEqual(w.wait(), 'timeout')
        self.assertLess(time.monotonic() - started, 5)

    def test_a_signal_wakes_it_while_watching(self):
        w = self.started(interval=30, heartbeat=30)
        self.later(0.2, os.kill, os.getpid(), signal.SIGUSR1)
        self.assertEqual(w.wait(), 'signal')

    def test_the_folder_of_an_account_that_signs_in_later_is_watched(self):
        """A new account creates its own folder after the service started; its records must not wait a minute."""
        w = self.started(interval=30, heartbeat=30, settle=0.05)
        other = os.path.join(self.root, '33333333-3333-4333-8333-333333333333', self.ORG)
        os.makedirs(other)
        self.assertEqual(w.wait(), 'event')       # the new folders themselves
        while w.wait() == 'event' and len(w.watch.watched) < 5:
            pass                                  # until root, two accounts and two organisations are watched
        self.assertEqual(len(w.watch.watched), 5)
        self.later(0.2, self.write, 'local_b.json', other)
        self.assertEqual(w.wait(), 'event')

    def test_a_dead_watch_falls_back_to_the_interval(self):
        w = self.started(interval=0.4, heartbeat=30)
        with mock.patch.object(w.watch, 'read', return_value=None):
            self.later(0.1, self.write, 'local_a.json')
            started = time.monotonic()
            self.assertEqual(w.wait(), 'timeout')
        self.assertLess(time.monotonic() - started, 5)       # not the 30 s heartbeat
        self.assertEqual(w.mode, 'polling')


class RunLatency(unittest.TestCase):
    """The service itself, on throwaway folders: how long a record takes to reach the other account's folder. An
    account switch loads the new account's folder a second or two after signing in, so the copy has to be there."""

    A = ('11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222')
    B = ('33333333-3333-4333-8333-333333333333', '44444444-4444-4444-8444-444444444444')

    def start(self, *extra):
        self.tmp = tempfile.mkdtemp(prefix='sessions-sync-run-')
        self.addCleanup(__import__('shutil').rmtree, self.tmp, True)
        root = os.path.join(self.tmp, 'config', 'claude-code-sessions')
        self.dirs = [os.path.join(root, *pair) for pair in (self.A, self.B)]
        for d in self.dirs:
            os.makedirs(d)
        env = dict(os.environ, HOME=self.tmp, CLAUDE_SESSIONS_ROOT=root,
                   CLAUDE_SESSIONS_SYNC_STATE=os.path.join(self.tmp, 'state'))
        self.proc = subprocess.Popen([sys.executable, '-I', str(SCRIPT), 'run', '--backup-dir',
                                      os.path.join(self.tmp, 'backups'), *extra],
                                     env=env, cwd=self.tmp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(self.stop)

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
        try:
            self.output = self.proc.communicate(timeout=10)[0]
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.output = self.proc.communicate()[0]

    def copy_time(self, limit):
        sid = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
        name = f'local_{sid}.json'
        with open(os.path.join(self.dirs[0], name), 'w') as fh:
            fh.write('{"sessionId": "local_%s", "title": "t"}' % sid)
        started = time.monotonic()
        while time.monotonic() - started < limit:
            if os.path.isfile(os.path.join(self.dirs[1], name)):
                return time.monotonic() - started
            time.sleep(0.02)
        self.stop()
        self.fail(f'not copied within {limit} s:\n{self.output}')

    @unittest.skipUnless(has_inotify(), 'this kernel has no inotify')
    def test_with_inotify_a_record_reaches_the_other_account_within_a_second(self):
        self.start('--interval', '30')           # a poll could not explain a fast copy
        time.sleep(1.0)                          # first pass done, watch started
        self.assertLess(self.copy_time(5), 1.0)
        self.stop()
        self.assertIn('with inotify', self.output)

    def test_polling_copies_within_the_interval_and_says_so(self):
        self.start('--no-inotify', '--interval', '0.5')
        time.sleep(1.0)
        self.assertLess(self.copy_time(5), 1.5)
        self.stop()
        self.assertIn('polling', self.output)

    def test_status_says_how_run_waits(self):
        proc = subprocess.run([sys.executable, '-I', str(SCRIPT), 'status'], capture_output=True, text=True, timeout=60,
                              env=dict(os.environ, HOME=tempfile.mkdtemp(dir=self._home())), cwd='/')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('run waits on: ', proc.stdout)

    def _home(self):
        home = tempfile.mkdtemp(prefix='sessions-sync-status-')
        self.addCleanup(__import__('shutil').rmtree, home, True)
        return home


class DetectChildren(unittest.TestCase):
    """Each account switch starts `account-switch detect`; the service must collect it when it ends."""

    def test_finished_detect_processes_are_collected(self):
        mod = load_script()
        tmp = tempfile.mkdtemp(prefix='sessions-sync-children-')
        self.addCleanup(__import__('shutil').rmtree, tmp, True)
        syncer = mod.Syncer(os.path.join(tmp, 'root'), os.path.join(tmp, 'state'), os.path.join(tmp, 'backups'))
        done = subprocess.Popen([sys.executable, '-c', 'pass'])
        alive = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
        self.addCleanup(alive.wait)
        self.addCleanup(alive.terminate)
        syncer.children = [done, alive]
        deadline = time.monotonic() + 10
        while len(syncer.children) > 1 and time.monotonic() < deadline:
            syncer.reap_children()
            time.sleep(0.05)
        self.assertEqual(syncer.children, [alive])
        self.assertIsNotNone(done.returncode)    # collected: no defunct process left behind


if __name__ == '__main__':
    unittest.main()
