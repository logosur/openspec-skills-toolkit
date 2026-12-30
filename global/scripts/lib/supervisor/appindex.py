"""A small on-disk index of the desktop app's session records (CLI session id -> app record fields).

The app keeps one json per session (`local_<id>.json`), often 100 KB or more, and a machine can hold thousands of them
(several GB). A hook that has only the CLI session id and has to find the app record used to read all of them on every
call, which can take longer than the hook's own timeout. This module reads a record at most once per change: the index
maps every record path to its (mtime, size) signature and the few fields the hooks need, so a lookup costs one
directory listing plus one `stat` per file, and a file is parsed again only when its signature changes.

Three bounds keep a hook fast even on a cold start: the newest records are read first (the session a hook asks about
is almost always a recent one), a refresh stops as soon as it has read a non-archived record it was asked for, and it stops after
`budget` seconds, saving what it has, so the next call continues. A lookup that the budget cut short answers "not found", which every caller already treats as "no evidence"
(it never grants a role by itself).

A hook decides once and exits, so inside `one_run()` the record folders are listed and statted once and the index is
parsed once, however many lookups the run makes, and a full scan for open records leaves out, unopened, every file the
index knows as archived with the signature it has now. With tens of thousands of records, anything done per record and
per lookup alone outlasts the hook's timeout, and the action then passes unchecked.

Standard library only: hooks load this without the rest of the package. It never raises on bad input or a bad disk.
"""
import contextlib
import fnmatch
import glob
import json
import os
import re
import time

DEFAULT_BUDGET_S = 0.5  # a hook has 4 s in all (supervisor-stop-gate) and does other work
TMP_STALE_S = 3600      # a half-written index this old belongs to no live writer
FIELDS = ('mtime_ns', 'size', 'cli', 'local', 'title', 'name', 'archived')
_RUN = None  # inside one_run(): the listing per pattern, the parsed index, the scan per pattern and the finished passes


@contextlib.contextmanager
def one_run():
    """The scope of one short-lived decision (a hook). Never wrap a process that waits: it would not see new records."""
    global _RUN
    previous, _RUN = _RUN, {'listing': {}, 'index': {}, 'live': {}, 'done': set()}
    try:
        yield
    finally:
        _RUN = previous


def default_index_path():
    home = os.path.expanduser(os.environ.get('SUPERVISOR_LOCK_HOME', '~/.claude/supervisor'))
    return os.path.join(home, 'app-index.json')


def _signature(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


def _read_entry(path, sig):
    """The index entry of one record file, or None when it cannot be read (it then stays out of the index)."""
    try:
        with open(path, errors='ignore') as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None

    def text(key):
        value = data.get(key)
        return value if isinstance(value, str) else None
    return [sig[0], sig[1], text('cliSessionId'), text('sessionId'), text('title'), text('name'),
            bool(data.get('isArchived'))]


def _listing(pattern):
    """{path: signature} of the files matching `pattern` (`<folders>/local_*.json`), in one pass over each folder."""
    if _RUN is not None and pattern in _RUN['listing']:
        return _RUN['listing'][pattern]
    folders, name = os.path.split(pattern)
    found = {}
    for folder in glob.glob(folders):
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if fnmatch.fnmatchcase(entry.name, name):
                        try:
                            st = entry.stat()
                        except OSError:
                            continue
                        found[entry.path] = (st.st_mtime_ns, st.st_size)
        except OSError:
            continue
    if _RUN is not None:
        _RUN['listing'][pattern] = found
    return found


def _load(index_path):
    if _RUN is None:
        return _parse(index_path)
    if index_path not in _RUN['index']:
        _RUN['index'][index_path] = _parse(index_path)
    return _RUN['index'][index_path]


def _parse(index_path):
    try:
        with open(index_path) as fh:
            data = json.load(fh)
        entries = data.get('entries') if isinstance(data, dict) else None
        return entries if isinstance(entries, dict) else {}
    except (OSError, ValueError):
        return {}


def _drop_stale_tmp(index_path):
    """Remove the `<index>.<pid>.tmp` files of writers that were killed half way (a hook that ran out of time). Only
    that name, and only files untouched for TMP_STALE_S, far longer than any write takes."""
    folder, name = os.path.split(index_path)
    leftover = re.compile(re.escape(name) + r'\.[0-9]+\.tmp')
    limit = time.time() - TMP_STALE_S
    try:
        with os.scandir(folder or '.') as entries:
            for entry in entries:
                if leftover.fullmatch(entry.name):
                    with contextlib.suppress(OSError):
                        if entry.is_file(follow_symlinks=False) and entry.stat(follow_symlinks=False).st_mtime < limit:
                            os.unlink(entry.path)
    except OSError:
        pass


def _save(index_path, entries):
    tmp = f'{index_path}.{os.getpid()}.tmp'
    try:
        os.makedirs(os.path.dirname(index_path), exist_ok=True)
        _drop_stale_tmp(index_path)   # before writing: it happens even if this writer is killed too
        with open(tmp, 'w') as fh:
            fh.write(json.dumps({'version': 1, 'entries': entries}))  # dumps: dump() encodes in Python, far slower
        os.replace(tmp, index_path)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


def _record(path, entry):
    return {'path': path, 'cli': entry[2], 'local': entry[3], 'title': entry[4], 'name': entry[5],
            'archived': entry[6]}


def by_local(local_id, pattern):
    """The record of app session `local_id` (`local_…`), read straight from its own file; None when there is none.
    `pattern` is the glob of every record (`<dir>/*/*/local_*.json`). The newest copy wins."""
    if not isinstance(local_id, str) or not local_id:
        return None
    paths = glob.glob(os.path.join(os.path.dirname(pattern), glob.escape(local_id) + '.json'))
    best = None
    for path in paths:
        sig = _signature(path)
        entry = _read_entry(path, sig) if sig else None
        if entry and (best is None or sig[0] > best[1][0]):
            best = (path, entry)
    return _record(*best) if best else None


def scan_paths(pattern, index_path=None):
    """Inside a run, the sorted paths matching `pattern` without those the index knows as archived as they are on disk
    now: what a scan for open records still has to read. None outside a run (the caller lists for itself)."""
    if _RUN is None:
        return None
    if pattern not in _RUN['live']:
        entries = _load(index_path or default_index_path())
        live = []
        for path, sig in _listing(pattern).items():
            entry = entries.get(path)
            if not (isinstance(entry, list) and len(entry) == len(FIELDS) and entry[6] is True
                    and (entry[0], entry[1]) == sig):
                live.append(path)
        _RUN['live'][pattern] = sorted(live)
    return _RUN['live'][pattern]


def may_carry(cli_id, pattern, index_path=None):
    """The files matching `pattern` that may name CLI session `cli_id`, newest first: all of them but those the index
    knows, as they are on disk now, to carry another id. Opens no record and writes nothing."""
    entries = _load(index_path or default_index_path())
    found = []
    for path, sig in _listing(pattern).items():
        entry = entries.get(path)
        if (isinstance(entry, list) and len(entry) == len(FIELDS) and (entry[0], entry[1]) == sig
                and entry[2] != cli_id):
            continue
        found.append((sig[0], path))
    return [path for _mtime, path in sorted(found, reverse=True)]


def by_cli(cli_id, pattern, index_path=None, budget=None):
    """Every indexed record (a list of dicts: path, cli, local, title, name, archived) whose `cliSessionId` is
    `cli_id`; [] when there is none or the budget ran out first. Never raises."""
    try:
        if not isinstance(cli_id, str) or not cli_id:
            return []
        index_path = index_path or default_index_path()
        budget = DEFAULT_BUDGET_S if budget is None else budget
        entries = _load(index_path)
        # fast path: the entries that already name this id, checked against their files
        hits = []
        for path, entry in entries.items():
            if isinstance(entry, list) and len(entry) == len(FIELDS) and entry[2] == cli_id:
                if _signature(path) == (entry[0], entry[1]):
                    hits.append(_record(path, entry))
        if hits:
            return hits
        if _RUN is not None and (index_path, pattern) in _RUN['done']:
            return []   # this run already read every listed file: another pass over them cannot find it
        return _refresh(cli_id, pattern, index_path, entries, budget)
    except Exception:
        return []


def _refresh(cli_id, pattern, index_path, entries, budget):
    listed = _listing(pattern)
    deadline = time.monotonic() + budget   # bounds the reading: a slow listing must not leave no time to read at all
    changed = False
    for gone in [p for p in entries if p not in listed and fnmatch.fnmatchcase(p, pattern)]:
        del entries[gone]
        changed = True
    stale = []
    for path, sig in listed.items():
        entry = entries.get(path)
        if not (isinstance(entry, list) and len(entry) == len(FIELDS) and (entry[0], entry[1]) == sig):
            stale.append((sig, path))
    for sig, path in sorted(stale, reverse=True):
        if time.monotonic() > deadline:
            break  # cold start: keep what was read, the next call continues
        fresh = _read_entry(path, sig)
        if fresh is not None:
            entries[path] = fresh
            changed = True
            if fresh[2] == cli_id and not fresh[6]:
                break  # found a live record: the rest can wait for a later call (an archived copy is not enough)
    else:
        if _RUN is not None:
            _RUN['done'].add((index_path, pattern))
    if changed:
        _save(index_path, entries)
    return [_record(p, e) for p, e in entries.items()
            if isinstance(e, list) and len(e) == len(FIELDS) and e[2] == cli_id and listed.get(p) == (e[0], e[1])]
