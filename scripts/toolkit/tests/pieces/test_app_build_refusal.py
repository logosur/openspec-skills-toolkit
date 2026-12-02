"""Tests for the text a refused local app build shows (global/scripts/lib/app_build_policy.py), through the policy
itself, `heavy-job run` (exit 77) and the heavy-job gate. Nothing builds an app and nothing leaves the temp folders."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_heavy_job_gate import GateHelpers

POLICY = str(REPO_ROOT / 'global/scripts/lib/app_build_policy.py')
HEAVY_JOB = str(REPO_ROOT / 'global/scripts/heavy-job')
LIB = str(REPO_ROOT / 'global/scripts/lib')
spec = importlib.util.spec_from_file_location('app_build_policy_under_test', POLICY)
POLICY_MODULE = importlib.util.module_from_spec(spec)
spec.loader.exec_module(POLICY_MODULE)

ANDROID_WHY = 'Gradle :app:assembleRelease: compila una app (assemble, bundle o install)'
IOS_WHY = 'xcodebuild: compila la app en esta máquina'
ANDROID_RECIPE = {'suites': {'android-release': {'command': 'make aab'}}, 'builds': {
    'android-release': {'suite': 'android-release', 'platform': 'android', 'artifacts': ['out/*.aab']}}}
IOS_TARGET = {'platform': 'ios', 'workflow': 'ios.yml', 'artifact': 'app-ipa'}


class ProjectCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='app-build-refusal-')
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.proj = os.path.join(self.dir, 'proj')
        os.makedirs(os.path.join(self.proj, '.git'))
        os.makedirs(os.path.join(self.proj, '.claude'))
        self.config = os.path.join(self.dir, 'config')
        os.makedirs(self.config)

    def recipe(self, data):
        with open(os.path.join(self.proj, '.claude', 'cloud-tests.json'), 'w') as handle:
            json.dump(data, handle)

    def text(self, why):
        return POLICY_MODULE.refusal(self.proj, why)


class RefusalTextTest(ProjectCase):
    def assert_no_actions(self, text):
        for word in ('workflow', 'github actions'):
            self.assertNotIn(word, text.lower())

    def test_an_android_project_gets_the_cloud_runner_commands(self):
        self.recipe(ANDROID_RECIPE)
        text = self.text(ANDROID_WHY)
        for needle in ('cloud-tests build <destino>', 'android-release', 'build-wait', 'build-fetch', 'firma', 'en local'):
            self.assertIn(needle, text)
        self.assert_no_actions(text)
        self.assertNotIn('--target', text)

    def test_a_project_with_both_platforms_lists_only_the_android_targets_for_an_android_command(self):
        self.recipe({'builds': dict(ANDROID_RECIPE['builds'], ios=IOS_TARGET)})
        text = self.text(ANDROID_WHY)
        self.assertIn('android-release', text)
        self.assertNotIn('ios', text.lower().replace('android-release', ''))
        self.assert_no_actions(text)

    def test_a_project_without_builds_is_told_to_park_and_tell_the_supervisor(self):
        for data in (None, {'suites': {}}):
            with self.subTest(recipe=data):
                if data is not None:
                    self.recipe(data)
                text = self.text(ANDROID_WHY)
                self.assertIn('aparca ese paso', text)
                self.assertIn('supervisora', text)
                self.assertNotIn('cloud-tests build', text)
                self.assert_no_actions(text)

    def test_an_ios_command_with_an_ios_workflow_says_by_hand_and_only_when_publishing(self):
        self.recipe({'builds': {'ios': IOS_TARGET}})
        text = self.text(IOS_WHY)
        for needle in ('cloud-tests build ios', 'GitHub Actions', 'macOS', 'a mano', 'al publicar una versión',
                       'build-wait', 'build-fetch', 'certificados de Apple', 'desarrollador'):
            self.assertIn(needle, text)
        self.assertIn('nunca', text)
        # not publishing is the default; the command comes only after the condition
        self.assertLess(text.index('publicar una versión'), text.index('cloud-tests build ios'))

    def test_an_ios_command_without_an_ios_workflow_is_parked(self):
        for builds in (ANDROID_RECIPE['builds'], dict(ANDROID_RECIPE['builds'], ios={'platform': 'ios', 'note': 'x'})):
            with self.subTest(builds=sorted(builds)):
                self.recipe({'builds': builds})
                text = self.text(IOS_WHY)
                self.assertIn('iOS', text)
                self.assertIn('no declara', text)
                self.assertIn('aparca ese paso', text)
                self.assertIn('supervisora', text)
                self.assertNotIn('cloud-tests build', text)

    def test_the_ios_tools_are_told_apart_from_the_android_ones(self):
        self.recipe({'builds': {'ios': IOS_TARGET}})
        for why in ('xcodebuild: compila la app en esta máquina', 'expo run:ios: compila la app en esta máquina',
                    'fastlane gym: compila la app en esta máquina', 'react-native run-ios: compila la app en esta máquina'):
            with self.subTest(why=why):
                self.assertIn('a mano', self.text(why))
        for why in (ANDROID_WHY, 'expo run:android: compila la app en esta máquina',
                    'fastlane android: compila la app en esta máquina'):
            self.assertNotIn('a mano', self.text(why))

    def test_the_policy_names_a_workflow_only_in_its_ios_text(self):
        with open(POLICY, encoding='utf-8') as handle:
            source = handle.read()
        sentences = [s for s in source.replace('\n', ' ').split('. ')
                     if 'workflow' in s.lower() or 'github actions' in s.lower()]
        self.assertTrue(sentences)
        for sentence in sentences:
            self.assertIn('iOS', sentence)


class HeavyJobRefusalTest(ProjectCase):
    """`heavy-job run` refuses with exit 77 and the same text, and an excluded project is not refused."""

    def run_job(self, *command):
        env = dict(os.environ, CLAUDE_TOOLKIT_CONFIG_DIR=self.config, HEAVY_JOB_DIR=os.path.join(self.dir, 'hj'),
                   HEAVY_JOB_DETACHED_DIR=os.path.join(self.dir, 'detached'), HEAVY_JOB_SCAN='0')
        return subprocess.run([sys.executable, HEAVY_JOB, 'run', '--', *command], capture_output=True, text=True,
                              env=env, cwd=self.proj, timeout=30)

    def test_an_android_command_is_refused_with_the_cloud_runner_text(self):
        self.recipe(ANDROID_RECIPE)
        result = self.run_job('./gradlew', ':app:assembleRelease')
        self.assertEqual(result.returncode, 77, result.stderr)
        for needle in ('cloud-tests build', 'android-release', 'build-wait', 'build-fetch'):
            self.assertIn(needle, result.stderr)
        for word in ('workflow', 'github actions'):
            self.assertNotIn(word, result.stderr.lower())
        self.assertIn(self.text(ANDROID_WHY), result.stderr)

    def test_an_ios_command_is_refused_with_the_ios_text(self):
        self.recipe({'builds': {'ios': IOS_TARGET}})
        result = self.run_job('xcodebuild', '-scheme', 'App')
        self.assertEqual(result.returncode, 77, result.stderr)
        self.assertIn('a mano', result.stderr)
        self.assertIn('cloud-tests build ios', result.stderr)

    def test_an_excluded_project_is_not_refused(self):
        self.recipe(ANDROID_RECIPE)
        with open(os.path.join(self.config, 'cloud-tests.json'), 'w') as handle:
            json.dump({'excluded_paths': [self.proj]}, handle)
        result = self.run_job('sh', '-c', 'exit 3 # ./gradlew assembleDebug')
        self.assertEqual(result.returncode, 3)


class GateRefusalTest(GateHelpers, unittest.TestCase):
    """The gate denies the command with the policy's text, word for word."""

    def setUp(self):
        super().setUp()
        self.proj = os.path.join(self.state, 'proj')
        os.makedirs(os.path.join(self.proj, '.git'))
        os.makedirs(os.path.join(self.proj, '.claude'))

    def recipe(self, data):
        with open(os.path.join(self.proj, '.claude', 'cloud-tests.json'), 'w') as handle:
            json.dump(data, handle)

    def reason(self, command):
        return self.assert_app_build_denied(self.bash(command, cwd=self.proj))

    def test_the_gate_shows_the_policy_text_for_android(self):
        self.recipe(ANDROID_RECIPE)
        reason = self.reason('./gradlew :app:assembleRelease')
        self.assertIn(POLICY_MODULE.refusal(self.proj, ANDROID_WHY), reason)
        for needle in ('cloud-tests build', 'android-release', 'build-wait', 'build-fetch'):
            self.assertIn(needle, reason)
        for word in ('workflow', 'github actions'):
            self.assertNotIn(word, reason.lower())

    def test_the_gate_shows_the_ios_text_for_an_ios_tool(self):
        self.recipe({'builds': {'ios': IOS_TARGET}})
        reason = self.reason('xcodebuild -scheme App')
        self.assertIn('a mano', reason)
        self.assertIn('cloud-tests build ios', reason)

    def test_the_gate_parks_a_project_without_an_ios_workflow(self):
        self.recipe(ANDROID_RECIPE)
        reason = self.reason('xcodebuild -scheme App')
        self.assertIn('no declara', reason)
        self.assertNotIn('cloud-tests build', reason)


if __name__ == '__main__':
    unittest.main()
