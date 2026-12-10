"""A repository of its own for each reserve run (design D15).

A run never sees the developer's repository. Before the model starts, the runner clones the run's branch into a
private directory under the run temporaries' root (`prepare`); the model works there. Afterwards the clone is read
only inside bubblewrap (`export`): its tip and a pack of its new objects. The pack enters the developer's repository
through `index-pack --strict` in a quarantine, the new commits are checked from their raw objects, and only then do
the objects join the store and the run's branch move forward (`import_pack`). The runner pushes afterwards (`push`)
with the developer's own configuration, and the clone is removed (`destroy`). No git command runs in the clone
outside a sandbox, and nothing of it but verified objects ever reaches the developer's repository.
"""
from __future__ import annotations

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
PUSH_TIMEOUT_S = 120
EXPORT_MAX_BYTES = 512 * 1024 * 1024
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
    home =os.path.realpath(os.path.expanduser('~'))
    argv = [bwrap, '--die-with-parent', '--new-session', '--unshare-all', '--ro-bind', '/', '/', '--dev', '/dev',
            '--proc', '/proc', '--tmpfs', '/run', '--tmpfs', '/tmp', '--tmpfs', '/var/tmp', '--tmpfs', '/dev/shm']
    if home != os.sep:
        argv += _hide(home)
    hidden = [home, '/tmp', '/var/tmp', '/run', '/dev/shm']
    for _label, path in sorted(B.mandatory_denials(), key=lambda item: len(item[1])):
        if path != os.sep and not any(_inside(path, root) for root in hidden):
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


def _index_pack(common: str, pack: str, extra: dict) -> None:
    env = G.git_environment(common, common)
    env.update(extra)
    fd = os.open(pack, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise IsolationError('the exported pack is not a regular file')
        done = subprocess.run(G.git_argv(['index-pack', '--stdin', '--fix-thin', '--strict']), stdin=fd,
                              capture_output=True, env=env, timeout=IMPORT_TIMEOUT_S)
    finally:
        os.close(fd)
    if done.returncode:
        raise IsolationError('git refused the run\'s objects: '
                             + done.stderr.decode(errors='replace').strip()[-300:])


def _branch_tip(record: dict) -> str | None:
    return G.rev_parse(record['common'], f'refs/heads/{record["branch"]}')


def import_pack(record: dict, exported: dict) -> dict:
    """Move the run's verified commits onto its branch in the developer's repository (design D15.5).
    {'imported', 'head_after', 'new_commits', 'authorship', 'error'}: `authorship` lists the commits that break the
    authorship rule, `error` why nothing was imported otherwise."""
    common, base, branch = record['common'], record['base'], record['branch']
    found = {'imported': False, 'head_after': None, 'new_commits': [], 'authorship': [], 'error': None}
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
        current = _branch_tip(record)
        if current != base:
            raise IsolationError(f'the branch moved during the run (now {str(current)[:12]}); nothing was imported')
        pack_dir = os.path.join(common, 'objects', 'pack')
        incoming = os.path.join(quarantine, 'pack')
        for name in sorted(os.listdir(incoming), key=lambda item: (item.endswith('.idx'), item)):
            os.rename(os.path.join(incoming, name), os.path.join(pack_dir, name))
        worktree = record['worktree']
        checked_out = False
        if os.path.isdir(worktree):
            try:
                checked_out = G.git_output(['symbolic-ref', '-q', 'HEAD'], cwd=worktree) == f'refs/heads/{branch}'
            except G.GuardError:
                checked_out = False
        if checked_out:
            # The developer's checkout follows its branch, with the developer's own configuration for filters.
            G.git_output(['merge', '--ff-only', '--quiet', tip], cwd=worktree, global_config=True,
                         timeout=IMPORT_TIMEOUT_S)
        else:
            G.git_output(['update-ref', '-m', 'fallback run import', f'refs/heads/{branch}', tip, base],
                         git_dir=common)
        found.update(imported=True, head_after=_branch_tip(record))
    except (IsolationError, G.GuardError, OSError, subprocess.SubprocessError) as exc:
        found['error'] = str(exc)[:300]
    finally:
        if quarantine:
            shutil.rmtree(quarantine, ignore_errors=True)
    return found


# ------------------------------------------------------------------ push, with the developer's configuration

def push(record: dict) -> dict:
    """Push the run's branch to its configured remote (else `origin`) from the developer's worktree, with the
    developer's own configuration, credentials and hooks; never forced (design D15.6). {'pushed', 'remote', 'error'}."""
    branch = record['branch']
    where = record['worktree'] if os.path.isdir(record['worktree']) else record['common']
    remote = None
    try:
        remote = G.git_output(['config', '--get', f'branch.{branch}.remote'], cwd=where, global_config=True) or None
    except G.GuardError:
        remote = None
    if not remote or remote == '.':
        try:
            remotes = G.git_output(['remote'], cwd=where, global_config=True).split()
        except G.GuardError:
            remotes = []
        remote = 'origin' if 'origin' in remotes else None
    if not remote:
        return {'pushed': False, 'remote': None, 'error': 'the repository has no remote'}
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    env['GIT_TERMINAL_PROMPT'] = '0'
    try:
        done = subprocess.run(['git', '-C', where, 'push', '--quiet', remote,
                               f'refs/heads/{branch}:refs/heads/{branch}'], capture_output=True, text=True, env=env,
                              timeout=PUSH_TIMEOUT_S, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        return {'pushed': False, 'remote': remote, 'error': str(exc)[:200]}
    return {'pushed': done.returncode == 0, 'remote': remote,
            'error': None if done.returncode == 0 else done.stderr.strip()[-300:]}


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
    them pushes here. {'imported', 'head_after', 'new_commits', 'authorship', 'error', 'clone_removed'}."""
    record = load(run_id)
    if record is None:
        return {'imported': False, 'head_after': None, 'new_commits': [], 'authorship': [], 'error': NO_RECORD,
                'clone_removed': True}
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
    pushed = found.get('push')
    if pushed:
        lines.append('runner: pushed to ' + str(pushed.get('remote')) if pushed.get('pushed')
                     else f'runner: not pushed: {pushed.get("error")}')
    return lines

