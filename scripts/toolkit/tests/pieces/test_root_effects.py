"""The routes that the gate of the root did not stop, and what is found afterwards by its effect (H2, H39, H53 of
supervision-hierarchy). The calls of the second part really run, in the synthetic project, between the two events of the hook."""
import compileall
import datetime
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

from scripts.toolkit.tests.pieces.test_carriers import carriers, missions
from scripts.toolkit.tests.pieces.test_hierarchy_hook import HookBase
from scripts.toolkit.tests.pieces.test_root_gate import COUNT, DENY, GateBase, root_gate, settings
from scripts.toolkit.tests.pieces.test_supervised_skills_gate import GATE

AUTO_MERGE, NEW_TASK, RUN_TASK = ('mcp__ccd_pr__set_auto_merge', 'mcp__scheduled-tasks__create_scheduled_task',
                                  'mcp__scheduled-tasks__run_scheduled_task')
CLICK, CLOUD = 'mcp__browse__execute', 'mcp__ccd_session__move_to_cloud'


class BeforeTest(GateBase):
    """What is denied before it happens."""

    def given(self, tool, caller=None, **given):
        out = root_gate.gate(self.event(tool_name=tool, tool_input=given, **(caller or {})))
        return out and json.loads(out)['hookSpecificOutput']['permissionDecisionReason']

    def test_somebody_unknown_does_not_publish(self):
        for command in ('git push origin main', 'git merge x', 'gh pr merge 7', 'gh workflow run x.yml', 'gh release create v2',
                        'make deploy', './install.sh install', 'git reset --hard HEAD~1', 'supervisor-lock integrate -- make merge'):
            said = self.gate(command, agent_id='lost')
            self.assertIn('Mission: <id>', said, command)
            self.assertIn('no se sabe quién', said, command)
        for command in ('echo x > src/a.py', 'git commit -am x', 'git push origin fix/y', 'pytest', 'git pull --ff-only'):
            self.assertEqual(self.gate(command, agent_id='lost'), '', command)
        self.assertEqual(self.gate(path=os.path.join(self.repo, 'src/a.py'), agent_id='lost'), '')
        self.assertEqual({one[0] for one in self.log()}, {DENY, COUNT})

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
        self.assertIn('no se sabe quién', self.given(AUTO_MERGE, {'agent_id': 'lost'}, enabled=True, url='u'))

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
        lines = self.told()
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

    def test_in_a_worktree_it_does_not_name(self):
        self.does('true')
        self.does(f'echo 5 > {self.tree}/src/a.py')
        self.assertTrue([line for line in self.told() if 'src/a.py' in line], self.found())

    def test_what_is_no_finding(self):
        for does in ('true', 'echo x > build-log && rm build-log', 'mkdir -p build && echo x > build/a', 'echo 1 > ../note'):
            self.assertEqual(self.does(does), '', does)
        self.git('commit', '-q', '--allow-empty', '-m', 'between two calls')
        self.assertEqual(self.does('true'), '')
        self.assertEqual((self.found(), self.told()), ([], []))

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
        self.assertIn('src/a.py', self.does('echo 2 > src/a.py', name='PostToolUseFailure'))
        self.begin('./tools/unknown')
        self.run_it('echo 3 > src/a.py')
        self.assertIn('src/a.py', self.does('true', hidden='./tools/other'))

    def test_what_it_left_in_the_background(self):
        event = self.begin('./tools/slow', given={'run_in_background': True})
        self.assertEqual(self.end(event, backgroundTaskId='b1'), '')
        self.run_it('git commit -q --allow-empty -m x && git push -q origin main')
        self.assertTrue([line for line in self.told() if './tools/slow' in line])

    def test_its_watcher_is_no_suspect(self):
        event = self.begin('~/.claude/scripts/supervisor-lock watch --timeout 60', given={'run_in_background': True})
        self.end(event, backgroundTaskId='b1')
        self.run_it('git commit -q --allow-empty -m x && git push -q origin main && echo 2 > src/a.py')
        self.assertEqual((self.told(), self.found()), ([], []))

    def test_a_carrier_that_works_at_the_same_time(self):
        """Its integration during a call of the root is not the root's; it is kept apart and said in the round."""
        rec = self.carried()
        self.subagent('a1')
        event = self.begin('./tools/long')
        mine = self.begin('supervisor-lock integrate -- make merge', agent_id='a1', cwd=self.tree)
        self.run_it('git commit -q --allow-empty -m x && git push -q origin main')
        self.assertEqual(self.end(dict(mine, cwd=self.tree)), '')
        self.assertEqual(self.end(event), '')
        self.assertEqual(self.told(), [])
        self.assertEqual({one['shared'] for one in self.found()}, {True})
        self.assertIn('2', root_gate.round_line(self.key, settings, time.time() - 60, cwd=self.repo))
        self.assertEqual(self.get(rec)['state'], 'open')

    def test_a_carrier_is_not_watched(self):
        self.carried()
        self.subagent('a1')
        event = self.begin('./tools/build', agent_id='a1', cwd=self.tree)
        self.run_it('echo 2 > src/a.py && git commit -qam x', cwd=self.tree)
        self.assertEqual(self.end(dict(event, cwd=self.tree)), '')
        self.does('true')
        self.assertEqual((self.found(), self.told()), ([], []))

    def test_somebody_unknown(self):
        said = self.does('echo 2 > src/a.py', agent_id='lost')
        self.assertIn('src/a.py', said)
        self.assertEqual(self.found()[0]['who'], 'unknown')
        self.assertTrue(self.told())

    def test_what_a_subagent_does_is_not_of_the_launch(self):
        self.carried(by='toolu_e1')
        event = self.begin(None, tool='Agent', given={'prompt': 'x\nMission: none', 'description': 'x'})
        self.run_it('git commit -q --allow-empty -m x && echo 2 > src/a.py')
        self.assertEqual(self.end(event), '')
        self.assertEqual(self.found(), [])

    def test_a_click_that_merged(self):
        """The merge happens in the other side; the next fetch brings a commit that GitHub made during that call."""
        other = os.path.join(self.tmp, 'clone')
        self.run_it(f'git clone -q {self.origin} {other}')
        event = self.begin(None, tool=CLICK, given={'code': 'x'})
        self.run_it(f'cd {other} && GIT_COMMITTER_EMAIL=noreply{self.effects.SERVER} git commit -q --allow-empty -m m && git push -q origin main')
        self.assertEqual(self.end(event), '')
        time.sleep(3.1)
        self.does('git fetch -q', hidden='git fetch -q origin')
        self.assertTrue([line for line in self.told() if CLICK in line], self.found())

    def test_somebody_was_born_without_a_mission(self):
        runs = os.path.join(self.env['FALLBACK_MODE_HOME'], 'runs')
        event = self.begin('./tools/unknown')
        for name, text in (('r1', 'do it'), ('r2', 'do it\nMission: none\n')):
            self.write(os.path.join(runs, name, 'run.json'), {'id': name, 'cwd': self.tree, 'created_at': time.time()})
            self.write(os.path.join(runs, name, 'brief.md'), text)
        folder = os.path.join(self.env['SUPERVISOR_PROJECTS_DIR'], self.repo.replace('/', '-').replace('_', '-').replace('.', '-'))
        stamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
        for name, entry, text in (('born', 'sdk-cli', 'do it'), ('app', 'claude-desktop', 'do it'), ('said', 'sdk-cli', 'x\nMission: none')):
            self.write(os.path.join(folder, name + '.jsonl'), json.dumps({
                'type': 'user', 'timestamp': stamp, 'entrypoint': entry, 'message': {'role': 'user', 'content': text}}) + '\n')
        said = self.end(event)
        self.assertIn('r1', said)
        self.assertEqual({(one['what'], one['ref']) for one in self.found()}, {('born', 'run r1'), ('born', 'session born')})

    def test_a_tool_that_starts_a_session_without_saying_it(self):
        for tool in (CLOUD, RUN_TASK):
            self.assertIn('misión', self.end(self.begin(None, tool=tool, given={'taskId': 'x', 'summary': 'x'})))
        self.assertEqual([one['what'] for one in self.found()], ['born', 'born'])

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
        for name in os.listdir(folder):
            if 'calls' in name:
                self.write(os.path.join(folder, name), '{broken\n')
        self.assertEqual(self.end(event), '')
        self.assertEqual(self.end({'tool_use_id': '../../x', 'tool_name': 'Bash', 'session_id': 'cli-sup', 'tool_input': None}), '')

    def test_it_is_registered_for_every_tool_that_can_do_something(self):
        with open('global/settings/hooks.supervision.json') as fh:
            hooks = json.load(fh)
        for event in ('PreToolUse', 'PostToolUse', 'PostToolUseFailure'):
            ours = [one['matcher'] for one in hooks[event] for hook in one['hooks'] if 'supervised-skills-gate' in hook['command']]
            for name in ('Bash', 'Write', 'Workflow', AUTO_MERGE, NEW_TASK, RUN_TASK, CLICK, CLOUD, 'mcp__claude-in-chrome__computer', 'AnyOther'):
                self.assertEqual(len([one for one in ours if re.search(one, name)]), 1, (event, name))
            for name in ('Read', 'Grep', 'Glob', 'ToolSearch', 'WebFetch'):
                self.assertFalse([one for one in ours if re.search(one, name)], (event, name))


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
        cost = {}
        for _ in range(int(os.environ['ROOT_EFFECTS_COST'])):
            for what in ('before', 'after', 'nothing', 'python'):
                begin, clock = resource.getrusage(resource.RUSAGE_CHILDREN), time.perf_counter()
                if what == 'before':
                    kept = self.begin('./tools/unknown')
                elif what == 'python':
                    subprocess.run(['python3', '-c', 'pass'], env=self.env, check=True)
                else:
                    self.end(kept if what == 'after' else dict(kept, tool_use_id='toolu_none'))
                done = resource.getrusage(resource.RUSAGE_CHILDREN)
                cost.setdefault(what, []).append(((done.ru_utime + done.ru_stime - begin.ru_utime - begin.ru_stime) * 1000,
                                                  (time.perf_counter() - clock) * 1000))
        for what, rows in cost.items():
            for name, one in zip(('processor', 'clock'), zip(*rows)):
                print(f'{what}, {name}, ms: median {statistics.median(one):.1f}, p95 {statistics.quantiles(one, n=20)[18]:.1f}', file=sys.stderr)


if __name__ == '__main__':
    unittest.main()
