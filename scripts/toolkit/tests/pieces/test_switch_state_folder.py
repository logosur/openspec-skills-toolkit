"""The state of the machine's account switch decides who is woken: one function says where it is, and only the machine writes it."""
import importlib.machinery
import importlib.util
import json
import os
import re
import shlex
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
OWN = ('ACCOUNT_SWITCH_', 'SUPERVISOR_', 'CROSS_PROJECT_GATE_', 'PYTEST_', 'RESUME_APPROVAL_', 'CLAUDE_TOOLKIT_', 'ASK_QUEUE_',
       'PROJECT_PAUSE_')
# What account-switch, or a library it loads, reads from the environment and is not a place where it finds data.
NOT_DATA = {
    'ACCOUNT_SWITCH_STATE': 'the folder of the switch itself: who names it writes there',
    'CLAUDE_CODE_ENTRYPOINT': 'which program this is', 'CLAUDE_CODE_SESSION_ID': 'which session this is',
    'PATH': 'where programs are', 'PYTEST_CURRENT_TEST': 'says that this is a test',
    'NOTICE_BIN': 'who shows a notice', 'NOTICES_HOME': 'where the notices keep theirs',
    'XDG_RUNTIME_DIR': 'where the numbers of the plain notices are; a rehearsal keeps them in its own folder and reaches no desktop',
    'CLAUDE_TOOLKIT_OVERRIDE': 'where a setting is written, not read', 'RESUME_APPROVAL_NOW': 'a clock',
    'TOOLKIT_MACHINE_RAM_GIB': 'the size of the machine', 'TOOLKIT_MACHINE_THREADS': 'the size of the machine',
}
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

    def test_any_store_of_another_place(self):
        sys.path.insert(0, LIB)
        self.addCleanup(sys.path.remove, LIB)
        import switch_event
        for name, usual, _ in switch_event.STORES:
            with self.subTest(name):
                r = self.look('switch.save(switch.STATE, {})', **{name: os.path.join(self.tmp, 'trial')})
                self.assertEqual(0, r.returncode, r.stderr)      # a watchdog goes on
                self.untouched(r, name)
                r = self.look('print(switch_event.refusal())', **{name: os.path.join(self.home, usual)})
                self.assertEqual(('\n', ''), (r.stdout, r.stderr), 'its usual place, by its name')

    def test_every_variable_that_says_where_data_is_has_been_thought_of(self):
        """The names come from the code: of account-switch and of each library it loads."""
        sys.path.insert(0, LIB)
        self.addCleanup(sys.path.remove, LIB)
        import switch_event
        with open(SCRIPT, encoding='utf-8') as fh:
            script = fh.read()
        loaded = {m for found in re.findall(r'^\s*(?:import|from) (\w+)', script, re.M) for m in [os.path.join(LIB, found + '.py')]
                  if os.path.isfile(m)}
        self.assertIn(os.path.join(LIB, 'resume_cost.py'), loaded)
        read = {}
        for path in [SCRIPT, *loaded]:
            with open(path, encoding='utf-8') as fh:
                for name in re.findall(r"""environ(?:\.(?:get|pop|setdefault)\(|\[)\s*['"](\w+)|getenv\(\s*['"](\w+)""", fh.read()):
                    read.setdefault(''.join(name), os.path.basename(path))
        known = {name for name, _, _ in switch_event.STORES}
        self.assertEqual({}, {name: where for name, where in read.items() if name not in known and name not in NOT_DATA})
        self.assertEqual(set(), known - set(read), 'nobody reads it any more')
        self.assertEqual(set(), known & set(NOT_DATA))

    def test_the_usual_place_of_each_store_is_the_one_the_program_uses(self):
        sys.path.insert(0, LIB)
        self.addCleanup(sys.path.remove, LIB)
        import switch_event
        names = {'PROJECTS': 'ACCOUNT_SWITCH_PROJECTS', 'APP_SESSIONS': 'ACCOUNT_SWITCH_APP_SESSIONS', 'APP_LOG': 'ACCOUNT_SWITCH_APP_LOG',
                 'APP_CONFIG': 'ACCOUNT_SWITCH_APP_CONFIG', 'APP_STORAGE': 'ACCOUNT_SWITCH_APP_STORAGE',
                 'CLI_CREDENTIALS': 'ACCOUNT_SWITCH_CLI_CREDENTIALS', 'TASK_FILE': 'ACCOUNT_SWITCH_TASK_FILE',
                 'REVIVE_TASK_FILE': 'ACCOUNT_SWITCH_REVIVE_TASK_FILE', 'FALLBACK_SCRIPT': 'ACCOUNT_SWITCH_FALLBACK_SCRIPT',
                 'HEAVY_JOB': 'ACCOUNT_SWITCH_HEAVY_JOB'}
        r = self.look('import json; print(json.dumps({n: getattr(switch, n) for n in %r}))' % sorted(names))
        usual = {name: os.path.join(self.home, where) for name, where, _ in switch_event.STORES}
        self.assertEqual({n: usual[names[n]] for n in names}, json.loads(r.stdout), r.stderr)

    def test_another_home_that_names_the_folder_of_the_machine(self):
        r = self.look(home=os.path.join(self.tmp, 'other'), ACCOUNT_SWITCH_STATE=self.state)
        self.untouched(r, 'its home is not the one of this user')

    def test_another_home_that_links_to_the_folder_of_the_machine(self):
        for n, linked in enumerate(('.claude', '.claude/state', '.claude/state/account-switch')):
            with self.subTest(linked):
                other = os.path.join(self.tmp, f'other{n}')
                os.makedirs(os.path.dirname(os.path.join(other, linked)))
                os.symlink(os.path.join(self.home, linked), os.path.join(other, linked))
                self.untouched(self.look(home=other), 'its home is not the one of this user')
                with_locks = self.look(home=other, SUPERVISOR_LOCK_HOME=os.path.join(other, '.claude', 'supervisor'))
                self.assertEqual(self.before, self.everything(), with_locks.stderr)

    def test_the_same_home_by_another_name_is_still_the_machine(self):
        other = os.path.join(self.tmp, 'by-another-name')
        os.symlink(self.home, other)
        r = self.look(home=other, SUPERVISOR_LOCK_HOME=os.path.join(other, '.claude', 'supervisor'))
        self.assertEqual((0, ''), (r.returncode, r.stderr))
        self.assertNotEqual(self.before, self.everything())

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

    def test_status_reads_and_says_that_it_is_a_rehearsal(self):
        with open(self.event, 'w') as fh:
            json.dump({'id': '1', 'at': time.time() - 60, 'not_before': time.time() + 3600, 'limit_what': 'five_hour', 'from': ['a', 'o'],
                       'to': ['b', 'o'], 'woken': [], 'sessions': [
                           {'sessionId': 'local_x', 'cliSessionId': 'cli_x', 'title': 'Its title', 'kind': 'soft'}]}, fh)
        self.before = self.everything()
        status = "switch.usage = lambda *a, **k: print('ASKED'); print('ends', switch.cmd_status(None))"
        r = self.look(status, SUPERVISOR_LOCK_HOME=os.path.join(self.tmp, 'trial'))
        self.assertEqual((0, '', self.before), (r.returncode, r.stderr, self.everything()))
        for said in ('Ensayo', 'SUPERVISOR_LOCK_HOME', 'Último cambio', 'Its title', 'sin comprobar', 'ends 0'):
            self.assertIn(said, r.stdout)
        self.assertNotIn('ASKED', r.stdout)
        self.assertNotIn('Ensayo', self.look(status).stdout, 'the machine')

    def test_the_command_says_it_without_a_trace(self):
        clean = {k: v for k, v in os.environ.items() if not k.startswith(OWN)}
        r = subprocess.run([sys.executable, SCRIPT, 'release', '--session', 'x'], capture_output=True, text=True, timeout=60,
                           env={**clean, 'HOME': self.home, 'SUPERVISOR_LOCK_HOME': os.path.join(self.tmp, 'trial')})
        self.assertEqual(1, r.returncode)
        self.assertNotIn('Traceback', r.stderr)
        self.untouched(r, 'SUPERVISOR_LOCK_HOME')


class ATestRun(Machine):
    CHILD = 'import switch_event; print(switch_event._child_of_tests())'

    def test_the_real_home_and_no_variable(self):
        """This process is a unittest run: what it starts is seen as part of it, with no help."""
        self.untouched(self.look(tests='real'), 'it runs inside a test')

    def test_a_part_of_the_suite_as_the_runner_starts_it(self):
        """The suite in parts runs the modules by name inside a script. It is detached here, so that this run is not above it."""
        part = os.path.join(self.tmp, 'part')
        os.makedirs(part)
        said = os.path.join(self.tmp, 'said')
        with open(os.path.join(part, 'test_child.py'), 'w') as fh:
            fh.write('import subprocess, sys, unittest\n\n\nclass Child(unittest.TestCase):\n    def test_it(self):\n'
                     f"        out = subprocess.run([sys.executable, '-c', {self.CHILD!r}], capture_output=True, text=True).stdout\n"
                     f"        open({said + '.tmp'!r}, 'w').write(out)\n")
        runner = [sys.executable, os.path.join(ROOT, 'scripts', 'cloud', 'suite_shards.py'), 'shard', '--record',
                  os.path.join(self.tmp, 'record.json'), 'part.test_child']
        done = f'{shlex.join(runner)}; mv {shlex.quote(said)}.tmp {shlex.quote(said)}'
        clean = {k: v for k, v in os.environ.items() if not k.startswith(OWN)}
        subprocess.run(['setsid', '--fork', 'sh', '-c', done], env={**clean, 'PYTHONPATH': os.pathsep.join([self.tmp, ROOT, LIB])},
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, check=True)
        end = time.monotonic() + 60
        while not os.path.exists(said) and time.monotonic() < end:
            time.sleep(0.05)
        with open(said) as fh:
            self.assertEqual('True\n', fh.read())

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
                             (('python3', 'run.py', 'shard', '--record', '/tmp/r.json', 'some.package.test_x'), True),
                             (('python3', 'account-switch', 'on-switch', '--event', 'test_x'), False),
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
