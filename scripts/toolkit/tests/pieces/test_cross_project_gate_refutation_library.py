"""Refutation of «the gate is never looser with the shared library missing, damaged or old».

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_cross_project_gate_refutation_library -v   (from the repository root)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

GLOBAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), *['..'] * 4, 'global')


class Library(unittest.TestCase):

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home)
        for name in ('hooks', 'scripts'):
            shutil.copytree(os.path.join(GLOBAL, name), os.path.join(self.home, '.claude', name))
        self.lib = os.path.join(self.home, '.claude', 'scripts', 'lib', 'switch_event.py')

    def answer(self):
        """What the gate says of a message to a session that nobody knows."""
        payload = {'hook_event_name': 'PreToolUse', 'session_id': 's', 'cwd': self.home, 'permission_mode': 'bypassPermissions',
                   'tool_name': 'mcp__ccd_session_mgmt__send_message', 'tool_input': {'session_id': 'local_x', 'message': 'hello'}}
        done = subprocess.run([sys.executable, os.path.join(self.home, '.claude', 'hooks', 'cross-project-message-gate')],
                              input=json.dumps(payload), capture_output=True, text=True, timeout=60,
                              env={'HOME': self.home, 'PATH': os.environ['PATH'], 'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/nonexistent'})
        return done.returncode, 'deny' if '"deny"' in done.stdout else done.stdout

    def test_with_it(self):
        self.assertEqual((0, 'deny'), self.answer())

    def test_missing(self):
        os.remove(self.lib)
        self.assertEqual((0, 'deny'), self.answer())

    @unittest.expectedFailure
    def test_of_before_it_said_where_the_record_is(self):
        """A hook that ends with 1 lets the message through. The hook of before worked the path out and denied."""
        with open(self.lib) as fh:
            text = fh.read()
        with open(self.lib, 'w') as fh:
            fh.write(re.sub(r'^def path\(\)', 'def _before()', text, flags=re.M))
        self.assertEqual((0, 'deny'), self.answer())

    @unittest.expectedFailure
    def test_damaged(self):
        """The same before this change."""
        with open(self.lib, 'w') as fh:
            fh.write('def broken(:\n')
        self.assertEqual((0, 'deny'), self.answer())


if __name__ == '__main__':
    unittest.main()
