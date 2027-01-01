"""Session titles: the name each session of a supervision should carry, and the Remote Control copies that follow it.

A supervisor, its questions session and its closing session have a title fixed by the config piece `supervision`
(`supervisor_session_title`, `questions_session_title`, `closer_session_title`). This module compares them with the
titles of the app's session records and says which session has to be renamed (`RENAME …`): a script never edits the
app's records, only a session with the app tool `set_session_title` can. Every other child the supervisor opened gets
the worker title (`worker_session_title`, role `child`). It also says which helper sits in the wrong place of the
app's sidebar: the closing session that is not a child of the supervisor (`ADOPT …`) and the questions session that
hangs from any session (`DETACH …`), whose dialogs would show in its parent's window.

Nothing here depends on a supervisor obeying a printed line. Every scan (`titles`, the watchdog, `beat`) keeps a
registry of the pending renames (`titles-pending.json`); the supervisor's Stop hook blocks the end of its turn while one
of its own is pending (at most STOP_BLOCKS_MAX times per session and title), and the app's scheduled task, which has
the app tools and reaches paused projects and sessions with no process, applies `titles --json` and reports the
refusals back with `titles --declined <id>`.

A Remote Control copy of a local session (an environment of kind `bridge` in the cloud listing) keeps the title it had
when Remote Control was switched on; it does not follow a later rename. `sync` renames each active copy through the
sessions API (the newest copy gets the local title, older copies of the same session the local title plus
`remote_previous_suffix`), and rewrites the title of a lock that carries another one. The run over every session then archives
the old copies that are proven old (`remote_entries`).
"""
import contextlib
import fcntl
import glob
import json
import os
import re
import sys
import time

from . import census, cloud, lock as lock_mod, providers, remote_entries, session_roles, settings, subprojects, util
from helper_policy import CONFIG_KEYS as OPTIONAL_HELPERS, REPORTS, active_of, enabled as helper_on   # scripts/lib: settings puts it on the path


UNAVAILABLE_HTTP = (403, 404)   # a copy of another account's session, or one that is gone: skipped quietly

# the lock field that names the session, the role word in the output and the title that role gets
ROLES = (
    ('session_id', 'supervisor', settings.supervisor_title),
    ('mailbox', 'questions', settings.questions_title),
    ('closer', 'closer', settings.closer_title),
    ('reports', 'reports', settings.reports_title),
)
PREVIOUS_REPORTS_ROLE = 'reports-previous'   # the earlier reports sessions of a lock (`reports_previous`), titled with a suffix
CHILD_ROLE = 'child'            # any other session the supervisor opened: `worker_session_title`
MISSION_ROLE = 'mission'        # the session that carries a mission: project, role of the mission and what it is about
MISSION_WORDS = {'feature': 'funcionalidad', 'support': 'apoyo', 'answer': 'consulta'}
MISSION_NAME_MAX = 60
PENDING_STUCK_S = 45 * 60       # a rename pending this long means no actor is applying it: `titles` exits 1
DECLINED_WAIT_S = 24 * 3600     # after the app refused a rename, the scheduled task leaves it alone this long
STOP_BLOCKS_MAX = 2             # Stop blocks per (session, expected title): then the scheduled task alone retries
NO_TITLES_ENV = 'SUPERVISOR_SELFTEST_NO_TITLES'   # the self-test switches the Stop gate off, as with the report gate
STUCK_EXIT = 1


def app_records(ids=None):
    """{local id: record}: the newest non-archived app record of each session (there may be one copy per account).
    `ids` limits the read to those sessions' files."""
    if ids is None:
        patterns = [census.app_glob()]
    else:
        base = os.path.dirname(census.app_glob())
        patterns = [os.path.join(base, glob.escape(str(i)) + '.json') for i in ids]
    found = {}
    for pattern in patterns:
        for rec in census.read_json_files(pattern, live_only=True):
            sid = rec.get('sessionId')
            if not sid or rec.get('isArchived'):
                continue
            if sid not in found or (util.num(rec.get('lastActivityAt')) or 0) >= (util.num(found[sid].get('lastActivityAt')) or 0):
                found[sid] = rec
    return found


def expected_titles(lock):
    """[(role, local id, expected title)] for the sessions a lock names; empty when it does not name its project.
    A leftover helper (its role is off for this lock) is not one: it is archived, never renamed nor adopted."""
    project = lock.get('project')
    if not project:
        return []
    label = subprojects.lock_label(lock)
    found = [(role, lock[field], title(project, label)) for field, role, title in ROLES
             if isinstance(lock.get(field), str) and lock.get(field)
             and (field != 'reports' or settings.REPORTS_ON)
             and (field not in OPTIONAL_HELPERS or active_of(lock, field))]
    if settings.REPORTS_ON and helper_on(lock, REPORTS) and isinstance(lock.get('reports_previous'), list):
        old = settings.reports_title(project, label) + settings.REPORTS['previous_suffix']
        found += [(PREVIOUS_REPORTS_ROLE, sid, old) for sid in lock['reports_previous'] if isinstance(sid, str) and sid]
    return found


def same_title(a, b):
    return ' '.join(str(a or '').split()) == ' '.join(str(b or '').split())


def rename_lines(lock, records=None):
    """`RENAME <local id> <role> «current» -> «expected»` for each session of the lock whose local title differs.
    A session with no live app record is not listed (nothing to rename)."""
    if records is None:
        records = app_records([sid for _, sid, _ in expected_titles(lock)])
    return [rename_line(r) for r in role_renames(lock, records)]


def adopt_lines(lock, records=None):
    """`ADOPT <local id> closer (abierta por <parent id or ->)` when the lock's closing session is not a child of the lock
    owner in the app's sidebar: its record says another session opened it (`spawnedFrom.sessionId`), or it was moved to
    the top level (`lineageDetached`). No record, or a record that says neither, prints nothing. The questions session
    is not adopted: its right place is the top level (see detach_lines). Cosmetic: the role keeps working through the
    lock."""
    owner = lock.get('session_id')
    wanted = [(role, sid) for role, sid, _ in expected_titles(lock) if role == 'closer']
    if records is None:
        records = app_records([sid for _, sid in wanted])
    lines = []
    for role, sid in wanted:
        rec = records.get(sid)
        if rec is None:
            continue
        spawned = rec.get('spawnedFrom')
        parent = spawned.get('sessionId') if isinstance(spawned, dict) else None
        parent = parent if isinstance(parent, str) and parent else None
        if rec.get('lineageDetached') is True or (parent is not None and parent != owner):
            lines.append(f'ADOPT {sid} {role} (abierta por {parent or "-"})')
    return lines


def detach_lines(lock, records=None):
    """`DETACH <local id> questions (cuelga de <parent id>)` when the lock's questions session hangs from any session in
    the app's sidebar, the lock owner included (session_roles.hangs_from); the same for the reports session (`DETACH <id>
    reports (…)`). A session that hangs shows its dialogs and turns in its parent's window, so it belongs at the top
    level. No record, or a top-level record, prints nothing."""
    wanted = [(role, sid) for role, sid, _ in expected_titles(lock) if role in ('questions', 'reports')]
    if records is None:
        records = app_records([sid for _, sid in wanted])
    lines = []
    for role, sid in wanted:
        parent = session_roles.hangs_from(records.get(sid))
        if parent is not None:
            lines.append(f'DETACH {sid} {role} (cuelga de {parent})')
    return lines


# ---------------------------------------------------------------- children of a supervisor

def opener_of(record):
    """The local id of the session that opened this app record (`spawnedFrom.sessionId`, else `parentSessionId`), or
    None. Unlike session_roles.hangs_from, a child moved to the top level (`lineageDetached`) still has its opener: it
    is still a session of the supervision."""
    if not isinstance(record, dict):
        return None
    spawned = record.get('spawnedFrom')
    parent = spawned.get('sessionId') if isinstance(spawned, dict) else None
    if not (isinstance(parent, str) and parent):
        parent = record.get('parentSessionId')
    return parent if isinstance(parent, str) and parent else None


def named_sessions(locks=None):
    """Every local id with a fixed role of its own: the supervisor, questions and closing session of any lock (a
    subproject's supervisor is a child of the main one) and the usage role holder. None of them is a `child`."""
    locks = lock_mod.all_lock_files() if locks is None else locks
    named = {lock.get(field) for lock in locks for field, _, _ in ROLES if isinstance(lock.get(field), str)}
    named |= {sid for lock in locks for sid in util.reports_ids(lock)}
    try:
        from . import usage_role   # lazily, and never fatal: the usage module is optional
        named |= usage_role.ids()
    except Exception:
        pass
    return {sid for sid in named if sid}


def _norm(text):
    return ' '.join(util.fold_text(str(text or '')).split())


def fits_worker_title(title, project, label=None):
    """True when `title` already follows the worker template of the project (case, accents and spaces folded)."""
    head, tail = settings.worker_title(project, '\0', label).split('\0', 1)
    text, head, tail = _norm(title), _norm(head), _norm(tail)
    if not text.startswith(head) or not text.endswith(tail):
        return False
    return bool(text[len(head):len(text) - len(tail) if tail else None].strip())


def _fixed_role_title(title, project, label):
    """True for a title that is exactly the supervisor, questions or closing title of the project (its main scope or the
    lock's subproject): such a session is never renamed as a child. Only the whole title counts, so a child called
    «Preguntas del formulario» or «Cierre del sprint» still gets the worker title."""
    text = _norm(title)
    return any(text == _norm(make(project, scope)) for make in (settings.supervisor_title, settings.questions_title,
                                                                 settings.closer_title, settings.reports_title)
               for scope in {None, label})


def child_task(title, project, label=None):
    """What a child does, from its current title: the title without a leading project name (the scoped one first,
    `<project> · <label>` in a subproject, then the bare project) and its separator, so the project is never named
    twice. A bare space counts as a separator; a hyphen only with spaces around it (`demo-app` is not `demo`)."""
    title = ' '.join(str(title or '').split())
    for name in [settings.scoped_project(project, label)] * (label is not None) + [str(project)]:
        found = re.match(re.escape(name) + r'(?:\s*[:\u00b7|/\u2013\u2014]\s*|\s+-\s+|\s+)(.+)$', title, re.I)
        if found:
            return found.group(1).strip()
    return title


def is_reports_title(title, lock):
    """True when `title` is the lock's reports-session title: the configured one (`reports_title`), alone or as the child
    rename of this module would have left it (`worker_session_title` around it, the same `worker_title` and `child_task`
    rule), case, accents and spaces folded. The one recogniser of the reports session by title: adoption
    (`reports.candidates`), the child rename and the census of helpers (`closing.is_reports_row`) all call it."""
    lock = lock or {}
    project = lock.get('project') or lock.get('key')
    text = _norm(title)
    if not project or not text:
        return False
    label = subprojects.lock_label(lock)
    want = settings.reports_title(project, label)
    return text in (_norm(want), _norm(settings.worker_title(project, child_task(want, project, label), label)))


def child_rename(lock, sid, rec, named):
    """(current, expected) when the app record `rec` is a child of the lock's supervisor that must carry the worker
    title, else None. Left alone: a session with a fixed role (`named`), one the supervisor did not open, an archived
    one, one of a scheduled task, one the developer titled himself (`titleSource` user), one with no title to say what
    it does, and one whose title already fits the template or names a fixed role."""
    owner, project = lock.get('session_id'), lock.get('project')
    if not owner or not project or not isinstance(rec, dict) or sid in named or opener_of(rec) != owner:
        return None
    if rec.get('isArchived') or rec.get('scheduledTaskId') or rec.get('titleSource') == 'user':
        return None
    current = ' '.join(str(rec.get('title') or '').split())
    label = subprojects.lock_label(lock)
    if not current or util.title_refusal(current) or fits_worker_title(current, project, label) \
            or _fixed_role_title(current, project, label) or (settings.REPORTS_ON and is_reports_title(current, lock)):
        return None
    return current, settings.worker_title(project, child_task(current, project, label), label)


# ---------------------------------------------------------------- the sessions that carry a mission (H3)

def mission_titles(lock):
    """{local id: title} of the carriers of the unfinished missions of the project; empty when it has no missions or
    they cannot be read. The main lock renames them; no lock renames one of them as a child."""
    project = lock.get('project')
    if not project:
        return {}
    from . import missions
    try:
        records = missions.all(lock_mod.base_key_of(lock))
    except missions.MissionError:
        return {}
    found = {}
    for rec in records:
        carrier, word = missions.carrier_of(rec) or {}, MISSION_WORDS.get(rec.get('kind'))
        name = util.clip(' '.join(str(rec.get('goal') or rec.get('slug') or '').split()), MISSION_NAME_MAX)
        if rec.get('state') not in (missions.OPEN, missions.PARKED) or carrier.get('kind') != 'session' or not word \
                or not name:
            continue
        scope = rec.get('scope')
        found[carrier['id']] = settings.worker_title(project, f'{word} · {name}', scope if scope != 'main' else None)
    return found


def mission_renames(lock, records, wanted, named):
    """[rename dict] for the carriers in `wanted` whose title differs. A session with a fixed role keeps that title, and
    one the developer titled keeps his."""
    out = []
    if lock.get('subproject'):
        return out
    for sid, title in sorted(wanted.items()):
        rec = records.get(sid)
        if rec is None or sid in named or rec.get('titleSource') == 'user' or util.title_refusal(title) \
                or same_title(rec.get('title'), title):
            continue
        out.append(rename_entry(lock, sid, MISSION_ROLE, rec.get('title') or '', title))
    return out


def role_renames(lock, records):
    """[rename dict] for the supervisor, questions and closing session of a lock whose title differs."""
    out = []
    key, project = lock.get('key'), lock.get('project')
    for role, sid, want in expected_titles(lock):
        rec = records.get(sid)
        if rec is not None and rec.get('titleSource') != 'user' and not same_title(rec.get('title'), want):
            out.append(rename_entry(lock, sid, role, rec.get('title') or '', want))
    return out


def child_renames(lock, records, named):
    """[rename dict] for the children of the lock's supervisor among `records`."""
    out = []
    for sid in sorted(records):
        found = child_rename(lock, sid, records[sid], named)
        if found:
            out.append(rename_entry(lock, sid, CHILD_ROLE, *found))
    return out


def rename_entry(lock, sid, role, current, title):
    return {'session_id': sid, 'role': role, 'project': settings.scoped_project(lock.get('project'), subprojects.lock_label(lock)),
            'current': current, 'title': title, 'lock': lock.get('key')}


def rename_line(entry):
    return f'RENAME {entry["session_id"]} {entry["role"]} «{entry["current"]}» -> «{entry["title"]}»'


# ---------------------------------------------------------------- registry of pending renames

def registry_path():
    return os.path.join(util.home(), 'titles-pending.json')


@contextlib.contextmanager
def registry_locked():
    """The registry under its own flock, for the whole read-modify-write; yields the data to change in place."""
    os.makedirs(util.home(), exist_ok=True)
    with open(registry_path() + '.lock', 'a') as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            data = registry_load()
            before = json.dumps(data, sort_keys=True)
            yield data
            if json.dumps(data, sort_keys=True) != before:
                util.write_json_atomic(registry_path(), data)
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def registry_load():
    data = util.read_json(registry_path(), {})
    data = data if isinstance(data, dict) else {}
    for part in ('pending', 'declined', 'blocks'):
        if not isinstance(data.get(part), dict):
            data[part] = {}
    return data


def _prune_declined(data, now):
    for sid, mark in list(data['declined'].items()):
        if not isinstance(mark, dict) or now - (util.num(mark.get('at')) or 0) >= DECLINED_WAIT_S:
            del data['declined'][sid]


def record_unreadable(sid):
    """True when the app keeps a record file for `sid` but none of its copies can be read now (a file the app is still
    writing): the scan did not see the session, which is not the same as the session being renamed, archived or gone.
    False when there is no file (gone), when a copy is archived, or when a copy reads."""
    base = os.path.dirname(census.app_glob())
    paths = glob.glob(os.path.join(base, glob.escape(str(sid)) + '.json'))
    if not paths:
        return False
    for path in paths:
        if census.archived_in_head(path) is True:
            return False
        try:
            with open(path) as fh:
                if isinstance(json.load(fh), dict):
                    return False
        except (OSError, ValueError):
            continue
    return True


def registry_merge(renames, prunable, now=None):
    """Record `renames` as pending (the first time each (session, title) was seen is kept) and drop every pending entry,
    and its Stop block count, that `prunable(sid, entry)` says this scan covered and no longer lists: it was resolved.
    An entry whose app record cannot be read right now (record_unreadable) keeps its entry and its count: otherwise a
    half-written record would reset the Stop gate's budget. Returns the pending entries after the merge."""
    now = time.time() if now is None else now
    listed = {r['session_id']: r for r in renames}
    current = registry_load()
    unreadable = {sid for sid in set(current['pending']) | set(current['blocks'])
                  if sid not in listed and record_unreadable(sid)}
    with registry_locked() as data:
        pending = data['pending']
        for sid, entry in list(pending.items()):
            if sid not in listed and sid not in unreadable and (not isinstance(entry, dict) or prunable(sid, entry)):
                del pending[sid]
        for sid, r in listed.items():
            old = pending.get(sid)
            first = util.num(old.get('first_seen')) if isinstance(old, dict) and old.get('title') == r['title'] else None
            pending[sid] = {k: r[k] for k in ('lock', 'role', 'project', 'current', 'title')}
            pending[sid]['first_seen'] = first if first is not None else now
        for sid, block in list(data['blocks'].items()):
            if sid not in pending and (not isinstance(block, dict) or prunable(sid, block)):
                del data['blocks'][sid]
        _prune_declined(data, now)
        return {sid: dict(entry) for sid, entry in pending.items()}


def declined_until(data, sid, now=None):
    """The epoch until which the scheduled task leaves `sid` alone after a refusal, or None."""
    now = time.time() if now is None else now
    mark = data['declined'].get(sid)
    at = util.num(mark.get('at')) if isinstance(mark, dict) else None
    return at + DECLINED_WAIT_S if at is not None and now - at < DECLINED_WAIT_S else None


def record_declined(sid, now=None):
    """`titles --declined <id>`: the app refused to rename `sid`; the task waits DECLINED_WAIT_S. The pending entry and
    the supervisor's Stop gate stay."""
    now = time.time() if now is None else now
    with registry_locked() as data:
        _prune_declined(data, now)
        entry = data['pending'].get(sid)
        data['declined'][sid] = {'at': now, 'title': entry.get('title', '') if isinstance(entry, dict) else ''}
        return data['declined'][sid]


# ---------------------------------------------------------------- one lock: beat and the Stop gate (no full scan)

def lock_renames(lock):
    """The renames of one lock without reading every app record: its three roles, and the children the registry already
    knows of (found by a full scan: `titles` or the watchdog), each checked again on its own record. Records the result
    in the registry for this lock's roles and known children."""
    key = lock.get('key')
    data = registry_load()
    known = [sid for sid, e in data['pending'].items() if isinstance(e, dict) and e.get('lock') == key
             and e.get('role') == CHILD_ROLE]
    roles = [sid for _, sid, _ in expected_titles(lock)]
    carriers = mission_titles(lock)
    records = app_records(roles + known + list(carriers))
    named = named_sessions()
    renames = role_renames(lock, records) + mission_renames(lock, records, carriers, named)
    for sid in known:
        found = child_rename(lock, sid, records.get(sid), named | set(carriers))
        if found:
            renames.append(rename_entry(lock, sid, CHILD_ROLE, *found))
    checked = set(roles) | set(known) | set(carriers)
    registry_merge(renames, lambda sid, e: e.get('lock') == key and sid in checked)
    return renames


def beat_lines(lock):
    """What `beat` shows its owner: the RENAME lines of its roles and known children, then ADOPT and DETACH."""
    renames = lock_renames(lock)
    records = app_records([sid for _, sid, _ in expected_titles(lock)])
    return [rename_line(r) for r in renames] + adopt_lines(lock, records) + detach_lines(lock, records)


ROLE_WORDS = {'supervisor': 'tu propia sesión (session_id "self")', 'questions': 'la sesión de preguntas',
              'closer': 'la sesión de cierre', 'reports': 'la sesión de informes',
              PREVIOUS_REPORTS_ROLE: 'una sesión de informes anterior', CHILD_ROLE: 'una sesión hija'}


def stop_block(owner, local):
    """Stop-hook reason for a supervisor with a pending rename of its own lock, or ''. Only renames a full scan or a beat
    already registered count (the hook never reads every app record), each checked again on its record. Each
    (session, expected title) blocks at most STOP_BLOCKS_MAX times; after that the scheduled task alone retries, so an
    app that refuses never loops the supervisor. Never raises."""
    try:
        if not settings.TITLES_SYNC or os.environ.get(NO_TITLES_ENV):
            return ''
        key = owner.get('key')
        known = {sid for sid, e in registry_load()['pending'].items() if isinstance(e, dict) and e.get('lock') == key}
        if not known:
            return ''
        live = [r for r in lock_renames(owner) if r['session_id'] in known]
        shown = []
        with registry_locked() as data:
            for r in live:
                block = data['blocks'].get(r['session_id'])
                count = block.get('count', 0) if isinstance(block, dict) and block.get('title') == r['title'] else 0
                if count >= STOP_BLOCKS_MAX:
                    continue
                data['blocks'][r['session_id']] = {'title': r['title'], 'count': count + 1, 'lock': key}
                shown.append(r)
        if not shown:
            return ''
        rows = '\n'.join(f'- {ROLE_WORDS.get(r["role"], r["role"])}, id {r["session_id"]}: «{r["title"]}» (ahora se llama '
                         f'«{r["current"]}»)' for r in shown)
        return (f'Antes de terminar el turno, renombra estas sesiones de la supervisión de {owner.get("project")} con la '
                f'herramienta de la app set_session_title (mcp__ccd_session_mgmt__set_session_title), con el título exacto:\n'
                f'{rows}\n'
                f'Un script no puede cambiar el nombre de una sesión: solo esa herramienta. Si la app se niega, ejecuta '
                f'~/.claude/scripts/supervisor-lock titles --declined <id> y sigue con tu trabajo; la tarea programada '
                f'reanimar-supervisoras lo volverá a intentar. Este aviso sale como mucho {STOP_BLOCKS_MAX} veces por '
                f'sesión y título.')
    except Exception:
        util.hook_log('hook-errors.log', 'titles.stop_block failed: ' + repr(sys.exc_info()[1])[:300])
        return ''


def hint_lines(lock, records=None):
    """The RENAME, ADOPT and DETACH lines of a lock (what `beat` shows its owner)."""
    if records is None:
        records = app_records([sid for _, sid, _ in expected_titles(lock)])
    return rename_lines(lock, records) + adopt_lines(lock, records) + detach_lines(lock, records)


def lock_title(lock):
    """The title a lock itself should carry: the supervisor title of its project or of its subproject's label."""
    return settings.supervisor_title(lock.get('project'), subprojects.lock_label(lock))


def fix_lock_title(lock):
    """Rewrite the lock's own title to the supervisor title, under the lock the other writes use. True when it changed."""
    want = lock_title(lock)
    with lock_mod.Store() as store:
        current = store.read(lock['key'])
        if current is None or current.get('session_id') != lock.get('session_id') or current.get('title') == want:
            return False
        current['title'] = want
        store.write(lock['key'], current)
        return True


# ---------------------------------------------------------------- Remote Control copies

def remote_plan(sessions, records, only_lock=None):
    """[(cloud row, expected title)] for the active Remote Control copies of the local sessions in `records`.

    Per local session: its copies, newest first by last event; the newest carries the local title, each older one the
    local title plus the previous-copy suffix. A permanent access, a copy with no local record, and a local record without a title, are
    left alone; so is a title that looks like `supervisor-lock` output. `only_lock` keeps the sessions inside that
    lock's project."""
    ct = providers.cloud_tests_module()
    bridges = {}
    for row in sessions:
        if row.get('kind') == 'bridge' and row.get('status') == 'active' and row.get('id'):
            bridges[ct.sid_key(row['id'])] = row
    plan, claimed = [], set()
    for sid in sorted(records):
        rec = records[sid]
        local = rec.get('title')
        if not isinstance(local, str) or not local.strip() or util.title_refusal(local):
            continue
        if only_lock is not None and lock_mod.lock_containing(rec.get('cwd'), [only_lock], sid) is None:
            continue
        keys = [ct.sid_key(b) for b in rec.get('bridgeSessionIds') or [] if isinstance(b, str)]
        rows = [bridges[k] for k in dict.fromkeys(keys) if k in bridges and k not in claimed]
        claimed.update(ct.sid_key(r['id']) for r in rows)
        rows.sort(key=lambda r: (-(ct.iso_epoch(r.get('last_event_at')) or 0), str(r['id'])))
        for number, row in enumerate(rows):
            if remote_entries.permanent(row.get('title')):
                continue
            plan.append((row, local if number == 0 else local + settings.REMOTE_PREVIOUS_SUFFIX))
    return plan


def sync_remote(records, fix, emit, only_lock=None):
    """Print (and with `fix` apply) the renames of the Remote Control copies. Returns {'fixed', 'skipped', 'failed'}.
    Never raises: an unreachable API or an absent provider is one `REMOTE unavailable` line."""
    counts = {'fixed': 0, 'skipped': 0, 'failed': 0}
    try:
        sessions, err = cloud.cloud_active()
        if sessions is None:
            emit(f'REMOTE unavailable: {err}')
            return counts
        ct = providers.cloud_tests_module()
        for row, want in remote_plan(sessions, records, only_lock):
            current = row.get('title') or ''
            if same_title(current, want):
                continue
            emit(f'REMOTE {row["id"]} «{current}» -> «{want}»')
            if not fix:
                continue
            code, _ = ct.api_call('PUT', f'/v1/code/sessions/{row["id"]}', {'title': want})
            if code == 200:
                counts['fixed'] += 1
                cloud.rename_cloud_session(row['id'], want)
            elif code in UNAVAILABLE_HTTP:
                counts['skipped'] += 1
            else:
                counts['failed'] += 1
                emit(f'REMOTE {row["id"]} HTTP {code}')
    except Exception as err:   # the API is down (ApiUnavailable) or anything else: reported once, never fatal
        emit(f'REMOTE unavailable: {str(err)[:200] or type(err).__name__}')
    if counts['skipped']:
        emit(f'REMOTE skipped {counts["skipped"]} (HTTP {"/".join(map(str, UNAVAILABLE_HTTP))}: another account or gone)')
    return counts


def sync(fix, emit=print, session=None, remote=True, collected=None, daily=False):
    """The whole job of `titles`: RENAME lines for the local sessions of every lock (its three roles and the children of
    its supervisor), the lock titles, and the Remote Control copies (unless `remote` is off). Every rename it finds is
    recorded in the registry of pending renames, and the entries of the locks it scanned that it no longer finds are
    dropped. `collected`, a list, receives the rename dicts; `daily` is the watchdog's run (`remote_entries.sweep`).
    Returns 2 for an unknown `session`, else 0."""
    every = lock_mod.all_lock_files()
    locks, only = every, None
    if session:
        locks = [lock for lock in every
                 if session in (lock.get('session_id'), lock.get('mailbox'), lock.get('closer'), *util.reports_ids(lock))]
        if not locks:
            return 2
        only = locks[0]
    records = app_records()
    named = named_sessions(every)
    renames, scanned = [], set()
    for lock in locks:
        try:   # one broken lock file must not stop the others, nor the Remote Control copies below
            carriers = mission_titles(lock)
            found = role_renames(lock, records) + mission_renames(lock, records, carriers, named) \
                + child_renames(lock, records, named | set(carriers))
            for entry in found:
                emit(rename_line(entry))
            renames += found
            scanned.add(lock.get('key'))
            for line in adopt_lines(lock, records) + detach_lines(lock, records):
                emit(line)
            want = lock_title(lock) if lock.get('project') else None
            if want and lock.get('title') != want:
                emit(f'LOCK {lock.get("key")} «{lock.get("title") or ""}» -> «{want}»')
                if fix:
                    fix_lock_title(lock)
        except Exception as err:
            emit(f'LOCK {lock.get("key")} unreadable: {str(err)[:200] or type(err).__name__}')
    # a lock that is gone takes its pending renames with it; an unreadable one keeps them
    keys = {lock.get('key') for lock in every}
    registry_merge(renames, lambda sid, e: e.get('lock') in scanned or (only is None and e.get('lock') not in keys))
    if collected is not None:
        collected += renames
    # the cloud copies of a local session are renamed whether or not the session belongs to a supervision
    if remote:
        before = remote_entries.listed() if only is None else []   # as it is now: a suffix put by this run counts from the next one
        sync_remote(records, fix, emit, only)
        if before:
            remote_entries.sweep(before, records, fix, emit, daily)
    return 0


def pending_report(renames, now=None):
    """(lines, stuck) for `titles`: a PENDING line per rename with how long it has been pending (and the app's refusal,
    if any), and the lines of those pending more than PENDING_STUCK_S (no actor is applying them)."""
    now = time.time() if now is None else now
    data = registry_load()
    lines, stuck = [], []
    for r in renames:
        entry = data['pending'].get(r['session_id']) or {}
        age = max(0, now - (util.num(entry.get('first_seen')) or now))
        until = declined_until(data, r['session_id'], now)
        refused = f' (la app se negó; la tarea espera hasta {time.strftime("%H:%M", time.localtime(until))})' if until else ''
        lines.append(f'PENDING {r["session_id"]} {r["role"]} {util.span(age)} «{r["title"]}»{refused}')
        if age > PENDING_STUCK_S and not until:   # a refusal is listed, but the task is waiting on purpose
            stuck.append(lines[-1])
    return lines, stuck


def json_plan(session=None, fix=False, now=None):
    """What `titles --json` prints: the renames the app's scheduled task applies with set_session_title, every lock
    (paused projects and sessions with no process too) minus what the app refused in the last DECLINED_WAIT_S, and notes
    for the rest. No cloud call and no Remote Control output. With `titles_sync` off it lists nothing, so that one
    setting switches off the task's step as well as the watchdog and the Stop gate."""
    now = time.time() if now is None else now
    if not settings.TITLES_SYNC:
        return {'renames': [], 'notes': ['titles_sync is off']}, 0
    renames, lines = [], []
    code = sync(fix, lines.append, session, remote=False, collected=renames)
    notes = [line for line in lines if 'unreadable' in line]
    if code:
        notes.append(f'no lock names the session {session}')
    data = registry_load()
    out = []
    for r in renames:
        until = declined_until(data, r['session_id'], now)
        if until:
            notes.append(f'{r["session_id"]} {r["role"]}: la app se negó; no se reintenta hasta '
                         f'{time.strftime("%Y-%m-%d %H:%M", time.localtime(until))}')
            continue
        out.append({k: r[k] for k in ('session_id', 'role', 'project', 'current', 'title')})
    notes += pending_report(renames, now)[1]
    return {'renames': out, 'notes': notes}, code


def cmd_titles(args):
    if getattr(args, 'declined', None):
        mark = record_declined(args.declined)
        until = time.strftime('%Y-%m-%d %H:%M', time.localtime(mark['at'] + DECLINED_WAIT_S))
        print(f'DECLINED {args.declined} «{mark.get("title") or ""}»: la tarea no lo reintenta hasta {until}')
        return 0
    if getattr(args, 'json', False):
        plan, code = json_plan(args.session, args.fix)
        print(json.dumps(plan, ensure_ascii=False, indent=1))
        return 2 if code else 0
    renames = []
    code = sync(args.fix, print, args.session, collected=renames)
    if code:
        print(f'supervisor-lock: no lock names the session {args.session}', file=sys.stderr)
        return code
    lines, stuck = pending_report(renames)
    for line in lines:
        print(line)
    return STUCK_EXIT if stuck else 0


def watchdog_sync():
    """What the watchdog does each run when `titles_sync` is on: `titles --fix`, silently (no lines unless it fails). The
    renames it finds are not lost: sync records them in the registry that the Stop gate and the scheduled task read."""
    if settings.TITLES_SYNC:
        sync(True, lambda line: None, remote=os.environ.get('SUPERVISOR_WATCHDOG_CLOUD', '1') != '0', daily=True)
