"""Required Linux Bash sandbox for fallback CLI processes (design D13).

The CLI itself applies these settings to Bash with bubblewrap and socat. This module builds the restrictive settings,
checks both dependencies before provider work, and keeps launch failures outside state.json so an old episode is never
revived by a launcher error.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from urllib.parse import urlparse

from . import paths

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
            json.dump({'message': message}, fh)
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


def _host(url: str) -> str:
    parsed = urlparse(url)
    if not parsed.hostname:
        raise ValueError('provider URL has no host for the sandbox network allow-list')
    host = f'[{parsed.hostname}]' if ':' in parsed.hostname else parsed.hostname
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    return f'{host}:{port}'


def settings(cfg: dict, cwd: str, temporary: str) -> dict:
    """CLI settings whose sandbox keys are authoritative over every caller-supplied settings argument."""
    sandbox = cfg['sandbox']
    denied = _real_paths([*sandbox['deny_read'], *sandbox['other_checkouts']])
    providers = [_host(cfg['provider']['base_url'])]
    health = cfg['provider'].get('health_url', '')
    if health:
        health_host = _host(health)
        if health_host not in providers:
            providers.append(health_host)
    return {
        'tui': 'default',
        'sandbox': {
            'enabled': True,
            'failIfUnavailable': True,
            'autoAllowBashIfSandboxed': True,
            'allowUnsandboxedCommands': False,
            'excludedCommands': [],
            'filesystem': {
                'allowWrite': [os.path.realpath(cwd), os.path.realpath(temporary)],
                'denyRead': denied,
            },
            'network': {'allowedDomains': [*providers, *sandbox['network_allowed_domains']]},
        },
    }
