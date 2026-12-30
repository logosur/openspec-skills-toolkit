"""Job: remember what was already told.

The one home of `<home>/announced/<key>.<name>.json`, plus the two places where the watcher reads what was told about a
reserve episode."""
import contextlib
import os
import sys
import tempfile
import time

from . import lock_store, util


HISTORY_S = 48 * 3600  # a mark older than this is forgotten
_KEPT = []   # the lists of saves that wait for their lines, innermost last


class OutputClosed(BaseException):
    """Nobody reads the output any more: not a detector's failure, so no runner catches it."""


def send(line):
    """One line out of this process, for good."""
    try:
        print(line, flush=True)
    except (OSError, ValueError):
        raise OutputClosed() from None


def close_output():
    """What is left in the buffer goes nowhere, so that leaving does not fail a second time."""
    with open(os.devnull, 'w') as sink:
        os.dup2(sink.fileno(), sys.stdout.fileno())


@contextlib.contextmanager
def deferring(saves):
    """Inside, `after` keeps each save in `saves` for whoever prints the lines."""
    _KEPT.append(saves)
    try:
        yield saves
    finally:
        _KEPT.pop()


def after(save):
    """Run `save` once its line is out: at once, outside `deferring`."""
    if _KEPT:
        _KEPT[-1].append(save)
    else:
        save()


def commit(saves):
    """The lines are out: what cannot be saved is written down, and may be told again."""
    for save in saves:
        try:
            save()
        except Exception as error:
            util.hook_log('wait-errors.log', f'told: could not be saved: {error!r}'[:300])


def writable():
    """False when nothing of what is told can be remembered."""
    folder = os.path.join(util.home(), 'announced')
    try:
        with lock_store.Store():
            os.makedirs(folder, exist_ok=True)
            with tempfile.TemporaryFile(dir=folder) as probe:
                probe.write(b'.')
        return True
    except OSError:
        return False


def recall(path, now):
    """{pair: when it was told} of the last HISTORY_S. Read without the lock, which a full disk refuses."""
    data = util.read_json(path, {})
    return {k: v for k, v in (data if isinstance(data, dict) else {}).items()
            if util.num(v) is not None and now - v < HISTORY_S}


def remember(path, pairs, now):
    """Mark `pairs` as told at `now`, over what the file holds by then: two watchers do not erase each other's."""
    def save():
        with lock_store.Store():
            util.write_json_atomic(path, {**recall(path, now), **{pair: now for pair in pairs}})
    after(save)


def standing_path(key):
    return os.path.join(util.home(), 'announced', f'{key}.standing.json')


def marks(path):
    """{mark: when it was told} of a memory that forgets only what stopped holding."""
    data = util.read_json(path, {})
    return {k: v for k, v in (data if isinstance(data, dict) else {}).items() if util.num(v) is not None}


def stamp(path, told_now, holding, now):
    """Mark `told_now`; a mark older than HISTORY_S is dropped unless it is in `holding` (None: nothing is dropped)."""
    with lock_store.Store():
        kept = {k: v for k, v in marks(path).items() if holding is None or k in holding or now - v < HISTORY_S}
        util.write_json_atomic(path, {**kept, **dict.fromkeys(told_now, now)})


def forget(path, prefixes):
    """Drop at once the marks that start with one of `prefixes`: an observation, not an announcement."""
    if not any(k.startswith(tuple(prefixes)) for k in marks(path)):
        return
    with lock_store.Store():
        util.write_json_atomic(path, {k: v for k, v in marks(path).items() if not k.startswith(tuple(prefixes))})


def announce_once(key, name, items, reannounce_s, now=None):
    """Lines for the items not announced yet, or announced more than `reannounce_s` ago and still there. `items` is
    [(pair, line)]; the pairs live in <home>/announced/<key>.<name>.json (48 h). Unlike a quiet level, an item already
    true when the wait starts is announced, so a lingering session is never ignored."""
    now = time.time() if now is None else now
    path = os.path.join(util.home(), 'announced', f'{key}.{name}.json')
    data = recall(path, now)
    due = {}
    for pair, line in items:
        if pair not in due and (pair not in data or now - data[pair] >= reannounce_s):
            due[pair] = line
    if due:
        remember(path, list(due), now)
    return list(due.values())


def fallback_watch_path(key):
    return os.path.join(util.home(), 'fallback', f'{key}.json')


def fallback_root():
    return os.environ.get('FALLBACK_MODE_HOME') or os.path.expanduser('~/.claude/state/fallback-mode')
