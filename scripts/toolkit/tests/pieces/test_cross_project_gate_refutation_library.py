"""Refutation of «the gates are never looser with the shared library missing, damaged or old».

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_cross_project_gate_refutation_library -v   (from the repository root)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

GLOBAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), *['..'] * 4, 'global')


class Library(unittest.TestCase):

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home)
        for name in ('hooks', 'scripts'):
            shutil.copytree(os.path.join(GLOBAL, name), os.path.join(self.home, '.claude', name))
        self.lib = os.path.join(self.home, '.claude', 'scripts', 'lib', 'switch_event.py')

    def hook(self, name, **payload):
        return subprocess.run([sys.executable, os.path.join(self.home, '.claude', 'hooks', name)],
                              input=json.dumps({'session_id': 's', 'cwd': self.home, **payload}), capture_output=True, text=True,
                              timeout=60, env={'HOME': self.home, 'PATH': os.environ['PATH'],
                                               'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/nonexistent'})

    def answer(self, message='hello'):
        """What the gate says of a message to a session that nobody knows."""
        done = self.hook('cross-project-message-gate', hook_event_name='PreToolUse', permission_mode='bypassPermissions',
                         tool_name='mcp__ccd_session_mgmt__send_message', tool_input={'session_id': 'local_x', 'message': message})
        return done.returncode, 'deny' if '"deny"' in done.stdout else done.stdout

    def without(self, name):
        """The library of a version that did not have `name`."""
        with open(self.lib) as fh:
            text = fh.read()
        changed = re.sub(rf'^def {name}\(', f'def _not_{name}(', text, flags=re.M)
        self.assertNotEqual(text, changed)
        with open(self.lib, 'w') as fh:
            fh.write(changed)
        return text

    def write(self, text):
        with open(self.lib, 'w') as fh:
            fh.write(text)

    def switch(self, **more):
        """A switch on record that this session claimed, with one session to bring back."""
        for folder in ('state/account-switch', 'projects/p'):
            os.makedirs(os.path.join(self.home, '.claude', folder), exist_ok=True)
        with open(os.path.join(self.home, '.claude', 'projects', 'p', 'cli_x.jsonl'), 'w') as fh:
            fh.write('{}\n')
        at = time.time() - 60
        with open(os.path.join(self.home, '.claude', 'state', 'account-switch', 'event.json'), 'w') as fh:
            json.dump({'id': '1', 'at': at, 'from': ['a', 'o'], 'to': ['b', 'o'], 'claimed_by': 's', 'claimed_at': at, 'sessions': [
                {'sessionId': 'local_x', 'cliSessionId': 'cli_x', 'title': 'x', 'kind': 'soft'}], **more}, fh)

    def held(self):
        """Whether the notice of a stopped task waits for its session to be admitted."""
        done = self.hook('fallback-gate', hook_event_name='UserPromptSubmit',
                         prompt='<task-notification><status>stopped</status></task-notification>')
        return done.returncode, 'block' if '"block"' in done.stdout else done.stdout

    def test_with_it(self):
        self.assertEqual((0, 'deny'), self.answer())

    def test_missing(self):
        os.remove(self.lib)
        self.assertEqual((0, 'deny'), self.answer())

    def test_of_before_it_said_where_the_record_is(self):
        """A hook that ends with 1 lets the message through."""
        self.without('path')
        self.assertEqual((0, 'deny'), self.answer())

    def test_damaged(self):
        self.write('def broken(:\n')
        self.assertEqual((0, 'deny'), self.answer())

    def test_the_notice_of_a_switch_with_each_part_missing(self):
        """An error of the hook before it knows whom the message is for lets it through."""
        self.switch()
        for name in ('path', 'valid', 'read', 'expired', 'counted_from', 'limit_cut_at', 'only_rows'):
            with self.subTest(name):
                whole = self.without(name)
                self.assertEqual((0, 'deny'), self.answer('[cambio de cuenta] go on'))
                self.write(whole)

    def test_the_hold_of_a_stopped_task(self):
        """Here the strict answer is to hold, and the record is found in its usual place."""
        waits = {'admission': {'memory': True, 'memory_deferred': ['s'], 'low_cap': False}, 'at': time.time() - 3600}
        for name in (None, 'path', 'read', 'expired', 'damaged'):
            for more in ({'low_cap_plan': True}, waits):
                with self.subTest(name, more=more):
                    self.switch(**more)
                    with open(self.lib) as fh:
                        whole = fh.read()
                    if name == 'damaged':
                        self.write('def broken(:\n')
                    elif name:
                        self.without(name)
                    self.assertEqual((0, 'block'), self.held())
                    self.write(whole)


if __name__ == '__main__':
    unittest.main()
