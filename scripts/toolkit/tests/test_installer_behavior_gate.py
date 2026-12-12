"""The install gate of the behaviour contracts: `./install.sh install` refuses, before writing anything, when a behaviour
that worked lost its protection, and records what it checked against after a good install.

Run:  python3 -m unittest scripts.toolkit.tests.test_installer_behavior_gate -v
"""
import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from scripts.toolkit import behavior_check as bc
from scripts.toolkit.tests import test_installer as ti


class BehaviorGate(ti.Sandbox):
    def registry_root(self, behaviors):
        """A stand-in for this repository's registry: one contract `probe` with these behaviours."""
        root = self.tmp / 'registry-root'
        tests = root / 'probe' / 'test_probe.py'
        tests.parent.mkdir(parents=True, exist_ok=True)
        tests.write_text('import unittest\n\n\nclass Probe(unittest.TestCase):\n    def test_one(self):\n'
                         '        self.assertTrue(True)\n')
        reg = root / bc.REGISTRY_REL / 'probe.yaml'
        reg.parent.mkdir(parents=True, exist_ok=True)
        reg.write_text(json.dumps({'contract': 'probe', 'summary': 'x', 'paths': ['probe/**'],
                                   'behaviors': [{'id': bid, 'statement': f'{bid} holds', 'since': '2026-12-11',
                                                  'tests': tests_} for bid, tests_ in behaviors.items()]}))
        return root

    def install(self, root, *extra):
        with mock.patch.object(bc, 'REPO_ROOT', Path(root)):
            return self.run_cli('install', *extra)

    def test_a_green_install_records_the_snapshot_and_uninstall_removes_it(self):
        root = self.registry_root({'PB-ONE': ['probe/test_probe.py::Probe::test_one']})
        code, out = self.install(root)
        self.assertEqual(code, 0, out)
        snap = json.loads((self.target / bc.SNAPSHOT_REL).read_text())
        self.assertEqual(list(snap['contracts']['probe']['behaviors']), ['PB-ONE'])
        code, out = self.run_cli('uninstall')
        self.assertEqual(code, 0, out)
        self.assertFalse((self.target / bc.SNAPSHOT_REL).exists())

    def test_a_behaviour_without_its_test_refuses_the_install_before_writing_anything(self):
        root = self.registry_root({'PB-ONE': ['probe/test_probe.py::Probe::test_gone']})
        code, out = self.install(root)
        self.assertEqual(code, 5, out)
        self.assertIn('install refused', out)
        self.assertIn('probe/PB-ONE', out)
        self.assertFalse((self.target / 'toolkit' / 'installed.json').exists())
        self.assertEqual([p.name for p in self.target.iterdir()], [])

    def test_a_behaviour_removed_since_the_last_install_refuses_the_next_one(self):
        root = self.registry_root({'PB-ONE': ['probe/test_probe.py::Probe::test_one'],
                                   'PB-TWO': ['probe/test_probe.py::Probe::test_one']})
        self.assertEqual(self.install(root)[0], 0)
        before = (self.target / bc.SNAPSHOT_REL).read_text()
        root = self.registry_root({'PB-ONE': ['probe/test_probe.py::Probe::test_one']})
        code, out = self.install(root)
        self.assertEqual(code, 5, out)
        self.assertIn('PB-TWO', out)
        self.assertIn('since the last install', out)
        self.assertEqual((self.target / bc.SNAPSHOT_REL).read_text(), before)

    def test_an_install_with_nothing_to_do_starts_no_process_and_rewrites_only_a_stale_snapshot(self):
        root = self.registry_root({'PB-ONE': ['probe/test_probe.py::Probe::test_one']})
        self.assertEqual(self.install(root)[0], 0)
        snap = self.target / bc.SNAPSHOT_REL
        current = snap.read_text()
        with mock.patch.object(subprocess, 'Popen', side_effect=AssertionError('a process was started')):
            code, out = self.install(root)
            self.assertEqual(code, 0, out)
            self.assertIn('already installed', out)
            self.assertEqual(snap.read_text(), current)
            old = json.loads(current)
            del old['suite']
            snap.write_text(json.dumps(old))
            code, out = self.install(root)
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(snap.read_text())['suite'], json.loads(current)['suite'])
        self.assertEqual(json.loads(snap.read_text())['toolkit_version'], json.loads(current)['toolkit_version'])

    def test_a_dry_run_reports_the_broken_behaviour_and_writes_nothing(self):
        root = self.registry_root({'PB-ONE': ['probe/test_probe.py::Probe::test_gone']})
        code, out = self.install(root, '--dry-run')
        self.assertEqual(code, 0, out)
        self.assertIn('probe/PB-ONE', out)
        self.assertIn('dry run: nothing written', out)
        self.assertEqual([p.name for p in self.target.iterdir()], [])


SUITE_FILE = ('import unittest\n\n\nclass Probe(unittest.TestCase):\n'
              '    def test_alpha(self):\n        self.assertEqual(1, 1)\n        self.assertTrue(True)\n\n'
              '    def test_beta(self):\n        self.assertTrue(True)\n')


class SuiteGate(ti.Sandbox):
    """The suite ratchet at install: a test the last install knew must still be there, running and asserting."""

    registry_root = BehaviorGate.registry_root
    install = BehaviorGate.install

    def suite_root(self, body=SUITE_FILE):
        root = self.registry_root({'PB-ONE': ['probe/test_probe.py::Probe::test_one']})
        folder = root / 'scripts' / 'toolkit' / 'tests'
        folder.mkdir(parents=True, exist_ok=True)
        (folder / '__init__.py').write_text('')
        (folder / 'test_suite_probe.py').write_text(body)
        return root

    def snapshot(self):
        return json.loads((self.target / bc.SNAPSHOT_REL).read_text())

    def test_the_snapshot_records_every_suite_test_with_its_assertions_and_status(self):
        self.assertEqual(self.install(self.suite_root())[0], 0)
        tests = self.snapshot()['suite']['tests']
        self.assertEqual(tests['scripts/toolkit/tests/test_suite_probe.py::Probe::test_alpha'], [2, 'ok'])
        self.assertEqual(sorted(tests), ['scripts/toolkit/tests/test_suite_probe.py::Probe::test_alpha',
                                         'scripts/toolkit/tests/test_suite_probe.py::Probe::test_beta'])

    def test_a_suite_test_gone_since_the_last_install_refuses_the_next_one(self):
        self.assertEqual(self.install(self.suite_root())[0], 0)
        before = (self.target / bc.SNAPSHOT_REL).read_text()
        code, out = self.install(self.suite_root(SUITE_FILE.replace('    def test_beta(self):\n        self.assertTrue(True)\n', '')))
        self.assertEqual(code, 5, out)
        self.assertIn('test_beta: the test is gone since the last install', out)
        self.assertEqual((self.target / bc.SNAPSHOT_REL).read_text(), before)

    def test_a_suite_test_newly_skipped_or_hollowed_refuses_the_next_install(self):
        self.assertEqual(self.install(self.suite_root())[0], 0)
        code, out = self.install(self.suite_root(SUITE_FILE.replace('    def test_beta', "    @unittest.skip('x')\n    def test_beta")))
        self.assertEqual(code, 5, out)
        self.assertIn('test_beta: ran before and is now skipped since the last install', out)
        code, out = self.install(self.suite_root(SUITE_FILE.replace('        self.assertEqual(1, 1)\n        self.assertTrue(True)\n',
                                                                    '        pass\n')))
        self.assertEqual(code, 5, out)
        self.assertIn('test_alpha: its assertions went from 2 to 0 since the last install', out)

    def test_a_snapshot_from_before_the_ratchet_installs_and_records_the_suite(self):
        self.assertEqual(self.install(self.suite_root())[0], 0)
        old = self.snapshot()
        del old['suite']
        (self.target / bc.SNAPSHOT_REL).write_text(json.dumps(old))
        code, out = self.install(self.suite_root(SUITE_FILE.replace('    def test_beta(self):\n        self.assertTrue(True)\n', '')))
        self.assertEqual(code, 0, out)
        self.assertEqual(list(self.snapshot()['suite']['tests']), ['scripts/toolkit/tests/test_suite_probe.py::Probe::test_alpha'])


if __name__ == '__main__':
    unittest.main()
