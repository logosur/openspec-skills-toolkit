"""Check the comparison on synthetic usage-watch figures. Never claim a live saving from these tests."""
import ast
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from scripts.toolkit import efficiency
from scripts.toolkit.paths import REPO_ROOT


def sample():
    return dict(complete=True, passed=True, case='same-input', result='same-answer', environment='same-model',
                tree='a' * 40, run='before', elapsed_ms=24,
                calls=dict(main=2, subagent=1, advisor=0, total=3),
                tokens={'in': 9, 'cw5': 8, 'cw1h': 7, 'cr': 60, 'out': 12})


class EfficiencyTests(unittest.TestCase):
    def test_main_calls_alone_cannot_show_a_saving(self):
        after = dict(sample(), run='after', elapsed_ms=29, calls=dict(main=1, subagent=3, advisor=1, total=5))
        after['tokens'].update({'in': 1, 'cr': 70})
        delta = efficiency.compare(sample(), after)
        self.assertEqual(2, delta['total_tokens'])
        self.assertEqual({'main': -1, 'subagent': 2, 'advisor': 1, 'total': 2}, delta['calls'])
        self.assertEqual(5, delta['elapsed_ms'])
        self.assertEqual(10, delta['tokens']['cr'])

    def test_cache_reads_cannot_mask_growth_in_new_tokens(self):
        after = dict(sample(), run='after')
        after['tokens'].update(cr=20, cw1h=10)
        delta = efficiency.compare(sample(), after)
        self.assertEqual(-37, delta['total_tokens'])
        self.assertEqual(3, delta['excluding_cache_reads'])
        with self.assertRaisesRegex(ValueError, 'mixed result'):
            efficiency.evidence(dict(before=sample(), after=after))
        after['tokens'].update(cw1h=7)
        self.assertEqual(0, efficiency.evidence(dict(before=sample(), after=after))['delta']['excluding_cache_reads'])

    def test_missing_or_unrelated_data_never_proves_savings(self):
        for changes in (dict(case='other'), dict(run='before'), dict(result='wrong'), dict(environment='different'),
                        dict(complete=False), dict(passed=False), dict(tree=''), dict(elapsed_ms=0),
                        dict(calls=dict(main=1, subagent=1, advisor=0, total=1)), dict(tokens={'in': 1}),
                        dict(tokens=dict(sample()['tokens'], cr=True)), dict(tokens=dict(sample()['tokens'], out=-3))):
            with self.subTest(changed=changes), self.assertRaises(ValueError):
                efficiency.compare(sample(), dict(sample(), run='after') | changes)

    def test_comparison_exit_distinguishes_saving_regression_and_unknown(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            files = [Path(d, name) for name in ('first', 'second')]
            args = list(map(str, files))
            files[0].write_text(json.dumps(sample()))
            self.assertEqual(2, efficiency.main(args))
            for count, code in [(60, 1), (61, 1), (59, 0)]:
                after = dict(sample(), run='after')
                after['tokens']['cr'] = count
                files[1].write_text(json.dumps(after))
                self.assertEqual(code, efficiency.main(args))

    def test_checks_are_independent_of_runtime_adapters(self):
        for name in ('efficiency', 'proof_controls'):
            tree = ast.parse((REPO_ROOT / 'scripts' / 'toolkit' / (name + '.py')).read_text())
            modules = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    self.assertEqual(0, node.level)
                    modules.add(node.module)
                elif isinstance(node, ast.Import):
                    modules.update(alias.name for alias in node.names)
            self.assertFalse(modules - {'argparse', 'json', 'hashlib', 're', 'pathlib', 'ast'})
