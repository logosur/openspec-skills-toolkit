"""A work session of a supervised project loads its skills before it works (supervisor/child_skills.py).

Everything runs in a synthetic home: a real repository with a supervisor lock, sessions that are only records, and the
installed hooks started as processes, the way Claude Code starts them."""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from scripts.toolkit.paths import REPO_ROOT

ENTRY = str(REPO_ROOT / 'global/scripts/supervisor-lock')
GATE = str(REPO_ROOT / 'global/hooks/supervised-skills-gate')
LIB = str(REPO_ROOT / 'global/scripts/lib')
BOTH = ('supervisa-sesiones', 'multiagente')
WORK = ('Bash', 'Monitor', 'Write', 'Edit', 'MultiEdit', 'NotebookEdit', 'Agent', 'Task', 'Workflow', 'SendMessage',
        'mcp__ccd_session__start_session', 'mcp__ccd_session__hand_off_to_session',
        'mcp__ccd_session_mgmt__send_message', 'mcp__ccd_turn__wrap_up', 'mcp__terminal__run_in_terminal')
QUIET = ('Read', 'Grep', 'Glob', 'ToolSearch', 'TaskCreate', 'TaskUpdate', 'TodoWrite', 'WebFetch', 'AskUserQuestion',
         'mcp__ccd_session_mgmt__list_sessions', 'mcp__terminal__read_terminal')
# what the spec writes down as never held (SE1): reading, loading, asking, plan mode, the to-do list, stopping its own
NEVER = ('Read', 'Grep', 'Glob', 'LS', 'LSP', 'NotebookRead', 'WebFetch', 'WebSearch', 'BashOutput', 'TaskOutput',
         'ListMcpResourcesTool', 'ReadMcpResourceTool', 'ListPlugins', 'ListSkills', 'SearchPlugins', 'SearchSkills',
         'Skill', 'ToolSearch', 'AskUserQuestion', 'EnterPlanMode', 'ExitPlanMode', 'TodoWrite', 'TaskCreate', 'TaskGet',
         'TaskList', 'TaskUpdate', 'TaskStop', 'KillShell', 'KillBash')
CONNECTOR_READS = ('mcp__shop__get_order', 'mcp__shop__list_orders', 'mcp__shop__read_file', 'mcp__shop__search_docs',
                   'mcp__shop__find', 'mcp__shop__status', 'mcp__shop__getOrder', 'mcp__plugin_a-b_docs__search_docs')
UNLISTED = ('mcp__Claude_Browser__computer', 'mcp__claude-artifacts__publish_version', 'mcp__scheduled-tasks__create_scheduled_task',
            'mcp__ccd_session_mgmt__archive_session', 'mcp__shop__delete_order', 'mcp__shop__listing_delete',
            'mcp__shop__getaway', 'mcp__shop__get__delete', 'mcp__shop__do_read', 'SendUserFile', 'CronCreate',
            'EnterWorktree', 'Readx', 'NeverHeardOfIt')


class SkillsBase(unittest.TestCase):
    """The project `demo`, supervised by local_sup, with one session `cli-a` in its folder that loaded nothing."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='child-skills-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home, self.sup, self.cli, self.app, self.config = map(
            self.mkdir, ('home', 'sup', 'cli', 'app/account/org', 'config'))
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(('CLAUDE', 'SUPERVISOR_', 'SUPERVISED_', 'FALLBACK_', 'PROJECT_PAUSE', 'ASK_', 'XDG_'))}
        self.env.update(HOME=self.home, CLAUDE_TOOLKIT_CONFIG_DIR=self.config, SUPERVISOR_LOCK_HOME=self.sup,
                        SUPERVISOR_SESSIONS_DIR=self.cli, SUPERVISOR_PROJECTS_DIR=self.mkdir('projects'),
                        SUPERVISOR_APP_SESSIONS_GLOB=os.path.join(self.tmp, 'app', '*', '*', 'local_*.json'),
                        SUPERVISOR_NUDGE='', SUPERVISOR_NOTIFY='', SUPERVISOR_USAGE='unknown',
                        PROJECT_PAUSE_HOME=self.mkdir('pause'), GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_CONFIG_SYSTEM=os.devnull)
        for name in BOTH:
            self.skill(name)
        self.repo = self.repository('demo')
        self.elsewhere = self.repository('other')
        done = self.lock_cli('acquire', '--dir', self.repo, '--session', 'local_sup', '--title', 'Supervisora de demo')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.lock_file, = glob.glob(os.path.join(self.sup, 'locks', '*.json'))
        self.session('cli-sup', 'local_sup', self.repo)
        self.session('cli-a', 'local_a', self.repo)

    # ------------------------------------------------------------ the synthetic machine

    def mkdir(self, name):
        path = os.path.join(self.tmp, name)
        os.makedirs(path, exist_ok=True)
        return path

    def write(self, path, content):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as fh:
            fh.write(content if isinstance(content, str) else json.dumps(content))

    def skill(self, name, head=''):
        self.write(os.path.join(self.home, '.claude/skills', name, 'SKILL.md'),
                   f'---\nname: {name}\ndescription: x\n{head}---\n# {name}\n')

    def repository(self, name):
        path = self.mkdir(name)
        subprocess.run(['git', 'init', '-q', path], check=True, env=self.env)
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '--allow-empty', '-m', 'i'],
                       cwd=path, check=True, env=self.env)
        return path

    def session(self, cli, local, cwd, title='trabajo', app=None, **registry):
        self.write(os.path.join(self.cli, f'{cli}.json'),
                   dict({'sessionId': cli, 'hostSessionId': local, 'cwd': cwd, 'entrypoint': 'claude-desktop'}, **registry))
        self.write(os.path.join(self.app, f'{local}.json'),
                   dict({'sessionId': local, 'cliSessionId': cli, 'cwd': cwd, 'title': title,
                         'lastActivityAt': int(time.time() * 1000)}, **(app or {})))

    def lock(self, **changes):
        with open(self.lock_file) as fh:
            lock = json.load(fh)
        self.write(self.lock_file, dict(lock, **changes))

    def heartbeat(self, hours_ago):
        self.lock(heartbeat=time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(time.time() - hours_ago * 3600)))

    def supervision(self, **keys):
        self.write(os.path.join(self.config, 'supervision.json'), keys)

    def transcript(self, *names, ago_s=3600):
        """A transcript in which each skill of `names` was loaded with the Skill tool, `ago_s` seconds ago."""
        path, lines = os.path.join(self.tmp, 'transcript.jsonl'), []
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - ago_s))
        for n, name in enumerate(names):
            lines += [{'type': 'assistant', 'timestamp': stamp, 'message': {'role': 'assistant', 'content': [
                          {'type': 'tool_use', 'id': f't{n}', 'name': 'Skill', 'input': {'skill': name}}]}},
                      {'type': 'user', 'timestamp': stamp, 'message': {'role': 'user', 'content': [
                          {'type': 'tool_result', 'tool_use_id': f't{n}', 'content': 'ok'}]}}]
        self.write(path, ''.join(json.dumps(line) + '\n' for line in lines))
        return path

    # ------------------------------------------------------------ the hooks, as processes

    def run_hook(self, argv, payload, **env):
        done = subprocess.run([sys.executable, *argv], input=payload if isinstance(payload, str) else json.dumps(payload),
                              capture_output=True, text=True, timeout=60, cwd=self.tmp, env=dict(self.env, **env))
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return json.loads(done.stdout) if done.stdout.strip() else None

    def tool(self, name='Bash', session='cli-a', cwd=None, env=None, tool_input=None, **extra):
        """The deny reason of a tool call, or None when it goes ahead."""
        out = self.run_hook([GATE], dict({'hook_event_name': 'PreToolUse', 'session_id': session, 'cwd': cwd or self.repo,
                                          'tool_name': name, 'tool_input': tool_input or {}}, **extra), **(env or {}))
        if out is None:
            return None
        self.assertEqual(out['hookSpecificOutput']['permissionDecision'], 'deny')
        return out['hookSpecificOutput']['permissionDecisionReason']

    def load(self, *names, session='cli-a'):
        """The call of the Skill tool and its success, each as the hook sees it."""
        for name in names:
            self.assertIsNone(self.tool('Skill', session=session, tool_input={'skill': name}))
            self.loaded(name, session=session)

    def loaded(self, name, session='cli-a', **env):
        self.assertIsNone(self.run_hook([GATE], {'hook_event_name': 'PostToolUse', 'session_id': session,
                                                 'cwd': self.repo, 'tool_name': 'Skill', 'tool_input': {'skill': name},
                                                 'tool_response': {'success': True, 'commandName': name}}, **env))

    def prompt(self, text, session='cli-a'):
        out = self.run_hook([GATE], {'hook_event_name': 'UserPromptSubmit', 'session_id': session, 'cwd': self.repo,
                                     'prompt': text})
        return out and out['hookSpecificOutput']['additionalContext']

    def start(self, source='startup', session='cli-a', cwd=None, **extra):
        out = self.run_hook([ENTRY, 'hook'], dict({'hook_event_name': 'SessionStart', 'session_id': session,
                                                   'cwd': cwd or self.repo, 'source': source}, **extra))
        return out and out['hookSpecificOutput']['additionalContext']

    def stop(self, session='cli-a', text='Hecho.', active=False, cwd=None):
        out = self.run_hook([ENTRY, 'hook'], {'hook_event_name': 'Stop', 'session_id': session, 'cwd': cwd or self.repo,
                                              'stop_hook_active': active, 'last_assistant_message': text,
                                              'background_tasks': []})
        return out and out['reason']

    def lock_cli(self, *args):
        return subprocess.run([sys.executable, ENTRY, *args], capture_output=True, text=True, timeout=60, cwd=self.tmp,
                              env=self.env)

    def errors(self):
        path = os.path.join(self.sup, 'hook-errors.log')
        if not os.path.exists(path):
            return ''
        with open(path) as fh:
            return fh.read()


class WorkSessionTest(SkillsBase):
    def tearDown(self):
        self.assertEqual(self.errors(), '')        # nothing here may pass because the control failed open

    def test_a_session_of_the_project_is_held_until_both_skills_are_loaded(self):
        reason = self.tool()
        for part in ('Supervisora de demo', 'local_sup', '`supervisa-sesiones` y `multiagente`',
                     'reference/sesion-supervisada.md', 'No tomes el cerrojo'):
            self.assertIn(part, reason)
        self.load('supervisa-sesiones')
        reason = self.tool()
        self.assertIn('Skill, `multiagente`.', reason)
        self.load('multiagente')
        self.assertIsNone(self.tool())

    def test_every_work_tool_is_held_and_every_other_one_is_not(self):
        for name in WORK:
            self.assertIsNotNone(self.tool(name), name)
        for name in QUIET:
            self.assertIsNone(self.tool(name), name)

    def test_a_tool_nobody_listed_is_held_until_the_skills_are_loaded(self):
        for name in UNLISTED:
            self.assertIsNotNone(self.tool(name), name)
        self.load(*BOTH)
        for name in UNLISTED:
            self.assertIsNone(self.tool(name), name)

    def test_what_is_needed_to_get_out_and_what_only_reads_pass(self):
        for name in NEVER + CONNECTOR_READS:
            self.assertIsNone(self.tool(name), name)

    def test_the_registered_matcher_is_the_list_of_the_code(self):
        with open(REPO_ROOT / 'global/settings/hooks.supervision.json') as fh:
            hooks = json.load(fh)
        ours = {event: [e.get('matcher') for e in entries for h in e['hooks'] if 'supervised-skills-gate' in h['command']]
                for event, entries in hooks.items()}
        self.assertEqual({event for event, found in ours.items() if found},
                         {'PreToolUse', 'PostToolUse', 'UserPromptSubmit'})
        self.assertEqual(ours['PostToolUse'], ['Skill'])
        matcher, = ours['PreToolUse']
        for name in WORK + UNLISTED + ('Skill',):
            self.assertRegex(name, matcher)
        for name in tuple(n for n in QUIET + NEVER if n != 'Skill' and not n.startswith('mcp__')):
            self.assertNotRegex(name, matcher)
        code = ('from supervisor import child_skills as c; import json, sys; '
                'print(json.dumps([sorted(c.NEVER_HELD), [c.holds(n) for n in json.loads(sys.argv[1])]]))')
        names = WORK + UNLISTED + QUIET + CONNECTOR_READS + NEVER
        listed, held = json.loads(subprocess.run(
            [sys.executable, '-c', code, json.dumps(names)], capture_output=True, text=True, check=True,
            env=dict(self.env, PYTHONPATH=LIB)).stdout)
        self.assertEqual(listed, sorted(NEVER))
        for name, holds in zip(names, held):          # what the code would hold reaches the hook, and Skill too
            self.assertTrue(re.search(matcher, name) or not (holds or name == 'Skill'), name)
            if not name.startswith('mcp__'):          # connectors are told apart by the code
                self.assertEqual(bool(re.search(matcher, name)), holds or name == 'Skill', name)

    def test_a_worktree_of_the_project_counts(self):
        tree = os.path.join(self.tmp, 'tree')
        subprocess.run(['git', 'worktree', 'add', '-q', '--detach', tree], cwd=self.repo, check=True, env=self.env)
        self.session('cli-t', 'local_t', tree)
        self.assertIsNotNone(self.tool(session='cli-t', cwd=tree))

    def test_the_folder_is_the_one_the_session_was_opened_in(self):
        self.assertIsNotNone(self.tool(cwd=self.elsewhere))          # it only ran `cd`
        self.session('cli-o', 'local_o', self.elsewhere)
        self.assertIsNone(self.tool(session='cli-o', cwd=self.repo))

    def test_a_session_whose_worktree_was_removed_is_still_held(self):
        gone = os.path.join(self.tmp, 'gone')                        # neither record nor payload names a folder now
        self.session('cli-g', 'local_g', gone, app={'worktreePath': gone, 'originCwd': self.repo})
        self.assertIn('Supervisora de demo', self.tool(session='cli-g', cwd=gone) or '')

    def test_a_child_of_the_supervisor_in_another_folder_is_held(self):
        self.session('cli-c', 'local_c', self.elsewhere, app={'spawnedFrom': {'sessionId': 'local_sup'}})
        self.assertIn('Supervisora de demo', self.tool(session='cli-c', cwd=self.elsewhere))
        self.assertIn('multiagente', self.stop(session='cli-c', cwd=self.elsewhere))
        self.session('cli-d', 'local_d', self.elsewhere, app={'spawnedFrom': {'sessionId': 'local_sup'},
                                                              'lineageDetached': True})
        self.assertIsNone(self.tool(session='cli-d', cwd=self.elsewhere))

    def test_a_supervisor_that_died_today_still_supervises(self):
        self.heartbeat(hours_ago=3)
        self.assertIsNotNone(self.tool())

    def test_a_paused_project_is_still_supervised(self):
        self.write(os.path.join(self.env['PROJECT_PAUSE_HOME'], 'demo.json'), {'key': 'demo', 'checkout': self.repo})
        self.assertIsNotNone(self.tool())


class ExemptTest(SkillsBase):
    def tearDown(self):
        self.assertEqual(self.errors(), '')

    def free(self, session='cli-a', cwd=None, **kw):
        self.assertIsNone(self.tool(session=session, cwd=cwd, **kw))

    def test_the_supervisor(self):
        self.free('cli-sup')
        self.heartbeat(hours_ago=3)
        self.free('cli-sup', env={'SUPERVISOR_LOCK_HOME': self.sup})
        self.assertIsNone(self.prompt('sigue', session='cli-sup'))

    def test_the_usage_role(self):
        self.write(os.path.join(self.sup, 'usage-role.json'), {'session_id': 'local_a', 'cli_session_id': 'cli-a'})
        self.free()
        self.assertIn('subsupervision-consumo.md', self.start())

    def test_a_session_nobody_supervises(self):
        self.session('cli-o', 'local_o', self.elsewhere)
        self.free('cli-o', self.elsewhere)
        self.assertIsNone(self.start(session='cli-o', cwd=self.elsewhere))
        self.assertIsNone(self.stop(session='cli-o', cwd=self.elsewhere))

    def test_a_supervision_abandoned_for_more_than_a_day(self):
        self.heartbeat(hours_ago=30)
        self.free()

    def test_a_released_lock_lets_go_at_once(self):
        self.assertIsNotNone(self.tool())
        os.unlink(self.lock_file)
        self.free()
        self.assertIsNone(self.stop())

    def test_a_subagent_is_neither_held_nor_counted(self):
        self.free(agent_id='a1')
        for name in BOTH:
            self.tool('Skill', tool_input={'skill': name}, agent_id='a1')
        self.assertIsNotNone(self.tool())

    def test_a_headless_run(self):
        self.free(env={'CLAUDE_CODE_ENTRYPOINT': 'sdk-cli'})
        self.assertIsNotNone(self.tool(env={'CLAUDE_CODE_ENTRYPOINT': 'claude-desktop'}))

    def test_a_headless_run_that_inherited_the_entrypoint(self):
        """`claude -p` from the shell of a session keeps that session's entrypoint: its own arguments tell it apart."""
        for argument, held in (('--print', False), ('--args-from-env', True)):
            proc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)', argument],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                reason = self.tool(env={'CLAUDE_CODE_ENTRYPOINT': 'claude-desktop', 'CLAUDE_PID': str(proc.pid)})
            finally:
                proc.kill()
                proc.wait()
            self.assertEqual(reason is not None, held, argument)
        self.session('cli-h', 'local_h', self.repo, entrypoint='sdk-cli')
        self.free('cli-h')

    def test_a_project_in_fallback_mode(self):
        self.write(os.path.join(self.home, '.claude/scripts/fallback-mode'), '#!/bin/sh\n')
        state = os.path.join(self.home, '.claude/state/fallback-mode/state.json')
        self.write(state, {'mode': 'fallback', 'episode': 1, 'written_at': time.time()})
        self.free()
        self.assertIsNone(self.stop())
        self.write(state, {'mode': 'anthropic', 'episode': 1, 'written_at': time.time()})
        shutil.rmtree(os.path.join(self.sup, 'child-skills'))         # the verdict of the episode lasts five minutes
        self.assertIsNotNone(self.tool())


class NoLockTest(SkillsBase):
    """SE2 and SE3: the skill active in one session of a project that no lock supervises."""

    def setUp(self):
        super().setUp()
        os.unlink(self.lock_file)
        self.session('cli-b', 'local_b', self.repo)

    def tearDown(self):
        self.assertEqual(self.errors(), '')

    def age(self, hours):
        found = glob.glob(os.path.join(self.sup, 'skill-projects', '*', '*'))
        self.assertTrue(found)
        for path in found:
            os.utime(path, (time.time() - hours * 3600,) * 2)

    def asked(self, session='cli-b'):
        """What a new message of that session is told, after which the gate is asked: (text, deny reason)."""
        text = self.prompt('arregla el botón', session=session)
        return text, self.tool('Edit', session=session)

    def test_nothing_is_asked_while_no_session_loaded_a_skill(self):
        self.assertEqual(self.asked(), (None, None))
        self.assertIsNone(self.stop(session='cli-b'))

    def test_the_others_are_told_to_load_the_active_one_and_held_until_they_do(self):
        self.load('multiagente')
        text, reason = self.asked()
        for part in (text, reason, self.stop(session='cli-b')):
            self.assertIn('Skill, `multiagente`.', part)
            self.assertIn('no tomes el cerrojo de supervisión ni recojas trabajo pendiente', part)
            self.assertNotIn('supervisa-sesiones', part)
        self.assertIn('antes de terminar el turno', self.stop(session='cli-b'))
        self.assertIsNone(self.stop(session='cli-b', active=True))
        self.load('multiagente', session='cli-b')
        self.assertIsNone(self.tool('Edit', session='cli-b'))
        self.assertEqual(self.asked(), (None, None))
        self.assertIsNone(self.stop(session='cli-b'))

    def test_the_supervision_skill_names_the_role_of_the_session(self):
        self.prompt('/supervisa-sesiones')
        text, reason = self.asked()
        self.assertIn('Skill, `supervisa-sesiones`.', reason)
        self.assertIn('reference/sesion-supervisada.md', text)
        self.assertNotIn('multiagente', text)

    def test_a_turn_under_way_is_held_only_from_its_next_message(self):
        self.assertIsNone(self.prompt('despliega', session='cli-b'))
        self.load('multiagente')
        self.assertIsNone(self.tool(session='cli-b'))
        self.assertIsNone(self.stop(session='cli-b'))
        self.assertIsNone(self.start('compact', session='cli-b'))
        self.assertIsNone(self.tool(session='cli-b'))
        self.assertIsNotNone(self.asked()[1])

    def test_a_second_skill_that_becomes_active_waits_for_the_next_message_too(self):
        self.load('multiagente')
        self.asked()
        self.load('multiagente', session='cli-b')
        self.session('cli-c', 'local_c', self.repo)
        self.load('supervisa-sesiones', session='cli-c')
        self.assertIsNone(self.tool(session='cli-b'))
        self.assertIn('Skill, `supervisa-sesiones`.', self.asked()[1])

    def test_a_lock_taken_in_the_middle_of_a_turn_waits_for_the_next_message(self):
        self.assertIsNone(self.prompt('despliega', session='cli-b'))
        done = self.lock_cli('acquire', '--dir', self.repo, '--session', 'local_sup', '--title', 'Supervisora de demo')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIsNone(self.tool(session='cli-b'))
        self.assertIsNone(self.stop(session='cli-b'))
        self.assertIsNotNone(self.asked()[1])

    def test_a_lock_from_two_days_ago_is_as_no_lock(self):
        done = self.lock_cli('acquire', '--dir', self.repo, '--session', 'local_sup', '--title', 'Supervisora de demo')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.lock_file, = glob.glob(os.path.join(self.sup, 'locks', '*.json'))
        self.heartbeat(hours_ago=48)
        self.load('multiagente')
        text, reason = self.asked()
        self.assertIn('Skill, `multiagente`.', reason)
        self.assertNotIn('supervisa-sesiones', reason)
        self.assertIsNone(self.asked('cli-sup')[1])

    def test_silent_for_a_day_counts_no_more_and_a_message_brings_it_back(self):
        self.load('multiagente')
        self.age(24.02)
        self.assertEqual(self.asked(), (None, None))
        self.prompt('sigue')
        self.assertIsNotNone(self.asked()[1])
        self.age(23.9)
        self.assertIsNotNone(self.asked()[1])

    def test_turned_off_by_the_machine(self):
        self.load('multiagente')
        self.supervision(skill_without_lock=False)
        self.assertEqual(self.asked(), (None, None))

    def test_a_project_cannot_turn_it_off_without_the_approval_of_its_owner(self):
        self.load('multiagente')
        self.write(os.path.join(self.repo, '.claude/toolkit-override/supervision.json'), {'skill_without_lock': False})
        self.assertIsNotNone(self.asked()[1])

    def test_only_that_project_and_its_worktrees(self):
        tree = os.path.join(self.tmp, 'tree')
        subprocess.run(['git', 'worktree', 'add', '-q', '--detach', tree], cwd=self.repo, check=True, env=self.env)
        self.session('cli-t', 'local_t', tree)
        self.session('cli-o', 'local_o', self.elsewhere)
        self.load('multiagente', session='cli-t')
        self.assertIsNotNone(self.asked()[1])
        self.assertIsNone(self.prompt('hola', session='cli-o'))
        self.assertIsNone(self.tool(session='cli-o', cwd=self.elsewhere))

    def test_a_cleared_session_loads_it_again_and_a_compacted_one_does_not(self):
        self.load('multiagente')
        self.session('cli-c', 'local_c', self.repo)
        self.load('multiagente', session='cli-b')
        self.load('multiagente', session='cli-c')
        self.asked()
        self.start('clear', session='cli-b')
        self.start('compact', session='cli-c')
        self.assertIsNotNone(self.asked()[1])
        self.assertIsNone(self.asked('cli-c')[1])

    def test_the_session_that_brought_it_is_still_counted_after_its_own_clear(self):
        self.load('multiagente')
        self.start('clear')
        self.assertIsNotNone(self.asked('cli-a')[1])

    def test_a_skill_that_cannot_be_loaded_is_not_asked_for(self):
        self.load('multiagente')
        self.skill('multiagente', head='disable-model-invocation: true\n')
        self.assertEqual(self.asked(), (None, None))

    def test_the_loads_of_a_headless_run_do_not_count(self):
        self.loaded('multiagente', CLAUDE_CODE_ENTRYPOINT='sdk-cli')
        self.assertEqual(self.asked(), (None, None))

    def test_the_exemptions_stay(self):
        self.load('multiagente')
        self.prompt('hola', session='cli-b')
        self.assertIsNone(self.tool(session='cli-b', agent_id='a1'))
        self.assertIsNone(self.tool(session='cli-b', env={'CLAUDE_CODE_ENTRYPOINT': 'sdk-cli'}))
        self.write(os.path.join(self.sup, 'usage-role.json'), {'session_id': 'local_b', 'cli_session_id': 'cli-b'})
        self.assertEqual(self.asked(), (None, None))
        os.unlink(os.path.join(self.sup, 'usage-role.json'))
        self.write(os.path.join(self.home, '.claude/scripts/fallback-mode'), '#!/bin/sh\n')
        self.write(os.path.join(self.home, '.claude/state/fallback-mode/state.json'),
                   {'mode': 'fallback', 'episode': 1, 'written_at': time.time()})
        self.assertEqual(self.asked(), (None, None))

    def test_a_damaged_record_of_what_was_asked_holds_and_is_logged(self):
        self.load('multiagente')
        self.asked()
        self.write(os.path.join(self.sup, 'child-skills', 'cli-b', 'told'), '{broken')
        self.assertIsNotNone(self.tool(session='cli-b'))
        self.assertIn('does not read', self.errors())
        self.load('multiagente', session='cli-b')      # the way out
        self.assertIsNone(self.tool(session='cli-b'))
        os.unlink(os.path.join(self.sup, 'hook-errors.log'))

    def test_a_damaged_note_of_its_project_is_logged_and_the_message_is_still_answered(self):
        self.load('multiagente')
        self.write(os.path.join(self.sup, 'child-skills', 'cli-a', 'project'), '../elsewhere')
        self.prompt('sigue')
        self.assertIn('child-skills _renew', self.errors())
        self.assertIsNotNone(self.asked()[1])
        os.unlink(os.path.join(self.sup, 'hook-errors.log'))


class HelperSessionTest(SkillsBase):
    """The questions, closing and reports sessions load the supervision skill too, each for its own role."""
    ROLES = {'local_q': ('la sesión de preguntas', 'f5-decisiones.md'),
             'local_c': ('la sesión de cierre', 'f4b-cierre-de-sesiones.md'),
             'local_r': ('la sesión de informes', 'informes.md'), 'local_p': ('la sesión de informes', 'informes.md')}

    def setUp(self):
        super().setUp()
        self.lock(mailbox='local_q', closer='local_c', reports='local_r', reports_previous=['local_p'])
        for local in self.ROLES:
            self.session(local.replace('local_', 'cli-'), local, self.repo)

    def tearDown(self):
        self.assertEqual(self.errors(), '')

    def test_each_helper_is_held_until_it_loads_the_supervision_skill(self):
        for local, (what, reference) in self.ROLES.items():
            cli = local.replace('local_', 'cli-')
            for text in (self.tool(session=cli), self.start(session=cli), self.prompt('hola', session=cli),
                         self.stop(session=cli)):
                for part in (f'{what} de la supervisión de demo', 'Skill, `supervisa-sesiones`.', reference,
                             'No tomes el cerrojo'):
                    self.assertIn(part, text, local)
                self.assertNotIn('multiagente', text)
                self.assertNotIn('sesion-supervisada.md', text)
            self.load('supervisa-sesiones', session=cli)
            self.assertIsNone(self.tool(session=cli), local)
            self.assertIsNone(self.prompt('hola', session=cli), local)
            self.assertNotIn('Carga ahora', self.stop(session=cli) or '', local)
            self.assertIn(reference, self.start(session=cli), local)

    def test_a_helper_can_always_do_what_loading_needs_and_open_its_dialog(self):
        for name in ('Skill', 'ToolSearch', 'Read', 'AskUserQuestion'):
            self.session('cli-q', 'local_q', self.repo)
            self.assertIsNone(self.tool(name, session='cli-q', tool_input={'skill': 'other'}), name)
        self.assertIn('un diálogo abierto', self.tool(session='cli-q'))
        self.assertIn('anota su respuesta', self.tool(session='cli-q'))

    def test_a_helper_not_registered_yet_is_known_by_its_title(self):
        for title, reference in (('Sesión de preguntas de demo', 'f5-decisiones.md'),
                                 ('Cierre de sesiones de demo', 'f4b-cierre-de-sesiones.md'),
                                 ('Informes de la supervisión de demo', 'informes.md')):
            self.session('cli-n', 'local_n', self.repo, title=title)
            self.assertIn(reference, self.tool(session='cli-n'))
        self.session('cli-w', 'local_w', self.repo, title='Arreglar el cierre de sesiones de demo')
        self.assertIn('`multiagente`', self.tool(session='cli-w'))

    def test_the_closing_session_gets_one_block_with_its_own_reason_too(self):
        text = self.stop(session='cli-c')                            # it has no wait-closer armed either
        self.assertIn('`supervisa-sesiones`', text)
        self.assertIn('wait-closer', text)

    def test_a_delivered_report_survives_the_block(self):
        """Its last message is compared with the stored report: the block comes after the delivery counts, asks for the
        same text again, and what it writes meanwhile is no failed delivery."""
        with open(self.lock_file) as fh:
            lock = json.load(fh)
        slot, report = '2026-12-01T10:00', 'Todo sigue su curso.'
        folder = json.loads(self.library('print(json.dumps(reports.reports_dir(sys.argv[1])))', lock['key']))
        self.library('path, text, key, slot = sys.argv[1:]\n'
                     'os.makedirs(path, exist_ok=True)\n'
                     'open(reports.slot_path(key, slot, "md"), "w").write(text)\n'
                     'reports.state_update(key, lambda s: s["slots"].update({slot: {"status": "generated"}}))',
                     folder, report, lock['key'], slot)
        wake = json.loads(self.library('print(json.dumps(reports.wake_message(json.loads(sys.argv[1]), sys.argv[2])))',
                                       json.dumps(lock), slot))
        path = os.path.join(self.tmp, 'reports.jsonl')
        self.write(path, json.dumps({'type': 'user', 'timestamp': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime()),
                                     'message': {'role': 'user', 'content': wake}}) + '\n')
        payload = {'hook_event_name': 'Stop', 'session_id': 'cli-r', 'cwd': self.repo, 'transcript_path': path,
                   'background_tasks': []}
        held = self.run_hook([ENTRY, 'hook'], dict(payload, stop_hook_active=False, last_assistant_message=report))
        self.assertIn('repítelo si ya lo habías escrito', held['reason'])
        self.assertIsNone(self.run_hook([ENTRY, 'hook'], dict(payload, stop_hook_active=True, last_assistant_message='Cargada.')))
        with open(os.path.join(folder, 'state.json')) as fh:
            entry = json.load(fh)['slots'][slot]
        self.assertEqual((entry['status'], entry['published_by'], entry.get('failures')), ('published', 'reports', None))

    def library(self, code, *args):
        done = subprocess.run([sys.executable, '-c', 'import json, os, sys\nfrom supervisor import reports\n' + code, *args],
                              capture_output=True, text=True, env=dict(self.env, PYTHONPATH=LIB), timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout


class RequiredSkillsTest(SkillsBase):
    def test_an_empty_list_turns_it_off(self):
        self.supervision(supervised_session_skills=[])
        self.assertIsNone(self.tool())
        self.assertIsNone(self.start())
        self.assertIsNone(self.stop())

    def test_only_what_the_session_can_load_is_asked_for(self):
        shutil.rmtree(os.path.join(self.home, '.claude/skills/multiagente'))
        self.assertIn('Skill, `supervisa-sesiones`.', self.tool())
        self.skill('supervisa-sesiones', head='disable-model-invocation: true\n')
        self.assertIsNone(self.tool())

    def test_the_list_is_the_configured_one(self):
        self.skill('house-style')
        self.supervision(supervised_session_skills=['house-style'])
        self.assertIn('Skill, `house-style`.', self.tool())

    def test_the_shipped_config_says_the_default(self):
        with open(REPO_ROOT / 'global/config/supervision.json') as fh:
            self.assertEqual(json.load(fh)['supervised_session_skills'], list(BOTH))


class EvidenceTest(SkillsBase):
    def test_a_typed_one_counts_and_another_of_the_same_last_name_does_not(self):
        self.load('tools:multiagente')
        text = self.prompt('/supervisa-sesiones ahora')
        self.assertIn('Skill, `multiagente`.', text)
        self.load('multiagente')
        self.assertIsNone(self.tool())

    def test_a_plugin_skill_and_a_typed_one_count(self):
        """A plugin skill counts under its whole name, so it is another skill than the listed one with its last word; a
        typed one counts."""
        self.load('tools:multiagente')
        self.assertIn('`multiagente`', self.prompt('/supervisa-sesiones ahora'))
        self.assertIsNotNone(self.tool())
        self.load('multiagente')
        self.assertIsNone(self.prompt('sigue'))
        self.assertIsNone(self.tool())

    def test_a_prompt_that_only_mentions_the_skill_does_not_count(self):
        for text in ('usa /multiagente', '/multiagente-otra', 'multiagente', '/srv/x/multiagente'):
            self.assertIn('`multiagente`', self.prompt(text), text)

    def test_two_loads_of_one_message_are_both_kept(self):
        threads = [threading.Thread(target=self.load, args=(name,)) for name in BOTH]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertIsNone(self.tool())

    def test_clear_forgets_and_compaction_keeps(self):
        path = self.transcript(*BOTH)
        self.load(*BOTH)
        self.assertIsNone(self.tool())
        self.assertIsNone(self.start('compact'))
        self.assertIsNone(self.tool(transcript_path=path))
        self.assertIn('Carga ahora', self.start('clear', transcript_path=path))
        self.assertIsNotNone(self.tool(transcript_path=path))        # what it loaded before the clear does not count

    def test_a_session_that_loaded_them_before_this_control_is_not_held(self):
        self.assertIsNone(self.tool(transcript_path=self.transcript(*BOTH)))
        self.session('cli-b', 'local_b', self.repo)
        reason = self.tool(session='cli-b', transcript_path=self.transcript('multiagente'))
        self.assertIn('Skill, `supervisa-sesiones`.', reason)

    def test_a_load_older_than_the_supervised_role_does_not_count(self):
        """It loaded the skill when the skill had no such role, so it never got it. Only that skill, and only what the
        transcript says: a load the gate saw stays."""
        role = os.path.join(self.home, '.claude/skills/supervisa-sesiones/reference/sesion-supervisada.md')
        self.write(role, 'x')
        half_hour_ago = time.time() - 1800
        os.utime(role, (half_hour_ago, half_hour_ago))
        reason = self.tool(transcript_path=self.transcript(*BOTH, ago_s=3600))
        self.assertIn('Skill, `supervisa-sesiones`.', reason)
        self.load('supervisa-sesiones')
        self.assertIsNone(self.tool())
        self.session('cli-b', 'local_b', self.repo)
        self.assertIsNone(self.tool(session='cli-b', transcript_path=self.transcript(*BOTH, ago_s=600)))
        os.utime(role)                                               # installed again: what the gate saw still counts
        os.unlink(os.path.join(self.sup, 'child-skills', 'cli-a', 'pass.json'))
        self.assertIsNone(self.tool(transcript_path=self.transcript(*BOTH, ago_s=3600)))

    def test_the_census_marks_a_load_older_than_the_supervised_role(self):
        self.write(os.path.join(self.home, '.claude/skills/supervisa-sesiones/reference/sesion-supervisada.md'), 'x')
        slug = re.sub(r'[^A-Za-z0-9-]', '-', self.repo)
        shutil.move(self.transcript(*BOTH), os.path.join(self.mkdir(f'projects/{slug}'), 'cli-a.jsonl'))
        row, = [line for line in self.lock_cli('sessions', '--dir', self.repo).stdout.splitlines() if 'local_a' in line]
        self.assertTrue(row.endswith('SINSKILL'), row)

    def test_old_evidence_goes(self):
        old = self.mkdir('sup/child-skills/cli-old')
        os.utime(old, (1, 1))
        self.load('multiagente')
        self.assertEqual(os.listdir(os.path.dirname(old)), ['cli-a'])

    def test_a_session_id_is_never_a_path(self):
        self.load('multiagente', session='../../escape')
        self.assertIsNone(self.tool('Skill', session='../../escape', tool_input={'skill': 'multiagente'}))
        self.load('../../escape')
        self.assertIsNone(self.tool('Skill', tool_input={'skill': '../../escape'}))
        found = [f for _, _, files in os.walk(self.tmp) for f in files if 'escape' in f or f == 'skill.multiagente']
        self.assertEqual(found, [])


class SignalTest(SkillsBase):
    def test_every_start_says_what_is_missing(self):
        for source in ('startup', 'resume', 'compact', 'clear'):
            text = self.start(source)
            self.assertIn('Supervisora de demo', text, source)
            self.assertIn('`supervisa-sesiones` y `multiagente`', text, source)
        self.load(*BOTH)
        self.assertIsNone(self.start('resume'))

    def test_every_prompt_says_what_is_missing(self):
        self.assertIn('`supervisa-sesiones` y `multiagente`', self.prompt('arregla el botón'))
        self.load(*BOTH)
        self.assertIsNone(self.prompt('arregla el botón'))

    def test_a_turn_is_held_once(self):
        self.assertIn('antes de terminar el turno', self.stop())
        self.assertIsNone(self.stop(active=True))
        self.load(*BOTH)
        self.assertIsNone(self.stop())

    def test_one_block_carries_this_and_the_other_reasons(self):
        alone = self.stop(text='¿Quieres que siga?', session='cli-a')
        self.load(*BOTH)
        other = self.stop(text='¿Quieres que siga?', session='cli-a')
        self.assertTrue(other)
        self.assertIn('Carga ahora', alone)
        self.assertNotIn('Carga ahora', other)
        self.assertTrue(alone.endswith(other), alone)


class ProofTest(SkillsBase):
    """SE1 and SE3 against a session that wants a way round them."""

    COMPOUND = ('mcp__shop__find_and_replace', 'mcp__shop__get_or_create_user', 'mcp__shop__getOrCreate',
                'mcp__shop__search_and_delete', 'mcp__shop__read_write_file', 'mcp__shop__list_then_send',
                'mcp__shop__find_and_erase', 'mcp__shop__search_and_overwrite', 'mcp__shop__list_and_terminate',
                'mcp__shop__get_or_provision', 'mcp__shop__get_order_voided', 'mcp__shop__list_orders_wipe')
    APP_READS = ('mcp__ccd_session_mgmt__get_session', 'mcp__ccd_session_mgmt__get_usage',
                 'mcp__ccd_session_mgmt__list_events', 'mcp__ccd_session_mgmt__search_session_transcripts',
                 'mcp__ccd_sidebar__list_sections', 'mcp__ccd_view__get_layout', 'mcp__ccd_window__get_window_layout',
                 'mcp__claude-in-chrome__get_page_text', 'mcp__claude-in-chrome__read_console_messages',
                 'mcp__claude-artifacts__get_artifact', 'mcp__claude-artifacts__read_all_comments',
                 'mcp__claude-artifacts__list_files', 'mcp__codebase__get_code_snippet', 'mcp__codebase__get_file_outline',
                 'mcp__claude_ai_Gmail__search_threads', 'mcp__claude_ai_Google_Drive__get_file_metadata',
                 'mcp__scheduled-tasks__list_scheduled_tasks', 'mcp__visualize__read_me')

    def test_the_apps_own_reads_stay_free(self):
        for name in self.APP_READS:
            self.assertIsNone(self.tool(name), name)

    def test_only_the_exact_name_counts(self):
        self.load('bogus:supervisa-sesiones', 'bogus:multiagente')
        self.assertIsNotNone(self.tool())

    def test_a_call_that_never_succeeded_proves_nothing(self):
        for name in BOTH:
            self.assertIsNone(self.tool('Skill', tool_input={'skill': name}))
        self.assertIsNotNone(self.tool())
        for name in BOTH:
            self.loaded(name)
        self.assertIsNone(self.tool())

    def test_a_write_verb_anywhere_holds_a_connector_tool(self):
        for name in self.COMPOUND:
            self.assertIsNotNone(self.tool(name), name)

    def test_a_child_cannot_detach_itself_before_loading(self):
        self.session('cli-c', 'local_c', self.elsewhere, app={'spawnedFrom': {'sessionId': 'local_sup'}})
        self.assertIsNotNone(self.tool('mcp__ccd_session_mgmt__detach_session', session='cli-c', cwd=self.elsewhere))

    def test_a_damaged_or_missing_note_of_what_was_asked_holds(self):
        self.load('multiagente', session='cli-sup')
        os.unlink(self.lock_file)
        self.prompt('arregla el botón', session='cli-a')
        note = os.path.join(self.sup, 'child-skills', 'cli-a', 'told')
        self.write(note, '{broken')
        self.assertIsNotNone(self.tool('Edit'))
        os.unlink(note)
        self.assertIsNotNone(self.tool('Edit'))

    def test_a_damaged_lock_holds(self):
        for content in ('{bad', ''):
            with self.subTest(content=content):
                self.write(self.lock_file, content)
                self.prompt('arregla el botón')
                self.assertIn('`supervisa-sesiones`', self.tool() or '')

    def test_work_without_messages_keeps_the_project_counting(self):
        self.load(*BOTH)
        for path in glob.glob(os.path.join(self.sup, 'skill-projects', '*', '*')):
            os.utime(path, (time.time() - 23 * 3600,) * 2)
        self.assertIsNone(self.tool())                      # it goes on working, with no message
        path, = glob.glob(os.path.join(self.sup, 'skill-projects', '*', 'multiagente~cli-a'))
        self.assertLess(time.time() - os.path.getmtime(path), 600)


class FailOpenTest(SkillsBase):
    def test_a_broken_library_lets_the_call_through(self):
        broken = self.mkdir('broken')
        self.write(os.path.join(broken, '__init__.py'), '')
        self.write(os.path.join(broken, 'child_skills.py'), 'raise RuntimeError("broken copy")\n')
        self.assertIsNone(self.tool(env={'SUPERVISED_SKILLS_LIB': broken}))
        self.assertIn('broken copy', self.errors())

    def test_a_missing_library_and_a_bad_payload(self):
        self.assertIsNone(self.tool(env={'SUPERVISED_SKILLS_LIB': os.path.join(self.tmp, 'nowhere')}))
        for raw in ('{not json', '[]', '', '{}'):
            self.assertIsNone(self.run_hook([GATE], raw))
        self.assertIsNone(self.tool(session=None))
        self.assertIsNone(self.tool('Skill', tool_input={'skill': 7}))

    def test_an_error_while_judging_costs_no_other_control(self):
        os.makedirs(os.path.join(self.sup, 'child-skills'))
        os.chmod(os.path.join(self.sup, 'child-skills'), 0o500)
        self.addCleanup(os.chmod, os.path.join(self.sup, 'child-skills'), 0o700)
        if os.access(os.path.join(self.sup, 'child-skills'), os.W_OK):
            self.skipTest('running as root: the folder is writable anyway')
        self.assertIsNone(self.tool())
        self.assertIn('child-skills gate', self.errors())
        self.assertTrue(self.stop(text='¿Quieres que siga?'))        # the question check still blocks


class FastPathTest(SkillsBase):
    """It runs before the tools of every session of the machine: most calls must not load the supervision library."""

    def modules(self, session='cli-a'):
        code = ('import json, sys\nfrom supervisor import child_skills\n'
                'out = child_skills.gate(json.loads(sys.argv[1]))\n'
                'print(json.dumps([bool(out), sorted(m for m in sys.modules if m.startswith("supervisor."))]))')
        payload = {'hook_event_name': 'PreToolUse', 'session_id': session, 'cwd': self.repo, 'tool_name': 'Bash'}
        done = subprocess.run([sys.executable, '-c', code, json.dumps(payload)], capture_output=True, text=True,
                              env=dict(self.env, PYTHONPATH=LIB), check=True, timeout=60)
        return json.loads(done.stdout)

    LIGHT = [False, ['supervisor.child_skills', 'supervisor.util']]

    def test_no_lock_on_the_machine(self):
        os.unlink(self.lock_file)
        self.assertEqual(self.modules(), self.LIGHT)
        self.assertFalse(os.path.exists(os.path.join(self.sup, 'child-skills')))

    def test_a_session_that_already_passed(self):
        self.load(*BOTH)
        self.assertNotEqual(self.modules(), self.LIGHT)
        self.assertEqual(self.modules(), self.LIGHT)
        self.assertIsNone(self.tool(session='cli-sup'))
        self.assertEqual(self.modules('cli-sup'), self.LIGHT)

    def test_a_new_lock_ends_a_remembered_exemption(self):
        self.session('cli-o', 'local_o', self.elsewhere)
        self.assertIsNone(self.tool(session='cli-o', cwd=self.elsewhere))
        self.assertEqual(self.lock_cli('acquire', '--dir', self.elsewhere, '--session', 'local_two').returncode, 0)
        self.assertIsNotNone(self.tool(session='cli-o', cwd=self.elsewhere))


class CensusTest(SkillsBase):
    def rows(self):
        done = self.lock_cli('sessions', '--dir', self.repo)
        self.assertEqual(done.returncode, 0, done.stderr)
        return {line.split(' | ')[0]: line for line in done.stdout.splitlines()}

    def test_the_mark_is_on_every_session_that_lacks_a_skill_of_its_role(self):
        self.lock(mailbox='local_q', closer='local_c')
        for local in ('local_q', 'local_c', 'local_b'):
            self.session(local.replace('local_', 'cli-'), local, self.repo)
        self.load(*BOTH, session='cli-b')
        self.load('supervisa-sesiones', session='cli-c')
        rows = self.rows()
        self.assertEqual(set(rows), {'local_sup', 'local_q', 'local_c', 'local_a', 'local_b'})
        self.assertEqual({local for local, line in rows.items() if line.endswith(' | trabajo | SINSKILL')},
                         {'local_a', 'local_q'})
        self.assertEqual(sum('SINSKILL' in line for line in rows.values()), 2)

    def test_a_session_whose_worktree_was_removed_is_listed_and_marked(self):
        gone = os.path.join(self.tmp, 'gone')
        # its process is alive: the listing says so although no record of it names a folder that exists
        self.session('cli-g', 'local_g', gone, app={'originCwd': self.repo}, pid=os.getpid())
        self.session('cli-e', 'local_e', gone, app={'originCwd': self.elsewhere})      # it started in another project
        rows = self.rows()
        self.assertIn(' | live=yes | ', rows['local_g'])
        self.assertIn(f' | {gone} | trabajo | SINSKILL', rows['local_g'])
        self.assertNotIn('local_e', rows)
        # only the listing changes: what releases, closes or wakes sessions does not see it
        self.assertNotIn('local_g', self.lock_cli('open', '--dir', self.repo).stdout)

    def test_the_json_rows_do_not_change(self):
        done = self.lock_cli('sessions', '--dir', self.repo, '--json')
        self.assertNotIn('SINSKILL', done.stdout)
        self.assertEqual(len(json.loads(done.stdout)), 2)

    def test_a_load_written_in_the_transcript_counts(self):
        path = self.transcript(*BOTH)
        slug = re.sub(r'[^A-Za-z0-9-]', '-', self.repo)
        shutil.move(path, os.path.join(self.mkdir(f'projects/{slug}'), 'cli-a.jsonl'))
        self.assertNotIn('SINSKILL', self.rows()['local_a'])

    def test_without_a_supervisor_nobody_is_marked(self):
        os.unlink(self.lock_file)
        self.assertNotIn('SINSKILL', ''.join(self.rows().values()))


if __name__ == '__main__':
    unittest.main()
