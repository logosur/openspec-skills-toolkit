#!/usr/bin/env python3
"""A project's own override of the toolkit: what one project needs changed lives inside that project.

The toolkit knows no project. A machine's private override (`toolkit_config`) holds what is true of the machine and of
its owner; what is true of ONE project is declared by that project, in its own repository:

    <project>/.claude/toolkit-override/<piece>.json     a JSON object with that piece's project keys

The file is looked for in the working tree of the directory asked about (so a branch can carry it) and then in the
repository's main checkout (so an untracked file serves every linked worktree). Outside a repository, the nearest
ancestor below the home directory that has the folder is the project. The home directory itself is never a project.

Every key belongs to one class (`KEYS`):

    restrict  the project asks for LESS than the machine allows (never sent to the cloud, no worktrees here).
              Honoured as soon as the file says so.
    declare   the project describes itself (how its repository is divided). Honoured as soon as the file says so.
    grant     the project asks for MORE than the machine allows (an exemption from a gate, extra permissions).
              Honoured only while the machine's owner has approved that exact file: `project-override approve`
              records its SHA-256 in the machine's state, and any later edit of the file needs a new approval.

A repository is content somebody else may have written, so a file can never widen its own authority: unknown pieces,
unknown keys, values of the wrong shape, a file that is not a JSON object, a link that leaves the project and a grant
that is not approved all count as absent. Nothing here raises: a piece that asks gets its default back.

Python:  from project_override import flag, get
         flag('cloud-tests', 'excluded', cwd)          # True only when the project says exactly `true`
         get('supervision', 'subprojects', cwd, {})    # the value, or the default
Shell:   ~/.claude/scripts/project-override show
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import time

DIR = os.path.join('.claude', 'toolkit-override')
RESTRICT, DECLARE, GRANT = 'restrict', 'declare', 'grant'
MAX_BYTES = 262144

# piece -> project key -> (shape, class, what it means). The one table of what a project may say about itself.
KEYS = {
    'agent-model-gate': {
        'exempt': (bool, GRANT, 'the gate does not apply to sessions of this project'),
    },
    'cloud-tests': {
        'excluded': (bool, RESTRICT, "this project's code never goes to the cloud; once the file is approved, "
                                     'its apps may be built on this machine'),
    },
    'fallback-mode': {
        'excluded': (bool, RESTRICT, 'no run of this project goes to the fallback provider'),
    },
    'mail-send-gate': {
        'exempt': (bool, GRANT, "this project's own shell send flow is authorised (connector tools never are)"),
    },
    'routines': {
        'profiles': (dict, GRANT, 'permission profiles for the routines that run in this project: {name: [allow rule]}'),
        'profile_deny': (dict, RESTRICT, 'extra denies a profile of this project brings along: {name: [deny rule]}'),
        'profile_lift': (dict, GRANT, 'common denies a profile of this project takes back: {name: [rule]}'),
    },
    'stores': {
        'apps': (dict, GRANT, "this project's store apps: {alias: {...}}, as in the machine piece"),
    },
    'supervision': {
        'deploy_excluded': (bool, RESTRICT, 'never pushed or deployed without the developer, even where deploys '
                                            'are pre-authorised'),
        'actions_auto_allowed': (list, GRANT, 'workflows of this project that may keep an automatic trigger: '
                                              '[{"workflow": "<file name>", "why": "<reason>"}]'),
        'free_messages': (bool, GRANT, 'sessions of this project may write to any session without a dialog'),
        'subprojects': (dict, DECLARE, 'how this repository is divided among supervisors: {id: {...}}'),
        'reports_sections': (dict, DECLARE, 'a section this project adds to the supervision reports: '
                                            '{"heading": "<text>", "argv": ["<program>", "<arg>", ...]}'),
    },
    'test-account': {
        'forbidden': (bool, RESTRICT, 'no test-account file is ever written inside this project'),
    },
    'worktree-location': {
        'no_worktrees': (bool, RESTRICT, 'no worktree is ever created for this repository'),
    },
}

# piece -> machine config key whose entries select single projects -> the project key that replaces an entry.
# Read by `project-override machine`, which says where each such entry belongs; the pieces keep honouring them.
MACHINE_KEYS = {
    'agent-model-gate': {'exempt_paths': 'exempt'},
    'cloud-tests': {'excluded_names': 'excluded', 'excluded_paths': 'excluded'},
    'fallback-mode': {'excluded_projects': 'excluded'},
    'mail-send-gate': {'exempt_paths': 'exempt'},
    'routines': {'profiles': 'profiles'},
    'stores': {'apps': 'apps'},
    'supervision': {'excluded_projects': 'deploy_excluded', 'free_message_projects': 'free_messages',
                    'subprojects': 'subprojects'},
    'test-account': {'forbidden_dirs': 'forbidden'},
    'worktree-location': {'no_worktrees': 'no_worktrees'},
}


def state_dir() -> str:
    return os.path.expanduser(os.environ.get('CLAUDE_PROJECT_OVERRIDE_STATE') or '~/.claude/state/project-override')


def _home() -> str:
    return os.path.realpath(os.path.expanduser('~'))


def _inside(path: str, base: str) -> bool:
    return path == base or path.startswith(base.rstrip(os.sep) + os.sep)


def _main_of(top: str) -> str:
    """The main checkout a git top level belongs to: itself, or the repository a linked worktree hangs from."""
    git = os.path.join(top, '.git')
    if not os.path.isfile(git):
        return top
    try:
        with open(git, encoding='utf-8') as handle:
            text = handle.read().strip()
        if not text.startswith('gitdir:'):
            return top
        gitdir = os.path.realpath(os.path.join(top, text[len('gitdir:'):].strip()))
        common = os.path.join(gitdir, 'commondir')
        if os.path.isfile(common):
            with open(common, encoding='utf-8') as handle:
                gitdir = os.path.realpath(os.path.join(gitdir, handle.read().strip()))
        if os.path.basename(gitdir) == '.git':
            return os.path.dirname(gitdir)
    except OSError:
        pass
    return top


def checkout_of(cwd=None):
    """(git top level of `cwd`, main checkout it belongs to); both equal to cwd's real path outside a repository."""
    start = os.path.realpath(cwd or os.getcwd())
    cursor = start
    for _ in range(64):
        if os.path.exists(os.path.join(cursor, '.git')):
            return cursor, _main_of(cursor)
        parent = os.path.dirname(cursor)
        if parent == cursor:
            break
        cursor = parent
    return start, start


def project_of(cwd=None):
    """(top, main) of the project `cwd` is in, or None when it is in none: a git repository, else the nearest
    ancestor below the home directory that carries the override folder. The home directory, and whatever holds it,
    is never a project: `~/.claude` is the toolkit's own installation, not somebody's override."""
    start = os.path.realpath(cwd or os.getcwd())
    home = _home()
    cursor = start
    for _ in range(64):
        if os.path.exists(os.path.join(cursor, '.git')):
            return None if _inside(home, cursor) else (cursor, _main_of(cursor))
        parent = os.path.dirname(cursor)
        if parent == cursor:
            break
        cursor = parent
    cursor = start
    for _ in range(64):
        if _inside(home, cursor):
            return None
        if os.path.isdir(os.path.join(cursor, DIR)):
            return cursor, cursor
        parent = os.path.dirname(cursor)
        if parent == cursor:
            break
        cursor = parent
    return None


def _read_file(path: str, bases) -> bytes | None:
    """The bytes of a regular file that really lives inside one of `bases`; None for anything else."""
    try:
        real = os.path.realpath(path)
        if not os.path.isfile(real) or not any(_inside(real, os.path.realpath(base)) for base in bases):
            return None
        if os.path.getsize(real) > MAX_BYTES:
            return None
        with open(real, 'rb') as handle:
            return handle.read(MAX_BYTES + 1)
    except OSError:
        return None


def locate(piece: str, cwd=None):
    """(path, raw bytes, main checkout) of the project's file for `piece`, or None when the project has none."""
    if not isinstance(piece, str) or not piece or os.sep in piece or piece.startswith('.'):
        return None
    found = project_of(cwd)
    if found is None:
        return None
    top, main = found
    for base in dict.fromkeys((top, main)):
        path = os.path.join(base, DIR, f'{piece}.json')
        raw = _read_file(path, (top, main))
        if raw is not None:
            return path, raw, main
    return None


def _shape_ok(value, shape) -> bool:
    if shape is bool:
        return isinstance(value, bool)
    return isinstance(value, shape) and not isinstance(value, bool)


def _entries_ok(key: str, value) -> str:
    """'' when the entries of a list or object key are well formed, else what is wrong with them."""
    if key == 'reports_sections':
        heading, argv = value.get('heading'), value.get('argv')
        if not (isinstance(heading, str) and heading.strip() and len(heading) <= 80):
            return 'needs a non-empty "heading" of at most 80 characters'
        if not (isinstance(argv, list) and argv and all(isinstance(a, str) and a for a in argv)):
            return 'needs "argv", a non-empty list of non-empty strings'
        return ''
    if key != 'actions_auto_allowed':
        return ''
    for entry in value:
        if not (isinstance(entry, dict) and all(isinstance(entry.get(f), str) and entry.get(f).strip()
                                                for f in ('workflow', 'why'))):
            return 'each entry needs a non-empty "workflow" (a file name) and a non-empty "why"'
        if '/' in entry['workflow'] or '\\' in entry['workflow']:
            return '"workflow" is a file name, not a path'
    return ''


def parse(piece: str, raw: bytes):
    """(known keys with a value of the right shape, problems) of a file's bytes; never raises."""
    known = KEYS.get(piece)
    if known is None:
        return {}, [f'{piece!r} is not a piece with project keys']
    try:
        data = json.loads(raw.decode('utf-8'))
    except (ValueError, UnicodeDecodeError) as exc:
        return {}, [f'not valid JSON: {exc}']
    if not isinstance(data, dict):
        return {}, ['the file must hold a JSON object']
    values, problems = {}, []
    for key, value in data.items():
        if key not in known:
            problems.append(f'unknown key {key!r}')
        elif not _shape_ok(value, known[key][0]):
            kind = {bool: 'true or false', list: 'a list'}.get(known[key][0], 'an object')
            problems.append(f'{key!r} must be {kind}')
        elif _entries_ok(key, value):
            problems.append(f'{key!r}: {_entries_ok(key, value)}')
        else:
            values[key] = value
    return values, problems


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _approvals() -> dict:
    try:
        with open(os.path.join(state_dir(), 'approved.json'), encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def approved(main: str, piece: str, raw: bytes) -> bool:
    """True when the machine's owner approved exactly these bytes as `piece` of the project at `main`."""
    entry = (_approvals().get(os.path.realpath(main)) or {}).get(piece)
    return isinstance(entry, dict) and entry.get('sha256') == digest(raw)


def _write_approvals(change) -> None:
    folder = state_dir()
    os.makedirs(folder, mode=0o700, exist_ok=True)
    with open(os.path.join(folder, 'approved.lock'), 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = _approvals()
        change(data)
        tmp = os.path.join(folder, f'approved.json.{os.getpid()}.tmp')
        with open(tmp, 'w', encoding='utf-8') as handle:
            json.dump(data, handle, indent=2, sort_keys=True)
            handle.write('\n')
        os.replace(tmp, os.path.join(folder, 'approved.json'))


def approve(main: str, piece: str, raw: bytes, note: str = '') -> None:
    """Record that these bytes of `piece` are approved for the project at `main` (the owner's act, never a piece's)."""
    def change(data):
        entry = {'sha256': digest(raw), 'ts': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
        if note:
            entry['note'] = note
        data.setdefault(os.path.realpath(main), {})[piece] = entry
    _write_approvals(change)


def revoke(main: str, piece: str) -> bool:
    """Forget the approval of `piece` for the project at `main`; True when there was one."""
    found = []

    def change(data):
        pieces = data.get(os.path.realpath(main))
        if isinstance(pieces, dict) and piece in pieces:
            found.append(pieces.pop(piece))
            if not pieces:
                data.pop(os.path.realpath(main), None)
    _write_approvals(change)
    return bool(found)


def get(piece: str, key: str, cwd=None, default=None, approved_only: bool = False):
    """The project's value for a known key, or `default`: when the project says nothing, says it wrongly, or the key
    needs an approval the file does not have. `approved_only` asks for the approval even of a key of another class
    (a caller that would do MORE because of a restriction)."""
    try:
        spec = (KEYS.get(piece) or {}).get(key)
        if spec is None:
            return default
        found = locate(piece, cwd)
        if found is None:
            return default
        _path, raw, main = found
        values, _problems = parse(piece, raw)
        if key not in values:
            return default
        if (spec[1] == GRANT or approved_only) and not approved(main, piece, raw):
            return default
        return values[key]
    except Exception:  # a piece that asks must never break because of a project's file
        return default


def flag(piece: str, key: str, cwd=None, approved_only: bool = False) -> bool:
    """True only when the project says exactly `true` for a boolean key (and it is approved, where that is needed)."""
    return get(piece, key, cwd, False, approved_only) is True


def status(cwd=None) -> list[dict]:
    """One row per override file of the project `cwd` is in (every `*.json` of its folder), for `project-override`."""
    found = project_of(cwd)
    if found is None:
        return []
    top, main = found
    rows, seen = [], set()
    for base in dict.fromkeys((top, main)):
        folder = os.path.join(base, DIR)
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in names:
            if not name.endswith('.json') or name in seen:
                continue
            seen.add(name)
            piece = name[:-len('.json')]
            path = os.path.join(folder, name)
            raw = _read_file(path, (top, main))
            if raw is None:
                rows.append({'piece': piece, 'path': path, 'main': main, 'approved': False, 'keys': {},
                             'problems': ['not a regular file inside the project, or too large']})
                continue
            values, problems = parse(piece, raw)
            ok = approved(main, piece, raw)
            keys = {}
            for key, value in values.items():
                kind = KEYS[piece][key][1]
                keys[key] = {'class': kind, 'value': value, 'effective': kind != GRANT or ok}
            rows.append({'piece': piece, 'path': path, 'main': main, 'approved': ok, 'keys': keys,
                         'problems': problems, 'raw': raw})
    return rows
