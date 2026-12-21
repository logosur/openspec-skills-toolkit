"""Override leftovers (*.bak*, empty agents) and contract probes that must not depend on the machine's config values."""
from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout

from scripts.toolkit import cli
from scripts.toolkit.tests import test_installer as base


class Leftovers(base.Sandbox):
    modules = 'core'

    def setUp(self):
        super().setUp()
        self.write('files/rules/keep.md', 'a rule\n', self.override)
        self.write('files/rules/keep.md.bak-20261129', 'an old copy\n', self.override)
        self.write('files/CLAUDE.md.bak-20261129-194138', 'old\n', self.override)
        self.write('files/agents/empty.md', '', self.override)
        self.write('files/agents/real.md', 'You are an agent.\n', self.override)
        self.write('append/rules/autoria-commits.md.bak-1', 'x\n', self.override)

    def test_backup_copies_and_empty_agents_are_not_installed_and_are_reported(self):
        code, out = self.run_cli('install', override=True)
        self.assertEqual(code, 0, out)
        self.assertTrue((self.target / 'rules/keep.md').is_file())
        self.assertTrue((self.target / 'agents/real.md').is_file())
        for name in ('rules/keep.md.bak-20261129', 'CLAUDE.md.bak-20261129-194138', 'agents/empty.md',
                     'rules/autoria-commits.md.bak-1'):
            self.assertFalse((self.target / name).exists(), name)
        self.assertIn('WARN override files/agents/empty.md is an empty agent definition', out)
        self.assertIn('WARN override files/rules/keep.md.bak-20261129 is a backup copy', out)
        self.assertIn('WARN override append/rules/autoria-commits.md.bak-1 is a backup copy', out)

    def test_include_installs_them_on_purpose(self):
        self.write('override.yaml', 'schema: 1\ninclude:\n  - agents/empty.md\n  - "rules/*.bak-*"\n', self.override)
        code, out = self.run_cli('install', override=True)
        self.assertEqual(code, 0, out)
        self.assertTrue((self.target / 'agents/empty.md').is_file())
        self.assertTrue((self.target / 'rules/keep.md.bak-20261129').is_file())
        self.assertFalse((self.target / 'CLAUDE.md.bak-20261129-194138').exists())
        self.assertNotIn('agents/empty.md is', out)


class ProbesIgnoreTheMachineConfig(base.Sandbox):
    modules = 'core'

    def verify(self) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(['verify', '--target', str(self.target)])
        return code, out.getvalue() + err.getvalue()

    def test_a_config_value_the_override_tuned_does_not_fail_verify(self):
        # austerity denies a subagent with no model: the contract's "disabled by default" probes would fail if they read it.
        # `advisor_max_per_day` is a retired key an old override may still carry: it must neither fail nor matter.
        self.write('config/agent-model-gate.json',
                   json.dumps({'enabled': True, 'austerity': True, 'advisor_max_per_day': 1}), self.override)
        code, out = self.run_cli('install', override=True)
        self.assertEqual(code, 0, out)
        live = json.loads((self.target / 'toolkit/config/agent-model-gate.json').read_text())
        self.assertIs(live['enabled'], True)                  # the machine really runs with it on
        code, out = self.verify()
        self.assertEqual(code, 0, out)
        self.assertNotRegex(out, r'(?<!\d)0 probe\(s\)')


if __name__ == '__main__':
    unittest.main()
