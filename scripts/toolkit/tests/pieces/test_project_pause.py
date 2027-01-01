"""Tests for global/scripts/project-pause (pause every session of a project until the developer says otherwise).

Every test runs against a temporary PROJECT_PAUSE_HOME and a temporary HOME, so the real state, the real routines and
the real session census are never touched. supervisor-lock is the toolkit copy; routines is a fake that records its
calls. The optional pieces being absent is tested on purpose.
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT

SCRIPT = os.environ.get('PROJECT_PAUSE_SCRIPT') or str(REPO_ROOT / 'global/scripts/project-pause')
LOCK = str(REPO_ROOT / 'global/scripts/supervisor-lock')
GIT_ENV = {'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@example.com', 'GIT_COMMITTER_NAME': 't',
           'GIT_COMMITTER_EMAIL': 't@example.com'}

FAKE_ROUTINES = """#!/usr/bin/env python3
import os, sys
with open(os.environ['FAKE_ROUTINES_LOG'], 'a') as fh:
    fh.write(' '.join(sys.argv[1:]) + '\\n')
sys.exit(1 if os.environ.get('FAKE_ROUTINES_FAIL') else 0)
"""


def load_module(name='project_pause_under_test', env=None):
    with mock.patch.dict(os.environ, env or {}):
        loader = importlib.machinery.SourceFileLoader(name, SCRIPT)
        spec = importlib.util.spec_from_loader(name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
    return module


class Sandbox(unittest.TestCase):
    """A temporary HOME, state dir, config dir and routines, with env for the script."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='project-pause-test-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, 'home')
        self.state = os.path.join(self.tmp, 'state')
        self.cfg = os.path.join(self.tmp, 'cfg')
        for d in (self.home, self.cfg):
            os.makedirs(d)
        self.routines_log = os.path.join(self.tmp, 'routines.log')
        self.routines_bin = os.path.join(self.tmp, 'fake-routines')
        with open(self.routines_bin, 'w') as fh:
            fh.write(FAKE_ROUTINES)
        os.chmod(self.routines_bin, 0o755)
        self.registry = os.path.join(self.tmp, 'registry.json')
        self.env = dict(os.environ, HOME=self.home, PROJECT_PAUSE_HOME=self.state, SUPERVISOR_LOCK_BIN=LOCK,
                        CLAUDE_TOOLKIT_CONFIG_DIR=self.cfg, ROUTINES_BIN=self.routines_bin,
                        ROUTINES_REGISTRY=self.registry, FAKE_ROUTINES_LOG=self.routines_log, **GIT_ENV)
        self.env.pop('FAKE_ROUTINES_FAIL', None)
        self.projects = os.path.join(self.tmp, 'projects')
        self.env.update(SUPERVISOR_PROJECTS_DIR=self.projects)
        self.env.pop('CLAUDE_CODE_SESSION_ID', None)
        # in-process calls read the environment when they run: keep them inside the sandbox
        patcher = mock.patch.dict(os.environ, self.env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def repo(self, name='proj'):
        path = os.path.join(self.tmp, name)
        os.makedirs(path)
        subprocess.run(['git', 'init', '-q', path], check=True, env=self.env)
        return os.path.realpath(path)

    def typed(self, session, minutes_ago=1, human=True):
        """A transcript of `session` whose last user record was written `minutes_ago` minutes ago, by the developer or,
        with human=False, by a notice (a background task report)."""
        stamp = datetime.fromtimestamp(time.time() - minutes_ago * 60, timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
        text = 'reanuda el proyecto' if human else '<task-notification> done'
        record = {'type': 'user', 'timestamp': stamp, 'message': {'role': 'user', 'content': [{'type': 'text', 'text': text}]}}
        if human:
            record['origin'] = {'kind': 'human'}
        folder = os.path.join(self.projects, 'slug')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, session + '.jsonl'), 'w') as fh:
            fh.write(json.dumps(record) + '\n')

    def as_session(self, session):
        return dict(self.env, CLAUDE_CODE_SESSION_ID=session)

    def run_cli(self, *args, stdin='', env=None):
        return subprocess.run([sys.executable, SCRIPT, *args], input=stdin, capture_output=True, text=True,
                              env=env or self.env, timeout=60)

    def module(self):
        mod = load_module(env=self.env)
        assert mod.home() == self.state, 'the module must not see the real state'
        return mod

    def calls(self):
        try:
            with open(self.routines_log) as fh:
                return fh.read().split('\n')[:-1]
        except OSError:
            return []

    def write_config(self, data):
        with open(os.path.join(self.cfg, 'supervision.json'), 'w') as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data))


class MarkerTests(Sandbox):
    def marker(self, mod, repo, key='proj-test', **extra):
        data = {'key': key, 'name': 'proj', 'checkout': repo, 'common_dir': mod.git_common_dir(repo),
                'paused_at': mod.now_iso(), 'sessions': [], 'supervisor': None, 'blocked': []}
        data.update(extra)
        mod.write_json(mod.marker_path(key), data)

    def test_nothing_paused_means_no_marker_and_no_git_call(self):
        mod = self.module()
        repo = self.repo()
        with mock.patch.object(mod, 'git_common_dir') as git:
            self.assertIsNone(mod.paused_marker(repo))
        git.assert_not_called()

    def test_the_checkout_a_subfolder_and_a_worktree_are_paused_another_repo_is_not(self):
        mod = self.module()
        repo, other = self.repo(), self.repo('other')
        sub = os.path.join(repo, 'src')
        os.makedirs(sub)
        subprocess.run(['git', '-C', repo, 'commit', '-q', '--allow-empty', '-m', 'x'], check=True, env=self.env)
        worktree = os.path.join(self.tmp, 'wt')
        subprocess.run(['git', '-C', repo, 'worktree', 'add', '-q', '--detach', worktree], check=True, env=self.env)
        self.marker(mod, repo)
        self.assertTrue(mod.paused_marker(repo))
        self.assertTrue(mod.paused_marker(sub))
        self.assertTrue(mod.paused_marker(worktree))
        self.assertIsNone(mod.paused_marker(other))
        self.assertIsNone(mod.paused_marker(''))

    def test_check_exit_codes_and_status(self):
        repo, other = self.repo(), self.repo('other')
        mod = self.module()
        self.marker(mod, repo)
        done = self.run_cli('check', repo)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, 'proj-test'))
        self.assertEqual(self.run_cli('check', other).returncode, 1)
        status = self.run_cli('status')
        self.assertIn('proj-test: en pausa desde', status.stdout)
        as_json = json.loads(self.run_cli('status', '--json').stdout)
        self.assertEqual(list(as_json), ['proj-test'])
        self.assertEqual(as_json['proj-test']['wake'], [])

    def test_status_with_nothing_paused(self):
        done = self.run_cli('status')
        self.assertEqual((done.returncode, done.stdout.strip()), (0, 'Ningún proyecto en pausa.'))

    def test_a_corrupt_marker_file_is_ignored(self):
        mod = self.module()
        os.makedirs(self.state)
        with open(os.path.join(self.state, 'broken.json'), 'w') as fh:
            fh.write('{not json')
        self.assertEqual(mod.markers(), {})
        self.assertEqual(self.run_cli('status').returncode, 0)


class HookTests(Sandbox):
    def paused(self, repo):
        mod = self.module()
        mod.write_json(mod.marker_path('proj-test'), {
            'key': 'proj-test', 'name': 'proj', 'checkout': repo, 'common_dir': mod.git_common_dir(repo),
            'paused_at': mod.now_iso(), 'sessions': [{'id': 'local_busy', 'live': True, 'status': 'busy'}],
            'supervisor': {'session': 'local_sup'}, 'blocked': []})
        return mod

    def payload(self, repo, prompt, **extra):
        return dict({'hook_event_name': 'UserPromptSubmit', 'cwd': repo, 'session_id': 'cli-x', 'prompt': prompt},
                    **extra)

    def test_an_automated_prompt_is_blocked_and_recorded(self):
        repo = self.repo()
        mod = self.paused(repo)
        out = json.loads(mod.hook_decide(self.payload(repo, '<task-notification>\n<task-id>abc</task-id>')))
        self.assertEqual(out['decision'], 'block')
        blocked = mod.read_json(mod.marker_path('proj-test'))['blocked']
        self.assertEqual([b['session'] for b in blocked], ['cli-x'])
        self.assertTrue(blocked[0]['head'].startswith('<task-notification>'))

    def test_the_developer_goes_through_with_a_note(self):
        repo = self.repo()
        mod = self.paused(repo)
        out = json.loads(mod.hook_decide(self.payload(repo, 'mira el log de ayer')))
        self.assertNotIn('decision', out)
        self.assertIn('en pausa', out['hookSpecificOutput']['additionalContext'])
        self.assertEqual(mod.read_json(mod.marker_path('proj-test'))['blocked'], [])

    def test_a_non_human_origin_is_blocked_even_with_plain_text(self):
        repo = self.repo()
        mod = self.paused(repo)
        out = json.loads(mod.hook_decide(self.payload(repo, 'hola', origin={'kind': 'task-notification'})))
        self.assertEqual(out['decision'], 'block')
        out = json.loads(mod.hook_decide(self.payload(repo, 'hola', origin={'kind': 'human'})))
        self.assertNotIn('decision', out)

    def test_another_project_and_a_project_not_paused_are_untouched(self):
        repo, other = self.repo(), self.repo('other')
        mod = self.paused(repo)
        self.assertEqual(mod.hook_decide(self.payload(other, '<task-notification>')), '')
        self.assertEqual(mod.hook_decide({'hook_event_name': 'Stop', 'cwd': repo}), '')

    def test_the_markers_come_from_the_supervision_config(self):
        repo = self.repo()
        self.write_config({'project_resume_marker': '[resume project]', 'account_switch_marker': '[account change]'})
        mod = self.paused(repo)
        self.assertEqual(mod.RESUME_MARKER, '[resume project]')
        self.assertFalse(mod.is_human({'prompt': '[resume project] go on'}))
        self.assertFalse(mod.is_human({'prompt': '[account change] go on'}))
        self.assertTrue(mod.is_human({'prompt': '[cambio de cuenta] go on'}))  # the default marker is not special now
        self.assertTrue(mod.is_human({'prompt': 'mira esto'}))

    def test_default_markers_without_config(self):
        mod = self.module()
        self.assertEqual(mod.RESUME_MARKER, '[reanudar proyecto]')
        self.assertFalse(mod.is_human({'prompt': '[reanudar proyecto] sigue'}))
        self.assertFalse(mod.is_human({'prompt': '[cambio de cuenta] sigue'}))

    def test_a_corrupt_or_mistyped_config_keeps_the_defaults(self):
        self.write_config('{not json')
        self.assertEqual(self.module().RESUME_MARKER, '[reanudar proyecto]')
        self.write_config({'project_resume_marker': '', 'account_switch_marker': 7})
        mod = self.module()
        self.assertEqual((mod.RESUME_MARKER, mod.CONFIG['account_switch_marker']),
                         ('[reanudar proyecto]', '[cambio de cuenta]'))

    def test_the_hook_process_never_fails_the_session(self):
        for raw in ('this is { not json', '', '[]', '{}'):
            done = self.run_cli('hook', stdin=raw)
            self.assertEqual((done.returncode, done.stdout), (0, ''), raw)

    def test_the_hook_works_without_supervisor_lock(self):
        repo = self.repo()
        self.paused(repo)
        env = dict(self.env, SUPERVISOR_LOCK_BIN=os.path.join(self.tmp, 'absent'))
        done = self.run_cli('hook', stdin=json.dumps(self.payload(repo, '<task-notification>')), env=env)
        self.assertEqual(done.returncode, 0)
        self.assertEqual(json.loads(done.stdout)['decision'], 'block')
        with open(os.path.join(self.state, 'proj-test.json')) as fh:
            blocked = json.load(fh)['blocked']
        self.assertEqual(blocked[0]['session'], 'cli-x')  # no registry to translate it: the CLI id stays


class ResumeGateTests(Sandbox):
    def event(self, mod, resumed_at=None, delivered=None):
        mod.write_json(os.path.join(mod.home(), 'resume-proj-test.json'), {
            'key': 'proj-test', 'name': 'proj', 'resumed_at': resumed_at or mod.now_iso(),
            'wake': [{'session': 'local_busy', 'delivered_at': delivered}]})

    def test_a_listed_session_gets_the_message_once(self):
        mod = self.module()
        self.event(mod)
        self.assertEqual(mod.resume_allowed('local_busy'), (True, 'proj'))
        self.assertFalse(mod.resume_allowed('local_other')[0])
        with contextlib.redirect_stdout(io.StringIO()):
            mod.cmd_delivered(mock.Mock(session='local_busy'))
        allowed, why = mod.resume_allowed('local_busy')
        self.assertFalse(allowed)
        self.assertIn('ya recibió', why)

    def test_not_after_the_window(self):
        mod = self.module()
        late = datetime.fromtimestamp(time.time() - mod.RESUME_WINDOW_S - 60).astimezone().isoformat()
        self.event(mod, resumed_at=late)
        self.assertFalse(mod.resume_allowed('local_busy')[0])

    def test_delivered_of_an_unknown_session(self):
        done = self.run_cli('delivered', 'local_nobody')
        self.assertEqual((done.returncode, done.stdout.strip()), (1, 'UNKNOWN local_nobody'))


class CycleTests(Sandbox):
    """pause -> a blocked prompt -> resume -> delivered, through the real commands and the toolkit supervisor-lock."""

    def write_registry(self, repo):
        with open(self.registry, 'w') as fh:
            json.dump({'routines': [{'id': 'nightly', 'enabled': True, 'cwd': repo},
                                    {'id': 'elsewhere', 'enabled': True, 'cwd': self.tmp},
                                    {'id': 'already-off', 'enabled': False, 'cwd': repo}]}, fh)

    def fake_estimate(self, enabled=True, **more):
        """A stand-in `resume-approval` whose `estimate --json` says the batch costs 400 000 tokens."""
        path = os.path.join(self.tmp, 'fake-resume-approval')
        answer = {**more, 'enabled': enabled, 'total': {'tokens': 400000, 'price': 1.5, 'unknown': False,
                                                'pct_lines': ['about 8 % of the 5-hour limit']}}
        with open(path, 'w') as fh:
            fh.write(f"#!{sys.executable}\nimport json, sys\n"
                     f"open({os.path.join(self.tmp, 'estimate-args')!r}, 'w').write(' '.join(sys.argv[1:]))\n"
                     f"print(json.dumps({answer!r}))\n")
        os.chmod(path, 0o755)
        return path

    def resume_with_estimate(self, command):
        repo = self.repo()
        self.write_registry(repo)
        self.run_cli('pause', repo, '--order', 'test order', '--by', 'local_me')
        self.run_cli('hook', stdin=json.dumps({'hook_event_name': 'UserPromptSubmit', 'cwd': repo,
                                               'session_id': 'local_woken', 'prompt': '<task-notification> x'}))
        self.typed('cli-me')
        env = dict(self.as_session('cli-me'), SUPERVISOR_RESUME_APPROVAL=command)
        done = self.run_cli('resume', repo, '--by', 'local_me', '--order', 'reanuda el proyecto', env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_resume_shows_the_estimate_and_how_to_record_his_yes(self):
        out = self.resume_with_estimate(self.fake_estimate(decided_by='him'))
        self.assertIn('ESTIMATE waking 1 session(s): about 400,000 tokens', out)
        self.assertIn('ESTIMATE about 8 % of the 5-hour limit', out)
        self.assertIn('resume-approval approve --target', out)
        with open(os.path.join(self.tmp, 'estimate-args')) as fh:
            self.assertEqual('estimate --json --session local_woken', fh.read())
        self.assertLess(out.index('ESTIMATE'), out.index('Send each one its text'))

    def test_resume_asks_him_nothing_where_the_machine_decides(self):
        out = self.resume_with_estimate(self.fake_estimate(decided_by='machine'))
        for word in ('ESTIMATE', 'ask him', 'approve --target'):
            self.assertNotIn(word, out)
        self.assertIn('send the texts', out)

    def test_resume_prints_no_estimate_when_the_approval_is_off(self):
        self.assertNotIn('ESTIMATE', self.resume_with_estimate('off'))

    def test_resume_prints_no_estimate_when_the_piece_is_disabled(self):
        self.assertNotIn('ESTIMATE', self.resume_with_estimate(self.fake_estimate(enabled=False)))

    def test_resume_prints_no_estimate_when_the_command_is_absent(self):
        self.assertNotIn('ESTIMATE', self.resume_with_estimate(os.path.join(self.tmp, 'absent')))

    def test_the_whole_cycle(self):
        repo = self.repo()
        self.write_registry(repo)
        done = self.run_cli('pause', repo, '--order', 'test order', '--by', 'local_me')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('routines_disabled=1', done.stdout)
        self.assertEqual(self.calls(), ['disable nightly'])
        again = self.run_cli('pause', repo, '--order', 'again')
        self.assertIn('ALREADY', again.stdout)
        self.assertEqual(self.calls(), ['disable nightly'])  # idempotent
        self.assertEqual(self.run_cli('check', repo).returncode, 0)

        hook = self.run_cli('hook', stdin=json.dumps({'hook_event_name': 'UserPromptSubmit', 'cwd': repo,
                                                      'session_id': 'local_woken', 'prompt': '<task-notification> x'}))
        self.assertEqual(json.loads(hook.stdout)['decision'], 'block')
        status = json.loads(self.run_cli('status', '--json').stdout)
        (key, data), = status.items()
        self.assertEqual((data['order'], data['by'], data['routines_disabled']), ('test order', 'local_me', ['nightly']))
        self.assertEqual(data['wake'], ['local_woken'])

        self.typed('cli-me')
        done = self.run_cli('resume', repo, '--by', 'local_me', '--order', 'reanuda el proyecto',
                            env=self.as_session('cli-me'))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('ROUTINE-ON nightly', done.stdout)
        self.assertIn('WAKE local_woken', done.stdout)
        self.assertEqual(self.calls(), ['disable nightly', 'enable nightly'])
        self.assertEqual(self.run_cli('check', repo).returncode, 1)
        self.assertEqual(self.run_cli('resume', repo, '--order', 'otra vez').returncode, 1)
        self.assertTrue(any(n.startswith(key) for n in os.listdir(os.path.join(self.state, 'history'))))
        with open(os.path.join(self.state, f'resume-{key}.json')) as fh:
            event = json.load(fh)
        text = event['wake'][0]['text']
        self.assertTrue(text.startswith('[reanudar proyecto]'))
        self.assertIn('task-notification', text)
        self.assertEqual(event['order'], 'reanuda el proyecto')
        self.assertIn('«reanuda el proyecto»', text)
        self.assertIn('project-pause status', text)
        mod = self.module()
        self.assertTrue(mod.resume_allowed('local_woken')[0])
        self.assertEqual(self.run_cli('delivered', 'local_woken').returncode, 0)
        self.assertFalse(mod.resume_allowed('local_woken')[0])

    def test_resume_needs_his_order_and_proof_that_he_typed_in_this_session(self):
        repo = self.repo()
        self.write_registry(repo)
        self.assertEqual(self.run_cli('pause', repo, '--order', 'o').returncode, 0)
        before = self.calls()

        def refused(*args, env=None, code=3):
            done = self.run_cli('resume', repo, *args, env=env)
            self.assertEqual(done.returncode, code, done.stdout + done.stderr)
            self.assertEqual(self.run_cli('check', repo).returncode, 0, 'still paused')
            self.assertEqual(self.calls(), before, 'no routine was switched on')
            return done.stderr

        self.assertIn('--order is required', refused(code=2))
        self.assertIn('--order is required', refused('--order', '   ', code=2))
        refused('--by', 'local_me', code=2)
        self.assertIn('falta CLAUDE_CODE_SESSION_ID', refused('--order', 'reanuda'))
        self.assertIn('no encuentro la conversación', refused('--order', 'reanuda', env=self.as_session('cli-none')))
        self.typed('cli-old', minutes_ago=45)
        self.assertIn('no ha escrito en esta sesión', refused('--order', 'reanuda', env=self.as_session('cli-old')))
        self.typed('cli-notice', minutes_ago=1, human=False)
        self.assertIn('no ha escrito en esta sesión', refused('--order', 'reanuda', env=self.as_session('cli-notice')))
        self.typed('cli-sender')   # he typed in ANOTHER session: the message of that one is no proof here
        self.assertIn('no encuentro la conversación', refused('--order', 'reanuda', env=self.as_session('cli-other')))
        self.assertEqual(self.run_cli('resume', repo, '--order', 'reanuda', env=self.as_session('cli-sender')).returncode, 0)
        self.assertEqual(self.run_cli('check', repo).returncode, 1)

    def test_the_usage_and_the_docs_show_the_order(self):
        usage = self.run_cli('resume', '--help').stdout
        self.assertIn('--order', usage)
        with open(SCRIPT, encoding='utf-8') as handle:
            doc = handle.read().split('import argparse')[0]
        self.assertIn('resume DIR --order TEXT', doc)

    def test_a_failing_routines_command_is_reported_and_the_pause_still_happens(self):
        repo = self.repo()
        self.write_registry(repo)
        done = self.run_cli('pause', repo, '--order', 'o', env=dict(self.env, FAKE_ROUTINES_FAIL='1'))
        self.assertEqual(done.returncode, 1)
        self.assertIn('ROUTINE-FAILED nightly', done.stdout)
        self.assertEqual(self.run_cli('check', repo).returncode, 0)

    def test_without_routines_installed_the_pause_works_and_says_so(self):
        repo = self.repo()
        self.write_registry(repo)
        env = dict(self.env, ROUTINES_BIN=os.path.join(self.tmp, 'absent'))
        done = self.run_cli('pause', repo, '--order', 'o', env=env)
        self.assertIn('routines is not installed', done.stdout)
        self.assertNotIn('Traceback', done.stderr)
        self.assertEqual(self.run_cli('check', repo).returncode, 0)

    def test_without_a_routines_registry_nothing_is_disabled(self):
        repo = self.repo()
        done = self.run_cli('pause', repo, '--order', 'o')
        self.assertEqual(done.returncode, 0)
        self.assertIn('routines_disabled=0', done.stdout)
        self.assertEqual(self.calls(), [])

    def test_pause_without_supervisor_lock_fails_with_a_message(self):
        repo = self.repo()
        env = dict(self.env, SUPERVISOR_LOCK_BIN=os.path.join(self.tmp, 'absent'))
        done = self.run_cli('pause', repo, '--order', 'o', env=env)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('supervisor-lock is not installed', done.stderr)
        self.assertNotIn('Traceback', done.stderr)
        self.assertEqual(self.run_cli('free', env=env).returncode, 1)

    def test_a_directory_that_is_not_a_project_is_refused(self):
        done = self.run_cli('pause', os.path.join(self.tmp, 'nowhere'), '--order', 'o')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('neither a git repository nor a workspace', done.stderr)

    def test_free_with_nothing_paused(self):
        done = self.run_cli('free', '--dry-run')
        self.assertEqual(done.returncode, 0)
        self.assertIn('Ningún proyecto en pausa.', done.stdout)
        self.assertIn('freed ~0 MB', done.stdout)


class SubprojectPauseTest(Sandbox):
    """A pause covers the whole repository (D8): every scoped lock is one supervisor, none is dropped or merged
    (supervisor-subprojects, task 6.3)."""

    def lock_file(self, key, session, mailbox, **extra):
        folder = os.path.join(self.home, '.claude', 'supervisor', 'locks')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, key + '.json'), 'w') as fh:
            json.dump(dict({'key': key, 'session_id': session, 'mailbox': mailbox, 'state': 'running'}, **extra), fh)

    def three_locks(self, repo):
        base = self.module().resolve(repo)['key']
        self.lock_file(base, 'local_main', 'local_main_box', subproject=None)
        self.lock_file(f'{base}--app-web', 'local_web', 'local_web_box', subproject='app-web')
        self.lock_file(f'{base}--marketing', 'local_mkt', 'local_mkt_box', subproject='marketing')
        self.lock_file('sibling-repo-0000', 'local_other', 'local_other_box', subproject=None)
        return base

    def paused(self, repo):
        self.assertEqual(self.run_cli('pause', repo, '--order', 'test order').returncode, 0)
        (key, data), = json.loads(self.run_cli('status', '--json').stdout).items()
        return key, data

    def test_a_pause_records_every_lock_of_the_repository_and_no_other(self):
        repo = self.repo('demo-repo')
        self.three_locks(repo)
        key, _ = self.paused(repo)
        with open(os.path.join(self.state, key + '.json')) as fh:
            marker = json.load(fh)
        self.assertEqual({row['session']: row.get('subproject', 'none') for row in marker['supervisors']},
                         {'local_main': None, 'local_web': 'app-web', 'local_mkt': 'marketing'})
        self.assertEqual({row['session']: row['mailbox'] for row in marker['supervisors']},
                         {'local_main': 'local_main_box', 'local_web': 'local_web_box', 'local_mkt': 'local_mkt_box'})
        self.assertEqual(marker['supervisor']['session'], 'local_main')   # the legacy field stays main's

    def test_a_pause_with_no_scoped_locks_writes_the_legacy_shape_plus_its_list(self):
        repo = self.repo('demo-repo')
        key = self.module().resolve(repo)['key']
        self.lock_file(key, 'local_main', 'local_main_box')   # a lock with no scope field at all
        key, _ = self.paused(repo)
        with open(os.path.join(self.state, key + '.json')) as fh:
            marker = json.load(fh)
        self.assertEqual(marker['supervisor'], marker['supervisors'][0])
        self.assertEqual(len(marker['supervisors']), 1)
        self.assertNotIn('subproject', marker['supervisor'])

    def test_resume_wakes_every_supervisor_of_the_repository(self):
        repo = self.repo('demo-repo')
        self.three_locks(repo)
        key, data = self.paused(repo)
        self.assertEqual(sorted(data['wake']), ['local_main', 'local_mkt', 'local_web'])
        self.typed('cli-me')
        done = self.run_cli('resume', repo, '--order', 'reanuda', env=self.as_session('cli-me'))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('wake=3', done.stdout)
        with open(os.path.join(self.state, f'resume-{key}.json')) as fh:
            event = json.load(fh)
        self.assertEqual(sorted(w['session'] for w in event['wake']), ['local_main', 'local_mkt', 'local_web'])
        self.assertTrue(all(w['text'].startswith('[reanudar proyecto]') for w in event['wake']))
        self.assertNotIn('local_other', done.stdout)

    def test_a_leftover_helper_is_not_woken_where_its_role_is_off(self):
        mod = self.module()
        locks = os.path.join(self.home, '.claude', 'supervisor', 'locks')
        os.makedirs(locks, exist_ok=True)
        with open(os.path.join(locks, 'demo.json'), 'w') as fh:
            json.dump({'key': 'demo', 'project': 'demo', 'session_id': 'local_main', 'closer': 'local_closer',
                       'reports': 'local_reports'}, fh)
        data = {'sessions': [{'id': 'local_closer', 'live': True, 'status': 'busy'},
                             {'id': 'local_reports', 'live': True, 'status': 'busy'},
                             {'id': 'local_work', 'live': True, 'status': 'busy'}], 'supervisor': {'session': 'local_main'}}
        self.assertEqual(sorted(mod.to_wake(data)), ['local_closer', 'local_main', 'local_reports', 'local_work'])
        with mock.patch.dict(os.environ, TOOLKIT_MACHINE_RAM_GIB='15.3', TOOLKIT_MACHINE_THREADS='8'):
            self.assertEqual(sorted(mod.to_wake(data)), ['local_main', 'local_work'])

    def test_resuming_the_project_does_not_wake_what_he_left_asleep(self):
        mod, repo = self.module(), self.repo('quiet')
        folder = os.path.join(repo, '.claude', 'toolkit-override')
        os.makedirs(folder)
        with open(os.path.join(folder, 'supervision.json'), 'w') as fh:
            json.dump({'asleep': ['puzzles']}, fh)
        locks = os.path.join(self.home, '.claude', 'supervisor', 'locks')
        os.makedirs(locks)
        for scope in ('main', 'puzzles'):
            with open(os.path.join(locks, scope + '.json'), 'w') as fh:
                json.dump({'key': scope, 'project': 'quiet', 'checkout': repo, 'subproject': None if scope == 'main' else scope,
                           'session_id': 'local_' + scope}, fh)
        data = {'sessions': [], 'supervisors': [{'session': 'local_main'}, {'session': 'local_puzzles'}]}
        self.assertEqual(mod.to_wake(data), ['local_main'])

    def test_free_keeps_the_owner_and_questions_session_of_every_lock(self):
        repo = self.repo('demo-repo')
        self.three_locks(repo)
        self.paused(repo)
        sessions = os.path.join(self.tmp, 'cli-sessions')
        os.makedirs(sessions)
        for host in ('local_main', 'local_main_box', 'local_web', 'local_web_box', 'local_mkt', 'local_mkt_box',
                     'local_plain'):
            with open(os.path.join(sessions, host + '.json'), 'w') as fh:
                json.dump({'pid': os.getpid(), 'entrypoint': 'claude-desktop', 'cwd': repo, 'hostSessionId': host,
                           'status': 'idle'}, fh)
        done = self.run_cli('free', '--dry-run', env=dict(self.env, SUPERVISOR_SESSIONS_DIR=sessions))
        self.assertEqual(done.returncode, 0, done.stderr)
        for kept in ('local_main', 'local_main_box', 'local_web', 'local_web_box', 'local_mkt', 'local_mkt_box'):
            self.assertIn(f'KEEP {kept} (supervisor or its questions session)', done.stdout)
        self.assertIn('WOULD-STOP local_plain', done.stdout)

    def test_a_marker_written_before_subprojects_is_read_as_the_main_supervisor(self):
        mod = self.module()
        legacy = {'sessions': [], 'blocked': [], 'supervisor': {'session': 'local_main', 'mailbox': 'local_main_box'}}
        self.assertEqual(mod.supervisors_of(legacy), [legacy['supervisor']])
        self.assertEqual(mod.to_wake(legacy), ['local_main'])
        self.assertEqual(mod.supervisors_of({'sessions': [], 'supervisor': None}), [])
        self.assertEqual(mod.to_wake({'sessions': [], 'supervisor': None}), [])
        # the list wins when both are present
        both = dict(legacy, supervisors=[{'session': 'local_web'}, {'session': 'local_mkt'}])
        self.assertEqual(mod.to_wake(both), ['local_web', 'local_mkt'])


class SelfTestTests(Sandbox):
    def test_the_builtin_self_test_passes(self):
        done = self.run_cli('self-test')
        self.assertEqual(done.returncode, 0, done.stdout[-500:])
        self.assertIn('all passed', done.stdout)

    def test_the_builtin_self_test_skips_the_cycle_without_supervisor_lock(self):
        done = self.run_cli('self-test', env=dict(self.env, SUPERVISOR_LOCK_BIN=os.path.join(self.tmp, 'absent')))
        self.assertEqual(done.returncode, 0, done.stdout[-500:])
        self.assertIn('skip cycle', done.stdout)


class SharedPresenceTest(unittest.TestCase):
    """lib/developer_presence.py: the one check behind `project-pause resume` and `heavy-job priority`."""

    @staticmethod
    def lib():
        spec = importlib.util.spec_from_file_location('developer_presence',
                                                      REPO_ROOT / 'global/scripts/lib/developer_presence.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    class Fake:
        def __init__(self, path='/t.jsonl', seen=None, error=None):
            self.path, self.seen, self.error, self.cutoffs = path, seen, error, []

        def session_files(self, sid, cwd):
            return self.path, []

        def last_proven_human_input(self, path, cutoff):
            self.cutoffs.append(cutoff)
            if self.error:
                raise self.error
            return self.seen

    def test_the_answers(self):
        lib = self.lib()
        self.assertEqual(lib.ordered_here(self.Fake(seen=990.0), 20, session_id='s', now=1000.0), (True, 10))
        fake = self.Fake()
        ok, why = lib.ordered_here(fake, 20, session_id='s', now=1000.0)
        self.assertFalse(ok)
        self.assertIn('en los últimos 20 min', why)
        self.assertEqual(fake.cutoffs, [1000.0 - 20 * 60])
        self.assertIn('falta CLAUDE_CODE_SESSION_ID', lib.ordered_here(self.Fake(), 20, session_id=' ')[1])
        self.assertIn('no encuentro', lib.ordered_here(self.Fake(path=None), 20, session_id='s')[1])
        self.assertIn('demasiado larga', lib.ordered_here(self.Fake(error=TimeoutError()), 20, session_id='s')[1])
        self.assertIn('no se pudo comprobar (ValueError: x)', lib.ordered_here(self.Fake(error=ValueError('x')), 20,
                                                                              session_id='s')[1])

    def test_the_session_comes_from_the_environment_by_default(self):
        lib = self.lib()
        with mock.patch.dict(os.environ, {'CLAUDE_CODE_SESSION_ID': 'abc'}):
            self.assertEqual(lib.ordered_here(self.Fake(seen=1000.0), 20, now=1000.0), (True, 0))
        with mock.patch.dict(os.environ, {'CLAUDE_CODE_SESSION_ID': ''}):
            self.assertFalse(lib.ordered_here(self.Fake(seen=1000.0), 20)[0])


if __name__ == '__main__':
    unittest.main()
