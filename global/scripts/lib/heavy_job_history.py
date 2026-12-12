#!/usr/bin/env python3
"""The durable history of heavy-job: a ledger of events, one record per job, and the systemd-oomd kills of the journal.

heavy-job used to leave nothing behind once a job ended (the slot json is removed; only detached jobs keep a directory,
and only for a week). This module is the standard-library-only base of `heavy-job report`:

  - `ledger_path()`, `append(event)`, `read(since)`: one JSON object per line in `~/.local/state/heavy-job/history.jsonl`
    (`$HEAVY_JOB_HISTORY`), mode 0600, appended under an flock of `<path>.lock`, rotated to `<path>.1` past
    `history_max_lines` lines. Writing never raises and never changes the outcome of a job: a failure prints at most one
    stderr line per process. Reading is read-only (it creates nothing) and skips lines it cannot parse.
  - `fold(events, detached_dir)`: the events of a job folded into a `JobRecord`, merged with the detached job
    directories (`job.json`, `runner.json`, `exit.json`) by job id; the ledger wins wherever it has a value, the
    directory only fills what the ledger lacks, so the window before the ledger existed is covered while those
    directories last.
  - `oom_kills(since, timeout)`: jobs killed by systemd-oomd, from the user journal (or `$HEAVY_JOB_JOURNAL_FILE`, which
    replaces it in tests), as `{job id: kills}`; `None` when the journal cannot be read.
  - `percentiles(values)`: p50, p75 and p90 by linear interpolation.

Events (`event` names) and their fields: `queued` (key, pool, kind, weight, short, need, mode, project, arrival,
kept_turn), `admitted` (slots, waits, io_escape), `demoted` (from, to), `overstay`, `cancelled` (reason, waits),
`ended` (code, signal),
`kept-turn` and `turn-lost` (key, gap_s). Every line has `event`, `job` and `t` (epoch seconds). `waits` is a dict of
seconds the job waited per block reason (`queue`, `slots`, `io-pressure`, `disk`, ...) and `io_escape` is true when the
job entered through the I/O escape; a line without them folds to `{}` and False.

Compatibility rule (design heavy-job-io-admission D10): the installer writes `lib/` before the scripts, so an old script
may briefly meet new modules. A name this module exports is removed or renamed only one release after the scripts
stopped using it; new names are additive.
"""
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime

DEFAULT_LEDGER = '~/.local/state/heavy-job/history.jsonl'
DEFAULT_MAX_LINES = 20000
LOCK_TIMEOUT_S = 5.0
MIN_LINE_BYTES = 16          # a ledger smaller than max_lines * this cannot hold max_lines lines: no need to count
LIGHT_KINDS = frozenset({'install', 'typecheck', 'lint', 'light'})
# an exit code of a detached job that never got its slots, and why it left the queue
CANCEL_CODES = {143: 'signal', 130: 'signal', 75: 'max-wait', 76: 'cloud'}
OOM_RE = re.compile(r'heavy-job-(?:run-)?([0-9]{8}-[0-9]{6}-[0-9A-Za-z-]+?)\.(?:service|scope):\s*'
                    r'systemd-oomd killed\s+\d+')
STAMP_RE = re.compile(r'^(\d+(?:\.\d+)?)\s')

_warned = []


def _reset_warning():
    """Tests only: forget that a failure was already reported by this process."""
    del _warned[:]


def _warn(path, exc):
    if not _warned:
        _warned.append(True)
        print(f'heavy-job: cannot write the history ledger {path}: {exc}', file=sys.stderr)


def ledger_path():
    return os.environ.get('HEAVY_JOB_HISTORY') or os.path.expanduser(DEFAULT_LEDGER)


def _count_lines(path):
    count = 0
    try:
        with open(path, 'rb') as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b''):
                count += chunk.count(b'\n')
    except OSError:
        return 0
    return count


def _lock(handle_fd):
    deadline = time.monotonic() + LOCK_TIMEOUT_S
    while True:
        try:
            fcntl.flock(handle_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError:
            if time.monotonic() > deadline:
                raise TimeoutError('the ledger lock is held by somebody else')
            time.sleep(0.01)


def append(event, max_lines=DEFAULT_MAX_LINES):
    """Append `event` (a dict; `t` is added when missing) as one line. True when written, False on any failure, which is
    reported once per process on stderr and never raised. Past `max_lines` lines the file is first moved to `.1`
    (replacing an older `.1`); 0 or None turns the rotation off."""
    path = ledger_path()
    try:
        record = dict(event)
        record.setdefault('t', time.time())
        line = (json.dumps(record, separators=(',', ':'), ensure_ascii=False) + '\n').encode('utf-8')
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, mode=0o700, exist_ok=True)
        lock_fd = os.open(path + '.lock', os.O_RDWR | os.O_CREAT, 0o600)
        try:
            _lock(lock_fd)
            if max_lines and max_lines > 0:
                try:
                    big = os.stat(path).st_size >= max_lines * MIN_LINE_BYTES
                except OSError:
                    big = False
                if big and _count_lines(path) >= max_lines:
                    os.replace(path, path + '.1')
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                os.write(fd, line)
            finally:
                os.close(fd)
        finally:
            os.close(lock_fd)
        return True
    except Exception as exc:     # a failure of the history must never reach a job
        _warn(path, exc)
        return False


def read(since=None):
    """Every event of `<path>.1` and the ledger, oldest file first, with `t` at or after `since` (epoch seconds; None for
    all). Lines that are not a JSON object (a line cut by a crash included) are skipped. Creates nothing."""
    path = ledger_path()
    events = []
    for name in (path + '.1', path):
        try:
            with open(name, encoding='utf-8', errors='replace') as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(item, dict):
                        continue
                    stamp = item.get('t')
                    if since is not None and isinstance(stamp, (int, float)) and stamp < since:
                        continue
                    events.append(item)
        except OSError:
            continue
    return events


@dataclass
class JobRecord:
    job: str
    source: str = 'ledger'          # 'ledger' (it has ledger events) or 'detached' (only its directory)
    mode: str = None                # run, hold, detached
    pool: str = None
    kind: str = None
    weight: int = None
    short: bool = False
    need: float = None
    project: str = None
    key: str = None
    label: str = None
    queued_t: float = None
    arrival: float = None
    admitted_t: float = None
    ended_t: float = None
    code: int = None
    signal: int = None
    slots: list = None
    demoted_from: int = None
    demoted_to: int = None
    demoted_t: float = None
    overstay: bool = False
    cancelled_reason: str = None
    cancelled_t: float = None
    kept_turn: bool = False
    kept_turn_gap_s: float = None
    turn_lost: bool = False
    turn_lost_gap_s: float = None
    waits: dict = field(default_factory=dict)     # seconds waited per block reason (`admitted` or `cancelled`)
    io_escape: bool = False                       # admitted through the I/O escape
    extra: dict = field(default_factory=dict)

    @property
    def wait_s(self):
        """Seconds between this request's `queued` and its admission, or None."""
        if self.queued_t is None or self.admitted_t is None:
            return None
        return self.admitted_t - self.queued_t

    @property
    def run_s(self):
        if self.admitted_t is None or self.ended_t is None:
            return None
        return self.ended_t - self.admitted_t

    @property
    def queued_s(self):
        """Seconds a job cancelled while queued spent in the queue, or None."""
        if self.cancelled_reason is None or self.admitted_t is not None or self.queued_t is None \
                or self.cancelled_t is None:
            return None
        return self.cancelled_t - self.queued_t

    @property
    def state(self):
        if self.cancelled_reason and self.admitted_t is None:
            return 'cancelled'
        if self.ended_t is not None:
            return 'ended'
        if self.admitted_t is not None:
            return 'running'      # or died: the report decides with the journal
        return 'queued'


def _waits(value):
    """The `waits` of an event as {reason: seconds}: only non-negative numbers under string keys; anything else is {}."""
    if not isinstance(value, dict):
        return {}
    return {key: float(seconds) for key, seconds in value.items()
            if isinstance(key, str) and isinstance(seconds, (int, float)) and not isinstance(seconds, bool)
            and seconds >= 0}


def _apply(rec, event):
    name, t = event.get('event'), event.get('t')
    if name == 'queued':
        if rec.queued_t is None:
            rec.queued_t = t
        for field_name in ('key', 'pool', 'kind', 'weight', 'need', 'mode', 'project', 'label', 'arrival'):
            if event.get(field_name) is not None and getattr(rec, field_name) is None:
                setattr(rec, field_name, event[field_name])
        rec.short = rec.short or bool(event.get('short'))
        rec.kept_turn = rec.kept_turn or bool(event.get('kept_turn'))
    elif name == 'admitted':
        if rec.admitted_t is None:
            rec.admitted_t = t
        if event.get('slots') is not None:
            rec.slots = event['slots']
        rec.waits = _waits(event.get('waits')) or rec.waits
        rec.io_escape = rec.io_escape or event.get('io_escape') is True
    elif name == 'demoted':
        rec.demoted_from, rec.demoted_to, rec.demoted_t = event.get('from'), event.get('to'), t
    elif name == 'overstay':
        rec.overstay = True
    elif name == 'cancelled':
        rec.cancelled_reason, rec.cancelled_t = event.get('reason') or 'unknown', t
        rec.waits = _waits(event.get('waits')) or rec.waits
    elif name == 'ended':
        rec.ended_t, rec.code, rec.signal = t, event.get('code'), event.get('signal')
    elif name == 'kept-turn':
        rec.kept_turn, rec.kept_turn_gap_s = True, event.get('gap_s')
    elif name == 'turn-lost':
        rec.turn_lost, rec.turn_lost_gap_s = True, event.get('gap_s')


def _epoch(text):
    try:
        return datetime.fromisoformat(text).timestamp()
    except (TypeError, ValueError):
        return None


def _json(path):
    try:
        with open(path, encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _fill(rec, name, value):
    if value is not None and getattr(rec, name) is None:
        setattr(rec, name, value)


def _merge_detached(jobs, detached_dir):
    try:
        names = sorted(os.listdir(detached_dir))
    except OSError:
        return
    for name in names:
        base = os.path.join(detached_dir, name)
        info = _json(os.path.join(base, 'job.json'))
        if info is None:
            continue
        rec = jobs.get(name)
        if rec is None:
            rec = jobs[name] = JobRecord(job=name, source='detached')
        kind = info.get('kind')
        weight = info.get('weight')
        if not isinstance(weight, int) or isinstance(weight, bool) or weight < 1:
            weight = 2 if kind == 'ml' else 1     # `job.json` keeps the weight as given; the default of `ml` is 2
        _fill(rec, 'mode', 'detached')
        _fill(rec, 'kind', kind)
        _fill(rec, 'weight', weight)
        _fill(rec, 'pool', 'light' if kind in LIGHT_KINDS else 'cpu')      # inferred: job.json does not keep the pool
        _fill(rec, 'label', info.get('label'))
        _fill(rec, 'project', info.get('project'))
        requested = info.get('requested_ts')
        _fill(rec, 'queued_t', float(requested) if isinstance(requested, (int, float)) else None)
        runner = _json(os.path.join(base, 'runner.json')) or {}
        _fill(rec, 'admitted_t', _epoch(runner.get('admitted')))
        done = _json(os.path.join(base, 'exit.json'))
        if done is not None:
            _fill(rec, 'ended_t', _epoch(done.get('ended')))
            code = done.get('code')
            _fill(rec, 'code', code)
            if rec.admitted_t is None and rec.cancelled_reason is None and code in CANCEL_CODES:
                rec.cancelled_reason, rec.cancelled_t = CANCEL_CODES[code], _epoch(done.get('ended'))


def fold(events, detached_dir=None):
    """`{job id: JobRecord}` from `events` (any order; events without a job id are ignored) and, with `detached_dir`, the
    detached job directories under it. The ledger wins; a directory only fills what the ledger does not say."""
    jobs = {}
    for event in events:
        job = event.get('job') if isinstance(event, dict) else None
        if not job:
            continue
        _apply(jobs.setdefault(job, JobRecord(job=job)), event)
    if detached_dir:
        _merge_detached(jobs, detached_dir)
    return jobs


def oom_kills(since, timeout):
    """`{job id: number of oomd kill lines}` for the heavy-job units (`heavy-job-<id>.service` of a detached job,
    `heavy-job-run-<id>.scope` of an attached one) killed by systemd-oomd since `since` (epoch seconds), read from the
    user journal within `timeout` seconds, or from `$HEAVY_JOB_JOURNAL_FILE` when that is set. `None` when the journal
    cannot be read (a missing file or program, a timeout, a failure), which is not the same as `{}` (nothing killed)."""
    fake = os.environ.get('HEAVY_JOB_JOURNAL_FILE')
    if fake:
        try:
            with open(fake, encoding='utf-8', errors='replace') as handle:
                return _parse_oom(handle.read(), since)
        except OSError:
            return None
    argv = [os.environ.get('HEAVY_JOB_JOURNALCTL') or 'journalctl', '--user', '--since', f'@{int(since or 0)}',
            '-o', 'short-unix', '--no-pager', '-g', 'systemd-oomd killed']
    try:
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors='replace',
                                start_new_session=True)
    except OSError:
        return None
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        proc.communicate()
        return None
    if proc.returncode == 0 or (proc.returncode == 1 and (not err.strip() or 'No entries' in err)):
        return _parse_oom(out, since)       # journalctl exits 1 with «-- No entries --» when the filter matches nothing
    return None


def _parse_oom(text, since):
    kills = {}
    for line in text.splitlines():
        found = OOM_RE.search(line)
        if not found:
            continue
        stamp = STAMP_RE.match(line)
        if stamp and since and float(stamp.group(1)) < since:
            continue
        kills[found.group(1)] = kills.get(found.group(1), 0) + 1
    return kills


def percentiles(values):
    """`{'n', 'p50', 'p75', 'p90'}` of `values` by linear interpolation between the closest ranks; None for each when
    there is no value. The input is not changed."""
    ordered = sorted(values)
    if not ordered:
        return {'n': 0, 'p50': None, 'p75': None, 'p90': None}

    def at(point):
        position = (len(ordered) - 1) * point / 100.0
        low = int(position)
        high = min(low + 1, len(ordered) - 1)
        return ordered[low] + (ordered[high] - ordered[low]) * (position - low)
    return {'n': len(ordered), 'p50': at(50), 'p75': at(75), 'p90': at(90)}
