"""Matters on disk: one JSON file each, written whole and behind one flock, shared by every short-lived sender.

A matter is open until it is resolved or its life ends. `shown_at` says that it came out in a banner, `seen_at` that
the developer closed or opened it; neither is an answer, so one that was opened comes out again at `back_at`. `rev` grows
with each post or resolve: the service watches it, and what it has not processed yet tells a sender that the service is stuck.
"""
from __future__ import annotations

import contextlib
import fcntl
import fnmatch
import hashlib
import json
import os
import re
import time

from notices import settings

KEY_MAX, TITLE_MAX, TEXT_MAX, DETAIL_MAX, OPTIONS_MAX = 200, 200, 1000, 6000, 4
OPEN_MAX = 200
KEEP_ENDED_S = 3 * 86400
STUCK_S = 20
SEVERITIES = ('low', 'normal', 'high')
MARKS = ('shown_at', 'seen_at', 'back_at', 'left_at')   # what the developer knows of it: a change starts them again
_CONTROL = re.compile(r'[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]')
_BROKEN = re.compile('[\ud800-\udfff]')     # bytes that were not UTF-8: they cannot be written


def clean(text, limit) -> str:
    text = _BROKEN.sub('\ufffd', _CONTROL.sub('', str(text or '').replace('\r\n', '\n'))).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def is_decision(item) -> bool:
    return bool(item.get('needs'))


def end_of(item):
    """When it ended or will end, or None. The `ttl` of a decision runs from when the developer closes it, or from its last
    repetition if it comes later: one that nobody has seen, or that was opened and waits for an answer, does not run out."""
    ends = [t for t in (item.get('ended_at'), item.get('expires_at')) if t is not None]
    if is_decision(item) and item.get('ttl') and item.get('expires_at') is None and item.get('seen_at') and not item.get('back_at'):
        ends.append(max(item['seen_at'], item['last_at']) + item['ttl'])
    return min(ends) if ends else None


def past(moment, now):
    """A stored time, or long ago if the clock went back behind it: nobody waits for a time that will not come."""
    return moment if moment <= now else 0.0


def is_open(item, now) -> bool:
    if item.get('ttl') and not is_decision(item) and item['life_from'] - now > item['ttl']:
        return False            # the clock went back more than a whole life: one that cannot be measured is over
    end = end_of(item)
    return end is None or now < end


def come_back(item, now):
    """The matter as it is now: what was opened `back_at` ago and nobody decided has not been seen."""
    opened, back = item.get('seen_at'), item.get('back_at')
    if opened and back and (now >= back or opened - now > back - opened):      # the second: the clock went back for longer than that
        return {**item, 'seen_at': None, 'shown_at': None, 'back_at': None}
    return item


class Store:
    def __init__(self, root=None, cfg=None, clock=time.time):
        self.root = root or settings.state_dir()
        self.items_dir = os.path.join(self.root, 'items')
        self.cfg = cfg or settings.load()
        self.clock = clock

    # files

    @contextlib.contextmanager
    def locked(self):
        os.makedirs(self.items_dir, mode=0o700, exist_ok=True)
        os.chmod(self.root, 0o700)
        with open(os.path.join(self.root, 'store.lock'), 'a') as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            yield

    def _path(self, key):
        return os.path.join(self.items_dir, hashlib.sha256(key.encode()).hexdigest()[:24] + '.json')

    def write(self, path, data):
        """Whole or nothing, 0600."""
        tmp = f'{path}.{os.getpid()}.tmp'
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                json.dump(data, fh, ensure_ascii=False)
            os.replace(tmp, path)
        except OSError:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise

    def read(self, name, default):
        """A file of the root folder; a missing or damaged one is `default`."""
        try:
            with open(os.path.join(self.root, name), encoding='utf-8') as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return default
        return data if isinstance(data, type(default)) else default

    def save(self, name, data):
        os.makedirs(self.root, mode=0o700, exist_ok=True)
        self.write(os.path.join(self.root, name), data)

    def forget(self, name):
        with contextlib.suppress(OSError):
            os.unlink(os.path.join(self.root, name))

    def _load(self, path):
        try:
            with open(path, encoding='utf-8') as fh:
                item = json.load(fh)
            if isinstance(item, dict) and isinstance(item.get('key'), str) and isinstance(item.get('first_at'), (int, float)):
                return come_back(item, self.clock())
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            pass
        with contextlib.suppress(OSError):
            os.replace(path, path[:-len('.json')] + '.damaged')
        return None

    # reading

    def all(self) -> list[dict]:
        try:
            names = sorted(n for n in os.listdir(self.items_dir) if n.endswith('.json'))
        except FileNotFoundError:
            return []
        return [item for n in names if (item := self._load(os.path.join(self.items_dir, n)))]

    def open_items(self) -> list[dict]:
        now = self.clock()
        return [i for i in self.all() if is_open(i, now)]

    def snapshot(self) -> tuple[int, list[dict]]:
        """The revision and the open matters that belong to it: no sender is halfway through."""
        with self.locked():
            return self.rev(), self.open_items()

    def get(self, key):
        return self._load(self._path(key))

    def damaged(self) -> int:
        try:
            return sum(n.endswith('.damaged') for n in os.listdir(self.items_dir))
        except FileNotFoundError:
            return 0

    def rev(self) -> int:
        return self.read('rev.json', {}).get('rev', 0)

    def unprocessed_since(self, processed):
        """When the oldest matter that the service has not looked at was posted, or None."""
        return min((i.get('queued_at', i['last_at']) for i in self.all() if i.get('rev', 0) > processed), default=None)

    # writing

    def _bump(self):
        rev = self.rev() + 1
        self.save('rev.json', {'rev': rev})
        return rev

    def post(self, key, title, text, *, needs='', severity='normal', state='', ttl=None, until=None, until_resolved=False,
             detail='', options=(), action=None, check=None, project='', app='') -> dict:
        now, cfg = self.clock(), self.cfg
        key = clean(key, KEY_MAX)
        if ttl is None and until is None and not until_resolved and not needs:
            ttl = cfg['news_ttl_s']
        fresh = {'key': key, 'title': clean(title, TITLE_MAX), 'text': clean(text, TEXT_MAX), 'needs': clean(needs, TEXT_MAX),
                 'severity': severity, 'state': clean(state, KEY_MAX), 'ttl': ttl, 'detail': clean(detail, DETAIL_MAX),
                 'options': list(options)[:OPTIONS_MAX], 'action': action, 'check': check, 'project': clean(project, TEXT_MAX),
                 'app': clean(app, TITLE_MAX)}
        with self.locked():
            processed = self.read('service.json', {}).get('processed_rev', 0)
            old = self.get(key)
            item = self._merge(old, fresh, now)
            item['expires_at'] = until if until is not None else item['life_from'] + ttl if ttl is not None and not needs else None
            item['queued_at'] = old['queued_at'] if old and old.get('rev', 0) > processed and 'queued_at' in old else now
            item['rev'] = self._bump()
            self.write(self._path(key), item)
            self._tidy(now)
        return item

    def _merge(self, old, fresh, now):
        born = {'first_at': now, 'last_at': now, 'changed_at': now, 'life_from': now, 'count': 1,
                **dict.fromkeys(MARKS), 'ended_at': None}
        if old is None:
            return {**born, **fresh}
        worse = (old.get('state') != fresh['state'] or (fresh['needs'] and not old.get('needs'))
                 or SEVERITIES.index(fresh['severity']) > SEVERITIES.index(old.get('severity', 'normal')))
        marks = {k: old.get(k) for k in MARKS}
        if is_open(old, now):
            item = {**born, **marks, **{k: old[k] for k in ('first_at', 'changed_at', 'life_from') if k in old},
                    'count': old.get('count', 1) + 1, **fresh}
            if worse:
                item.update(changed_at=now, life_from=now, **dict.fromkeys(MARKS))
            return item
        item = {**born, **fresh}
        if not worse:
            if now - past(end_of(old), now) <= self.cfg['flap_s']:
                item.update(marks)
            elif not fresh['needs'] and old.get('shown_at') and now - past(old['shown_at'], now) < self.cfg['repeat_s']:
                item['shown_at'] = old['shown_at']
        return item

    def _tidy(self, now):
        """Under the lock: forget what ended days ago, and keep the folder bounded without dropping a decision."""
        items = self.all()
        for item in items:
            end = end_of(item)
            if end is not None and now - end > KEEP_ENDED_S:
                os.unlink(self._path(item['key']))
        alive = [i for i in items if is_open(i, now)]
        news = sorted((i for i in alive if not is_decision(i)), key=lambda i: i['first_at'])
        for item in news[:max(0, len(alive) - OPEN_MAX)]:
            os.unlink(self._path(item['key']))

    def resolve(self, pattern) -> list[str]:
        """End every open matter whose key is `pattern` or matches it (`*`, `?`)."""
        with self.locked():
            return self._end(lambda i: i['key'] == pattern or fnmatch.fnmatchcase(i['key'], pattern))

    def end(self, revs) -> list[str]:
        """End these matters, {key: revision}: what was asked about that revision says nothing of a later one."""
        with self.locked():
            return self._end(lambda i: revs.get(i['key']) == i['rev'])

    def _end(self, chosen):
        now = self.clock()
        done = [i for i in self.all() if is_open(i, now) and chosen(i)]
        for item in done:
            item.update(ended_at=now, rev=self._bump(), queued_at=now)
            self.write(self._path(item['key']), item)
        return [i['key'] for i in done]

    def mark(self, keys, **marks):
        """Set some of MARKS (`left_at`: the developer leaves it as it is). Not a post: the revision stays. With
        {key: `changed_at`}, what has changed since is another situation, which nobody has seen."""
        versions = keys if isinstance(keys, dict) else {}
        with self.locked():
            for key in keys:
                item = self.get(key)
                if item and versions.get(key, item['changed_at']) == item['changed_at']:
                    self.write(self._path(key), {**item, **marks})

    def opened(self) -> dict:
        """The marks of a press: seen, until the session that it opens has had its time."""
        now = self.clock()
        return {'seen_at': now, 'back_at': now + self.cfg['session_keep_h'] * 3600}

    def wake(self):
        """Have the service look again: a mark alone does not tell it."""
        with self.locked():
            self._bump()

    # the service, as a sender sees it

    def service_alive(self) -> bool:
        """True while a service holds its lock. Asked with a shared one: two that ask do not take each other for it."""
        try:
            with open(os.path.join(self.root, 'service.lock'), 'a') as fh:
                fcntl.flock(fh, fcntl.LOCK_SH | fcntl.LOCK_NB)
                return False
        except BlockingIOError:
            return True
        except OSError:
            return False

    def service_works(self) -> bool:
        """Alive, and nothing has been waiting for it longer than STUCK_S."""
        if not self.service_alive():
            return False
        since = self.unprocessed_since(self.read('service.json', {}).get('processed_rev', 0))
        return since is None or self.clock() - since <= STUCK_S
