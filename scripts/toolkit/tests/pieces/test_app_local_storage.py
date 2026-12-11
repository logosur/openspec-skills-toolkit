"""app_local_storage: the app's Local Storage (a LevelDB folder) read whole and added to, standard library only.
The folders here are built by hand, byte by byte, so the reader is checked against the format and not against itself."""
import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.toolkit.paths import REPO_ROOT

LIB = REPO_ROOT / 'global/scripts/lib'
sys.path.insert(0, str(LIB))
import app_local_storage as store  # noqa: E402

PREFIX = 'pref.order.'
ORIGIN = b'_https://app.example'
A = '11111111-1111-4111-8111-111111111111'
B = '22222222-2222-4222-8222-222222222222'
C = '33333333-3333-4333-8333-333333333333'


def value(order, stamp):
    return json.dumps({'value': order, 'tabId': '', 'timestamp': stamp})


def block(entries):
    body = b''.join(b'\x00' + store.write_varint(len(k)) + store.write_varint(len(v)) + k + v for k, v in entries)
    return body + struct.pack('<II', 0, 1)


def table(rows):
    """One uncompressed data block. rows: (user key, sequence, value or None)."""
    entries = [(key + ((seq << 8) | (0 if val is None else 1)).to_bytes(8, 'little'), val or b'')
               for key, seq, val in rows]
    data = block(entries)
    out = data + b'\x00' + b'\x00\x00\x00\x00'
    meta_at = len(out)
    meta = block([])
    out += meta + b'\x00' + b'\x00\x00\x00\x00'
    index_at = len(out)
    index = block([(entries[-1][0], store.write_varint(0) + store.write_varint(len(data)))])
    out += index + b'\x00' + b'\x00\x00\x00\x00'
    footer = (store.write_varint(meta_at) + store.write_varint(len(meta))
              + store.write_varint(index_at) + store.write_varint(len(index)))
    return out + footer.ljust(40, b'\x00') + struct.pack('<Q', store.TABLE_MAGIC)


def manifest(log_number=3, last_sequence=0, files=(), comparator=store.COMPARATOR):
    edit = b'\x01' + store.write_varint(len(comparator)) + comparator
    edit += b'\x02' + store.write_varint(log_number) + b'\x04' + store.write_varint(last_sequence)
    for number in files:
        edit += b'\x07\x00' + store.write_varint(number) + b'\x00\x01a\x01z'
    return store.frame_record(edit, 0)


class Folder:
    def __init__(self, tmp, **manifest_args):
        self.path = Path(tmp) / 'leveldb'
        self.path.mkdir()
        (self.path / 'MANIFEST-000002').write_bytes(manifest(**manifest_args))
        (self.path / 'CURRENT').write_text('MANIFEST-000002\n')
        (self.path / 'LOCK').write_bytes(b'')
        self.log = self.path / '000003.log'
        self.log.write_bytes(b'')

    def put(self, sequence, name, text, origin=ORIGIN):
        batch = store.encode_batch(sequence, [(store.item_key(origin, name), store.encode_text(text))])
        with open(self.log, 'ab') as fh:
            fh.write(store.frame_record(batch, fh.tell()))

    def delete(self, sequence, name, origin=ORIGIN):
        key = store.item_key(origin, name)
        batch = struct.pack('<QI', sequence, 1) + b'\x00' + store.write_varint(len(key)) + key
        with open(self.log, 'ab') as fh:
            fh.write(store.frame_record(batch, fh.tell()))

    def items(self, prefix=PREFIX):
        return {name: text for _, name, text in store.Snapshot(self.path).items(prefix)}


class Format(unittest.TestCase):
    def test_crc32c_known_value(self):
        self.assertEqual(store.crc32c(b'123456789'), 0xE3069283)

    def test_snappy_literal_and_overlapping_copy(self):
        self.assertEqual(store.snappy_decompress(b'\x0c\x08abc\x15\x03'), b'abcabcabcabc')

    def test_snappy_rejects_a_wrong_length(self):
        with self.assertRaises(store.Unsupported):
            store.snappy_decompress(b'\x0d\x08abc\x15\x03')

    def test_a_record_larger_than_a_block_round_trips(self):
        payload = bytes(range(256)) * 400
        for start in (12, store.BLOCK_SIZE - 3, store.BLOCK_SIZE - 6, store.BLOCK_SIZE - 7, store.BLOCK_SIZE):
            first = b'f' * (start - store.HEADER_SIZE)      # one record that leaves the file `start` bytes long
            data = store.frame_record(first, 0)
            self.assertEqual(len(data), start)
            records, clean = store.read_log(data + store.frame_record(payload, len(data)))
            self.assertTrue(clean, start)
            self.assertEqual(records, [first, payload], start)

    def test_a_torn_tail_is_not_clean(self):
        whole = store.frame_record(b'payload', 0)
        for torn in (whole[:-1], whole + b'\x01', whole[:3]):
            self.assertFalse(store.read_log(torn)[1])
        damaged = bytearray(whole)
        damaged[-1] ^= 1
        self.assertFalse(store.read_log(bytes(damaged))[1])


class Reading(unittest.TestCase):
    def test_tables_and_logs_merge_by_sequence_and_deletions_hide(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Folder(tmp, files=(5,), last_sequence=9)
            key = lambda name: store.item_key(ORIGIN, name)  # noqa: E731
            (folder.path / '000005.ldb').write_bytes(table([
                (key(PREFIX + A), 4, store.encode_text('old')),
                (key(PREFIX + B), 5, store.encode_text('gone')),
                (key(PREFIX + C), 6, store.encode_text('kept')),
                (key('other'), 7, store.encode_text('x')),
            ]))
            folder.put(20, PREFIX + A, 'new')
            with open(folder.log, 'ab') as fh:
                delete = struct.pack('<QI', 21, 1) + b'\x00' + store.write_varint(len(key(PREFIX + B))) + key(PREFIX + B)
                fh.write(store.frame_record(delete, fh.tell()))
            snap = store.Snapshot(folder.path)
            self.assertEqual(folder.items(), {PREFIX + A: 'new', PREFIX + C: 'kept'})
            self.assertEqual(snap.last_sequence, 21)
            self.assertTrue(snap.logs_clean)

    def test_utf16_values_and_items_of_other_origins(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Folder(tmp)
            folder.put(1, PREFIX + A, 'ñandú €')
            folder.put(2, PREFIX + B, 'plain', origin=b'_https://other.example')
            found = store.Snapshot(folder.path).items(PREFIX)
            self.assertEqual([(o, t) for o, _, t in found],
                             [(ORIGIN, 'ñandú €'), (b'_https://other.example', 'plain')])

    def test_what_is_not_understood_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(store.Unsupported):
                store.Snapshot(Folder(tmp, comparator=b'idb_cmp1').path)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(store.Unsupported):
                store.Snapshot(Folder(tmp, files=(7,)).path)          # the manifest names a table that is not there
        with tempfile.TemporaryDirectory() as tmp:
            folder = Folder(tmp, files=(5,))
            data = bytearray(table([(b'k', 1, b'v')]))
            data[data.index(b'v' + struct.pack('<II', 0, 1)) + 9] = 2  # an unknown compression for the data block
            (folder.path / '000005.ldb').write_bytes(bytes(data))
            with self.assertRaises(store.Unsupported):
                store.Snapshot(folder.path)

    def test_damaged_bytes_are_unsupported_not_a_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Folder(tmp, files=(5,))
            whole = table([(b'k', 1, b'v')])
            for damaged in (whole[:20] + whole[-48:], b'\x00' * 8 + whole[-48:]):
                (folder.path / '000005.ldb').write_bytes(damaged)
                with self.assertRaises(store.Unsupported):
                    store.Snapshot(folder.path)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Folder(tmp)
            with open(folder.log, 'ab') as fh:
                fh.write(store.frame_record(struct.pack('<QI', 1, 3) + b'\x01\x05ab', 0))   # a batch cut short
            with self.assertRaises(store.Unsupported):
                store.Snapshot(folder.path)
        with self.assertRaises(store.Unsupported):
            store.snappy_decompress(b'\x0c\x08abc\x15')      # a copy whose offset byte is missing

    def test_logs_older_than_the_manifest_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Folder(tmp, log_number=8)
            folder.put(1, PREFIX + A, 'stale')
            folder.log = folder.path / '000008.log'
            folder.put(2, PREFIX + B, 'live')
            self.assertEqual(folder.items(), {PREFIX + B: 'live'})
            self.assertEqual(store.Snapshot(folder.path).log_path.name, '000008.log')


class Writing(unittest.TestCase):
    def test_items_are_added_after_everything_else(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Folder(tmp, last_sequence=40)
            folder.put(41, PREFIX + A, 'one')
            snap = store.Snapshot(folder.path)
            store.append_items(snap, [(ORIGIN, PREFIX + B, 'one'), (ORIGIN, PREFIX + C, 'x' * 70000)])
            after = store.Snapshot(folder.path)
            self.assertTrue(after.logs_clean)
            self.assertEqual(after.last_sequence, 43)
            self.assertEqual(folder.items()[PREFIX + B], 'one')
            self.assertEqual(len(folder.items()[PREFIX + C]), 70000)
            self.assertEqual(folder.items()[PREFIX + A], 'one')

    def test_nothing_is_written_while_another_process_holds_the_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Folder(tmp)
            folder.put(1, PREFIX + A, 'one')
            holder = subprocess.Popen(
                [sys.executable, '-c', 'import fcntl,sys\nf=open(sys.argv[1],"r+b")\nfcntl.lockf(f,fcntl.LOCK_EX)\n'
                 'print("held",flush=True)\nsys.stdin.read()', str(folder.path / 'LOCK')],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            try:
                self.assertEqual(holder.stdout.readline().strip(), b'held')
                before = folder.log.read_bytes()
                with self.assertRaises(store.Busy):
                    store.append_items(store.Snapshot(folder.path), [(ORIGIN, PREFIX + B, 'one')])
                self.assertEqual(folder.log.read_bytes(), before)
            finally:
                holder.communicate(b'')

    def test_the_app_is_asked_about_again_under_the_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Folder(tmp)
            folder.put(1, PREFIX + A, 'one')
            before = folder.log.read_bytes()
            asked = []

            def still_closed():
                # Asked while this process holds the folder's lock: another process cannot take it now.
                probe = subprocess.run(
                    [sys.executable, '-c', 'import fcntl,sys\nf=open(sys.argv[1],"r+b")\n'
                     'try:\n fcntl.lockf(f,fcntl.LOCK_EX|fcntl.LOCK_NB)\n print("free")\n'
                     'except OSError:\n print("held")', str(folder.path / 'LOCK')], capture_output=True, text=True)
                asked.append(probe.stdout.strip())
                return False

            with self.assertRaises(store.Busy):
                store.append_items(store.Snapshot(folder.path), [(ORIGIN, PREFIX + B, 'one')], still_closed)
            self.assertEqual(asked, ['held'])
            self.assertEqual(folder.log.read_bytes(), before)
            store.append_items(store.Snapshot(folder.path), [(ORIGIN, PREFIX + B, 'one')], lambda: True)
            self.assertEqual(folder.items()[PREFIX + B], 'one')

    def test_nothing_is_written_if_the_folder_changed_or_is_torn(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Folder(tmp)
            folder.put(1, PREFIX + A, 'one')
            snap = store.Snapshot(folder.path)
            folder.put(2, PREFIX + A, 'two')
            before = folder.log.read_bytes()
            with self.assertRaises(store.Busy):
                store.append_items(snap, [(ORIGIN, PREFIX + B, 'one')])
            with open(folder.log, 'ab') as fh:
                fh.write(b'torn')
            with self.assertRaises(store.Unsupported):
                store.append_items(store.Snapshot(folder.path), [(ORIGIN, PREFIX + B, 'one')])
            self.assertEqual(folder.log.read_bytes(), before + b'torn')

    def test_a_folder_without_a_log_is_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Folder(tmp)
            folder.log.unlink()
            with self.assertRaises(store.Unsupported):
                store.append_items(store.Snapshot(folder.path), [(ORIGIN, PREFIX + B, 'one')])


class Planning(unittest.TestCase):
    def plan(self, found, accounts=(A, B, C), saved=None):
        return store.plan_account_copies([(ORIGIN, PREFIX + acct, text) for acct, text in found], PREFIX,
                                         list(accounts), saved)

    def test_the_newest_value_goes_to_the_accounts_that_lack_it(self):
        new, old = value(['b', 'a'], 200), value(['a', 'b'], 100)
        writes, newest = self.plan([(A, old), (B, new)])
        self.assertEqual(writes, [(ORIGIN, PREFIX + A, new), (ORIGIN, PREFIX + C, new)])
        self.assertEqual(newest, {'origin': ORIGIN.decode(), 'text': new})

    def test_nothing_to_write_when_every_account_has_it(self):
        text = value(['a'], 5)
        self.assertEqual(self.plan([(A, text), (B, text), (C, text)])[0], [])

    def test_no_value_anywhere_writes_nothing(self):
        self.assertEqual(self.plan([]), ([], None))

    def test_a_saved_value_comes_back_but_never_beats_a_newer_one(self):
        saved = {'origin': ORIGIN.decode(), 'text': value(['kept'], 100)}
        writes, _ = self.plan([], saved=saved)
        self.assertEqual([w[1] for w in writes], [PREFIX + A, PREFIX + B, PREFIX + C])
        newer = value(['dragged'], 300)
        writes, newest = self.plan([(A, newer)], saved=saved)
        self.assertEqual(newest['text'], newer)
        self.assertEqual({w[2] for w in writes}, {newer})

    def test_names_that_are_not_an_account_and_broken_values_do_not_count(self):
        good = value(['a'], 1)
        writes, newest = self.plan([('not-an-account', value(['x'], 999)), (A, 'not json'), (B, good)],
                                   accounts=(A, B, 'also-not-an-account'))
        self.assertEqual(newest['text'], good)
        self.assertEqual(writes, [(ORIGIN, PREFIX + A, good)])


class PlanFixture:
    """A hand-built storage and the plan made from it."""

    ACCOUNTS = [A, B, C]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Folder(self.tmp.name)

    def plan(self, saved=None, active=A, accounts=None, **extra):
        return store.plan_from_snapshot(store.Snapshot(self.folder.path), PREFIX, accounts or self.ACCOUNTS, saved, active,
                                        **extra)

    def kept(self, text, sequence, active=A):
        return {'origin': ORIGIN.decode(), 'text': text, 'sequence': sequence, 'active': active}


class WhatComesBack(PlanFixture, unittest.TestCase):
    """The order the service kept comes back to every account, except when the developer removed it himself.
    2026-12-11: after a switch of account the app had deleted the other accounts' items (consecutive tombstones) and
    the old rule read that as 'he removed the order'. These are the cases, on storages built by hand."""

    def test_the_sign_in_clean_up_does_not_stop_the_copy(self):
        """The app deletes the items of the other accounts and keeps the one that signed in: both get it back."""
        new = value(['b', 'a'], 300)
        self.folder.put(10, PREFIX + A, value(['old'], 100))
        self.folder.put(11, PREFIX + B, value(['old'], 100))
        self.folder.put(12, PREFIX + C, value(['old'], 100))
        self.folder.delete(20, PREFIX + B)
        self.folder.delete(21, PREFIX + C)
        self.folder.put(30, PREFIX + A, new)
        writes, newest, removed = self.plan(active=A)
        self.assertEqual({w[1] for w in writes}, {PREFIX + B, PREFIX + C})
        self.assertEqual({w[2] for w in writes}, {new})
        self.assertFalse(removed)
        self.assertEqual((newest['text'], newest['sequence'], newest['active']), (new, 30, A))

    def test_after_the_switch_the_kept_order_beats_the_old_copy_of_the_account_that_signed_in(self):
        """The other direction: B signs in holding an old copy, A and C are deleted; the newest order is only in the state."""
        kept = value(['newest'], 300)
        self.folder.put(10, PREFIX + B, value(['old'], 100))
        self.folder.delete(20, PREFIX + A)
        self.folder.delete(21, PREFIX + C)
        writes, newest, removed = self.plan(self.kept(kept, 15, active=A), active=B)
        self.assertEqual({w[1] for w in writes}, {PREFIX + A, PREFIX + B, PREFIX + C})
        self.assertEqual({w[2] for w in writes}, {kept})
        self.assertFalse(removed)
        self.assertEqual(newest['active'], B)

    def test_the_sign_in_clean_up_is_not_a_removal_even_when_it_tombstones_the_open_account(self):
        """A change of account since the value was kept: whatever the app deleted at the sign-in is not his doing."""
        kept = value(['newest'], 300)
        self.folder.delete(20, PREFIX + A)
        self.folder.delete(21, PREFIX + B)
        self.folder.delete(22, PREFIX + C)
        writes, newest, removed = self.plan(self.kept(kept, 15, active=A), active=B)
        self.assertEqual(len(writes), 3)
        self.assertFalse(removed)
        self.assertGreaterEqual(newest['sequence'], 22)

    def test_an_old_deletion_of_the_open_account_does_not_hide_a_newer_order(self):
        self.folder.delete(5, PREFIX + B)
        self.folder.delete(40, PREFIX + A)
        writes, newest, removed = self.plan(self.kept(value(['kept'], 300), 20, active=B), active=B)
        self.assertEqual(len(writes), 3)
        self.assertFalse(removed)

    def test_an_order_removed_from_every_account_is_not_brought_back(self):
        """He removed it: the open account's own item is deleted after the value was kept, in the same account."""
        self.folder.delete(40, PREFIX + A)
        self.folder.delete(41, PREFIX + B)
        self.folder.delete(42, PREFIX + C)
        writes, newest, removed = self.plan(self.kept(value(['kept'], 300), 20, active=A), active=A)
        self.assertEqual((writes, newest, removed), ([], None, True))

    def test_only_the_open_accounts_deletion_counts_as_his(self):
        self.folder.delete(40, PREFIX + B)
        self.folder.delete(41, PREFIX + C)
        writes, newest, removed = self.plan(self.kept(value(['kept'], 300), 20, active=A), active=A)
        self.assertEqual(len(writes), 3)
        self.assertFalse(removed)

    def test_an_unknown_open_account_never_brings_a_kept_value_back(self):
        for active in (None, 'not-an-account'):
            writes, newest, removed = self.plan(self.kept(value(['kept'], 300), 20), active=active)
            self.assertEqual((writes, newest), ([], None), active)

    def test_a_storage_the_app_made_anew_has_no_older_history(self):
        """Its sequence numbers start again: a deletion of the open account in it is newer than the kept value."""
        self.folder.delete(3, PREFIX + A)
        self.assertEqual(self.plan(self.kept(value(['kept'], 300), 5000, active=A), active=A)[1:], (None, True))

    def test_a_storage_made_anew_gives_the_kept_value_back(self):
        writes, newest, removed = self.plan(self.kept(value(['kept'], 300), 5000, active=A), active=A)
        self.assertEqual(len(writes), 3)
        self.assertFalse(removed)

    def test_a_live_value_is_copied_whatever_the_kept_value_says(self):
        live = value(['dragged'], 400)
        self.folder.put(50, PREFIX + A, live)
        self.folder.delete(51, PREFIX + B)
        writes, newest, removed = self.plan(self.kept(value(['old'], 300), 20, active=A), active=A)
        self.assertEqual({w[2] for w in writes}, {live})
        self.assertEqual(newest['text'], live)

    def test_the_removal_is_read_from_every_origin_and_the_newest_tombstone(self):
        self.folder.put(10, PREFIX + A, value(['x'], 1))
        self.folder.delete(11, PREFIX + A)
        self.assertEqual(store.Snapshot(self.folder.path).removed(PREFIX), {PREFIX + A: 11})


class HeldBack(PlanFixture, unittest.TestCase):
    """A kept order NEWER than every live value is never replaced by an older live copy on one sighting of a removal
    (2026-12-11 review). B signed in with an old copy (timestamp 100); the app deleted the items of A and C; the kept
    order (timestamp 200) was last seen on A."""

    NEW, OLD = value(['newest'], 200), value(['old'], 100)

    def after_the_sign_in(self):
        self.folder.put(10, PREFIX + B, self.OLD)
        self.folder.delete(20, PREFIX + A)
        self.folder.delete(21, PREFIX + C)
        return self.kept(self.NEW, 15, active=A)

    def test_a_stale_open_account_with_a_tombstone_holds_the_newer_order_on_one_read(self):
        plan = self.plan(self.after_the_sign_in(), active=A, certain=False)
        self.assertEqual(tuple(plan), ([], None, False))
        self.assertEqual((plan.hold, plan.mark), (store.UNCONFIRMED_REMOVAL, [A, 20]))

    def test_once_the_config_names_the_account_that_signed_in_every_account_gets_the_newer_order(self):
        writes, newest, removed = self.plan(self.after_the_sign_in(), active=B, certain=False, removal_seen=[A, 20])
        self.assertEqual({w[1] for w in writes}, {PREFIX + A, PREFIX + B, PREFIX + C})
        self.assertEqual({w[2] for w in writes}, {self.NEW})
        self.assertEqual((newest['text'], newest['active'], removed), (self.NEW, B, False))

    def test_the_same_stale_picture_seen_twice_one_read_apart_is_taken_as_his_removal(self):
        kept = self.after_the_sign_in()
        plan = self.plan(kept, active=A, certain=False, removal_seen=[A, 20])
        writes, newest, removed = plan
        self.assertTrue(removed)
        self.assertIsNone(plan.hold)
        self.assertEqual(newest['text'], self.OLD)
        self.assertEqual({w[1] for w in writes}, {PREFIX + A, PREFIX + C})
        for other in ([B, 20], [A, 19], None):               # another account or another tombstone starts again
            self.assertEqual(self.plan(kept, active=A, certain=False, removal_seen=other).hold,
                             store.UNCONFIRMED_REMOVAL, other)

    def test_read_while_the_app_is_closed_one_sighting_is_enough(self):
        writes, newest, removed = self.plan(self.after_the_sign_in(), active=A, certain=True)
        self.assertTrue(removed)
        self.assertEqual(newest['text'], self.OLD)

    def test_a_removal_of_a_kept_order_that_is_not_newer_than_a_live_copy_needs_no_confirmation(self):
        kept = self.after_the_sign_in()
        self.folder.put(30, PREFIX + C, value(['live'], 300))
        plan = self.plan(kept, active=A, certain=False)
        self.assertIsNone(plan.hold)
        self.assertEqual(plan[1]['text'], value(['live'], 300))
        self.assertEqual({w[2] for w in plan[0]}, {value(['live'], 300)})

    def test_an_unknown_open_account_leaves_a_newer_kept_order_and_an_older_live_copy_alone(self):
        kept = self.after_the_sign_in()
        for active in (None, 'not-an-account'):
            for certain in (True, False):
                plan = self.plan(kept, active=active, certain=certain)
                self.assertEqual((tuple(plan), plan.hold, plan.mark), (([], None, False), store.UNKNOWN_ACCOUNT, None),
                                 (active, certain))
        self.assertEqual(len(self.plan(kept, active=B)[0]), 3, 'known again: the normal rule applies')

    def test_an_unknown_open_account_does_not_stop_the_copy_of_a_newer_live_value(self):
        self.folder.put(10, PREFIX + A, value(['live'], 300))
        plan = self.plan(self.kept(self.NEW, 5, active=A), active=None)
        self.assertIsNone(plan.hold)
        self.assertEqual({w[1] for w in plan[0]}, {PREFIX + B, PREFIX + C})
        self.assertEqual(plan[1]['text'], value(['live'], 300))
        self.assertEqual(plan[1]['active'], None)


if __name__ == '__main__':
    unittest.main()
