"""Which commands a matter may carry, and running them with a limit.

A matter comes from any piece, also from a restricted routine, so its commands are stored only when a line of the config piece
has them: of `checks` what runs by itself, of `commands` what the developer presses or chooses. What runs is the configured
script, never the path that was given.
"""
from __future__ import annotations

import os
import pwd
import shutil
import subprocess

import notice_client
from notices import settings

CHECK_S, ACTION_S = 10, 120
HOLDS, OVER, UNKNOWN = 'holds', 'over', 'unknown'
ORDER = '{order}'       # in the command of an option: the words with which the developer chose it
_KEEP = ('CLAUDE_CONFIG_DIR', 'CLAUDE_TOOLKIT_')     # of the machine; every other CLAUDE* belongs to a session


def allowed(argv, lines):
    """`argv` with the configured script in front if one of these lines has it, else None. A line has the script, its first
    words and its options: all of them have to be there, and no other option."""
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and '\0' not in a for a in argv):
        return None
    script = os.path.realpath(os.path.expanduser(argv[0]))
    given = {a.split('=')[0] for a in argv[1:] if a.startswith('-')}
    for line in lines:
        known, *words = line.split()
        known = os.path.expanduser(known)
        first = [w for w in words if not w.startswith('-')]
        if os.path.realpath(known) == script and first and argv[1:1 + len(first)] == first and given == set(words) - set(first):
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
    argv = allowed(item.get('check'), cfg['checks'])
    if not argv:
        return UNKNOWN
    code, out = run(argv, CHECK_S)
    return UNKNOWN if 'Traceback (most recent call last)' in out else {0: HOLDS, 1: OVER}.get(code, UNKNOWN)


def may_open(program) -> bool:
    """A trial opens nothing in the real app: only a stand-in of its own folder may be started to prepare or open a session."""
    if not program or not notice_client.rehearsal():
        return bool(program)
    own = os.path.realpath(pwd.getpwuid(os.getuid()).pw_dir)
    machine = {own, os.path.join(own, '.claude', 'state', 'notices')}
    return any(os.path.realpath(program).startswith(folder + os.sep)
               for folder in {os.path.realpath(os.path.expanduser('~')), os.path.realpath(settings.state_dir())} - machine)


def session_env() -> dict:
    """The display variables of the user manager now: a service started before the desktop does not have them."""
    if notice_client.rehearsal():
        return {}
    code, out = run(['systemctl', '--user', 'show-environment'], 5)
    names = ('DISPLAY', 'WAYLAND_DISPLAY', 'XAUTHORITY', 'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS', 'XDG_CURRENT_DESKTOP',
             'XDG_SESSION_TYPE', 'XDG_DATA_DIRS', 'PATH')
    found = dict(line.split('=', 1) for line in out.splitlines() if '=' in line) if code == 0 else {}
    return {k: v for k, v in found.items() if k in names and not v.startswith("$'")}


def scoped(argv) -> list[str]:
    """`argv` in a scope of its own, so what it starts survives a restart of the service."""
    binary = shutil.which('systemd-run')
    return [binary, '--user', '--scope', '--collect', '--quiet', '--', *argv] if binary else list(argv)
