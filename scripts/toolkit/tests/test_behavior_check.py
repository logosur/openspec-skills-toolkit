"""The behaviour-contract checker on throwaway git repositories: what it finds, how it compares with a base, how a waiver
counts only with the developer's approval, and how `run` treats a skipped test.

Run:  python3 -m unittest scripts.toolkit.tests.test_behavior_check -v
"""
import io
import json
import os
import shutil
import subprocess
import tempfile
import textwrap
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from scripts.toolkit import behavior_check as bc

GIT_ENV = {'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_SYSTEM': os.devnull}
TESTS = textwrap.dedent('''\
    import unittest


    class Base(unittest.TestCase):
        def test_inherited(self):
            self.assertTrue(True)


    class Probe(Base):
        def test_one(self):
            self.assertEqual(1, 1)
            self.assertTrue(True)
            self.assertIn(1, [1])
            self.assertFalse(False)

        def test_two(self):
            self.assertEqual(2, 2)
    ''')


class Repo(unittest.TestCase):
    """A git repository with a registry, a test file and a base commit on `main`."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='behavior-check-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / 'repo'
        self.home = self.tmp / 'home'
        self.home.mkdir()
        self.pkg = 'bcprobe_' + uuid.uuid4().hex[:8]   # an importable, unique top-level package for `run`
        self.test_rel = f'{self.pkg}/test_probe.py'
        patcher = mock.patch.dict(os.environ, dict(GIT_ENV, HOME=str(self.home)))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.git('init', '-q', '-b', 'main', str(self.root), cwd=self.tmp)
        self.write(self.test_rel, TESTS)
        self.registry(self.behaviors())
        self.write(f'{bc.REGISTRY_REL}/waivers.yaml', 'waivers: []\n')
        self.commit('base')

    def git(self, *args, cwd=None):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args],
                              cwd=cwd or self.root, check=True, capture_output=True, text=True).stdout

    def commit(self, msg):
        self.git('add', '-A')
        self.git('commit', '-q', '--allow-empty', '-m', msg)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def behaviors(self, **over):
        items = {'PB-ONE': [f'{self.test_rel}::Probe::test_one'],
                 'PB-TWO': [f'{self.test_rel}::Probe::test_two', f'{self.test_rel}::Probe::test_inherited']}
        items.update(over)
        return {k: v for k, v in items.items() if v is not None}

    def registry(self, behaviors, name='probe', paths=('src/**',)):
        lines = [f'contract: {name}', 'summary: probe', 'paths: [' + ', '.join(f'"{p}"' for p in paths) + ']',
                 'behaviors:']
        for bid, tests in behaviors.items():
            lines += [f'  - id: {bid}', f'    statement: {bid} holds', '    since: "2026-12-11"', '    tests:']
            lines += [f'      - "{t}"' for t in tests] or ['      []']
            if not tests:
                lines[-2] = '    tests: []'
                lines.pop()
        self.write(f'{bc.REGISTRY_REL}/{name}.yaml', '\n'.join(lines) + '\n')

    def branch(self):
        self.git('checkout', '-q', '-b', 'change')

    def check(self, base='main', strict=True):
        since = bc.merge_base(self.root, base) if base else None
        return bc.check(bc.Tree(self.root), bc.Tree(self.root, since) if since else None, strict)

    def reds(self, findings):
        return [f.text for f in findings if f.level == 'RED']

    def cli(self, *argv, presence=None):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            code = bc.main(list(argv), root=self.root, presence=presence)
        return code, out.getvalue()


class StaticChecks(Repo):
    def test_a_registry_whose_tests_exist_and_run_is_green(self):
        self.assertEqual(self.reds(self.check(base=None)), [])
        code, out = self.cli('check')
        self.assertEqual(code, 0, out)
        self.assertIn('GREEN contracts=1 behaviors=2', out)

    def test_a_behaviour_without_tests_is_red(self):
        self.registry(self.behaviors(**{'PB-THREE': []}))
        self.assertTrue(any('no test protects it' in r for r in self.reds(self.check(base=None))))

    def test_a_missing_file_class_or_method_is_red(self):
        self.registry(self.behaviors(**{'PB-THREE': [f'{self.pkg}/test_gone.py::Probe::test_x',
                                                     f'{self.test_rel}::Nobody::test_one',
                                                     f'{self.test_rel}::Probe::test_nothing',
                                                     'not a test id']}))
        reds = self.reds(self.check(base=None))
        self.assertEqual(len(reds), 4, reds)
        self.assertTrue(any('no such file' in r for r in reds))
        self.assertTrue(any('no class Nobody' in r for r in reds))
        self.assertTrue(any('no method test_nothing' in r for r in reds))

    def test_a_method_inherited_from_a_class_in_the_same_file_resolves(self):
        info = bc.TestIndex(bc.Tree(self.root)).info(f'{self.test_rel}::Probe::test_inherited')
        self.assertTrue(info.exists)
        self.assertEqual(info.asserts, 1)

    def test_a_skipped_or_expected_failure_test_is_red_and_a_conditional_skip_warns(self):
        self.write(self.test_rel, TESTS + textwrap.dedent('''

            @unittest.skip('later')
            class Skipped(unittest.TestCase):
                def test_a(self):
                    self.assertTrue(True)


            class Mixed(unittest.TestCase):
                @unittest.skipIf(True, 'never')
                def test_b(self):
                    self.assertTrue(True)

                @unittest.expectedFailure
                def test_c(self):
                    self.assertTrue(False)

                def test_d(self):
                    self.skipTest('off')

                def test_e(self):
                    if os.environ.get('X'):
                        self.skipTest('only sometimes')
                    self.assertTrue(True)
            '''))
        ids = [f'{self.test_rel}::{c}' for c in ('Skipped::test_a', 'Mixed::test_b', 'Mixed::test_c', 'Mixed::test_d',
                                                  'Mixed::test_e')]
        self.registry(self.behaviors(**{'PB-SKIP': ids}))
        findings = self.check(base=None)
        reds = self.reds(findings)
        self.assertEqual(len(reds), 4, reds)
        self.assertEqual(sum('expected failure' in r for r in reds), 1)
        warns = [f.text for f in findings if f.level == 'WARN']
        self.assertEqual(len(warns), 1, warns)
        self.assertIn('Mixed::test_e', warns[0])

    def test_malformed_registries_are_red(self):
        self.write(f'{bc.REGISTRY_REL}/broken.yaml', 'contract: [\n')
        self.write(f'{bc.REGISTRY_REL}/other.yaml', 'contract: wrong\nsummary: x\npaths: ["a"]\nextra: 1\nbehaviors:\n'
                   '  - id: lower-case\n    statement: s\n    since: "x"\n    tests: []\n'
                   f'  - id: PB-ONE\n    statement: s\n    since: "x"\n    tests: ["{self.test_rel}::Probe::test_one"]\n')
        reds = '\n'.join(self.reds(self.check(base=None)))
        for needle in ('not valid YAML', 'must be named wrong.yaml', 'unknown keys', 'upper case words',
                       'PB-ONE is already used'):
            self.assertIn(needle, reds)


class DiffWithTheBase(Repo):
    def test_a_removed_behaviour_is_red(self):
        self.branch()
        self.registry(self.behaviors(**{'PB-TWO': None}))
        self.commit('drop')
        reds = self.reds(self.check())
        self.assertEqual(len(reds), 1, reds)
        self.assertIn('the behaviour disappeared', reds[0])
        self.assertIn('PB-TWO holds', reds[0])
        code, out = self.cli('check', '--base', 'main')
        self.assertEqual(code, 1, out)

    def test_a_removed_contract_file_is_red_for_each_of_its_behaviours(self):
        self.branch()
        (self.root / bc.REGISTRY_REL / 'probe.yaml').unlink()
        self.commit('drop all')
        reds = self.reds(self.check())
        self.assertEqual(len(reds), 2, reds)
        self.assertTrue(all('its contract file is gone' in r for r in reds))

    def test_a_test_dropped_from_a_behaviour_is_red(self):
        self.branch()
        self.registry(self.behaviors(**{'PB-TWO': [f'{self.test_rel}::Probe::test_two']}))
        self.commit('drop a test')
        reds = self.reds(self.check())
        self.assertEqual(len(reds), 1, reds)
        self.assertIn('lost its test', reds[0])
        self.assertIn('test_inherited', reds[0])

    def test_a_test_renamed_away_is_red(self):
        self.branch()
        self.write(self.test_rel, TESTS.replace('def test_two', 'def test_renamed'))
        self.commit('rename')
        reds = self.reds(self.check())
        self.assertTrue(any('no method test_two' in r for r in reds), reds)

    def test_assertions_removed_wholesale_are_red_and_a_small_drop_warns(self):
        self.branch()
        gutted = TESTS.replace("""        self.assertTrue(True)
        self.assertIn(1, [1])
        self.assertFalse(False)
""", '').replace("        self.assertEqual(2, 2)\n", '        pass\n')
        self.write(self.test_rel, gutted)
        self.commit('gut')
        reds = self.reds(self.check())
        self.assertEqual(len(reds), 2, reds)
        self.assertTrue(any('test_one: its assertions went from 4 to 1' in r for r in reds), reds)
        self.assertTrue(any('test_two: its assertions went from 1 to 0' in r for r in reds), reds)
        self.write(self.test_rel, TESTS.replace('        self.assertFalse(False)\n', ''))
        self.commit('trim one')
        findings = self.check()
        self.assertEqual(self.reds(findings), [])
        self.assertTrue(any(f.level == 'WARN' and 'from 4 to 3' in f.text for f in findings))

    def test_the_base_is_the_merge_base_so_later_work_on_main_is_not_a_removal(self):
        self.branch()
        self.write('src/a.txt', 'x')
        self.commit('work')
        self.git('checkout', '-q', 'main')
        self.registry(self.behaviors(**{'PB-NEW': [f'{self.test_rel}::Probe::test_two']}))
        self.commit('main adds a behaviour')
        self.git('checkout', '-q', 'change')
        self.assertEqual(self.reds(self.check()), [])

    def test_a_base_that_does_not_exist_is_an_error_never_a_pass(self):
        code, out = self.cli('check', '--base', 'origin/nowhere')
        self.assertEqual(code, 2)
        self.assertIn('not found', out)


class Waivers(Repo):
    def remove_two_with_a_waiver(self, statement='PB-TWO holds', order='quítalo'):
        self.branch()
        self.registry(self.behaviors(**{'PB-TWO': None}))
        tests = [f'{self.test_rel}::Probe::test_two', f'{self.test_rel}::Probe::test_inherited']
        waiver = {'id': 'W-1', 'contract': 'probe', 'behavior': 'PB-TWO', 'what': 'behavior', 'reason': 'obsolete',
                  'order': order, 'statement': statement, 'tests': tests}
        self.write(f'{bc.REGISTRY_REL}/waivers.yaml', json.dumps({'waivers': [waiver]}))
        self.commit('drop with waiver')
        return waiver

    def present(self):
        return True, 30

    def absent(self):
        return False, 'el desarrollador no ha escrito en esta sesión'

    def test_an_unapproved_waiver_is_red_on_the_machine_and_unverified_in_the_cloud(self):
        self.remove_two_with_a_waiver()
        reds = self.reds(self.check())
        self.assertEqual(len(reds), 1, reds)
        self.assertIn('is not approved by the developer', reds[0])
        cloud = self.check(strict=False)
        self.assertEqual(self.reds(cloud), [])
        self.assertTrue(any(f.level == 'UNVERIFIED' for f in cloud))

    def test_approve_needs_his_presence_and_then_the_removal_is_waived(self):
        self.remove_two_with_a_waiver()
        code, out = self.cli('approve', 'W-1', '--note', 'quítalo', presence=self.absent)
        self.assertEqual(code, 1, out)
        self.assertIn('only the developer approves', out)
        self.assertFalse(bc.approvals_path().exists())
        code, out = self.cli('approve', 'W-1', '--note', ' ', presence=self.present)
        self.assertEqual(code, 1, out)
        code, out = self.cli('approve', 'W-1', '--note', 'quítalo', presence=self.present)
        self.assertEqual(code, 0, out)
        self.assertTrue(str(bc.approvals_path()).startswith(str(self.home)))
        findings = self.check()
        self.assertEqual(self.reds(findings), [])
        self.assertTrue(any(f.level == 'WAIVED' and 'quítalo' in f.text for f in findings))

    def test_an_approval_does_not_survive_a_change_of_the_waiver(self):
        waiver = self.remove_two_with_a_waiver()
        self.cli('approve', 'W-1', '--note', 'quítalo', presence=self.present)
        waiver['reason'] = 'something else'
        self.write(f'{bc.REGISTRY_REL}/waivers.yaml', json.dumps({'waivers': [waiver]}))
        self.assertEqual(len(self.reds(self.check())), 1)

    def test_a_behaviour_waiver_must_copy_what_it_removes(self):
        self.remove_two_with_a_waiver(statement='something else')
        reds = self.reds(self.check(strict=False))
        self.assertEqual(len(reds), 1, reds)
        self.assertIn('does not copy the statement', reds[0])

    def test_waive_writes_an_entry_that_copies_the_base(self):
        self.branch()
        self.registry(self.behaviors(**{'PB-TWO': None}))
        self.commit('drop')
        code, out = self.cli('waive', '--contract', 'probe', '--behavior', 'PB-TWO', '--reason', 'obsolete',
                             '--order', 'quítalo', '--base', 'main')
        self.assertEqual(code, 0, out)
        reds = self.reds(self.check())
        self.assertEqual(len(reds), 1, reds)
        self.assertIn('not approved by the developer', reds[0])
        self.assertEqual(self.reds(self.check(strict=False)), [])


class WaiverAgainstBothBases(Repo):
    """A removal is compared with a commit, which keeps the order of the registry, and with the record of the last
    install, which is written sorted. One waiver has to answer to both, whatever the order, and to nothing else."""

    def setUp(self):
        super().setUp()
        self.tests = [f'{self.test_rel}::Probe::test_two', f'{self.test_rel}::Probe::test_inherited']
        self.assertNotEqual(self.tests, sorted(self.tests))
        self.target = self.tmp / 'target'
        bc.record_snapshot(self.target, bc.install_gate(self.target, self.root)[1], 'v1')
        self.branch()
        self.registry(self.behaviors(**{'PB-TWO': None}))

    def waiver(self, approved=True, **over):
        entry = {'id': 'W-1', 'contract': 'probe', 'behavior': 'PB-TWO', 'what': 'behavior', 'reason': 'obsolete',
                 'order': 'remove it', 'statement': 'PB-TWO holds', 'tests': self.tests, **over}
        self.write(f'{bc.REGISTRY_REL}/waivers.yaml', json.dumps({'waivers': [entry]}))
        if approved:
            code, out = self.cli('approve', 'W-1', '--note', 'remove it', presence=lambda: (True, 1))   # throwaway HOME
            self.assertEqual(code, 0, out)

    def both(self):
        return {'commit': self.check(), 'last install': bc.install_gate(self.target, self.root)[0]}

    def assertRefused(self, why):
        for base, findings in self.both().items():
            with self.subTest(base=base):
                reds = self.reds(findings)
                self.assertEqual(len(reds), 1, reds)
                self.assertIn(why, reds[0])
                self.assertFalse([f for f in findings if f.level == 'WAIVED'])

    def test_an_approved_removal_passes_both_whatever_the_order_of_its_tests(self):
        for tests in (self.tests, sorted(self.tests)):
            self.waiver(tests=tests)
            for base, findings in self.both().items():
                with self.subTest(base=base, tests=tests):
                    self.assertEqual(self.reds(findings), [])
                    self.assertEqual([f.behavior for f in findings if f.level == 'WAIVED'], ['PB-TWO'])

    def test_any_other_difference_in_the_tests_is_still_refused(self):
        two, inherited = self.tests
        for name, tests in {'one fewer': [two], 'none': [], 'one more': [*self.tests, f'{self.test_rel}::Probe::test_one'],
                            'one repeated': [two, inherited, two], 'one for another': [two, two],
                            'not a name': [two, inherited, 7]}.items():
            with self.subTest(name):
                self.waiver(tests=tests)
                self.assertRefused('does not copy the statement and tests')

    def test_another_statement_is_still_refused(self):
        self.waiver(statement='PB-TWO holds, mostly')
        self.assertRefused('does not copy the statement and tests')

    def test_without_an_approval_it_is_still_refused(self):
        self.waiver(approved=False)
        self.assertRefused('is not approved by the developer')

    def test_the_approval_of_another_text_is_still_refused(self):
        self.waiver(reason='another reason')
        self.waiver(approved=False)
        self.assertRefused('is not approved by the developer')
        self.waiver(tests=sorted(self.tests))      # the order does not matter to the base; his approval is of one text
        self.waiver(approved=False)
        self.assertRefused('is not approved by the developer')


class RunAndSelection(Repo):
    def test_a_change_selects_every_contract_whose_paths_tests_or_registry_it_touches(self):
        reg = bc.load_registry(bc.Tree(self.root))
        self.assertEqual(bc.contracts_touched(reg, ['src/x/y.py']), ['probe'])
        self.assertEqual(bc.contracts_touched(reg, [self.test_rel]), ['probe'])
        self.assertEqual(bc.contracts_touched(reg, [f'{bc.REGISTRY_REL}/probe.yaml']), ['probe'])
        self.assertEqual(bc.contracts_touched(reg, ['docs/other.md']), [])

    def test_run_passes_when_every_test_passes_and_fails_on_a_skip(self):
        with mock.patch('sys.path', [str(self.root)] + __import__('sys').path), redirect_stderr(io.StringIO()):
            ok = bc.run_tests([f'{self.test_rel}::Probe::test_one', f'{self.test_rel}::Probe::test_inherited'],
                              self.root)
            self.assertTrue(ok)
            self.write(self.test_rel, TESTS.replace("    def test_two(self):\n",
                                                    "    def test_two(self):\n        self.skipTest('x')\n"))
            for name in list(__import__('sys').modules):
                if name.startswith(self.pkg):
                    del __import__('sys').modules[name]
            self.assertFalse(bc.run_tests([f'{self.test_rel}::Probe::test_two'], self.root))

    def test_the_contract_tests_of_several_files_run_in_parts_and_one_bad_part_is_red(self):
        other, last = (f'{self.test_rel[:-3]}_{name}.py' for name in ('other', 'last'))
        body = 'import os, unittest\nclass P(unittest.TestCase):\n    def test_a(self): %s\n'
        ids = [f'{self.test_rel}::Probe::test_one', f'{other}::P::test_a', f'{last}::P::test_a']
        self.write(last, body % 'pass')
        for how, ok, said in (('pass', True, '3 of 3 files passed'), ('self.fail("no")', False, '(failed)'),
                              ('self.skipTest("x")', False, '(failed)'),
                              ('os._exit(0)', False, 'left before its tests ended (exit 0)')):
            with self.subTest(how):
                self.write(other, body % how)
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    self.assertEqual(bc.run_in_parts(ids, self.root), ok)
                self.assertIn(said, out.getvalue())
                self.assertEqual(err.getvalue().count('=== '), 3, err.getvalue())
                if not ok:
                    self.assertIn(f'2 of 3 files passed their contract tests: not {other} (', out.getvalue())

    def test_run_goes_in_parts(self):
        with mock.patch.object(bc, 'run_in_parts', return_value=False) as parts:
            self.assertEqual(self.cli('run', '--all')[0], 1)
        self.assertEqual(len(parts.call_args.args[0]), 3)

    def test_run_reads_how_the_tests_ended_in_a_run_that_was_recorded(self):
        record, name = self.tmp / 'record.json', f'{self.pkg}.test_probe.Probe.'
        passed = {name + test: 'passed' for test in ('test_one', 'test_two', 'test_inherited')}

        def read(tests):
            record.write_text(json.dumps({'tests': tests}))
            return self.cli('run', '--all', '--ran', str(record))
        with mock.patch.object(bc, 'run_tests', side_effect=AssertionError('they already ran')):
            code, out = read(passed)
            self.assertEqual(code, 0, out)
            self.assertIn('3 of 3 contract tests passed in the recorded run', out)
            for how in ('failed', 'skipped', 'expected failure', 'unexpected success'):
                code, out = read({**passed, name + 'test_two': how})
                self.assertEqual(code, 1, out)
                self.assertIn(f'FAIL: {self.test_rel}::Probe::test_two: {how} (a contract test must run and pass)', out)
                self.assertEqual(out.splitlines()[-1], 'FAILED (failures=1)')
            del passed[name + 'test_one']
            code, out = read(passed)
            self.assertEqual(code, 1, out)
            self.assertIn('Probe::test_one: not run', out)
            record.write_text('')                          # the run was cut before it wrote it
            code, out = self.cli('run', '--all', '--ran', str(record))
            self.assertEqual(code, 1, out)
            self.assertIn('is not a record of a run', out)


class InstallSnapshot(Repo):
    def test_the_install_gate_compares_with_what_the_last_install_recorded(self):
        target = self.tmp / 'target'
        findings, inventory = bc.install_gate(target, self.root)
        self.assertEqual(self.reds(findings), [])
        bc.record_snapshot(target, inventory, 'v1')
        self.registry(self.behaviors(**{'PB-ONE': None}))
        findings, _ = bc.install_gate(target, self.root)
        reds = self.reds(findings)
        self.assertEqual(len(reds), 1, reds)
        self.assertIn('since the last install', reds[0])

    def test_without_a_snapshot_only_the_static_checks_run(self):
        self.registry(self.behaviors(**{'PB-ONE': None}))
        findings, inventory = bc.install_gate(self.tmp / 'fresh', self.root)
        self.assertEqual(self.reds(findings), [])
        self.assertEqual(sorted(inventory['contracts']['probe']['behaviors']), ['PB-TWO'])


OTHER = textwrap.dedent('''\
    import unittest


    class Other(unittest.TestCase):
        def test_a(self):
            self.assertEqual(1, 1)
            self.assertTrue(True)
            self.assertIn(1, [1])
            self.assertFalse(False)

        def test_b(self):
            self.assertEqual(2, 2)
            self.assertTrue(True)

        def test_c(self):
            self.assertTrue(True)


    class Mixin:
        def test_not_run_by_itself(self):
            self.assertTrue(True)
    ''')


class SuiteRepo(Repo):
    """The same repository with the test files in a package the suite roots name (`<pkg>/`), and an unregistered file."""

    def setUp(self):
        super().setUp()
        self.roots = (f'{self.pkg}/',)
        self.other_rel = f'{self.pkg}/test_other.py'
        self.write(f'{self.pkg}/__init__.py', '')
        self.write(self.other_rel, OTHER)
        self.commit('package')

    def suite_check(self, base='main', strict=True, stats=None):
        since = bc.merge_base(self.root, base) if base else None
        return bc.check(bc.Tree(self.root), bc.Tree(self.root, since) if since else None, strict, stats, self.roots)

    def suite_reds(self, findings):
        return [f.text for f in findings if f.level == 'RED' and f.contract == 'suite']

    def inventory(self, rev=None):
        return bc.suite_inventory(bc.Tree(self.root, rev), roots=self.roots)


class SuiteInventory(SuiteRepo):
    def test_the_inventory_of_the_working_tree_and_of_a_commit_agree(self):
        ids = sorted(f'{self.pkg}/test_{f}' for f in (
            'other.py::Other::test_a', 'other.py::Other::test_b', 'other.py::Other::test_c',
            'probe.py::Base::test_inherited', 'probe.py::Probe::test_inherited', 'probe.py::Probe::test_one',
            'probe.py::Probe::test_two'))
        working, commit = self.inventory(), self.inventory('HEAD')
        self.assertEqual(sorted(working.tests), ids)
        self.assertEqual(sorted(commit.tests), ids)
        self.assertEqual({k: (v.asserts, v.status) for k, v in working.tests.items()},
                         {k: (v.asserts, v.status) for k, v in commit.tests.items()})
        self.assertEqual(working.tests[f'{self.pkg}/test_probe.py::Probe::test_one'].asserts, 4)
        self.assertEqual(working.broken, set())

    def test_it_follows_what_unittest_discover_finds(self):
        self.write(f'{self.pkg}/helper.py', OTHER)                    # not test*.py
        self.write(f'{self.pkg}/data/test_fixture.py', OTHER)         # a folder that is not a package
        self.write(f'{self.pkg}/sub/__init__.py', '')
        self.write(f'{self.pkg}/sub/test_deep.py', OTHER)             # a package inside: found
        self.write(f'{self.pkg}/__pycache__/test_cached.py', OTHER)
        self.commit('more files')
        for rev in (None, 'HEAD'):
            paths = {t.split('::')[0] for t in self.inventory(rev).tests}
            self.assertEqual(paths, {self.test_rel, self.other_rel, f'{self.pkg}/sub/test_deep.py'}, rev)

    def test_a_file_root_and_a_missing_one(self):
        suite = bc.suite_inventory(bc.Tree(self.root), roots=(self.test_rel, 'nowhere/test_none.py'))
        self.assertEqual(len(suite.tests), 4)

    def test_status_and_assertions_are_read_from_the_code(self):
        self.write(self.other_rel, OTHER + textwrap.dedent('''

            class Marked(unittest.TestCase):
                @unittest.skip('later')
                def test_s(self):
                    self.assertTrue(True)

                @unittest.expectedFailure
                def test_x(self):
                    self.assertTrue(False)

                def test_m(self):
                    if os.environ.get('X'):
                        self.skipTest('sometimes')
                    self.assertTrue(True)
            '''))
        tests = self.inventory().tests
        status = {k.split('::', 1)[1]: v.status for k, v in tests.items() if k.startswith(self.other_rel)}
        self.assertEqual(status['Marked::test_s'], 'skipped')
        self.assertEqual(status['Marked::test_x'], 'xfail')
        self.assertEqual(status['Marked::test_m'], 'may-skip')
        self.assertEqual(status['Other::test_a'], 'ok')
        self.assertNotIn('Mixin::test_not_run_by_itself', status)

    def test_reading_a_commit_does_not_run_one_git_show_per_file(self):
        calls = []
        real = bc.subprocess.run

        def spy(cmd, *a, **kw):
            calls.append(cmd)
            return real(cmd, *a, **kw)

        with mock.patch.object(bc.subprocess, 'run', spy):
            self.assertEqual(len(self.inventory('HEAD').tests), 7)
        verbs = [c[3] if len(c) > 3 else '' for c in calls]
        self.assertNotIn('show', verbs)
        self.assertEqual(verbs.count('cat-file'), 1)
        self.assertEqual(verbs.count('ls-tree'), 1)

    def test_a_file_that_does_not_parse_is_listed_as_broken(self):
        self.write(self.other_rel, 'def broken(:\n')
        suite = self.inventory()
        self.assertEqual(suite.broken, {self.other_rel})
        self.assertFalse(any(t.startswith(self.other_rel) for t in suite.tests))

    def test_the_real_roots_are_the_ones_the_cloud_full_suite_runs(self):
        from scripts.toolkit.paths import REPO_ROOT
        full = (REPO_ROOT / 'scripts/cloud/full-suite.sh').read_text()
        for root in bc.SUITE_ROOTS:
            self.assertIn(root.rstrip('/'), full)
        self.assertIn('discover -s scripts/toolkit/tests -t .', full)


class SuiteRatchet(SuiteRepo):
    def red_ids(self, findings, kind):
        return sorted(f.test for f in findings if f.level == 'RED' and f.kind == kind)

    def test_a_deleted_test_is_red(self):
        self.branch()
        self.write(self.other_rel, OTHER.replace('    def test_c(self):\n        self.assertTrue(True)\n', ''))
        self.commit('drop test_c')
        findings = self.suite_check()
        self.assertEqual(self.red_ids(findings, 'suite-test'), [f'{self.other_rel}::Other::test_c'])
        self.assertIn('the test is gone', self.suite_reds(findings)[0])

    def test_a_deleted_file_loses_each_of_its_tests(self):
        self.branch()
        (self.root / self.other_rel).unlink()
        self.commit('drop the file')
        self.assertEqual(len(self.red_ids(self.suite_check(), 'suite-test')), 3)

    def test_a_test_that_moved_to_another_file_is_only_a_warning(self):
        self.branch()
        (self.root / self.other_rel).unlink()
        self.write(f'{self.pkg}/test_moved.py', OTHER)
        self.commit('move the file')
        findings = self.suite_check()
        self.assertEqual(self.suite_reds(findings), [])
        moved = [f.text for f in findings if f.level == 'WARN' and 'moved to' in f.text]
        self.assertEqual(len(moved), 3, moved)
        self.assertIn(f'moved to {self.pkg}/test_moved.py', moved[0])

    def test_a_moved_test_that_lost_half_its_assertions_is_gone(self):
        self.branch()
        (self.root / self.other_rel).unlink()
        self.write(f'{self.pkg}/test_moved.py', OTHER.replace('self.assertIn(1, [1])\n', '')
                   .replace('self.assertFalse(False)\n', '').replace('self.assertTrue(True)\n', 'pass\n', 1))
        self.commit('move and hollow')
        gone = self.red_ids(self.suite_check(), 'suite-test')
        self.assertEqual(gone, [f'{self.other_rel}::Other::test_a'])

    def test_a_test_that_ran_and_is_now_skipped_or_an_expected_failure_is_red(self):
        self.branch()
        self.write(self.other_rel, OTHER.replace('    def test_a(self)', "    @unittest.skip('later')\n    def test_a(self)")
                   .replace('    def test_b(self)', '    @unittest.expectedFailure\n    def test_b(self)'))
        self.commit('switch off')
        findings = self.suite_check()
        self.assertEqual(self.red_ids(findings, 'suite-skip'),
                         [f'{self.other_rel}::Other::test_a', f'{self.other_rel}::Other::test_b'])

    def test_a_test_that_was_already_skipped_is_counted_not_reported(self):
        self.write(self.other_rel, OTHER.replace('    def test_a(self)', "    @unittest.skip('old')\n    def test_a(self)"))
        self.commit('a legacy skip')
        self.branch()
        self.write('src/a.txt', 'x')
        self.commit('work')
        stats = {}
        findings = self.suite_check(stats=stats)
        self.assertEqual(self.suite_reds(findings), [])
        self.assertEqual(stats, {'suite_tests': 7, 'legacy_skips': 1})

    def test_a_test_that_can_now_skip_itself_only_warns(self):
        self.branch()
        self.write(self.other_rel, OTHER.replace('        self.assertTrue(True)\n\n    def test_c',
                                                 "        self.assertTrue(True)\n        if self.id():\n            self.skipTest('x')\n\n    def test_c"))
        self.commit('skip sometimes')
        findings = self.suite_check()
        self.assertEqual(self.suite_reds(findings), [])
        self.assertTrue(any(f.level == 'WARN' and 'can now skip itself' in f.text for f in findings))

    def test_assertions_to_zero_or_below_half_are_red_and_a_smaller_drop_warns(self):
        self.branch()
        self.write(self.other_rel, OTHER.replace('        self.assertIn(1, [1])\n        self.assertFalse(False)\n', '')
                   .replace('        self.assertEqual(2, 2)\n        self.assertTrue(True)\n', '        pass\n'))
        self.commit('hollow')
        findings = self.suite_check()
        self.assertEqual(self.red_ids(findings, 'suite-assertions'), [f'{self.other_rel}::Other::test_b'])
        self.assertEqual(len(self.suite_reds(findings)), 1)
        self.assertTrue(any(f.level == 'WARN' and 'test_a: its assertions went from 4 to 2' in f.text for f in findings))
        self.write(self.other_rel, OTHER.replace('        self.assertFalse(False)\n', ''))
        self.commit('trim one')
        findings = self.suite_check()
        self.assertEqual(self.suite_reds(findings), [])
        self.assertTrue(any(f.level == 'WARN' and 'from 4 to 3' in f.text for f in findings))

    def test_a_test_a_behaviour_names_is_reported_once_by_the_behaviour(self):
        self.branch()
        self.write(self.test_rel, TESTS.replace("        self.assertTrue(True)\n        self.assertIn(1, [1])\n"
                                                "        self.assertFalse(False)\n", ''))
        self.commit('hollow a registered test')
        findings = self.suite_check()
        reds = self.reds(findings)
        self.assertEqual(len(reds), 1, reds)
        self.assertIn('its assertions went from 4 to 1', reds[0])
        self.assertEqual(self.suite_reds(findings), [])

    def test_a_file_that_stops_parsing_is_one_red_not_one_per_test(self):
        self.branch()
        self.write(self.other_rel, 'def broken(:\n')
        self.commit('break it')
        reds = self.suite_reds(self.suite_check())
        self.assertEqual(len(reds), 1, reds)
        self.assertIn('does not parse (3 tests of the base cannot run)', reds[0])

    def test_the_summary_line_counts_the_suite_and_the_legacy_skips(self):
        self.write(self.other_rel, OTHER.replace('    def test_a(self)', "    @unittest.skip('old')\n    def test_a(self)"))
        self.commit('a legacy skip')
        self.branch()
        self.write('src/a.txt', 'x')
        self.commit('work')
        with mock.patch.object(bc, 'SUITE_ROOTS', self.roots):
            code, out = self.cli('check', '--base', 'main')
            self.assertEqual(code, 0, out)
            self.assertIn('suite_tests=7 legacy_skips=1 findings=0 base=main', out)
            code, out = self.cli('check')
            self.assertIn('suite_tests=7 findings=0', out)
            self.assertNotIn('legacy_skips', out)


class SuiteWaivers(SuiteRepo):
    def lose_test_c_with_a_waiver(self, **over):
        self.branch()
        self.write(self.other_rel, OTHER.replace('    def test_c(self):\n        self.assertTrue(True)\n', ''))
        waiver = {'id': 'SW-1', 'what': 'suite-test', 'test': f'{self.other_rel}::Other::test_c', 'reason': 'obsolete',
                  'order': 'quítalo'}
        waiver.update(over)
        self.write(f'{bc.REGISTRY_REL}/waivers.yaml', json.dumps({'waivers': [waiver]}))
        self.commit('drop test_c with a waiver')
        return waiver

    def present(self):
        return True, 30

    def test_an_unapproved_suite_waiver_is_red_on_the_machine_and_unverified_in_the_cloud(self):
        self.lose_test_c_with_a_waiver()
        reds = self.suite_reds(self.suite_check())
        self.assertEqual(len(reds), 1, reds)
        self.assertIn('waiver SW-1 is not approved by the developer', reds[0])
        cloud = self.suite_check(strict=False)
        self.assertEqual(self.suite_reds(cloud), [])
        self.assertTrue(any(f.level == 'UNVERIFIED' and 'SW-1' in f.text for f in cloud))

    def test_an_approved_suite_waiver_waives_it_and_a_changed_entry_loses_the_approval(self):
        waiver = self.lose_test_c_with_a_waiver()
        code, out = self.cli('approve', 'SW-1', '--note', 'quítalo', presence=self.present)
        self.assertEqual(code, 0, out)
        findings = self.suite_check()
        self.assertEqual(self.suite_reds(findings), [])
        self.assertTrue(any(f.level == 'WAIVED' and 'quítalo' in f.text for f in findings))
        waiver['reason'] = 'something else'
        self.write(f'{bc.REGISTRY_REL}/waivers.yaml', json.dumps({'waivers': [waiver]}))
        self.assertEqual(len(self.suite_reds(self.suite_check())), 1)

    def test_a_waiver_for_one_test_does_not_cover_another_or_another_kind(self):
        self.lose_test_c_with_a_waiver(what='suite-skip')
        self.assertEqual(len(self.suite_reds(self.suite_check(strict=False))), 1)
        self.write(f'{bc.REGISTRY_REL}/waivers.yaml', json.dumps({'waivers': [
            {'id': 'SW-1', 'what': 'suite-test', 'test': f'{self.other_rel}::Other::test_b', 'reason': 'r', 'order': 'o'}]}))
        self.assertEqual(len(self.suite_reds(self.suite_check(strict=False))), 1)

    def test_a_suite_waiver_keeps_the_strict_keys_and_names_its_test(self):
        self.write(f'{bc.REGISTRY_REL}/waivers.yaml', json.dumps({'waivers': [
            {'id': 'SW-1', 'what': 'suite-test', 'reason': 'r', 'order': 'o'},
            {'id': 'SW-2', 'what': 'suite-test', 'test': 'a.py::A::test_a', 'reason': 'r', 'order': 'o', 'extra': 1}]}))
        reds = self.reds(self.check(base=None))
        self.assertTrue(any('SW-1: a `suite-test` waiver names its `test`' in r for r in reds), reds)
        self.assertTrue(any('SW-2: unknown keys' in r for r in reds), reds)

    def test_waive_writes_one_entry_per_suite_test_and_refuses_an_unknown_one(self):
        self.branch()
        self.write(self.other_rel, OTHER.replace('    def test_c(self):\n        self.assertTrue(True)\n', ''))
        self.commit('drop test_c')
        test_c, test_b = f'{self.other_rel}::Other::test_c', f'{self.other_rel}::Other::test_b'
        with mock.patch.object(bc, 'SUITE_ROOTS', self.roots):
            code, out = self.cli('waive', '--suite-test', f'{self.other_rel}::Other::test_nothing', '--reason', 'r',
                                 '--order', 'o', '--base', 'main')
            self.assertEqual(code, 1, out)
            self.assertIn('not a test of the suite', out)
            code, out = self.cli('waive', '--suite-test', test_c, '--suite-test', test_b, '--skip', '--reason', 'r',
                                 '--order', 'o', '--base', 'main')
            self.assertEqual(code, 0, out)
            code, out = self.cli('waive', '--suite-test', test_c, '--reason', 'obsolete', '--order', 'quítalo',
                                 '--base', 'main')
            self.assertEqual(code, 0, out)
        reg = bc.load_registry(bc.Tree(self.root))
        self.assertEqual(reg.problems, [])
        self.assertEqual(sorted((w['what'], w['test']) for w in reg.waivers),
                         sorted([('suite-skip', test_b), ('suite-skip', test_c), ('suite-test', test_c)]))
        reds = self.suite_reds(self.suite_check())
        self.assertEqual(len(reds), 1, reds)
        self.assertIn('is not approved by the developer', reds[0])
        code, out = self.cli('waive', '--skip', '--reason', 'r', '--order', 'o')
        self.assertEqual(code, 1, out)


class CloudBaseRefresh(SuiteRepo):
    """A cloud runner keeps its checkout between requests and fetches only the commit under test: origin/main there can
    be older than the change. `check --cloud` fetches the base first. `self.root` is the runner: origin's main gained a
    test that its origin/main has not seen, and the change it checks out deletes that test."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(bc, 'SUITE_ROOTS', self.roots)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.origin, author = self.tmp / 'origin.git', self.tmp / 'author'
        self.git('init', '-q', '--bare', '-b', 'main', str(self.origin), cwd=self.tmp)
        self.git('remote', 'add', 'origin', str(self.origin))
        self.git('push', '-q', 'origin', 'main')
        self.stale = self.rev('origin/main')
        self.git('clone', '-q', str(self.origin), str(author), cwd=self.tmp)
        (author / self.other_rel).write_text(OTHER + textwrap.dedent('''

            class Late(unittest.TestCase):
                def test_late(self):
                    self.assertTrue(True)
            '''))
        self.git('commit', '-q', '-a', '-m', 'a new test on main', cwd=author)
        self.git('push', '-q', 'origin', 'main', cwd=author)
        self.fresh = self.git('rev-parse', 'HEAD', cwd=author).strip()
        self.git('checkout', '-q', '-b', 'change', cwd=author)
        (author / self.other_rel).write_text(OTHER)
        self.git('commit', '-q', '-a', '-m', 'drop the new test', cwd=author)
        self.git('push', '-q', 'origin', 'change', cwd=author)
        self.git('fetch', '-q', 'origin', 'change')
        self.git('checkout', '-q', '--detach', 'FETCH_HEAD')
        self.assertEqual(self.rev('origin/main'), self.stale)

    def rev(self, ref):
        return self.git('rev-parse', ref).strip()

    def spied_cli(self, *argv, fetch=None):
        """(code, output, the `git fetch` calls as (command, keyword arguments)); `fetch` replaces what one does."""
        calls, real = [], bc.subprocess.run

        def spy(cmd, *a, **kw):
            if 'fetch' not in cmd:
                return real(cmd, *a, **kw)
            calls.append((cmd, kw))
            return fetch(cmd, **kw) if fetch else real(cmd, *a, **kw)

        with mock.patch.object(bc.subprocess, 'run', spy):
            code, out = self.cli(*argv)
        return code, out, calls

    def test_a_stale_base_is_fetched_so_the_lost_test_is_red(self):
        code, out, calls = self.spied_cli('check', '--base', 'origin/main', '--cloud')
        self.assertEqual(code, 1, out)
        self.assertIn(f'{self.other_rel}::Late::test_late: the test is gone', out)
        self.assertIn(f'findings=1 base=origin/main base_sha={self.fresh[:12]}', out)
        self.assertEqual(self.rev('origin/main'), self.fresh)
        self.assertEqual(len(calls), 1, calls)
        self.assertGreater(calls[0][1].get('timeout') or 0, 0)

    def test_a_refresh_that_fails_does_not_compare_with_the_stale_base(self):
        self.origin.rename(self.tmp / 'unreachable.git')
        code, out = self.cli('check', '--base', 'origin/main', '--cloud')
        self.assertEqual(code, 2, out)
        self.assertIn('base origin/main could not be refreshed', out)
        self.assertNotIn('GREEN', out)

    def test_a_refresh_that_times_out_does_not_pass(self):
        def hang(cmd, **kw):
            raise subprocess.TimeoutExpired(cmd, kw['timeout'])

        code, out, _ = self.spied_cli('check', '--base', 'origin/main', '--cloud', fetch=hang)
        self.assertEqual(code, 2, out)
        self.assertIn('could not be refreshed', out)
        self.assertNotIn('GREEN', out)

    def test_without_cloud_nothing_is_fetched(self):
        code, out, calls = self.spied_cli('check', '--base', 'origin/main')
        self.assertEqual(code, 0, out)
        self.assertIn(f'base=origin/main base_sha={self.stale[:12]}', out)
        self.assertEqual(calls, [])
        self.assertEqual(self.rev('origin/main'), self.stale)

    def test_a_local_base_is_not_fetched(self):
        code, out, calls = self.spied_cli('check', '--base', 'main', '--cloud')
        self.assertEqual(code, 0, out)
        self.assertEqual(calls, [])


class ShippedRegistry(unittest.TestCase):
    def test_the_registry_of_this_repository_is_green(self):
        findings = bc.check(bc.Tree(), None, strict=True)
        self.assertEqual([f.render() for f in findings if f.level == 'RED'], [])
        reg = bc.load_registry(bc.Tree())
        self.assertIn('accounts', reg.contracts)


class ShippedGates(unittest.TestCase):
    """The gates themselves are a behaviour: removing one is a change the registry catches."""

    def test_every_affected_cloud_run_checks_the_contracts_and_runs_the_touched_ones(self):
        from scripts.toolkit.paths import REPO_ROOT
        recipe = json.loads((REPO_ROOT / '.claude/cloud-tests.json').read_text())
        always = recipe['affected']['always']
        self.assertIn('python3 -m scripts.toolkit.behavior_check check --base origin/main --cloud', always)
        self.assertIn('python3 -m scripts.toolkit.behavior_check run --base origin/main', always)
        full = (REPO_ROOT / 'scripts/cloud/full-suite.sh').read_text()
        self.assertIn('behavior_check check --base origin/main --cloud', full)
        self.assertIn('behavior_check run --all', full)
        setup = (REPO_ROOT / 'scripts/cloud/setup.sh').read_text()
        self.assertIn('git fetch -q origin main:refs/remotes/origin/main', setup)

    def test_the_installer_runs_the_gate_before_it_writes(self):
        from scripts.toolkit.paths import REPO_ROOT
        cli = (REPO_ROOT / 'scripts/toolkit/cli.py').read_text()
        gate, apply_ = cli.index('behavior_check.install_gate(target)'), cli.index('apply_mod.install(p, toolkit_version())')
        self.assertLess(gate, apply_)
        self.assertIn('return 5', cli[gate:apply_])


if __name__ == '__main__':
    unittest.main()
