"""The usage-watch call records as a compact digest, and the questions the resume approval asks of them (change
resume-cost-after-restart).

The records are about a hundred megabytes of JSON lines and every question to the approval used to parse them again.
Here each day file has a digest in the piece's own state folder: the fields the approval reads, in columns, with what
its questions need already worked out. A digest is only a copy. It is used when its checksum holds and the day file is
the one it was made from (size, times and inode); it is extended when the file merely grew, which is proved by the hash
of everything read before, not assumed; in any other case the file is read whole again. It is written to a file of its
own and renamed, so two processes never share one, and a digest that cannot be written changes nothing but the speed.

`Store` puts the days together and answers exactly what a reading of the files with `usage_watch.data` answers at an
instant: one call per message id, the last record of the id at or before that instant winning, in the order the files
give them.
"""
from __future__ import annotations

import bisect
import hashlib
import json
import math
import os
import sys
import tempfile
import time
from array import array

FORMAT = 1
FOLDER = 'calls-digest'
STALE_TMP_S = 3600
TOKENS = ('in', 'cw5', 'cw1h', 'cr', 'out')      # usage_watch.data.TOKENS, in its order
NONE = 0xFFFFFFFF                                 # an index column: no value
FOREVER = float('inf')
_TABLES = ('ids', 'sessions', 'models', 'turns', 'kinds')
_RAW = ('ts', 'id', 'session', 'model', 'turn', 'kind', *TOKENS, 'ctx')
_DERIVED = ('later', 'first', 'by_time', 'by_session', 'session_at')
_FLOATS = ('ts', 'later')


def _count(value):
    """A token count as `int(value or 0)` gives it, 0 for what is not a number."""
    try:
        return max(-2 ** 62, min(2 ** 62, int(value or 0)))
    except (TypeError, ValueError, OverflowError):
        return 0


def _ints(values):
    """The smallest of the two integer columns that holds `values`."""
    return array('I', values) if not values or (min(values) >= 0 and max(values) < NONE) else array('q', values)


class Day:
    """One day file: columns by row (one row per valid record, in file order), the tables their indexes point to, and
    what is derived from them:

    - `later`: the earliest instant of a later record of the same id. A record stands at T (it is the one a reading at
      T keeps) when its instant is at or before T and `later` is after T.
    - `first`: the row of the id's first record; `unordered`: the rows of the few ids whose records go back in time,
      for which the first record at or before T has to be looked for.
    - `by_time` (rows ordered by instant), `by_session` and `session_at` (the rows of each session, together)."""

    def __init__(self):
        self.ident, self.offset, self.prefix, self.tail = None, 0, hashlib.sha256(b'').hexdigest(), 0
        self.tables = {name: [] for name in _TABLES}
        self.cols = {name: [] for name in _RAW}
        self.unordered = {}
        self._sessions = None

    # -- reading ------------------------------------------------------------

    def add(self, data):
        """Append the records of `data`, the bytes that follow `offset` in the day file. A last line without its
        newline counts when it is whole, as it does for any reader, and is read again next time."""
        if self.tail:                                    # rows of an unfinished line: the file has it whole now
            for name in _RAW:
                del self.cols[name][-self.tail:]
        end = data.rfind(b'\n') + 1
        rows = len(self.cols['ts'])
        self._add_lines(data[:end])
        whole = len(self.cols['ts'])
        self._add_lines(data[end:])
        self.tail = len(self.cols['ts']) - whole
        self._derive()
        return end, whole - rows

    def _add_lines(self, data):
        try:
            lines = data.decode('utf-8').split('\n')
        except UnicodeDecodeError:
            lines = data.split(b'\n')
        cols = [self.cols[name].append for name in _RAW]
        add_ts, add_id, add_session, add_model, add_turn, add_kind = cols[:6]
        add_tokens, add_ctx = cols[6:11], cols[11]
        seen = {name: {value: n for n, value in enumerate(table)} for name, table in self.tables.items()}

        def index(name, value):
            known = seen[name]
            found = known.get(value)
            if found is None:
                found = known[value] = len(known)
                self.tables[name].append(value)
            return found
        for line in lines:
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict) or not isinstance(rec.get('id'), str) \
                    or not isinstance(rec.get('ts'), (int, float)) or rec['ts'] != rec['ts']:
                continue
            get = rec.get
            session, model, turn, kind, ctx = get('session'), get('model'), get('turn'), get('kind'), get('ctx')
            add_ts(float(rec['ts']))
            add_id(index('ids', rec['id']))
            add_session(index('sessions', session) if isinstance(session, str) else NONE)
            add_model(index('models', model) if isinstance(model, str) else NONE)
            add_turn(index('turns', str(turn)) if turn else NONE)
            add_kind(index('kinds', kind) if isinstance(kind, str) else NONE)
            for add, name in zip(add_tokens, TOKENS):
                add(_count(get(name)))
            add_ctx(_count(ctx) if isinstance(ctx, int) else -1)

    def _derive(self):
        ts, ident = self.cols['ts'], self.cols['id']
        rows = len(ts)
        first, latest, back = [0] * rows, {}, set()
        start = {}
        for row in range(rows):
            one = ident[row]
            first[row] = start.setdefault(one, row)
            if ts[row] < latest.get(one, ts[row]):
                back.add(one)
            latest[one] = ts[row]
        later, soonest = [FOREVER] * rows, {}
        for row in range(rows - 1, -1, -1):
            one = ident[row]
            held = later[row] = soonest.get(one, FOREVER)
            soonest[one] = min(ts[row], held)
        self.unordered = {one: [] for one in back}
        if back:
            for row, one in enumerate(ident):
                if one in back:
                    self.unordered[one].append(row)
        groups = [[] for _ in self.tables['sessions']]
        for row, session in enumerate(self.cols['session']):
            if session != NONE:
                groups[session].append(row)
        session_at = [0]
        for group in groups:
            session_at.append(session_at[-1] + len(group))
        self.cols.update(later=later, first=first, by_time=sorted(range(rows), key=ts.__getitem__),
                         by_session=[row for group in groups for row in group], session_at=session_at)

    # -- the file -----------------------------------------------------------

    def dump(self, source):
        """The digest as bytes: a line with the checksum of the rest, a line with the header, the tables, the columns."""
        tables = json.dumps({**self.tables, 'unordered': sorted(self.unordered.items())}, separators=(',', ':')).encode()
        packed = {name: values if isinstance(values, array) else
                  array('d', values) if name in _FLOATS else
                  array('I', (NONE if v is None else v for v in values)) if name in ('id', 'session', 'model', 'turn', 'kind')
                  else _ints(values) for name, values in self.cols.items()}
        header = {'source': source, 'ident': self.ident, 'offset': self.offset, 'prefix': self.prefix, 'tail': self.tail,
                  'order': sys.byteorder, 'tables': len(tables),
                  'cols': [[n, c.typecode, c.itemsize, len(c)] for n, c in packed.items()]}
        rest = b''.join([json.dumps(header).encode(), b'\n', tables, *(c.tobytes() for c in packed.values())])
        return b'resume-digest %d %s\n' % (FORMAT, hashlib.sha256(rest).hexdigest().encode()) + rest

    @classmethod
    def parse(cls, data, source):
        """The digest `dump` wrote for `source`, or None: another format, another machine's numbers, damaged bytes."""
        try:
            view = memoryview(data)
            top = data.index(b'\n', 0, 200)
            magic, version, checksum = data[:top].split(b' ')
            if magic != b'resume-digest' or int(version) != FORMAT \
                    or hashlib.sha256(view[top + 1:]).hexdigest().encode() != checksum:
                return None
            at = data.index(b'\n', top + 1) + 1
            header = json.loads(data[top + 1:at])
            if header['source'] != source or header['order'] != sys.byteorder:
                return None
            day = cls()
            day.ident, day.offset, day.prefix, day.tail = (header[k] for k in ('ident', 'offset', 'prefix', 'tail'))
            tables = json.loads(data[at:at + header['tables']])
            at += header['tables']
            day.unordered = dict(map(tuple, tables.pop('unordered')))
            day.tables = {name: tables[name] for name in _TABLES}
            day.cols = {}
            for name, code, size, count in header['cols']:
                column = array(code)
                if column.itemsize != size:
                    return None
                column.frombytes(view[at:at + size * count])
                day.cols[name] = column
                at += size * count
            return day if set(day.cols) == {*_RAW, *_DERIVED} and at == len(data) else None
        except (ValueError, KeyError, TypeError, IndexError):
            return None

    def grow(self, data):
        """A new day with the records after `offset` of `data` (the whole file) added to these."""
        day = Day()
        day.tables = {name: list(table) for name, table in self.tables.items()}
        day.cols = {name: list(self.cols[name]) for name in _RAW}
        day.offset, day.tail = self.offset, self.tail
        end, _ = day.add(data[self.offset:])
        day.offset = self.offset + end
        day.prefix = hashlib.sha256(memoryview(data)[:day.offset]).hexdigest()
        return day

    # -- the rows of a session ------------------------------------------------

    def rows_of(self, session):
        if self._sessions is None:
            self._sessions = {name: n for n, name in enumerate(self.tables['sessions'])}
        n = self._sessions.get(session)
        if n is None:
            return ()
        at = self.cols['session_at']
        return self.cols['by_session'][at[n]:at[n + 1]]


def ident_of(stat):
    return [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino]


def digest_path(folder, source):
    return os.path.join(folder, f'{os.path.basename(source)}.{hashlib.sha256(source.encode()).hexdigest()[:12]}')


def _write(path, data):
    """Atomic and private; a digest that cannot be written is only a slower next question."""
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix='.tmp-', dir=os.path.dirname(path))     # 0600
    except OSError:
        return
    try:
        with os.fdopen(fd, 'wb') as fh:
            fh.write(data)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def load_day(source, folder=None):
    """The `Day` of one day file, from its digest in `folder` when that can be proved good (without a folder, always
    from the file). None when the file cannot be read."""
    held, path = None, digest_path(folder, source) if folder else None
    try:
        ident = ident_of(os.stat(source))
        if path:
            try:
                with open(path, 'rb') as fh:
                    held = Day.parse(fh.read(), source)
            except OSError:
                pass
            if held is not None and held.ident == ident:
                return held
        with open(source, 'rb') as fh:
            ident = ident_of(os.fstat(fh.fileno()))
            data = fh.read(ident[0])        # what the file held at `ident`: what is written meanwhile is for the next time
    except OSError:
        return None
    if held is None or hashlib.sha256(memoryview(data)[:held.offset]).hexdigest() != held.prefix or len(data) < held.offset:
        held = Day()                        # none, or the file is not the old one with more at the end
    day = held.grow(data)
    day.ident = ident
    if path:
        _write(path, day.dump(source))
    return day


def prune(folder, sources):
    """Remove the digests of day files that are gone and what an interrupted write left behind."""
    wanted = {os.path.basename(digest_path(folder, source)) for source in sources}
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        path = os.path.join(folder, name)
        try:
            if name not in wanted and (not name.startswith('.tmp-') or time.time() - os.stat(path).st_mtime > STALE_TMP_S):
                os.unlink(path)
        except OSError:
            pass


class Store:
    """The days in the order their files are read."""

    def __init__(self, days):
        self.days = days
        self.later = [day.cols['later'] for day in days]
        self.spread = {}         # id -> [(day, row)] of the ids that more than one day file holds, in reading order
        self._join()

    def _join(self):
        seen, shared = set(), set()
        for day in self.days:
            ids = set(day.tables['ids'])
            shared |= seen & ids
            seen |= ids
        if not shared:
            return
        for n, day in enumerate(self.days):
            here = {i: ident for i, ident in enumerate(day.tables['ids']) if ident in shared}
            if here:
                for row, one in enumerate(day.cols['id']):
                    if one in here:
                        self.spread.setdefault(here[one], []).append((n, row))
        copied = set()
        for places in self.spread.values():
            soonest = FOREVER
            for n, row in reversed(places):
                if soonest < self.later[n][row]:
                    if n not in copied:         # the day may be shared with another store: its own column stays as it is
                        copied.add(n)
                        self.later[n] = array('d', self.later[n])
                    self.later[n][row] = soonest
                soonest = min(soonest, self.days[n].cols['ts'][row])

    def _order(self, n, row, until):
        """The place of a standing record in a reading at `until`: that of its id's first record at or before it."""
        day = self.days[n]
        one = day.cols['id'][row]
        places = self.spread.get(day.tables['ids'][one]) if self.spread else None
        if places is not None:
            return next(p for p in places if self.days[p[0]].cols['ts'][p[1]] <= until)
        rows = day.unordered.get(one)
        if rows is not None:
            return n, next(r for r in rows if day.cols['ts'][r] <= until)
        return n, day.cols['first'][row]

    def _between(self, n, start, end):
        """The rows of day `n` with start < instant <= end, by instant."""
        day = self.days[n]
        order, ts = day.cols['by_time'], day.cols['ts']
        if not len(order) or ts[order[0]] > end or ts[order[-1]] <= start:
            return ()
        lo, hi = (bisect.bisect_right(order, at, key=ts.__getitem__) for at in (start, end))
        return order[lo:hi]

    def between(self, start, end):
        """The records of `records` with start <= instant <= end, in the same order, without building the others."""
        before = math.nextafter(start, -FOREVER)
        return [self.record(n, row) for n in range(len(self.days)) for row in sorted(self._between(n, before, end))]

    def any_between(self, start, end):
        return any(len(self._between(n, start, end)) for n in range(len(self.days)))

    def record(self, n, row):
        """One record as the fields the digest keeps."""
        day = self.days[n]
        cols = day.cols

        def named(column, table):
            index = cols[column][row]
            return None if index == NONE else day.tables[table][index]
        out = {'id': named('id', 'ids'), 'ts': cols['ts'][row], 'session': named('session', 'sessions'),
               'model': named('model', 'models'), 'kind': named('kind', 'kinds'), 'turn': named('turn', 'turns')}
        out.update((name, cols[name][row]) for name in TOKENS)
        if cols['ctx'][row] >= 0:
            out['ctx'] = cols['ctx'][row]
        return out

    def records(self):
        return [self.record(n, row) for n, day in enumerate(self.days) for row in range(len(day.cols['ts']))]

    def standing(self, start, end):
        """The calls recorded in (start, end] as a reading at `end` keeps them, in the order it gives them."""
        found = [(self._order(n, row, end), n, row) for n in range(len(self.days))
                 for row in self._between(n, start, end) if self.later[n][row] > end]
        return [(n, row) for _, n, row in sorted(found)]

    def units(self, start, end, weights_of):
        """The list price of the calls of `standing`: `weights_of(model)` gives the five weights, False for a model that
        does not count, None for one without a price (the interval has none then). None as well with no call that counts."""
        total, seen, known = 0.0, 0, {}
        for n, row in self.standing(start, end):
            day = self.days[n]
            index = day.cols['model'][row]
            model = None if index == NONE else day.tables['models'][index]
            if model not in known:
                known[model] = weights_of(model)
            weights = known[model]
            if weights is False:
                continue
            if weights is None:
                return None
            total += sum(day.cols[name][row] * w for name, w in zip(TOKENS, weights)) / 1e6
            seen += 1
        return total if seen else None

    def last_ts(self, sessions):
        """The newest instant of any record of `sessions`, or None."""
        return max((day.cols['ts'][row] for day in self.days for one in sessions for row in day.rows_of(one)), default=None)

    def main_calls(self, sessions, now):
        """The main calls of `sessions` a reading at `now` keeps, by instant and id."""
        out = []
        for n, day in enumerate(self.days):
            ts, later, kinds = day.cols['ts'], self.later[n], day.cols['kind']
            main = day.tables['kinds'].index('main') if 'main' in day.tables['kinds'] else None
            for one in dict.fromkeys(sessions):
                out += [self.record(n, row) for row in day.rows_of(one)
                        if kinds[row] == main and ts[row] <= now < later[row]]
        return sorted(out, key=lambda c: (c['ts'], c['id']))

    def _earliest(self, now, column, table, keep=None):
        """{name in `table`: [(earliest instant, id), newest instant]} of the calls a reading at `now` keeps. `keep`
        names (column, table, value) pairs: rows without a value (value None: any) are left out."""
        out = {}
        for n, day in enumerate(self.days):
            cols, ids, mine = day.cols, day.tables['ids'], {}
            tests = []
            for col, tab, value in keep or ():
                names = day.tables[tab]
                tests.append((cols[col], None if value is None else names.index(value) if value in names else -1))
            for row, (ts, later, index) in enumerate(zip(cols['ts'], self.later[n], cols[column])):
                if ts > now or later <= now or index == NONE:
                    continue
                if tests and any((col[row] == NONE) if want is None else (col[row] != want) for col, want in tests):
                    continue
                held = mine.get(index)
                if held is None:
                    mine[index] = [(ts, row), ts]
                    continue
                if ts > held[1]:
                    held[1] = ts
                if ts < held[0][0] or (ts == held[0][0] and ids[cols['id'][row]] < ids[cols['id'][held[0][1]]]):
                    held[0] = (ts, row)
            for index, ((ts, row), newest) in mine.items():
                name, start = day.tables[table][index], (ts, ids[cols['id'][row]])
                held = out.get(name)
                out[name] = [start, newest] if held is None else [min(held[0], start), max(held[1], newest)]
        return out

    def models(self, now):
        """{model: newest instant} of the calls a reading at `now` keeps, the model that appears first, first."""
        found = self._earliest(now, 'model', 'models')
        return {model: found[model][1] for model in sorted(found, key=lambda m: found[m][0])}

    def sessions_with_turns(self, now):
        """The sessions with a main call inside a turn, the one whose first such call is the oldest, first."""
        found = self._earliest(now, 'session', 'sessions', keep=(('kind', 'kinds', 'main'), ('turn', 'turns', None)))
        return sorted(found, key=lambda s: found[s][0])

    def first_calls(self, now):
        """{session: (instant, message id, context tokens)} of the first main call recorded of each session."""
        out = {}
        for day in self.days:
            cols, tables = day.cols, day.tables
            main = tables['kinds'].index('main') if 'main' in tables['kinds'] else None
            for n, session in enumerate(tables['sessions']):
                rows = [row for row in cols['by_session'][cols['session_at'][n]:cols['session_at'][n + 1]]
                        if cols['kind'][row] == main and cols['ts'][row] <= now]
                if not rows:
                    continue
                row = min(rows, key=lambda r: (cols['ts'][r], r))
                ctx = cols['ctx'][row]
                tokens = ctx if ctx >= 0 else sum(cols[k][row] for k in TOKENS[:4])
                if session not in out or cols['ts'][row] < out[session][0]:
                    out[session] = (cols['ts'][row], tables['ids'][cols['id'][row]], tokens)
        return out
