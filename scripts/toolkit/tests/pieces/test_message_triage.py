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


def answer(kind, *stretches, going_on=False):
    return {'kind': kind, 'stretches': list(stretches), 'going_on': going_on}


class Judged(Base):
    """MT1 and MT2 when the message arrives."""

    def test_in_time_the_session_gets_the_kind_and_the_stretches_beside_his_words(self):
        self.judge_says(small=answer('direct', 'rename the button'))
        out = self.hook('UserPromptSubmit', prompt='please rename the button', prompt_id='p1')
        self.assertEqual(set(out), {'hookSpecificOutput'}, 'the hook never blocks or rewrites a message')
        told = self.says(out)
        self.assertIn('directo', told)
        self.assertIn('«rename the button»', told)
        self.assertIn('votos', told)                    # MT6: a proposal, the vote decides
        message, = self.messages()
        self.assertEqual((message['text'], message['kind'], message['order']),
                         ('please rename the button', 'direct', True))

    def test_a_slow_judge_lets_the_message_go_and_answers_later(self):
        self.settings(enabled=True, mode='act', wait_s=1, total_s=8)
        self.judge_says(small=answer('direct'), delay=3)
        started = time.time()
        told = self.prompt('rename the button')
        self.assertLess(time.time() - started, 2.8)
        self.assertIn('Sin juzgar', told)
        self.assertIn('orden', told)
        time.sleep(2.5)
        self.prompt('and one more thing', pid='p2')
        self.assertEqual(self.messages()[0]['kind'], 'direct')

    def test_a_judge_that_cannot_answer_leaves_an_order_and_a_cause_without_words(self):
        for mode in ('nologin', 'usage', 'badjson', 'offschema', 'missing'):
            if mode == 'missing':
                os.remove(os.path.join(self.bin, 'claude'))
            self.judge_says(mode=mode)
            session = f'cli-{mode}'
            told = self.prompt('rename the zorblat button', session=session)
            self.assertIn('Sin juzgar', told, mode)
            message, = self.messages(session)
            self.assertEqual((message['order'], message['status']), (True, 'not-judged'), mode)
            self.assertTrue(message['cause'], mode)
        logs = ''.join(self.read(path) for path in glob.glob(self.state('log', '*')))
        self.assertIn('not logged in', logs)
        self.assertNotIn('zorblat', logs)

    def test_a_hung_judge_is_ended_with_what_it_started(self):
        self.settings(enabled=True, mode='act', wait_s=1, total_s=2)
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
        self.assertIsNone(self.hook('UserPromptSubmit', prompt='x', prompt_id='p1', env={'MESSAGE_TRIAGE_JUDGE': '1'}))
        self.assertEqual(self.calls(), [])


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
            {'quote': 'sigue', 'requirement': 'the work goes on', 'check': 'its test passes'}]}))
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
        self.settings(enabled=True, mode='act', wait_s=0, total_s=10)
        self.judge_says(delay=3)
        for n in range(4):
            self.prompt('rename the button', session=f'cli-{n}')
        time.sleep(1.5)
        self.assertEqual(len(self.calls()), 3)


if __name__ == '__main__':
    unittest.main()
