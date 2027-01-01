"""The settings of the task watchdog: the stated defaults, what a wrong value does, and the project's own wait bound.

Everything runs in a temporary HOME, config folder and approval state, with a throwaway repository."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT

LIB = str(REPO_ROOT / 'global/scripts/lib')
OVERRIDE = str(REPO_ROOT / 'global/scripts/project-override')
SUPERVISION_DEFAULTS = {'waits_poll_s': 60, 'wait_unbounded_after_min': 20, 'wait_max_bound_min': 120,
                        'wait_max_canonical_bound_min': 480, 'wait_stale_output_min': 10, 'deadwait_reannounce_min': 30, 'waits_stop_blocks_max': 2,
                        'developer_wait_paths': ['$XDG_DOWNLOAD_DIR', '$XDG_DESKTOP_DIR'], 'wait_gate_enabled': True,
                        'queued_exit_after_min': 60, 'queued_exit_renew_min': 120, 'slot_streak_decision_min': 120,
                        'slot_decision_renew_min': 120, 'streak_gap_s': 120, 'task_review_min': 15,
                        'task_recheck_min': 5, 'task_review_grace_min': 10, 'task_hard_limit_min': 30,
                        'task_max_min': 120, 'service_max_min': 240, 'other_work_idle_min': 15, 'goal_memory_min': 1440,
                        'goal_tries_max': 3, 'limits_days_min': 7, 'limits_tasks_min': 1000}
HEAVY_DEFAULTS = {'vitals_min_cpu_pct': 5, 'vitals_output_stale_s': 600,
                  'yield': {'enabled': False, 'streak_max_min': 180, 'grace_min': 20}}


class ConfigBase(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='watchdog-config-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home, self.config, self.repo = (os.path.join(self.tmp, n) for n in ('home', 'config', 'demo'))
        for path in (self.home, self.config, self.repo):
            os.makedirs(path)
        subprocess.run(['git', 'init', '-q', self.repo], check=True)
        self.env = dict(os.environ, HOME=self.home, CLAUDE_TOOLKIT_CONFIG_DIR=self.config,
                        CLAUDE_PROJECT_OVERRIDE_STATE=os.path.join(self.tmp, 'approvals'))

    def piece(self, name, values):
        with open(os.path.join(self.config, f'{name}.json'), 'w') as handle:
            json.dump(values, handle)

    def settings(self, code):
        prog = f'import json, sys\nsys.path.insert(0, {LIB!r})\nfrom supervisor import settings\n{code}\n'
        out = subprocess.run([sys.executable, '-c', prog], capture_output=True, text=True, env=self.env, timeout=60,
                             cwd=self.repo)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout), out.stderr


class SupervisionDefaultsTest(ConfigBase):
    def test_defaults(self):
        got, err = self.settings('print(json.dumps({k: settings.watchdog_value(k) for k in settings.WATCHDOG_DEFAULTS}))')
        self.assertEqual({k: got[k] for k in SUPERVISION_DEFAULTS}, SUPERVISION_DEFAULTS)
        self.assertEqual(err, '')

    def test_the_shipped_config_says_the_same(self):
        with open(REPO_ROOT / 'global/config/supervision.json') as handle:
            shipped = json.load(handle)
        for key, value in SUPERVISION_DEFAULTS.items():
            self.assertEqual(shipped.get(key), value, key)
        with open(REPO_ROOT / 'global/config/heavy-job.json') as handle:
            heavy = json.load(handle)
        for key, value in HEAVY_DEFAULTS.items():
            self.assertEqual(heavy.get(key), value, key)

    def test_a_wrong_value_falls_back_with_one_line_each(self):
        self.piece('supervision', {'queued_exit_after_min': 'soon', 'queued_exit_renew_min': 1.5, 'streak_gap_s': -1,
                                   'slot_streak_decision_min': 0, 'slot_decision_renew_min': True, 'waits_poll_s': 90})
        got, err = self.settings('print(json.dumps([settings.QUEUED_EXIT_AFTER_MIN, settings.QUEUED_EXIT_RENEW_MIN, '
                                 'settings.STREAK_GAP_S, settings.SLOT_STREAK_DECISION_MIN, '
                                 'settings.SLOT_DECISION_RENEW_MIN, settings.WAITS_POLL_S]))')
        self.assertEqual(got, [60, 120, 120, 120, 120, 90])
        for key in ('queued_exit_after_min', 'queued_exit_renew_min', 'streak_gap_s', 'slot_streak_decision_min',
                    'slot_decision_renew_min'):
            self.assertEqual(err.count(f'supervision.{key}='), 1, err)
        self.assertNotIn('waits_poll_s', err)


class ProjectBoundTest(ConfigBase):
    def declare(self, value):
        folder = os.path.join(self.repo, '.claude', 'toolkit-override')
        os.makedirs(folder, exist_ok=True)
        self.override = os.path.join(folder, 'supervision.json')
        with open(self.override, 'w') as handle:
            json.dump({'wait_max_bound_min': value}, handle)

    def approve(self):
        out = subprocess.run([sys.executable, OVERRIDE, 'approve', '--project', self.repo, '--note', 'test'],
                             env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        return out

    def bound(self):
        return self.settings(f'print(json.dumps(settings.max_bound_min({self.repo!r})))')[0]

    def test_nothing_declared_uses_the_machines_value(self):
        self.assertEqual(self.bound(), 120)

    def test_an_unapproved_project_bound_does_not_count(self):
        self.declare(600)
        self.assertEqual(self.bound(), 120)

    def test_an_approved_one_counts_until_the_file_changes(self):
        self.declare(600)
        self.approve()
        self.assertEqual(self.bound(), 600)
        self.declare(900)
        self.assertEqual(self.bound(), 120)

    def test_a_wrong_shape_is_refused_at_approval_and_says_what_is_wrong(self):
        self.declare('long')
        out = subprocess.run([sys.executable, OVERRIDE, 'approve', '--project', self.repo, '--note', 'test'],
                             env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 1)
        self.assertIn("'wait_max_bound_min' must be a whole number", out.stdout + out.stderr)
        self.assertEqual(self.bound(), 120)

    def canonical(self):
        return self.settings(f'print(json.dumps(settings.max_canonical_bound_min({self.repo!r})))')[0]

    def declare_canonical(self, value):
        self.declare(120)               # creates the override folder; the file is then rewritten with `value`
        with open(self.override, 'w') as handle:
            json.dump(value, handle)

    def test_a_canonical_wait_has_its_own_longer_bound(self):
        self.assertEqual(self.canonical(), 480)

    def test_a_project_bound_never_shortens_the_canonical_one_and_can_lengthen_it(self):
        self.declare(600)
        self.approve()
        self.assertEqual(self.bound(), 600)
        self.assertEqual(self.canonical(), 600)

    def test_an_unapproved_canonical_bound_does_not_count_and_an_approved_one_does(self):
        self.declare_canonical({'wait_max_canonical_bound_min': 900})
        self.assertEqual(self.canonical(), 480)
        self.approve()
        self.assertEqual(self.canonical(), 900)

    def test_a_wrong_canonical_value_falls_back_with_one_stderr_line(self):
        self.piece('supervision', {'wait_max_canonical_bound_min': 'long'})
        out, err = self.settings('print(json.dumps(settings.WAIT_MAX_CANONICAL_BOUND_MIN))')
        self.assertEqual(out, 480)
        self.assertIn('wait_max_canonical_bound_min', err)

    def test_the_key_is_listed_as_a_grant(self):
        out = subprocess.run([sys.executable, OVERRIDE, 'keys'], env=self.env, capture_output=True, text=True, timeout=30)
        line = next(l for l in out.stdout.splitlines() if 'wait_max_bound_min' in l)
        self.assertIn('[grant]', line)


class HeavyJobSettingsTest(ConfigBase):
    def setUp(self):
        super().setUp()
        with mock.patch.dict(os.environ, self.env):
            loader = importlib.machinery.SourceFileLoader('heavy_job_config', str(REPO_ROOT / 'global/scripts/heavy-job'))
            spec = importlib.util.spec_from_loader(loader.name, loader)
            self.hj = importlib.util.module_from_spec(spec)
            loader.exec_module(self.hj)

    def read(self, key):
        with mock.patch.dict(os.environ, self.env):
            return self.hj.watch_setting(key)

    def test_defaults(self):
        for key, value in HEAVY_DEFAULTS.items():
            self.assertEqual(self.read(key), value, key)

    def test_wrong_values_fall_back(self):
        self.piece('heavy-job', {'vitals_min_cpu_pct': 'high', 'vitals_output_stale_s': 0,
                                 'yield': {'enabled': 'yes', 'streak_max_min': -5, 'grace_min': 30}})
        with mock.patch('sys.stderr') as err:
            self.assertEqual(self.read('vitals_min_cpu_pct'), 5)
            self.assertEqual(self.read('vitals_output_stale_s'), 600)
            self.assertEqual(self.read('yield'), {'enabled': False, 'streak_max_min': 180, 'grace_min': 30})
        text = ''.join(call.args[0] for call in err.write.call_args_list if call.args)
        for name in ('vitals_min_cpu_pct', 'vitals_output_stale_s', 'yield.enabled', 'yield.streak_max_min'):
            self.assertIn(f'heavy-job.{name}=', text)

    def test_a_yield_that_is_not_an_object_falls_back(self):
        self.piece('heavy-job', {'yield': True})
        self.assertEqual(self.read('yield'), HEAVY_DEFAULTS['yield'])


if __name__ == '__main__':
    unittest.main()
