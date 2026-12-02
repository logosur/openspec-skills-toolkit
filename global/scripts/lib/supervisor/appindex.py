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

Standard library only: hooks load this without the rest of the package. It never raises on bad input or a bad disk.
"""
import fnmatch
import glob
import json
import os
import time

DEFAULT_BUDGET_S = 0.5  # a hook has 4 s in all (supervisor-stop-gate) and does other work
FIELDS = ('mtime_ns', 'size', 'cli', 'local', 'title', 'name', 'archived')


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


def _load(index_path):
    try:
        with open(index_path) as fh:
            data = json.load(fh)
        entries = data.get('entries') if isinstance(data, dict) else None
        return entries if isinstance(entries, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(index_path, entries):
    try:
        os.makedirs(os.path.dirname(index_path), exist_ok=True)
        tmp = f'{index_path}.{os.getpid()}.tmp'
        with open(tmp, 'w') as fh:
            json.dump({'version': 1, 'entries': entries}, fh)
        os.replace(tmp, index_path)
    except OSError:
        pass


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
        return _refresh(cli_id, pattern, index_path, entries, time.monotonic() + budget)
    except Exception:
        return []


def _refresh(cli_id, pattern, index_path, entries, deadline):
    paths = glob.glob(pattern)
    seen = set(paths)
    changed = False
    for gone in [p for p in entries if p not in seen and fnmatch.fnmatchcase(p, pattern)]:
        del entries[gone]
        changed = True
    stamped = sorted(((_signature(path), path) for path in paths), key=lambda item: item[0] or (0, 0), reverse=True)
    for sig, path in stamped:
        entry = entries.get(path)
        if sig is None or (isinstance(entry, list) and len(entry) == len(FIELDS) and (entry[0], entry[1]) == sig):
            continue
        if time.monotonic() > deadline:
            break  # cold start: keep what was read, the next call continues
        fresh = _read_entry(path, sig)
        if fresh is not None:
            entries[path] = fresh
            changed = True
            if fresh[2] == cli_id and not fresh[6]:
                break  # found a live record: the rest can wait for a later call (an archived copy is not enough)
    if changed:
        _save(index_path, entries)
    return [_record(p, e) for p, e in entries.items()
            if isinstance(e, list) and len(e) == len(FIELDS) and e[2] == cli_id and _signature(p) == (e[0], e[1])]
