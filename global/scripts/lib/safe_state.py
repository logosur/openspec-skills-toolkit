"""State that says whether something waits must not read as "nothing" when its file is damaged (change account-switch-wakes).

`read` gives the content, or the last good copy that `copy` keeps beside it, and leaves the damaged bytes in
`<file>.damaged`. A missing file is not damage when nothing was ever written: with a good copy beside it, it was lost.
"""
import json
import os

COPY, DAMAGED = '.last-good', '.damaged'


def _parse(path, kind):
    with open(path, encoding='utf-8') as fh:
        data = json.load(fh)
    if kind is not None and not (isinstance(data, kind) if isinstance(kind, type) else kind(data)):
        raise ValueError('not the expected content')
    return data


def read(path, default, kind=None, on_damage=None):
    """The content of `path`; of its last good copy when it is damaged or lost; else `default`. `kind` is the type it must have,
    or a function that says whether the content is valid. `on_damage(kept)` is called once per damage, the first time it is
    seen; `kept` says whether there was a good copy."""
    if not damaged(path, kind):
        try:
            return _parse(path, kind)
        except (OSError, ValueError):
            return default
    try:
        found, kept = _parse(path + COPY, kind), True
    except (OSError, ValueError):
        found, kept = default, False
    if on_damage and _set_aside(path):      # a reader that cannot tell him leaves the notice to one that can
        on_damage(kept)
    return found


def damaged(path, kind=None):
    """True when the file cannot be used, or is gone although it was written once."""
    try:
        _parse(path, kind)
    except ValueError:
        return True
    except OSError:
        return os.path.exists(path + COPY)
    return False


def copied(path, kind=None):
    """True when there is a good copy to read instead of the file."""
    return os.path.exists(path + COPY) and not damaged(path + COPY, kind)


def _set_aside(path):
    """Keep the damaged bytes for a look at them. True the first time this damage is seen."""
    try:
        try:
            with open(path, 'rb') as fh:
                bad = fh.read()
            stamp = os.stat(path).st_mtime_ns
        except FileNotFoundError:      # lost: the mark is an empty file with the time of the copy
            bad, stamp = b'', os.stat(path + COPY).st_mtime_ns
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
