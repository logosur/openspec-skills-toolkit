"""Recover legacy edge-triggered events across a broken output channel."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

EDGES = frozenset(('CUT', 'APIERR', 'RCOFF', 'WAITLOOP', 'TASKREVIEW', 'REVIEWLATE'))
TTL = 600


def carried(line):
    return line.split(' ', 1)[0] in EDGES or (line.startswith('CLOSABLE ') and 'cierre-ok' in line)


def spool(home, project, owner):
    scope = json.dumps([project, owner]).encode()
    return Path(home) / 'delivery' / hashlib.sha256(scope).hexdigest()


def deliver(folder, lines, emit, flush, log):
    """Stage already consumed signals and acknowledge only after flush. Never replace another watcher's batch."""
    batch = [line for line in lines if carried(line)]
    pending = None
    if batch:
        try:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile('w', dir=folder, delete=False, encoding='utf-8') as out:
                json.dump(batch, out)
            target = Path(out.name).with_suffix('.pending')
            os.replace(out.name, target)
            pending = target
        except OSError as exc:
            log('wait-errors.log', f'cannot stage watcher events: {exc}')
    for line in lines:
        emit(line)
    flush()
    if pending:
        try:
            pending.unlink(missing_ok=True)
        except OSError as exc:
            log('wait-errors.log', f'cannot confirm watcher events: {exc}')


def retry(folder, emit, flush, log):
    """Only replay events of this scope to this same owner, before its next poll."""
    delivered = False
    for path in sorted(folder.glob('*.pending')):
        claimed = path.with_suffix('.sending')
        try:
            os.replace(path, claimed)
        except FileNotFoundError:
            continue
        try:
            age = time.time() - claimed.stat().st_mtime
            lines = json.loads(claimed.read_text(encoding='utf-8'))
            if 0 <= age <= TTL and isinstance(lines, list) and lines and all(
                    isinstance(line, str) and carried(line) for line in lines):
                for line in lines:
                    emit(line)
                flush()
                delivered = True
            else:
                log('wait-errors.log', 'expired or invalid watcher batch: inspect current session state')
        except (ValueError, TypeError):
            log('wait-errors.log', 'damaged watcher batch: inspect current session state')
        except BaseException:
            os.replace(claimed, path)
            raise
        claimed.unlink(missing_ok=True)
    return delivered
