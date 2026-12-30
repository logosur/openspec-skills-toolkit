"""The private records (D15): only for the user, 30 days, his words only in the records of a session.

~/.claude/state/message-triage/
  sessions/<cli>.json    the messages of a session, with his words
  jobs/                  what a judge gets and answers, removed once read
  days/<date>.json       calls and cost of a day
  log/<date>.jsonl       what happened, without any word of his
"""
import contextlib
import datetime
import fcntl
import glob
import json
import os
import re
import time
import traceback

KEEP_DAYS = 30
MAX_MESSAGES = 200


def root():
    return os.path.expanduser('~/.claude/state/message-triage')


def folder(*parts):
    """A folder of the records, made on first use and readable only by the user."""
    path = root()
    for part in ('',) + parts:
        path = os.path.join(path, part) if part else path
        try:
            os.makedirs(path, mode=0o700)
        except FileExistsError:
            pass
    os.chmod(root(), 0o700)
    return path


def safe(name):
    return re.sub(r'[^A-Za-z0-9_.#-]', '_', str(name))[:120].lstrip('.') or '_'


def damaged(path):
    """True for a file that is there and cannot be read as an object. Writes are atomic, so it is not a half write."""
    return os.path.exists(path) and not isinstance(read_json(path), dict)


def read_json(path, default=None):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def write_json(path, data):
    if os.path.isdir(path):             # damaged: put it aside and write anew
        with contextlib.suppress(OSError):
            os.rename(path, f'{path}.{time.time_ns()}.damaged')
    tmp = f'{path}.{os.getpid()}.tmp'
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False)
    os.replace(tmp, path)


def session_path(sid):
    return os.path.join(root(), 'sessions', safe(sid) + '.json')


here = None         # the folder of the event being handled: whose supervisor hears of what is damaged


def untold(what):
    """Note that a damaged record was found, for the supervisor of the project to be told once."""
    with contextlib.suppress(OSError):
        write_json(os.path.join(folder('untold'), safe(what) + '.json'), {'what': what, 'cwd': here})


def read_session(sid):
    """The record of a session, None when there is none. A damaged one is put aside and logged: it holds nothing (MT13)."""
    path = session_path(sid)
    data = read_json(path)
    if isinstance(data, dict) and isinstance(data.get('messages'), list):
        return data
    if os.path.exists(path):
        with contextlib.suppress(OSError):
            os.replace(path, path + '.damaged')
            event('error', where='record', session=sid)
            untold(f'sesion-{sid}')
    return None


class Busy(Exception):
    """Another process holds a lock and this one may not wait for it."""


_until = None


def hurry(seconds):
    """From here on this process waits no longer than that for any lock, all of them together: his message is never
    delayed."""
    global _until
    _until = time.time() + seconds


@contextlib.contextmanager
def locked(name, wait=None):
    until = _until if wait is None else min(time.time() + wait, _until or time.time() + wait)
    with os.fdopen(os.open(os.path.join(folder(), safe(name) + '.lock'), os.O_WRONLY | os.O_CREAT, 0o600), 'w') as fh:
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX if until is None else fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if until is None:
                    raise
                if time.time() >= until:
                    raise Busy(name) from None
                time.sleep(0.02)
        yield


def take_late(sid):
    """Take in the messages that waited outside the record of a session, if any."""
    if sid and glob.glob(os.path.join(glob.escape(root()), 'late', glob.escape(safe(sid)) + '-*.json')):
        with session(sid):
            pass


def late(sid, fields):
    """Keep a message that could not be written into the record of its session: the next one to hold the record takes
    it in, as an order."""
    write_json(os.path.join(folder('late'), f'{safe(sid)}-{time.time_ns()}.json'), fields)


def _take_late(data, sid):
    """The files of the late messages added to `data`, to be removed once the record is written."""
    taken = []
    for path in sorted(glob.glob(os.path.join(glob.escape(root()), 'late', glob.escape(safe(sid)) + '-*.json'))):
        fields = read_json(path)
        taken.append(path)
        if not isinstance(fields, dict) or not isinstance(fields.get('message'), dict):
            continue
        from . import orders
        orders.new(data, **fields['message'])
        data.update({key: fields[key] for key in ('project', 'transcript') if fields.get(key)})
    return taken


@contextlib.contextmanager
def session(sid):
    """The record of a session, to be changed: written back when it did change."""
    folder('sessions')
    with locked('session-' + sid):
        data = read_session(sid)
        if data is None:
            data = {'session': sid, 'messages': []}
        before = json.dumps(data, sort_keys=True)
        taken = _take_late(data, sid)
        yield data
        del data['messages'][:-MAX_MESSAGES]
        if json.dumps(data, sort_keys=True) != before:
            write_json(session_path(sid), data)
        for path in taken:
            with contextlib.suppress(OSError):
                os.remove(path)


def today():
    return datetime.date.today().isoformat()


def day(date=None):
    """The counters of a day. {'damaged': True} when the file cannot be read: then what was spent is not known."""
    path = os.path.join(root(), 'days', (date or today()) + '.json')
    return {'damaged': True} if damaged(path) else read_json(path, {})


def count(**deltas):
    """Add to the counters of today."""
    path = os.path.join(folder('days'), today() + '.json')
    with locked('days'):
        data = day()
        for key, value in deltas.items():
            data[key] = data.get(key, 0) + value
        write_json(path, data)


def event(what, **fields):
    """One line of the log of today. The fields are kinds, causes, numbers and identifiers, never a word of his."""
    try:
        path = os.path.join(folder('log'), today() + '.jsonl')
        line = json.dumps(dict({'at': round(time.time(), 3), 'event': what}, **fields), ensure_ascii=False)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), 'a', encoding='utf-8') as fh:
            fh.write(line + '\n')
    except OSError:
        pass


def failed(where, exc):
    """An error: its class and where, never its text, which may quote him."""
    frames = [f'{os.path.basename(f.filename)}:{f.lineno}' for f in traceback.extract_tb(exc.__traceback__)[-4:]]
    event('error', where=where, error=type(exc).__name__, frames=frames)


def events(since_days=KEEP_DAYS):
    """The lines of the logs of the last days, oldest first."""
    first = (datetime.date.today() - datetime.timedelta(days=since_days)).isoformat()
    try:
        names = sorted(os.listdir(os.path.join(root(), 'log')))
    except OSError:
        return
    for name in names:
        if name[:10] < first:
            continue
        try:
            with open(os.path.join(root(), 'log', name), encoding='utf-8') as fh:
                for line in fh:
                    try:
                        yield json.loads(line)
                    except ValueError:
                        continue
        except OSError:
            continue


def sessions():
    """Every readable record of a session."""
    try:
        names = sorted(os.listdir(os.path.join(root(), 'sessions')))
    except OSError:
        return
    for name in names:
        if name.endswith('.json'):
            data = read_session(name[:-5])
            if data:
                yield data


def prune(now=None):
    """Remove what is older than KEEP_DAYS. Run once a day, by the first write of it."""
    now = time.time() if now is None else now
    mark = os.path.join(folder(), 'pruned')
    try:
        with open(mark, encoding='utf-8') as fh:
            if fh.read() == today():
                return
    except OSError:
        pass
    with os.fdopen(os.open(mark, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as fh:
        fh.write(today())
    limit = now - KEEP_DAYS * 86400
    for data in list(sessions()):
        with session(data['session']) as record:
            record['messages'] = [one for one in record['messages'] if one.get('at', 0) >= limit]
        if not record['messages']:
            os.remove(session_path(data['session']))
    first = (datetime.date.today() - datetime.timedelta(days=KEEP_DAYS)).isoformat()
    for name in ('log', 'days'):
        where = os.path.join(root(), name)
        for one in os.listdir(where) if os.path.isdir(where) else ():
            if one[:10] < first:
                os.remove(os.path.join(where, one))
    for name in ('jobs', 'judge-tokens'):
        _drop_old(os.path.join(root(), name), now - 86400)
    # what a session leaves beside its record: one put aside as damaged, a half write, its lock once the record is gone
    _drop_old(os.path.join(root(), 'sessions'), limit, lambda one: not one.endswith('.json'))
    _drop_old(root(), limit, lambda one: one != 'measure.json' and one.endswith(('.json', '.damaged', '.tmp')) or (
        one.startswith('session-') and not os.path.exists(os.path.join(root(), 'sessions', one[8:-5] + '.json'))))


def _drop_old(where, limit, wanted=lambda name: True):
    for one in os.listdir(where) if os.path.isdir(where) else ():
        path = os.path.join(where, one)
        with contextlib.suppress(OSError):
            if os.path.isfile(path) and wanted(one) and os.path.getmtime(path) < limit:
                os.remove(path)
