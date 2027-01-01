"""Tests for scripts/privacy-check.py. Run: python3 -m unittest scripts/test_privacy_check.py"""
from __future__ import annotations

import importlib.util
import io
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('privacy_check', HERE / 'privacy-check.py')
pc = importlib.util.module_from_spec(spec)
sys.modules['privacy_check'] = pc
spec.loader.exec_module(pc)


class Repo:
    """A throwaway git repo with the real pattern file and an override dir."""

    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / 'repo'
        (self.root / 'scripts').mkdir(parents=True)
        shutil.copy(HERE / 'privacy-patterns.yaml', self.root / 'scripts' / 'privacy-patterns.yaml')
        subprocess.run(['git', 'init', '-q', str(self.root)], check=True)
        self.override = self.tmp / 'override'
        self.override.mkdir()

    def write(self, rel: str, text: str, base: Path | None = None) -> Path:
        path = (base or self.root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def run(self, *extra: str) -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out):
            code = pc.main(['--root', str(self.root), '--override', str(self.override), '--quotes-baseline', '', *extra])
        return code, out.getvalue()

    def close(self):
        shutil.rmtree(self.tmp)


class GenericPatterns(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()

    def tearDown(self):
        self.repo.close()

    def test_clean_tree_passes(self):
        self.repo.write('a.md', 'Use ~/.claude and 127.0.0.1 and dev@example.com\n')
        code, out = self.repo.run()
        self.assertEqual(code, 0, out)
        self.assertIn('0 finding(s)', out)

    def test_public_ip_fails(self):
        self.repo.write('a.md', 'deploy to 8.8.4.4 now\n')
        code, out = self.repo.run()
        self.assertEqual(code, 1)
        self.assertIn('a.md:1 [ipv4-public]', out)

    def test_documentation_ip_passes(self):
        self.repo.write('a.md', 'example host 203.0.113.7 and 192.168.1.2\n')
        self.assertEqual(self.repo.run()[0], 0)

    def test_real_email_fails_and_example_passes(self):
        self.repo.write('a.md', 'me@realmail.es\n')
        self.repo.write('b.md', 'me@example.org and noreply@anthropic.com\n')
        code, out = self.repo.run()
        self.assertEqual(code, 1)
        self.assertIn('a.md:1 [email]', out)
        self.assertNotIn('b.md', out)

    def test_uuid_real_fails_synthetic_passes(self):
        self.repo.write('a.md', 'org 3f2a9c1e-7b4d-4e8a-9c21-5d6e7f8a9b0c\n')
        self.repo.write('b.md', 'fixture 11111111-1111-1111-1111-111111111111\n')
        code, out = self.repo.run()
        self.assertEqual(code, 1)
        self.assertIn('a.md:1 [uuid]', out)
        self.assertNotIn('b.md', out)

    def test_home_path_fails_placeholder_passes(self):
        self.repo.write('a.md', 'see /home/alice/projects\n')
        self.repo.write('b.md', 'see /home/user/projects and /home/$USER and /Users/<name>\n')
        code, out = self.repo.run()
        self.assertEqual(code, 1)
        self.assertIn('a.md:1 [home-path]', out)
        self.assertNotIn('b.md', out)

    def test_dated_order_fails(self):
        self.repo.write('a.md', 'Orden del desarrollador del 2026-11-09: hazlo.\n')
        code, out = self.repo.run()
        self.assertEqual(code, 1)
        self.assertIn('[dated-order]', out)

    def test_dated_order_variants_fail(self):
        for text in ('Orden del desarrollador, 2026-11-08: x', 'corrección del desarrollador, 23-09-2026',
                     "Developer's order, 2026-11-08.", 'Órdenes del 2026-10-24 y del 2026-11-09',
                     'Order of 2026-11-19 (rule x): do it', 'see the incident of 21-11-2026'):
            with self.subTest(text=text):
                self.repo.write('a.md', text + '\n')
                self.assertIn('[dated-order', self.repo.run()[1])

    def test_word_order_without_a_date_passes(self):
        self.repo.write('a.md', 'Run the phases in order of priority, from 2026 onwards.\n')
        self.assertEqual(self.repo.run()[0], 0)

    def test_private_layer_cannot_be_allowlisted(self):
        self.repo.write('privacy-denylist.txt', 'acme-client\n', base=self.repo.override)
        self.repo.write('a.md', 'acme-client\n')
        self.repo.write('scripts/privacy-allow.yaml', 'allow:\n  - path: a.md\n    pattern: "*"\n    reason: x\n')
        self.assertEqual(self.repo.run()[0], 1)

    def test_file_names_and_symlink_targets_are_checked(self):
        self.repo.write('privacy-denylist.txt', 'acme-client\n', base=self.repo.override)
        self.repo.write('notes/acme-client-plan.md', 'clean\n')
        (self.repo.root / 'link').symlink_to('/home/alice/x')
        code, out = self.repo.run()
        self.assertEqual(code, 1)
        self.assertIn('(in the path)', out)
        self.assertIn('[home-path]', out)

    def test_secret_fails(self):
        self.repo.write('a.md', 'key sk-ant-abcdefghijklmnop\n')
        self.assertIn('[secret-anthropic]', self.repo.run()[1])

    def test_ignored_files_are_not_scanned(self):
        self.repo.write('.gitignore', 'local/\n')
        self.repo.write('local/a.md', 'me@realmail.es\n')
        self.assertEqual(self.repo.run()[0], 0)

    def test_allowlist_needs_reason_and_suppresses(self):
        self.repo.write('a.md', 'me@realmail.es\n')
        self.repo.write('scripts/privacy-allow.yaml',
                        'allow:\n  - path: a.md\n    pattern: email\n    reason: test fixture\n')
        self.assertEqual(self.repo.run()[0], 0)
        self.repo.write('scripts/privacy-allow.yaml', 'allow:\n  - path: a.md\n    pattern: email\n')
        with self.assertRaises(SystemExit):
            self.repo.run()

    def test_message_scope(self):
        msg = self.repo.write('msg.txt', 'Fix deploy to 8.8.4.4\n', base=self.repo.tmp)
        code, out = self.repo.run('--message', str(msg))
        self.assertEqual(code, 1)
        self.assertIn('commit message', out)

    def test_range_scope_scans_added_lines_and_messages(self):
        git = ['git', '-C', str(self.repo.root), '-c', 'user.name=t', '-c', 'user.email=t@example.com']
        self.repo.write('a.md', 'clean\n')
        subprocess.run([*git, 'add', '.'], check=True)
        subprocess.run([*git, 'commit', '-qm', 'base'], check=True)
        self.repo.write('a.md', 'clean\nnow 8.8.4.4\n')
        subprocess.run([*git, 'commit', '-qam', 'leak'], check=True)
        code, out = self.repo.run('--range', 'HEAD~1..HEAD')
        self.assertEqual(code, 1)
        self.assertIn('a.md:2 [ipv4-public]', out)


class PrivateLayer(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()

    def tearDown(self):
        self.repo.close()

    def test_denylist_term_is_reported_without_echoing_it(self):
        self.repo.write('privacy-denylist.txt', '# comment\nacme-client\n', base=self.repo.override)
        self.repo.write('a.md', 'built for ACME-CLIENT_v2\n')
        code, out = self.repo.run()
        self.assertEqual(code, 1)
        self.assertIn('private denylist entry #2', out)
        self.assertNotIn('acme', out.lower())

    def test_denylist_whole_word_only(self):
        self.repo.write('privacy-denylist.txt', 'zorb\n', base=self.repo.override)
        self.repo.write('a.md', 'zorbas and zorbing\n')
        self.assertEqual(self.repo.run()[0], 0)

    def test_regex_entry(self):
        self.repo.write('privacy-denylist.txt', r're:\bproj-\d+\b' + '\n', base=self.repo.override)
        self.repo.write('a.md', 'see proj-42\n')
        self.assertEqual(self.repo.run()[0], 1)

    def test_override_quote_is_denied(self):
        self.repo.write('files/rules/x.md', 'Order: «do not ever ship this on friday nights»\n', base=self.repo.override)
        self.repo.write('a.md', 'He said do not ever ship\nthis on Friday nights.\n')
        code, out = self.repo.run()
        self.assertEqual(code, 1)
        self.assertIn('[private-quote]', out)

    def test_quote_already_published_is_ignored(self):
        git = ['git', '-C', str(self.repo.root), '-c', 'user.name=t', '-c', 'user.email=t@example.com']
        self.repo.write('old.md', 'example phrase: «show me what we just applied here»\n')
        subprocess.run([*git, 'add', '.'], check=True)
        subprocess.run([*git, 'commit', '-qm', 'base'], check=True)
        subprocess.run([*git, 'tag', 'published'], check=True)
        self.repo.write('archive/x.md', '«show me what we just applied here»\n', base=self.repo.override)
        self.assertEqual(self.repo.run()[0], 1)
        self.assertEqual(self.repo.run('--quotes-baseline', 'published')[0], 0)

    def test_require_private_without_denylist_exits_2(self):
        self.assertEqual(self.repo.run('--require-private')[0], 2)


class Shortcuts(unittest.TestCase):
    """The speed shortcuts must not lose a finding: each test is a way one of them could."""

    def setUp(self):
        self.repo = Repo()

    def tearDown(self):
        self.repo.close()

    def deny(self, *entries: str) -> None:
        self.repo.write('privacy-denylist.txt', '\n'.join(entries) + '\n', base=self.repo.override)

    def raw(self, rel: str, data: bytes) -> None:
        (self.repo.root / rel).write_bytes(data)

    def found(self, *extra: str) -> list[str]:
        return [line for line in self.repo.run(*extra)[1].splitlines() if line.startswith('ERROR ')]

    def git(self, *args: str) -> None:
        subprocess.run(['git', '-C', str(self.repo.root), '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args],
                       check=True, capture_output=True)

    def test_fold_covers_every_character_ignorecase_takes_for_ascii(self):
        every = ''.join(map(chr, range(sys.maxunicode + 1)))
        for code in range(128):
            for match in re.finditer(re.escape(chr(code)), every, re.IGNORECASE):
                self.assertEqual(pc.fold(match.group(0)), chr(code).lower(), hex(ord(match.group(0))))

    def test_fold_and_normalize_keep_lines_and_spaces(self):
        for code in range(sys.maxunicode + 1):
            text = f'a{chr(code)}b'
            self.assertEqual(len(pc.fold(text).splitlines()), len(text.splitlines()), hex(code))
            self.assertEqual(pc.normalize(text), re.sub(r'\s+', ' ', text).strip().lower(), hex(code))

    def test_required_literals_are_only_what_every_match_holds(self):
        cases = {
            r'^zorb-\d+$': ('zorb-',), r'(?<![a-z])Zorb(?!x)': ('zorb',), r'(?:zorb)?-plan': ('-plan',),
            r'(?:zorb|quux)\d': ('quux', 'zorb'), r'(?:zorb|\d+)': None, r'(?=zorb)\w+': None,
            r'(?:ab){2,}': ('ab',), r'x*': None, r'Zórbal': ('rbal',), r'[Zz]orb': ('orb',),
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                self.assertEqual(pc.literals_of(re.compile(source, re.IGNORECASE)), expected)

    def test_first_and_last_line_and_every_line_break(self):
        self.deny('zorblax')
        breaks = ('\n', '\r\n', '\r', '\x0b', '\x0c', '\x1c', '\x85', '\u2028', '\u2029')
        for n, brk in enumerate(breaks):
            self.raw(f'f{n}.md', f'zorblax{brk}clean{brk}zorblax'.encode())
        got = self.found()
        for n in range(len(breaks)):
            self.assertEqual([x.split()[1] for x in got if f' f{n}.md:' in x], [f'f{n}.md:1', f'f{n}.md:3'], repr(breaks[n]))

    def test_anchors_and_lookarounds_work_on_the_single_line(self):
        self.deny(r're:^zorb\d$', r're:quux(?!\s)', r're:(?<!\s)flim', r're:\Aplugh\Z', r're:\d{3}')
        self.repo.write('a.md', 'clean\nzorb1\nquux\nflim\nplugh\nclean 123\n')
        self.assertEqual([x.split()[1] + ' ' + x.split()[-1] for x in self.found() if ' a.md:' in x],
                         ['a.md:2 #1', 'a.md:3 #2', 'a.md:4 #3', 'a.md:5 #4', 'a.md:6 #5'])

    def test_case_accents_and_special_foldings(self):
        self.deny('kiss-ink', 'Zórbal Quux', 'ñandu')
        self.repo.write('a.md', 'KISS-INK\n\u212ai\u017f\u017f-\u0131nk\nK\u0130SS-INK\nZÓRBAL QUUX\nÑANDU\n')
        self.repo.write('b.md', 'Zo\u0301rbal Quux\nn\u0303andu\nZórbal\nQuux\n')
        got = self.found()
        self.assertEqual([x.split()[1] for x in got], [f'a.md:{n}' for n in range(1, 6)], got)

    def test_order_within_a_line_and_across_lines(self):
        self.deny('zorblax', 'quux')
        self.repo.write('a.md', 'quux zorblax 8.8.4.4 8.8.8.8 me@realmail.es\nzorblax\n')
        self.assertEqual([x.split(' ', 2)[2] for x in self.found()], [
            "[ipv4-public] matches '8.8.4.4'", "[ipv4-public] matches '8.8.8.8'", "[email] matches 'me@realmail.es'",
            '[private] matches private denylist entry #1', '[private] matches private denylist entry #2',
            '[private] matches private denylist entry #1'])

    def test_allowlisted_hit_does_not_hide_its_neighbour(self):
        self.repo.write('a.md', 'keep@realmail.es other@realmail.es\n')
        self.repo.write('scripts/privacy-allow.yaml',
                        'allow:\n  - path: a.md\n    pattern: email\n    match: "^keep@"\n    reason: fixture\n')
        self.assertEqual(self.found(), ["ERROR a.md:1 [email] matches 'other@realmail.es'"])

    def test_quote_found_inside_longer_words_and_across_lines(self):
        self.repo.write('files/x.md', '«zorb quux flim plugh wibble»\n', base=self.repo.override)
        self.repo.write('a.md', 'prezorb quux\r\n\tFLIM   plugh\u2028wibbles\n')
        self.assertEqual(len(self.found()), 1)
        self.repo.write('old.md', 'xzorb quux flim plugh wibbley\n')
        self.git('add', 'old.md')
        self.git('commit', '-qm', 'base')
        self.assertEqual(self.found('--quotes-baseline', 'HEAD'), [])

    def test_staged_reads_the_index_not_the_tree(self):
        self.deny('zorblax')
        self.repo.write('gone.md', 'zorblax\n')
        self.repo.write('old name.md', 'zorblax\nsame\nsame\nsame\nsame\n')
        self.git('add', '.')
        self.git('commit', '-qm', 'base')
        self.git('rm', '-q', 'gone.md')
        self.git('mv', 'old name.md', 'new "name".md')
        self.repo.write('with space.md', 'clean\nzorblax\n')
        self.raw('empty.md', b'')
        self.raw('blob.bin', b'\0zorblax\n')
        self.raw('latin.md', b'caf\xe9 zorblax\n')
        (self.repo.root / 'link').symlink_to('/home/alice/x')
        self.git('add', '.')
        self.repo.write('with space.md', 'clean now\n')
        self.assertEqual([x.split(' [')[0] for x in self.found('--staged')],
                         ['ERROR latin.md:1', 'ERROR link:1', 'ERROR new "name".md:1', 'ERROR with space.md:2'])


class DeclaredExceptions(unittest.TestCase):
    """The exceptions this repository declares must name their fixture exactly, not a class of values."""

    def test_a_home_path_exception_names_one_literal_path_and_lets_no_other_user_through(self):
        import yaml
        entries = yaml.safe_load((HERE / 'privacy-allow.yaml').read_text(encoding='utf-8'))['allow']
        home = [e for e in entries if e.get('pattern') == 'home-path' and e.get('match')]
        self.assertTrue(home, 'a declared home-path exception with a match')
        for entry in home:
            self.assertRegex('/home/usuario', entry['match'])
            for other in ('/home/abcdefg', '/home/someone', '/home/ana', '/home/usuarios'):
                self.assertIsNone(re.search(entry['match'], other), f'{entry["match"]} lets {other} through')


if __name__ == '__main__':
    unittest.main()
