"""The state of the machine's account switch decides who is woken: one function says where it is, and only the machine writes it."""
import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4))
GLOBAL = os.path.join(ROOT, 'global')
SCRIPT = os.path.join(GLOBAL, 'scripts', 'account-switch')
LIB = os.path.join(GLOBAL, 'scripts', 'lib')
OWN = ('ACCOUNT_SWITCH_', 'SUPERVISOR_', 'CROSS_PROJECT_GATE_', 'PYTEST_')
# Loads the script in a process of its own, as the watchdog does. `account` is the home that the system gives the user: a test
# never touches the real one. `tests` says what the look at the test run answers.
LOOK = """
import importlib.machinery, importlib.util, sys
script, lib, account, tests, what = sys.argv[1:6]
sys.path.insert(0, lib)
import switch_event
switch_event._account_home = lambda: account
if tests != 'real':
    switch_event.under_tests = lambda: tests == 'yes'
loader = importlib.machinery.SourceFileLoader('switch', script)
switch = importlib.util.module_from_spec(importlib.util.spec_from_loader('switch', loader))
loader.exec_module(switch)
switch.notify = lambda *a, **k: print('TOLD', a[2])
try:
    exec(what)
except getattr(switch_event, 'NotOurs', ()):
    pass
"""


def load(path, name):
    loader = importlib.machinery.SourceFileLoader(name, path)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


class Machine(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.home = os.path.join(self.tmp, 'home')
        self.state = os.path.join(self.home, '.claude', 'state', 'account-switch')
        os.makedirs(self.state)
        os.makedirs(os.path.join(self.home, '.claude', 'supervisor', 'locks'))
        self.event = os.path.join(self.state, 'event.json')
        with open(self.event, 'w') as fh:
            json.dump({'id': '1', 'at': time.time() - 60, 'from': ['a', 'o'], 'to': ['b', 'o'], 'sessions': [], 'woken': []}, fh)
        self.before = self.everything()

    def everything(self):
        found = {}
        for folder, _, names in os.walk(self.state):
            for name in names:
                with open(os.path.join(folder, name), 'rb') as fh:
                    found[name] = fh.read()
        return found

    def look(self, what='switch.supervisors_notice()', tests='no', account=None, home=None, **env):
        clean = {k: v for k, v in os.environ.items() if not k.startswith(OWN)}
        return subprocess.run([sys.executable, '-c', LOOK, SCRIPT, LIB, account or self.home, tests, what], capture_output=True,
                              text=True, timeout=60, env={**clean, 'HOME': home or self.home, **env})

    def untouched(self, r, why):
        self.assertEqual(self.before, self.everything())
        self.assertEqual(1, r.stderr.count('nothing was written in'), r.stderr)
        self.assertIn(why, r.stderr)
        self.assertIn('ACCOUNT_SWITCH_STATE', r.stderr)


class OnlyTheMachineWrites(Machine):
    def test_the_machine_writes_its_own_state(self):
        r = self.look()
        self.assertEqual((0, ''), (r.returncode, r.stderr))
        self.assertNotEqual(self.before, self.everything())

    def test_its_usual_folders_by_their_name_are_still_the_machine(self):
        r = self.look(SUPERVISOR_LOCK_HOME=os.path.join(self.home, '.claude', 'supervisor'), ACCOUNT_SWITCH_STATE=self.state,
                      ACCOUNT_SWITCH_PROJECTS=os.path.join(self.home, '.claude', 'projects'))
        self.assertEqual((0, ''), (r.returncode, r.stderr))
        self.assertNotEqual(self.before, self.everything())

    def test_locks_conversations_or_sessions_of_another_place(self):
        for name in ('SUPERVISOR_LOCK_HOME', 'ACCOUNT_SWITCH_PROJECTS', 'ACCOUNT_SWITCH_APP_SESSIONS'):
            with self.subTest(name):
                r = self.look(**{name: os.path.join(self.tmp, 'trial')})
                self.assertEqual(0, r.returncode, r.stderr)      # a watchdog goes on
                self.untouched(r, name)

    def test_another_home_that_names_the_folder_of_the_machine(self):
        r = self.look(home=os.path.join(self.tmp, 'other'), ACCOUNT_SWITCH_STATE=self.state)
        self.untouched(r, 'its home is not the one of this user')

    def test_a_rehearsal_with_its_own_folder_writes_there(self):
        own = os.path.join(self.tmp, 'own')
        os.mkdir(own)
        with open(os.path.join(own, 'event.json'), 'wb') as fh:
            fh.write(self.before['event.json'])
        r = self.look(SUPERVISOR_LOCK_HOME=os.path.join(self.tmp, 'trial'), ACCOUNT_SWITCH_STATE=own, tests='yes')
        self.assertEqual((0, ''), (r.returncode, r.stderr))
        self.assertEqual(self.before, self.everything())
        self.assertIn('.lock', os.listdir(own))

    def test_every_way_to_write(self):
        """The lock, a save, the look that tells him, the caches and the mark of a damaged record."""
        trial = {'SUPERVISOR_LOCK_HOME': os.path.join(self.tmp, 'trial')}
        for what in ('switch.locked().__enter__()', 'switch.save(switch.EVENT, {})', 'switch.save(switch.STATE, {})',
                     'switch.telling(wait=True).__enter__()', 'switch._save_usage_cache({})', 'switch.catch_up()'):
            with self.subTest(what):
                self.untouched(self.look(what, **trial), 'SUPERVISOR_LOCK_HOME')

    def test_a_damage_is_left_for_who_may_mark_it(self):
        with open(self.event, 'w') as fh:
            fh.write('{')
        self.before = self.everything()
        read = 'switch.load(switch.EVENT, None)'
        r = self.look(read, SUPERVISOR_LOCK_HOME=os.path.join(self.tmp, 'trial'))
        self.assertEqual((self.before, ''), (self.everything(), r.stdout))
        r = self.look(read)
        self.assertIn('TOLD account:damaged', r.stdout, 'the machine still tells him')
        self.assertIn('event.json.damaged', self.everything())

    def test_the_command_says_it_without_a_trace(self):
        clean = {k: v for k, v in os.environ.items() if not k.startswith(OWN)}
        r = subprocess.run([sys.executable, SCRIPT, 'release', '--session', 'x'], capture_output=True, text=True, timeout=60,
                           env={**clean, 'HOME': self.home, 'SUPERVISOR_LOCK_HOME': os.path.join(self.tmp, 'trial')})
        self.assertEqual(1, r.returncode)
        self.assertNotIn('Traceback', r.stderr)
        self.untouched(r, 'SUPERVISOR_LOCK_HOME')


class ATestRun(Machine):
    def test_the_real_home_and_no_variable(self):
        """This process is a unittest run: what it starts is seen as part of it, with no help."""
        self.untouched(self.look(tests='real'), 'it runs inside a test')

    def test_the_test_itself(self):
        with mock.patch.dict(sys.modules), mock.patch.object(sys, 'path', [LIB, *sys.path]):
            switch_event = load(os.path.join(LIB, 'switch_event.py'), 'switch_event_here')
            with mock.patch.dict(os.environ, HOME=self.home), mock.patch.object(switch_event, '_account_home', lambda: self.home):
                for name in [k for k in os.environ if k.startswith(OWN)]:
                    del os.environ[name]
                self.assertEqual('it runs inside a test', switch_event.refusal())
                self.assertEqual('', switch_event.refusal(self.tmp))

    def test_which_command_lines_are_tests(self):
        sys.path.insert(0, LIB)
        self.addCleanup(sys.path.remove, LIB)
        import switch_event
        for words, tests in ((('python3', '-m', 'unittest', 'x'), True), (('/usr/bin/python3.12', '-B', '-m', 'pytest'), True),
                             (('pytest', 'x'), True), (('python3', 'pieces/test_x.py'), True),
                             (('bash', '-c', 'python3 -m unittest'), False), (('python3', 'scripts/supervisor-lock', 'watchdog'), False),
                             (('claude', 'pytest'), False), ((), False)):
            with self.subTest(words):
                self.assertEqual(tests, switch_event._runs_tests(list(words)))


class OneFolder(unittest.TestCase):
    PATHS = """
import importlib.machinery, importlib.util, sys
def load(path):
    loader = importlib.machinery.SourceFileLoader('x' + str(len(path)), path)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module
g = sys.argv[1]
sys.path.insert(0, g + '/scripts/lib')
import switch_event
print(switch_event.path())
print(load(g + '/scripts/account-switch').EVENT)
print(load(g + '/scripts/project-pause').switch_event_path())
print(load(g + '/hooks/cross-project-message-gate').SWITCH_EVENT)
"""

    def paths(self, **env):
        clean = {k: v for k, v in os.environ.items() if not k.startswith(OWN)}
        r = subprocess.run([sys.executable, '-c', self.PATHS, GLOBAL], capture_output=True, text=True, timeout=60,
                           env={**clean, **env})
        self.assertEqual(0, r.returncode, r.stderr)
        return r.stdout.split()

    def test_everybody_reads_the_same_record_as_before(self):
        """The guard is for who writes. What the gates read, and so what they let through, does not change with the locks."""
        with tempfile.TemporaryDirectory() as tmp:
            usual = os.path.join(tmp, '.claude', 'state', 'account-switch', 'event.json')
            self.assertEqual([usual] * 4, self.paths(HOME=tmp))
            self.assertEqual([usual] * 4, self.paths(HOME=tmp, SUPERVISOR_LOCK_HOME=tmp + '/trial'))
            self.assertEqual(['/named/event.json'] * 4, self.paths(HOME=tmp, ACCOUNT_SWITCH_STATE='/named'))

    def test_no_other_file_works_it_out(self):
        """fallback-gate keeps the usual place for when the library is missing: it holds, and without it it would hold less."""
        found = {}
        for folder, _, names in os.walk(GLOBAL):
            for name in names:
                path = os.path.join(folder, name)
                with open(path, encoding='utf-8', errors='replace') as fh:
                    n = len(re.findall(r"""environ(?:\.get\(|\[)['"]ACCOUNT_SWITCH_STATE['"][\])]\s*or""", fh.read()))
                if n:
                    found[os.path.relpath(path, GLOBAL)] = n
        self.assertEqual({'scripts/lib/switch_event.py': 1, 'hooks/fallback-gate': 1}, found)


if __name__ == '__main__':
    unittest.main()
