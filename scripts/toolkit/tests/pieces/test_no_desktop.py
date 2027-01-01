"""What the test package does to every child process: none of them can reach the desktop of whoever runs the tests.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_no_desktop -v   (from the repository root)
"""
import json
import os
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

    def test_a_stand_in_written_by_a_test_records_only_what_it_is_given(self):
        directory = tempfile.mkdtemp(prefix='stand-in-')
        self.addCleanup(shutil.rmtree, directory, True)
        program = os.path.join(directory, 'stand-in')
        with open(program, 'w') as fh:
            fh.write(f'#!{sys.executable}\n{SHOW}\n')
        os.chmod(program, 0o755)
        self.assertEqual(dict.fromkeys(package.NO_DESKTOP), seen([program], env={}))
        self.assertEqual(package.NO_DESKTOP, seen([program]), 'without an environment of its own it inherits the protection')


if __name__ == '__main__':
    unittest.main()
