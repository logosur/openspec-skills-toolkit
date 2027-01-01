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
    decide    an operational decision of the project's supervisor (or of the session, where nobody supervises the
              project), written with its reason. Honoured as soon as the file says so; never needs the owner.
    grant     the project asks for MORE than the machine allows (an exemption from a gate, extra permissions).
              Honoured only while the machine's owner has approved that exact file: `project-override approve`
              records its SHA-256 in the machine's state, and any later edit of the file needs a new approval,
              except an edit whose only change of content is to `decide` or `grant-each` keys.
    grant-each a list of exceptions the project's supervisor declares, each with its reason, that the machine's owner
              approves ONE BY ONE: an entry is honoured only when `project-override approve` recorded its digest
              (canonical JSON of the entry), so adding, changing or removing one entry never touches the others nor
              the file's other approvals. Entries the file already declared when this class was introduced are
              kept as a baseline (see `_baseline_digests`); a new or changed entry waits for the owner.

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
RESTRICT, DECLARE, DECIDE, GRANT, GRANT_EACH = 'restrict', 'declare', 'decide', 'grant', 'grant-each'
# Classes left out of the file-level approval digest: changing such a key never withdraws an approved grant.
UNBOUND = (DECIDE, GRANT_EACH)
# The `grant-each` keys that are older than approving entry by entry: only their first entries are kept as a baseline.
BASELINE_KEYS = ('actions_auto_allowed',)
MAX_BYTES = 262144

# piece -> project key -> (shape, class, what it means). The one table of what a project may say about itself.
KEYS = {
    'actions-launch': {
        'checks': (dict, DECLARE, 'how each workflow is checked before `actions-launch` starts it: {"<file name>": '
                                  '{"command": "<runs here>"}} or {"<file name>": {"cloud_suite": "<suite of the recipe>"}}'),
        'runner_only': (list, GRANT_EACH, 'workflows nothing here can check, launched after the static checks alone once '
                                          "the machine's owner approved that entry: "
                                          '[{"workflow": "<file name>", "why": "<reason>"}]'),
    },
    'agent-model-gate': {
        'exempt': (bool, GRANT, 'the gate does not apply to sessions of this project'),
    },
    'cloud-tests': {
        'excluded': (bool, RESTRICT, "this project's code never goes to the cloud; once the file is approved, "
                                     'its apps may be built on this machine'),
    },
    'fallback-mode': {
        'excluded': (bool, RESTRICT, 'no run of this project goes to the fallback provider'),
        'stay_on_plan': (bool, GRANT, 'this project ignores a fallback episode and keeps working on the plan'),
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
        'asleep': (list, RESTRICT, 'sessions nothing automatic wakes, no question offers and no report counts as stopped, '
                                   'until the entry is taken out: "*" (the whole project), a subproject id or "main", or '
                                   'a session id. What the developer types in one still works'),
        'actions_auto_allowed': (list, GRANT_EACH, "workflows of this project that keep an automatic trigger, each "
                                                   "declared by the project's supervisor with a real reason and in "
                                                   "force only once the machine's owner approved that entry (entries "
                                                   "already declared when approval became necessary keep working): "
                                                   '[{"workflow": "<file name>", "why": "<reason>"}]'),
        'free_messages': (bool, GRANT, 'sessions of this project may write to any session without a dialog'),
        'subprojects': (dict, DECLARE, 'how this repository is divided among supervisors: {id: {...}}'),
        'reports_sections': (dict, DECLARE, 'a section this project adds to the supervision reports: '
                                            '{"heading": "<text>", "argv": ["<program>", "<arg>", ...]}'),
        'session_roles': (bool, GRANT, 'whether a work session of this project needs a support or feature role before it '
                                       'changes a product file (false turns the control off here)'),
        'session_role_free_paths': (list, GRANT, 'globs, from the root of the checkout, of the files a session may change '
                                                 'without a role or its steps: ["docs/notes/*"]'),
        'wait_max_bound_min': (int, GRANT, 'the longest bound, in minutes, a background wait of this project may have '
                                           '(longer than the machine allows)'),
        'wait_max_canonical_bound_min': (int, GRANT, 'the longest bound, in minutes, a background wait of this project '
                                                     'through `heavy-job wait` or `cloud-tests wait` may have '
                                                     '(longer than the machine allows)'),
        'hierarchy': (str, GRANT, '`off` gives back the controls of before the hierarchy (`on` or `off`)'),
        'root_executes': (str, RESTRICT, '`deny`: the root session executes nothing; `count`, which records what would '
                                         'be denied, counts only once the file is approved'),
        'root_write_dirs': (list, GRANT, 'folders the root session may write in besides the ones of the supervision, such as its notes, with all they contain: `["~/notes/demo"]`'),
        'deploy_commands': (list, RESTRICT, 'commands that deploy here under a name the built-in list does not know: '
                                            '["make ship"]'),
        'progress_min': (dict, GRANT, 'minutes a mission may go without progress: {"feature": 60, "support": 30}'),
        'order_max_min': (int, GRANT, 'the longest an order of the root may give a mission, in minutes'),
        'round_min': (int, GRANT, 'the minutes of one round of the root'),
        'order_idle_min': (int, GRANT, 'the minutes an order of the developer may go without moving on disk'),
        'wait_share_max_pct': (int, GRANT, 'the percent of its time an open mission may spend not working'),
    },
    'test-account': {
        'forbidden': (bool, RESTRICT, 'no test-account file is ever written inside this project'),
    },
    'worktree-location': {
        'no_worktrees': (bool, RESTRICT, 'no worktree is ever created for this repository'),
    },
}

# (piece, key) -> the only words the key takes.
CHOICES = {('supervision', 'hierarchy'): ('on', 'off'), ('supervision', 'root_executes'): ('count', 'deny')}
# (piece, key, value) of a `restrict` key that asks for MORE than a machine may allow: it needs the approval.
RELAXING = (('supervision', 'root_executes', 'count'),)

# piece -> machine config key whose entries select single projects -> the project key that replaces an entry.
# Read by `project-override machine`, which says where each such entry belongs; the pieces keep honouring them.
MACHINE_KEYS = {
    'agent-model-gate': {'exempt_paths': 'exempt'},
    'cloud-tests': {'excluded_names': 'excluded', 'excluded_paths': 'excluded'},
    'fallback-mode': {'excluded_projects': 'excluded', 'plan_projects': 'stay_on_plan'},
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


REASON_MIN_CHARS = 20
REASON_MIN_WORDS = 4   # distinct words, ignoring case and punctuation: «todo todo todo todo» is one
PLACEHOLDERS = frozenset(('reason', 'motivo', 'todo', 'tbd', 'n/a', 'na', 'none', '-', '...', 'x', 'needed', 'required',
                          'necesario', 'because', 'porque'))


PUNCTUATION = ' .,;:!?\'"()[]{}-'


def reason_problem(why) -> str:
    """'' when `why` reads as a reason, else what is wrong: missing, blank, a placeholder or filler (fewer than
    REASON_MIN_WORDS distinct words or REASON_MIN_CHARS characters). Low thresholds: they reject filler, not short
    honest reasons."""
    if not isinstance(why, str) or not why.strip():
        return 'needs a non-empty "why"'
    text = ' '.join(why.split())
    if '<reason>' in text.lower() or '<motivo>' in text.lower() or text.lower().strip(' .!:;,') in PLACEHOLDERS:
        return f'"why" is a placeholder, not a reason: {text!r}'
    words = {word.strip(PUNCTUATION) for word in text.lower().split()} - {''}
    if len(text) < REASON_MIN_CHARS or len(words) < REASON_MIN_WORDS:
        return (f'"why" is too short to be a reason ({text!r}): say what the workflow does that nothing else can, in '
                f'at least {REASON_MIN_WORDS} different words')
    return ''


def _section_problem(value) -> str:
    """'' when a `reports_sections` object is well formed, else what is wrong with it."""
    heading, argv = value.get('heading'), value.get('argv')
    if not (isinstance(heading, str) and heading.strip() and len(heading) <= 80):
        return 'needs a non-empty "heading" of at most 80 characters'
    if not (isinstance(argv, list) and argv and all(isinstance(a, str) and a for a in argv)):
        return 'needs "argv", a non-empty list of non-empty strings'
    return ''


def _entry_problem(entry) -> str:
    """'' when one entry of a `grant-each` key is well formed, else what is wrong with it (it names the workflow)."""
    if not (isinstance(entry, dict) and isinstance(entry.get('workflow'), str) and entry['workflow'].strip()):
        return 'each entry needs a non-empty "workflow" (a file name) and a "why" that gives the reason'
    for field in ('workflow', 'why'):
        try:
            str(entry.get(field, '')).encode('utf-8')
        except UnicodeEncodeError:   # a lone surrogate: it could not be printed or written anywhere
            return f'{entry["workflow"]!r}: "{field}" has a character that is not text (a lone surrogate)'
    if '/' in entry['workflow'] or '\\' in entry['workflow']:
        return f'{entry["workflow"]}: "workflow" is a file name, not a path'
    problem = reason_problem(entry.get('why'))
    return f'{entry["workflow"]}: {problem}' if problem else ''


def _entries(key: str, value):
    """(the well formed entries of a list key, one problem per bad entry). A bad entry voids only itself."""
    if key not in ('actions_auto_allowed', 'runner_only'):
        return list(value), []
    good, bad = [], []
    for entry in value:
        problem = _entry_problem(entry)
        if problem:
            bad.append(problem)
        else:
            good.append(entry)
    return good, bad


def _value_problem(piece: str, key: str, value) -> str:
    """'' when a value of the right shape also says something its key understands."""
    words = CHOICES.get((piece, key))
    if words and value not in words:
        return 'must be ' + ' or '.join(f'"{word}"' for word in words)
    if key == 'progress_min' and not all(name in ('feature', 'support') and _shape_ok(n, int) and n > 0
                                         for name, n in value.items()):
        return 'takes "feature" and "support", each a whole number of minutes above zero'
    return ''


def parse(piece: str, raw: bytes):
    """(known keys with a value of the right shape, problems) of a file's bytes; never raises."""
    known = KEYS.get(piece)
    if known is None:
        return {}, [f'{piece!r} is not a piece with project keys']
    try:
        data = json.loads(raw.decode('utf-8'))
    except (ValueError, UnicodeDecodeError, RecursionError) as exc:
        return {}, [f'not valid JSON: {exc}']
    if not isinstance(data, dict):
        return {}, ['the file must hold a JSON object']
    values, problems = {}, []
    for key, value in data.items():
        if key not in known:
            problems.append(f'unknown key {key!r}')
        elif not _shape_ok(value, known[key][0]):
            kind = {bool: 'true or false', list: 'a list', int: 'a whole number',
                    str: 'a text'}.get(known[key][0], 'an object')
            problems.append(f'{key!r} must be {kind}')
        elif _value_problem(piece, key, value):
            problems.append(f'{key!r} {_value_problem(piece, key, value)}')
        elif key == 'reports_sections':
            if _section_problem(value):
                problems.append(f'{key!r}: {_section_problem(value)}')
            else:
                values[key] = value
        elif known[key][0] is list:
            good, bad = _entries(key, value)
            problems.extend(f'{key!r}: {problem}' for problem in bad)
            if good or not bad:
                values[key] = good
        else:
            values[key] = value
    return values, problems


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class ApprovalsError(Exception):
    """The approvals file exists but cannot be read or is not an object of approvals."""


class ApprovalsBroken(ApprovalsError):
    """The approvals file was read and is not JSON, or not an object (as opposed to a read that failed)."""


def _approvals_path() -> str:
    return os.path.join(state_dir(), 'approved.json')


def _read_approvals() -> dict:
    """The approvals on disk: {} when there is no file, ApprovalsError when there is one that cannot be read
    (a failed read says nothing about what the file holds) and ApprovalsBroken when what it holds is not approvals."""
    try:
        with open(_approvals_path(), encoding='utf-8') as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise ApprovalsError(f'{_approvals_path()} cannot be read: {exc}') from exc
    except ValueError as exc:
        raise ApprovalsBroken(f'{_approvals_path()} is not valid JSON: {exc}') from exc
    if not isinstance(data, dict):
        raise ApprovalsBroken(f'{_approvals_path()} does not hold an object')
    return data


def _approvals() -> dict:
    """The approvals for a decision: whatever cannot be read is no approval. Never writes."""
    try:
        return _read_approvals()
    except ApprovalsError:
        return {}


def _content_digests(piece: str, raw: bytes):
    """(digest of the whole content, digest of the content without its `decide` and `grant-each` keys) of a file's
    bytes, both over
    canonical JSON so formatting does not count; (None, None) when they cannot be computed (not a JSON object, nested
    too deep): such a file is never covered by a content digest. A lone surrogate in a string (`"\\ud800"`) is encoded as
    is, so the form of every text that has always been encodable does not change."""
    try:
        data = json.loads(raw.decode('utf-8'))
        if not isinstance(data, dict):
            return None, None
        decided = {key for key, spec in (KEYS.get(piece) or {}).items() if spec[1] in UNBOUND}

        def canon(obj):
            text = json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
            return hashlib.sha256(text.encode('utf-8', errors='surrogatepass')).hexdigest()
        return canon(data), canon({k: v for k, v in data.items() if k not in decided})
    except Exception:  # bad UTF-8, bad JSON, RecursionError: no digest
        return None, None


def _upgrade(main: str, piece: str, raw: bytes) -> None:
    """Add the content digests to an approval recorded before they existed, its file unchanged. Best effort: a
    failure is ignored and retried at the next read. It writes only an approval it found when it holds the lock, and
    never over an approvals file it could not read."""
    content, grants = _content_digests(piece, raw)
    if content is None:
        return

    def change(data):
        entry = (data.get(os.path.realpath(main)) or {}).get(piece)
        if isinstance(entry, dict) and entry.get('sha256') == digest(raw) and 'grants_sha256' not in entry:
            entry['content_sha256'], entry['grants_sha256'] = content, grants
            return None
        return False
    try:
        _write_approvals(change)
    except Exception:   # unreadable or broken approvals file included: nothing is written, the next read tries again
        pass


def approved(main: str, piece: str, raw: bytes) -> bool:
    """True when the machine's owner approved these bytes as `piece` of the project at `main`, or bytes whose content
    differs from these only in `decide` or `grant-each` keys (an edit that leaves the file's grants as approved; a
    `grant-each` entry has its own approval, see `entry_split`). Any other edit, a formatting-only one included, needs
    a new approval."""
    entry = (_approvals().get(os.path.realpath(main)) or {}).get(piece)
    if not isinstance(entry, dict):
        return False
    if entry.get('sha256') == digest(raw):
        if 'grants_sha256' not in entry:
            _upgrade(main, piece, raw)
        return True
    if not entry.get('grants_sha256'):
        return False
    content, grants = _content_digests(piece, raw)
    return grants == entry['grants_sha256'] and content != entry.get('content_sha256')


def _write_approvals(change, repair: bool = False) -> None:
    """Read-change-write of the approvals under an exclusive lock (`change` returns False when it has nothing to write), through a temporary file of the same folder and
    `os.replace`. A file that cannot be read is never written over (ApprovalsError). One that was read and is not
    approvals is also refused, unless `repair`: the owner's explicit approval then keeps it aside, as
    `approved.json.broken.<time>`, and starts a new one."""
    folder = state_dir()
    os.makedirs(folder, mode=0o700, exist_ok=True)
    with open(os.path.join(folder, 'approved.lock'), 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            data = _read_approvals()
        except ApprovalsBroken:
            if not repair:
                raise
            os.replace(_approvals_path(), f'{_approvals_path()}.broken.{time.strftime("%Y%m%dT%H%M%S")}.{os.getpid()}')
            data = {}
        if change(data) is False:   # nothing to record: the file is left as it is, even if it does not exist yet
            return
        tmp = os.path.join(folder, f'approved.json.{os.getpid()}.tmp')
        try:
            with open(tmp, 'w', encoding='utf-8') as handle:
                json.dump(data, handle, indent=2, sort_keys=True)
                handle.write('\n')
            os.replace(tmp, _approvals_path())
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)


def approve(main: str, piece: str, raw: bytes, note: str = '') -> None:
    """Record that these bytes of `piece` are approved for the project at `main` (the owner's act, never a piece's),
    and with them each entry of its `grant-each` keys, by the digest of the entry."""
    values, _problems = parse(piece, raw)
    each = {key: sorted({entry_digest(item) for item in value}) for key, value in values.items()
            if (KEYS.get(piece) or {}).get(key, (None, None))[1] == GRANT_EACH}

    def change(data):
        entry = {'sha256': digest(raw), 'ts': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
        content, grants = _content_digests(piece, raw)
        if content is not None:
            entry['content_sha256'], entry['grants_sha256'] = content, grants
        if each:
            entry['entries'] = each
        if note:
            entry['note'] = note
        data.setdefault(os.path.realpath(main), {})[piece] = entry
    _write_approvals(change, repair=True)


def approve_entries(main: str, piece: str, key: str, entries, note: str = '') -> None:
    """Record the owner's approval of these entries of the `grant-each` key `key` only (the owner's act, never a
    piece's): their digests join the ones already approved, and the approval of the file's bytes and grants is left
    exactly as it was, so nothing else of the file comes into force with them."""
    if (KEYS.get(piece) or {}).get(key, (None, None))[1] != GRANT_EACH:
        raise ValueError(f'{piece}.{key} is not approved entry by entry')
    marks = {entry_digest(item) for item in entries}

    def change(data):
        record = data.setdefault(os.path.realpath(main), {}).setdefault(piece, {})
        if not isinstance(record, dict):
            raise ApprovalsError(f'the approval of {piece} is not an object')
        listed = record.get('entries') if isinstance(record.get('entries'), dict) else {}
        current = set(listed.get(key) or []) if isinstance(listed.get(key), list) else set()
        if marks <= current:
            return False
        listed[key] = sorted(current | marks)
        record['entries'] = listed
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S%z')
        record.setdefault('entry_notes', []).append({'ts': stamp, 'key': key, 'digests': sorted(marks - current),
                                                     'note': note})
        record.setdefault('ts', stamp)
    _write_approvals(change, repair=True)


def revoke(main: str, piece: str) -> bool:
    """Forget the approval of `piece` for the project at `main`, the entries kept as a baseline included (they are
    not taken again); True when there was one."""
    found = []

    def change(data):
        pieces = data.get(os.path.realpath(main))
        if isinstance(pieces, dict) and piece in pieces:
            found.append(pieces.pop(piece))
            if not pieces:
                data.pop(os.path.realpath(main), None)
        else:
            return False
    _write_approvals(change)
    try:
        if _forget_baseline(main, piece):
            found.append('baseline')
    except (OSError, ApprovalsError):
        pass
    return bool(found)


# ---------------------------------------------------------------- grant-each: one approval per entry

def entry_digest(entry) -> str:
    """The digest of one entry of a `grant-each` key: canonical JSON, so reformatting the file is not a change."""
    text = json.dumps(entry, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(text.encode('utf-8', errors='surrogatepass')).hexdigest()


def _baseline_path() -> str:
    return os.path.join(state_dir(), 'entries-baseline.json')


def _read_baseline() -> dict:
    """The baseline on disk: {} when there is none; ApprovalsError when it cannot be read or is not an object."""
    try:
        with open(_baseline_path(), encoding='utf-8') as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise ApprovalsError(f'{_baseline_path()} cannot be read: {exc}') from exc
    if not isinstance(data, dict) or not isinstance(data.get('projects', {}), dict):
        raise ApprovalsError(f'{_baseline_path()} does not hold a baseline')
    return data


def _write_baseline(change) -> None:
    """Read-change-write of the baseline under its own lock (`change` returns False when it has nothing to write); a
    file that cannot be read is never written over."""
    folder = state_dir()
    os.makedirs(folder, mode=0o700, exist_ok=True)
    with open(os.path.join(folder, 'entries-baseline.lock'), 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = _read_baseline()
        if change(data) is False:
            return
        tmp = os.path.join(folder, f'entries-baseline.json.{os.getpid()}.tmp')
        try:
            with open(tmp, 'w', encoding='utf-8') as handle:
                json.dump(data, handle, indent=2, sort_keys=True)
                handle.write('\n')
            os.replace(tmp, _baseline_path())
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)


def _baseline_digests(main: str, piece: str, key: str, path: str, entries) -> set:
    """The entries of a `grant-each` key that were in force before approving them one by one was required.

    The first time this code runs on the machine it records a cutoff (`cutoff_epoch`, now). The first time a project's
    file is seen, its entries are kept as that project's baseline only when the file was last written at or before the
    cutoff; a file written after it (a declaration made after the change was installed) keeps nothing. Either way the
    snapshot is recorded and never taken again, so a later addition or edit of an entry always waits for the owner.
    Fails closed: a baseline that cannot be read or written keeps nothing (the entries then wait, visibly)."""
    kept = []

    def change(data):
        changed = False
        if not isinstance(data.get('cutoff_epoch'), (int, float)) or isinstance(data.get('cutoff_epoch'), bool):
            data['cutoff_epoch'], data['cutoff'] = time.time(), time.strftime('%Y-%m-%dT%H:%M:%S%z')
            changed = True
        projects = data.setdefault('projects', {})
        slots = projects.setdefault(os.path.realpath(main), {})
        slot = slots.setdefault(piece, {}) if isinstance(slots, dict) else None
        if not isinstance(slot, dict):
            return changed
        if not isinstance(slot.get(key), dict):
            try:
                early = os.stat(path).st_mtime <= data['cutoff_epoch']
            except OSError:
                early = False
            slot[key] = {'taken': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
                         'digests': sorted({entry_digest(item) for item in entries}) if early else []}
            changed = True
        digests = slot[key].get('digests')
        kept.extend(digests if isinstance(digests, list) else [])
        return changed
    try:
        _write_baseline(change)
    except Exception:   # unreadable, broken or not writable: nothing is kept
        return set()
    return set(kept)


def _forget_baseline(main: str, piece: str) -> bool:
    """Empty the baseline of `piece` for the project at `main` (the snapshot stays taken); True when it kept any."""
    emptied = []

    def change(data):
        slot = ((data.get('projects') or {}).get(os.path.realpath(main)) or {}).get(piece)
        if not isinstance(slot, dict):
            return False
        for value in slot.values():
            if isinstance(value, dict) and value.get('digests'):
                emptied.append(value['digests'])
                value['digests'], value['revoked'] = [], time.strftime('%Y-%m-%dT%H:%M:%S%z')
        return bool(emptied)
    _write_baseline(change)
    return bool(emptied)


def entry_split(main: str, piece: str, key: str, path: str, raw: bytes, entries) -> dict:
    """{'in_force': [(entry, 'approval'|'baseline')], 'pending': [entry]} for the well formed entries of a
    `grant-each` key. An entry is in force when the owner approved it (its digest, or these exact bytes), or when it is
    in the project's baseline; any other entry waits for the owner's approval."""
    approval = (_approvals().get(os.path.realpath(main)) or {}).get(piece)
    approval = approval if isinstance(approval, dict) else {}
    whole = approval.get('sha256') == digest(raw)
    listed = approval.get('entries') if isinstance(approval.get('entries'), dict) else {}
    listed = set(listed.get(key) or []) if isinstance(listed.get(key), list) else set()
    kept = entries and key in BASELINE_KEYS
    baseline = _baseline_digests(main, piece, key, path, entries) if kept else set()
    in_force, pending = [], []
    for item in entries:
        mark = entry_digest(item)
        if whole or mark in listed:
            in_force.append((item, 'approval'))
        elif mark in baseline:
            in_force.append((item, 'baseline'))
        else:
            pending.append(item)
    return {'in_force': in_force, 'pending': pending}


def entries_state(piece: str, key: str, cwd=None) -> dict | None:
    """{'path', 'main', 'in_force', 'pending', 'problems'} of a `grant-each` key for the project at `cwd`; None when the
    project has no file for `piece` or the key is not `grant-each`. Never raises."""
    try:
        spec = (KEYS.get(piece) or {}).get(key)
        if spec is None or spec[1] != GRANT_EACH:
            return None
        found = locate(piece, cwd)
        if found is None:
            return None
        path, raw, main = found
        values, problems = parse(piece, raw)
        split = entry_split(main, piece, key, path, raw, values.get(key) or [])
        return dict(split, path=path, main=main, problems=[p for p in problems if key in p])
    except Exception:
        return None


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
        path, raw, main = found
        values, _problems = parse(piece, raw)
        if key not in values:
            return default
        if spec[1] == GRANT_EACH:   # each entry on its own approval; approved_only adds nothing to that
            in_force = [item for item, _source in entry_split(main, piece, key, path, raw, values[key])['in_force']]
            return in_force if in_force else default
        if (spec[1] == GRANT or approved_only) and not approved(main, piece, raw):
            return default
        return values[key]
    except Exception:  # a piece that asks must never break because of a project's file
        return default


def flag(piece: str, key: str, cwd=None, approved_only: bool = False) -> bool:
    """True only when the project says exactly `true` for a boolean key (and it is approved, where that is needed)."""
    return get(piece, key, cwd, False, approved_only) is True


def approved_flags(piece: str, key: str) -> list[str]:
    """Sorted main checkouts of projects whose approved override for `piece` currently has boolean `key` set to True.
    Only projects recorded in the approvals state are checked (a grant key can never be in force without an approval);
    each is re-verified against its file on disk, so an edited, deleted or false file is excluded. Never raises."""
    try:
        spec = (KEYS.get(piece) or {}).get(key)
        if spec is None or spec[0] is not bool:
            return []
        found = []
        for main, pieces in _approvals().items():
            if not isinstance(main, str) or not isinstance(pieces, dict) or not isinstance(pieces.get(piece), dict):
                continue
            if os.path.isdir(main) and flag(piece, key, main, approved_only=True):
                found.append(os.path.realpath(main))
        return sorted(set(found))
    except Exception:
        return []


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
                rows.append({'piece': piece, 'path': path, 'main': main, 'approved': False, 'needs_approval': False,
                             'keys': {},
                             'problems': ['not a regular file inside the project, or too large']})
                continue
            values, problems = parse(piece, raw)
            ok = approved(main, piece, raw)
            keys, pending = {}, 0
            for key, value in values.items():
                kind = KEYS[piece][key][1]
                gated = kind == GRANT or (piece, key, value) in RELAXING
                keys[key] = {'class': kind, 'value': value, 'effective': ok or not gated}
                if kind == GRANT_EACH:
                    split = entry_split(main, piece, key, path, raw, value)
                    keys[key]['effective'] = bool(split['in_force'])
                    keys[key]['entries'] = (
                        [dict(item, in_force=True, source=source) for item, source in split['in_force']]
                        + [dict(item, in_force=False, source=None) for item in split['pending']])
                    pending += len(split['pending'])
            needs = any(info['class'] in (GRANT, GRANT_EACH) or (piece, key, info['value']) in RELAXING
                        for key, info in keys.items())
            rows.append({'piece': piece, 'path': path, 'main': main, 'approved': ok, 'needs_approval': needs,
                         'pending_entries': pending, 'keys': keys, 'problems': problems, 'raw': raw})
    return rows
