"""Tests for the `app-build` kind of global/scripts/lib/heavy_job_classifier.py (apps are built in the cloud)."""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT

PATH = str(REPO_ROOT / 'global/scripts/lib/heavy_job_classifier.py')
spec = importlib.util.spec_from_file_location('heavy_job_classifier_app_build', PATH)
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)

APP_BUILD_COMMANDS = [
    './gradlew assembleDebug',
    './gradlew :app:assembleRelease',
    'cd android && ./gradlew :app:assembleRelease -PreactNativeArchitectures=x86_64',
    'gradlew bundleRelease',
    'gradle :app:installDebug',
    './gradlew --no-daemon assembleRelease bundleRelease',
    'nohup ./gradlew assembleDebug > /tmp/log 2>&1 &',
    'heavy-job run --kind build -- ./gradlew :app:assembleRelease',
    '~/.claude/scripts/heavy-job hold --kind build -- ./gradlew assembleDebug',
    'npx expo run:android',
    'npx expo run:ios --device',
    'expo run:android --variant release',
    'npx react-native run-android',
    'react-native run-ios',
    'eas build --local -p android',
    'eas build -p android --local --non-interactive',
    'flutter build apk --release',
    'flutter build appbundle --flavor rider',
    'flutter build ios',
    'flutter run -d emulator-5554',
    'xcodebuild -scheme App -configuration Release archive',
    'xcodebuild test-without-building -scheme App',
    'xcodebuild',
    'xcrun xcodebuild -scheme App build',
    'fastlane gym',
    'bundle exec fastlane gym --scheme App',
    'fastlane run build_android_app',
    'fastlane build_ios_app',
    'fastlane gradle task:assembleRelease',
    'npx cap run android',
    'npx cap build ios',
    'cordova build android',
    'cordova run ios',
    'ionic capacitor build android',
    'ionic capacitor run ios',
    'timeout 900 bash -c "cd app && ./gradlew assembleRelease"',
    'FOO=1 ./gradlew bundleDebug',
    'npm run android',            # no package.json here: the name decides
    'yarn build:android',
    'make apk',
]
NOT_APP_BUILD_COMMANDS = [
    'cat android/build.gradle',
    'grep -r assembleRelease docs/',
    'git log -- android/',
    'git commit -m "run ./gradlew assembleRelease"',
    'echo "flutter build apk"',
    './gradlew testDebugUnitTest',
    './gradlew test',
    'gradle build',
    './gradlew --stop',
    './gradlew --version',
    './gradlew installDist',
    'npx expo prebuild',
    'expo prebuild --clean',
    'eas build -p ios',
    'eas build --platform android --profile preview',
    'eas submit -p ios',
    'flutter test',
    'flutter pub get',
    'flutter doctor',
    'flutter analyze',
    'xcodebuild -version',
    'xcodebuild -showsdks',
    'xcodebuild -list',
    'fastlane --version',
    'fastlane android beta',
    'npx cap sync',
    'cordova prepare',
    'ionic serve',
    'gh workflow run app-android.yml --ref main',
    'gh run download 123 -n app-debug-apk',
    'gh run watch 123',
    'ls android/app/build/outputs/apk',
    'adb install app-debug.apk',
    'npm ci',
    'npm test',
    'make test',
    'make -n apk',
    'bash scripts/release/android.sh --dry-run',
    'sed -n 1,20p android/gradlew',
    '',
]


class AppBuildTableTest(unittest.TestCase):
    def test_every_form_is_an_app_build(self):
        for command in APP_BUILD_COMMANDS:
            with self.subTest(command=command):
                hit = C.find_app_build(command, '/nonexistent-dir')
                self.assertIsNotNone(hit, command)
                self.assertEqual(hit[0], 'app-build')
                self.assertTrue(hit[1])

    def test_nothing_else_is_an_app_build(self):
        for command in NOT_APP_BUILD_COMMANDS:
            with self.subTest(command=command):
                self.assertIsNone(C.find_app_build(command, '/nonexistent-dir'), command)

    def test_found_inside_a_line_with_other_heavy_commands(self):
        for command in ('npm ci && ./gradlew assembleRelease', 'make ci; flutter build apk',
                        'heavy-job run -- npm ci && heavy-job run -- ./gradlew assembleDebug'):
            with self.subTest(command=command):
                self.assertEqual(C.find_app_build(command, '/tmp')[0], 'app-build')

    def test_gradle_test_tasks_keep_their_old_kind(self):
        self.assertEqual(C.classify_command('./gradlew testDebugUnitTest')[0], 'build')
        self.assertEqual(C.classify_command('./gradlew assembleDebug')[0], 'app-build')

    def test_app_build_takes_the_cpu_pool(self):
        pool, _why = C.pool_for(['./gradlew', 'assembleDebug'], 'light')
        self.assertEqual(pool, C.CPU_POOL)
        self.assertNotIn('app-build', C.LIGHT_KINDS)

    def test_other_kinds_do_not_stop_the_walk(self):
        # a test suite first, an app build later: the find still reaches the build
        self.assertEqual(C.find_app_build('make ci && ./gradlew assembleDebug', '/tmp')[0], 'app-build')
        self.assertIsNone(C.find_app_build('make ci && npm test', '/tmp'))

    def test_state_does_not_leak(self):
        C.find_app_build('./gradlew assembleDebug', '/tmp')
        self.assertFalse(C._FIND_APP)
        self.assertEqual(C._RESOLVE, 0)
        self.assertEqual(C.classify_command('npm ci')[0], 'install')


class ScriptResolutionTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='app-build-')
        self.addCleanup(shutil.rmtree, self.dir, True)
        os.mkdir(os.path.join(self.dir, '.git'))

    def write(self, name, text):
        with open(os.path.join(self.dir, name), 'w') as handle:
            handle.write(text)

    def test_package_script_is_followed_to_its_command(self):
        self.write('package.json', json.dumps({'scripts': {
            'android': 'expo run:android', 'mobile': 'npm run android', 'build': 'tsc -b',
            'e2e': 'npm run build && cd android && ./gradlew assembleRelease && maestro test flows/',
            'ios': 'echo not here', 'lint': 'eslint .', 'loop': 'npm run loop'}}))
        for command in ('npm run android', 'npm run mobile', 'yarn android', 'npm run e2e', 'pnpm mobile',
                        'npm --prefix %s run android' % self.dir):
            with self.subTest(command=command):
                self.assertEqual(C.find_app_build(command, self.dir)[0], 'app-build')
        for command in ('npm run build', 'npm run lint', 'npm run loop', 'npm run missing'):
            with self.subTest(command=command):
                self.assertIsNone(C.find_app_build(command, self.dir))

    def test_the_script_body_wins_over_its_name(self):
        # `ios` is a build by name but this package.json says it only echoes
        self.write('package.json', json.dumps({'scripts': {'ios': 'echo not here'}}))
        self.assertIsNone(C.find_app_build('npm run ios', self.dir))

    def test_package_json_found_in_a_parent_directory(self):
        self.write('package.json', json.dumps({'scripts': {'apk': 'react-native run-android'}}))
        sub = os.path.join(self.dir, 'src')
        os.mkdir(sub)
        self.assertEqual(C.find_app_build('npm run apk', sub)[0], 'app-build')

    def test_makefile_recipe_and_prerequisites(self):
        self.write('Makefile', '.PHONY: apk release lint pre\n'
                               'pre:\n\t@echo hi\n'
                               'release: pre\n\t@$(MAKE) apk\n'
                               'apk:\n\t@cd android && ./gradlew assembleRelease\n'
                               'lint:\n\teslint .\n'
                               'package: apk\n\techo done\n'
                               'noop:\n\ttrue\n')
        for command in ('make apk', 'make release', 'make package', 'make -C %s release' % self.dir):
            with self.subTest(command=command):
                self.assertEqual(C.find_app_build(command, self.dir)[0], 'app-build')
        for command in ('make lint', 'make pre', 'make noop', 'make -n apk'):
            with self.subTest(command=command):
                self.assertIsNone(C.find_app_build(command, self.dir))

    def test_makefile_that_defines_the_target_decides_over_the_name(self):
        self.write('Makefile', 'apk:\n\t@echo this one only prints\n')
        self.assertIsNone(C.find_app_build('make apk', self.dir))

    def test_a_script_that_builds_is_found_even_when_it_runs_heavy_job(self):
        script = os.path.join(self.dir, 'release.sh')
        self.write('release.sh', '#!/bin/bash\nheavy-job run --kind build -- ./gradlew assembleRelease\n')
        self.assertEqual(C.find_app_build('bash %s' % script, self.dir)[0], 'app-build')
        self.write('release.sh', '#!/bin/bash\n./gradlew assembleRelease\n')
        self.assertEqual(C.find_app_build('bash %s' % script, self.dir)[0], 'app-build')
        self.assertIsNone(C.find_app_build('bash %s --dry-run' % script, self.dir))
        self.assertIsNone(C.find_app_build('bash %s --help' % script, self.dir))

    def test_a_script_that_does_not_build_is_not_a_build(self):
        script = os.path.join(self.dir, 'notes.sh')
        self.write('notes.sh', '#!/bin/bash\ncat android/build.gradle\ngrep -r assembleRelease docs\n')
        self.assertIsNone(C.find_app_build('bash %s' % script, self.dir))


class FalsePositiveTest(unittest.TestCase):
    """Text that mentions a heavy command, and a script run only to preview, are not heavy work."""

    def judge(self, command):
        return C.classify_outside_semaphore(command, '/tmp'), C.find_app_build(command, '/tmp'), \
            C.light_test_files(command, '/tmp')

    def test_a_heredoc_inside_a_process_substitution_is_text(self):
        for command in ('diff <(cat <<EOF\nnpm ci\nEOF\n) other.txt',
                        'diff <(cat <<EOF\n./gradlew assembleRelease\nEOF\n) other.txt',
                        'cat <<EOF\ngradlew assembleDebug\nEOF'):
            with self.subTest(command=command):
                self.assertEqual(self.judge(command)[:2], (None, None))

    def test_a_release_script_with_dry_run_is_not_a_build(self):
        for command in ('bash scripts/release/android.sh --dry-run', 'bash scripts/release/android.sh -n',
                        './scripts/release/ios.sh --dry-run --track beta'):
            with self.subTest(command=command):
                self.assertEqual(self.judge(command)[:2], (None, None))

    def test_unittest_is_not_a_runner_of_the_series_rule(self):
        for command in ('python3 -m unittest scripts/test_a.py scripts/test_b.py scripts/test_c.py scripts/test_d.py '
                        'scripts/test_e.py scripts/test_f.py', 'python -m unittest discover -s tests',
                        'python3 -m unittest scripts.toolkit.tests.pieces.test_x'):
            with self.subTest(command=command):
                self.assertEqual(self.judge(command), (None, None, []))


if __name__ == '__main__':
    unittest.main()
