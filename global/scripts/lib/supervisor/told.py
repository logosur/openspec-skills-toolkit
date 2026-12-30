"""Job: remember what was already told.

The one home of `<home>/announced/<key>.<name>.json`, plus the two places where the watcher reads what was told about a
reserve episode."""
import os
import time

from . import lock_store, util


HISTORY_S = 48 * 3600  # a mark older than this is forgotten


def announce_once(key, name, items, reannounce_s, now=None):
    """Lines for the items not announced yet, or announced more than `reannounce_s` ago and still there. `items` is
    [(pair, line)]; the pairs live in <home>/announced/<key>.<name>.json (48 h). Unlike a quiet level, an item already
    true when the wait starts is announced, so a lingering session is never ignored."""
    now = time.time() if now is None else now
    path = os.path.join(util.home(), 'announced', f'{key}.{name}.json')
    lines = []
    with lock_store.Store():
        data = util.read_json(path, {})
        data = {k: v for k, v in (data if isinstance(data, dict) else {}).items()
                if util.num(v) is not None and now - v < HISTORY_S}
        changed = False
        for pair, line in items:
            if pair not in data or now - data[pair] >= reannounce_s:
                data[pair] = now
                lines.append(line)
                changed = True
        if changed:
            util.write_json_atomic(path, data)
    return lines


def fallback_watch_path(key):
    return os.path.join(util.home(), 'fallback', f'{key}.json')


def fallback_root():
    return os.environ.get('FALLBACK_MODE_HOME') or os.path.expanduser('~/.claude/state/fallback-mode')
