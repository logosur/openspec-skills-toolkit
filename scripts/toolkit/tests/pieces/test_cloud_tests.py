"""Tests of global/scripts/cloud-tests: test suites sent to a cloud session instead of the local heavy-job slots.

Nothing here launches a cloud session or reaches the network. Every subprocess and every module load runs with a
throwaway HOME and these overrides:
  CLOUD_TESTS_CLAUDE        a fake `claude` that refuses everything (never the real CLI);
  CLOUD_TESTS_LIMIT=none    the account's usage is never asked (account-switch is never loaded);
  CLOUD_TESTS_API           an unroutable local URL, and CLOUD_TESTS_CREDENTIALS a missing file (no login, no API);
  CLOUD_TESTS_STATE         the ledger in a temp dir;
  CLOUD_TESTS_OWN_KEY=1     the project key without supervisor-lock (one test removes it on purpose);
  CLOUD_TESTS_NO_PUMP=1     no detached pump (the pump tests set it to 0 and stop what they start, by pid);
  CLOUD_TESTS_PUMP_LAUNCHER=popen   a pump is a plain child, never a transient unit of the real user manager;
  HEAVY_JOB_BIN / HEAVY_JOB_DIR, PROJECT_PAUSE_BIN, CLAUDE_TOOLKIT_CONFIG_DIR, GIT_CONFIG_GLOBAL (a test identity for
  the throwaway repositories) and GIT_CONFIG_SYSTEM.
Remotes are local paths or GitHub URLs that no command here contacts (`check` and `local-guard` never fetch).
"""
import contextlib
import fcntl
import hashlib
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

# The safety defaults of the suite (scripts/toolkit/tests/__init__.py: no real systemd scope or unit, no read of the
# machine's pressure, no change to a real oomd preference) also apply when this file runs as a loose script.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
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
            CLOUD_TESTS_OWN_KEY='1', CLOUD_TESTS_NO_PUMP='1', CLOUD_TESTS_PUMP_LAUNCHER='popen', CLOUD_TESTS_RUNNERS_MAX='1',
            CLOUD_TESTS_ACCOUNT_SWITCH=os.path.join(self.tmp, 'no-account-switch'),
            HEAVY_JOB_BIN=HEAVY_JOB, HEAVY_JOB_DIR=self.mkdir('hj'), HEAVY_JOB_SLOTS='1', HEAVY_JOB_LIGHT_SLOTS='1',
            HEAVY_JOB_SCAN='0', HEAVY_JOB_SETTLE='0', HEAVY_JOB_MIN_AVAIL_GIB='0', HEAVY_JOB_POLL='0.2',
            HEAVY_JOB_INTERVENTIONS_LOG=os.path.join(self.tmp, 'interventions.log'),
            # the scrub above also drops the test package's sandbox defaults: no real scope, pressure or systemctl
            HEAVY_JOB_SCOPE_LAUNCHER='none', HEAVY_JOB_USER_PRESSURE=os.path.join(self.tmp, 'no-pressure'),
            HEAVY_JOB_CGROUP_ROOT=os.path.join(self.tmp, 'no-cgroup'),
            HEAVY_JOB_SYSTEMCTL=os.path.join(self.tmp, 'no-systemctl'),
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
        # The failed checks first: the tail alone can cut off the name of the one that failed.
        failed = '\n'.join(l for l in r.stdout.splitlines() if l.strip() and not l.startswith(('ok ', 'ok\t', 'skip')))
        self.assertEqual(r.returncode, 0, 'self-test lines that are not ok:\n' + failed[-3000:] + '\n--- tail:\n'
                         + r.stdout[-3000:] + r.stderr[-2000:])
        self.assertIn('\n0 failure(s)', r.stdout)
        self.assertNotIn('FAIL ', r.stdout)
        self.assertHomeEmpty()


class TestSelfTestSandbox(Base):
    def test_the_sandbox_keeps_the_heavy_job_history_ledger_inside_it(self):
        sandbox = self.mkdir('selftest')
        env = self.module().self_test_heavy_job_env(sandbox)
        self.assertEqual(sorted(env), ['HEAVY_JOB_DIR', 'HEAVY_JOB_HISTORY'])
        for name, path in env.items():
            self.assertEqual(os.path.commonpath([sandbox, path]), sandbox, f'{name} escapes the self-test sandbox')


class TestConfig(Base):
    def test_defaults_exclude_nothing(self):
        m = self.module()
        self.assertEqual((m.EXCLUDED_NAMES, m.EXCLUDED_OWNERS), (set(), set()))
        with open(REPO_ROOT / 'global/config/cloud-tests.json') as f:
            self.assertEqual(json.load(f), {'excluded_names': [], 'excluded_owners': [], 'excluded_paths': [],
                                            'stale_deadline_h': 3, 'runners_max': 3, 'outdated_after_min': 30, 'here': 'auto',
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

    def list_plan_projects(self, names):
        with open(os.path.join(self.config, 'fallback-mode.json'), 'w') as f:
            json.dump({'plan_projects': names}, f)

    def test_fallback_a_plan_project_keeps_using_the_cloud_and_another_project_goes_local(self):
        self.write_fallback({})
        self.list_plan_projects(['plan-example'])
        plan_dir, other_dir = self.mkdir('plan-example'), self.mkdir('other-example')
        for directory in (plan_dir, other_dir):
            os.makedirs(os.path.join(directory, '.git'))   # a repository to the toolkit, not to git: `check` goes on to say so
        for argv in (('check',), ('request', '--suite', 'unit')):
            r = self.cli(*argv, cwd=plan_dir)
            self.assertEqual((r.returncode, r.stdout.strip()), (3, 'LOCAL not a git repository'), argv)   # past the fallback guard
            r = self.cli(*argv, cwd=other_dir)
            self.assertEqual((r.returncode, r.stdout.strip()), (3, 'LOCAL fallback mode'), argv)
        r = self.cli('--repo', plan_dir, 'check', cwd=other_dir)   # --repo names the project, not the working directory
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

    def test_a_preflight_that_found_no_room_has_not_failed(self):
        repo = self.repo()
        tree = self.git('rev-parse', 'HEAD^{tree}', cwd=repo)
        full = os.path.join(self.tmp, 'full-heavy-job')
        with open(full, 'w') as handle:     # no room for the first command; the second one runs and fails
            handle.write('#!/bin/sh\necho "$*" >> "$0.args"\ncase "$*" in *first*) exit 75 ;; esac\nexit 7\n')
        os.chmod(full, 0o755)
        m = self.module(HEAVY_JOB_BIN=full)
        with mock.patch('sys.stdout', new_callable=__import__('io').StringIO) as out, self.assertRaises(SystemExit) as end:
            m.run_preflight(m.Project(repo), {'preflight': ['first', 'second']}, 'ci', {}, tree, False)
        self.assertEqual(end.exception.code, 6)
        lines = out.getvalue().splitlines()
        self.assertRegex(lines[0], r'^PREFLIGHT_SKIPPED ci \(no room here in \d+ min\) command=first$')
        self.assertTrue(lines[1].startswith('PREFLIGHT_FAILED ci exit=7 command=second'), lines)
        with open(full + '.args') as handle:
            self.assertIn(f'--max-wait {m.PREFLIGHT_MAX_WAIT_S} --', handle.readline())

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


class TestPumpRevival(Base):
    """2026-12-03: a project sat 22 h with a run past its deadline and seven queued behind it and no pump alive. `sweep`
    (every 10 min from the machine's watchdog) now restarts the pump of every ledger with a queued or sent run and no
    live pump. Everything runs against a fake `claude`; the pumps these tests start are stopped by pid."""

    def setUp(self):
        super().setUp()
        self.origin = os.path.join(self.tmp, 'origin.git')
        self.git('init', '-q', '--bare', '-b', 'main', self.origin, cwd=self.tmp)
        self.proj = self.repo('proj', remote=self.origin)
        self.fake_log = os.path.join(self.tmp, 'claude.log')
        self.fake = os.path.join(self.tmp, 'claude-ok')
        with open(self.fake, 'w') as f:
            f.write(self.module().FAKE_CLAUDE)
        os.chmod(self.fake, 0o755)
        self.pump_env = {'CLOUD_TESTS_NO_PUMP': '0', 'CLOUD_TESTS_PUMP_INTERVAL': '1', 'CLOUD_TESTS_CLAUDE': self.fake,
                         'FAKE_CLAUDE_LOG': self.fake_log, 'CLOUD_TESTS_ALLOW_ANY_REMOTE': '1'}
        self.env.update(self.pump_env)    # in-process calls (Project, ledger) see it too
        self.m = self.module()
        self.key = self.m.Project(self.proj).key
        self.addCleanup(self.stop_pump)

    def lock_path(self):
        return os.path.join(self.state, f'{self.key}.pump.lock')

    def pump_pid(self):
        try:
            with open(self.lock_path()) as f:
                return int(f.read() or 0)
        except (OSError, ValueError):
            return 0

    def stop_pump(self):
        """Stops the pump this test started, by the pid in its lock file and only if that pid is a pump of ours."""
        pid = self.pump_pid()
        try:
            with open(f'/proc/{pid}/cmdline', 'rb') as f:
                cmdline = f.read()
            ours = self.proj.encode() in cmdline and b'pump' in cmdline
        except OSError:
            return
        if pid > 1 and ours:
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.kill(pid, sig)
                except OSError:
                    return
                end = time.time() + 5
                while time.time() < end and os.path.exists(f'/proc/{pid}'):
                    time.sleep(0.1)

    def wait_for(self, cond, timeout=30):
        end = time.time() + timeout
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.2)
        return cond()

    def entry(self, rid, state, **kw):
        now = time.time()
        e = {'run': rid, 'key': 'k' + rid, 'suite': 'ci', 'command': 'make ci', 'ref': 'main', 'sha': 'a' * 40,
             'tree': 'b' * 40, 'timeout_min': 30, 'created': now - 3600, 'queued_at': now - 3600, 'state': state,
             'local_match': []}
        e.update(kw)
        return e

    def seed(self, runs, runner=None, **extra):
        """Writes the ledger of the test project through the script's own `ledger`, then the given runs and fields."""
        proj = self.m.Project(self.proj)
        with self.m.ledger(proj) as data:
            data['runs'] = runs
            data['runner'] = runner
            data.update(extra)
        return proj

    def ledger_data(self):
        with open(os.path.join(self.state, f'{self.key}.json')) as f:
            return json.load(f)

    def sweep(self, *args, env=None):
        r = self.cli('sweep', *args, env=dict(self.pump_env, **(env or {})))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def frozen(self, overdue=72000):
        """The verified case: a sent run 20 h past its deadline, runs queued behind it, an old one past QUEUE_MAX_S.
        `overdue` is how long ago the deadline of the sent run passed."""
        now = time.time()
        runner = {'session': 'session_OLD', 'created': now - 80000, 'runs': 1, 'brief_version': self.m.BRIEF_VERSION,
                  'kit_sha': self.m.kit_sha()}
        return self.seed({
            'S': self.entry('S', 'sent', created=now - 80000, queued_at=now - 80000, session='session_OLD',
                            dispatched=now - 79000, deadline=now - overdue),
            'Q1': self.entry('Q1', 'queued', suite='unit', created=now - 900, queued_at=now - 900),
            'Q2': self.entry('Q2', 'queued', suite='lint', created=now - 600, queued_at=now - 600),
            'OLD': self.entry('OLD', 'queued', suite='slow', created=now - 79000, queued_at=now - 79000)}, runner)

    def test_the_ledger_records_where_a_pump_can_be_started_from(self):
        self.seed({})
        data = self.ledger_data()
        self.assertEqual((data['checkout'], data['top']), (self.proj, self.proj))

    @unittest.skipUnless(shutil.which('script'), 'script(1) is needed by the fake claude launch (util-linux)')
    def test_sweep_restarts_the_pump_and_the_frozen_queue_moves_even_without_the_sessions_api(self):
        self.frozen()
        self.assertFalse(self.m.pump_alive(self.key))
        out = self.sweep()      # no CLI login: the sessions API is unavailable
        self.assertTrue(out.startswith('SKIP no CLI login'), out)
        self.assertIn(f'PUMPED {self.key} queued=3 sent=1', out)
        # the first tick: the run found 20 h past its deadline expires (nobody waits for it and a second runner would
        # spend usage on an old commit), the old queued one too, and the oldest fresh one goes to a new runner
        def moved():
            return self.ledger_data()['runs']['Q1']['state'] == 'sent'
        self.assertTrue(self.wait_for(moved), json.dumps(self.ledger_data()['runs']))
        data = self.ledger_data()
        self.assertEqual((data['runs']['S']['state'], data['runs']['S'].get('expired_reason')), ('expired', 'deadline'))
        self.assertNotIn('redispatched', data['runs']['S'])
        self.assertTrue(data['runner']['session'].startswith('session_FAKE'), data['runner'])
        self.assertEqual(data['runs']['Q1']['session'], data['runner']['session'])
        self.assertEqual(data['runs']['Q2']['state'], 'queued')
        self.assertEqual((data['runs']['OLD']['state'], data['runs']['OLD'].get('expired_reason')), ('expired', 'queue'))
        self.assertTrue(self.m.pump_alive(self.key), 'the pump keeps the lock while runs are sent')
        self.assertGreater(self.pump_pid(), 0)
        self.assertNotIn('PUMPED', self.sweep())      # a live pump is left alone

    @unittest.skipUnless(shutil.which('script'), 'script(1) is needed by the fake claude launch (util-linux)')
    def test_a_run_just_past_its_deadline_still_goes_out_again_once(self):
        self.frozen(overdue=600)       # within STALE_DEADLINE_S: its requester may still be waiting
        self.assertIn(f'PUMPED {self.key}', self.sweep())
        def moved():
            run = self.ledger_data()['runs']['S']
            return run['state'] == 'sent' and run.get('session') != 'session_OLD'
        self.assertTrue(self.wait_for(moved), json.dumps(self.ledger_data()['runs']['S']))
        self.assertEqual(self.ledger_data()['runs']['S'].get('redispatched'), 1)

    def test_dry_run_prints_would_pump_and_starts_nothing(self):
        self.frozen()
        before = self.ledger_data()
        out = self.sweep('--dry-run')
        self.assertIn(f'WOULD_PUMP {self.key} queued=3 sent=1', out)
        self.assertNotIn('PUMPED', out)
        self.assertFalse(os.path.exists(os.path.join(self.state, f'{self.key}.pump.log')), 'no pump was started')
        self.assertFalse(self.m.pump_alive(self.key))
        self.assertEqual(self.ledger_data(), before)

    def test_a_ledger_with_a_live_pump_is_left_alone(self):
        self.frozen()
        with open(self.lock_path(), 'a+') as holder:     # what a running pump holds
            fcntl.flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for args in ((), ('--dry-run',)):
                out = self.sweep(*args)
                self.assertNotIn('PUMP', out)
        self.assertFalse(os.path.exists(os.path.join(self.state, f'{self.key}.pump.log')))

    def test_a_stale_pid_in_the_lock_file_does_not_count_as_a_live_pump(self):
        self.frozen()
        with open(self.lock_path(), 'w') as f:
            f.write(str(os.getpid()))   # alive, but not holding the lock
        self.assertIn('WOULD_PUMP', self.sweep('--dry-run'))

    def test_a_ledger_with_nothing_queued_or_sent_is_left_alone(self):
        self.seed({'D': self.entry('D', 'done'), 'X': self.entry('X', 'expired'), 'L': self.entry('L', 'local'),
                   'U': self.entry('U', 'superseded')})
        for args in ((), ('--dry-run',)):
            self.assertNotIn('PUMP', self.sweep(*args))
        self.assertFalse(os.path.exists(os.path.join(self.state, f'{self.key}.pump.log')))

    def test_without_a_usable_checkout_it_says_so_and_starts_nothing(self):
        self.frozen()
        path = os.path.join(self.state, f'{self.key}.json')
        for fields in ({}, {'checkout': os.path.join(self.tmp, 'gone'), 'top': os.path.join(self.tmp, 'gone2')}):
            data = self.ledger_data()
            data.pop('checkout', None), data.pop('top', None)    # a ledger written before the fields existed...
            data['common'] = os.path.join(self.tmp, 'origin.git')   # ...of a bare repository (no /.git to go up from)
            data.update(fields)
            with open(path, 'w') as f:
                json.dump(data, f)
            for args in ((), ('--dry-run',)):
                out = self.sweep(*args)
                self.assertIn(f'SKIP_PUMP {self.key} no checkout', out)
                self.assertNotIn('PUMPED', out)
        self.assertFalse(os.path.exists(os.path.join(self.state, f'{self.key}.pump.log')))

    def test_a_ledger_from_before_the_checkout_field_is_resolved_through_its_git_common_dir(self):
        self.frozen()
        path = os.path.join(self.state, f'{self.key}.json')
        data = self.ledger_data()
        data.pop('checkout'), data.pop('top')
        common = os.path.join(self.proj, '.git')
        self.assertEqual(data['common'], common)
        with open(path, 'w') as f:
            json.dump(data, f)
        self.assertIn(f'WOULD_PUMP {self.key} queued=3 sent=1', self.sweep('--dry-run'))
        self.assertFalse(os.path.exists(os.path.join(self.state, f'{self.key}.pump.log')))
        self.assertIn(f'PUMPED {self.key} queued=3 sent=1', self.sweep())
        self.assertTrue(self.wait_for(lambda: self.pump_pid() > 0 and self.m.pump_alive(self.key), 15))
        # a bare repository, or any common dir that does not end in /.git, gives no directory to start from
        self.stop_pump()
        self.assertTrue(self.wait_for(lambda: not self.m.pump_alive(self.key), 10))
        for odd in (os.path.join(self.tmp, 'origin.git'), os.path.join(self.proj, '.git', 'worktrees')):
            data['common'] = odd
            with open(path, 'w') as f:
                json.dump(data, f)
            self.assertIn(f'SKIP_PUMP {self.key} no checkout', self.sweep('--dry-run'))

    def test_a_removed_worktree_falls_back_to_the_main_checkout_and_a_foreign_one_is_refused(self):
        self.frozen()
        path = os.path.join(self.state, f'{self.key}.json')
        data = self.ledger_data()
        data['top'] = os.path.join(self.tmp, 'gone')       # the worktree it was last used from is gone; checkout stays
        with open(path, 'w') as f:
            json.dump(data, f)
        self.assertIn('WOULD_PUMP', self.sweep('--dry-run'))
        other = self.repo('other', remote=self.origin)
        data['checkout'] = other                            # another project's directory: another key
        with open(path, 'w') as f:
            json.dump(data, f)
        out = self.sweep('--dry-run')
        self.assertIn(f'SKIP_PUMP {self.key} the checkout {other} is project other-', out)

    def test_pumps_disabled_on_this_machine_are_reported_not_started(self):
        self.frozen()
        out = self.sweep(env={'CLOUD_TESTS_NO_PUMP': '1'})
        self.assertIn(f'SKIP_PUMP {self.key} pumps are disabled here', out)

    def test_sweep_under_a_oneshot_unit_starts_the_pump_as_its_own_transient_unit(self):
        proj = mock.Mock(key='demo-1234abcd', top='/work/demo')
        os.makedirs(self.state, exist_ok=True)
        m = self.module(CLOUD_TESTS_PUMP_LAUNCHER='systemd', CLOUD_TESTS_NO_PUMP='0')
        with mock.patch.dict(os.environ, {'CLOUD_TESTS_PUMP_LAUNCHER': 'systemd', 'CLOUD_TESTS_NO_PUMP': '0'}), \
                mock.patch.object(m.subprocess, 'run', return_value=mock.Mock(returncode=0, stderr='')) as run, \
                mock.patch.object(m.subprocess, 'Popen') as popen:
            self.assertTrue(m.ensure_pump(proj, own_cgroup=True))
        argv = run.call_args[0][0]
        popen.assert_not_called()
        self.assertEqual(argv[:3], ['systemd-run', '--user', '--quiet'])
        self.assertIn('--unit=cloud-tests-pump-demo-1234abcd', argv)
        self.assertIn('--working-directory=/work/demo', argv)
        self.assertIn('--setenv=PATH', argv)
        self.assertIn('--setenv=CLOUD_TESTS_STATE', argv)
        self.assertEqual(argv[-4:], [os.path.realpath(SCRIPT), '--repo', '/work/demo', 'pump'])
        # a request from a session never leaves its cgroup, and a refused systemd-run falls back to a plain child
        with mock.patch.dict(os.environ, {'CLOUD_TESTS_PUMP_LAUNCHER': 'systemd', 'CLOUD_TESTS_NO_PUMP': '0'}), \
                mock.patch.object(m.subprocess, 'run') as run, mock.patch.object(m.subprocess, 'Popen') as popen:
            m.ensure_pump(proj)
            run.assert_not_called()
            popen.assert_called_once()
        with mock.patch.dict(os.environ, {'CLOUD_TESTS_PUMP_LAUNCHER': 'systemd', 'CLOUD_TESTS_NO_PUMP': '0'}), \
                mock.patch.object(m.subprocess, 'run', return_value=mock.Mock(returncode=1, stderr='no bus')), \
                mock.patch.object(m.subprocess, 'Popen') as popen:
            self.assertTrue(m.ensure_pump(proj, own_cgroup=True))
            popen.assert_called_once()

    def start_pump_copy(self, ledger_runs):
        """A pump of a COPY of the script (so the test can replace it), with a sent run that is not due for hours."""
        bin_dir = self.mkdir('copy')
        script = os.path.join(bin_dir, 'cloud-tests')
        shutil.copyfile(SCRIPT, script)
        os.chmod(script, 0o755)
        shutil.copytree(LIB, os.path.join(bin_dir, 'lib'))
        self.seed(ledger_runs)
        self.copy_log = os.path.join(self.tmp, 'copy-pump.log')
        env = dict(self.env, CLOUD_TESTS_PUMP_SETTLE_S='0.2')
        with open(self.copy_log, 'w') as log:
            proc = subprocess.Popen([script, '--repo', self.proj, 'pump'], env=env, stdout=log, stderr=log, cwd=self.proj)
        self.addCleanup(lambda: (proc.poll() is None) and (proc.kill(), proc.wait()))
        self.assertTrue(self.wait_for(lambda: self.pump_pid() == proc.pid, 15), 'the pump took its lock')
        return proc, script

    def copy_log_text(self):
        with open(self.copy_log) as f:
            return f.read()

    def test_a_pump_restarts_itself_only_when_the_replacement_is_a_complete_script(self):
        """The log of the dead pump said «the script was replaced» and nothing after it. An install replaces the file in
        place, so a pump could re-execute a missing, half written or empty file: Python then exits and nobody is left to
        move the queue. The pump must stay on its old code until the file is whole, then re-execute (same pid, same
        lock)."""
        now = time.time()
        proc, script = self.start_pump_copy({'S': self.entry('S', 'sent', session='session_OLD', dispatched=now,
                                                              deadline=now + 36000, created=now)})
        with open(script) as f:
            good = f.read()
        os.rename(script, script + '.moved')                   # an install in progress: the file is missing...
        time.sleep(3)
        with open(script, 'w') as f:                           # ...then half written (does not compile)...
            f.write(good[: len(good) // 2])
        time.sleep(3)
        with open(script, 'w') as f:                           # ...then empty
            pass
        time.sleep(3)
        self.assertIsNone(proc.poll(), 'the pump died: ' + self.copy_log_text())
        self.assertNotIn('pump restarts', self.copy_log_text())
        with open(script, 'w') as f:                           # the whole new script
            f.write(good + '\n# a newer release\n')
        self.assertTrue(self.wait_for(lambda: 'pump restarts' in self.copy_log_text(), 15), self.copy_log_text())
        time.sleep(3)
        self.assertIsNone(proc.poll(), 'the restarted pump died: ' + self.copy_log_text())
        self.assertEqual(self.pump_pid(), proc.pid)
        self.assertTrue(self.m.pump_alive(self.key), 'the restarted pump holds the lock')
        self.assertNotIn('Traceback', self.copy_log_text())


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
                'runs': {'a': {'state': 'sent', 'session': 'session_BUSY'}, 'b': {'state': 'expired', 'session': 'session_MUTE'},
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
                self.session('cse_MUTE', title=want, last_event_at=self.iso(60)),         # may still publish, right title already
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
        self.assertEqual(m.BRIEF_VERSION, 5)
        brief = m.brief_for(m.Project(self.proj))
        for text in ('/tmp/<run>.request.json', '/tmp/<run>.result.json', 'runs/<run>.tests.tsv', 'tests_file',
                     'tests_counts', 'xml.etree.ElementTree', 'junit', 'pytest11', 'NODE_OPTIONS',
                     'cloud-tests-kit.py redact /tmp/<run>.draft.json runs/<run>.json',
                     'cloud-tests-kit.py redact /tmp/<run>.tests.tsv runs/<run>.tests.tsv'):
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
        stamps = iter([1])
        m.script_mtime = lambda path: next(stamps, 2)    # the mtime at birth, then the installed script's (stable)
        proj = mock.Mock()
        proj.key, proj.top = 'pump-test', self.proj
        m.Project = lambda repo: proj

        class Exec(Exception):
            pass

        calls = []

        def fake_exec(exe, argv):
            calls.append(argv)
            raise Exec()

        with mock.patch.object(m.os, 'execv', fake_exec), mock.patch.object(m, 'settle') as settle, \
                mock.patch.dict(os.environ, {'CLOUD_TESTS_PUMP_SETTLE_S': '0'}):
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

    def test_published_text_is_redacted_when_read_back(self):
        """Older files on the public branch may still carry personal data: every reader redacts what it shows."""
        raw = {'run': 'R', 'tree': 'b' * 40, 'exit': 1, 'summary': 'by dev@example.com from 8.8.8.8 in /home/usuario/app',
               'failures': ['t[/home/usuario/x]'], 'log_tail': 'Author: Jo <jo@example.com> 203.0.113.9 192.168.1.5'}
        self.publish({'R.json': json.dumps(raw), 'R.tests.tsv': 'failed\ttests/a.py::t[who@example.com]\n'})
        m = self.module()
        with mock.patch.dict(os.environ, self.env, clear=True):
            proj = m.Project(self.proj)
            with m.ledger(proj) as data:
                data['runs']['R'] = {'run': 'R', 'state': 'sent', 'sha': 'a' * 40, 'tree': 'b' * 40, 'suite': 'ci'}
                found = m.fetch_results(proj, data)['R']
        self.assertEqual(found['summary'], 'by <email> from <ip> in ~/app')
        self.assertEqual(found['failures'], ['t[~/x]'])
        self.assertEqual(found['log_tail'], 'Author: Jo <<email>> 203.0.113.9 192.168.1.5')
        self.assertEqual((found['run'], found['tree']), ('R', 'b' * 40))
        r = self.cli('result', 'R', '--tests', cwd=self.proj)
        self.assertEqual(r.stdout, 'failed\ttests/a.py::t[<email>]\n')

    def test_result_prints_an_old_ledger_entry_redacted(self):
        m = self.module()
        with mock.patch.dict(os.environ, self.env, clear=True):
            proj = m.Project(self.proj)
            with m.ledger(proj) as data:
                data['runs']['R'] = {'run': 'R', 'state': 'done', 'sha': 'a' * 40, 'tree': 'b' * 40, 'suite': 'ci',
                                     'result': {'exit': 1, 'summary': 'x', 'log_tail': 'dev@example.com 8.8.4.4'}}
        r = self.cli('result', 'R', cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn('dev@example.com', r.stdout)
        self.assertNotIn('8.8.4.4', r.stdout)
        self.assertIn('<email> <ip>', r.stdout)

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




class TestStaleDeadline(Base):
    """`stale_deadline_h`: how late a sent run may be found before it expires instead of going out again."""

    def settled(self, config, late_h=5.0):
        """A dispatched run found `late_h` hours past its deadline, settled once with the given config (None = no file)."""
        if config is not None:
            self.write_config(config)
        m = self.module()
        proj = self.project(m)
        now = time.time()
        with m.ledger(proj) as data:
            data['runner'] = {'session': 'session_OLD', 'created': now - 80000, 'runs': 1}
            data['runs'] = {'S': {'run': 'S', 'state': 'sent', 'created': now - 80000, 'queued_at': now - 80000,
                                  'session': 'session_OLD', 'dispatched': now - 79000, 'timeout_min': 30,
                                  'deadline': now - late_h * 3600}}
        with mock.patch.object(m, 'dispatch', return_value=False), m.ledger(proj) as data:
            m.settle(proj, data, time.time())
            return m, dict(data['runs']['S'])

    def project(self, m):
        repo = self.repo(remote='https://github.com/acme/widgets.git')
        return m.Project(repo)

    def assertExpired(self, run):
        self.assertEqual((run['state'], run.get('expired_reason')), ('expired', 'deadline'), run)
        self.assertNotIn('redispatched', run)

    def assertRelaunched(self, run):
        self.assertEqual((run['state'], run.get('redispatched')), ('queued', 1), run)
        for key in ('session', 'dispatched', 'deadline'):
            self.assertNotIn(key, run)

    def test_the_default_is_three_hours_and_a_run_found_five_hours_late_expires(self):
        m, run = self.settled(None)
        self.assertEqual(m.STALE_DEADLINE_S, 3 * 3600)
        self.assertExpired(run)

    def test_a_run_found_within_the_default_window_goes_out_again_once(self):
        self.assertRelaunched(self.settled(None, late_h=2.0)[1])

    def test_no_limit_relaunches_a_run_found_five_hours_late(self):
        m, run = self.settled({'stale_deadline_h': 'no-limit'})
        self.assertEqual(m.STALE_DEADLINE_S, float('inf'))
        self.assertRelaunched(run)

    def test_no_limit_still_expires_a_second_missed_deadline(self):
        self.write_config({'stale_deadline_h': 'no-limit'})
        m = self.module()
        proj = self.project(m)
        now = time.time()
        with m.ledger(proj) as data:
            data['runner'] = {'session': 'session_OLD'}
            data['runs'] = {'S': {'run': 'S', 'state': 'sent', 'created': now - 80000, 'session': 'session_OLD',
                                  'dispatched': now - 79000, 'timeout_min': 30, 'deadline': now - 5 * 3600,
                                  'redispatched': 1}}
        with mock.patch.object(m, 'dispatch', return_value=False), m.ledger(proj) as data:
            m.settle(proj, data, time.time())
            run = data['runs']['S']
        self.assertEqual((run['state'], run.get('expired_reason')), ('expired', 'deadline'))

    def test_a_number_of_hours_moves_the_window(self):
        m, run = self.settled({'stale_deadline_h': 8})
        self.assertEqual(m.STALE_DEADLINE_S, 8 * 3600)
        self.assertRelaunched(run)
        self.write_config({'stale_deadline_h': 0.5})
        self.assertEqual(self.module().STALE_DEADLINE_S, 1800)

    def test_a_run_later_than_the_configured_hours_expires(self):
        self.assertExpired(self.settled({'stale_deadline_h': 8}, late_h=9.0)[1])

    def test_a_wrong_value_keeps_the_default_and_never_raises(self):
        for bad in (-1, 0, 'abc', 'No-Limit', '8', True, None, [], {}, 'inf'):
            with self.subTest(value=bad):
                self.write_config({'stale_deadline_h': bad})
                self.assertEqual(self.module().STALE_DEADLINE_S, 3 * 3600)
        self.write_config('{broken')
        self.assertEqual(self.module().STALE_DEADLINE_S, 3 * 3600)
        self.write_config({'stale_deadline_h': 'abc'})
        m, run = self.settled(None)
        self.assertExpired(run)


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

    def switching_account(self, turn_at, switch):
        """An account whose only refused turn happened at `turn_at`; `switch` is a callable giving the last switch event
        (what `load(EVENT, None)` returns), so a test can change it between calls."""
        scans = []

        class Fake:
            EVENT = 'event.json'

            @staticmethod
            def load(_path, default):
                return switch()

            @staticmethod
            def usage():
                return {'five_hour': {'utilization': 0}}   # «not limited»: only the fresh refused turns can hold

            @staticmethod
            def usage_limit(_data):
                return None

            @staticmethod
            def transcript_limit(since):
                scans.append(since)
                return {'until': turn_at + 3600, 'what': 'five_hour'} if turn_at >= since else None
        return Fake, scans

    def test_a_refused_turn_before_the_last_account_switch_does_not_hold(self):
        m = self.module()
        now = time.time()
        fake, scans = self.switching_account(now - 600, lambda: {'at': now - 300})
        with mock.patch.object(m, '_account_switch', return_value=fake):
            self.assertIsNone(m._limit_from_account(now))
        self.assertEqual(scans, [now - 300])   # the window starts at the switch, not 15 min back

    def test_a_refused_turn_after_the_last_account_switch_still_holds(self):
        m = self.module()
        now = time.time()
        fake, _ = self.switching_account(now - 100, lambda: {'at': now - 300})
        with mock.patch.object(m, '_account_switch', return_value=fake):
            lim = m._limit_from_account(now)
        self.assertEqual((lim['source'], lim['until']), ('refused-turns', now - 100 + 3600))

    def test_the_no_answer_lookback_does_not_reach_before_the_switch_either(self):
        m = self.module()
        now = time.time()
        fake, scans = self.switching_account(now - 3600, lambda: {'at': now - 300})
        fake.usage = staticmethod(lambda: None)   # the endpoint does not answer: LIMIT_LOOKBACK_S would reach back 6 h
        with mock.patch.object(m, '_account_switch', return_value=fake):
            self.assertIsNone(m._limit_from_account(now))
        self.assertEqual(scans, [now - 300])

    def test_a_cached_pre_switch_result_is_not_reused_after_a_switch(self):
        m = self.module()
        now = time.time()
        event = {}
        fake, scans = self.switching_account(now - 100, lambda: event or None)
        with mock.patch.object(m, '_account_switch', return_value=fake), \
                mock.patch.dict(os.environ, {'CLOUD_TESTS_LIMIT': ''}):   # '' = ask the account, not the override
            held = m.account_limit(now)   # before any switch: the refused turn holds, and it is cached
            self.assertEqual(held['source'], 'refused-turns')
            event['at'] = now + 5          # the machine switches account right after
            self.assertIsNone(m.account_limit(now + 10))   # inside the 120 s cache: still must not be reused
            self.assertEqual(len(scans), 2)                # and the transcript scan was not reused either

    def test_unreadable_switch_state_keeps_the_old_behaviour(self):
        m = self.module()
        now = time.time()

        def broken():
            raise ValueError('unreadable')
        for switch in (broken, lambda: None, lambda: {'at': 'soon'}, lambda: {'at': now + 9999}, lambda: {}):
            fake, scans = self.switching_account(now - 600, switch)
            with mock.patch.object(m, '_account_switch', return_value=fake):
                lim = m._limit_from_account(now)
            self.assertEqual(lim['source'], 'refused-turns', switch)   # held as before: never a crash or a new guess
            self.assertEqual(scans[0], now - m.LIMIT_FRESH_429_S)
            for name in ('transcript-limit.json',):
                try:
                    os.unlink(os.path.join(m.STATE_DIR, name))
                except OSError:
                    pass

    def usage_holding_account(self, until, switch):
        """An account whose usage endpoint says it is limited until `until`; counts the usage questions."""
        asked = []

        class Fake:
            EVENT = 'event.json'

            @staticmethod
            def load(_path, default):
                return switch()

            @staticmethod
            def usage():
                asked.append(1)
                return {'five_hour': {'utilization': 100}}

            @staticmethod
            def usage_limit(_data):
                return {'until': until, 'what': 'five_hour'}

            @staticmethod
            def transcript_limit(_since):
                return None
        return Fake, asked

    def test_a_usage_hold_cached_before_a_switch_is_dropped_after_it(self):
        m = self.module()
        now = time.time()
        event = {}
        fake, asked = self.usage_holding_account(now + 3600, lambda: event or None)
        with mock.patch.object(m, '_account_switch', return_value=fake), \
                mock.patch.dict(os.environ, {'CLOUD_TESTS_LIMIT': ''}):
            self.assertEqual(m.account_limit(now)['source'], 'usage')
            event['at'] = now + 5   # the machine switches account: the new one is asked, not the cache
            m.account_limit(now + 10)
        self.assertEqual(len(asked), 2)

    def test_a_hold_computed_after_the_switch_keeps_being_served_from_the_cache(self):
        m = self.module()
        now = time.time()
        fake, asked = self.usage_holding_account(now + 3600, lambda: {'at': now - 300})
        with mock.patch.object(m, '_account_switch', return_value=fake), \
                mock.patch.dict(os.environ, {'CLOUD_TESTS_LIMIT': ''}):
            self.assertEqual(m.account_limit(now)['source'], 'usage')
            self.assertEqual(m.account_limit(now + 10)['source'], 'usage')
        self.assertEqual(len(asked), 1)

    def test_a_failing_switch_check_on_a_cache_hit_keeps_serving_the_cache(self):
        m = self.module()
        now = time.time()
        fake, asked = self.usage_holding_account(now + 3600, lambda: None)
        with mock.patch.dict(os.environ, {'CLOUD_TESTS_LIMIT': ''}):
            for failure in (RuntimeError('boom'), SystemExit(9), ValueError('bad')):
                with self.subTest(failure=repr(failure)):
                    os.path.exists(m.STATE_DIR) and shutil.rmtree(m.STATE_DIR)
                    asked.clear()
                    with mock.patch.object(m, '_account_switch', return_value=fake):
                        self.assertEqual(m.account_limit(now)['source'], 'usage')
                    with mock.patch.object(m, '_account_switch', side_effect=failure):
                        self.assertEqual(m.account_limit(now + 10)['source'], 'usage')   # cache served, no crash
                    self.assertEqual(len(asked), 1)

    def test_a_failing_switch_read_on_a_cache_hit_keeps_serving_the_cache(self):
        m = self.module()
        now = time.time()
        fake, asked = self.usage_holding_account(now + 3600, lambda: None)
        with mock.patch.dict(os.environ, {'CLOUD_TESTS_LIMIT': ''}), \
                mock.patch.object(m, '_account_switch', return_value=fake):
            self.assertEqual(m.account_limit(now)['source'], 'usage')
            with mock.patch.object(m, '_last_switch_at', side_effect=SystemExit(9)):
                self.assertEqual(m.account_limit(now + 10)['source'], 'usage')
        self.assertEqual(len(asked), 1)

    def test_a_legacy_transcript_cache_entry_without_a_switch_is_not_reused_after_a_switch(self):
        m = self.module()
        now = time.time()
        os.makedirs(m.STATE_DIR, exist_ok=True)
        with open(os.path.join(m.STATE_DIR, 'transcript-limit.json'), 'w') as f:   # as written before the switch key
            json.dump({str(m.LIMIT_FRESH_429_S): {'time': now - 10, 'limit': {'until': now + 3600, 'what': 'five_hour'}}}, f)
        fake, scans = self.switching_account(now - 600, lambda: {'at': now - 300})
        with mock.patch.object(m, '_account_switch', return_value=fake):
            self.assertIsNone(m._limit_from_account(now))
        self.assertEqual(scans, [now - 300])

    def test_the_account_switch_module_is_loaded_once_per_process(self):
        fake = os.path.join(self.tmp, 'account-switch')
        with open(fake, 'w') as f:
            f.write('import os\nLOADED = object()\n')
        m = self.module(CLOUD_TESTS_ACCOUNT_SWITCH=fake)
        self.assertIs(m._account_switch(), m._account_switch())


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


FAKE_GH_FAILING = '#!/bin/sh\nprintf "%s\\n" "$*" >> "$FAKE_GH_LOG"\nexit 99\n'   # a `gh` that fails the suite if it is ever run
KIT_PATH = os.path.join(LIB, 'cloud_tests_kit.py')
RID = '20261202-101500-ab12'


def load_kit():
    spec = importlib.util.spec_from_file_location('cloud_tests_kit_for_builds', KIT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BuildBase(Base):
    """A project whose pushed commit carries a recipe with build targets, a local bare `origin`, a fake `claude` that
    accepts a runner, and a fake `gh` that records any call (the build path must never run it)."""

    SUITES = {'android-release': {'command': 'make aab', 'timeout_min': 45},
              'other': {'command': 'make other'},
              'ci': {'command': 'make ci'}}
    BUILDS = {'android-release': {'suite': 'android-release', 'platform': 'android', 'artifacts': ['out/*.aab'],
                                  'note': 'free text for people'},
              'other': {'suite': 'other', 'platform': 'android', 'artifacts': ['out/other.apk'], 'max_mb': 50},
              'ios': {'platform': 'ios', 'note': 'no route yet'}}

    def setUp(self):
        super().setUp()
        if not shutil.which('script'):
            self.skipTest('script(1) is needed by the cloud launch (util-linux)')
        bin_dir = self.mkdir('bin')
        self.gh_log = os.path.join(self.tmp, 'gh-called.log')
        self.claude_log = os.path.join(self.tmp, 'claude-calls.log')
        for path, text in ((os.path.join(bin_dir, 'gh'), FAKE_GH_FAILING), (os.path.join(self.tmp, 'fake-claude'),
                                                                     load_module().FAKE_CLAUDE)):
            with open(path, 'w') as f:
                f.write(text)
            os.chmod(path, 0o755)
        self.env.update(PATH=bin_dir + os.pathsep + self.env.get('PATH', ''), FAKE_GH_LOG=self.gh_log,
                        CLOUD_TESTS_GH=os.path.join(bin_dir, 'gh'), CLOUD_TESTS_CLAUDE=os.path.join(self.tmp, 'fake-claude'), FAKE_CLAUDE_LOG=self.claude_log,
                        CLOUD_TESTS_ALLOW_ANY_REMOTE='1', CLOUD_TESTS_BUILD_POLL_S='0.05',
                        CLOUD_TESTS_PUBLIC_PROBE_URL=os.path.join(self.tmp, 'no-such-public-repo.git'))
        os.environ.update(self.env)
        self.addCleanup(self.assert_gh_never_ran)
        self.origin = os.path.join(self.tmp, 'origin.git')
        subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', self.origin], env=self.env, check=True)
        self.proj = self.repo(remote=self.origin, files={
            'a.txt': 'hi\n', '.claude/cloud-tests.json': json.dumps({'suites': self.SUITES, 'builds': self.BUILDS})})
        self.git('push', '-q', 'origin', 'main', cwd=self.proj)

    def assert_gh_never_ran(self):
        self.assertFalse(os.path.exists(self.gh_log), 'the build path ran `gh`')

    # ---- repository helpers
    def head(self):
        return self.git('rev-parse', 'HEAD', cwd=self.proj)

    def tree(self):
        return self.git('rev-parse', 'HEAD^{tree}', cwd=self.proj)

    def push_recipe(self, recipe, push=True):
        with open(os.path.join(self.proj, '.claude/cloud-tests.json'), 'w') as f:
            json.dump(recipe, f)
        self.git('add', '-A', cwd=self.proj)
        self.git('commit', '-qm', 'recipe', cwd=self.proj)
        if push:
            self.git('push', '-q', 'origin', 'main', cwd=self.proj)

    def new_commit(self, text='x', push=True):
        with open(os.path.join(self.proj, 'a.txt'), 'a') as f:
            f.write(text + '\n')
        self.git('commit', '-qam', 'change ' + text, cwd=self.proj)
        if push:
            self.git('push', '-q', 'origin', 'main', cwd=self.proj)

    def remote_ref(self, ref):
        return self.git('ls-remote', self.origin, ref, cwd=self.tmp)

    def refuse_deletions(self):
        """A bare origin whose pre-receive hook refuses every ref deletion and counts every push."""
        hook = os.path.join(self.origin, 'hooks', 'pre-receive')
        with open(hook, 'w') as f:
            f.write('#!/bin/sh\necho push >> "%s/pushes.log"\nwhile read old new ref; do\n'
                    '  [ "$new" = "0000000000000000000000000000000000000000" ] && { echo "deletion refused" >&2; exit 1; }\n'
                    'done\nexit 0\n' % self.tmp)
        os.chmod(hook, 0o755)

    # ---- command helpers
    def build(self, target, *args, **kw):
        return self.cli('build', target, *args, cwd=self.proj, **kw)

    @staticmethod
    def run_id(stdout):
        first = stdout.splitlines()[0] if stdout else ''
        assert first.startswith('BUILD_RUN '), stdout
        return first.split()[1]

    def claude_calls(self):
        try:
            with open(self.claude_log) as f:
                return [json.loads(line) for line in f if line.strip()]
        except OSError:
            return []

    def requests(self):
        """The CLOUD-TESTS-REQUEST payloads that reached the fake claude, in order."""
        out = []
        for call in self.claude_calls():
            text = call[1] if call[0] == '--cloud' else call[1] if call[0] == '-p' else ''
            line = [l for l in text.splitlines() if l.startswith('CLOUD-TESTS-REQUEST ')]
            if line:
                out.append(json.loads(line[-1].split(' ', 1)[1]))
        return out

    # ---- ledger helpers
    def ledger_path(self):
        return os.path.join(self.state, self.module().Project(self.proj).key + '.json')

    def read_ledger(self):
        with open(self.ledger_path()) as f:
            return json.load(f)

    def put_run(self, rid, **extra):
        path = self.ledger_path()
        os.makedirs(self.state, exist_ok=True)
        data = {'project': 'p', 'repo': 'local/origin', 'runner': None, 'runs': {}, 'results_seen': None}
        if os.path.exists(path):
            with open(path) as f:
                data = json.load(f)
        now = time.time()
        entry = {'run': rid, 'key': 'k-' + rid, 'suite': 'android-release', 'command': 'make aab', 'ref': 'main',
                 'sha': self.head(), 'tree': self.tree(), 'timeout_min': 45, 'created': now - 600,
                 'queued_at': now - 600, 'state': 'done', 'finished': now - 60, 'kind': 'build',
                 'target': 'android-release', 'platform': 'android', 'artifacts': ['out/*.aab'], 'max_mb': 300,
                 'result': {'run': rid, 'tree': self.tree(), 'exit': 0, 'duration_s': 9, 'summary': 'built'}}
        entry.update(extra)
        for k in [k for k, v in entry.items() if v is None]:
            del entry[k]
        data['runs'][rid] = entry
        with open(path, 'w') as f:
            json.dump(data, f)
        return entry

    def publish_result(self, rid, tree, **fields):
        """What the cloud runner does: add runs/<rid>.json to the orphan results branch of origin."""
        work = tempfile.mkdtemp(prefix='results-', dir=self.tmp)
        self.git('clone', '-q', '--no-checkout', self.origin, work, cwd=self.tmp)
        if self.remote_ref('refs/heads/cloud-tests-results'):
            self.git('fetch', '-q', 'origin', 'cloud-tests-results', cwd=work)
            self.git('checkout', '-q', '-B', 'cloud-tests-results', 'FETCH_HEAD', cwd=work)
        else:
            self.git('checkout', '-q', '--orphan', 'cloud-tests-results', cwd=work)
            self.git('rm', '-rqf', '--cached', '--ignore-unmatch', '.', cwd=work)
        os.makedirs(os.path.join(work, 'runs'), exist_ok=True)
        with open(os.path.join(work, 'runs', rid + '.json'), 'w') as f:
            json.dump(dict({'run': rid, 'tree': tree, 'exit': 0, 'duration_s': 5, 'summary': 'ok'}, **fields), f)
        self.git('add', 'runs', cwd=work)
        self.git('commit', '-qm', 'cloud-tests: %s [skip ci]' % rid, cwd=work)
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/cloud-tests-results', cwd=work)

    def make_branch(self, rid, files=None, sha=None, tree=None, target='android-release', tamper=None,
                    globs=('out/*.aab',)):
        """What the kit does in the cloud: pack the files of a checkout and publish them as cloud-artifacts/<rid> on
        origin. `tamper(out_dir)` edits the packed folder before it is published. Returns the result fields."""
        kit = load_kit()
        self.assertTrue(hasattr(kit, 'pack_artifacts') and hasattr(kit, 'publish_artifacts'),
                        'the runner kit does not pack and publish artifacts')
        kit.PART_BYTES = 8
        kit.PUSH_RETRY_S = 0
        cwd = self.mkdir('cloud-checkout-' + rid)
        self.git('clone', '-q', self.origin, cwd, cwd=self.tmp)
        for name, text in (files or {'out/app.aab': 'AABDATA-0123456789'}).items():
            full = os.path.join(cwd, name)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, 'w') as f:
                f.write(text)
        req = {'run': rid, 'sha': sha or self.head(), 'tree': tree or self.tree(), 'target': target,
               'artifacts': list(globs), 'max_mb': 300}
        out = os.path.join(self.tmp, rid + '.artifacts')
        kit.pack_artifacts(req, cwd, out)
        if tamper:
            tamper(out)
        return kit.publish_artifacts(req, out, cwd)


class TestBuilds(BuildBase):
    """`build` and `build-wait`: app builds are cloud suites of the project's runner, with artifacts."""

    def recipe_with(self, **target):
        return {'suites': self.SUITES, 'builds': {'t': dict({'suite': 'android-release', 'platform': 'android',
                                                             'artifacts': ['out/*.aab']}, **target)}}

    # ---- recipe validation
    def test_a_good_section_is_accepted_and_normalised(self):
        m = self.module()
        got = m.validate_builds({'suites': self.SUITES, 'builds': {
            'android-release': {'suite': 'android-release', 'platform': 'android', 'artifacts': ['out/*.aab']}}})
        self.assertEqual(got['android-release'], {'suite': 'android-release', 'platform': 'android',
                                                  'artifacts': ['out/*.aab'], 'timeout_min': 45, 'max_mb': 300,
                                                  'allow_public': False})
        self.assertEqual(m.validate_builds({'suites': {}}), {})

    def test_defaults_and_explicit_values(self):
        m = self.module()
        got = m.validate_builds({'suites': {'s': {'command': 'x'}}, 'builds': {
            'a': {'suite': 's', 'platform': 'android', 'artifacts': ['a'], 'note': 'for people'},
            'b': {'suite': 's', 'platform': 'android', 'artifacts': ['b/*'], 'timeout_min': 90, 'max_mb': 2000,
                  'allow_public': True}}})
        self.assertEqual((got['a']['timeout_min'], got['a']['max_mb'], got['a']['allow_public']), (60, 300, False))
        self.assertNotIn('note', got['a'])
        self.assertEqual((got['b']['timeout_min'], got['b']['max_mb'], got['b']['allow_public']), (90, 2000, True))

    def test_an_ios_placeholder_needs_neither_suite_nor_artifacts(self):
        m = self.module()
        got = m.validate_builds({'builds': {'ios': {'platform': 'ios', 'note': 'no route yet'}}})
        self.assertEqual(got['ios']['platform'], 'ios')

    def test_bad_values_are_refused_naming_the_key(self):
        m = self.module()
        cases = [('x', 'builds'), ({'t': 'x'}, 'builds.t'), ({'t': {}}, 'platform'), ({'t': {'platform': 'android'}}, 'suite'),
                 ({'t': {'suite': 'nope', 'platform': 'android', 'artifacts': ['a']}}, 'suite'),
                 ({'t': {'suite': 's', 'platform': 'android'}}, 'artifacts'),
                 ({'t': {'suite': 's', 'platform': 'android', 'artifacts': []}}, 'artifacts'),
                 ({'t': {'suite': 's', 'platform': 'android', 'artifacts': ['/abs/app.apk']}}, 'artifacts'),
                 ({'t': {'suite': 's', 'platform': 'android', 'artifacts': ['../x']}}, 'artifacts'),
                 ({'t': {'suite': 's', 'platform': 'android', 'artifacts': ['a/../../x']}}, 'artifacts'),
                 ({'t': {'suite': 's', 'platform': 'android', 'artifacts': ['-rf']}}, 'artifacts'),
                 ({'t': {'suite': 's', 'platform': 'android', 'artifacts': ['']}}, 'artifacts'),
                 ({'t': {'suite': 's', 'platform': 'android', 'artifacts': ['a'] * 9}}, 'artifacts'),
                 ({'t': {'suite': 's', 'platform': 'android', 'artifacts': 'a'}}, 'artifacts'),
                 ({'t': {'suite': 's', 'platform': 'android', 'artifacts': ['a'], 'timeout_min': 0}}, 'timeout_min'),
                 ({'t': {'suite': 's', 'platform': 'android', 'artifacts': ['a'], 'timeout_min': 1441}}, 'timeout_min'),
                 ({'t': {'suite': 's', 'platform': 'android', 'artifacts': ['a'], 'max_mb': '9'}}, 'max_mb'),
                 ({'t': {'suite': 's', 'platform': 'android', 'artifacts': ['a'], 'max_mb': 2001}}, 'max_mb'),
                 ({'t': {'suite': 's', 'platform': 'android', 'artifacts': ['a'], 'allow_public': 'yes'}}, 'allow_public'),
                 ({'t': {'suite': 's', 'platform': 'web', 'artifacts': ['a']}}, 'platform'),
                 ({'t': {'suite': 's', 'artifacts': ['a']}}, 'platform'),
                 ({'t': {'suite': 's', 'platform': 'android', 'artifacts': ['a'], 'bogus': 1}}, 'bogus'),
                 ({'t': {'suite': 's', 'platform': 'android', 'artifacts': ['a'], 'note': ['x']}}, 'note'),
                 ({'bad name': {'suite': 's', 'platform': 'android', 'artifacts': ['a']}}, 'bad name'),
                 ({'i': {'platform': 'ios', 'workflow': 'ios.yml', 'suite': 's'}}, 'suite'),
                 ({'i': {'platform': 'ios', 'workflow': 'ios.yml', 'artifacts': ['a']}}, 'artifacts'),
                 ({'i': {'platform': 'ios', 'workflow': 'ios.yml', 'max_mb': 5}}, 'max_mb'),
                 ({'i': {'platform': 'ios', 'workflow': 'ios.yml', 'allow_public': True}}, 'allow_public'),
                 ({'i': {'platform': 'ios', 'workflow': 'ios.sh'}}, 'workflow'),
                 ({'i': {'platform': 'ios', 'workflow': 'dir/ios.yml'}}, 'workflow'),
                 ({'i': {'platform': 'ios', 'workflow': 'ios.yml', 'inputs': []}}, 'inputs'),
                 ({'i': {'platform': 'ios', 'workflow': 'ios.yml', 'inputs': {'k': [1]}}}, 'inputs.k'),
                 ({'i': {'platform': 'ios', 'workflow': 'ios.yml', 'ref': ''}}, 'ref'),
                 ({'i': {'platform': 'ios', 'workflow': 'ios.yml', 'artifact': ''}}, 'artifact'),
                 ({'i': {'platform': 'ios', 'workflow': 'ios.yml', 'timeout_min': 0}}, 'timeout_min')]
        for builds, text in cases:
            with self.subTest(builds=builds):
                with self.assertRaises(ValueError) as caught:
                    m.validate_builds({'suites': {'s': {'command': 'x'}}, 'builds': builds})
                self.assertIn(text, str(caught.exception))

    def test_a_legacy_key_is_refused_with_what_to_write_instead(self):
        m = self.module()
        for key in ('workflow', 'inputs', 'ref', 'artifact'):
            for extra in ({'suite': 's', 'platform': 'android', 'artifacts': ['a']}, {}):
                with self.subTest(key=key, extra=extra):
                    with self.assertRaises(ValueError) as caught:
                        m.validate_builds({'suites': {'s': {'command': 'x'}}, 'builds': {
                            'app': dict(extra, **{key: 'x'})}})
                    text = str(caught.exception)
                    self.assertIn('GitHub Actions is not used', text)
                    self.assertIn('suite', text)
                    self.assertIn('app', text)

    def test_the_ios_keys_are_accepted_and_normalised(self):
        m = self.module()
        got = m.validate_builds({'builds': {
            'ios': {'platform': 'ios', 'workflow': 'ios.yml', 'inputs': {'configuration': 'release', 'e2e': True},
                    'ref': 'release', 'artifact': 'app-ipa', 'timeout_min': 45, 'note': 'by hand'},
            'ios-plain': {'platform': 'ios', 'workflow': 'ios.yaml'}, 'ios-none': {'platform': 'ios', 'note': 'x'}}})
        self.assertEqual(got['ios'], {'platform': 'ios', 'workflow': 'ios.yml', 'ref': 'release',
                                      'inputs': {'configuration': 'release', 'e2e': 'true'}, 'artifact': 'app-ipa',
                                      'timeout_min': 45})
        self.assertEqual(got['ios-plain'], {'platform': 'ios', 'workflow': 'ios.yaml', 'ref': None, 'inputs': {},
                                            'artifact': None, 'timeout_min': 60})
        self.assertIsNone(got['ios-none']['workflow'])

    # ---- the recipe is read at the pushed commit, the commands refuse a bad one
    def test_an_invalid_target_stops_the_command_with_exit_2_before_anything_starts(self):
        self.push_recipe({'suites': self.SUITES, 'builds': {'t': {'suite': 'missing', 'platform': 'android',
                                                                    'artifacts': ['a']}}})
        r = self.build('t')
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn('BUILD_RECIPE_INVALID', r.stdout)
        self.assertIn('t', r.stdout)
        self.assertIn('suite', r.stdout)
        self.assertEqual(self.claude_calls(), [])
        self.assertFalse(os.path.exists(self.state) and os.listdir(self.state), 'a ledger was written')

    def test_a_legacy_workflow_target_fails_loudly(self):
        self.push_recipe({'builds': {'app': {'workflow': 'app.yml', 'artifact': 'app-apk'}}})
        r = self.build('app')
        self.assertEqual(r.returncode, 2, r.stdout)
        for text in ('BUILD_RECIPE_INVALID', 'GitHub Actions is not used', 'suite'):
            self.assertIn(text, r.stdout)
        self.assertEqual(self.claude_calls(), [])

    def test_the_recipe_is_read_at_the_pushed_commit_not_in_the_working_tree(self):
        with open(os.path.join(self.proj, '.claude/cloud-tests.json'), 'w') as f:
            f.write('{broken')
        r = self.build('android-release')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.splitlines()[1].startswith('SENT '), r.stdout)

    def test_a_project_without_builds_says_to_park_and_tell_the_supervisor(self):
        self.push_recipe({'suites': self.SUITES})
        r = self.build('android-release')
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertTrue(r.stdout.startswith('LOCAL'), r.stdout)
        self.assertIn('park', r.stdout.lower())
        self.assertIn('supervisor', r.stdout)
        self.assertEqual(self.claude_calls(), [])

    def test_an_unknown_target_lists_the_declared_ones(self):
        r = self.build('nope')
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn('android-release', r.stdout)
        self.assertIn('other', r.stdout)
        self.assertEqual(self.claude_calls(), [])

    def test_an_unpushed_commit_is_refused_and_the_ledger_is_unchanged(self):
        self.new_commit('local only', push=False)
        r = self.build('android-release')
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn('NOT_PUSHED', r.stdout)
        self.assertFalse(os.path.exists(self.state) and os.listdir(self.state))
        self.assertEqual(self.claude_calls(), [])

    # ---- build
    def test_a_build_is_sent_to_an_idle_runner(self):
        r = self.build('android-release')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        lines = r.stdout.splitlines()
        rid = self.run_id(r.stdout)
        self.assertRegex(lines[0], r'^BUILD_RUN \d{8}-\d{6}-[0-9a-f]{4}$')
        self.assertTrue(lines[1].startswith('SENT ' + rid), lines[1])
        self.assertIn('build-wait ' + rid, lines[2])
        self.assertIn('build-fetch ' + rid, lines[2])
        req = self.requests()[0]
        self.assertEqual({k: req[k] for k in ('run', 'sha', 'tree', 'suite', 'command', 'timeout_min', 'target',
                                              'artifacts', 'max_mb')},
                         {'run': rid, 'sha': self.head(), 'tree': self.tree(), 'suite': 'android-release',
                          'command': 'make aab', 'timeout_min': 45, 'target': 'android-release',
                          'artifacts': ['out/*.aab'], 'max_mb': 300})
        entry = self.read_ledger()['runs'][rid]
        self.assertEqual((entry['kind'], entry['state'], entry['target'], entry['platform'], entry['max_mb']),
                         ('build', 'sent', 'android-release', 'android', 300))
        self.assertEqual(entry['artifacts'], ['out/*.aab'])

    def test_a_busy_runner_queues_the_build(self):
        first = self.build('android-release')
        self.assertEqual(first.returncode, 0, first.stdout)
        second = self.build('other')
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        rid = self.run_id(second.stdout)
        self.assertIn('QUEUED %s position=1' % rid, second.stdout)
        self.assertEqual(self.read_ledger()['runs'][rid]['state'], 'queued')
        self.assertEqual(len(self.requests()), 1)

    def test_the_suite_s_own_preflight_runs_and_the_recipe_s_does_not(self):
        marker = os.path.join(self.tmp, 'top-preflight-ran')
        recipe = {'suites': self.SUITES, 'preflight': 'touch %s' % marker, 'builds': self.BUILDS}
        self.push_recipe(recipe)
        r = self.build('android-release')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(marker), 'the recipe-level preflight ran for a build')
        suites = dict(self.SUITES, **{'android-release': dict(self.SUITES['android-release'], preflight='exit 1')})
        self.push_recipe({'suites': suites, 'builds': self.BUILDS})
        r = self.build('android-release')
        self.assertEqual(r.returncode, 6, r.stdout + r.stderr)
        self.assertIn('PREFLIGHT_FAILED', r.stdout)
        self.assertEqual(len(self.requests()), 1, 'a failed preflight queued a run')

    def test_a_failed_launch_is_exit_5_and_records_nothing(self):
        r = self.build('android-release', env={'FAKE_CLAUDE_MODE': 'launch-fail'})
        self.assertEqual(r.returncode, 5, r.stdout)
        self.assertIn('LAUNCH_FAILED', r.stdout)

    # ---- deduplication
    def finish(self, rid, **branch_args):
        """The cloud finishes build `rid`: artifacts on the branch, the result on the results branch, ledger settled."""
        entry = self.read_ledger()['runs'][rid]
        fields = self.make_branch(rid, sha=entry['sha'], tree=entry['tree'], **branch_args)
        self.publish_result(rid, entry['tree'], **fields)
        r = self.cli('build-wait', rid, '--timeout-min', '1', cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return fields

    def test_a_build_in_flight_is_waited_for(self):
        rid = self.run_id(self.build('android-release').stdout)
        again = self.build('android-release')
        self.assertEqual(again.returncode, 0, again.stdout)
        self.assertEqual(self.run_id(again.stdout), rid)
        self.assertTrue(again.stdout.splitlines()[1].startswith('WAIT'), again.stdout)
        self.assertEqual(len(self.requests()), 1)

    def test_a_finished_build_is_reused_while_its_branch_exists(self):
        rid = self.run_id(self.build('android-release').stdout)
        self.finish(rid)
        again = self.build('android-release')
        self.assertEqual(again.returncode, 0, again.stdout)
        self.assertEqual(self.run_id(again.stdout), rid)
        self.assertTrue(again.stdout.splitlines()[1].startswith('REUSE ' + rid), again.stdout)

    def test_a_finished_build_whose_branch_was_fetched_and_deleted_is_reused_from_its_files(self):
        rid = self.run_id(self.build('android-release').stdout)
        self.finish(rid)
        fetched = self.cli('build-fetch', rid, cwd=self.proj)
        self.assertEqual(fetched.returncode, 0, fetched.stdout + fetched.stderr)
        self.assertEqual(self.remote_ref('refs/heads/cloud-artifacts/' + rid), '')
        again = self.build('android-release')
        self.assertTrue(again.stdout.splitlines()[1].startswith('REUSE ' + rid), again.stdout)
        second = self.cli('build-fetch', rid, cwd=self.proj)
        self.assertEqual(second.returncode, 0, second.stdout)

    def test_a_finished_build_with_branch_and_files_both_gone_is_not_reused(self):
        rid = self.run_id(self.build('android-release').stdout)
        self.finish(rid)
        self.assertEqual(self.cli('build-fetch', rid, cwd=self.proj).returncode, 0)
        shutil.rmtree(os.path.join(self.proj, '.claude', 'context', 'cloud-builds', rid))
        again = self.build('android-release')
        self.assertEqual(again.returncode, 0, again.stdout)
        self.assertNotEqual(self.run_id(again.stdout), rid)
        self.assertNotIn('REUSE', again.stdout)
        self.assertRegex(again.stdout.splitlines()[1], r'^(SENT|QUEUED) ')

    def test_a_delivery_that_failed_with_exit_96_is_never_reused(self):
        rid = self.run_id(self.build('android-release').stdout)
        entry = self.read_ledger()['runs'][rid]
        self.publish_result(rid, entry['tree'], exit=96, artifacts_error='push rejected')
        again = self.build('android-release')
        self.assertNotEqual(self.run_id(again.stdout), rid, again.stdout)
        self.assertNotIn('REUSE', again.stdout)

    def test_a_red_build_is_not_reused(self):
        rid = self.run_id(self.build('android-release').stdout)
        entry = self.read_ledger()['runs'][rid]
        self.publish_result(rid, entry['tree'], exit=1, summary='compile error')
        again = self.build('android-release')
        self.assertNotEqual(self.run_id(again.stdout), rid, again.stdout)

    def test_a_test_run_does_not_satisfy_a_build(self):
        sent = self.cli('request', '--suite', 'android-release', cwd=self.proj)
        plain = sent.stdout.split()[1]
        self.assertTrue(sent.stdout.startswith('SENT'), sent.stdout)
        self.publish_result(plain, self.tree())
        self.assertEqual(self.cli('poll', cwd=self.proj).returncode, 0)
        r = self.build('android-release')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotEqual(self.run_id(r.stdout), plain)
        self.assertRegex(r.stdout.splitlines()[1], r'^(SENT|QUEUED) ')
        self.assertEqual(self.read_ledger()['runs'][self.run_id(r.stdout)]['kind'], 'build')

    def test_a_build_does_not_supersede_a_queued_test_run_but_supersedes_an_older_build(self):
        self.assertEqual(self.build('ci_missing').returncode, 3)   # not a target: nothing recorded
        self.assertTrue(self.cli('request', '--suite', 'ci', cwd=self.proj).stdout.startswith('SENT'))
        queued = self.cli('request', '--suite', 'android-release', cwd=self.proj)
        plain = queued.stdout.split()[1]
        self.assertTrue(queued.stdout.startswith('QUEUED'), queued.stdout)
        self.new_commit('two')
        first = self.run_id(self.build('android-release').stdout)
        self.assertEqual(self.read_ledger()['runs'][plain]['state'], 'queued')
        self.new_commit('three')
        second = self.run_id(self.build('android-release').stdout)
        runs = self.read_ledger()['runs']
        self.assertEqual(runs[first]['state'], 'superseded')
        self.assertEqual(runs[first]['superseded_by'], second)
        self.assertEqual(runs[plain]['state'], 'queued')

    def test_two_targets_over_one_suite_stay_separate(self):
        suites = dict(self.SUITES)
        builds = {'a': {'suite': 'android-release', 'platform': 'android', 'artifacts': ['out/a.aab']},
                  'b': {'suite': 'android-release', 'platform': 'android', 'artifacts': ['out/b.aab']}}
        self.push_recipe({'suites': suites, 'builds': builds})
        first = self.run_id(self.build('a').stdout)
        second = self.build('b')
        self.assertNotEqual(self.run_id(second.stdout), first)
        self.assertTrue(second.stdout.splitlines()[1].startswith('QUEUED'), second.stdout)

    # ---- build-wait
    def wait(self, rid, *args):
        return self.cli('build-wait', rid, *args, cwd=self.proj)

    def test_wait_refuses_something_that_is_not_a_ledger_run_id(self):
        for bad in ('run-7', '20261202-101500', '20261202-101500-zzzz', 'not-a-run', '12-34'):
            with self.subTest(bad=bad):
                r = self.wait(bad)
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertIn('BUILD_USAGE', r.stdout)

    def test_wait_on_a_delivered_build(self):
        self.put_run(RID, result={'run': RID, 'tree': self.tree(), 'exit': 0, 'summary': 'built',
                                  'artifact_branch': 'cloud-artifacts/' + RID,
                                  'artifacts': [{'name': 'a.aab', 'bytes': 1, 'sha256': 'x'},
                                                {'name': 'b.apk', 'bytes': 2, 'sha256': 'y'}]})
        r = self.wait(RID)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('BUILD_DONE %s 2 file(s)' % RID, r.stdout)

    def test_wait_on_a_red_build(self):
        self.put_run(RID, result={'run': RID, 'tree': self.tree(), 'exit': 1, 'summary': 'compile error in app'})
        r = self.wait(RID)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('BUILD_FAILED %s exit=1' % RID, r.stdout)
        self.assertIn('compile error in app', r.stdout)

    def test_wait_on_a_build_that_ran_but_did_not_deliver(self):
        self.put_run(RID, result={'run': RID, 'tree': self.tree(), 'exit': 96, 'artifacts_error': 'push rejected'})
        r = self.wait(RID)
        self.assertEqual(r.returncode, 8, r.stdout)
        self.assertIn('BUILD_NO_ARTIFACT %s' % RID, r.stdout)
        self.assertIn('push rejected', r.stdout)

    def test_wait_on_a_done_run_without_the_branch_field(self):
        self.put_run(RID, result={'run': RID, 'tree': self.tree(), 'exit': 0, 'summary': 'ok'})
        r = self.wait(RID)
        self.assertEqual(r.returncode, 8, r.stdout)
        self.assertIn('BUILD_NO_ARTIFACT', r.stdout)

    def test_wait_on_expired_and_mismatched_runs(self):
        for state in ('expired', 'mismatch'):
            with self.subTest(state=state):
                self.put_run(RID, state=state, expired_reason='deadline')
                r = self.wait(RID)
                self.assertEqual(r.returncode, 5, r.stdout)
                self.assertIn('BUILD_EXPIRED %s' % RID, r.stdout)

    def test_wait_on_an_unknown_run_is_exit_3(self):
        self.put_run('20261202-000000-0000')
        r = self.wait(RID)
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn(RID, r.stdout)

    def test_wait_times_out_with_75(self):
        now = time.time()
        self.put_run(RID, state='sent', session='session_X', dispatched=now, deadline=now + 3600, result=None)
        r = self.wait(RID, '--timeout-min', '0')
        self.assertEqual(r.returncode, 75, r.stdout)
        self.assertIn('BUILD_TIMEOUT', r.stdout)

    def test_wait_follows_a_superseded_run_to_its_successor(self):
        newer = '20261202-111500-cd34'
        self.put_run(RID, state='superseded', superseded_by=newer, result=None)
        self.put_run(newer, result={'run': newer, 'tree': self.tree(), 'exit': 0, 'artifact_branch': 'cloud-artifacts/' + newer,
                                    'artifacts': [{'name': 'a.aab', 'bytes': 1, 'sha256': 'x'}]})
        r = self.wait(RID)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('BUILD_DONE %s 1 file(s)' % newer, r.stdout)

    # ---- iOS
    def test_an_ios_target_without_a_workflow_has_no_route_and_nothing_starts(self):
        r = self.build('ios')
        self.assertEqual(r.returncode, 7, r.stdout)
        self.assertTrue(r.stdout.startswith('BUILD_NO_ROUTE ios'), r.stdout)
        self.assertEqual(self.claude_calls(), [])
        self.assertFalse(os.path.exists(self.state) and os.listdir(self.state), 'a ledger was written')

    def test_an_unpushed_commit_is_refused_before_an_ios_target_is_looked_at(self):
        self.new_commit('local only', push=False)
        r = self.build('ios')
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn('NOT_PUSHED', r.stdout)

    def test_the_route_of_each_platform_is_one_function(self):
        with open(SCRIPT, encoding='utf-8') as f:
            source = f.read()
        self.assertEqual(source.count('DECISION-PENDING'), 0)
        m = self.module()
        self.assertEqual(m.build_route('android'), 'cloud-session')
        self.assertEqual(m.build_route('ios'), 'actions')

    # ---- public repositories
    def test_a_public_repository_needs_the_opt_in(self):
        env = {'CLOUD_TESTS_PUBLIC_PROBE_URL': self.origin}
        r = self.build('android-release', env=env)
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn('BUILD_PUBLIC_REPO', r.stdout)
        self.assertIn('allow_public', r.stdout)
        self.assertEqual(self.claude_calls(), [])
        self.assertFalse(os.path.exists(self.state) and os.listdir(self.state))

    def test_the_opt_in_lets_a_public_repository_build(self):
        builds = {'t': {'suite': 'android-release', 'platform': 'android', 'artifacts': ['out/*.aab'],
                        'allow_public': True}}
        self.push_recipe({'suites': self.SUITES, 'builds': builds})
        r = self.build('t', env={'CLOUD_TESTS_PUBLIC_PROBE_URL': self.origin})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout.splitlines()[1], r'^(SENT|QUEUED) ')

    def test_a_private_repository_is_not_asked_for_the_opt_in(self):
        r = self.build('android-release')   # the probe URL points to a path that does not exist
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_the_probe_is_anonymous(self):
        m = self.module()
        env = m.anonymous_git_env()
        self.assertEqual(env['GIT_CONFIG_GLOBAL'], os.devnull)
        self.assertEqual(env['GIT_CONFIG_SYSTEM'], os.devnull)
        self.assertEqual(env['GIT_TERMINAL_PROMPT'], '0')
        self.assertNotIn('SSH_ASKPASS', env)
        self.assertNotIn('GIT_ASKPASS', {k for k, v in env.items() if v and v != 'true'})

    # ---- excluded projects and fallback mode
    def test_an_excluded_project_is_not_built_in_the_cloud(self):
        self.write_config({'excluded_paths': [self.proj]})
        r = self.build('android-release')
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn('LOCAL', r.stdout)
        self.assertIn('excluded', r.stdout)
        self.assertEqual(self.claude_calls(), [])

    def test_fallback_mode_is_local_for_a_build_too(self):
        script = os.path.join(self.home, '.claude', 'scripts', 'fallback-mode')
        os.makedirs(os.path.dirname(script), exist_ok=True)
        with open(script, 'w') as f:
            f.write('# test double\n')
        state_dir = os.path.join(self.home, '.claude', 'state', 'fallback-mode')
        os.makedirs(state_dir, exist_ok=True)
        with open(os.path.join(state_dir, 'state.json'), 'w') as f:
            json.dump({'mode': 'fallback', 'written_at': time.time(), 'episode': 1}, f)
        r = self.build('android-release')
        self.assertEqual((r.returncode, r.stdout.strip()), (3, 'LOCAL fallback mode'))
        self.assertEqual(self.claude_calls(), [])

    # ---- the whole route never calls gh, and the old helpers are gone
    def test_the_whole_route_runs_without_gh_or_actions(self):
        rid = self.run_id(self.build('android-release').stdout)
        self.finish(rid)
        fetched = self.cli('build-fetch', rid, cwd=self.proj)
        self.assertEqual(fetched.returncode, 0, fetched.stdout + fetched.stderr)
        self.assertIn('BUILD_FETCHED', fetched.stdout)
        # (assert_gh_never_ran runs as a cleanup of every test of this class)

    def test_the_github_cli_is_confined_to_the_ios_section(self):
        with open(SCRIPT, encoding='utf-8') as f:
            lines = f.read().splitlines()
        begin = [i for i, l in enumerate(lines) if l.startswith('# ----') and l.endswith('iOS route: GitHub Actions')]
        end = [i for i, l in enumerate(lines) if l.startswith('# ----') and l.endswith('end of the iOS route')]
        self.assertEqual((len(begin), len(end)), (1, 1), 'the iOS section needs exactly one banner and one closing banner')
        self.assertLess(begin[0], end[0])
        for number, line in enumerate(lines):
            if begin[0] <= number <= end[0]:
                continue
            for text in ('gh(', 'gh_bin', 'CLOUD_TESTS_GH', 'workflow_dispatch', 'gh run', 'gh workflow'):
                self.assertNotIn(text, line, 'line %d is outside the iOS section' % (number + 1))

    # ---- brief version 4 (the artifact fields; version 5 publishes redacted results)
    def test_the_brief_names_the_artifact_fields(self):
        m = self.module()
        self.assertGreaterEqual(m.BRIEF_VERSION, 4)
        brief = m.brief_for(m.Project(self.proj))
        head = brief.rsplit(m.KIT_BEGIN, 1)[0]
        for text in ('artifact_branch', 'artifacts_commit', 'artifacts_error', 'cloud-artifacts/'):
            self.assertIn(text, head)
        self.assertIn(m.RESULTS_BRANCH, head)
        for text in ('workflow', 'github actions'):
            self.assertNotIn(text, brief.lower())
        brief.encode('ascii')

    def test_the_request_line_carries_the_build_fields_only_for_a_build(self):
        m = self.module()
        base = {'run': 'r1', 'sha': 's', 'tree': 't', 'suite': 'ci', 'command': 'c', 'timeout_min': 5}
        self.assertNotIn('artifacts', json.loads(m.request_line(base).split(' ', 1)[1]))
        line = json.loads(m.request_line(dict(base, kind='build', target='x', artifacts=['a'], max_mb=7)).split(' ', 1)[1])
        self.assertEqual((line['target'], line['artifacts'], line['max_mb']), ('x', ['a'], 7))

    def test_exit_96_is_retryable(self):
        self.assertIn(96, self.module().RETRYABLE_EXITS)

    def test_a_runner_of_brief_version_3_is_replaced(self):
        m = self.module()
        now = time.time()
        m.launch_runner = lambda proj, line: ('session_NEW', None)
        m.rename_session = lambda session, title: None
        m.send_followup = mock.Mock(return_value=(True, ''))
        data = {'runs': {'r1': {'run': 'r1', 'state': 'queued', 'sha': 'a' * 40, 'tree': 'b' * 40, 'suite': 'android-release',
                                'command': 'make aab', 'timeout_min': 45, 'created': now, 'kind': 'build',
                                'target': 'android-release', 'artifacts': ['out/*.aab'], 'max_mb': 300}},
                'runner': {'session': 'session_OLD', 'created': now, 'runs': 1, 'brief_version': 3,
                           'kit_sha': m.kit_sha()}}
        proj = mock.Mock()
        proj.name = 'demo'
        self.assertEqual(m.dispatch(proj, data, now), 'r1')
        m.send_followup.assert_not_called()
        self.assertEqual(data['runner']['session'], 'session_NEW')
        self.assertEqual(data['runner']['brief_version'], m.BRIEF_VERSION)
        self.assertEqual([x['session'] for x in data['retired']], ['session_OLD'])


MANUAL_WORKFLOW = (
    'name: iOS\n'
    'on:\n'
    '  workflow_dispatch:\n'
    '    inputs:\n'
    '      configuration:\n'
    '        description: Build configuration\n'
    '        type: choice\n'
    '        options:\n'
    '          - debug\n'
    '          - release\n'
    'jobs:\n'
    '  build:\n'
    '    runs-on: macos-latest\n'
    '    steps:\n'
    '      - run: echo build\n')


def workflow_with(on_text):
    return 'name: iOS\n' + on_text + 'jobs:\n  build:\n    runs-on: macos-latest\n    steps:\n      - run: echo build\n'


MANUAL_SHAPES = {
    'a scalar': 'on: workflow_dispatch\n',
    'a scalar with a trailing comment': 'on: workflow_dispatch  # manual only\n',
    'a flow list': 'on: [workflow_dispatch]\n',
    'a flow map': 'on: {workflow_dispatch: {}}\n',
    'a block list': 'on:\n  - workflow_dispatch\n',
    'a quoted key': '"on":\n  workflow_dispatch:\n',
    'a single quoted key': "'on':\n  workflow_dispatch:\n",
    'nested inputs': MANUAL_WORKFLOW.split('jobs:')[0].split('iOS\n')[1],
    'comments and blank lines': 'on:\n  # only by hand\n\n  workflow_dispatch:   # the one trigger\n\n    inputs:\n      # nested\n      x:\n        type: string\n',
    'a tab-free deep block': 'on:\n    workflow_dispatch:\n        inputs:\n            a:\n                options: [one, two]\n',
}
NOT_MANUAL_SHAPES = {
    'push': 'on: push\n',
    'push and manual in a list': 'on: [push, workflow_dispatch]\n',
    'manual and a pull request in a block': 'on:\n  workflow_dispatch:\n  pull_request:\n    branches: [main]\n',
    'a schedule': "on:\n  schedule:\n    - cron: '0 0 * * *'\n",
    'a reusable workflow': 'on: workflow_call\n',
    'manual and a release': 'on:\n  workflow_dispatch:\n  release:\n    types: [published]\n',
    'a flow map with push': 'on: {push: {branches: [main]}, workflow_dispatch: {}}\n',
    'a block list with a pull request': 'on:\n  - workflow_dispatch\n  - pull_request\n',
    'no on key': 'permissions: read-all\n',
    'an empty on': 'on:\n',
    'only a comment under on': 'on:\n  # nothing\n',
}


class TestIosBuilds(Base):
    """The iOS route: the project's manual GitHub Actions workflow, dispatched with `gh` (the only use of Actions)."""

    RECIPE = {'suites': {}, 'builds': {
        'ios': {'platform': 'ios', 'workflow': 'ios.yml', 'inputs': {'configuration': 'release', 'e2e': True},
                'artifact': 'app-ipa', 'timeout_min': 45},
        'ios-release': {'platform': 'ios', 'workflow': 'ios.yml', 'ref': 'release'},
        'ios-missing': {'platform': 'ios', 'workflow': 'missing.yml'},
        'ios-reserved': {'platform': 'ios', 'note': 'no route yet'}}}

    def setUp(self):
        super().setUp()
        self.gh_dir = self.mkdir('fake-gh-state')
        gh = os.path.join(self.tmp, 'gh')
        with open(gh, 'w') as f:
            f.write(FAKE_GH)
        os.chmod(gh, 0o755)
        self.claude_log = os.path.join(self.tmp, 'claude-calls.log')
        claude = os.path.join(self.tmp, 'logging-claude')
        with open(claude, 'w') as f:
            f.write('#!/bin/sh\necho "$*" >> "%s"\nexit 1\n' % self.claude_log)
        os.chmod(claude, 0o755)
        self.env.update(CLOUD_TESTS_GH=gh, FAKE_GH_DIR=self.gh_dir, CLOUD_TESTS_BUILD_POLL_S='0.05',
                        CLOUD_TESTS_BUILD_FIND_S='1', CLOUD_TESTS_CLAUDE=claude)
        os.environ.update(self.env)
        self.origin = os.path.join(self.tmp, 'origin.git')
        subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', self.origin], env=self.env, check=True)
        self.proj = self.repo(files={'a.txt': 'hi\n', '.claude/cloud-tests.json': json.dumps(self.RECIPE),
                                     '.github/workflows/ios.yml': MANUAL_WORKFLOW})
        self.git('remote', 'add', 'origin', self.origin, cwd=self.proj)
        self.git('push', '-q', 'origin', 'main', cwd=self.proj)

    # ---- helpers
    def gh_write(self, name, text):
        with open(os.path.join(self.gh_dir, name), 'w') as f:
            f.write(text)

    def gh_calls(self):
        try:
            with open(os.path.join(self.gh_dir, 'calls.log')) as f:
                return [json.loads(line) for line in f if line.strip()]
        except OSError:
            return []

    def claude_calls(self):
        return os.path.exists(self.claude_log)

    def listing(self, *rows):
        self.gh_write('list.json', json.dumps([{'databaseId': i, 'createdAt': at, 'event': ev} for i, at, ev in rows]))

    def commit_file(self, rel, text, push=True):
        full = os.path.join(self.proj, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'w') as f:
            f.write(text)
        self.git('add', '-A', cwd=self.proj)
        self.git('commit', '-qm', 'edit ' + rel, cwd=self.proj)
        if push:
            self.git('push', '-q', 'origin', 'main', cwd=self.proj)

    def assert_no_android_state(self):
        self.assertFalse([n for n in os.listdir(self.state) if n.endswith('.json') or n.endswith('.lock')]
                         if os.path.isdir(self.state) else [], 'the ledger or a lock was written')
        self.assertFalse(self.claude_calls(), 'claude was called')

    # ---- the launcher that checks the commit first
    def launcher(self, line, code=0, on=True):
        folder = os.path.join(self.tmp, 'launcher-home', '.claude', 'scripts')
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, 'actions-launch')
        with open(path, 'w') as f:
            f.write(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{self.tmp}/launcher.log"\necho "{line}"\nexit {code}\n')
        os.chmod(path, 0o755)
        shutil.copy2(path, os.path.join(folder, 'github-actions-preflight'))
        with open(os.path.join(self.config, 'actions-launch.json'), 'w') as f:
            json.dump({'enabled': on}, f)
        env = dict(self.env, HOME=os.path.join(self.tmp, 'launcher-home'))
        return lambda *args: self.cli('build', 'ios', *args, cwd=self.proj, env=env)

    def test_an_ios_build_is_checked_by_the_launcher_first(self):
        self.listing((70, '__NOW__', 'workflow_dispatch'))
        r = self.launcher('READY ios.yml')('--launch-args', "--check 'make lint'")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(os.path.join(self.tmp, 'launcher.log')) as f:
            asked = f.read().splitlines()
        self.assertEqual(asked[:2], ['--check', 'make lint'])
        for word in ('--dry-run', 'ios.yml', 'main', 'configuration=release'):
            self.assertIn(word, asked)

    def test_an_ios_build_asks_nobody_while_the_launch_control_is_off(self):
        self.listing((70, '__NOW__', 'workflow_dispatch'))
        r = self.launcher('NO SE LANZA', 1, on=False)()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_an_ios_build_the_launcher_does_not_clear_is_not_started(self):
        for line, code in (('NO SE LANZA', 1), ('usage: actions-launch', 0)):
            with self.subTest(line=line):
                r = self.launcher(line, code)()
                self.assertEqual(r.returncode, 6, r.stdout + r.stderr)
                self.assertIn('BUILD_NOT_CHECKED', r.stdout)
                self.assertEqual([c for c in self.gh_calls() if c[:2] == ['workflow', 'run']], [])
        self.assertEqual(self.launcher('READY')('--launch-args', 'doctor').returncode, 2)

    # ---- the manual-only reading of a workflow
    def test_the_triggers_of_every_manual_shape_are_workflow_dispatch_alone(self):
        m = self.module()
        for name, on_text in MANUAL_SHAPES.items():
            with self.subTest(shape=name):
                self.assertEqual(m.workflow_triggers(workflow_with(on_text)), {'workflow_dispatch'})

    def test_every_other_shape_is_not_manual(self):
        m = self.module()
        for name, on_text in NOT_MANUAL_SHAPES.items():
            with self.subTest(shape=name):
                self.assertNotEqual(m.workflow_triggers(workflow_with(on_text)), {'workflow_dispatch'})

    def test_children_of_a_trigger_are_not_triggers(self):
        m = self.module()
        text = workflow_with('on:\n  workflow_dispatch:\n    inputs:\n      push:\n        type: boolean\n'
                             '      schedule:\n        type: string\n')
        self.assertEqual(m.workflow_triggers(text), {'workflow_dispatch'})

    def test_a_manual_workflow_of_each_shape_is_dispatched(self):
        for name, on_text in MANUAL_SHAPES.items():
            with self.subTest(shape=name):
                self.commit_file('.github/workflows/ios.yml', workflow_with(on_text))
                self.listing((70, '__NOW__', 'workflow_dispatch'))
                self.gh_write('dispatched', '')
                os.remove(os.path.join(self.gh_dir, 'dispatched'))
                r = self.cli('build', 'ios', cwd=self.proj)
                self.assertEqual(r.returncode, 0, name + r.stdout + r.stderr)
                self.assertEqual(r.stdout.splitlines()[0], 'BUILD_RUN 70')

    def test_every_other_trigger_is_refused_before_gh_is_called(self):
        for name, on_text in NOT_MANUAL_SHAPES.items():
            with self.subTest(shape=name):
                self.commit_file('.github/workflows/ios.yml', workflow_with(on_text))
                r = self.cli('build', 'ios', cwd=self.proj)
                self.assertEqual(r.returncode, 2, name + r.stdout)
                self.assertIn('BUILD_WORKFLOW_NOT_MANUAL', r.stdout)
                self.assertIn('ios.yml', r.stdout)
                self.assertIn('workflow_dispatch', r.stdout)
                self.assertIn('only when a version is being published', r.stdout)
                self.assertEqual(self.gh_calls(), [])

    def test_the_offending_trigger_is_named(self):
        self.commit_file('.github/workflows/ios.yml', workflow_with(NOT_MANUAL_SHAPES['push and manual in a list']))
        r = self.cli('build', 'ios', cwd=self.proj)
        self.assertIn('push', r.stdout)

    def test_a_missing_workflow_file_is_the_same_refusal(self):
        r = self.cli('build', 'ios-missing', cwd=self.proj)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn('BUILD_WORKFLOW_NOT_MANUAL', r.stdout)
        self.assertIn('missing.yml', r.stdout)
        self.assertEqual(self.gh_calls(), [])

    def test_the_workflow_is_read_at_the_pushed_commit_not_in_the_working_tree(self):
        with open(os.path.join(self.proj, '.github/workflows/ios.yml'), 'w') as f:
            f.write(workflow_with('on: push\n'))
        self.listing((71, '__NOW__', 'workflow_dispatch'))
        r = self.cli('build', 'ios', cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.git('checkout', '-q', '.github/workflows/ios.yml', cwd=self.proj)
        self.commit_file('.github/workflows/ios.yml', workflow_with('on: push\n'))
        with open(os.path.join(self.proj, '.github/workflows/ios.yml'), 'w') as f:
            f.write(MANUAL_WORKFLOW)
        r = self.cli('build', 'ios', cwd=self.proj)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn('BUILD_WORKFLOW_NOT_MANUAL', r.stdout)

    # ---- build
    def test_build_dispatches_the_workflow_and_prints_the_new_run(self):
        self.listing((900, '__OLD__', 'workflow_dispatch'), (901, '__NOW__', 'push'), (902, '__NOW__', 'workflow_dispatch'))
        r = self.cli('build', 'ios', cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[0], 'BUILD_RUN 902')
        calls = self.gh_calls()
        self.assertEqual(calls[0], ['workflow', 'run', 'ios.yml', '--ref', 'main', '-f', 'configuration=release',
                                    '-f', 'e2e=true'])
        self.assertEqual(calls[1][:6], ['run', 'list', '--workflow', 'ios.yml', '--branch', 'main'])
        self.assertIn('databaseId,createdAt,event', calls[1])
        self.assertIn('build-wait 902', r.stdout)
        self.assertIn('by hand', r.stdout)
        self.assertIn('only when a version is being published', r.stdout)
        self.assertEqual(len([c for c in calls if c[:2] == ['workflow', 'run']]), 1)

    def test_nothing_of_the_android_route_is_touched(self):
        self.listing((1, '__NOW__', 'workflow_dispatch'))
        self.assertEqual(self.cli('build', 'ios', cwd=self.proj).returncode, 0)
        self.assert_no_android_state()
        self.assertHomeEmpty()

    def test_build_ref_option_and_recipe_ref(self):
        self.git('checkout', '-q', '-b', 'release', cwd=self.proj)
        self.git('push', '-q', 'origin', 'release', cwd=self.proj)
        self.listing((7, '__NOW__', 'workflow_dispatch'))
        r = self.cli('build', 'ios-release', cwd=self.proj)
        self.assertEqual(r.stdout.splitlines()[0], 'BUILD_RUN 7', r.stdout)
        self.assertEqual(self.gh_calls()[0], ['workflow', 'run', 'ios.yml', '--ref', 'release'])
        r = self.cli('build', 'ios-release', '--ref', 'main', cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.gh_calls()[2], ['workflow', 'run', 'ios.yml', '--ref', 'main'])

    def test_an_old_run_is_not_taken_for_the_new_one_and_none_means_not_found(self):
        self.listing((900, '__OLD__', 'workflow_dispatch'), (901, '__NOW__', 'schedule'))
        r = self.cli('build', 'ios', cwd=self.proj)
        self.assertEqual(r.returncode, 5, r.stdout)
        self.assertIn('BUILD_RUN_NOT_FOUND', r.stdout)

    def test_a_failed_dispatch_is_reported_with_gh_s_reason(self):
        self.gh_write('dispatch_rc', '1')
        r = self.cli('build', 'ios', cwd=self.proj)
        self.assertEqual(r.returncode, 5)
        self.assertIn('BUILD_DISPATCH_FAILED', r.stdout)
        self.assertIn('workflow_dispatch', r.stdout)
        self.assertEqual(len(self.gh_calls()), 1)   # no run lookup after a failed dispatch

    def test_unknown_target_and_unpushed_commit(self):
        r = self.cli('build', 'nope', cwd=self.proj)
        self.assertEqual(r.returncode, 3)
        self.assertIn('ios', r.stdout)
        self.commit_file('b.txt', 'x', push=False)
        r = self.cli('build', 'ios', cwd=self.proj)
        self.assertEqual(r.returncode, 4)
        self.assertIn('NOT_PUSHED', r.stdout)
        self.assertEqual(self.gh_calls(), [])

    def test_a_target_without_a_workflow_has_no_route(self):
        r = self.cli('build', 'ios-reserved', cwd=self.proj)
        self.assertEqual(r.returncode, 7, r.stdout)
        self.assertTrue(r.stdout.startswith('BUILD_NO_ROUTE ios'), r.stdout)
        self.assertEqual(self.gh_calls(), [])
        self.assert_no_android_state()

    def test_an_excluded_project_is_not_built_in_the_cloud(self):
        self.write_config({'excluded_paths': [self.proj]})
        r = self.cli('build', 'ios', cwd=self.proj)
        self.assertEqual(r.returncode, 3)
        self.assertIn('excluded project', r.stdout)
        self.assertEqual(self.gh_calls(), [])

    def test_fallback_mode_is_local_for_ios_too(self):
        script = os.path.join(self.home, '.claude', 'scripts', 'fallback-mode')
        os.makedirs(os.path.dirname(script), exist_ok=True)
        with open(script, 'w') as f:
            f.write('# test double\n')
        state_dir = os.path.join(self.home, '.claude', 'state', 'fallback-mode')
        os.makedirs(state_dir, exist_ok=True)
        with open(os.path.join(state_dir, 'state.json'), 'w') as f:
            json.dump({'mode': 'fallback', 'written_at': time.time(), 'episode': 1}, f)
        r = self.cli('build', 'ios', cwd=self.proj)
        self.assertEqual((r.returncode, r.stdout.strip()), (3, 'LOCAL fallback mode'))
        self.assertEqual(self.gh_calls(), [])

    def test_an_invalid_recipe_stops_the_command_with_exit_2(self):
        self.commit_file('.claude/cloud-tests.json', json.dumps({'builds': {'ios': {'platform': 'ios', 'workflow': ''}}}))
        r = self.cli('build', 'ios', cwd=self.proj)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn('BUILD_RECIPE_INVALID', r.stdout)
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
        self.assert_no_android_state()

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
        self.assertEqual(self.gh_calls(), [])

    # ---- build-fetch
    def test_fetch_downloads_the_named_artifact_and_prints_sha256(self):
        import hashlib
        self.gh_write('files.json', json.dumps({'app.ipa': 'IPADATA', 'sub/mapping.txt': 'map'}))
        r = self.cli('build-fetch', '902', '--target', 'ios', cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        dest = os.path.join(self.proj, '.claude', 'context', 'cloud-builds', '902')
        self.assertEqual(self.gh_calls()[0], ['run', 'download', '902', '-n', 'app-ipa', '-D', dest])
        digest = hashlib.sha256(b'IPADATA').hexdigest()
        self.assertIn(f'{digest}  7  {os.path.join(dest, "app.ipa")}', r.stdout)
        self.assertIn(hashlib.sha256(b'map').hexdigest(), r.stdout)
        self.assertIn('BUILD_FETCHED 902 2 file(s)', r.stdout)

    def test_fetch_dir_option_and_all_artifacts_when_none_is_named(self):
        self.gh_write('files.json', json.dumps({'a.ipa': 'x'}))
        out = os.path.join(self.tmp, 'out')
        r = self.cli('build-fetch', '5', '--target', 'ios-release', '--dir', out, cwd=self.proj)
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
        self.assertEqual(self.cli('build', 'ios', cwd=self.proj).returncode, 0)
        self.gh_write('files.json', json.dumps({'a.ipa': 'x'}))
        r = self.cli('build-fetch', '31', cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(['run', 'download', '31', '-n', 'app-ipa'], [c[:5] for c in self.gh_calls()])
        r = self.cli('build-fetch', '99', cwd=self.proj)
        self.assertEqual(r.returncode, 2)

    def test_fetch_of_a_ledger_run_id_with_a_target_is_refused(self):
        r = self.cli('build-fetch', RID, '--target', 'ios', cwd=self.proj)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn('BUILD_USAGE', r.stdout)
        self.assertEqual(self.gh_calls(), [])



class TestBuildFetch(BuildBase):
    """`build-fetch`: the artifact branch of a run comes back, verified, and only then is it deleted."""

    def deliver(self, **kw):
        """A done build run with its artifact branch on origin; returns (result fields, destination folder)."""
        tamper = kw.pop('tamper', None)
        fields = self.make_branch(RID, tamper=tamper, **kw)
        self.put_run(RID, result=dict({'run': RID, 'tree': self.tree(), 'exit': 0, 'duration_s': 9, 'summary': 'built'},
                                      **fields))
        return fields, os.path.join(self.proj, '.claude', 'context', 'cloud-builds', RID)

    def fetch(self, *args):
        return self.cli('build-fetch', RID, *args, cwd=self.proj)

    @staticmethod
    def sha(text):
        return hashlib.sha256(text.encode()).hexdigest()

    @staticmethod
    def edit_manifest(**changes):
        def tamper(out):
            path = os.path.join(out, 'manifest.json')
            with open(path) as f:
                manifest = json.load(f)
            manifest.update(changes)
            with open(path, 'w') as f:
                json.dump(manifest, f)
        return tamper

    def assert_nothing_written(self, dest):
        self.assertFalse(os.path.exists(os.path.join(dest, 'app.aab')), 'a file reached the destination')
        parent = os.path.dirname(dest)
        self.assertEqual([n for n in os.listdir(parent)] if os.path.isdir(parent) else [], [],
                         'something was left next to the destination')
        self.assertEqual(os.listdir(self.env['TMPDIR']), [], 'a scratch directory was left behind')

    def test_a_good_artifact_is_fetched_joined_and_verified(self):
        _fields, dest = self.deliver()
        refs = self.git('for-each-ref', cwd=self.proj)
        head = self.head()
        r = self.fetch()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        digest = self.sha('AABDATA-0123456789')
        with open(os.path.join(dest, 'app.aab')) as f:
            self.assertEqual(f.read(), 'AABDATA-0123456789')
        self.assertIn('%s  18  %s' % (digest, os.path.join(dest, 'app.aab')), r.stdout)
        self.assertIn('BUILD_FETCHED %s 1 file(s) in %s' % (RID, dest), r.stdout)
        self.assertIn('not signed', r.stdout)
        self.assertEqual((self.git('for-each-ref', cwd=self.proj), self.head()), (refs, head))
        self.git('diff', '--quiet', cwd=self.proj)
        self.assertEqual(os.listdir(self.env['TMPDIR']), [], 'a scratch directory was left behind')
        record = self.read_ledger()['runs'][RID]['fetch']
        self.assertEqual(record['dir'], dest)
        self.assertEqual(record['files'][0]['sha256'], digest)

    def test_the_branch_is_deleted_after_the_fetch(self):
        self.deliver()
        self.assertTrue(self.remote_ref('refs/heads/cloud-artifacts/' + RID))
        r = self.fetch()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.remote_ref('refs/heads/cloud-artifacts/' + RID), '')
        self.assertIn('deleted', r.stdout)

    def test_keep_branch_keeps_it(self):
        self.deliver()
        r = self.fetch('--keep-branch')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue(self.remote_ref('refs/heads/cloud-artifacts/' + RID))

    def test_dir_option_chooses_the_destination(self):
        self.deliver()
        out = os.path.join(self.tmp, 'elsewhere')
        r = self.fetch('--dir', out)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue(os.path.exists(os.path.join(out, 'app.aab')))

    def test_a_manifest_of_another_commit_tree_or_run_is_refused(self):
        for field in ('commit', 'tree', 'run'):
            with self.subTest(field=field):
                value = '20200101-000000-ffff' if field == 'run' else 'f' * 40
                _fields, dest = self.deliver(tamper=self.edit_manifest(**{field: value}))
                r = self.fetch()
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn('BUILD_VERIFY_FAILED', r.stdout)
                self.assertIn(field, r.stdout)
                self.assert_nothing_written(dest)
                self.assertTrue(self.remote_ref('refs/heads/cloud-artifacts/' + RID), 'the evidence was deleted')
                self.git('push', '-q', self.origin, '--delete', 'cloud-artifacts/' + RID, cwd=self.proj)
                shutil.rmtree(os.path.join(self.tmp, 'cloud-checkout-' + RID))
                shutil.rmtree(os.path.join(self.tmp, RID + '.artifacts'))

    def test_a_corrupted_part_is_refused_naming_the_file_and_its_hash(self):
        def tamper(out):
            path = os.path.join(out, 'app.aab.part.01')
            with open(path, 'rb') as f:
                data = bytearray(f.read())
            data[0] ^= 0xFF
            with open(path, 'wb') as f:
                f.write(bytes(data))
        _fields, dest = self.deliver(tamper=tamper)
        r = self.fetch()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('BUILD_VERIFY_FAILED', r.stdout)
        self.assertIn('app.aab', r.stdout)
        self.assertIn(self.sha('AABDATA-0123456789'), r.stdout)
        self.assert_nothing_written(dest)
        self.assertTrue(self.remote_ref('refs/heads/cloud-artifacts/' + RID))

    def test_a_branch_that_is_not_the_recorded_commit_is_refused(self):
        fields, dest = self.deliver()
        self.put_run(RID, result=dict({'run': RID, 'tree': self.tree(), 'exit': 0}, **dict(fields, artifacts_commit='e' * 40)))
        r = self.fetch()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('BUILD_VERIFY_FAILED', r.stdout)
        self.assert_nothing_written(dest)

    def test_a_result_that_disagrees_with_the_manifest_is_refused(self):
        fields, dest = self.deliver()
        wrong = [dict(fields['artifacts'][0], sha256='0' * 64)]
        self.put_run(RID, result=dict({'run': RID, 'tree': self.tree(), 'exit': 0}, **dict(fields, artifacts=wrong)))
        r = self.fetch()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('BUILD_VERIFY_FAILED', r.stdout)
        self.assert_nothing_written(dest)

    def test_a_run_that_is_not_finished_or_has_no_branch(self):
        self.put_run(RID, state='queued', result=None)
        r = self.fetch()
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn('BUILD_NOT_READY', r.stdout)
        self.put_run(RID, result={'run': RID, 'tree': self.tree(), 'exit': 0})
        r = self.fetch()
        self.assertEqual(r.returncode, 8, r.stdout)
        self.assertIn('BUILD_NO_ARTIFACT', r.stdout)

    def test_an_unknown_run_and_a_bad_id(self):
        self.assertEqual(self.cli('build-fetch', 'not-a-run', cwd=self.proj).returncode, 2)
        r = self.fetch()
        self.assertEqual(r.returncode, 3, r.stdout)

    def test_fetching_twice_is_safe(self):
        _fields, dest = self.deliver()
        first = self.fetch()
        self.assertEqual(first.returncode, 0, first.stdout)
        second = self.fetch()
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertIn('already local', second.stdout)
        self.assertIn('%s  18  %s' % (self.sha('AABDATA-0123456789'), os.path.join(dest, 'app.aab')), second.stdout)

    def test_nothing_left_to_fetch_says_to_request_a_new_build(self):
        _fields, dest = self.deliver()
        self.assertEqual(self.fetch().returncode, 0)
        shutil.rmtree(dest)
        r = self.fetch()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('BUILD_BRANCH_GONE', r.stdout)
        self.assertIn('new build', r.stdout)

    def test_a_foreign_branch_with_the_same_prefix_is_never_touched(self):
        self.deliver()
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/cloud-artifacts/other-6f1a', cwd=self.proj)
        self.assertEqual(self.fetch().returncode, 0)
        self.assertTrue(self.remote_ref('refs/heads/cloud-artifacts/other-6f1a'))

    def test_a_failed_deletion_does_not_fail_the_fetch(self):
        _fields, dest = self.deliver()
        self.refuse_deletions()
        r = self.fetch()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('WARN', r.stdout)
        self.assertTrue(os.path.exists(os.path.join(dest, 'app.aab')))
        self.assertTrue(self.remote_ref('refs/heads/cloud-artifacts/' + RID))

    def test_several_files_and_parts_come_back_whole(self):
        files = {'out/app.aab': 'A' * 20, 'out/mapping.aab': 'B' * 9}
        fields, dest = self.deliver(files=files)
        r = self.fetch()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('BUILD_FETCHED %s 2 file(s)' % RID, r.stdout)
        for name, text in (('app.aab', 'A' * 20), ('mapping.aab', 'B' * 9)):
            with open(os.path.join(dest, name)) as f:
                self.assertEqual(f.read(), text)


class TestBuildPrune(BuildBase):
    """Unfetched artifact branches are pruned by the next `build` after three days, and `status` shows them."""

    def stale(self, rid, age_s, **extra):
        fields = self.make_branch(rid)
        self.put_run(rid, finished=time.time() - age_s, key='old-' + rid,
                     result=dict({'run': rid, 'tree': self.tree(), 'exit': 0}, **fields), **extra)

    def test_a_stale_branch_is_pruned_by_the_next_build(self):
        self.stale(RID, 4 * 86400)
        r = self.build('android-release')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.remote_ref('refs/heads/cloud-artifacts/' + RID), '')
        self.assertEqual(r.stdout.count('PRUNED cloud-artifacts/%s' % RID), 1, r.stdout)
        self.assertTrue(r.stdout.startswith('BUILD_RUN'))

    def test_a_recent_branch_is_kept(self):
        self.stale(RID, 86400)
        r = self.build('android-release')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue(self.remote_ref('refs/heads/cloud-artifacts/' + RID))
        self.assertNotIn('PRUNED', r.stdout)

    def test_a_fetched_run_is_not_pruned_again(self):
        self.stale(RID, 4 * 86400, fetch={'dir': '/x', 'files': [], 'at': time.time()})
        self.build('android-release')
        self.assertTrue(self.remote_ref('refs/heads/cloud-artifacts/' + RID))

    def test_a_foreign_branch_with_the_same_prefix_is_left_alone(self):
        self.stale(RID, 4 * 86400)
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/cloud-artifacts/other-6f1a', cwd=self.proj)
        self.build('android-release')
        self.assertTrue(self.remote_ref('refs/heads/cloud-artifacts/other-6f1a'))

    def test_a_failure_to_prune_never_stops_the_build(self):
        self.stale(RID, 4 * 86400)
        self.refuse_deletions()
        r = self.build('android-release')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout.splitlines()[0], r'^BUILD_RUN ')
        self.assertTrue(self.remote_ref('refs/heads/cloud-artifacts/' + RID))

    def test_status_lists_each_unfetched_branch_with_its_age(self):
        self.stale(RID, 5 * 3600)
        r = self.cli('status', cwd=self.proj)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        line = [l for l in r.stdout.splitlines() if 'cloud-artifacts/' + RID in l]
        self.assertEqual(len(line), 1, r.stdout)
        self.assertIn(RID, line[0])
        self.assertIn('age_h=5', line[0])
        self.assertIn('unfetched', line[0])


if __name__ == '__main__':
    unittest.main()
