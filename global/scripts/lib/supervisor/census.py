"""The census of sessions: app records and CLI registry, joined and cached."""
import fnmatch
import glob
import json
import os
import re
import time
from datetime import datetime

from . import appindex, projects, settings, subprojects, transcripts, usage_role, util
from helper_policy import CLOSER, REPORTS, active_of, retired_of   # scripts/lib: settings puts it on the path


class ProjectRows(list):
    """The census of every scope of a repository that declares them, as the root sees it: each of its lines names its
    scope."""


def of_own_scope(project, rows):
    """The rows of the view's own scope: what stays per lock (held sessions, a release) reads the root's census through
    this."""
    if not isinstance(rows, ProjectRows):
        return rows
    return [r for r in rows if r.get('subproject') == project['subproject']]


def is_app_session(row):
    """True when the census row is a session of the desktop app, the only kind there is to close and archive: it has an
    app record, or its CLI record names a `local_…` host session. A CLI record with neither (a Remote Control
    connection, a `claude` run in a terminal or headless) is a process the app cannot archive: it answers «not found».
    `bridgeSessionId` does not tell them apart, an app session with Remote Control on carries one too."""
    return bool(row.get('app')) or str(row.get('id')).startswith('local_')


def open_sessions(project, owner, rows=None):
    """Census rows still open: every non-archived app session of the project except the lock owner, its questions and
    closing sessions, and the machine-wide usage role holder. A leftover helper (its role is off: helper_policy) counts.

    `owner` is the lock dict (or None). Ids match on the row id (`local_…`) or on its CLI session id. `rows` is an
    already collected census (collect_sessions(project, False, {})), to avoid reading it twice."""
    if rows is None:
        rows = collect_sessions(project, False, {})
    mine = {i for i in ((owner or {}).get('session_id'), (owner or {}).get('mailbox'), active_of(owner, CLOSER)) if i}
    # the reports session and its previous ones are helpers, not project work
    mine |= set(util.reports_ids(owner)) - {retired_of(owner, REPORTS)}
    mine |= usage_role.ids()
    return type(rows)(r for r in rows if is_app_session(r) and r['id'] not in mine and r.get('cli') not in mine)


def open_lines(rows):
    return [f'OPEN {session_line(r, with_scope=isinstance(rows, ProjectRows))}' for r in rows]


def children_map():
    kids = {}
    for entry in os.listdir('/proc'):
        if not entry.isdigit():
            continue
        try:
            with open(f'/proc/{entry}/stat') as fh:
                stat = fh.read()
            ppid = int(stat[stat.rfind(')') + 2:].split()[1])
        except (OSError, ValueError, IndexError):
            continue
        kids.setdefault(ppid, []).append(int(entry))
    return kids


# Every `wait` round reads every session file of the app: there can be thousands of records and nearly a GB of JSON
# (130 KB each, almost all of it keys this script never reads), and ~95 % of them are archived. An unchanged file (same
# mtime_ns, size and inode) comes from this memo. Most of those bytes are keys this script never reads; they are
# dropped before caching so the memo stays small. Callers only read the records: never mutate one.
_JSON_FILES = {}
_ARCHIVED = {}
_TITLES = {}
JSON_UNREAD_KEYS = frozenset({'remoteMcpServersConfig', 'promptAppendSnapshot', 'toolSurfaceSnapshot',
                              'sideSessionNotes', 'peerReceipts', 'pendingSystemReminder', 'lastTurnReport',
                              'postTurnSummary'})
HEAD_BYTES = 4096  # `isArchived` and `title` sit among the first keys of an app record, inside its first 2 KB
NOT_IN_HEAD = object()


def head_value(path, want):
    """The value of the top-level key `want` of the record file as its first bytes say it; `NOT_IN_HEAD` when they do not
    (the key is not among the first top-level keys, a value is cut by the end of the head, bad JSON). Walks the
    top-level keys of the object one by one, so a nested key of that name never counts."""
    try:
        with open(path, 'rb') as fh:
            head = fh.read(HEAD_BYTES).decode('utf-8', 'ignore')
    except OSError:
        return NOT_IN_HEAD
    decoder = json.JSONDecoder()
    n = len(head)

    def skip(i):
        while i < n and head[i] in ' \t\r\n':
            i += 1
        return i
    try:
        i = skip(0)
        if i >= n or head[i] != '{':
            return NOT_IN_HEAD
        i += 1
        while True:
            i = skip(i)
            key, i = decoder.raw_decode(head, i)
            i = skip(i)
            if i >= n or head[i] != ':':
                return NOT_IN_HEAD
            value, i = decoder.raw_decode(head, skip(i + 1))
            if key == want:
                return value
            i = skip(i)
            if i >= n or head[i] != ',':
                return NOT_IN_HEAD
            i += 1
    except ValueError:
        return NOT_IN_HEAD


def archived_in_head(path):
    """True or False when the first bytes of the record file say whether `isArchived` is set, None when they do not."""
    value = head_value(path, 'isArchived')
    return None if value is NOT_IN_HEAD else bool(value)


def title_in_head(path, sig):
    """The title as the head of the record says it, read once per version of the file (`sig`, as `listing` gives it)."""
    hit = _TITLES.get(path)
    if not hit or hit[0] != sig:
        hit = _TITLES[path] = (sig, head_value(path, 'title'))
    return hit[1]


# The app keeps tens of thousands of records (one per session and account folder), so one listing of them is a good part
# of what a watcher at rest costs: one `scandir` per folder, and inside a pass of the watcher (`begin_pass`) one listing
# for every reader of that pass.
_PASS = None
_FOLDERS = {}           # (folder, name) -> (its mtime, when it was listed, its files): kept by a watcher between passes
LISTING_KEPT_S = 60     # a file rewritten in place does not move the mtime of its folder: it is seen this late at most
LISTING_KEPT_MIN = 500  # listing a smaller folder costs nothing


def begin_pass():
    """One pass of a process that waits: every reader of it sees the same listing. Never outlives the pass."""
    global _PASS
    _PASS = {}


def end_pass():
    global _PASS
    _PASS = None


def _signature(st):
    return st.st_mtime_ns, st.st_size, st.st_ino


def _scan_folders(pattern):
    """[(path, signature)] in path order of the files matching `pattern`, whose last part is a wildcard. Within a pass a
    large folder whose own mtime did not move is not listed again, and one that did move is listed but only its new or
    replaced files (another inode) are looked at: a file rewritten in place waits for LISTING_KEPT_S either way."""
    folders, name = os.path.split(pattern)
    match = re.compile(fnmatch.translate(name)).match
    found = []
    for folder in glob.glob(folders or '.'):
        try:
            moved = os.stat(folder).st_mtime_ns     # before the listing: what lands meanwhile moves it again
            kept = _FOLDERS.get((folder, name)) if _PASS is not None else None
            if kept and time.monotonic() - kept[1] >= LISTING_KEPT_S:
                kept = None
            if kept and kept[0] == moved:
                found += kept[2]
                continue
            known = dict(kept[2]) if kept else {}
            mine = []
            with os.scandir(folder) as entries:
                for entry in entries:
                    if match(entry.name) and (name.startswith('.') or not entry.name.startswith('.')):
                        try:
                            signature = known.get(entry.path)
                            if signature is None or signature[2] != entry.inode():
                                signature = _signature(entry.stat())
                            mine.append((entry.path, signature))
                        except OSError:
                            continue
        except OSError:
            continue
        if _PASS is not None and len(mine) >= LISTING_KEPT_MIN:
            _FOLDERS[(folder, name)] = moved, kept[1] if kept else time.monotonic(), mine
        found += mine
    found.sort()
    return found


def listing(pattern, paths=None):
    """(path, signature) of the files matching `pattern` (or of `paths`), in path order."""
    if paths is None and glob.has_magic(os.path.basename(pattern)):
        if _PASS is None:
            return _scan_folders(pattern)
        if pattern not in _PASS:
            _PASS[pattern] = _scan_folders(pattern)
        return _PASS[pattern]
    found = []
    for path in sorted(glob.glob(pattern)) if paths is None else paths:
        try:
            found.append((path, _signature(os.stat(path))))
        except OSError:
            continue
    return found


def read_json_files(pattern, live_only=False, wanted=None):
    """The records (dicts) of every file matching `pattern`, in path order. With `live_only` a record whose
    `isArchived` is set is not yielded, and it is not parsed: its first bytes are enough to know. `wanted(path, sig)` false
    leaves a file out that is not parsed yet."""
    # in a hook, a scan of every app record for the open ones asks the index which files it may leave unopened
    paths = appindex.scan_paths(pattern) if live_only and pattern == app_glob() else None
    for path, sig in listing(pattern, paths):
        hit = _JSON_FILES.get(path)
        if hit and hit[0] == sig:
            data = hit[1]
        else:
            if live_only:
                if _ARCHIVED.get(path) == sig:
                    continue
                if archived_in_head(path):
                    _ARCHIVED[path] = sig
                    continue
            if wanted and not wanted(path, sig):
                continue
            try:
                with open(path) as fh:
                    data = json.load(fh)
            except (OSError, ValueError):
                _JSON_FILES.pop(path, None)  # half-written: parse it again next time
                continue
            if isinstance(data, dict):
                data = {k: v for k, v in data.items() if k not in JSON_UNREAD_KEYS}
            _JSON_FILES[path] = (sig, data)
        if isinstance(data, dict) and not (live_only and data.get('isArchived')):
            yield data


def cli_dir():
    return os.path.expanduser(os.environ.get('SUPERVISOR_SESSIONS_DIR', '~/.claude/sessions'))


def app_glob():
    return os.path.expanduser(os.environ.get(
        'SUPERVISOR_APP_SESSIONS_GLOB', settings.APP_SESSIONS_GLOB))


def pid_alive(pid):
    return isinstance(pid, int) and os.path.exists(f'/proc/{pid}')


def proc_start(pid):
    """Start time of `pid` in clock ticks since boot (field 22 of /proc/<pid>/stat, read after the last `)` because the
    command name may hold spaces or parentheses), as a string; None when it cannot be read."""
    try:
        with open(f'/proc/{pid}/stat', encoding='utf-8', errors='replace') as fh:
            stat = fh.read()
        return stat[stat.rindex(')') + 2:].split()[19]
    except (OSError, ValueError, IndexError):
        return None


def process_alive(rec):
    """Whether the CLI record `rec` names a live process: its pid exists and, when the record carries `procStart`, the
    process with that pid started at that time (a reused pid is not the session's process)."""
    pid = rec.get('pid')
    if not pid_alive(pid):
        return False
    want = rec.get('procStart')
    if want is None or str(want).strip() == '':
        return True
    return proc_start(pid) == str(want).strip()


def removed_folder_sessions(same_project):
    """{local id: originCwd} of the open app sessions whose folder is gone (a removed worktree) and that started from a
    checkout of the project: the folder `child_skills` judges them in."""
    found = {}
    for rec in read_json_files(app_glob(), live_only=True):
        sid, cwd, origin = rec.get('sessionId'), rec.get('cwd'), rec.get('originCwd')
        if sid and isinstance(cwd, str) and not os.path.isdir(cwd) and same_project(origin):
            found[sid] = origin
    return found


def collect_sessions(project, include_all, cache, all_scopes=False, activity=False, removed_folders=False):
    """Rows for the Claude sessions of a project. `cache` maps cwd -> git common dir across calls.

    `removed_folders` adds the open app sessions whose folder no longer exists, placed by the checkout they started from.
    Only the printed census asks for them: what closes, releases, assigns, recycles or wakes sessions does not see them.

    `activity` adds `last_activity` (epoch s of the newest write, a key that does not move with the clock) for the
    watcher; the printed census keeps its shape without it.

    A project resolved with declared subprojects (it carries a `subproject` key) names the scope of every row in
    `subproject` (null for main). The view of `main` is the root's: every scope of the repository, as `ProjectRows`
    (H5). The view of another scope keeps only its own sessions; `all_scopes` disables that filter."""

    root = project['checkout']

    def inside_root(path):
        return path == root or path.startswith(root + '/')

    def same_project(cwd):
        if not isinstance(cwd, str) or not os.path.isdir(cwd):
            return False
        if project['kind'] == 'workspace':
            if inside_root(os.path.realpath(cwd)):
                return True
            if cwd not in cache:
                cache[cwd] = projects.common_dir_of(cwd)
            return bool(cache[cwd]) and inside_root(cache[cwd])  # worktree of a nested repo living elsewhere
        if cwd not in cache:
            cache[cwd] = projects.common_dir_of(cwd)
        return cache[cwd] == project['common_dir']

    gone = removed_folder_sessions(same_project) if removed_folders else {}

    # CLI files: a restarted process leaves its old pid file behind, so several can share one id.
    groups = {}
    for rec in read_json_files(os.path.join(cli_dir(), '*.json')):
        cwd = rec.get('cwd')
        if not same_project(cwd) and not (rec.get('hostSessionId') in gone and not os.path.isdir(str(cwd))):
            continue
        pid = rec.get('pid')
        sid = rec.get('hostSessionId') or rec.get('sessionId') or f'pid-{pid}'
        live = process_alive(rec)
        stamp = max([util.num(rec.get(k)) or 0 for k in ('updatedAt', 'statusUpdatedAt')])
        groups.setdefault(sid, []).append((live, stamp, rec))
    found = {}
    for sid, items in groups.items():
        _, stamp, rec = max(items, key=lambda it: (it[0], it[1]))
        found[sid] = {'id': sid, 'live': any(it[0] for it in items), 'status': rec.get('status'),
                      'model': None, 'effort': None, 'cwd': rec.get('cwd'), 'title': rec.get('name'),
                      'cli': rec.get('sessionId') if isinstance(rec.get('sessionId'), str) else None,
                      'awaiting': False, 'crashes': 0, 'turns': None, 'app': False,
                      'stamp': max(util.num(rec.get(k)) or 0 for k in ('updatedAt', 'statusUpdatedAt'))}
    for rec in read_json_files(app_glob(), live_only=True):
        sid = rec.get('sessionId')
        if rec.get('isArchived') or not sid or not (sid in gone or same_project(rec.get('cwd'))):
            continue
        entry = found.setdefault(sid, {'id': sid, 'live': False, 'status': None, 'cwd': rec.get('cwd'),
                                       'title': None, 'cli': None, 'stamp': 0})
        if not entry['cli'] and isinstance(rec.get('cliSessionId'), str):
            entry['cli'] = rec['cliSessionId']
        crashes = rec.get('queryCrashes')
        # the permission mode comes from the app record, newest copy first (there may be one copy per account), so
        # the supervisor sees it for every session, not only the ones it started
        app_stamp = util.num(rec.get('lastActivityAt')) or 0
        if isinstance(rec.get('permissionMode'), str) and app_stamp >= entry.get('mode_stamp', -1):
            entry.update(mode=rec['permissionMode'], mode_stamp=app_stamp)
        entry.update(app=True, model=rec.get('model'), effort=rec.get('effort'),
                     title=rec.get('title') or entry['title'],
                     awaiting=bool(rec.get('interruptedAwaitingPerson')),
                     crashes=len(crashes) if isinstance(crashes, list) else int(util.num(crashes) or 0),
                     turns=int(util.num(rec.get('completedTurns'))) if util.num(rec.get('completedTurns')) is not None else None,
                     stamp=max(entry['stamp'], util.num(rec.get('lastActivityAt')) or 0))
    now_ms = datetime.now().timestamp() * 1000
    rows = []
    scoped = 'subproject' in project
    scope_of = subprojects.scope_resolver(project) if scoped else None
    whole = subprojects.whole_project(project)
    for entry in found.values():
        if not include_all and not entry['app'] and not entry['live']:
            continue  # stale pid file of a dead process with no app record
        if scoped:
            origin = gone.get(entry['id'])
            entry['subproject'] = scope_of(dict(entry, cwd=origin) if origin else entry)
            if not (all_scopes or whole) and entry['subproject'] != project['subproject']:
                continue
        newest = entry.pop('stamp') / 1000
        entry.pop('mode_stamp', None)
        entry.setdefault('mode', None)
        main, subs = transcripts.session_files(entry['cli'], entry['cwd'])
        entry['transcript'] = main
        newest = max([newest] + [util.file_mtime(p) for p in ([main] if main else []) + subs])
        entry['idle_s'] = max(0, int(now_ms / 1000 - newest)) if newest else None
        if activity:
            entry['last_activity'] = int(newest) if newest else None
        rows.append(entry)
    if settings.RC_ALWAYS:
        from . import rc   # lazily: rc imports titles, which imports this module
        reported = rc.state_load()['sessions']
        for entry in rows:
            known = reported.get(entry['id']) if isinstance(reported.get(entry['id']), dict) else {}
            state, _ = rc.effective(known, entry['live'])   # Remote Control lives only while the session has a process
            entry['rc'] = state if state in ('on', 'off') else '?'
            deferred = rc.deferred_of(known, entry['live'])
            if deferred:
                entry['rc_deferred'] = deferred
    rows.sort(key=lambda r: (not r['live'], r['id']))
    return ProjectRows(rows) if whole else rows


def rc_deferred_word(kind):
    from . import rc   # lazily: rc imports titles, which imports this module
    return rc.DEFERRED_KINDS.get(kind, kind)


def session_line(r, with_scope=False, in_project=None):
    return ' | '.join(([r['id'], f'subproject={r.get("subproject") or "main"}'] if with_scope else [r['id']]) + [
        f'live={"yes" if r["live"] else "no"}', f'status={r["status"] or "-"}',
        f'model={r.get("model") or "-"}', f'effort={r.get("effort") or "-"}', f'mode={r.get("mode") or "-"}',
        f'idle_s={"-" if r["idle_s"] is None else r["idle_s"]}', f'awaiting={"yes" if r["awaiting"] else "no"}',
        f'crashes={r["crashes"]}', f'turns={"-" if r["turns"] is None else r["turns"]}']
        + ([f'rc={r["rc"]}' + (f'({rc_deferred_word(r["rc_deferred"])})' if r.get('rc_deferred') else '')]
           if r.get('rc') else []) + ([in_project] if in_project else []) + [r['cwd'], r['title'] or '-'])


def model_findings(project, rows):
    """{row id: (role, accepted models)} of the sessions on a model that is not the one configured for their role
    (`role_models` of the supervision config: a role of `role` to one model id or a list). Empty when nothing is
    configured; a session whose model is not known is not one."""
    wanted = settings._RAW_CONFIG.get('role_models')   # pylint: disable=protected-access
    if not isinstance(wanted, dict) or not wanted:
        return {}
    from . import kinds   # lazily: kinds imports this module
    found = {}
    for r in rows:
        model = str(r.get('model') or '').split('[')[0]
        if not model:
            continue
        role = kinds.role(r, project.get('base_key', project['key'])).name
        accepted = wanted.get(role)
        accepted = [accepted] if isinstance(accepted, str) else accepted
        if isinstance(accepted, list) and accepted and model not in [str(one).split('[')[0] for one in accepted]:
            found[r['id']] = (role, [str(one) for one in accepted])
    return found


def cmd_sessions(args):
    everything = bool(getattr(args, 'all_subprojects', False))
    if everything and getattr(args, 'subproject', None) is not None:
        util.die('--all-subprojects lists every scope: do not combine it with --subproject', 2)
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None))
    rows = collect_sessions(project, args.all, {}, all_scopes=everything, removed_folders=True)
    named = everything or isinstance(rows, ProjectRows)
    if everything:
        rows = one_row_per_session(rows)
    from . import child_skills, work_role_cmd   # lazily: only this listing needs them
    found = work_role_cmd.in_project(rows, project.get('base_key', project['key']))
    off = model_findings(project, rows)
    if args.json:
        print(json.dumps([{**row, **found[row['id']], **({'model_off': off[row['id']][1]} if row['id'] in off else {})}
                          for row in rows], indent=2))
        return 0
    unloaded, roles = child_skills.unloaded(project, rows), work_role_cmd.columns(rows)
    for r in rows:
        print(session_line(r, named and 'subproject' in r, work_role_cmd.in_project_text(found[r['id']]))
              + (f' | {roles[r["id"]]}' if r['id'] in roles else '')
              + (f' | {child_skills.MARK}' if r['id'] in unloaded else ''))
    for r in rows:
        if r['id'] in off:
            role, accepted = off[r['id']]
            print(f'MODEL {r["id"]} {role}: on {r["model"]}, its role says {" or ".join(accepted)}')
    _print_children(project)
    child_skills.warn_unloadable(project)
    return 0


def _print_children(project):
    """The sessions that one of the project launched in another folder: looked at and closed by it, never written to."""
    from . import own_sessions
    for row in own_sessions.with_children(project, collect_sessions(project, False, {}, all_scopes=True)):
        if row.get('child_of'):
            print(f'{session_line(row)} | child of {row["child_of"]}: look and close only')


def one_row_per_session(rows):
    """Rows without a repeated session: one that appears under its local id and under its CLI id is listed once, with
    the record that has the app's data."""
    seen, out = {}, []
    for r in rows:
        key = r.get('cli') or r['id']
        if key in seen:
            if r.get('app') and not out[seen[key]].get('app'):
                out[seen[key]] = r
            continue
        seen[key] = len(out)
        out.append(r)
    return out


def local_owner_of(session, locks):
    """The app `local_…` id among `locks` whose session has this CLI session id, else None."""
    for rec in read_json_files(os.path.join(cli_dir(), '*.json')):
        if rec.get('sessionId') == session and rec.get('hostSessionId') in locks:
            return rec['hostSessionId']
    # the hook runs after every turn of every session: read only the app records of the lock owners
    app_base = os.path.dirname(app_glob())
    for owner_id in locks:
        for rec in read_json_files(os.path.join(app_base, glob.escape(owner_id) + '.json')):
            if rec.get('cliSessionId') == session:
                return owner_id
    return None


def session_aliases(session):
    """Every id one session answers to: `session` (its app `local_...` id or a CLI session id) first, then the other
    forms the CLI and app records give it. Gates receive CLI ids while assignments and lock helpers are keyed by local
    ids, so a scope lookup tries all of them. Never raises: an unreadable record just contributes no alias."""
    aliases = [session] if isinstance(session, str) and session else []
    if not aliases:
        return aliases

    def add(value):
        if isinstance(value, str) and value and value not in aliases:
            aliases.append(value)
    try:
        for rec in read_json_files(os.path.join(cli_dir(), '*.json')):
            if rec.get('sessionId') == session:
                add(rec.get('hostSessionId'))
            elif rec.get('hostSessionId') == session:
                add(rec.get('sessionId'))
        app_base = os.path.dirname(app_glob())
        if str(session).startswith('local_'):
            for rec in read_json_files(os.path.join(app_base, glob.escape(session) + '.json')):
                add(rec.get('cliSessionId'))
        else:
            for rec in appindex.by_cli(session, app_glob()):
                add(rec.get('local'))
    except Exception:
        pass
    return aliases


def transcripts_of(session):
    """Main transcripts of the session `session` (its app `local_…` id, or a CLI session id), without duplicates.

    They come from the running process when it is that session (CLAUDE_CODE_HOST_SESSION_ID, or
    CLAUDE_CODE_SESSION_ID for a CLI id), from its CLI records and from its app records; a session restarted with a
    new CLI id has one transcript per id. Any other process's own variables are ignored, so a command run from
    another session still reads the transcripts of `session`, never its own."""
    pairs = []
    env_cli = os.environ.get('CLAUDE_CODE_SESSION_ID')
    if env_cli and session in (os.environ.get('CLAUDE_CODE_HOST_SESSION_ID'), env_cli):
        pairs.append((env_cli, os.getcwd()))
    for rec in read_json_files(os.path.join(cli_dir(), '*.json')):
        if rec.get('hostSessionId') == session and isinstance(rec.get('sessionId'), str):
            pairs.append((rec['sessionId'], rec.get('cwd')))
    app_base = os.path.dirname(app_glob())
    for rec in read_json_files(os.path.join(app_base, glob.escape(session) + '.json')):
        if isinstance(rec.get('cliSessionId'), str):
            pairs.append((rec['cliSessionId'], rec.get('cwd')))
    if not str(session).startswith('local_'):
        pairs.append((session, os.getcwd()))   # a CLI session that passed its own id
    found = []
    for cli, cwd in pairs:
        main, _ = transcripts.session_files(cli, cwd if isinstance(cwd, str) else '')
        if main and main not in found:
            found.append(main)
    return found
