"""The keys of the supervision hierarchy (change supervision-hierarchy, task 0.2): the machine's values and what one
project may say about them in its own override (H24, H38).

Synthetic only: temp HOME, a throwaway repository, the approval state and the machine config inside the temp folder.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT

LIB = str(REPO_ROOT / 'global/scripts/lib')
CLI = str(REPO_ROOT / 'global/scripts/project-override')
KEYS = ('hierarchy', 'root_executes', 'root_write_dirs', 'deploy_commands', 'progress_min', 'order_max_min',
        'round_min')
PROBE = '''
import json, sys
from supervisor import settings as s
cwd = sys.argv[1]
print(json.dumps({'hierarchy': s.hierarchy_on(cwd), 'root_executes': s.root_executes(cwd),
                  'root_write_dirs': s.root_write_dirs(cwd), 'deploy_commands': s.deploy_commands(cwd),
                  'feature': s.progress_min('feature', cwd), 'support': s.progress_min('support', cwd),
                  'answer': s.progress_min('answer', cwd), 'order_max_min': s.order_max_min(cwd),
                  'round_min': s.round_min(cwd)}))
'''


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='hierarchy-keys-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = os.path.join(self.tmp, 'home')
        self.config = os.path.join(self.tmp, 'config')
        self.repo = os.path.join(self.home, 'projects', 'demo')
        os.makedirs(self.repo)
        os.makedirs(self.config)
        self.env = {'HOME': self.home, 'PATH': os.environ['PATH'], 'PYTHONPATH': LIB,
                    'CLAUDE_TOOLKIT_CONFIG_DIR': self.config,
                    'CLAUDE_PROJECT_OVERRIDE_STATE': os.path.join(self.tmp, 'state'),
                    'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_SYSTEM': os.devnull,
                    'PYTHONDONTWRITEBYTECODE': '1'}
        subprocess.run(['git', 'init', '-q', self.repo], check=True, env=self.env, capture_output=True, timeout=30)

    def machine(self, values):
        with open(os.path.join(self.config, 'supervision.json'), 'w', encoding='utf-8') as handle:
            json.dump(values, handle)

    def project(self, values):
        folder = os.path.join(self.repo, '.claude', 'toolkit-override')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'supervision.json'), 'w', encoding='utf-8') as handle:
            json.dump(values, handle)

    def cli(self, *args):
        return subprocess.run([sys.executable, CLI, *args], cwd=self.repo, env=self.env, capture_output=True,
                              text=True, timeout=30)

    def approve(self):
        done = self.cli('approve', '--note', 'test order')
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def read(self):
        done = subprocess.run([sys.executable, '-c', PROBE, self.repo], cwd=self.repo, env=self.env,
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)


SHIPPED = {'hierarchy': True, 'root_executes': 'count', 'root_write_dirs': [], 'deploy_commands': [],
           'feature': 60, 'support': 30, 'answer': 30, 'order_max_min': 60, 'round_min': 30}


class Machine(Base):
    def test_the_shipped_values(self):
        self.assertEqual(self.read(), SHIPPED)

    def test_the_shipped_config_piece_says_the_same(self):
        with open(REPO_ROOT / 'global/config/supervision.json', encoding='utf-8') as handle:
            shipped = json.load(handle)
        self.assertEqual({k: shipped[k] for k in KEYS},
                         {'hierarchy': 'on', 'root_executes': 'count', 'root_write_dirs': [], 'deploy_commands': [],
                          'progress_min': {'feature': 60, 'support': 30}, 'order_max_min': 60, 'round_min': 30})

    def test_the_machine_sets_them(self):
        self.machine({'hierarchy': 'off', 'root_executes': 'deny', 'root_write_dirs': ['~/notes'],
                      'deploy_commands': ['make ship'], 'progress_min': {'support': 5}, 'order_max_min': 20,
                      'round_min': 10})
        self.assertEqual(self.read(), {'hierarchy': False, 'root_executes': 'deny',
                                       'root_write_dirs': [os.path.join(self.home, 'notes')],
                                       'deploy_commands': ['make ship'], 'feature': 60, 'support': 5, 'answer': 5,
                                       'order_max_min': 20, 'round_min': 10})

    def test_a_wrong_value_keeps_the_shipped_one(self):
        self.machine({'hierarchy': 'nope', 'root_executes': 'Deny', 'root_write_dirs': 'x', 'deploy_commands': [3],
                      'progress_min': {'feature': 0, 'support': True}, 'order_max_min': 0, 'round_min': 'soon'})
        self.assertEqual(self.read(), SHIPPED)


class Project(Base):
    def test_deny_restricts_and_needs_no_approval(self):
        self.project({'root_executes': 'deny', 'deploy_commands': ['./go.sh']})
        got = self.read()
        self.assertEqual((got['root_executes'], got['deploy_commands']), ('deny', ['./go.sh']))
        self.assertNotIn('NOT in force', self.cli('show').stdout)

    def test_the_commands_of_the_project_are_added_to_the_machines(self):
        self.machine({'deploy_commands': ['make ship']})
        self.project({'deploy_commands': ['./go.sh']})
        self.assertEqual(self.read()['deploy_commands'], ['make ship', './go.sh'])

    def test_count_where_the_machine_denies_needs_approval(self):
        self.machine({'root_executes': 'deny'})
        self.project({'root_executes': 'count'})
        self.assertEqual(self.read()['root_executes'], 'deny')
        self.assertIn('NOT in force', self.cli('show').stdout)
        self.approve()
        self.assertEqual(self.read()['root_executes'], 'count')
        self.assertNotIn('NOT in force', self.cli('show').stdout)

    def test_everything_that_relaxes_needs_approval(self):
        self.project({'hierarchy': 'off', 'root_write_dirs': ['/srv/notes'], 'progress_min': {'feature': 500},
                      'order_max_min': 500, 'round_min': 500})
        self.assertEqual(self.read(), SHIPPED)
        self.approve()
        self.assertEqual(self.read(), dict(SHIPPED, hierarchy=False, root_write_dirs=['/srv/notes'], feature=500,
                                           order_max_min=500, round_min=500))

    def test_a_value_outside_the_closed_set_counts_as_absent(self):
        self.project({'hierarchy': 'of', 'root_executes': 'never', 'progress_min': {'feature': -1}})
        checked = self.cli('check')
        self.assertEqual(checked.returncode, 1)
        for key in ('hierarchy', 'root_executes', 'progress_min'):
            self.assertIn(key, checked.stdout)
        self.assertEqual(self.read(), SHIPPED)

    def test_the_classes_are_listed(self):
        table = json.loads(self.cli('keys', '--json').stdout)['supervision']
        self.assertEqual({k: table[k]['class'] for k in KEYS},
                         {'hierarchy': 'grant', 'root_executes': 'restrict', 'root_write_dirs': 'grant',
                          'deploy_commands': 'restrict', 'progress_min': 'grant', 'order_max_min': 'grant',
                          'round_min': 'grant'})
        self.assertEqual(table['hierarchy']['shape'], 'text')


class ReloadTest(Base):
    """A watcher that is running hears of a change in any of the code it runs, also in a folder of its own."""

    def test_every_folder_of_the_code_is_looked_at(self):
        base = REPO_ROOT / 'global/scripts/lib/supervisor'
        folders = {path.parent.relative_to(base).as_posix() for path in base.rglob('*.py')}
        want = {'~/.claude/scripts/lib/supervisor/' + ('' if name == '.' else name + '/') + '*.py' for name in folders}
        probe = 'import json; from supervisor import settings as s; print(json.dumps(s.DEFAULTS))'
        coded = json.loads(subprocess.run([sys.executable, '-c', probe], capture_output=True, text=True, check=True, timeout=30,
                                          env={**os.environ, 'HOME': self.home, 'PYTHONPATH': LIB}).stdout)
        shipped = json.loads((REPO_ROOT / 'global/config/supervision.json').read_text(encoding='utf-8'))
        for key in ('reload_globs', 'script_reload_globs'):
            for where, lists in (('coded', coded), ('shipped', shipped)):
                with self.subTest(key=key, where=where):
                    self.assertEqual(want - set(lists[key]), set())

    def test_the_message_gate_looks_at_the_same_list(self):
        """One key read by the lock and by the gate: each one's default is the shipped value, whole and in its order."""
        shipped = json.loads((REPO_ROOT / 'global/config/supervision.json').read_text(encoding='utf-8'))
        lock = 'import json; from supervisor import settings as s; print(json.dumps(s.DEFAULTS))'
        gate = ('import importlib.machinery as m, json, sys; '
                "print(json.dumps(m.SourceFileLoader('gate', sys.argv[1]).load_module().CONFIG))")
        for where, code in (('lock', lock), ('gate', gate)):
            r = subprocess.run([sys.executable, '-W', 'ignore', '-c', code, str(REPO_ROOT / 'global/hooks/cross-project-message-gate')],
                               capture_output=True, text=True, check=True, timeout=30,
                               env={**os.environ, 'HOME': self.home, 'PYTHONPATH': LIB, 'PYTHONDONTWRITEBYTECODE': '1',
                                    'TOOLKIT_CONFIG_DIR': self.config})
            for key in ('reload_globs', 'text_reload_globs'):
                with self.subTest(where=where, key=key):
                    self.assertEqual(json.loads(r.stdout)[key], shipped[key])


if __name__ == '__main__':
    unittest.main()
