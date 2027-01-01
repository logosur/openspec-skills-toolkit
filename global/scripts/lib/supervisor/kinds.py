"""What a session is, in one place (supervision-hierarchy, H3, H18, I16).

`closing`, `session_roles` and `usage_role` ask here how a session is recognised, and `role` puts it together. A role that
a lock states is read from the lock, with what the locks and the released locks say was replaced; then comes the mission
the session carries; then the titles, for a helper nobody registered; then its role record. What cannot be read is not
known, never «none» and never «gone».

`carriers.who` judges a call and `role` describes a session. They agree when both take the root from `root_lock` and the
mission from `missions.for_session`: `Role.mission` keeps it whatever the name is.

`key` is the key of the repository, never the scoped one of a subproject.
"""
import glob
import json
import os
from collections import namedtuple
from datetime import datetime

from . import settings, util

ROOT, FEATURE, SUPPORT, ANSWER = 'root', 'feature', 'support', 'answer'
QUESTIONS, CLOSING, REPORTS, USAGE = 'questions', 'closing', 'reports', 'usage'
REPLACED, NONE, UNKNOWN = 'replaced', 'none', 'unknown'
FIELDS = {QUESTIONS: 'mailbox', CLOSING: 'closer', REPORTS: 'reports'}     # the helper roles, as a lock records them
INDEX_BUDGET_S = 5.0        # to find the app record of a CLI id among thousands

Role = namedtuple('Role', 'name owner mission finish deadline', defaults=(None, None, None, None))


def ids_of(row):
    return {one for one in (row.get('id'), row.get('cli')) if isinstance(one, str) and one}


# ------------------------------------------------------------------------------------------- how one is recognised

def recorded(lock, role):
    """The ids a lock records for a helper role: the current one and, for reports, the earlier ones."""
    if role == REPORTS:
        return set(util.reports_ids(lock))
    sid = (lock or {}).get(FIELDS[role])
    return {sid} if isinstance(sid, str) and sid else set()


def former(row, lock):
    """An earlier reports session of the lock."""
    previous = (lock or {}).get('reports_previous')
    return isinstance(previous, list) and bool(ids_of(row) & {i for i in previous if isinstance(i, str)})


def titled(row, lock, role):
    """True when the title is the one of a helper of that role in the lock's scope."""
    from . import session_roles
    title = row.get('title') or ''
    if role == REPORTS:
        from . import titles   # lazily: titles imports modules that import this one
        return titles.is_reports_title(title, lock or {})
    folded = util.fold_text(title)
    if role == QUESTIONS:
        named = any(util.fold_text(m) in folded for m in settings.QUESTIONS_TITLES)
    else:
        named = any(m in folded for m in settings.CLOSER_TITLES)
    return named and session_roles.title_in_lock_scope(title, lock or {})


def reads_as(row, lock, role):
    """True when the row is that helper of the lock: by the ids the lock records, or by its title."""
    return bool(recorded(lock, role) & ids_of(row)) or titled(row, lock, role)


def root_lock(ids, key, locks):
    """The `main` lock of the repository `key` among `locks` that one of these ids holds, or None. H1 gives the root to
    no other: the owner of the lock of a scope supervises a mission."""
    from . import work_role     # lazily, and not `lock`: a hook asks this before every tool
    return next((lock for lock in locks if lock.get('session_id') in ids and lock.get('subproject') in (None, '', 'main')
                 and work_role.repository_key(lock) == key), None)


# --------------------------------------------------------------------------------------------------------- the role

def role(row, key):
    """The Role of the session of a census row (`id`, `cli`, `title`, `cwd`) in the project of the repository `key`."""
    from . import usage_role
    row = _with_app_id(row)
    ids, locks = ids_of(row), _locks(key)
    if root_lock(ids, key, locks):
        return Role(ROOT)
    mission = _mission(row, key)
    if usage_role.is_usage_row(row):
        name, owner = USAGE, None
    else:
        name, owner = _stated(row, ids, key, locks)
    if name is None:
        if mission == UNKNOWN:
            return Role(UNKNOWN, mission=UNKNOWN)
        if mission:
            name, owner = mission['kind'], mission['owner']
        else:
            name, owner = _unstated(row, ids, locks)
    if mission == UNKNOWN:
        return Role(name, owner, UNKNOWN)
    if not mission:
        return Role(name, owner)
    return Role(name, owner, mission['id'], mission['finish'], _deadline(mission, row.get('cwd')))


def _with_app_id(row):
    """The row as the census gives it, app id first, for a caller that only has the CLI id."""
    from . import census
    known = ids_of(row)
    if any(one.startswith('local_') for one in known):
        return row
    app = next((one for cli in known for one in census.session_aliases(cli) if one.startswith('local_')), None)
    return dict(row, id=app, cli=row.get('cli') or row.get('id')) if app else row


def _locks(key):
    """Every lock of the repository, live or stale, the one of `main` first."""
    from . import lock as lock_mod
    found = [lock for lock in lock_mod.all_lock_files() if lock_mod.base_key_of(lock) == key]
    return sorted(found, key=lambda lock: bool(lock.get('subproject')))


def _released(key):
    """{lock key: the entries of its releases} for the repository."""
    folder = os.path.join(util.home(), 'closed')
    paths = (glob.glob(os.path.join(folder, glob.escape(key) + '.json'))
             + glob.glob(os.path.join(folder, glob.escape(key) + '--*.json')))
    return {os.path.basename(path)[:-len('.json')]: util.tail_json_lines(path) for path in paths}


def _mission(row, key):
    """The mission the session carries, None, or UNKNOWN when a record that cannot be read may be it."""
    from . import missions
    try:
        for one in (row.get('id'), row.get('cli')):
            found = missions.for_session(key, one)
            if found:
                return found
    except missions.MissionError as exc:
        util.hook_log('hook-errors.log', f'the role is not known, {key}: {exc.text}')
        return UNKNOWN
    return None


def _stated(row, ids, key, locks):
    """(name, owner) of what a lock, held or released, says of the session, else (None, None)."""
    if any(lock.get('session_id') in ids for lock in locks):
        return FEATURE, ROOT                    # the lock of a scope: its supervisor
    for lock in locks:
        for name, field in FIELDS.items():
            if lock.get(field) in ids:
                return name, lock.get('session_id')
    for lock in locks:
        if (lock.get('reclaimed_from') or {}).get('session_id') in ids or former(row, lock):
            return REPLACED, lock.get('session_id')
    released, held = _released(key), {lock.get('key'): lock for lock in locks}
    for lock_key, entries in released.items():
        lock = held.get(lock_key)
        for entry in entries:
            if lock and (entry.get('session') in ids or lock.get('mailbox') and entry.get('mailbox') in ids):
                return REPLACED, lock.get('session_id')
            if not lock and entry.get('mailbox') in ids:
                return QUESTIONS, ROOT
    return None, None


def _unstated(row, ids, locks):
    """(name, owner) for a session that no lock states and that carries no mission: a helper by its title, else what its
    role record says."""
    from . import work_role
    for name in (QUESTIONS, CLOSING):
        for lock in locks:
            current = lock.get(FIELDS[name])
            if current and titled(row, lock, name) and _newer(current, _app_records(ids)[0]):
                return REPLACED, lock.get('session_id')
    for name in FIELDS:
        for lock in locks:
            if titled(row, lock, name):
                return name, lock.get('session_id')
    declared = (work_role.read(*(one for one in (row.get('id'), row.get('cli')) if one)) or {}).get('role')
    return (declared, ROOT) if declared in (FEATURE, SUPPORT) else (NONE, None)


def _deadline(mission, cwd):
    """The hour of the order it was given, else the one by which it owes progress."""
    if mission.get('state') != 'open':
        return None
    until = (mission.get('order') or {}).get('until')
    if until:
        return until
    since = util.parse_ts((mission.get('progress') or {}).get('at'))
    if since is None:
        return None
    due = since + settings.progress_min(mission.get('kind'), cwd) * 60
    return datetime.fromtimestamp(due).astimezone().isoformat(timespec='seconds')


# ------------------------------------------------------------------------------------------------------------- gone

def gone(session_id, key):
    """True when this session can answer no more: archived, absent, or replaced as questions session. False when it can,
    None when that cannot be read. By its app id or its CLI id (I16)."""
    if not isinstance(session_id, str) or not session_id:
        return None
    from . import census
    ids = set(census.session_aliases(session_id))
    records, doubt = _app_records(ids)
    if records:
        if all(rec.get('isArchived') for rec in records):     # the app syncs copies: one that is open keeps it open
            return None if doubt else True
        return _replaced_questions(records, ids, key)
    alive, unread = _process(ids)
    if alive:
        return False
    if doubt or unread:
        return None
    if not _app_folders() and (any(one.startswith('local_') for one in ids) or not os.path.isdir(census.cli_dir())):
        return None
    return True


def _app_folders():
    from . import census
    return glob.glob(os.path.dirname(census.app_glob()))


def _app_records(ids):
    """(the app records that name one of these ids, True when one that may could not be read)."""
    from . import appindex, census
    base, paths, doubt = os.path.dirname(census.app_glob()), set(), False
    for folder in _app_folders():
        try:
            os.scandir(folder).close()
        except OSError:
            doubt = True
    for one in ids:
        if one.startswith('local_'):
            paths.update(glob.glob(os.path.join(base, glob.escape(one) + '.json')))
        else:
            appindex.by_cli(one, census.app_glob(), budget=INDEX_BUDGET_S)    # indexes, so that few are left to open
            paths.update(appindex.may_carry(one, census.app_glob()))
    records = []
    for path in sorted(paths):
        try:
            with open(path, encoding='utf-8') as fh:
                rec = json.load(fh)
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            doubt = True
            continue
        if not isinstance(rec, dict):
            doubt = True
        elif rec.get('sessionId') in ids or rec.get('cliSessionId') in ids:
            records.append(rec)
    return records, doubt


def _process(ids):
    """(True when a live process is one of these ids, True when a process record could not be read)."""
    from . import census
    folder, alive, unread = census.cli_dir(), False, False
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        return False, False
    except OSError:
        return False, True
    for name in names:
        if not name.endswith('.json'):
            continue
        try:
            with open(os.path.join(folder, name), encoding='utf-8') as fh:
                rec = json.load(fh)
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            unread = True
            continue
        if isinstance(rec, dict) and {rec.get('sessionId'), rec.get('hostSessionId')} & ids:
            alive = alive or census.process_alive(rec)
    return alive, unread


def _newer(current, records):
    """True when the session `current` was opened after the one of `records`, False when not or it is not there, None
    when it cannot be told."""
    found, doubt = _app_records({current})
    if not found:
        return None if doubt else False
    mine = [util.num(rec.get('createdAt')) for rec in records]
    theirs = [util.num(rec.get('createdAt')) for rec in found]
    if not mine or None in mine or None in theirs:
        return None
    return max(theirs) > min(mine)


def _replaced_questions(records, ids, key):
    """True when the project has registered another questions session in the place of this one."""
    locks = _locks(key)
    if any(lock.get('mailbox') in ids for lock in locks):
        return False
    released = _released(key)
    newest = max(records, key=lambda rec: util.num(rec.get('lastActivityAt')) or 0)
    row = {'id': newest.get('sessionId'), 'cli': newest.get('cliSessionId'), 'title': newest.get('title')}
    answer = False
    for lock in locks:
        current = lock.get('mailbox')
        if not current:
            continue
        if any(entry.get('mailbox') in ids for entry in released.get(lock.get('key'), ())):
            return True
        if titled(row, lock, QUESTIONS):
            newer = _newer(current, records)
            if newer:
                return True
            if newer is None:
                answer = None
    return answer
