"""Which commands a matter may carry, and running them with a limit.

A matter comes from any piece, also from a restricted routine, so its commands are stored only when script AND subcommand
are in `commands` of the config piece. What runs is the configured script, never the path that was given.
"""
from __future__ import annotations

import os
import shutil
import subprocess

CHECK_S, ACTION_S = 10, 120
HOLDS, OVER, UNKNOWN = 'holds', 'over', 'unknown'
ORDER = '{order}'       # in the command of an option: the words with which the developer chose it
_KEEP = ('CLAUDE_CONFIG_DIR', 'CLAUDE_TOOLKIT_')     # of the machine; every other CLAUDE* belongs to a session


def allowed(argv, cfg):
    """`argv` with the configured script in front if it is in the list, else None."""
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and '\0' not in a for a in argv):
        return None
    script = os.path.realpath(os.path.expanduser(argv[0]))
    for line in cfg['commands']:
        known, *sub = line.split()
        known = os.path.expanduser(known)
        if os.path.realpath(known) == script and sub and argv[1:1 + len(sub)] == sub:
            return [known, *argv[1:]]
    return None


def clean_env(extra=None) -> dict:
    """This environment without what ties a process to the session that started it."""
    env = {k: v for k, v in os.environ.items() if not k.startswith('CLAUDE') or k.startswith(_KEEP)}
    env.update(extra or {})
    return env


def run(argv, timeout, **kwargs) -> tuple[int | None, str]:
    """Exit code (None: it did not start or did not end in time) and output."""
    try:
        r = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors='replace', timeout=timeout,
                           env=kwargs.pop('env', None) or clean_env(), **kwargs)
        return r.returncode, r.stdout + r.stderr
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return None, str(exc)


def check(item, cfg) -> str:
    """Does the matter still hold? Only an exit 1 says that it is over, and not the one of a program that broke."""
    argv = allowed(item.get('check'), cfg)
    if not argv:
        return UNKNOWN
    code, out = run(argv, CHECK_S)
    return UNKNOWN if 'Traceback (most recent call last)' in out else {0: HOLDS, 1: OVER}.get(code, UNKNOWN)


def session_env() -> dict:
    """The display variables of the user manager now: a service started before the desktop does not have them."""
    code, out = run(['systemctl', '--user', 'show-environment'], 5)
    names = ('DISPLAY', 'WAYLAND_DISPLAY', 'XAUTHORITY', 'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS', 'XDG_CURRENT_DESKTOP',
             'XDG_SESSION_TYPE', 'XDG_DATA_DIRS', 'PATH')
    found = dict(line.split('=', 1) for line in out.splitlines() if '=' in line) if code == 0 else {}
    return {k: v for k, v in found.items() if k in names and not v.startswith("$'")}


def scoped(argv) -> list[str]:
    """`argv` in a scope of its own, so what it starts survives a restart of the service."""
    binary = shutil.which('systemd-run')
    return [binary, '--user', '--scope', '--collect', '--quiet', '--', *argv] if binary else list(argv)
