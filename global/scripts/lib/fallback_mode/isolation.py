"""A repository of its own for each reserve run (design D15).

A run never sees the developer's repository. Before the model starts, the runner clones the run's branch into a
private directory under the run temporaries' root (`prepare`); the model works there. Afterwards the clone is read
only inside bubblewrap (`export`): its tip and a pack of its new objects. The pack enters the developer's repository
through `index-pack --strict` in a quarantine, the new commits are checked from their raw objects, and only then do
the objects join the store and the run's branch ref move forward (`import_pack`), and the clone is removed
(`destroy`). No git command runs in the clone outside a sandbox, nothing of it but verified objects and one ref ever
reaches the developer's repository, and no process outside a sandbox checks out, executes or reads as configuration
anything the run wrote (design D16): the runner never merges, checks out or pushes. The supervisor publishes the
branch after reviewing its diff.
"""
from __future__ import annotations

import fnmatch
import os
import re
import resource
import shutil
import stat
import subprocess
import sys
import tempfile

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
# A `HEAD` file is read through at most this many bytes.
HEAD_MAX_BYTES = 4096
# What the supervisor reviews before anything of a run is checked out or executed (design D16.2): what git and the
# hook managers read as configuration, and what every later agent session of the project trusts once checked out.
REVIEW_NAMES = ('.gitattributes', '.gitmodules', '.lfsconfig', '.pre-commit-config.yaml', '.pre-commit-hooks.yaml',
                '.mcp.json', '.envrc', 'CLAUDE.md', 'CLAUDE.local.md', 'AGENTS.md', '.gitconfig', '.huskyrc')
REVIEW_PATTERNS = ('lefthook*.yml', 'lefthook*.yaml', '.lefthook*', 'lefthook*.json', 'lefthook*.toml')
REVIEW_DIRECTORIES = ('.githooks', '.husky', 'hooks', '.claude', '.cursor', '.vscode', '.devcontainer', '.lefthook')
PACK = 'export.pack'
TIP = 'export.tip'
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


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _name(project: str) -> str:
    name = re.sub(r'[^A-Za-z0-9._-]', '-', os.path.basename(os.path.normpath(project or '')) or '')
    return name.lstrip('.-') or 'repository'


def prepare(run_id: str, data: dict) -> dict:
    """Clone the run's branch into a new private directory and record where (design D15.1). The developer's queued
    worktree is read with hardened git; nothing of it is written. Raises IsolationError; a directory already made is
    removed again."""
    work, branch = data['cwd'], data['branch']
    try:
        git_dir, common = G.git_dirs(work)
        base = G.rev_parse(common, f'refs/heads/{branch}')
        if not base:
            raise IsolationError(f'the branch {branch!r} has no commit')
        algorithm = G.git_output(['rev-parse', '--show-object-format'], git_dir=common) or 'sha1'
    except G.GuardError as exc:
        raise IsolationError(f'cannot read the repository of the run: {exc}') from None
    identity = G.identity(work)
    try:
        root = B.run_temporary('fallback-repo-')
    except (ValueError, OSError) as exc:
        raise IsolationError(f'cannot make the private directory of the run: {exc}') from None
    clone = os.path.join(root, _name(data.get('project') or work))
    record = {'version': VERSION, 'run': run_id, 'common': common, 'git_dir': git_dir, 'worktree': work,
              'branch': branch, 'base': base, 'identity': list(identity), 'object_format': algorithm, 'root': root,
              'clone': clone}
    runs.write_json(record_path(run_id), record)
    try:
        G.git_output(['-c', 'protocol.file.allow=always', 'clone', '--quiet', '--no-local', '--no-hardlinks',
                      '--single-branch', '--branch', branch, '--no-tags', '--template=', common, clone],
                     cwd=root, timeout=CLONE_TIMEOUT_S)
        inner = os.path.join(clone, '.git')
        G.git_output(['remote', 'remove', 'origin'], git_dir=inner)
        if identity != ('', ''):
            G.git_output(['config', 'user.name', identity[0]], git_dir=inner)
            G.git_output(['config', 'user.email', identity[1]], git_dir=inner)
        head = G.git_output(['symbolic-ref', 'HEAD'], git_dir=inner)
        if head != f'refs/heads/{branch}' or G.rev_parse(inner, 'HEAD') != base:
            raise IsolationError('the private clone does not start at the tip of the branch')
    except (G.GuardError, IsolationError, OSError) as exc:
        destroy(record)
        raise IsolationError(f'cannot clone the branch of the run: {exc}') from None
    return record


# ------------------------------------------------------------------ export, inside a sandbox

def _hide(path: str) -> list[str]:
    if os.path.isdir(path) and not os.path.islink(path):
        return ['--tmpfs', path]
    if os.path.lexists(path):
        return ['--ro-bind', '/dev/null', path]
    return []


def export_command(record: dict, git_args: list[str], bwrap: str | None = None) -> tuple[list[str], dict]:
    """(argv, environment) of one git command on the run's clone inside bubblewrap (design D15.4): no network, `/`
    read-only, the home, the temporary directories and every mandatory denial hidden, the clone read-only with its
    `objects/info` (alternates, commit-graph) emptied, and only the hardened git variables in the environment."""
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
    argv = [bwrap, '--die-with-parent', '--new-session', '--unshare-all', *B.system_view_args(), '--dev', '/dev',
            '--proc', '/proc', '--tmpfs', '/tmp', '--tmpfs', '/var/tmp', '--tmpfs', '/dev/shm']
    for _label, path in sorted(B.mandatory_denials(), key=lambda item: len(item[1])):
        if B.in_system_view(path):
            argv += _hide(path)
    argv += ['--ro-bind', clone, clone]
    if os.path.isdir(info):
        argv += ['--tmpfs', info]
    env = {key: value for key, value in G.git_environment(inner, inner).items()
           if key.startswith('GIT_') or key in ('LANG', 'LC_ALL')}
    env.update(PATH=EXPORT_PATH, HOME='/tmp', LC_ALL='C')
    argv += ['--chdir', '/', '--', *G.git_argv(git_args)]
    return argv, env


def _limit_size():
    resource.setrlimit(resource.RLIMIT_FSIZE, (EXPORT_MAX_BYTES, EXPORT_MAX_BYTES))


def export(record: dict, out_dir: str) -> dict:
    """The tip of the run's branch and, when it moved, a pack of the objects it added, written by git inside the
    export sandbox into files of `out_dir` that this process opens. {'tip', 'pack', 'error'}."""
    found = {'tip': None, 'pack': None, 'error': None}
    hexlen = 64 if record.get('object_format') == 'sha256' else 40
    try:
        argv, env = export_command(record, ['rev-parse', '--verify', '--quiet',
                                            f'refs/heads/{record["branch"]}^{{commit}}'])
        done = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=60)
        tip = done.stdout.strip()
        if done.returncode or not re.fullmatch(rf'[0-9a-f]{{{hexlen}}}', tip):
            raise IsolationError('the run\'s branch has no readable tip in its repository'
                                 + (f' ({done.stderr.strip()[:160]})' if done.stderr.strip() else ''))
        found['tip'] = tip
        with open(os.path.join(out_dir, TIP), 'w') as fh:
            fh.write(tip + '\n')
        if tip == record['base']:
            return found
        path = os.path.join(out_dir, PACK)
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            argv, env = export_command(record, ['pack-objects', '--stdout', '--revs', '--thin', '--delta-base-offset',
                                                '-q'])
            done = subprocess.run(argv, env=env, input=f'{tip}\n^{record["base"]}\n'.encode(), stdout=fd,
                                  stderr=subprocess.PIPE, timeout=EXPORT_TIMEOUT_S, preexec_fn=_limit_size)
        finally:
            os.close(fd)
        if done.returncode:
            raise IsolationError('the run\'s new objects cannot be packed: '
                                 + done.stderr.decode(errors='replace').strip()[:200])
        found['pack'] = path
    except (IsolationError, OSError, subprocess.SubprocessError) as exc:
        found['error'] = str(exc)[:300]
    return found


# ------------------------------------------------------------------ import into the developer's repository

def _quarantine(common: str) -> tuple[str, dict]:
    objects = os.path.join(common, 'objects')
    quarantine = tempfile.mkdtemp(prefix='tmp_objdir-fallback-', dir=objects)
    os.mkdir(os.path.join(quarantine, 'pack'))
    return quarantine, {'GIT_OBJECT_DIRECTORY': quarantine, 'GIT_ALTERNATE_OBJECT_DIRECTORIES': objects,
                        'GIT_QUARANTINE_PATH': quarantine}


def _bounded():
    resource.setrlimit(resource.RLIMIT_AS, (INDEX_PACK_MEMORY, INDEX_PACK_MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (INDEX_PACK_CPU_S, INDEX_PACK_CPU_S))


def index_pack_argv() -> list[str]:
    options = []
    for value in INDEX_PACK_CONFIG:
        options += ['-c', value]
    return G.git_argv([*options, 'index-pack', '--stdin', '--fix-thin', '--strict', '--threads=1',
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


def _branch_tip(record: dict) -> str | None:
    return G.rev_parse(record['common'], f'refs/heads/{record["branch"]}')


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
            found.append((words[4][:1], words[1], path))
    return found


def _submodule(path: str) -> bool:
    name = os.path.basename(path).lower().rstrip(' .')
    return name == '.gitmodules' or name.startswith('gitmod~')


def import_checks(record: dict, commits: list[str], extra: dict) -> list[str]:
    """The paths the supervisor reviews before anything of the run is checked out (design D16.2). Raises
    IsolationError when a new commit adds or changes a submodule: a gitlink or a `.gitmodules` (design D16.6)."""
    review, refused = [], []
    directories = _review_directories(record['common'], record.get('worktree') or '')
    for status, mode, path in changed_paths(record['common'], commits, extra):
        if status != 'D' and (mode == '160000' or _submodule(path)):
            refused.append(path)
        if _needs_review(path, directories):
            review.append(path)
    if refused:
        raise IsolationError('the run added or changed a submodule (a gitlink or a .gitmodules), which is never '
                             'imported: ' + ', '.join(sorted(set(refused))[:5]))
    return sorted(set(review))


def _read_head(git_dir: str) -> str | None:
    try:
        fd = os.open(os.path.join(git_dir, 'HEAD'), os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return None
    with os.fdopen(fd, 'rb') as fh:
        text = fh.read(HEAD_MAX_BYTES + 1)
    if len(text) > HEAD_MAX_BYTES:
        raise IsolationError(f'the HEAD of {git_dir} is longer than {HEAD_MAX_BYTES} bytes')
    return text.decode(errors='replace').strip()


def _checkout_of(git_dir: str, common: str) -> str:
    """The work tree a git directory belongs to, for the record: the main checkout's parent folder, a linked
    worktree's `gitdir` file; the git directory itself when neither can be read."""
    if os.path.normpath(git_dir) == os.path.normpath(common):
        return os.path.dirname(os.path.normpath(common)) if os.path.basename(common) == '.git' else common
    try:
        with open(os.path.join(git_dir, 'gitdir'), 'rb') as fh:
            pointer = fh.read(HEAD_MAX_BYTES).decode(errors='replace').strip()
        return os.path.dirname(pointer) if pointer else git_dir
    except OSError:
        return git_dir


def _checkouts_on(common: str, branch: str) -> list[str]:
    """The git directories of every checkout of the repository whose `HEAD` names `branch`, found from the common
    directory by reading `HEAD` files (no discovery through a work tree). A bare main repository has no checkout."""
    target = f'ref: refs/heads/{branch}'
    candidates = []
    try:
        bare = G.git_output(['rev-parse', '--is-bare-repository'], git_dir=common) == 'true'
    except G.GuardError:
        bare = False
    if not bare:
        candidates.append(common)
    worktrees = os.path.join(common, 'worktrees')
    if os.path.isdir(worktrees) and not os.path.islink(worktrees):
        candidates += [os.path.join(worktrees, name) for name in sorted(os.listdir(worktrees))]
    return [git_dir for git_dir in candidates if _read_head(git_dir) == target]


def _detach(common: str, branch: str, base: str) -> list[str]:
    """Detach, at `base`, every checkout that has `branch` checked out (design D16.1): the commit it shows does not
    change, so its index, its files and any uncommitted work stay as they were when the branch ref moves. Returns
    the git directories detached; on an error, re-attaches what it detached and raises IsolationError."""
    detached = []
    try:
        for git_dir in _checkouts_on(common, branch):
            G.git_output(['update-ref', '--no-deref', '-m', 'fallback run import: detached before the branch moves',
                          'HEAD', base, base], git_dir=git_dir, common=common)
            detached.append(git_dir)
    except (G.GuardError, IsolationError, OSError) as exc:
        _attach(common, branch, base, detached)
        raise IsolationError(f'a checkout of the branch cannot be detached: {exc}') from None
    return detached


def _attach(common: str, branch: str, base: str, detached: list[str]) -> None:
    """Undo `_detach` for the checkouts still detached at `base`."""
    for git_dir in detached:
        try:
            if _read_head(git_dir) == base:
                G.git_output(['symbolic-ref', 'HEAD', f'refs/heads/{branch}'], git_dir=git_dir, common=common)
        except (G.GuardError, IsolationError, OSError):
            pass


def import_pack(record: dict, exported: dict) -> dict:
    """Move the run's verified commits onto its branch in the developer's repository (design D15.5).
    {'imported', 'head_after', 'new_commits', 'authorship', 'error', 'detached', 'review_paths'}: `authorship` lists
    the commits that break the authorship rule, `error` why nothing was imported otherwise, `detached` the checkouts
    detached at the starting commit, `review_paths` what the supervisor reviews before any checkout (design D16).
    Only the run's branch ref moves; no work tree is written and nothing is pushed."""
    common, base, branch = record['common'], record['base'], record['branch']
    found = {'imported': False, 'head_after': None, 'new_commits': [], 'authorship': [], 'error': None,
             'detached': [], 'review_paths': []}
    if exported.get('error'):
        found['error'] = f'export: {exported["error"]}'
        return found
    tip = exported.get('tip')
    if not tip:
        found['error'] = 'export: no tip'
        return found
    if tip == base:
        found.update(imported=True, head_after=_branch_tip(record))
        return found
    quarantine = None
    try:
        quarantine, extra = _quarantine(common)
        _index_pack(common, exported['pack'], extra)
        if G.rev_parse(common, tip, extra=extra) != tip:
            raise IsolationError('the exported tip is not a commit of the pack')
        ancestor = subprocess.run(G.git_argv(['merge-base', '--is-ancestor', base, tip]), capture_output=True,
                                  env=dict(G.git_environment(common, common), **extra), timeout=IMPORT_TIMEOUT_S)
        if ancestor.returncode:
            raise IsolationError('the run rewrote the history its branch started from')
        G.git_output(['rev-list', '--objects', '--quiet', tip, f'^{base}'], git_dir=common, extra=extra,
                     timeout=IMPORT_TIMEOUT_S)
        found['new_commits'] = G.rev_list(common, [tip], [base], timeout=IMPORT_TIMEOUT_S, extra=extra)
        found['authorship'] = G.authorship_of(None, [tip], [base], tuple(record.get('identity') or ('', '')),
                                              git_dir=common, timeout=IMPORT_TIMEOUT_S, extra=extra)
        if found['authorship']:
            return found
        found['review_paths'] = import_checks(record, found['new_commits'], extra)
        current = _branch_tip(record)
        if current != base:
            raise IsolationError(f'the branch moved during the run (now {str(current)[:12]}); nothing was imported')
        pack_dir = os.path.join(common, 'objects', 'pack')
        incoming = os.path.join(quarantine, 'pack')
        for name in sorted(os.listdir(incoming), key=lambda item: (item.endswith('.idx'), item)):
            os.rename(os.path.join(incoming, name), os.path.join(pack_dir, name))
        # The ref only (design D16.1): no merge, no checkout, so no filter, hook or attribute the run wrote is ever
        # resolved and no file of the run lands in a work tree. A checkout on the branch is detached first.
        detached = _detach(common, branch, base)
        try:
            G.git_output(['update-ref', '-m', 'fallback run import', f'refs/heads/{branch}', tip, base],
                         git_dir=common)
        except G.GuardError:
            _attach(common, branch, base, detached)
            raise
        found.update(imported=True, head_after=_branch_tip(record),
                     detached=[_checkout_of(git_dir, common) for git_dir in detached])
    except (IsolationError, G.GuardError, OSError, subprocess.SubprocessError) as exc:
        found['error'] = str(exc)[:300]
    finally:
        if quarantine:
            shutil.rmtree(quarantine, ignore_errors=True)
    return found


# ------------------------------------------------------------------ destruction

def _writable_directory(path: str) -> bool:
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


def _retry(function, path, _info):
    """`rmtree`'s error handler: a run may have taken the permissions away from any directory of its clone; the
    directory that holds `path` and `path` itself are made usable again, without following a link, and the step is
    repeated once."""
    for directory in (os.path.dirname(path), path):
        if os.path.isdir(directory) and not os.path.islink(directory):
            _writable_directory(directory)
    try:
        if function in (os.rmdir, os.unlink) or getattr(function, '__name__', '') in ('rmdir', 'unlink'):
            function(path)
        elif os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path, **_HANDLER)
    except OSError:
        pass


_HANDLER = {'onexc': _retry} if sys.version_info >= (3, 12) else {'onerror': _retry}


def destroy(record: dict) -> bool:
    """Remove the run's private directory (design D15.7) with `rmtree`, which never follows a link, and an error
    handler that makes a directory usable again through a descriptor opened without following links. Only a
    directory made by `prepare` under the run temporaries' root is removed. True when it is gone."""
    root = record.get('root') or ''
    try:
        parent = os.path.realpath(B.runs_temp_root())
    except ValueError:
        return False
    if not root or os.path.dirname(os.path.normpath(root)) != parent \
            or not os.path.basename(root).startswith('fallback-repo-'):
        return not os.path.lexists(root) if root else True
    for _attempt in range(3):
        if not os.path.lexists(root):
            return True
        _writable_directory(root)
        shutil.rmtree(root, **_HANDLER)
    return not os.path.lexists(root)


NO_RECORD = 'no private repository was recorded for the run'


def settle(run_id: str, between=None) -> dict:
    """Export, import with every check and remove the clone of a run that has ended, however it ended. `between`,
    when given, runs after the export and before the import with the record (the runner's check: what it does to
    the clone cannot change what is imported). The runner calls it, and so do `recover_lost` and `stop`; none of
    them pushes (design D16.2). {'imported', 'head_after', 'new_commits', 'authorship', 'error', 'detached',
    'review_paths', 'clone_removed'}."""
    record = load(run_id)
    if record is None:
        return {'imported': False, 'head_after': None, 'new_commits': [], 'authorship': [], 'error': NO_RECORD,
                'detached': [], 'review_paths': [], 'clone_removed': True}
    try:
        exported = export(record, runs.run_dir(run_id))
        if between is not None:
            between(record)
        found = import_pack(record, exported)
    finally:
        removed = destroy(record)
    found['clone_removed'] = removed
    return found


def describe(found: dict) -> list[str]:
    """Lines for the run's output log."""
    lines = []
    if found.get('error'):
        lines.append(f'runner: import: {found["error"]}')
    elif found.get('imported') and found.get('new_commits'):
        lines.append(f'runner: imported {len(found["new_commits"])} commit(s) onto the branch')
    for problem in found.get('authorship') or []:
        lines.append(f'runner: authorship: {problem}')
    if found.get('clone_removed') is False:
        lines.append('runner: the private repository of the run could not be removed')
    for checkout in found.get('detached') or []:
        lines.append(f'runner: {checkout} was detached at the commit the run started from; nothing was checked out')
    if found.get('review_paths'):
        lines.append('runner: review before any checkout: ' + ', '.join(found['review_paths'][:20]))
    if found.get('imported') and found.get('new_commits'):
        lines.append('runner: not published: the supervisor pushes the branch after reviewing it')
    return lines

