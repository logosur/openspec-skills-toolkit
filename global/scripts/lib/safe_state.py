"""State that says whether something waits must not read as "nothing" when its file is damaged (change account-switch-wakes).

`read` gives the content, or the last good copy that `copy` keeps beside it, and leaves the damaged bytes in
`<file>.damaged`. A missing file is not damage: nothing was ever written.
"""
import json
import os

COPY, DAMAGED = '.last-good', '.damaged'


def _parse(path, kind):
    with open(path, encoding='utf-8') as fh:
        data = json.load(fh)
    if kind is not None and not isinstance(data, kind):
        raise ValueError('not the expected type')
    return data


def read(path, default, kind=None, on_damage=None):
    """The content of `path`; of its last good copy when it is damaged; else `default`. `on_damage(kept)` is called once per
    damage, the first time it is seen; `kept` says whether there was a good copy."""
    try:
        return _parse(path, kind)
    except OSError:
        return default
    except ValueError:
        pass
    try:
        found, kept = _parse(path + COPY, kind), True
    except (OSError, ValueError):
        found, kept = default, False
    if _set_aside(path) and on_damage:
        on_damage(kept)
    return found


def damaged(path, kind=None):
    try:
        _parse(path, kind)
    except ValueError:
        return True
    except OSError:
        pass
    return False


def _set_aside(path):
    """Keep the damaged bytes for a look at them. True the first time this damage is seen."""
    try:
        with open(path, 'rb') as fh:
            bad = fh.read()
        stamp = os.stat(path).st_mtime_ns
        try:
            if os.stat(path + DAMAGED).st_mtime_ns == stamp:
                return False
        except OSError:
            pass
        tmp = f'{path}{DAMAGED}.{os.getpid()}.tmp'
        with open(tmp, 'wb') as fh:
            fh.write(bad)
        os.utime(tmp, ns=(stamp, stamp))
        os.replace(tmp, path + DAMAGED)
        return True
    except OSError:
        return False


def copy(path, data):
    """Keep `data`, just written to `path`, as its last good copy. Never raises: the file itself is already written."""
    tmp = f'{path}{COPY}.{os.getpid()}.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(data, fh, ensure_ascii=False)
        os.replace(tmp, path + COPY)
    except OSError:
        pass
