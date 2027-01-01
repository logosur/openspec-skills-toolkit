"""The service without its desktop: keeps the two slots as `policy` says and attends presses and closes.

Every method runs in the main loop and returns at once. What takes time goes to `host.submit(work, done)`, which runs `work`
in a thread and `done(result)` back in the loop. After each call the host looks at `next_at`.
"""
from __future__ import annotations

import contextlib

from notices import commands, direct, policy, settings
from notices.policy import APPEAR, CHECK, DECISION, NEWS, QUIET, Slot

LOW, NORMAL, CRITICAL = 0, 1, 2
CLOSED_BY_PERSON = 2
RETRY_S = 30
OPEN, OWN = 'default', 'own'


class DesktopGone(Exception):
    """Nobody is attending the notifications now."""


def versions_of(items) -> dict:
    return {i['key']: i['changed_at'] for i in items}


class Center:
    def __init__(self, store, desktop, host, explanations, present=True):
        self.store, self.desktop, self.host, self.explanations = store, desktop, host, explanations
        self.cfg, self.clock = store.cfg, store.clock
        self.present, self.present_since, self.absent_since, self.away_s = present, 0.0, self.clock(), 0.0
        self.slots = {DECISION: Slot(), NEWS: Slot()}
        self.checked, self.checking, self.answered = {}, set(), set()
        self.unwritten = {}         # key -> (version, marks) that the disk did not take
        self.connected = True
        self.preparing = None       # keys being explained
        self.message = 0            # the "preparing" notice, or the last passing word of the service itself
        self.last = (0, [])         # the decision notice closed last: its press may arrive after its close
        self.next_at = None
        self._rev, self._saved = 0, None

    # life

    def start(self):
        """What an earlier process left on screen is deaf: close it and put the same back without a banner."""
        before = self.store.read('service.json', {})
        for name, slot in before.get('slots', {}).items():
            if name in self.slots and slot.get('id'):
                self._close(slot['id'])
                if name == DECISION:
                    self.slots[name] = Slot(keys=slot.get('keys', []), critical=bool(slot.get('critical')),
                                            appeared_at=slot.get('appeared_at', 0.0), lost=True)
        if before.get('preparing'):
            self.slots[DECISION] = Slot(keys=before['preparing'], lost=True)
        self._close(before.get('message', 0))
        self.tick()

    def tick(self):
        """Bring the screen in line with the store, and say when to look again."""
        at = None
        for _ in range(8):
            rev, items = self.store.snapshot()
            self._close(direct.take(self.store))
            if not self.connected:
                break
            items = self._marked(items)
            ops, at = policy.plan(self._view(items))
            if not any(op.kind == CHECK for op in ops):
                self.answered.clear()
            try:
                moved = [self._do(op, items) for op in ops]
            except DesktopGone:
                self.next_at = self.clock() + RETRY_S
                return
            if not any(moved):
                if not any(op.slot == DECISION for op in ops):  # its text is the one of now, also for what was over and is back
                    slot = self.slots[DECISION]
                    slot.versions = {**slot.versions, **versions_of([i for i in items if i['key'] in slot.keys and i['shown_at']])}
                break
        self.next_at = at
        open_keys = {i['key'] for i in items}
        self.checked = {k: t for k, t in self.checked.items() if k in open_keys}
        self._rev = rev
        self._save()

    def _view(self, items):
        return policy.View(items=items, now=self.clock(), present=self.present, present_since=self.present_since, slots=self.slots,
                           cfg=self.cfg, away_s=self.away_s, checked=self.checked, answered=self.answered,
                           frozen=self.preparing is not None)

    # what stays written. With the disk full the service goes on with what it remembers.

    def _save(self):
        """What the next process has to close and put back, and what the command shows."""
        state = {'processed_rev': self._rev, 'present': self.present, 'message': self.message, 'preparing': self.preparing,
                 'slots': {name: {'id': s.id, 'keys': list(s.keys), 'critical': s.critical, 'appeared_at': s.appeared_at}
                           for name, s in self.slots.items() if s.id}}
        if state != self._saved:
            with contextlib.suppress(OSError):
                self.store.save('service.json', state)
                self._saved = state

    def _mark(self, versions, **marks):
        try:
            self.store.mark(versions, **marks)
        except OSError:
            for key, version in versions.items():
                self.unwritten[key] = (version, {**self.unwritten.get(key, (0, {}))[1], **marks})

    def _end(self, revs):
        with contextlib.suppress(OSError):
            self.store.end(revs)

    def _marked(self, items):
        """These matters with the marks that could not be written, which are tried again."""
        for key, (version, marks) in list(self.unwritten.items()):
            with contextlib.suppress(OSError):
                self.store.mark({key: version}, **marks)
                del self.unwritten[key]
        lost = self.unwritten
        return [{**i, **lost[i['key']][1]} if i['key'] in lost and lost[i['key']][0] == i['changed_at'] else i for i in items]

    # the three operations

    def _do(self, op, items) -> bool:
        slot, now = self.slots[op.slot], self.clock()
        if op.kind == CHECK:
            self._check(op.keys, items)
            return False
        if op.kind in (APPEAR, QUIET):
            redraw = op.kind == QUIET and op.critical and slot.critical and slot.id
            if not redraw:
                self._close(slot.id)
            urgency = CRITICAL if op.critical else NORMAL if op.kind == APPEAR else LOW
            ident = self.desktop.notify(op.title, op.body, urgency=urgency, transient=op.slot == NEWS, replaces=slot.id if redraw else 0,
                                        actions=self._actions(op, items))
            appeared = now if op.kind == APPEAR else slot.appeared_at
            versions = versions_of([i for i in items if i['key'] in op.keys
                                    and (op.kind == APPEAR or len(op.keys) == 1 or i['shown_at'])])     # a title does not say that it got worse
            self.slots[op.slot] = Slot(ident, op.keys, op.title, op.body, op.critical, appeared, versions=versions)
            self._save()        # at once: a process that dies now leaves a notice that the next one has to close
            if op.kind == APPEAR:
                self._mark(versions, shown_at=now)
        else:
            self._close(slot.id)
            self.slots[op.slot] = Slot(appeared_at=slot.appeared_at)
        return True

    def _actions(self, op, items):
        if op.slot == NEWS:
            return []
        own = [i['action'] for i in items if [i['key']] == op.keys and i.get('action')]
        return [(OPEN, ''), *((OWN, a['label']) for a in own)]

    def _close(self, ident):
        if ident:
            try:
                self.desktop.close(ident)
            except DesktopGone:
                pass

    # checks

    def _check(self, keys, items):
        for item in items:
            if item['key'] in keys and item['key'] not in self.checking:
                self.checking.add(item['key'])
                self.host.submit(lambda item=item: commands.check(item, self.cfg), lambda answer, item=item: self._answered(item, answer))

    def _answered(self, item, answer):
        key = item['key']
        self.checking.discard(key)
        self.checked[key] = self.clock()
        self.answered.add(key)
        if answer == commands.OVER:
            self._end({key: item['rev']})
        self.tick()

    # what the desktop tells

    def on_presence(self, present):
        now = self.clock()
        if present and not self.present:
            self.present_since, self.away_s = now, now - self.absent_since
        elif not present and self.present:
            self.absent_since = now - self.cfg['presence_idle_s']
        self.present = present
        self.tick()

    def on_owner(self, there):
        """The notifications of the desktop went away or came back: nothing of before is on screen, and nothing was seen."""
        if there == self.connected:
            return
        self.connected = there
        if there:
            self.answered.clear()   # of a round that the desktop cut when it went
            self._mark(self.slots[DECISION].versions, shown_at=None)
            self.slots = {DECISION: Slot(), NEWS: Slot()}
            self.message = 0
            self.tick()
        else:
            self.next_at = None

    def on_closed(self, ident, reason):
        for name, slot in self.slots.items():
            if slot.id and slot.id == ident:
                if name == DECISION:
                    self.last = (ident, slot.keys)
                    if reason == CLOSED_BY_PERSON:
                        self._mark(slot.versions, seen_at=self.clock())
                self.slots[name] = Slot(appeared_at=slot.appeared_at)
                self.tick()
                return

    def on_action(self, ident, action):
        slot = self.slots[DECISION]
        if slot.id and slot.id == ident:
            keys = slot.keys
            self.slots[DECISION] = Slot(appeared_at=slot.appeared_at)
        elif self.last[0] and self.last[0] == ident:
            keys = self.last[1]
        else:
            return
        self.last = (0, [])
        self._close(ident)
        if action == OWN:
            self._run_own(keys)
        elif action == OPEN and self.preparing is None:
            self.press(keys)

    # a press

    def press(self, keys):
        self.preparing = keys
        self._say('preparing', actions=[(OPEN, '')], transient=False)
        items = [i for i in self.store.open_items() if i['key'] in keys]

        def look():
            return {i['key']: i['rev'] for i in items if i.get('check') and commands.check(i, self.cfg) == commands.OVER}

        self.host.submit(look, lambda over: self._looked(keys, over))
        self.tick()

    def _looked(self, keys, over):
        self._end(over)
        left = [i for i in self.store.open_items() if i['key'] in keys]
        if left:
            self.host.submit(lambda: self.explanations.open(policy.order(left)), lambda opened: self._opened(left, opened))
        else:
            self.preparing = None
            self._say('solved')
            self.tick()

    def _opened(self, items, opened):
        self.preparing = None
        keys = [i['key'] for i in policy.order(items)]
        if opened is None:
            self._say('solved')
        elif opened:
            self._close(self.message)
            self.message = 0
            self._mark(versions_of(items), **self.store.opened())
        else:
            self._close(self.message)
            self.message = 0
            try:
                ident = self.desktop.notify(settings.say(self.cfg, 'not_opened_title'), settings.say(self.cfg, 'not_opened_text'),
                                            urgency=NORMAL, transient=False, replaces=0, actions=[(OPEN, '')])
            except DesktopGone:
                ident = 0
            # as if it showed the matters: the plan leaves it alone until one of them changes
            unseen = [i for i in policy.order(self.store.open_items()) if i['key'] in keys]
            title, body = policy.content(unseen, self.cfg, DECISION, self._earlier()) if unseen else ('', '')
            self.slots[DECISION] = Slot(ident, keys, title, body, False, self.clock(), lost=not ident, versions=versions_of(items))
        self.tick()

    def _earlier(self):
        return sum(1 for i in self.store.open_items() if i['needs'] and i['seen_at'] and not i.get('left_at'))

    def _run_own(self, keys):
        item = next((i for i in self.store.open_items() if [i['key']] == keys and i.get('action')), None)
        argv = item and commands.allowed(item['action']['argv'], self.cfg['commands'])
        if not argv:
            self.tick()
            return
        self._mark(versions_of([item]), **self.store.opened())

        def work():
            return commands.run(commands.scoped(argv), commands.ACTION_S, env=commands.clean_env(commands.session_env()))[0]

        def done(code):
            if code != 0:
                self._say('action_failed', label=item['action']['label'], command=' '.join(argv))
            self.tick()

        self.host.submit(work, done)
        self.tick()

    def _say(self, name, actions=(), transient=True, **values):
        """A passing word of the service itself, in place of its previous one."""
        self._close(self.message)
        try:
            self.message = self.desktop.notify(settings.say(self.cfg, name + '_title', **values), settings.say(self.cfg, name + '_text', **values),
                                               urgency=NORMAL, transient=transient, replaces=0, actions=list(actions))
        except DesktopGone:
            self.message = 0
