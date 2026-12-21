"""The provider's health, checked without spending tokens (design D4, evidence E15): a GET of the configured health
URL (a metadata read answered by the local service), and, when it does not answer, one attempt to start the
configured user service. Only the launcher ever sends a generation request."""
from __future__ import annotations

import os
import signal
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

from . import config as C
from . import opencode as OC

PROBE_TIMEOUT_S = 3
VERSION_TIMEOUT_S = 10   # the client's `--version`; a longer one is a client that hangs (reported, not waited for)


def probe(url: str, timeout: float = PROBE_TIMEOUT_S) -> bool:
    """True when the health URL answers with a success status."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except (urllib.error.URLError, OSError, ValueError):
        return False


def start_service(service: str) -> bool:
    """Ask systemd (user instance) to start `service`; True when the request succeeded."""
    try:
        return subprocess.run(['systemctl', '--user', 'start', service], capture_output=True,
                              timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def check(cfg: dict, start: bool = True) -> dict:
    """{'ok': bool, 'started': bool, 'checked': bool}. Without a `health_url` nothing is probed and the provider
    counts as available (`checked` false): it is then known by its runs. When the URL does not answer and `start` is
    true, the configured service (when there is one) is started once and the URL is probed again for up to
    `provider.start_wait_s` seconds. The probe sends no credential."""
    provider = cfg['provider']
    url = (provider.get('health_url') or '').strip()
    if not url:
        return {'ok': True, 'started': False, 'checked': False}
    if probe(url):
        return {'ok': True, 'started': False, 'checked': True}
    if not start:
        return {'ok': False, 'started': False, 'checked': True}
    service = (provider.get('service') or '').strip()
    started = start_service(service) if service else False
    if not started:
        # Nothing was started, so a second probe would ask the same thing again.
        return {'ok': False, 'started': False, 'checked': True}
    deadline = time.monotonic() + provider['start_wait_s']
    while True:
        if probe(url):
            return {'ok': True, 'started': True, 'checked': True}
        if time.monotonic() >= deadline:
            return {'ok': False, 'started': started, 'checked': True}
        time.sleep(0.2)


def change(previous, ok: bool, episode, notified_episode) -> str | None:
    """What a new health result means: 'down' (a change to false, and no notice yet in this episode), 'up' (it
    answers again after being down) or None."""
    if not ok and previous is not False and notified_episode != episode:
        return 'down'
    if ok and previous is False:
        return 'up'
    return None


# ------------------------------------------------------------------ the opencode client's version

def read_version(path: str, timeout: float = VERSION_TIMEOUT_S) -> dict:
    """{'version': text or None, 'problem': why there is none}: the client's `--version`, asked with a private empty
    home, a clean environment, no input and a time limit, in a process group of its own that is ended when it does not
    answer in time. Nothing of the user's configuration is in reach and no request is made."""
    with tempfile.TemporaryDirectory(prefix='fallback-version-') as home:
        env = {'HOME': home, 'PATH': os.defpath, 'TMPDIR': home, 'OPENCODE_DISABLE_AUTOUPDATE': '1',
               **{f'XDG_{name}_HOME': os.path.join(home, name.lower()) for name in ('CONFIG', 'DATA', 'CACHE', 'STATE')}}
        try:
            process = subprocess.Popen([path, '--version'], cwd=home, env=env, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                       errors='replace', start_new_session=True)
        except OSError as exc:
            return {'version': None, 'problem': f'cannot start it ({type(exc).__name__})'}
        try:
            out, _ = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)   # its own group, made above, and the process is still ours
            except OSError:
                pass
            process.wait()
            process.stdout.close()
            return {'version': None, 'problem': f'no answer within {timeout:g} s'}
    version = OC.parse_version(out[:2000]) if process.returncode == 0 else None
    return {'version': version, 'problem': None if version else 'it did not print a version'}


def engine_versions(cfg: dict, stored) -> dict:
    """The version of the client of every opencode provider of the chain that has a binary, by provider name:
    `{'path', 'size', 'mtime_ns', 'version', 'problem'}`. An entry whose file is the one that was read (same real path,
    size and modification time) is kept without starting anything; a changed or new file is read. Providers without a
    binary have no entry. Only the tick and `doctor` call this: `status` reads what the tick kept."""
    stored = stored if isinstance(stored, dict) else {}
    out = {}
    for entry in C.chain(cfg):
        if C.engine_of(entry) != 'opencode':
            continue
        path = C.opencode_binary(entry)[0]
        if path is None:
            continue
        path = os.path.realpath(path)
        try:
            info = os.stat(path)
        except OSError:
            continue
        key = {'path': path, 'size': info.st_size, 'mtime_ns': info.st_mtime_ns}
        kept = stored.get(entry['name'])
        if isinstance(kept, dict) and all(kept.get(name) == value for name, value in key.items()):
            out[entry['name']] = kept
        else:
            out[entry['name']] = dict(key, **read_version(path))
    return out
