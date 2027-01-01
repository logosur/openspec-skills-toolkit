"""The hook as a process, with the real event on its standard input: the root, its subagents and the sessions it opens (H2, H4,
H9, H11, H24, H38, H39, H42 and H44 of supervision-hierarchy, SR1, SR13 and SR24 of supervised-session-roles)."""
import compileall
import importlib.machinery
import importlib.util
import itertools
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

from scripts.toolkit.tests.pieces.test_carriers import CarrierBase, carriers, missions
from scripts.toolkit.tests.pieces.test_supervised_skills_gate import GATE
from scripts.toolkit.tests.pieces.test_work_gate import MARK, GateBase, work_steps

transcripts = importlib.import_module(carriers.__name__.replace('carriers', 'transcripts'))
OPENER = 'mcp__ccd_session__start_session'


class HookBase(GateBase, CarrierBase):
    """The project `demo`, its root in `deny`, and a feature mission without steps in a worktree of its own."""

    def setUp(self):
        super().setUp()
        self.mode('deny')
        self.src = os.path.join(self.repo, 'src/a.py')
        self.mine = os.path.join(self.tree, 'src/a.py')

    def mode(self, name):
        self.write(os.path.join(self.repo, '.claude/toolkit-override/supervision.json'), {'root_executes': name})

    def log(self):
        return [json.loads(line) for line in work_steps.read(os.path.join(self.sup, 'root-gate', f'{self.key}.jsonl')).splitlines()]

    def agent(self, text, call='toolu_1', session='cli-sup', **extra):
        """The root launches a subagent."""
        return self.reason(self.tool('Agent', session=session, tool_use_id=call, tool_input={'prompt': text, 'description': 'x'}, **extra))

    def opens(self, text, call='toolu_s', session='cli-sup', **given):
        return self.reason(self.tool(OPENER, session=session, tool_use_id=call, tool_input=dict({'prompt': text, 'title': 'x'}, **given)))

    def child(self, name='c', parent='local_sup', **app):
        self.session(f'cli-{name}', f'local_{name}', self.repo, app={'spawnedFrom': {'sessionId': parent}, **app})
        self.has_skills(f'cli-{name}')
        return f'cli-{name}'


class RootTest(HookBase):
    def test_the_root_changes_nothing(self):
        for command in ('git merge x', 'git push origin main', 'make deploy', 'supervisor-lock integrate -- make merge'):
            self.assertIn('mission open', self.shell(command, session='cli-sup'), command)
        self.assertIn('mission open', self.file(self.src, session='cli-sup'))
        for command in ('git log --oneline', 'git fetch', 'supervisor-lock sessions', 'cloud-tests status', 'grep "git push origin main" x'):
            self.assertEqual(self.shell(command, session='cli-sup'), '', command)

    def test_by_default_it_is_counted(self):
        os.unlink(os.path.join(self.repo, '.claude/toolkit-override/supervision.json'))
        self.assertEqual(self.shell('git merge x', session='cli-sup'), '')
        self.assertEqual([one['action'] for one in self.log()], ['would-deny'])

    def test_who_is_outside(self):
        self.session('cli-out', 'local_out', self.elsewhere)
        self.assertEqual(self.file(os.path.join(self.elsewhere, 'a.py'), session='cli-out', cwd=self.elsewhere), '')
        self.assertEqual(self.shell('git merge x', session='cli-out', cwd=self.elsewhere), '')
        self.role('support', '--why', 'small')
        self.assertEqual(self.file(self.src), '')
        self.assertEqual(self.shell('git merge x'), '')

    def test_a_feature_session_does_not_take_the_lock(self):
        self.role('feature')
        said = self.shell('supervisor-lock acquire --session local_a')
        self.assertIn('cerrojo', said)
        self.assertIn('integrate', said)


class SubagentTest(HookBase):
    def test_without_a_mission(self):
        """Decision of the coordinator: one launched without a mission works and is counted (before: it was stopped like the root)."""
        self.assertIn('Mission: none', self.agent('do it'))
        self.assertEqual(self.agent('look\nMission: none', 'toolu_2'), '')
        self.subagent('free', 'toolu_2')
        self.assertEqual(self.file(self.src, session='cli-sup', agent_id='free'), '')
        self.assertEqual(self.log()[-1]['cls'], 'unknown')
        self.assertEqual(self.shell('git log', session='cli-sup', agent_id='free'), '')

    def test_it_takes_its_mission_to_the_end(self):
        rec = self.mission()
        self.assertEqual(self.agent(f'do it\nMission: {rec["id"]}'), '')
        self.subagent('a1')
        for command in ('echo 1 > src/a.py', 'git push origin main', 'make deploy', 'supervisor-lock integrate -- make merge'):
            self.assertEqual(self.shell(command, session='cli-sup', agent_id='a1', cwd=self.tree), '', command)
        self.assertEqual(self.get(rec)['carrier']['id'], 'toolu_1')
        self.assertIn(self.tree, self.file(self.src, session='cli-sup', agent_id='a1'))
        self.assertIn(self.tree, self.shell('supervisor-lock integrate -- make merge', session='cli-sup', agent_id='a1'))
        self.assertIn('mission done', self.shell(f'supervisor-lock mission close {rec["id"]}', session='cli-sup', agent_id='a1'))
        self.assertTrue(self.shell('supervisor-lock integrate -- make merge', session='cli-sup', cwd=self.tree))

    def test_a_feature_without_its_steps(self):
        """Decision of the coordinator: in `count` it is only written down (before: refused in both modes)."""
        tree = self.worktree('feature/x')
        rec = self.mission(kind='feature', worktree=False, slug='mine')
        missions.update(self.key, rec['id'], lambda one: one.update(worktree=tree, branch='feature/x', repo=self.repo))
        self.agent(f'Mission: {rec["id"]}')
        self.subagent('a1')
        path = os.path.join(tree, 'src/a.py')
        self.mode('count')
        self.assertEqual(self.file(path, session='cli-sup', agent_id='a1'), '')
        self.assertEqual(self.log()[-1]['cls'], 'steps')
        self.mode('deny')
        self.assertIn('OpenSpec', self.file(path, session='cli-sup', agent_id='a1'))
        self.prepare(tree, 'mine', gaps=False, ready=False)
        self.assertIn('repasa-spec', self.file(path, session='cli-sup', agent_id='a1'))
        self.assertEqual(self.file(os.path.join(tree, 'openspec/changes/mine/GAPS.md'), session='cli-sup', agent_id='a1'), '')
        self.prepare(tree, 'mine')
        self.assertEqual(self.file(path, session='cli-sup', agent_id='a1'), '')

    def test_its_metadata_cannot_be_read(self):
        """Decision of the coordinator: whoever it is, it is not the root: it passes and is counted (before: it did not integrate)."""
        self.subagent('renamed', call=None, launchId='toolu_1')
        for name in ('renamed', 'missing'):
            self.assertEqual(self.file(self.src, session='cli-sup', agent_id=name), '')
            self.assertEqual(self.shell('supervisor-lock integrate -- make merge', session='cli-sup', agent_id=name), '')
        self.assertEqual([(one['cls'], one['action']) for one in self.log()], [('unknown', 'count')] * 4)

    def test_a_launch_that_another_control_refused(self):
        rec = self.mission()
        text = f'Mission: {rec["id"]}'
        self.assertEqual(self.agent(text), '')
        self.assertIn('toolu_1', self.agent(text, 'toolu_2'))
        past = time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(time.time() - 61))
        missions.update(self.key, rec['id'], lambda one: one['pending'].update(at=past))
        self.assertEqual(self.agent(text, 'toolu_2'), '')
        self.assertEqual(self.get(rec)['pending']['id'], 'toolu_2')

    def test_a_carrier_silent_for_two_days(self):
        rec = self.carried()
        self.subagent('a1')
        self.assertIn('ya la lleva', self.agent(f'Mission: {rec["id"]}', 'toolu_2'))
        self.subagent('a1', ago_s=2 * 86400)
        self.assertEqual(self.agent(f'Mission: {rec["id"]}', 'toolu_2'), '')

    def test_the_one_of_a_work_session_is_as_before(self):
        self.assertIn('Termina', self.file(self.src, agent_id='s'))
        self.assertEqual(self.agent('do it', session='cli-a'), '')


class SessionTest(HookBase):
    """H4: a session that the root opens has a mission."""

    def test_opened_without_one(self):
        said = self.opens(f'{MARK} apoyo: small')
        self.assertIn('mission open', said)
        self.assertIn('Mission: <id>', said)
        self.assertIn('no existe', self.opens(f'{MARK} apoyo: small\nMission: m-none-1'))
        self.assertIn(MARK, self.opens('do it'))
        self.assertEqual(self.opens(f'{MARK} apoyo: small', session='cli-a'), '')

    def test_opened_with_one(self):
        rec = self.mission()
        text = f'Do it.\n{MARK} apoyo: small\nMission: {rec["id"]}'
        self.assertEqual(self.opens(text), '')
        self.assertTrue(self.opens(text, 'toolu_t'))                        # one launch at a time
        cli = self.child()
        self.assertEqual(self.say(text, session=cli), '')
        self.assertEqual(self.get(rec)['carrier'], {'kind': 'session', 'id': 'local_c', 'host': None})
        self.assertEqual((self.record('local_c')['mission'], self.record('local_c')['role']), (rec['id'], 'support'))
        self.assertEqual(self.file(self.mine, session=cli), '')
        self.assertEqual(self.shell('supervisor-lock integrate -- make merge', session=cli, cwd=self.tree), '')
        self.assertIn(self.tree, self.file(self.src, session=cli))
        self.assertEqual(self.say(text, session=cli), '')
        self.assertIn('ya la lleva la sesión local_c', self.agent(f'Mission: {rec["id"]}', 'toolu_2'))

    def test_given_later_and_by_whom(self):
        rec = self.mission()
        self.child('d', parent=None)
        for sender, got in (('local_d', None), ('local_sup', 'local_a')):
            self.sent(f'Take it.\nMission: {rec["id"]}', sender=sender)
            self.assertEqual((self.get(rec)['carrier'] or {}).get('id'), got)
        other = self.mission(slug='b')
        self.assertIn(rec['id'], self.sent(f'Mission: {other["id"]}'))      # it has one already
        self.assertIsNone(self.get(other)['carrier'])
        below = self.mission(owner=rec['id'], slug='c')
        self.sent(f'Mission: {below["id"]}', sender='local_a', session='cli-d')
        self.assertEqual(self.get(below)['carrier']['id'], 'local_d')

    def test_one_that_cannot_be_taken(self):
        self.child()
        text = f'{MARK} apoyo: small\nMission: '
        self.assertIn('no existe', self.say(text + 'm-nothing', session='cli-c'))
        self.assertIn('no está abierta', self.say(text + self.mission(state='closed')['id'], session='cli-c'))
        rec = self.carried()
        self.subagent('a1')
        self.assertIn('ya tiene quien', self.say(text + rec['id'], session='cli-c'))
        self.subagent('a1', ago_s=2 * 86400)
        self.assertEqual(self.say(text + rec['id'], session='cli-c'), '')
        self.assertEqual(self.get(rec)['carrier']['id'], 'local_c')
        self.assertEqual([one['id'] for one in self.get(rec)['past_carriers']], ['toolu_1'])


class BrokenTest(HookBase):
    """H24: whatever fails, the call goes ahead."""

    def tearDown(self):
        path = os.path.join(self.sup, 'hook-errors.log')
        if os.path.exists(path):
            os.unlink(path)
        super().tearDown()

    def test_input_that_makes_no_sense(self):
        for text in ('', '{', '[]', '3', 'null', '{"hook_event_name": "PreToolUse"}',
                     json.dumps(self.event(tool_name='Bash', tool_input={'command': 7})), json.dumps(self.event(tool_name='Bash', tool_input=[])),
                     json.dumps(self.event(tool_name=7, tool_input={})), json.dumps(self.event(tool_name='Write', tool_input={'file_path': '\0'})),
                     json.dumps(dict(self.event(tool_name='Bash', tool_input={'command': 'git merge x'}), session_id=['x'])),
                     json.dumps(dict(self.event(tool_name='Bash', tool_input={'command': "echo 'x"}), cwd=7))):
            with self.subTest(text=text):
                self.assertIsNone(self.run_hook([GATE], text))

    def test_it_breaks(self):
        store = os.path.join(self.sup, 'missions')
        self.write(store, 'not a folder')
        self.assertEqual(self.agent('Mission: m-x-1'), '')
        os.unlink(store)
        path = os.path.join(self.sup, 'root-gate', f'{self.key}.jsonl')
        if os.path.exists(path):
            os.unlink(path)
        os.makedirs(path)
        self.assertTrue(self.shell('git merge x', session='cli-sup'))           # the log is not what denies

    def test_it_hangs(self):
        """A git that never answers costs its limit and no more."""
        self.write(os.path.join(self.tmp, 'slow/git'), '#!/bin/sh\nexec sleep 30\n')
        os.chmod(os.path.join(self.tmp, 'slow/git'), 0o755)
        begin = time.monotonic()
        self.tool(session='cli-sup', tool_input={'command': 'git push origin x; git pull; git up'},
                  env={'PATH': os.path.join(self.tmp, 'slow') + ':' + os.environ['PATH']})
        self.assertLess(time.monotonic() - begin, 25)


class ReadsTest(unittest.TestCase):
    """What leaves before the gate is loaded changes nothing; the gate judges the rest."""

    READS = ('git status', 'git status --short 2>&1', 'git -C /x log --oneline -3 | head -3', 'cd /x && git diff main...HEAD -- src; ls',
             "grep -n 'git push; rm' a.py | wc -l", 'grep "a > b" x 2>/dev/null', 'echo 1; ls src', 'git --no-pager show HEAD:a.py', 'pwd')
    JUDGED = ('git push', 'git status; git push', 'git status && make deploy', 'git status | sh', 'git status\ngit push', 'git status & git push',
              'git log --output=a', 'git log --outpu=a', "git log '--output=a'", 'git diff --ext-diff', 'git -c alias.x=y status',
              'ls > a', 'echo x >> a', 'echo x 2> a', 'echo $(git push)', 'echo `git push`', 'echo "$(git push)"', 'cat <(git push)',
              'cat <<E', 'ls; (git push)', 'X=1 ls', 'env ls', 'ls x\\', 'grep -n x "a\\" ; git push "', './ls', 'lsx', 'tee a', 'sed -i s/a/b/ x',
              "git log 'x' ; git push", 'git branch -D x', 'git fetch', 'ls |& sh', 'cd x || git push', '', 'x' * 3000)

    def setUp(self):
        spec = importlib.util.spec_from_loader('ssg', importlib.machinery.SourceFileLoader('ssg', GATE))
        self.hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.hook)

    def reads(self, command, tool='Bash'):
        return self.hook.only_reads({'tool_name': tool, 'tool_input': {'command': command}})

    def test_which_commands(self):
        self.assertEqual([one for one in self.READS if not self.reads(one)], [])
        self.assertEqual([one for one in self.JUDGED if self.reads(one)], [])

    def test_which_tools(self):
        self.assertTrue(self.reads('', 'Read') and self.reads('', 'Grep'))
        for tool in ('Write', 'Edit', 'MultiEdit', 'NotebookEdit', 'Agent', 'Task', 'Monitor', OPENER, 'mcp__terminal__run_in_terminal', None):
            self.assertFalse(self.reads('git status', tool), tool)
        for given in (None, [], {}, {'command': None}, {'command': ['ls']}):
            self.assertFalse(self.hook.only_reads({'tool_name': 'Bash', 'tool_input': given}))

    def test_it_takes_no_time_on_a_bad_text(self):
        begin = time.process_time()
        for text in ('ls ' + 'a ' * 900 + '>', 'ls | ' * 390 + '$', "grep '" * 299, 'git log ' + '-' * 1900 + '$'):
            self.assertFalse(self.reads(text))
        self.assertLess(time.process_time() - begin, 0.5)


class LoadTest(HookBase):
    """The modules a call loads are most of its time: the ones that bring twenty more stay out of every common call."""

    HEAVY = ('census', 'lock', 'transcripts', 'closing')

    def loaded(self, tool, given, **extra):
        event = {'hook_event_name': 'PreToolUse', 'session_id': 'cli-sup', 'cwd': self.repo, 'tool_name': tool, 'tool_input': given, **extra}
        said = subprocess.run([sys.executable, '-X', 'importtime', GATE], input=json.dumps(event), env=self.env, capture_output=True,
                              text=True, timeout=60, check=True)
        return set(re.findall(r'_supervised_skills_gate\.(\w+)$', said.stderr, re.M))

    def test_what_a_call_loads(self):
        self.agent(f'Mission: {self.mission()["id"]}')
        self.subagent('a1')
        self.shell('make x', session='cli-sup')                 # the first call of a session looks for who it is
        self.assertNotIn('carriers', self.loaded('Bash', {'command': 'git status'}) | self.loaded('Read', {'file_path': self.src}))
        for tool, given in (('Bash', {'command': 'make x'}), ('Bash', {'command': 'git push origin main'}), ('Edit', {'file_path': self.src}),
                            ('Agent', {'prompt': 'Mission: none'})):
            for extra in ({}, {'agent_id': 'a1'}):
                names = self.loaded(tool, given, **extra)
                self.assertIn('carriers', names)            # what root_gate.py loads first
                self.assertEqual(names & set(self.HEAVY), set(), (tool, given, extra))

    def test_the_folder_of_the_transcripts_is_that_of_their_module(self):
        for more in ({}, {'SUPERVISOR_PROJECTS_DIR': '~/x'}, {'SUPERVISOR_PROJECTS_DIR': ''}):
            with mock.patch.dict(os.environ, {'HOME': self.tmp, **more}, clear=True):
                self.assertEqual(carriers.projects_dir(), transcripts.projects_dir())


class CostTest(HookBase):
    def libraries(self):
        """Two compiled copies of scripts/lib, as on an installed machine: without the gate of the root, and with it."""
        found = {}
        for name in ('before', 'after'):
            lib = os.path.join(self.tmp, f'lib-{name}')
            shutil.copytree(os.path.join(os.path.dirname(GATE), '../scripts/lib'), lib, ignore=shutil.ignore_patterns('__pycache__'))
            if name == 'before':
                self.write(os.path.join(lib, 'supervisor/root_gate.py'), "def gate(payload):\n    return ''\n")
            compileall.compile_dir(lib, quiet=2)
            found[name] = os.path.join(lib, 'supervisor')
        return found

    def test_the_time_of_a_call(self):
        """Not a limit of the test machine: the figure goes to VERIFY.md (ROOT_GATE_COST=200)."""
        runs = int(os.environ.get('ROOT_GATE_COST') or 2)
        self.role('support', '--why', 'small')
        self.write(os.path.join(self.repo, 'bin/all.sh'), '#!/bin/bash\n' + 'for x in 1 2; do echo "$x" | sed s/1/2/; done\n' * 40)
        reads = [('Bash', {'command': one}) for one in ('git log --oneline | head -3', 'echo 1; ls src', 'git status',
                                             f'cd {self.tree} && git status --short && git diff')] + [('Read', {'file_path': self.src}), ('Grep', {'pattern': 'x'})]
        judged = ('bash bin/all.sh', "python3 - <<'E'\n" + 'print("x")\n' * 80 + 'E', 'make -n all; supervisor-lock sessions | tail -5',
                    'for f in src/*.py; do grep -n "git push origin main" "$f"; done', 'pytest tests/test_a.py 2>&1 | tail -20')
        kinds = {'reads': reads, 'judged': [('Bash', {'command': one}) for one in judged] + [
            ('Edit', {'file_path': os.path.join(self.repo, 'openspec/changes/x/tasks.md')}), ('Agent', {'prompt': 'Mission: none'})]}
        libs = self.libraries()
        self.agent(f'Mission: {self.mission()["id"]}')
        self.subagent('a1')
        callers = {'root': ('cli-sup', {}), 'carrier': ('cli-sup', {'agent_id': 'a1'}), 'session': ('cli-a', {})}
        for (who, (session, more_of)), (kind, calls) in itertools.product(callers.items(), kinds.items()):
            raw, least = {name: [] for name in libs}, {name: [] for name in libs}
            for n in range(runs):
                (tool, given), once = calls[n % len(calls)], {name: [] for name in libs}
                for name in list(libs) * (5 if runs > 3 else 1):    # in turns, so the load of the machine is the same for both
                    self.env['SUPERVISED_SKILLS_LIB'] = libs[name]
                    begin = resource.getrusage(resource.RUSAGE_CHILDREN)
                    self.tool(tool, session=session, tool_input=given, **more_of)
                    once[name].append((resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime - begin.ru_utime) * 1000)
                for name, found in once.items():
                    raw[name] += found
                    least[name].append(min(found))                  # what the call costs when nothing else disturbs it
            for what, times in (('all', raw), ('least of 5', least)) if runs > 3 else ():
                more = [b - a for a, b in zip(*times.values())]
                print(f'{who}, {kind}, {what}, {len(more)}, ms of user processor: ' + '; '.join(
                    f'{name} median {statistics.median(one):.1f}, p95 {statistics.quantiles(one, n=20)[18]:.1f}'
                    for name, one in (*times.items(), ('difference', more))), file=sys.stderr)


if __name__ == '__main__':
    unittest.main()
