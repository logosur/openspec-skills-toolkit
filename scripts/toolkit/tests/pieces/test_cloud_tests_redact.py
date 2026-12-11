"""Tests for the redaction of the cloud runner's results (global/scripts/lib/cloud_tests_kit.py).

The results branch of a project is public, so what the runner publishes is redacted first. Only synthetic data is used:
example.com addresses, documentation IP ranges and made-up users.
"""
import importlib.util
import json
import os
import re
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
        for ip in ('10.1.2.3', '172.16.0.9', '172.31.255.1', '192.168.0.1', '127.0.0.1', '169.254.1.1',
                   '0.0.0.0', '192.0.2.10', '198.51.100.7', '203.0.113.200', '255.255.255.255'):
            self.assertEqual(self.r(f'host {ip} up'), f'host {ip} up', ip)

    def test_longer_dotted_numbers_are_not_addresses(self):
        for text in ('version 8.8.8.8.8', 'Chrome/120.0.6099.109', 'v1.2.3.4-beta', 'x8.8.8.8', '1.2.3.4567'):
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


# --------------------------------------------------------------------------------- the scanner's generic rules
# scripts/privacy-check.py is what runs over the public history. These tests use its own rules (loaded from the pattern
# file, no copy) to check that nothing it flags survives the redaction. The fixtures are assembled from pieces so this
# file never holds a literal the scanner would flag.

def load_scanner_rules():
    spec = importlib.util.spec_from_file_location('privacy_check_under_test', str(REPO_ROOT / 'scripts/privacy-check.py'))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up here
    spec.loader.exec_module(module)
    return {p.id: p for p in module.load_patterns(REPO_ROOT)}


def flagged(rules, rule, text):
    """What the scanner's generic `rule` reports in `text` (its own allow-list of the rule applied, nothing else)."""
    pattern = rules[rule]
    return [m.group(0) for m in pattern.regex.finditer(text) if not any(a.search(m.group(0)) for a in pattern.allow)]


NAME = 'jd' + 'oe'
SEP = '/'


def path(*parts):
    return SEP.join(parts)


def home(name=NAME, root='home', *rest):
    return path('', root, name, *rest)


def dotted(*octets):
    return '.'.join(str(o) for o in octets)


MAIL = '@'.join(('jo.doe', 'mail.' + 'org'))

# Every character the old home-path lookbehind refused, a few it accepted, and the dots of a progress line.
GLUE = ('', ' ', '.', '......s...', '/', '~', '-', 'a', 'Z', '7', '_', "'", '=', '(', ':', '\\')

HOME_SAMPLES = (
    [pre + home(NAME, root, 'repo', 'a.py') for pre in GLUE for root in ('home', 'Users')]
    + [pre + home(NAME, root) + post for pre in GLUE for root in ('home', 'Users') for post in ('', ')', ',', ' x', ':3')]
    + [home(NAME + '.' + NAME, 'home', 'x'), home('J-' + NAME + '_1', 'Users', 'x'), home('_' + NAME, 'home'),
       home(NAME, 'Home', 'x'), home(NAME, 'users', 'x'), home(NAME, 'HOME', 'x'), '/' + home(NAME, 'home', 'x'),
       path('', 'tmp', 'project-override-ab12cd') + home(NAME, 'home', 'demo', '.claude', 'x.json')]
)


class RedactMatchesScanner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = load_scanner_rules()
        cls.r = staticmethod(load_kit().redact_text)

    def assertClean(self, rule, sample):
        self.assertTrue(flagged(self.rules, rule, sample), 'the sample is not a finding to begin with: ' + sample)
        out = self.r(sample)
        self.assertEqual(flagged(self.rules, rule, out), [], f'{sample!r} -> {out!r}')
        self.assertEqual(self.r(out), out, 'not idempotent: ' + repr(sample))

    def test_the_two_leaked_shapes(self):
        glued = '......s...' + home(NAME, 'home', 'some-repo', 'scripts', 'tests', 'test_x.py')
        self.assertEqual(self.r(glued), '......s...' + home('<user>', 'home', 'some-repo', 'scripts', 'tests', 'test_x.py'))
        nested = "name='" + path('', 'tmp', 'project-override-ab12cd') + home(NAME, 'home', 'demo', '.claude', 'x.json') + "' mode='r'"
        self.assertEqual(self.r(nested), "name='" + path('', 'tmp', 'project-override-ab12cd') + home('<user>', 'home', 'demo', '.claude', 'x.json') + "' mode='r'")

    def test_a_home_path_at_the_start_of_a_path_still_becomes_a_tilde(self):
        self.assertEqual(self.r('cd ' + home(NAME, 'home', 'proj')), 'cd ~/proj')
        self.assertEqual(self.r("path='" + home(NAME, 'Users') + "'"), "path='~'")

    def test_no_home_path_is_left_for_the_scanner(self):
        for sample in HOME_SAMPLES:
            with self.subTest(sample=sample):
                self.assertClean('home-path', sample)

    def test_the_names_the_scanner_exempts_stay(self):
        for name in ('user', 'runner', '<user>', '$HOME'):
            sample = 'x' + home(name, 'home', 'a')
            self.assertEqual(self.r(sample), sample, sample)

    def test_no_email_is_left_for_the_scanner(self):
        glue = GLUE + ('<', '"', '[', '+', '%', '0')
        samples = [pre + MAIL + post for pre in glue for post in ('', '.', '-x', ')', ',', '...', '1')]
        samples += [MAIL.replace('mail.', sub) for sub in ('a.b.c.', 'x-y.', 'xn--p1ai.', '1.2.')]
        samples += [MAIL.upper(), '_' + MAIL, MAIL.replace('.org', '.museum'), MAIL.replace('.org', '.c0m.org')]
        for sample in samples:
            if flagged(self.rules, 'email', sample):
                with self.subTest(sample=sample):
                    self.assertClean('email', sample)

    def test_no_ipv4_is_left_for_the_scanner(self):
        firsts = (0, 1, 8, 9, 10, 11, 100, 126, 127, 128, 168, 169, 172, 173, 191, 192, 193, 198, 199, 223, 224, 239, 240, 254, 255, 256, 300, 999)
        seconds = (0, 1, 2, 15, 16, 18, 19, 31, 32, 51, 64, 100, 127, 168, 254, 255, 256)
        samples = [dotted(a, b, c, 1) for a in firsts for b in seconds for c in (0, 2, 100, 256)]
        samples += [dotted('08', 8, 8, 8), dotted(8, '08', 8, 8), dotted(8, 8, 8, '008'), dotted('001', 2, 3, 4), dotted(1, 2, 3, 456)]
        samples += [pre + dotted(8, 8, 8, 8) + post for pre in ('', ' ', '/', '~', '-', '(', ':', '=') for post in ('', '.', '-', '/', ')', ':443', '....')]
        samples += [pre + dotted(100, 64, 0, 1) + post for pre in ('', ' ', '/', '(') for post in ('', '.', ')', ':80')]
        found = 0
        for sample in samples:
            if flagged(self.rules, 'ipv4-public', sample):
                found += 1
                with self.subTest(sample=sample):
                    self.assertClean('ipv4-public', sample)
        self.assertGreater(found, 1000)

    def test_scanner_flagged_addresses_the_kit_used_to_keep_are_redacted(self):
        for ip in (dotted(100, 64, 0, 1), dotted(100, 127, 1, 1), dotted(192, 0, 0, 1), dotted(198, 18, 0, 1), dotted(240, 0, 0, 1),
                   dotted(1, 2, 3, 456), dotted(256, 1, 1, 1), dotted('08', 8, 8, 8)):
            self.assertEqual(self.r('host ' + ip + ' up'), 'host <ip> up', ip)

    def test_the_kit_keeps_the_scanner_rules_it_mirrors(self):
        kit = load_kit()
        self.assertEqual(kit.SCANNED_HOME_RE.pattern, self.rules['home-path'].regex.pattern)
        self.assertEqual(kit.SCANNED_HOME_RE.flags & re.I, self.rules['home-path'].regex.flags & re.I)
        self.assertEqual(kit.SCANNED_IPV4_RE.pattern, self.rules['ipv4-public'].regex.pattern)
        self.assertEqual(tuple(a.pattern for a in kit.SCANNED_IPV4_ALLOW), tuple(a.pattern for a in self.rules['ipv4-public'].allow))
        self.assertEqual(tuple(a.flags & re.I for a in kit.SCANNED_IPV4_ALLOW), tuple(a.flags & re.I for a in self.rules['ipv4-public'].allow))

    def test_redaction_is_idempotent_on_everything_above(self):
        for sample in HOME_SAMPLES + [MAIL, dotted(8, 8, 8, 8), dotted(100, 64, 0, 1), dotted(1, 2, 3, 456)]:
            once = self.r(sample)
            self.assertEqual(self.r(once), once, sample)

    def test_a_global_ipv6_glued_to_a_tag_or_a_tilde_is_still_redacted(self):
        v6 = '2606:4700:4700::1111'
        self.assertEqual(self.r('<h>' + v6 + '</h>'), '<h><ip></h>')
        self.assertEqual(self.r('~' + v6), '~<ip>')
        self.assertEqual(self.r('<h>' + home(NAME, 'home', 'x')), '<h>~/x')

    def test_a_placeholder_never_opens_a_new_match_on_a_second_pass(self):
        # `<user>`, `<ip>` and `~` end a replacement; what follows them must not read as the start of a path or an address.
        samples = [home(NAME) + home(NAME, 'Users', 'x'), home(NAME, 'home', 'x', 'Users', '>') + home(NAME) + '<<',
                   dotted(100, 64, 0, 1) + '::7', home(NAME) + '::1a', MAIL + home(NAME, 'home', 'x'),
                   path('', 'tmp') + home(NAME, 'home', 'a') + home(NAME, 'home', 'b')]
        for sample in samples:
            once = self.r(sample)
            self.assertEqual(self.r(once), once, sample)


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
