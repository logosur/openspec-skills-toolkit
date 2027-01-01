"""The real adapter of the notice center on a private bus, against a server that behaves like the one of GNOME (D4, D5, D9).

Needs python3-gi and dbus-daemon. In the cloud both are installed by scripts/cloud/setup.sh, so there a missing one fails.
"""
import glob
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
SCRIPT = os.path.join(REPO, 'global', 'scripts', 'notice')

try:
    import gi
    gi.require_version('Gio', '2.0')
    from gi.repository import Gio, GLib
except (ImportError, ValueError):
    gi = None


def python_with_gi():
    """The distribution builds python3-gi only for its own Python, and in the cloud `python3` may be another one."""
    for path in sorted(glob.glob('/usr/bin/python3*')):
        if subprocess.run([path, '-c', 'import gi; gi.require_version("Gio", "2.0")'], capture_output=True).returncode == 0:
            return path
    return None


ELSEWHERE = None if gi else python_with_gi()
MISSING = [name for name, there in (('python3-gi', gi or ELSEWHERE), ('dbus-daemon', shutil.which('dbus-daemon'))) if not there]

NOTICES = '''<node><interface name="org.freedesktop.Notifications">
<method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="as" direction="in"/><arg type="a{sv}" direction="in"/><arg type="i" direction="in"/>
<arg type="u" direction="out"/></method>
<method name="CloseNotification"><arg type="u" direction="in"/></method>
<method name="GetServerInformation"><arg type="s" direction="out"/><arg type="s" direction="out"/><arg type="s" direction="out"/>
<arg type="s" direction="out"/></method>
<signal name="NotificationClosed"><arg type="u"/><arg type="u"/></signal><signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal>
</interface></node>'''
IDLE = '''<node><interface name="org.gnome.Mutter.IdleMonitor">
<method name="GetIdletime"><arg type="t" direction="out"/></method>
<method name="AddIdleWatch"><arg type="t" direction="in"/><arg type="u" direction="out"/></method>
<method name="AddUserActiveWatch"><arg type="u" direction="out"/></method>
<signal name="WatchFired"><arg type="u"/></signal></interface></node>'''


class Server:
    """The two services of the desktop, on a connection of this process."""

    def __init__(self, address, idle_ms=0):
        flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
        self.bus = Gio.DBusConnection.new_for_address_sync(address, flags, None, None)
        self.on, self.sent, self.last, self.idle_ms, self.watches, self.limit = {}, [], 0, idle_ms, 10, None
        self.idle_watch = self.active_watch = 0
        for xml, path, handler in ((NOTICES, '/org/freedesktop/Notifications', self.notices), (IDLE, '/org/gnome/Mutter/IdleMonitor/Core', self.idle)):
            self.bus.register_object(path, Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0], handler, None, None)
        self.names = [Gio.bus_own_name_on_connection(self.bus, name, Gio.BusNameOwnerFlags.NONE, None, None)
                      for name in ('org.freedesktop.Notifications', 'org.gnome.Mutter.IdleMonitor')]

    def notices(self, _c, _s, _p, _i, method, args, call):
        values = args.unpack()
        if method == 'Notify':
            ident = values[1] if values[1] in self.on else self.last + 1
            self.last = max(self.last, ident)
            self.on[ident] = {'title': values[3], 'body': values[4], 'actions': values[5], 'hints': values[6]}
            self.sent.append(self.on[ident])
            call.return_value(GLib.Variant('(u)', (ident,)))
        elif method == 'CloseNotification':
            call.return_value(None)
            if self.on.pop(values[0], None):
                self.emit('NotificationClosed', '(uu)', values[0], 3)
        else:
            call.return_value(GLib.Variant('(ssss)', ('fake', 'x', '1', '1.2')))

    def idle(self, _c, _s, _p, _i, method, args, call):
        self.watches += 1
        if method == 'GetIdletime':
            call.return_value(GLib.Variant('(t)', (self.idle_ms,)))
            return
        if method == 'AddIdleWatch':
            self.limit, self.idle_watch = args.unpack()[0], self.watches
        else:
            self.active_watch = self.watches
        call.return_value(GLib.Variant('(u)', (self.watches,)))

    def emit(self, name, kind, *values):
        self.bus.emit_signal(None, '/org/freedesktop/Notifications', 'org.freedesktop.Notifications', name, GLib.Variant(kind, values))

    def fire(self, watch):
        self.bus.emit_signal(None, '/org/gnome/Mutter/IdleMonitor/Core', 'org.gnome.Mutter.IdleMonitor', 'WatchFired', GLib.Variant('(u)', (watch,)))

    def press(self):
        ident = max(self.on)
        self.on.pop(ident)
        self.emit('ActionInvoked', '(us)', ident, 'default')
        self.emit('NotificationClosed', '(uu)', ident, 2)

    def dismiss(self):
        ident = max(self.on)
        self.on.pop(ident)
        self.emit('NotificationClosed', '(uu)', ident, 2)


class Elsewhere(unittest.TestCase):
    """One test of this file, or of another that builds on it, run by the Python that has python3-gi."""

    def __init__(self, test):
        super().__init__('check')
        self.test = test

    def id(self):
        return self.test.id()

    def check(self):
        r = subprocess.run([ELSEWHERE, '-W', 'ignore', '-m', 'unittest', self.id()], cwd=REPO, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)


@unittest.skipIf(MISSING and not os.environ.get('CLAUDE_CODE_REMOTE'), 'missing: ' + ', '.join(MISSING))
class DesktopTest(unittest.TestCase):
    def run(self, result=None):
        return Elsewhere(self).run(result) if ELSEWHERE and not MISSING else super().run(result)

    def setUp(self):
        self.assertFalse(MISSING, 'scripts/cloud/setup.sh has to install them')
        self.tmp = tempfile.mkdtemp(prefix='notice-desktop-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.daemon = subprocess.Popen(['dbus-daemon', '--session', '--nofork', '--print-address'], stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop, self.daemon)
        self.address = self.daemon.stdout.readline().strip()
        self.addCleanup(self.daemon.stdout.close)
        for name, body in (('claude', 'exit 1'), ('systemd-run', 'while [ "$1" != -- ]; do shift; done; shift; exec "$@"'), ('systemctl', 'exit 1'),
                           ('xdg-open', f'echo "$1" >> {self.tmp}/opened')):
            with open(os.path.join(self.tmp, name), 'w') as fh:
                fh.write(f'#!/bin/sh\n{body}\n')
            os.chmod(os.path.join(self.tmp, name), 0o755)
        with open(os.path.join(self.tmp, 'notices.json'), 'w') as fh:
            json.dump({'group_wait_s': 0.3, 'group_wait_high_s': 0.1, 'return_wait_s': 0.1, 'group_interval_s': 1}, fh)
        self.env = {'PATH': f'{self.tmp}:/usr/bin:/bin', 'HOME': self.tmp, 'NOTICES_HOME': os.path.join(self.tmp, 'state'),
                    'CLAUDE_TOOLKIT_CONFIG_DIR': self.tmp, 'DBUS_SESSION_BUS_ADDRESS': self.address, 'NOTICES_NOTIFY_SEND': '/nonexistent',
                    'GIO_USE_VFS': 'local'}      # or a private bus starts a second gvfs on the folder of the real one

    @staticmethod
    def stop(process):
        process.terminate()
        process.wait(10)

    def serve(self, **env):
        process = subprocess.Popen([sys.executable, SCRIPT, 'serve'], env={**self.env, **env}, stderr=subprocess.PIPE, text=True)
        self.addCleanup(process.stderr.close)
        self.addCleanup(self.stop, process)
        return process

    def until(self, condition, seconds=10):
        """Attend the bus until the condition holds."""
        end = time.monotonic() + seconds
        while not condition():
            if time.monotonic() > end:
                self.fail('it did not happen in time')
            while GLib.MainContext.default().iteration(False):
                pass
            time.sleep(0.01)

    def attend(self, seconds):
        end = time.monotonic() + seconds
        self.until(lambda: time.monotonic() > end, seconds + 5)

    def notice(self, *args):
        process = subprocess.Popen([sys.executable, SCRIPT, *args], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.until(lambda: process.poll() is not None, 20)
        out, err = process.communicate()
        self.assertEqual(process.returncode, 0, err)
        return out

    def decide(self, key):
        self.notice('post', key, f'Title {key}', 'a < b', '--needs', 'hand:x')

    def opened(self):
        with open(os.path.join(self.tmp, 'opened')) as fh:
            return fh.read()

    def item(self, key):
        return next(i for i in json.loads(self.notice('list', '--all', '--json')) if i['key'] == key)

    def test_from_the_post_to_the_explanation(self):
        desk = Server(self.address)
        self.serve()
        self.until(lambda: desk.idle_watch)
        self.assertEqual(desk.limit, 180000)
        self.decide('a')
        self.decide('b')
        self.until(lambda: any(n['title'].startswith('2 ') for n in desk.on.values()))
        self.assertEqual(len(desk.on), 1)
        self.notice('resolve', 'b')
        self.until(lambda: [n['title'] for n in desk.on.values()] == ['Title a'])
        shown = next(iter(desk.on.values()))
        self.assertEqual((shown['body'], shown['actions'], shown['hints']['urgency']), ('a &lt; b', ['default', 'Title a'], 0))
        self.assertNotIn('desktop-entry', shown['hints'])
        desk.press()
        self.until(lambda: any('Preparing' in n['title'] for n in desk.sent))
        self.until(lambda: self.item('a')['seen_at'])
        self.until(lambda: not desk.on)
        self.assertIn('claude://code/new', self.opened())     # this `claude` prepares nothing: the draft

    def test_absent_nothing_comes_out_until_the_return(self):
        desk = Server(self.address, idle_ms=999999)
        self.serve()
        self.until(lambda: desk.active_watch)
        self.decide('a')
        self.attend(1)
        self.assertEqual(desk.sent, [])
        desk.fire(desk.active_watch)
        self.until(lambda: desk.on)
        desk.fire(desk.idle_watch)
        self.until(lambda: desk.active_watch > desk.idle_watch + 1)
        self.decide('b')
        self.attend(1.5)
        self.assertEqual(len(desk.sent), 1)

    def test_a_close_is_seen_and_a_service_that_starts_later_puts_back_what_was_there(self):
        desk = Server(self.address)
        first = self.serve()
        self.until(lambda: desk.idle_watch)
        self.decide('a')
        self.until(lambda: desk.on)
        self.stop(first)
        self.assertEqual(first.returncode, 0)
        old = set(desk.on)
        self.serve()
        self.until(lambda: desk.on and not old & set(desk.on))
        self.assertEqual([n['hints']['urgency'] for n in desk.on.values()], [0])
        desk.dismiss()
        self.until(lambda: self.item('a')['seen_at'])

    def test_it_waits_for_the_desktop_and_outlives_it(self):
        service = self.serve()
        self.attend(1)
        self.decide('a')
        desk = Server(self.address)
        self.until(lambda: desk.on)
        for name in desk.names:
            Gio.bus_unown_name(name)
        desk.bus.close_sync(None)
        self.attend(0.5)
        other = Server(self.address)
        self.until(lambda: other.on)
        self.assertIsNone(service.poll())

    def test_it_tells_systemd(self):
        import socket
        Server(self.address)
        path = os.path.join(self.tmp, 'sock')
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.bind(path)
            sock.settimeout(0)
            service = self.serve(NOTIFY_SOCKET=path, WATCHDOG_USEC='400000')
            heard = []

            def hear():
                try:
                    heard.append(sock.recv(99).decode())
                except BlockingIOError:
                    pass
                return heard[:1] == ['READY=1'] and heard.count('WATCHDOG=1') >= 2

            self.until(hear)
            service.send_signal(signal.SIGTERM)
            self.until(lambda: service.poll() is not None)
        self.assertEqual(service.returncode, 0)

    def test_doctor(self):
        Server(self.address)
        self.serve()
        out = subprocess.Popen([sys.executable, SCRIPT, 'doctor'], env=self.env, stdout=subprocess.PIPE, text=True)
        self.until(lambda: out.poll() is not None)
        text = out.communicate()[0]
        self.assertRegex(text, r'ok  desktop +fake 1')
        self.assertRegex(text, r'ok  presence')


if __name__ == '__main__':
    unittest.main()
