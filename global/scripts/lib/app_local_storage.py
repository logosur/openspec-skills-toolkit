"""app_local_storage: read the Local Storage of the Claude desktop app, and add items to it, with the standard library.

The app keeps some interface preferences (the order the Code tab's projects were dragged into, for one) in its
Chromium Local Storage, one item per account: `<name>.<account id>`. After a switch of account the app reads the
item of the new account, which does not exist or is older, so the preference looks lost. `plan_account_copies`
decides which accounts should get the newest value; `append_items` writes them. `plan_from_snapshot` is the whole
decision, including the one that matters most: when a value the service kept must NOT come back (see its docstring).

Local Storage is a LevelDB folder. This module reads it whole (manifest, tables, write-ahead logs) and writes only
by appending one batch to the newest log, which LevelDB replays the next time the folder is opened. It never
rewrites, compacts or deletes a file of the app.

Safety rules, all of them enforced here:
- The app holds the folder's LOCK file while it runs. `append_items` takes the same lock without waiting and raises
  `Busy` if somebody has it: nothing is ever written under a running app.
- Anything this module does not understand (another comparator, a compression it does not know, a log that does
  not end cleanly, a file the manifest names and is missing) raises `Unsupported` and nothing is written.
- The lock is held only for one small write, and the caller's "is the app still closed?" is asked again under it.
- A write is planned on a Snapshot; if the folder changed since that Snapshot was read, nothing is written.
"""

import contextlib
import fcntl
import json
import os
import re
import struct
from pathlib import Path

BLOCK_SIZE = 32768
HEADER_SIZE = 7                                  # checksum (4), length (2), type (1)
FULL, FIRST, MIDDLE, LAST = 1, 2, 3, 4
TABLE_MAGIC = 0xDB4775248B80FB57
FOOTER_SIZE = 48
TYPE_DELETION, TYPE_VALUE = 0, 1
COMPARATOR = b"leveldb.BytewiseComparator"
KEY_SEPARATOR = b"\x00\x01"                      # after the origin; \x01 says the item name is Latin-1
ACCOUNT_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class Unsupported(Exception):
    """The folder is not something this module can safely read or add to."""


class Busy(Exception):
    """Another process (the app) holds the folder."""


# --- checksums and varints -------------------------------------------------------------------------------------------

def _crc_table():
    table = []
    for n in range(256):
        c = n
        for _ in range(8):
            c = (c >> 1) ^ 0x82F63B78 if c & 1 else c >> 1
        table.append(c)
    return table


_CRC = _crc_table()


def crc32c(data):
    crc = 0xFFFFFFFF
    for byte in data:
        crc = _CRC[(crc ^ byte) & 0xFF] ^ (crc >> 8)
    return crc ^ 0xFFFFFFFF


def masked_crc(data):
    crc = crc32c(data)
    return ((((crc >> 15) | (crc << 17)) & 0xFFFFFFFF) + 0xA282EAD8) & 0xFFFFFFFF


def read_varint(data, pos):
    result = shift = 0
    while True:
        if pos >= len(data) or shift > 63:
            raise Unsupported("truncated number")
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, pos
        shift += 7


def write_varint(value):
    out = bytearray()
    while value >= 0x80:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def _read_slice(data, pos):
    length, pos = read_varint(data, pos)
    if pos + length > len(data):
        raise Unsupported("truncated string")
    return data[pos:pos + length], pos + length


def _slice(data):
    return write_varint(len(data)) + data


# --- snappy (tables are compressed with it) --------------------------------------------------------------------------

def snappy_decompress(data):
    try:
        return _snappy_decompress(data)
    except IndexError:
        raise Unsupported("truncated compressed block")


def _snappy_decompress(data):
    length, pos = read_varint(data, 0)
    out = bytearray()
    end = len(data)
    while pos < end:
        tag = data[pos]
        pos += 1
        kind = tag & 3
        if kind == 0:
            size = tag >> 2
            if size >= 60:
                extra = size - 59
                size = int.from_bytes(data[pos:pos + extra], "little")
                pos += extra
            size += 1
            if pos + size > end:
                raise Unsupported("truncated compressed block")
            out += data[pos:pos + size]
            pos += size
            continue
        if kind == 1:
            size = ((tag >> 2) & 7) + 4
            offset = ((tag >> 5) << 8) | data[pos]
            pos += 1
        else:
            width = 2 if kind == 2 else 4
            size = (tag >> 2) + 1
            offset = int.from_bytes(data[pos:pos + width], "little")
            pos += width
        if offset == 0 or offset > len(out):
            raise Unsupported("bad compressed block")
        start = len(out) - offset
        if offset >= size:
            out += out[start:start + size]
        else:
            for i in range(size):
                out.append(out[start + i])
    if len(out) != length:
        raise Unsupported("bad compressed block length")
    return bytes(out)


# --- the log format (write-ahead logs and the manifest) --------------------------------------------------------------

def read_log(data, verify=True):
    """(records, clean). `clean` is False when the file does not end exactly after a whole, valid record: a crash
    left a torn tail, or the format is not the one known here. A file that is not clean is never appended to."""
    records, partial, pos, size = [], None, 0, len(data)
    while pos < size:
        left = BLOCK_SIZE - pos % BLOCK_SIZE
        if left < HEADER_SIZE:                   # the tail of a block too short for a header is zero padding
            if data[pos:pos + left].strip(b"\0"):
                return records, False
            pos += left
            continue
        if size - pos < HEADER_SIZE:
            return records, False
        checksum, length, kind = struct.unpack_from("<IHB", data, pos)
        end = pos + HEADER_SIZE + length
        if length > left - HEADER_SIZE or end > size or kind not in (FULL, FIRST, MIDDLE, LAST):
            return records, False
        if verify and masked_crc(data[pos + 6:end]) != checksum:
            return records, False
        payload = data[pos + HEADER_SIZE:end]
        pos = end
        if kind in (FULL, FIRST):
            if partial is not None:
                return records, False
            if kind == FULL:
                records.append(payload)
            else:
                partial = [payload]
        else:
            if partial is None:
                return records, False
            partial.append(payload)
            if kind == LAST:
                records.append(b"".join(partial))
                partial = None
    return records, partial is None


def frame_record(payload, file_size):
    """The bytes that append `payload` as one record to a log file of `file_size` bytes."""
    out = bytearray()
    left = BLOCK_SIZE - file_size % BLOCK_SIZE
    if left < HEADER_SIZE:
        out += b"\0" * left
        left = BLOCK_SIZE
    pos, first = 0, True
    while True:
        chunk = payload[pos:pos + left - HEADER_SIZE]
        pos += len(chunk)
        last = pos >= len(payload)
        kind = (FULL if last else FIRST) if first else (LAST if last else MIDDLE)
        out += struct.pack("<IHB", masked_crc(bytes([kind]) + chunk), len(chunk), kind) + chunk
        if last:
            return bytes(out)
        first, left = False, BLOCK_SIZE


def encode_batch(sequence, puts):
    """A write batch that sets each (key, value) of `puts`, the first one with `sequence`."""
    return struct.pack("<QI", sequence, len(puts)) + b"".join(
        bytes([TYPE_VALUE]) + _slice(key) + _slice(value) for key, value in puts)


def _batch_operations(record):
    if len(record) < 12:
        raise Unsupported("short write batch")
    sequence, count = struct.unpack_from("<QI", record, 0)
    pos = 12
    for index in range(count):
        if pos >= len(record):
            raise Unsupported("truncated write batch")
        kind = record[pos]
        key, pos = _read_slice(record, pos + 1)
        if kind == TYPE_VALUE:
            value, pos = _read_slice(record, pos)
        elif kind == TYPE_DELETION:
            value = None
        else:
            raise Unsupported(f"unknown operation {kind} in a write batch")
        yield sequence + index, key, value


def _read_manifest(folder):
    try:
        name = (folder / "CURRENT").read_text().strip()
        data = (folder / name).read_bytes()
    except (OSError, ValueError) as exc:
        raise Unsupported(f"no manifest: {exc!r}")
    if not name.startswith("MANIFEST-") or "/" in name:
        raise Unsupported("CURRENT does not name a manifest")
    records, clean = read_log(data, verify=False)
    if not clean:
        raise Unsupported("the manifest does not end cleanly")
    info = {"comparator": None, "log_number": 0, "prev_log_number": 0, "last_sequence": 0, "files": set()}
    numbers = {2: "log_number", 9: "prev_log_number", 3: "next_file_number", 4: "last_sequence"}
    for record in records:
        pos = 0
        while pos < len(record):
            tag, pos = read_varint(record, pos)
            if tag == 1:
                info["comparator"], pos = _read_slice(record, pos)
            elif tag in numbers:
                info[numbers[tag]], pos = read_varint(record, pos)
            elif tag == 5:                       # compaction pointer: level, key
                _, pos = read_varint(record, pos)
                _, pos = _read_slice(record, pos)
            elif tag == 6:                       # deleted file: level, number
                _, pos = read_varint(record, pos)
                number, pos = read_varint(record, pos)
                info["files"].discard(number)
            elif tag == 7:                       # new file: level, number, size, smallest key, largest key
                _, pos = read_varint(record, pos)
                number, pos = read_varint(record, pos)
                _, pos = read_varint(record, pos)
                _, pos = _read_slice(record, pos)
                _, pos = _read_slice(record, pos)
                info["files"].add(number)
            else:
                raise Unsupported(f"unknown tag {tag} in the manifest")
    if info["comparator"] not in (None, COMPARATOR):
        raise Unsupported(f"comparator {info['comparator']!r}")
    return info


# --- tables ----------------------------------------------------------------------------------------------------------

def _block_handle(data, pos):
    offset, pos = read_varint(data, pos)
    size, pos = read_varint(data, pos)
    return offset, size, pos


def _read_block(data, offset, size):
    if offset + size + 1 > len(data):
        raise Unsupported("a table block lies outside its file")
    raw, kind = data[offset:offset + size], data[offset + size]
    if kind == 0:
        return raw
    if kind == 1:
        return snappy_decompress(raw)
    raise Unsupported(f"table compression {kind}")


def _block_entries(block):
    if len(block) < 4:
        raise Unsupported("short table block")
    restarts = struct.unpack_from("<I", block, len(block) - 4)[0]
    end = len(block) - 4 - 4 * restarts
    if end < 0:
        raise Unsupported("bad table block")
    pos, key = 0, b""
    while pos < end:
        shared, pos = read_varint(block, pos)
        unshared, pos = read_varint(block, pos)
        value_size, pos = read_varint(block, pos)
        if shared > len(key) or pos + unshared + value_size > end:
            raise Unsupported("bad table entry")
        key = key[:shared] + block[pos:pos + unshared]
        pos += unshared
        yield key, block[pos:pos + value_size]
        pos += value_size


def table_entries(data):
    """Every (internal key, value) of one table file."""
    if len(data) < FOOTER_SIZE or struct.unpack_from("<Q", data, len(data) - 8)[0] != TABLE_MAGIC:
        raise Unsupported("not a table file")
    footer = data[-FOOTER_SIZE:]
    _, _, pos = _block_handle(footer, 0)
    index_offset, index_size, _ = _block_handle(footer, pos)
    for _, handle in _block_entries(_read_block(data, index_offset, index_size)):
        offset, size, _ = _block_handle(handle, 0)
        yield from _block_entries(_read_block(data, offset, size))


# --- the whole folder ------------------------------------------------------------------------------------------------

def fingerprint(folder):
    """Changes whenever a file of the folder is added, removed, grows or is rewritten."""
    try:
        with os.scandir(folder) as entries:
            rows = sorted((e.name, e.stat().st_size, e.stat().st_mtime_ns) for e in entries if e.is_file())
    except OSError:
        return None
    return json.dumps(rows, separators=(",", ":"))


class Snapshot:
    """What the folder holds: `entries` maps each key to (sequence, value); a deleted key has value None."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.fingerprint = fingerprint(self.folder)
        try:
            self._load()
        except (IndexError, struct.error, ValueError, OSError) as exc:   # damaged or unknown bytes, a file that went
            raise Unsupported(repr(exc))

    def _load(self):
        info = _read_manifest(self.folder)
        self.entries = {}
        self.last_sequence = info["last_sequence"]
        for number in sorted(info["files"]):
            self._load_table(number)
        self.logs_clean = True
        self.log_path = None
        for number, path in self._logs():
            if number < info["log_number"] and number != info["prev_log_number"]:
                continue                         # older than the manifest: already in a table
            records, clean = read_log(path.read_bytes())
            self.logs_clean = self.logs_clean and clean
            self.log_path = path
            for record in records:
                for sequence, key, value in _batch_operations(record):
                    self._put(key, sequence, value)

    def _logs(self):
        found = []
        for path in self.folder.glob("*.log"):
            if path.stem.isdigit():
                found.append((int(path.stem), path))
        return sorted(found)

    def _load_table(self, number):
        for suffix in ("ldb", "sst"):
            path = self.folder / f"{number:06d}.{suffix}"
            if path.is_file():
                break
        else:
            raise Unsupported(f"table {number} is missing")
        for internal_key, value in table_entries(path.read_bytes()):
            if len(internal_key) < 8:
                raise Unsupported("short key in a table")
            trailer = int.from_bytes(internal_key[-8:], "little")
            self._put(internal_key[:-8], trailer >> 8, value if trailer & 0xFF == TYPE_VALUE else None)

    def _put(self, key, sequence, value):
        current = self.entries.get(key)
        if current is None or current[0] <= sequence:
            self.entries[key] = (sequence, value)
        self.last_sequence = max(self.last_sequence, sequence)

    def items(self, name_prefix):
        """Local Storage items whose name starts with `name_prefix`: (origin, name, text). `origin` is the part of
        the key before the name, kept as it is so that a copy lands under the same site."""
        out = []
        for key, (_, value) in self.entries.items():
            cut = key.find(KEY_SEPARATOR)
            if value is None or not key.startswith(b"_") or cut < 0:
                continue
            name = key[cut + len(KEY_SEPARATOR):].decode("latin-1")
            text = decode_text(value)
            if name.startswith(name_prefix) and text is not None:
                out.append((key[:cut], name, text))
        return sorted(out)


    def items_with_sequence(self, name_prefix):
        """Like `items`, but each one carries the sequence number of its write: (origin, name, text, sequence)."""
        out = []
        for key, (sequence, value) in self.entries.items():
            cut = key.find(KEY_SEPARATOR)
            if value is None or not key.startswith(b"_") or cut < 0:
                continue
            name = key[cut + len(KEY_SEPARATOR):].decode("latin-1")
            text = decode_text(value)
            if name.startswith(name_prefix) and text is not None:
                out.append((key[:cut], name, text, sequence))
        return sorted(out)

    def removed(self, name_prefix):
        """{name: sequence} of the items whose newest operation is a deletion (a tombstone; a later write hides it)."""
        out = {}
        for key, (sequence, value) in self.entries.items():
            cut = key.find(KEY_SEPARATOR)
            if value is not None or not key.startswith(b"_") or cut < 0:
                continue
            name = key[cut + len(KEY_SEPARATOR):].decode("latin-1")
            if name.startswith(name_prefix):
                out[name] = max(out.get(name, 0), sequence)
        return out


def decode_text(value):
    """The string stored as an item's value: one byte says how it is encoded."""
    try:
        if value[:1] == b"\x01":
            return value[1:].decode("latin-1")
        if value[:1] == b"\x00":
            return value[1:].decode("utf-16-le")
    except UnicodeDecodeError:
        pass
    return None


def encode_text(text):
    try:
        return b"\x01" + text.encode("latin-1")
    except UnicodeEncodeError:
        return b"\x00" + text.encode("utf-16-le")


def item_key(origin, name):
    return origin + KEY_SEPARATOR + name.encode("latin-1")


@contextlib.contextmanager
def exclusive(folder):
    """The folder's own lock, the one the app holds while it runs; Busy when somebody has it."""
    try:
        handle = open(Path(folder) / "LOCK", "r+b")
    except OSError as exc:
        raise Unsupported(f"no LOCK file: {exc!r}")
    try:
        try:
            fcntl.lockf(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Busy(str(folder))
        yield
    finally:
        handle.close()


def append_items(snap, items, still_closed=None):
    """Set each (origin, name, text) of `items` in the folder `snap` was read from. Nothing is written if the folder
    changed since `snap` was read, if its log is not clean, or if `still_closed()` says the app has started.

    The lock is held as briefly as possible (one check, one small write): an app that starts meanwhile waits about a
    second for the lock and, if it does not get it, throws its whole storage away. Syncing to disk, which can be
    slow, happens after the lock is released."""
    if snap.log_path is None or not snap.logs_clean:
        raise Unsupported("no write-ahead log that ends cleanly to add to")
    puts = [(item_key(origin, name), encode_text(text)) for origin, name, text in items]
    batch = encode_batch(snap.last_sequence + 1, puts)
    with open(snap.log_path, "r+b") as log:
        with exclusive(snap.folder):
            if still_closed is not None and not still_closed():
                raise Busy("the app has started")
            if fingerprint(snap.folder) != snap.fingerprint:
                raise Busy("the folder changed since it was read")
            size = log.seek(0, os.SEEK_END)
            log.write(frame_record(batch, size))
            log.flush()
        os.fsync(log.fileno())


# --- one item per account: which accounts get the newest value -------------------------------------------------------

def _timestamp(text):
    try:
        stamp = json.loads(text).get("timestamp", 0)
    except (ValueError, AttributeError):
        return None
    return stamp if isinstance(stamp, (int, float)) and not isinstance(stamp, bool) else 0


def plan_account_copies(found, name_prefix, accounts, saved=None):
    """Which items to write so that every account has the newest value of the per-account item `name_prefix`.

    found: the Snapshot.items(name_prefix) of the folder. accounts: the ids of the accounts on this machine.
    saved: {"origin": ..., "text": ...} kept from an earlier pass (the app may have lost its storage since), or None.
    Returns (writes, newest): writes is a list of (origin, name, text); newest is {"origin", "text"} to keep, or None
    when no account has a usable value. The newest value is the one with the highest `timestamp` inside its JSON."""
    candidates = []
    current = {}
    for origin, name, text in found:
        account = name[len(name_prefix):]
        stamp = _timestamp(text)
        if not ACCOUNT_ID_RE.match(account):
            continue
        current[(origin, account)] = text
        if stamp is not None:
            candidates.append((stamp, 1, origin, text))
    if saved and isinstance(saved.get("text"), str) and isinstance(saved.get("origin"), str):
        stamp = _timestamp(saved["text"])
        if stamp is not None:
            candidates.append((stamp, 0, saved["origin"].encode("latin-1"), saved["text"]))
    if not candidates:
        return [], None
    _, _, origin, text = max(candidates, key=lambda c: (c[0], c[1]))
    writes = [(origin, name_prefix + account, text) for account in sorted(set(accounts))
              if ACCOUNT_ID_RE.match(account) and current.get((origin, account)) != text]
    return writes, {"origin": origin.decode("latin-1"), "text": text}


UNKNOWN_ACCOUNT = "open account unknown"          # kept_value's doubt, and a Plan's hold, when config.json says nothing
UNCONFIRMED_REMOVAL = "removal not confirmed yet"   # a Plan's hold: his removal was seen once, under a running app


def kept_value(snap, name_prefix, saved, active):
    """What the value the service kept (`saved`) stands for in this read. Returns (value, doubt).

    `value` is `saved` as it stands now (None when nothing was kept). `doubt` says whether it may NOT come back:
    None (it may), UNKNOWN_ACCOUNT, or the mark [account, tombstone sequence] of a removal by the developer seen in
    this read. Acting on a doubt is `plan_from_snapshot`'s job, because it depends on whether a live value is newer.

    The rule, which tells the app's routine clean-up from a removal by the developer:
    - When an account signs in, the app deletes the items of the OTHER accounts, in one batch (a run of consecutive
      tombstones; 2026-12-11, on the real storage). A tombstone on an account that is not the open one therefore
      says nothing about what the developer wants, and the kept value comes back to it.
    - Only the item of the account he has open (`active`, the app's lastKnownAccountUuid) can be removed by him. That
      is a removal (the mark) only when THAT item is a tombstone newer than the kept value, and no change of account
      was seen since it was kept (a change of account is where the app's own clean-up happens).
    - The open account is unknown (None): UNKNOWN_ACCOUNT. Unknown means leave alone, never resurrect and never
      replace.
    - A tombstone older than the kept value (the item was deleted, then a newer order was dragged elsewhere) does not
      count, and a storage the app made anew (its sequence numbers start again, below the kept one) has none of the
      kept value's history: any tombstone of the open account in it is newer.
    `saved` is {"origin", "text", "sequence", "active"}; "sequence" is where the value was last seen in the storage."""
    if not saved:
        return None, None
    if active is None or not ACCOUNT_ID_RE.match(active):
        return saved, UNKNOWN_ACCOUNT
    kept_sequence = saved.get("sequence", 0)
    if snap.last_sequence < kept_sequence:
        kept_sequence = 0
    if saved.get("active") != active:
        return dict(saved, active=active, sequence=max(kept_sequence, snap.last_sequence)), None
    tombstone = snap.removed(name_prefix).get(name_prefix + active)
    if tombstone is not None and tombstone > kept_sequence:
        return dict(saved, sequence=kept_sequence), [active, tombstone]
    return dict(saved, sequence=kept_sequence), None


class Plan(tuple):
    """What `plan_from_snapshot` decided. Unpacks as (writes, newest, removed); `hold` and `mark` are extra.

    writes: the (origin, name, text) items to add. newest: the value to keep in the state, {"origin", "text",
    "sequence", "active"}, or None. removed: True when his removal of the kept value was confirmed and it was left
    out. hold: None, or why the kept value is held back (UNKNOWN_ACCOUNT, UNCONFIRMED_REMOVAL): then writes is empty,
    newest is None and the caller changes nothing about the kept value. mark: with UNCONFIRMED_REMOVAL, the sighting
    to remember and to pass back as `removal_seen` on the next read."""

    def __new__(cls, writes, newest, removed, hold=None, mark=None):
        plan = super().__new__(cls, (writes, newest, removed))
        plan.hold, plan.mark = hold, mark
        return plan


def plan_from_snapshot(snap, name_prefix, accounts, saved, active, certain=True, removal_seen=None):
    """What to do with the per-account item `name_prefix` in the storage read as `snap`. Returns a `Plan`.

    The kept value (`saved`) comes back to every account, a tombstoned one as much as one that never had the item,
    unless it is dropped or held back. A kept value that is not newer (by the `timestamp` inside it) than the newest
    live value never matters: the live one is copied and the kept one is replaced by it. Only a kept value NEWER than
    every live value needs the rule, and then:
    - the open account is unknown (`kept_value`): everything is left alone, whether the app runs or not: no writes,
      the kept value unchanged (hold UNKNOWN_ACCOUNT). It is decided again once the account is known.
    - his removal of the open account's item was seen (`kept_value`): read while the app is closed (`certain`) that
      is enough and the kept value is dropped (removed True). Read under a running app it is held back (hold
      UNCONFIRMED_REMOVAL, with its `mark`) until the same mark comes back as `removal_seen` from an earlier read:
      same open account, same tombstone, two reads. While an account signs in, the app's own deletions and its
      config.json need not change at the same instant; a single sighting must never replace the newer order with an
      older live copy.
    - otherwise it comes back to every account.
    `newest["sequence"]` is where the value was last seen in the storage (the caller moves it past its own write)."""
    kept, doubt = kept_value(snap, name_prefix, saved, active)
    live = snap.items_with_sequence(name_prefix)
    found = [(o, n, t) for o, n, t, _ in live]
    writes, newest = plan_account_copies(found, name_prefix, accounts)
    removed = False
    if kept is not None:
        stamp, live_stamp = _timestamp(kept["text"]), _timestamp(newest["text"]) if newest else None
        if stamp is not None and (live_stamp is None or stamp > live_stamp):
            if doubt == UNKNOWN_ACCOUNT:
                return Plan([], None, False, UNKNOWN_ACCOUNT)
            if doubt is None:
                writes, newest = plan_account_copies(found, name_prefix, accounts, kept)
            elif certain or removal_seen == doubt:
                removed = True
            else:
                return Plan([], None, False, UNCONFIRMED_REMOVAL, doubt)
        elif doubt is not None:
            kept = None                          # not newer: whatever was seen about it changes nothing
    if newest:
        sequences = [s for o, n, t, s in live if t == newest["text"] and o.decode("latin-1") == newest["origin"]]
        if kept and kept.get("text") == newest["text"]:
            sequences.append(kept.get("sequence", 0))
        newest["sequence"] = max(sequences or [0])
        newest["active"] = active
    return Plan(writes, newest, removed)
