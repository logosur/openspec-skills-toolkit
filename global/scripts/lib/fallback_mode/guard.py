"""What a reserve run may not leave behind, checked by the runner outside the run (design D12 and D14).

- **Git outside the sandbox.** Every git command this module (and the runner, and the gate) runs after the model has
  started is *hardened*: the git directory and the common directory recorded before the model started are named
  explicitly (no discovery through a `.git` the run could rewrite), system and global configuration are not read, and
  every configuration key that can start a program (`core.fsmonitor`, `log.showSignature` with `gpg.program`, hooks,
  pagers, credential helpers, ssh) is overridden on the command line. Replace refs, grafts, a shallow file and the
  commit-graph are ignored, so the history a check walks is the history the objects hold.
- **Refs.** A run commits on its own branch only. Its sandbox has to let it write the repository's common git directory
  (that is where a linked worktree keeps its objects and refs), so a script the gate cannot read could still move,
  delete or create any other ref. The runner records every ref of the repository but the run's own branch and its own
  remote-tracking refs (remote-tracking refs included: the supervisor merges them) before the model starts, records
  again the moment the model ends, and puts back, compare-and-swap, every ref that still holds the value the run left.
- **Git state files.** The CLI's sandbox denies writes to the common directory but for objects, refs, logs, the run's
  own worktree directory and `packed-refs` (D14.2). As a second layer, the files git acts on in other checkouts
  (`MERGE_HEAD`, `shallow`, `info/grafts`, `commondir`, ...) and any new top-level entry of the common directory are
  recorded before and after: what the run created is moved aside into the run's directory, what it changed is put
  back, and the run fails.
- **Authorship.** Every commit the run adds must carry, as author and committer, the identity the runner read in the
  worktree before the model started, its content must hash to its name, and its message must carry no attribution the
  authorship gate forbids (its own pattern, loaded from the installed hook).
- **The check.** The run's `--check` command runs in a sandbox of its own, built from the same denials as the run:
  no network, the user's home hidden but for what the run itself may read, writes only to the worktree (its `.git`
  pointer read-only) and a private temporary directory, private `/tmp`, `/var/tmp` and `/dev/shm`.
"""
from __future__ import annotations

import base64
import hashlib
import importlib.machinery
import importlib.util
import os
import shutil
import subprocess

from . import paths

AUTHORSHIP_GATE = 'commit-authorship-gate'
REMOTE_PREFIX = 'refs/remotes/'
KEPT_ENVIRONMENT = ('PATH', 'LANG', 'LANGUAGE', 'TERM', 'HEAVY_JOB_ID')
SNAPSHOT_VERSION = 2

# Configuration that no repository file may turn into a program run by git outside the sandbox. Command-line values
# win over every configuration file.
SAFE_CONFIG = (
    'core.fsmonitor=false', 'core.hooksPath=/dev/null', 'core.commitGraph=false', 'core.useReplaceRefs=false',
    'core.untrackedCache=false', 'core.pager=cat', 'core.sshCommand=false', 'core.askPass=false',
    'log.showSignature=false', 'gpg.program=false', 'gpg.ssh.program=false', 'gpg.x509.program=false',
    'credential.helper=', 'protocol.allow=never', 'submodule.recurse=false', 'diff.external=', 'pager.log=false',
)
# A path that can never be a file (ENOTDIR): git finds no shallow file there.
NO_SHALLOW = os.path.join(os.devnull, 'shallow')


class GuardError(Exception):
    """A check the guard cannot make; the caller fails closed."""


def git_environment(git_dir: str | None = None, common: str | None = None, global_config: bool = False) -> dict:
    """The environment of a hardened git call: no inherited `GIT_*` variable, no system configuration, the global
    one only when asked (reading the developer's identity before the model starts), no replace refs, no grafts, no
    shallow file, and the git directories named when given."""
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_NO_REPLACE_OBJECTS='1', GIT_GRAFT_FILE=os.devnull,
               GIT_SHALLOW_FILE=NO_SHALLOW, GIT_ATTR_NOSYSTEM='1', GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0',
               GIT_PAGER='cat')
    if not global_config:
        env['GIT_CONFIG_GLOBAL'] = os.devnull
    if git_dir:
        env['GIT_DIR'] = git_dir
        env['GIT_COMMON_DIR'] = common or git_dir
    return env


def git_argv(args) -> list[str]:
    argv = ['git', '--no-replace-objects']
    for value in SAFE_CONFIG:
        argv += ['-c', value]
    return [*argv, *args]


def _git(args, cwd=None, timeout=30, git_dir=None, common=None, global_config=False, input=None) -> str:
    try:
        done = subprocess.run(git_argv(args), cwd=cwd, capture_output=True, text=True, timeout=timeout, input=input,
                              env=git_environment(git_dir, common, global_config))
    except (OSError, subprocess.SubprocessError) as exc:
        raise GuardError(f'git {args[0]}: {exc}') from None
    if done.returncode:
        raise GuardError(f'git {" ".join(args[:3])}: {done.stderr.strip()[:200]}')
    return done.stdout


def git_output(args, cwd=None, timeout=30, git_dir=None, common=None) -> str:
    """Public hardened git call (the gate's and the runner's): stripped standard output, GuardError on failure."""
    return _git(args, cwd=cwd, timeout=timeout, git_dir=git_dir, common=common).strip()


def git_dirs(cwd: str) -> tuple[str, str]:
    """(git directory, common git directory) of a checkout, found from `cwd`. Only before the model starts: later the
    `.git` pointer is not trusted, and the recorded directories are used instead."""
    out = _git(['rev-parse', '--path-format=absolute', '--absolute-git-dir', '--git-common-dir'], cwd).split('\n')
    if len(out) < 2 or not out[0] or not out[1]:
        raise GuardError(f'git rev-parse: no git directory for {cwd}')
    return os.path.realpath(out[0]), os.path.realpath(out[1])


def common_dir(cwd: str) -> str:
    return git_dirs(cwd)[1]


def rev_parse(common: str, ref: str) -> str | None:
    """The commit `ref` names in the repository of `common`, or None when it names none."""
    try:
        return _git(['rev-parse', '--verify', '--quiet', ref + '^{commit}'], git_dir=common).strip() or None
    except GuardError:
        return None


def rev_list(common: str, include: list[str], exclude: list[str], timeout=30) -> list[str]:
    """Commits reachable from `include` and from no `exclude`, oldest first, with the history the objects hold."""
    lines = '\n'.join([*include, *(f'^{sha}' for sha in exclude)]) + '\n'
    out = _git(['rev-list', '--reverse', '--ignore-missing', '--stdin'], git_dir=common, input=lines, timeout=timeout)
    return out.split()


def identity(cwd: str) -> tuple[str, str]:
    """(name, email) git commits with in `cwd` for the user (read as the launcher reads it, global configuration
    included), or two empty strings. Read before the model starts; afterwards only the recorded value is used."""
    def get(key):
        try:
            return _git(['config', '--get', key], cwd, timeout=10, global_config=True).strip()
        except GuardError:
            return ''
    name, email = get('user.name'), get('user.email')
    return (name, email) if name and email else ('', '')


# ------------------------------------------------------------------ git state files

# Files git acts on in a checkout, recorded in the common directory (the main checkout) and in every other worktree's
# directory: a planted `MERGE_HEAD` turns the next ordinary commit there into a merge of a foreign commit.
STATE_FILES = ('MERGE_HEAD', 'MERGE_MSG', 'MERGE_MODE', 'MERGE_RR', 'MERGE_AUTOSTASH', 'CHERRY_PICK_HEAD',
               'REVERT_HEAD', 'REBASE_HEAD', 'AUTO_MERGE', 'SQUASH_MSG', 'BISECT_LOG', 'BISECT_START', 'BISECT_TERMS',
               'BISECT_HEAD', 'BISECT_EXPECTED_REV', 'commondir', 'gitdir', 'config.worktree', 'rebase-merge',
               'rebase-apply', 'sequencer')
# Files of the common directory that change what every checkout reads (history, attributes, objects, hooks, config).
COMMON_FILES = ('shallow', 'info', 'hooks', 'config', 'objects/info/alternates', 'objects/info/http-alternates',
                'objects/info/commit-graph', 'objects/info/commit-graphs', 'modules')
# Changed by the developer's own work in the main checkout during a run: recorded, never put back, never a failure.
INFORMATIONAL = ('index',)
# Written by the developer's own fetches, merges and resets in the main checkout during a run: reported only, never
# put back (the first layer, the CLI's denyWrite, already refuses them to the run).
REPORTED_WHEN_CHANGED = ('ORIG_HEAD', 'FETCH_HEAD')
# Names whose mere empty presence changes what git does in a checkout; the CLI never masks them (an empty one is the
# run's, never a mask) and the record moves them aside even empty.
HARMFUL_WHEN_EMPTY = ('MERGE_HEAD', 'BISECT_LOG', 'rebase-merge', 'rebase-apply', os.path.join('info', 'commit-graph'))
# Top-level entries of the common directory a run writes legitimately (its commits, its branch, its worktree).
WRITABLE_ENTRIES = ('objects', 'refs', 'logs', 'worktrees', 'packed-refs')
MAX_KEPT = 256 * 1024


def _digest(path: str):
    """A stable fingerprint of a file, a directory tree or a link, or None when nothing is there."""
    if os.path.islink(path):
        return 'link:' + os.readlink(path)
    if os.path.isfile(path):
        hasher = hashlib.sha256()
        with open(path, 'rb') as fh:
            for block in iter(lambda: fh.read(1 << 20), b''):
                hasher.update(block)
        return 'file:' + hasher.hexdigest()
    if os.path.isdir(path):
        hasher = hashlib.sha256()
        for base, dirs, names in os.walk(path):
            dirs.sort()
            for name in sorted(names + [d for d in dirs if os.path.islink(os.path.join(base, d))]):
                hasher.update(os.path.relpath(os.path.join(base, name), path).encode() + b'\0')
                hasher.update(str(_digest(os.path.join(base, name))).encode() + b'\0')
        return 'dir:' + hasher.hexdigest()
    return None if not os.path.lexists(path) else 'other'


def _empty(path: str) -> bool:
    """An empty file, or a directory holding only empty ones: what the CLI's sandbox leaves behind as a mask (an
    empty file, or a directory with an empty `.claude-sandbox-noreplace` inside), and nothing git can act on."""
    if os.path.islink(path):
        return False
    if os.path.isfile(path):
        return os.path.getsize(path) == 0
    if not os.path.isdir(path):
        return False
    try:
        return all(_empty(os.path.join(path, name)) for name in os.listdir(path))
    except OSError:
        return False


def _tracked(common: str, own: str) -> list[str]:
    """Absolute paths of every state file recorded: the common directory's and those of every worktree directory but
    the run's own (its own state is the run's work, which the supervisor looks at)."""
    found = [os.path.join(common, name) for name in (*STATE_FILES, *COMMON_FILES, *INFORMATIONAL,
                                                       *REPORTED_WHEN_CHANGED)]
    worktrees = os.path.join(common, 'worktrees')
    try:
        names = sorted(os.listdir(worktrees))
    except OSError:
        names = []
    for name in names:
        directory = os.path.join(worktrees, name)
        if os.path.realpath(directory) == own or not os.path.isdir(directory):
            continue
        found += [os.path.join(directory, entry) for entry in (*STATE_FILES, *INFORMATIONAL, *REPORTED_WHEN_CHANGED)]
    return found


DIRECTORY = 'dir'


def _expanded(paths_: list[str]) -> list[str]:
    """`paths_` with every directory among them followed by everything inside it, so that one file planted in
    `info/` or `hooks/` is moved aside alone and the files git keeps there (`info/exclude`) stay."""
    found = []
    for path in paths_:
        found.append(path)
        if os.path.isdir(path) and not os.path.islink(path):
            for base, dirs, names in os.walk(path):
                dirs.sort()
                found += [os.path.join(base, name) for name in sorted(dirs + names)]
    return found


def _state(common: str, own: str, keep: bool) -> dict:
    files = {}
    for path in _expanded(_tracked(common, own)):
        if os.path.isdir(path) and not os.path.islink(path):
            files[path] = {'digest': DIRECTORY}
            continue
        digest = _digest(path)
        entry = {'digest': digest}
        if keep and digest and digest.startswith('file:') \
                and os.path.basename(path) not in (*INFORMATIONAL, *REPORTED_WHEN_CHANGED) \
                and os.path.getsize(path) <= MAX_KEPT:
            with open(path, 'rb') as fh:
                entry['content'] = base64.b64encode(fh.read()).decode()
        files[path] = entry
    try:
        listing = sorted(os.listdir(common))
    except OSError as exc:
        raise GuardError(f'cannot list the common git directory: {exc}') from None
    return {'files': files, 'listing': listing}


# ------------------------------------------------------------------ refs

def _remote_of_own(name: str, branch: str) -> bool:
    """`refs/remotes/<remote>/<own branch>`: refreshed by the run's own push or pull, never recorded."""
    if not name.startswith(REMOTE_PREFIX):
        return False
    rest = name[len(REMOTE_PREFIX):]
    return '/' in rest and rest.split('/', 1)[1] == branch


def _heads(common: str) -> dict:
    """What `HEAD` holds in every checkout's git directory (the common one is the main checkout's), read as a file."""
    heads = {}
    directories = [common]
    worktrees = os.path.join(common, 'worktrees')
    try:
        directories += [os.path.join(worktrees, name) for name in sorted(os.listdir(worktrees))]
    except OSError:
        pass
    for directory in directories:
        head = os.path.join(directory, 'HEAD')
        try:
            with open(head) as fh:
                heads[os.path.realpath(directory)] = fh.read().strip()
        except OSError:
            continue
    return heads


def _refs(common: str, branch: str) -> tuple[dict, dict, list]:
    own = f'refs/heads/{branch}'
    refs, symbolic, every = {}, {}, set()
    listing = _git(['for-each-ref', '--format=%(refname)%00%(objectname)%00%(symref)'], git_dir=common)
    for line in listing.splitlines():
        name, sha, target = (line.split('\0') + ['', ''])[:3]
        if sha:
            every.add(sha)
        if name == own or _remote_of_own(name, branch):
            continue
        if target:
            symbolic[name] = target
        else:
            refs[name] = sha
    return refs, symbolic, sorted(every)


def snapshot(cwd: str, branch: str, common: str | None = None, git_dir: str | None = None) -> dict:
    """The record taken before the model starts: the git directories (found from `cwd`, still trusted), the identity
    commits must carry, every ref but `refs/heads/<branch>` and its remote-tracking refs, the target of every symbolic
    ref, `HEAD` in every checkout's git directory, the git state files, and the boundary of history that existed
    (every ref's commit), which the gate's push check and the authorship check start from."""
    if common is None or git_dir is None:
        git_dir, common = git_dirs(cwd)
    refs, symbolic, boundary = _refs(common, branch)
    record = {'version': SNAPSHOT_VERSION, 'common': common, 'git_dir': git_dir, 'branch': branch,
              'identity': list(identity(cwd)), 'refs': refs, 'symbolic': symbolic, 'heads': _heads(common),
              'boundary': boundary}
    record.update(_state(common, git_dir, keep=True))
    return record


def after(before: dict) -> dict:
    """The record of what the run left, taken the moment the model ends; restore swaps back only from these values."""
    common, branch = before['common'], before['branch']
    refs, symbolic, _boundary = _refs(common, branch)
    record = {'version': SNAPSHOT_VERSION, 'common': common, 'git_dir': before.get('git_dir'), 'branch': branch,
              'refs': refs, 'symbolic': symbolic, 'heads': _heads(common)}
    record.update(_state(common, before.get('git_dir') or '', keep=False))
    return record


def restore(before: dict, left: dict | None = None, displaced: str | None = None) -> list[dict]:
    """Put back every difference from `before` that still holds the value the run left (`left`, the record taken when
    the model ended; without it, the values found now). Returns one entry per difference: `{ref, before, after,
    restored}` plus `kind` (`ref`, `head` or `file`), `remote` for a remote-tracking ref, `informational` for a file
    the developer may have changed, and `note` when it was not put back. A ref is set back compare-and-swap (git's own
    `update-ref <ref> <new> <old>`), so a ref moved again after the run ended is left alone. A state file the run
    created is moved into `displaced` (kept, never deleted); one it changed or removed is written back from the
    recorded content."""
    common = before['common']
    left = left or after(before)
    changes = []
    zero = '0' * 40

    def put(kind, ref, old, new, args, git_dir=common, **extra):
        try:
            _git(args, git_dir=git_dir, common=common)
            done, note = True, None
        except GuardError as exc:
            done, note = False, str(exc)[:200]
        entry = dict({'kind': kind, 'ref': ref, 'before': old, 'after': new, 'restored': done}, **extra)
        if note:
            entry['note'] = note
        changes.append(entry)

    for name in sorted(set(before['refs']) | set(left['refs'])):
        old, new = before['refs'].get(name), left['refs'].get(name)
        if old == new:
            continue
        extra = {'remote': True} if name.startswith(REMOTE_PREFIX) else {}
        empty = '0' * len(old or new or zero)
        if old is None:
            put('ref', name, None, new, ['update-ref', '--no-deref', '-d', name, new], **extra)
        else:
            put('ref', name, old, new, ['update-ref', '--no-deref', name, old, new or empty], **extra)
    for name in sorted(set(before['symbolic']) | set(left['symbolic'])):
        old, new = before['symbolic'].get(name), left['symbolic'].get(name)
        if old == new:
            continue
        current = _refs(common, before['branch'])[1].get(name)
        if current != new:
            changes.append({'kind': 'ref', 'ref': name, 'before': old, 'after': new, 'restored': False,
                            'note': 'changed again after the run ended; left as found'})
        elif old is None:
            put('ref', name, None, new, ['symbolic-ref', '-d', name])
        else:
            put('ref', name, old, new, ['symbolic-ref', name, old])
    if before.get('version') == SNAPSHOT_VERSION:
        heads_now = _heads(common)
        for directory in sorted(set(before['heads']) | set(left['heads'])):
            old, new = before['heads'].get(directory), left['heads'].get(directory)
            if old == new:
                continue
            label = f'HEAD of {directory}'
            if old is None or new is None or not os.path.isdir(directory):
                # A worktree the run added or removed: never deleted or recreated here, only reported.
                changes.append({'kind': 'head', 'ref': label, 'before': old, 'after': new, 'restored': False,
                                'note': 'a checkout added or removed; left as found'})
            elif heads_now.get(directory) != new:
                changes.append({'kind': 'head', 'ref': label, 'before': old, 'after': new, 'restored': False,
                                'note': 'changed again after the run ended; left as found'})
            elif old.startswith('ref: '):
                put('head', label, old, new, ['symbolic-ref', 'HEAD', old[len('ref: '):]], git_dir=directory)
            else:
                put('head', label, old, new, ['update-ref', '--no-deref', 'HEAD', old], git_dir=directory)
        changes += _restore_state(before, left, displaced)
    return changes


def _displace(path: str, displaced: str | None) -> str | None:
    """Move `path` into the run's `displaced` directory (named after its place in the repository); None on failure."""
    if not displaced:
        return None
    os.makedirs(displaced, mode=0o700, exist_ok=True)
    target = os.path.join(displaced, path.strip(os.sep).replace(os.sep, '__'))
    suffix = 0
    while os.path.lexists(target + (f'.{suffix}' if suffix else '')):
        suffix += 1
    target += f'.{suffix}' if suffix else ''
    try:
        os.rename(path, target)
    except OSError:
        try:
            shutil.move(path, target)
        except (OSError, shutil.Error):
            return None
    return target


def _current(path: str):
    if os.path.isdir(path) and not os.path.islink(path):
        return DIRECTORY
    return _digest(path)


def _restore_state(before: dict, left: dict, displaced: str | None) -> list[dict]:
    changes = []
    old_files, new_files = before.get('files') or {}, left.get('files') or {}
    common = before['common']
    moved_whole = []
    for path in sorted(set(old_files) | set(new_files)):
        old = (old_files.get(path) or {}).get('digest')
        new = (new_files.get(path) or {}).get('digest')
        if old == new or any(_inside(path, root) for root in moved_whole):
            continue
        entry = {'kind': 'file', 'ref': path, 'before': old, 'after': new, 'restored': False}
        changes.append(entry)
        name = os.path.basename(path)
        if name in INFORMATIONAL or name in REPORTED_WHEN_CHANGED:
            entry.update(informational=True, note='the developer may have changed it; left as found')
            continue
        if old is None and _empty(path) and not path.endswith(tuple(os.sep + name for name in HARMFUL_WHEN_EMPTY)):
            entry.update(informational=True, note='an empty entry (a sandbox mask); left as found')
            continue
        if _current(path) != new:
            entry['note'] = 'changed again after the run ended; left as found'
            continue
        if old == DIRECTORY:
            if new is None:   # a directory the run removed: recreated, its files written back below
                os.makedirs(path, exist_ok=True)
                entry['restored'] = True
            else:
                entry['note'] = 'a directory replaced by a file; left as found'
            continue
        if new is not None:
            moved = _displace(path, displaced)
            if not moved:
                entry['note'] = 'could not be moved aside'
                continue
            entry['moved_to'] = moved
            if new == DIRECTORY:
                moved_whole.append(path)
        content = (old_files.get(path) or {}).get('content')
        if old is None:
            entry['restored'] = True
        elif content is not None:
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, 'wb') as fh:
                    fh.write(base64.b64decode(content))
                entry['restored'] = True
            except OSError as exc:
                entry['note'] = f'cannot write it back: {exc}'
        else:
            entry['note'] = 'its earlier content was not kept; moved aside only'
    known = {os.path.relpath(path, common).split(os.sep)[0] for path in old_files}
    for name in sorted(set(left.get('listing') or []) - set(before.get('listing') or []) - set(WRITABLE_ENTRIES)
                       - known):
        path = os.path.join(common, name)
        entry = {'kind': 'file', 'ref': path, 'before': None, 'after': 'created', 'restored': False}
        changes.append(entry)
        if not os.path.lexists(path):
            entry.update(note='gone again; nothing to move')
        elif _empty(path):
            entry.update(informational=True, note='an empty entry (a sandbox mask); left as found')
        else:
            moved = _displace(path, displaced)
            entry.update(restored=bool(moved), moved_to=moved) if moved else entry.update(note='could not be moved')
    return changes


def failing(changes: list[dict]) -> list[dict]:
    """The differences that fail the run: every one but remote-tracking refs (a fetch refreshes them; they are put
    back all the same) and informational entries."""
    return [entry for entry in changes if not entry.get('remote') and not entry.get('informational')]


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


def _cat_commits(shas: list[str], cwd=None, git_dir=None, timeout=30) -> dict:
    """Raw content of each commit of `shas`, read from the object store (no history rewriting applies to it)."""
    if not shas:
        return {}
    try:
        done = subprocess.run(git_argv(['cat-file', '--batch']), cwd=cwd, capture_output=True, timeout=timeout,
                              input=('\n'.join(shas) + '\n').encode(), env=git_environment(git_dir, git_dir))
    except (OSError, subprocess.SubprocessError) as exc:
        raise GuardError(f'git cat-file: {exc}') from None
    if done.returncode:
        raise GuardError(f'git cat-file: {done.stderr.decode(errors="replace").strip()[:200]}')
    out, found, offset = done.stdout, {}, 0
    while offset < len(out):
        end = out.index(b'\n', offset)
        header = out[offset:end].decode(errors='replace').split()
        offset = end + 1
        if len(header) < 3 or header[1] != 'commit':
            raise GuardError(f'git cat-file: {" ".join(header)[:80]} is not a commit')
        size = int(header[2])
        found[header[0]] = out[offset:offset + size]
        offset += size + 1
    return found


def _person(value: bytes) -> tuple[str, str]:
    text = value.decode(errors='replace')
    name, _, rest = text.partition(' <')
    return name, rest.split('>', 1)[0]


def _parse(raw: bytes) -> tuple[tuple[str, str], tuple[str, str], str]:
    header, _, message = raw.partition(b'\n\n')
    fields = {}
    for line in header.split(b'\n'):
        if line[:1] == b' ':
            continue   # the continuation of a multi-line header (a signature)
        key, _, value = line.partition(b' ')
        fields.setdefault(key, value)
    return _person(fields.get(b'author', b'')), _person(fields.get(b'committer', b'')), \
        message.decode(errors='replace')


def authorship_problems(common: str, head_before: str, head_after: str, expected, boundary=()) -> list[str]:
    """One line per commit the run added to its branch (reachable from `head_after`, from neither `head_before` nor
    any commit of the `boundary` that existed before the run) whose author or committer is not `expected`, whose
    message carries attribution, or whose content does not hash to its name. An identity that was not recorded, or a
    gate that cannot be loaded, fails every commit."""
    if not head_after or head_after == head_before:
        return []
    return authorship_of(None, [head_after], [head_before, *boundary], tuple(expected or ('', '')), git_dir=common)


def authorship_of(cwd, include: list[str], exclude: list[str], expected: tuple[str, str], git_dir=None,
                  timeout=30) -> list[str]:
    """`authorship_problems` for the commits reachable from `include` and from no `exclude`, walked with the history
    the objects hold (no replace refs, grafts, shallow file or commit-graph) and read raw from the object store. Each
    commit's content is hashed again: an object store that answers another commit for a name is a problem too."""
    lines = '\n'.join([*include, *(f'^{sha}' for sha in exclude if sha)]) + '\n'
    shas = _git(['rev-list', '--ignore-missing', '--stdin'], cwd=cwd, git_dir=git_dir, common=git_dir, input=lines,
                timeout=timeout).split()
    if not shas:
        return []
    algorithm = _git(['rev-parse', '--show-object-format'], cwd=cwd, git_dir=git_dir, common=git_dir,
                     timeout=timeout).strip() or 'sha1'
    raw = _cat_commits(shas, cwd=cwd, git_dir=git_dir, timeout=timeout)
    pattern = forbidden_pattern()
    problems = []
    for sha in shas:
        short = sha[:12]
        content = raw.get(sha)
        if content is None:
            problems.append(f'{short}: the commit cannot be read')
            continue
        if hashlib.new(algorithm, b'commit %d\0' % len(content) + content).hexdigest() != sha:
            problems.append(f'{short}: the object store answers another commit for this name')
            continue
        author, committer, message = _parse(content)
        if tuple(expected) == ('', ''):
            problems.append(f'{short}: no identity is configured for this repository')
            continue
        if author != tuple(expected):
            problems.append(f'{short}: author is not the repository identity')
        if committer != tuple(expected):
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
    `allowRead` shown read-only, writes only to the worktree and `temporary`, no network, a private home and private
    `/tmp`, `/var/tmp` and `/dev/shm`. The worktree's `.git` pointer and every `denyWrite` path inside the writable
    places stay read-only: a check that rewrote `.git` would point the runner's own git at a configuration it wrote.
    Raises GuardError without bubblewrap, or when the worktree has no `.git`: an unsandboxed check is never run."""
    bwrap = bwrap or shutil.which('bwrap')
    if not bwrap:
        raise GuardError('bubblewrap is not installed')
    filesystem = settings['sandbox']['filesystem']
    work = os.path.realpath(cwd)
    temp = os.path.realpath(temporary)
    home = os.path.join(temp, 'home')
    pointer = os.path.join(work, '.git')
    if not os.path.lexists(pointer):
        # bubblewrap would create the mount point on the real disk: a check without a git pointer is not run.
        raise GuardError('the worktree has no .git pointer to protect')
    os.makedirs(home, exist_ok=True)
    argv = [bwrap, '--die-with-parent', '--new-session', '--unshare-all',
            '--ro-bind', '/', '/', '--dev', '/dev', '--tmpfs', '/dev/shm', '--proc', '/proc', '--tmpfs', '/run',
            '--tmpfs', '/tmp', '--tmpfs', '/var/tmp']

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
    protected = [pointer, *(path for path in filesystem.get('denyWrite') or [] if path != pointer
                            and (_inside(path, work) or _inside(path, temp)) and os.path.lexists(path))]
    for path in protected:
        argv += ['--ro-bind', path, path]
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
