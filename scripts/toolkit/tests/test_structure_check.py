"""The structure ratchet notices each way of making the supervision code worse: a few of the real files, broken on purpose.
The whole tree is measured by the validator itself.

Run: python3 -m unittest scripts/toolkit/tests/test_structure_check.py
"""
import ast
import contextlib
import io
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.catalog import structure
from scripts.catalog.model import Report

ROOT = Path(__file__).resolve().parents[3]
LONG = '\n\ndef grown(x):\n' + '    x += 1\n' * 70 + '    return x\n'
SWALLOW = '\n\ndef quiet_one():\n    try:\n        return 1\n    except Exception:\n        return 0\n'


class StructureCheckTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for part, names in ((structure.PACKAGE, ('util.py', 'watch.py', 'fairness.py')), (structure.HOOKS, ('fallback-gate',))):
            (self.root / part).mkdir(parents=True)
            for name in names:
                shutil.copy(ROOT / part / name, self.root / part / name)
        (self.root / 'scripts').mkdir()
        self.package, self.hooks = self.root / structure.PACKAGE, self.root / structure.HOOKS
        self.record()

    def record(self, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = structure.main(['--root', str(self.root), '--record', *extra])
        return code, out.getvalue()

    def append(self, path, text):
        with open(path, 'a', encoding='utf-8') as fh:
            fh.write(text)

    def findings(self):
        report = Report(self.root)
        structure.Structure(report).check()
        return [finding.message for finding in report.findings]

    def assert_finds(self, *starts):
        found = self.findings()
        for start in starts:
            self.assertTrue(any(message.startswith(start) for message in found), (start, found))

    def test_the_saved_tree_passes(self):
        self.assertEqual(self.findings(), [])

    def test_a_cycle_hidden_in_a_function(self):
        self.append(self.package / 'util.py', '\n\ndef sneaky():\n    from . import watch\n    return watch\n')
        self.assert_finds('worse: cycle util -> watch (new, 1)')

    def test_a_long_function_in_a_module(self):
        self.append(self.package / 'fairness.py', LONG)
        self.assert_finds('worse: lines fairness.grown (new, 72)')

    def test_a_long_function_in_a_hook_without_extension(self):
        self.append(self.hooks / 'fallback-gate', LONG)
        self.assert_finds('worse: lines hooks/fallback-gate.grown (new, 72)')

    def test_one_more_silent_handler(self):
        self.append(self.package / 'watch.py', SWALLOW)
        self.assert_finds('worse: silent-except watch (')

    def test_a_question_answered_outside_its_home(self):
        self.append(self.package / 'fairness.py', '\n\ndef up(pid):\n    return pid_alive(pid)\n')
        self.assert_finds('worse: second-home is a pid alive: fairness (')

    def test_a_known_exception_one_line_longer(self):
        path = self.package / 'fairness.py'
        clean = path.read_text(encoding='utf-8')
        self.append(path, LONG)
        self.record('--accept', 'a known exception')
        path.write_text(clean + LONG.replace('    return x', '    x += 1\n    return x'), encoding='utf-8')
        self.assertEqual(self.findings(), ['worse: lines fairness.grown (72 -> 73); the structure may only improve'])

    def test_an_improvement_that_nobody_recorded(self):
        path = self.package / 'fairness.py'
        clean = path.read_text(encoding='utf-8')
        self.append(path, LONG)
        self.record('--accept', 'a known exception')
        self.assertEqual(self.findings(), [])
        path.write_text(clean, encoding='utf-8')
        self.assert_finds('better and not recorded: lines fairness.grown (72 -> 0)')
        self.assertEqual(self.record()[0], 0)
        self.assertEqual(self.findings(), [])
        self.assertEqual(structure.read_baseline(self.root)['accepted'], [], 'the reason goes with its last entry')

    def test_recording_refuses_what_is_worse_without_a_reason(self):
        before = (self.root / structure.BASELINE_FILE).read_text(encoding='utf-8')
        self.append(self.package / 'fairness.py', LONG)
        code, out = self.record()
        self.assertEqual(code, 1)
        self.assertIn('REFUSED lines fairness.grown (new, 72)', out)
        self.assertEqual((self.root / structure.BASELINE_FILE).read_text(encoding='utf-8'), before)
        self.assertEqual(self.record('--accept', 'joined with another change')[0], 0)
        self.assertEqual(structure.read_baseline(self.root)['accepted'],
                         [{'reason': 'joined with another change', 'entries': ['lines fairness.grown']}])

    def test_an_accepted_entry_edited_out_of_the_measures(self):
        path = self.root / structure.BASELINE_FILE
        text = path.read_text(encoding='utf-8').replace('"accepted": []', '"accepted": [{"reason": "x", "entries": ["lines gone.f"]}]')
        path.write_text(text, encoding='utf-8')
        self.assert_finds('accepted entry that no longer applies: lines gone.f')

    def test_a_catalog_without_the_package_or_without_the_baseline(self):
        (self.root / structure.BASELINE_FILE).unlink()
        self.assert_finds('missing: ')
        shutil.rmtree(self.package)
        self.assertEqual(self.findings(), [])


class MeasureTests(unittest.TestCase):
    def test_what_counts_as_silent(self):
        def silent(body, kind='Exception'):
            code = f'try:\n    pass\nexcept {kind}:\n    {body}\n'
            return structure.is_silent(ast.parse(code).body[0].handlers[0])
        self.assertTrue(silent('pass'))
        self.assertTrue(silent('x = None', 'BaseException'))
        self.assertFalse(silent('hook_log("f", "x")'))
        self.assertFalse(silent('raise'))
        self.assertFalse(silent('pass', 'OSError'))


if __name__ == '__main__':
    unittest.main()
