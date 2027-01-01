"""A desktop, a clock and a loop for the tests of the notice center.

`FakeDesktop` follows the GNOME rules the design rests on (D4): a new notice comes out in a banner unless it is `low`, a
replacement never does, a press closes the notice and the close is told after the press.
"""
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
LIB = os.path.join(REPO, 'global', 'scripts', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from notices import settings  # noqa: E402
from notices.center import Center, DesktopGone  # noqa: E402
from notices.store import Store  # noqa: E402

T0 = 1_900_000_000.0


class FakeDesktop:
    def __init__(self):
        self.gone, self.next_id = False, 1
        self.on, self.sent, self.banners, self.closed = {}, [], [], []

    def notify(self, title, body, *, urgency, transient, replaces, actions):
        if self.gone:
            raise DesktopGone()
        ident = replaces if replaces in self.on else self.next_id
        self.next_id += ident == self.next_id
        notice = {'id': ident, 'title': title, 'body': body, 'urgency': urgency, 'transient': transient, 'actions': actions}
        self.sent.append(notice)
        if urgency and ident != replaces:
            self.banners.append(notice)
        self.on[ident] = notice
        return ident

    def close(self, ident):
        if self.gone:
            raise DesktopGone()
        self.closed.append(ident)
        self.on.pop(ident, None)


class FakeHost:
    """Work waits in a queue until the test runs it."""

    def __init__(self):
        self.queue = []

    def submit(self, work, done):
        self.queue.append((work, done))

    def run(self):
        while self.queue:
            work, done = self.queue.pop(0)
            done(work())


class FakeExplanations:
    def __init__(self):
        self.calls, self.answer = [], True

    def open(self, items):
        self.calls.append([i['key'] for i in items])
        return self.answer


class CenterCase(unittest.TestCase):
    """`go(seconds)` lets time pass and wakes the center only when it asked for it or something was posted."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='notice-center-')
        self.addCleanup(shutil.rmtree, self.root, True)
        self.now = T0
        self.cfg = {**settings.DEFAULTS, 'texts': dict(settings.TEXTS), 'inhibit': ['account:usage => supervision:*'],
                    'session_dir': os.path.join(self.root, 'explanations'), 'checks': [], 'commands': []}
        self.store = Store(os.path.join(self.root, 'state'), self.cfg, clock=lambda: self.now)
        self.desktop, self.host, self.explanations = FakeDesktop(), FakeHost(), FakeExplanations()
        self.center, self.ticks = self.new_center(), 0

    def new_center(self):
        center = Center(self.store, self.desktop, self.host, self.explanations)
        center.start()
        return center

    def post(self, key='a', **fields):
        fields.setdefault('needs', 'hand:tried')
        self.store.post(key, fields.pop('title', f'Title {key}'), fields.pop('text', f'Text {key}'), **fields)
        self.center.tick()

    def news(self, key='n', **fields):
        self.post(key, needs='', **fields)

    def resolve(self, pattern):
        self.store.resolve(pattern)
        self.center.tick()

    def go(self, seconds):
        end = self.now + seconds
        while self.center.next_at is not None and self.center.next_at <= end:
            self.now = max(self.now, self.center.next_at)
            self.ticks += 1
            self.center.tick()
            self.host.run()
        self.now = end

    def present(self, present):
        self.center.on_presence(present)

    def on_screen(self):
        return [n['title'] for n in self.desktop.on.values()]

    def decision_id(self):
        return next(n['id'] for n in self.desktop.on.values() if not n['transient'])

    def click(self, action='default'):
        ident = self.decision_id()
        self.desktop.on.pop(ident)
        self.center.on_action(ident, action)
        self.center.on_closed(ident, 2)

    def dismiss(self):
        ident = self.decision_id()
        self.desktop.on.pop(ident)
        self.center.on_closed(ident, 2)
