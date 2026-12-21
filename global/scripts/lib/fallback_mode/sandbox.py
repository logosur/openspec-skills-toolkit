"""Required Linux Bash and file-tool containment for fallback CLI processes (design D13 and D15).

The CLI itself applies the Bash settings with bubblewrap and socat, and its permission rules constrain Read, Edit and
Write. This module builds both sets of restrictive settings, checks the Bash dependencies before provider work, and
keeps launch failures outside state.json so an old episode is never revived by a launcher error.
"""
from __future__ import annotations

import contextlib
import fcntl
import fnmatch
import json
import os
import re
import resource
import shutil
import stat
import subprocess
import sys
import tempfile
from urllib.parse import urlparse

from . import config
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


def absolute_path(env: dict) -> str:
    """The absolute entries of the PATH of `env`: a relative entry would resolve in the working directory, which is
    the run's clone for a reserve run."""
    return os.pathsep.join(entry for entry in env.get('PATH', os.defpath).split(os.pathsep) if os.path.isabs(entry))


def bwrap_path(env: dict) -> str | None:
    """The real path of the bubblewrap the CLI of a run will use (the first one on the absolute PATH), or None."""
    found = shutil.which('bwrap', path=absolute_path(env))
    return os.path.realpath(found) if found else None


MIB = 1 << 20
# The private temporary file systems of every sandbox of a run (design D18.9). Each has a size, so the kernel refuses
# a write past it (ENOSPC); the model's and the check's are as large as the run's configuration says, and its disk cap
# counts them. A sandbox that only reads (a probe, the export's git) gets the scratch size; a hidden directory a page.
TMPFS_MOUNTS = ('/tmp', '/var/tmp', '/dev/shm')
SCRATCH_TMPFS_BYTES = 1 * MIB
HIDDEN_TMPFS_BYTES = 4096


def tmpfs_bytes(runs_cfg: dict) -> int:
    """The size of each private temporary file system of the model's and the check's sandboxes: `runs.tmpfs_max_mib`,
    at most an eighth of `runs.disk_max_mib`, in whole pages (one at least). The three of a sandbox never take more
    than three eighths of the cap."""
    size = int(min(runs_cfg['tmpfs_max_mib'] * MIB, runs_cfg['disk_max_mib'] * MIB / 8))
    return max(4096, size - size % 4096)


def tmpfs_reserve(runs_cfg: dict) -> int:
    """What the private temporary file systems of one sandbox hold at most together: the part of the disk cap that
    the watchdog leaves to them where it cannot measure them (design D18.9)."""
    return len(TMPFS_MOUNTS) * tmpfs_bytes(runs_cfg)


def private_tmpfs(size: int) -> list[str]:
    """bubblewrap arguments for a sandbox's own `/tmp`, `/var/tmp` and `/dev/shm`, `size` bytes each at most."""
    return [arg for mount in TMPFS_MOUNTS for arg in ('--size', str(size), '--tmpfs', mount)]


def hidden_directory(path: str) -> list[str]:
    """An empty directory over `path`: a one-page tmpfs that `read_only_view` makes read-only."""
    return ['--size', str(HIDDEN_TMPFS_BYTES), '--tmpfs', path]


def read_only_view(hidden=()) -> list[str]:
    """The last mount arguments of a sandbox (design D18.9): its root and its `/dev`, file systems in memory that
    bubblewrap makes without a size, and each directory in `hidden` read-only. Only the binds the caller made
    writable and the sized private temporary file systems take a write."""
    argv = ['--remount-ro', '/', '--remount-ro', '/dev']
    for path in dict.fromkeys(hidden):
        argv += ['--remount-ro', path]
    return argv


def cap_rlimit(kind: int, soft: int, hard: int | None = None) -> tuple[int, int]:
    """Apply `resource.setrlimit(kind, (soft, hard))`, clamping both bounds to the process's current hard limit so it
    never tries to raise an existing hard cap (for instance inside a reserve run). When `hard` is omitted it equals
    `soft`; when the current hard limit is unlimited (`RLIM_INFINITY`) the requested values apply as given."""
    if hard is None:
        hard = soft
    _current_soft, current_hard = resource.getrlimit(kind)
    if current_hard != resource.RLIM_INFINITY:
        soft = current_hard if soft == resource.RLIM_INFINITY else min(soft, current_hard)
        hard = current_hard if hard == resource.RLIM_INFINITY else min(hard, current_hard)
    resource.setrlimit(kind, (soft, hard))
    return soft, hard


# Run inside a probe sandbox: whether a process there can still make a user namespace (and so mount a file system).
_USERNS_PROBE = ('import os\ntry:\n    os.unshare(os.CLONE_NEWUSER)\nexcept OSError:\n    print("refused")\n'
                 'else:\n    print("created")\n')
_USERNS_LOCKS = {}


class UsernsError(Exception):
    """bubblewrap here cannot keep a sandbox from making user namespaces."""


def userns_lock(bwrap: str) -> list[str]:
    """bubblewrap arguments that keep every process of a sandbox from making a user namespace, so it can mount no file
    system of its own (design D18.9): `--unshare-user --disable-userns` where bubblewrap supports it, none where a
    sandbox here cannot make one anyway (a host that cannot nest them). Raises UsernsError otherwise: a sandbox that
    could mount its own file systems is not started. Probed once per bubblewrap."""
    if bwrap in _USERNS_LOCKS:
        lock = _USERNS_LOCKS[bwrap]
        if isinstance(lock, UsernsError):
            raise lock
        return list(lock)
    true = shutil.which('true', path='/usr/bin:/bin') or '/bin/true'
    lock = ['--unshare-user', '--disable-userns']
    try:
        done = subprocess.run([bwrap, *lock, '--ro-bind', '/', '/', '--', true], capture_output=True, timeout=20)
        if done.returncode != 0:
            nested = subprocess.run([bwrap, '--unshare-user', '--ro-bind', '/', '/', '--',
                                     os.path.realpath(sys.executable), '-I', '-c', _USERNS_PROBE],
                                    capture_output=True, text=True, timeout=20)
            if nested.stdout.strip() == 'refused':
                lock = []
            else:
                lock = UsernsError('bubblewrap here cannot keep the check from making user namespaces '
                                   '(--disable-userns needs bubblewrap 0.8 or later, not setuid)')
    except (OSError, subprocess.SubprocessError):
        lock = UsernsError('bubblewrap could not be probed for --disable-userns')
    _USERNS_LOCKS[bwrap] = lock
    return userns_lock(bwrap)


def dependency_problem(env: dict) -> str | None:
    """None only when both sandbox dependencies exist and their startup probes succeed."""
    path = absolute_path(env)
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


def nesting_problem(env: dict) -> str | None:
    """None only when bubblewrap can start a sandbox inside another (design D18: the launcher's own sandbox holds the
    CLI, whose Bash sandbox is the inner one). A machine where nesting fails is refused: a run never starts with only
    one of the two layers. The one check of the launcher and of the tests that need both layers for real."""
    bwrap = bwrap_path(env)
    if not bwrap:
        return 'bubblewrap is not installed or not in PATH'
    true = shutil.which('true', path='/usr/bin:/bin') or '/bin/true'
    probe = outer_command([bwrap, '--die-with-parent', '--unshare-all', '--ro-bind', '/', '/', '--dev', '/dev',
                           '--proc', '/proc', '--', true], '/', [], [bwrap], bwrap=bwrap,
                          tmpfs_size=SCRATCH_TMPFS_BYTES)
    try:
        done = subprocess.run(probe, env=env, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return 'bubblewrap could not be probed for a sandbox inside another'
    if done.returncode != 0:
        return ('bubblewrap cannot start a sandbox inside another here (nested user namespaces); a reserve run needs '
                'both layers')
    return None


def preflight(env: dict) -> str | None:
    """Both checks in order: the dependencies, then nesting. The launcher runs them apart (dependencies before any
    provider work, nesting after its own configuration is validated, design D18.5)."""
    return dependency_problem(env) or nesting_problem(env)


def outer_command(command: list[str], cwd: str, writable, readable, bwrap: str,
                  interactive: bool = False, tmpfs_size: int = SCRATCH_TMPFS_BYTES, protected=(),
                  masked=()) -> list[str]:
    """The launcher's own sandbox around the whole process tree of the CLI, its hooks included (design D18, lever 2):
    the run's view of the system on an empty root (`system_view_args`), fresh `/proc`, `/dev` and temporary
    directories, every namespace unshared, the network too, and of the rest of the machine only `readable`
    (read-only) and `writable` (read-write), by their real paths. Nothing the CLI or a hook starts reaches the home,
    the developer's repositories, another run or a service of the host: the sandbox's network is a loopback of its
    own (no abstract socket of the desktop, no local daemon). The CLI reaches its provider through the socket the
    launcher serves in a writable directory (`netrelay`). Its root and `/dev` are read-only and its temporary
    directories are `tmpfs_size` bytes each (design D18.9): nothing it writes outside `writable` grows past them.
    It cannot forbid user namespaces: the CLI's own sandbox needs one. `protected` names paths inside a writable one
    that stay read-only (a clone's `.git`): they are bound last, since a later mount covers an earlier one. `masked`
    holds (source, path) pairs: `path` shows `source` instead of what the disk has, read-only. Both are empty by
    default, and then the command is the one without them."""
    argv = [bwrap, '--die-with-parent', '--unshare-all',
            *system_view_args(), '--dev', '/dev', '--proc', '/proc', *private_tmpfs(tmpfs_size)]
    if not interactive:
        argv.append('--new-session')
    for path in sorted(dict.fromkeys(os.path.realpath(p) for p in readable if p and os.path.exists(p)), key=len):
        argv += ['--ro-bind', path, path]
    for path in sorted(dict.fromkeys(os.path.realpath(p) for p in writable if p), key=len):
        argv += ['--bind', path, path]
    for path in sorted(dict.fromkeys(os.path.realpath(p) for p in protected if p), key=len):
        argv += ['--ro-bind', path, path]   # one that does not exist stops the sandbox: it is never left writable
    for source, path in masked:
        argv += ['--ro-bind', source, path]
    return [*argv, *read_only_view(), '--chdir', os.path.realpath(cwd), '--', *command]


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


def _git_write_denies(work: str) -> list[str]:
    """File-tool rules that keep every git directory out of the run's writes (design D18): the clone's own `.git` by
    its absolute path and any `.git` at any depth of the work tree by pattern. Edit rules also govern Write."""
    return [f'Edit(/{os.path.join(work, ".git")})', f'Edit(/{os.path.join(work, ".git")}/**)',
            'Edit(**/.git)', 'Edit(**/.git/**)']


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
SYSTEM_VIEW_LABEL = "system path outside a run's view"
# Denied whole, with the run's own places below them re-opened (an allow-list), like the home (design D14.4, D16.5).
ALLOW_LIST_ROOTS = (HOME_LABEL, RUNS_TEMP_LABEL, SYSTEM_TEMP_LABEL, SYSTEM_VIEW_LABEL)

# The read view of a run (design D16.5): of the system, a run's commands, its export and its check see only these
# top-level entries (`/tmp` is the run's own temporary directory, `/proc` and `/dev` are made by each sandbox) and,
# of `/etc`, the entries these patterns name. Every other entry is hidden: the home and every other user's, `/root`,
# `/mnt`, `/media`, `/srv`, `/opt`, `/var`, `/run`, `/snap`, `/sys`, `/boot`, and in `/etc` among others `passwd` and
# `group` (their fields name the owner), `hostname`, `machine-id`, `fstab`, network and share configurations.
ROOT_VIEW = ('usr', 'bin', 'sbin', 'lib', 'lib32', 'lib64', 'libx32', 'etc', 'proc', 'dev', 'tmp')
ETC_VIEW = (
    'ld.so.cache', 'ld.so.conf', 'ld.so.conf.d', 'alternatives', 'nsswitch.conf', 'host.conf', 'hosts',
    'resolv.conf', 'gai.conf', 'services', 'protocols', 'networks', 'ssl', 'ca-certificates', 'ca-certificates.conf',
    'pki', 'crypto-policies', 'gnutls', 'localtime', 'timezone', 'locale.alias', 'locale.conf', 'mime.types', 'magic',
    'magic.mime', 'bash.bashrc', 'inputrc', 'shells', 'terminfo', 'os-release', 'lsb-release', 'debian_version',
    'fonts', 'python3', 'python3.*', 'perl', 'php', 'php*', 'java', 'java-*',
)
# What `doctor` checks is outside the view, by name (design D16.5).
VIEW_PROBES = ('/home', '/root', '/mnt', '/media', '/srv', '/opt', '/var', '/run')
SYSTEM_ROOT = os.sep
ETC = '/etc'


def _etc_shown(name: str) -> bool:
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in ETC_VIEW)


def _listing(directory: str) -> list[str]:
    try:
        return sorted(os.listdir(directory))
    except OSError:
        return []


def system_view_denials() -> list[str]:
    """Every entry of `/` and of `/etc` outside a run's view, as real paths, symbolic links left out: a link is never
    denied (its real path would deny its target) and leads nowhere when its target is hidden (design D16.5)."""
    hidden = []
    for directory, shown in ((SYSTEM_ROOT, lambda name: name in ROOT_VIEW), (ETC, _etc_shown)):
        for name in _listing(directory):
            path = os.path.join(directory, name)
            if shown(name) or os.path.islink(path):
                continue
            hidden.append(path)
    return hidden


def in_system_view(path: str) -> bool:
    """Whether `path` lies in what `system_view_args` shows of the system."""
    parts = os.path.normpath(path).strip(os.sep).split(os.sep)
    if not parts or not parts[0] or parts[0] not in ROOT_VIEW or parts[0] in ('proc', 'dev', 'tmp'):
        return False
    return parts[0] != 'etc' or (len(parts) > 1 and _etc_shown(parts[1]))


def system_view_args() -> list[str]:
    """bubblewrap arguments that build a run's view of the system on an empty root (design D16.5): the top-level
    entries of `ROOT_VIEW` and the entries of `/etc` that `ETC_VIEW` names, read-only, links kept as links. `/proc`,
    `/dev` and the temporary directories are the caller's."""
    argv = []
    for name in ROOT_VIEW:
        path = os.path.join(SYSTEM_ROOT, name)
        if name in ('etc', 'proc', 'dev', 'tmp'):
            continue
        if os.path.islink(path):
            argv += ['--symlink', os.readlink(path), path]
        elif os.path.isdir(path):
            argv += ['--ro-bind', path, path]
    argv += ['--dir', ETC]
    for name in _listing(ETC):
        path = os.path.join(ETC, name)
        if not _etc_shown(name) or name == 'hosts':
            continue
        if os.path.islink(path):
            target = os.path.realpath(path)
            if name in RESOLVED_LINKS and not in_system_view(target) and os.path.isfile(target):
                argv += ['--ro-bind', target, path]   # its target lies in a hidden place (`/run`)
            else:
                argv += ['--symlink', os.readlink(path), path]
        elif os.path.exists(path):
            argv += ['--ro-bind', path, path]
    # A synthetic hosts file (design D17.8): the machine's names the run of the export or the check never sees.
    argv += ['--ro-bind', synthetic_hosts(), os.path.join(ETC, 'hosts')]
    return argv


# Entries of `/etc` shown as the file their link names when that file lies outside the view: the resolver's
# configuration is a link into `/run` on a machine with systemd-resolved, and the CLI of a run must reach its provider.
RESOLVED_LINKS = ('resolv.conf',)
SYNTHETIC_HOSTS = '127.0.0.1\tlocalhost\n::1\tlocalhost ip6-localhost ip6-loopback\n'


def synthetic_hosts() -> str:
    """The path of the synthetic hosts file the export's and the check's sandboxes show as `/etc/hosts`: `localhost`
    only, kept in the run temporaries' root (0700, this user's), rewritten when its content differs."""
    root = runs_temp_root()
    try:
        os.mkdir(root, 0o700)
    except FileExistsError:
        pass
    info = os.lstat(root)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise ValueError(f'the temporary root of reserve runs is not a directory of this user: {root}')
    path = os.path.join(root, 'hosts')
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd) as fh:
            if fh.read(4096) == SYNTHETIC_HOSTS and stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
                return path
    except OSError:
        pass
    handle, temporary = tempfile.mkstemp(prefix='.hosts-', dir=root)
    with os.fdopen(handle, 'w') as fh:
        fh.write(SYNTHETIC_HOSTS)
    os.chmod(temporary, 0o644)
    os.replace(temporary, path)
    return path


def runs_temp_root() -> str:
    """The one parent of every reserve run's temporary directory (its private home, its CLI's temporary files, its
    check's): `<base>/fallback-runs-<uid>`. It is denied whole to every run, and each run's sandbox re-opens its own
    directory only, so a run never reads the brief, home or tool output of another run, of this project or another."""
    return os.path.join(temporary_base(), f'fallback-runs-{os.getuid()}')


def run_temporary(prefix: str) -> str:
    """A new private directory for one run (or its check) under `runs_temp_root()`, created 0700 in a 0700 parent
    owned by the user and held by this process until `remove_tree` (design D18.9); ValueError when the parent is not
    one."""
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
    path = os.path.realpath(tempfile.mkdtemp(prefix=prefix, dir=root))
    try:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError as exc:
        raise ValueError(f'cannot hold the new temporary directory: {exc}') from exc
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        os.close(fd)
        raise ValueError(f'cannot hold the new temporary directory: {exc}') from exc
    _HELD[path] = fd
    return path


# The temporary directories this process made, each held by an exclusive lock on an open descriptor of it (closed on
# exec, so no child holds it): the lock goes when the process ends however it ends, and a directory nobody holds is
# one no living process uses (design D18.9).
_HELD: dict[str, int] = {}


def writable_directory(path: str) -> bool:
    """Make the directory `path` itself (never a link's target) readable, writable and searchable by its owner: a
    descriptor opened with `O_PATH | O_NOFOLLOW | O_DIRECTORY` names that directory only (it opens even when the
    run left it mode 000), and the change goes through that descriptor's `/proc/self/fd` entry."""
    try:
        fd = os.open(path, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return False
    try:
        os.chmod(f'/proc/self/fd/{fd}', 0o700)
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


def _widen_entry(name: str, parent: int) -> None:
    """Give the directory `name` of the directory open as `parent` its owner's read, write and search permissions,
    through an `O_PATH` descriptor of that entry itself (a link is never followed). A failure is left to the step
    that needs the permissions."""
    try:
        fd = os.open(name, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent)
    except OSError:
        return
    try:
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            os.chmod(f'/proc/self/fd/{fd}', 0o700)
    except OSError:
        pass
    finally:
        os.close(fd)


def _unlink_files(current: int, skip: set) -> list[str]:
    """One pass over the directory open as `current`: every entry that is not a directory is removed, and the names
    of its subdirectories are returned to be emptied in turn. What cannot be removed joins `skip`."""
    subdirectories = []
    with os.scandir(current) as listing:
        for entry in listing:
            if entry.name in skip:
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    subdirectories.append(entry.name)
                else:
                    os.unlink(entry.name, dir_fd=current)
            except OSError:
                skip.add(entry.name)
    return subdirectories


def _empty_directory(top: int) -> bool:
    """Remove everything below the directory open as `top`, at any depth and whatever modes the run left, without
    recursion (review nine, major B: a chain of a thousand directories overflowed `rmtree`'s stack) and with one
    descriptor open at a time (a deep chain would pass the descriptor limit): a link is never followed and another
    file system is never entered (a mount point stays, as with `rm --one-file-system`). The way back up goes through
    `..`, checked against the directory it left. What cannot be removed is skipped once, never retried in a loop.
    Each directory is listed once for its subdirectories, which are kept by name, and once more when they are done
    (review ten, minor 2: listing it again after each one made a wide directory take quadratic time). True when the
    directory is empty."""
    device = os.fstat(top).st_dev
    current, skip, pending = os.dup(top), set(), None
    # for each directory below `top` we are in: its name, its parent's skipped names, its parent's subdirectories
    # still to empty (when none is left, the parent is listed again) and its parent's id
    path = []
    try:
        while True:
            if not pending:
                # first listing, or the last one once its subdirectories are done: anything new is emptied as well
                pending = _unlink_files(current, skip)
                if pending:
                    continue
                if not path:
                    return not skip
                name, parent_skip, parent_pending, parent_id = path.pop()
                left = bool(skip)
                parent = os.open('..', _DIRECTORY_FLAGS, dir_fd=current)
                os.close(current)
                current, skip, pending = parent, parent_skip, parent_pending
                here = os.fstat(current)
                if (here.st_dev, here.st_ino) != parent_id:
                    return False   # moved while it was being removed: nothing more is touched
                if left:
                    skip.add(name)
                    continue
                try:
                    os.rmdir(name, dir_fd=current)
                except OSError:
                    skip.add(name)
                continue
            sub = pending.pop()
            if sub in skip:
                continue
            _widen_entry(sub, current)
            try:
                child = os.open(sub, _DIRECTORY_FLAGS, dir_fd=current)
            except FileNotFoundError:
                continue   # gone since it was listed: nothing left to remove
            except OSError:
                skip.add(sub)
                continue
            if os.fstat(child).st_dev != device:
                os.close(child)
                skip.add(sub)
                continue
            here = os.fstat(current)
            path.append((sub, skip, pending, (here.st_dev, here.st_ino)))
            os.close(current)
            current, skip, pending = child, set(), None
    finally:
        os.close(current)


def remove_tree(path: str) -> bool:
    """Remove the directory `path` and everything in it, never through a link, whatever modes and depth the run left
    (design D15.7, D18.9), and drop this process's hold on it. True when it is gone. It never raises: what stays is
    reported by the result, and the caller's cleanup goes on (review nine, major B)."""
    try:
        for _attempt in range(3):
            if not os.path.lexists(path):
                break
            try:
                if os.path.islink(path) or not os.path.isdir(path):
                    os.unlink(path)
                    continue
                writable_directory(path)
                fd = os.open(path, _DIRECTORY_FLAGS)
                try:
                    _empty_directory(fd)
                finally:
                    os.close(fd)
                os.rmdir(path)
            except Exception:
                continue
    finally:
        fd = _HELD.pop(path, None)
        if fd is not None:
            os.close(fd)
    return not os.path.lexists(path)


def sweep_temporary(path: str) -> bool | None:
    """Remove a run temporary directory that no living process holds: None (and nothing touched) while its maker
    holds it, else whether it is gone. The lock is taken without waiting and kept while it is removed. The directory
    is opened as itself (`O_PATH`, a link is never followed) and widened before it is opened for the lock: a run
    that left it mode 000 does not keep it on the disk (review nine, minor A)."""
    try:
        handle = os.open(path, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return not os.path.lexists(path)
    itself, mode = f'/proc/self/fd/{handle}', None
    try:
        try:
            fd = os.open(itself, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        except PermissionError:
            try:
                mode = stat.S_IMODE(os.fstat(handle).st_mode)
                os.chmod(itself, 0o700)
                fd = os.open(itself, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            except OSError:
                return False
        except OSError:
            return not os.path.lexists(path)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            if mode is not None:   # its maker holds it: it gets back the modes it had
                with contextlib.suppress(OSError):
                    os.chmod(itself, mode)
            os.close(fd)
            return None
    finally:
        os.close(handle)
    try:
        return remove_tree(path)
    finally:
        os.close(fd)


# The launcher's own temporary directory (the CLI's private home and its `TMPDIR`). A queued run's carries the run id,
# so the runner's disk watchdog finds it and counts it with the clone (design D18). The check's carries it too, and
# the runner removes both when the phase ends; the queue sweeps what a killed process left (design D18.9).
CLI_TEMPORARY_PREFIX = 'fallback-cli-'
CHECK_TEMPORARY_PREFIX = 'fallback-check-'
_RUN_ID = re.compile(r'^\d{8}-\d{6}-[0-9a-f]{6}$')
_RUN_ID_LENGTH = 22


def check_temporary_prefix(run_id: str = '') -> str:
    """The prefix of a check's temporary directory: `fallback-check-<run id>-` for a queued run, else the bare one."""
    return f'{CHECK_TEMPORARY_PREFIX}{run_id}-' if _RUN_ID.match(run_id or '') else CHECK_TEMPORARY_PREFIX


def temporary_run_id(name: str) -> str:
    """The run id a launcher or check temporary directory's name carries, or ''."""
    for prefix in (CLI_TEMPORARY_PREFIX, CHECK_TEMPORARY_PREFIX):
        if name.startswith(prefix):
            tag = name[len(prefix):len(prefix) + _RUN_ID_LENGTH]
            if _RUN_ID.match(tag) and name[len(prefix) + _RUN_ID_LENGTH:len(prefix) + _RUN_ID_LENGTH + 1] == '-':
                return tag
    return ''


def cli_temporary_prefix(run_id: str = '') -> str:
    """The prefix of the launcher's temporary directory: `fallback-cli-<run id>-` for a queued run, else the bare one."""
    return f'{CLI_TEMPORARY_PREFIX}{run_id}-' if _RUN_ID.match(run_id or '') else CLI_TEMPORARY_PREFIX


def cli_temporaries(run_id: str) -> list[str]:
    """The launcher temporary directories of a queued run that exist now (real directories, never a link)."""
    if not _RUN_ID.match(run_id or ''):
        return []
    root = runs_temp_root()
    prefix = cli_temporary_prefix(run_id)
    try:
        names = os.listdir(root)
    except OSError:
        return []
    found = []
    for name in sorted(names):
        path = os.path.join(root, name)
        try:
            if name.startswith(prefix) and stat.S_ISDIR(os.lstat(path).st_mode):
                found.append(path)
        except OSError:
            continue
    return found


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
    found = [(label, os.path.realpath(os.path.expanduser(path))) for label, path in entries]
    # Already real paths, never links: a link's real path would deny its target (design D16.5).
    return found + [(SYSTEM_VIEW_LABEL, path) for path in system_view_denials()]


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


def _tool_paths(names, home: str, search_path: str, roots=()) -> list[str]:
    """What the allowed commands need of a location denied whole (the home, a hidden system entry such as `/opt`) to
    start: the command as PATH finds it, its real file and, for a file in the `bin` directory of an installation (a
    package, a runtime), that installation; then the same for the interpreter a script names. A `bin` directory of
    the home itself (`~/bin`, `~/.local/bin`) or of a root is never opened whole: other files there may hold
    credentials."""
    found, seen, queue = [], set(), list(names)
    roots = [root for root in dict.fromkeys([home, *roots]) if root != os.sep]
    bare = {*roots, os.path.join(home, '.local')}

    def under(path):
        return any(path != root and _covers(root, path) for root in roots)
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
            if under(candidate):
                found.append(candidate)
        if not under(real):
            continue
        folder = os.path.dirname(real)
        if os.path.basename(folder) == 'bin' and os.path.dirname(folder) not in bare:
            found.append(os.path.dirname(folder))
        interpreter = _shebang(real)
        if interpreter:
            queue.append(interpreter)
    return found


def settings(cfg: dict, cwd: str, temporary: str, extra_deny=(), mandatory=None, search_path=None,
             clone: bool = False) -> dict:
    """CLI settings whose containment keys are authoritative over every caller-supplied settings argument.
    `extra_deny` names paths the caller adds to the read denials (the credential file of the provider). `mandatory`
    is the list of locations of the machine's context to deny (`mandatory_denials()` by default). `search_path` is
    the PATH of the run, where its commands are found (the caller's own by default).

    The Bash sandbox works on an allow-list: the whole home is denied, and only the worktree (the run's private
    clone, its git directory inside it), the private temporary directory, the tools the allowed commands need and
    `sandbox.allow_read` are re-opened. No re-opened path may cover or lie in another denied location; the worktree
    or the temporary directory in one raise ValueError (the launcher then refuses to start), any other entry is
    dropped.

    `clone` names `cwd` a run's private clone (design D18): its `.git` is then denied to every write of the shell and
    the file tools, and so is any `.git` below it for the file tools. It is never set for a session outside a clone,
    where a denied path that does not exist would be masked on the disk."""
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
    # A run works in a private clone whose git directory lies inside it (design D15): no git directory is looked up,
    # so no git runs in a directory the run may have written.
    required = [(work, 'worktree'), (temp, 'temporary directory')]
    for path, role in required:
        if reopening(path):
            raise ValueError(f'the {role} of the run lies in, or holds, a location denied to reserve runs')
    optional = [*_tool_paths(cfg['command_allowlist'], home, search_path or os.environ.get('PATH', os.defpath),
                             roots),
                *_real_paths(value for value in sandbox.get('allow_read', []) if isinstance(value, str) and value.strip())]
    readable = list(dict.fromkeys([*(path for path, _role in required),
                                   *(path for path in optional if not reopening(path))]))
    # The home and the temporary directories cannot be file-tool deny rules: the worktree and the run's temporary
    # directory lie below them. The file tools are kept to the working directories instead, and every other location
    # keeps its own rules.
    file_denied = list(dict.fromkeys([*others, *_inherited_additional_directories()]))
    providers = [_host(config.provider_base_url(cfg['provider']))]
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
            'deny': [*_file_tool_denies(file_denied), *(_git_write_denies(work) if clone else [])],
        },
        'sandbox': {
            'enabled': True,
            'failIfUnavailable': True,
            'autoAllowBashIfSandboxed': True,
            'allowUnsandboxedCommands': False,
            'excludedCommands': [],
            'filesystem': {
                'allowWrite': [work, temp],
                **({'denyWrite': [os.path.join(work, '.git')]} if clone else {}),
                'denyRead': denied,
                'allowRead': readable,
            },
            'network': {'allowedDomains': [*providers, *sandbox['network_allowed_domains']]},
        },
    }
