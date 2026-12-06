"""Tests for `heavy-job oom-avoid` and its hooks in `run`, `hold` and `sample` (systemd-oomd preference of the app,
off by default, runtime only).

Everything is synthetic: `systemctl` and `systemd-run` are fake scripts that record their arguments, and the user's
service cgroup is a fake tree with an app scope and the desktop shell's service. The real `set-property` is never
called and no real unit is touched.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT

SCRIPT = str(REPO_ROOT / 'global/scripts/heavy-job')
APP = 'app-com.anthropic.Claude-4242.scope'
SHELL = '@'.join(('org.gnome.Shell', 'x11.service'))   # built here: the repo's privacy check reads `a@b.c` as an e-mail

FAKE_SYSTEMCTL = r'''#!/bin/sh
printf '%s\n' "$*" >> "$FAKE_SYSTEMCTL_LOG"
case "$*" in *" show "*) echo none ;; esac
exit 0
'''
FAKE_SYSTEMD_RUN = r'''#!/bin/sh
while [ $# -gt 0 ]; do a=$1; shift; [ "$a" = "--" ] && break; done
exec "$@"
'''


class OomCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='hjoom-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, 'user-service')
        for unit in (f'app.slice/{APP}', f'session.slice/{SHELL}', 'app.slice/other.service'):
            os.makedirs(os.path.join(self.root, unit))
        with open(os.path.join(self.root, 'memory.pressure'), 'w') as handle:
            handle.write('some avg10=0.50 avg60=0 avg300=0 total=1\n')
        self.config = os.path.join(self.tmp, 'config')
        self.runtime = os.path.join(self.tmp, 'runtime')
        os.makedirs(self.config)
        os.makedirs(self.runtime)
        self.log = os.path.join(self.tmp, 'systemctl.log')
        self.env = dict(os.environ, HOME=os.path.join(self.tmp, 'home'), CLAUDE_TOOLKIT_CONFIG_DIR=self.config,
                        HEAVY_JOB_DIR=os.path.join(self.tmp, 'state'), HEAVY_JOB_SLOTS='2', HEAVY_JOB_LIGHT_SLOTS='0',
                        HEAVY_JOB_SCAN='0', HEAVY_JOB_POLL='0.1', HEAVY_JOB_REAP_GRACE='1',
                        HEAVY_JOB_SCOPE_LAUNCHER='systemd', HEAVY_JOB_SYSTEMD_RUN=self.script('systemd-run', FAKE_SYSTEMD_RUN),
                        HEAVY_JOB_SYSTEMCTL=self.script('systemctl', FAKE_SYSTEMCTL), FAKE_SYSTEMCTL_LOG=self.log,
                        XDG_RUNTIME_DIR=self.runtime, HEAVY_JOB_CGROUP_ROOT=self.root,
                        HEAVY_JOB_USER_PRESSURE=os.path.join(self.root, 'memory.pressure'),
                        HEAVY_JOB_SAMPLES=os.path.join(self.tmp, 'samples.jsonl'),
                        HEAVY_JOB_PROC_ROOT=os.path.join(self.tmp, 'proc'),
                        PROJECT_PAUSE_BIN=os.path.join(self.tmp, 'none'), CLOUD_TESTS_BIN=os.path.join(self.tmp, 'none'),
                        HEAVY_JOB_INTERVENTIONS_LOG=os.path.join(self.tmp, 'i.log'))
        for key in ('HEAVY_JOB_ID', 'HEAVY_JOB_SLOT', 'HEAVY_JOB_OWNER', 'HEAVY_JOB_STATE'):
            self.env.pop(key, None)

    def script(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, 'w') as handle:
            handle.write(text)
        os.chmod(path, 0o755)
        return path

    def enable(self):
        with open(os.path.join(self.config, 'heavy-job.json'), 'w') as handle:
            json.dump({'oom_avoid': True}, handle)

    def hj(self, *args):
        return subprocess.run([sys.executable, SCRIPT, *args], env=self.env, capture_output=True, text=True,
                              timeout=60, cwd=self.tmp)

    def calls(self):
        try:
            with open(self.log) as handle:
                return [line.strip() for line in handle]
        except OSError:
            return []

    @staticmethod
    def sets(preference):
        return [f'--user set-property --runtime {unit} ManagedOOMPreference={preference}' for unit in (APP, SHELL)]


class OomAvoidTest(OomCase):
    def test_off_by_default_systemctl_is_never_called(self):
        out = self.hj('run', '--kind', 'tests', '--', 'true')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.hj('sample').returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_apply_while_the_job_runs_and_reset_when_none_is_left(self):
        self.enable()
        out = self.hj('run', '--kind', 'tests', '--', 'true')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.calls(), self.sets('avoid') + self.sets('none'))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'state', 'oom-avoid.json')))

    def test_another_job_alive_keeps_it_on(self):
        self.enable()
        os.makedirs(os.path.join(self.root, 'app.slice', 'heavy-job-otherjob.service'))
        out = self.hj('run', '--kind', 'tests', '--', 'true')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.calls(), self.sets('avoid'))
        self.assertTrue(os.path.exists(os.path.join(self.tmp, 'state', 'oom-avoid.json')))

    def test_an_unscoped_job_changes_nothing(self):
        self.enable()
        self.env['HEAVY_JOB_SCOPE_LAUNCHER'] = 'none'
        self.assertEqual(self.hj('run', '--', 'true').returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_hold_applies_and_the_next_sample_resets_once_no_job_is_left(self):
        self.enable()
        out = self.hj('hold', '--kind', 'emulator', '--', 'true')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.calls(), self.sets('avoid'))
        job = os.path.join(self.root, 'app.slice', 'heavy-job-run-still.scope')
        os.makedirs(job)
        self.assertEqual(self.hj('sample').returncode, 0)
        self.assertEqual(self.calls(), self.sets('avoid'), 'a job scope is still alive')
        os.rmdir(job)
        self.assertEqual(self.hj('sample').returncode, 0)
        self.assertEqual(self.calls(), self.sets('avoid') + self.sets('none'))


class OomCommandTest(OomCase):
    def test_status_lists_each_unit_with_its_preference_and_owner_check(self):
        out = self.hj('oom-avoid', 'status')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('oom_avoid desactivado (por defecto)', out.stdout)
        for unit in (APP, SHELL):
            self.assertIn(f'{unit}: ManagedOOMPreference=none', out.stdout)
        self.assertIn('mismo dueño que user@', out.stdout)
        self.assertNotIn('other.service', out.stdout)
        data = json.loads(self.hj('oom-avoid', 'status', '--json').stdout)
        self.assertEqual([row['unit'] for row in data['units']], [APP, SHELL])
        self.assertFalse(data['enabled'])
        self.assertTrue(all(c.startswith('--user show -p ManagedOOMPreference') for c in self.calls()))

    def test_dry_run_prints_the_lines_and_calls_nothing(self):
        out = self.hj('oom-avoid', 'apply', '--dry-run')
        self.assertEqual(out.returncode, 0, out.stderr)
        for line in self.sets('avoid'):
            self.assertIn(line, out.stdout)
        self.assertEqual(self.calls(), [])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'state', 'oom-avoid.json')))

    def test_apply_and_reset_by_hand(self):
        self.assertEqual(self.hj('oom-avoid', 'apply').returncode, 0)
        self.assertEqual(self.hj('oom-avoid', 'reset').returncode, 0)
        self.assertEqual(self.calls(), self.sets('avoid') + self.sets('none'))

    def test_a_failing_systemctl_is_reported(self):
        self.env['HEAVY_JOB_SYSTEMCTL'] = self.script('systemctl', '#!/bin/sh\necho "Failed: fake" >&2\nexit 1\n')
        out = self.hj('oom-avoid', 'apply')
        self.assertEqual(out.returncode, 1)
        self.assertIn('falló: Failed: fake', out.stderr)


if __name__ == '__main__':
    unittest.main()
