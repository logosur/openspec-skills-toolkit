"""Counterexamples for both the merge gate and the installer, in disposable repositories."""

import json

from scripts.toolkit import behavior_check as bc
from scripts.toolkit.tests.test_efficiency_evidence import sample
from scripts.toolkit.tests import test_behavior_check as fixtures


class ProofTests(fixtures.Repo):
    def protect(self):
        self.write('docs/scope.md', '## PB-ONE\nReturn one.\n## Other\nUnrelated.\n')
        self.edit('PB-ONE holds', 'PB-ONE holds\n    source: docs/scope.md#PB-ONE')
        self.commit('document expected behavior')
        self.branch()
        self.commit('independent change')

    def edit(self, old, new):
        path = self.root / bc.REGISTRY_REL / 'probe.yaml'
        self.assertIn(old, path.read_text())
        path.write_text(path.read_text().replace(old, new))

    def snapshot(self):
        findings, inventory = bc.install_gate(self.home, self.root)
        self.assertFalse(self.reds(findings), findings)
        bc.record_snapshot(self.home, inventory, 'before')

    def assertRejected(self, reason):
        for result in (self.check(), self.check(strict=False), bc.install_gate(self.home, self.root)[0]):
            self.assertIn(reason, ' '.join(self.reds(result)))

    def test_an_id_cannot_silently_mean_the_opposite(self):
        self.snapshot()
        self.edit('PB-ONE holds', 'PB-ONE is optional')
        self.assertRejected('statement')

    def test_a_contract_cannot_stop_running_for_its_original_paths(self):
        self.snapshot()
        self.edit('src/**', 'elsewhere/**')
        self.assertRejected('trigger')

    def test_equal_assertion_counts_do_not_allow_reversing_the_expected_answer(self):
        self.protect()
        self.snapshot()
        self.write(self.test_rel, fixtures.TESTS.replace('assertEqual(1, 1)', 'assertEqual(0, 0)'))
        self.assertRejected('witness')

    def test_unrelated_edits_and_additional_coverage_are_allowed(self):
        self.protect()
        self.snapshot()
        self.edit('"src/**"', '"src/**", "other/**"')
        self.write(self.test_rel, '# comment\n' + fixtures.TESTS.replace('2, 2', '3, 3'))
        self.write('docs/scope.md', '## PB-ONE\nReturn one.\n## Other\nChanged.\n')
        self.assertFalse(self.reds(self.check()))
        self.assertFalse(self.reds(bc.install_gate(self.home, self.root)[0]))

    def test_source_edits_and_removal_are_detected(self):
        self.protect()
        self.snapshot()
        self.write('docs/scope.md', '## PB-ONE\nReturn zero.\n')
        self.assertRejected('source')
        self.edit('    source: docs/scope.md#PB-ONE', '')
        self.assertRejected('source')

    def test_missing_duplicate_or_outside_sources_never_count(self):
        self.protect()
        for text in ('', '## PB-ONE\n', '## PB-ONE\nx\n## PB-ONE\ny'):
            self.write('docs/scope.md', text)
            self.assertTrue(self.reds(self.check(base=None)))
        self.edit('docs/scope.md', 'docs/../../elsewhere.md')
        self.assertTrue(self.reds(self.check(base=None)))

    def test_a_broken_snapshot_is_not_a_first_install(self):
        self.snapshot()
        for raw in ('{', 'null', '{"contracts":{}}', '{"contracts":{"probe":null}}'):
            (self.home / bc.SNAPSHOT_REL).write_text(raw)
            self.assertTrue(self.reds(bc.install_gate(self.home, self.root)[0]))

    def test_the_source_alone_selects_its_contract(self):
        self.protect()
        self.assertEqual(['probe'], bc.contracts_touched(bc.load_registry(bc.Tree(self.root)), ['docs/scope.md']))

    def test_claims_without_a_comparable_reduction_fail_automatically(self):
        self.protect()
        self.snapshot()
        path = self.root / bc.REGISTRY_REL / 'probe.yaml'
        original = path.read_text()
        for count, valid in [(80, False), (60, False), (45, True)]:
            after = dict(sample(), run='after')
            after['tokens']['cr'] = count
            pair = json.dumps(dict(before=sample(), after=after))
            path.write_text(original.replace('source: docs', f'savings: {pair}\n    source: docs'))
            for findings in (self.check(), bc.install_gate(self.home, self.root)[0]):
                self.assertEqual(valid, not self.reds(findings), findings)
