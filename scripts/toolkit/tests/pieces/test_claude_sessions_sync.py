"""claude-sessions-sync: its self-test passes from the repo copy, and it never reaches past a sandbox HOME."""
import importlib.machinery
import json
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
from scripts.toolkit.tests.pieces.test_app_local_storage import Folder, value, store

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


PREFIX = 'LSS-persisted.code-projects-order.'
ACCT = ('11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222',
        '33333333-3333-4333-8333-333333333333')
ORG = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'


class AppStorageFixture:
    """A fake data folder of the app: three accounts, the Local Storage built by hand, a config.json that says which
    account is open, and a SingletonLock that says whether the app runs. Synthetic ids only."""

    def build(self, case):
        self.mod = load_script()
        self.tmp = tempfile.mkdtemp(prefix='sessions-sync-storage-')
        case.addCleanup(__import__('shutil').rmtree, self.tmp, True)
        self.config = os.path.join(self.tmp, 'config')
        self.root = os.path.join(self.config, 'claude-code-sessions')
        for account in ACCT:
            os.makedirs(os.path.join(self.root, account, ORG))
        os.makedirs(os.path.join(self.config, 'Local Storage'))
        self.folder = Folder(os.path.join(self.config, 'Local Storage'))
        self.lock = os.path.join(self.config, 'SingletonLock')
        self.log = self.folder.log
        self.open_account(ACCT[0])
        self.syncer = self.make_syncer()

    def make_syncer(self):
        return self.mod.Syncer(self.root, os.path.join(self.tmp, 'state'), os.path.join(self.tmp, 'backups'),
                               account_switch=os.path.join(self.tmp, 'none'), notifier=lambda *_: None)

    def open_account(self, account):
        with open(os.path.join(self.config, 'config.json'), 'w') as fh:
            fh.write('{"lastKnownAccountUuid": "%s"}' % account)

    def run_app(self, running):
        if running and not os.path.islink(self.lock):
            os.symlink(f'host-{os.getpid()}', self.lock)
        if not running and os.path.islink(self.lock):
            os.unlink(self.lock)

    def next_sequence(self):
        """What the app would number its next write: one past the newest of the storage (the service's own too)."""
        try:
            return store.Snapshot(self.folder.path).last_sequence + 1
        except store.Unsupported:                            # a test tore the log on purpose
            return 10 ** 6

    def put(self, account, order, stamp):
        self.folder.put(self.next_sequence(), PREFIX + account, value(order, stamp))

    def delete(self, *accounts):
        for account in accounts:
            self.folder.delete(self.next_sequence(), PREFIX + account)

    def order_of(self, account):
        texts = {name: text for _, name, text in store.Snapshot(self.folder.path).items(PREFIX)}
        return json.loads(texts[PREFIX + account])['value'] if PREFIX + account in texts else None

    def orders(self):
        return [self.order_of(account) for account in ACCT]

    def observe_now(self):
        self.syncer.observed = (None, float('-inf'))
        return self.syncer.observe_app_storage()


class ProjectOrderAfterASwitch(AppStorageFixture, unittest.TestCase):
    """2026-12-11: after a switch of account some accounts had no project order. The app deletes the items of the other
    accounts when one signs in; the order must come back to all of them once the app is closed, and an order he removed
    himself must not."""

    def setUp(self):
        self.build(self)

    def settled(self, order, stamp):
        """Every account holds `order`, as after a normal closed-app copy."""
        self.put(ACCT[0], order, stamp)
        self.syncer.one_pass()
        self.assertEqual(self.orders(), [order] * 3)

    def test_the_sign_in_clean_up_is_undone_when_the_app_is_closed(self):
        self.settled(['a', 'b'], 100)
        self.run_app(True)
        self.put(ACCT[0], ['b', 'a'], 200)                   # dragged by hand
        self.delete(ACCT[1], ACCT[2])                        # the app signs in A again and deletes the others
        size = self.log.stat().st_size
        self.syncer.one_pass()
        self.assertEqual(self.log.stat().st_size, size, 'something was written under a running app')
        self.run_app(False)
        self.syncer.one_pass()
        self.assertEqual(self.orders(), [['b', 'a']] * 3)

    def test_after_a_switch_the_account_that_signed_in_gets_the_newest_order_not_its_old_copy(self):
        """The other direction. The newest order lives only in the item the app deleted at the switch."""
        self.settled(['old'], 100)
        self.run_app(True)
        self.put(ACCT[0], ['newest'], 300)
        self.assertTrue(self.observe_now(), 'the order dragged while the app runs is kept')
        self.delete(ACCT[0], ACCT[2])                        # B signs in holding its old copy
        self.open_account(ACCT[1])
        self.observe_now()
        self.run_app(False)
        self.syncer.one_pass()
        self.assertEqual(self.orders(), [['newest']] * 3)

    def test_a_switch_that_tombstones_every_account_is_not_a_removal(self):
        self.settled(['kept'], 100)
        self.run_app(True)
        self.delete(*ACCT)
        self.open_account(ACCT[1])
        self.observe_now()
        self.run_app(False)
        self.syncer.one_pass()
        self.assertEqual(self.orders(), [['kept']] * 3)

    def test_the_config_may_change_after_the_deletions_without_losing_the_order(self):
        """The app's deletions can be on disk before config.json names the new account: one sighting is not a removal."""
        self.settled(['kept'], 100)
        self.run_app(True)
        self.delete(*ACCT)
        self.observe_now()                                   # still A in config.json: looks like his removal
        self.assertIn(PREFIX, self.syncer.state['app_storage']['newest'])
        self.open_account(ACCT[1])
        self.observe_now()
        self.run_app(False)
        self.syncer.one_pass()
        self.assertEqual(self.orders(), [['kept']] * 3)

    def test_an_order_he_removed_is_not_brought_back(self):
        self.settled(['kept'], 100)
        self.run_app(True)
        self.delete(*ACCT)                                   # his removal, on the account he has open
        self.run_app(False)
        self.syncer.one_pass()
        self.assertEqual(self.orders(), [None] * 3)
        self.assertNotIn(PREFIX, self.syncer.state['app_storage'].get('newest', {}))

    def test_a_removal_seen_twice_under_a_running_app_drops_the_kept_order(self):
        """Compaction can erase the tombstones before the app closes, so the removal is recorded while it is visible."""
        self.settled(['kept'], 100)
        self.run_app(True)
        self.delete(*ACCT)
        self.observe_now()
        self.assertIn(PREFIX, self.syncer.state['app_storage']['newest'])
        self.put(ACCT[2], ['other'], 1)                      # any change of the storage
        self.delete(ACCT[2])
        self.observe_now()
        self.assertNotIn(PREFIX, self.syncer.state['app_storage'].get('newest', {}))
        self.run_app(False)
        self.syncer.one_pass()
        self.assertEqual(self.orders(), [None] * 3)

    def test_an_unknown_open_account_brings_nothing_back_from_the_kept_copy(self):
        self.settled(['kept'], 100)
        self.delete(*ACCT)
        os.unlink(os.path.join(self.config, 'config.json'))
        self.syncer.one_pass()
        self.assertEqual(self.orders(), [None] * 3)
        self.assertIn(PREFIX, self.syncer.state['app_storage']['newest'], 'left in the state for when it is known')

    def kept_in_state(self):
        return json.dumps(self.syncer.state['app_storage'].get('newest', {}), sort_keys=True)

    def sign_in_b_with_the_app_still_naming_a(self):
        """The newest order only lives in the state; B signed in holding an old copy; the app deleted the items of A
        and C but config.json still names A."""
        self.settled(['old'], 100)
        self.run_app(True)
        self.put(ACCT[0], ['newest'], 300)
        self.assertTrue(self.observe_now())
        self.delete(ACCT[0], ACCT[2])
        self.put(ACCT[1], ['old'], 100)                      # B's own item, written again at its sign-in

    def test_after_a_switch_the_first_read_sees_the_stale_config_and_the_order_survives(self):
        self.sign_in_b_with_the_app_still_naming_a()
        before = self.kept_in_state()
        self.observe_now()                                   # one read: config.json still names A
        self.assertEqual(self.kept_in_state(), before, 'the newer order stays in the state, untouched')
        self.assertEqual(json.loads(json.loads(before)[PREFIX]['text'])['value'], ['newest'])
        self.open_account(ACCT[1])                           # config.json catches up
        self.observe_now()
        self.run_app(False)
        self.syncer.one_pass()
        self.assertEqual(self.orders(), [['newest']] * 3)

    def test_a_stale_config_seen_twice_one_read_apart_is_taken_as_his_removal(self):
        self.sign_in_b_with_the_app_still_naming_a()
        self.observe_now()
        self.assertIn(PREFIX, self.syncer.state['app_storage']['removal_seen'])
        self.put(ACCT[2], ['other'], 1)                      # any change of the storage, so it is read again
        self.delete(ACCT[2])
        self.observe_now()
        order = json.loads(json.loads(self.kept_in_state())[PREFIX]['text'])['value']
        self.assertEqual(order, ['old'], 'the same picture twice: the removal is believed')
        self.assertNotIn(PREFIX, self.syncer.state['app_storage']['removal_seen'])

    def test_the_app_closing_after_a_stale_read_with_the_config_caught_up_keeps_the_order(self):
        self.sign_in_b_with_the_app_still_naming_a()
        self.observe_now()
        self.open_account(ACCT[1])
        self.run_app(False)
        self.syncer.one_pass()
        self.assertEqual(self.orders(), [['newest']] * 3)

    def prepare_unknown_open_account(self):
        self.settled(['old'], 100)
        self.run_app(True)
        self.put(ACCT[0], ['newest'], 300)
        self.assertTrue(self.observe_now())
        self.delete(ACCT[0], ACCT[2])
        os.unlink(os.path.join(self.config, 'config.json'))

    def test_an_unknown_open_account_changes_nothing_while_the_app_runs_and_says_so_once(self):
        self.prepare_unknown_open_account()
        before, size = self.kept_in_state(), self.log.stat().st_size
        with mock.patch.object(self.mod, 'log') as said:
            self.assertFalse(self.observe_now())
            self.put(ACCT[2], ['other'], 1)
            self.delete(ACCT[2])
            self.assertFalse(self.observe_now())
        self.assertEqual(self.kept_in_state(), before)
        self.assertEqual(self.syncer.state['app_storage'].get('removal_seen', {}), {})
        self.assertEqual(len([c for c in said.call_args_list if 'not known' in c.args[0]]), 1)
        lines = ' '.join(self.syncer.app_storage_report())
        self.assertIn('kept aside', lines)
        self.assertNotIn('have the newest order', lines)
        self.assertGreater(self.log.stat().st_size, size)    # only the test's own writes

    def test_an_unknown_open_account_writes_nothing_when_closed_and_the_order_returns_once_it_is_known(self):
        self.prepare_unknown_open_account()
        self.run_app(False)
        before = self.kept_in_state()
        size = self.log.stat().st_size
        with mock.patch.object(self.mod, 'log') as said:
            self.syncer.one_pass()
            self.syncer.one_pass()
        self.assertEqual(self.log.stat().st_size, size, 'nothing may be written while the open account is unknown')
        self.assertEqual(self.orders(), [None, ['old'], None])
        self.assertEqual(self.kept_in_state(), before)
        self.assertEqual(len([c for c in said.call_args_list if 'not known' in c.args[0]]), 1)
        self.assertIn('kept aside', ' '.join(self.syncer.app_storage_report()))
        self.open_account(ACCT[1])
        self.syncer.one_pass()
        self.assertEqual(self.orders(), [['newest']] * 3)

    def test_an_unknown_open_account_does_not_stop_the_copy_when_a_live_order_is_newer(self):
        self.settled(['old'], 100)
        self.put(ACCT[1], ['live'], 200)
        os.unlink(os.path.join(self.config, 'config.json'))
        self.syncer.one_pass()
        self.assertEqual(self.orders(), [['live']] * 3)

    def test_status_does_not_claim_the_newest_order_while_a_removal_is_unconfirmed(self):
        self.sign_in_b_with_the_app_still_naming_a()
        self.observe_now()
        lines = ' '.join(self.syncer.app_storage_report())
        self.assertIn('kept aside', lines)
        self.assertNotIn('have the newest order', lines)

    def test_what_the_app_does_while_it_runs_is_only_read(self):
        self.settled(['one'], 100)
        self.run_app(True)
        before = {p.name: p.read_bytes() for p in self.folder.path.iterdir()}
        self.put(ACCT[0], ['two'], 200)
        self.delete(ACCT[1])
        before = {p.name: p.read_bytes() for p in self.folder.path.iterdir()}
        self.observe_now()
        self.syncer.one_pass()
        self.assertEqual({p.name: p.read_bytes() for p in self.folder.path.iterdir()}, before)

    def test_a_storage_that_cannot_be_read_under_the_running_app_is_skipped(self):
        self.settled(['one'], 100)
        self.run_app(True)
        self.log.write_bytes(self.log.read_bytes() + b'torn')
        self.assertFalse(self.observe_now())
        self.assertIn(PREFIX, self.syncer.state['app_storage']['newest'])

    def test_reading_under_the_app_is_throttled_and_only_when_the_storage_changed(self):
        self.settled(['one'], 100)
        self.run_app(True)
        self.put(ACCT[0], ['two'], 200)
        self.assertTrue(self.syncer.observe_app_storage())
        self.put(ACCT[0], ['three'], 300)
        self.assertFalse(self.syncer.observe_app_storage(), 'read again within the interval')
        self.syncer.observed = (self.syncer.observed[0], float('-inf'))
        self.assertTrue(self.syncer.observe_app_storage())

    def test_status_says_how_many_accounts_have_the_newest_order(self):
        self.settled(['one'], 100)
        self.run_app(True)
        self.put(ACCT[0], ['two'], 200)
        self.delete(ACCT[1], ACCT[2])
        lines = self.syncer.app_storage_report()
        self.assertIn('project order: 1 of 3 accounts have the newest order; pending until the app is closed', lines)
        self.assertIn(f'  {ACCT[1][:8]}  older or none', lines)
        self.assertIn(f'  {ACCT[0][:8]}  newest', lines)
        self.run_app(False)
        self.assertIn('the next pass copies it', ' '.join(self.syncer.app_storage_report()))
        self.syncer.one_pass()
        self.assertEqual(self.syncer.app_storage_report(), ['project order: all 3 accounts have the newest order'])

    def test_status_with_no_order_anywhere(self):
        self.assertEqual(self.syncer.app_storage_report(), ['project order: no account has one'])


class ClosedWindow(AppStorageFixture, unittest.TestCase):
    """The copy must happen the moment the app lets go of its storage, also when it restarts within seconds: the
    service looked at it only on the heartbeat (every 60 s) and a quick restart was never seen as 'closed'."""

    def setUp(self):
        self.build(self)

    def start_service(self):
        env = dict(os.environ, HOME=self.tmp, CLAUDE_SESSIONS_ROOT=self.root,
                   CLAUDE_SESSIONS_SYNC_STATE=os.path.join(self.tmp, 'state'))
        self.proc = subprocess.Popen([sys.executable, '-I', str(SCRIPT), 'run', '--interval', '30', '--backup-dir',
                                      os.path.join(self.tmp, 'backups')], env=env, cwd=self.tmp,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(self.stop_service)
        time.sleep(1.5)                                      # first pass done, watches started

    def stop_service(self):
        if self.proc.poll() is None:
            self.proc.terminate()
        try:
            self.output = self.proc.communicate(timeout=10)[0]
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.output = self.proc.communicate()[0]

    def wait_for_copy(self, limit):
        started = time.monotonic()
        while time.monotonic() - started < limit:
            if self.orders()[1] is not None:
                return time.monotonic() - started
            time.sleep(0.02)
        self.stop_service()
        self.fail(f'not copied within {limit} s:\n{self.output}')

    def wait_for_pass_to_finish(self, limit):
        """The copy is visible in the storage before the service logs it and saves its state, in that order. Stopping
        at once kills it between the write and the log line, so wait for the state with the copy's mark: it is saved
        last. Bounded: a service that never gets there fails the test with its output."""
        state = os.path.join(self.tmp, 'state', 'state.json')
        started = time.monotonic()
        while time.monotonic() - started < limit:
            try:
                with open(state) as fh:
                    if json.load(fh).get('app_storage', {}).get('last_copy'):
                        return
            except (OSError, ValueError):
                pass                                         # not written yet, or being replaced
            time.sleep(0.02)
        self.stop_service()
        self.fail(f'the service did not finish its pass within {limit} s of the copy:\n{self.output}')

    @unittest.skipUnless(has_inotify(), 'this kernel has no inotify')
    def test_a_restart_of_a_second_or_two_is_enough(self):
        self.run_app(True)
        self.put(ACCT[0], ['dragged'], 100)
        self.start_service()
        self.assertEqual(self.orders(), [['dragged'], None, None], 'nothing may be written under a running app')
        os.unlink(self.lock)                                 # the app quits...
        back = threading.Timer(1.5, self.run_app, (True,))   # ...and is back 1.5 s later
        self.addCleanup(back.cancel)                         # runs before the temporary folder is removed
        back.start()
        self.assertLess(self.wait_for_copy(1.4), 1.4, 'the copy waited for the heartbeat')
        self.wait_for_pass_to_finish(10)
        self.stop_service()
        self.assertIn('app preferences copied to other accounts', self.output)

    @unittest.skipUnless(has_inotify(), 'this kernel has no inotify')
    def test_the_lock_going_away_is_the_only_file_of_the_apps_folder_that_wakes_it(self):
        mod = load_script()
        watch = mod.KernelWatch(self.root)
        self.addCleanup(watch.close)
        with open(os.path.join(self.config, 'Cookies'), 'w') as fh:
            fh.write('x')
        os.unlink(os.path.join(self.config, 'Cookies'))
        self.assertEqual(watch.read(), [])
        self.run_app(True)
        self.assertEqual(watch.read(), [])
        self.run_app(False)
        self.assertEqual(watch.read(), [mod.APP_CLOSED_EVENT])

    def test_a_held_storage_is_tried_again_a_few_times_and_never_written_while_the_app_is_back(self):
        self.put(ACCT[0], ['dragged'], 100)
        calls = []
        real = self.syncer.sync_app_storage

        def busy_twice():
            calls.append(1)
            if len(calls) < 3:
                self.syncer.storage_busy = True
                return False
            return real()
        self.syncer.sync_app_storage = busy_twice
        with mock.patch.object(self.mod, 'APP_CLOSED_RETRY_SECONDS', 0.01):
            self.syncer.after_app_closed()
        self.assertEqual(len(calls), 3)
        self.assertEqual(self.orders(), [['dragged']] * 3)
        calls.clear()
        self.run_app(True)
        self.syncer.after_app_closed()
        self.assertEqual(calls, [], 'the app is back: nothing is asked of its storage')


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
