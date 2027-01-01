"""The old entries of Remote Control: which ones are archived, which ones stay, and why.

Each time Remote Control is switched on again for a session, the account's list of sessions gets one more entry (a row of kind `bridge`)
and the one before stays, disconnected. `titles.sync` names the older ones with a suffix; this module archives those that are proven old:

- an older entry of an open session that is connected through a newer one, or
- the entry of a session whose records are archived in every account folder of the app.

Both need a day disconnected (`remote_archive_after_h`; 0 turns this off). The list gives no time of disconnection, and the last event can be hours
before it, so a small file beside the kept list (`remote-entries.json`) keeps since when each entry has been seen disconnected. A session has one
connection at a time, so the creation of a newer entry that is connected now proves the same for the one before it. The list is the one of the account
that is signed in, so an entry that is not in it keeps what was seen for a day.

What is not proven stays, with its reason, and so does the permanent access of a project (`remote_permanent_prefix`), whatever names it. Archiving can be undone from the app; nothing is deleted and no record of the app is edited. `verdicts`
decides without reading anything; `sweep` reads, asks it and sends.
"""
import fcntl
import glob
import json
import os
import re
import time

from . import census, cloud, providers, settings, util

DAY_S = 24 * 3600             # how often the watchdog takes up again an entry it can do nothing about, and how long what was seen is good for
DONE_KEPT_S = 90 * DAY_S      # how long it is remembered that an entry was archived here
REFUSALS_MAX = 3              # refusals in a row after which it is said and no longer tried every time
ARCHIVED_HTTP = (200, 204, 409)   # 409: it was archived already
SKIPPED_HTTP = (403, 404)     # an entry of another account, or one that is gone
FIELD = b'"bridgeSessionIds"'
FIELD_LIST = re.compile(rb'\s*:\s*\[([^\]]*)\]')


def now_s():
    return time.time()


def _key(entry_id):
    """`session_01X…` (an app record) and `cse_01X…` (the list) are the same entry."""
    return re.sub(r'^(session|cse)_', '', str(entry_id or ''))


def _epoch(text):
    """A date of the list in seconds, or None when it is missing or cannot be read."""
    return util.parse_ts(text) if isinstance(text, str) else None


def _entries(rows):
    return {_key(r['id']): r for r in rows if r.get('kind') == 'bridge' and r.get('id')}


def _names(record):
    return {_key(b) for b in record.get('bridgeSessionIds') or [] if isinstance(b, str)}


def permanent(title):
    """Whether an entry with this title is the permanent access of a project. Capitals and blanks do not count."""
    prefix, text = (' '.join(str(t or '').split()).casefold() for t in (settings.REMOTE_PERMANENT_PREFIX, title))
    return bool(prefix) and text.startswith(prefix)


def note(rows, state, now):
    """Bring `state` up to date with a list that was read: {entry: {'off': since when it has been seen disconnected, 'seen': the last time it was,
    'rest': when the watchdog last found nothing to do with it, 'refused': how many times in a row, 'done': when it was archived here}}. One that is
    connected again is forgotten, and so is what was seen of one that nobody has seen for a day; a row that does not say whether it is connected
    changes nothing."""
    entries = _entries(rows)
    for key, entry in list(state.items()):
        if entries.get(key, {}).get('connection') not in (None, 'disconnected'):
            del state[key]
        elif not _within(now, entry.get('seen'), DAY_S):
            del state[key]
            if _within(now, entry.get('done'), DONE_KEPT_S):
                state[key] = {'done': entry['done']}
    for key, row in entries.items():
        if row.get('connection') == 'disconnected':
            entry = state.setdefault(key, {})
            entry.setdefault('off', now)
            entry['seen'] = now


def _within(now, at, length):
    """Whether `at` is less than `length` ago. A time to come is not: the clock has gone back, and nothing can be said of it."""
    at = util.num(at)
    return at is not None and 0 <= now - at < length


def verdicts(rows, records, found, state, now, after_s):
    """What to do with each old entry of `rows`: [{'key', 'row', 'verdict', 'reason', 'newer'}]. A young one, or one that is not known to be disconnected,
    is not in it. `records`: the app records of the open sessions; `found`: what `owners` gave for the entries that no open session names.
    `verdict` is `archive` (the reason is the proof), `stay`, or `look` when `found` is needed and does not have it. Reads nothing."""
    entries, out = _entries(rows), []
    open_names = {sid: _names(rec) for sid, rec in records.items()}

    def say(verdict, reason, newer=None):
        out.append({'key': key, 'row': row, 'verdict': verdict, 'reason': reason, 'newer': newer and _key(newer['id'])})

    for key, row in entries.items():
        if row.get('connection') != 'disconnected':
            continue
        off = (state.get(key) or {}).get('off')
        seen = off is not None and now - off >= after_s
        sessions = [names for names in open_names.values() if key in names]
        newer = _newer(row, [entries[k] for k in sessions[0] if k in entries and k != key]) if len(sessions) == 1 else None
        made, last = (_epoch(newer.get('created_at')), _epoch(row.get('last_event_at'))) if newer else (None, None)
        if made is not None and last > made:     # both lived at once, so the creation of one says nothing of the end of the other
            made = None
        if not seen and not (made is not None and now - made >= after_s):
            continue
        if permanent(row.get('title')):
            say('stay', 'it is a permanent access')
        elif len(sessions) > 1:
            say('stay', 'more than one open session names it')
        elif newer and not str(row.get('title') or '').rstrip().endswith(settings.REMOTE_PREVIOUS_SUFFIX.strip()):
            say('stay', 'it does not have the title of a previous connection yet')
        elif newer:
            say('archive', f'its session is open and connected through {newer["id"]}', newer)
        elif sessions:
            say('stay', 'its session is open and is not connected through a newer one')
        elif key not in found:
            say('look', '')
        elif not found[key]:
            say('stay', 'no session of this machine has it')
        elif len(found[key]) > 1:
            say('stay', 'more than one session names it')
        else:
            (session, kept), = found[key].items()
            say('archive' if kept == 'archived' else 'stay', {
                'archived': f'its session {session} is archived in every account',
                'open': 'its session is open in an account of the app'}.get(kept, 'a record of its session cannot be read'))
    return out


def _newer(row, others):
    """The connected entry of the same session with a later last event, or None. Without both dates there is no order, so there is none."""
    last = _epoch(row.get('last_event_at'))
    later = [(at, r) for r in others if r.get('connection') == 'connected'
             for at in [_epoch(r.get('last_event_at'))] if at is not None and last is not None and at > last]
    return max(later, key=lambda pair: pair[0])[1] if later else None


def owners(keys, pattern=None):
    """{entry: {session: 'archived' | 'open' | 'unreadable'}} over the files of every account folder, archived ones included.

    Two steps, because a copy of the session may not name the entry, or be cut in half: what the files name finds the session, and then
    every copy of that session counts. One that is open makes it open; one that cannot be read makes it unreadable. Raises OSError when a folder
    cannot be listed: the open copy may be there, and `glob` says nothing of it."""
    wanted = set(keys)
    if not wanted:
        return {}
    pattern = pattern or census.app_glob()
    _list_every_folder(pattern)
    files, found = {}, {key: set() for key in wanted}
    for path in glob.glob(pattern):
        name = os.path.basename(path)
        files.setdefault(name, []).append(path)
        try:
            with open(path, 'rb') as fh:
                data = fh.read()
        except OSError:
            continue
        for key in wanted.intersection(_named(data)):
            found[key].add(name)
    state = {name: _copies_state(files[name]) for name in set().union(*found.values())}
    return {key: {name[:-len('.json')]: state[name] for name in sorted(names)} for key, names in found.items()}


def _list_every_folder(pattern):
    while glob.has_magic(pattern):
        pattern = os.path.dirname(pattern)
        for folder in filter(os.path.isdir, glob.glob(pattern)):
            os.scandir(folder).close()


def _named(data):
    """The entries a file of the app names, read from its bytes, so that one cut in half tells too. The field is found with a plain search: there
    are gigabytes of these files, and a pattern takes fifteen times as long."""
    at = data.find(FIELD)
    while at >= 0:
        named = FIELD_LIST.match(data, at + len(FIELD)) if data[at - 1:at] != b'\\' else None   # an escaped quote: the words of a conversation
        if named:
            yield from (_key(b.decode(errors='replace')) for b in re.findall(rb'"([^"]+)"', named[1]))
        at = data.find(FIELD, at + 1)


def _copies_state(paths):
    states = set()
    for path in paths:
        try:
            with open(path) as fh:
                record = json.load(fh)
            states.add('archived' if record.get('isArchived') is True else 'open')
        except (OSError, ValueError, AttributeError):
            states.add('unreadable')
    return next(s for s in ('open', 'unreadable', 'archived') if s in states)


def listed():
    """The kept list of the account, or [] when there is none: `sync_remote` is the one that says why."""
    try:
        return cloud.cloud_active()[0] or []
    except OSError:
        return []


def sweep(rows, records, fix, emit, daily=False):
    """Archive (with `fix`) the entries of `rows` that are proven old, and say why each other old one stays. `rows`: the list as it was before the
    renames of this run, so a suffix put now counts from the next one. `daily`: the watchdog's run, which leaves alone for a day an entry it can do
    nothing about. Never raises: what goes wrong is one line."""
    after_s = settings.REMOTE_ARCHIVE_AFTER_H * 3600
    if not after_s or not _entries(rows):
        return
    path = os.path.join(cloud.cloud_dir(), 'remote-entries.json')
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + '.lock', 'a+') as lock:      # from the look to the last request: two runs at once must not send the same one twice
            fcntl.flock(lock, fcntl.LOCK_EX)
            kept = util.read_json(path)
            state = {k: v for k, v in kept.items() if isinstance(v, dict)} if isinstance(kept, dict) else {}
            try:
                _sweep(rows, records, fix, emit, daily, state, now_s(), after_s)
            finally:
                if fix:
                    util.write_json_atomic(path, state)
    except Exception as err:
        emit(f'OLD ENTRIES: {str(err)[:200] or type(err).__name__}')


def _sweep(rows, records, fix, emit, daily, state, now, after_s):
    if all(r.get('connection') is None for r in _entries(rows).values()):   # kept by a version that did not write it down
        rows = cloud.cloud_active(0)[0] or []
        if all(r.get('connection') is None for r in _entries(rows).values()):
            emit('OLD ENTRIES: the list does not say which ones are connected')
            return
    note(rows, state, now)
    resting = {key for key, entry in state.items() if daily and _within(now, entry.get('rest'), DAY_S)}
    look = [v['key'] for v in verdicts(rows, records, {}, state, now, after_s) if v['verdict'] == 'look' and not state[v['key']].get('done')]
    # one look reads every file, whatever it looks for: when one is due, all of them are looked up
    found = owners(look) if set(look) - resting else {}
    ready = []
    for v in verdicts(rows, records, found, state, now, after_s):
        entry, name = state[v['key']], f'REMOTE {v["row"]["id"]} «{v["row"].get("title") or ""}»'
        if entry.get('done'):
            emit(f'{name} stays: it was archived before and somebody has brought it back')
        elif v['verdict'] == 'stay':
            emit(f'{name} stays: {v["reason"]}')
            if v['key'] in found:
                entry['rest'] = now
        elif v['verdict'] == 'archive':
            emit(f'{name} -> archive: {v["reason"]}')
            if (util.num(entry.get('refused')) or 0) >= REFUSALS_MAX:
                emit(f'{name} refused {entry["refused"]:g} times in a row by the service')
            if v['key'] not in resting:
                ready.append(v)
    if fix and ready:
        _archive(ready, state, emit, now)


def _archive(ready, state, emit, now):
    """Send the archives, after reading the list again: it may be five minutes old, and entries do connect again."""
    rows, err = cloud.cloud_active(0)
    if rows is None:
        emit(f'REMOTE unavailable: {err}')
        return
    note(rows, state, now)
    there, skipped = _entries(rows), 0
    for v in ready:
        newer = there.get(v['newer']) if v['newer'] else None
        if (there.get(v['key']) or {}).get('connection') != 'disconnected' or v['newer'] and (newer or {}).get('connection') != 'connected':
            emit(f'REMOTE {v["row"]["id"]} stays: it has changed since the list was read')
            continue
        # a network failure raises and ends the run: it says nothing about any entry
        code, _ = providers.cloud_tests_module().api_call('POST', f'/v1/code/sessions/{v["row"]["id"]}/archive', {})
        entry = state[v['key']]
        if code in ARCHIVED_HTTP:
            state[v['key']] = {'done': now}
            cloud.forget_cloud_session(v['row']['id'])
            cloud.cloud_log(f'ARCHIVED remote-entry {v["row"]["id"]} title={v["row"].get("title")!r} reason={v["reason"]!r}')
        elif code in SKIPPED_HTTP:
            skipped += 1
            entry['rest'] = now
        else:
            entry['refused'] = (util.num(entry.get('refused')) or 0) + 1
            if entry['refused'] >= REFUSALS_MAX:
                entry['rest'] = now
            emit(f'REMOTE {v["row"]["id"]} HTTP {code}')
    if skipped:
        emit(f'REMOTE skipped {skipped} (HTTP {"/".join(map(str, SKIPPED_HTTP))}: another account or gone)')
