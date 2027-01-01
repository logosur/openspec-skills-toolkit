"""The role of a session in a supervised project (owner, questions, supervised, free)."""
import glob
import json
import os
import re
import time

from . import appindex, census, lock as lock_mod, settings, subprojects, util


def mailbox_alive(mailbox):
    """True when the mailbox id still has a non-archived app record."""
    if not mailbox:
        return False
    pattern = os.path.join(os.path.dirname(census.app_glob()), glob.escape(str(mailbox)) + '.json')
    return any(not rec.get('isArchived') for rec in census.read_json_files(pattern, live_only=True))


ASK_GATE_MAILBOX_TITLES = settings.QUESTIONS_TITLES  # config `questions_session_titles`
ASK_GATE_MAILBOX_CLOSED_DAYS = 7  # days a released lock's questions session may still ask (env ASK_GATE_MAILBOX_CLOSED_DAYS)
ASK_GATE_CLOSED_TAIL = 256 << 10  # bytes read from the end of each closed-history file


def ask_gate_mailbox_closed_days():
    try:
        value = float(os.environ.get('ASK_GATE_MAILBOX_CLOSED_DAYS', ''))
        if value > 0:
            return value
    except ValueError:
        pass
    return float(ASK_GATE_MAILBOX_CLOSED_DAYS)


def recent_closed_mailboxes():
    """Questions-session ids (`local_…`) of locks released within ASK_GATE_MAILBOX_CLOSED_DAYS. Never raises.

    A supervisor that released its lock (the developer ordered it, or the project ended) may leave a questions session
    that still has the final batch to present; this keeps recognising it for a while.
    Reads only the tail of each closed-history file whose mtime is inside the window; bad lines are skipped.
    """
    window = ask_gate_mailbox_closed_days() * 86400
    found = set()
    for path in sorted(glob.glob(os.path.join(util.home(), 'closed', '*.json'))):
        try:
            if time.time() - os.path.getmtime(path) > window:
                continue
            with open(path, 'rb') as fh:
                size = fh.seek(0, os.SEEK_END)
                fh.seek(max(0, size - ASK_GATE_CLOSED_TAIL))
                data = fh.read()
        except OSError:
            continue
        for line in data.splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if (isinstance(entry, dict) and isinstance(entry.get('mailbox'), str) and entry['mailbox']
                    and util.age_seconds(entry.get('time')) <= window):
                found.add(entry['mailbox'])
    return found


def hangs_from(record):
    """The local id of the session this app record hangs from in the app's sidebar, else None (top level).

    It hangs when `spawnedFrom.sessionId` is a non-empty string and `lineageDetached` is not True; a detached record
    keeps its old `spawnedFrom` and is top level. Never raises on a malformed record."""
    try:
        if not isinstance(record, dict) or record.get('lineageDetached') is True:
            return None
        spawned = record.get('spawnedFrom')
        parent = spawned.get('sessionId') if isinstance(spawned, dict) else None
        return parent if isinstance(parent, str) and parent else None
    except Exception:
        return None


def app_record_of_cli(cli_session_id):
    """The newest non-archived app record whose `cliSessionId` is `cli_session_id` (newest by `lastActivityAt`), else
    None. The candidates come from the record index (appindex), never from a scan of every record, and a file that is
    not valid JSON reads as no record. Never raises."""
    found = None
    try:
        if not isinstance(cli_session_id, str) or not cli_session_id:
            return None
        for hit in appindex.by_cli(cli_session_id, census.app_glob()):
            try:
                with open(hit['path']) as fh:
                    rec = json.load(fh)
            except (OSError, ValueError):
                continue
            if not isinstance(rec, dict) or rec.get('cliSessionId') != cli_session_id or rec.get('isArchived'):
                continue
            if found is None or (util.num(rec.get('lastActivityAt')) or 0) >= (util.num(found.get('lastActivityAt')) or 0):
                found = rec
    except Exception:
        return None
    return found


def _normalized(text):
    return ' '.join(util.fold_text(text).split())


def _project_match(title, project):
    name = _normalized(project)
    if not name:
        return None, ''
    folded = _normalized(title)
    found = re.search(r'(?<![a-z0-9])' + re.escape(name) + r'(?![a-z0-9])', folded)
    return (found, folded) if found else (None, folded)


def title_scope(title, project, labels):
    """Which scope a title names for `project`: 'main' for the bare project name, a declared subproject id for
    `<project> \u00b7 <label>` (the complete label, longest first), None when the title does not name the project.

    `labels` is {id: label}. Nothing is matched by prefix or substring: `demo \u00b7 App` is not `demo \u00b7 App and web`
    unless `App` is itself a declared label."""
    found, folded = _project_match(title, project)
    if found is None:
        return None
    rest = folded[found.end():].lstrip()
    if rest.startswith(settings.SCOPE_SEPARATOR.strip()):
        rest = rest[1:].lstrip()
        for scope_id, label in sorted((labels or {}).items(), key=lambda item: -len(_normalized(item[1]))):
            want = _normalized(label)
            if want and rest.startswith(want) and not re.match(r'[a-z0-9]', rest[len(want):len(want) + 1]):
                return scope_id
    return 'main'


def title_names_project(title, project, scope=None, labels=None):
    """True when `project` appears in `title` as a whole word, ignoring case and accents. With a `scope` ('main' or a
    declared id) and the repository's `labels`, only a title that names exactly that scope matches."""
    if scope is None:
        found, _ = _project_match(title, project)
        return found is not None
    return title_scope(title, project, labels) == scope


def title_in_lock_scope(title, owner):
    """False only when `title` names the lock's project under another scope than the lock's own. A title that does not
    name the project (no scope evidence) and a repository with no declared subprojects judge as before: True."""
    labels = subprojects.lock_labels(owner)
    if not labels:
        return True
    scope = title_scope(title, owner.get('project'), labels)
    return scope is None or scope == (owner.get('subproject') or 'main')


def title_names_lock_scope(title, owner):
    """True when `title` names the lock's project (and, in a repository with declared subprojects, its exact scope)."""
    labels = subprojects.lock_labels(owner)
    if not labels:
        return title_names_project(title, owner.get('project'))
    return title_scope(title, owner.get('project'), labels) == (owner.get('subproject') or 'main')


def mailbox_title_in_scope(title, cwd, session=None):
    """A questions-session title only counts inside the project it belongs to: the cwd is inside a
    supervised project (the lock that contains it, a stale one up to 24 h too) or the title names that project. With no
    cwd to judge, or no lock to scope against, the title is taken as before. Where the repository declares subprojects,
    the lock is the one of the session's own scope and the title must name that scope exactly."""
    if not cwd:
        return True
    scope = [lock for lock in lock_mod.all_lock_files() if lock_mod.lock_still_supervises(lock)]
    if not scope:
        return True
    selected = lock_mod.lock_containing(cwd, scope, session)
    if selected is not None:
        return title_in_lock_scope(title, selected)
    return any(title_names_lock_scope(title, lock) for lock in scope)


def is_mailbox_session(session, locks, cwd=None):
    """True when the session is the questions session: by app title (normalized: no accents, lower case) inside its
    project (`cwd`, see mailbox_title_in_scope), because a live supervisor lock records its local id, or because a lock
    released within ASK_GATE_MAILBOX_CLOSED_DAYS did."""
    local, titles = None, []
    for rec in census.read_json_files(os.path.join(census.cli_dir(), '*.json')):
        if rec.get('sessionId') == session:
            local = rec.get('hostSessionId') or local
            titles.append(rec.get('name'))
    if local is None or not any(titles):
        # never a scan of every app record (thousands of files): the session's own record by its local id, else the
        # index of the records (appindex), which reads a file only when it changed
        rec = appindex.by_local(local, census.app_glob()) if local else None
        if rec is None or rec.get('cli') != session:
            found = appindex.by_cli(session, census.app_glob())
            rec = found[0] if found else None
        if rec is not None:
            local = rec.get('local') or local
            titles += [rec.get('title'), rec.get('name')]
    for title in titles:
        if isinstance(title, str) and any(util.fold_text(m) in util.fold_text(title) for m in ASK_GATE_MAILBOX_TITLES) \
                and mailbox_title_in_scope(title, cwd, session):
            return True
    if not local:
        return False
    return any(owner.get('mailbox') == local for owner in locks.values()) or local in recent_closed_mailboxes()


def registered_mailbox_lock(session, locks):
    """The lock that registered this session as its questions session, else None. Looked up only where locks carry a
    scope: there the registered id, not the cwd, says whose questions session it is (scopes share a directory)."""
    if not any('subproject' in lock for lock in locks.values()):
        return None
    aliases = census.session_aliases(session)
    from . import kinds   # lazily: kinds asks this module about titles
    return next((lock for lock in locks.values() if kinds.recorded(lock, kinds.QUESTIONS) & set(aliases)), None)


# One hook run asks for the same session's role from several checks (Stop: the question check and the language check).
# `hook_decide` sets this to a dict for the length of one run, so the lock files and records are read once; outside a
# run it is None and nothing is cached (a long-lived caller sees every change).
MEMO = None


def session_role(session, cwd):
    """(role, lock) of a CLI session, once per hook run (see MEMO); see _session_role."""
    if MEMO is None:
        return _session_role(session, cwd)
    key = (session, cwd)
    if key not in MEMO:
        MEMO[key] = _session_role(session, cwd)
    return MEMO[key]


def _session_role(session, cwd):
    """(role, lock) of a CLI session in the project of `cwd`, judged by supervisor locks (live, or stale <= 24 h old).

    'owner': holds a live lock. 'mailbox': the questions session (title, recorded in a live lock, or in a recently released one). 'supervised':
    any other session of a project whose lock is live. 'free': nobody supervises the project. `lock` is the project's
    lock (or the session's own), else None. A stale lock still supervises up to STALE_LOCK_SUPERVISED_S after its heartbeat
    (owner: free, as before). Never raises on a bad directory.
    """
    every = lock_mod.read_locks()
    live = {sid: lock for sid, lock in every.items() if not lock_mod.is_stale(lock)}
    # A stale lock that was never released (its supervisor died or went quiet) still supervises the project
    # for the ask gate for STALE_LOCK_SUPERVISED_S after its last heartbeat; only the owner and who may take the lock
    # keep the old rule (stale = no lock).
    recent = {sid: lock for sid, lock in every.items() if lock_mod.lock_still_supervises(lock)}
    project_lock = lock_mod.lock_containing(cwd, [lock for lock in lock_mod.all_lock_files() if lock_mod.lock_still_supervises(lock)],
                                            session)
    own = census.local_owner_of(session, live) if live else None
    if own is not None:
        return 'owner', live[own]
    if recent and census.local_owner_of(session, recent) is not None:
        return 'free', None
    if is_mailbox_session(session, recent, cwd):
        return 'mailbox', registered_mailbox_lock(session, recent) or project_lock
    return ('supervised', project_lock) if project_lock is not None else ('free', None)
