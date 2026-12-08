"""Required Linux Bash and file-tool containment for fallback CLI processes (design D13 and D15).

The CLI itself applies the Bash settings with bubblewrap and socat, and its permission rules constrain Read, Edit and
Write. This module builds both sets of restrictive settings, checks the Bash dependencies before provider work, and
keeps launch failures outside state.json so an old episode is never revived by a launcher error.
"""
from __future__ import annotations

import json
import os
import shutil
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


def settings(cfg: dict, cwd: str, temporary: str, extra_deny=()) -> dict:
    """CLI settings whose containment keys are authoritative over every caller-supplied settings argument.
    `extra_deny` names paths the caller adds to the read denials (the credential file of the provider)."""
    sandbox = cfg['sandbox']
    # An empty entry (no credential file configured) denies nothing.
    denied = _real_paths(value for value in (*sandbox['deny_read'], *sandbox['other_checkouts'], *extra_deny)
                         if isinstance(value, str) and value.strip())
    file_denied = list(dict.fromkeys([*denied, *_inherited_additional_directories()]))
    work = os.path.realpath(cwd)
    temp = os.path.realpath(temporary)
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
                'denyRead': denied,
            },
            'network': {'allowedDomains': [*providers, *sandbox['network_allowed_domains']]},
        },
    }
