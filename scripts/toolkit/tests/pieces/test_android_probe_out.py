"""The Android probe copies the bundle it built to ANDROID_PROBE_OUT only when that variable is set. The probe file is
sourced (its main part does not run when sourced) and its copy function is called with a fake bundle; nothing builds."""
import os
import shutil
import subprocess
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT

PROBE = str(REPO_ROOT / 'scripts/cloud/android-probe.sh')


class CopyBundleTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='android-probe-out-')
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.bundle = os.path.join(self.dir, 'android', 'app', 'build', 'outputs', 'bundle', 'release', 'app-release.aab')
        os.makedirs(os.path.dirname(self.bundle))
        with open(self.bundle, 'wb') as handle:
            handle.write(b'AAB-FAKE-BUNDLE')
        self.summary = os.path.join(self.dir, 'summary.txt')

    def call(self, out=None, bundle=None):
        env = {k: v for k, v in os.environ.items() if k != 'ANDROID_PROBE_OUT'}
        if out is not None:
            env['ANDROID_PROBE_OUT'] = out
        script = f'source "{PROBE}"; SUMMARY="{self.summary}"; copy_bundle "{bundle or self.bundle}"'
        return subprocess.run(['bash', '-c', script], cwd=self.dir, env=env, capture_output=True, text=True, timeout=30)

    def test_the_script_is_valid_shell(self):
        self.assertEqual(subprocess.run(['bash', '-n', PROBE], capture_output=True).returncode, 0)

    def test_sourcing_the_probe_runs_nothing(self):
        result = subprocess.run(['bash', '-c', f'source "{PROBE}"; echo sourced'], cwd=self.dir, capture_output=True,
                                text=True, timeout=30)
        self.assertEqual(result.stdout.strip(), 'sourced', result.stderr)

    def test_without_the_variable_nothing_is_copied(self):
        result = self.call()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(os.listdir(self.dir).count('build-out'), 0)
        self.assertNotIn('aab_out', result.stdout)

    def test_with_the_variable_the_bundle_is_copied_and_its_path_printed(self):
        result = self.call(out='build-out')
        self.assertEqual(result.returncode, 0, result.stderr)
        copied = os.path.join(self.dir, 'build-out', 'app-release.aab')
        with open(copied, 'rb') as handle:
            self.assertEqual(handle.read(), b'AAB-FAKE-BUNDLE')
        self.assertIn('aab_out=' + copied, result.stdout)
        with open(self.summary) as handle:
            self.assertIn('aab_out=' + copied, handle.read())

    def test_an_absolute_folder_is_used_as_it_is(self):
        out = os.path.join(self.dir, 'elsewhere')
        self.assertEqual(self.call(out=out).returncode, 0)
        self.assertTrue(os.path.exists(os.path.join(out, 'app-release.aab')))

    def test_a_missing_bundle_is_not_an_error(self):
        result = self.call(out='build-out', bundle=os.path.join(self.dir, 'nope.aab'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'build-out')))


if __name__ == '__main__':
    unittest.main()
