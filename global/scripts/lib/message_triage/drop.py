"""A version or a reason left as a file, for a session that may not run the command (MT28)."""
import json
import os
import tempfile

from . import store, version as versions


def folder(scratch, sid):
    base = scratch if scratch and os.path.isdir(scratch) else os.path.join(
        tempfile.gettempdir(), f'message-triage-{os.getuid()}', store.safe(sid))
    return os.path.join(base, 'message-triage')


def paths(scratch, sid, mid):
    base = folder(scratch, sid)
    return os.path.join(base, f'{mid}.version.json'), os.path.join(base, f'{mid}.reason.txt')


def take(data, message, scratch, repo):
    """Read what was left for one order. Returns what is wrong with a version that is refused."""
    version_path, reason_path = paths(scratch, data['session'], message['id'])
    wrong = []
    if os.path.isfile(version_path):
        try:
            with open(version_path, encoding='utf-8') as fh:
                wrong = versions.accept(data, message, json.load(fh), repo)
        except (OSError, ValueError):
            wrong = ['el fichero de la versión no se puede leer como JSON']
        if not wrong:
            os.remove(version_path)
            return []
    if os.path.isfile(reason_path):
        with open(reason_path, encoding='utf-8', errors='replace') as fh:
            if not versions.give_reason(data, message, fh.read()):
                os.remove(reason_path)
                return []
    return wrong
