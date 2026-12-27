"""Tests for global/scripts/actions-launch: what must hold before a GitHub Actions run is started.

The launcher runs as a subprocess on a real git repository with an `origin`, in a throwaway HOME whose `gh`, preflight,
heavy-job and cloud-tests are fakes that keep what they were asked. Nothing here reaches GitHub.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from scripts.toolkit.paths import REPO_ROOT

SCRIPT = str(REPO_ROOT / 'global/scripts/actions-launch')
SKILL = 'expert-ci-cd-github-actions'
WORKFLOW = 'on:\n  workflow_dispatch:\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - run: bash tools/build.sh\n'

FAKE_GH = '''#!/usr/bin/env python3
import json, os, sys
home, args = os.environ['HOME'], sys.argv[1:]
with open(home + '/gh.log', 'a') as log:
    log.write(json.dumps(args) + '\\n')
def read(name, default=''):
    try:
        return open(f'{home}/{name}').read()
    except OSError:
        return default
if os.path.exists(home + '/gh.down'):
    sys.exit('error connecting to api.github.com')
if args[:2] == ['run', 'list']:
    print(read('runs.json', '[]'))
elif args[:2] == ['run', 'view']:
    if '--json' in args:
        print(read(f'jobs-{args[2]}.json', '{"jobs": []}'))
    else:
        text = read(f'log-{args[2]}.txt', None) if '--log-failed' in args else read(f'view-{args[2]}.txt', 'summary')
        if text is None:
            sys.exit('log not found')
        print(text)
elif args[:2] == ['workflow', 'run']:
    rows = json.loads(read('runs.json', '[]'))
    rows.insert(0, {'databaseId': 900, 'status': 'queued', 'conclusion': '', 'headSha': read('sha').strip(),
                    'createdAt': '2026-01-01T00:00:00Z', 'url': 'https://example.invalid/900', 'event': 'workflow_dispatch'})
    open(home + '/runs.json', 'w').write(json.dumps(rows))
else:
    sys.exit('unexpected gh call')
'''
FAKE_PREFLIGHT = '''#!/usr/bin/env python3
import json, os, sys
home, args = os.environ['HOME'], sys.argv[1:]
open(home + '/preflight.log', 'a').write(json.dumps(args) + '\\n')
try:
    data = json.load(open(home + '/preflight.json'))
except OSError:
    data = {'exit_code': 0, 'results': []}
print(json.dumps(data))
sys.exit(data['exit_code'])
'''
FAKE_HEAVY = '''#!/usr/bin/env python3
import json, os, subprocess, sys
home, args = os.environ['HOME'], sys.argv[1:]
open(home + '/heavy.log', 'a').write(json.dumps(args) + '\\n')
if os.path.exists(home + '/heavy.exit'):
    sys.exit(int(open(home + '/heavy.exit').read()))
sys.exit(subprocess.run(args[args.index('--') + 1:]).returncode)
'''
FAKE_CLOUD = '''#!/usr/bin/env python3
import os, sys
home, args = os.environ['HOME'], sys.argv[1:]
if 'check' in args:
    sys.exit(3 if os.path.exists(home + '/cloud.local') else 0)
try:
    print(open(f'{home}/cloud-{args[args.index("result") + 1]}.json').read())
except OSError:
    sys.exit(3)
'''


class Base(unittest.TestCase):
    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp(prefix='actions-launch-'))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.write('.gitconfig', '[user]\nname = T\nemail = t@example.invalid\n[init]\ndefaultBranch = main\n')
        for path, text in (('bin/gh', FAKE_GH), ('.claude/scripts/github-actions-preflight', FAKE_PREFLIGHT),
                           ('.claude/scripts/heavy-job', FAKE_HEAVY), ('.claude/scripts/cloud-tests', FAKE_CLOUD)):
            os.chmod(self.write(path, text), 0o755)
        self.repo = os.path.join(self.home, 'repo')
        self.git('init', '-q', '--bare', os.path.join(self.home, 'origin.git'), cwd=self.home)
        self.git('init', '-q', self.repo, cwd=self.home)
        self.git('remote', 'add', 'origin', os.path.join(self.home, 'origin.git'))
        self.commit({'.github/workflows/app.yml': WORKFLOW, 'tools/build.sh': 'echo build\n', 'verify.sh': 'test -f a.txt\n',
                     'a.txt': '1\n'})

    # ---------------------------------------------------------------------------------------------------- helpers
    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith(('CLAUDE', 'GIT_', 'ACTIONS_LAUNCH'))}
        env.update(HOME=self.home, PATH=f'{self.home}/bin:{os.environ["PATH"]}', **extra)
        return env

    def git(self, *args, cwd=None):
        return subprocess.run(['git', *args], cwd=cwd or self.repo, env=self.env(), check=True, capture_output=True,
                              text=True).stdout.strip()

    def write(self, name, text):
        path = os.path.join(self.home, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as handle:
            handle.write(text)
        return path

    def commit(self, files, push=True):
        for name, text in files.items():
            self.write(f'repo/{name}', text)
        self.git('add', '-A')
        self.git('commit', '-q', '--allow-empty', '-m', 'change')
        if push:
            self.git('push', '-q', 'origin', 'HEAD:main')
        self.sha = self.git('rev-parse', 'HEAD')
        self.write('sha', self.sha)
        return self.sha

    def declare(self, **data):
        self.commit({'.claude/toolkit-override/actions-launch.json': json.dumps(data)})

    def runs(self, *rows, ended='2025-01-01T00:00:00Z'):
        """Finished runs, newest first: (conclusion, commit) or (conclusion, commit, status)."""
        self.write('runs.json', json.dumps([
            {'databaseId': 100 - i, 'conclusion': row[0], 'headSha': row[1], 'status': (row[2:] or ('completed',))[0],
             'createdAt': '2025-01-01T00:00:00Z', 'updatedAt': ended, 'url': f'https://example.invalid/{100 - i}', 'event': 'workflow_dispatch'}
            for i, row in enumerate(rows)]))

    def launch(self, *args, env=None, base=('--workflow', 'app.yml', '--ref', 'main', '--mode', 'test')):
        return subprocess.run([sys.executable, SCRIPT, '--repo', self.repo, *base, *args], env=self.env(**(env or {})),
                              cwd=self.home, capture_output=True, text=True, timeout=60)

    def calls(self, name):
        try:
            with open(os.path.join(self.home, name)) as handle:
                return [json.loads(line) for line in handle]
        except OSError:
            return []

    def dispatches(self):
        return [c for c in self.calls('gh.log') if c[:2] == ['workflow', 'run']]

    def launched(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(self.dispatches()), 1)
        self.assertIn('RUN 900', result.stdout)

    def ready(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(result.stdout.strip().splitlines()[-1].startswith('READY app.yml'), result.stdout)

    def refused(self, result, *texts):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(self.dispatches(), [])
        for text in texts:
            self.assertIn(text, result.stderr)


class LaunchTest(Base):
    def test_everything_in_order_launches_once(self):
        result = self.launch('--check', 'bash verify.sh', '-f', 'mode=full', '-f', 'note=a b')
        self.launched(result)
        call = self.dispatches()[0]
        self.assertEqual(call[2], 'app.yml')
        self.assertEqual(call[call.index('--ref') + 1], 'main')
        self.assertEqual([call[i + 1] for i, a in enumerate(call) if a == '-f'], ['mode=full', 'note=a b'])

    def test_a_dry_run_checks_everything_and_launches_nothing(self):
        self.ready(self.launch('--check', 'bash verify.sh', '--dry-run'))
        self.assertEqual(self.dispatches(), [])

    def test_refusals_and_launches_are_logged(self):
        self.launch()
        self.launch('--check', 'bash verify.sh')
        with open(os.path.join(self.home, '.claude/state/actions-launch/launches.log')) as handle:
            lines = handle.read().splitlines()
        self.assertEqual(['REFUSED' in lines[0], 'LAUNCHED' in lines[1]], [True, True])
        shown = subprocess.run([sys.executable, SCRIPT, 'log'], env=self.env(), capture_output=True, text=True)
        self.assertIn('LAUNCHED', shown.stdout)

    def test_an_unknown_workflow_is_named(self):
        base = ('--workflow', 'none.yml', '--ref', 'main', '--mode', 'test')
        self.refused(self.launch('--check', 'bash verify.sh', base=base), 'none.yml', 'app.yml')


class CommitTest(Base):
    def test_the_commit_checked_is_the_one_github_will_run(self):
        self.commit({'a.txt': '2\n'}, push=False)
        self.refused(self.launch('--check', 'bash verify.sh'), 'main')

    def test_unsaved_and_new_files_stop_it(self):
        self.write('repo/a.txt', 'changed\n')
        self.refused(self.launch('--check', 'bash verify.sh'), 'a.txt')
        self.git('checkout', 'a.txt')
        self.write('repo/new.txt', 'x\n')
        self.refused(self.launch('--check', 'bash verify.sh'), 'new.txt')

    def test_a_ref_that_is_not_published_is_refused(self):
        self.refused(self.launch('--check', 'bash verify.sh', base=('--workflow', 'app.yml', '--ref', 'nope', '--mode', 'test')), 'nope')

    def test_a_check_that_changes_tracked_files_does_not_count(self):
        self.refused(self.launch('--check', 'bash verify.sh && echo 2 > a.txt'), 'a.txt')

    def test_a_branch_that_moves_during_the_check_is_refused(self):
        self.refused(self.launch('--check', 'bash verify.sh && git commit -q --allow-empty -m x && git push -q origin HEAD:main '
                                            '&& git reset -q --hard HEAD~1'), 'main')


class SkillTest(Base):
    def test_a_session_that_never_loaded_the_skill_is_refused(self):
        self.write(f'.claude/skills/{SKILL}/SKILL.md', 'x')
        env = {'CLAUDE_CODE_SESSION_ID': 's1'}
        self.refused(self.launch('--check', 'bash verify.sh', env=env), SKILL)
        self.write('.claude/projects/p/s1.jsonl', '\n'.join(json.dumps(r) for r in (
            {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': 't', 'name': 'Skill', 'input': {'skill': SKILL}}]}},
            {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 't', 'content': 'ok'}]}})))
        self.launched(self.launch('--check', 'bash verify.sh', env=env))


class PreflightTest(Base):
    def test_it_gets_the_exact_commit_inputs_and_reasons(self):
        self.launch('--check', 'bash verify.sh', '-f', 'a=1 2', '--accept', 'secrets=seen in the last green run')
        call = self.calls('preflight.log')[0]
        self.assertEqual(call[call.index('--ref') + 1], self.sha)
        self.assertEqual(json.loads(call[call.index('--inputs') + 1]), {'a': '1 2'})
        self.assertEqual(call[call.index('--accept') + 1], 'secrets=seen in the last green run')
        self.assertIn('--online', call)

    def test_a_failure_or_something_unchecked_is_shown_and_refused(self):
        for code, status in ((1, 'FAIL'), (3, 'NOT_CHECKED')):
            with self.subTest(code=code):
                self.write('preflight.json', json.dumps({'exit_code': code, 'results': [
                    {'status': status, 'check': 'secrets', 'message': 'KEY_X is missing'},
                    {'status': 'PASS', 'check': 'x', 'message': 'fine'}]}))
                result = self.launch('--check', 'bash verify.sh')
                self.refused(result, status, 'KEY_X is missing')
                self.assertNotIn('fine', result.stderr)

    def test_without_the_tool_nothing_is_launched(self):
        os.unlink(os.path.join(self.home, '.claude/scripts/github-actions-preflight'))
        self.refused(self.launch('--check', 'bash verify.sh'), 'preflight')


class CheckTest(Base):
    def test_nothing_declared_and_no_check_is_refused(self):
        self.refused(self.launch(), '--check')

    def test_a_failing_check_is_refused_with_its_exit(self):
        self.refused(self.launch('--check', 'bash verify.sh && exit 7'), '7')
        self.refused(self.launch('--check', 'false; bash verify.sh'))
        self.refused(self.launch('--check', 'bash verify.sh | grep -q never | cat'))

    def test_a_check_that_proves_nothing_is_refused(self):
        for check in ('true', 'echo ok', 'cd tools && ls', 'git status', 'bash verify.sh || true', 'bash verify.sh &',
                      'gh run view 5', 'bash -c "exit 0"', ':', 'heavy-job run --detach --kind tests --label x -- pytest'):
            with self.subTest(check=check):
                self.refused(self.launch('--check', check))

    def test_a_check_cannot_be_a_launch(self):
        self.refused(self.launch('--check', 'bash verify.sh && gh workflow run app.yml'), 'gh workflow run')

    def test_a_passed_check_is_reused_for_the_same_commit_only(self):
        count = os.path.join(self.home, 'count')
        check = f'bash verify.sh && echo x >> {count}'

        def times():
            self.ready(self.launch('--check', check, '--dry-run'))
            with open(count) as handle:
                return handle.read().count('x')
        self.assertEqual([times(), times()], [1, 1])
        self.commit({'a.txt': '3\n'})
        self.assertEqual(times(), 2)

    def test_a_heavy_check_goes_through_the_queue(self):
        self.launch('--check', 'npm ci')
        call = self.calls('heavy.log')[0]
        self.assertEqual(call[0], 'run')
        self.assertIn('--kind', call)
        self.assertIn('npm ci', call[-1])

    def test_a_refusal_of_the_queue_is_explained(self):
        for code, text in ((76, '--cloud-run'), (77, 'cloud-tests build'), (79, 'cloud-tests')):
            with self.subTest(code=code):
                self.write('heavy.exit', str(code))
                self.refused(self.launch('--check', 'npm ci'), text)

    def test_the_declared_command_is_the_check(self):
        self.declare(checks={'app.yml': {'command': 'bash verify.sh && echo declared > ../ran'}})
        self.refused(self.launch('--check', 'bash verify.sh'), 'bash verify.sh && echo declared')
        self.launched(self.launch())
        self.assertTrue(os.path.exists(os.path.join(self.home, 'ran')))

    def test_a_malformed_declaration_is_refused(self):
        for entry in ({}, {'command': 5}, {'command': 'x', 'cloud_suite': 'y'}, 'bash verify.sh'):
            with self.subTest(entry=entry):
                self.declare(checks={'app.yml': entry})
                self.refused(self.launch('--check', 'bash verify.sh'), 'checks')


class CloudTest(Base):
    RECIPE = {'suites': {'full': {'command': 'make test'}, 'lint': {'command': 'make lint'}, 'affected': {'command': 'make some'}},
              'affected': {'full_suite': 'full'}}

    def cloud(self, **data):
        entry = {'run': 'r1', 'suite': 'full', 'command': 'make test', 'state': 'done', 'sha': self.sha, 'tree': 'x',
                 'result': {'exit': 0}}
        entry.update(data)
        self.write('cloud-r1.json', json.dumps(entry))

    def test_a_passed_run_of_the_same_commit_or_content_is_the_check(self):
        self.cloud()
        self.ready(self.launch('--cloud-run', 'r1', '--dry-run'))
        self.cloud(sha='0' * 40, tree=self.git('rev-parse', 'HEAD^{tree}'))
        self.launched(self.launch('--cloud-run', 'r1'))
        self.assertEqual(self.calls('heavy.log'), [])

    def test_any_other_run_is_not(self):
        for change in ({'sha': '0' * 40}, {'state': 'sent'}, {'result': {'exit': 1}}, {'result': None},
                       {'state': 'local'}, {'result': {'exit': 0, 'source': 'local'}}):
            with self.subTest(change=change):
                self.cloud(**change)
                self.refused(self.launch('--cloud-run', 'r1'), 'r1')
        self.refused(self.launch('--cloud-run', 'r2'), 'r2')

    def test_a_declared_suite_asks_for_that_suite(self):
        self.commit({'.claude/cloud-tests.json': json.dumps(self.RECIPE)})
        self.declare(checks={'app.yml': {'cloud_suite': 'full'}})
        self.refused(self.launch('--check', 'bash verify.sh'), 'cloud-tests request --suite full')
        self.cloud(suite='lint', command='make lint')
        self.refused(self.launch('--cloud-run', 'r1'), 'full')
        self.cloud(suite='affected', command='make some')
        self.launched(self.launch('--cloud-run', 'r1'))

    def test_a_declared_command_is_not_replaced_by_another_suite(self):
        self.declare(checks={'app.yml': {'command': 'make test'}})
        self.cloud(suite='lint', command='make lint')
        self.refused(self.launch('--cloud-run', 'r1'), 'make test')
        self.cloud()
        self.launched(self.launch('--cloud-run', 'r1'))

    def test_a_suite_declared_for_the_cloud_is_not_run_here(self):
        self.commit({'.claude/cloud-tests.json': json.dumps(self.RECIPE), 'Makefile': 'lint:\n\ttrue\n'})
        self.refused(self.launch('--check', 'make lint'), 'cloud-tests request --suite lint')
        self.write('cloud.local', '')
        self.launched(self.launch('--check', 'make lint'))


class RunnerOnlyTest(Base):
    WHY = 'signs with keys that only exist in the runner of that service'

    def approve(self):
        cli = str(REPO_ROOT / 'global/scripts/project-override')
        subprocess.run([sys.executable, cli, 'approve', '--project', self.repo, '--entry', 'app.yml', '--note', 'test'],
                       env=self.env(), check=True, capture_output=True)

    def test_an_approved_entry_launches_with_no_command(self):
        self.declare(runner_only=[{'workflow': 'app.yml', 'why': self.WHY}])
        self.refused(self.launch(), 'project-override')
        self.approve()
        self.launched(self.launch())

    def test_its_scripts_are_still_checked(self):
        self.commit({'tools/build.sh': 'bash tools/inner.sh\n', 'tools/inner.sh': 'if true; then\n'})
        self.declare(runner_only=[{'workflow': 'app.yml', 'why': self.WHY}])
        self.approve()
        self.refused(self.launch(), 'tools/inner.sh')

    def test_a_python_script_is_checked_too(self):
        self.commit({'tools/build.sh': 'python3 tools/x.py\n', 'tools/x.py': 'def (:\n'})
        self.refused(self.launch('--check', 'bash verify.sh'), 'tools/x.py')


class RetryTest(Base):
    CHECK = ('--check', 'bash verify.sh')
    OLD, OLDER = '1' * 40, '2' * 40
    ASSERTION = 'AssertionError: total was 3, expected 4'

    def diagnosis(self, **change):
        fields = {'Run': '100', 'Evidence': self.ASSERTION, 'Cause': 'the seed creates three rows since the last migration',
                  'Fix': 'the seed creates the fourth row again'}
        fields.update(change)
        return self.write('diagnosis.md', ''.join(f'{k}: {v}\n' for k, v in fields.items() if v))

    def test_after_a_success_or_with_no_history_it_launches(self):
        self.runs(('success', self.sha), ('failure', self.sha))
        self.launched(self.launch(*self.CHECK))

    def test_one_failure_stops_the_same_commit_and_not_a_new_one(self):
        self.runs(('failure', self.sha))
        self.refused(self.launch(*self.CHECK), 'https://example.invalid/100')
        self.runs(('failure', self.OLD))
        self.launched(self.launch(*self.CHECK))

    def test_a_proven_transient_error_is_relaunched_once(self):
        host = 'Could not resolve host: '
        self.write('log-100.txt', f'job\tstep\t2025-01-01T00:00:00Z curl: (6) {host}example.invalid\n{self.ASSERTION}\n')
        self.runs(('failure', self.sha))
        self.refused(self.launch(*self.CHECK, '--transient', host + 'other.invalid'), '100')
        self.refused(self.launch(*self.CHECK, '--transient', self.ASSERTION))
        self.runs(('failure', self.sha), ('failure', self.sha))
        self.refused(self.launch(*self.CHECK, '--transient', host + 'example.invalid'))
        self.runs(('failure', self.sha))
        self.launched(self.launch(*self.CHECK, '--transient', host + 'example.invalid'))

    def test_two_failures_need_a_new_commit_and_a_proven_diagnosis(self):
        self.write('log-100.txt', f'x\ty\t{self.ASSERTION}\n')
        self.runs(('failure', self.OLD), ('failure', self.sha))
        self.refused(self.launch(*self.CHECK, '--diagnosis', self.diagnosis()))
        self.runs(('failure', self.OLD), ('failure', self.OLDER))
        self.refused(self.launch(*self.CHECK), '--diagnosis')
        for change in ({'Run': '99'}, {'Evidence': 'this line is not in the log'}, {'Cause': ''}, {'Fix': 'fixed'}):
            with self.subTest(change=change):
                self.refused(self.launch(*self.CHECK, '--diagnosis', self.diagnosis(**change)), next(iter(change)))
        self.launched(self.launch(*self.CHECK, '--diagnosis', self.diagnosis()))

    def three(self, hours_ago, commit=None, rows=3):
        ended = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
        self.runs(('failure', commit or self.OLD), *[('failure', self.OLDER)] * (rows - 1), ended=ended.strftime('%Y-%m-%dT%H:%M:%SZ'))
        self.write('log-100.txt', self.ASSERTION)

    def supervised(self, checkout=None, session='sup', heartbeat=None):
        """The app session `local_sup`, whose CLI session is `session`, holds the lock of the project of `checkout`."""
        checkout = checkout or self.repo
        self.write(f'.claude/supervisor/locks/{os.path.basename(checkout)}.json', json.dumps({
            'key': os.path.basename(checkout), 'project': 'p', 'checkout': checkout, 'common_dir': f'{checkout}/.git',
            'session_id': 'local_sup', 'state': 'running', 'heartbeat': heartbeat or datetime.now().astimezone().isoformat()}))
        self.write('.claude/sessions/1.json', json.dumps({'sessionId': session, 'hostSessionId': 'local_sup'}))

    def attempt(self, *extra, session='sup'):
        return self.launch(*self.CHECK, *extra, env={'CLAUDE_CODE_SESSION_ID': session})

    def test_three_failures_are_reported_and_not_launched(self):
        self.three(1)
        self.supervised()
        self.refused(self.attempt('--diagnosis', self.diagnosis(), session='child'), '3', 'supervisora')

    def test_after_three_failures_the_supervisor_tries_again_with_a_diagnosis_and_a_new_commit(self):
        self.supervised()
        self.three(1, commit=self.sha)
        self.refused(self.attempt('--diagnosis', self.diagnosis()), 'commit')
        self.three(1, rows=5)
        self.refused(self.attempt(), '--diagnosis')
        self.refused(self.attempt('--diagnosis', self.diagnosis(Run='99')), 'Run')
        self.launched(self.attempt('--diagnosis', self.diagnosis()))
        with open(os.path.join(self.home, '.claude/state/actions-launch/launches.log')) as handle:
            line = handle.read().splitlines()[-1]
        for text in ('LAUNCHED', '5', self.ASSERTION, 'the seed creates three rows', 'the fourth row again'):
            self.assertIn(text, line)

    def test_the_diagnosis_of_an_attempt_somebody_else_dispatches_is_logged_too(self):
        self.supervised()
        self.three(1)
        self.ready(self.attempt('--diagnosis', self.diagnosis(), '--dry-run'))
        with open(os.path.join(self.home, '.claude/state/actions-launch/launches.log')) as handle:
            self.assertIn(self.ASSERTION, handle.read().splitlines()[-1])

    def test_the_supervisor_of_another_project_does_not_count(self):
        other = os.path.join(self.home, 'other')
        self.git('init', '-q', other, cwd=self.home)
        self.supervised(checkout=other)
        self.three(1)
        self.refused(self.attempt('--diagnosis', self.diagnosis()), '3')

    def test_with_no_supervisor_any_session_tries_again_after_twelve_hours(self):
        self.three(11)
        self.refused(self.attempt('--diagnosis', self.diagnosis()), '12')
        self.three(13)
        self.refused(self.attempt(), '--diagnosis')
        self.launched(self.attempt('--diagnosis', self.diagnosis()))

    def test_twelve_hours_are_not_enough_where_somebody_supervises(self):
        self.supervised()
        self.three(13)
        self.refused(self.attempt('--diagnosis', self.diagnosis(), session='child'), 'supervisora')

    def test_what_counts_as_a_failure(self):
        for conclusion in ('failure', 'timed_out', 'startup_failure'):
            with self.subTest(conclusion=conclusion):
                self.runs((conclusion, self.sha))
                self.refused(self.launch(*self.CHECK))
        self.runs(('skipped', self.sha), ('success', self.OLD), ('failure', self.sha))
        self.launched(self.launch(*self.CHECK))

    def test_a_cancelled_run_counts_when_it_ran_out_of_time_or_had_failed(self):
        self.runs(('cancelled', self.sha))
        self.write('view-100.txt', 'X The job has exceeded the maximum execution time of 30m0s\n')
        self.refused(self.launch(*self.CHECK))
        self.write('view-100.txt', 'X The operation was canceled.\n')
        self.write('jobs-100.json', '{"jobs": [{"conclusion": "failure"}, {"conclusion": "cancelled"}]}')
        self.refused(self.launch(*self.CHECK))
        self.write('jobs-100.json', '{"jobs": [{"conclusion": "cancelled"}]}')
        self.launched(self.launch(*self.CHECK))

    def test_a_run_that_has_not_ended_is_waited_for(self):
        self.runs(('', self.OLD, 'in_progress'))
        self.refused(self.launch(*self.CHECK), 'https://example.invalid/100')

    def test_an_unreadable_history_stops_it(self):
        self.write('gh.down', '')
        self.refused(self.launch(*self.CHECK), 'gh')

    def test_the_retry_stop_comes_before_the_check(self):
        self.runs(('failure', self.sha))
        self.refused(self.launch('--check', f'bash verify.sh && touch {self.home}/ran'))
        self.assertFalse(os.path.exists(os.path.join(self.home, 'ran')))


class DoctorTest(Base):
    def doctor(self):
        return subprocess.run([sys.executable, SCRIPT, 'doctor'], env=self.env(), capture_output=True, text=True, timeout=60)

    def test_it_says_what_is_missing(self):
        result = self.doctor()
        self.assertEqual(result.returncode, 1)
        for text in ('FAIL', 'actions-launch-gate', SKILL):
            self.assertIn(text, result.stdout)

    def test_a_complete_install_passes(self):
        self.write(f'.claude/skills/{SKILL}/SKILL.md', 'x')
        self.write('.claude/toolkit/config/actions-launch.json', '{"enabled": true}')
        os.makedirs(os.path.join(self.home, '.claude/hooks'))
        os.symlink(REPO_ROOT / 'global/hooks/actions-launch-gate', os.path.join(self.home, '.claude/hooks/actions-launch-gate'))
        self.write('.claude/settings.json', json.dumps({'hooks': {'PreToolUse': [
            {'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'python3 ~/.claude/hooks/actions-launch-gate'}]}]}}))
        result = self.doctor()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
