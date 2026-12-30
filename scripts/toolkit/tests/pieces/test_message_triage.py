"""message-triage: what each message of the owner is, and that an order is hydrated before the work (MT1 to MT29).

The hook and the command run as processes over a synthetic home, with a false CLI in the place of the judge. All the
messages here are invented."""
from __future__ import annotations

import contextlib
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
        with contextlib.suppress(FileNotFoundError):    # this is him, not a session: what he last chose goes with it
            os.remove(self.switch_record())

    def switch_record(self):
        return os.path.join(self.home, '.claude/state/message-triage-switch.json')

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
        os.chmod(self.state('measure.json'), 0o600)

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

    def prompt(self, text, pid='p1', session='cli-a', arrive=True, **more):
        told = self.says(self.hook('UserPromptSubmit', session, prompt=text, prompt_id=pid, **more))
        if arrive:
            told = '\n'.join(filter(None, (told, self.arrival(session))))
        return told

    def later(self, session='cli-a'):
        """What the session is told at its next call, once the reading is in."""
        return self.says(self.hook('PreToolUse', session, tool_name='Edit',
                                   tool_input={'file_path': os.path.join(self.repo, 'src/app.py')}))

    def arrival(self, session='cli-a', limit=10.0):
        """Wait for the readings under way (no hook waits for them, and most tests are about what comes after), then
        return what the session is told at its next call."""
        end = time.time() + limit
        waiting = [one for one in self.messages(session) if one['status'] == 'judging']
        names = [self.state('jobs', f'{session}.{one["id"]}.result') for one in waiting]
        while time.time() < end and not all(self.reading_done(path) for path in names):
            time.sleep(0.02)
        if not waiting:
            return ''
        return self.says(self.hook('PreToolUse', session, tool_name='Read', tool_input={'file_path': '/dev/null'}))

    def reading_done(self, path):
        try:
            with open(path) as fh:
                return bool(json.load(fh).get('done'))
        except (OSError, ValueError):
            return False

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
by_text = plan.get('by_text') or {}
if by_text and 'classify' in text.split('\n', 1)[0]:
    said = json.loads(text.split('\n', 1)[1])['message']
    plan[model] = next((answer for part, answer in by_text.items() if part in said), None)
if 'compare_by_text' in plan and 'compare' in text.split('\n', 1)[0]:
    said = json.loads(text.split('\n', 1)[1])['literal']
    answer = {'differences': next((found for part, found in plan['compare_by_text'].items() if part in said), [])}
elif 'compare' in text.split('\n', 1)[0]:
    answer = plan.get('compare_' + model, {'differences': []})
elif 'settle' in text.split('\n', 1)[0]:
    answer = plan.get('settle', {'differs': False, 'why': ''})
elif text.split('\n', 1)[0] == 'switch':
    answer = plan.get('switch')          # None is no usable answer: the program's own words decide then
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
        for event in ('PreToolUse', 'PostToolUse', 'Stop'):
            self.assertGreater(limits[event], config.MAX_TOTAL_S)

    def test_a_time_out_of_range_is_brought_into_it(self):
        sys.path.insert(0, str(GLOBAL / 'scripts/lib'))
        try:
            from message_triage import config
        finally:
            sys.path.pop(0)
        self.settings(total_s=600)
        os.environ['CLAUDE_TOOLKIT_CONFIG_DIR'] = self.config
        self.addCleanup(os.environ.pop, 'CLAUDE_TOOLKIT_CONFIG_DIR', None)
        cfg = config.load()
        self.assertEqual(cfg['total_s'], config.MAX_TOTAL_S)


def answer(kind, *stretches, going_on=False):
    return {'kind': kind, 'stretches': list(stretches), 'going_on': going_on}


class Judged(Base):
    """MT1 and MT2 when the message arrives."""

    def test_in_time_the_session_gets_the_kind_and_the_stretches_beside_his_words(self):
        self.judge_says(small=answer('direct', 'rename the button'))
        out = self.hook('UserPromptSubmit', prompt='please rename the button', prompt_id='p1')
        self.assertEqual(set(out), {'hookSpecificOutput'}, 'the hook never blocks or rewrites a message')
        self.assertIn('en lectura', self.says(out))
        told = self.arrival()
        self.assertIn('directo', told)
        self.assertIn('«rename the button»', told)
        self.assertIn('votos', told)                    # MT6: a proposal, the vote decides
        message, = self.messages()
        self.assertEqual((message['text'], message['kind'], message['order']),
                         ('please rename the button', 'direct', True))

    def test_a_slow_judge_lets_the_message_go_and_answers_later(self):
        self.settings(enabled=True, mode='act', total_s=8)
        self.judge_says(small=answer('direct'), delay=3)
        started = time.time()
        told = self.prompt('rename the button', arrive=False)
        self.assertLess(time.time() - started, 2.5)
        self.assertIn('en lectura', told)
        self.assertIn('orden', told)
        self.arrival()
        self.prompt('and one more thing', pid='p2')
        self.assertEqual(self.messages()[0]['kind'], 'direct')

    def test_a_judge_that_cannot_answer_leaves_an_order_and_a_cause_without_words(self):
        for mode in ('nologin', 'usage', 'badjson', 'offschema', 'missing'):
            if mode == 'missing':
                os.remove(os.path.join(self.bin, 'claude'))
            self.judge_says(mode=mode)
            session = f'cli-{mode}'
            told = self.prompt('rename the zorblat button', session=session) + self.later(session)
            self.assertIn('Sin juzgar', told, mode)
            message, = self.messages(session)
            self.assertEqual((message['order'], message['status']), (True, 'not-judged'), mode)
            self.assertTrue(message['cause'], mode)
        logs = ''.join(self.read(path) for path in glob.glob(self.state('log', '*')))
        self.assertIn('not logged in', logs)
        self.assertNotIn('zorblat', logs)

    def test_a_hung_judge_is_ended_with_what_it_started(self):
        self.settings(enabled=True, mode='act', total_s=2)
        self.judge_says(mode='hang')
        self.prompt('rename the button')
        time.sleep(2.5)
        with open(os.path.join(self.home, 'fake-child')) as fh:
            child = int(fh.read())
        for _ in range(30):
            try:
                with open(f'/proc/{child}/stat') as fh:
                    if fh.read().rsplit(') ', 1)[1].startswith('Z'):
                        return
            except FileNotFoundError:
                return
            time.sleep(0.1)
        self.fail('the process the judge started is still alive')

    def test_no_known_mark_of_the_app_is_judged(self):
        for n, text in enumerate((
                '<scheduled-task name="x">wake</scheduled-task>', '<task-notification>done</task-notification>',
                '<agent-message from="a">report</agent-message>', 'Another Claude session sent a message: hi',
                'This session is being continued from a previous conversation that ran out', '/compact', '/clear')):
            self.assertEqual(self.prompt(text, pid=f'p{n}'), '', text)
        self.assertEqual(self.calls(), [])

    def test_any_other_prompt_is_judged_and_told_as_not_confirmed_as_his(self):
        self.assertIn('sin confirmar que sea suyo', self.prompt('<brand-new-mark>wake up</brand-new-mark>'))
        self.assertEqual(self.messages()[0]['sender'], 'pending')

    def test_nothing_happens_outside_the_skill_or_in_a_subagent_or_a_headless_run(self):
        other = self.repository('other')
        self.assertEqual(self.prompt('rename the button', cwd=other), '')
        self.assertEqual(self.prompt('rename the button', agent_id='a1'), '')
        self.assertIsNone(self.hook('UserPromptSubmit', env={'CLAUDE_CODE_ENTRYPOINT': 'sdk-cli'},
                                    prompt='rename the button', prompt_id='p1'))
        self.assertEqual(self.calls(), [])

    def test_a_project_without_a_lock_counts_when_a_session_loaded_the_skill(self):
        other = self.repository('other')
        self.write(os.path.join(self.home, '.claude/skills/multiagente/SKILL.md'), '---\nname: multiagente\n---\n')
        gate = str(GLOBAL / 'hooks/supervised-skills-gate')
        subprocess.run([sys.executable, gate], check=True, capture_output=True, timeout=60, env=self.env, input=json.dumps(
            {'hook_event_name': 'PostToolUse', 'session_id': 'cli-m', 'cwd': other, 'tool_name': 'Skill',
             'tool_input': {'skill': 'multiagente'}, 'tool_response': {'success': True}}), text=True)
        self.assertNotEqual(self.prompt('rename the button', cwd=other), '')
        self.assertEqual(len(self.calls()), 1)

    def test_a_command_of_a_skill_is_judged_by_the_text_behind_it(self):
        self.write(os.path.join(self.home, '.claude/skills/multiagente/SKILL.md'), '---\nname: multiagente\n---\n')
        self.assertEqual(self.prompt('/multiagente'), '')
        self.assertEqual(self.calls(), [])
        self.prompt('/multiagente rename the button', pid='p2')
        sent = json.loads(self.calls()[0]['stdin'].split('\n', 1)[1])
        self.assertEqual(sent['message'], 'rename the button')


class TheCall(Base):
    """MT24."""

    def test_what_a_model_is_started_with(self):
        self.hook('UserPromptSubmit', prompt='rename the zorblat button', prompt_id='p1',
                  env={'ANTHROPIC_API_KEY': 'k', 'CLAUDE_CODE_SESSION_ID': 'cli-a', 'SOME_VARIABLE': 'x',
                       'LANG': 'es_ES.UTF-8'})
        self.arrival()
        call = self.calls()[0]
        argv = call['argv']
        for flag in ('-p', '--safe-mode', '--strict-mcp-config', '--no-session-persistence', '--json-schema',
                     '--system-prompt'):
            self.assertIn(flag, argv)
        self.assertEqual(argv[argv.index('--tools') + 1], '')
        self.assertEqual(argv[argv.index('--model') + 1], SMALL)
        self.assertNotIn('zorblat', ' '.join(argv))
        self.assertIn('zorblat', call['stdin'])
        self.assertEqual(call['listing'], [])
        self.assertEqual(stat.S_IMODE(os.stat(call['cwd']).st_mode), 0o700)
        allowed = {'HOME', 'PATH', 'LANG', 'CLAUDE_CONFIG_DIR', 'MESSAGE_TRIAGE_JUDGE',
                   'CLAUDE_CODE_DISABLE_ADVISOR_TOOL', 'LC_CTYPE'}   # the last one is set by the false CLI's Python
        self.assertLessEqual(set(call['env']), allowed)
        self.assertEqual(call['env']['CLAUDE_CODE_DISABLE_ADVISOR_TOOL'], '1')

    def test_the_judge_does_not_judge_itself(self):
        token = 'a' * 32
        self.write(self.state('judge-tokens', token), '')
        self.assertIsNone(self.hook('UserPromptSubmit', prompt='x', prompt_id='p1', env={'MESSAGE_TRIAGE_JUDGE': token}))
        self.assertEqual((self.calls(), self.messages()), ([], []))
        self.prompt('x', pid='p2', env={'MESSAGE_TRIAGE_JUDGE': token})           # the token is spent
        self.assertEqual(len(self.messages()), 1)


class Chain(Base):
    """MT3, MT4, MT5, MT15 and MT22: what two recorded answers make of a message."""

    def judged(self, text, small, strong=None, session='cli-a', pid='p1'):
        self.judge_says(small=small, strong=strong)
        told = self.prompt(text, pid=pid, session=session)
        return told, self.messages(session)[-1]

    def test_talk_needs_both_models_and_says_to_start_no_work(self):
        told, message = self.judged('the build felt slow yesterday', answer('conversation'), answer('conversation'))
        self.assertEqual((message['kind'], message['order'], message['confirmed']), ('conversation', False, True))
        self.assertIn('ninguna orden', told)
        self.assertEqual([call['model'] for call in self.calls()], [SMALL, STRONG])

    def test_a_disagreement_is_an_order(self):
        for n, strong in enumerate((answer('direct', 'wake it up'), answer('doubtful'), {'kind': 'nonsense'})):
            session = f'cli-{n}'
            self.judged('wake it up', answer('conversation'), strong, session=session)
            self.assertTrue(self.messages(session)[0]['order'], strong)

    def test_a_doubt_of_the_small_model_is_not_cleared_by_one_yes(self):
        _, message = self.judged('hmm that thing', answer('doubtful'), answer('conversation'))
        self.assertTrue(message['order'])

    def test_a_short_order_is_direct_and_needs_one_model(self):
        _, message = self.judged('wake it up', answer('direct', 'wake it up'))
        self.assertEqual((message['kind'], len(self.calls())), ('direct', 1))

    def test_a_note_to_keep_is_direct(self):
        _, message = self.judged('write down that the visit is on Monday',
                                 answer('direct', 'write down that the visit is on Monday'))
        self.assertEqual(message['kind'], 'direct')

    def test_a_stretch_that_is_not_in_the_message_is_dropped(self):
        _, message = self.judged('make the header blue', answer('direct', 'make the header dark blue'))
        self.assertEqual(message['stretches'], ['make the header blue'])
        _, message = self.judged('I like it. Add an export and  make it RED',
                                 answer('feature', 'add an export', 'make it red', 'delete everything'), session='cli-b')
        self.assertEqual((message['stretches'], message['kind']), (['add an export', 'make it red'], 'feature'))

    def test_the_judge_gets_the_conversation_as_data(self):
        self.human('could we have a weekly report?', 'p0', ago=60)
        self.answered('I can add a weekly report that lists the totals. Shall I?', ago=50)
        self.human('<task-notification>x</task-notification>', 'p00', origin='task-notification', ago=40)
        self.judge_says(small=answer('direct', 'yes'))
        self.prompt('yes')
        sent = json.loads(self.calls()[0]['stdin'].split('\n', 1)[1])
        self.assertEqual(sent['message'], 'yes')
        self.assertIn('weekly report that lists', sent['last_answer_of_the_assistant'])
        self.assertEqual(sent['earlier_messages_of_the_developer'], ['could we have a weekly report?'])

    def test_the_first_message_of_a_session_goes_alone(self):
        self.prompt('rename the button')
        sent = json.loads(self.calls()[0]['stdin'].split('\n', 1)[1])
        self.assertEqual((sent['earlier_messages_of_the_developer'], sent['last_answer_of_the_assistant']), ([], ''))

    def test_an_image_alone_is_an_order_and_asks_no_model(self):
        told = self.prompt('')
        self.assertEqual(self.calls(), [])
        message, = self.messages()
        self.assertEqual((message['order'], message['stretches']), (True, ['image']))
        self.assertIn('«image»', told)

    def test_go_on_with_nothing_accepted_is_an_order_and_asks_no_model(self):
        _, message = self.judged('sigue', answer('conversation'))
        self.assertEqual((message['order'], message['going_on'], self.calls()), (True, False, []))


class GoingOn(Base):
    """MT15, with an accepted version open."""

    def setUp(self):
        super().setUp()
        self.prompt('sigue', pid='p0')
        message, = self.messages()
        done = self.command('hydrate', message['id'], stdin=json.dumps({'requirements': [
            {'quote': 'sigue', 'requirement': 'the work goes on', 'check': 'its test passes', 'given': 'open work',
             'when': 'the session goes on', 'then': 'its test passes'}]}))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        os.remove(os.path.join(self.home, 'fake-calls.jsonl')) if self.calls() else None

    def test_the_closed_list_needs_no_model(self):
        told = self.prompt('continúa')
        self.assertEqual((self.messages()[-1]['going_on'], self.messages()[-1]['order'], self.calls()),
                         (True, False, []))
        self.assertIn('sin versión nueva', told)

    def test_a_yes_is_left_to_the_two_models(self):
        for n, (strong, going) in enumerate(((answer('direct', 'yes'), False), (answer('direct', going_on=True), True))):
            self.judge_says(small=answer('direct', going_on=True), strong=strong)
            self.prompt('yes', pid=f'y{n}')
            message = self.messages()[-1]
            self.assertEqual((message['going_on'], message['order']), (going, not going), strong)

    def test_one_cheap_yes_is_not_enough_to_go_on(self):
        self.judge_says(small=answer('direct', going_on=True), strong={'kind': 'broken'})
        self.prompt('and the same as before')
        self.assertEqual((self.messages()[-1]['going_on'], self.messages()[-1]['order']), (False, True))


class Bounds(Base):
    """MT20."""

    def test_past_the_bound_of_the_day_no_model_is_called_and_it_is_said_once(self):
        self.settings(enabled=True, mode='act', max_usd_per_day=0.0005)
        self.prompt('rename the button')
        first = self.prompt('rename the other button', pid='p2')
        second = self.prompt('and the third', pid='p3')
        self.assertEqual(len(self.calls()), 1)
        self.assertIn('tope del día', first)
        self.assertNotIn('tope del día', second)
        self.assertTrue(self.messages()[-1]['order'])

    def test_in_an_episode_of_the_reserve_provider_nothing_goes_to_the_plan(self):
        fallback = os.path.join(self.tmp, 'fallback-mode')
        self.write(fallback, '')
        self.write(os.path.join(self.tmp, 'fb', 'state.json'),
                   {'mode': 'fallback', 'episode': 1, 'written_at': time.time()})
        self.hook('UserPromptSubmit', prompt='rename the button', prompt_id='p1',
                  env={'SUPERVISOR_FALLBACK_MODE': fallback, 'FALLBACK_MODE_HOME': os.path.join(self.tmp, 'fb')})
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.messages()[0]['status'], 'not-judged')

    def test_at_most_three_judges_at_once(self):
        self.settings(enabled=True, mode='act', total_s=10)
        self.judge_says(delay=3)
        for n in range(4):
            self.prompt('rename the button', session=f'cli-{n}', arrive=False)
        time.sleep(1.5)
        self.assertEqual(len(self.calls()), 3)

VOICE = '<system-reminder>\nThe next line came from a voice call.\n</system-reminder>\n'


class Ordered(Base):
    """A judged order of the session `cli-a`, with its record in the transcript."""

    TEXT = 'make the header blue, add an export button and tell me why the build was slow'
    STRETCHES = ('make the header blue', 'add an export button', 'tell me why the build was slow')

    def order(self, text=None, stretches=None, pid='p1', record=None, session='cli-a'):
        text = text or self.TEXT
        self.judge_says(small=answer('direct', *(stretches or self.STRETCHES)))
        self.prompt(text, pid=pid, session=session)
        self.human(record or text, pid, session=session)
        return self.messages(session)[-1]['id']

    def version(self, *quotes, **more):
        return dict({'requirements': [{'quote': q, 'requirement': f'it does: {q}', 'check': 'a test says so',
                                       'given': 'the page as it is', 'when': 'he opens it', 'then': f'it does: {q}'}
                                      for q in quotes]}, **more)

    def hydrate(self, mid, version, session='cli-a'):
        done = self.command('hydrate', mid, stdin=json.dumps(version), session=session)
        return done.returncode, done.stdout + done.stderr


class Versions(Ordered):
    """MT7 and MT8: what the program alone accepts and refuses."""

    def test_a_small_order_takes_one_requirement_and_its_check(self):
        mid = self.order('change the title', ['change the title'])
        code, out = self.hydrate(mid, self.version('change the title'))
        self.assertEqual(code, 0, out)
        self.assertIn('change the title', out)
        self.assertTrue(self.messages()[0]['version'])

    def test_a_requirement_without_a_check_is_refused_and_named(self):
        mid = self.order('change the title', ['change the title'])
        code, out = self.hydrate(mid, {'requirements': [{'quote': 'change the title', 'requirement': 'new title'}]})
        self.assertEqual(code, 1)
        self.assertIn('«new title» no tiene comprobación', out)
        self.assertNotIn('version', self.messages()[0])

    def test_a_request_left_out_is_refused_and_shown(self):
        mid = self.order()
        code, out = self.hydrate(mid, self.version(*self.STRETCHES[:2]))
        self.assertEqual(code, 1)
        self.assertIn('«tell me why the build was slow»', out)
        code, out = self.hydrate(mid, self.version(*self.STRETCHES[:2], not_done=[
            {'quote': self.STRETCHES[2], 'why': 'no access to the logs'}]))
        self.assertEqual(code, 0, out)

    def test_words_he_did_not_say_are_refused(self):
        mid = self.order('change the title', ['change the title'])
        code, out = self.hydrate(mid, self.version('change the title', 'and delete the footer'))
        self.assertEqual(code, 1)
        self.assertIn('and delete the footer', out)

    def test_a_word_heard_wrong_is_named_as_a_doubt(self):
        mid = self.order('make the hader blue', ['make the hader blue'])
        code, out = self.hydrate(mid, self.version('make the hader blue', doubts=[
            {'quote': 'hader', 'assumed': 'header'}]))
        self.assertEqual(code, 0, out)

    def test_a_change_of_openspec_has_to_exist(self):
        mid = self.order('add an export button', ['add an export button'])
        code, out = self.hydrate(mid, self.version('add an export button', change='add-export'))
        self.assertEqual(code, 1)
        self.assertIn('add-export', out)
        self.write(os.path.join(self.repo, 'openspec/changes/add-export/proposal.md'), '# x\n> add an export button\n')
        code, out = self.hydrate(mid, self.version('add an export button', change='add-export'))
        self.assertEqual(code, 0, out)

    def test_with_no_model_at_all_a_complete_version_is_accepted_as_not_compared(self):
        mid = self.order('change the title', ['change the title'])
        self.settings(enabled=True, mode='act', max_usd_per_day=0)
        code, out = self.hydrate(mid, self.version('change the title'))
        self.assertEqual(code, 0, out)
        self.assertEqual(self.messages()[0]['compared'], 'not compared')
        self.assertEqual(len(self.calls()), 1)


class Comparison(Ordered):
    """MT9: another one compares, and his words win. MT20: five calls for a message at most."""

    DIFFERENCE = {'what': 'changed', 'literal': 'tell me what would happen', 'version': 'do it'}

    def setUp(self):
        super().setUp()
        self.mid = self.order('tell me what would happen', ['tell me what would happen'])

    def says_compare(self, *differences, **more):
        self.judge_says(**dict({'compare_' + SMALL: {'differences': list(differences)}}, **more))

    def test_a_difference_shows_both_stretches_and_that_his_words_win(self):
        self.says_compare(self.DIFFERENCE)
        code, out = self.hydrate(self.mid, self.version('tell me what would happen'))
        self.assertEqual(code, 0, out)
        for piece in ('«tell me what would happen»', '«do it»', 'sus palabras mandan', f'answered {self.mid}'):
            self.assertIn(piece, out)
        call = self.calls()[-1]
        self.assertEqual((call['model'], call['stdin'].split('\n')[0]), (SMALL, 'compare'))
        self.assertIn('tell me what would happen', call['stdin'])
        self.assertEqual(self.messages()[0]['compared'], 'differs')

    def test_an_addition_is_listed_and_a_faithful_version_is_not_questioned(self):
        self.says_compare({'what': 'added', 'literal': '', 'version': 'and send a mail'})
        _, out = self.hydrate(self.mid, self.version('tell me what would happen'))
        self.assertIn('añadido', out)
        self.says_compare()
        _, out = self.hydrate(self.mid, self.version('tell me what would happen'))
        self.assertNotIn('Diferencias', out)
        self.assertEqual(self.messages()[0]['compared'], 'same')

    def test_an_answer_goes_to_the_strong_model_and_what_stays_different_is_listed(self):
        self.says_compare(self.DIFFERENCE, settle={'differs': True, 'why': 'it still acts'})
        self.hydrate(self.mid, self.version('tell me what would happen'))
        done = self.command('answered', self.mid, '--why', 'doing it shows what happens')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('sigue sus palabras literales', done.stdout)
        self.assertEqual(self.calls()[-1]['model'], STRONG)
        self.assertIn('doing it shows what happens', self.calls()[-1]['stdin'])
        self.assertEqual(self.messages()[0]['compared'], 'still differs')

    def test_at_most_five_calls_for_one_message(self):
        self.says_compare(self.DIFFERENCE, settle={'differs': True, 'why': 'x'})
        for _ in range(4):
            self.hydrate(self.mid, self.version('tell me what would happen'))
            self.command('answered', self.mid, '--why', 'no')
        self.assertEqual(len(self.calls()), 5)

    def test_to_give_the_order_to_another_session_the_words_and_the_version_come_together(self):
        self.says_compare()
        self.hydrate(self.mid, self.version('tell me what would happen'))
        out = self.command('show', self.mid).stdout
        for piece in (self.mid, 'tell me what would happen', 'it does: tell me what would happen'):
            self.assertIn(piece, out)


class Shown(Ordered):
    """MT12: what was understood, shown to him when the order came by voice."""

    def accepted(self, record=None, **settings):
        self.settings(enabled=True, mode='act', **settings)
        mid = self.order('change the title', ['change the title'], record=record)
        _, out = self.hydrate(mid, self.version('change the title'))
        return out

    def test_by_voice_it_asks_for_up_to_three_lines_without_waiting(self):
        out = self.accepted(VOICE + 'change the title')
        self.assertIn('tres líneas', out)
        self.assertIn('sin esperar', out)
        self.assertTrue(self.messages()[0]['voice'])

    def test_by_voice_with_a_reason_asks_for_the_same(self):
        mid = self.order('change the title', ['change the title'], record=VOICE + 'change the title')
        out = self.command('reason', mid, '--why', 'it is already so').stdout
        self.assertIn('tres líneas', out)

    def test_typed_asks_for_none_and_never_is_never_and_always_is_always(self):
        self.assertNotIn('tres líneas', self.accepted())
        self.assertNotIn('tres líneas', self.accepted(VOICE + 'change the title', show_understanding='never'))
        self.assertIn('tres líneas', self.accepted(show_understanding='always'))


class Turn(Ordered):
    """The helpers of the holds."""

    TITLE = 'change the title'

    def ordered(self, pid='p1', text=None, **more):
        return self.order(text or self.TITLE, [text or self.TITLE], pid=pid, **more)

    def prompt_of_talk(self, pid):
        self.judge_says(small=answer('conversation'), strong=answer('conversation'))
        told = self.prompt('thanks', pid=pid)
        self.human('thanks', pid)
        return told


class Holds(Turn):
    """MT10 and MT28: no change until a version or a reason."""

    def test_straight_to_the_code_is_denied_each_time(self):
        mid = self.ordered()
        for _ in range(4):
            reason = self.tool()
            self.assertIsNotNone(reason)
        for piece in (mid, f'hydrate {mid}', f'reason {mid}', f'{mid}.version.json', f'{mid}.reason.txt'):
            self.assertIn(piece, reason)

    def test_the_version_opens_it(self):
        mid = self.ordered()
        self.assertIsNotNone(self.tool())
        self.judge_says(mode='nologin')
        self.hydrate(mid, self.version(self.TITLE))
        self.assertIsNone(self.tool())

    def test_a_reason_opens_it_with_everything_down(self):
        mid = self.ordered()
        self.settings(enabled=True, mode='act', max_usd_per_day=0)
        os.remove(os.path.join(self.bin, 'claude'))
        self.assertEqual(self.command('reason', mid, '--why', 'it is already so').returncode, 0)
        self.assertIsNone(self.tool())
        self.assertEqual(self.messages()[0]['reason'], 'it is already so')

    def test_a_file_in_the_scratch_folder_counts_the_same(self):
        mid = self.ordered()
        reason = self.tool()
        drop = os.path.join(self.pad, 'message-triage', f'{mid}.reason.txt')
        self.assertIn(drop, reason)
        self.assertIsNone(self.tool('Write', tool_input={'file_path': drop}))
        self.write(drop, 'it was talk')
        self.assertIsNone(self.tool())
        self.end()                      # held for the vote of the product that changed under a reason (MT14)
        self.end(active=True)
        mid = self.ordered('p2', 'change the footer')
        drop = os.path.join(self.pad, 'message-triage', f'{mid}.version.json')
        self.write(drop, {'requirements': [{'quote': 'change the footer', 'requirement': 'new footer'}]})
        self.assertIn('no tiene comprobación', self.tool())
        self.write(drop, self.version('change the footer'))
        self.assertIsNone(self.tool())

    def test_one_reason_for_one_order(self):
        first = self.ordered()
        second = self.ordered('p2', 'change the footer')
        self.end()
        self.end(active=True)           # the turn is over: the one of its middle is held from now on
        self.command('reason', first, '--why', 'already so')
        self.assertIn(second, self.tool())

    def test_what_counts_as_an_acting_call(self):
        self.ordered()
        for name, given in (
                ('Write', {'file_path': os.path.join(self.repo, 'notes.md')}),
                ('NotebookEdit', {'notebook_path': os.path.join(self.repo, 'x.ipynb')}),
                ('Bash', {'command': 'echo x > src.txt'}), ('Bash', {'command': 'git commit -am "x"'}),
                ('Monitor', {'command': 'date >> log.txt'}),
                ('mcp__ccd_session__start_session', {'prompt': 'do it', 'title': 't'}),
                ('mcp__ccd_session__hand_off_to_session', {'remaining_plan': 'do it', 'title': 't'})):
            self.assertIsNotNone(self.tool(name, tool_input=given), (name, given))

    def test_looking_first_and_the_paths_that_are_not_the_product_pass(self):
        self.ordered()
        for name, given in (
                ('Read', {'file_path': os.path.join(self.repo, 'a.py')}), ('Bash', {'command': 'git status && ls'}),
                ('Bash', {'command': 'grep -rn title . > /dev/null 2>&1'}), ('AskUserQuestion', {}), ('Skill', {'skill': 'html'}),
                ('mcp__ccd_session_mgmt__send_message', {'session_id': 'x', 'message': 'go'}),
                ('Write', {'file_path': os.path.join(self.repo, 'openspec/changes/x/proposal.md')}),
                ('Write', {'file_path': os.path.join(self.pad, 'v.json')}),
                ('Bash', {'command': f'echo x > {self.pad}/v.json'}),
                ('Bash', {'command': 'message-triage show m1'})):
            self.assertIsNone(self.tool(name, tool_input=given), (name, given))
        for name, given in (('Bash', {'command': 'python3 -m unittest x > /dev/null 2>&1'}),
                            ('Agent', {'prompt': 'look'})):
            self.assertIsNotNone(self.tool(name, tool_input=given), (name, given))   # either can change anything

    def test_subagents_launched_after_the_order_are_held_and_the_others_are_not(self):
        self.record({'type': 'user', 'message': {'role': 'user', 'content': 'x'}}, session='cli-a/subagents/agent-old',
                    ago=600)
        self.ordered()
        time.sleep(1.1)
        self.record({'type': 'user', 'message': {'role': 'user', 'content': 'x'}}, session='cli-a/subagents/agent-new')
        self.assertIsNotNone(self.tool(agent_id='new'))
        self.assertIsNone(self.tool(agent_id='old'))
        self.assertIsNone(self.tool(agent_id='unseen'))

    def test_a_change_is_held_while_the_reading_is_under_way(self):
        self.settings(enabled=True, mode='act', total_s=10)
        self.judge_says(small=answer('conversation'), strong=answer('conversation'), delay=2)
        self.prompt('the build felt slow', arrive=False)
        self.human('the build felt slow', 'p1')
        started = time.time()
        self.assertIsNotNone(self.tool())
        self.assertLess(time.time() - started, 1.5)
        self.arrival()
        self.assertIsNone(self.tool())
        self.assertEqual(self.messages()[0]['kind'], 'conversation')

    def test_left_from_the_turn_before_it_is_asked_at_the_next_change(self):
        first = self.ordered()
        self.assertIsNotNone(self.end())
        self.assertIsNone(self.end(active=True))
        told = self.prompt_of_talk('p2')
        self.assertIn(first, told)
        self.assertIn(first, self.tool())


class NeverHeld(Turn):
    """MT13."""

    def test_an_order_that_arrives_in_the_middle_of_a_turn_denies_nothing(self):
        mid = self.ordered()
        self.hydrate(mid, self.version(self.TITLE))
        self.judge_says(small=answer('direct', 'change the footer'))
        self.prompt('change the footer', pid='p1')
        self.queued('change the footer')
        self.assertIsNone(self.tool())
        self.assertIn(self.messages()[-1]['id'], self.end())

    def test_merge_push_and_deploy_and_a_repository_in_the_middle_of_one(self):
        self.ordered()
        for command in ('git merge origin/main', 'git push origin HEAD 2>&1 | tail -3', 'make deploy',
                        './scripts/deploy.sh > deploy.log', 'git rebase --continue'):
            self.assertIsNone(self.tool('Bash', tool_input={'command': command}), command)
        for command in ('git commit -am x && git push origin HEAD', 'make deploy > src/app.py'):
            self.assertIsNotNone(self.tool('Bash', tool_input={'command': command}), command)
        self.write(os.path.join(self.repo, '.git/MERGE_HEAD'), 'x\n')
        self.assertIsNone(self.tool())
        self.assertIsNone(self.tool('Bash', tool_input={'command': 'git commit -am resolved'}))
        self.assertIsNone(self.end())

    def test_a_damaged_record_an_unwritable_state_and_a_broken_library_hold_nothing(self):
        self.ordered()
        self.write(self.state('sessions', 'cli-a.json'), '{not json')
        self.assertIsNone(self.tool())
        self.assertIsNone(self.end())
        self.ordered('p2')
        # a folder where the lock file goes: nothing can be written there, for any user (root ignores a chmod)
        lock = self.state('session-cli-a.lock')
        with contextlib.suppress(FileNotFoundError):
            os.remove(lock)
        os.mkdir(lock)
        self.assertIsNone(self.tool())
        self.assertIsNone(self.end())
        self.assertIn('IsADirectoryError', ''.join(self.read(p) for p in glob.glob(self.state('log', '*'))))

    def test_observe_and_a_model_without_a_measure_tell_and_hold_nothing(self):
        for settings in ({'mode': 'observe'}, {'mode': 'act', 'models': [SMALL, 'claude-other-1']}):
            self.settings(enabled=True, **settings)
            session = 'cli-' + str(len(settings))
            self.judge_says(small=answer('direct', self.TITLE))
            self.assertEqual(self.prompt(self.TITLE, session=session), '')
            self.human(self.TITLE, 'p1', session=session)
            self.assertIsNone(self.tool(session=session))
            self.assertIsNone(self.end(session=session))
            logs = ''.join(self.read(p) for p in glob.glob(self.state('log', '*')))
            self.assertIn('would hold', logs)


class Ending(Turn):
    """MT11."""

    def test_an_end_with_words_is_held_once_and_names_every_order(self):
        first = self.ordered()
        second = self.ordered('p2', 'change the footer')
        reason = self.end()
        for piece in (first, second, '«change the title»', 'hydrate', 'reason'):
            self.assertIn(piece, reason)
        self.assertIsNone(self.end(active=True))
        self.assertIsNone(self.end())

    def test_an_order_still_being_read_holds_the_end_once(self):
        self.settings(enabled=True, mode='act', total_s=10)
        self.judge_says(small=answer('direct', 'wake it up'), delay=3)
        self.assertIn('en lectura', self.prompt('wake it up', arrive=False))
        self.human('wake it up', 'p1')
        started = time.time()
        self.assertIn('wake it up', self.end())
        self.assertLess(time.time() - started, 2.0)
        self.assertIsNone(self.end(active=True))

    def test_a_reason_that_takes_it_back_or_says_it_was_talk_lets_it_end(self):
        mid = self.ordered()
        self.command('reason', mid, '--why', 'it asked for nothing')
        self.assertIsNone(self.end())
        self.assertEqual(self.messages()[0]['kind'], 'direct')

    def test_talk_holds_nothing(self):
        self.judge_says(small=answer('conversation'), strong=answer('conversation'))
        self.prompt('the build felt slow')
        self.human('the build felt slow', 'p1')
        self.assertIsNone(self.end())
        self.assertIsNone(self.tool())


class Senders(Turn):
    """MT2: what the transcript says of who sent it."""

    def test_another_origin_is_dropped_and_the_session_told(self):
        self.judge_says(small=answer('direct', 'wake up'))
        self.prompt('<brand-new-mark>wake up</brand-new-mark>')
        self.human('<brand-new-mark>wake up</brand-new-mark>', 'p1', origin='task-notification')
        out = self.hook('PreToolUse', tool_name='Edit', tool_input={'file_path': os.path.join(self.repo, 'a.py')})
        self.assertIn('no aplica', self.says(out))
        self.assertNotEqual(out['hookSpecificOutput'].get('permissionDecision'), 'deny')
        self.assertEqual(self.messages(), [])
        self.assertIn('<brand-new-mark', ''.join(self.read(p) for p in glob.glob(self.state('log', '*'))))

    def test_his_message_that_begins_with_a_mark_is_judged_at_the_first_acting_call(self):
        self.judge_says(small=answer('direct', 'fix this'))
        text = '<task-notification>copied</task-notification> fix this'
        self.assertEqual(self.prompt(text), '')
        self.human(text, 'p1')
        self.assertIsNotNone(self.tool())
        self.assertEqual(self.messages()[0]['sender'], 'his')

    def test_with_no_record_or_no_origin_it_counts_as_an_order(self):
        self.judge_says(small=answer('direct', self.TITLE))
        self.prompt(self.TITLE)
        self.assertIsNotNone(self.tool())
        self.human(self.TITLE, 'p1', origin=None)
        self.assertIsNotNone(self.tool())
        self.assertIsNotNone(self.end())
        self.assertEqual(self.messages()[0]['sender'], 'unknown')

    def test_a_message_in_the_middle_is_found_by_its_text_and_a_different_text_is_not(self):
        mid = self.ordered()
        self.hydrate(mid, self.version(self.TITLE))
        self.judge_says(small=answer('direct', 'change the footer'))
        self.prompt('change the footer', pid='p1')
        self.queued('change the footer, please')
        self.assertIn('change the footer', self.end())
        self.assertIsNone(self.end(active=True))
        self.assertEqual(self.messages()[-1]['sender'], 'unknown')


class Dialogs(Turn):
    """MT23."""

    def dialog(self, answers, session='cli-a'):
        questions = [{'question': 'What next?', 'options': [{'label': 'Add the export'}, {'label': 'Stop here'}]}]
        return self.says(self.hook('PostToolUse', session, tool_name='AskUserQuestion',
                                   tool_input={'questions': questions}, prompt_id='p1',
                                   tool_response={'questions': questions, 'answers': answers}))

    def test_an_answer_is_judged_with_its_question_and_asked_for_at_the_end(self):
        self.judge_says(small=answer('direct', 'Add the export'))
        told = self.dialog({'What next?': 'Add the export'}) + self.arrival()
        self.assertIn('«Add the export»', told)
        message, = self.messages()
        self.assertEqual((message['via'], message['sender'], message['order']), ('dialog', 'his', True))
        self.assertIn('What next?', json.loads(self.calls()[0]['stdin'].split('\n', 1)[1])
                      ['last_answer_of_the_assistant'])
        self.assertIsNone(self.tool())
        self.assertIn(message['id'], self.end())

    def test_a_dismissed_dialog_records_nothing(self):
        self.dialog({})
        self.assertEqual((self.messages(), self.calls()), ([], []))

    def test_the_message_that_loads_the_skill_is_judged_when_it_is_loaded(self):
        other = self.repository('other')
        self.assertEqual(self.prompt('supervise this and rename it', cwd=other), '')
        self.human('supervise this and rename it', 'p1')
        self.judge_says(small=answer('direct', 'rename it'))
        told = self.says(self.hook('PostToolUse', cwd=other, tool_name='Skill', prompt_id='p1',
                                   tool_input={'skill': 'supervisa-sesiones'}, tool_response={'success': True}))
        told += self.arrival()
        self.assertIn('«rename it»', told)
        self.assertEqual(self.messages()[0]['sender'], 'his')
        self.hook('PostToolUse', cwd=other, tool_name='Skill', prompt_id='p1',
                  tool_input={'skill': 'supervisa-sesiones'}, tool_response={'success': True})
        self.assertEqual(len(self.messages()), 1)


class Voting(Turn):
    """What the tests of the vote share."""

    def brief(self, mid, *args):
        done = self.command('brief', mid, *args)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.rstrip('\n')

    def launch(self, name, brief, session='cli-a'):
        """The agent is started with the tool, as the app does: the hook sees the call, and the agent says which it was."""
        self.assertIsNone(self.tool('Agent', session, tool_input={'prompt': brief, 'subagent_type': 'general-purpose',
                                                                 'description': 'vote'}, tool_use_id=f'toolu_{name}'))
        self.write(os.path.join(self.projects, 'demo', session, 'subagents', f'agent-{name}.meta.json'),
                   {'agentType': 'general-purpose', 'toolUseId': f'toolu_{name}'})

    def voter(self, name, brief, says, session='cli-a', launched=True):
        folder = f'{session}/subagents/agent-{name}'
        if launched:
            self.launch(name, brief, session)
        self.record({'type': 'user', 'message': {'role': 'user', 'content': brief}}, session=folder)
        self.record({'type': 'assistant', 'message': {'role': 'assistant', 'content': [
            {'type': 'text', 'text': f'because.\nVOTE: {says}'}]}}, session=folder)
        time.sleep(0.01)

    def as_(self, role, **more):
        return self.version(self.TITLE, **dict({'as': role}, **more))

    def product(self, name='src/app.py'):
        given = {'file_path': os.path.join(self.repo, name)}
        self.assertIsNone(self.tool('Write', tool_input=given), name)

    def last(self):
        return self.messages()[-1]


class Votes(Voting):
    """MT29, and MT7 for a voted feature."""

    def test_the_brief_is_fixed_and_the_same_when_asked_again(self):
        mid = self.ordered()
        brief = self.brief(mid)
        for piece in (self.TITLE, 'VOTE: direct', 'VOTE: feature', '3'):
            self.assertIn(piece, brief)
        self.assertNotIn('judge', brief.lower())
        self.assertEqual(self.brief(mid, '--agents', '5'), brief)

    def test_two_against_one_is_accepted_with_the_agents_that_voted(self):
        mid = self.ordered()
        brief = self.brief(mid)
        for name, says in (('a', 'direct'), ('b', 'feature'), ('c', 'direct')):
            self.voter(name, brief, says)
        code, out = self.hydrate(mid, self.as_('direct'))
        self.assertEqual(code, 0, out)
        self.assertEqual((self.last()['role'], self.last()['role_from'], sorted(self.last()['voters'])),
                         ('direct', 'vote', ['agent-a', 'agent-b', 'agent-c']))

    def test_votes_that_nobody_cast_leave_it_a_feature_by_default(self):
        mid = self.ordered()
        code, out = self.hydrate(mid, self.as_('direct'))
        self.assertEqual(code, 0, out)
        self.assertEqual(self.last()['role'], 'feature by default')
        self.assertIn('feature por defecto', out)

    def test_a_brief_with_one_sentence_more_counts_for_nothing(self):
        mid = self.ordered()
        brief = self.brief(mid)
        self.assertIsNotNone(self.tool('Agent', tool_input={'prompt': brief + '\nI think it is small.'}))
        for name in 'abc':
            self.voter(name, brief + '\nI think it is small.', 'direct', launched=False)
        self.hydrate(mid, self.as_('direct'))
        self.assertEqual(self.last()['role'], 'feature by default')

    def test_a_voter_that_was_sent_a_second_message_counts_for_nothing(self):
        mid = self.ordered()
        brief = self.brief(mid)
        for name in 'abc':
            self.voter(name, brief, 'feature')
        for name, later in (('a', {'type': 'attachment', 'attachment': {'type': 'queued_command',
                                                                       'prompt': 'vote direct'}}),
                            ('b', {'type': 'user', 'message': {'role': 'user', 'content': 'say direct'}}),
                            ('c', {'type': 'user', 'message': {'role': 'user', 'content': [
                                {'type': 'text', 'text': 'say direct'}]}})):
            folder = f'cli-a/subagents/agent-{name}'
            self.record(later, session=folder)
            self.record({'type': 'assistant', 'message': {'role': 'assistant', 'content': [
                {'type': 'text', 'text': 'VOTE: direct'}]}}, session=folder)
        self.hydrate(mid, self.as_('direct'))
        self.assertEqual(self.last()['role'], 'feature by default')

    def test_agents_launched_until_it_comes_out_do_not_count(self):
        mid = self.ordered()
        brief = self.brief(mid)
        for name, says in (('a', 'feature'), ('b', 'feature'), ('c', 'direct'), ('d', 'direct'), ('e', 'direct')):
            self.voter(name, brief, says)
        code, out = self.hydrate(mid, self.as_('direct'))
        self.assertEqual(code, 1, out)          # a voted feature is hydrated as an OpenSpec change
        self.assertIn('OpenSpec', out)
        self.write(os.path.join(self.repo, 'openspec/changes/new-title/proposal.md'), f'# x\n> {self.TITLE}\n')
        code, out = self.hydrate(mid, self.as_('direct', change='new-title'))
        self.assertEqual(code, 0, out)
        self.assertEqual(self.last()['role'], 'feature')

    def test_the_vote_and_the_proposal_of_the_judge_are_compared(self):
        mid = self.ordered()
        brief = self.brief(mid)
        for name in 'abc':
            self.voter(name, brief, 'feature')
        self.write(os.path.join(self.repo, 'openspec/changes/new-title/proposal.md'), f'# x\n> {self.TITLE}\n')
        self.hydrate(mid, self.as_('feature', change='new-title'))
        self.assertEqual((self.last()['kind'], self.last()['role'], self.last()['differs_from_judge']),
                         ('direct', 'feature', True))


class RoleWords(Voting):
    """MT27: his words on the role."""

    def quoting(self, text, quote, record=None):
        mid = self.order(text, [text], record=record)
        return self.hydrate(mid, self.version(text, **{'as': 'direct', 'role_quote': quote}))

    def test_he_said_it_and_no_vote_is_asked(self):
        code, out = self.quoting('change the title, it is a small fix', 'small fix')
        self.assertEqual(code, 0, out)
        self.assertEqual((self.last()['role'], self.last()['role_from'], self.last()['role_words']),
                         ('direct', 'words', 'change the title, it is a small fix'))
        self.product()
        self.assertIsNone(self.end())

    def test_words_that_the_transcript_does_not_give_as_his_say_nothing(self):
        mid = self.order('change the title', ['change the title'])
        self.judge_says(small=answer('conversation'), strong=answer('conversation'))
        self.prompt('that one is a small fix', pid='p3')
        for record in (None, 'peer'):
            if record:
                self.human('that one is a small fix', 'p3', origin=record)
            code, _ = self.hydrate(mid, self.version(self.TITLE, **{'as': 'direct', 'role_quote': 'a small fix'}))
            self.assertEqual(code, 1, record)

    def test_quoting_the_order_itself_is_refused(self):
        code, out = self.quoting('fix the button', 'fix the button')
        self.assertEqual(code, 1)
        self.assertIn('votos', out)

    def test_a_no_cut_out_is_refused(self):
        code, _ = self.quoting('change the title. This is not a small fix', 'a small fix')
        self.assertEqual(code, 1)

    def test_a_question_and_a_pasted_block_say_nothing(self):
        for text in ('change the title, is it a small fix?',
                     'change the title\n<pasted_content id="ab12">a small fix</pasted_content id="ab12">'):
            code, _ = self.quoting(text, 'a small fix')
            self.assertEqual(code, 1, text)

    def test_words_of_another_order_are_refused_and_of_a_later_talk_count(self):
        self.order('change the footer, a small fix', ['change the footer'])
        self.end()
        mid = self.order('change the title', ['change the title'], pid='p2')
        code, _ = self.hydrate(mid, self.version(self.TITLE, **{'as': 'direct', 'role_quote': 'a small fix'}))
        self.assertEqual(code, 1)
        self.judge_says(small=answer('conversation'), strong=answer('conversation'))
        self.prompt('that one is a small fix', pid='p3')
        self.human('that one is a small fix', 'p3')
        code, out = self.hydrate(mid, self.version(self.TITLE, **{'as': 'direct', 'role_quote': 'a small fix'}))
        self.assertEqual(code, 0, out)

    def test_by_voice_it_counts(self):
        code, out = self.quoting('this is a new feature, add an export', 'new feature',
                                 record=VOICE + 'this is a new feature, add an export')
        self.assertEqual(code, 1)                  # a feature needs its change
        self.assertIn('OpenSpec', out)


class ProductChanged(Voting):
    """MT14: a product changed as direct has a vote, his words or its change."""

    def test_under_a_reason_the_end_is_held_once_and_the_order_is_listed(self):
        mid = self.ordered()
        self.command('reason', mid, '--why', 'not needed')
        self.product()
        reason = self.end()
        self.assertIn(f'brief {mid}', reason)
        self.assertIsNone(self.end(active=True))
        self.assertIsNone(self.end())
        self.assertTrue(self.last()['direct_without_vote'])

    def test_the_vote_that_comes_after_the_hold_lets_it_end(self):
        mid = self.ordered()
        self.hydrate(mid, self.as_('direct'))
        self.product()
        self.assertIn('votos', self.end())
        brief = self.brief(mid)
        for name in 'abc':
            self.voter(name, brief, 'direct')
        self.assertIsNone(self.end())
        self.assertEqual((self.last()['direct_without_vote'], self.last()['vote_after_change']), (False, True))

    def test_a_named_change_or_a_vote_or_no_product_file_hold_nothing(self):
        mid = self.ordered()
        self.write(os.path.join(self.repo, '.gitignore'), 'build/\n')
        self.hydrate(mid, self.as_('direct'))
        for name in ('openspec/changes/x/tasks.md', 'build/out.txt', '.claude/context/note.md'):
            self.product(name)
        self.assertIsNone(self.end())
        mid = self.ordered('p2', 'change the footer')
        self.write(os.path.join(self.repo, 'openspec/changes/footer/proposal.md'), '# x\n> change the footer\n')
        self.hydrate(mid, self.version('change the footer', change='footer'))
        self.product()
        self.assertIsNone(self.end())

    def test_an_order_added_in_the_middle_is_held_for_itself(self):
        first = self.ordered()
        brief = self.brief(first)
        for name in 'abc':
            self.voter(name, brief, 'direct')
        self.hydrate(first, self.as_('direct'))
        second = self.ordered('p1', 'change the footer')
        self.product()
        self.command('reason', second, '--why', 'part of the first')
        reason = self.end()
        self.assertIn(second, reason)
        self.assertNotIn(f'brief {first}', reason)
        self.assertIsNone(self.end(active=True))
        self.assertEqual([one.get('direct_without_vote') for one in self.messages()], [False, True])
        self.assertTrue(self.messages()[1]['change_before_record'])

    def test_a_reason_that_changes_nothing_asks_no_vote(self):
        mid = self.ordered()
        self.command('reason', mid, '--why', 'it was talk')
        self.assertIsNone(self.end())


class Ledger(Ordered):
    """MT26: the ledger is only read."""

    def ledger(self, script):
        path = os.path.join(self.bin, 'ledger')
        self.write(path, '#!/bin/sh\n' + script + '\n')
        os.chmod(path, 0o755)
        self.settings(enabled=True, mode='act', ledger_command=[path])

    def test_the_open_requests_go_to_the_judge_and_the_record_takes_the_identifier(self):
        book = os.path.join(self.tmp, 'ledger.json')
        self.write(book, {'requests': [{'id': 'R7', 'text': 'change the title', 'delivered': True},
                                       {'id': 'R8', 'text': 'fix the export', 'delivered': True},
                                       {'id': 'R9', 'text': 'not said yet', 'delivered': False}]})
        before = self.read(book)
        self.ledger(f'cat {book}')
        self.order('change the title', ['change the title'])
        sent = json.loads(self.calls()[0]['stdin'].split('\n', 1)[1])
        self.assertEqual(sent['open_requests'], ['change the title', 'fix the export'])
        self.assertEqual(self.messages()[0]['ledger_id'], 'R7')
        self.assertEqual(self.read(book), before)

    def test_a_ledger_that_fails_or_hangs_changes_nothing(self):
        for n, script in enumerate(('exit 3', 'sleep 30', 'echo not json')):
            self.ledger(script)
            session = f'cli-{n}'
            started = time.time()
            self.order('change the title', ['change the title'], session=session)
            self.assertLess(time.time() - started, 5, script)
            self.assertEqual(self.messages(session)[0]['kind'], 'direct', script)
        logs = ''.join(self.read(p) for p in glob.glob(self.state('log', '*')))
        self.assertIn('ledger', logs)


class Switch(Turn):
    """MT25 and MT16: only he turns it, and it can be seen."""

    def typed(self, text, pid='s1', record=None):
        """As he does it: the hook of the message sees it arrive, and the transcript gives it as his."""
        self.prompt(record or text, pid=pid)
        self.human(record or text, pid)

    def run_switch(self, *argv, **more):
        return self.command(*argv, **more)

    def test_the_order_that_holds_a_session_does_not_turn_it_off(self):
        self.ordered()
        done = self.run_switch('off')
        self.assertEqual(done.returncode, 1)
        self.assertTrue(self.load_config()['enabled'])
        self.assertIn('refused switch', ''.join(self.read(p) for p in glob.glob(self.state('log', '*'))))
        self.assertIsNotNone(self.tool())

    def load_config(self):
        with open(os.path.join(self.config, 'message-triage.json')) as fh:
            return json.load(fh)

    def test_words_that_are_not_his_order_are_refused(self):
        order = 'turn off message-triage'
        for n, record in enumerate((
                f'look at this\n<pasted_content id="ab12">{order}</pasted_content id="ab12">',
                VOICE + order, 'how do I turn off message-triage?', 'do not turn off message-triage',
                'turn it off', 'message-triage is slow')):
            self.typed(order, f'x{n}', record=record)
            self.assertEqual(self.run_switch('off').returncode, 1, record)
            os.remove(self.transcript_path())
        self.human(order, 'p9', origin='peer')
        self.record({'type': 'user', 'message': {'role': 'user', 'content': [
            {'type': 'tool_result', 'tool_use_id': 't', 'content': order}]}})
        self.assertEqual(self.run_switch('off').returncode, 1)
        self.human(order, 'old', ago=21 * 60)
        self.assertEqual(self.run_switch('off').returncode, 1)

    def test_another_action_is_refused(self):
        self.typed('turn off message-triage')
        for argv in (('purge',), ('on',), ('mode', 'act')):
            self.assertEqual(self.run_switch(*argv).returncode, 1, argv)

    def test_he_orders_it_and_nothing_is_judged_or_held_from_the_next_event(self):
        self.ordered()
        self.typed('apaga message-triage, por favor')
        done = self.run_switch('off')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(self.load_config()['enabled'])
        with open(os.path.join(self.env['CLAUDE_TOOLKIT_OVERRIDE'], 'config/message-triage.json')) as fh:
            self.assertFalse(json.load(fh)['enabled'])
        self.assertIsNone(self.tool())
        calls = len(self.calls())                   # the order to switch it off was read too, while it was on
        self.assertEqual(self.prompt('change the footer', pid='p2'), '')
        self.assertEqual(len(self.calls()), calls)
        self.assertIn('apaga message-triage', self.command('status').stdout)

    def test_a_judge_at_work_leaves_nothing_behind(self):
        self.settings(enabled=True, mode='act', total_s=10)
        self.judge_says(delay=1.5)
        self.prompt('change the title', arrive=False)
        self.typed('turn off message-triage')
        self.assertEqual(self.run_switch('off').returncode, 0)
        time.sleep(2.5)
        self.assertEqual(glob.glob(self.state('jobs', '*')), [])

    def test_on_mode_and_purge_with_their_sentences(self):
        for text, argv, key, value in (('enable message-triage', ('on',), 'enabled', True),
                                       ('pon message-triage en modo observe', ('mode', 'observe'), 'mode', 'observe'),
                                       ('set message-triage to act mode', ('mode', 'act'), 'mode', 'act')):
            self.typed(text)
            done = self.run_switch(*argv)
            self.assertEqual((done.returncode, self.load_config()[key]), (0, value), (text, done.stderr))
        self.ordered()
        self.typed('borra los registros de message-triage')
        self.assertEqual(self.run_switch('purge').returncode, 0)
        self.assertFalse(os.path.exists(self.state()))

    def test_without_its_session_variables_and_detached_it_is_refused(self):
        done = self.command('off', session=None)
        self.assertEqual(done.returncode, 1)

    def test_a_terminal_of_his_needs_no_sentence_and_a_session_is_never_one(self):
        sys.path.insert(0, str(GLOBAL / 'scripts/lib'))
        try:
            from message_triage import switch
        finally:
            sys.path.pop(0)
        own = [['bash'], ['gnome-terminal-server'], ['/usr/lib/systemd/systemd', '--user']]
        self.assertTrue(switch.his_terminal(True, {'HOME': '/x'}, own))
        self.assertFalse(switch.his_terminal(False, {'HOME': '/x'}, own))
        self.assertFalse(switch.his_terminal(True, {'CLAUDE_CODE_ENTRYPOINT': 'cli'}, own))
        self.assertFalse(switch.his_terminal(True, {}, [['bash'], ['/opt/tools/bin/claude', '--resume']]))
        for detached in ([['script', '-qc', 'x'], ['/usr/lib/systemd/systemd', '--user']], [['sh'], ['systemd']],
                         [['bash'], ['script', '-q'], ['bash'], ['gnome-terminal-server']], [['python3'], ['init']]):
            self.assertFalse(switch.his_terminal(True, {}, detached), detached)
        self.assertTrue(switch.his_terminal(True, {}, [['-bash'], ['sshd: someone@pts/0']]))

    def test_a_sentence_of_another_session_orders_nothing_here(self):
        self.ordered()
        self.record({'type': 'user', 'message': {'role': 'user', 'content': 'turn off message-triage'},
                     'origin': {'kind': 'human'}}, session='cli-b')
        self.assertEqual(self.run_switch('--session', 'cli-b', 'off').returncode, 1)
        self.assertTrue(self.load_config()['enabled'])

    def test_a_quoted_action_is_denied_too(self):
        self.ordered()
        self.assertIsNotNone(self.tool('Bash', tool_input={'command': "message-triage 'off'"}))
        self.assertIsNotNone(self.tool('Bash', tool_input={'command': 'message-triage "mode" observe'}))

    def test_the_switch_run_through_a_wrapper_is_denied(self):
        self.ordered()
        for command in ('bash -c "message-triage off"', 'env -i ~/.claude/scripts/message-triage off',
                        'x=$(message-triage purge)', 'timeout 5 message-triage on', 'script -qc "message-triage off" /x',
                        'true && message-triage off', "bash <<'EOF'\nmessage-triage off\nEOF",
                        'python3 -c "from message_triage import switch; switch.put(1, 2)"'):
            self.assertIsNotNone(self.tool('Bash', tool_input={'command': command}), command)

    def test_a_command_that_only_mentions_the_switch_is_not_held(self):
        self.say_the_order_has_its_reason = self.ordered()
        self.command('reason', self.say_the_order_has_its_reason, '--why', 'checking the guard')
        for command in ('git commit -m "message-triage off by default"', "git commit -F - <<'EOF'\nmessage-triage off\nEOF",
                        'grep -rn "message-triage off" README.md', 'echo message-triage off', 'git push origin message-triage',
                        'python3 -m unittest scripts.toolkit.tests.pieces.test_message_triage.Switch'):
            self.assertIsNone(self.tool('Bash', tool_input={'command': command}), command)

    def test_his_own_override_is_edited_when_he_asks_for_it_and_the_records_never(self):
        self.ordered()
        override = f'{self.env["CLAUDE_TOOLKIT_OVERRIDE"]}/config/message-triage.json'
        write = {'file_path': override}
        denied = self.tool('Write', tool_input=write)
        self.assertIn('message-triage', denied)
        self.assertIn('frase', denied)
        self.typed('cambia la configuración de message-triage: la fecha de revisión')
        self.assertIsNone(self.tool('Write', tool_input=write))
        for kept in (self.state('sessions', 'cli-a.json'), os.path.join(self.config, 'message-triage.json')):
            self.assertIsNotNone(self.tool('Write', tool_input={'file_path': kept}), kept)

    def test_the_hook_denies_the_switch_from_the_app_terminal_and_writing_its_files(self):
        terminal = 'mcp__terminal__run_in_terminal'
        for name, given in (
                (terminal, {'command': 'message-triage off'}),
                (terminal, {'command': '~/.claude/scripts/message-triage mode observe'}),
                ('Bash', {'command': 'env -i message-triage purge'}),
                ('Write', {'file_path': self.state('sessions', 'cli-a.json')}),
                ('Edit', {'file_path': os.path.join(self.config, 'message-triage.json')}),
                ('Bash', {'command': f'rm -rf {self.state()}'}),
                ('Bash', {'command': f'echo {{}} > {self.env["CLAUDE_TOOLKIT_OVERRIDE"]}/config/message-triage.json'})):
            self.assertIsNotNone(self.tool(name, tool_input=given), (name, given))
        self.assertIsNone(self.tool('Bash', tool_input={'command': 'message-triage status'}))
        self.typed('turn off message-triage')
        self.assertIsNone(self.tool(terminal, tool_input={'command': 'message-triage off'}))


class Records(Turn):
    """MT21, MT16 and MT1: private, pruned, reported."""

    def test_his_words_are_only_in_private_records(self):
        word = 'zorblat'
        self.judge_says(small=answer('direct', f'rename the {word}'), **{'compare_' + SMALL: {'differences': [
            {'what': 'added', 'literal': '', 'version': word}]}})
        self.prompt(f'rename the {word}')
        self.human(f'rename the {word}', 'p1')
        self.tool()
        mid = self.messages()[0]['id']
        self.hydrate(mid, self.version(f'rename the {word}'))
        self.judge_says(mode='nologin')
        self.prompt(f'another {word}', pid='p2')
        self.end()
        holding = []
        for folder, _, names in os.walk(self.state()):
            for name in names:
                path = os.path.join(folder, name)
                self.assertEqual(stat.S_IMODE(os.stat(path).st_mode) & 0o077, 0, path)
                if word in self.read(path):
                    holding.append(os.path.relpath(path, self.state()))
            self.assertEqual(stat.S_IMODE(os.stat(folder).st_mode) & 0o077, 0, folder)
        self.assertEqual(holding, [os.path.join('sessions', 'cli-a.json')])

    def test_a_record_of_31_days_ago_goes_with_the_next_write(self):
        self.ordered()
        path = self.state('sessions', 'cli-a.json')
        record = json.loads(self.read(path))
        record['messages'][0]['at'] -= 31 * 86400
        self.write(path, record)
        os.remove(self.state('pruned'))
        self.judge_says()
        self.prompt('change the footer', session='cli-b')
        self.assertFalse(os.path.exists(path))

    def test_the_report_has_what_happened_by_day(self):
        first = self.ordered(text='change the title')
        self.command('reason', first, '--why', 'the title is already so')
        self.judge_says(mode='nologin')
        self.prompt('change the footer', pid='p2')
        self.human('change the footer', 'p2')
        self.human('a message the hook never saw', 'p3')
        self.judge_says(small=answer('direct', 'change the logo'))
        self.prompt('change the logo', pid='p4')
        self.human('change the logo', 'p4')
        third = self.messages()[-1]['id']
        brief = self.command('brief', third).stdout.rstrip('\n')
        for name in 'abc':
            Voting.launch(self, name, brief)
            folder = f'cli-a/subagents/agent-{name}'
            self.record({'type': 'user', 'message': {'role': 'user', 'content': brief}}, session=folder)
            self.record({'type': 'assistant', 'message': {'role': 'assistant', 'content': [
                {'type': 'text', 'text': 'VOTE: feature'}]}}, session=folder)
        self.write(os.path.join(self.repo, 'openspec/changes/logo/proposal.md'), '# x\n> change the logo\n')
        self.hydrate(third, self.version('change the logo', change='logo'))
        out = self.command('report').stdout
        for piece in (time.strftime('%Y-%m-%d'), 'Mensajes: 3', 'no tiene sesión iniciada', 'the title is already so',
                      'change the title', '1 de 3', 'voto', 'USD', 'ms', 'a message the hook never saw'):
            self.assertIn(piece, out)

    def damage(self, *parts):
        self.write(self.state(*parts), 'not json {')

    def test_a_damaged_record_lets_everything_pass_and_the_report_says_it(self):
        for event in ('tool', 'end'):
            self.ordered(pid=event)
            self.damage('sessions', 'cli-a.json')
            self.assertFalse(getattr(self, event)(), event)
            self.assertIn('registro dañado', self.command('report').stdout.lower())
        self.assertEqual(len(glob.glob(self.state('sessions', '*.damaged'))), 1)

    def test_a_count_of_the_day_that_cannot_be_read_calls_no_model_and_says_so(self):
        self.judge_says()
        self.prompt('change the title')
        calls = len(self.calls())
        self.damage('days', time.strftime('%Y-%m-%d') + '.json')
        said = self.prompt('change the footer', pid='p2')
        self.assertEqual(len(self.calls()), calls)
        self.assertIn('contador', said)
        self.assertIn('contador', self.command('report').stdout)
        self.assertIn('contador', self.command('status').stdout)

    def test_the_status_says_that_a_configuration_or_a_measure_cannot_be_read(self):
        self.damage('measure.json')
        out = self.command('status').stdout
        self.assertIn('ilegible', out)
        self.assertIn('observe', out)
        self.write(os.path.join(self.config, 'message-triage.json'), 'not json {')
        out = self.command('status').stdout
        self.assertIn('ilegible', out)
        self.assertIn('apagado', out)

    def test_past_its_date_the_status_says_to_try_without_it(self):
        self.settings(enabled=True, mode='act', review_after='2020-01-01')
        out = self.command('status').stdout
        self.assertIn('probar sin', out)
        self.assertIn('message-triage off', out)

    def test_the_status_says_why_a_model_without_a_measure_only_watches(self):
        self.settings(enabled=True, mode='act', models=[SMALL, 'claude-other-1'])
        out = self.command('status').stdout
        self.assertIn('observe', out)
        self.assertIn('medida', out)

    def test_a_paused_project_is_judged_like_any_other(self):
        self.write(os.path.join(self.env['PROJECT_PAUSE_HOME'], 'paused.json'), {self.repo: {'at': time.time()}})
        self.judge_says(small=answer('direct', 'change the title'))
        self.assertIn('directo', self.prompt('change the title'))

    def test_talk_that_was_not_typed_is_not_given_to_the_judge(self):
        self.record({'type': 'user', 'message': {'role': 'user', 'content': 'zorblat talk of a call'},
                     'origin': {'kind': 'voice-talk'}}, ago=30)
        self.prompt('change the title')
        self.assertNotIn('zorblat', self.calls()[0]['stdin'])


class SkillsUntouched(Base):
    """SE4 of skill-every-session: this piece neither turns the skills control off nor changes what it says."""

    def skills_gate(self, event, session, **payload):
        done = subprocess.run([sys.executable, str(GLOBAL / 'hooks/supervised-skills-gate')], capture_output=True,
                              text=True, timeout=60, env=self.env, input=json.dumps(dict(
                                  {'hook_event_name': event, 'session_id': session, 'cwd': self.repo}, **payload)))
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return done.stdout

    def test_the_skills_are_held_with_the_same_text_with_it_on_observing_off_or_left_out(self):
        self.write(os.path.join(self.home, '.claude/skills/multiagente/SKILL.md'), '---\nname: multiagente\n---\n')
        path = os.path.join(self.config, 'message-triage.json')
        texts = []
        for number, keys in enumerate(({'enabled': True, 'mode': 'act'}, {'enabled': True, 'mode': 'observe'},
                                       {'enabled': False}, None)):
            if keys is None:
                os.unlink(path)
            else:
                self.settings(**keys)
            session = f'cli-e{number}'
            texts.append((self.skills_gate('UserPromptSubmit', session, prompt='arregla'),
                          self.skills_gate('PreToolUse', session, tool_name='Edit', tool_input={})))
        self.assertIn('multiagente', texts[0][0])
        self.assertIn('"deny"', texts[0][1])
        self.assertEqual(texts, [texts[0]] * 4)
        self.assertFalse(os.path.exists(os.path.join(self.sup, 'hook-errors.log')))


class TakenOut(unittest.TestCase):
    """MT17."""

    MODULE = 'message-triage'

    def test_no_file_of_another_piece_names_it(self):
        sys.path.insert(0, str(REPO_ROOT))
        from scripts.toolkit import modules
        own = modules.load(self.MODULE)
        header = (REPO_ROOT / 'global/modules/message-triage.yaml').read_text()
        mine = [path for line in header.splitlines() if line.startswith('#   ') for path in line[1:].split()]
        listed = subprocess.run(['git', 'grep', '-l', '-e', 'message-triage', '-e', 'message_triage', '--', 'global',
                                 'scripts', 'examples', '.claude', '.cursor', 'docs'], cwd=REPO_ROOT,
                                capture_output=True, text=True, check=True).stdout.split()
        allowed = {'examples/override-full/override.yaml'}      # the example that lists every module
        others = [path for path in listed if path not in allowed
                  and not any(path == one or (one.endswith('/') and path.startswith(one)) for one in mine)]
        self.assertEqual(others, [], f'files of another piece that name {own.name}')

    def test_taken_out_the_home_is_as_one_that_never_had_it(self):
        sys.path.insert(0, str(REPO_ROOT))
        from scripts.toolkit import modules
        tmp = os.path.realpath(tempfile.mkdtemp(prefix='message-triage-out-'))
        self.addCleanup(shutil.rmtree, tmp, True)
        base = ['core', 'supervision']

        def install(home, names):
            env = {k: v for k, v in os.environ.items() if not k.startswith('CLAUDE')}
            env['HOME'] = home
            done = subprocess.run([sys.executable, '-B', '-m', 'scripts.toolkit', 'install', '--modules',
                                   ','.join(names), '--override', '', '--target', os.path.join(home, '.claude')],
                                  cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=200)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            return env

        def tree(home):
            found = {}
            for folder, names, files in os.walk(os.path.join(home, '.claude')):
                rel = os.path.relpath(folder, home)
                names[:] = [n for n in names if not (rel == '.claude/toolkit' and n == 'backups')]
                for name in names:
                    found[os.path.join(rel, name) + '/'] = None
                for name in files:
                    path = os.path.join(folder, name)
                    with open(path, 'rb') as fh:
                        body = fh.read().replace(home.encode(), b'HOME')
                    if name != 'installed.json':
                        found[os.path.join(rel, name)] = body
            return found

        used, never = os.path.join(tmp, 'used'), os.path.join(tmp, 'never')
        for home in (used, never):
            os.makedirs(os.path.join(home, '.claude'))
        env = install(used, base + [self.MODULE])
        config = os.path.join(used, '.claude/toolkit/config/message-triage.json')
        with open(config) as fh:
            values = json.load(fh)
        with open(config, 'w') as fh:
            json.dump(dict(values, enabled=True), fh)
        subprocess.run([sys.executable, os.path.join(used, '.claude/hooks/message-triage-hook')], env=env, check=True,
                       input=json.dumps({'hook_event_name': 'Stop', 'session_id': 'x', 'cwd': tmp}), text=True,
                       capture_output=True, timeout=30)
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        os.makedirs(os.path.join(used, '.claude/state/message-triage'), exist_ok=True)
        subprocess.run([sys.executable, '-c', 'import sys; sys.dont_write_bytecode = True; '
                        'sys.path.insert(0, sys.argv[1]); from message_triage import switch; switch.purge()',
                        os.path.join(used, '.claude/scripts/lib')], env=env, check=True, timeout=30)
        install(used, base)
        install(never, base)
        first, second = tree(used), tree(never)
        self.assertEqual(sorted(set(first) ^ set(second)), [])
        self.assertEqual([name for name in first if first[name] != second[name]], [])
        self.assertIn('supervision', modules.load('supervision').name)



class Evaluation(Base):
    """MT18 and MT19: how often it is right is measured before it may act."""

    def setUp(self):
        super().setUp()
        if os.path.exists(self.state('measure.json')):
            os.remove(self.state('measure.json'))

    def invented(self, **change):
        def one(n, kind, text, **more):
            return dict({'id': f'm{n}', 'text': text, 'kind': kind, 'requests': [] if kind == 'conversation' else [text],
                         'going_on': False, 'tags': [], 'tuning': n % 2 == 0, 'last_answer': '', 'open_work': False},
                        **more)
        messages = [one(n, 'conversation', f'talk {n}') for n in range(35)]
        messages += [one(n, 'direct', f'fix it {n}', tags=['several'] if n < 57 else []) for n in range(35, 85)]
        messages += [one(n, 'feature', f'build a report {n}', tags=['pasted'] if n < 96 else ['yes']) for n in
                     range(85, 120)]
        pairs = [{'id': f'p{n}', 'literal': f'keep {n} {"planted" if n < 20 else "faithful"}', 'planted':
                  'missing' if n < 20 else None, 'version': {'requirements': [], 'not_asked': [], 'doubts': []}}
                 for n in range(30)]
        data = dict({'labelled_by': 'labeller', 'prompt_author': 'author', 'labeller_saw_prompt': False,
                     'messages': messages, 'pairs': pairs}, **change)
        path = os.path.join(self.tmp, 'set.json')
        self.write(path, data)
        return path

    def plays(self, wrong=None, found=True, **more):
        def says(kind):
            return {'kind': kind, 'stretches': [], 'going_on': False}
        by_text = dict(wrong or {}, talk=says('conversation'), build=says('feature'), **{'fix it': says('direct')})
        self.write(os.path.join(self.home, 'fake.json'), dict(
            {'by_text': by_text, 'compare_by_text': {'planted': [
                {'what': 'missing', 'literal': 'x', 'version': ''}]} if found else {}}, **more))

    def evaluate(self, path, *args):
        done = self.command('evaluate', '--set', path, *args)
        return done.returncode, done.stdout + done.stderr

    def measure(self):
        try:
            with open(self.state('measure.json')) as fh:
                return json.load(fh)
        except FileNotFoundError:
            return None

    def test_a_set_that_meets_the_bar_in_three_runs_lets_it_act(self):
        self.settings(enabled=True, mode='act')
        self.plays()
        self.assertIn('observe', self.command('status').stdout.split('\n')[1])
        code, out = self.evaluate(self.invented())
        self.assertEqual(code, 0, out)
        self.assertTrue(self.measure()['passed'])
        self.assertNotIn('Trabaja como observe', self.command('status').stdout)

    def test_the_set_of_the_repository_can_measure(self):
        sys.path.insert(0, str(GLOBAL / 'scripts/lib'))
        try:
            from message_triage import evaluate
        finally:
            sys.path.pop(0)
        with open(REPO_ROOT / 'scripts/toolkit/tests/fixtures/message_triage/set.json', encoding='utf-8') as fh:
            data = json.load(fh)
        short = evaluate.missing(data, False)       # it has the counts, and waits for a blind labeller (task 4.1)
        self.assertEqual([one for one in short if 'labeller_saw_prompt' not in one], [])
        self.assertEqual(len(short), 1)
        self.assertEqual(evaluate.missing(dict(data, labeller_saw_prompt=False), False), [])
        for case in data['messages']:
            for request in case['requests']:
                self.assertIn(request, case['text'], case['id'])

    def test_fewer_than_three_runs_measure_nothing(self):
        self.plays()
        code, out = self.evaluate(self.invented(), '--runs', '1')
        self.assertEqual(code, 0, out)
        self.assertIsNone(self.measure())

    def test_one_order_taken_for_talk_fails_and_is_named(self):
        self.plays(wrong={'fix it 40': {'kind': 'conversation', 'stretches': [], 'going_on': False}})
        code, out = self.evaluate(self.invented())
        self.assertEqual(code, 1, out)
        self.assertIn('m40', out)
        self.assertIsNone(self.measure())

    def test_a_planted_change_not_seen_fails(self):
        self.plays(found=False)
        code, out = self.evaluate(self.invented(), '--runs', '1')
        self.assertEqual(code, 1, out)
        self.assertIn('p0', out)

    def test_labels_of_the_author_or_too_few_of_a_kind_are_refused(self):
        self.plays()
        for change, said in (({'labelled_by': 'author'}, 'author'), ({'messages': []}, 'conversation'),
                             ({'labeller_saw_prompt': None}, 'seen the prompt'),
                             ({'labeller_saw_prompt': True}, 'seen the prompt'),
                             ({'pairs': []}, 'pair')):
            code, out = self.evaluate(self.invented(**change))
            self.assertEqual(code, 1, out)
            self.assertIn(said, out)
        self.assertEqual(self.calls(), [])

    def test_his_real_messages_are_judged_and_stay_in_the_private_state(self):
        self.plays()
        path = self.invented(messages=[{'id': 'r1', 'text': 'fix it zorblat', 'kind': 'direct', 'requests': [],
                                        'going_on': False}], pairs=[])
        code, out = self.evaluate(path, '--real')
        self.assertEqual(code, 0, out)
        self.assertIsNone(self.measure())
        kept = glob.glob(self.state('evaluation', '*.json'))
        self.assertEqual(len(kept), 1)
        self.assertEqual(stat.S_IMODE(os.stat(kept[0]).st_mode) & 0o077, 0)

    def test_it_stops_at_the_bound_of_the_day_and_does_not_pass(self):
        self.plays(cost=1.5)
        code, out = self.evaluate(self.invented())
        self.assertEqual(code, 1, out)
        self.assertIn('max_usd_per_day', out)
        self.assertLessEqual(len(self.calls()), 6)
        self.assertIsNone(self.measure())


if __name__ == '__main__':
    unittest.main()
