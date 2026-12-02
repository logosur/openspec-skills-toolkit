#!/usr/bin/env python3
"""Machine role: which machine runs the automation that has effects outside the machine.

Two machines can install the same toolkit and share the same private override. Without a role both would run the
routines, wake the supervisors, switch the provider and keep the remote-control sessions alive. The config piece
`machine-role` (~/.claude/toolkit/config/machine-role.json) says which one stays quiet:

    {"hosts": {"<host name>": "standby"}, "default": "active"}

The host key is `socket.gethostname()`; a host without an entry takes `default`. Shipped, every host is `active`, so a
machine on its own behaves exactly as if this module did not exist. Everything that only reads keeps working on
`standby`; only the actors listed in HELD stop.

This module fails open: a missing or corrupt piece, a value that is not `active` or `standby`, or any error reads as
`active`, so a broken file can never silence a machine. `MACHINE_ROLE_HOST` replaces the host name (tests, or a host
whose name changes).

Python:  from machine_role import is_standby; if is_standby(): return
Shell:   python3 ~/.claude/scripts/machine-role status | set active|standby | exec-if-active -- CMD...
"""
from __future__ import annotations

import os
import socket
import sys
import time

_HERE = os.path.dirname(os.path.realpath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

ACTIVE, STANDBY = 'active', 'standby'
ROLES = (ACTIVE, STANDBY)
PIECE = 'machine-role'
DEFAULTS = {'hosts': {}, 'default': ACTIVE}

# The actors a standby machine holds (outside effects only), as `status` lists them.
HELD = (
    'routines tick (no routine is started)',
    'supervisor-lock watchdog: no wake-up, no desktop notice, no title sync; revive plans no target',
    'supervisor-lock acquire and reclaim (no supervisor lock is taken)',
    'supervisor-lock usage-role --claim (usage-watch keeps measuring; only the claim is held)',
    'the claude-rc unit (its ExecStart runs through `machine-role exec-if-active`)',
    'fallback-mode tick (no provider switch)',
)
MESSAGE = ('Esta máquina está en reserva: `machine-role set active` aquí y `machine-role set standby` en la otra')


def hostname() -> str:
    return os.environ.get('MACHINE_ROLE_HOST') or socket.gethostname()


def resolve_from(cfg, host: str) -> tuple[str, str]:
    """(role, why) for `host` from the values of the config piece. Never raises: anything unexpected is `active`."""
    try:
        hosts = cfg.get('hosts')
        if isinstance(hosts, dict) and host in hosts:
            value = hosts[host]
            if value in ROLES:
                return value, 'this host has its own entry in the config piece'
            return ACTIVE, 'this host has an entry that is neither active nor standby (read as active)'
        default = cfg.get('default')
        if default in ROLES:
            return default, 'no entry for this host: the default of the config piece'
        return ACTIVE, 'the default is neither active nor standby (read as active)'
    except Exception:
        return ACTIVE, 'the config piece could not be read (read as active)'


def resolve() -> tuple[str, str]:
    """(role, why) of this host from the installed piece. Never raises: anything unexpected is `active`."""
    try:
        from toolkit_config import load
        return resolve_from(load(PIECE, DEFAULTS), hostname())
    except Exception:
        return ACTIVE, 'the config piece could not be read (read as active)'


def role() -> str:
    return resolve()[0]


def is_standby() -> bool:
    return role() == STANDBY


def notice(text: str, stamp_path: str | None = None, every_s: int = 3600) -> bool:
    """Print one line on stdout; with a stamp file, at most once per `every_s`. True when it was printed."""
    try:
        if stamp_path:
            if time.time() - os.stat(stamp_path).st_mtime < every_s:
                return False
    except OSError:
        pass
    print(text)
    if stamp_path:
        try:
            os.makedirs(os.path.dirname(stamp_path), exist_ok=True)
            with open(stamp_path, 'w') as fh:
                fh.write(text + '\n')
        except OSError:
            pass
    return True
