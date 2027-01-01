"""The desktop seen by the service, over D-Bus with Gio: notices, presence, changes of the store and deadlines.

Nothing here polls. The loop wakes for a signal of the desktop, a new revision of the store, the next deadline of the
center or the watchdog of systemd.
"""
from __future__ import annotations

import concurrent.futures
import html
import os
import signal
import socket

import gi

gi.require_version('Gio', '2.0')
gi.require_version('GLib', '2.0')
from gi.repository import Gio, GLib  # noqa: E402

from notices.center import Center, DesktopGone  # noqa: E402

NAME, PATH = 'org.freedesktop.Notifications', '/org/freedesktop/Notifications'
IDLE_NAME, IDLE_PATH = 'org.gnome.Mutter.IdleMonitor', '/org/gnome/Mutter/IdleMonitor/Core'
CALL_MS = 5000
AT_ONCE = 4


class Desktop:
    """The port `desktop` of the center."""

    def __init__(self, bus, cfg):
        self.bus, self.cfg = bus, cfg

    def _call(self, method, args, reply=None):
        try:
            return self.bus.call_sync(NAME, PATH, NAME, method, args, GLib.VariantType(reply) if reply else None,
                                      Gio.DBusCallFlags.NONE, CALL_MS, None)
        except GLib.Error as exc:
            raise DesktopGone(exc.message) from exc

    def notify(self, title, body, *, urgency, transient, replaces, actions) -> int:
        # No `desktop-entry` hint: with one, GNOME destroys the notice when this process ends.
        hints = {'urgency': GLib.Variant('y', urgency), 'transient': GLib.Variant('b', transient)}
        flat = [part for ident, label in actions for part in (ident, label or title)]
        args = GLib.Variant('(susssasa{sv}i)', (self.cfg['app_name'], replaces, self.cfg['icon'], title, html.escape(body, quote=False),
                                                flat, hints, -1))
        return self._call('Notify', args, '(u)').unpack()[0]

    def close(self, ident):
        self._call('CloseNotification', GLib.Variant('(u)', (ident,)))


class Host:
    """The main loop around one center."""

    def __init__(self, store, explanations):
        self.store, self.cfg = store, store.cfg
        self.loop = GLib.MainLoop()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.pool = concurrent.futures.ThreadPoolExecutor(AT_ONCE)
        self.timer, self.idle_watch, self.active_watch, self.failure = 0, 0, 0, None
        self.center = Center(store, Desktop(self.bus, self.cfg), self, explanations)

    def submit(self, work, done):
        def finished(future):
            GLib.idle_add(self.step, lambda: done(future.result()))

        self.pool.submit(work).add_done_callback(finished)

    def step(self, action, *args):
        """Run something of the center and set its next deadline. An error ends the service, and systemd starts it again."""
        try:
            action(*args)
        except Exception as exc:  # noqa: BLE001 - GLib would only print it and go on with a broken center
            self.failure = exc
            self.loop.quit()
            return GLib.SOURCE_REMOVE
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.center.next_at is not None:
            wait = max(0, int((self.center.next_at - self.center.clock()) * 1000) + 1)
            self.timer = GLib.timeout_add(min(wait, 2 ** 31 - 1), self._due)
        return GLib.SOURCE_REMOVE

    def _due(self):
        self.timer = 0
        return self.step(self.center.tick)

    # presence

    def _idle(self, method, args=None, reply='(u)'):
        return self.bus.call_sync(IDLE_NAME, IDLE_PATH, IDLE_NAME, method, args, GLib.VariantType(reply), Gio.DBusCallFlags.NONE, CALL_MS,
                                  None).unpack()[0]

    def _watch_presence(self):
        """Ask the compositor to tell when the input stops and when it comes back. Without it, always present."""
        limit = int(self.cfg['presence_idle_s'] * 1000)
        self.active_watch = 0       # of the compositor of before, whose numbers the new one gives again
        try:
            idle = self._idle('GetIdletime', reply='(t)')
            self.idle_watch = self._idle('AddIdleWatch', GLib.Variant('(t)', (limit,)))
            if idle >= limit:
                self._gone_idle()
                self.center.absent_since = self.center.clock() - idle / 1000
            elif not self.center.present:       # the compositor started again meanwhile, and its watches went with it
                self.center.on_presence(True)
        except GLib.Error:
            self.idle_watch = 0
            if not self.center.present:
                self.center.on_presence(True)

    def _gone_idle(self):
        self.active_watch = self._idle('AddUserActiveWatch')
        self.center.on_presence(False)

    def _watch_fired(self, watch):
        if watch == self.active_watch:      # first, and once: both are numbers of the same series
            self.active_watch = 0
            self.step(self.center.on_presence, True)
        elif watch == self.idle_watch:
            self.step(self._gone_idle)

    # life

    def _subscribe(self, name, path, signal_name, handler):
        self.bus.signal_subscribe(name, name, signal_name, path, None, Gio.DBusSignalFlags.NONE,
                                  lambda _c, _s, _p, _i, _n, values: handler(*values.unpack()))

    def run(self):
        """Serve until asked to stop. Raises what broke the center."""
        os.makedirs(self.store.root, mode=0o700, exist_ok=True)
        self._subscribe(NAME, PATH, 'NotificationClosed', lambda i, reason: self.step(self.center.on_closed, i, reason))
        self._subscribe(NAME, PATH, 'ActionInvoked', lambda i, action: self.step(self.center.on_action, i, action))
        self._subscribe(IDLE_NAME, IDLE_PATH, 'WatchFired', self._watch_fired)
        self.step(self.center.start)
        if self.failure:            # the loop does not run yet, so nothing has stopped: end here, and start clean next time
            self.store.forget('service.json')
            raise self.failure
        Gio.bus_watch_name_on_connection(self.bus, NAME, Gio.BusNameWatcherFlags.NONE, lambda *_: self.step(self.center.on_owner, True),
                                         lambda *_: self.step(self.center.on_owner, False))
        Gio.bus_watch_name_on_connection(self.bus, IDLE_NAME, Gio.BusNameWatcherFlags.NONE, lambda *_: self.step(self._watch_presence), None)
        monitor = Gio.File.new_for_path(os.path.join(self.store.root, 'rev.json')).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
        monitor.set_rate_limit(100)
        monitor.connect('changed', lambda *_: self.step(self.center.tick))
        for number in (signal.SIGTERM, signal.SIGINT):
            GLib.unix_signal_add(GLib.PRIORITY_HIGH, number, self.loop.quit)
        tell_systemd('READY=1')
        every = int(os.environ.get('WATCHDOG_USEC', '0')) // 2000
        if every:
            GLib.timeout_add(every, lambda: tell_systemd('WATCHDOG=1') or GLib.SOURCE_CONTINUE)
        self.loop.run()
        tell_systemd('STOPPING=1')
        self.pool.shutdown(wait=False, cancel_futures=True)
        if self.failure:
            raise self.failure


def tell_systemd(text):
    """`sd_notify`, when the service was started by systemd."""
    address = os.environ.get('NOTIFY_SOCKET')
    if address:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            try:
                sock.sendto(text.encode(), '\0' + address[1:] if address[0] == '@' else address)
            except OSError:
                pass


def probe() -> dict:
    """For `notice doctor`: does the desktop attend notices, and can it tell presence?"""
    found = {'notices': '', 'presence': False}
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        found['notices'] = ' '.join(bus.call_sync(NAME, PATH, NAME, 'GetServerInformation', None, GLib.VariantType('(ssss)'),
                                                  Gio.DBusCallFlags.NONE, CALL_MS, None).unpack()[:3:2])
        bus.call_sync(IDLE_NAME, IDLE_PATH, IDLE_NAME, 'GetIdletime', None, None, Gio.DBusCallFlags.NONE, CALL_MS, None)
        found['presence'] = True
    except GLib.Error:
        pass
    return found
