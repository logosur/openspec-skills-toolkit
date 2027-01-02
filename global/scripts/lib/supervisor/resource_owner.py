"""Choose one live root for a machine-wide observation, independently of the watcher process."""
import os
from pathlib import Path


def responsible(owner, preferred, now, locks, timestamp):
    active = set()
    for lock in locks:
        if not isinstance(lock, dict) or lock.get('state') != 'running' or lock.get('subproject'):
            continue
        heartbeat = timestamp(lock.get('heartbeat'))
        checkout = lock.get('checkout')
        if heartbeat and -60 <= now - heartbeat <= 300 and isinstance(checkout, str) and checkout:
            active.add(os.path.realpath(checkout))
    current = owner.get('checkout')
    if not current or not active:
        return True
    selected = os.path.realpath(os.path.expanduser(preferred)) if isinstance(preferred, str) and preferred else None
    return os.path.realpath(current) == (selected if selected in active else min(active))


def read_locks(home, read):
    return (read(str(path), {}) for path in (Path(home) / 'locks').glob('*.json'))
