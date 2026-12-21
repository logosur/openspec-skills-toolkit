"""A repository of its own for each reserve run (design D15, D17, D18).

A run never sees the developer's repository. Before the model starts, the runner clones the run's branch (what the
developer or the supervisor published there, never a run's unreviewed output) into a private directory under the run
temporaries' root without a checkout, measures its tree and checks it out only inside bubblewrap (`prepare`); the
model edits its work tree there, and the clone's git directory is read-only to it (design D18). Afterwards the runner
builds, inside bubblewrap and in a scratch git directory of its own, exactly one commit from the final work tree: the
reviewed base as its only parent, the repository's identity recorded before the model started and the message the run
wrote (`export`). Nothing of the clone's own refs, objects, hooks or configuration is used, so no git state a run
could plant is ever read on the host. The pack of that one commit enters the developer's repository through
`index-pack --strict` in a quarantine, its object set must equal exactly what the commit adds to the base, the new
objects are measured and the commit checked from its raw objects, and only then do the objects join the store under
one quarantine ref, `refs/fallback/<run>/<n>` (`import_pack`); the pack and the clone are removed (`settle`,
`destroy`). No branch moves, no checkout is written and nothing is pushed: the supervisor reviews the quarantine ref
and publishes it (design D17).
"""
from __future__ import annotations

import fnmatch
import os
import re
import resource
import signal
import shutil
import stat
import subprocess
import tempfile
import threading
import time

from . import guard as G
from . import runs
from . import sandbox as B

RECORD = 'isolation.json'
VERSION = 1
CLONE_TIMEOUT_S = 600
EXPORT_TIMEOUT_S = 300
IMPORT_TIMEOUT_S = 600
EXPORT_MAX_BYTES = 512 * 1024 * 1024
# index-pack reads a pack the run made (design D16.7): its memory, CPU time and input are bounded, one thread, small
# pack windows and delta cache, so a delta bomb ends in an error and not in the runner's memory.
INDEX_PACK_MEMORY = 2 * 1024 * 1024 * 1024
INDEX_PACK_CPU_S = 300
INDEX_PACK_CONFIG = ('core.packedGitLimit=256m', 'core.packedGitWindowSize=32m', 'core.deltaBaseCacheLimit=64m',
                     'pack.threads=1', 'core.bigFileThreshold=64m')
# Tree objects are read whole while a tree is measured: none may be larger than this, nor nested deeper.
TREE_MAX_BYTES = 4 * 1024 * 1024
TREE_MAX_DEPTH = 64
# The quarantine namespace of imported runs (design D17.1).
QUARANTINE_PREFIX = 'refs/fallback'
# Paths the CLI loads as configuration: a new commit that touches one is never imported (design D17.3).
CONFIG_DIRECTORIES = ('.claude',)
CONFIG_NAMES = ('.mcp.json', 'claude.local.md')
# What another engine loads as configuration, refused for the runs of that engine only (design D9 of
# `fallback-opencode-engine`). A run of the Claude engine that adds one of these paths is imported as before.
ENGINE_CONFIG_DIRECTORIES = {'opencode': ('.opencode',)}
ENGINE_CONFIG_NAMES = {'opencode': ('opencode.json', 'opencode.jsonc')}
# The project's own rules, read from the reviewed base commit for the run's system prompt (design D17.3).
INSTRUCTION_MAX_BYTES = 256 * 1024
INSTRUCTIONS_MAX_BYTES = 1024 * 1024
MIB = 1024 * 1024
# What the supervisor reviews before anything of a run is checked out or executed (design D16.2): what git and the
# hook managers read as configuration, and what every later agent session of the project trusts once checked out.
REVIEW_NAMES = ('.gitattributes', '.gitmodules', '.lfsconfig', '.pre-commit-config.yaml', '.pre-commit-hooks.yaml',
                '.mcp.json', '.envrc', 'CLAUDE.md', 'CLAUDE.local.md', 'AGENTS.md', '.gitconfig', '.huskyrc')
REVIEW_PATTERNS = ('lefthook*.yml', 'lefthook*.yaml', '.lefthook*', 'lefthook*.json', 'lefthook*.toml')
REVIEW_DIRECTORIES = ('.githooks', '.husky', 'hooks', '.claude', '.cursor', '.vscode', '.devcontainer', '.lefthook')
PACK = 'export.pack'
TIP = 'export.tip'
# A run does not commit (design D18): it writes the message of its one commit to this file at the top of its work
# tree, and the export builds the commit from the final work tree with the file left out.
MESSAGE_FILE = '.fallback-commit-message'
MESSAGE_MAX_BYTES = 16 * 1024
# The export's own git state, beside the clone in the run's private directory: an index and an object directory
# that the run never could write (the clone's objects are its alternate).
SCRATCH = 'export'
# The commands of the export run with this PATH only: a tool under the home would be hidden in its sandbox.
EXPORT_PATH = '/usr/local/bin:/usr/bin:/bin'


class IsolationError(Exception):
    """The run's repository cannot be made, read or imported; the caller fails the run closed."""


def record_path(run_id: str) -> str:
    return os.path.join(runs.run_dir(run_id), RECORD)


def load(run_id: str) -> dict | None:
    """The record `prepare` wrote for the run, or None."""
    try:
        data = runs.read_json(record_path(run_id))
    except Exception:
        return None
    return data if isinstance(data, dict) and data.get('version') == VERSION else None


def attempt_of(data: dict) -> int:
    """Which attempt of its run a run's metadata describes: the refusals for credit it has had (design D6)."""
    attempts = data.get('attempts')
    return attempts if isinstance(attempts, int) and not isinstance(attempts, bool) else 0


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _name(project: str) -> str:
    name = re.sub(r'[^A-Za-z0-9._-]', '-', os.path.basename(os.path.normpath(project or '')) or '')
    return name.lstrip('.-') or 'repository'


def _caps(cfg: dict | None) -> dict:
    runs_cfg = (cfg or {}).get('runs') or {}
    from . import config as C
    defaults = C.DEFAULTS['runs']
    return {key: int(runs_cfg.get(key) or defaults[key]) for key in
            ('import_max_blob_mib', 'import_max_growth_mib', 'import_max_growth_entries', 'checkout_max_mib',
             'checkout_max_entries', 'disk_max_mib', 'disk_min_free_mib')}


def free_bytes(path: str) -> int:
    """The bytes an unprivileged process may still write on the file system of `path`."""
    info = os.statvfs(path)
    return info.f_bavail * info.f_frsize


def used_entries(path: str) -> int:
    """The files and directories (inodes) in use on the file system of `path` (0 where it keeps no count)."""
    info = os.statvfs(path)
    return info.f_files - info.f_ffree


def need_space(path: str, wanted: int, caps: dict, what: str) -> None:
    """Refuse `what` unless the file system of `path` keeps `runs.disk_min_free_mib` free after `wanted` more bytes
    (design D18: no quota exists without root, so every step that writes checks first)."""
    floor = caps['disk_min_free_mib'] * MIB
    free = free_bytes(path)
    if free < wanted + floor:
        raise IsolationError(f'{what} needs {(wanted + floor) // MIB} MiB free and {free // MIB} MiB are left')


def prepare(run_id: str, data: dict, cfg: dict | None = None) -> dict:
    """Clone the run's branch into a new private directory and record where (design D15.1, D17.2, D17.4). The
    developer's queued worktree is read with hardened git; nothing of it is written. The clone is made without a
    checkout; its tree is measured against `runs.checkout_max_*` and checked out only inside bubblewrap. Raises
    IsolationError; a directory already made is removed again."""
    work, branch = data['cwd'], data['branch']
    caps = _caps(cfg)
    try:
        git_dir, common = G.git_dirs(work)
        base = G.rev_parse(common, f'refs/heads/{branch}')
        if not base:
            raise IsolationError(f'the branch {branch!r} has no commit')
        algorithm = G.git_output(['rev-parse', '--show-object-format'], git_dir=common) or 'sha1'
    except G.GuardError as exc:
        raise IsolationError(f'cannot read the repository of the run: {exc}') from None
    with TreeReader(common, {}) as reader:
        tree_bytes, _entries = reader.measure(f'{base}^{{tree}}', caps['checkout_max_mib'] * MIB,
                                              caps['checkout_max_entries'], 'the tree of the branch')
    identity = G.identity(work)
    # the clone's objects and its checkout, and what the run may still write there (design D18)
    need_space(B.temporary_base(), 2 * tree_bytes + caps['disk_max_mib'] * MIB, caps, 'the private clone of the run')
    try:
        root = B.run_temporary('fallback-repo-')
    except (ValueError, OSError) as exc:
        raise IsolationError(f'cannot make the private directory of the run: {exc}') from None
    clone = os.path.join(root, _name(data.get('project') or work))
    record = {'version': VERSION, 'run': run_id, 'common': common, 'git_dir': git_dir, 'worktree': work,
              'branch': branch, 'base': base, 'identity': list(identity), 'object_format': algorithm, 'root': root,
              'clone': clone, 'attempt': attempt_of(data)}
    # What the import must know of the run's engine, never a credential: the engine and the provider's name.
    engine = _engine_of(cfg)
    if engine != 'claude':
        record.update(engine=engine, provider=data.get('provider') or '')
    runs.write_json(record_path(run_id), record)
    try:
        # Objects and refs only: no file of the tree is written outside the sandbox (design D17.4).
        G.git_output(['clone', '--quiet', '--no-local', '--no-hardlinks', '--no-checkout', '--single-branch',
                      '--branch', branch, '--no-tags', '--template=', common, clone], cwd=root,
                     timeout=CLONE_TIMEOUT_S, extra={'GIT_ALLOW_PROTOCOL': 'file'})
        inner = os.path.join(clone, '.git')
        G.git_output(['remote', 'remove', 'origin'], git_dir=inner)
        if identity != ('', ''):
            G.git_output(['config', 'user.name', identity[0]], git_dir=inner)
            G.git_output(['config', 'user.email', identity[1]], git_dir=inner)
        head = G.git_output(['symbolic-ref', 'HEAD'], git_dir=inner)
        if head != f'refs/heads/{branch}' or G.rev_parse(inner, 'HEAD') != base:
            raise IsolationError('the private clone does not start at the tip of the branch')
        checkout(record, caps['checkout_max_mib'] * MIB)
    except (G.GuardError, IsolationError, OSError, subprocess.SubprocessError) as exc:
        destroy(record)
        raise IsolationError(f'cannot clone the branch of the run: {exc}') from None
    return record


def _engine_of(cfg: dict | None) -> str:
    """The engine of the provider `cfg` stands for (`claude` for a plain configuration or when it cannot be told)."""
    try:
        from . import config as C
        provider = (cfg or {}).get('provider')
        return C.engine_of(provider) if isinstance(provider, dict) else 'claude'
    except Exception:
        return 'claude'


def checkout(record: dict, max_file_bytes: int) -> None:
    """Write the clone's work tree from its `HEAD` inside bubblewrap (design D17.4): the clone is the only writable
    place, git is hardened, every file is bounded by `max_file_bytes` and the whole step by a timeout."""
    argv, env = export_command(record, ['read-tree', '--reset', '-u', 'HEAD'], writable=True)

    def limits():
        B.cap_rlimit(resource.RLIMIT_FSIZE, max_file_bytes)
    done = subprocess.run(argv, env=env, capture_output=True, timeout=CLONE_TIMEOUT_S, preexec_fn=limits)
    if done.returncode:
        raise IsolationError('the branch cannot be checked out in its sandbox: '
                             + done.stderr.decode(errors='replace').strip()[-G.ERROR_TAIL:])


# ------------------------------------------------------------------ export, inside a sandbox

def _hide(path: str, hidden: list[str]) -> list[str]:
    if os.path.isdir(path) and not os.path.islink(path):
        hidden.append(path)
        return B.hidden_directory(path)
    if os.path.lexists(path):
        return ['--ro-bind', '/dev/null', path]
    return []


def export_command(record: dict, git_args: list[str], bwrap: str | None = None,
                   writable: bool = False, scratch: str | None = None) -> tuple[list[str], dict]:
    """(argv, environment) of one git command on the run's clone inside bubblewrap (design D15.4): no network, `/`
    read-only, the home, the temporary directories and every mandatory denial hidden, the clone read-only with its
    `objects/info` (alternates, commit-graph) emptied, and only the hardened git variables in the environment.
    `writable` binds the clone read-write and names its work tree: `prepare`'s checkout (design D17.4). `scratch`
    names the export's own directory (design D18): bound read-write, it holds the index and the object directory git
    writes, the clone's objects are its alternate and the clone's work tree is read, never written."""
    # bubblewrap from the system directories only: the export must not run a program the caller's PATH names.
    bwrap = bwrap or shutil.which('bwrap', path=EXPORT_PATH)
    if not bwrap:
        raise IsolationError('bubblewrap is not installed: the run\'s repository is not read without it')
    clone = record['clone']
    inner = os.path.join(clone, '.git')
    if not _inside(os.path.realpath(clone), os.path.realpath(record['root'])) or os.path.islink(clone) \
            or not os.path.isdir(clone):
        raise IsolationError('the private clone of the run is not where it was made')
    # git follows a `.git` file (`gitdir: …`) named by GIT_DIR, and bubblewrap a symlink: either would read a git
    # directory of the run's choosing, past the emptied `objects/info`. Only real directories are read.
    for path in (inner, os.path.join(inner, 'objects')):
        try:
            real_directory = stat.S_ISDIR(os.lstat(path).st_mode)
        except OSError:
            real_directory = False
        if not real_directory:
            raise IsolationError(f'{os.path.relpath(path, clone)} of the run\'s clone is not a directory')
    info = os.path.join(inner, 'objects', 'info')
    if os.path.lexists(info) and (os.path.islink(info) or not os.path.isdir(info)):
        raise IsolationError('objects/info of the run\'s clone is not a directory')
    # The run's view of the system on an empty root (design D16.5): nothing of the home, `/mnt`, `/var`, `/run` or
    # the rest of `/etc` exists here, so nothing needs hiding but a denied location inside what is shown.
    # Only the toolkit's own git runs here: its temporary directories get the scratch size, and its root, `/dev` and
    # every hidden directory are read-only (design D18.9).
    argv = [bwrap, '--die-with-parent', '--new-session', '--unshare-all', *B.system_view_args(), '--dev', '/dev',
            '--proc', '/proc', *B.private_tmpfs(B.SCRATCH_TMPFS_BYTES)]
    hidden = []
    for _label, path in sorted(B.mandatory_denials(), key=lambda item: len(item[1])):
        if B.in_system_view(path):
            argv += _hide(path, hidden)
    argv += ['--bind' if writable else '--ro-bind', clone, clone]
    if os.path.isdir(info):
        hidden.append(info)
        argv += B.hidden_directory(info)
    env = {key: value for key, value in G.git_environment(inner, inner).items()
           if key.startswith('GIT_') or key in ('LANG', 'LC_ALL')}
    env.update(PATH=EXPORT_PATH, HOME='/tmp', LC_ALL='C')
    if writable:
        env['GIT_WORK_TREE'] = clone
    if scratch:
        real = os.path.realpath(scratch)
        if not _inside(real, os.path.realpath(record['root'])) or _inside(real, os.path.realpath(clone)):
            raise IsolationError('the export\'s own directory is not beside the clone')
        argv += ['--bind', real, real]
        env.update(GIT_WORK_TREE=clone, GIT_INDEX_FILE=os.path.join(real, 'index'),
                   GIT_OBJECT_DIRECTORY=os.path.join(real, 'objects'),
                   GIT_ALTERNATE_OBJECT_DIRECTORIES=os.path.join(inner, 'objects'))
    argv += [*B.read_only_view(hidden), '--chdir', clone if (writable or scratch) else '/', '--',
             *G.git_argv(git_args)]
    return argv, env


def _exit_reason(code: int) -> str:
    """`exit N`, or the signal that ended the process (a size or time limit says which)."""
    if code < 0:
        try:
            return 'killed by ' + signal.Signals(-code).name
        except ValueError:
            return f'killed by signal {-code}'
    if code > 128:
        try:
            return f'exit {code}: {signal.Signals(code - 128).name} in the sandbox'
        except ValueError:
            pass
    return f'exit {code}'


def _limit_size():
    B.cap_rlimit(resource.RLIMIT_FSIZE, EXPORT_MAX_BYTES)


def _printable(text: str, limit: int = 80) -> str:
    """A name the run chose, safe for a log line: only plain characters, cut to `limit`."""
    return re.sub(r'[^A-Za-z0-9._/+-]', '?', text)[:limit]


def read_message(clone: str, run_id: str) -> str:
    """The message of the run's one commit (design D18): `MESSAGE_FILE` at the top of the work tree, opened without
    following a link, a regular file of at most `MESSAGE_MAX_BYTES`, strict UTF-8 with no control character but a
    newline or a tab. Without the file, a message that names the run. Anything else refuses the export."""
    try:
        fd = os.open(os.path.join(clone, MESSAGE_FILE), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return f'Fallback run {run_id}\n'
    except OSError:
        raise IsolationError(f'{MESSAGE_FILE} is not a regular file') from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise IsolationError(f'{MESSAGE_FILE} is not a regular file')
        data = os.read(fd, MESSAGE_MAX_BYTES + 1)
    finally:
        os.close(fd)
    if len(data) > MESSAGE_MAX_BYTES:
        raise IsolationError(f'{MESSAGE_FILE} is larger than {MESSAGE_MAX_BYTES} bytes')
    try:
        text = data.decode('utf-8').replace('\r\n', '\n')
    except UnicodeDecodeError:
        raise IsolationError(f'{MESSAGE_FILE} is not UTF-8') from None
    if re.search(r'[\x00-\x08\x0b-\x1f\x7f\u0080-\u009f\u2028\u2029\u202a-\u202e\u2066-\u2069]', text):
        raise IsolationError(f'{MESSAGE_FILE} holds a control character')
    text = '\n'.join(line.rstrip() for line in text.strip().splitlines())
    return (text or f'Fallback run {run_id}') + '\n'


def _work_tree_size(clone: str, caps: dict) -> int:
    """Walk the run's work tree before git reads it (design D18), never through a link: refuse a nested git
    directory or git file of any kind, a special file, a file larger than `runs.import_max_blob_mib`, and a tree past
    the checkout bound plus the allowed growth. Returns its bytes."""
    blob_cap = caps['import_max_blob_mib'] * MIB
    bytes_cap = (caps['checkout_max_mib'] + caps['import_max_growth_mib']) * MIB
    entries_cap = caps['checkout_max_entries'] + caps['import_max_growth_entries']
    total = entries = 0
    pending = ['']
    while pending:
        relative = pending.pop()
        with os.scandir(os.path.join(clone, relative)) as listing:
            for entry in listing:
                path = os.path.join(relative, entry.name)
                if not relative and entry.name == '.git':
                    continue
                if entry.name.rstrip(' .').casefold() == '.git' or entry.name.casefold() == 'git~1':
                    raise IsolationError(f'the work tree holds a git directory or file of its own: {_printable(path)}')
                entries += 1
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISDIR(info.st_mode):
                    pending.append(path)
                elif stat.S_ISREG(info.st_mode):
                    if info.st_size > blob_cap:
                        raise IsolationError(f'the run wrote a file of {info.st_size // MIB} MiB; the limit is '
                                             f'{caps["import_max_blob_mib"]} MiB')
                    total += info.st_size
                elif not stat.S_ISLNK(info.st_mode):
                    raise IsolationError(f'the work tree holds a special file: {_printable(path)}')
                if total > bytes_cap or entries > entries_cap:
                    raise IsolationError(f'the work tree expands past {bytes_cap // MIB} MiB or {entries_cap} entries')
    return total


# What the runner keeps of the output of an export git (design D18): the last bytes of each stream, read as they come,
# so a git that writes without end costs no memory past them.
EXPORT_STREAM_MAX_BYTES = 64 * 1024


def _drain(stream, kept: list, cap: int) -> None:
    """Read `stream` to its end, keeping its last `cap` bytes in `kept`."""
    tail = b''
    for chunk in iter(lambda: stream.read(65536), b''):
        tail = (tail + chunk)[-cap:]
    kept.append(tail)


def _feed(stream, data: bytes) -> None:
    try:
        stream.write(data)
    except BrokenPipeError:
        pass
    finally:
        try:
            stream.close()
        except BrokenPipeError:
            pass


def _export_git(record: dict, scratch: str, git_args: list[str], timeout: int = EXPORT_TIMEOUT_S,
                stdin=None, stdout=None) -> str:
    argv, env = export_command(record, git_args, scratch=scratch)
    process = subprocess.Popen(argv, env=env, stdin=subprocess.PIPE if stdin is not None else None,
                               stdout=stdout if stdout is not None else subprocess.PIPE, stderr=subprocess.PIPE,
                               preexec_fn=_limit_size)
    out, err = [], []
    threads = [threading.Thread(target=_drain, args=(process.stderr, err, EXPORT_STREAM_MAX_BYTES), daemon=True)]
    if stdout is None:
        threads.append(threading.Thread(target=_drain, args=(process.stdout, out, EXPORT_STREAM_MAX_BYTES),
                                        daemon=True))
    if stdin is not None:
        threads.append(threading.Thread(target=_feed, args=(process.stdin, stdin), daemon=True))
    for thread in threads:
        thread.start()
    try:
        code = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        raise
    finally:
        for thread in threads:
            thread.join(timeout=10)
        if not any(thread.is_alive() for thread in threads):
            for stream in (process.stdout, process.stderr):
                if stream is not None:
                    stream.close()
    if code:
        raise IsolationError(f'git {git_args[0] if git_args[0] != "-c" else "pack-objects"} failed in the export '
                             f'sandbox ({_exit_reason(code)}): '
                             + b''.join(err).decode(errors='replace').strip()[-200:])
    return b''.join(out).decode(errors='replace').strip() if stdout is None else ''


def drop_leftovers(record: dict) -> list[str]:
    """Remove from the clone of a run of the opencode engine what a killed launcher left behind: the empty stand-ins it
    lays over the engine's configuration paths (`.opencode`, `opencode.json`, `opencode.jsonc`) so that the client
    cannot load the clone's own. Only an empty directory or an empty ordinary file, and only a path that the reviewed
    base does not track: anything the run itself wrote there stays, and the import refuses it. The names removed."""
    if record.get('engine') != 'opencode':
        return []
    gone = []
    for name in ('.opencode', 'opencode.json', 'opencode.jsonc'):
        path = os.path.join(record['clone'], name)
        try:
            mode = os.lstat(path).st_mode
            empty = (not os.listdir(path)) if stat.S_ISDIR(mode) else (stat.S_ISREG(mode) and os.lstat(path).st_size == 0)
            if not empty or G.git_output(['ls-tree', '--name-only', record['base'], '--', name],
                                         git_dir=record['common']):
                continue
            os.rmdir(path) if stat.S_ISDIR(mode) else os.unlink(path)
            gone.append(name)
        except (OSError, G.GuardError):
            continue
    return gone


def export(record: dict, out_dir: str, cfg: dict | None = None) -> dict:
    """The one commit of the run and a pack of its objects (design D18). The run never commits: inside the export
    sandbox git reads the clone's final work tree into an index of the export's own, starting from the reviewed base,
    writes its tree and one commit whose only parent is the base, with the identity the runner recorded in the clone
    and the run's message file, and packs the objects that commit adds. Nothing of the clone's refs, history or
    packs is read: a commit, a ref, a pack or a bitmap the run could have planted never reaches the export.
    {'tip', 'pack', 'error'}: `tip` is the base when the work tree did not change."""
    found = {'tip': None, 'pack': None, 'error': None}
    hexlen = 64 if record.get('object_format') == 'sha256' else 40
    caps = _caps(cfg)
    base = record['base']
    try:
        export_command(record, ['version'])   # the clone is where it was made, its git directory a real one
        clone = record['clone']
        message = read_message(clone, record.get('run') or '')
        size = _work_tree_size(clone, caps)
        need_space(out_dir, 2 * size, caps, 'the export of the run')
        scratch = os.path.join(record['root'], SCRATCH)
        if os.path.lexists(scratch):
            B.remove_tree(scratch)   # an export whose settler died before it ended (the eleventh review)
        os.mkdir(scratch, 0o700)
        os.mkdir(os.path.join(scratch, 'objects'), 0o700)
        fd = os.open(os.path.join(scratch, 'message'), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            fh.write(message)
        _export_git(record, scratch, ['read-tree', base])
        _export_git(record, scratch, ['add', '--all', '--', '.', f':(top,exclude){MESSAGE_FILE}'])
        tree = _export_git(record, scratch, ['write-tree'])
        if not re.fullmatch(rf'[0-9a-f]{{{hexlen}}}', tree):
            raise IsolationError('the export wrote no tree')
        if tree == _export_git(record, scratch, ['rev-parse', '--verify', '--quiet', f'{base}^{{tree}}']):
            tip = base
        else:
            tip = _export_git(record, scratch, ['commit-tree', tree, '-p', base, '-F',
                                                os.path.join(scratch, 'message')])
            if not re.fullmatch(rf'[0-9a-f]{{{hexlen}}}', tip):
                raise IsolationError('the export wrote no commit')
        found['tip'] = tip
        with open(os.path.join(out_dir, TIP), 'w') as fh:
            fh.write(tip + '\n')
        if tip == base:
            return found
        path = os.path.join(out_dir, PACK)
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            # no thin pack, no bitmap and no multi-pack index: exactly the objects the one commit adds (design D18)
            _export_git(record, scratch, ['-c', 'pack.useBitmaps=false', '-c', 'core.multiPackIndex=false',
                                          '-c', 'pack.writeBitmapHashCache=false', 'pack-objects', '--stdout',
                                          '--revs', '--delta-base-offset', '-q'],
                        stdin=f'{tip}\n^{base}\n'.encode(), stdout=fd)
            os.fsync(fd)   # on the disk before the mark `exported` says it is there (the twelfth review)
        finally:
            os.close(fd)
        found['pack'] = path
    except (IsolationError, OSError, subprocess.SubprocessError) as exc:
        found['error'] = str(exc)[:300]
    return found


# ------------------------------------------------------------------ import into the developer's repository

# The quarantine directories of the import, in the developer's object store: `<prefix><run>+<random>` (a run id holds
# no `+`). Git's own `tmp_objdir-` sweep (`git prune`) still finds them.
QUARANTINE_DIR_PREFIX = 'tmp_objdir-fallback-'


def _quarantine(common: str, run_id: str) -> tuple[str, dict]:
    """A new quarantine for the import of `run_id`, after removing the ones a settler of the same run left when it
    died during its import (the twelfth review): only one process at a time settles a run (`claim_lost`), so they are
    no living process's. Never another run's, a link, nor one git made."""
    objects = os.path.join(common, 'objects')
    own = f'{QUARANTINE_DIR_PREFIX}{run_id}+' if _run_name(run_id) else None
    if own:
        with os.scandir(objects) as entries:
            left = [entry.path for entry in entries
                    if entry.name.startswith(own) and entry.is_dir(follow_symlinks=False)]
        for path in left:
            B.remove_tree(path)
    quarantine = tempfile.mkdtemp(prefix=own or QUARANTINE_DIR_PREFIX, dir=objects)
    os.mkdir(os.path.join(quarantine, 'pack'))
    return quarantine, {'GIT_OBJECT_DIRECTORY': quarantine, 'GIT_ALTERNATE_OBJECT_DIRECTORIES': objects,
                        'GIT_QUARANTINE_PATH': quarantine}


def _bounded():
    B.cap_rlimit(resource.RLIMIT_AS, INDEX_PACK_MEMORY)
    B.cap_rlimit(resource.RLIMIT_CPU, INDEX_PACK_CPU_S)


def index_pack_argv() -> list[str]:
    options = []
    for value in INDEX_PACK_CONFIG:
        options += ['-c', value]
    return G.git_argv([*options, 'index-pack', '--stdin', '--strict', '--threads=1',
                       f'--max-input-size={EXPORT_MAX_BYTES}'])


def _index_pack(common: str, pack: str, extra: dict) -> None:
    env = G.git_environment(common, common)
    env.update(extra)
    fd = os.open(pack, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise IsolationError('the exported pack is not a regular file')
        if os.fstat(fd).st_size > EXPORT_MAX_BYTES:
            raise IsolationError('the exported pack is larger than the export allows')
        done = subprocess.run(index_pack_argv(), stdin=fd, capture_output=True, env=env, timeout=IMPORT_TIMEOUT_S,
                              preexec_fn=_bounded)
    finally:
        os.close(fd)
    if done.returncode:
        raise IsolationError('git refused the run\'s objects: '
                             + (done.stderr.decode(errors='replace').strip()[-G.ERROR_TAIL:]
                                or f'index-pack ended with status {done.returncode}'))


def _review_directories(common: str, worktree: str) -> list[str]:
    """The hook directories to review: the usual ones and the in-tree path the developer's own `core.hooksPath` names
    (read from his configuration files only, never from anything the run wrote)."""
    found = list(REVIEW_DIRECTORIES)
    for source in (['--file', os.path.join(common, 'config')], ['--global']):
        try:
            value = G.git_output(['config', *source, '--get', 'core.hooksPath'], global_config=True)
        except G.GuardError:
            continue
        if not value:
            continue
        if os.path.isabs(value):
            if not worktree or not _inside(os.path.normpath(value), os.path.normpath(worktree)):
                continue
            value = os.path.relpath(os.path.normpath(value), os.path.normpath(worktree))
        value = os.path.normpath(value).strip(os.sep)
        if value and not value.startswith('..') and value != '.':
            found.append(value)
    return list(dict.fromkeys(found))


def _needs_review(path: str, directories: list[str]) -> bool:
    name = os.path.basename(path)
    if name in REVIEW_NAMES or any(fnmatch.fnmatchcase(name, pattern) for pattern in REVIEW_PATTERNS):
        return True
    parts = path.split('/')
    for directory in directories:
        if '/' in directory:
            if path == directory or path.startswith(directory + '/'):
                return True
        elif directory in parts[:-1]:
            return True
    return False


def changed_paths(common: str, commits: list[str], extra: dict) -> list[tuple[str, str, str]]:
    """(status, new mode, path) of every path each commit of `commits` changes against each of its parents (a merge
    against every parent, so it cannot hide a change; a root commit against nothing), read with hardened git in the
    quarantine view: raw output only, no textconv and no filter."""
    return [(status, mode, path) for status, mode, path, _blob in _raw_changes(common, commits, extra)]


def _raw_changes(common: str, commits: list[str], extra: dict) -> list[tuple[str, str, str, str]]:
    """`changed_paths` with the new object's name as a fourth field."""
    if not commits:
        return []
    env = dict(G.git_environment(common, common), **extra)
    done = subprocess.run(G.git_argv(['diff-tree', '--stdin', '-r', '-m', '--root', '--no-renames', '--raw', '-z',
                                      '--no-commit-id', '--no-textconv', '--no-ext-diff']),
                          input=('\n'.join(commits) + '\n').encode(), capture_output=True, env=env,
                          timeout=IMPORT_TIMEOUT_S)
    if done.returncode:
        raise IsolationError('the run\'s changes cannot be listed: '
                             + done.stderr.decode(errors='replace').strip()[-G.ERROR_TAIL:])
    fields = done.stdout.split(b'\0')
    found, index = [], 0
    while index < len(fields) - 1:
        meta = fields[index].decode(errors='replace')
        if not meta.startswith(':'):
            index += 1
            continue
        words = meta[1:].split()
        path = fields[index + 1].decode(errors='replace')
        index += 2
        if len(words) >= 5:
            found.append((words[4][:1], words[1], path, words[3]))
    return found


def _submodule(path: str) -> bool:
    name = os.path.basename(path).lower().rstrip(' .')
    return name == '.gitmodules' or name.startswith('gitmod~')


def _folded(name: str) -> str:
    return name.casefold().rstrip(' .')


def config_paths(engine: str = 'claude') -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(directories, file names) a run of `engine` has loaded as configuration: the Claude CLI's always, and the
    engine's own besides."""
    return (CONFIG_DIRECTORIES + ENGINE_CONFIG_DIRECTORIES.get(engine, ()),
            CONFIG_NAMES + ENGINE_CONFIG_NAMES.get(engine, ()))


def loads_as_config(path: str, engine: str = 'claude') -> bool:
    """Whether the CLI would load `path` of a work tree as configuration (design D17.3): anything under a `.claude`
    directory at any depth, a `.mcp.json` or a `CLAUDE.local.md`; for a run of the opencode engine also anything
    under `.opencode`, an `opencode.json` and an `opencode.jsonc`. Names are compared case-insensitively, trailing
    dots and spaces ignored."""
    directories, names = config_paths(engine)
    parts = [_folded(part) for part in path.split('/')]
    return any(part in directories for part in parts[:-1]) or parts[-1] in directories or parts[-1] in names


def import_checks(record: dict, commits: list[str], extra: dict) -> list[str]:
    """The paths the supervisor reviews before anything of the run is checked out (design D16.2). Raises
    IsolationError when a new commit adds or changes a submodule: a gitlink or a `.gitmodules` (design D16.6), or
    adds, changes or deletes a path the CLI loads as configuration (design D17.3)."""
    review, refused, config = [], [], []
    engine = record.get('engine') or 'claude'
    directories = _review_directories(record['common'], record.get('worktree') or '')
    for status, mode, path in changed_paths(record['common'], commits, extra):
        if status != 'D' and (mode == '160000' or _submodule(path)):
            refused.append(path)
        if loads_as_config(path, engine):
            config.append(path)
        if _needs_review(path, directories):
            review.append(path)
    if refused:
        raise IsolationError('the run added or changed a submodule (a gitlink or a .gitmodules), which is never '
                             'imported: ' + ', '.join(sorted(set(refused))[:5]))
    if config:
        shown = ('.claude/, .mcp.json, CLAUDE.local.md' if engine == 'claude' else
                 '.claude/, .mcp.json, CLAUDE.local.md, ' + ', '.join(
                     [d + '/' for d in ENGINE_CONFIG_DIRECTORIES.get(engine, ())] + list(ENGINE_CONFIG_NAMES.get(engine, ()))))
        raise IsolationError(f'the run touched a path the CLI loads as configuration ({shown}), which is never '
                             'imported: ' + ', '.join(sorted(set(config))[:5]))
    return sorted(set(review))


class TreeReader:
    """Measures trees and objects of a repository with two long-lived hardened `cat-file` processes, bounded like
    `index-pack` (memory, CPU) and by a deadline (design D17.4). `extra` names an object directory in quarantine."""

    def __init__(self, common: str, extra: dict, timeout: int = IMPORT_TIMEOUT_S):
        self.env = dict(G.git_environment(common, common), **(extra or {}))
        self.deadline = time.monotonic() + timeout
        self.memo: dict[str, tuple[int, int]] = {}
        self.sizes: dict[str, tuple[str, int]] = {}
        self.check = self.batch = None

    def __enter__(self):
        options = {'stdin': subprocess.PIPE, 'stdout': subprocess.PIPE, 'stderr': subprocess.DEVNULL,
                   'env': self.env, 'preexec_fn': _bounded}
        self.check = subprocess.Popen(G.git_argv(['cat-file', '--batch-check']), **options)
        self.batch = subprocess.Popen(G.git_argv(['cat-file', '--batch']), **options)
        return self

    def __exit__(self, *_exc):
        for process in (self.check, self.batch):
            if process is None:
                continue
            try:
                process.stdin.close()
            except OSError:
                pass
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            process.stdout.close()
        return False

    def _tick(self):
        if time.monotonic() > self.deadline:
            raise IsolationError('measuring the run\'s objects took too long')

    def info(self, name: str) -> tuple[str, int]:
        """(type, size) of an object, from its header only."""
        if name in self.sizes:
            return self.sizes[name]
        self._tick()
        self.check.stdin.write(name.encode() + b'\n')
        self.check.stdin.flush()
        words = self.check.stdout.readline().decode(errors='replace').split()
        if len(words) != 3 or not words[2].isdigit():
            raise IsolationError(f'the object {name[:12]} cannot be read')
        self.sizes[name] = (words[1], int(words[2]))
        return self.sizes[name]

    def tree(self, name: str) -> bytes:
        kind, size = self.info(name)
        if kind != 'tree':
            raise IsolationError(f'{name[:12]} is not a tree')
        if size > TREE_MAX_BYTES:
            raise IsolationError(f'a tree of the run holds more than {TREE_MAX_BYTES} bytes of entries')
        self._tick()
        self.batch.stdin.write(name.encode() + b'\n')
        self.batch.stdin.flush()
        header = self.batch.stdout.readline().split()
        if len(header) != 3 or header[1] != b'tree' or int(header[2]) != size:
            raise IsolationError(f'the tree {name[:12]} cannot be read')
        content = self.batch.stdout.read(size + 1)
        return content[:size]

    def content(self, name: str, kind: str) -> bytes:
        """The whole content of the object `name`, which must be of type `kind` (its size is bounded by the import's
        own limits, checked before this is called)."""
        found, size = self.info(name)
        if found != kind:
            raise IsolationError(f'{name[:12]} is not a {kind}')
        self._tick()
        self.batch.stdin.write(name.encode() + b'\n')
        self.batch.stdin.flush()
        header = self.batch.stdout.readline().split()
        if len(header) != 3 or int(header[2]) != size:
            raise IsolationError(f'the object {name[:12]} cannot be read')
        return self.batch.stdout.read(size + 1)[:size]

    def expanded(self, name: str, bytes_cap: int, entries_cap: int, depth: int = 0) -> tuple[int, int]:
        """(blob bytes, entries) a checkout of tree `name` writes, counted with multiplicity: a blob or a subtree
        named n times counts n times. Every tree object is read once. Raises IsolationError past either cap (the
        caller's whole budget), past `TREE_MAX_DEPTH` or past the deadline."""
        if name in self.memo:
            return self.memo[name]
        if depth > TREE_MAX_DEPTH:
            raise IsolationError(f'a tree of the run is nested deeper than {TREE_MAX_DEPTH} levels')
        content, offset, total, entries = self.tree(name), 0, 0, 0
        width = 32 if len(name) == 64 else 20
        while offset < len(content):
            space = content.index(b' ', offset)
            nul = content.index(b'\0', space)
            mode = content[offset:space]
            child = content[nul + 1:nul + 1 + width].hex()
            offset = nul + 1 + width
            entries += 1
            if mode in (b'40000', b'040000'):
                more, count = self.expanded(child, bytes_cap, entries_cap, depth + 1)
                total, entries = total + more, entries + count
            elif mode != b'160000':
                total += self.info(child)[1]
            if total > bytes_cap or entries > entries_cap:
                raise TreeTooLarge(total, entries)
        self.memo[name] = (total, entries)
        return total, entries

    def measure(self, name: str, bytes_cap: int, entries_cap: int, what: str) -> tuple[int, int]:
        try:
            return self.expanded(self.resolve(name), bytes_cap, entries_cap)
        except TreeTooLarge:
            raise IsolationError(f'{what} expands past {bytes_cap // MIB} MiB or {entries_cap} entries') from None

    def resolve(self, name: str) -> str:
        done = subprocess.run(G.git_argv(['rev-parse', '--verify', '--quiet', name]), capture_output=True,
                              env=self.env, timeout=60)
        found = done.stdout.decode(errors='replace').strip()
        if done.returncode or not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', found):
            raise IsolationError(f'{name[:60]} names no object')
        return found


class TreeTooLarge(Exception):
    def __init__(self, total: int, entries: int):
        super().__init__(total, entries)
        self.total, self.entries = total, entries


def measure_new_objects(common: str, base: str, tip: str, commits: list[str], extra: dict, caps: dict) -> None:
    """Refuse the run's objects, while they are still in quarantine, when a new blob is larger than
    `runs.import_max_blob_mib` or when a new commit's tree grows past the base tree by more than
    `runs.import_max_growth_mib` of blob bytes or `runs.import_max_growth_entries` entries (design D17.4)."""
    blob_cap = caps['import_max_blob_mib'] * MIB
    listing = subprocess.Popen(G.git_argv(['rev-list', '--objects', '--no-object-names', tip, f'^{base}']),
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               env=dict(G.git_environment(common, common), **extra), preexec_fn=_bounded)
    try:
        with TreeReader(common, extra) as reader:
            for line in listing.stdout:
                name = line.decode(errors='replace').strip()
                if not name:
                    continue
                kind, size = reader.info(name)
                if kind == 'blob' and size > blob_cap:
                    raise IsolationError(f'the run added a file of {size // MIB} MiB; the limit is '
                                         f'{caps["import_max_blob_mib"]} MiB')
            base_bytes, base_entries = reader.measure(f'{base}^{{tree}}', caps['checkout_max_mib'] * MIB,
                                                      caps['checkout_max_entries'], 'the tree the run started from')
            bytes_cap = base_bytes + caps['import_max_growth_mib'] * MIB
            entries_cap = base_entries + caps['import_max_growth_entries']
            for commit in commits:
                reader.measure(f'{commit}^{{tree}}', bytes_cap, entries_cap,
                               f'the tree of the run\'s commit {commit[:12]} (its growth over the starting tree)')
    finally:
        if listing.poll() is None:
            listing.kill()
        listing.wait()
        listing.stdout.close()
    if listing.returncode not in (0, -9):
        raise IsolationError('the run\'s new objects cannot be listed')


def credential_of(record: dict, cfg: dict | None) -> tuple[str | None, str | None]:
    """(value, problem) of the credential a run of a non-Claude engine could hold, read afresh from the provider's token
    file (the record holds only the provider's name, never the value). (None, None) when the run's provider is
    configured with no credential file: there is nothing to look for. (None, reason) when it names one that cannot be
    read now: the run cannot be searched, so it is not imported. The reason never holds a value."""
    from . import config as C
    from . import redact as R
    try:
        cfg = cfg if cfg is not None else C.load()
        name = record.get('provider') or ''
        if name and name not in C.names(cfg):   # renamed or removed since the run started: its key is not known here
            return None, 'the credential of the run\'s provider cannot be read to search the run for it'
        if name and C.explicit(cfg):
            cfg = C.for_provider(cfg, name)
        if R.token_file(cfg) is None:
            return None, None
        value = R.secret(cfg)
    except Exception:
        return None, 'the credential of the run\'s provider cannot be read to search the run for it'
    if not value:
        return None, 'the credential of the run\'s provider cannot be read to search the run for it'
    return value, None


def credential_in_work(common: str, tip: str, base: str, commits: list[str], extra: dict, value: str) -> str | None:
    """Why a run must not be imported because it holds the credential `value`, or None (OE5): the value in the commit
    message, in a name of a path the commit changes (a file or a directory) or in the content of an object it adds,
    text or binary. The reason names the file, never the value; a name that holds the value is not repeated."""
    needle = value.encode()
    with TreeReader(common, extra) as reader:
        for commit in commits:
            if needle in reader.content(commit, 'commit'):   # the message and the identity lines of the commit
                return 'the commit message of the run holds the credential'
        changes = _raw_changes(common, commits, extra)
        for _status, _mode, path, _blob in changes:
            if needle in path.encode(errors='replace'):
                return 'a file name of the run holds the credential'
        listing = subprocess.run(G.git_argv(['rev-list', '--objects', '--no-object-names', tip, f'^{base}']),
                                 capture_output=True, env=dict(G.git_environment(common, common), **extra),
                                 timeout=IMPORT_TIMEOUT_S, preexec_fn=_bounded)
        if listing.returncode:
            raise IsolationError('the run\'s new objects cannot be listed')
        named = {blob: path for _status, mode, path, blob in changes if mode != '160000'}
        for name in listing.stdout.decode(errors='replace').split():
            kind, _size = reader.info(name)
            if kind == 'blob' and needle in reader.content(name, 'blob'):
                shown = _printable(named.get(name, ''))
                return f'the file {shown} holds the credential' if shown else 'a file of the run holds the credential'
    return None


def _pack_names(quarantine: str, algorithm: str) -> set[str]:
    """Every object the one pack in quarantine holds, from its index."""
    indexes = [name for name in os.listdir(os.path.join(quarantine, 'pack')) if name.endswith('.idx')]
    if len(indexes) != 1:
        raise IsolationError('the run\'s objects did not arrive as one pack')
    with open(os.path.join(quarantine, 'pack', indexes[0]), 'rb') as fh:
        done = subprocess.run(G.git_argv(['show-index', f'--object-format={algorithm}']), stdin=fh,
                              capture_output=True, env=G.git_environment(), timeout=IMPORT_TIMEOUT_S,
                              preexec_fn=_bounded)
    if done.returncode:
        raise IsolationError('the index of the run\'s pack cannot be read')
    return {line.split()[1] for line in done.stdout.decode(errors='replace').splitlines() if len(line.split()) > 1}


def exact_objects(common: str, record: dict, tip: str, quarantine: str, extra: dict) -> None:
    """Refuse the run's pack unless it is exactly one commit whose only parent is the reviewed base and the objects
    that commit adds, nothing more (design D18): no other commit, no object unreachable from it, no object the
    developer's store already reaches from the base."""
    base = record['base']
    env = dict(G.git_environment(common, common), **extra)
    parents = subprocess.run(G.git_argv(['rev-list', '--parents', '-n', '1', tip]), capture_output=True, env=env,
                             timeout=IMPORT_TIMEOUT_S, preexec_fn=_bounded)
    if parents.returncode or parents.stdout.decode(errors='replace').split() != [tip, base]:
        raise IsolationError('the run\'s commit does not have the reviewed base as its only parent')
    listing = subprocess.run(G.git_argv(['rev-list', '--objects', '--no-object-names', tip, f'^{base}']),
                             capture_output=True, env=env, timeout=IMPORT_TIMEOUT_S, preexec_fn=_bounded)
    if listing.returncode:
        raise IsolationError('the run\'s new objects cannot be listed')
    reachable = set(listing.stdout.decode(errors='replace').split())
    packed = _pack_names(quarantine, record.get('object_format') or 'sha1')
    if packed != reachable:
        raise IsolationError(f'the run\'s pack holds {len(packed - reachable)} object(s) its commit does not add '
                             f'and lacks {len(reachable - packed)}')


def _run_name(run_id) -> bool:
    """Whether `run_id` can name a quarantine ref and a quarantine directory."""
    return isinstance(run_id, str) and bool(re.fullmatch(r'[0-9A-Za-z][0-9A-Za-z._-]{0,79}', run_id)) \
        and '..' not in run_id and not run_id.endswith(('.lock', '.'))


def _quarantine_ref(common: str, run_id: str) -> str:
    """The next free quarantine ref of the run: `refs/fallback/<run>/<n>` (design D17.1)."""
    if not _run_name(run_id):
        raise IsolationError('the run id cannot name a quarantine ref')
    prefix = f'{QUARANTINE_PREFIX}/{run_id}/'
    taken = G.git_output(['for-each-ref', '--format=%(refname)', prefix], git_dir=common).split()
    numbers = [int(name[len(prefix):]) for name in taken if name[len(prefix):].isdigit()]
    return f'{prefix}{max(numbers, default=0) + 1}'


def _sync_ref(common: str, ref: str) -> None:
    """Flush a ref just written to the disk, whatever version of git wrote it, before the mark `removing` records
    it (the twelfth review): its loose file and each directory from it up to the repository's, the packed refs, and
    a reftable stack. Best effort: the ref exists, and a failed flush must not report it as not imported."""
    names = [os.path.join(common, *ref.split('/')), os.path.join(common, 'packed-refs')]
    reftable = os.path.join(common, 'reftable')
    if os.path.isdir(reftable) and not os.path.islink(reftable):
        names += [os.path.join(reftable, name) for name in os.listdir(reftable)]
    directories = [reftable]
    directory = os.path.dirname(names[0])
    while _inside(directory, common):
        directories.append(directory)
        if os.path.normpath(directory) == os.path.normpath(common):
            break
        directory = os.path.dirname(directory)
    for path in names:
        try:
            if os.path.isfile(path) and not os.path.islink(path):
                _fsync(path)
        except OSError:
            pass
    for path in directories:
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                _fsync(path, directory=True)
        except OSError:
            pass


def import_pack(record: dict, exported: dict, cfg: dict | None = None) -> dict:
    """Store the run's verified commits under a quarantine ref of the developer's repository (design D15.5, D17.1).
    {'imported', 'head_after', 'quarantine_ref', 'new_commits', 'authorship', 'error', 'review_paths'}: `authorship`
    lists the commits that break the authorship rule, `error` why nothing was imported otherwise, `head_after` the
    run's tip, `review_paths` what the supervisor reviews first (design D16.2). No branch, no `HEAD` and no work tree
    moves, and nothing is pushed: the supervisor publishes the quarantine ref after reviewing it."""
    common, base = record['common'], record['base']
    found = {'imported': False, 'head_after': None, 'quarantine_ref': None, 'new_commits': [], 'authorship': [],
             'error': None, 'review_paths': []}
    if exported.get('error'):
        found['error'] = f'export: {exported["error"]}'
        return found
    tip = exported.get('tip')
    if not tip:
        found['error'] = 'export: no tip'
        return found
    if tip == base:
        found.update(imported=True, head_after=base)
        return found
    quarantine = None
    try:
        need_space(os.path.join(common, 'objects'), 2 * os.path.getsize(exported['pack']), _caps(cfg),
                   'the import of the run')
        quarantine, extra = _quarantine(common, record.get('run') or '')
        _index_pack(common, exported['pack'], extra)
        if G.rev_parse(common, tip, extra=extra) != tip:
            raise IsolationError('the exported tip is not a commit of the pack')
        ancestor = subprocess.run(G.git_argv(['merge-base', '--is-ancestor', base, tip]), capture_output=True,
                                  env=dict(G.git_environment(common, common), **extra), timeout=IMPORT_TIMEOUT_S,
                                  preexec_fn=_bounded)
        if ancestor.returncode:
            raise IsolationError('the run rewrote the history its branch started from')
        found['new_commits'] = G.rev_list(common, [tip], [base], timeout=IMPORT_TIMEOUT_S, extra=extra)
        if found['new_commits'] != [tip]:
            raise IsolationError('the run\'s export is not one commit')
        exact_objects(common, record, tip, quarantine, extra)
        measure_new_objects(common, base, tip, found['new_commits'], extra, _caps(cfg))
        if (record.get('engine') or 'claude') != 'claude':
            # The engine's process held the credential in its environment, so the work is searched for it before
            # anything joins the store (OE5, design D3 of `fallback-opencode-engine`).
            value, problem = credential_of(record, cfg)
            if problem:
                raise IsolationError(problem)
            if value:
                held = credential_in_work(common, tip, base, found['new_commits'], extra, value)
                if held:
                    raise IsolationError(held)
        found['authorship'] = G.authorship_of(None, [tip], [base], tuple(record.get('identity') or ('', '')),
                                              git_dir=common, timeout=IMPORT_TIMEOUT_S, extra=extra)
        if found['authorship']:
            return found
        found['review_paths'] = import_checks(record, found['new_commits'], extra)
        ref = _quarantine_ref(common, record.get('run') or '')
        pack_dir = os.path.join(common, 'objects', 'pack')
        incoming = os.path.join(quarantine, 'pack')
        moved = sorted(os.listdir(incoming), key=lambda item: (item.endswith('.idx'), item))
        for name in moved:
            os.rename(os.path.join(incoming, name), os.path.join(pack_dir, name))
        # the objects are on the disk, under their names in the store, before a ref names them (the twelfth review)
        for name in moved:
            _fsync(os.path.join(pack_dir, name))
        _fsync(pack_dir, directory=True)
        # One new ref outside refs/heads, created only if it does not exist (design D17.1): no branch moves, no
        # checkout is detached or written, so nothing the run wrote is resolved, checked out or run. Git flushes it
        # (`core.fsync=reference`, a component older versions ignore with a warning), and so does `_sync_ref`.
        G.git_output(['-c', 'core.fsync=reference', 'update-ref', '-m', 'fallback run import (quarantine)', ref, tip,
                      '0' * len(tip)], git_dir=common)
        _sync_ref(common, ref)
        found.update(imported=True, head_after=tip, quarantine_ref=ref)
    except (IsolationError, G.GuardError, OSError, subprocess.SubprocessError) as exc:
        found['error'] = str(exc)[:300]
    finally:
        if quarantine:
            B.remove_tree(quarantine)
    return found


def base_instructions(record: dict, out_path: str) -> str | None:
    """Write the project's own rules as the reviewed base commit holds them (`CLAUDE.md` and `.claude/rules/**/*.md`,
    regular blobs only, each at most 256 KiB and 1 MiB in all) to `out_path`, read with hardened git from the
    developer's object store, never from the run's clone (design D17.3). The path, or None when there are none."""
    common, base = record.get('common'), record.get('base')
    if not common or not base:
        return None
    out = G.git_output(['ls-tree', '-r', '-z', '--full-tree', base, '--', 'CLAUDE.md', '.claude/rules'], git_dir=common,
                 timeout=60)
    wanted = []
    for entry in out.split('\0'):
        meta, _, path = entry.partition('\t')
        words = meta.split()
        if len(words) != 3 or words[1] != 'blob' or words[0] not in ('100644', '100755'):
            continue
        if path == 'CLAUDE.md' or (path.startswith('.claude/rules/') and path.endswith('.md')):
            wanted.append((path, words[2]))
    if not wanted:
        return None
    parts, total = [], 0
    with TreeReader(common, {}, timeout=60) as reader:
        for path, name in sorted(wanted, key=lambda item: (item[0] != 'CLAUDE.md', item[0])):
            kind, size = reader.info(name)
            if kind != 'blob' or size > INSTRUCTION_MAX_BYTES or total + size > INSTRUCTIONS_MAX_BYTES:
                continue
            reader.batch.stdin.write(name.encode() + b'\n')
            reader.batch.stdin.flush()
            reader.batch.stdout.readline()
            content = reader.batch.stdout.read(size + 1)[:size]
            total += size
            parts.append(f'# {path} (the project\'s own instructions, as the reviewed branch holds them)\n\n'
                         + content.decode('utf-8', errors='replace'))
    if not parts:
        return None
    fd = os.open(out_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as fh:
        fh.write('\n\n'.join(parts) + '\n')
    return out_path


# ------------------------------------------------------------------ destruction

# The removal of what a run wrote, whatever modes and depth it left (design D15.7, D18.9), lives with the run
# temporaries (`sandbox.remove_tree`).


def destroy(record: dict) -> bool:
    """Remove the run's private directory (design D15.7) one descriptor at a time, never through a link, whatever
    modes and depth the run left (`sandbox.remove_tree`). Only a directory made by `prepare` under the run
    temporaries' root is removed. True when it is gone; it never raises (review nine, major B)."""
    root = record.get('root') or ''
    try:
        parent = os.path.realpath(B.runs_temp_root())
    except ValueError:
        return False
    if not root or os.path.dirname(os.path.normpath(root)) != parent \
            or not os.path.basename(root).startswith('fallback-repo-'):
        return not os.path.lexists(root) if root else True
    return B.remove_tree(root)


NO_RECORD = 'no private repository was recorded for the run'


def unsettled(run_id: str, exc: BaseException) -> dict:
    """What `settle` found when it raised instead (review nine, major B): nothing imported, the error kept, and
    whether the run's private directory is gone, so the run still ends with what is known of it."""
    record = load(run_id) if run_id else None
    root = (record or {}).get('root') or ''
    return {'imported': False, 'head_after': None, 'quarantine_ref': None, 'new_commits': [], 'authorship': [],
            'error': f'settling the run failed: {type(exc).__name__}: {exc}'[:300], 'review_paths': [],
            'clone_removed': not os.path.lexists(root) if root else True}


# How far settling a run's clone went (design D18.10, the eleventh review): written durably in the run's directory,
# for the clone `prepare` made (its `root`), before the clone is read again or removed. A process that takes over a
# run whose settler died reads it, so it never exports a clone another process was already removing.
SETTLED = 'settled.json'
# The fields of what settling found, with the types a stored copy must have.
FOUND_FIELDS = {'imported': bool, 'head_after': (str, type(None)), 'quarantine_ref': (str, type(None)),
                'new_commits': list, 'authorship': list, 'error': (str, type(None)), 'review_paths': list}


def _settled_path(run_id: str) -> str:
    return os.path.join(runs.run_dir(run_id), SETTLED)


def forget(run_id: str) -> None:
    """Forget, durably, what an earlier attempt of the run recorded: its record, how far settling its clone went and
    its export (design D18.10, the twelfth review). The queue calls it before it marks the run `running` again, and
    the runner before `prepare`: an attempt that dies before `prepare` records its own clone is then settled as a run
    with no clone, never as the earlier attempt, whose commit was imported already. Raises IsolationError when one of
    them cannot be removed."""
    base = runs.run_dir(run_id, must_exist=False)
    if not os.path.isdir(base):
        return   # a run with no directory has nothing an earlier attempt could have recorded
    try:
        for name in (RECORD, SETTLED, PACK, TIP):   # the record first: without it nothing else is read
            try:
                os.unlink(os.path.join(base, name))
            except FileNotFoundError:
                pass
        _fsync(base, directory=True)
    except OSError as exc:
        raise IsolationError(f'cannot forget the earlier attempt of the run: {exc}') from None


def _fsync(path: str, directory: bool = False) -> None:
    """Flush `path` (a file, or a directory and so its entries) to the disk."""
    fd = os.open(path, os.O_RDONLY | (os.O_DIRECTORY if directory else 0) | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _mark(run_id: str, record: dict, phase: str, **fields) -> None:
    """Record, durably, that settling the clone of `record` reached `phase`: `exported` (the run's commit and pack are
    in the run's directory: nothing of the clone is read again) or `removing` (what was imported is `found`, or the
    error that stopped it, and the clone is being removed)."""
    runs.write_json(_settled_path(run_id), dict(fields, version=VERSION, root=record['root'], phase=phase),
                    durable=True)


def _stored_found(found) -> dict | None:
    if not isinstance(found, dict):
        return None
    for key, kinds in FOUND_FIELDS.items():
        if not isinstance(found.get(key), kinds):
            return None
    if not all(isinstance(item, str) for key in ('new_commits', 'authorship', 'review_paths') for item in found[key]):
        return None
    return {key: found[key] for key in FOUND_FIELDS}


def _stored_export(run_id: str, exported) -> dict | None:
    if not isinstance(exported, dict) or exported.get('error') is not None:
        return None
    tip, pack = exported.get('tip'), exported.get('pack')
    if not isinstance(tip, str) or not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', tip):
        return None
    if pack is not None and pack != os.path.join(runs.run_dir(run_id), PACK):
        return None
    return {'tip': tip, 'pack': pack, 'error': None}


def settled_mark(run_id: str, record: dict) -> dict | None:
    """What an earlier settling of this clone recorded (`_mark`), checked; None when nothing was recorded for this
    very clone (an attempt the queue starts again forgets the earlier one's, and `settle` never reads the record of
    an earlier attempt: the twelfth review). A `removing` mark whose result cannot be read keeps its
    phase with an error instead: the clone may be half removed and is never read again."""
    data = runs.read_json(_settled_path(run_id))
    if not data or data.get('version') != VERSION or data.get('root') != record.get('root'):
        return None
    if data.get('phase') == 'removing':
        found = _stored_found(data.get('found'))
        if found is None:
            error = data.get('error') if isinstance(data.get('error'), str) else 'its record cannot be read'
            found = {'imported': False, 'head_after': None, 'quarantine_ref': None, 'new_commits': [],
                     'authorship': [], 'error': f'settling the run failed before its removal: {error}'[:300],
                     'review_paths': []}
        return {'phase': 'removing', 'found': found}
    if data.get('phase') == 'exported':
        exported = _stored_export(run_id, data.get('exported'))
        if exported is not None:
            return {'phase': 'exported', 'exported': exported}
    return None


def settle(run_id: str, between=None, cfg: dict | None = None, export_work: bool = True) -> dict:
    """Export, import with every check into a quarantine ref and remove the clone of a run that has ended, however it
    ended. `between`, when given, runs after the export and before the import with the record (the runner's check:
    what it does to the clone cannot change what is imported). Without `export_work` (a run stopped for disk,
    design D18) the clone is only removed: nothing of it is read, checked or imported. The runner calls it, and so do
    `recover_lost` and `stop`; none of them moves a branch or pushes (design D17.1). {'imported', 'head_after',
    'quarantine_ref', 'new_commits', 'authorship', 'error', 'review_paths', 'clone_removed'}.

    Each step is recorded before the next one (design D18.10, the eleventh review): once exported, the clone is
    never exported again; once its removal began, it is never read again. A process that takes over the run of a
    settler that died mid-way (`claim_lost`) imports what was exported, or only removes what is left and returns what
    was found before, so a half-removed clone never becomes a commit."""
    record = load(run_id)
    if record is not None and 'attempt' in record and record['attempt'] != attempt_of(
            runs.read_json(runs.metadata_path(run_id)) or {}):
        record = None   # the record, and so the mark, of an earlier attempt: this one made no clone (the twelfth review)
    if record is None:
        return {'imported': False, 'head_after': None, 'quarantine_ref': None, 'new_commits': [], 'authorship': [],
                'error': NO_RECORD, 'review_paths': [], 'clone_removed': True}
    pack = os.path.join(runs.run_dir(run_id), PACK)
    mark = settled_mark(run_id, record)
    if mark is not None and mark['phase'] == 'removing':
        found = dict(mark['found'], clone_removed=destroy(record))
        _drop(pack)
        return found
    if not export_work:
        found = {'imported': False, 'head_after': None, 'quarantine_ref': None, 'new_commits': [], 'authorship': [],
                 'error': None, 'review_paths': []}
        _mark(run_id, record, 'removing', found=found)
        return dict(found, clone_removed=destroy(record))
    if cfg is None:
        try:
            from . import config as C
            cfg = C.load()
        except Exception:
            cfg = None
    found = None
    exported_marked = mark is not None
    keep_export = False
    try:
        try:
            if mark is not None:
                exported = mark['exported']   # exported before its settler died: the clone is not read again
            else:
                drop_leftovers(record)
                exported = export(record, runs.run_dir(run_id), cfg)
                if not exported.get('error'):
                    _mark(run_id, record, 'exported', exported=exported)
                    exported_marked = True
                if between is not None:
                    between(record)
            found = import_pack(record, exported, cfg)
        except BaseException as exc:
            # A signal ends this process, not the settling (the runner's SIGTERM raises SystemExit): once the export
            # is recorded, the next settler imports it, so the mark stays `exported` and the pack stays with it
            # (the twelfth review). An error is the settling's own end: recorded as such below.
            keep_export = exported_marked and not isinstance(exc, Exception)
            raise
        finally:
            if not keep_export:
                # what was imported is recorded before the first file of the clone goes
                _mark(run_id, record, 'removing', found=found,
                      error=None if found is not None else 'it was interrupted before the import ended')
    finally:
        removed = destroy(record)   # with the export kept, nothing of the clone is read again either
        if not keep_export:
            _drop(pack)   # the pack was copied into the store, or refused: it never stays (design D18)
    found['clone_removed'] = removed
    return found


def _drop(path: str) -> None:
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def describe(found: dict) -> list[str]:
    """Lines for the run's output log."""
    lines = []
    if found.get('error'):
        lines.append(f'runner: import: {found["error"]}')
    elif found.get('imported') and found.get('new_commits'):
        lines.append(f'runner: imported {len(found["new_commits"])} commit(s) into {found.get("quarantine_ref")}; '
                     'the branch did not move')
    for problem in found.get('authorship') or []:
        lines.append(f'runner: authorship: {problem}')
    if found.get('clone_removed') is False:
        lines.append('runner: the private repository of the run could not be removed')
    if found.get('review_paths'):
        lines.append('runner: review before any checkout: ' + ', '.join(found['review_paths'][:20]))
    if found.get('imported') and found.get('new_commits'):
        lines.append('runner: not published: the supervisor reviews the quarantine ref, then fast-forwards and '
                     'pushes the branch')
    return lines

