"""The record of a mission and its legal transitions: the declared half of a piece of work (supervision-hierarchy, D3).

A mission says what was asked (`goal`, `source`), who answers for it (`owner`: «root» or a mission id), how one knows it
is finished (`finish`, the parts of `PARTS` or `file:<path>`), where it is done (`repo`, `worktree`, `branch`, `brief`) and
who does it (`carrier`, or `pending` while its launch has not been seen to start). Nothing here reads a transcript or git,
and deadlines are computed elsewhere: this module only keeps the record true.

On disk, <supervisor home>/missions/<project key>/<id>.json, written under a file lock and replaced atomically. `key` is
always the repository's key, never the scoped one of a subproject. Errors are raised as MissionError (exit code, text):
hooks fail open and log them.

A record that cannot be used, damaged or of a newer version, is never «none»: asking for it, or for something it may hold,
raises; it is never overwritten; `all` gives the others and `damaged` names it.
"""
import copy
import fcntl
import json
import os
import re
import time

from . import util, work_steps

VERSION = 1
FEATURE, SUPPORT, ANSWER = 'feature', 'support', 'answer'
KINDS = (FEATURE, SUPPORT, ANSWER)
SOURCE_KINDS = ('order', 'spec', 'backlog', 'finding')
CARRIER_KINDS = ('session', 'subagent')
OPEN, DONE, CLOSED, PARKED = 'open', 'done', 'closed', 'parked'
STATES = (OPEN, DONE, CLOSED, PARKED)
MOVES = {OPEN: (DONE, CLOSED, PARKED), DONE: (OPEN, CLOSED), PARKED: (OPEN, CLOSED), CLOSED: (OPEN,)}
ROOT = 'root'
PARTS = ('steps', 'tasks', 'proofs', 'integration', 'deployment', 'commit')
SLUG_PARTS = ('steps', 'tasks', 'proofs', 'deployment')     # they are read in the folder of the change
FILE_PART = 'file:'
EXIT_USAGE, EXIT_REFUSED, EXIT_STORE, EXIT_UNPROVED = 2, 3, 5, 6
PENDING_S = 60          # a launch that no metadata showed in this time started nothing
LOCK_WAIT_S = 2.0
MAX_HISTORY = 200

_ID = re.compile(r'm-[0-9a-z-]{1,40}')
_SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,120}')
_FIXED = ('version', 'id', 'key', 'kind')


class MissionError(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code, self.text = code, text


# ------------------------------------------------------------------------------------------------------------ the store

def folder(key):
    if not isinstance(key, str) or key in ('', '.', '..') or os.sep in key or '\0' in key:
        raise MissionError(EXIT_USAGE, f'key: not a project key: {key!r}')
    return os.path.join(util.home(), 'missions', key)


def path_of(key, mission_id):
    return os.path.join(folder(key), f'{mission_id}.json')


def brief_path(key, mission_id):
    """Where the stored copy of the brief of a mission goes."""
    return os.path.join(folder(key), f'{mission_id}.brief.md')


def _valid(found, key, mission_id):
    return (found.get('key') == key and found.get('state') in STATES and found.get('kind') in KINDS
            and isinstance(found.get('finish'), list) and isinstance(found.get('history'), list)
            and isinstance(found.get('past_carriers'), list) and isinstance(found.get('progress'), dict)
            and isinstance(found.get('order'), dict))


def _read(key, mission_id):
    """(record or None, problem): '' when fine, 'missing', 'damaged', or 'newer' with the record."""
    if not isinstance(mission_id, str) or not _ID.fullmatch(mission_id):
        return None, 'missing'
    try:
        with open(path_of(key, mission_id), encoding='utf-8') as fh:
            found = json.load(fh)
    except FileNotFoundError:
        return None, 'missing'
    except (OSError, ValueError):
        return None, 'damaged'
    if not isinstance(found, dict) or found.get('id') != mission_id or not isinstance(found.get('version'), int):
        return None, 'damaged'
    if found['version'] > VERSION:
        return found, 'newer'
    return (found, '') if _valid(found, key, mission_id) else (None, 'damaged')


def _names(key):
    try:
        names = os.listdir(folder(key))
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise MissionError(EXIT_STORE, f'the missions of {key} cannot be read: {exc}') from None
    return [name[:-5] for name in names if name.endswith('.json') and _ID.fullmatch(name[:-5])]


def _log_damaged(key, mission_id):
    try:
        util.hook_log('hook-errors.log', f'mission-damaged {key}/{mission_id}.json: not read and not overwritten')
    except OSError:
        pass


def _scan(key):
    """(the usable records oldest first, {id of a record that cannot be used: what could be parsed of it or None})."""
    good, bad = [], {}
    for mission_id in _names(key):
        rec, problem = _read(key, mission_id)
        if not problem:
            good.append(rec)
        elif problem != 'missing':
            _log_damaged(key, mission_id)
            bad[mission_id] = rec if problem == 'newer' else _parsed(key, mission_id)
    return sorted(good, key=lambda rec: (str(rec.get('opened')), rec['id'])), bad


def _parsed(key, mission_id):
    try:
        with open(path_of(key, mission_id), encoding='utf-8') as fh:
            found = json.load(fh)
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def _records(key):
    return _scan(key)[0]


def damaged(key):
    """The ids of the records that cannot be used: damaged, or written by a newer version."""
    return sorted(_scan(key)[1])


def _unusable(key, mission_id, why):
    return MissionError(EXIT_STORE, f'it cannot be told: {path_of(key, mission_id)} {why}. It is left as it is: repair '
                                    f'it, or update the toolkit, or move it out of the folder')


def _doubt(key, bad, fields, holds):
    """Raise when a record that cannot be used could be the one looked for: nothing in it shows that it is another."""
    for mission_id in sorted(bad):
        raw = bad[mission_id]
        if raw is None or any(field not in raw for field in fields) or holds(raw):
            raise _unusable(key, mission_id, 'cannot be read as a mission and may be the one')


def get(key, mission_id):
    """The record, or None when there is no such file."""
    rec, problem = _read(key, mission_id)
    if not problem:
        return rec
    if problem == 'missing':
        return None
    _log_damaged(key, mission_id)
    raise _unusable(key, mission_id, f'was written by a newer version ({rec["version"]})' if problem == 'newer'
                    else 'is damaged')


class _Locked:
    """The store of one project for one writer. A hook must not hang behind a dead one: past LOCK_WAIT_S it raises."""

    def __init__(self, key):
        self.folder = folder(key)

    def __enter__(self):
        try:
            os.makedirs(self.folder, exist_ok=True)
            self.fh = open(os.path.join(self.folder, '.lock'), 'w')
        except OSError as exc:
            raise MissionError(EXIT_STORE, f'the folder of the missions cannot be written: {exc}') from None
        limit = time.monotonic() + LOCK_WAIT_S
        while True:
            try:
                fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except BlockingIOError:
                if time.monotonic() > limit:
                    self.fh.close()
                    raise MissionError(EXIT_STORE, 'the store of missions is busy') from None
                time.sleep(0.01)

    def __exit__(self, *exc):
        self.fh.close()


def _write(key, rec):
    try:
        util.write_json_atomic(path_of(key, rec['id']), rec)
    except OSError as exc:
        raise MissionError(EXIT_STORE, f'the mission {rec["id"]} could not be written: {exc}') from None


def _only_one_open(key, slug, but=None):
    good, bad = _scan(key)
    other = next((rec for rec in good
                  if rec.get('slug') == slug and rec.get('state') == OPEN and rec['id'] != but), None)
    if other:
        raise MissionError(EXIT_REFUSED, f'the change «{slug}» already has the open mission {other["id"]} '
                                         f'({other.get("goal")})')
    bad.pop(but, None)
    _doubt(key, bad, ('slug', 'state'), lambda raw: raw['slug'] == slug and raw['state'] not in (DONE, CLOSED, PARKED))


# ------------------------------------------------------------------------------------------------- open and change

def _check_finish(kind, finish, slug):
    if not isinstance(finish, (list, tuple)):
        raise MissionError(EXIT_USAGE, 'finish: a list of parts')
    parts = [str(one).strip() for one in finish if str(one).strip()]
    if not parts and kind != ANSWER:
        raise MissionError(EXIT_USAGE, 'finish: how is it known to be finished? ' + finish_help())
    for part in parts:
        if not (part in PARTS or part.startswith(FILE_PART) and part[len(FILE_PART):].strip()):
            raise MissionError(EXIT_USAGE, f'finish: «{part}» names no result to look at. ' + finish_help())
        if part in SLUG_PARTS and not slug and kind != FEATURE:
            raise MissionError(EXIT_USAGE, f'slug: «{part}» is read in the folder of a change, and none is named')
    return list(dict.fromkeys(parts))


def finish_help():
    return f'Parts: {", ".join(PARTS)}, {FILE_PART}<path>'


def check_slug(slug):
    if slug is not None and not _SLUG.fullmatch(str(slug)):
        raise MissionError(EXIT_USAGE, f'slug: not the name of a change: {slug!r}')


def open_(key, *, goal, source, finish, kind, owner, slug=None, scope='main'):
    folder(key)
    goal = ' '.join(str(goal or '').split())
    if not goal:
        raise MissionError(EXIT_USAGE, 'goal: what has to be achieved?')
    ref = str(source.get('ref') or '').strip() if isinstance(source, dict) else ''
    if not ref or source.get('kind') not in SOURCE_KINDS:
        raise MissionError(EXIT_USAGE, f'source: where does it come from? A kind of {", ".join(SOURCE_KINDS)} and its '
                                       f'reference')
    if kind not in KINDS:
        raise MissionError(EXIT_USAGE, f'kind: one of {", ".join(KINDS)}')
    if not str(owner or '').strip():
        raise MissionError(EXIT_USAGE, 'owner: «root» or the id of the mission it hangs from')
    slug = slug or None
    check_slug(slug)
    finish = _check_finish(kind, finish, slug)
    stamp = util.now_iso()
    with _Locked(key):
        if slug:
            _only_one_open(key, slug)
        mission_id = 'm-' + os.urandom(4).hex()
        while os.path.exists(path_of(key, mission_id)):
            mission_id = 'm-' + os.urandom(4).hex()
        rec = {'version': VERSION, 'id': mission_id, 'key': key, 'goal': goal,
               'source': {'kind': source['kind'], 'ref': ref}, 'kind': kind, 'slug': slug, 'scope': scope or 'main',
               'owner': str(owner).strip(), 'finish': finish, 'repo': None, 'worktree': None, 'branch': None,
               'brief': None, 'carrier': None, 'pending': None, 'past_carriers': [],
               'progress': {'print': '', 'at': stamp}, 'wait': None,
               'order': {'at': None, 'until': None, 'message': None}, 'remaining': None, 'state': OPEN,
               'opened': stamp, 'history': [{'at': stamp, 'what': OPEN}]}
        _write(key, rec)
    return rec


def _check_change(key, old, new):
    for field in _FIXED:
        if old.get(field) != new.get(field):
            raise MissionError(EXIT_REFUSED, f'{field} of a mission does not change')
    before, after = old['state'], new.get('state')
    if after != before and after not in MOVES[before]:
        raise MissionError(EXIT_REFUSED, f'mission {old["id"]} is {before} and cannot become {after}')
    check_slug(new.get('slug'))
    if new.get('slug') and after == OPEN and (before != OPEN or new.get('slug') != old.get('slug')):
        _only_one_open(key, new['slug'], but=old['id'])
    former, now = carrier_of(old), carrier_of(new)
    if former and now and now['id'] != former['id']:
        raise MissionError(EXIT_REFUSED, f'mission {old["id"]} already has the carrier {former["id"]}')
    if former and not now and former['id'] not in [one.get('id') for one in new.get('past_carriers') or []]:
        raise MissionError(EXIT_REFUSED, f'the carrier {former["id"]} of {old["id"]} can only be moved to past_carriers')
    taken = now and (not former or now['id'] != former['id'])
    launched = new.get('pending') and new.get('pending') != old.get('pending')
    if (taken or launched) and after != OPEN:
        raise MissionError(EXIT_REFUSED, f'mission {old["id"]} is {after}: it takes no carrier')
    if launched and now:
        raise MissionError(EXIT_REFUSED, f'mission {old["id"]} already has the carrier {now["id"]}')


def _held(rec):
    """The session that carries an open mission, or None."""
    one = carrier_of(rec) or {}
    return one.get('id') if rec.get('state') == OPEN and one.get('kind') == 'session' else None


def _check_one_carrier(key, old, new):
    """One session carries one open mission at a time."""
    session = _held(new)
    if session and session != _held(old):
        other = next((one for one in _scan(key)[0] if one['id'] != new['id'] and _held(one) == session), None)
        if other:
            raise MissionError(EXIT_REFUSED, f'the session {session} already carries {other["id"]}')


def update(key, mission_id, change):
    """Apply `change(record)`, which edits it in place, under the lock of the project, and return the record. Nothing is
    written when it raises, changes nothing or asks for an illegal move."""
    folder(key)
    with _Locked(key):
        old, problem = _read(key, mission_id)
        if problem == 'missing':
            raise MissionError(EXIT_USAGE, f'there is no mission {mission_id}')
        if problem == 'damaged':
            _log_damaged(key, mission_id)
            raise MissionError(EXIT_STORE, f'the record of {mission_id} is damaged: it is not overwritten')
        if problem == 'newer':
            raise MissionError(EXIT_STORE, f'{mission_id} was written by a newer version ({old["version"]}): update the '
                                           f'toolkit before changing it')
        new = copy.deepcopy(old)
        change(new)
        if new == old:
            return new
        _check_change(key, old, new)
        _check_one_carrier(key, old, new)
        if new['state'] != old['state']:
            new['history'].append({'at': util.now_iso(), 'what': new['state'], 'from': old['state']})
        del new['history'][:-MAX_HISTORY]
        _write(key, new)
    return new


all = _records      # the name the other modules call; the builtin is not used in this module


# ------------------------------------------------------------------------------------------------------------- carriers

def carrier_of(rec):
    """The carrier of a mission, or None. A launch not yet seen to start is not one (`pending_of`)."""
    one = (rec or {}).get('carrier')
    return one if isinstance(one, dict) and one.get('id') else None


def pending_of(rec):
    one = (rec or {}).get('pending')
    return one if isinstance(one, dict) and one.get('id') else None


def pending_expired(rec, now=None):
    """True when the pending launch started nothing: a minute passed, or its time cannot be right (the clock went back)."""
    one = pending_of(rec)
    if one is None:
        return False
    stamp = util.parse_ts(one.get('at'))
    return stamp is None or abs((time.time() if now is None else now) - stamp) > PENDING_S


def _need(value, what):
    if not isinstance(value, str) or not value.strip():
        raise MissionError(EXIT_USAGE, f'{what}: missing')


def set_pending(rec, tool_use_id, *, host=None, alive=None, started=None, now=None):
    """For `change`: a launch that has to show its metadata to be the carrier.

    This module looks at nothing, so the caller says what it found. `started`: whether the launch already pending has
    metadata (if it has, promote it first); it is free only when older than a minute and `started` is False. `alive`:
    whether the recorded carrier is; only False lets the launch take its place."""
    _need(tool_use_id, 'carrier')
    now = time.time() if now is None else now
    other = pending_of(rec)
    if other and other['id'] != tool_use_id and not (pending_expired(rec, now) and started is False):
        raise MissionError(EXIT_REFUSED, f'mission {rec["id"]} has the launch {other["id"]} pending')
    former = carrier_of(rec)
    if former:
        if alive is not False:
            why = 'and it is alive' if alive else 'and whether it is alive cannot be told: record `mission step replace`'
            raise MissionError(EXIT_REFUSED, f'mission {rec["id"]} already has the carrier {former["id"]}, {why}')
        drop_carrier(rec)
    stamp = time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(now))
    rec['pending'] = {'id': tool_use_id, 'at': stamp, 'host': host}


def set_carrier(rec, kind, carrier_id, *, host=None):
    """For `change`: this session (app id) or subagent (the id of the call that launched it) does the mission now."""
    if kind not in CARRIER_KINDS:
        raise MissionError(EXIT_USAGE, f'carrier: a {" or a ".join(CARRIER_KINDS)}')
    _need(carrier_id, 'carrier')
    former = carrier_of(rec)
    if former and former['id'] != carrier_id:
        raise MissionError(EXIT_REFUSED, f'mission {rec["id"]} already has the carrier {former["id"]}')
    rec['carrier'], rec['pending'] = {'kind': kind, 'id': carrier_id, 'host': host}, None


def drop_carrier(rec):
    """For `change`: the carrier, if any, goes to the former ones; a pending launch is forgotten."""
    former = carrier_of(rec)
    if former:
        rec['past_carriers'] = [*rec['past_carriers'], dict(former, until=util.now_iso())]
    rec['carrier'], rec['pending'] = None, None


# ------------------------------------------------------------------------------------------------------------- lookups

def _find(key, fields, holds):
    """The record that `holds`: open before the rest, then the newest; None only when it is certain that there is none."""
    good, bad = _scan(key)
    found = max((rec for rec in good if holds(rec)),
                key=lambda rec: (rec.get('state') == OPEN, str(rec.get('opened'))), default=None)
    if found is None or found.get('state') != OPEN:
        _doubt(key, bad, fields, holds)
    return found


def for_session(key, session_id):
    """The mission a session carries, by the id it was recorded with, or None."""
    if not session_id:
        return None

    def holds(rec):
        carrier = carrier_of(rec) or {}
        return carrier.get('kind') == 'session' and carrier.get('id') == session_id
    return _find(key, ('carrier',), holds)


def for_launch(key, tool_use_id):
    """The mission of the subagent that this call launched, carrier or still pending, or None."""
    if not tool_use_id:
        return None

    def holds(rec):
        carrier = carrier_of(rec) or {}
        return (carrier.get('kind') == 'subagent' and carrier.get('id') == tool_use_id
                or (pending_of(rec) or {}).get('id') == tool_use_id)
    return _find(key, ('carrier', 'pending'), holds)


def for_worktree(key, path):
    """The mission whose worktree holds `path`, or None. A checkout nested in a worktree is not that worktree."""
    if not path or not isinstance(path, str):
        return None
    real = os.path.realpath(path)
    checkout = work_steps.checkout_of(real)
    top = checkout[0] if checkout else None

    def holds(rec):
        tree = rec.get('worktree')
        if not tree or not isinstance(tree, str):
            return False
        tree = os.path.realpath(tree)
        below = tree.rstrip(os.sep) + os.sep
        return (real == tree or real.startswith(below)) and (top is None or top == tree or not top.startswith(below))
    return _find(key, ('worktree',), holds)
