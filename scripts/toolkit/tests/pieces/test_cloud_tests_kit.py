"""Tests for global/scripts/lib/cloud_tests_kit.py, the kit the cloud runner writes from its brief.

The pytest plugin is driven with fake reports (and with a real pytest when one is importable); the node preload with
a fake jest bin when node exists. Everything runs in temporary folders.
"""
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
import unittest.mock

from scripts.toolkit.paths import REPO_ROOT

KIT = str(REPO_ROOT / 'global/scripts/lib/cloud_tests_kit.py')


def load_kit():
    spec = importlib.util.spec_from_file_location('cloud_tests_kit_under_test', KIT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def has_pytest():
    return importlib.util.find_spec('pytest') is not None


class KitCase(unittest.TestCase):
    def setUp(self):
        self.kit = load_kit()
        self.dir = tempfile.mkdtemp(prefix='cloud-tests-kit-')
        self.addCleanup(shutil.rmtree, self.dir, True)

    def write(self, rel, text):
        path = os.path.join(self.dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(text)
        return path

    @staticmethod
    def read(path):
        with open(path, encoding='utf-8') as fh:
            return fh.read()


class PluginTest(KitCase):
    def plugin(self):
        ns = {}
        exec(compile(self.kit.PYTEST_PLUGIN, 'cloud_tests_pytest.py', 'exec'), ns)
        return ns

    @staticmethod
    def report(nodeid, when, outcome):
        return types.SimpleNamespace(nodeid=nodeid, when=when, failed=outcome == 'failed',
                                     skipped=outcome == 'skipped', passed=outcome == 'passed')

    def test_one_outcome_per_test(self):
        ns = self.plugin()
        rec = ns['_Recorder']()
        for args in (('t::ok', 'setup', 'passed'), ('t::ok', 'call', 'passed'), ('t::ok', 'teardown', 'passed'),
                     ('t::bad', 'call', 'failed'), ('t::fix', 'setup', 'failed'), ('t::skip', 'setup', 'skipped'),
                     ('t::td', 'call', 'passed'), ('t::td', 'teardown', 'failed'), ('t::x', 'call', 'skipped')):
            rec.pytest_runtest_logreport(self.report(*args))
        self.assertEqual(rec.out, {'t::ok': 'passed', 't::bad': 'failed', 't::fix': 'error', 't::skip': 'skipped',
                                   't::td': 'error', 't::x': 'skipped'})
        os.environ['CLOUD_TESTS_RESULTS_DIR'] = self.dir
        self.addCleanup(os.environ.pop, 'CLOUD_TESTS_RESULTS_DIR', None)
        rec.pytest_sessionfinish(None)
        files = [n for n in os.listdir(self.dir) if n.startswith('pytest-')]
        self.assertEqual(len(files), 1)
        self.assertIn('error\tt::fix', self.read(os.path.join(self.dir, files[0])))

    def test_only_the_outermost_session_records(self):
        ns = self.plugin()
        registered = []
        manager = types.SimpleNamespace(register=lambda plugin, name: registered.append(name))
        self.addCleanup(os.environ.pop, 'CLOUD_TESTS_PYTEST_ACTIVE', None)
        self.addCleanup(os.environ.pop, 'CLOUD_TESTS_RESULTS_DIR', None)
        os.environ.pop('CLOUD_TESTS_PYTEST_ACTIVE', None)
        os.environ.pop('CLOUD_TESTS_RESULTS_DIR', None)
        ns['pytest_configure'](types.SimpleNamespace(pluginmanager=manager))
        self.assertEqual(registered, [])                      # no results folder: nothing
        os.environ['CLOUD_TESTS_RESULTS_DIR'] = self.dir
        ns['pytest_configure'](types.SimpleNamespace(pluginmanager=manager, workerinput={}))
        self.assertEqual(registered, [])                      # an xdist worker: nothing
        outer = types.SimpleNamespace(pluginmanager=manager)
        ns['pytest_configure'](outer)
        inner = types.SimpleNamespace(pluginmanager=manager)
        ns['pytest_configure'](inner)                         # a pytest inside a test: nothing
        self.assertEqual(registered, ['cloud_tests_recorder'])
        ns['pytest_unconfigure'](inner)
        self.assertTrue(os.environ.get('CLOUD_TESTS_PYTEST_ACTIVE'))
        ns['pytest_unconfigure'](outer)
        self.assertIsNone(os.environ.get('CLOUD_TESTS_PYTEST_ACTIVE'))

    @unittest.skipUnless(has_pytest(), 'pytest is not importable here')
    def test_real_pytest_with_its_own_addopts_and_junitxml(self):
        proj = os.path.join(self.dir, 'proj')
        source = ['import pytest', '', '@pytest.fixture', 'def broken():', '    raise RuntimeError()', '',
                  'def test_ok(): pass', 'def test_bad(): assert 0', 'def test_err(broken): pass', '']
        self.write('proj/tests/test_a.py', '\n'.join(source))
        req = self.write('req.json', json.dumps({
            'run': 'r1', 'timeout_min': 2,
            'command': f'PYTEST_ADDOPTS=-q {sys.executable} -m pytest tests -p no:cacheprovider --junitxml=/dev/null'}))
        tmp = os.path.join(self.dir, 'tmp')
        os.makedirs(tmp)
        out = subprocess.run([sys.executable, KIT, 'run', req], cwd=proj, capture_output=True, text=True,
                             env=dict(os.environ, CLOUD_TESTS_KIT_TMP=tmp), timeout=120)
        result = json.loads(out.stdout.splitlines()[-1])
        self.assertEqual(result['tests_counts'], {'passed': 1, 'failed': 1, 'error': 1, 'skipped': 0}, out.stderr)
        self.assertEqual(result['tests_source'], 'hooks')


@unittest.skipUnless(shutil.which('node'), 'node is not installed')
class NodePreloadTest(KitCase):
    def run_node(self, script, *args):
        hooks = self.kit.install(os.path.join(self.dir, 'hooks'))
        env = self.kit.hook_env(os.environ, hooks, os.path.join(self.dir, 'results'))
        out = subprocess.run(['node', script, *args], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_jest_cli_gets_json_output(self):
        jest = self.write('node_modules/jest/bin/jest.js', 'console.log(JSON.stringify(process.argv.slice(2)))\n')
        args = self.run_node(jest, '--maxWorkers=3')
        self.assertEqual(args[:2], ['--maxWorkers=3', '--json'])
        self.assertTrue(args[2].startswith('--outputFile=' + os.path.join(self.dir, 'results', 'jest-')))

    def test_jest_that_already_writes_json_and_other_scripts_are_left_alone(self):
        jest = self.write('node_modules/jest-cli/bin/jest.js', 'console.log(JSON.stringify(process.argv.slice(2)))\n')
        self.assertEqual(self.run_node(jest, '--json', '--outputFile=x.json'), ['--json', '--outputFile=x.json'])
        other = self.write('node_modules/other/bin/jest-like.js', 'console.log(JSON.stringify(process.argv.slice(2)))\n')
        self.assertEqual(self.run_node(other, '-x'), ['-x'])

    def test_vitest_cli_gets_a_json_reporter_only_without_its_own(self):
        vitest = self.write('node_modules/vitest/vitest.mjs', 'console.log(JSON.stringify(process.argv.slice(2)))\n')
        args = self.run_node(vitest, 'run')
        self.assertEqual(args[:3], ['run', '--reporter=default', '--reporter=json'])
        self.assertTrue(args[3].startswith('--outputFile.json=' + os.path.join(self.dir, 'results', 'vitest-')))
        self.assertEqual(self.run_node(vitest, 'run', '--reporter=junit'), ['run', '--reporter=junit'])
        self.assertEqual(self.run_node(vitest, 'watch'), ['watch'])


class CollectTest(KitCase):
    def test_jest_json_to_lines(self):
        data = {'testResults': [
            {'name': os.path.join(self.dir, 't', 'a.test.js'), 'status': 'failed', 'assertionResults': [
                {'status': 'passed', 'fullName': 'math adds'}, {'status': 'failed', 'fullName': 'math  fails'},
                {'status': 'pending', 'title': 'later'}, {'status': 'todo', 'title': 'some day'}]},
            {'name': os.path.join(self.dir, 't', 'broken.test.js'), 'status': 'failed', 'assertionResults': []}]}
        path = self.write('results/jest-1.json', json.dumps(data))
        self.assertEqual(self.kit.jest_lines(path, self.dir), [
            ('passed', 't/a.test.js > math adds'), ('failed', 't/a.test.js > math fails'),
            ('skipped', 't/a.test.js > later'), ('skipped', 't/a.test.js > some day'), ('error', 't/broken.test.js')])
        self.write('results/vitest-1.json', json.dumps(data))   # vitest's json reporter writes jest's format
        lines, source = self.kit.collect(os.path.join(self.dir, 'results'), time.time(), self.dir)
        self.assertEqual((len(lines), source), (10, 'hooks'))

    JUNIT = ('<?xml version="1.0"?><testsuites><testsuite name="s"><testcase classname="t.a" name="ok"/>'
             '<testcase classname="t.a" name="bad"><failure/></testcase><testcase classname="t.a" name="sk"><skipped/>'
             '</testcase><testcase classname="t.a" name="err"><error/></testcase></testsuite></testsuites>')

    def test_junit_fallback_only_without_hook_results(self):
        since = time.time() - 1
        cache = os.path.join(self.dir, 'home', '.cache', 'proj')
        self.write('home/.cache/proj/junit.xml', self.JUNIT)
        self.write('home/.cache/proj/other.xml', '<config/>')
        lines, source = self.kit.collect(os.path.join(self.dir, 'results'), since, self.dir,
                                         roots=[os.path.join(self.dir, 'home')])
        self.assertEqual(source, 'junit')
        self.assertEqual(self.kit.counts_of(lines), {'passed': 1, 'failed': 1, 'error': 1, 'skipped': 1})
        self.assertTrue(os.path.isdir(cache))
        old = os.path.join(cache, 'junit.xml')
        os.utime(old, (since - 100, since - 100))           # written before the run: ignored
        self.assertEqual(self.kit.collect(os.path.join(self.dir, 'results'), since, self.dir,
                                          roots=[os.path.join(self.dir, 'home')]), ([], None))
        os.utime(old, None)
        self.write('results/pytest-1-1.tsv', 'passed\tt::x\nbogus\n')
        lines, source = self.kit.collect(os.path.join(self.dir, 'results'), since, self.dir,
                                         roots=[os.path.join(self.dir, 'home')])
        self.assertEqual((lines, source), ([('passed', 't::x')], 'hooks'))

    def test_gradle_results_five_levels_down_are_found(self):
        self.write('android/quick-actions/build/test-results/testDebugUnitTest/TEST-a.xml', self.JUNIT)
        lines, source = self.kit.collect(os.path.join(self.dir, 'results'), time.time() - 5, self.dir,
                                         roots=[self.dir])
        self.assertEqual((len(lines), source), (4, 'junit'))

    def test_request_junit_path_is_read_from_the_checkout(self):
        self.write('out/j.xml', self.JUNIT)
        lines, source = self.kit.collect(os.path.join(self.dir, 'results'), time.time(), self.dir, junit='out/j.xml')
        self.assertEqual((len(lines), source), (4, 'junit'))


class RunTest(KitCase):
    def run_kit(self, command, timeout_min=1):
        tmp = os.path.join(self.dir, 'tmp')
        os.makedirs(tmp, exist_ok=True)
        req = self.write('req.json', json.dumps({'run': 'rr', 'command': command, 'timeout_min': timeout_min}))
        out = subprocess.run([sys.executable, KIT, 'run', req], cwd=self.dir, capture_output=True, text=True,
                             env=dict(os.environ, CLOUD_TESTS_KIT_TMP=tmp), timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        result = json.loads(out.stdout.splitlines()[-1])
        with open(os.path.join(tmp, 'rr.result.json')) as fh:
            self.assertEqual(json.load(fh), result)
        return result, tmp

    def test_exit_code_log_and_environment_in_one_process(self):
        result, tmp = self.run_kit('echo "dir=$CLOUD_TESTS_RESULTS_DIR"; echo "pp=$PYTHONPATH"; '
                                   'echo "no=$NODE_OPTIONS"; exit 3')
        self.assertEqual(result['exit'], 3)
        self.assertIsNone(result['tests_file'])
        log = self.read(os.path.join(tmp, 'rr.log'))
        self.assertIn('dir=' + os.path.join(tmp, 'rr.results'), log)
        self.assertIn('pp=' + os.path.join(tmp, 'rr.hooks'), log)
        self.assertIn('cloud_tests_node.js', log)
        self.assertTrue(os.path.exists(os.path.join(tmp, 'rr.hooks', 'cloud_tests_pytest-1.dist-info',
                                                    'entry_points.txt')))

    def test_the_result_says_what_machine_it_ran_on(self):
        kit = load_kit()
        result, _ = self.run_kit('sleep 0.3')
        self.assertEqual(set(result['machine']), {'model', 'busy_pct', 'taken_pct'}, result)
        self.assertEqual(kit.cpu_shares([100, 0, 50, 800, 50, 0, 0, 0, 7, 0], [400, 0, 150, 1300, 50, 0, 0, 100, 9, 0]),
                         {'busy_pct': 40, 'taken_pct': 10})     # guest time is already in user time: not added again
        self.assertEqual(kit.cpu_shares([1] * 10, [1] * 10), {})
        self.assertEqual(kit.cpu_shares(None, [1] * 10), {})

    def test_the_line_of_a_result_says_how_much_processor_it_used(self):
        loader = importlib.machinery.SourceFileLoader('cloud_tests_lines', os.path.join(os.path.dirname(os.path.dirname(KIT)), 'cloud-tests'))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
        result = {'exit': 0, 'duration_s': 9, 'summary': 'ok', 'machine': {'model': 'A CPU', 'busy_pct': 48, 'taken_pct': 0}}
        run = {'state': 'done', 'suite': 'full', 'sha': 'a' * 40, 'result': result}
        self.assertTrue(module.describe('r', run, 0).endswith('summary="ok" cpu_busy_pct=48 cpu_taken_pct=0'))
        for other in (None, 'text', {'model': 'A CPU'}):       # a result of before, or one that the runner wrote by hand
            self.assertTrue(module.describe('r', dict(run, result=dict(result, machine=other)), 0).endswith('summary="ok"'))

    def test_timeout_stops_the_group_with_124(self):
        start = time.time()
        result, _ = self.run_kit('sleep 60 & sleep 60', timeout_min=0.02)
        self.assertEqual(result['exit'], 124)
        self.assertLess(time.time() - start, 30)

    def test_tests_file_from_hook_results(self):
        result, tmp = self.run_kit('mkdir -p "$CLOUD_TESTS_RESULTS_DIR"; '
                                   'printf "passed\\ta::b\\nfailed\\ta::c\\n" > "$CLOUD_TESTS_RESULTS_DIR/pytest-9-9.tsv"')
        self.assertEqual(result['tests_file'], 'runs/rr.tests.tsv')
        self.assertEqual(result['tests_counts'], {'passed': 1, 'failed': 1, 'error': 0, 'skipped': 0})
        self.assertEqual(self.read(os.path.join(tmp, 'rr.tests.tsv')), 'passed\ta::b\nfailed\ta::c\n')


class ArtifactCase(KitCase):
    """Packing and publishing of build artifacts, against a local bare repository standing for `origin`."""

    RID = '20261202-101500-ab12'

    def setUp(self):
        super().setUp()
        self.kit.PART_BYTES = 8
        self.kit.PUSH_RETRY_S = 0
        gitconfig = os.path.join(self.dir, 'gitconfig')
        with open(gitconfig, 'w') as fh:
            fh.write('[user]\n\tname = Dev\n\temail = dev@example.test\n[init]\n\tdefaultBranch = main\n')
        self.env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        self.env.update(GIT_CONFIG_GLOBAL=gitconfig, GIT_CONFIG_SYSTEM=os.devnull)
        patcher = unittest.mock.patch.dict(os.environ, self.env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.origin = os.path.join(self.dir, 'origin.git')
        self.git('init', '-q', '--bare', '-b', 'main', self.origin, cwd=self.dir)
        self.checkout = os.path.join(self.dir, 'checkout')
        self.git('init', '-q', '-b', 'main', self.checkout, cwd=self.dir)
        self.git('remote', 'add', 'origin', self.origin, cwd=self.checkout)
        self.write('checkout/README', 'x\n')
        self.git('add', '-A', cwd=self.checkout)
        self.git('commit', '-qm', 'init', cwd=self.checkout)
        self.sha = self.git('rev-parse', 'HEAD', cwd=self.checkout)
        self.tree = self.git('rev-parse', 'HEAD^{tree}', cwd=self.checkout)
        self.out = os.path.join(self.dir, 'artifacts')

    def git(self, *args, cwd):
        return subprocess.run(['git', *args], cwd=cwd, env=os.environ, check=True, capture_output=True,
                              text=True).stdout.strip()

    def req(self, globs=('out/*.aab',), **extra):
        return dict({'run': self.RID, 'sha': self.sha, 'tree': self.tree, 'target': 'android-release',
                     'artifacts': list(globs), 'max_mb': 300}, **extra)

    def pack(self, globs=('out/*.aab',), **extra):
        return self.kit.pack_artifacts(self.req(globs, **extra), self.checkout, self.out)

    def publish(self, **extra):
        return self.kit.publish_artifacts(self.req(**extra), self.out, self.checkout)

    def remote_refs(self):
        return self.git('for-each-ref', '--format=%(refname) %(objectname)', cwd=self.origin)

    def joined(self, manifest_entry):
        data = b''
        for n in range(1, manifest_entry['parts'] + 1):
            with open(os.path.join(self.out, '%s.part.%02d' % (manifest_entry['name'], n)), 'rb') as fh:
                data += fh.read()
        return data


class PackTest(ArtifactCase):
    def test_a_file_is_split_into_parts_with_a_manifest_that_describes_it(self):
        self.write('checkout/out/app.aab', 'A' * 20)
        manifest = self.pack()
        entry = manifest['files'][0]
        self.assertEqual((entry['name'], entry['path'], entry['bytes'], entry['parts']), ('app.aab', 'out/app.aab', 20, 3))
        self.assertEqual(entry['sha256'], hashlib.sha256(b'A' * 20).hexdigest())
        sizes = [os.path.getsize(os.path.join(self.out, 'app.aab.part.%02d' % n)) for n in (1, 2, 3)]
        self.assertEqual(sizes, [8, 8, 4])
        self.assertEqual(self.joined(entry), b'A' * 20)
        with open(os.path.join(self.out, 'manifest.json')) as fh:
            on_disk = json.load(fh)
        self.assertEqual(on_disk, manifest)
        self.assertEqual({k: manifest[k] for k in ('run', 'target', 'commit', 'tree')},
                         {'run': self.RID, 'target': 'android-release', 'commit': self.sha, 'tree': self.tree})
        self.assertEqual(manifest['version'], 1)

    def test_a_file_that_fits_one_part_has_one_part(self):
        self.write('checkout/out/a.aab', 'abc')
        manifest = self.pack()
        self.assertEqual(manifest['files'][0]['parts'], 1)
        self.assertTrue(os.path.exists(os.path.join(self.out, 'a.aab.part.01')))

    def test_files_are_sorted_and_listed_once_even_when_two_patterns_match(self):
        for name in ('b.aab', 'a.aab'):
            self.write('checkout/out/' + name, name)
        manifest = self.pack(('out/*.aab', 'out/a.aab'))
        self.assertEqual([f['name'] for f in manifest['files']], ['a.aab', 'b.aab'])

    def test_a_pattern_that_matches_no_file_is_an_error_naming_it(self):
        with self.assertRaises(self.kit.ArtifactError) as caught:
            self.pack(('out/*.aab',))
        self.assertIn('out/*.aab', str(caught.exception))
        self.assertNotIn('\n', str(caught.exception))

    def test_a_directory_is_not_a_file(self):
        os.makedirs(os.path.join(self.checkout, 'out', 'dir.aab'))
        with self.assertRaises(self.kit.ArtifactError):
            self.pack()

    def test_two_files_with_one_basename_are_an_error(self):
        self.write('checkout/out/x/app.aab', '1')
        self.write('checkout/out/y/app.aab', '2')
        with self.assertRaises(self.kit.ArtifactError) as caught:
            self.pack(('out/*/app.aab',))
        self.assertIn('app.aab', str(caught.exception))

    def test_a_total_over_the_cap_is_refused_before_any_file_is_read(self):
        path = os.path.join(self.checkout, 'out', 'big.aab')
        os.makedirs(os.path.dirname(path))
        with open(path, 'wb') as fh:
            fh.truncate(2 * 1024 * 1024)
        with self.assertRaises(self.kit.ArtifactError) as caught:
            self.pack(max_mb=1)
        self.assertIn('max_mb', str(caught.exception))
        self.assertFalse([n for n in os.listdir(self.out) if '.part.' in n] if os.path.isdir(self.out) else [])

    def test_a_symlink_that_leaves_the_checkout_is_refused_and_one_that_stays_is_followed(self):
        outside = os.path.join(self.dir, 'secret.aab')
        with open(outside, 'w') as fh:
            fh.write('secret')
        os.makedirs(os.path.join(self.checkout, 'out'))
        os.symlink(outside, os.path.join(self.checkout, 'out', 'leak.aab'))
        with self.assertRaises(self.kit.ArtifactError) as caught:
            self.pack()
        self.assertIn('outside', str(caught.exception))
        os.remove(os.path.join(self.checkout, 'out', 'leak.aab'))
        self.write('checkout/real/app.bin', 'inside')
        os.symlink(os.path.join(self.checkout, 'real', 'app.bin'), os.path.join(self.checkout, 'out', 'link.aab'))
        manifest = self.pack()
        self.assertEqual(manifest['files'][0]['name'], 'link.aab')
        self.assertEqual(self.joined(manifest['files'][0]), b'inside')

    def test_a_pattern_cannot_escape_the_checkout(self):
        with self.assertRaises(self.kit.ArtifactError):
            self.pack(('../*.aab',))
        with self.assertRaises(self.kit.ArtifactError):
            self.pack(('/etc/passwd',))


class PublishTest(ArtifactCase):
    def packed(self):
        self.write('checkout/out/app.aab', 'A' * 20)
        return self.pack()

    def test_the_artifacts_become_one_orphan_commit_on_the_run_branch(self):
        manifest = self.packed()
        fields = self.publish()
        self.assertEqual(fields['artifact_branch'], 'cloud-artifacts/' + self.RID)
        self.assertEqual(fields['artifacts'], [{'name': 'app.aab', 'bytes': 20, 'sha256': manifest['files'][0]['sha256']}])
        refs = self.remote_refs().splitlines()
        self.assertEqual(refs, ['refs/heads/cloud-artifacts/%s %s' % (self.RID, fields['artifacts_commit'])])
        listing = self.git('ls-tree', '-r', '--name-only', fields['artifacts_commit'], cwd=self.origin).split()
        self.assertEqual(sorted(listing), ['app.aab.part.01', 'app.aab.part.02', 'app.aab.part.03', 'manifest.json'])
        parents = self.git('rev-list', '--parents', '-n', '1', fields['artifacts_commit'], cwd=self.origin).split()
        self.assertEqual(parents, [fields['artifacts_commit']], 'the commit is not an orphan')
        self.assertFalse(os.path.exists(os.path.join(self.out, '.git')), 'the scratch repository was left behind')

    def test_the_commit_is_not_made_by_the_assistant(self):
        self.packed()
        os.environ['GIT_AUTHOR_NAME'] = 'Claude'
        os.environ['GIT_AUTHOR_EMAIL'] = 'noreply@anthropic.com'
        with self.assertRaises(self.kit.ArtifactError) as caught:
            self.publish()
        self.assertIn('identity', str(caught.exception))
        self.assertEqual(self.remote_refs(), '')

    def test_a_rejected_push_is_tried_three_times_and_reported_in_one_line(self):
        self.packed()
        hook = os.path.join(self.origin, 'hooks', 'pre-receive')
        with open(hook, 'w') as fh:
            fh.write('#!/bin/sh\necho x >> "%s/attempts.log"\necho "no space left" >&2\nexit 1\n' % self.dir)
        os.chmod(hook, 0o755)
        with self.assertRaises(self.kit.ArtifactError) as caught:
            self.publish()
        self.assertEqual(self.read(os.path.join(self.dir, 'attempts.log')).count('x'), 3)
        self.assertNotIn('\n', str(caught.exception))
        self.assertIn('no space left', str(caught.exception))
        self.assertEqual(self.remote_refs(), '')

    def test_nothing_is_ever_deleted_or_pushed_to_another_ref(self):
        self.git('push', '-q', self.origin, 'HEAD:refs/heads/main', cwd=self.checkout)
        self.packed()
        fields = self.publish()
        names = [l.split()[0] for l in self.remote_refs().splitlines()]
        self.assertEqual(sorted(names), ['refs/heads/cloud-artifacts/' + self.RID, 'refs/heads/main'])
        self.assertTrue(fields['artifacts_commit'])


class ArtifactRunTest(ArtifactCase):
    def run_kit(self, command, **extra):
        tmp = os.path.join(self.dir, 'tmp')
        os.makedirs(tmp, exist_ok=True)
        req = self.write('req.json', json.dumps(dict(self.req(), command=command, timeout_min=1, **extra)))
        out = subprocess.run([sys.executable, KIT, 'run', req], cwd=self.checkout, capture_output=True, text=True,
                             env=dict(os.environ, CLOUD_TESTS_KIT_TMP=tmp), timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        result = json.loads(out.stdout.splitlines()[-1])
        with open(os.path.join(tmp, self.RID + '.result.json')) as fh:
            self.assertEqual(json.load(fh), result)
        return result

    def test_a_green_build_publishes_its_files_and_the_result_names_the_branch(self):
        result = self.run_kit('mkdir -p out && printf AABDATA > out/app.aab')
        self.assertEqual(result['exit'], 0)
        self.assertEqual(result['artifact_branch'], 'cloud-artifacts/' + self.RID)
        self.assertEqual(result['artifacts'][0]['name'], 'app.aab')
        self.assertEqual(result['artifacts'][0]['bytes'], 7)
        self.assertTrue(self.git('ls-remote', self.origin, 'refs/heads/cloud-artifacts/' + self.RID, cwd=self.dir))
        self.assertNotIn('artifacts_error', result)

    def test_a_red_build_uploads_nothing(self):
        result = self.run_kit('mkdir -p out && printf AABDATA > out/app.aab; exit 1')
        self.assertEqual(result['exit'], 1)
        self.assertNotIn('artifact_branch', result)
        self.assertEqual(self.remote_refs(), '')

    def test_a_green_build_whose_files_did_not_arrive_exits_96_with_the_reason(self):
        result = self.run_kit('true')
        self.assertEqual(result['exit'], 96)
        self.assertIn('out/*.aab', result['artifacts_error'])
        self.assertNotIn('artifact_branch', result)
        self.assertEqual(self.remote_refs(), '')

    def test_a_request_without_artifacts_behaves_as_before(self):
        tmp = os.path.join(self.dir, 'tmp')
        os.makedirs(tmp, exist_ok=True)
        req = self.write('req2.json', json.dumps({'run': 'plain', 'command': 'true', 'timeout_min': 1}))
        out = subprocess.run([sys.executable, KIT, 'run', req], cwd=self.checkout, capture_output=True, text=True,
                             env=dict(os.environ, CLOUD_TESTS_KIT_TMP=tmp), timeout=120)
        result = json.loads(out.stdout.splitlines()[-1])
        self.assertEqual(result['exit'], 0)
        for key in ('artifact_branch', 'artifacts', 'artifacts_error'):
            self.assertNotIn(key, result)


if __name__ == '__main__':
    unittest.main()
