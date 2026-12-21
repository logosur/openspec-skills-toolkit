"""What the launchers of every engine check before they start a model (`claude-fallback`, `fallback-opencode`): the
environment a reserve process may inherit, the options a launcher takes from its caller and the directory it may work in.
One copy, so that a run of one engine is held to what a run of the other is.
"""
from __future__ import annotations

import fnmatch
import os

from . import sandbox as B

SENSITIVE_SUFFIXES = ('_TOKEN', '_KEY', '_SECRET', '_PASSWORD')
# What never reaches the CLI, whatever `env_keep` says (design D18): the desktop session (its X server, its Wayland
# and D-Bus sockets, the runtime directory they live in) and the user's XDG locations, which the private home
# replaces; and the locations of the machine only the gate needs (the config piece, the module's state, the question
# queue, its own records, the credential file it redacts, the run's clone and id), which its hook command alone gets
# (`gate_command`). The launcher itself keeps `XDG_RUNTIME_DIR` for `systemctl --user`, which starts the provider.
GATE_ONLY = ('CLAUDE_TOOLKIT_CONFIG_DIR', 'FALLBACK_MODE_HOME', 'ASK_QUEUE_DIR', 'FALLBACK_MODE_GATE_LOG',
             'FALLBACK_MODE_TOKEN_FILE', 'FALLBACK_MODE_WORK_ROOT', 'FALLBACK_MODE_RUN_ID', 'FALLBACK_MODE_PROVIDER')
NEVER_IN_CHILD = ('DISPLAY', 'WAYLAND_DISPLAY', 'XAUTHORITY', 'DBUS_*', 'XDG_*', *GATE_ONLY)


def kept_environment(patterns: list[str]) -> dict[str, str]:
    """Allow patterns never override sensitive suffixes; provider credentials are added later by the launcher."""
    return {key: value for key, value in os.environ.items()
            if not key.endswith(SENSITIVE_SUFFIXES)
            and any(fnmatch.fnmatchcase(key, pattern) for pattern in patterns)}


def option_values(args: list[str], name: str) -> tuple[list[str], list[str]]:
    """Remove every occurrence of an option and return (remaining args, its values)."""
    rest, values = [], []
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == name:
            if index + 1 < len(args):
                values.append(args[index + 1])
                index += 2
            else:
                rest.append(arg)
                index += 1
        elif arg.startswith(name + '='):
            values.append(arg.split('=', 1)[1])
            index += 1
        else:
            rest.append(arg)
            index += 1
    return rest, values


NESTED_DEPTH = 3
NESTED_LIMIT = 20000


def enclosing_repository(path: str) -> str | None:
    """The first directory from `path` up that holds a `.git` entry, found without running git."""
    current = path
    while True:
        if os.path.lexists(os.path.join(current, '.git')):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def nested_repository(path: str) -> str | None:
    """A repository within `NESTED_DEPTH` levels below `path`, or `path` itself when there are too many entries to
    look at (an answer that cannot be given is a refusal)."""
    seen = 0
    for base, dirs, files in os.walk(path, followlinks=False):
        depth = base[len(path):].count(os.sep)
        seen += len(dirs) + len(files)
        if seen > NESTED_LIMIT:
            return path
        if '.git' in dirs or '.git' in files:
            return base
        if depth >= NESTED_DEPTH:
            dirs[:] = []
    return None


def isolation_refusal(cwd: str, run_id: str) -> tuple[str | None, dict | None]:
    """(why this directory is no place for a reserve process, or None; the run's isolation record) (design D15.8).
    A queued run starts in the private clone the runner made for it; a session opened by hand starts outside every
    repository."""
    real = os.path.realpath(cwd)
    if run_id:
        try:
            from . import isolation
            record = isolation.load(run_id)
            root = os.path.realpath(B.runs_temp_root())
        except Exception:
            record, root = None, None
        clone = os.path.realpath(record['clone']) if record and record.get('clone') else None
        if clone and clone == real and real.startswith(root + os.sep):
            return None, record
        return f'run {run_id} has no private repository at {real}', None
    found = enclosing_repository(real)
    if found:
        return (f'{real} is inside the git repository {found}; a reserve process works only in the private '
                'repository of a queued run (fallback-mode run add)'), None
    found = nested_repository(real)
    if found:
        return (f'{real} holds the git repository {found}; open a reserve session outside every repository, or '
                'queue a run (fallback-mode run add)'), None
    return None, None
