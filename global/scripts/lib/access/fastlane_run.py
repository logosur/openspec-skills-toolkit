"""Running fastlane for `stores` (design D9, D11 and D13 of access-setup-assistant).

fastlane reads Fastfile, Appfile, Supplyfile, plugins, `.env*`, binaries and metadata from the working directory, and
every option from an environment variable. So it runs in a new empty private directory, with an environment built
from an allow-list, a closed stdin and no shell. Nothing here decides what may be asked: that is `fastlane_policy`.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import selectors
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import unicodedata
from typing import NamedTuple

# Every variable of the caller that reaches fastlane. Everything else is dropped: SUPPLY_*, DELIVER_*, PILOT_*,
# FASTLANE_*, SPACESHIP_*, APP_STORE_*, RUBYOPT, RUBYLIB, BUNDLE_* among them.
ENV_NAMES = ('HOME', 'USER', 'LOGNAME', 'SHELL', 'LANG', 'LANGUAGE', 'TERM', 'TMPDIR', 'TZ', 'GEM_HOME', 'GEM_PATH',
             'RBENV_ROOT', 'ASDF_DIR', 'ASDF_DATA_DIR', 'JAVA_HOME', 'ANDROID_HOME', 'ANDROID_SDK_ROOT',
             'XDG_RUNTIME_DIR', 'SSL_CERT_FILE', 'SSL_CERT_DIR', 'http_proxy', 'https_proxy', 'no_proxy',
             'HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY')
ENV_ADDED = {'FASTLANE_SKIP_UPDATE_CHECK': '1', 'FASTLANE_OPT_OUT_USAGE': '1', 'FASTLANE_HIDE_CHANGELOG': '1',
             'FASTLANE_DISABLE_COLORS': '1'}
UTF8_LOCALE = 'en_US.UTF-8'
DEFAULT_TIMEOUT = 1800
VERSION_TIMEOUT = 15
_VERSION_LINE = re.compile(r'fastlane ([0-9]+\.[0-9]+\.[0-9]+)')
MAX_TIMEOUT = 10 ** 7                    # a longer configured wait is this one: larger numbers overflow a clock
STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
_POLL = 0.05
_DRAIN = 2.0                             # to read what is left after the group was killed
MAX_LINES = 60
REDACTED = '[redacted]'
# A whole private-key block, with real or escaped newlines; one with a start and no end runs to the end of the text.
# The header is assembled: written out it would look like a key to a scanner.
_DASHES = '-' * 5
_KEY_BLOCK = re.compile(_DASHES + r'BEGIN [A-Z0-9 ]*PRIVATE KEY' + _DASHES + r'.*?(?:' + _DASHES
                        + r'END [A-Z0-9 ]*PRIVATE KEY' + _DASHES + r'|\Z)', re.DOTALL)


class NotStarted(Exception):
    """fastlane could not be executed at all."""


class Stopped(Exception):
    """The wrapper received a stop signal (its number is the argument) while asking fastlane for its version."""


class Result(NamedTuple):
    status: int           # fastlane's exit status; negative: the signal that ended it
    output: str           # stdout and stderr merged, whole and NOT redacted: only `clean_output` makes it printable
    timed_out: bool = False
    stopped_by: int = 0   # the signal the wrapper received, which made it kill fastlane


def path_entries(environ) -> list[str]:
    """The absolute entries of PATH: a relative one, the empty one included, names the caller's directory."""
    return [entry for entry in environ.get('PATH', '').split(os.pathsep) if os.path.isabs(entry)]


def find_binary(environ) -> str | None:
    """The absolute path of the `fastlane` on the absolute entries of PATH, or None."""
    for entry in path_entries(environ):
        candidate = os.path.join(entry, 'fastlane')
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def child_environment(environ, added: dict | None = None) -> dict:
    """The environment fastlane gets: the allow-listed variables of ENVIRON, the fixed ones and ADDED."""
    env = {name: value for name, value in environ.items() if name in ENV_NAMES or name.startswith('LC_')}
    env['PATH'] = os.pathsep.join(path_entries(environ))
    effective = env.get('LC_ALL') or env.get('LC_CTYPE') or env.get('LANG') or ''
    if not re.search(r'utf-?8', effective, re.IGNORECASE):
        env['LANG'] = env['LC_ALL'] = UTF8_LOCALE
    env.update(ENV_ADDED)
    env.update(added or {})
    return env


def timeout_seconds(section: object) -> float:
    """`timeout_seconds` of the `fastlane` object of the `stores` piece when it is a positive number, else 1800."""
    value = section.get('timeout_seconds') if isinstance(section, dict) else None
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < float('inf'):
        return min(value, MAX_TIMEOUT)
    return DEFAULT_TIMEOUT


@contextlib.contextmanager
def _stop_signals():
    """The list of the stop signals received. They only add to it, so nothing here is interrupted half-way: not the
    start of fastlane and not the removal of what was written for it."""
    received: list[int] = []
    previous = {}
    if threading.current_thread() is threading.main_thread():
        for number in STOP_SIGNALS:
            previous[number] = signal.signal(number, lambda caught, _frame: received.append(caught))
    try:
        yield received
    finally:
        for number, handler in previous.items():
            signal.signal(number, signal.SIG_DFL if handler is None else handler)


def _kill_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def _has_ended(pid: int) -> bool:
    """Without reaping it: while its zombie is there the process group id cannot become someone else's."""
    try:
        return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
    except ChildProcessError:
        return True


def _supervise(proc: subprocess.Popen, timeout: float, received: list) -> Result:
    """Collect the output of PROC. Its whole process group is killed when it ends (nothing it started stays), when the
    time is up and when the wrapper was told to stop."""
    chunks: list[bytes] = []
    deadline = time.monotonic() + timeout
    drain_until = None
    timed_out, stopped_by = False, 0
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ)
            reading = True
            while True:
                ended = _has_ended(proc.pid)
                if drain_until is None:
                    if received:
                        stopped_by = received[0]
                    elif not ended and time.monotonic() >= deadline:
                        timed_out = True
                    if ended or stopped_by or timed_out:
                        _kill_group(proc.pid)
                        drain_until = time.monotonic() + _DRAIN
                if not reading:
                    time.sleep(_POLL)
                elif selector.select(_POLL):
                    data = os.read(proc.stdout.fileno(), 65536)
                    if data:
                        chunks.append(data)
                    else:
                        selector.unregister(proc.stdout)
                        reading = False
                if drain_until is not None and ((not reading and _has_ended(proc.pid))
                                                or time.monotonic() >= drain_until):
                    break
    finally:
        _kill_group(proc.pid)
        proc.stdout.close()
        status = proc.wait()
    return Result(status, b''.join(chunks).decode('utf-8', 'replace'), timed_out, stopped_by)


def _write_key_file(directory: str, document: dict) -> str:
    """DOCUMENT as a new JSON file only the user can read, in DIRECTORY (itself private)."""
    path = os.path.join(directory, 'api_key.json')
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
        os.fchmod(descriptor, 0o600)
        json.dump(document, handle)
    return path


def run(binary: str, arguments: list[str], environ, added: dict | None = None,
        timeout: float = DEFAULT_TIMEOUT, key_document: dict | None = None) -> Result:
    """BINARY with ARGUMENTS in a new empty private directory, whose parent is new and holds nothing else, in its own
    process group (a session of its own, so it has no terminal to prompt on).

    KEY_DOCUMENT is the iOS API key: it exists as a file, named by APP_STORE_CONNECT_API_KEY_PATH, in a private
    directory apart from the working one, from before the start until the run ends in any way but a SIGKILL."""
    with _stop_signals() as received:
        parent = tempfile.mkdtemp(prefix='stores-fastlane-')
        key_directory = None
        try:
            work = os.path.join(parent, 'work')
            os.mkdir(work, 0o700)
            os.chmod(work, 0o700)
            added = dict(added or {})
            if key_document is not None:
                key_directory = tempfile.mkdtemp(prefix='stores-fastlane-key-')
                added['APP_STORE_CONNECT_API_KEY_PATH'] = _write_key_file(key_directory, key_document)
            env = child_environment(environ, added)
            if received:
                return Result(1, '', stopped_by=received[0])
            try:
                proc = subprocess.Popen([binary, *arguments], cwd=work, env=env, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
            except (OSError, ValueError) as err:
                raise NotStarted(type(err).__name__) from None
            return _supervise(proc, timeout, received)
        finally:
            if key_directory:
                shutil.rmtree(key_directory, ignore_errors=True)
            shutil.rmtree(parent, ignore_errors=True)


_PEM_FILE = re.compile(r'\s*' + _DASHES + r'BEGIN [A-Z ]*PRIVATE KEY' + _DASHES + r'\s[A-Za-z0-9+/=\s]+'
                       + _DASHES + r'END [A-Z ]*PRIVATE KEY' + _DASHES + r'\s*')


def is_pem_private_key(text: str) -> bool:
    """One PEM private-key block and nothing else: what a `.p8` file must be before its text is passed on."""
    return _PEM_FILE.fullmatch(text) is not None


def holds_private_key(content: bytes) -> bool:
    """Whether CONTENT has the start of a PEM private-key block anywhere, with real or escaped newlines (so a
    service-account JSON too): what must not be uploaded in the place of a text file."""
    return _KEY_BLOCK.search(content.decode('latin-1')) is not None


def detect(environ) -> tuple[bool, str | None]:
    """(whether there is a fastlane, its version or None when unknown). It runs as any operation does, without a
    credential. The version is the last line that is exactly `fastlane N.N.N`; a failed or late run says nothing."""
    binary = find_binary(environ)
    if binary is None:
        return False, None
    try:
        result = run(binary, ['--version'], environ, timeout=VERSION_TIMEOUT)
    except (NotStarted, OSError):
        return True, None
    if result.stopped_by:
        raise Stopped(result.stopped_by)
    if result.status or result.timed_out:
        return True, None
    found = [match.group(1) for match in map(_VERSION_LINE.fullmatch, result.output.splitlines()) if match]
    return True, found[-1] if found else None


def key_lines(pem: str) -> set[str]:
    """The body lines of 8 characters or more of the key PEM, each also with `/` written as backslash-slash."""
    text = pem.replace('\\r', '\n').replace('\\n', '\n')
    text = re.sub(_DASHES + r'[^-\n]*' + _DASHES, '\n', text)
    lines = set(re.findall(r'[A-Za-z0-9+/=]{8,}', text))
    return lines | {line.replace('/', '\\/') for line in lines}


def redact(text: str, keys=()) -> str:
    """TEXT without private-key blocks and without any body line of the KEYS (PEM texts), wherever one appears: that
    covers real newlines and the escaped form of a JSON file, where the lines are joined by backslash-n."""
    text = _KEY_BLOCK.sub(REDACTED, text)
    for line in sorted({line for pem in keys for line in key_lines(pem)}, key=len, reverse=True):
        text = text.replace(line, REDACTED)
    return text


def clean_output(text: str, keys=()) -> tuple[list[str], int]:
    """What may be printed of fastlane's output, and how many lines there were. Redacted whole FIRST, so a block that
    the cut would halve cannot slip through; then the last MAX_LINES, with control characters replaced."""
    lines = redact(text, keys).splitlines()
    shown = [''.join('?' if ch != '\t' and unicodedata.category(ch) == 'Cc' else ch for ch in line)
             for line in lines[-MAX_LINES:]]
    return shown, len(lines)
