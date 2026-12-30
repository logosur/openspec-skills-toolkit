"""The structure ratchet notices each way of making the supervision code worse: a few of the real files, broken on purpose.
The whole tree is measured by the validator itself.

Run: python3 -m unittest scripts/toolkit/tests/test_structure_check.py
"""
import ast
import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.catalog import structure
from scripts.catalog.model import Report
from scripts.toolkit.tests.pieces.test_cloud_tests import load_module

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

    def found_about(self, measure):
        return [message for message in self.findings() if measure in message]

    def module(self, name, doc):
        (self.package / f'{name}.py').write_text(f'"""{doc}"""\n', encoding='utf-8')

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

    def test_handlers_that_only_look_careful(self):
        def silent_in_watch():
            return structure.measure(self.root)['silent-except']['watch']
        before = silent_in_watch()
        self.append(self.package / 'watch.py',
                    '\n\ndef careful():\n    try:\n        pass\n    except (Exception, SystemExit):\n        pass\n'
                    '    try:\n        pass\n    except Exception:\n        dialog = None\n')
        self.assertEqual(silent_in_watch(), before + 2)
        self.assert_finds(f'worse: silent-except watch ({before} -> {before + 2})')

    def test_an_observer_that_stops_a_process(self):
        self.append(self.package / 'watch.py',
                    '\n\ndef stop(pid, how):\n    os.kill(pid, 15)\n    os.killpg(pid, how)\n')
        self.assert_finds('worse: observer acts watch: os.kill (new, 1)',
                          'worse: observer acts watch: os.killpg (new, 1)')

    def test_an_observer_that_writes_a_lock(self):
        self.append(self.package / 'watch.py',
                    '\n\ndef take(key, owner):\n    with lock_mod.Store() as held:\n        held.write(key, owner)\n'
                    '\n\ndef drop(store, key):\n    store.delete(key)\n')
        self.assert_finds('worse: observer acts watch: lock write (new, 1)',
                          'worse: observer acts watch: lock delete (new, 1)',
                          'worse: single writer lock write: watch (new, 1)',
                          'worse: single writer lock delete: watch (new, 1)')

    def test_looking_is_not_acting(self):
        self.append(self.package / 'watch.py',
                    '\n\ndef look(pid, fh):\n    os.kill(pid, 0)\n    os.killpg(pid, 0)\n'
                    "    resume_admit.admit_one('a', pid, peek=True)\n    resume_admit.admit('a', [pid], peek=True)\n"
                    '    fh.write(pid)\n')
        self.assertEqual(self.found_about('observer acts'), [])
        self.assertEqual(self.found_about('lock write'), [])

    def test_a_second_module_that_builds_the_path_of_a_state_file(self):
        self.append(self.package / 'watch.py',
                    "\n\ndef theirs():\n    return os.path.join(util.home(), 'queue', 'x')\n")
        self.assert_finds('worse: single writer queue: fairness (new, 1)',
                          'worse: single writer queue: watch (new, 1)')

    def test_a_path_named_by_a_module_constant_is_the_same_path(self):
        self.append(self.package / 'watch.py',
                    "\nFOLDER = 'queue'\n\n\ndef theirs():\n    return os.path.join(util.home(), FOLDER)\n")
        self.assert_finds('worse: single writer queue: watch (new, 1)')

    def test_a_state_file_with_one_owner(self):
        self.append(self.package / 'fairness.py',
                    "\n\ndef mine():\n    return os.path.join(util.home(), 'mine.json')\n")
        self.assertEqual(self.findings(), [])

    def test_a_new_module_without_its_job(self):
        self.module('fresh', 'Reads the queue.')
        self.assert_finds('worse: job fresh (new, 1)')

    def test_two_jobs_in_one_sentence(self):
        self.module('joined', 'Job: reads the queue and tells the supervisor.')
        self.module('listed', 'Job: reads the queue; tells the supervisor.')
        self.module('wrapped', 'Job: reads the queue, e.g. the one of jobs\nand tells the supervisor.')
        self.assert_finds('worse: job joined (new, 1)', 'worse: job listed (new, 1)', 'worse: job wrapped (new, 1)')

    def test_one_job_said_in_one_sentence(self):
        self.module('single', 'Job: says which commands of the queue stand.\n\nMore about it; and then some.')
        self.module('followed', 'Job: reads the queue. It is read and never written; see the lock.')
        (self.package / '__init__.py').write_text('', encoding='utf-8')
        self.assertEqual(self.findings(), [])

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


class AffectedSuiteTests(unittest.TestCase):
    def test_a_change_of_the_package_alone_runs_this_file(self):
        cloud_tests = load_module('cloud_tests_for_structure')
        recipe = json.loads((ROOT / '.claude/cloud-tests.json').read_text(encoding='utf-8'))
        # a module no test names, so that only the recipe itself can bring this file in
        changed = [f'{structure.PACKAGE}/not_yet_written.py']
        with mock.patch.object(cloud_tests, 'changed_paths', return_value=changed):
            selection = cloud_tests.select_affected(str(ROOT), recipe, base='HEAD')
        self.assertEqual(selection['scope'], 'affected', selection['reasons'])
        here = Path(__file__).resolve().relative_to(ROOT).as_posix()
        self.assertTrue(any(here in step.split() for step in selection['steps']), selection['steps'])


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
        self.assertTrue(silent('pass', '(Exception, SystemExit)'))
        self.assertTrue(silent('pass', '(OSError, BaseException)'))
        self.assertFalse(silent('pass', '(OSError, ValueError)'))
        for body in ('dialog = None', 'catalog(logging)', "note = 'see the log'"):
            self.assertTrue(silent(body), body)
        for body in ('log(x)', 'util.hook_log("f", "x")', 'fail_open()', 'traceback.print_exc()',
                     'print(x, file=sys.stderr)'):
            self.assertFalse(silent(body), body)

    def test_each_kind_of_acting_call(self):
        code = ('providers.notify(t, x)\nwake_budget.admit_one(a, b)\nadmit(rows, peek=False)\n'
                'revival.record_apierr_wake(c, d)\nreports.adopt_one(o)\nlock_mod.beat_owner(p, o)\n'
                'lock_mod.Store().write(k, o)\n')
        self.assertEqual(sorted(structure.acting_calls(ast.parse(code))),
                         ['admit', 'admit_one', 'adopt_one', 'beat_owner', 'lock write', 'notify', 'record_apierr_wake'])

    def test_the_module_of_the_locks_may_write_them(self):
        code = 'with Store() as store:\n    store.write(k, o)\n    store.delete(k)\n'
        trees = {name: ast.parse(code) for name in ('lock', 'other')}
        self.assertEqual(structure.single_writer(trees), {'lock write: other': 1, 'lock delete: other': 1})


if __name__ == '__main__':
    unittest.main()
