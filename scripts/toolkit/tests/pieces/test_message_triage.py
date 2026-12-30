"""message-triage: what each message of the owner is, and that an order is hydrated before the work (MT1 to MT29).

The hook and the command run as processes over a synthetic home, with a false CLI in the place of the judge. All the
messages here are invented."""
from __future__ import annotations

import glob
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

GLOBAL = REPO_ROOT / 'global'
HOOK = str(GLOBAL / 'hooks/message-triage-hook')
COMMAND = str(GLOBAL / 'scripts/message-triage')
SMALL, STRONG = 'claude-haiku-5-5', 'claude-sonnet-5-6'


class Base(unittest.TestCase):
    """The project `demo`, supervised, with one session `cli-a` in its folder and the piece switched on."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='message-triage-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home, self.sup, self.config, self.bin, self.pad, self.projects, override = map(
            self.mkdir, ('home', 'sup', 'config', 'bin', 'scratchpad', 'projects', 'override'))
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(
            ('CLAUDE', 'SUPERVISOR_', 'SUPERVISED_', 'FALLBACK_', 'PROJECT_PAUSE', 'ASK_', 'XDG_', 'MESSAGE_TRIAGE'))}
        self.env.update(HOME=self.home, CLAUDE_TOOLKIT_CONFIG_DIR=self.config, CLAUDE_TOOLKIT_OVERRIDE=override,
                        SUPERVISOR_LOCK_HOME=self.sup, SUPERVISOR_PROJECTS_DIR=self.projects,
                        SUPERVISOR_SESSIONS_DIR=self.mkdir('cli'), SUPERVISOR_NUDGE='', SUPERVISOR_NOTIFY='',
                        SUPERVISOR_USAGE='unknown', PROJECT_PAUSE_HOME=self.mkdir('pause'),
                        SUPERVISOR_FALLBACK_MODE=os.path.join(self.tmp, 'no-fallback'),
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
                        PATH=self.bin + os.pathsep + '/usr/bin:/bin')
        self.false_cli()
        self.repo = self.repository('demo')
        self.supervise(self.repo)
        self.settings(enabled=True, mode='act')
        self.measured()

    # ------------------------------------------------------------ the synthetic machine

    def mkdir(self, name):
        path = os.path.join(self.tmp, name)
        os.makedirs(path, exist_ok=True)
        return path

    def write(self, path, content):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as fh:
            fh.write(content if isinstance(content, str) else json.dumps(content))

    def read(self, path):
        with open(path) as fh:
            return fh.read()

    def repository(self, name):
        path = self.mkdir(name)
        subprocess.run(['git', 'init', '-q', path], check=True, env=self.env)
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '--allow-empty', '-m', 'i'],
                       cwd=path, check=True, env=self.env)
        return path

    def supervise(self, repo, **more):
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime())
        self.write(os.path.join(self.sup, 'locks', os.path.basename(repo) + '.json'), dict(
            {'key': os.path.basename(repo), 'project': os.path.basename(repo), 'checkout': repo,
             'common_dir': repo + '/.git', 'session_id': 'local_sup', 'state': 'running', 'heartbeat': stamp,
             'started': stamp}, **more))

    def settings(self, **keys):
        with open(GLOBAL / 'config/message-triage.json') as fh:
            shipped = json.load(fh)
        self.write(os.path.join(self.config, 'message-triage.json'), dict(shipped, **keys))

    def state(self, *parts):
        return os.path.join(self.home, '.claude/state/message-triage', *parts)

    def measured(self):
        """The record that says the shipped models and prompts met the bar, so `act` acts."""
        sys.path.insert(0, str(GLOBAL / 'scripts/lib'))
        try:
            from message_triage import prompts
        finally:
            sys.path.pop(0)
        self.write(self.state('measure.json'), {'fingerprint': prompts.fingerprint([SMALL, STRONG]), 'passed': True})

    # ------------------------------------------------------------ the false CLI

    def false_cli(self):
        path = os.path.join(self.bin, 'claude')
        self.write(path, FALSE_CLI.replace('PYTHON', sys.executable))
        os.chmod(path, 0o755)

    def judge_says(self, small=None, strong=None, **more):
        """What the false CLI answers: `small` and `strong` are each one answer, or a list used in turn."""
        self.write(os.path.join(self.home, 'fake.json'), dict({SMALL: small, STRONG: strong}, **more))

    def calls(self):
        try:
            with open(os.path.join(self.home, 'fake-calls.jsonl')) as fh:
                return [json.loads(line) for line in fh]
        except FileNotFoundError:
            return []

    # ------------------------------------------------------------ the transcript

    def transcript_path(self, session='cli-a'):
        return os.path.join(self.projects, 'demo', session + '.jsonl')

    def record(self, record, session='cli-a', ago=0.0):
        path = self.transcript_path(session)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(time.time() - ago)) + '.000Z'
        with open(path, 'a') as fh:
            fh.write(json.dumps(dict({'timestamp': stamp}, **record)) + '\n')

    def human(self, text, pid, origin='human', session='cli-a', ago=0.0, **more):
        record = {'type': 'user', 'promptId': pid, 'message': {'role': 'user', 'content': text}}
        if origin:
            record['origin'] = {'kind': origin}
        self.record(dict(record, **more), session, ago)

    def queued(self, text, origin='human', session='cli-a'):
        self.record({'type': 'attachment', 'attachment': {'type': 'queued_command', 'prompt': text,
                                                         'origin': {'kind': origin}}}, session)

    def answered(self, text, session='cli-a', ago=1.0):
        self.record({'type': 'assistant', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': text}]}},
                    session, ago)

    # ------------------------------------------------------------ the hook and the command

    def hook(self, event, session='cli-a', env=None, **payload):
        data = dict({'hook_event_name': event, 'session_id': session, 'cwd': self.repo,
                     'transcript_path': self.transcript_path(session), 'scratchpad_dir': self.pad}, **payload)
        done = subprocess.run([sys.executable, HOOK], input=json.dumps(data), capture_output=True, text=True,
                              timeout=60, cwd=self.tmp, env=dict(self.env, **(env or {})))
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        self.assertNotIn('"allow"', done.stdout)
        return json.loads(done.stdout) if done.stdout.strip() else None

    def says(self, out):
        """The context or the reason of one answer of the hook, '' for none."""
        if not out:
            return ''
        inside = out.get('hookSpecificOutput', {})
        return inside.get('additionalContext') or inside.get('permissionDecisionReason') or out.get('reason') or ''

    def prompt(self, text, pid='p1', session='cli-a', **more):
        return self.says(self.hook('UserPromptSubmit', session, prompt=text, prompt_id=pid, **more))

    def tool(self, name='Edit', session='cli-a', tool_input=None, **more):
        """The deny reason of a tool call, or None when it goes ahead."""
        given = tool_input if tool_input is not None else {'file_path': os.path.join(self.repo, 'src/app.py')}
        out = self.hook('PreToolUse', session, tool_name=name, tool_input=given, **more)
        inside = (out or {}).get('hookSpecificOutput', {})
        return inside.get('permissionDecisionReason') if inside.get('permissionDecision') == 'deny' else None

    def end(self, session='cli-a', active=False, pid='p1'):
        """The reason that holds the end of the turn, or None."""
        out = self.hook('Stop', session, stop_hook_active=active, prompt_id=pid)
        return out.get('reason') if out and out.get('decision') == 'block' else None

    def command(self, *argv, session='cli-a', stdin=None, env=None, cwd=None):
        extra = {'CLAUDE_CODE_SESSION_ID': session} if session else {}
        return subprocess.run([sys.executable, COMMAND, *argv], input=stdin, capture_output=True, text=True,
                              timeout=60, cwd=cwd or self.repo, env=dict(self.env, **extra, **(env or {})))

    def messages(self, session='cli-a'):
        try:
            with open(self.state('sessions', session + '.json')) as fh:
                return json.load(fh)['messages']
        except FileNotFoundError:
            return []


FALSE_CLI = r'''#!PYTHON
import json, os, sys, time, signal, subprocess
home = os.environ['HOME']
argv = sys.argv[1:]
text = sys.stdin.read()
model = argv[argv.index('--model') + 1] if '--model' in argv else ''
with open(os.path.join(home, 'fake-calls.jsonl'), 'a') as fh:
    fh.write(json.dumps({'argv': argv, 'cwd': os.getcwd(), 'listing': os.listdir('.'), 'env': dict(os.environ),
                         'stdin': text, 'model': model, 'at': time.time()}) + '\n')
try:
    with open(os.path.join(home, 'fake.json')) as fh:
        plan = json.load(fh)
except FileNotFoundError:
    plan = {}
time.sleep(plan.get('delay_' + model, plan.get('delay', 0)))
mode = plan.get('mode', 'ok')
if mode == 'hang':
    child = subprocess.Popen(['sleep', '60'])
    with open(os.path.join(home, 'fake-child'), 'w') as fh:
        fh.write(str(child.pid))
    time.sleep(60)
if mode == 'nologin':
    print(json.dumps({'is_error': True, 'result': 'Not logged in'}))
    sys.exit(1)
if mode == 'usage':
    print(json.dumps({'is_error': True, 'result': 'Claude AI usage limit reached'}))
    sys.exit(1)
if mode == 'badjson':
    print('not json at all')
    sys.exit(0)
if mode == 'offschema':
    print(json.dumps({'is_error': False, 'structured_output': {'kind': 'maybe'}, 'total_cost_usd': 0.001}))
    sys.exit(0)
if 'compare' in text.split('\n', 1)[0]:
    answer = plan.get('compare_' + model, {'differences': []})
elif 'settle' in text.split('\n', 1)[0]:
    answer = plan.get('settle', {'differs': False, 'why': ''})
else:
    answer = plan.get(model)
    if isinstance(answer, list):
        count = os.path.join(home, 'fake-count-' + model)
        seen = len(open(count).read()) if os.path.exists(count) else 0
        with open(count, 'a') as fh:
            fh.write('x')
        answer = answer[min(seen, len(answer) - 1)]
    if answer is None:
        answer = {'kind': 'direct', 'stretches': [], 'going_on': False}
print(json.dumps({'is_error': False, 'structured_output': answer, 'total_cost_usd': plan.get('cost', 0.001)}))
'''


class Shipped(Base):
    """MT16 and the time limits of MT1: what an install gives before he switches it on."""

    def test_the_module_is_not_one_of_the_default_ones_and_ships_off(self):
        sys.path.insert(0, str(REPO_ROOT))
        from scripts.toolkit import modules
        self.assertNotIn('message-triage', modules.DEFAULT_MODULES)
        module = modules.load('message-triage')
        self.assertEqual(module.depends, ['core', 'supervision'])
        with open(GLOBAL / 'config/message-triage.json') as fh:
            shipped = json.load(fh)
        self.assertEqual((shipped['enabled'], shipped['mode']), (False, 'observe'))

    def test_installed_and_off_nothing_starts_and_nothing_is_written(self):
        os.remove(self.state('measure.json'))
        shutil.rmtree(os.path.join(self.home, '.claude'))
        self.settings(enabled=False)
        for event in ('UserPromptSubmit', 'PreToolUse', 'PostToolUse', 'Stop'):
            self.assertIsNone(self.hook(event, prompt='rename the button', prompt_id='p1', tool_name='Edit',
                                        tool_input={'file_path': self.repo + '/a.py'}))
        self.assertEqual(self.calls(), [])
        self.assertEqual(os.listdir(self.home), [])

    def test_the_limit_of_each_hook_entry_is_above_the_longest_wait_it_can_make(self):
        with open(GLOBAL / 'settings/hooks.message-triage.json') as fh:
            fragment = json.load(fh)
        limits = {event: min(hook['timeout'] for entry in entries for hook in entry['hooks'])
                  for event, entries in fragment.items()}
        self.assertEqual(set(limits), {'UserPromptSubmit', 'PreToolUse', 'PostToolUse', 'Stop'})
        sys.path.insert(0, str(GLOBAL / 'scripts/lib'))
        try:
            from message_triage import config
        finally:
            sys.path.pop(0)
        self.assertGreater(limits['UserPromptSubmit'], config.MAX_WAIT_S)
        for event in ('PreToolUse', 'PostToolUse', 'Stop'):
            self.assertGreater(limits[event], config.MAX_TOTAL_S)

    def test_a_wait_out_of_range_is_brought_into_it(self):
        sys.path.insert(0, str(GLOBAL / 'scripts/lib'))
        try:
            from message_triage import config
        finally:
            sys.path.pop(0)
        self.settings(wait_s=600, total_s=600)
        os.environ['CLAUDE_TOOLKIT_CONFIG_DIR'] = self.config
        self.addCleanup(os.environ.pop, 'CLAUDE_TOOLKIT_CONFIG_DIR', None)
        cfg = config.load()
        self.assertEqual((cfg['wait_s'], cfg['total_s']), (config.MAX_WAIT_S, config.MAX_TOTAL_S))


if __name__ == '__main__':
    unittest.main()
