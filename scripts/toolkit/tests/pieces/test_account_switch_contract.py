"""Contract tests of account-switch: the behaviours of scripts/toolkit/behaviors/accounts.yaml that no other test held.

`detect` is the entry point of every switch (claude-sessions-sync calls it on each pass) and was never run by a test,
because it starts `on-switch` through systemd-run. Here a fake `systemd-run` and a fake `systemctl` come first on PATH,
so the real user manager is never reached, and every state folder is a temporary one: nothing of the machine is read
or written.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_contract -v
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest

from scripts.toolkit.paths import REPO_ROOT

SCRIPT = os.environ.get('ACCOUNT_SWITCH_SCRIPT') or str(REPO_ROOT / 'global/scripts/account-switch')
ASK_QUEUE = str(REPO_ROOT / 'global/scripts/ask-queue')
LIMIT = "You've hit your weekly limit · resets Nov 5, 2am (Europe/Madrid)"
ACCOUNT_A, ORG_A = '11111111-1111-4111-8111-111111111111', 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
ACCOUNT_B, ORG_B = '22222222-2222-4222-8222-222222222222', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'
ORG_B2 = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc'

FAKE = """#!/bin/sh
printf '%s\\n' "$*" >> "{log}"
exit 0
"""


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='account-switch-contract-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        d = lambda name: os.makedirs(os.path.join(self.tmp, name), exist_ok=True) or os.path.join(self.tmp, name)
        self.state, self.projects, self.app, self.home = d('state'), d('projects'), d('app'), d('home')
        self.locks, self.queue, self.bin, self.tasks = d('locks'), d('queue'), d('bin'), d('tasks')
        os.makedirs(os.path.join(self.projects, 'proj'))
        self.calls = os.path.join(self.tmp, 'calls.log')
        for name in ('systemd-run', 'systemctl', 'notify-send', 'gnome-terminal', 'claude'):
            path = os.path.join(self.bin, name)
            with open(path, 'w') as fh:
                fh.write(FAKE.replace('{log}', self.calls).replace('$*', name + ' $*'))
            os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        for name in ('resume.md', 'revive.md'):
            with open(os.path.join(self.tasks, name), 'w') as fh:
                fh.write('prompt\n')

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(('CLAUDE_CODE_', 'ACCOUNT_SWITCH', 'SUPERVISOR_', 'ASK_QUEUE', 'CLAUDE_TOOLKIT_'))}
        env.update(PATH=self.bin + os.pathsep + env.get('PATH', '/usr/bin:/bin'), HOME=self.home,
                   ACCOUNT_SWITCH_STATE=self.state, ACCOUNT_SWITCH_PROJECTS=self.projects,
                   ACCOUNT_SWITCH_APP_SESSIONS=self.app,
                   ACCOUNT_SWITCH_APP_LOG=os.path.join(self.tmp, 'main.log'),
                   ACCOUNT_SWITCH_CLI_CREDENTIALS=os.path.join(self.state, 'no-credentials.json'),
                   ACCOUNT_SWITCH_TASK_FILE=os.path.join(self.tasks, 'resume.md'),
                   ACCOUNT_SWITCH_REVIVE_TASK_FILE=os.path.join(self.tasks, 'revive.md'),
                   ACCOUNT_SWITCH_FALLBACK_SCRIPT=os.path.join(self.tasks, 'no-fallback-mode'),
                   SUPERVISOR_LOCK_HOME=self.locks, ASK_QUEUE_DIR=self.queue, ASK_QUEUE_BIN=ASK_QUEUE,
                   CLAUDE_TOOLKIT_CONFIG_DIR=os.path.join(self.tmp, 'config'))
        env.update(extra)
        return env

    def run_cli(self, *args, sid=None):
        extra = {'CLAUDE_CODE_SESSION_ID': sid} if sid else {}
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, env=self.env(**extra),
                              timeout=60)

    def folder(self, account, org):
        path = os.path.join(self.app, account, org)
        os.makedirs(path, exist_ok=True)
        return path

    def record(self, folder, cli, minutes_ago=5, **extra):
        rec = {'sessionId': f'local_{cli}', 'cliSessionId': cli, 'title': cli, 'cwd': self.tmp, 'isArchived': False,
               'lastActivityAt': int((time.time() - minutes_ago * 60) * 1000)}
        rec.update(extra)
        with open(os.path.join(folder, f'local_{cli}.json'), 'w') as fh:
            json.dump(rec, fh)

    def transcript(self, cli, entries):
        with open(os.path.join(self.projects, 'proj', f'{cli}.jsonl'), 'w') as fh:
            for e in entries:
                fh.write(json.dumps(e, separators=(',', ':')) + '\n')   # compact, as Claude Code writes

    def state_file(self, account, org):
        with open(os.path.join(self.state, 'state.json'), 'w') as fh:
            json.dump({'account': account, 'org': org, 'since': time.time() - 3600}, fh)

    def event(self):
        try:
            with open(os.path.join(self.state, 'event.json')) as fh:
                return json.load(fh)
        except OSError:
            return None

    def launched(self):
        try:
            with open(self.calls) as fh:
                return [line for line in fh.read().splitlines() if line.startswith('systemd-run')]
        except OSError:
            return []


def user(text):
    return {'type': 'user', 'message': {'role': 'user', 'content': text}}


def limit_answer():
    return {'type': 'assistant', 'isApiErrorMessage': True,
            'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': LIMIT}]}}


class DetectTest(Sandbox):
    def test_first_run_records_the_account_arms_the_other_folders_and_writes_no_event(self):
        self.folder(ACCOUNT_A, ORG_A)
        other = self.folder(ACCOUNT_B, ORG_B)
        done = self.run_cli('detect', '--account', ACCOUNT_A, '--org', ORG_A)
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(os.path.join(self.state, 'state.json')) as fh:
            state = json.load(fh)
        self.assertEqual((state['account'], state['org']), (ACCOUNT_A, ORG_A))
        self.assertIsNone(self.event())
        self.assertEqual(self.launched(), [])
        with open(os.path.join(other, 'scheduled-tasks.json')) as fh:
            ids = [t['id'] for t in json.load(fh)['scheduledTasks']]
        self.assertIn('account-switch-resume', ids)
        self.assertFalse(os.path.exists(os.path.join(self.app, ACCOUNT_A, ORG_A, 'scheduled-tasks.json')))

    def test_a_real_switch_writes_the_event_with_the_stopped_sessions_and_starts_on_switch(self):
        self.state_file(ACCOUNT_A, ORG_A)
        new = self.folder(ACCOUNT_B, ORG_B)
        self.record(new, 'hard1')
        self.transcript('hard1', [user('x'), limit_answer()])
        self.record(new, 'idle1')
        self.transcript('idle1', [user('x'), {'type': 'assistant', 'message': {'role': 'assistant', 'content': 'ok'}}])
        self.record(new, 'gone1', isArchived=True)
        self.transcript('gone1', [user('x'), limit_answer()])
        done = self.run_cli('detect', '--account', ACCOUNT_B, '--org', ORG_B)
        self.assertEqual(done.returncode, 0, done.stderr)
        event = self.event()
        self.assertEqual(event['from'], [ACCOUNT_A, ORG_A])
        self.assertEqual(event['to'], [ACCOUNT_B, ORG_B])
        self.assertFalse(event['done'])
        self.assertIsNone(event['claimed_by'])
        self.assertEqual([(s['sessionId'], s['kind']) for s in event['sessions']], [('local_hard1', 'hard')])
        launched = self.launched()
        self.assertEqual(len(launched), 1, launched)
        self.assertIn('on-switch', launched[0])
        self.assertIn(f'--unit=account-switch-{event["id"]}', launched[0])

    def test_the_same_account_and_organisation_again_changes_nothing(self):
        self.state_file(ACCOUNT_A, ORG_A)
        self.folder(ACCOUNT_A, ORG_A)
        done = self.run_cli('detect', '--account', ACCOUNT_A, '--org', ORG_A)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIsNone(self.event())
        self.assertEqual(self.launched(), [])

    def test_without_an_organisation_the_only_folder_of_the_account_is_taken(self):
        self.state_file(ACCOUNT_A, ORG_A)
        self.folder(ACCOUNT_B, ORG_B)
        done = self.run_cli('detect', '--account', ACCOUNT_B)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.event()['to'], [ACCOUNT_B, ORG_B])

    def test_an_account_with_two_organisations_and_none_named_is_not_guessed(self):
        self.state_file(ACCOUNT_A, ORG_A)
        self.folder(ACCOUNT_B, ORG_B)
        self.folder(ACCOUNT_B, ORG_B2)
        done = self.run_cli('detect', '--account', ACCOUNT_B)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIsNone(self.event())
        self.assertEqual(self.launched(), [])
        with open(os.path.join(self.state, 'state.json')) as fh:
            self.assertEqual(json.load(fh)['account'], ACCOUNT_A)

    def test_a_second_switch_replaces_the_event_of_the_first(self):
        self.state_file(ACCOUNT_A, ORG_A)
        self.folder(ACCOUNT_B, ORG_B)
        self.folder(ACCOUNT_A, ORG_A)
        self.assertEqual(self.run_cli('detect', '--account', ACCOUNT_B, '--org', ORG_B).returncode, 0)
        first = self.event()
        time.sleep(1.1)   # the event id is the second of the switch
        self.assertEqual(self.run_cli('detect', '--account', ACCOUNT_A, '--org', ORG_A).returncode, 0)
        second = self.event()
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual((second['from'], second['to']), ([ACCOUNT_B, ORG_B], [ACCOUNT_A, ORG_A]))
        self.assertEqual(len(self.launched()), 2)


class DoctorTest(Sandbox):
    @staticmethod
    def files(folder):
        out = {}
        for name in os.listdir(folder):
            with open(os.path.join(folder, name), 'rb') as fh:
                out[name] = fh.read()
        return out

    def test_doctor_reports_every_piece_and_changes_nothing(self):
        self.state_file(ACCOUNT_A, ORG_A)
        self.folder(ACCOUNT_A, ORG_A)
        self.folder(ACCOUNT_B, ORG_B)
        before = self.files(self.state)
        apps = sorted(os.path.join(r, f) for r, _, fs in os.walk(self.app) for f in fs)
        done = self.run_cli('doctor')
        self.assertIn(done.returncode, (0, 1), done.stderr)
        self.assertIn('claude-sessions-sync', done.stdout)
        self.assertIn('SessionStart', done.stdout)
        self.assertIn('tarea lista para lanzarse', done.stdout)
        self.assertEqual(self.files(self.state), before)
        self.assertEqual(sorted(os.path.join(r, f) for r, _, fs in os.walk(self.app) for f in fs), apps)
        self.assertEqual(self.launched(), [])


class ModuleWiringTest(unittest.TestCase):
    """What makes a switch noticed at all: the module installs both scripts and the resume task, and registers the
    SessionStart hook through which a new session takes the stopped sessions."""

    def test_the_module_installs_the_sync_the_switch_and_the_resume_task_and_registers_the_hook(self):
        import yaml
        module = yaml.safe_load((REPO_ROOT / 'global/modules/accounts.yaml').read_text())
        dests = {f['dest'] for f in module['files']}
        for dest in ('scripts/claude-sessions-sync', 'scripts/account-switch', 'scripts/lib/app_local_storage.py',
                     'scheduled-tasks/account-switch-resume/SKILL.md', 'rules/cambio-de-cuenta.md'):
            self.assertIn(dest, dests)
        self.assertIn('global/settings/hooks.accounts.json', module['hooks'])
        hooks = json.loads((REPO_ROOT / 'global/settings/hooks.accounts.json').read_text())
        entries = hooks['SessionStart']
        commands = [h['command'] for e in entries for h in e['hooks']]
        self.assertTrue(any(c.endswith('account-switch hook') for c in commands), commands)
        matchers = {e.get('matcher') for e in entries}
        self.assertTrue(any('startup' in (m or '') and 'resume' in (m or '') for m in matchers), matchers)


if __name__ == '__main__':
    unittest.main()
