"""The file of attempts: what was tried, at which step each attempt is and what is owed (design D5, D11). This module is
its only writer, under a lock. A file that cannot be read or written stops nobody."""
import contextlib
import fcntl
import json
import os

from .. import util

FORMAT = 1
BETWEEN = ('stopping', 'stopped', 'sent')      # from the order to stop to the end: the attempt is in course


class Unwritable(Exception):
    """The record cannot be read or written: nothing may be stopped on it."""


def path():
    return os.path.join(util.home(), 'recovery', 'attempts.json')


def load():
    """{'format', 'attempts': {id: attempt}, 'rearmed': {project: epoch}}; None when the file is there and is not that."""
    try:
        with open(path(), encoding='utf-8') as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {'format': FORMAT, 'attempts': {}, 'rearmed': {}}
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get('format') != FORMAT or not isinstance(data.get('attempts'), dict):
        return None
    data.setdefault('rearmed', {})
    return data


@contextlib.contextmanager
def locked():
    """The record under its own lock for a whole read-modify-write; it is saved on the way out when it changed."""
    try:
        os.makedirs(os.path.dirname(path()), exist_ok=True)
        handle = open(path() + '.lock', 'a')
    except OSError as error:
        raise Unwritable(str(error)) from error
    with handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        data = load()
        if data is None:
            raise Unwritable('the file of attempts is damaged')
        before = json.dumps(data, sort_keys=True)
        try:
            yield data
            if json.dumps(data, sort_keys=True) != before:
                util.write_json_atomic(path(), data)
        except OSError as error:
            raise Unwritable(str(error)) from error


def add(data, attempt):
    """Put a planned attempt into `data`; returns its id."""
    number = 1
    while f'r-{int(attempt["at"])}-{number}' in data['attempts']:
        number += 1
    rid = f'r-{int(attempt["at"])}-{number}'
    data['attempts'][rid] = dict(attempt, id=rid, step='planned')
    return rid


def get(rid):
    return ((load() or {}).get('attempts') or {}).get(rid)


def of_project(data, project):
    return [one for one in data['attempts'].values() if one.get('project') == project]


def in_course(data, but=None):
    """The attempt between its stop and its end that is not held, if any: one at a time in the machine."""
    return next((one for rid, one in data['attempts'].items()
                 if rid != but and one['step'] in BETWEEN and not one.get('held')), None)


def open_of(data, session):
    """The attempt of `session` that has not ended."""
    return next((one for one in data['attempts'].values()
                 if one.get('session') == session and one['step'] != 'ended'), None)
