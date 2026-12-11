"""Tests for the redaction of the cloud runner's results (global/scripts/lib/cloud_tests_kit.py).

The results branch of a project is public, so what the runner publishes is redacted first. Only synthetic data is used:
example.com addresses, documentation IP ranges and made-up users.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT

KIT = str(REPO_ROOT / 'global/scripts/lib/cloud_tests_kit.py')


def load_kit():
    spec = importlib.util.spec_from_file_location('cloud_tests_kit_redact_under_test', KIT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RedactText(unittest.TestCase):
    def setUp(self):
        self.r = load_kit().redact_text

    def test_emails(self):
        self.assertEqual(self.r('Author: Jo Doe <jo.doe+ci@example.com>'), 'Author: Jo Doe <<email>>')
        self.assertEqual(self.r('a@x.example.org, b_c@mail.example.com'), '<email>, <email>')
        self.assertEqual(self.r('git@example.com:org/repo.git'), '<email>:org/repo.git')

    def test_a_version_pin_is_not_an_email(self):
        self.assertEqual(self.r('npm i left-pad@1.3.0 @scope/pkg'), 'npm i left-pad@1.3.0 @scope/pkg')

    def test_public_ipv4_is_redacted(self):
        self.assertEqual(self.r('from 8.8.8.8, then 1.1.1.1.'), 'from <ip>, then <ip>.')
        self.assertEqual(self.r('connect(8.8.4.4:443)'), 'connect(<ip>:443)')

    def test_private_loopback_and_documentation_ipv4_stay(self):
        for ip in ('10.1.2.3', '172.16.0.9', '172.31.255.1', '192.168.0.1', '127.0.0.1', '169.254.1.1', '100.64.0.1',
                   '0.0.0.0', '192.0.2.10', '198.51.100.7', '203.0.113.200'):
            self.assertEqual(self.r(f'host {ip} up'), f'host {ip} up', ip)

    def test_longer_dotted_numbers_are_not_addresses(self):
        for text in ('version 8.8.8.8.8', 'Chrome/120.0.6099.109', 'v1.2.3.4-beta', 'x8.8.8.8', '1.2.3.456'):
            self.assertEqual(self.r(text), text, text)

    def test_ipv6(self):
        self.assertEqual(self.r('peer 2606:4700:4700::1111 up'), 'peer <ip> up')
        self.assertEqual(self.r('peer [2606:4700:4700::1111]:443'), 'peer [<ip>]:443')
        for ip in ('::1', '::', 'fe80::1', 'fd00::5', '2001:db8::1', '2001:db8:85a3::8a2e:370:7334'):
            self.assertEqual(self.r(f'peer {ip} up'), f'peer {ip} up', ip)

    def test_times_and_timestamps_are_not_ipv6(self):
        for text in ('12:34:56', '2026-12-10T06:32:55+00:00', 'at 10:20 and 1:2:3', 'a::b::c', 'dead:beef'):
            self.assertEqual(self.r(text), text, text)

    def test_home_paths(self):
        self.assertEqual(self.r('/home/user/proj/a.py'), '~/proj/a.py')
        self.assertEqual(self.r('cd /Users/user/proj && ls /home/user'), 'cd ~/proj && ls ~')
        self.assertEqual(self.r('File "/home/user/x.py", line 3'), 'File "~/x.py", line 3')
        self.assertEqual(self.r("path='/home/user'"), "path='~'")
        self.assertEqual(self.r('/usr/lib/home/user /tmp/run'), '/usr/lib/home/user /tmp/run')

    def test_it_is_deterministic_and_idempotent(self):
        text = 'jo@example.com 8.8.8.8 /home/user/x 2606:4700:4700::1111'
        once = self.r(text)
        self.assertEqual(self.r(once), once)
        self.assertEqual(self.r(text), once)


class RedactResult(unittest.TestCase):
    def setUp(self):
        self.kit = load_kit()

    def sample(self):
        return {'run': '20261210-063255-d0cc', 'suite': 'ci', 'sha': 'a' * 40, 'tree': 'b' * 40, 'exit': 1,
                'duration_s': 61, 'cores': 4, 'tests_file': 'runs/x.tests.tsv', 'tests_counts': {'failed': 1},
                'summary': '2 failed; git said jo@example.com',
                'failures': ['tests/test_a.py::test_who[jo@example.com]', 'tests/test_b.py::test_home[/home/user/x]'],
                'log_tail': 'line one\nAuthor: Jo <jo@example.com>\nserver 8.8.8.8 and 10.0.0.2\ncd /home/user/app\n',
                'finished_at': '2026-12-10T06:32:55+00:00',
                'artifact_branch': 'cloud-artifacts/20261210-063255-d0cc',
                'artifacts': [{'name': 'app@1.0.apk', 'bytes': 5, 'sha256': 'c' * 64}]}

    def test_every_free_text_field_is_redacted(self):
        out = self.kit.redact_result(self.sample())
        self.assertEqual(out['summary'], '2 failed; git said <email>')
        self.assertEqual(out['failures'], ['tests/test_a.py::test_who[<email>]', 'tests/test_b.py::test_home[~/x]'])
        self.assertEqual(out['log_tail'], 'line one\nAuthor: Jo <<email>>\nserver <ip> and 10.0.0.2\ncd ~/app\n')

    def test_identity_and_delivered_files_are_kept(self):
        before = self.sample()
        out = self.kit.redact_result(before)
        for key in ('run', 'suite', 'sha', 'tree', 'exit', 'duration_s', 'cores', 'tests_file', 'tests_counts',
                    'finished_at', 'artifact_branch', 'artifacts'):
            self.assertEqual(out[key], before[key], key)

    def test_an_unknown_text_field_is_redacted_too(self):
        out = self.kit.redact_result({'run': 'r', 'note': 'ping 8.8.8.8', 'nested': {'a': ['jo@example.com']}})
        self.assertEqual(out, {'run': 'r', 'note': 'ping <ip>', 'nested': {'a': ['<email>']}})


class RedactCommand(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='cloud-tests-redact-')
        self.addCleanup(shutil.rmtree, self.dir, True)

    def kit(self, *args):
        return subprocess.run([sys.executable, '-I', KIT, 'redact', *args], capture_output=True, text=True)

    def test_json_file_is_redacted_and_stays_valid_json(self):
        src, dst = os.path.join(self.dir, 'd.json'), os.path.join(self.dir, 'runs', 'r.json')
        with open(src, 'w') as f:
            json.dump({'run': 'r', 'log_tail': 'line\nreach jo@example.com\n"quoted" 8.8.8.8\\'}, f)
        p = self.kit(src, dst)
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(dst) as f:
            self.assertEqual(json.load(f), {'run': 'r', 'log_tail': 'line\nreach <email>\n"quoted" <ip>\\'})

    def test_tsv_file_is_redacted_line_by_line(self):
        src, dst = os.path.join(self.dir, 'r.tests.tsv'), os.path.join(self.dir, 'out.tsv')
        with open(src, 'w') as f:
            f.write('passed\ta.py::t1\nfailed\ta.py::t[jo@example.com]\nerror\tb.py::t[/home/user/x]\n')
        self.assertEqual(self.kit(src, dst).returncode, 0)
        with open(dst) as f:
            self.assertEqual(f.read(), 'passed\ta.py::t1\nfailed\ta.py::t[<email>]\nerror\tb.py::t[~/x]\n')

    def test_a_broken_json_publishes_nothing(self):
        src, dst = os.path.join(self.dir, 'd.json'), os.path.join(self.dir, 'r.json')
        with open(src, 'w') as f:
            f.write('{not json jo@example.com')
        p = self.kit(src, dst)
        self.assertEqual(p.returncode, 1)
        self.assertIn('redact failed', p.stderr)
        self.assertNotIn('jo@example.com', p.stderr)
        self.assertFalse(os.path.exists(dst))

    def test_the_kit_stays_ascii(self):
        with open(KIT, encoding='utf-8') as f:
            f.read().encode('ascii')


if __name__ == '__main__':
    unittest.main()
