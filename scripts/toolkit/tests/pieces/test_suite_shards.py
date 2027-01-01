"""The sharded `discover` step of the cloud full suite (scripts/cloud/suite_shards.py and scripts/cloud/full-suite.sh):
the planner on a synthetic tree, and the runner driven on a tree of a few tiny test files. Nothing here runs the real
suite."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT

SHARDS_PY = REPO_ROOT / 'scripts/cloud/suite_shards.py'
FULL_SUITE = REPO_ROOT / 'scripts/cloud/full-suite.sh'

_spec = importlib.util.spec_from_file_location('suite_shards_under_test', SHARDS_PY)
shards = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = shards
_spec.loader.exec_module(shards)

PASSING = '''
import unittest
class A(unittest.TestCase):
    def test_one(self): self.assertTrue(True)
    def test_two(self): self.assertTrue(True)
    def test_three(self): self.assertTrue(True)
'''
FAILING = '''
import unittest
class B(unittest.TestCase):
    def test_fine(self): self.assertTrue(True)
    def test_broken(self): self.assertEqual(1, 2)
'''
SLEEPING = '''
import os, subprocess, unittest
class C(unittest.TestCase):
    def test_sleeps(self):
        child = subprocess.Popen(['sleep', '120'])
        with open(os.path.join(os.environ['TMPDIR'], 'child.pid'), 'w') as handle:
            handle.write(str(child.pid))
        import time
        time.sleep(120)
'''
SKIPPING = '''
import unittest
class E(unittest.TestCase):
    @unittest.skip('no')
    def test_skipped(self): pass
    def test_skips_itself(self): self.skipTest('no')
'''
ODD = '''
import unittest
class O(unittest.TestCase):
    @unittest.expectedFailure
    def test_expected(self): self.fail()
    @unittest.expectedFailure
    def test_unexpected(self): pass
    def test_subtest(self):
        with self.subTest(1): self.fail()
        with self.subTest(2): pass
    def test_skipped_part(self):
        with self.subTest(1): self.skipTest('no')
    def test_late(self): self.addCleanup(self.fail)
class Never(unittest.TestCase):
    @classmethod
    def setUpClass(cls): raise RuntimeError('no')
    def test_never(self): pass
'''
FORESEEN = '''
import unittest
class X(unittest.TestCase):
    @unittest.expectedFailure
    def test_known(self): self.fail()
    @unittest.expectedFailure
    def test_known_too(self): self.fail()
    def test_fine(self): pass
'''
REAL_TOO = FORESEEN + '''
    def test_real(self): self.fail()
    def test_breaks(self): raise RuntimeError('no')
'''
MENDED = FORESEEN + '''
    @unittest.expectedFailure
    def test_mended(self): pass
'''
HOME_PROBE = '''
import os, unittest
class D(unittest.TestCase):
    def test_home_is_not_the_real_one(self):
        self.assertTrue(os.environ['HOME'].startswith(os.environ['TMPDIR'].rsplit('/', 1)[0]))
'''


class Tree(unittest.TestCase):
    """A synthetic repository root with a package `tests` of test files."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='suite-shards-test-'))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.put('tests/__init__.py', '')

    def put(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding='utf-8')


class PlannerTests(Tree):
    def populate(self, sizes):
        for name, count in sizes.items():
            body = ''.join(f'    def test_{i}(self): pass\n' for i in range(count))
            self.put(f'tests/{name}.py', f'import unittest\nclass T(unittest.TestCase):\n{body}')

    def test_it_lists_what_discover_loads_and_nothing_else(self):
        self.populate({'test_a': 1, 'test_b': 1, 'helper': 1, 'not_a_test': 1, 'test_bad-name': 1})
        self.put('tests/pieces/__init__.py', '')
        self.put('tests/pieces/test_c.py', 'x = 1\n')
        self.put('tests/loose/test_d.py', 'x = 1\n')       # no __init__.py: discover does not enter it
        self.put('tests/pieces/data.txt', 'x\n')
        self.assertEqual(shards.discover_files(self.root, 'tests'),
                         ['tests/pieces/test_c.py', 'tests/test_a.py', 'tests/test_b.py'])

    def test_a_file_weighs_its_test_methods_and_an_unparseable_file_weighs_one(self):
        self.populate({'test_five': 5})
        self.put('tests/test_broken.py', 'def test_x(:\n')
        self.put('tests/test_none.py', 'x = 1\n')
        self.assertEqual(shards.weigh(self.root / 'tests/test_five.py'), 5)
        self.assertEqual(shards.weigh(self.root / 'tests/test_broken.py'), 1)
        self.assertEqual(shards.weigh(self.root / 'tests/test_none.py'), 1)

    def test_every_file_is_in_exactly_one_shard_for_any_number_of_shards(self):
        self.populate({f'test_f{i:02d}': (i * 7) % 11 + 1 for i in range(23)})
        files = shards.discover_files(self.root, 'tests')
        for n in range(1, 31):
            plan, _ = shards.make_plan(self.root, 'tests', n)
            flat = [name for shard in plan for name in shard]
            self.assertEqual(sorted(flat), files, f'{n} shards')
            self.assertEqual(len(flat), len(set(flat)), f'{n} shards')
            self.assertTrue(all(plan), f'{n} shards: an empty shard')
            self.assertLessEqual(len(plan), n)

    def test_the_plan_is_deterministic_and_balanced(self):
        sizes = {'test_big': 40, 'test_m1': 20, 'test_m2': 20, 'test_m3': 20, 'test_s1': 10, 'test_s2': 10, 'test_s3': 10,
                 'test_s4': 10}
        self.populate(sizes)
        first, weights = shards.make_plan(self.root, 'tests', 3)
        second, _ = shards.make_plan(self.root, 'tests', 3)
        self.assertEqual(first, second)
        loads = sorted(sum(weights[f] for f in shard) for shard in first)
        self.assertEqual(sum(loads), 140)
        self.assertLessEqual(loads[-1] - loads[0], max(sizes.values()) // 2, loads)

    def test_the_planner_refuses_a_plan_that_loses_or_repeats_a_file(self):
        files = ['tests/test_a.py', 'tests/test_b.py', 'tests/test_c.py']
        shards.verify_plan(files, [['tests/test_a.py'], ['tests/test_b.py', 'tests/test_c.py']])
        with self.assertRaisesRegex(shards.PlanError, 'test_c.py is in no shard'):
            shards.verify_plan(files, [['tests/test_a.py'], ['tests/test_b.py']])
        with self.assertRaisesRegex(shards.PlanError, 'test_b.py is in shard 1 and in shard 2'):
            shards.verify_plan(files, [['tests/test_a.py', 'tests/test_b.py'], ['tests/test_b.py', 'tests/test_c.py']])
        with self.assertRaisesRegex(shards.PlanError, 'test_x.py is in shard 2 but discover does not find it'):
            shards.verify_plan(files, [files, ['tests/test_x.py']])

    def test_no_test_file_is_an_error_and_the_cli_says_so(self):
        done = subprocess.run([sys.executable, str(SHARDS_PY), 'plan', '--root', str(self.root), '--tests-dir', 'tests',
                               '--shards', '2'], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 2)
        self.assertIn('no test file under tests', done.stderr)

    def test_module_names_follow_the_top_level_folder(self):
        self.assertEqual(shards.module_name('scripts/toolkit/tests/pieces/test_x.py', '.'),
                         'scripts.toolkit.tests.pieces.test_x')
        self.assertEqual(shards.module_name('scripts/toolkit/tests/test_x.py', 'scripts'), 'toolkit.tests.test_x')

    def test_the_real_tree_is_planned_with_every_file_once(self):
        plan, weights = shards.make_plan(REPO_ROOT, shards.DEFAULT_TESTS_DIR, 4)
        self.assertEqual(sorted(f for shard in plan for f in shard), shards.discover_files(REPO_ROOT, shards.DEFAULT_TESTS_DIR))
        self.assertEqual(len(plan), 4)
        self.assertGreater(len(weights), 50)


class RunnerTests(Tree):
    def run_runner(self, *extra, timeout=3, shards_n=3):
        cmd = [sys.executable, str(SHARDS_PY), 'run', '--root', str(self.root), '--tests-dir', 'tests',
               '--shards', str(shards_n), '--timeout', str(timeout), *extra]
        env = {k: v for k, v in os.environ.items() if k != 'SUITE_SHARDS_KEEP'}
        return subprocess.run(cmd, capture_output=True, text=True, timeout=120, env=env)

    def test_counts_exit_status_timeout_and_summary_of_a_mixed_tree(self):
        self.put('tests/test_ok.py', PASSING)
        self.put('tests/test_bad.py', FAILING)
        self.put('tests/test_slow.py', SLEEPING)
        done = self.run_runner(timeout=3)
        out = done.stdout
        self.assertEqual(done.returncode, 1, out)
        # the shard that overstays is named, and was killed
        self.assertRegex(out, r'suite-shards: shard \d/3 TIMED OUT after 3s and was killed')
        self.assertRegex(out, r'File ".*test_slow\.py", line \d+ in test_sleeps', 'the test it was in')
        # 3 + 2 tests ran; the sleeping shard printed no result and counts as one error, the failure as one failure
        self.assertIn('Ran 5 tests in ', out)
        self.assertEqual(out.splitlines()[-1], 'FAILED (failures=1, errors=2)', out)   # timeout + guard (5 of 6 ran)
        self.assertIn('GUARD FAILED: the shards ran 5 tests and discover finds 6', out)
        # the failing shard's traceback is printed complete, after the header of its shard
        self.assertRegex(out, r'=== shard \d/3: \d+s\n(?:.*\n)*?.*AssertionError: 1 != 2')
        self.assertIn('test_broken', out)
        # a final problem line names what failed
        self.assertRegex(out, r'suite-shards: 3 shards, 3 problem\(s\): shard \d/3, shard \d/3 \(timed out\), guard')

    def test_the_timed_out_shard_leaves_no_process_behind(self):
        self.put('tests/test_slow.py', SLEEPING)
        keep = Path(tempfile.mkdtemp(prefix='suite-shards-keep-'))
        self.addCleanup(shutil.rmtree, keep, True)
        env = {**os.environ, 'SUITE_SHARDS_KEEP': '1', 'TMPDIR': str(keep)}
        done = subprocess.run([sys.executable, str(SHARDS_PY), 'run', '--root', str(self.root), '--tests-dir', 'tests',
                               '--shards', '1', '--timeout', '2'], capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(done.returncode, 1, done.stdout)
        pids = list(keep.rglob('child.pid'))
        self.assertEqual(len(pids), 1, done.stdout)
        pid = int(pids[0].read_text())
        gone = False
        for _ in range(50):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                gone = True
                break
            except PermissionError:
                break
            time.sleep(0.1)
        if not gone:
            try:
                os.kill(pid, 9)   # our own child, never left behind by the test either
            except OSError:
                pass
        self.assertTrue(gone, 'the sleeping child of the killed shard is still alive')

    def test_a_green_tree_passes_and_the_guard_agrees_with_discover(self):
        self.put('tests/test_ok.py', PASSING)
        self.put('tests/test_ok2.py', PASSING)
        self.put('tests/test_home.py', HOME_PROBE)
        done = self.run_runner(timeout=60)
        out = done.stdout
        self.assertEqual(done.returncode, 0, out)
        self.assertIn('guard ok: the shards ran the 7 tests discover finds', out)
        self.assertIn('Ran 7 tests in ', out)
        self.assertEqual(out.splitlines()[-1], 'OK')
        self.assertNotIn('FAILED', out)

    def test_each_shard_has_its_own_log_and_output_is_printed_one_shard_after_another(self):
        self.put('tests/test_ok.py', PASSING)
        self.put('tests/test_ok2.py', PASSING)
        done = self.run_runner(timeout=60, shards_n=2)
        headers = [m.start() for m in re.finditer(r'^=== shard \d/2: ', done.stdout, re.M)]
        results = [m.start() for m in re.finditer(r'^Ran 3 tests in ', done.stdout, re.M)]
        self.assertEqual(len(headers), 2, done.stdout)
        self.assertEqual(len(results), 2, done.stdout)
        # header 1, its result, header 2, its result: not interleaved
        self.assertLess(headers[0], results[0])
        self.assertLess(results[0], headers[1])
        self.assertLess(headers[1], results[1])

    @unittest.skipIf(sys.version_info < (3, 12), 'unittest lists no durations')
    def test_it_says_what_each_file_took_and_keeps_the_list_out_of_the_logs(self):
        # the clock of each process moves only when a test says so: the seconds do not depend on how busy the machine is
        clock = 'import time, unittest\nnow = [0.0]\ntime.perf_counter = lambda: now[0]\ndef spend(s): now[0] += s\n'
        self.put('tests/test_slow.py', clock + 'class S(unittest.TestCase):\n'
                                               '    def test_a(self): spend(0.7)\n    def test_b(self): spend(0.7)\n')
        self.put('tests/test_quick.py', clock + 'class Q(unittest.TestCase):\n    def test_a(self): spend(0.3)\n')
        done = self.run_runner(timeout=60, shards_n=2)
        text = done.stdout
        self.assertEqual(done.returncode, 0, text)
        self.assertIn('suite-shards: seconds per file (1 or more): slow 1\n', text)
        self.assertRegex(text, r'suite-shards: processor: \d+s used of \d+s \(\d+ cores for \d+s\)')
        self.assertNotIn('Slowest test durations', text)

    def test_skipped_tests_are_added_up_and_shown_on_the_last_line(self):
        self.put('tests/test_ok.py', PASSING)
        self.put('tests/test_skip.py', SKIPPING)
        done = self.run_runner(timeout=60, shards_n=2)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn('Ran 5 tests in ', done.stdout)
        self.assertEqual(done.stdout.splitlines()[-1], 'OK (skipped=2)')
        self.put('tests/test_bad.py', FAILING)
        done = self.run_runner(timeout=60, shards_n=3)
        self.assertEqual(done.stdout.splitlines()[-1], 'FAILED (failures=1, errors=0, skipped=2)')

    def test_an_expected_failure_is_no_failure_and_is_counted_apart(self):
        self.put('tests/test_ok.py', PASSING)
        self.put('tests/test_known.py', FORESEEN)
        for shards_n in (0, 1):
            done = self.run_runner(timeout=60, shards_n=shards_n)
            self.assertEqual(done.returncode, 0, done.stdout)
            self.assertEqual(done.stdout.splitlines()[-1], 'OK (expected failures=2)')
            self.assertNotIn('red files', done.stdout)

    def test_a_real_failure_next_to_expected_ones_keeps_its_number(self):
        self.put('tests/test_ok.py', PASSING)
        self.put('tests/test_real.py', REAL_TOO)
        done = self.run_runner(timeout=60, shards_n=0)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertEqual(done.stdout.splitlines()[-1], 'FAILED (failures=1, errors=1, expected failures=2)')
        self.assertIn('suite-shards: red files: tests/test_real.py\n', done.stdout)

    def test_an_unexpected_success_alone_is_red_by_the_exit_code_of_its_file(self):
        """The counts say nothing of it: only its process ends in red."""
        self.put('tests/test_ok.py', PASSING)
        self.put('tests/test_mended.py', MENDED)
        done = self.run_runner(timeout=60, shards_n=0)
        line = 'FAILED (expected failures=2, unexpected successes=1)'
        self.assertIn(f'\n{line}\n', done.stdout)
        self.assertEqual(shards.parse_log(f'Ran 4 tests in 0.1s\n\n{line}\n'), (4, 0, 0, 0, 2))
        self.assertRegex(done.stdout, r'finished in \d+s: FAILED \(exit 1\) \(tests/test_mended\.py\)')
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertEqual(done.stdout.splitlines()[-1], 'FAILED (failures=0, errors=1, expected failures=2)')
        self.assertRegex(done.stdout, r'1 problem\(s\): shard \d/2\nsuite-shards: red files: tests/test_mended\.py\n')

    def test_a_count_that_differs_from_discover_fails_the_step(self):
        self.put('tests/test_ok.py', PASSING)
        done = self.run_runner('--expect-tests', '4', timeout=60, shards_n=1)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn('GUARD FAILED: the shards ran 3 tests and discover finds 4', done.stdout)
        self.assertEqual(done.stdout.splitlines()[-1], 'FAILED (failures=0, errors=1)')

    def test_a_shard_that_dies_without_a_result_is_an_error_never_green(self):
        self.put('tests/test_ok.py', PASSING)
        self.put('tests/test_die.py', 'import os\nos._exit(7)\n')
        done = self.run_runner(timeout=60, shards_n=2)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn('FAILED (failures=0, errors=', done.stdout.splitlines()[-1])
        self.assertIn('problem(s):', done.stdout)
        self.assertIn('suite-shards: red files: tests/test_die.py\n', done.stdout)

    def test_a_file_cut_half_way_is_red_and_its_missing_tests_are_named(self):
        self.put('tests/test_ok.py', PASSING)
        for name, cut in (('exit', 'os._exit(0)'), ('kill', 'os.kill(os.getpid(), 9)')):
            self.put('tests/test_cut.py', 'import os, unittest\nclass K(unittest.TestCase):\n'
                                          f'    def test_a(self): pass\n    def test_b(self): {cut}\n    def test_c(self): pass\n')
            done = self.run_runner(timeout=60, shards_n=0)
            self.assertEqual(done.returncode, 1, name + done.stdout)
            self.assertRegex(done.stdout, r'finished in \d+s: FAILED \(.*\) \(tests/test_cut\.py\)')
            self.assertRegex(done.stdout, r'problem\(s\): shard \d/2, guard')
            self.assertIn('GUARD never ended (3): tests.test_cut.K.test_a, tests.test_cut.K.test_b, tests.test_cut.K.test_c',
                          done.stdout)
            self.assertRegex(done.stdout.splitlines()[-1], r'^FAILED \(failures=0, errors=\d\)$')

    def test_as_many_tests_as_discover_finds_but_other_ones_is_red(self):
        self.put('tests/test_two_faces.py', 'import sys, unittest\nclass T(unittest.TestCase): pass\n'
                                            'name = "test_run" if "suite_shards" in sys.argv[0] else "test_listed"\n'
                                            'setattr(T, name, lambda self: None)\n')
        done = self.run_runner(timeout=60, shards_n=0)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn('GUARD never ended (1): tests.test_two_faces.T.test_listed', done.stdout)
        self.assertIn('GUARD not in discover (1): tests.test_two_faces.T.test_run', done.stdout)

    def test_the_mark_of_a_run_is_the_one_of_the_list_of_its_checkout(self):
        self.put('tests/test_ok.py', PASSING)
        self.put('tests/test_skip.py', SKIPPING)
        listed = subprocess.run([sys.executable, str(SHARDS_PY), 'names', '--root', str(self.root), '--tests-dir', 'tests'],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertEqual(listed.stdout.split(), ['tests.test_ok.A.test_one', 'tests.test_ok.A.test_three',
                                                 'tests.test_ok.A.test_two', 'tests.test_skip.E.test_skipped',
                                                 'tests.test_skip.E.test_skips_itself'])
        mark = re.search(r'list of 5 tests: ([0-9a-f]{16})$', listed.stderr.strip()).group(1)
        self.assertIn(f'suite-shards: list of the 5 tests that ended: {mark}', self.run_runner(timeout=60, shards_n=0).stdout)

    def test_the_list_is_red_when_a_file_does_not_load(self):
        self.put('tests/test_ok.py', PASSING)
        self.put('tests/test_gone.py', 'import no_such_module_at_all\n')
        listed = subprocess.run([sys.executable, str(SHARDS_PY), 'names', '--root', str(self.root), '--tests-dir', 'tests'],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(listed.returncode, 1, listed.stderr)
        self.assertIn('did not load (1): ', listed.stderr)
        self.assertIn('test_gone', listed.stderr)

    def test_only_the_files_it_is_given_run_and_the_guard_asks_for_all_of_their_tests(self):
        self.put('tests/test_ok.py', PASSING)
        self.put('tests/test_ok2.py', PASSING)
        self.put('tests/test_bad.py', FAILING)
        done = self.run_runner('tests/test_ok.py', './tests/test_ok2.py', 'tests/test_ok.py', timeout=60, shards_n=0)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn('suite-shards: 2 shards, ', done.stdout)
        self.assertIn('guard ok: the shards ran the 6 tests discover finds in these files', done.stdout)
        cut = 'import os, unittest\nclass A(unittest.TestCase):\n    def test_a(self): pass\n    def test_b(self): os._exit(0)\n'
        self.put('tests/test_ok2.py', cut)
        done = self.run_runner('tests/test_ok.py', 'tests/test_ok2.py', timeout=60, shards_n=0)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertRegex(done.stdout, r'GUARD never ended \(\d\): .*test_ok2\.A\.test_b')

    def test_a_file_it_is_given_that_discover_does_not_load_stops_it_by_name(self):
        self.put('tests/test_ok.py', PASSING)
        self.put('tests/loose/test_x.py', PASSING)     # a folder that is not a package
        self.put('other/test_y.py', PASSING)
        for name in ('tests/test_gone.py', 'tests/loose/test_x.py', 'other/test_y.py', 'tests', 'tests/__init__.py'):
            with self.subTest(name):
                done = self.run_runner('tests/test_ok.py', name, timeout=60)
                self.assertEqual(done.returncode, 2, done.stdout)
                self.assertIn(name, done.stderr)
                self.assertNotIn('Ran ', done.stdout)

    def test_files_without_a_single_test_are_red(self):
        """unittest says `NO TESTS RAN` and leaves with an error: in parts, zero of zero must not read as all of them."""
        self.put('tests/test_ok.py', PASSING)
        for text in ('', 'def test_loose(): assert False\n', 'def load_tests(loader, tests, pattern): return loader.suiteClass()\n'):
            self.put('tests/test_none.py', text)
            with self.subTest(text):
                done = self.run_runner('tests/test_none.py', timeout=60, shards_n=0)
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertIn('suite-shards: GUARD FAILED: the shards ran 0 tests', done.stdout)
                self.assertEqual(done.stdout.splitlines()[-1], 'FAILED (failures=0, errors=1)')
        done = self.run_runner('tests/test_none.py', 'tests/test_ok.py', timeout=60, shards_n=0)
        self.assertEqual(done.returncode, 0, done.stdout)

    def test_more_shards_than_files_run_one_shard_per_file(self):
        self.put('tests/test_ok.py', PASSING)
        done = self.run_runner(timeout=60, shards_n=8)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn('suite-shards: 1 shards, 0 problem(s)', done.stdout)


    def test_one_shard_per_file_runs_as_many_at_a_time_as_workers(self):
        here = str(self.root)
        probe = ('import os, time, unittest\nclass P(unittest.TestCase):\n    def test_a(self):\n'
                 f'        mine = {here!r} + "/at-" + str(os.getpid())\n        open(mine, "w").close()\n'
                 f'        time.sleep(0.6)\n        alive = [p for p in os.listdir({here!r}) if p.startswith("at-")]\n'
                 '        os.remove(mine)\n        self.assertLessEqual(len(alive), 2, alive)\n')
        for i in range(5):
            self.put(f'tests/test_p{i}.py', probe)
        done = self.run_runner('--workers', '2', timeout=60, shards_n=0)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn('suite-shards: 5 shards, 2 at a time', done.stdout)
        self.assertRegex(done.stdout, r'shard \d/5 finished in \d+s: ok \(tests/test_p3\.py\)')
        self.assertIn('guard ok: the shards ran the 5 tests discover finds', done.stdout)

    def test_the_longest_file_of_the_last_run_starts_first(self):
        for name in ('test_a', 'test_b', 'test_new'):
            self.put(f'tests/{name}.py', PASSING)
        kept = self.root / 'seconds.json'
        kept.write_text('{"seconds": {"tests/test_b.py": 90.4, "tests/test_a.py": 2, "tests/test_gone.py": 500}}')
        with mock.patch.object(shards, 'known_seconds', lambda read=shards.known_seconds: read(kept)):
            plan, weights = shards.make_plan(self.root, 'tests', 0)
        self.assertEqual(plan, [['tests/test_b.py'], ['tests/test_new.py'], ['tests/test_a.py']])   # the new one: its 3 tests
        self.assertEqual(weights['tests/test_b.py'], 90)
        for broken in ('', '[]', '{"seconds": 3}', '{"seconds": {"tests/test_a.py": "x"}}'):
            kept.write_text(broken)
            self.assertEqual(shards.known_seconds(kept), {}, broken)

    def test_the_record_says_how_every_test_ended(self):
        self.put('tests/test_ok.py', PASSING)
        self.put('tests/test_bad.py', FAILING)
        self.put('tests/test_skip.py', SKIPPING)
        self.put('tests/test_odd.py', ODD)
        record = self.root / 'record.json'
        done = self.run_runner('--record', str(record), timeout=60, shards_n=0)
        self.assertEqual(done.returncode, 1, done.stdout)
        ended = json.loads(record.read_text())['tests']
        self.assertEqual({name.split('.', 2)[2]: how for name, how in ended.items() if 'Never' not in name}, {
            'A.test_one': 'passed', 'A.test_two': 'passed', 'A.test_three': 'passed',
            'B.test_fine': 'passed', 'B.test_broken': 'failed',
            'E.test_skipped': 'skipped', 'E.test_skips_itself': 'skipped',
            'O.test_expected': 'expected failure', 'O.test_unexpected': 'unexpected success', 'O.test_subtest': 'failed',
            'O.test_skipped_part': 'skipped', 'O.test_late': 'failed'})
        self.assertNotIn('tests.test_odd.Never.test_never', ended)

    def test_a_file_without_tests_is_not_a_failure(self):
        self.put('tests/test_ok.py', PASSING)
        self.put('tests/test_none.py', 'x = 1\n')
        done = self.run_runner(timeout=60, shards_n=0)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn('guard ok: the shards ran the 3 tests discover finds', done.stdout)


class AffectedRunTests(unittest.TestCase):
    """What the recipe of this repository does with the tests that a change reaches."""

    def setUp(self):
        self.repo = Path(__file__).resolve().parents[4]
        self.affected = json.loads((self.repo / '.claude' / 'cloud-tests.json').read_text(encoding='utf-8'))['affected']

    def test_they_run_in_parts_with_few_at_a_time_because_it_also_runs_on_the_machine_of_whoever_asks(self):
        words = self.affected['run'].split()
        self.assertEqual(words[:3], ['python3', 'scripts/cloud/suite_shards.py', 'run'])
        self.assertEqual((words[-1], words[words.index('--shards') + 1]), ('{tests}', '0'))
        self.assertIn(int(words[words.index('--workers') + 1]), (2, 3))

    def test_every_file_that_can_be_chosen_is_one_that_discover_loads(self):
        chosen = {p.relative_to(self.repo).as_posix() for pattern in self.affected['tests'] for p in self.repo.glob(pattern)}
        self.assertTrue(chosen)
        self.assertEqual(chosen - set(shards.discover_files(self.repo, 'scripts/toolkit/tests')), set())


class FullSuiteScriptTests(Tree):
    def bash(self, script, env=None):
        merged = {k: v for k, v in os.environ.items() if not k.startswith('FULL_SUITE_')}
        merged.update(env or {})
        return subprocess.run(['bash', '-c', script], capture_output=True, text=True, timeout=120, env=merged,
                              cwd=str(REPO_ROOT))

    def test_the_script_is_valid_shell_and_sourcing_it_runs_nothing(self):
        self.assertEqual(subprocess.run(['bash', '-n', str(FULL_SUITE)], capture_output=True).returncode, 0)
        done = self.bash(f'source "{FULL_SUITE}"; echo sourced')
        self.assertEqual(done.stdout.strip(), 'sourced', done.stderr)

    def test_one_shard_runs_discover_in_series_as_before_and_more_shards_run_the_planner(self):
        stub = f'source "{FULL_SUITE}"; run_step() {{ echo "STEP $1 :: ${{*:2}}"; }}; discover_step'
        serial = self.bash(stub, {'FULL_SUITE_SHARDS': '1'}).stdout
        self.assertIn('STEP toolkit tests (discover) :: python3 -m unittest discover -s scripts/toolkit/tests -t .', serial)
        four = self.bash(stub, {'FULL_SUITE_SHARDS': '4', 'FULL_SUITE_SHARD_TIMEOUT_S': '99'}).stdout
        self.assertIn('python3 scripts/cloud/suite_shards.py run --shards 4 --timeout 99', four)
        self.assertNotIn('--shared-home', four)
        shared = self.bash(stub, {'FULL_SUITE_SHARDS': '2', 'FULL_SUITE_SHARED_HOME': '1'}).stdout
        self.assertIn('--shards 2 --timeout 2100 --shared-home', shared)
        bad = self.bash(stub, {'FULL_SUITE_SHARDS': 'many'}).stdout
        self.assertIn('discover -s scripts/toolkit/tests -t .', bad)
        cores = self.bash(stub).stdout
        self.assertRegex(cores, r'suite_shards\.py run --shards 0 --timeout 2100 --workers [1-9]\d* --record /\S+')
        four = self.bash(f'nproc() {{ echo 4; }}; {stub}').stdout
        self.assertIn('--workers 6 ', four)      # the tests wait half of their time
        self.assertIn('--workers 7 ', self.bash(stub, {'FULL_SUITE_WORKERS': '7'}).stdout)
        self.assertIn('--workers 1 ', self.bash(stub, {'FULL_SUITE_WORKERS': 'many'}).stdout)

    def test_the_contracts_read_the_discover_step_unless_it_ran_in_series(self):
        stub = (f'source "{FULL_SUITE}"; run_step() {{ echo "STEP $1 :: ${{*:2}}"; }}; discover_step; contracts_step; '
                '[ -e "${ended_record:-/nowhere}" ] || echo clean')
        read = self.bash(stub).stdout
        record = re.search(r'--record (\S+)', read).group(1)
        self.assertIn(f'STEP behaviour contracts run :: python3 -m scripts.toolkit.behavior_check run --all --ran {record}\n', read)
        self.assertIn('clean', read)
        again = self.bash(stub, {'FULL_SUITE_SHARDS': '1'}).stdout
        self.assertIn('STEP behaviour contracts run :: python3 -m scripts.toolkit.behavior_check run --all\n', again)

    def test_a_step_next_to_the_others_is_reported_like_the_rest(self):
        start = f'source "{FULL_SUITE}"; start_aside "aside" bash -c '
        end = '; run_step "first" echo one; finish_aside; summary; echo "exit=$?"'
        good = self.bash(start + "'echo its output; sleep 1'" + end).stdout
        self.assertLess(good.index('=== first: ok'), good.index('its output'))
        self.assertRegex(good, r'=== aside: ok in \d+s')
        self.assertRegex(good, r'    aside: \d+s, next to the others\n')
        self.assertIn('steps_failed=0\nexit=0', good)
        bad = self.bash(start + "'echo its output; exit 3'" + end).stdout
        self.assertIn('=== aside: FAILED (exit 3)', bad)
        self.assertIn('steps_failed=1 failed: aside\nexit=1', bad)
        cut = self.bash(f'source "{FULL_SUITE}"; start_aside "aside" sleep 3; kill -KILL $aside_pid; '
                        'finish_aside; summary; echo "exit=$?"').stdout
        self.assertIn('steps_failed=1 failed: aside\nexit=1', cut)

    def test_the_summary_line_keeps_its_format_and_adds_up_the_shards(self):
        self.put('tests/test_ok.py', PASSING)
        self.put('tests/test_bad.py', FAILING)
        runner = f'python3 "{SHARDS_PY}" run --root "{self.root}" --tests-dir tests --shards 2 --timeout 60'
        script = (f'source "{FULL_SUITE}"; run_step "toolkit tests (discover)" {runner}; '
                  'run_step "second" python3 -c "print(1)"; summary; echo "exit=$?"')
        done = self.bash(script)
        lines = done.stdout.splitlines()
        self.assertEqual(lines[-2], 'full-suite: tests=5 failures=1 errors=0 steps_failed=1 failed: toolkit tests (discover)',
                         done.stdout)
        self.assertEqual(lines[-1], 'exit=1')
        self.assertRegex(done.stdout, r'=== toolkit tests \(discover\): FAILED \(exit 1\) in \d+s')
        self.assertRegex(done.stdout, r'=== seconds per step\n    toolkit tests \(discover\): \d+s\n    second: \d+s\n')

    def test_a_green_run_ends_with_the_summary_line_and_exit_zero(self):
        self.put('tests/test_ok.py', PASSING)
        runner = f'python3 "{SHARDS_PY}" run --root "{self.root}" --tests-dir tests --shards 2 --timeout 60'
        done = self.bash(f'source "{FULL_SUITE}"; run_step "toolkit tests (discover)" {runner}; summary; echo "exit=$?"')
        lines = done.stdout.splitlines()
        self.assertEqual(lines[-2], 'full-suite: tests=3 failures=0 errors=0 steps_failed=0', done.stdout)
        self.assertEqual(lines[-1], 'exit=0')

    def test_the_summary_line_gives_the_expected_failures_apart(self):
        """In parallel and in series, where unittest itself writes the line that is read."""
        for text, counts, code in ((FORESEEN, 'tests=3 failures=0 errors=0 expected_failures=2 steps_failed=0', 0),
                                   (REAL_TOO, 'tests=5 failures=1 errors=1 expected_failures=2 steps_failed=1 failed: step', 1),
                                   (MENDED, None, 1)):
            self.put('tests/test_known.py', text)
            for runner in (f'python3 "{SHARDS_PY}" run --root "{self.root}" --tests-dir tests --shards 0 --timeout 60',
                           f'env -C "{self.root}" python3 -B -m unittest discover -s tests -t .'):
                with self.subTest(code=code, counts=counts, runner=runner.split()[0]):
                    lines = self.bash(f'source "{FULL_SUITE}"; run_step step {runner}; summary; echo "exit=$?"').stdout.splitlines()
                    self.assertEqual(lines[-1], f'exit={code}')
                    if counts:
                        self.assertEqual(lines[-2], f'full-suite: {counts}')
                    else:
                        self.assertRegex(lines[-2], r'^full-suite: tests=4 failures=0 errors=[01] expected_failures=2 steps_failed=1 ')


if __name__ == '__main__':
    unittest.main()
