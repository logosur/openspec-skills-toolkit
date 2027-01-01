"""Tests for global/hooks/heavy-job-gate (PreToolUse(Bash) gate for the heavy-job semaphore).

The hook runs as a subprocess with the JSON on stdin and HEAVY_JOB_GATE_STATE pointing to a temp dir,
so the real ~/.claude/state/heavy-job-gate is never touched.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT

HOOK = str(REPO_ROOT / 'global/hooks/heavy-job-gate')
SCRIPT = str(REPO_ROOT / 'global/scripts/heavy-job')


class GateHelpers:
    def setUp(self):
        self.state = tempfile.mkdtemp(prefix='heavy-job-gate-test-')
        self.addCleanup(shutil.rmtree, self.state, True)

    def run_hook(self, stdin, extra_env=None):
        env = dict(os.environ, HOME=self.state, HEAVY_JOB_GATE_STATE=self.state, HEAVY_JOB_SCRIPT=SCRIPT,
                   CLAUDE_TOOLKIT_CONFIG_DIR=os.path.join(self.state, 'config'))
        env.update(extra_env or {})
        if not isinstance(stdin, str):
            stdin = json.dumps(stdin)
        return subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True, text=True, env=env, timeout=30)

    def bash(self, command, **extra):
        payload = {'tool_name': 'Bash', 'tool_input': {'command': command}, 'session_id': 'sess-1', 'cwd': '/tmp/proj'}
        payload.update(extra)
        return self.run_hook(payload)

    def read_log(self, name):
        try:
            with open(os.path.join(self.state, name)) as handle:
                return handle.read()
        except OSError:
            return ''

    def assert_allowed(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '')

    def assert_denied(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)['hookSpecificOutput']
        self.assertEqual(data['hookEventName'], 'PreToolUse')
        self.assertEqual(data['permissionDecision'], 'deny')
        self.assertIn('heavy-job run', data['permissionDecisionReason'])
        return data['permissionDecisionReason']

    def assert_app_build_denied(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)['hookSpecificOutput']
        self.assertEqual(data['permissionDecision'], 'deny')
        self.assertNotIn('heavy-job run --kind', data['permissionDecisionReason'])
        return data['permissionDecisionReason']


class GateTest(GateHelpers, unittest.TestCase):
    def test_heavy_command_denied(self):
        reason = self.assert_denied(self.bash('npm ci'))
        self.assertIn('--kind install', reason)
        self.assertIn('trabajos-pesados.md', reason)
        self.assertRegex(reason, r'los \d+ huecos del resto')   # an install does not wait for the test queue

    def test_suite_denied_with_the_shared_cpu_slots(self):
        reason = self.assert_denied(self.bash('cd x && make ci'))
        self.assertIn('--kind gate', reason)
        self.assertRegex(reason, r'compilar apps y correr tests de todos los proyectos comparten \d+ huecos')

    def test_a_static_analysis_is_denied_with_its_own_lane(self):
        reason = self.assert_denied(self.bash('docker compose exec -T api composer phpstan'))
        self.assertIn('--kind lint', reason)
        self.assertRegex(reason, r'El análisis estático no compila apps ni corre tests: usa los \d+ huecos del resto')
        for command in ('heavy-job run --kind lint -- composer phpstan', 'vendor/bin/phpstan analyse src/A.php', 'npx tsc -b'):
            with self.subTest(command=command):
                self.assert_allowed(self.bash(command))

    def test_ml_command_denied_with_kind_ml(self):
        for command in ('whisper talk.mp3 --model large-v3', 'cd x && python3 -m faster_whisper talk.mp3',
                        'torchrun --nproc_per_node 2 train.py'):
            with self.subTest(command=command):
                reason = self.assert_denied(self.bash(command))
                self.assertIn('--kind ml', reason)
        self.assertIn('kind=ml', self.read_log('decisions.log'))

    def test_wrapped_ml_command_allowed(self):
        self.assert_allowed(self.bash('~/.claude/scripts/heavy-job run --kind ml -- whisper talk.mp3'))

    def test_light_command_allowed(self):
        self.assert_allowed(self.bash('git status && npm run lint'))

    def test_grep_mentioning_npm_ci_allowed(self):
        self.assert_allowed(self.bash('grep -n "npm ci" Makefile'))

    def test_already_wrapped_allowed(self):
        self.assert_allowed(self.bash('~/.claude/scripts/heavy-job run --kind install -- npm ci'))

    def test_mentioning_heavy_job_is_not_a_bypass(self):
        for command in ('make -C /tmp/heavy-job-probe ci',
                        'echo heavy-job; npm ci',
                        '~/.claude/scripts/heavy-job run -- npm ci && npm test'):
            with self.subTest(command=command):
                self.assert_denied(self.bash(command))

    def test_real_semaphore_use_allowed(self):
        for command in ('~/.claude/scripts/heavy-job run --kind gate -- make ci',
                        'cd /x && ~/.claude/scripts/heavy-job run --kind install --label deps -- npm ci',
                        'bash -c "~/.claude/scripts/heavy-job run -- npm ci"',
                        'nohup ~/.claude/scripts/heavy-job hold --kind emulator -- emulator -avd test_avd '
                        '-no-window > /tmp/e.log 2>&1 &',
                        'heavy-job status',
                        'grep -n heavy-job README.md'):
            with self.subTest(command=command):
                self.assert_allowed(self.bash(command))

    def test_gradle_app_build_denied_as_a_cloud_build(self):
        reason = self.assert_app_build_denied(self.bash('cd android && ./gradlew :app:assembleRelease'))
        self.assertIn('kind=app-build', self.read_log('decisions.log'))
        self.assertIn('en la nube', reason)

    def test_worktree_slot_make_ci_denied(self):
        self.assert_denied(self.bash('tools/worktree-slot.sh make ci'))

    def test_single_pytest_file_allowed(self):
        self.assert_allowed(self.bash('pytest tests/test_x.py -q'))

    def test_non_bash_tool_allowed(self):
        self.assert_allowed(self.run_hook({'tool_name': 'Write', 'tool_input': {'file_path': '/tmp/x', 'content': 'npm ci'}}))

    def test_missing_command_allowed(self):
        self.assert_allowed(self.run_hook({'tool_name': 'Bash', 'tool_input': {}}))

    def test_malformed_json_fails_open(self):
        self.assert_allowed(self.run_hook('{not json'))
        self.assertIn('errors.log', os.listdir(self.state))
        self.assertTrue(self.read_log('errors.log').strip())

    def test_missing_script_fails_open(self):
        result = self.run_hook({'tool_name': 'Bash', 'tool_input': {'command': 'npm ci'}},
                               {'HEAVY_JOB_SCRIPT': os.path.join(self.state, 'nope')})
        self.assert_allowed(result)
        self.assertTrue(self.read_log('errors.log').strip())
        self.assertEqual(self.read_log('decisions.log'), '')

    def test_classifier_crash_fails_open(self):
        broken = os.path.join(self.state, 'broken-heavy-job')
        os.makedirs(os.path.join(self.state, 'lib'))
        with open(os.path.join(self.state, 'lib', 'heavy_job_classifier.py'), 'w') as handle:
            handle.write('def classify_outside_semaphore(command, cwd=None):\n    raise RuntimeError("boom")\n')
        result = self.run_hook({'tool_name': 'Bash', 'tool_input': {'command': 'npm ci'}}, {'HEAVY_JOB_SCRIPT': broken})
        self.assert_allowed(result)
        self.assertIn('boom', self.read_log('errors.log'))

    def test_a_broken_script_never_blocks_what_the_classifier_would_deny(self):
        broken = os.path.join(self.state, 'broken-heavy-job')
        os.makedirs(os.path.join(self.state, 'lib'))
        shutil.copy(os.path.join(os.path.dirname(SCRIPT), 'lib', 'heavy_job_classifier.py'),
                    os.path.join(self.state, 'lib'))
        with open(broken, 'w') as handle:
            handle.write('raise RuntimeError("broken script")\n')
        result = self.run_hook({'tool_name': 'Bash', 'tool_input': {'command': 'npm ci'}}, {'HEAVY_JOB_SCRIPT': broken})
        self.assert_allowed(result)
        self.assertIn('broken script', self.read_log('errors.log'))

    def test_deny_writes_one_decision_line(self):
        self.assert_denied(self.bash('npm ci'))
        lines = self.read_log('decisions.log').splitlines()
        self.assertEqual(len(lines), 1)
        for fragment in ('sess-1', '/tmp/proj', 'kind=install', 'npm ci'):
            self.assertIn(fragment, lines[0])
        self.assertEqual(self.read_log('errors.log'), '')

    def test_allow_writes_no_log(self):
        self.assert_allowed(self.bash('git status'))
        self.assertEqual(os.listdir(self.state), [])

    def test_logged_command_truncated_to_200_chars(self):
        self.assert_denied(self.bash('npm ci # ' + 'x' * 500))
        line = self.read_log('decisions.log').splitlines()[0]
        self.assertLess(len(line), 400)
        self.assertNotIn('x' * 201, line)

    def test_decision_line_says_why(self):
        self.assert_denied(self.bash('vendor/bin/phpunit'))
        line = self.read_log('decisions.log').splitlines()[0]
        self.assertIn('why=phpunit sin filtro ni fichero (suite completa)', line)

    def test_explicit_targets_and_filters_pass_the_gate(self):
        for command in ('vendor/bin/phpunit --group REQ-1', 'for f in a_test.py b_test.py; do pytest $f; done',
                        'pytest --collect-only -q', 'npx playwright test --list',
                        'heavy-job run --short -- npx playwright test e2e/a.spec.ts'):
            with self.subTest(command=command):
                self.assert_allowed(self.bash(command))
        self.assertEqual(self.read_log('decisions.log'), '')

    def test_one_browser_spec_needs_the_semaphore(self):
        self.assert_denied(self.bash('npx playwright test e2e/a.spec.ts'))

    def test_small_directory_is_judged_against_the_payload_cwd(self):
        project = tempfile.mkdtemp(prefix='heavy-job-gate-proj-')
        self.addCleanup(shutil.rmtree, project, True)
        small = os.path.join(project, 'tests', 'Unit', 'Small')
        big = os.path.join(project, 'tests', 'Unit', 'Big')
        for directory, count in ((small, 2), (big, 8)):
            os.makedirs(directory)
            for i in range(count):
                with open(os.path.join(directory, 'F%dTest.php' % i), 'w'):
                    pass
        self.assert_allowed(self.bash('vendor/bin/phpunit tests/Unit/Small', cwd=project))
        self.assert_denied(self.bash('vendor/bin/phpunit tests/Unit/Big', cwd=project))
        self.assert_denied(self.bash('vendor/bin/phpunit tests/Unit/Small', cwd='/tmp/proj'))
        self.assert_allowed(self.bash('cd %s && vendor/bin/phpunit tests/Unit/Small' % project, cwd='/tmp/proj'))
        self.assertEqual(len(self.read_log('decisions.log').splitlines()), 2)


class MemoryWaitInSlotTest(GateHelpers, unittest.TestCase):
    """A memory wait wrapped in a slot holds the slot idle: denied, naming `--need-memory` (design D1.4)."""

    def test_a_wrapped_memory_wait_is_denied_naming_need_memory(self):
        line = "heavy-job run --kind ml -- sh -c 'timeout 900 heavy-job memory --need 20 --wait && python serve.py'"
        reason = self.assert_denied(self.bash(line))
        self.assertIn('--need-memory', reason)
        self.assertIn('kind=memory-wait', self.read_log('decisions.log'))

    def test_need_memory_form_is_allowed(self):
        self.assert_allowed(self.bash('heavy-job run --kind ml --need-memory 20 -- python serve.py'))

    def test_a_standalone_memory_wait_is_allowed(self):
        self.assert_allowed(self.bash('heavy-job memory --need 20 --wait --max-wait 600'))
        self.assert_allowed(self.bash('timeout 900 heavy-job memory --need 20 --wait && heavy-job run --kind ml -- '
                                      'python serve.py'))


class TimedRunTest(GateHelpers, unittest.TestCase):
    """`timeout N` around `heavy-job run` counts the queue too, so the job can die before it starts: denied, also when
    a script asks for the slot, unless the run says what it does with the queue."""

    SCRIPT = ('#!/usr/bin/env bash\ncase "${1:-}" in\n  capture)\n    if [ -z "${HEAVY_JOB_SLOT:-}" ]; then\n'
              '      exec "$HOME/.claude/scripts/heavy-job" run --kind e2e --label demo -- bash "$0" capture "$2"\n'
              '    fi\n    ;;\n  list|show)\n    ls out\n    ;;\nesac\n')

    def script(self, text=None):
        path = os.path.join(self.state, 'capture.sh')
        with open(path, 'w') as handle:
            handle.write(text or self.SCRIPT)
        return path

    def test_a_timeout_around_the_run_is_denied_naming_where_it_goes(self):
        for command in ('timeout 900 heavy-job run --kind e2e -- make e2e',
                        'cd /x && nohup timeout -k 5 15m ~/.claude/scripts/heavy-job run --kind tests -- pytest &',
                        "timeout 900 bash -c 'cd /x; heavy-job run --kind tests -- pytest'"):
            with self.subTest(command=command):
                reason = self.assert_denied(self.bash(command))
                for word in ('-- timeout <s>', '--max-wait', '--detach', 'heavy-job wait <id> --timeout'):
                    self.assertIn(word, reason)
        self.assertIn('kind=timed-run', self.read_log('decisions.log'))

    def test_a_script_that_asks_for_the_slot_is_read(self):
        path = self.script()
        self.assertIn('capture.sh', self.assert_denied(self.bash(f'A=1 timeout 900 bash {path} capture x 2>&1 | tail -3')))
        self.assertIn('timeout 60', self.assert_denied(self.bash(
            'bash ' + self.script('timeout 60 heavy-job run --kind e2e -- make e2e\n'))))

    def test_legitimate_timeouts_are_allowed(self):
        path = self.script()
        for command in ('heavy-job run --kind e2e -- timeout 900 make e2e',
                        'timeout 900 heavy-job run --max-wait 300 --kind e2e -- make e2e',
                        'timeout 900 heavy-job run --max-wait=300 --kind e2e -- make e2e',
                        'timeout 900 heavy-job run --no-wait --kind e2e -- make e2e',
                        'timeout 60 heavy-job run --detach --kind e2e -- make e2e',
                        'timeout 600 heavy-job wait 20261201-101500-a1b2c3 --timeout 590',
                        'timeout 60 heavy-job status', f'bash {path} capture x', f'timeout 60 bash {path} list',
                        f'timeout 60 bash {path} "$MODE"', f'heavy-job run --kind e2e -- timeout 900 bash {path} capture x',
                        'timeout 60 grep -n "heavy-job run" notes.txt'):
            with self.subTest(command=command):
                self.assert_allowed(self.bash(command))


class StackStartTest(GateHelpers, unittest.TestCase):
    """With `stack_admission` on a bare container start is denied with the wrapped form; off it is not touched."""

    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.state, 'config'))

    def option(self, **values):
        with open(os.path.join(self.state, 'config', 'heavy-job.json'), 'w') as handle:
            json.dump(values, handle)

    def test_a_bare_stack_start_is_denied_with_the_wrapped_form(self):
        self.option(stack_admission=True)
        for command in ('ddev start', 'ddev restart', 'docker compose up -d', 'docker-compose up',
                        'docker run -d nginx', 'cd /x && docker compose -f a.yml up'):
            with self.subTest(command=command):
                reason = self.assert_denied(self.bash(command))
                self.assertIn('heavy-job run --kind stack', reason)
                self.assertIn('trabajos-pesados.md', reason)
        self.assertIn('kind=stack', self.read_log('decisions.log'))

    def test_one_shot_and_dry_runs_are_not_stacks(self):
        self.option(stack_admission=True)
        for command in ('docker run --rm alpine true', 'docker compose up --dry-run', 'docker compose ps',
                        'docker compose down', 'ddev stop', 'ddev exec ls', 'docker ps'):
            with self.subTest(command=command):
                self.assert_allowed(self.bash(command))

    def test_the_wrapped_form_is_allowed(self):
        self.option(stack_admission=True)
        self.assert_allowed(self.bash("heavy-job run --kind stack --label up -- docker compose up -d"))
        self.assert_allowed(self.bash("~/.claude/scripts/heavy-job run --kind stack -- ddev start"))

    def test_off_leaves_every_stack_command_alone(self):
        for config in ({}, {'stack_admission': False}, {'stack_admission': 'yes'}):
            self.option(**config)
            for command in ('ddev start', 'docker compose up -d', 'docker run -d nginx'):
                with self.subTest(config=config, command=command):
                    self.assert_allowed(self.bash(command))

    def test_no_config_at_all_is_off(self):
        self.assert_allowed(self.bash('ddev start'))

    def test_a_stack_start_does_not_hide_a_heavy_command(self):
        self.option(stack_admission=True)
        self.assert_denied(self.bash('npm ci'))


if __name__ == '__main__':
    unittest.main()


class ShellToolsTest(GateHelpers, unittest.TestCase):
    """The semaphore and the cloud-only app build rule also cover the Monitor tool and the app terminal tool."""

    def call(self, tool, tool_input):
        return self.run_hook({'tool_name': tool, 'tool_input': tool_input, 'session_id': 'sess-1', 'cwd': '/tmp/proj'})

    def test_monitor_and_terminal_tools_are_judged_like_bash(self):
        for tool in ('Monitor', 'mcp__terminal__run_in_terminal', 'mcp__other_app__run_in_terminal'):
            with self.subTest(tool=tool):
                reason = self.assert_denied(self.call(tool, {'command': 'npm ci'}))
                self.assertIn('--kind install', reason)

    def test_an_app_build_through_monitor_or_terminal_is_denied(self):
        for tool in ('Monitor', 'mcp__terminal__run_in_terminal'):
            with self.subTest(tool=tool):
                self.assert_app_build_denied(self.call(tool, {'command': './gradlew assembleDebug'}))

    def test_light_commands_pass_through_every_shell_tool(self):
        for tool in ('Monitor', 'mcp__terminal__run_in_terminal'):
            with self.subTest(tool=tool):
                self.assert_allowed(self.call(tool, {'command': 'git status'}))

    def test_other_tools_and_unknown_shapes_fail_open(self):
        for payload in (
                {'tool_name': 'Read', 'tool_input': {'command': 'npm ci'}},
                {'tool_name': 'mcp__terminal__read_terminal', 'tool_input': {'command': 'npm ci'}},
                {'tool_name': 'mcp__terminal__run_in_terminal', 'tool_input': {'cmd': 'npm ci'}},
                {'tool_name': 'mcp__terminal__run_in_terminal', 'tool_input': 'npm ci'},
                {'tool_name': 'Monitor', 'tool_input': {'command': ['npm', 'ci']}},
                {'tool_name': 'Monitor', 'tool_input': None},
                {'tool_name': 'Monitor'},
                {'tool_name': 7, 'tool_input': {'command': 'npm ci'}}):
            with self.subTest(payload=payload):
                self.assert_allowed(self.run_hook(payload))

    def test_the_settings_matcher_names_every_shell_tool(self):
        path = os.path.join(os.path.dirname(HOOK), '..', 'settings', 'hooks.heavy-jobs.json')
        with open(path) as handle:
            matcher = json.load(handle)['PreToolUse'][0]['matcher']
        import re
        for tool in ('Bash', 'Monitor', 'mcp__terminal__run_in_terminal'):
            self.assertTrue(re.fullmatch(matcher, tool), tool)
        self.assertFalse(re.fullmatch(matcher, 'Read'))


class AppBuildGateTest(GateHelpers, unittest.TestCase):
    """Apps are built in the cloud: denied wrapped in heavy-job or not, unless the project is excluded."""

    def setUp(self):
        super().setUp()
        self.config = os.path.join(self.state, 'config')
        os.makedirs(self.config)
        self.proj = os.path.join(self.state, 'proj')
        os.makedirs(os.path.join(self.proj, '.git'))
        os.makedirs(os.path.join(self.proj, '.claude'))

    def write_cloud_config(self, **values):
        with open(os.path.join(self.config, 'cloud-tests.json'), 'w') as handle:
            json.dump(values, handle)

    def write_recipe(self, recipe):
        with open(os.path.join(self.proj, '.claude', 'cloud-tests.json'), 'w') as handle:
            json.dump(recipe, handle)

    def app(self, command):
        return self.bash(command, cwd=self.proj)

    COMMANDS = ('./gradlew :app:assembleRelease', 'cd android && ./gradlew bundleRelease', 'npx expo run:android',
                'flutter build appbundle', 'xcodebuild -scheme App archive', 'fastlane gym',
                '~/.claude/scripts/heavy-job run --kind build -- ./gradlew assembleDebug',
                '~/.claude/scripts/heavy-job hold --kind build -- ./gradlew assembleDebug',
                'nohup ~/.claude/scripts/heavy-job run --kind build --label apk -- ./gradlew assembleRelease &',
                'heavy-job status && ./gradlew assembleDebug')

    def test_denied_wrapped_or_not(self):
        for command in self.COMMANDS:
            with self.subTest(command=command):
                self.assert_app_build_denied(self.app(command))

    def test_without_builds_in_the_recipe_the_text_says_to_park_and_tell_the_supervisor(self):
        reason = self.assert_app_build_denied(self.app('./gradlew assembleDebug'))
        self.assertIn('aparca ese paso', reason)
        self.assertIn('supervisora', reason)
        self.assertNotIn('cloud-tests build', reason)

    def test_with_builds_in_the_recipe_the_text_gives_the_exact_commands(self):
        self.write_recipe({'suites': {'apk': {'command': 'make apk'}},
                           'builds': {'android-debug': {'suite': 'apk', 'platform': 'android', 'artifacts': ['out/*.apk']},
                                      'ios': {'platform': 'ios', 'workflow': 'ios.yml'}}})
        reason = self.assert_app_build_denied(self.app('./gradlew assembleDebug'))
        self.assertIn('cloud-tests build <destino>', reason)
        self.assertIn('android-debug', reason)
        self.assertNotIn('ios', reason.lower().replace('android-debug', ''))
        self.assertIn('build-wait', reason)
        self.assertIn('build-fetch', reason)
        ios_reason = self.assert_app_build_denied(self.app('xcodebuild -scheme App archive'))
        self.assertIn('a mano', ios_reason)
        self.assertIn('cloud-tests build ios', ios_reason)

    def test_a_gradle_test_task_and_reading_commands_pass(self):
        for command in ('~/.claude/scripts/heavy-job run --kind build -- ./gradlew testDebugUnitTest', 'git status',
                        'cat android/build.gradle', 'grep -r assembleRelease docs/', 'git log -- android/',
                        'expo prebuild', 'eas build -p ios', 'gh workflow run app.yml',
                        'gh run download 12 -n apk', 'bash scripts/release/android.sh --dry-run'):
            with self.subTest(command=command):
                self.assert_allowed(self.app(command))

    def test_excluded_by_name_owner_and_path_may_build_locally_through_heavy_job(self):
        for values in ({'excluded_names': ['proj']}, {'excluded_names': ['PROJ']},
                       {'excluded_paths': [self.proj]}, {'excluded_paths': [os.path.dirname(self.proj)]}):
            self.write_cloud_config(**values)
            with self.subTest(config=values):
                self.assert_allowed(self.app('~/.claude/scripts/heavy-job run --kind app-build -- '
                                             './gradlew assembleDebug'))
                reason = self.assert_denied(self.app('./gradlew assembleDebug'))   # still needs a slot
                self.assertIn('--kind app-build', reason)

    def test_excluded_by_owner(self):
        with open(os.path.join(self.proj, '.git', 'config'), 'w') as handle:
            handle.write('[remote "origin"]\n\turl = https://github.com/closed-org/app.git\n')
        self.write_cloud_config(excluded_owners=['Closed-Org'])
        self.assert_allowed(self.app('~/.claude/scripts/heavy-job run --kind app-build -- ./gradlew assembleDebug'))

    def test_a_path_that_does_not_match_does_not_exclude(self):
        self.write_cloud_config(excluded_paths=[os.path.join(self.state, 'other')], excluded_names=['elsewhere'])
        self.assert_app_build_denied(self.app('./gradlew assembleDebug'))

    def test_worktree_of_an_excluded_checkout_is_excluded(self):
        wt = os.path.join(self.state, 'wt')
        gitdir = os.path.join(self.proj, '.git', 'worktrees', 'wt')
        os.makedirs(gitdir)
        os.makedirs(wt)
        with open(os.path.join(wt, '.git'), 'w') as handle:
            handle.write('gitdir: ' + gitdir + '\n')
        with open(os.path.join(gitdir, 'commondir'), 'w') as handle:
            handle.write('../..\n')
        self.write_cloud_config(excluded_paths=[self.proj])
        self.assert_allowed(self.bash('~/.claude/scripts/heavy-job run --kind app-build -- ./gradlew assembleDebug',
                                      cwd=wt))
        self.write_cloud_config()
        self.assert_app_build_denied(self.bash('./gradlew assembleDebug', cwd=wt))

    def test_a_corrupt_config_still_denies(self):
        with open(os.path.join(self.config, 'cloud-tests.json'), 'w') as handle:
            handle.write('{broken')
        self.assert_app_build_denied(self.app('./gradlew assembleDebug'))

    def test_an_internal_error_fails_open(self):
        # a classifier that crashes in the app-build check: the command goes ahead, the error is logged
        script = os.path.join(self.state, 'heavy-job')
        os.makedirs(os.path.join(self.state, 'lib'))
        with open(os.path.join(self.state, 'lib', 'heavy_job_classifier.py'), 'w') as handle:
            handle.write('def classify_outside_semaphore(command, cwd=None):\n    return None\n'
                         'def light_test_files(command, cwd=None):\n    return []\n'
                         'def find_app_build(command, cwd=None):\n    raise RuntimeError("find boom")\n')
        with open(SCRIPT) as source, open(script, 'w') as handle:
            handle.write(source.read())
        os.chmod(script, 0o755)
        self.assert_allowed(self.run_hook({'tool_name': 'Bash', 'cwd': self.proj, 'session_id': 's',
                                           'tool_input': {'command': './gradlew assembleDebug'}},
                                          {'HEAVY_JOB_SCRIPT': script}))
        self.assertIn('app-build', self.read_log('errors.log'))
        self.assertIn('find boom', self.read_log('errors.log'))
