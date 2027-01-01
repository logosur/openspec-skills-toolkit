"""Contract tests of claude-sessions-sync: one test per promise of scripts/toolkit/behaviors/accounts.yaml.

The script's own `self-test` checks the same rules in one run, and a test runs it; but a check removed from inside the
script is invisible to the behaviour checker. Here each promise is its own test with its own assertions, on throwaway
folders, so dropping one shows in the registry diff. Nothing outside a temporary folder is read or written.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_claude_sessions_sync_contract -v
"""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock
import uuid
from pathlib import Path

from scripts.toolkit.paths import REPO_ROOT

SCRIPT = os.environ.get('CLAUDE_SESSIONS_SYNC_SCRIPT') or str(REPO_ROOT / 'global/scripts/claude-sessions-sync')


def load_script():
    loader = importlib.machinery.SourceFileLoader('claude_sessions_sync_contract', SCRIPT)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


css = load_script()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='css-contract-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / 'claude-code-sessions'
        self.acct_a, self.org_a, self.acct_b, self.org_b = (str(uuid.uuid4()) for _ in range(4))
        self.a = self.root / self.acct_a / self.org_a
        self.b = self.root / self.acct_b / self.org_b
        self.a.mkdir(parents=True)
        self.b.mkdir(parents=True)
        (self.root.parent / 'config.json').write_text(json.dumps({'lastKnownAccountUuid': self.acct_a}))
        self.calls = self.tmp / 'account-switch.calls'
        self.stub = self.tmp / 'account-switch'
        self.stub.write_text(f"import sys\nopen({str(self.calls)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n")
        self.notes = []
        self.now = time.time_ns()

    def syncer(self, **kw):
        syncer = css.Syncer(self.root, self.tmp / 'state', self.tmp / 'backups', account_switch=self.stub,
                            notifier=lambda summary, body, **_: self.notes.append(body), **kw)
        self.addCleanup(lambda: [child.wait(timeout=20) for child in getattr(syncer, 'children', [])])
        return syncer

    def record(self, folder, sid=None, mtime_ns=None, session_id=None, title=None):
        sid = sid or str(uuid.uuid4())
        path = folder / f'local_{sid}.json'
        path.write_text(json.dumps({'sessionId': session_id or f'local_{sid}', 'title': title or sid[:8]}))
        if mtime_ns:
            os.utime(path, ns=(mtime_ns, mtime_ns))
        return path.name

    def wait_children(self, syncer):
        deadline = time.time() + 20
        for child in list(getattr(syncer, 'children', [])):
            child.wait(timeout=max(0.1, deadline - time.time()))
        while not (self.calls.exists() and self.calls.read_text().endswith('\n')) and time.time() < deadline:
            time.sleep(0.05)


class SessionRecords(Base):
    def test_a_session_reaches_every_other_account_folder_with_its_mtime_as_a_private_file(self):
        third = self.root / str(uuid.uuid4()) / str(uuid.uuid4())
        third.mkdir(parents=True)
        r1 = self.record(self.a, mtime_ns=self.now - 10**10)
        r2 = self.record(self.b, mtime_ns=self.now - 9 * 10**9)
        self.syncer().one_pass()
        for folder in (self.b, third):
            self.assertTrue((folder / r1).is_file())
            self.assertEqual((folder / r1).stat().st_mtime_ns, (self.a / r1).stat().st_mtime_ns)
            self.assertEqual((folder / r1).stat().st_mode & 0o777, 0o600)
            self.assertFalse((folder / r1).is_symlink())
        self.assertTrue((self.a / r2).is_file())
        self.assertTrue((third / r2).is_file())

    def test_the_newest_copy_wins_everywhere_and_nothing_bounces_back(self):
        r1 = self.record(self.a, mtime_ns=self.now - 10**10)
        syncer = self.syncer()
        syncer.one_pass()
        (self.b / r1).write_text(json.dumps({'sessionId': r1[:-5], 'title': 'renamed'}))
        os.utime(self.b / r1, ns=(self.now, self.now))
        syncer.one_pass()
        self.assertEqual(json.loads((self.a / r1).read_text())['title'], 'renamed')
        self.assertEqual((self.a / r1).stat().st_mtime_ns, self.now)
        syncer.one_pass()
        self.assertEqual((self.a / r1).stat().st_mtime_ns, self.now)
        self.assertEqual((self.b / r1).stat().st_mtime_ns, self.now)

    def test_a_deletion_goes_to_the_trash_everywhere_and_is_never_copied_back(self):
        r1 = self.record(self.a, mtime_ns=self.now - 10**10)
        syncer = self.syncer()
        syncer.one_pass()
        (self.a / r1).unlink()
        syncer.one_pass()
        self.assertFalse((self.b / r1).exists())
        self.assertTrue(any((self.tmp / 'state' / 'trash').rglob(r1)))
        self.assertIn(r1, syncer.state['tombstones'])
        syncer.one_pass()
        self.assertFalse((self.a / r1).exists())
        self.assertFalse((self.b / r1).exists())

    def test_a_session_recreated_after_its_deletion_syncs_again(self):
        r1 = self.record(self.a, mtime_ns=self.now - 10**10)
        syncer = self.syncer()
        syncer.one_pass()
        (self.a / r1).unlink()
        syncer.one_pass()
        self.record(self.b, sid=r1[6:-5], mtime_ns=self.now + 10**10)
        syncer.one_pass()
        self.assertTrue((self.a / r1).is_file())
        self.assertNotIn(r1, syncer.state['tombstones'])

    def test_only_valid_session_records_in_account_folders_are_copied(self):
        bad = self.record(self.a, session_id='local_other')
        linked = self.record(self.tmp)
        os.symlink(self.tmp / linked, self.a / linked)
        hard = self.record(self.a)
        os.link(self.a / hard, self.tmp / 'hardlink')
        (self.root / 'not-an-account').mkdir()
        stray = self.record(self.root / 'not-an-account')
        (self.a / 'other.json').write_text('{}')
        self.syncer().one_pass()
        for name in (bad, linked, hard, stray, 'other.json'):
            self.assertFalse((self.b / name).exists(), name)
        self.assertEqual(sorted(p.name for p in (self.root / 'not-an-account').iterdir()), [stray])

    def test_the_first_run_backs_up_the_sessions_folder_once(self):
        self.record(self.a)
        syncer = self.syncer()
        syncer.first_run_backup()
        syncer.one_pass()
        self.assertEqual(len(list((self.tmp / 'backups').glob('*.tar.gz'))), 1)
        self.syncer().first_run_backup()
        self.assertEqual(len(list((self.tmp / 'backups').glob('*.tar.gz'))), 1)

    def test_dry_run_copies_nothing_and_keeps_the_state(self):
        syncer = self.syncer()
        syncer.one_pass()
        saved = (self.tmp / 'state' / 'state.json').read_text()
        r3 = self.record(self.b)
        self.syncer(dry_run=True).one_pass()
        self.assertFalse((self.a / r3).exists())
        self.assertEqual((self.tmp / 'state' / 'state.json').read_text(), saved)


class AccountSwitchHandOff(Base):
    def test_the_open_account_is_handed_to_account_switch_detect_once_per_change(self):
        r1 = self.record(self.a, mtime_ns=self.now - 10**10)
        syncer = self.syncer()
        syncer.one_pass()
        syncer.one_pass()
        self.wait_children(syncer)
        lines = self.calls.read_text().splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith(f'detect --account {self.acct_a}'), lines)
        (self.root.parent / 'config.json').write_text(json.dumps({'lastKnownAccountUuid': self.acct_b}))
        # the app saves a session again in the folder of the account it opened: that folder is the open organisation
        (self.b / r1).write_text(json.dumps({'sessionId': r1[:-5], 'title': 'saved'}))
        os.utime(self.b / r1, ns=(self.now, self.now))
        syncer.one_pass()
        self.wait_children(syncer)
        lines = self.calls.read_text().splitlines()
        self.assertEqual(len(lines), 2, lines)
        self.assertEqual(lines[1], f'detect --account {self.acct_b} --org {self.org_b}')

    def test_a_session_new_to_the_open_account_is_notified(self):
        self.record(self.b)
        syncer = self.syncer()
        syncer.one_pass()
        self.assertEqual(len(self.notes), 1, self.notes)
        self.assertTrue(self.notes[0].startswith('1 '), self.notes)

    def test_passes_that_keep_failing_are_told_once_and_taken_back_by_a_good_one(self):
        client, health = mock.Mock(), css.PassHealth()
        with mock.patch.object(css, 'notice_lib', return_value=client), mock.patch.object(css, 'log'):
            health.good()              # an earlier run of the service may have left it on the screen
            health.good()
            client.resolve.assert_called_once_with('sessions:failing')
            for _ in range(7):
                health.bad(OSError('disk'))
            self.assertEqual([c.args[0] for c in client.post.call_args_list], ['sessions:failing'])
            self.assertTrue(client.post.call_args.kwargs['until_resolved'])
            health.good()
            self.assertEqual(client.resolve.call_count, 2)


class ProjectOrder(Base):
    """The Code tab's project order (`LSS-persisted.code-projects-order.<account>`) is copied to every account, only
    while the app is closed, after a copy of the storage that can undo the write."""

    def setUp(self):
        super().setUp()
        self.store = css.app_storage_lib()
        self.assertIsNotNone(self.store, 'lib/app_local_storage.py must sit next to the script')
        self.prefix = css.APP_STORAGE_ITEMS[0]
        self.db = self.root.parent.joinpath(*css.APP_STORAGE_FOLDER)
        self.db.mkdir(parents=True)
        self.origin = b'_https://app.example'
        s = self.store
        manifest = b'\x01' + bytes([len(s.COMPARATOR)]) + s.COMPARATOR + b'\x02\x03' + b'\x03\x04' + b'\x04\x00'
        (self.db / 'MANIFEST-000002').write_bytes(s.frame_record(manifest, 0))
        (self.db / 'CURRENT').write_text('MANIFEST-000002\n')
        (self.db / 'LOCK').write_bytes(b'')

    def put(self, account, order, stamp, seq):
        s = self.store
        text = json.dumps({'value': order, 'tabId': '', 'timestamp': stamp})
        batch = s.encode_batch(seq, [(s.item_key(self.origin, self.prefix + account), s.encode_text(text))])
        with open(self.db / '000003.log', 'ab') as fh:
            fh.write(s.frame_record(batch, fh.tell()))

    def order_of(self, account):
        texts = {name: text for _, name, text in self.store.Snapshot(self.db).items(self.prefix)}
        key = self.prefix + account
        return json.loads(texts[key])['value'] if key in texts else None

    def test_the_project_order_reaches_every_account_only_while_the_app_is_closed(self):
        self.put(self.acct_a, ['two', 'one'], 100, 1)
        os.symlink(f'host-{os.getpid()}', self.root.parent / 'SingletonLock')
        syncer = self.syncer()
        syncer.one_pass()
        self.assertIsNone(self.order_of(self.acct_b))
        (self.root.parent / 'SingletonLock').unlink()
        syncer.one_pass()
        self.assertEqual(self.order_of(self.acct_b), ['two', 'one'])
        self.assertEqual(self.order_of(self.acct_a), ['two', 'one'])

    def test_the_storage_is_copied_before_the_write_and_the_write_can_be_undone(self):
        self.put(self.acct_a, ['two', 'one'], 100, 1)
        syncer = self.syncer()
        syncer.one_pass()
        copies = sorted((self.tmp / 'backups').glob(f'{css.APP_STORAGE_BACKUP_PREFIX}*'))
        undo = syncer.state['app_storage'].get('undo', {})
        self.assertEqual(len(copies), 1)
        self.assertEqual((copies[0] / '000003.log').stat().st_size, undo.get('size_before'))
        self.assertLess(undo.get('size_before'), (self.db / '000003.log').stat().st_size)
        self.assertEqual(undo.get('log'), '000003.log')

    def test_the_newest_order_wins_in_every_account(self):
        self.put(self.acct_a, ['two', 'one'], 100, 1)
        syncer = self.syncer()
        syncer.one_pass()
        self.put(self.acct_b, ['one', 'two'], 200, 10)
        syncer.one_pass()
        self.assertEqual(self.order_of(self.acct_a), ['one', 'two'])
        self.assertEqual(self.order_of(self.acct_b), ['one', 'two'])


if __name__ == '__main__':
    unittest.main()
