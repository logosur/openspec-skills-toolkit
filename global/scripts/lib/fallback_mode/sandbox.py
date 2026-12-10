"""Required Linux Bash and file-tool containment for fallback CLI processes (design D13 and D15).

The CLI itself applies the Bash settings with bubblewrap and socat, and its permission rules constrain Read, Edit and
Write. This module builds both sets of restrictive settings, checks the Bash dependencies before provider work, and
keeps launch failures outside state.json so an old episode is never revived by a launcher error.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import tempfile
from urllib.parse import urlparse

from . import paths
from .redact import redact

DEPENDENCIES = (('bubblewrap', 'bwrap', '--version'), ('socat', 'socat', '-V'))


def error_file() -> str:
    return os.path.join(paths.state_dir(), 'launcher-error.json')


def error() -> str | None:
    try:
        with open(error_file()) as fh:
            data = json.load(fh)
        message = data.get('message')
        return message if isinstance(message, str) and message else 'unknown sandbox launcher failure'
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return 'unreadable sandbox launcher failure record'


def record_error(message: str) -> None:
    """Record a generic reason for status; never include caller environment or command text."""
    os.makedirs(paths.state_dir(), exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=paths.state_dir(), prefix='launcher-error.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w') as fh:
            json.dump({'message': redact(message)}, fh)
            fh.write('\n')
        os.chmod(temporary, 0o600)
        os.replace(temporary, error_file())
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def clear_error() -> None:
    try:
        os.unlink(error_file())
    except FileNotFoundError:
        pass


def preflight(env: dict) -> str | None:
    """None only when both sandbox dependencies exist and their startup probes succeed."""
    path = env.get('PATH', os.defpath)
    for label, executable, option in DEPENDENCIES:
        found = shutil.which(executable, path=path)
        if not found:
            return f'required sandbox dependency {label} is not installed or not in PATH'
        try:
            done = subprocess.run([found, option], env=env, capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return f'required sandbox dependency {label} could not be probed'
        if done.returncode != 0:
            return f'required sandbox dependency {label} failed its startup probe'
    return None


def _real_paths(values) -> list[str]:
    return [os.path.realpath(os.path.expanduser(value)) for value in values]


def _inherited_additional_directories() -> list[str]:
    """User settings are merged by the CLI, so each inherited grant needs its own explicit deny (probe 0.7)."""
    user_settings = os.path.join(os.path.expanduser('~'), '.claude', 'settings.json')
    try:
        with open(user_settings) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict) or not isinstance(data.get('permissions'), dict):
        return []
    directories = data['permissions'].get('additionalDirectories')
    if not isinstance(directories, list):
        return []
    return _real_paths(value for value in directories if isinstance(value, str) and value)


def _file_tool_denies(paths: list[str]) -> list[str]:
    """Absolute permission rules need a second leading slash; Edit denies also govern Write (probe 0.7), and the CLI
    ignores `Write(...)` rules (it warns on every launch), so none is emitted."""
    return [f'{tool}(/{path}{suffix})'
            for path in paths for tool in ('Read', 'Edit') for suffix in ('', '/**')]


def _host(url: str) -> str:
    parsed = urlparse(url)
    if not parsed.hostname:
        raise ValueError('provider URL has no host for the sandbox network allow-list')
    host = f'[{parsed.hostname}]' if ':' in parsed.hostname else parsed.hostname
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    return f'{host}:{port}'


def _mandatory_directories() -> tuple[str, str]:
    """(installed config pieces, private override directory) of the toolkit, as the launcher's own environment names
    them. A private home for the child means the child itself cannot resolve them: the launcher does it here."""
    try:
        from toolkit_config import config_dir, override_dir
        return str(config_dir()), str(override_dir())
    except Exception:   # no helper: the shipped layout
        return os.path.expanduser('~/.claude/toolkit/config'), os.path.expanduser('~/.config/claude-toolkit')


HOME_LABEL = "the user's home"


def _queue_dir() -> str:
    """The question queue as the toolkit's own scripts find it: ASK_QUEUE_DIR, else the default store."""
    return os.environ.get('ASK_QUEUE_DIR') or '~/.claude/state/ask-queue'


def _accounts_dir() -> str:
    """The test-account store as `test-account` finds it: TEST_ACCOUNTS_DIR, else the default store."""
    return os.environ.get('TEST_ACCOUNTS_DIR') or '~/.config/test-accounts'


def _vault_dir() -> str:
    """The notes vault the machine names (the `routines` piece), or '' when it names none."""
    try:
        from toolkit_config import load_checked
        value = load_checked('routines', {'vault_dir': ''}).get('vault_dir')
    except Exception:
        return ''
    return value.strip() if isinstance(value, str) else ''


CLAUDE_TEMP_LABEL = 'Claude temporary files of every session'


def claude_temp_roots() -> list[str]:
    """The per-user temporary roots of Claude Code on this machine (real paths): `<base>/claude-<uid>` for the base
    the CLI would use (`CLAUDE_CODE_TMPDIR`, else `TMPDIR`) and for `/tmp`, its default. They hold the tool output,
    task logs and scratchpads of every other session, so a reserve run may never read them; its own CLI keeps its
    temporary files in the run's temporary directory instead."""
    name = f'claude-{os.getuid()}'
    bases = [os.environ.get('CLAUDE_CODE_TMPDIR'), os.environ.get('TMPDIR'), '/tmp']
    return list(dict.fromkeys(os.path.realpath(os.path.join(base, name)) for base in bases if base))


def temporary_base() -> str:
    """A directory for the temporary directory of a run that lies in no Claude temporary root (a caller started
    from a session may have its `TMPDIR` inside one)."""
    roots = claude_temp_roots()
    for base in (tempfile.gettempdir(), '/tmp', '/var/tmp'):
        real = os.path.realpath(base)
        if os.path.isdir(real) and not any(_covers(root, real) for root in roots):
            return real
    raise ValueError('no temporary directory outside the Claude temporary roots')


RUNS_TEMP_LABEL = 'temporary files of every reserve run'
SYSTEM_TEMP_LABEL = 'system temporary directory'
SYSTEM_TEMP_DIRS = ('/tmp', '/var/tmp', '/dev/shm')
# Denied whole, with the run's own places below them re-opened (an allow-list), like the home (design D14.4).
ALLOW_LIST_ROOTS = (HOME_LABEL, RUNS_TEMP_LABEL, SYSTEM_TEMP_LABEL)


def runs_temp_root() -> str:
    """The one parent of every reserve run's temporary directory (its private home, its CLI's temporary files, its
    check's): `<base>/fallback-runs-<uid>`. It is denied whole to every run, and each run's sandbox re-opens its own
    directory only, so a run never reads the brief, home or tool output of another run, of this project or another."""
    return os.path.join(temporary_base(), f'fallback-runs-{os.getuid()}')


def run_temporary(prefix: str) -> str:
    """A new private directory for one run (or its check) under `runs_temp_root()`, created 0700 in a 0700 parent
    owned by the user; ValueError when the parent is not one."""
    root = runs_temp_root()
    try:
        os.mkdir(root, 0o700)
    except FileExistsError:
        pass
    info = os.lstat(root)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise ValueError(f'the temporary root of reserve runs is not a directory of this user: {root}')
    if stat.S_IMODE(info.st_mode) != 0o700:
        os.chmod(root, 0o700)
    return os.path.realpath(tempfile.mkdtemp(prefix=prefix, dir=root))


def mandatory_denials() -> list[tuple[str, str]]:
    """(label, real path) of what no reserve run may read of this machine, whatever its piece says (design D12).

    A reserve run is a worker of one brief: it sends the brief, the files of its worktree and the output of the
    commands the allow-list admits, and nothing else of the machine. The whole home of the user is denied to its
    Bash sandbox (an allow-list: `settings` re-opens only the worktree, its git directory, the private temporary
    directory and the tools the commands need); the locations below stay denied whatever is re-opened, and the file
    tools are denied them too. The labels are roles, never paths: they are what `doctor` and the launcher print.
    The list is the module's: no key of the machine's piece removes an entry."""
    installed, override = _mandatory_directories()
    entries = [
        (HOME_LABEL, '~'),
        ('Claude configuration directory', '~/.claude'),
        ('global instruction file', '~/.claude/CLAUDE.md'),
        ('global rules', '~/.claude/rules'),
        ('global rule details', '~/.claude/rules-detail'),
        ('memory and transcripts', '~/.claude/projects'),
        ('session history', '~/.claude/history.jsonl'),
        ('Claude login', '~/.claude/.credentials.json'),
        ('state of the machine\'s tools', '~/.claude/state'),
        ('user configuration', '~/.claude.json'),
        ('user settings', '~/.claude/settings.json'),
        ('configuration directory', '~/.config'),
        ('SSH keys', '~/.ssh'),
        ('git credentials', '~/.git-credentials'),
        ('network credentials', '~/.netrc'),
        ('package registry credentials', '~/.npmrc'),
        ('Python registry credentials', '~/.pypirc'),
        ('Rust registry credentials', '~/.cargo/credentials.toml'),
        ('old Rust registry credentials', '~/.cargo/credentials'),
        ('container registry credentials', '~/.docker'),
        ('cloud credentials', '~/.aws'),
        ('cluster credentials', '~/.kube'),
        ('signing keys', '~/.gnupg'),
        ('desktop keyrings', '~/.local/share/keyrings'),
        ('shell history', '~/.bash_history'),
        ('other shell history', '~/.zsh_history'),
        ('Python history', '~/.python_history'),
        ('installed toolkit configuration', installed),
        ('private toolkit configuration', override),
        ('fallback-mode state', paths.state_dir()),
        ('reserve runs of every project', os.path.join(paths.state_dir(), 'runs')),
        ('question queue', _queue_dir()),
        ('test-account store', _accounts_dir()),
    ]
    vault = _vault_dir()
    if vault:
        entries.append(('notes vault', vault))
    entries += [(CLAUDE_TEMP_LABEL, root) for root in claude_temp_roots()]
    try:
        entries.append((RUNS_TEMP_LABEL, runs_temp_root()))
    except ValueError:
        pass   # no temporary base at all: the launcher refuses to start before it needs one
    entries += [(SYSTEM_TEMP_LABEL, path) for path in SYSTEM_TEMP_DIRS if os.path.isdir(path)]
    return [(label, os.path.realpath(os.path.expanduser(path))) for label, path in entries]


def _covers(denied: str, path: str) -> bool:
    """Whether one denied entry closes `path`: itself, or a directory above it."""
    return path == denied or path.startswith(denied.rstrip(os.sep) + os.sep)


def _tool_closes(rules, tool: str, path: str) -> bool:
    """Whether a permission rule of `tool` closes `path`: `tool(/path)`, `tool(/path/**)`, or the same on a directory
    above it. The leading slash is the CLI's own."""
    for tool, end in ((f'{tool}(/', ')'), (f'{tool}(/', '/**)')):
        for rule in rules:
            if rule.startswith(tool) and rule.endswith(end) and _covers(rule[len(tool):-len(end)], path):
                return True
    return False


def _reopens(entry: str, path: str, home: bool) -> bool:
    """Whether an entry of `allowRead` re-opens the denied `path`: the home is re-opened only by the home itself or a
    directory above it (the worktree below it is what the allow-list is for); any other denied location by the same
    path, a path below it or a directory above it."""
    if home:
        return _covers(entry, path)
    return _covers(path, entry) or _covers(entry, path)


def context_gaps(settings: dict, mandatory=None) -> list[str]:
    """The mandatory locations that `settings`, as built for a run, leaves readable: not closed in the Bash sandbox,
    re-opened by its `allowRead`, or open to the file tools. Empty means the context of the machine cannot be read by
    the run. `mandatory` is the list of locations the settings were built with (`mandatory_denials()`), for a caller
    whose environment changed in between. The home cannot be a file-tool rule (the worktree is below it): the file
    tools are kept to the working directories instead (`blockFileToolReadsOutsideWorkingDirectories`)."""
    filesystem = settings['sandbox']['filesystem']
    denied = filesystem['denyRead']
    readable = filesystem.get('allowRead') or []
    permissions = settings['permissions']
    rules = permissions['deny']
    kept_in = permissions.get('blockFileToolReadsOutsideWorkingDirectories') is True
    gaps = []
    for label, path in (mandatory if mandatory is not None else mandatory_denials()):
        home = label in ALLOW_LIST_ROOTS
        closed = any(_covers(entry, path) for entry in denied) \
            and not any(_reopens(entry, path, home) for entry in readable)
        tools = kept_in if home else kept_in and all(_tool_closes(rules, tool, path) for tool in ('Read', 'Edit'))
        if not (closed and tools):
            gaps.append(label)
    return gaps


def _git_directories(work: str) -> list[str]:
    """The git directory and the common git directory of a worktree (a linked worktree keeps its objects and refs in
    the main checkout's), or nothing outside a repository."""
    from . import guard
    found = []
    for option in ('--absolute-git-dir', '--git-common-dir'):
        try:
            done = subprocess.run(guard.git_argv(['rev-parse', '--path-format=absolute', option]), cwd=work,
                                  capture_output=True, text=True, timeout=10, env=guard.git_environment())
        except (OSError, subprocess.SubprocessError):
            return []
        if done.returncode or not done.stdout.strip():
            return []
        found.append(os.path.realpath(done.stdout.strip()))
    return found


# Top-level entries of the common git directory a run writes legitimately: its objects, its branch, the reflogs, its own
# worktree's directory, and `packed-refs` (masking it absent makes every ref operation fatal; the refs it holds are
# recorded and put back by the runner).
GIT_WRITABLE = ('objects', 'refs', 'logs', 'worktrees', 'packed-refs')
# Denied even when absent: what git acts on in another checkout or in every one. The CLI masks an absent path with an
# empty file or directory that exists on the disk while the run works, so a name whose mere empty presence changes
# what the developer's git does there (`MERGE_HEAD`: «still merging»; `BISECT_LOG`: «bisecting»; `rebase-merge`,
# `rebase-apply`: a rebase refused; `objects/info/commit-graph`: an error on every command; `index`: fatal) is not
# masked: the runner's record moves it aside when the run creates it (design D14.2). `commondir` and `gitdir` of
# the common directory are left to the record too: a mask there breaks `git fsck`.
GIT_ABSENT_DENIALS = (
    'MERGE_MSG', 'MERGE_MODE', 'MERGE_RR', 'MERGE_AUTOSTASH', 'ORIG_HEAD', 'FETCH_HEAD', 'CHERRY_PICK_HEAD',
    'REVERT_HEAD', 'REBASE_HEAD', 'AUTO_MERGE', 'SQUASH_MSG', 'BISECT_START', 'BISECT_TERMS', 'BISECT_HEAD',
    'BISECT_EXPECTED_REV', 'shallow', 'info', 'hooks', 'config', 'config.worktree', 'modules', 'sequencer', 'rr-cache',
    'description', 'objects/info/alternates', 'objects/info/http-alternates', 'objects/info/commit-graphs')
# Of the run's own worktree directory: the pointers that say where its common directory and checkout are, and its
# own configuration.
GIT_OWN_DENIALS = ('commondir', 'gitdir', 'config.worktree')


def git_write_denials(work: str) -> list[str]:
    """What a run may not write of its repository although the CLI lets it write the common git directory (design
    D14.2): every top-level entry of the common directory but `GIT_WRITABLE`, the names of `GIT_ABSENT_DENIALS`
    whether or not they exist, the directory of every other worktree whole, the pointers of its own worktree
    directory and the worktree's `.git` pointer. Nothing for a main checkout (no reserve run works there) or outside a
    repository."""
    found = _git_directories(work)
    if len(found) != 2 or found[0] == found[1]:
        return []
    own, common = found
    denied = [os.path.join(work, '.git')]
    try:
        names = os.listdir(common)
    except OSError:
        names = []
    denied += [os.path.join(common, name) for name in sorted(names) if name not in GIT_WRITABLE]
    denied += [os.path.join(common, name) for name in GIT_ABSENT_DENIALS]
    worktrees = os.path.join(common, 'worktrees')
    try:
        others = sorted(os.listdir(worktrees))
    except OSError:
        others = []
    denied += [os.path.join(worktrees, name) for name in others
               if os.path.realpath(os.path.join(worktrees, name)) != own]
    denied += [os.path.join(own, name) for name in GIT_OWN_DENIALS]
    return list(dict.fromkeys(os.path.realpath(path) if os.path.lexists(path) else path for path in denied))


def _shebang(path: str) -> str | None:
    """The interpreter a script names on its first line (`#!/usr/bin/env node` gives `node`), or None."""
    try:
        with open(path, 'rb') as fh:
            first = fh.read(256).split(b'\n', 1)[0]
    except OSError:
        return None
    if not first.startswith(b'#!'):
        return None
    words = first[2:].decode(errors='replace').split()
    if not words:
        return None
    if os.path.basename(words[0]) == 'env':
        rest = [word for word in words[1:] if not word.startswith('-')]
        return rest[0] if rest else None
    return words[0]


def _tool_paths(names, home: str, search_path: str) -> list[str]:
    """What the allowed commands need of the home to start: the command as PATH finds it, its real file and, for a
    file in the `bin` directory of an installation (a package, a runtime), that installation; then the same for the
    interpreter a script names. A `bin` directory of the home itself (`~/bin`, `~/.local/bin`) is never opened whole:
    other files there may hold credentials."""
    found, seen, queue = [], set(), list(names)
    bare = {home, os.path.join(home, '.local')}
    while queue:
        name = queue.pop(0)
        if name in seen:
            continue
        seen.add(name)
        where = shutil.which(name, path=search_path)
        if not where:
            continue
        real = os.path.realpath(where)
        for candidate in (os.path.abspath(where), real):
            if candidate != home and _covers(home, candidate):
                found.append(candidate)
        if not _covers(home, real):
            continue
        folder = os.path.dirname(real)
        if os.path.basename(folder) == 'bin' and os.path.dirname(folder) not in bare:
            found.append(os.path.dirname(folder))
        interpreter = _shebang(real)
        if interpreter:
            queue.append(interpreter)
    return found


def settings(cfg: dict, cwd: str, temporary: str, extra_deny=(), mandatory=None, search_path=None) -> dict:
    """CLI settings whose containment keys are authoritative over every caller-supplied settings argument.
    `extra_deny` names paths the caller adds to the read denials (the credential file of the provider). `mandatory`
    is the list of locations of the machine's context to deny (`mandatory_denials()` by default). `search_path` is
    the PATH of the run, where its commands are found (the caller's own by default).

    The Bash sandbox works on an allow-list: the whole home is denied, and only the worktree, its git directories,
    the private temporary directory, the tools the allowed commands need and `sandbox.allow_read` are re-opened. No
    re-opened path may cover or lie in another denied location; the worktree, its git directories or the temporary
    directory in one raise ValueError (the launcher then refuses to start), any other entry is dropped."""
    sandbox = cfg['sandbox']
    mandatory = mandatory if mandatory is not None else mandatory_denials()
    home = dict(mandatory).get(HOME_LABEL) or os.path.realpath(os.path.expanduser('~'))
    if home == os.sep:
        raise ValueError('the home directory is the root of the filesystem; no allow-list can be built')
    roots = list(dict.fromkeys([home, *(path for label, path in mandatory if label in ALLOW_LIST_ROOTS)]))
    if os.sep in roots:
        raise ValueError('a location denied whole is the root of the filesystem; no allow-list can be built')
    # An empty entry (no credential file configured) denies nothing. The mandatory locations of the machine's context
    # are denied whatever the piece says.
    denied = list(dict.fromkeys(_real_paths(
        value for value in (*sandbox['deny_read'], *sandbox['other_checkouts'], *extra_deny,
                            *(path for _label, path in mandatory))
        if isinstance(value, str) and value.strip())))
    others = [path for path in denied if path not in roots]

    def reopening(path):
        return any(_covers(path, root) for root in roots) or any(_reopens(path, entry, False) for entry in others)

    work = os.path.realpath(cwd)
    temp = os.path.realpath(temporary)
    required = [(work, 'worktree'), *((path, 'git directory') for path in _git_directories(work)),
                (temp, 'temporary directory')]
    for path, role in required:
        if reopening(path):
            raise ValueError(f'the {role} of the run lies in, or holds, a location denied to reserve runs')
    optional = [*_tool_paths(cfg['command_allowlist'], home, search_path or os.environ.get('PATH', os.defpath)),
                *_real_paths(value for value in sandbox.get('allow_read', []) if isinstance(value, str) and value.strip())]
    readable = list(dict.fromkeys([*(path for path, _role in required),
                                   *(path for path in optional if not reopening(path))]))
    # The home and the temporary directories cannot be file-tool deny rules: the worktree and the run's temporary
    # directory lie below them. The file tools are kept to the working directories instead, and every other location
    # keeps its own rules.
    file_denied = list(dict.fromkeys([*others, *_inherited_additional_directories()]))
    providers = [_host(cfg['provider']['base_url'])]
    health = cfg['provider'].get('health_url', '')
    if health:
        health_host = _host(health)
        if health_host not in providers:
            providers.append(health_host)
    return {
        'tui': 'default',
        'permissions': {
            'additionalDirectories': [temp],
            'blockWritesOutsideWorkingDirectories': True,
            'blockFileToolReadsOutsideWorkingDirectories': True,
            'deny': _file_tool_denies(file_denied),
        },
        'sandbox': {
            'enabled': True,
            'failIfUnavailable': True,
            'autoAllowBashIfSandboxed': True,
            'allowUnsandboxedCommands': False,
            'excludedCommands': [],
            'filesystem': {
                'allowWrite': [work, temp],
                'denyWrite': git_write_denials(work),
                'denyRead': denied,
                'allowRead': readable,
            },
            'network': {'allowedDomains': [*providers, *sandbox['network_allowed_domains']]},
        },
    }
