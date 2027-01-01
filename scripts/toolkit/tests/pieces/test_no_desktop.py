"""What the test package does to every child process: none of them can reach the desktop of whoever runs the tests.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_no_desktop -v   (from the repository root)
"""
import json
import os
import pwd
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.toolkit import tests as package

SHOW = 'import json, os; print(json.dumps({n: os.environ.get(n) for n in %r}))' % sorted(package.NO_DESKTOP)


def seen(command, **options):
    done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=True, **options)
    return json.loads(done.stdout)


class NoDesktopTests(unittest.TestCase):

    def test_a_child_that_inherits_the_environment_does_not_see_the_real_bus(self):
        found = seen([sys.executable, '-c', SHOW])
        self.assertEqual(package.NO_DESKTOP, found)
        self.assertFalse(os.path.exists(found['DBUS_SESSION_BUS_ADDRESS'].removeprefix('unix:path=')))

    def test_nor_does_a_program_of_the_machine_given_an_environment_of_its_own(self):
        self.assertEqual(package.NO_DESKTOP, seen([sys.executable, '-c', SHOW], env={}))

    def test_notify_send_and_the_bus_stay_away_from_a_child_with_a_clean_environment(self):
        script = 'command -v notify-send; echo "$DBUS_SESSION_BUS_ADDRESS|$DISPLAY|$WAYLAND_DISPLAY|$XDG_RUNTIME_DIR"'

        def child(**options):
            done = subprocess.run(['/bin/sh', '-c', script], capture_output=True, text=True, timeout=60, **options)
            return done.stdout.splitlines()
        # the one that inherits finds the stand-in of the package before the real program
        found = child()[0]
        self.assertTrue(found.startswith(os.path.join(tempfile.gettempdir(), 'no-real-units-')), found)
        # with an environment of its own it may find the real one, which then has no bus and no display to reach
        bus, display, wayland, runtime = child(env={'PATH': '/usr/bin:/bin'})[-1].split('|')
        self.assertEqual(package.NO_DESKTOP['DBUS_SESSION_BUS_ADDRESS'], bus)
        self.assertEqual(('', '', ''), (display, wayland, runtime))

    def test_a_stand_in_written_by_a_test_records_only_what_it_is_given(self):
        directory = tempfile.mkdtemp(prefix='stand-in-')
        self.addCleanup(shutil.rmtree, directory, True)
        program = os.path.join(directory, 'stand-in')
        with open(program, 'w') as fh:
            fh.write(f'#!{sys.executable}\n{SHOW}\n')
        os.chmod(program, 0o755)
        self.assertEqual(dict.fromkeys(package.NO_DESKTOP), seen([program], env={}))
        self.assertEqual(package.NO_DESKTOP, seen([program]), 'without an environment of its own it inherits the protection')


SCRIPTS = os.path.join(package.__path__[0], '..', '..', '..', 'global', 'scripts')
SESSION = f'unix:path=/run/user/{os.getuid()}/bus'      # the desktop of whoever runs this


class RehearsalTests(unittest.TestCase):
    """A program with another home, another store or inside a test reaches no desktop, whoever starts it and however it tells."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='rehearsal-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.sender = os.path.join(self.tmp, 'notify-send')
        with open(self.sender, 'w') as fh:
            fh.write(f'#!/bin/sh\necho "$DBUS_SESSION_BUS_ADDRESS|$DISPLAY" >> {self.tmp}/reached\necho 7\n')
        os.chmod(self.sender, 0o755)

    def reached(self, command, *given, **env):
        """The desktop that the sender of notices was given by this command, started with what a session has."""
        home = tempfile.mkdtemp(dir=self.tmp)
        env = {'PATH': f'{self.tmp}:/usr/bin:/bin', 'HOME': home, 'NOTICES_NOTIFY_SEND': self.sender, 'CLAUDE_TOOLKIT_CONFIG_DIR': self.tmp, **env}
        subprocess.run(['/usr/bin/env', '-i', *(f'{k}={v}' for k, v in env.items()), *given, sys.executable, *command],
                       capture_output=True, text=True, timeout=60)
        with open(os.path.join(self.tmp, 'reached')) as fh:
            seen = fh.read().splitlines()
        os.unlink(os.path.join(self.tmp, 'reached'))
        return set(seen)

    def test_no_way_of_telling_something_reaches_it(self):
        client = f'import sys; sys.path.insert(0, {os.path.join(SCRIPTS, "lib")!r}); import notice_client; notice_client.post("k", "T", "x")'
        ways = {'the center without its service': ([os.path.join(SCRIPTS, 'notice'), 'post', '--needs=hand:x', 'k', 'T', 'x'], {}),
                'the client without the center': (['-c', client], {'NOTICE_BIN': '/nonexistent'}),
                'the program of the system': ([os.path.join(SCRIPTS, 'notify-send-gate'), '-p', 'T', 'x'], {})}
        for name, (command, env) in ways.items():
            for given in ((), (f'DBUS_SESSION_BUS_ADDRESS={SESSION}', 'DISPLAY=:0')):
                with self.subTest(name, given=given):
                    (bus, _, display), = (line.partition('|') for line in self.reached(command, *given, **env))
                    self.assertTrue(bus.startswith('unix:path=/nonexistent/'), bus or 'no address: the library finds the real one')
                    self.assertEqual(display, '')

    def test_one_with_a_bus_of_its_own_reaches_that_one(self):
        command = [os.path.join(SCRIPTS, 'notify-send-gate'), '-p', 'T', 'x']
        self.assertEqual(self.reached(command, NOTICES_BUS='unix:path=/own/bus'), {'unix:path=/own/bus|'})

    def test_what_is_a_rehearsal(self):
        home = pwd.getpwuid(os.getuid()).pw_dir
        code = ('import sys; sys.path.insert(0, sys.argv[1]); {}import notice_client, json; '
                'print(json.dumps([notice_client.rehearsal(), notice_client.desktop_env({{}}).get("DBUS_SESSION_BUS_ADDRESS")]))')
        for name, first, env, expected in (('the machine at work', '', {}, False), ('another home', '', {'HOME': self.tmp}, True),
                                           ('another store', '', {'NOTICES_HOME': self.tmp}, True), ('a test', 'import unittest; ', {}, True)):
            with self.subTest(name):
                out = subprocess.run([sys.executable, '-c', code.format(first), os.path.join(SCRIPTS, 'lib')], capture_output=True, text=True,
                                     env={'PATH': '/usr/bin:/bin', 'HOME': home, **env}).stdout
                found, bus = json.loads(out)
                self.assertEqual((found, bus == SESSION), (expected, not expected))


if __name__ == '__main__':
    unittest.main()
