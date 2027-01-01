"""A notice without the service: the real `notify-send`, always in the same place, only for what needs a decision."""
from __future__ import annotations

import os
import re

from notices import commands, policy, settings
from notices.store import is_decision

PLACES = ('/usr/bin/notify-send', '/bin/notify-send', '/usr/local/bin/notify-send')
STAND_IN = 'notify-send-gate'
FILE = 'direct.json'


def real_notify_send():
    """Absolute path of the program of the system, never the stand-in, or None."""
    places = [os.environ['NOTICES_NOTIFY_SEND']] if os.environ.get('NOTICES_NOTIFY_SEND') else PLACES
    for path in places:
        if os.access(path, os.X_OK) and os.path.basename(os.path.realpath(path)) != STAND_IN:
            return path
    return None


def send(title, text, cfg, replaces=0, urgent=False) -> int | None:
    """Identifier of the notice on the desktop, or None if it was not delivered."""
    binary = real_notify_send()
    if not binary:
        return None
    argv = [binary, '-p', '-a', cfg['app_name'], '-u', 'critical' if urgent else 'normal']
    argv += (['-i', cfg['icon']] if cfg['icon'] else []) + (['-r', str(replaces)] if replaces else [])
    escaped = text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    code, out = commands.run([*argv, '--', title, escaped], 3)
    found = re.search(r'^\d+$', out, re.M)
    return (int(found.group()) if found else 0) if code == 0 else None


def deliver(store) -> bool:
    """Every open decision not seen, in one notice that replaces the previous one. True if the desktop has it."""
    cfg, now = store.cfg, store.clock()
    with store.locked():
        items = [i for i in store.open_items() if is_decision(i) and not i['seen_at']]
        items = policy.order([i for i in items if not policy.held_by(i, store.open_items(), cfg, now)])
        if not items:
            return True
        last = store.read(FILE, {})
        sent = last.get('sent', {})
        if all(i['key'] in sent and sent[i['key']][0] == i['state'] and now - sent[i['key']][1] < cfg['repeat_s'] for i in items):
            return True
        title, body = policy.content(items, cfg, policy.DECISION)
        urgent = any(i['severity'] == 'high' for i in items)
        ident = send(title, body + '\n' + settings.say(cfg, 'direct_hint'), cfg, last.get('id', 0), urgent)
        if ident is None:
            return False
        store.save(FILE, {'id': ident, 'sent': {i['key']: [i['state'], now] for i in items}})
        return True


def take(store) -> int:
    """The service takes over: the identifier to close (0: none), forgotten here."""
    last = store.read(FILE, {})
    if last:
        try:
            os.unlink(os.path.join(store.root, FILE))
        except OSError:
            pass
    return last.get('id', 0)
