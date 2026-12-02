"""Tests of global/scripts/cloud-tests: test suites sent to a cloud session instead of the local heavy-job slots.

Nothing here launches a cloud session or reaches the network. Every subprocess and every module load runs with a
throwaway HOME and these overrides:
  CLOUD_TESTS_CLAUDE        a fake `claude` that refuses everything (never the real CLI);
  CLOUD_TESTS_LIMIT=none    the account's usage is never asked (account-switch is never loaded);
  CLOUD_TESTS_API           an unroutable local URL, and CLOUD_TESTS_CREDENTIALS a missing file (no login, no API);
  CLOUD_TESTS_STATE         the ledger in a temp dir;
  CLOUD_TESTS_OWN_KEY=1     the project key without supervisor-lock (one test removes it on purpose);
  CLOUD_TESTS_NO_PUMP=1     no detached pump;
  HEAVY_JOB_BIN / HEAVY_JOB_DIR, PROJECT_PAUSE_BIN, CLAUDE_TOOLKIT_CONFIG_DIR, GIT_CONFIG_GLOBAL (a test identity for
  the throwaway repositories) and GIT_CONFIG_SYSTEM.
Remotes are local paths or GitHub URLs that no command here contacts (`check` and `local-guard` never fetch).
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT

SCRIPT = os.environ.get('CLOUD_TESTS_SCRIPT') or str(REPO_ROOT / 'global/scripts/cloud-tests')
HEAVY_JOB = str(REPO_ROOT / 'global/scripts/heavy-job')
LIB = str(REPO_ROOT / 'global/scripts/lib')
with open(os.path.join(LIB, 'cloud_tests_kit.py'), encoding='utf-8') as _kit:
    KIT_SHA = __import__('hashlib').sha256((_kit.read().rstrip('\n') + '\n').encode()).hexdigest()
SCRUB_PREFIXES = ('CLOUD_TESTS_', 'HEAVY_JOB_', 'SUPERVISOR_', 'ACCOUNT_SWITCH', 'PROJECT_PAUSE', 'CLAUDE_TOOLKIT_',
                  'FALLBACK_', 'FAKE_CLAUDE', 'GIT_')
REFUSING_CLAUDE = '#!/bin/sh\necho "fake claude: refused" >&2\nexit 1\n'


def load_module(name='cloud_tests_under_test'):
    loader = importlib.machinery.SourceFileLoader(name, SCRIPT)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='cloud-tests-test-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.mkdir('home')
        self.config = self.mkdir('toolkit-config')
        self.state = os.path.join(self.tmp, 'state')
        claude = os.path.join(self.tmp, 'claude')
        with open(claude, 'w') as f:
            f.write(REFUSING_CLAUDE)
        os.chmod(claude, 0o755)
        gitconfig = os.path.join(self.tmp, 'gitconfig')
        with open(gitconfig, 'w') as f:
            f.write('[user]\n\tname = t\n\temail = t@t\n[init]\n\tdefaultBranch = main\n')
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(SCRUB_PREFIXES)}
        self.env.update(
            HOME=self.home, TMPDIR=self.mkdir('tmp'), CLAUDE_TOOLKIT_CONFIG_DIR=self.config,
            GIT_CONFIG_GLOBAL=gitconfig, GIT_CONFIG_SYSTEM=os.devnull,
            CLOUD_TESTS_STATE=self.state, CLOUD_TESTS_CLAUDE=claude, CLOUD_TESTS_LIMIT='none',
            CLOUD_TESTS_API='http://127.0.0.1:9', CLOUD_TESTS_CREDENTIALS=os.path.join(self.tmp, 'no-login.json'),
            CLOUD_TESTS_OWN_KEY='1', CLOUD_TESTS_NO_PUMP='1',
            CLOUD_TESTS_ACCOUNT_SWITCH=os.path.join(self.tmp, 'no-account-switch'),
            HEAVY_JOB_BIN=HEAVY_JOB, HEAVY_JOB_DIR=self.mkdir('hj'), HEAVY_JOB_SLOTS='1', HEAVY_JOB_LIGHT_SLOTS='1',
            HEAVY_JOB_SCAN='0', HEAVY_JOB_SETTLE='0', HEAVY_JOB_MIN_AVAIL_GIB='0', HEAVY_JOB_POLL='0.2',
            HEAVY_JOB_INTERVENTIONS_LOG=os.path.join(self.tmp, 'interventions.log'),
            PROJECT_PAUSE_BIN=os.path.join(self.tmp, 'no-project-pause'), CLOUD_TESTS_BIN=SCRIPT)
        # In-process calls (Project._key, ledger, account_limit) read the environment at call time: sandbox it too.
        patcher = mock.patch.dict(os.environ, self.env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def mkdir(self, name):
        path = os.path.join(self.tmp, name)
        os.makedirs(path, exist_ok=True)
        return path

    def module(self, **env):
        with mock.patch.dict(os.environ, dict(self.env, **env), clear=True):
            return load_module()

    def cli(self, *args, cwd=None, env=None, timeout=60):
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, timeout=timeout,
                              env=dict(self.env, **(env or {})), cwd=cwd or self.tmp)

    def git(self, *args, cwd):
        return subprocess.run(['git', *args], cwd=cwd, env=self.env, check=True, capture_output=True,
                              text=True).stdout.strip()

    def repo(self, name='proj', remote=None, files=None):
        path = self.mkdir(name)
        self.git('init', '-q', '-b', 'main', path, cwd=self.tmp)
        for rel, text in (files or {'a.txt': 'hi\n'}).items():
            full = os.path.join(path, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, 'w') as f:
                f.write(text)
        self.git('add', '-A', cwd=path)
        self.git('commit', '-qm', 'init', cwd=path)
        if remote:
            self.git('remote', 'add', 'origin', remote, cwd=path)
        return path

    def write_config(self, data):
        with open(os.path.join(self.config, 'cloud-tests.json'), 'w') as f:
            f.write(data if isinstance(data, str) else json.dumps(data))

    def write_ledger(self, repo, runs):
        """A ledger the way cloud-tests writes it: keyed by the git common dir of `repo`."""
        common = os.path.realpath(self.git('rev-parse', '--path-format=absolute', '--git-common-dir', cwd=repo))
        os.makedirs(self.state, exist_ok=True)
        with open(os.path.join(self.state, 'proj-test.json'), 'w') as f:
            json.dump({'project': 'proj-test', 'repo': 'acme/proj', 'runner': {'session': 'session_R1'},
                       'runs': runs, 'common': common}, f)

    def assertHomeEmpty(self):
        self.assertEqual(os.listdir(self.home), [], 'the throwaway HOME was written to')


class TestSelfTest(Base):
    @unittest.skipUnless(shutil.which('script'), 'script(1) is needed by the self-test (util-linux)')
    def test_self_test_passes_offline(self):
        r = self.cli('self-test', timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
        self.assertIn('\n0 failure(s)', r.stdout)
        self.assertNotIn('FAIL ', r.stdout)
        self.assertHomeEmpty()


class TestConfig(Base):
    def test_defaults_exclude_nothing(self):
        m = self.module()
        self.assertEqual((m.EXCLUDED_NAMES, m.EXCLUDED_OWNERS), (set(), set()))
        with open(REPO_ROOT / 'global/config/cloud-tests.json') as f:
            self.assertEqual(json.load(f), {'excluded_names': [], 'excluded_owners': [], 'excluded_paths': [],
                                            'runner_session_title': 'Tests en la nube de {project}'})

    def test_configured_names_and_owners_are_excluded_case_blind(self):
        self.write_config({'excluded_names': ['Private-App'], 'excluded_owners': ['Team-Org']})
        m = self.module()
        self.assertEqual((m.EXCLUDED_NAMES, m.EXCLUDED_OWNERS), ({'private-app'}, {'team-org'}))

        class P:
            pass
        for name, slug, want in [('private-app', 'acme/x', True), ('checkout', 'acme/PRIVATE-APP', True),
                                 ('x', 'team-org/x', True), ('widgets', 'acme/widgets', False)]:
            p = P()
            p.name, p.slug = name, slug
            self.assertEqual(m.excluded(p), want, slug)

    def test_configured_paths_exclude_a_checkout_and_what_is_inside_it(self):
        repo = self.repo(remote='https://github.com/acme/widgets.git')
        self.write_config({'excluded_paths': [repo]})
        r = self.cli('check', cwd=repo)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith('LOCAL excluded project'), r.stdout)
        self.write_config({'excluded_paths': [os.path.dirname(repo)]})
        self.assertTrue(self.cli('check', cwd=repo).stdout.startswith('LOCAL excluded project'))
        self.write_config({'excluded_paths': [repo + '-other']})
        self.assertFalse(self.cli('check', cwd=repo).stdout.startswith('LOCAL excluded project'))

    def test_check_says_local_for_an_excluded_project(self):
        self.write_config({'excluded_owners': ['team-org']})
        repo = self.repo(remote='https://github.com/team-org/widgets.git')
        r = self.cli('check', cwd=repo)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith('LOCAL excluded project'), r.stdout)

    def test_wrong_shapes_and_a_broken_file_keep_the_defaults(self):
        self.write_config({'excluded_names': 'private-app', 'excluded_owners': ['', 'x']})
        m = self.module()
        self.assertEqual((m.EXCLUDED_NAMES, m.EXCLUDED_OWNERS), (set(), set()))
        self.write_config('{not json')
        m = self.module()
        self.assertEqual((m.EXCLUDED_NAMES, m.EXCLUDED_OWNERS), (set(), set()))
        r = self.cli('local-guard', '--', 'make', 'ci')
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, '', ''))


class TestStatuses(Base):
    def test_check_outside_a_repository_is_local(self):
        r = self.cli('check', cwd=self.mkdir('plain'))
        self.assertEqual((r.returncode, r.stdout.strip()), (3, 'LOCAL not a git repository'))

    def test_check_without_a_github_remote_is_local(self):
        repo = self.repo(remote=self.mkdir('origin.git'))
        r = self.cli('check', cwd=repo)
        self.assertEqual(r.returncode, 3)
        self.assertTrue(r.stdout.startswith('LOCAL no GitHub remote'), r.stdout)

    def test_check_without_a_recipe_is_local_and_with_one_eligible(self):
        repo = self.repo(remote='https://github.com/acme/widgets.git')
        r = self.cli('check', cwd=repo)
        self.assertEqual(r.returncode, 3)
        self.assertIn('no .claude/cloud-tests.json committed', r.stdout)
        if not shutil.which('script'):
            self.skipTest('script(1) missing: eligibility needs it')
        os.makedirs(os.path.join(repo, '.claude'))
        with open(os.path.join(repo, '.claude/cloud-tests.json'), 'w') as f:
            json.dump({'suites': {'ci': {'command': 'make ci'}}}, f)
        self.git('add', '-A', cwd=repo)
        self.git('commit', '-qm', 'recipe', cwd=repo)
        r = self.cli('check', cwd=repo)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue(r.stdout.startswith('ELIGIBLE acme/widgets key=proj-'), r.stdout)

    def test_request_on_an_unpushed_branch_is_not_pushed(self):
        origin = self.mkdir('origin.git')
        self.git('init', '-q', '--bare', '-b', 'main', origin, cwd=self.tmp)
        repo = self.repo(remote=origin)
        r = self.cli('request', '--suite', 'ci', cwd=repo, env={'CLOUD_TESTS_ALLOW_ANY_REMOTE': '1'})
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith('NOT_PUSHED main'), r.stdout)
        self.assertFalse(os.path.exists(self.state) and os.listdir(self.state), 'nothing recorded')

    def test_help_lists_every_command(self):
        r = self.cli('--help')
        self.assertEqual(r.returncode, 0)
        for cmd in ('check', 'request', 'poll', 'wait', 'result', 'record-local', 'status', 'runner', 'local-guard',
                    'stop-local', 'brief', 'pump', 'sweep', 'self-test'):
            self.assertIn(cmd, r.stdout)


class TestFallback(Base):
    def write_fallback(self, state):
        script = os.path.join(self.home, '.claude', 'scripts', 'fallback-mode')
        os.makedirs(os.path.dirname(script), exist_ok=True)
        with open(script, 'w') as f:
            f.write('# test double: presence enables the integration\n')
        state_dir = os.path.join(self.home, '.claude', 'state', 'fallback-mode')
        os.makedirs(state_dir, exist_ok=True)
        with open(os.path.join(state_dir, 'state.json'), 'w') as f:
            json.dump({'mode': 'fallback', 'written_at': time.time(), 'episode': 4, **state}, f)

    def test_fallback_check_and_request_are_local_without_touching_a_repository(self):
        self.write_fallback({})
        for argv in (('check',), ('request', '--suite', 'unit')):
            r = self.cli(*argv, cwd=self.mkdir('plain-' + argv[0]))
            self.assertEqual((r.returncode, r.stdout.strip()), (3, 'LOCAL fallback mode'), argv)
        self.assertFalse(os.path.exists(self.state), 'fallback created a cloud ledger')

    def test_fallback_scoped_force_is_ignored(self):
        self.write_fallback({'mode': 'anthropic', 'forced': {'session': 'one-session', 'until': time.time() + 300}})
        r = self.cli('check', cwd=self.mkdir('plain'))
        self.assertEqual((r.returncode, r.stdout.strip()), (3, 'LOCAL not a git repository'))

    def test_fallback_stale_or_corrupt_state_fails_open(self):
        self.write_fallback({'written_at': time.time() - 3600})
        r = self.cli('check', cwd=self.mkdir('stale'))
        self.assertEqual(r.stdout.strip(), 'LOCAL not a git repository')
        with open(os.path.join(self.home, '.claude', 'state', 'fallback-mode', 'state.json'), 'w') as f:
            f.write('{broken')
        r = self.cli('check', cwd=self.mkdir('corrupt'))
        self.assertEqual(r.stdout.strip(), 'LOCAL not a git repository')


class TestLocalGuard(Base):
    """What heavy-job's cloud guard parses: exit 3 + a reason with [CLOUD_RUNNING <run>] / [CLOUD_DONE <run>]."""

    def setUp(self):
        super().setUp()
        self.proj = self.repo()
        self.tree = self.git('rev-parse', 'HEAD^{tree}', cwd=self.proj)
        self.sha = self.git('rev-parse', 'HEAD', cwd=self.proj)
        now = time.time()
        self.sent = {'run': 'r-sent', 'key': 'k1', 'suite': 'ci', 'command': 'X=1 make ci', 'sha': self.sha,
                     'tree': self.tree, 'state': 'sent', 'created': now, 'dispatched': now, 'deadline': now + 3600,
                     'local_match': ['make ci', 'ddev exec make ci']}

    def guard(self, *argv, cwd=None):
        return self.cli('local-guard', '--cwd', cwd or self.proj, '--', *argv)

    def test_no_ledger_lets_it_run(self):
        r = self.guard('make', 'ci')
        self.assertEqual((r.returncode, r.stdout), (0, ''))

    def test_a_suite_in_flight_for_this_tree_is_refused(self):
        self.write_ledger(self.proj, {'r-sent': self.sent})
        for argv in (['make', 'ci'], ['bash', '-c', 'XDEBUG_MODE=off make ci 2>&1 | tail -5'],
                     ['ddev', 'exec', 'make', 'ci']):
            r = self.guard(*argv)
            self.assertEqual(r.returncode, 3, argv)
            self.assertIn('[CLOUD_RUNNING r-sent]', r.stdout)

    def test_a_green_result_is_reused_and_a_red_one_is_not(self):
        done = dict(self.sent, run='r-done', state='done', finished=time.time(), result={'exit': 0})
        self.write_ledger(self.proj, {'r-done': done})
        r = self.guard('make', 'ci')
        self.assertEqual(r.returncode, 3)
        self.assertIn('[CLOUD_DONE r-done]', r.stdout)
        self.write_ledger(self.proj, {'r-done': dict(done, result={'exit': 1})})
        self.assertEqual(self.guard('make', 'ci').returncode, 0)

    def test_other_command_other_code_or_a_deploy_runs(self):
        self.write_ledger(self.proj, {'r-sent': self.sent})
        self.assertEqual(self.guard('make', 'unit').returncode, 0)
        self.assertEqual(self.guard('bash', '-c', 'make ci && ./deploy.sh').returncode, 0)
        with open(os.path.join(self.proj, 'new.txt'), 'w') as f:
            f.write('untracked\n')
        self.assertEqual(self.guard('make', 'ci').returncode, 0)

    def test_heavy_job_refuses_it_with_76(self):
        self.write_ledger(self.proj, {'r-sent': self.sent})
        r = subprocess.run([HEAVY_JOB, 'run', '--kind', 'gate', '--label', 'probe', '--', 'make', 'ci'],
                           cwd=self.proj, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 76, r.stdout + r.stderr)
        self.assertIn('CLOUD_RUNNING r-sent', r.stdout + r.stderr)


class TestOptionalPieces(Base):
    def test_account_switch_absent_means_not_limited(self):
        m = self.module()
        self.assertIsNone(m._limit_from_account(time.time()))

    def test_account_switch_present_is_used_through_its_three_helpers(self):
        fake = os.path.join(self.tmp, 'account-switch')
        until = time.time() + 3600
        with open(fake, 'w') as f:
            f.write('import os\n'
                    'def usage():\n    return None if os.environ.get("FAKE_NO_USAGE") else {"five_hour": 100}\n'
                    f'def usage_limit(data):\n    return {{"until": {until}, "what": "five_hour"}}\n'
                    f'def transcript_limit(since):\n    return {{"until": {until}, "what": "weekly"}}\n')
        m = self.module(CLOUD_TESTS_ACCOUNT_SWITCH=fake)
        self.assertEqual(m._limit_from_account(time.time()), {'until': until, 'what': 'five_hour', 'source': 'usage'})
        with mock.patch.dict(os.environ, {'FAKE_NO_USAGE': '1'}):
            self.assertEqual(m._limit_from_account(time.time())['source'], 'refused-turns')

    def test_a_broken_account_switch_means_not_limited(self):
        fake = os.path.join(self.tmp, 'account-switch')
        with open(fake, 'w') as f:
            f.write('raise SystemExit(9)\n')
        m = self.module(CLOUD_TESTS_ACCOUNT_SWITCH=fake)
        self.assertIsNone(m._limit_from_account(time.time()))

    def test_supervisor_lock_absent_or_present_gives_the_project_key(self):
        repo = self.repo()
        env = {k: v for k, v in self.env.items() if k != 'CLOUD_TESTS_OWN_KEY'}
        with mock.patch.dict(os.environ, env, clear=True):
            m = load_module()
            self.assertRegex(m.Project(repo).key, r'^proj-[0-9a-f]{8}$')
            lock = os.path.join(self.home, '.claude/scripts/supervisor-lock')
            os.makedirs(os.path.dirname(lock))
            with open(lock, 'w') as f:
                f.write('#!/bin/sh\necho "key=shared-key"\n')
            os.chmod(lock, 0o755)
            self.assertEqual(m.Project(repo).key, 'shared-key')

    def test_heavy_job_absent_skips_the_preflight(self):
        repo = self.repo()
        tree = self.git('rev-parse', 'HEAD^{tree}', cwd=repo)
        m = self.module(HEAVY_JOB_BIN=os.path.join(self.tmp, 'no-heavy-job'))
        proj = m.Project(repo)
        with mock.patch('sys.stdout', new_callable=__import__('io').StringIO) as out:
            m.run_preflight(proj, {'preflight': ['exit 7']}, 'ci', {}, tree, False)
        self.assertEqual(out.getvalue().strip(), 'PREFLIGHT_SKIPPED ci (heavy-job is not installed)')

    def test_heavy_job_absent_stops_nothing(self):
        repo = self.repo()
        tree = self.git('rev-parse', 'HEAD^{tree}', cwd=repo)
        m = self.module(HEAVY_JOB_BIN=os.path.join(self.tmp, 'no-heavy-job'))
        proj = m.Project(repo)
        now = time.time()
        with m.ledger(proj) as data:
            data['runs']['r1'] = {'run': 'r1', 'state': 'sent', 'tree': tree, 'command': 'make ci', 'created': now,
                                  'deadline': now + 600, 'suite': 'ci', 'sha': 'x' * 40}
        with mock.patch('sys.stdout', new_callable=__import__('io').StringIO) as out:
            self.assertEqual(m.stop_redundant(proj), [])
        self.assertIn('WARN', out.getvalue())

    def test_sweep_without_a_login_skips_and_never_calls_the_api(self):
        r = self.cli('sweep', '--dry-run')
        self.assertEqual(r.returncode, 0)
        self.assertTrue(r.stdout.startswith('SKIP no CLI login'), r.stdout)


class TestRunnerTitles(Base):
    """The runners of a project carry «Tests en la nube de <project>»: set when the runner is launched and by `sweep`."""

    def setUp(self):
        super().setUp()
        self.api = os.path.join(self.tmp, 'api.json')
        self.iso = lambda age_s: time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - age_s))

    def write_api(self, *rows):
        with open(self.api, 'w') as f:
            json.dump({'sessions': list(rows)}, f)

    def api_state(self):
        with open(self.api) as f:
            return json.load(f)

    def session(self, sid, **kw):
        return dict({'id': sid, 'status': 'active', 'worker_status': 'idle', 'status_bucket': 'completed',
                     'environment_kind': 'anthropic_cloud', 'last_event_at': self.iso(5 * 3600), 'title': 'Cloud runner',
                     'config': {'sources': [{'url': 'https://github.com/acme/proj'}]}}, **kw)

    def test_the_title_comes_from_the_config_piece(self):
        self.assertEqual(self.module().runner_title('demo'), 'Tests en la nube de demo')
        self.write_config({'runner_session_title': 'Runner of {project}'})
        self.assertEqual(self.module().runner_title('demo'), 'Runner of demo')
        self.write_config({'runner_session_title': ''})
        self.assertEqual(self.module().runner_title('demo'), 'Tests en la nube de demo')

    def test_rename_session_puts_the_title_on_the_cse_id_and_reports_the_status(self):
        m = self.module(CLOUD_TESTS_API_FAKE=self.api)
        self.write_api(self.session('cse_ABC'))
        self.assertEqual(m.rename_session('session_ABC', 'Nuevo'), 200)
        self.assertEqual(self.api_state()['renamed'], [['cse_ABC', 'Nuevo']])
        self.assertEqual(self.api_state()['sessions'][0]['title'], 'Nuevo')
        self.assertEqual(m.rename_session('session_NOPE', 'x'), 404)

    def test_rename_session_never_raises(self):
        m = self.module()   # no fake and no CLI login
        self.assertIsNone(m.rename_session('session_ABC', 'x'))
        m.api_call = mock.Mock(side_effect=RuntimeError('boom'))
        self.assertIsNone(m.rename_session('session_ABC', 'x'))

    def queued(self, m):
        data = {'runs': {'r1': {'run': 'r1', 'state': 'queued', 'sha': 'a' * 40, 'tree': 'b' * 40, 'suite': 'ci',
                                'command': 'make ci', 'timeout_min': 30, 'created': time.time()}}, 'runner': None}
        return data

    def test_a_new_runner_is_renamed_as_soon_as_its_session_id_is_known(self):
        m = self.module(CLOUD_TESTS_API_FAKE=self.api)
        self.write_api(self.session('cse_NEWRUN'))
        m.launch_runner = lambda proj, line: ('session_NEWRUN', None)
        proj = mock.Mock()
        proj.name = 'demo'
        data = self.queued(m)
        self.assertEqual(m.dispatch(proj, data, time.time()), 'r1')
        self.assertEqual(self.api_state()['renamed'], [['cse_NEWRUN', 'Tests en la nube de demo']])
        self.assertEqual(data['runner']['session'], 'session_NEWRUN')

    def test_a_failed_rename_never_fails_the_launch(self):
        m = self.module()
        m.launch_runner = lambda proj, line: ('session_NEWRUN', None)
        for failure in (m.ApiUnavailable('network down'), RuntimeError('boom')):
            m.api_call = mock.Mock(side_effect=failure)
            proj = mock.Mock()
            proj.name = 'demo'
            data = self.queued(m)
            self.assertEqual(m.dispatch(proj, data, time.time()), 'r1')
            self.assertEqual((data['runs']['r1']['state'], data['runs']['r1']['session']), ('sent', 'session_NEWRUN'))
        m.api_call = mock.Mock(return_value=(500, {}))
        data = self.queued(m)
        self.assertEqual(m.dispatch(mock.Mock(), data, time.time()), 'r1')

    def write_ledger_named(self, key, name, runner='session_CUR'):
        os.makedirs(self.state, exist_ok=True)
        data = {'project': key, 'repo': 'acme/proj',
                'runner': {'session': runner, 'created': time.time() - 600, 'runs': 1, 'brief_version': 99,
                           'kit_sha': KIT_SHA},
                'retired': [{'session': 'session_RET'}], 'results_seen': None,
                'runs': {'a': {'state': 'sent', 'session': 'session_BUSY'}, 'b': {'state': 'done', 'session': 'session_DONE'},
                         'c': {'state': 'done', 'session': 'session_OTHER'}}}
        if name:
            data['name'] = name
        with open(os.path.join(self.state, key + '.json'), 'w') as f:
            json.dump(data, f)

    def sweep(self, *args):
        r = self.cli('sweep', *args, env={'CLOUD_TESTS_API_FAKE': self.api})
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def sessions_for_sweep(self):
        want = 'Tests en la nube de demo'
        return [self.session('cse_CUR', last_event_at=self.iso(60)),                       # usable runner: kept, renamed
                self.session('cse_BUSY', worker_status='running'),                        # working: kept, renamed
                self.session('cse_RET'),                                                  # retired, quiet: archived only
                self.session('cse_DONE', title=want, last_event_at=self.iso(60)),         # right title already
                self.session('cse_OTHER', config={'sources': [{'url': 'https://github.com/acme/elsewhere'}]}),
                self.session('cse_STRANGER'),                                             # not in the ledger
                self.session('cse_BRIDGE', environment_kind='bridge')]

    def test_sweep_renames_the_runners_the_ledger_proves_and_nothing_else(self):
        self.write_ledger_named('proj-test', 'demo')
        self.write_api(*self.sessions_for_sweep())
        out = self.sweep()
        state = self.api_state()
        self.assertEqual(sorted(state['renamed']), [['cse_BUSY', 'Tests en la nube de demo'],
                                                   ['cse_CUR', 'Tests en la nube de demo']], out)
        self.assertEqual(state['archived'], ['cse_RET'])
        titles = {x['id']: x['title'] for x in state['sessions']}
        self.assertEqual((titles['cse_RET'], titles['cse_OTHER'], titles['cse_STRANGER'], titles['cse_BRIDGE']),
                         ('Cloud runner',) * 4)
        self.assertIn('RENAMED proj-test cse_CUR', out)
        again = self.sweep()
        self.assertNotIn('RENAMED', again)
        self.assertEqual(len(self.api_state()['renamed']), 2)

    def test_sweep_dry_run_changes_nothing_and_a_ledger_without_a_name_is_never_guessed(self):
        self.write_ledger_named('proj-test', 'demo')
        self.write_api(*self.sessions_for_sweep())
        out = self.sweep('--dry-run')
        self.assertIn('WOULD_RENAME proj-test cse_CUR', out)
        self.assertNotIn('renamed', self.api_state())
        self.write_ledger_named('proj-test', None)
        self.assertNotIn('RENAME', self.sweep())
        self.assertNotIn('renamed', self.api_state())

    def test_an_old_ledger_takes_the_name_from_its_git_common_dir(self):
        self.write_ledger_named('proj-test', None)
        path = os.path.join(self.state, 'proj-test.json')
        with open(path) as f:
            data = json.load(f)
        data['common'] = '/somewhere/old-name/.git'
        with open(path, 'w') as f:
            json.dump(data, f)
        self.write_api(*self.sessions_for_sweep())
        self.assertIn('RENAMED proj-test cse_CUR «Cloud runner» -> «Tests en la nube de old-name»', self.sweep())
        data['common'] = '/somewhere/bare.git'
        with open(path, 'w') as f:
            json.dump(data, f)
        self.assertNotIn('RENAME', self.sweep())

    def test_the_ledger_records_the_project_name(self):
        repo = self.repo('demo-checkout', remote='https://github.com/acme/proj.git')
        m = self.module()
        with mock.patch.dict(os.environ, self.env, clear=True):
            proj = m.Project(repo)
            with m.ledger(proj) as data:
                pass
            self.assertEqual(data['name'], 'demo-checkout')
            with open(os.path.join(self.state, proj.key + '.json')) as f:
                self.assertEqual(json.load(f)['name'], 'demo-checkout')


class TestPerTestResults(Base):
    """Brief version 2: the runner publishes `runs/<run>.tests.tsv`; `result --tests` reads it from the results branch."""

    def setUp(self):
        super().setUp()
        self.origin = self.mkdir('origin.git')
        self.git('init', '-q', '--bare', '-b', 'main', self.origin, cwd=self.tmp)
        self.proj = self.repo(remote=self.origin)
        self.git('push', '-q', 'origin', 'main', cwd=self.proj)

    def publish(self, files):
        """What the cloud runner does: an orphan results branch with runs/<file>, pushed to origin."""
        work = self.mkdir('results-clone')
        self.git('clone', '-q', '--no-checkout', self.origin, work, cwd=self.tmp)
        self.git('checkout', '-q', '--orphan', 'cloud-tests-results', cwd=work)
        os.makedirs(os.path.join(work, 'runs'))
        for name, text in files.items():
            with open(os.path.join(work, 'runs', name), 'w') as f:
                f.write(text)
        self.git('add', 'runs', cwd=work)
        self.git('commit', '-qm', 'cloud-tests: R [skip ci]', cwd=work)
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/cloud-tests-results', cwd=work)

    def queued(self, m, **extra):
        return {'runs': {'r1': dict({'run': 'r1', 'state': 'queued', 'sha': 'a' * 40, 'tree': 'b' * 40, 'suite': 'ci',
                                     'command': 'make ci', 'timeout_min': 30, 'created': time.time()}, **extra)},
                'runner': None}

    def test_the_brief_runs_the_kit_and_asks_for_the_tests_file(self):
        m = self.module()
        self.assertEqual(m.BRIEF_VERSION, 3)
        brief = m.brief_for(m.Project(self.proj))
        for text in ('/tmp/<run>.request.json', '/tmp/<run>.result.json', 'runs/<run>.tests.tsv', 'tests_file',
                     'tests_counts', 'xml.etree.ElementTree', 'junit', 'pytest11', 'NODE_OPTIONS'):
            self.assertIn(text, brief)
        brief.encode('ascii')   # the brief stays plain ASCII

    def test_the_request_line_carries_the_suite_junit_only_when_it_has_one(self):
        m = self.module()
        base = {'run': 'r1', 'sha': 's', 'tree': 't', 'suite': 'ci', 'command': 'c', 'timeout_min': 5}
        self.assertNotIn('junit', json.loads(m.request_line(base).split(' ', 1)[1]))
        line = json.loads(m.request_line(dict(base, junit='out/junit.xml')).split(' ', 1)[1])
        self.assertEqual(line['junit'], 'out/junit.xml')

    def test_old_runner_is_not_reused_and_a_new_one_records_the_brief_version(self):
        m = self.module()
        m.launch_runner = lambda proj, line: ('session_NEW', None)
        m.rename_session = lambda session, title: None
        m.send_followup = mock.Mock(return_value=(True, ''))
        now = time.time()
        for old in ({'session': 'session_OLD', 'created': now, 'runs': 1},
                    {'session': 'session_OLD', 'created': now, 'runs': 1, 'brief_version': 1}):
            data = self.queued(m)
            data['runner'] = dict(old)
            self.assertFalse(m.runner_usable(data['runner'], now))
            proj = mock.Mock()
            proj.name = 'demo'
            self.assertEqual(m.dispatch(proj, data, now), 'r1')
            m.send_followup.assert_not_called()
            self.assertEqual(data['runs']['r1']['session'], 'session_NEW')
            self.assertEqual(data['runner']['brief_version'], m.BRIEF_VERSION)
            self.assertEqual([x['session'] for x in data['retired']], ['session_OLD'])
            self.assertTrue(m.runner_usable(data['runner'], now))
        data = self.queued(m)
        data['runner'] = {'session': 'session_CUR', 'created': now, 'runs': 1, 'brief_version': m.BRIEF_VERSION,
                          'kit_sha': m.kit_sha()}
        self.assertEqual(m.dispatch(mock.Mock(), data, now), 'r1')
        m.send_followup.assert_called_once()
        self.assertEqual(data['runs']['r1']['session'], 'session_CUR')

    def test_sweep_retires_a_runner_of_an_older_brief_like_a_replaced_one(self):
        m = self.module()
        now = time.time()
        quiet = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now - 5 * 3600))
        sessions = [{'id': 'cse_OLD', 'status': 'active', 'worker_status': 'idle', 'status_bucket': 'completed',
                     'environment_kind': m.RUNNER_ENV_KIND, 'last_event_at': quiet,
                     'config': {'sources': [{'url': 'https://github.com/acme/proj'}]}}]
        old = {'repo': 'acme/proj', 'runs': {}, 'runner': {'session': 'session_OLD', 'created': now - 600, 'runs': 1}}
        self.assertEqual([s['id'] for s in m.sweep_targets(old, sessions, now)], ['cse_OLD'])
        new = dict(old, runner=dict(old['runner'], brief_version=m.BRIEF_VERSION, kit_sha=m.kit_sha()))
        self.assertEqual(m.sweep_targets(new, sessions, now), [])

    def test_pump_reexecutes_itself_when_an_install_replaces_the_script(self):
        m = self.module()
        stamps = iter([1, 2])
        m.script_mtime = lambda path: next(stamps)
        proj = mock.Mock()
        proj.key, proj.top = 'pump-test', self.proj
        m.Project = lambda repo: proj

        class Exec(Exception):
            pass

        calls = []

        def fake_exec(exe, argv):
            calls.append(argv)
            raise Exec()

        with mock.patch.object(m.os, 'execv', fake_exec), mock.patch.object(m, 'settle') as settle:
            with self.assertRaises(Exec):
                m.cmd_pump(mock.Mock(repo=self.proj))
        settle.assert_not_called()           # nothing dispatched with the replaced code
        self.assertEqual(calls[0][1], os.path.realpath(SCRIPT))

    def test_runner_of_another_kit_is_not_reused(self):
        m = self.module()
        now = time.time()
        r = {'session': 'session_X', 'created': now, 'runs': 1, 'brief_version': m.BRIEF_VERSION, 'kit_sha': 'f' * 64}
        self.assertFalse(m.runner_usable(r, now))
        self.assertTrue(m.runner_usable(dict(r, kit_sha=KIT_SHA), now))
        self.assertEqual(m.kit_sha(), KIT_SHA)

    def test_brief_embeds_the_kit_and_its_digest(self):
        m = self.module()
        proj = mock.Mock()
        proj.name, proj.slug = 'demo', 'acme/demo'
        brief = m.brief_for(proj)
        self.assertIn(KIT_SHA, brief)
        self.assertIn('cloud-tests-kit.py run /tmp/<run>.request.json', brief)
        self.assertNotIn('PYTEST_ADDOPTS', brief.split(m.KIT_BEGIN)[0])
        kit = brief.split(m.KIT_BEGIN + '\n', 1)[1].split(m.KIT_END, 1)[0]
        # what the runner's heredoc writes back (the text between the markers) has the announced digest
        self.assertEqual(__import__('hashlib').sha256(kit.encode()).hexdigest(), KIT_SHA)
        self.assertNotIn('CLOUD_TESTS_KIT_EOF', kit)

    def test_per_test_lines(self):
        lines = 'passed\ttests/test_a.py::test_x\nfailed\ttests/test_b.py::test_y\nskipped\ttests/test_a.py::test_z\n'
        self.publish({'R.tests.tsv': lines, 'R.json': '{"exit": 1}'})
        r = self.cli('result', 'R', '--tests', '--grep', 'test_a', cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines(), ['passed\ttests/test_a.py::test_x', 'skipped\ttests/test_a.py::test_z'])
        r = self.cli('result', 'R', '--tests', cwd=self.proj)
        self.assertEqual(r.stdout, lines)
        r = self.cli('result', 'R', '--tests', '--grep', 'nothing-like-this', cwd=self.proj)
        self.assertEqual((r.returncode, r.stdout), (0, ''))
        self.assertIn('NONE', r.stderr)
        r = self.cli('result', 'R', '--tests', '--grep', '(', cwd=self.proj)
        self.assertEqual(r.returncode, 2, r.stdout)

    def test_no_per_test_file_exits_3(self):
        self.publish({'R.json': '{"exit": 0}'})
        r = self.cli('result', 'R', '--tests', cwd=self.proj)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn('NO_TESTS_FILE R', r.stdout)
        self.assertIn('no per-test result', r.stdout)

    def test_no_results_branch_exits_3_and_a_bad_run_id_is_unknown(self):
        r = self.cli('result', 'R', '--tests', cwd=self.proj)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn('NO_TESTS_FILE R', r.stdout)
        r = self.cli('result', '../x', '--tests', cwd=self.proj)
        self.assertEqual((r.returncode, r.stdout.strip()), (3, 'UNKNOWN ../x'))

    def test_result_without_tests_is_unchanged(self):
        r = self.cli('result', 'nope', cwd=self.proj)
        self.assertEqual((r.returncode, r.stdout.strip()), (3, 'UNKNOWN nope'))
        r = self.cli('result', 'nope', '--grep', 'x', cwd=self.proj)
        self.assertEqual(r.returncode, 2)


class TestSupervisorLockProvider(Base):
    """supervisor-lock loads this script as its optional cloud provider and uses a few names and the ledger."""

    def test_provider_loads_it_and_reads_its_ledger(self):
        os.makedirs(self.state)
        with open(os.path.join(self.state, 'k.json'), 'w') as f:
            json.dump({'runner': {'session': 'session_CUR'}, 'retired': [{'session': 'session_OLD'}],
                       'runs': {'a': {'state': 'sent', 'session': 'session_BUSY'}}}, f)
        code = (
            'import sys; sys.path.insert(0, sys.argv[1])\n'
            'from supervisor import providers, cloud\n'
            'ct = providers.cloud_tests_module()\n'
            'names = ("github_slug", "sid_key", "iso_epoch", "active_cloud_sessions", "api_call", "send_followup",'
            ' "STATE_DIR")\n'
            'print([n for n in names if not hasattr(ct, n)])\n'
            'print(ct.github_slug("git@github-work:acme/widgets.git"), ct.sid_key("cse_X") == ct.sid_key("session_X"))\n'
            'ids, busy = cloud.cloud_runner_ids("k")\n'
            'print(sorted(ids), sorted(busy))\n')
        env = dict(self.env, SUPERVISOR_CLOUD_TESTS=SCRIPT)
        r = subprocess.run([sys.executable, '-c', code, LIB], capture_output=True, text=True, env=env, timeout=60,
                           cwd=self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), ['[]', 'acme/widgets True', "['BUSY', 'CUR', 'OLD'] ['BUSY']"])




class TestLimitOutsideTheLock(Base):
    """The lock convoy of 2026-11: `account_limit` can read every transcript line of the window; it must never run
    while a waiter holds the project's ledger lock, and a slow scan must not be repeated by every waiter."""

    def project(self, m):
        repo = self.repo(remote='https://github.com/acme/widgets.git')
        proj = m.Project(repo)
        with m.ledger(proj) as data:
            data['runs']['r1'] = {'run': 'r1', 'state': 'done', 'created': time.time(), 'suite': 'ci', 'sha': 'a' * 40,
                                  'result': {'exit': 0, 'summary': 'ok'}}
        return proj

    def holder_check(self, m, proj, calls):
        """An `account_limit` that records whether the ledger lock was held while it ran."""
        import fcntl
        path = os.path.join(m.STATE_DIR, f'{proj.key}.json.lock')

        def fake(now):
            with open(path, 'a+') as lk:
                try:
                    fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    calls.append('free')
                    fcntl.flock(lk, fcntl.LOCK_UN)
                except OSError:
                    calls.append('LOCK HELD')
            return None
        return fake

    def args(self, proj, **extra):
        return type('A', (), dict({'repo': proj.dir, 'runs': ['r1'], 'timeout': 5, 'interval': 1}, **extra))()

    def test_status_poll_and_wait_ask_for_the_limit_without_the_lock(self):
        m = self.module()
        proj = self.project(m)
        calls = []
        with mock.patch.object(m, 'account_limit', self.holder_check(m, proj, calls)), \
                contextlib.redirect_stdout(io.StringIO()):
            m.cmd_status(self.args(proj))
            m.cmd_poll(self.args(proj))
            with self.assertRaises(SystemExit):
                m.cmd_wait(self.args(proj))
        self.assertGreaterEqual(len(calls), 3)
        self.assertEqual(set(calls), {'free'}, calls)

    def test_the_precomputed_limit_is_what_settle_uses(self):
        m = self.module()
        proj = self.project(m)
        until = time.time() + 600
        limit = {'until': until, 'what': 'five_hour', 'source': 'usage'}
        with mock.patch.object(m, 'account_limit', side_effect=AssertionError('asked under the lock')):
            with m.ledger(proj) as data:
                now = time.time()
                m.settle(proj, data, now, limit=limit)
                self.assertEqual(data['limit'], limit)
                self.assertEqual(m.note_limit(data, now, None), None)
                self.assertNotIn('limit', data)
                # a limit that ended between the computation and the lock is not kept
                m.note_limit(data, now, {'until': now - 1, 'what': 'five_hour', 'source': 'usage'})
                self.assertNotIn('limit', data)

    def test_now_is_taken_after_the_lock_is_acquired(self):
        m = self.module()
        proj = self.project(m)
        order = []
        real_ledger = m.ledger

        class Spy:
            def __init__(self, cm):
                self.cm = cm

            def __enter__(self):
                order.append('lock')
                return self.cm.__enter__()

            def __exit__(self, *a):
                return self.cm.__exit__(*a)

        real_time = m.time.time
        seen = []

        def clock():
            seen.append(order[:])
            return real_time()
        with mock.patch.object(m, 'ledger', lambda p: Spy(real_ledger(p))), \
                mock.patch.object(m.time, 'time', clock), contextlib.redirect_stdout(io.StringIO()):
            m.cmd_poll(self.args(proj))
        self.assertIn(['lock'], seen)   # a clock read happened after the lock was taken, the one for `now`
        self.assertEqual(seen[0], [])   # the first read (for the limit) happened before it

    def fake_account(self, scans):
        class Fake:
            @staticmethod
            def usage():
                return {'five_hour': {'utilization': 3}}

            @staticmethod
            def usage_limit(_data):
                return None

            @staticmethod
            def transcript_limit(since):
                scans.append(since)
                time.sleep(0.2)
                return None
        return Fake

    def test_the_transcript_scan_has_its_own_cache(self):
        m = self.module()
        scans = []
        with mock.patch.object(m, '_account_switch', return_value=self.fake_account(scans)):
            now = time.time()
            self.assertIsNone(m._limit_from_account(now))
            self.assertIsNone(m._limit_from_account(now + 30))
            self.assertEqual(len(scans), 1)
            self.assertIsNone(m._limit_from_account(now + m.TRANSCRIPT_CACHE_S + 1))   # stale: scanned again
            self.assertEqual(len(scans), 2)

    def test_concurrent_waiters_share_one_scan(self):
        import threading
        m = self.module()
        scans = []
        with mock.patch.object(m, '_account_switch', return_value=self.fake_account(scans)):
            now = time.time()
            threads = [threading.Thread(target=m._limit_from_account, args=(now,)) for _ in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(len(scans), 1, scans)

    def test_a_found_limit_is_cached_until_it_ends(self):
        m = self.module()
        scans = []
        now = time.time()

        class Fake:
            @staticmethod
            def usage():
                return None   # the endpoint does not answer: the refused turns of the last 6 h decide

            @staticmethod
            def transcript_limit(since):
                scans.append(since)
                return {'until': now + 100, 'what': 'five_hour'}
        with mock.patch.object(m, '_account_switch', return_value=Fake):
            first = m._limit_from_account(now)
            self.assertEqual((first['source'], first['until']), ('refused-turns', now + 100))
            self.assertEqual(m._limit_from_account(now + 50)['until'], now + 100)
            self.assertIsNone(m._limit_from_account(now + 101))   # over: not returned from the cache
        self.assertEqual(len(scans), 1)


FAKE_GH = r'''#!/usr/bin/env python3
"""A fake `gh` for the build commands: logs every call and answers from files in $FAKE_GH_DIR."""
import json, os, sys, time
d = os.environ['FAKE_GH_DIR']
args = sys.argv[1:]
with open(os.path.join(d, 'calls.log'), 'a') as f:
    f.write(json.dumps(args) + '\n')


def read(name, default=''):
    try:
        with open(os.path.join(d, name)) as f:
            return f.read()
    except OSError:
        return default


if args[:2] == ['workflow', 'run']:
    rc = int(read('dispatch_rc', '0') or 0)
    if rc:
        sys.stderr.write(read('dispatch_err', 'HTTP 422: workflow does not have workflow_dispatch'))
    else:
        with open(os.path.join(d, 'dispatched'), 'w') as f:
            f.write(str(time.time()))
    sys.exit(rc)
if args[:2] == ['run', 'list']:
    if not os.path.exists(os.path.join(d, 'dispatched')) and read('list_before_dispatch') != 'yes':
        print('[]')
        sys.exit(0)
    text = read('list.json', '[]').replace('__NOW__', time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    text = text.replace('__OLD__', time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - 3600)))
    print(text)
    sys.exit(0)
if args[:2] == ['run', 'view']:
    lines = [l for l in read('view.jsonl').splitlines() if l.strip()]
    n = int(read('view_n', '0') or 0)
    with open(os.path.join(d, 'view_n'), 'w') as f:
        f.write(str(n + 1))
    line = lines[min(n, len(lines) - 1)] if lines else ''
    if line == 'FAIL':
        sys.stderr.write('HTTP 502')
        sys.exit(1)
    print(line)
    sys.exit(0)
if args[:2] == ['run', 'download']:
    if read('download_rc', '0') != '0':
        sys.stderr.write('no artifact matches')
        sys.exit(1)
    dest = args[args.index('-D') + 1]
    for name, content in json.loads(read('files.json', '{}')).items():
        full = os.path.join(dest, name)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'w') as f:
            f.write(content)
    sys.exit(0)
sys.stderr.write('fake gh: unexpected ' + ' '.join(args))
sys.exit(9)
'''


class TestBuilds(Base):
    """`build`, `build-wait` and `build-fetch`: app builds go through the project's GitHub Actions workflow."""

    RECIPE = {'suites': {}, 'builds': {
        'android-debug': {'workflow': 'app-android.yml', 'inputs': {'variant': 'debug', 'e2e': True},
                          'artifact': 'app-debug-apk', 'timeout_min': 45},
        'ios': {'workflow': 'ios.yml', 'ref': 'release'}}}

    def setUp(self):
        super().setUp()
        self.gh_dir = self.mkdir('fake-gh-state')
        gh = os.path.join(self.tmp, 'gh')
        with open(gh, 'w') as f:
            f.write(FAKE_GH)
        os.chmod(gh, 0o755)
        self.env.update(CLOUD_TESTS_GH=gh, FAKE_GH_DIR=self.gh_dir, CLOUD_TESTS_BUILD_POLL_S='0.05',
                        CLOUD_TESTS_BUILD_FIND_S='1')
        os.environ.update(self.env)
        self.origin = os.path.join(self.tmp, 'origin.git')
        subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', self.origin], env=self.env, check=True)
        self.proj = self.repo(files={'a.txt': 'hi\n', '.claude/cloud-tests.json': json.dumps(self.RECIPE)})
        self.git('remote', 'add', 'origin', self.origin, cwd=self.proj)
        self.git('push', '-q', 'origin', 'main', cwd=self.proj)

    def gh_write(self, name, text):
        with open(os.path.join(self.gh_dir, name), 'w') as f:
            f.write(text)

    def gh_calls(self):
        try:
            with open(os.path.join(self.gh_dir, 'calls.log')) as f:
                return [json.loads(line) for line in f if line.strip()]
        except OSError:
            return []

    def listing(self, *rows):
        self.gh_write('list.json', json.dumps([{'databaseId': i, 'createdAt': at, 'event': ev} for i, at, ev in rows]))

    # ---- recipe validation
    def test_the_recipe_loader_accepts_a_good_section_and_normalises_it(self):
        m = self.module()
        got = m.validate_builds(self.RECIPE)
        self.assertEqual(got['android-debug'], {'workflow': 'app-android.yml', 'ref': None,
                                                'inputs': {'variant': 'debug', 'e2e': 'true'},
                                                'artifact': 'app-debug-apk', 'timeout_min': 45})
        self.assertEqual(got['ios']['ref'], 'release')
        self.assertEqual(got['ios']['timeout_min'], 60)
        self.assertEqual(m.validate_builds({'suites': {}}), {})

    def test_a_note_for_people_is_accepted_and_left_out_of_the_normalised_target(self):
        m = self.module()
        got = m.validate_builds({'builds': {'a': {'workflow': 'w.yml', 'note': 'Build-only dispatch.'}}})
        self.assertNotIn('note', got['a'])
        with self.assertRaises(ValueError) as caught:
            m.validate_builds({'builds': {'a': {'workflow': 'w.yml', 'note': ['x']}}})
        self.assertIn('note', str(caught.exception))

    def test_the_recipe_loader_rejects_a_bad_section_with_the_reason(self):
        m = self.module()
        for builds, text in [('x', 'must be an object'), ({'a': 'x'}, 'must be an object'),
                             ({'a': {}}, 'workflow'), ({'a': {'workflow': 'w.yml', 'bogus': 1}}, 'unknown key'),
                             ({'a': {'workflow': 'w.yml', 'inputs': []}}, 'inputs'),
                             ({'a': {'workflow': 'w.yml', 'inputs': {'k': [1]}}}, 'inputs.k'),
                             ({'a': {'workflow': 'w.yml', 'timeout_min': 0}}, 'timeout_min'),
                             ({'a': {'workflow': 'w.yml', 'timeout_min': '9'}}, 'timeout_min'),
                             ({'a': {'workflow': 'w.yml', 'artifact': ''}}, 'artifact'),
                             ({'bad name': {'workflow': 'w.yml'}}, 'target name')]:
            with self.subTest(builds=builds):
                with self.assertRaises(ValueError) as caught:
                    m.validate_builds({'builds': builds})
                self.assertIn(text, str(caught.exception))

    def test_an_invalid_recipe_stops_the_command_with_exit_2(self):
        self.repo('bad', files={'.claude/cloud-tests.json': json.dumps({'builds': {'a': {'workflow': ''}}})})
        r = self.cli('build', 'a', cwd=os.path.join(self.tmp, 'bad'))
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn('BUILD_RECIPE_INVALID', r.stdout)
        self.assertEqual(self.gh_calls(), [])

    def test_a_project_without_builds_says_to_park_and_tell_the_supervisor(self):
        self.repo('plain', files={'.claude/cloud-tests.json': json.dumps({'suites': {}})})
        r = self.cli('build', 'a', cwd=os.path.join(self.tmp, 'plain'))
        self.assertEqual(r.returncode, 3)
        self.assertTrue(r.stdout.startswith('LOCAL'), r.stdout)
        self.assertIn('supervisor', r.stdout)
        self.assertEqual(self.gh_calls(), [])

    # ---- build
    def test_build_dispatches_the_workflow_and_prints_the_new_run(self):
        self.listing((900, '__OLD__', 'workflow_dispatch'), (901, '__NOW__', 'push'), (902, '__NOW__', 'workflow_dispatch'))
        r = self.cli('build', 'android-debug', cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[0], 'BUILD_RUN 902')
        calls = self.gh_calls()
        self.assertEqual(calls[0], ['workflow', 'run', 'app-android.yml', '--ref', 'main', '-f', 'variant=debug',
                                    '-f', 'e2e=true'])
        self.assertEqual(calls[1][:6], ['run', 'list', '--workflow', 'app-android.yml', '--branch', 'main'])
        self.assertIn('databaseId,createdAt,event', calls[1])
        self.assertIn('wait', r.stdout)

    def test_build_ref_option_and_recipe_ref(self):
        self.git('checkout', '-q', '-b', 'release', cwd=self.proj)
        self.git('push', '-q', 'origin', 'release', cwd=self.proj)
        self.listing((7, '__NOW__', 'workflow_dispatch'))
        r = self.cli('build', 'ios', cwd=self.proj)
        self.assertEqual(r.stdout.splitlines()[0], 'BUILD_RUN 7', r.stdout)
        self.assertEqual(self.gh_calls()[0], ['workflow', 'run', 'ios.yml', '--ref', 'release'])
        r = self.cli('build', 'ios', '--ref', 'main', cwd=self.proj)
        self.assertEqual(self.gh_calls()[2], ['workflow', 'run', 'ios.yml', '--ref', 'main'])

    def test_an_old_run_is_not_taken_for_the_new_one_and_none_means_not_found(self):
        self.listing((900, '__OLD__', 'workflow_dispatch'), (901, '__NOW__', 'schedule'))
        r = self.cli('build', 'android-debug', cwd=self.proj)
        self.assertEqual(r.returncode, 5, r.stdout)
        self.assertIn('BUILD_RUN_NOT_FOUND', r.stdout)

    def test_a_failed_dispatch_is_reported_with_gh_s_reason(self):
        self.gh_write('dispatch_rc', '1')
        r = self.cli('build', 'android-debug', cwd=self.proj)
        self.assertEqual(r.returncode, 5)
        self.assertIn('BUILD_DISPATCH_FAILED', r.stdout)
        self.assertIn('workflow_dispatch', r.stdout)
        self.assertEqual(len(self.gh_calls()), 1)   # no run lookup after a failed dispatch

    def test_unknown_target_and_unpushed_commit(self):
        r = self.cli('build', 'nope', cwd=self.proj)
        self.assertEqual(r.returncode, 3)
        self.assertIn('android-debug', r.stdout)
        with open(os.path.join(self.proj, 'b.txt'), 'w') as f:
            f.write('x')
        self.git('add', '-A', cwd=self.proj)
        self.git('commit', '-qm', 'local only', cwd=self.proj)
        r = self.cli('build', 'android-debug', cwd=self.proj)
        self.assertEqual(r.returncode, 4)
        self.assertIn('NOT_PUSHED', r.stdout)
        self.assertEqual(self.gh_calls(), [])

    def test_an_excluded_project_is_not_built_in_the_cloud(self):
        self.write_config({'excluded_paths': [self.proj]})
        r = self.cli('build', 'android-debug', cwd=self.proj)
        self.assertEqual(r.returncode, 3)
        self.assertIn('excluded project', r.stdout)
        self.assertEqual(self.gh_calls(), [])

    # ---- build-wait
    def view(self, *lines):
        self.gh_write('view.jsonl', '\n'.join(lines) + '\n')

    def test_wait_polls_until_success(self):
        self.view('{"status":"queued","conclusion":"","url":"u"}', '{"status":"in_progress","conclusion":"","url":"u"}',
                  '{"status":"completed","conclusion":"success","url":"https://x/run/5"}')
        r = self.cli('build-wait', '5', cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), 'BUILD_DONE 5 success https://x/run/5')
        views = [c for c in self.gh_calls() if c[:2] == ['run', 'view']]
        self.assertEqual(len(views), 3)
        self.assertEqual(views[0], ['run', 'view', '5', '--json', 'status,conclusion,url'])

    def test_wait_failure_and_cancelled_exit_1_with_the_url(self):
        for conclusion in ('failure', 'cancelled', 'timed_out'):
            self.gh_write('view_n', '0')
            self.view('{"status":"completed","conclusion":"%s","url":"https://x/run/6"}' % conclusion)
            r = self.cli('build-wait', '6', cwd=self.proj)
            self.assertEqual(r.returncode, 1, conclusion)
            self.assertEqual(r.stdout.strip(), 'BUILD_FAILED 6 %s https://x/run/6' % conclusion)

    def test_wait_times_out_with_75(self):
        self.view('{"status":"in_progress","conclusion":"","url":"https://x/run/7"}')
        m = self.module(CLOUD_TESTS_BUILD_POLL_S='0.05')
        args = type('A', (), {'run': '7', 'repo': self.proj, 'timeout_min': 1})()
        out = io.StringIO()
        with mock.patch.object(m.time, 'time', side_effect=itertools.count(0, 20)), contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as caught:
                m.cmd_build_wait(args)
        self.assertEqual(caught.exception.code, 75)
        self.assertIn('BUILD_TIMEOUT 7 after 1 min https://x/run/7', out.getvalue())

    def test_wait_gives_up_after_repeated_gh_failures(self):
        self.view('FAIL')
        r = self.cli('build-wait', '8', cwd=self.proj)
        self.assertEqual(r.returncode, 1)
        self.assertIn('BUILD_UNKNOWN 8', r.stdout)

    def test_wait_rejects_something_that_is_not_a_run_id(self):
        r = self.cli('build-wait', 'run-7', cwd=self.proj)
        self.assertEqual(r.returncode, 2)
        self.assertIn('BUILD_USAGE', r.stdout)

    # ---- build-fetch
    def test_fetch_downloads_the_named_artifact_and_prints_sha256(self):
        import hashlib
        self.gh_write('files.json', json.dumps({'app-debug.apk': 'APKDATA', 'sub/mapping.txt': 'map'}))
        r = self.cli('build-fetch', '902', '--target', 'android-debug', cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        dest = os.path.join(self.proj, '.claude', 'context', 'cloud-builds', '902')
        self.assertEqual(self.gh_calls()[0], ['run', 'download', '902', '-n', 'app-debug-apk', '-D', dest])
        digest = hashlib.sha256(b'APKDATA').hexdigest()
        self.assertIn(f'{digest}  7  {os.path.join(dest, "app-debug.apk")}', r.stdout)
        self.assertIn(hashlib.sha256(b'map').hexdigest(), r.stdout)
        self.assertIn('BUILD_FETCHED 902 2 file(s)', r.stdout)

    def test_fetch_dir_option_and_all_artifacts_when_none_is_named(self):
        self.gh_write('files.json', json.dumps({'a.ipa': 'x'}))
        out = os.path.join(self.tmp, 'out')
        r = self.cli('build-fetch', '5', '--target', 'ios', '--dir', out, cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.gh_calls()[0], ['run', 'download', '5', '-D', out])
        self.assertTrue(os.path.exists(os.path.join(out, 'a.ipa')))

    def test_fetch_failure_and_empty_artifact(self):
        self.gh_write('download_rc', '1')
        r = self.cli('build-fetch', '5', '--target', 'ios', cwd=self.proj)
        self.assertEqual(r.returncode, 1)
        self.assertIn('BUILD_FETCH_FAILED', r.stdout)
        self.gh_write('download_rc', '0')
        r = self.cli('build-fetch', '5', '--target', 'ios', cwd=self.proj)
        self.assertEqual(r.returncode, 1)
        self.assertIn('BUILD_NO_FILES', r.stdout)

    def test_fetch_without_target_uses_the_record_of_the_build_that_started_the_run(self):
        self.listing((31, '__NOW__', 'workflow_dispatch'))
        self.assertEqual(self.cli('build', 'android-debug', cwd=self.proj).returncode, 0)
        self.gh_write('files.json', json.dumps({'a.apk': 'x'}))
        r = self.cli('build-fetch', '31', cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(['run', 'download', '31', '-n', 'app-debug-apk'], [c[:5] for c in self.gh_calls()])
        r = self.cli('build-fetch', '99', cwd=self.proj)
        self.assertEqual(r.returncode, 2)

    def test_nothing_here_takes_a_slot_or_touches_the_ledger(self):
        self.listing((1, '__NOW__', 'workflow_dispatch'))
        self.cli('build', 'android-debug', cwd=self.proj)
        self.assertFalse([n for n in os.listdir(self.state) if n.endswith('.json') or n.endswith('.lock')]
                         if os.path.isdir(self.state) else [])
        self.assertHomeEmpty()


if __name__ == '__main__':
    unittest.main()
