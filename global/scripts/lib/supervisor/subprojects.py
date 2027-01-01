"""Declared subprojects: exact selection, validation and deterministic membership."""
import fcntl
import fnmatch
import glob
import json
import os
import re
import sys
import time

from . import settings, util


_ID = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')


def _selects_directory(selector, matches_directory):
    """A selector denotes a directory only as an absolute path (after `~` expansion): a relative one would be resolved
    against the process working directory, making the selection depend on where the command runs."""
    path = os.path.expanduser(selector)
    return os.path.isabs(path) and matches_directory(path)


def own_declaration(project):
    """What the repository declares about itself: the `subprojects` object of its own override
    (`.claude/toolkit-override/supervision.json`), or None when it declares none. An empty object declares none."""
    checkout = project.get('checkout') if isinstance(project, dict) else None
    own = settings.project_get('supervision', 'subprojects', checkout) if checkout else None
    return own if isinstance(own, dict) and own else None


def select_declaration(project):
    """Return the one declaration that applies to this repository, or None.

    The repository's own override comes first: a project describes itself, and a machine entry that selects the same
    repository is then not read at all (it is not merged either). Without one, the machine's `subprojects` is searched:
    selection uses only the project's exact known names and, for absolute-path selectors, its existing directory
    matcher; it never depends on the process working directory. Several matching selectors are refused rather than
    merged: configuration order must not become an implicit precedence rule.
    """
    from . import projects  # local: projects resolves scopes through this module

    own = own_declaration(project)
    if own is not None:
        return own
    configured = settings.CONFIG.get('subprojects')
    if not isinstance(configured, dict) or not configured:
        return None
    names = projects.project_names(project)
    matches_directory = projects.project_dir_matcher(project)
    matches = []
    for selector, declaration in configured.items():
        if not isinstance(selector, str):
            continue
        selector = selector.strip()
        if selector and (selector in names or _selects_directory(selector, matches_directory)):
            matches.append((selector, declaration))
    if len(matches) > 1:
        raise ValueError('several selectors match this repository; declarations are not merged')
    return matches[0][1] if matches else None


def _string_list(value):
    return (isinstance(value, list)
            and all(isinstance(item, str) and bool(item.strip()) for item in value))


def _validate_paths(raw_paths, checkout):
    if not isinstance(raw_paths, list) or not raw_paths:
        raise ValueError('paths must be a non-empty list')
    root = os.path.realpath(checkout)
    paths = []
    for raw in raw_paths:
        if not isinstance(raw, str) or not raw.strip() or os.path.isabs(raw):
            raise ValueError('every path must be a non-empty repository-relative directory')
        normalized = os.path.normpath(raw)
        if normalized == '..' or normalized.startswith('..' + os.sep):
            raise ValueError('a path escapes the repository lexically')
        real = os.path.realpath(os.path.join(root, normalized))
        if real != root and not real.startswith(root + os.sep):
            raise ValueError('a path resolves outside the repository')
        if normalized not in paths:
            paths.append(normalized)
    return paths


def _validate(project, raw):
    if not isinstance(raw, dict):
        raise ValueError('the selected entry must be an object keyed by subproject id')
    validated = {}
    claimed = []
    for subproject_id, declaration in raw.items():
        if not isinstance(subproject_id, str) or not _ID.fullmatch(subproject_id) or subproject_id == 'main':
            raise ValueError('ids must be kebab-case and main is reserved')
        if not isinstance(declaration, dict):
            raise ValueError(f'{subproject_id} must be an object')
        unknown = set(declaration) - {'paths', 'branch_prefixes', 'changes', 'label'}
        if unknown:
            raise ValueError(f'{subproject_id} has unknown fields')
        paths = _validate_paths(declaration.get('paths'), project['checkout'])
        branch_prefixes = declaration.get('branch_prefixes', [])
        changes = declaration.get('changes', [])
        label = declaration.get('label', subproject_id)
        if not _string_list(branch_prefixes) or not _string_list(changes):
            raise ValueError(f'{subproject_id} branch_prefixes and changes must be lists of non-empty strings')
        if not isinstance(label, str) or not label.strip():
            raise ValueError(f'{subproject_id} label must be a non-empty string')
        for path in paths:
            for other_id, other in claimed:
                if other_id != subproject_id and (
                        path == other or path == '.' or other == '.'
                        or path.startswith(other.rstrip(os.sep) + os.sep)
                        or other.startswith(path.rstrip(os.sep) + os.sep)):
                    raise ValueError(f'paths of {subproject_id} and {other_id} overlap')
            claimed.append((subproject_id, path))
        validated[subproject_id] = {
            'paths': paths,
            'branch_prefixes': list(branch_prefixes),
            'changes': list(changes),
            'label': label,
        }
    return validated


def declaration_error(project):
    """Why the declarations selected by `project` are invalid (a string), or None when they are valid or absent."""
    try:
        raw = select_declaration(project)
        if raw is not None:
            _validate(project, raw)
    except (OSError, ValueError) as exc:
        return str(exc)
    return None


ERROR_LOG_EVERY_S = 3600   # the same invalid declaration is written to the hook-errors log once per hour


def _log_invalid(project, message):
    """Leave the error where a supervisor and the developer look (`hook-errors.log` of the supervision home), not only
    on a stderr that the Stop hook discards. Once per hour per repository and message. Never raises."""
    try:
        key = project.get('base_key') or project.get('key') or project.get('name') or 'project'
        marker = os.path.join(util.home(), 'announced', f'{key}.scope-error')
        previous = util.read_json(marker, {})
        previous = previous if isinstance(previous, dict) else {}
        if previous.get('message') == message and time.time() - (util.num(previous.get('at')) or 0) < ERROR_LOG_EVERY_S:
            return
        util.hook_log('hook-errors.log', f'subprojects-invalid {project.get("name") or key}: {message} '
                                         f'(every session of the repository reads as main until it is fixed)')
        util.write_json_atomic(marker, {'message': message, 'at': time.time()})
    except Exception:
        pass


def declarations(project):
    """The validated declarations selected by `project`; an invalid whole entry grants only implicit main."""
    try:
        raw = select_declaration(project)
        if raw is None:
            return {}
        return _validate(project, raw)
    except (OSError, ValueError) as exc:
        print(f'supervisor-lock: invalid subprojects for {project.get("name") or "project"}: {exc}', file=sys.stderr)
        _log_invalid(project, str(exc))
        return {}


def whole_project(project):
    """True for the `main` view of a repository with declared subprojects: the root's, which covers every scope (H5)."""
    return 'subproject' in project and project['subproject'] is None


def scope_keys(project):
    """The lock keys whose holds and parks count in this view: for the root those of every declared scope, then its own;
    for a scope the root's, then its own. Its own comes last, so that it wins."""
    own = project['key']
    if 'subproject' not in project:
        return [own]
    base = project.get('base_key') or own
    if whole_project(project):
        return [f'{base}--{sid}' for sid in declarations(project)] + [own]
    return [base, own]


def queue_scope(project):
    """The `ask-queue --subproject` value of a scoped view: `main` or the id; None for an unscoped project, whose
    queue is read whole, exactly as before."""
    if 'subproject' not in project:
        return None
    return project['subproject'] or 'main'


def scope_label(project):
    """What a scoped view's titles call its subproject: the declared label (the id when none), None for main."""
    subproject = project.get('subproject')
    if not subproject:
        return None
    return declarations(project).get(subproject, {}).get('label') or subproject


_LABELS = {}          # (checkout, declarations) -> ({id: label}, stamp): titles ask once per lock per pass
LABEL_TTL_S = 30


def lock_labels(owner):
    """{id: label} of the subprojects declared for the repository of a lock record; empty when none are declared (or
    the checkout can no longer be resolved). Cached for LABEL_TTL_S: a census asks once per row."""
    checkout = owner.get('checkout') if isinstance(owner, dict) else None
    if not isinstance(checkout, str) or not checkout or not settings.CONFIG.get('subprojects'):
        return {}
    from . import projects  # local: projects resolves scopes through this module

    key = (checkout, json.dumps(settings.CONFIG.get('subprojects'), sort_keys=True, default=str))
    cached = _LABELS.get(key)
    now = time.monotonic()
    if cached is not None and now - cached[1] < LABEL_TTL_S:
        return cached[0]
    try:
        labels = {sid: spec['label'] for sid, spec in declarations(projects.resolve(checkout)).items()}
    except (SystemExit, OSError, TypeError):
        labels = {}
    _LABELS[key] = (labels, now)
    return labels


def lock_label(owner):
    """The title label of a lock record: its subproject's declared label, the id when it is no longer declared, None
    for main and for any record with no scope field."""
    subproject = owner.get('subproject') if isinstance(owner, dict) else None
    if not subproject:
        return None
    return lock_labels(owner).get(subproject) or subproject


def lock_project_name(owner, fallback=None):
    """What a lock's project is called in a message: the project, or `<project> \u00b7 <label>` for a subproject lock.

    Main (and any record with no scope) keeps the bare project name, so its messages stay exactly as they were."""
    name = owner.get('project') or fallback
    return settings.scoped_project(name, lock_label(owner)) if name else name


def watcher_flag(owner):
    """` --subproject <id>` for the lock of a declared subproject, else '': what a rearmed watcher must carry so it
    resolves its own lock and not the main one."""
    subproject = owner.get('subproject') if isinstance(owner, dict) else None
    return f' --subproject {subproject}' if subproject else ''


def assignments_path(project):
    """Assignments are shared by all scopes of one repository, never by its scoped lock key."""
    return os.path.join(util.home(), 'assignments', (project.get('base_key') or project['key']) + '.json')


def read_assignment(project, session):
    """The deliberate assignment (`main` or an id) for this session in this repository, else None."""
    if not session:
        return None
    from . import census  # local: census imports this module

    data = util.read_json(assignments_path(project), {})
    if not isinstance(data, dict):
        return None
    for alias in census.session_aliases(session):
        value = data.get(alias)
        if value == 'main' or isinstance(value, str):
            return value
    return None


def resolve_membership(declaration, relative_directory, branch, explicit_assignment):
    """Return a declared id or None for main: explicit assignment, directory, branch, then main.

    An explicit main is the string `main`, which is distinct from an absent assignment. An assignment whose id is no
    longer declared remains authoritative but safely resolves to main; this function never rewrites it.
    """
    declaration = declaration if isinstance(declaration, dict) else {}
    if explicit_assignment is not None:
        return explicit_assignment if explicit_assignment in declaration and explicit_assignment != 'main' else None
    relative = None
    if isinstance(relative_directory, str) and relative_directory and not os.path.isabs(relative_directory):
        candidate = os.path.normpath(relative_directory)
        if candidate != '..' and not candidate.startswith('..' + os.sep):
            relative = candidate
    if relative is not None:
        for subproject_id, spec in declaration.items():
            for claimed in spec.get('paths') or []:
                if (claimed == '.' or relative == claimed
                        or relative.startswith(claimed.rstrip(os.sep) + os.sep)):
                    return subproject_id
    if isinstance(branch, str):
        for subproject_id, spec in declaration.items():
            if any(branch.startswith(prefix) for prefix in spec.get('branch_prefixes') or []):
                return subproject_id
    return None


def change_owner(declaration, change_directory, slug):
    """Return the declared id that owns an OpenSpec change, or None for main.

    `change_directory` is the change's folder relative to the repository root. The first declaration whose path
    contains it wins (a nested OpenSpec tree belongs to its subproject whatever the slug); otherwise the first
    declaration, in order, with a `changes` glob that matches the slug; otherwise main. Pure: no I/O."""
    declaration = declaration if isinstance(declaration, dict) else {}
    relative = None
    if isinstance(change_directory, str) and change_directory and not os.path.isabs(change_directory):
        candidate = os.path.normpath(change_directory)
        if candidate != '..' and not candidate.startswith('..' + os.sep):
            relative = candidate
    if relative is not None:
        for subproject_id, spec in declaration.items():
            for claimed in spec.get('paths') or []:
                if (claimed == '.' or relative == claimed
                        or relative.startswith(claimed.rstrip(os.sep) + os.sep)):
                    return subproject_id
    if isinstance(slug, str):
        for subproject_id, spec in declaration.items():
            if any(fnmatch.fnmatchcase(slug, pattern) for pattern in spec.get('changes') or []):
                return subproject_id
    return None


def _locate(project, cwd):
    """(relative directory inside its own checkout/worktree, branch) of a directory of this repository.

    Raises ValueError for a directory that is not inside the repository."""
    from . import projects  # local: projects resolves scopes through this module

    if not isinstance(cwd, str) or not cwd or not os.path.isdir(cwd) or not projects.project_dir_matcher(project)(cwd):
        raise ValueError(f'session directory is outside the repository: {cwd!r}')
    top = projects.git(['rev-parse', '--show-toplevel'], cwd)
    if top is None:
        if project.get('kind') != 'workspace':
            raise ValueError(f'session directory is outside the repository: {cwd!r}')
        top = project['checkout']
    relative = os.path.relpath(os.path.realpath(cwd), os.path.realpath(top))
    branch = projects.git(['branch', '--show-current'], cwd) or ''
    return relative, branch


def session_subproject(project, session, cwd):
    """Resolve one session through its own checkout; reject directories belonging to another repository."""
    relative, branch = _locate(project, cwd)
    return resolve_membership(declarations(project), relative, branch, read_assignment(project, session))


def _read_assignments(project):
    data = util.read_json(assignments_path(project), {})
    return data if isinstance(data, dict) else {}


def _lock_files_of(project):
    """Every lock record (live or stale) of the repository of `project`, whatever its scope."""
    from . import lock as lock_mod  # local: lock imports this module

    return [owner for owner in lock_mod.all_lock_files()
            if owner.get('common_dir') == project.get('common_dir') and owner.get('checkout') == project.get('checkout')]


def _lock_session_ids(owner):
    """The ids a lock record registers as its own: the owner, and its questions, closing and reports sessions."""
    ids = [owner.get('session_id'), owner.get('mailbox'), owner.get('closer'), *util.reports_ids(owner)]
    return [i for i in ids if isinstance(i, str) and i]


def registered_scopes(project):
    """{session id: scope ('main' or a declared id)} for every session a lock of this repository registers as its own
    owner or helper. This is the census's counterpart of `projects._registered_subproject`: a supervisor opened at the
    repository root is never assigned by the developer, and its directory says main, but its lock says its scope."""
    from . import lock as lock_mod  # local: lock imports this module

    found, from_live = {}, set()
    for owner in _lock_files_of(project):
        scope, live = owner.get('subproject') or 'main', not lock_mod.is_stale(owner)
        for session in _lock_session_ids(owner):
            # an id in two locks belongs to the live one; among equals, the first in file-name order
            if session not in found or (live and session not in from_live):
                found[session] = scope
            if live:
                from_live.add(session)
    return found


def sibling_session_ids(project):
    """Ids of the sessions that own, or ever owned, a supervision lock of ANOTHER scope of this repository: the owner,
    questions, closing and reports sessions of every other lock (live or stale), and the owner and questions session
    of every lock another scope released (`closed/<key>.json`). Empty for a repository with no declared scopes.

    Such a session is a supervisor or one of its helpers, never work of this scope: no census, closer or gate of this
    scope lists it, whatever its directory says."""
    if 'subproject' not in project:
        return set()
    from . import lock as lock_mod  # local: lock imports this module

    own, base = project['key'], project.get('base_key') or project['key']
    found = set()
    for owner in _lock_files_of(project):
        if lock_mod.subproject_of(owner) != project['subproject']:
            found.update(_lock_session_ids(owner))
    for path in glob.glob(os.path.join(util.home(), 'closed', glob.escape(base) + '*.json')):
        key = os.path.basename(path)[:-len('.json')]
        if key == own or not (key == base or key.startswith(base + '--')):
            continue
        for entry in util.tail_json_lines(path):
            found.update(i for i in (entry.get('session'), entry.get('mailbox')) if isinstance(i, str) and i)
    return found


def scope_resolver(project):
    """A function row -> declared id or None (main), for census rows of this repository.

    Declarations and assignments are read once, and each directory is located once. A row is matched by its local id
    and by its CLI id; the order is the explicit assignment, then the scope of the lock that registers the session as
    its owner or helper, then directory and branch. A directory the repository does not own resolves to main."""
    declared = declarations(project)
    assigned = _read_assignments(project)
    registered = registered_scopes(project) if declared else {}
    located = {}

    def resolve(row):
        ids = [i for i in (row.get('id'), row.get('cli')) if i]
        explicit = next((assigned[i] for i in ids if isinstance(assigned.get(i), str)), None)
        if explicit is None:
            explicit = next((registered[i] for i in ids if i in registered), None)
        cwd = row.get('cwd')
        if cwd not in located:
            try:
                located[cwd] = _locate(project, cwd)
            except ValueError:
                located[cwd] = (None, '')
        relative, branch = located[cwd]
        return resolve_membership(declared, relative, branch, explicit)
    return resolve


def cwd_scope_fn(project):
    """A function cwd -> True when the directory belongs to the project's own scope.

    Without a scoped project every directory does. Used for facts that carry only a working directory (a queued
    job): no assignment exists for them, so only directory and branch decide."""
    if 'subproject' not in project:
        return lambda cwd: True
    declared = declarations(project)
    own = project['subproject']

    def inside(cwd):
        try:
            relative, branch = _locate(project, cwd)
        except ValueError:
            return own is None
        return resolve_membership(declared, relative, branch, None) == own
    return inside


def worktree_scope_fn(project):
    """A function (worktree directory, branch) -> True when a run's worktree belongs to the project's own scope.

    Without a scoped project every worktree does. A worktree that no longer exists is judged by its recorded branch
    alone (directory unknown), like a branch-only membership: it never counts for another scope by accident."""
    if 'subproject' not in project:
        return lambda cwd, branch=None: True
    declared = declarations(project)
    own = project['subproject']

    def inside(cwd, branch=None):
        try:
            relative, found = _locate(project, cwd)
        except ValueError:
            relative, found = None, branch
        return resolve_membership(declared, relative, found or branch, None) == own
    return inside


def held_scope_fn(project):
    """A function session id -> True when a held fallback session belongs to the project's own scope.

    Without a scoped project every session does. A scoped project keeps only the sessions its own census lists (by local
    or CLI id), so a session of another scope, or one that left the census, never appears in this lock's report."""
    if 'subproject' not in project:
        return lambda session: True
    from . import census  # local: census imports this module

    own = set()
    for row in census.of_own_scope(project, census.collect_sessions(project, True, {})):
        own.update(i for i in (row.get('id'), row.get('cli')) if i)
    return lambda session: session in own


def cloud_scope_fn(project, sid_key):
    """A function cloud session -> declared id or None (main).

    A cloud session has no local directory: an explicit assignment (matched by session key, so `cse_…` and `session_…`
    are the same session) wins, then the first of its advertised branches that starts with a declared prefix, then
    main. Ownership is never inferred from its title."""
    declared = declarations(project)
    assigned = {sid_key(k): v for k, v in _read_assignments(project).items() if isinstance(v, str)}

    def resolve(session):
        explicit = assigned.get(sid_key(session.get('id')))
        if explicit is not None:
            return resolve_membership(declared, None, None, explicit)
        for branch in session.get('branches') or []:
            found = resolve_membership(declared, None, branch, None)
            if found is not None:
                return found
        return None
    return resolve


# ---------------------------------------------------------------- explicit assignments

def write_assignments(project, ids, value):
    """Record `value` (`main` or a declared id) for every id, atomically, in the repository's assignment file.

    The file is shared by all scopes of one repository and written under an exclusive lock, so two scopes assigning
    at once never lose each other's entries."""
    ids = [session for session in ids if session]
    if not ids:
        return
    path = assignments_path(project)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.lock', 'a+') as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        data = _read_assignments(project)
        for session in ids:
            if session:
                data[session] = value
        tmp = f'{path}.{os.getpid()}.tmp'
        with open(tmp, 'w') as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write('\n')
        os.replace(tmp, path)


def assign_session(project, session, value):
    """Deliberately assign one session. Returns the ids recorded (its local id and its CLI id when both are known)."""
    from . import census  # local: census filters rows through this module

    declared = declarations(project)
    if value != 'main' and value not in declared:
        choices = ', '.join(['main', *sorted(declared)])
        util.die(f'UNKNOWN SUBPROJECT {value}; valid scopes: {choices}', 2)
    ids = [session]
    cloud = session.startswith(('cse_', 'session_'))
    if not cloud:
        for row in census.collect_sessions(project, True, {}, all_scopes=True):
            if session in (row['id'], row.get('cli')):
                ids = [i for i in dict.fromkeys((row['id'], row.get('cli'), session)) if i]
                break
        else:
            util.die(f'{session} is not a session of {project["name"]}: assign accepts the local id or the CLI id '
                     f'of a session of this repository, or the id of one of its cloud sessions', 2)
    write_assignments(project, ids, value)
    return ids


def cmd_assign(args):
    """`assign --session ID --subproject <id|main>`: the deliberate assignment of one session of the repository.

    An explicit assignment outranks directory and branch and is never rewritten by a watcher: a later `assign` is the
    only way it changes (registering a helper with `beat --mailbox` or `--closer` assigns it implicitly)."""
    from . import projects

    project = projects.resolve(args.dir)
    if not declarations(project):
        util.die(f'{project["name"]} declares no subprojects: there is nothing to assign (valid scopes: main)', 2)
    ids = assign_session(project, args.session, args.subproject)
    print(f'ASSIGNED {args.session} -> {args.subproject} ({project["key"]}; recorded as {", ".join(ids)})')
    return 0
