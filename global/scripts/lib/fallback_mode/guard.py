"""What a reserve run may not leave behind, checked by the runner outside the run (design D12).

- **Refs.** A run commits on its own branch only. Its sandbox has to let it write the repository's common git directory
  (that is where a linked worktree keeps its objects and refs), so a script the gate cannot read could still move,
  delete or create any other branch. The runner records every ref of the repository but the run's own branch (and the
  remote-tracking refs, which a fetch or the run's own push refresh) before the model starts, compares after it ends,
  puts back every difference and ends the run `failed` with reason `refs`.
- **Authorship.** Every commit the run adds must carry, as author and committer, the identity the runner reads in the
  worktree, and no attribution the authorship gate forbids (its own pattern, loaded from the installed hook).
- **The check.** The run's `--check` command runs in a sandbox of its own, built from the same denials as the run:
  no network, the user's home hidden but for what the run itself may read, writes only to the worktree and a private
  temporary directory.
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import shutil
import subprocess

from . import paths

AUTHORSHIP_GATE = 'commit-authorship-gate'
REMOTE_PREFIX = 'refs/remotes/'
KEPT_ENVIRONMENT = ('PATH', 'LANG', 'LANGUAGE', 'TERM', 'HEAVY_JOB_ID')


class GuardError(Exception):
    """A check the guard cannot make; the caller fails closed."""


def _git(args, cwd=None, timeout=30) -> str:
    try:
        done = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        raise GuardError(f'git {args[0]}: {exc}') from None
    if done.returncode:
        raise GuardError(f'git {" ".join(args[:3])}: {done.stderr.strip()[:200]}')
    return done.stdout


def common_dir(cwd: str) -> str:
    return os.path.realpath(_git(['rev-parse', '--path-format=absolute', '--git-common-dir'], cwd).strip())


# ------------------------------------------------------------------ refs

def snapshot(cwd: str, branch: str, common: str | None = None) -> dict:
    """Every ref of the repository but `refs/heads/<branch>` and the remote-tracking refs, the target of every symbolic
    ref, and what HEAD names in every worktree (the run's own included: it must still name its branch)."""
    common = common or common_dir(cwd)
    own = f'refs/heads/{branch}'
    refs, symbolic = {}, {}
    listing = _git(['--git-dir', common, 'for-each-ref', '--format=%(refname)%00%(objectname)%00%(symref)'])
    for line in listing.splitlines():
        name, sha, target = (line.split('\0') + ['', ''])[:3]
        if name == own or name.startswith(REMOTE_PREFIX):
            continue
        if target:
            symbolic[name] = target
        else:
            refs[name] = sha
    heads = {}
    block = {}
    for line in _git(['--git-dir', common, 'worktree', 'list', '--porcelain']).splitlines() + ['']:
        if line:
            key, _, value = line.partition(' ')
            block[key] = value
            continue
        if block.get('worktree') and 'bare' not in block:
            path = os.path.realpath(block['worktree'])
            heads[path] = 'ref: ' + block['branch'] if 'branch' in block else block.get('HEAD', '')
        block = {}
    return {'common': common, 'branch': branch, 'refs': refs, 'symbolic': symbolic, 'heads': heads}


def restore(before: dict) -> list[dict]:
    """Put back every difference from `before`; returns one entry per difference ({ref, before, after, restored}).
    Nothing is deleted that `before` did not lack: a ref the run created is removed, one it moved or deleted is set
    back to the recorded commit (the commits stay in the object store either way)."""
    common = before['common']
    after = snapshot(common, before['branch'], common)
    changes = []

    def put(ref, old, new, args, cwd=None):
        try:
            _git(args, cwd)
            done = True
        except GuardError:
            done = False
        changes.append({'ref': ref, 'before': old, 'after': new, 'restored': done})

    for name in sorted(set(before['refs']) | set(after['refs'])):
        old, new = before['refs'].get(name), after['refs'].get(name)
        if old == new:
            continue
        if old is None:
            put(name, None, new, ['--git-dir', common, 'update-ref', '--no-deref', '-d', name])
        else:
            put(name, old, new, ['--git-dir', common, 'update-ref', '--no-deref', name, old])
    for name in sorted(set(before['symbolic']) | set(after['symbolic'])):
        old, new = before['symbolic'].get(name), after['symbolic'].get(name)
        if old == new:
            continue
        if old is None:
            put(name, None, new, ['--git-dir', common, 'symbolic-ref', '-d', name])
        else:
            put(name, old, new, ['--git-dir', common, 'symbolic-ref', name, old])
    for path in sorted(set(before['heads']) | set(after['heads'])):
        old, new = before['heads'].get(path), after['heads'].get(path)
        if old == new:
            continue
        label = f'HEAD of worktree {path}'
        if old is None or new is None or not os.path.isdir(path):
            # A worktree the run added or removed: never deleted or recreated here, only reported.
            changes.append({'ref': label, 'before': old, 'after': new, 'restored': False})
        elif old.startswith('ref: '):
            put(label, old, new, ['symbolic-ref', 'HEAD', old[len('ref: '):]], path)
        else:
            put(label, old, new, ['update-ref', '--no-deref', 'HEAD', old], path)
    return changes


# ------------------------------------------------------------------ authorship

def _gate_candidates() -> list[str]:
    here = os.path.dirname(os.path.realpath(__file__))
    return [os.path.join(paths.claude_dir(), 'hooks', AUTHORSHIP_GATE),
            os.path.normpath(os.path.join(here, '..', '..', '..', 'hooks', AUTHORSHIP_GATE))]


def forbidden_pattern():
    """The attribution pattern of the installed authorship gate (never a copy of it), or None when no gate loads."""
    for path in _gate_candidates():
        if not os.path.isfile(path):
            continue
        try:
            loader = importlib.machinery.SourceFileLoader('_fallback_authorship_gate', path)
            spec = importlib.util.spec_from_loader(loader.name, loader)
            module = importlib.util.module_from_spec(spec)
            loader.exec_module(module)
        except Exception:
            continue
        pattern = getattr(module, 'FORBIDDEN', None)
        if pattern is not None and hasattr(pattern, 'search'):
            return pattern
    return None


def identity(cwd: str) -> tuple[str, str]:
    """(name, email) git commits with in `cwd` for the user (read as the launcher reads it), or two empty strings."""
    def get(key):
        try:
            return _git(['config', '--get', key], cwd, timeout=10).strip()
        except GuardError:
            return ''
    name, email = get('user.name'), get('user.email')
    return (name, email) if name and email else ('', '')


def authorship_problems(cwd: str, head_before: str, head_after: str, expected: tuple[str, str]) -> list[str]:
    """One line per commit of `head_before..head_after` whose author or committer is not `expected`, or whose message
    carries attribution. An identity that cannot be read, or a gate that cannot be loaded, fails every commit."""
    if not head_after or head_after == head_before:
        return []
    return authorship_of(cwd, [f'{head_before}..{head_after}'], expected)


def authorship_of(cwd: str, revisions: list[str], expected: tuple[str, str]) -> list[str]:
    """`authorship_problems` for the commits `git log <revisions>` lists."""
    listing = _git(['log', '--format=%H%x00%an%x00%ae%x00%cn%x00%ce%x00%B%x1e', *revisions, '--'], cwd)
    pattern = forbidden_pattern()
    problems = []
    for record in listing.split('\x1e'):
        record = record.strip('\n')
        if not record:
            continue
        sha, author, author_email, committer, committer_email, message = (record.split('\0') + [''] * 6)[:6]
        short = sha[:12]
        if expected == ('', ''):
            problems.append(f'{short}: no identity is configured for this repository')
            continue
        if (author, author_email) != expected:
            problems.append(f'{short}: author is not the repository identity')
        if (committer, committer_email) != expected:
            problems.append(f'{short}: committer is not the repository identity')
        if pattern is None:
            problems.append(f'{short}: the authorship gate cannot be loaded to check the message')
        elif pattern.search(message):
            problems.append(f'{short}: the message carries attribution')
    return problems


# ------------------------------------------------------------------ the check's sandbox

def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def check_command(settings: dict, cwd: str, temporary: str, command: str, bwrap: str | None = None) -> list[str]:
    """The bubblewrap command that runs `command` with the run's own denials: the run's `denyRead` hidden, its
    `allowRead` shown read-only, writes only to the worktree and `temporary`, no network and a private home.
    Raises GuardError without bubblewrap: an unsandboxed check is never run."""
    bwrap = bwrap or shutil.which('bwrap')
    if not bwrap:
        raise GuardError('bubblewrap is not installed')
    filesystem = settings['sandbox']['filesystem']
    work = os.path.realpath(cwd)
    temp = os.path.realpath(temporary)
    home = os.path.join(temp, 'home')
    os.makedirs(home, exist_ok=True)
    argv = [bwrap, '--die-with-parent', '--new-session', '--unshare-all',
            '--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc', '--tmpfs', '/run', '--tmpfs', '/tmp']

    def hide(path):
        if os.path.isdir(path) and not os.path.islink(path):
            return ['--tmpfs', path]
        if os.path.lexists(path):
            return ['--ro-bind', '/dev/null', path]
        return []

    denied = sorted(dict.fromkeys(filesystem['denyRead']), key=len)
    for path in denied:
        argv += hide(path)
    readable = [path for path in filesystem.get('allowRead') or [] if path not in (work, temp)]
    for path in sorted(dict.fromkeys(readable), key=len):
        if os.path.exists(path):
            argv += ['--ro-bind', path, path]
    argv += ['--bind', work, work, '--bind', temp, temp]
    # A denied location inside something shown again (a credential file in a tool's folder) is hidden once more.
    shown = [*readable, work, temp]
    for path in denied:
        if any(_inside(path, root) and path != root for root in shown):
            argv += hide(path)
    for name in os.environ:
        if name not in KEPT_ENVIRONMENT and not name.startswith('LC_'):
            argv += ['--unsetenv', name]
    argv += ['--setenv', 'HOME', home, '--setenv', 'TMPDIR', temp, '--chdir', work, '--', 'sh', '-c', command]
    return argv
