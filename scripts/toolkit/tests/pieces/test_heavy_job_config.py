"""The configuration of change app-survives-memory-pressure is neutral: the shipped `heavy-job` and `app-relaunch`
pieces carry every new key at its default, the scripts read those defaults back unchanged, and a wrong value keeps its
default with one stderr line (design D12).

Each check runs the script's own readers in a fresh interpreter with a throwaway config directory and HOME.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT

SHIPPED = REPO_ROOT / 'global/config'
HEAVY_JOB = str(REPO_ROOT / 'global/scripts/heavy-job')
APP_RELAUNCH = str(REPO_ROOT / 'global/scripts/app-relaunch')

NEUTRAL = {
    'app_process_names': ['claude-desktop'],
    'session_process_names': ['claude'],
    'session_scopes': False,
    'session_memory_high': None,
    'oom_avoid_mode': 'jobs',
    'wake_budget': {'enabled': False, 'per_window': 2, 'window_min': 2, 'need_pct': 3, 'warmup_s': 120,
                    'grant_valid_min': 10, 'cooldown_min': 30, 'cooldown_per_window': 1},
    'stack_admission': False,
    'stack_need_pct': 10,
}

READ = '''
import importlib.machinery, importlib.util, json, sys
loader = importlib.machinery.SourceFileLoader('hj_config_under_test', sys.argv[1])
module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(module)
print(json.dumps({'session': module.session_settings(), 'wake': module.wake_settings(),
                  'stack': module.stack_need_pct(), 'app_names': module.app_process_names()}))
'''


class ConfigCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='hjconfig-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.config = os.path.join(self.tmp, 'config')
        os.makedirs(self.config)
        self.env = dict(os.environ, HOME=os.path.join(self.tmp, 'home'), CLAUDE_TOOLKIT_CONFIG_DIR=self.config,
                        HEAVY_JOB_DIR=os.path.join(self.tmp, 'state'), HEAVY_JOB_SCAN='0')

    def piece(self, values):
        with open(os.path.join(self.config, 'heavy-job.json'), 'w') as handle:
            json.dump(values, handle)

    def read(self):
        out = subprocess.run([sys.executable, '-c', READ, HEAVY_JOB], env=self.env, capture_output=True, text=True,
                             timeout=60, cwd=self.tmp)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout), out.stderr


class ShippedDefaultsTest(ConfigCase):
    def test_the_shipped_heavy_job_piece_carries_every_new_key_at_its_neutral_value(self):
        shipped = json.loads((SHIPPED / 'heavy-job.json').read_text())
        for key, value in NEUTRAL.items():
            self.assertIn(key, shipped)
            self.assertEqual(shipped[key], value, key)

    def test_the_scripts_read_the_shipped_piece_as_the_defaults_they_have_without_one(self):
        with_nothing, err_nothing = self.read()
        shutil.copy(SHIPPED / 'heavy-job.json', os.path.join(self.config, 'heavy-job.json'))
        with_shipped, err_shipped = self.read()
        self.assertEqual(with_shipped, with_nothing)
        self.assertEqual((err_nothing, err_shipped), ('', ''))
        self.assertEqual(with_shipped['session'], {'session_scopes': False, 'session_process_names': ['claude'],
                                                   'session_memory_high': None, 'oom_avoid_mode': 'jobs'})
        self.assertFalse(with_shipped['wake']['enabled'])
        self.assertIsNone(with_shipped['stack'])            # stack_admission is off: no wait for a container start
        self.assertEqual(with_shipped['app_names'], ['claude-desktop'])

    def test_the_shipped_app_relaunch_piece_matches_the_defaults_of_the_script(self):
        code = ('import importlib.machinery, importlib.util, json, sys\n'
                'loader = importlib.machinery.SourceFileLoader("ar_config_under_test", sys.argv[1])\n'
                'module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))\n'
                'loader.exec_module(module)\nprint(json.dumps(module.DEFAULTS))\n')
        out = subprocess.run([sys.executable, '-c', code, APP_RELAUNCH], env=self.env, capture_output=True, text=True,
                             timeout=60, cwd=self.tmp)
        self.assertEqual(out.returncode, 0, out.stderr)
        defaults = json.loads(out.stdout)
        shipped = json.loads((SHIPPED / 'app-relaunch.json').read_text())
        self.assertEqual(shipped, defaults)
        self.assertIs(shipped['enabled'], False)
        for key in ('notify_oomd_title', 'notify_oomd_text'):
            self.assertTrue(shipped[key].strip(), key)


class ValidationTest(ConfigCase):
    def test_valid_values_are_taken(self):
        self.piece({'session_scopes': True, 'session_process_names': ['claude', 'node'], 'session_memory_high': '25%',
                    'oom_avoid_mode': 'app'})
        got, err = self.read()
        self.assertEqual(got['session'], {'session_scopes': True, 'session_process_names': ['claude', 'node'],
                                          'session_memory_high': '25%', 'oom_avoid_mode': 'app'})
        self.assertEqual(err, '')

    def test_a_wrong_value_keeps_its_default_and_says_so_once(self):
        self.piece({'session_scopes': 'yes', 'session_process_names': [], 'session_memory_high': 'a lot',
                    'oom_avoid_mode': 'always'})
        got, err = self.read()
        self.assertEqual(got['session'], {'session_scopes': False, 'session_process_names': ['claude'],
                                          'session_memory_high': None, 'oom_avoid_mode': 'jobs'})
        for key in ('session_scopes', 'session_process_names', 'session_memory_high', 'oom_avoid_mode'):
            self.assertEqual(err.count(f'heavy-job.{key}='), 1, err)

    def test_a_wrong_value_in_the_other_new_keys_keeps_its_default_too(self):
        self.piece({'wake_budget': {'enabled': 'on', 'per_window': 0, 'need_pct': 500}, 'stack_admission': True,
                    'stack_need_pct': 'x', 'app_process_names': []})
        got, err = self.read()
        self.assertFalse(got['wake']['enabled'])
        self.assertEqual((got['wake']['per_window'], got['wake']['need_pct']), (2, 3))
        self.assertEqual(got['stack'], 10.0)
        self.assertEqual(got['app_names'], ['claude-desktop'])
        for key in ('wake_budget.enabled', 'wake_budget.per_window', 'wake_budget.need_pct', 'stack_need_pct'):
            self.assertIn(key, err)

    def test_a_piece_that_is_not_an_object_changes_nothing(self):
        with open(os.path.join(self.config, 'heavy-job.json'), 'w') as handle:
            handle.write('[1, 2]')
        got, err = self.read()
        self.assertEqual(got['session']['oom_avoid_mode'], 'jobs')
        self.assertFalse(got['wake']['enabled'])


if __name__ == '__main__':
    unittest.main()
