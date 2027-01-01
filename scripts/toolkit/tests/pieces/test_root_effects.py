"""The routes that the gate of the root did not stop, and what is found afterwards by its effect (H2, H39, H53 of
supervision-hierarchy). The calls of the second part really run, in the synthetic project, between the two events of the hook."""
import compileall
import importlib
import json
import os
import re
import resource
import shutil
import statistics
import subprocess
import sys
import time
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_carriers import carriers, missions
from scripts.toolkit.tests.pieces.test_hierarchy_findings import watch as mission_watch
from scripts.toolkit.tests.pieces.test_hierarchy_hook import HookBase
from scripts.toolkit.tests.pieces.test_root_gate import COUNT, DENY, GateBase, root_gate, settings
from scripts.toolkit.tests.pieces.test_supervised_skills_gate import GATE

AUTO_MERGE, NEW_TASK, RUN_TASK = ('mcp__ccd_pr__set_auto_merge', 'mcp__scheduled-tasks__create_scheduled_task',
                                  'mcp__scheduled-tasks__run_scheduled_task')
CLOUD = 'mcp__ccd_session__move_to_cloud'


class BeforeTest(GateBase):
    """What is denied before it happens."""

    def given(self, tool, caller=None, **given):
        out = root_gate.gate(self.event(tool_name=tool, tool_input=given, **(caller or {})))
        return out and json.loads(out)['hookSpecificOutput']['permissionDecisionReason']

    def test_somebody_unknown_is_not_the_root(self):
        """Decision of the coordinator: a call with an agent in it is not the root's. It passes and is counted (before: publishing was refused)."""
        for command in ('git push origin main', 'git merge x', 'gh pr merge 7', 'gh workflow run x.yml', 'gh release create v2', 'make deploy',
                        './install.sh install', 'git reset --hard HEAD~1', 'supervisor-lock integrate -- make merge', 'echo x > src/a.py',
                        'git commit -am x', "claude -p 'do it'"):
            self.assertEqual(self.gate(command, agent_id='lost'), '', command)
        self.assertEqual(self.gate(path=os.path.join(self.repo, 'src/a.py'), agent_id='lost'), '')
        self.assertEqual({tuple(one[:2]) for one in self.log()}, {(COUNT, 'unknown')})

    def test_a_merge_through_the_api(self):
        api = 'https://api.github.test/repos/o/r'
        self.every(DENY, {'pr-merge': [f'curl -X PUT {api}/pulls/3/merge', f'curl -sS -XPUT -H "A: b" {api}/pulls/3/merge', f'curl --request=PUT {api}/pulls/3/merge',
                                       f"curl -X PUT -d '{{}}' '{api}/pulls/3/merge?x=1'", f'wget --method=PUT {api}/pulls/3/merge', f'http PUT {api}/pulls/3/merge',
                                       'curl -X PUT https://gitlab.test/api/v4/projects/1/merge_requests/3/merge',
                                       f"curl {api[:24]}/graphql -d 'mutation {{ mergePullRequest(input: {{}}) {{ x }} }}'"],
                          'merge': [f'curl -d base=main {api}/merges'], 'push': [f'curl -X PATCH {api}/git/refs/heads/main -d sha=1'],
                          'workflow': [f"curl --json '{{}}' {api}/actions/workflows/x.yml/dispatches"]})
        self.harmless(f'curl {api}/pulls/3/merge', f'curl -s {api}/pulls', f'curl -I {api}/merges', 'curl -X POST https://example.test/a -d x')

    def test_the_automatic_merge_of_the_app(self):
        self.assertIn('pull request', self.given(AUTO_MERGE, enabled=True, url='u'))
        self.assertEqual(self.given(AUTO_MERGE, enabled=False, url='u'), '')
        self.assertEqual(self.given(AUTO_MERGE, {'agent_id': 'lost'}, enabled=True, url='u'), '')

    def test_another_agent_from_the_shell(self):
        brief = os.path.join(self.tmp, 'brief.md')
        self.write(brief, 'do it\n')
        routes = ["claude -p 'do it'", "claude --print 'do it'", "claude --bg 'do it'", "claude -p <<< 'do it'", "codex exec 'do it'", 'claude-fallback',
                  f'fallback-mode run add --cwd . --brief-file {brief} --check true']
        self.every(DENY, {'launch': routes})
        self.assertIn('Mission: none', self.gate(routes[0]))
        rec = self.mission()
        self.write(brief, f'do it\nMission: {rec["id"]}\n')
        self.harmless("claude -p 'look\nMission: none'", f"claude --bg 'do it\nMission: {rec['id']}'", routes[-1], "codex exec 'look\nMission: none'",
                      'claude --version', 'claude mcp list', 'claude plugin list', 'fallback-mode status', 'fallback-mode run list', 'codex --help')
        self.harmless(f"claude -p 'look' < {brief}")
        self.write(brief, 'do it\n')
        self.every(DENY, {'launch': [f'claude -p < {brief}']})
        self.assertEqual(self.judge("claude -p 'look' < nothing.md")[:2], (COUNT, 'launch'))
        self.assertEqual(self.judge("claude -p 'x\nMission: m-nobody'")[:2], (DENY, 'launch'))
        self.assertEqual(self.judge('claude -p "$(cat x)"')[:2], (COUNT, 'launch'))

    def test_a_workflow_and_a_scheduled_task(self):
        script = "export const meta = {name: 'x'}\nawait agent('do it')\n"
        self.assertIn('Mission: none', self.given('Workflow', script=script))
        self.assertEqual(self.given('Workflow', script='// Mission: none\n' + script), '')
        path = os.path.join(self.tmp, 'w.js')
        self.write(path, script)
        self.assertIn('Mission: none', self.given('Workflow', scriptPath=path))
        self.write(path, f'// Mission: {self.mission()["id"]}\n' + script)
        self.assertEqual(self.given('Workflow', scriptPath=path), '')
        self.assertIn('Mission: none', self.given(NEW_TASK, taskId='x', prompt='do it', description='x'))
        self.assertEqual(self.given(NEW_TASK, taskId='x', prompt='do it\nMission: none', description='x'), '')
        self.assertEqual(root_gate.gate(self.event('cli-a', tool_name='Workflow', tool_input={'script': script})), '')

    def test_what_waits_for_its_hour(self):
        self.every(DENY, {'push': ["at now <<< 'git push origin main'", "batch <<'E'\ngit push origin main\nE", "at now + 1 minute <<< 'cd x; git push origin main'"]})
        self.write(os.path.join(self.repo, 'later'), 'git push origin main\n')
        self.every(DENY, {'push': ['at now < later', 'at now -f later']})
        self.harmless("at now <<< 'git log'", 'at -l')

    def test_the_recipe_of_a_target(self):
        self.write(os.path.join(self.repo, 'Makefile'), 'B ?= main\n.PHONY: ship up\nship: build\n\t@git push origin main\nup:\n\tdocker compose -f prod.yml up -d\n'
                                                        'build:\n\techo ok\nall: ship\nlint:\n\truff check .\n')
        self.every(DENY, {'push': ['make ship', 'make all', f'make -C {self.repo} ship']})
        self.every(COUNT, {'stack': ['make up', 'docker compose -f prod.yml up -d', 'docker-compose up -d']})
        self.harmless('make lint', 'make build', 'make nothing', 'docker compose ps')

    def test_a_file_that_is_no_product(self):
        self.harmless('git log > /tmp/d.txt', 'gh run list | tee /tmp/a/b.log')
        self.assertEqual(self.judge(path='/tmp/d.txt'), root_gate.Verdict())
        self.assertEqual(self.judge('echo x > /etc/y').cls, 'write')
        notes = os.path.join(self.home, 'notes')
        said = self.gate(path=os.path.join(notes, 'a.md'))
        self.assertIn('root_write_dirs', said)
        self.assertIn('.claude/toolkit-override/supervision.json', said)
        self.folders(notes)
        self.assertEqual(self.gate(path=os.path.join(notes, 'a.md')), '')
        self.assertEqual(self.gate(path=os.path.join(notes, 'new/folder/a.md')), '')

    def test_the_installer_and_its_reason(self):
        said = self.gate('./install.sh install')
        self.assertIn('no ejecuta acciones', said)
        self.assertIn('también instalar', said)


class EffectBase(HookBase):
    def setUp(self):
        super().setUp()
        self.effects = importlib.import_module(root_gate.__name__.replace('root_gate', 'root_effects'))
        self.origin = os.path.join(self.tmp, 'origin.git')
        subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', self.origin], check=True, env=self.env)
        self.git('remote', 'add', 'origin', self.origin)
        self.git('push', '-q', 'origin', 'main')
        self.calls = 0
        self.env.update({f'GIT_{who}_{what}': value for who in ('AUTHOR', 'COMMITTER')
                         for what, value in (('NAME', 't'), ('EMAIL', 't@example.test'))})
        self.env['FALLBACK_MODE_HOME'] = os.path.join(self.tmp, 'fallback')

    def begin(self, command, tool='Bash', session='cli-sup', given=None, **extra):
        self.calls += 1
        event = dict({'tool_use_id': f'toolu_e{self.calls}', 'tool_input': dict({'command': command} if command else {}, **(given or {}))}, **extra)
        self.assertEqual(self.reason(self.tool(tool, session=session, **event)), '', command)
        return dict(event, tool_name=tool, session_id=session)

    def end(self, event, name='PostToolUse', **response):
        out = self.run_hook([GATE], dict({'cwd': self.repo, 'tool_response': response}, **event, hook_event_name=name))
        return out['hookSpecificOutput']['additionalContext'] if out else ''

    def run_it(self, command, cwd=None):
        subprocess.run(['bash', '-c', command], cwd=cwd or self.repo, env=self.env, check=True, capture_output=True)

    def does(self, command, hidden='', does=None, name='PostToolUse', **extra):
        """The call is written as `command`, and what really happens is `does`: a route that nobody reads in its text."""
        event = self.begin(hidden or './tools/unknown', **extra)
        self.run_it(does or command)
        return self.end(event, name)

    def found(self):
        return self.effects.findings(self.key)

    def told(self):
        return self.effects.news(self.key, {'checkout': self.repo})


class EffectTest(EffectBase):
    def test_the_main_branch_moved(self):
        said = self.does('git commit -q --allow-empty -m x && git push -q origin main')
        self.assertIn('main', said)
        self.assertIn('mission open', said)
        self.assertEqual({one['what'] for one in self.found()}, {'main'})
        self.assertEqual({one['ref'] for one in self.found()}, {'refs/heads/main', 'refs/remotes/origin/main'})
        self.assertIn('./tools/unknown', self.found()[0]['command'])
        cloud = importlib.import_module(self.effects.__name__.replace('root_effects', 'cloud'))
        cloud.begin_round()
        lost = self.told()
        cloud.drop_round()        # the round whose lines never came out
        lines = self.told()
        self.assertEqual(lines, lost)
        self.assertTrue(lines and all(line.startswith('ROOT executed main ') for line in lines), lines)
        self.assertRegex(lines[0], r'\b\d\d:\d\d\b')
        self.assertIn('./tools/unknown', lines[0])
        self.assertEqual(self.told(), [])

    def test_a_reference_written_by_hand(self):
        self.git('commit', '-q', '--allow-empty', '-m', 'x', cwd=self.tree)
        tip = self.git('rev-parse', 'HEAD', cwd=self.tree).strip()
        self.assertIn('main', self.does(f'echo {tip} > .git/refs/heads/main'))

    def test_what_was_already_published_is_only_brought(self):
        other = os.path.join(self.tmp, 'clone')
        self.run_it(f'git clone -q {self.origin} {other} && cd {other} && echo 2 > src/a.py && git commit -qam x && git push -q origin main')
        self.assertEqual(self.does('git fetch -q', hidden='./tools/bring'), '')
        self.assertEqual(self.does('git merge -q --ff-only origin/main', hidden='git pull --ff-only'), '')
        self.assertEqual(self.found(), [])

    def test_a_tracked_file_changed(self):
        for name, does in {'patch': 'sed -i s/1/2/ src/a.py', 'replaced': 'printf 3 > x.tmp && mv x.tmp src/a.py', 'deleted': 'rm src/a.py',
                           'restored': 'git checkout -q -- src/a.py', 'index': 'git rm -q src/a.py'}.items():
            with self.subTest(route=name):
                self.assertIn('src/a.py', self.does(does))
        self.assertEqual({one['what'] for one in self.found()}, {'file'})
        self.assertTrue(all(line.startswith('ROOT executed file ') for line in self.told()))

    def test_a_git_that_is_slow_to_list_hides_nothing(self):
        slow = os.path.join(self.tmp, 'slow')
        os.makedirs(slow)
        with open(os.path.join(slow, 'git'), 'w') as fh:
            fh.write(f'#!/bin/bash\n[[ " $* " == *" ls-tree -r --name-only "* ]] && sleep 0.3\nexec {shutil.which("git")} "$@"\n')
        os.chmod(os.path.join(slow, 'git'), 0o755)
        self.env['PATH'] = slow + os.pathsep + self.env['PATH']
        self.assertIn('src/a.py', self.does('sed -i s/1/2/ src/a.py'))

    def test_in_the_worktree_where_it_is(self):
        """Decision of the coordinator: of the worktrees only the one the call is in is looked at, unless it belongs to a mission (before: all)."""
        write = 'date +%N > src/a.py'
        self.assertEqual(self.does(f'cd {self.tree} && {write}'), '')
        self.assertIn('src/a.py', self.does(f'cd {self.tree} && {write}', cwd=self.tree))
        self.carried()
        self.assertEqual(self.does(f'cd {self.tree} && {write}', cwd=self.tree), '')

    def test_what_is_no_finding(self):
        for does in ('true', 'echo x > build-log && rm build-log', 'mkdir -p build && echo x > build/a', 'echo 1 > ../note'):
            self.assertEqual(self.does(does), '', does)
        self.git('commit', '-q', '--allow-empty', '-m', 'between two calls')
        self.assertEqual(self.does('true'), '')
        self.assertEqual(self.found(), [])
        line, = self.told()
        self.assertRegex(line, r'^MAIN moved without a mission: [0-9a-f]{12} between two calls$')

    def test_a_change_of_branch_is_no_changed_file(self):
        self.write(os.path.join(self.tree, 'src/a.py'), '9\n')
        self.git('commit', '-qam', 'other', cwd=self.tree)
        self.git('checkout', '-q', '--detach', cwd=self.tree)
        self.assertEqual(self.does('git checkout -q fix/y'), '')
        self.assertEqual(self.does('git checkout -q main'), '')
        self.assertIn('src/a.py', self.does('git checkout -q fix/y && echo 10 > src/a.py'))

    def test_a_big_repository_waits_for_the_round(self):
        self.effects.MAX_FILES, kept = 1, self.effects.MAX_FILES
        self.addCleanup(setattr, self.effects, 'MAX_FILES', kept)
        event = self.begin('./tools/unknown')
        self.run_it('echo 2 > src/a.py')
        self.write(os.path.join(self.repo, 'b'), '1')
        self.git('add', 'b')
        self.assertEqual(self.effects.after(dict(event, hook_event_name='PostToolUse')), '')
        self.assertEqual(self.found(), [])
        self.assertIn('repositorio es grande', self.effects.round_text(self.key, 0, self.repo))

    def test_a_folder_of_the_root_is_its_own(self):
        self.write(os.path.join(self.repo, 'docs/note.md'), '1')
        self.commit('notes')
        self.does('true')
        for free, count in (([os.path.join(self.repo, 'docs')], 0), ([], 1)):
            event = self.begin('./tools/unknown')
            self.run_it('echo 2 > docs/note.md')
            self.effects.after(dict(event, hook_event_name='PostToolUse'), free=free)
            self.assertEqual(len(self.found()), count)

    def test_it_failed_or_never_ended(self):
        """Decision of the coordinator: a call answers for what is there when it returns, never for what another one left (before: for both)."""
        self.assertIn('src/a.py', self.does('echo 2 > src/a.py', name='PostToolUseFailure'))
        self.begin('./tools/unknown')
        self.run_it('echo 3 > src/a.py')
        self.assertEqual(self.does('true', hidden='./tools/other'), '')

    def test_what_it_left_in_the_background(self):
        """Decision of the coordinator: it is a fact of the round, without an author (before: the command left running was named)."""
        event = self.begin('./tools/slow', given={'run_in_background': True})
        self.assertEqual(self.end(event, backgroundTaskId='b1'), '')
        self.run_it('git commit -q --allow-empty -m late && git push -q origin main')
        line, = self.told()
        self.assertRegex(line, r'^MAIN moved without a mission: \w+ late$')
        self.assertEqual(self.told(), [])

    def test_what_only_reads_is_no_suspect(self):
        """Decision of the coordinator: what happened meanwhile is a fact of the round, without an author (before: nothing was said)."""
        self.assertEqual(self.told(), [])
        for command in ('~/.claude/scripts/supervisor-lock watch --timeout 60', 'timeout 60 gh pr checks 3 --watch', 'git fetch -q', 'sleep 5; git log -1'):
            with self.subTest(command):
                self.assertEqual(self.does('git commit -q --allow-empty -m x && git push -q origin main && echo 2 > src/a.py', hidden=command), '')
                self.assertEqual([line.split(':')[0] for line in self.told()], ['MAIN moved without a mission'])
        self.assertEqual({one['what'] for one in self.found()}, {'moved'})

    def test_a_carrier_that_works_at_the_same_time(self):
        """Decision of the coordinator: a fact that names who was there, in the round and the report, and the root is not woken."""
        rec = self.carried()
        self.subagent('a1', ago_s=0)            # after the process of its session, which is this one
        self.run_it('date > src/y && git add src/y && git commit -qm y', cwd=self.tree)
        event = self.begin('./tools/long')
        self.run_it('git merge -q --no-ff -m join fix/y && git commit -q --allow-empty -m version && git push -q origin main')
        self.assertEqual((self.end(event), self.told()), ('', []))
        self.assertEqual({tuple(one['there'])[:1] for one in self.found()}, {(rec['id'],)})
        self.assertIn(f'while the root ran: ./tools/long (there too: {rec["id"]}', self.effects.report_text(self.key, 0))
        self.assertIn('sin culpar a nadie, 2: MAIN moved to ', root_gate.round_line(self.key, settings, time.time() - 60, cwd=self.repo))

    def test_the_root_joins_the_work_of_a_mission(self):
        """The commits are of a mission and nobody else is there: it was the root."""
        rec = self.carried()
        self.subagent('a1', ended=True, finished=True, ago_s=5000)
        self.run_it('date > src/y && git add src/y && git commit -qm y', cwd=self.tree)
        self.assertIn('rama principal', self.does('git merge -q --no-ff -m join fix/y'))
        self.assertTrue([line for line in self.told() if line.startswith('ROOT executed main ')])
        self.assertEqual(self.get(rec)['state'], 'open')

    def test_who_was_there(self):
        for name, comes, accused in (('a session', lambda: self.session(
                'cli-b', 'local_b', self.tree, pid=os.getpid()), False), ('dead', lambda: self.session(
                    'cli-b', 'local_b', self.tree, pid=2 ** 30), True), ('elsewhere', lambda: self.session(
                        'cli-b', 'local_b', self.elsewhere, pid=os.getpid()), True), ('helper', lambda: self.subagent('h', 'toolu_h'), False)):
            with self.subTest(name):
                comes()
                self.assertEqual(bool(self.does('git commit -q --allow-empty -m x')), accused)

    def test_its_command_says_it(self):
        """In `count`, where the gate lets all of them go ahead. Ruling of the coordinator: it is read where a command is run."""
        os.unlink(os.path.join(self.repo, '.claude/toolkit-override/supervision.json'))
        self.carried()
        self.subagent('a1')
        for hidden, accused in (("bash -c 'git tag v1'", True), ('env A=1 timeout 60 git tag -a v1 -m x', True), ('make release', True), ('composer deploy', True),
                                ('npm run merge', True), ('git merge fix/y', True), ('gh release create v1', True), ('npm run lint:merge', False),
                                ('git tag -l "v*"; ./tools/x', False), ('make -n release; ./tools/x', False), ('make deploy-check', False),
                                ('./tools/push.sh', False), ('python3 tools/tag', False), ('docker push app:1', False),
                                ('git push origin fix/y', False), ('git commit -m "merge"', False)):
            with self.subTest(hidden):
                before = len(self.found())
                self.does('git commit -q --allow-empty -m x', hidden=hidden)
                self.assertEqual([bool(one.get('there')) for one in self.found()[before:]], [not accused])

    def test_a_carrier_is_not_watched(self):
        self.carried()
        self.subagent('a1')
        event = self.begin('./tools/build', agent_id='a1', cwd=self.tree)
        self.run_it('echo 2 > src/a.py && git commit -qam x', cwd=self.tree)
        self.assertEqual(self.end(dict(event, cwd=self.tree)), '')
        self.does('true')
        self.assertEqual((self.found(), self.told()), ([], []))

    def test_somebody_unknown(self):
        """Decision of the coordinator: it is not the root, so its call is not looked at (before: it was, as unknown)."""
        self.assertEqual(self.does('echo 2 > src/a.py', agent_id='lost'), '')
        self.assertEqual(self.found(), [])

    def test_what_a_subagent_does_is_not_of_the_launch(self):
        self.carried(by='toolu_e1')
        event = self.begin(None, tool='Agent', given={'prompt': 'x\nMission: none', 'description': 'x'})
        self.run_it('git commit -q --allow-empty -m x && echo 2 > src/a.py')
        self.assertEqual(self.end(event), '')
        self.assertEqual(self.found(), [])

    def test_a_launch_that_is_counted(self):
        """Decision of the coordinator: in `count` a launch without a mission goes ahead, and the watcher says it once (before: it was refused). What was
        born by a route that nobody sees is no longer looked for."""
        self.mode('count')
        for tool, given in (('Agent', {'prompt': 'do it', 'description': 'an errand'}), ('Workflow', {'script': 'x'}), (CLOUD, {'summary': 'x'}),
                            (RUN_TASK, {'taskId': 'x'}), ('Bash', {'command': "claude -p 'do it'"})):
            with self.subTest(tool):
                self.begin(None, tool=tool, given=given)
                line, = self.told()
                self.assertRegex(line, r'^ROOT launched without a mission \S+ at \d\d:\d\d: \S')
                self.assertEqual(self.told(), [])
        self.begin(None, tool='Agent', given={'prompt': 'look\nMission: none', 'description': 'x'})
        self.begin(None, tool='Agent', given={'prompt': 'do it', 'description': 'x'}, agent_id='lost')
        self.assertEqual(self.told(), [])

    def test_in_count_it_is_only_written_down(self):
        self.mode('count')
        self.assertEqual(self.does('echo 2 > src/a.py'), '')
        self.assertEqual(len(self.found()), 1)
        self.assertEqual(self.told(), [])
        self.assertIn('src/a.py', str(self.found()))
        self.assertIn('1', root_gate.round_line(self.key, settings, time.time() - 60, cwd=self.repo))

    def test_it_keeps_no_secret(self):
        self.does('echo 2 > src/a.py', hidden='API_TOKEN=abcd1234 ./tools/unknown --password hunter22 -H "Authorization: Bearer zzz999"')
        kept = json.dumps(self.found()) + str(self.told())
        for one in ('abcd1234', 'hunter22', 'zzz999'):
            self.assertNotIn(one, kept)

    def test_it_breaks(self):
        event = self.begin('./tools/unknown')
        folder = os.path.join(self.sup, 'root-gate')
        for name in ('open/' + event['tool_use_id'], self.key + '.effects.jsonl', self.key + '.seen.json', self.key + '.told.json'):
            self.write(os.path.join(folder, name), '{broken\n')
        self.assertEqual(self.end(event), '')
        self.assertEqual(self.told(), [])
        self.assertEqual(self.end({'tool_use_id': '../../x', 'tool_name': 'Bash', 'session_id': 'cli-sup', 'tool_input': None}), '')

    def test_what_it_is_registered_for(self):
        """Decision of the coordinator: only the tools that the gate judges, and after the call the ones that write (before: every tool)."""
        hooks = registered()
        both = ('Bash', 'Write', 'Edit', 'Monitor', 'mcp__terminal__run_in_terminal')
        for event, names in (('PreToolUse', both + ('Agent', 'Workflow', AUTO_MERGE, NEW_TASK, RUN_TASK, CLOUD)), ('PostToolUse', both),
                             ('PostToolUseFailure', both)):
            ours = [matcher for matcher, _ in hooks[event]]
            for name in both + ('Agent', 'Workflow', AUTO_MERGE, NEW_TASK, RUN_TASK, CLOUD, 'Read', 'Grep', 'WebFetch', 'mcp__browse__execute',
                                'mcp__ccd_session_mgmt__list_sessions', 'AnyOther'):
                self.assertEqual(len([one for one in ours if re.search(one, name)]), int(name in names), (event, name))


class LookTest(EffectBase):
    """Once in each round: what reached the main branch and no mission explains. It accuses nobody."""

    def setUp(self):
        super().setUp()
        self.assertEqual(self.told(), [])                   # the first look only takes note of where everything is
        self.other = os.path.join(self.tmp, 'clone')
        self.run_it(f'git clone -q {self.origin} {self.other}')

    def work(self, name='y'):
        """A commit of the mission that the worktree holds."""
        self.write(os.path.join(self.tree, 'src', name), name * 3)
        self.git('add', '-A', cwd=self.tree)
        self.git('commit', '-qm', f'work {name}', cwd=self.tree)

    def test_by_routes_that_nobody_sees(self):
        for name, does in {'from another machine': f'cd {self.other} && git commit -q --allow-empty -m x && git push -q origin main',
                           'to its address': f'git pull -q origin main && git commit -q --allow-empty -m x && git push -q {self.origin} main',
                           'another branch put back': 'git pull -q origin main && git commit -q --allow-empty -m x && git push -q origin main && git reset -q --hard HEAD~1',
                           'only here': 'git pull -q origin main && git commit -q --allow-empty -m x'}.items():
            with self.subTest(name):
                self.run_it(does)
                refs = self.git('for-each-ref')
                line, = self.told()
                self.assertRegex(line, r'^MAIN moved without a mission: [0-9a-f]{12} x$')
                self.assertEqual(self.told(), [])
                self.assertEqual(self.git('for-each-ref'), refs)

    def test_the_round_and_the_report_show_it(self):
        """It no longer holds the end of the turn of the root, so these two places are where it is seen."""
        commit = 'git commit -q --allow-empty -m "{0}" && git push -q origin main'
        for after, name, does, shown, kept in (
                (61, 'her own call', self.does, 'hechas por ella: se movió la rama principal', 'ROOT executed main refs/remotes/origin/main'),
                (200, 'nobody knows who', self.run_it, 'que ninguna misión explica, el último {} «{}»', 'MAIN moved without a mission: {} {}')):
            with self.subTest(name):
                since = time.time()
                does(commit.format(name))
                sha = self.git('rev-parse', 'main').strip()[:12]
                line = root_gate.round_line(self.key, settings, since, now=time.time() + after, cwd=self.repo)
                self.assertIn(shown.format(sha, name), line)
                self.assertIn(kept.format(sha, name), self.effects.report_text(self.key, since))       # what `root-gate --report` prints

    def test_what_a_mission_explains(self):
        self.carried()
        joins = {'merge': 'git merge -q --no-ff -m join fix/y', 'squash': 'git merge -q --squash fix/y && git commit -qm "all in one"',
                 'cherry-pick': 'git commit -q --allow-empty -m mine && git cherry-pick fix/y'}
        for name, join in joins.items():
            with self.subTest(name):
                self.work(name)
                self.run_it(f'{join} && git push -q origin main')
                self.assertEqual([line for line in self.told() if not line.endswith(' mine')], [])
                self.git('reset', '-q', '--hard', 'main', cwd=self.tree)

    def test_a_version_on_top_of_the_work(self):
        """What a carrier commits in its own integration is said in the round, and wakes nobody."""
        self.carried()
        self.work()
        self.run_it('git merge -q --no-ff -m join fix/y && git commit -q --allow-empty -m version && git push -q origin main')
        self.assertEqual(self.told(), [])
        self.assertIn(' version (there too: the integration of a mission)', self.effects.report_text(self.key, 0))

    def test_a_look_that_fails_is_said(self):
        with mock.patch.object(self.effects, '_remote', side_effect=ValueError('broken')):
            self.assertEqual(self.told(), [])
        self.assertIn('No se ha podido mirar', self.effects.round_text(self.key, 0))
        self.assertIn('broken', self.errors())
        os.unlink(os.path.join(self.sup, 'hook-errors.log'))
        self.told()
        self.assertNotIn('No se ha podido mirar', self.effects.round_text(self.key, 0))

    def test_the_marks_of_calls_that_never_ended_do_not_pile_up(self):
        folder = os.path.join(self.sup, 'root-gate', 'open')
        for n in range(200):
            self.write(os.path.join(folder, f'toolu_old{n}'), '{}')
            os.utime(os.path.join(folder, f'toolu_old{n}'), (time.time() - 60,) * 2)
        event = self.begin('./tools/x')
        self.assertEqual(len(os.listdir(folder)), self.effects.MAX_OPEN)
        self.assertIn(event['tool_use_id'], os.listdir(folder))

    def test_a_rebase_by_the_server(self):
        self.carried()
        self.work()
        self.run_it(f'cd {self.other} && git fetch -q {self.repo} fix/y && git commit -q --allow-empty -m base && '
                    'GIT_COMMITTER_NAME=server git cherry-pick FETCH_HEAD && git push -q origin main')
        self.assertEqual([line.rsplit(' ', 1)[1] for line in self.told()], ['base'])

    def test_a_tag(self):
        self.run_it(f'git tag v1 && cd {self.other} && git commit -q --allow-empty -m aside && git tag -a v2 -m v2 && git push -q origin v2')
        lines = self.told()
        self.assertEqual([line.split(':')[0] for line in lines], ['MAIN tag v2 without a mission', 'MAIN tag v1 without a mission'])
        self.assertEqual(self.told(), [])
        self.carried()
        self.work()
        self.run_it('git merge -q --no-ff -m join fix/y && git tag v3 && git push -q origin main v3')
        self.assertEqual(self.told(), [])

    def test_the_remote_does_not_answer(self):
        self.run_it(f'cd {self.other} && git commit -q --allow-empty -m x && git push -q origin main')
        os.rename(self.origin, self.origin + '.off')
        self.assertEqual(self.told(), [])
        self.assertIn('remoto no ha contestado', root_gate.round_line(self.key, settings, 0, cwd=self.repo))
        os.rename(self.origin + '.off', self.origin)
        self.assertEqual(len(self.told()), 1)
        self.assertNotIn('remoto no ha contestado', root_gate.round_line(self.key, settings, 0, cwd=self.repo))

    def test_many_at_once(self):
        self.run_it('for n in 1 2 3 4 5 6 7 8; do git commit -q --allow-empty -m "c$n"; done')
        lines = self.told()
        self.assertEqual(len(lines), 6)
        self.assertIn('3 more', lines[-1])

    def test_only_once_in_each_round(self):
        self.run_it('git commit -q --allow-empty -m x')
        self.assertEqual(self.effects.news(self.key, {'checkout': self.repo}, every=600), [])
        self.assertEqual(len(self.effects.news(self.key, {'checkout': self.repo}, now=time.time() + 601, every=600)), 1)

    def test_what_was_there_before(self):
        os.unlink(os.path.join(self.sup, 'root-gate', self.key + '.seen.json'))
        self.run_it(f'cd {self.other} && GIT_COMMITTER_DATE="2020-01-01T00:00:00Z" git commit -q --allow-empty -m old && git push -q origin main')
        self.assertEqual((self.told(), self.told()), ([], []))


def registered():
    """{event: [(matcher, command)]} of this hook."""
    with open('global/settings/hooks.supervision.json') as fh:
        return {event: [(one.get('matcher'), hook['command']) for one in entries for hook in one['hooks'] if 'supervised-skills-gate' in hook['command']]
                for event, entries in json.load(fh).items()}


class OneLineTest(EffectBase):
    """A move of the main branch is one line: of the watcher, or of the round when somebody else was there, and never of both."""

    def test_one_line_for_each_move(self):
        def another():
            self.session('cli-b', 'local_b', self.tree, pid=os.getpid())

        for name, comes, joins in (('nobody else', lambda: None, 'true'), ('of a mission', self.carried, 'git merge -q --no-ff -m join fix/y'),
                                   ('another session alive', another, 'true')):
            with self.subTest(name):
                comes()
                self.run_it('date +%N > src/y && git add src/y && git commit -qm y', cwd=self.tree)
                since = time.time()
                self.told()
                before = mission_watch.findings(self.key)
                event = self.begin('./tools/unknown')
                self.run_it(f'{joins} && git commit -q --allow-empty -m x && git push -q origin main')
                self.end(event)
                printed = self.told() + [one for one in mission_watch.findings(self.key) if one not in before and one.kind == 'NOMISSION']
                there = self.effects.round_text(self.key, since).count('MAIN moved to ')
                self.assertEqual(len(printed) + there, 1, (printed, self.effects.round_text(self.key, since)))
                self.assertEqual(self.told(), [])


class ShellTest(EffectBase):
    """The command that is registered after a call: Python only starts for a call of the root that left its mark."""

    def setUp(self):
        super().setUp()
        self.ran = os.path.join(self.tmp, 'ran')
        home = os.path.join(self.tmp, 'shell-home')
        self.write(os.path.join(home, '.claude/hooks/supervised-skills-gate'),
                   f'import sys\nopen({self.ran!r}, "a").write(sys.stdin.read())\nprint("told")\n')
        self.env.update(HOME=home, SUPERVISOR_LOCK_HOME=self.sup)

    def shell(self, text):
        command = registered()['PostToolUse'][0][1]
        self.assertEqual(command, registered()['PostToolUseFailure'][0][1])
        done = subprocess.run(['sh', '-c', command], input=text, capture_output=True, text=True, env=self.env, timeout=20)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return done.stdout

    def test_who_starts_python(self):
        event = self.begin('./tools/unknown')
        text = json.dumps(dict(event, tool_response={'stdout': 'a\\nb \\t "q" $(x) %s' + 'z' * 200_000}), ensure_ascii=False)
        for other in (json.dumps(dict(event, tool_use_id='toolu_other')), '', 'not json', '*', json.dumps({'tool_use_id': '*'})):
            self.assertEqual(self.shell(other), '', other[:60])
        self.assertFalse(os.path.exists(self.ran))
        self.assertEqual(self.shell(text), 'told\n')
        with open(self.ran) as fh:
            self.assertEqual(json.loads(fh.read()), json.loads(text))

    def test_without_its_folder(self):
        self.assertEqual(self.shell('{"tool_use_id": "toolu_1"}'), '')


@unittest.skipUnless(os.environ.get('ROOT_EFFECTS_COST'), 'a measure: ROOT_EFFECTS_COST=<calls>')
class CostTest(EffectBase):
    def test_the_cost_in_a_repository_of_this_size(self):
        for n in range(1380):
            self.write(os.path.join(self.repo, f'lib/{n % 40}/f{n}.py'), f'{n}\n')
        self.commit('many')
        for n in range(37):
            self.worktree(f'w/{n}')
        library = os.path.join(self.tmp, 'library')
        shutil.copytree('global/scripts/lib', library)
        compileall.compile_dir(library, quiet=2)
        self.env['SUPERVISED_SKILLS_LIB'] = os.path.join(library, 'supervisor')
        self.env.pop('PYTHONDONTWRITEBYTECODE', None)
        shell = registered()['PostToolUse'][0][1].replace('~/.claude/hooks/supervised-skills-gate', GATE)
        self.env['SUPERVISOR_LOCK_HOME'], cost = self.sup, {}
        for _ in range(int(os.environ['ROOT_EFFECTS_COST'])):
            for what in ('before', 'other', 'after', 'python'):
                begin, clock = resource.getrusage(resource.RUSAGE_CHILDREN), time.perf_counter()
                if what == 'before':
                    kept = self.begin('./tools/unknown')
                elif what == 'python':
                    subprocess.run(['python3', '-c', 'pass'], env=self.env, check=True)
                else:           # as it is registered; `other`: a call of anybody else while one of the root is open
                    event = dict(kept, cwd=self.repo, hook_event_name='PostToolUse', tool_response={})
                    event = event if what == 'after' else dict(event, tool_use_id='toolu_none')
                    subprocess.run(['sh', '-c', shell], input=json.dumps(event), env=self.env, check=True, capture_output=True, text=True)
                done = resource.getrusage(resource.RUSAGE_CHILDREN)
                cost.setdefault(what, []).append(((done.ru_utime + done.ru_stime - begin.ru_utime - begin.ru_stime) * 1000,
                                                  (time.perf_counter() - clock) * 1000))
        for what, rows in cost.items():
            for name, one in zip(('processor', 'clock'), zip(*rows)):
                print(f'{what}, {name}, ms: median {statistics.median(one):.1f}, p95 {statistics.quantiles(one, n=20)[18]:.1f}', file=sys.stderr)


if __name__ == '__main__':
    unittest.main()
