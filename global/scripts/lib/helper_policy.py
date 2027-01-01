#!/usr/bin/env python3
"""Which helper sessions does this supervision use? One answer for every command that opens, wakes or counts on one.

Two helpers of a supervision are optional: the closing session (role `closer`: verifies and archives what is finished) and
the reports session (role `reports`: shows the periodic status report). Each is one more live Claude process that waits
most of the time. On a low-performance machine that process costs more than it saves, so there they are off unless the
developer asks for one. What decides, for each role on its own, first match wins:

    1. the developer's order for that supervision (`supervisor-lock closer on|off --order '<his words>'`, or
       `supervisor-lock reports-session on|off …`), kept in <supervisor home>/helpers/<lock key>.<role>.json until he
       changes it
    2. `closer_sessions` or `reports_sessions` of the config piece `supervision`: `on` or `off`
    3. a standing order of his for that key (`standing_orders`): what he wrote rules over the size of the machine
    4. `auto` (the default, and any other value): off on a low-performance machine, on elsewhere

Low-performance: `weak_machine_ram_gib` GiB of RAM or less (16), or `weak_machine_threads` CPU threads or less (8). Both
are measured on this machine; a measure that cannot be read does not count, and with neither the sessions stay on, as
they were before this option. TOOLKIT_MACHINE_RAM_GIB and TOOLKIT_MACHINE_THREADS replace the measures (tests).

The status report itself does not depend on this (`reports.enabled` of the same piece does): without a reports session the
supervisor shows it. Read by supervisor-lock and by the scripts that wake sessions (account-switch, project-pause,
session-nudge).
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
try:
    import standing_orders
except ImportError:
    standing_orders = None

CLOSER, REPORTS = 'closer', 'reports'      # the roles, which are also the fields of the lock
CONFIG_KEYS = {CLOSER: 'closer_sessions', REPORTS: 'reports_sessions'}
DEFAULTS = {'closer_sessions': 'auto', 'reports_sessions': 'auto', 'weak_machine_ram_gib': 16, 'weak_machine_threads': 8}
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
    weak = ((ram is not None and ram <= config['weak_machine_ram_gib'])
            or (cpus is not None and cpus <= config['weak_machine_threads']))
    told = (f'{"?" if ram is None else f"{ram:.1f}"} GiB of RAM (low: {config["weak_machine_ram_gib"]:g} or less), '
            f'{"?" if cpus is None else f"{cpus:g}"} CPU threads (low: {config["weak_machine_threads"]:g} or less)')
    return weak, told


def order_path(key, role):
    return os.path.join(home(), 'helpers', f'{key}.{role}.json')


def order_of(key, role):
    """The developer's order for `role` in the supervision `key` ({mode, order, by, since, project}), or None."""
    if not key:
        return None
    try:
        with open(order_path(key, role)) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get('mode') in MODES else None


def decide(key, role):
    """The Decision on the helper `role` for the supervision whose lock key is `key`."""
    order = order_of(key, role)
    if order:
        return Decision(order['mode'] == 'on', 'order', f'since {order.get("since") or "-"}: «{order.get("order") or ""}»')
    config, option = load_checked('supervision', DEFAULTS), CONFIG_KEYS[role]
    if config[option] in MODES:
        return Decision(config[option] == 'on', 'config', f'{option} is {config[option]}')
    standing = standing_orders and standing_orders.ordered('supervision', option)
    if standing in MODES:
        return Decision(standing == 'on', 'order', f'a standing order says {standing}')
    weak, told = machine(config)
    return Decision(not weak, 'machine', told)


def enabled(lock, role):
    """True when the supervision of `lock` (a lock dict, or None) uses the helper `role`."""
    return decide((lock or {}).get('key'), role).on


def _registered(lock, role):
    sid = (lock or {}).get(role)
    return sid if isinstance(sid, str) and sid else None


def active_of(lock, role):
    """The helper the lock counts on: the registered one while that role is on, else None."""
    sid = _registered(lock, role)
    return sid if sid and enabled(lock, role) else None


def retired_of(lock, role):
    """The helper still registered in a lock whose role is off, else None: a leftover that nothing wakes, renames or
    counts on, and that the supervisor archives like any finished session."""
    sid = _registered(lock, role)
    return sid if sid and not enabled(lock, role) else None


def _retired_in(lock):
    found = {retired_of(lock, role) for role in CONFIG_KEYS}
    previous = lock.get('reports_previous')      # the reports sessions this lock had before the registered one
    if isinstance(previous, list) and previous and not enabled(lock, REPORTS):
        found.update(sid for sid in previous if isinstance(sid, str))
    return found


def retired_ids(locks=None):
    """The leftover helpers of `locks` (by default, of every lock file on this machine)."""
    if locks is None:
        locks = []
        for path in sorted(glob.glob(os.path.join(home(), 'locks', '*.json'))):
            try:
                with open(path) as fh:
                    locks.append(json.load(fh))
            except (OSError, ValueError):
                continue
    return {sid for lock in locks if isinstance(lock, dict) for sid in _retired_in(lock) if sid}


def off_note(lock, role):
    """What a leftover helper is told, wherever it would have been told to go on."""
    where = (lock or {}).get('project') or 'este proyecto'
    if role == REPORTS:
        return (f'Las sesiones de informes están desactivadas en {where}: aquí ya no llegan informes, los enseña la '
                f'supervisora. Acaba el turno sin esperar ninguno; ella te archiva a ti.')
    return (f'Las sesiones de cierre están desactivadas en {where}: termina la sesión que estés cerrando, díselo a la '
            f'supervisora en una línea y acaba el turno sin armar ningún vigilante. El cierre pasa a ser suyo, y ella te '
            f'archiva a ti.')
