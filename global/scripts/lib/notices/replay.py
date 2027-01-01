"""How many notices a log of earlier ones would have been: the same center, a desktop that only counts, a given clock."""
from __future__ import annotations

import datetime
import re
import tempfile

from notices.center import Center
from notices.store import Store


class _Counter:
    """Desktop and loop in one: it counts what comes out, and work that is never needed here is refused."""

    def __init__(self):
        self.ids = self.banners = 0

    def notify(self, title, body, *, urgency, replaces, **_):
        self.ids += 1
        self.banners += bool(urgency) and not replaces
        return self.ids

    def close(self, ident):
        pass

    def submit(self, work, done):
        raise AssertionError('a replay runs no command')


def run(lines, cfg) -> dict:
    """`lines`: (time, "title<tab>text") in order. Every one is taken as news and the developer as always present: the most
    that could come out."""
    now = [0.0]
    desk = _Counter()
    keys = set()
    with tempfile.TemporaryDirectory(prefix='notice-replay-') as root:
        store = Store(root, {**cfg, 'inhibit': [], 'mute': []}, clock=lambda: now[0])
        center = Center(store, desk, desk, None)
        for stamp, rest in lines:
            at = datetime.datetime.fromisoformat(stamp).timestamp()
            while center.next_at is not None and center.next_at <= at:
                now[0] = max(now[0], center.next_at)
                center.tick()
            now[0] = max(now[0], at)
            title, _, text = rest.partition('\t')
            key = re.sub(r'\d+', '#', title).strip() or '?'
            keys.add(key)
            store.post(key, title or '?', text)
            center.tick()
        while center.next_at is not None:
            now[0] = max(now[0], center.next_at)
            center.tick()
    return {'before': len(lines), 'matters': len(keys), 'after': desk.banners}
