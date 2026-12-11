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
        self.assertEqual(sorted(inventory['probe']['behaviors']), ['PB-TWO'])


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
