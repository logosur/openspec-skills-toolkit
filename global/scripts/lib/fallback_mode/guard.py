"""What a reserve run may not leave behind, checked by the runner outside the run (design D12, D14 and D15).

- **Git outside the sandbox.** Every git command this module (and the runner, the queue and the gate) runs is
  *hardened*: system and global configuration are not read (the global one only for the developer's identity), and
  every configuration key that can start a program (`core.fsmonitor`, `log.showSignature` with `gpg.program`, hooks,
  pagers, credential helpers, ssh) is overridden on the command line. Replace refs, grafts, a shallow file and the
  commit-graph are ignored, so the history a check walks is the history the objects hold. No git runs outside a
  sandbox in the run's own repository (design D15: `isolation.py` reads it only inside bubblewrap).
- **Authorship.** Every commit the run adds must carry, as author and committer, the identity recorded before the
  model started, its content must hash to its name, and its message must carry no attribution the authorship gate
  forbids (its own pattern, loaded from the installed hook).
- **The check.** The run's `--check` command runs in a sandbox of its own, built from the same denials as the run:
  no network, the user's home hidden but for what the run itself may read, writes only to the worktree (its `.git`
  read-only) and a private temporary directory, private `/tmp`, `/var/tmp` and `/dev/shm`.
"""
from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import os
import re
import shutil
import subprocess

from . import paths
from . import sandbox as B

AUTHORSHIP_GATE = 'commit-authorship-gate'
KEPT_ENVIRONMENT = ('PATH', 'LANG', 'LANGUAGE', 'TERM', 'HEAVY_JOB_ID')

# Configuration that no repository file may turn into a program run by git outside the sandbox. Command-line values
# win over every configuration file.
SAFE_CONFIG = (
    'core.fsmonitor=false', 'core.hooksPath=/dev/null', 'core.commitGraph=false', 'core.useReplaceRefs=false',
    'core.untrackedCache=false', 'core.pager=cat', 'core.sshCommand=false', 'core.askPass=false',
    'log.showSignature=false', 'gpg.program=false', 'gpg.ssh.program=false', 'gpg.x509.program=false',
    'credential.helper=', 'protocol.allow=never', 'submodule.recurse=false', 'diff.external=', 'pager.log=false',
)
# Paths that can never be a file (ENOTDIR): git finds no shallow file and no grafts file there. A grafts file git
# finds, even an empty one, makes it print a deprecation hint that used to fill the stored error (design D16.7).
NO_SHALLOW = os.path.join(os.devnull, 'shallow')
NO_GRAFTS = os.path.join(os.devnull, 'grafts')
# How much of git's standard error a failure keeps: its last characters, where git says why (design D16.7).
ERROR_TAIL = 600
# A commit object larger than this is refused unread (design D16.4): no run needs one, and it is loaded in memory.
COMMIT_MAX_BYTES = 1024 * 1024


class GuardError(Exception):
    """A check the guard cannot make; the caller fails closed."""


def git_environment(git_dir: str | None = None, common: str | None = None, global_config: bool = False) -> dict:
    """The environment of a hardened git call: no inherited `GIT_*` variable, no system configuration, the global
    one only when asked (reading the developer's identity before the model starts), no replace refs, no grafts, no
    shallow file, no transport at all (`GIT_ALLOW_PROTOCOL` empty: a repository's `protocol.<name>.allow` cannot
    allow one again, so a promisor remote never runs an `ext::` command; design D18), and the git directories named
    when given. The one call that needs a transport adds its own (`extra`)."""
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_NO_REPLACE_OBJECTS='1', GIT_GRAFT_FILE=NO_GRAFTS,
               GIT_SHALLOW_FILE=NO_SHALLOW, GIT_ATTR_NOSYSTEM='1', GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0',
               GIT_PAGER='cat', GIT_ALLOW_PROTOCOL='')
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


def _git(args, cwd=None, timeout=30, git_dir=None, common=None, global_config=False, input=None, extra=None) -> str:
    env = git_environment(git_dir, common, global_config)
    env.update(extra or {})
    try:
        done = subprocess.run(git_argv(args), cwd=cwd, capture_output=True, text=True, timeout=timeout, input=input,
                              env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        raise GuardError(f'git {args[0]}: {exc}') from None
    if done.returncode:
        raise GuardError(f'git {" ".join(args[:3])}: {done.stderr.strip()[-ERROR_TAIL:]}')
    return done.stdout


def git_output(args, cwd=None, timeout=30, git_dir=None, common=None, global_config=False, extra=None) -> str:
    """Public hardened git call (the runner's and the queue's): stripped standard output, GuardError on failure.
    `extra` adds environment variables (an object directory in quarantine)."""
    return _git(args, cwd=cwd, timeout=timeout, git_dir=git_dir, common=common, global_config=global_config,
                extra=extra).strip()


def git_dirs(cwd: str) -> tuple[str, str]:
    """(git directory, common git directory) of a checkout, found from `cwd`. Only before the model starts: later the
    `.git` pointer is not trusted, and the recorded directories are used instead."""
    out = _git(['rev-parse', '--path-format=absolute', '--absolute-git-dir', '--git-common-dir'], cwd).split('\n')
    if len(out) < 2 or not out[0] or not out[1]:
        raise GuardError(f'git rev-parse: no git directory for {cwd}')
    return os.path.realpath(out[0]), os.path.realpath(out[1])


def rev_parse(common: str, ref: str, extra=None) -> str | None:
    """The commit `ref` names in the repository of `common`, or None when it names none."""
    try:
        return _git(['rev-parse', '--verify', '--quiet', ref + '^{commit}'], git_dir=common,
                    extra=extra).strip() or None
    except GuardError:
        return None


def rev_list(common: str, include: list[str], exclude: list[str], timeout=30, extra=None) -> list[str]:
    """Commits reachable from `include` and from no `exclude`, oldest first, with the history the objects hold."""
    lines = '\n'.join([*include, *(f'^{sha}' for sha in exclude)]) + '\n'
    out = _git(['rev-list', '--reverse', '--ignore-missing', '--stdin'], git_dir=common, input=lines, timeout=timeout,
               extra=extra)
    return out.split()


def identity(cwd: str) -> tuple[str, str]:
    """(name, email) git gives the user's next commit in `cwd`, or two empty strings: `GIT_AUTHOR_NAME` and
    `GIT_AUTHOR_EMAIL` of this process's environment when both are set (they win over every configuration file, and
    cloud environments carry the owner's identity that way), else `user.name` and `user.email` with the global
    configuration (design D15.1). Read before the model starts; afterwards only the recorded value is used."""
    name, email = os.environ.get('GIT_AUTHOR_NAME', '').strip(), os.environ.get('GIT_AUTHOR_EMAIL', '').strip()
    if name and email:
        return name, email

    def get(key):
        try:
            return _git(['config', '--get', key], cwd, timeout=10, global_config=True).strip()
        except GuardError:
            return ''
    name, email = get('user.name'), get('user.email')
    return (name, email) if name and email else ('', '')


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


def _cat_commits(shas: list[str], cwd=None, git_dir=None, timeout=30, extra=None) -> dict:
    """Raw content of each commit of `shas`, read from the object store (no history rewriting applies to it)."""
    if not shas:
        return {}
    env = git_environment(git_dir, git_dir)
    env.update(extra or {})
    request = ('\n'.join(shas) + '\n').encode()
    try:
        sizes = subprocess.run(git_argv(['cat-file', '--batch-check']), cwd=cwd, capture_output=True,
                               timeout=timeout, input=request, env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        raise GuardError(f'git cat-file: {exc}') from None
    for line in sizes.stdout.decode(errors='replace').splitlines():
        words = line.split()
        if len(words) == 3 and words[1] == 'commit' and words[2].isdigit() and int(words[2]) > COMMIT_MAX_BYTES:
            raise GuardError(f'git cat-file: the commit {words[0][:12]} is larger than {COMMIT_MAX_BYTES} bytes')
    try:
        done = subprocess.run(git_argv(['cat-file', '--batch']), cwd=cwd, capture_output=True, timeout=timeout,
                              input=request, env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        raise GuardError(f'git cat-file: {exc}') from None
    if done.returncode:
        raise GuardError(f'git cat-file: {done.stderr.decode(errors="replace").strip()[-ERROR_TAIL:]}')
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


UTF8_NAMES = ('utf-8', 'utf8')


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


def encoding_problem(raw: bytes) -> str | None:
    """Why git could show the message of the raw commit `raw` otherwise than this check reads it, or None (design
    D16.4): an `encoding` header other than UTF-8 makes `git log` re-encode the message (an IBM037 or UTF-7 message
    hid an attribution trailer), bytes that are not strict UTF-8 are read differently by each tool, and a NUL ends
    the message for some of them."""
    header, _, message = raw.partition(b'\n\n')
    for line in header.split(b'\n'):
        key, _, value = line.partition(b' ')
        if key == b'encoding' and value.strip().decode('ascii', 'replace').lower() not in UTF8_NAMES:
            return 'the commit declares a message encoding other than UTF-8'
    try:
        raw.decode('utf-8', errors='strict')
    except UnicodeDecodeError:
        return 'the commit is not valid UTF-8'
    if b'\0' in message:
        return 'the commit message holds a NUL byte'
    return None


def carries_attribution(pattern, raw: bytes) -> bool:
    """Whether the attribution pattern matches the commit however it is decoded (design D16.4): its message as
    strict UTF-8 and in NFKC form, and the whole raw object read as Latin-1, one character per byte."""
    import unicodedata
    _header, _, message = raw.partition(b'\n\n')
    text = message.decode('utf-8', errors='replace')
    return any(pattern.search(candidate) for candidate in
               (text, unicodedata.normalize('NFKC', text), raw.decode('latin-1')))


# The relay's own attribution check (design D17.7), on top of the installed gate's pattern: what a look-alike, an
# invisible character, a different dash or a run of spaces would hide from a plain pattern.
_CONFUSABLES = {
    # Cyrillic
    'а': 'a', 'в': 'b', 'е': 'e', 'ё': 'e', 'к': 'k', 'м': 'm', 'н': 'h', 'о': 'o', 'р': 'p', 'с': 'c', 'т': 't',
    'у': 'y', 'х': 'x', 'ѕ': 's', 'і': 'i', 'ї': 'i', 'ј': 'j', 'ԁ': 'd', 'һ': 'h', 'ӏ': 'l', 'ԛ': 'q', 'ԝ': 'w',
    'А': 'A', 'В': 'B', 'Е': 'E', 'К': 'K', 'М': 'M', 'Н': 'H', 'О': 'O', 'Р': 'P', 'С': 'C', 'Т': 'T', 'Х': 'X',
    'У': 'Y', 'Ѕ': 'S', 'І': 'I', 'Ј': 'J', 'Ԁ': 'D', 'Ӏ': 'l', 'Ԛ': 'Q', 'Ԝ': 'W',
    # Greek
    'α': 'a', 'ε': 'e', 'ι': 'i', 'κ': 'k', 'ν': 'v', 'ο': 'o', 'ρ': 'p', 'τ': 't', 'υ': 'u', 'χ': 'x', 'γ': 'y',
    'Α': 'A', 'Β': 'B', 'Ε': 'E', 'Ζ': 'Z', 'Η': 'H', 'Ι': 'I', 'Κ': 'K', 'Μ': 'M', 'Ν': 'N', 'Ο': 'O', 'Ρ': 'P',
    'Τ': 'T', 'Υ': 'Y', 'Χ': 'X',
    # Latin look-alikes and dashes
    'ı': 'i', 'ɑ': 'a', 'ℓ': 'l', 'ꞵ': 'b',
    '\u2010': '-', '\u2011': '-', '\u2012': '-', '\u2013': '-', '\u2014': '-', '\u2015': '-', '\u2212': '-',
    '\ufe58': '-', '\ufe63': '-', '\uff0d': '-', '\u00ad': '',
}
_CONFUSABLE_TABLE = str.maketrans(_CONFUSABLES)
RELAY_ATTRIBUTION = re.compile(
    r'co-?authored-?by\b[^\n]{0,300}?(claude|anthropic)'
    r'|signed-?off-?by\b[^\n]{0,300}?(claude|anthropic)'
    r'|(written|authored|made|created|generated|produced)( by| with| using)[^\n]{0,80}?\bclaude\b'
    r'|noreply@anthropic\.com'
    r'|\bclaude[ -]code\b[^\n]{0,20}(generated|co-?author|attribution)'
    r'|generated[^\n]{0,40}\bwith\b[^\n]{0,40}\b(claude|anthropic)\b',
    re.IGNORECASE)
_TRAILER = re.compile(r'^([^\s:]+)[ \t]*:')


def skeleton(text: str) -> str:
    """`text` as a reader sees it: NFKC, without format characters (zero-width spaces and joiners, …), look-alike
    letters and dashes folded to ASCII, CRLF read as LF, and every run of horizontal whitespace one space."""
    import unicodedata
    text = unicodedata.normalize('NFKC', text.replace('\r\n', '\n').replace('\r', '\n'))
    text = ''.join(ch for ch in text if unicodedata.category(ch) != 'Cf')
    text = text.translate(_CONFUSABLE_TABLE)
    return re.sub(r'[^\S\n]+', ' ', text)


def relay_attribution(raw: bytes) -> str | None:
    """Why the relay's own check refuses the commit `raw`, or None (design D17.7): an attribution its skeleton shows
    anywhere in the object, or a trailer key of the last paragraph written with look-alike or invisible characters.
    A trailer's value is never restricted: it keeps the owner's own accented name."""
    text = raw.decode('utf-8', errors='replace')
    folded = skeleton(text)
    if RELAY_ATTRIBUTION.search(folded):
        return 'the message carries attribution'
    _header, _, message = text.replace('\r\n', '\n').partition('\n\n')
    paragraphs = [part for part in message.strip('\n').split('\n\n') if part.strip()]
    for line in (paragraphs[-1].split('\n') if paragraphs else []):
        match = _TRAILER.match(line)
        if match and not match.group(1).isascii() and skeleton(match.group(1)) != match.group(1):
            return 'a trailer key is written with look-alike or invisible characters'
    return None


def authorship_of(cwd, include: list[str], exclude: list[str], expected: tuple[str, str], git_dir=None,
                  timeout=30, extra=None) -> list[str]:
    """One line per commit reachable from `include` and from no `exclude` whose author or committer is not
    `expected`, whose message carries attribution, or whose content does not hash to its name. The walk uses the
    history the objects hold (no replace refs, grafts, shallow file or commit-graph) and each commit is read raw from
    the object store and hashed again. An identity that was not recorded, or a gate that cannot be loaded, fails
    every commit. `extra` names an object directory in quarantine (design D15.5)."""
    lines = '\n'.join([*include, *(f'^{sha}' for sha in exclude if sha)]) + '\n'
    shas = _git(['rev-list', '--ignore-missing', '--stdin'], cwd=cwd, git_dir=git_dir, common=git_dir, input=lines,
                timeout=timeout, extra=extra).split()
    if not shas:
        return []
    algorithm = _git(['rev-parse', '--show-object-format'], cwd=cwd, git_dir=git_dir, common=git_dir,
                     timeout=timeout, extra=extra).strip() or 'sha1'
    raw = _cat_commits(shas, cwd=cwd, git_dir=git_dir, timeout=timeout, extra=extra)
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
        author, committer, _message = _parse(content)
        encoding = encoding_problem(content)
        if encoding:
            problems.append(f'{short}: {encoding}')
        if tuple(expected) == ('', ''):
            problems.append(f'{short}: no identity is configured for this repository')
            continue
        if author != tuple(expected):
            problems.append(f'{short}: author is not the repository identity')
        if committer != tuple(expected):
            problems.append(f'{short}: committer is not the repository identity')
        if pattern is None:
            problems.append(f'{short}: the authorship gate cannot be loaded to check the message')
        elif carries_attribution(pattern, content):
            problems.append(f'{short}: the message carries attribution')
            continue
        relay = relay_attribution(content)
        if relay:
            problems.append(f'{short}: {relay}')
    return problems


# ------------------------------------------------------------------ the check's sandbox

def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def check_command(settings: dict, cwd: str, temporary: str, command: str, bwrap: str | None = None,
                  tmpfs_size: int = B.SCRATCH_TMPFS_BYTES, directory: str | None = None) -> list[str]:
    """The bubblewrap command that runs `command` with the run's own denials: the run's `denyRead` hidden, its
    `allowRead` shown read-only, writes only to the worktree and `temporary`, no network, a private home and private
    `/tmp`, `/var/tmp` and `/dev/shm` of `tmpfs_size` bytes each, a read-only root and `/dev`, and no user namespace
    of its own, so no file system it mounts (design D18.9). The worktree's `.git` stays read-only. Raises GuardError
    without bubblewrap, when bubblewrap cannot forbid user namespaces here, or when the worktree has no `.git` or is
    reached through a symbolic link: an unsandboxed check is never run. `directory` is where the command starts, a
    directory of the worktree (the worktree itself by default)."""
    bwrap = bwrap or shutil.which('bwrap')
    if not bwrap:
        raise GuardError('bubblewrap is not installed')
    try:
        lock = B.userns_lock(bwrap)
    except B.UsernsError as exc:
        raise GuardError(str(exc)) from None
    filesystem = settings['sandbox']['filesystem']
    work = os.path.realpath(cwd)
    temp = os.path.realpath(temporary)
    home = os.path.join(temp, 'home')
    pointer = os.path.join(work, '.git')
    if not os.path.lexists(pointer):
        # bubblewrap would create the mount point on the real disk: a check without a git pointer is not run.
        raise GuardError('the worktree has no .git pointer to protect')
    if os.path.islink(pointer) or os.path.islink(os.path.normpath(cwd)):
        # bubblewrap follows a link at both ends of a bind: the run's link would show its target to the check.
        raise GuardError('the worktree or its .git is a symbolic link')
    os.makedirs(home, exist_ok=True)
    # The run's view of the system on an empty root (design D16.5), not `/` with holes in it.
    argv = [bwrap, '--die-with-parent', '--new-session', '--unshare-all', *lock, *B.system_view_args(),
            '--dev', '/dev', '--proc', '/proc', *B.private_tmpfs(tmpfs_size)]
    hidden = []

    def hide(path):
        if os.path.isdir(path) and not os.path.islink(path):
            hidden.append(path)
            return B.hidden_directory(path)
        if os.path.lexists(path):
            return ['--ro-bind', '/dev/null', path]
        return []

    denied = sorted(dict.fromkeys(filesystem['denyRead']), key=len)
    for path in denied:
        if B.in_system_view(path):   # only what the view shows needs hiding; the rest does not exist here
            argv += hide(path)
    readable = [path for path in filesystem.get('allowRead') or [] if path not in (work, temp)]
    for path in sorted(dict.fromkeys(readable), key=len):
        if os.path.exists(path):
            argv += ['--ro-bind', path, path]
    argv += ['--bind', work, work, '--bind', temp, temp]
    argv += ['--ro-bind', pointer, pointer]
    # A denied location inside something shown again (a credential file in a tool's folder) is hidden once more.
    shown = [*readable, work, temp]
    for path in denied:
        if any(_inside(path, root) and path != root for root in shown):
            argv += hide(path)
    argv += B.read_only_view(hidden)
    for name in os.environ:
        if name not in KEPT_ENVIRONMENT and not name.startswith('LC_'):
            argv += ['--unsetenv', name]
    # git stops when a system configuration file exists and cannot be read; none is read here (design D17.9).
    argv += ['--setenv', 'HOME', home, '--setenv', 'TMPDIR', temp, '--setenv', 'GIT_CONFIG_NOSYSTEM', '1',
             '--chdir', directory or work, '--', 'sh', '-c', command]
    return argv
