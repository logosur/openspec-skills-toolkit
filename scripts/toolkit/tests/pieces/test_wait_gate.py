"""Tests for global/hooks/wait-gate (PreToolUse gate for background waits).

The hook runs as a subprocess with the JSON on stdin, a temporary HOME, its own state dir and a temporary config
folder, so nothing of the machine is read or written.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT

HOOK = str(REPO_ROOT / 'global/hooks/wait-gate')
JOB = '20990101-000000-abcdef'
RUN = '20990101-000000-abcd'
UNTIL = 'until grep -q "Ready" dev.log; do sleep 1; done'


class GateBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='wait-gate-test-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = os.path.join(self.tmp, 'state')
        self.config = os.path.join(self.tmp, 'config')
        self.downloads = os.path.join(self.tmp, 'downloads')
        os.makedirs(self.config)
        os.makedirs(self.downloads)
        self.extra = {}

    def set_config(self, **values):
        with open(os.path.join(self.config, 'supervision.json'), 'w') as handle:
            json.dump(values, handle)

    def run_hook(self, stdin, **env):
        full = dict(os.environ, HOME=self.tmp, WAIT_GATE_STATE=self.state, CLAUDE_TOOLKIT_CONFIG_DIR=self.config,
                    XDG_DOWNLOAD_DIR=self.downloads, XDG_DESKTOP_DIR=os.path.join(self.tmp, 'desktop'))
        full.update(self.extra)
        full.update(env)
        if not isinstance(stdin, str):
            stdin = json.dumps(stdin)
        r = subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True, text=True, env=full, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        return r

    def background(self, command, **extra):
        payload = {'tool_name': 'Bash', 'tool_input': {'command': command, 'run_in_background': True},
                   'session_id': 'sess-1', 'cwd': self.tmp}
        payload.update(extra)
        return self.run_hook(payload)

    def log(self, name):
        try:
            with open(os.path.join(self.state, name)) as handle:
                return handle.read()
        except OSError:
            return ''

    def assert_allowed(self, result):
        self.assertEqual(result.stdout, '')

    def assert_denied(self, result):
        data = json.loads(result.stdout)['hookSpecificOutput']
        self.assertEqual(data['hookEventName'], 'PreToolUse')
        self.assertEqual(data['permissionDecision'], 'deny')
        return data['permissionDecisionReason']


class BoundTest(GateBase):
    def test_the_harness_usual_until_loop(self):
        reason = self.assert_denied(self.background(UNTIL))
        self.assertIn('timeout', reason)
        self.assertIn('dev.log', reason)

    def test_the_same_loop_with_a_bound(self):
        self.assert_allowed(self.background("timeout 1800 bash -c 'until grep -q \"Ready\" dev.log; do sleep 1; done'"))

    def test_foreground(self):
        self.assert_allowed(self.run_hook({'tool_name': 'Bash', 'tool_input': {'command': UNTIL}, 'cwd': self.tmp}))
        self.assert_allowed(self.run_hook({'tool_name': 'Bash', 'tool_input': {'command': UNTIL,
                                                                               'run_in_background': False}}))

    def test_the_monitor_tool_is_not_judged(self):
        self.assert_allowed(self.run_hook({'tool_name': 'Monitor', 'tool_input': {'command': UNTIL}}))

    def test_the_terminal_tool_is_judged_without_the_flag(self):
        reason = self.assert_denied(self.run_hook(
            {'tool_name': 'mcp__terminal__run_in_terminal', 'tool_input': {'command': UNTIL}, 'cwd': self.tmp}))
        self.assertIn('timeout', reason)

    def test_a_canonical_wait_without_a_timeout(self):
        reason = self.assert_denied(self.background(f'heavy-job wait {JOB}'))
        self.assertIn('--timeout', reason)

    def test_a_canonical_wait_with_a_timeout(self):
        self.assert_allowed(self.background(f'heavy-job wait {JOB} --timeout 3600'))

    def test_an_eight_hour_bound(self):
        self.set_config(wait_max_bound_min=120)
        reason = self.assert_denied(self.background(f'cloud-tests wait {RUN} --timeout 28800'))
        self.assertIn('--timeout', reason)
        self.assert_allowed(self.background(f'cloud-tests wait {RUN} --timeout 7200'))

    def test_the_watcher_is_exempt(self):
        self.assert_allowed(self.background('~/.claude/scripts/supervisor-lock wait --owner local_x --timeout 21600'))

    def test_a_command_that_is_not_a_wait_passes(self):
        self.assert_allowed(self.background('npm run dev'))
        self.assert_allowed(self.background('sleep 5 && echo done'))

    def test_a_loop_next_to_a_dev_server_is_still_bounded(self):
        # B1: the dev server in the background is fine, the loop after it is a wait like any other
        reason = self.assert_denied(self.background('npm run dev & until curl -s localhost:1 >/dev/null; do sleep 1; done'))
        self.assertIn('timeout', reason)
        self.assert_allowed(self.background('npm run dev &'))


class StagesTest(GateBase):
    """B1 of the review: each stage that waits is judged by itself, whatever surrounds it."""

    def test_the_command_name_is_normalised(self):
        for cmd in (f'~/.claude/scripts/heavy-job wait {JOB}', f'/usr/local/bin/heavy-job wait {JOB}',
                    f'env FOO=1 heavy-job wait {JOB}', f'nice -n 10 heavy-job wait {JOB}', f'exec heavy-job wait {JOB}',
                    f'command heavy-job wait {JOB}'):
            with self.subTest(cmd=cmd):
                self.assertIn('--timeout', self.assert_denied(self.background(cmd)))

    def test_filters_and_reports_are_not_other_work(self):
        for cmd in (f'heavy-job wait {JOB} 2>&1 | tail -40', UNTIL + '; tail -5 dev.log', 'tail -f x.log | grep ERR',
                    f'cloud-tests wait {RUN} --timeout 28800 | tee out.txt | tail -5 ; echo fin', 'cd /w && ' + UNTIL + ' && date'):
            with self.subTest(cmd=cmd):
                self.assert_denied(self.background(cmd))

    def test_work_before_a_wait_does_not_hide_it(self):
        self.assert_denied(self.background('make build; ' + UNTIL))
        self.assert_denied(self.background('make build && ' + UNTIL))

    def test_a_loop_that_works_is_denied_too(self):
        self.assert_denied(self.background('while true; do ./snap.sh >> log; sleep 300; done'))

    def test_bounded_forms_still_pass(self):
        for cmd in (f'~/.claude/scripts/heavy-job wait {JOB} --timeout 600 2>&1 | tail -40',
                    f'heavy-job run --detach --kind test -- make test', 'npm run dev > dev.log 2>&1 &',
                    "timeout 600 bash -c 'tail -f x.log' | grep ERR", 'make build; sleep 30; tail -5 dev.log'):
            with self.subTest(cmd=cmd):
                self.assert_allowed(self.background(cmd))


class RefusedAtLaunchTest(GateBase):
    def test_self_matching_pgrep(self):
        reason = self.assert_denied(self.background("timeout 600 bash -c 'while pgrep -f \"make smoke\"; do sleep 5; done'"))
        self.assertIn('kill -0', reason)

    def test_a_pgrep_that_cannot_match_itself_passes(self):
        self.assert_allowed(self.background("timeout 600 bash -c 'while pgrep -f \"[m]ake smoke\"; do sleep 5; done'"))

    def test_hand_made_poll_of_a_detached_job(self):
        command = ("timeout 600 bash -c 'until [ -f ~/.local/state/heavy-job/detached/%s/exit.json ]; do sleep 30; done'"
                   % JOB)
        reason = self.assert_denied(self.background(command))
        self.assertIn(f'heavy-job wait {JOB} --timeout', reason)

    def test_hand_made_poll_of_a_cloud_run(self):
        command = "timeout 600 bash -c 'until grep -q done runs/%s.json; do sleep 30; done'" % RUN
        reason = self.assert_denied(self.background(command))
        self.assertIn(f'cloud-tests wait {RUN} --timeout', reason)

    def test_waiting_for_a_download(self):
        command = "timeout 600 bash -c 'until [ -f %s/report.pdf ]; do sleep 5; done'" % self.downloads
        reason = self.assert_denied(self.background(command))
        self.assertIn('ask-queue add', reason)

    def test_waiting_for_a_file_of_the_project_passes(self):
        self.assert_allowed(self.background("timeout 600 bash -c 'until [ -f %s/out.log ]; do sleep 5; done'" % self.tmp))

    def test_every_deny_is_logged(self):
        self.background(UNTIL, session_id='sess-77')
        line = self.log('decisions.log')
        self.assertIn('sess-77', line)
        self.assertIn('rule=unbounded', line)
        self.assertIn('until grep', line)
        self.background("timeout 600 bash -c 'until [ -f %s/x ]; do sleep 5; done'" % self.downloads, session_id='sess-78')
        self.assertIn('rule=developer', self.log('decisions.log'))


class FailOpenTest(GateBase):
    def test_unparseable_input(self):
        r = self.run_hook('{not json')
        self.assert_allowed(r)

    def test_input_of_another_shape(self):
        self.assert_allowed(self.run_hook([1, 2]))
        self.assert_allowed(self.run_hook({'tool_name': 'Bash', 'tool_input': 'x'}))
        self.assert_allowed(self.run_hook({'tool_name': 'Bash', 'tool_input': {'cmd': UNTIL, 'run_in_background': True}}))

    def test_turned_off(self):
        self.set_config(wait_gate_enabled=False)
        self.assert_allowed(self.background(UNTIL))
        self.assertEqual(self.log('decisions.log'), '')

    def test_a_corrupt_config_still_denies(self):
        with open(os.path.join(self.config, 'supervision.json'), 'w') as handle:
            handle.write('{not json')
        self.assert_denied(self.background(UNTIL))

    def test_a_wrong_value_falls_back_to_the_default(self):
        self.set_config(wait_max_bound_min='long')
        reason = self.assert_denied(self.background(f'heavy-job wait {JOB} --timeout 28800'))
        self.assertIn('2 h', reason.replace('2h', '2 h'))
        r = self.background(f'heavy-job wait {JOB} --timeout 7200')
        self.assert_allowed(r)
        self.assertIn('wait_max_bound_min', r.stderr)

    def test_a_broken_library_goes_ahead_and_is_logged(self):
        broken = os.path.join(self.tmp, 'brokenlib')
        os.makedirs(broken)
        with open(os.path.join(broken, '__init__.py'), 'w') as handle:
            handle.write('raise RuntimeError("boom")\n')
        self.extra = {'WAIT_GATE_LIB': broken}
        self.assert_allowed(self.background(UNTIL))
        self.assertIn('boom', self.log('errors.log'))

    def test_a_missing_library_goes_ahead(self):
        self.extra = {'WAIT_GATE_LIB': os.path.join(self.tmp, 'nowhere')}
        self.assert_allowed(self.background(UNTIL))
        self.assertTrue(self.log('errors.log'))

    def test_a_call_that_is_not_judged_never_loads_the_library(self):
        self.extra = {'WAIT_GATE_LIB': os.path.join(self.tmp, 'nowhere')}
        self.assert_allowed(self.run_hook({'tool_name': 'Bash', 'tool_input': {'command': UNTIL}}))
        self.assertEqual(self.log('errors.log'), '')


if __name__ == '__main__':
    unittest.main()
