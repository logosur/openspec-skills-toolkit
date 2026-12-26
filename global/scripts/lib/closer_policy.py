#!/usr/bin/env python3
"""Are closing sessions used in this supervision? One answer for every command that opens, wakes or counts on one.

A closing session (`supervisor-lock beat --closer`) is one more live Claude process that waits most of the time. On a
low-performance machine that process costs more than it saves, so there it is off unless the developer asks for it.
What decides, first match wins:

    1. the developer's order for that supervision (`supervisor-lock closer on|off --order '<his words>'`), kept in
       <supervisor home>/closers/<lock key>.json until he changes it
    2. `closer_sessions` of the config piece `supervision`: `on` or `off`
    3. `auto` (the default, and any other value): off on a low-performance machine, on elsewhere

Low-performance: `closer_weak_ram_gib` GiB of RAM or less (16), or `closer_weak_threads` CPU threads or less (8). Both
are measured on this machine; a measure that cannot be read does not count, and with neither the sessions stay on, as
they were before this option. TOOLKIT_MACHINE_RAM_GIB and TOOLKIT_MACHINE_THREADS replace the measures (tests).

Read by supervisor-lock and by the scripts that wake sessions (account-switch, project-pause, session-nudge).
"""
import glob
import json
import os
from collections import namedtuple

try:
    from toolkit_config import load_checked
except ImportError:   # a copy without the toolkit library: the defaults
    def load_checked(piece, defaults):
        return dict(defaults)

DEFAULTS = {'closer_sessions': 'auto', 'closer_weak_ram_gib': 16, 'closer_weak_threads': 8}
MODES = ('on', 'off')

Decision = namedtuple('Decision', 'on source why')   # source: `order`, `config` or `machine`


def home():
    return os.path.expanduser(os.environ.get('SUPERVISOR_LOCK_HOME') or '~/.claude/supervisor')


def _number(text):
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def ram_gib():
    """The RAM of this machine in GiB, or None when it cannot be read."""
    if 'TOOLKIT_MACHINE_RAM_GIB' in os.environ:
        return _number(os.environ['TOOLKIT_MACHINE_RAM_GIB'])
    try:
        with open('/proc/meminfo') as fh:
            for line in fh:
                if line.startswith('MemTotal:'):
                    return int(line.split()[1]) / (1 << 20)
    except (OSError, ValueError, IndexError):
        pass
    return None


def threads():
    """The CPU threads of this machine, or None when they cannot be read."""
    if 'TOOLKIT_MACHINE_THREADS' in os.environ:
        return _number(os.environ['TOOLKIT_MACHINE_THREADS'])
    return os.cpu_count()


def machine(config=None):
    """(low-performance, the measures in words) of this machine."""
    config = config or load_checked('supervision', DEFAULTS)
    ram, cpus = ram_gib(), threads()
    weak = ((ram is not None and ram <= config['closer_weak_ram_gib'])
            or (cpus is not None and cpus <= config['closer_weak_threads']))
    told = (f'{"?" if ram is None else f"{ram:.1f}"} GiB of RAM (low: {config["closer_weak_ram_gib"]:g} or less), '
            f'{"?" if cpus is None else f"{cpus:g}"} CPU threads (low: {config["closer_weak_threads"]:g} or less)')
    return weak, told


def order_path(key):
    return os.path.join(home(), 'closers', f'{key}.json')


def order_of(key):
    """The developer's order for the supervision `key` ({mode, order, by, since, project}), or None."""
    if not key:
        return None
    try:
        with open(order_path(key)) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get('mode') in MODES else None


def decide(key):
    """The Decision for the supervision whose lock key is `key`."""
    order = order_of(key)
    if order:
        return Decision(order['mode'] == 'on', 'order', f'since {order.get("since") or "-"}: «{order.get("order") or ""}»')
    config = load_checked('supervision', DEFAULTS)
    if config['closer_sessions'] in MODES:
        return Decision(config['closer_sessions'] == 'on', 'config', f'closer_sessions is {config["closer_sessions"]}')
    weak, told = machine(config)
    return Decision(not weak, 'machine', told)


def enabled(lock):
    """True when the supervision of `lock` (a lock dict, or None) uses a closing session."""
    return decide((lock or {}).get('key')).on


def _registered(lock):
    closer = (lock or {}).get('closer')
    return closer if isinstance(closer, str) and closer else None


def closer_of(lock):
    """The closing session the lock counts on: the registered one while closing sessions are on, else None."""
    closer = _registered(lock)
    return closer if closer and enabled(lock) else None


def retired_of(lock):
    """The closing session still registered in a lock whose closing sessions are off, else None: a leftover that nothing
    wakes, renames or counts on, and that the supervisor closes and archives like any finished session."""
    closer = _registered(lock)
    return closer if closer and not enabled(lock) else None


def retired_ids(locks=None):
    """The leftover closing sessions of `locks` (by default, of every lock file on this machine)."""
    if locks is None:
        locks = []
        for path in sorted(glob.glob(os.path.join(home(), 'locks', '*.json'))):
            try:
                with open(path) as fh:
                    locks.append(json.load(fh))
            except (OSError, ValueError):
                continue
    return {sid for sid in (retired_of(lock) for lock in locks if isinstance(lock, dict)) if sid}


def off_note(lock):
    """What a leftover closing session is told, wherever it would have been told to go on."""
    return (f'Las sesiones de cierre están desactivadas en {(lock or {}).get("project") or "este proyecto"}: termina la '
            f'sesión que estés cerrando, díselo a la supervisora en una línea y acaba el turno sin armar ningún vigilante. '
            f'El cierre pasa a ser suyo, y ella te archiva a ti.')
