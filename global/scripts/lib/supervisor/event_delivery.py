"""Recover legacy edge-triggered events across a broken output channel."""
import fcntl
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
    """Hold the batch lock through flush. A dead writer leaves an unlocked batch."""
    batch = [line for line in lines if carried(line)]
    out = None
    pending = None
    try:
        if batch:
            try:
                folder.mkdir(mode=0o700, parents=True, exist_ok=True)
                out = tempfile.NamedTemporaryFile('w', dir=folder, delete=False, encoding='utf-8')
                fcntl.flock(out, fcntl.LOCK_EX)
                json.dump(batch, out)
                out.flush()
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
    finally:
        if out:
            out.close()
            if not pending:
                Path(out.name).unlink(missing_ok=True)


def retry(folder, emit, flush, log):
    """Replay to the same owner. If a retry dies before flush, the next wait can retry again."""
    delivered = False
    for path in sorted(folder.glob('*.pending')):
        try:
            stream = path.open(encoding='utf-8')
        except FileNotFoundError:
            continue
        with stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            if not path.exists():
                continue
            age = time.time() - os.fstat(stream.fileno()).st_mtime
            try:
                lines = json.load(stream)
            except ValueError:
                lines = []
            if 0 <= age <= TTL and isinstance(lines, list) and lines and all(
                    isinstance(line, str) and carried(line) for line in lines):
                for line in lines:
                    emit(line)
                flush()
                delivered = True
            else:
                log('wait-errors.log', 'expired or invalid watcher batch: inspect current session state')
            path.unlink(missing_ok=True)
    return delivered
