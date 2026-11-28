"""The stored aggregate of the call records (design D3): `collect` writes it and `status` reads it, so that `status`
parses no record.

`<state_dir>/aggregate.json` holds `version`, `collected_at` (the clock of the collect, epoch seconds),
`skipped_lines`, `sources` (name and size of every `calls/*.jsonl` file it was built from) and `buckets`: one row per
(hour, model, kind) with the number of calls and the five token sums. It stores tokens, not units, so that prices, the
budget and the week start apply when it is read.
"""
from __future__ import annotations

import glob
import math
import os

from .data import TOKENS, read_calls
from .state import read_json_quiet, write_json

VERSION = 1
HOUR = 3600
_MAX_STAMP = 1e11   # far beyond any real clock; keeps a damaged value away from the date functions


def path(state_dir: str) -> str:
    return os.path.join(state_dir, 'aggregate.json')


def hour_of(ts: float) -> int:
    """The bucket of a call: hour h covers (h * 3600, (h + 1) * 3600], so a sum of the buckets from a whole hour equals
    the records with `start < ts`."""
    return math.ceil(ts / HOUR) - 1


def sources(state_dir: str) -> list[list]:
    """[name, size] of every call record file, sorted by name; no file is opened."""
    out = []
    for file in sorted(glob.glob(os.path.join(glob.escape(state_dir), 'calls', '*.jsonl'))):
        try:
            out.append([os.path.basename(file), os.stat(file).st_size])
        except OSError:
            continue
    return out


def bucket_rows(calls) -> list[dict]:
    """Deduplicated call records summed per (hour, model, kind)."""
    rows = {}
    for call in calls:
        key = (hour_of(call['ts']), str(call.get('model') or ''), str(call.get('kind') or ''))
        row = rows.get(key)
        if row is None:
            row = rows[key] = {'hour': key[0], 'model': key[1], 'kind': key[2], 'calls': 0, **{k: 0 for k in TOKENS}}
        row['calls'] += 1
        for k in TOKENS:
            row[k] += int(call.get(k) or 0)
    return [rows[key] for key in sorted(rows)]


def build(state_dir: str, now_ts: float, skipped: int) -> dict:
    files = sources(state_dir)   # before reading: a file that grows meanwhile shows as newer than the aggregate
    return {'version': VERSION, 'collected_at': now_ts, 'skipped_lines': skipped, 'sources': files,
            'buckets': bucket_rows(read_calls(state_dir).values())}


def write(state_dir: str, data: dict) -> None:
    write_json(path(state_dir), data)


def refresh(state_dir: str, now_ts: float, skipped: int) -> None:
    """What `collect` runs, inside its lock and after appending and pruning. The sums are rebuilt when the record files
    differ from the ones recorded (new or pruned records, or a run that died before writing) or no readable aggregate
    exists; otherwise only the time and the skipped count change, and no record is read."""
    data = read(state_dir)
    if data is not None and data['sources'] == sources(state_dir):
        data = dict(data, collected_at=now_ts, skipped_lines=skipped)
    else:
        data = build(state_dir, now_ts, skipped)
    write(state_dir, data)


def current(state_dir: str, now_ts: float, max_age_s: float) -> tuple[str, dict | None]:
    """What `status` shows (design D4): ('ok'|'stale', aggregate), or ('missing', None) when record files exist and no
    readable aggregate does. With neither, an empty one that was never collected. No record file is opened."""
    files = sources(state_dir)
    data = read(state_dir)
    if data is None:
        if files:
            return 'missing', None
        return 'ok', {'collected_at': None, 'skipped_lines': 0, 'buckets': []}
    old = data['sources'] != files or now_ts - data['collected_at'] > max_age_s
    return ('stale' if old else 'ok'), data


def _whole(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _count(value) -> bool:
    return _whole(value) and value >= 0


def _valid(data) -> bool:
    if not isinstance(data, dict) or not _whole(data.get('version')) or data['version'] != VERSION:
        return False
    stamp = data.get('collected_at')
    if isinstance(stamp, bool) or not isinstance(stamp, (int, float)) or not 0 <= stamp < _MAX_STAMP:
        return False
    files, rows = data.get('sources'), data.get('buckets')
    if not _count(data.get('skipped_lines')) or not isinstance(files, list) or not isinstance(rows, list):
        return False
    if not all(isinstance(f, list) and len(f) == 2 and isinstance(f[0], str) and _count(f[1]) for f in files):
        return False
    return all(isinstance(r, dict) and _whole(r.get('hour')) and isinstance(r.get('model'), str)
               and isinstance(r.get('kind'), str) and all(_count(r.get(k)) for k in ('calls', *TOKENS)) for r in rows)


def read(state_dir: str) -> dict | None:
    """The aggregate, or None when it is absent, unreadable, damaged or of another version. The file is never moved or
    changed here: the next `collect` writes over it."""
    data = read_json_quiet(path(state_dir))
    return data if _valid(data) else None
