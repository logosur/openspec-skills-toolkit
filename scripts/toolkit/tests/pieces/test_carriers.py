"""Who makes a call and whether the carrier of a mission is at work (H11, H39 of supervision-hierarchy)."""
import importlib
import json
import os
import shlex
import subprocess
import time
from unittest import mock

from scripts.toolkit.tests.pieces._tied import tied_popen
from scripts.toolkit.tests.pieces.test_work_role import RoleBase, library

library()
carriers, missions, census, work_role, lock_mod = (importlib.import_module(f'{library().__name__}.{name}') for name in
                                                   ('carriers', 'missions', 'census', 'work_role', 'lock'))


def _arguments(pid):
    with open(f'/proc/{pid}/cmdline', 'rb') as fh:
        return fh.read()


class CarrierBase(RoleBase):
    """The project `demo` with its root `cli-sup`, a work session `cli-a`, and the store of its missions."""

    def setUp(self):
        super().setUp()
        with open(self.lock_file) as fh:
            self.key = json.load(fh)['key']
        self.alive('cli-sup', 'local_sup')
        old = mock.patch.object(carriers, '_started', return_value=1)       # the session began long before its subagents
        old.start()
        self.addCleanup(old.stop)

    def alive(self, cli, local):
        """Its process is this one."""
        self.session(cli, local, self.repo, pid=os.getpid(), procStart=census.proc_start(os.getpid()))

    def mission(self, state='open', kind='support', owner='root', worktree=True, **fields):
        rec = missions.open_(self.key, goal='g', source={'kind': 'order', 'ref': 'r'}, kind=kind, owner=owner,
                             finish=[] if kind == 'answer' else ['integration'])
        given = dict({'worktree': self.tree, 'branch': 'fix/y', 'repo': self.repo} if worktree else {}, **fields)
        rec = missions.update(self.key, rec['id'], lambda one: one.update(given))
        return missions.update(self.key, rec['id'], lambda one: one.update(state=state)) if state != 'open' else rec

    def get(self, rec):
        return missions.get(self.key, rec['id'])

    def carried(self, kind='subagent', by='toolu_1', host='cli-sup', **fields):
        rec = self.mission(**fields)
        return missions.update(self.key, rec['id'], lambda one: missions.set_carrier(one, kind, by, host=host))

    def subagent(self, name, call='toolu_1', parent=None, host='cli-sup', ago_s=5, ended=False, text=True, **meta):
        """A subagent on disk: its metadata and, with `text`, a transcript written `ago_s` seconds ago."""
        folder = os.path.join(self.env['SUPERVISOR_PROJECTS_DIR'], 'demo', host, 'subagents')
        given = {'toolUseId': call, 'spawnDepth': 2 if parent else 1, 'agentType': 'general-purpose'}
        given.update({'parentAgentId': parent} if parent else {}, **meta)
        path = os.path.join(folder, f'agent-{name}.meta.json')
        self.write(path, {k: v for k, v in given.items() if v is not None})
        at = time.time() - ago_s
        if text:
            stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(at))
            part = {'type': 'text', 'text': 'done'} if ended else {'type': 'tool_use', 'id': 't', 'name': 'Bash', 'input': {}}
            self.write(path.replace('.meta.json', '.jsonl'), json.dumps(
                {'type': 'assistant', 'timestamp': stamp, 'message': {'role': 'assistant', 'content': [part]}}) + '\n')
            os.utime(path.replace('.meta.json', '.jsonl'), (at, at))
        os.utime(path, (at, at))
        return path

    def event(self, session='cli-sup', **extra):
        return dict({'session_id': session, 'cwd': self.repo, 'hook_event_name': 'PreToolUse'}, **extra)

    def who(self, session='cli-sup', **extra):
        return carriers.who(self.event(session, **extra), self.key)

    def launch(self, text, session='cli-sup', call='toolu_new', **extra):
        return carriers.launch(self.event(session, tool_name='Agent', tool_use_id=call, tool_input={'prompt': text}, **extra),
                               self.key)


class ProcessTest(RoleBase):
    def test_when_a_process_began(self):
        self.assertAlmostEqual(carriers._started(os.getpid()), os.stat(f'/proc/{os.getpid()}').st_ctime, delta=5)
        self.assertEqual(carriers._started(2 ** 30), 0)


class WhoTest(CarrierBase):
    def test_the_key_of_a_repository_is_that_of_the_lock_module(self):
        for lock in ({}, {'key': 'a'}, {'key': 'a--web', 'subproject': 'web'}, {'key': 'a', 'subproject': 'web'},
                     {'key': 'a--web', 'subproject': ''}, {'key': 'a--main', 'subproject': 'main'}, {'key': None, 'subproject': 'web'}):
            self.assertEqual(work_role.repository_key(lock), lock_mod.base_key_of(lock), lock)

    def test_a_session(self):
        self.assertEqual(self.who(), carriers.ROOT)
        self.assertEqual(self.who('cli-a'), carriers.OTHER)
        for by in ('local_a', 'cli-a'):
            rec = self.carried('session', by, host=None)
            self.assertEqual(self.who('cli-a')['id'], rec['id'])
            missions.update(self.key, rec['id'], missions.drop_carrier)

    def test_a_subagent_and_the_chain_of_its_parents(self):
        rec = self.carried()
        self.subagent('a1')
        self.subagent('a2', 'toolu_2', parent='a1')
        self.subagent('a3', 'toolu_3', parent='a2')
        for one in ('a1', 'a2', 'a3'):
            self.assertEqual(self.who(agent_id=one)['id'], rec['id'], one)

    def test_one_without_a_mission_is_its_session(self):
        self.subagent('a1')
        self.subagent('b1', host='cli-a')
        self.assertEqual(self.who(agent_id='a1'), carriers.ROOT)
        self.assertEqual(self.who('cli-a', agent_id='b1'), carriers.OTHER)

    def test_metadata_that_says_nothing(self):
        self.subagent('nested', parent='lost')
        self.subagent('renamed', call=None, callId='toolu_1')
        self.subagent('orphan', spawnDepth=2)
        self.subagent('loop', parent='loop')
        self.write(self.subagent('broken'), '{')
        for one in ('missing', 'nested', 'renamed', 'orphan', 'loop', 'broken', '../../x', 7):
            self.assertEqual(self.who(agent_id=one), carriers.UNKNOWN, one)

    def test_a_damaged_mission_is_not_known(self):
        self.subagent('a1')
        with mock.patch.object(missions, 'for_launch', side_effect=missions.MissionError(5, 'damaged')):
            self.assertEqual(self.who(agent_id='a1'), carriers.UNKNOWN)

    def test_the_first_call_makes_the_pending_launch_the_carrier(self):
        rec = self.mission()
        self.assertIsNone(self.launch(f'Mission: {rec["id"]}', call='toolu_1'))
        self.assertIsNone(self.get(rec)['carrier'])
        self.subagent('a1')
        self.assertEqual(self.who(agent_id='a1')['id'], rec['id'])
        self.assertEqual(self.get(rec)['carrier'], {'kind': 'subagent', 'id': 'toolu_1', 'host': 'cli-sup'})
        self.assertIsNone(self.get(rec)['pending'])

    def test_it_is_found_by_the_transcript_of_the_event(self):
        path = os.path.join(self.tmp, 'far', 'cli-sup.jsonl')
        self.write(path, '')
        self.write(path[:-6] + '/subagents/agent-z.meta.json', {'toolUseId': 'toolu_1', 'spawnDepth': 1})
        rec = self.carried()
        self.assertEqual(self.who(agent_id='z', transcript_path=path)['id'], rec['id'])


class LaunchTest(CarrierBase):
    def test_a_launch_without_the_line(self):
        for text in ('do it', 'the Mission: none of it', 'Mission:', 'Mission: a b', ''):
            self.assertIn('Mission: none', self.launch(text) or '', text)
        self.assertIsNone(self.launch('read this\nMission: none\n'))
        self.assertIsNone(self.launch('- mission: None.'))
        self.assertIsNone(self.launch('do it', 'cli-a'))
        self.assertIsNone(carriers.launch(self.event(tool_name='Read', tool_input={}), self.key))

    def test_two_missions(self):
        one, two = self.mission(), self.mission()
        self.assertIn('varias', self.launch(f'Mission: {one["id"]}\nMission: {two["id"]}'))

    def test_one_that_cannot_take_it(self):
        for state in ('closed', 'done', 'parked'):
            self.assertIn(state, self.launch(f'Mission: {self.mission(state)["id"]}'))
        self.assertIn('m-none', self.launch('Mission: m-none'))
        bare = self.mission(worktree=False)
        self.assertIn('--worktree', self.launch(f'Mission: {bare["id"]}'))
        self.assertIsNone(self.launch(f'Mission: {self.mission(kind="answer", worktree=False)["id"]}'))

    def test_the_launch_is_pending_before_it_happens(self):
        rec = self.mission()
        self.assertIsNone(self.launch(f'x\nMission: {rec["id"]}', call='toolu_9'))
        self.assertEqual((self.get(rec)['pending']['id'], self.get(rec)['pending']['host']), ('toolu_9', 'cli-sup'))

    def test_a_second_launch(self):
        rec = self.mission()
        line, now = f'Mission: {rec["id"]}', time.time()
        self.launch(line, call='toolu_1')
        self.assertIn('toolu_1', self.launch(line, call='toolu_2'))
        late = lambda ago: missions.update(self.key, rec['id'], lambda one: one['pending'].update(
            at=time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(now - ago))))
        late(61)
        self.assertIsNone(self.launch(line, call='toolu_2'))               # refused by another gate: it never started
        self.assertEqual(self.get(rec)['pending']['id'], 'toolu_2')
        late(600)
        self.subagent('a1', 'toolu_2', ago_s=200)                           # it started, and it has only read
        self.assertIn('toolu_2', self.launch(line, call='toolu_3'))
        self.assertEqual(self.get(rec)['carrier']['id'], 'toolu_2')

    def test_a_carrier_that_is_gone(self):
        rec = self.carried()
        line = f'Mission: {rec["id"]}'
        self.subagent('a1')
        self.assertIn('toolu_1', self.launch(line))
        self.subagent('a1', finished=True)
        self.assertIsNone(self.launch(line))
        self.assertEqual([one['id'] for one in self.get(rec)['past_carriers']], ['toolu_1'])

    def test_a_subagent_of_the_carrier(self):
        rec = self.carried()
        self.subagent('a1')
        self.assertIsNone(self.launch('do it', agent_id='a1'))
        self.assertIsNone(self.launch(f'Mission: {rec["id"]}', agent_id='a1'))
        self.assertIn('no cuelga', self.launch(f'Mission: {self.mission()["id"]}', agent_id='a1'))
        self.assertIsNone(self.launch(f'Mission: {self.mission(owner=rec["id"])["id"]}', agent_id='a1'))

    def test_a_damaged_mission_and_a_broken_store(self):
        rec = self.mission()
        with mock.patch.object(missions, 'get', side_effect=missions.MissionError(5, 'it is damaged')):
            self.assertIn('it is damaged', self.launch(f'Mission: {rec["id"]}'))
            with mock.patch.object(missions, 'damaged', side_effect=missions.MissionError(5, 'store')), \
                    self.assertRaises(missions.MissionError):
                self.launch(f'Mission: {rec["id"]}')


class StateTest(CarrierBase):
    def state(self, rec):
        found = carriers.state(rec)
        return found.alive, found.ended, found.started

    def test_a_subagent(self):
        rec = self.carried()
        self.assertEqual(self.state(rec), (None, False, False))
        self.subagent('a1')
        self.assertEqual(self.state(rec), (True, False, True))
        self.assertEqual(carriers.state(rec).agent, 'a1')
        self.assertTrue(carriers.state(rec).transcript.endswith('agent-a1.jsonl'))
        self.subagent('a1', ago_s=900)                  # no mark of an end is no proof of life
        self.assertEqual(self.state(rec), (None, False, True))
        self.subagent('a1', ended=True)
        self.assertEqual(self.state(rec), (False, True, True))
        self.subagent('a1', finished=True)
        self.assertEqual(self.state(rec), (False, True, True))

    def test_it_dies_with_the_process_that_launched_it(self):
        rec = self.carried()
        self.subagent('a1', ago_s=900)
        with mock.patch.object(carriers, '_started', return_value=time.time() - 60):
            self.assertEqual(self.state(rec), (False, False, True))
        self.session('cli-sup', 'local_sup', self.repo, pid=2 ** 30)
        self.assertEqual(self.state(rec), (False, False, True))
        os.unlink(os.path.join(self.cli, 'cli-sup.json'))
        self.assertEqual(self.state(rec), (None, False, True))

    def test_the_host_by_its_app_id(self):
        self.subagent('a1')
        self.assertEqual(self.state(self.carried(host='local_sup')), (True, False, True))
        self.assertEqual(self.state(self.carried(host=None)), (None, False, False))

    def test_a_launch_and_nobody(self):
        rec = self.mission()
        self.assertEqual(self.state(rec), (False, False, False))
        self.launch(f'Mission: {rec["id"]}', call='toolu_1')
        self.assertEqual(self.state(self.get(rec)), (None, False, False))
        self.assertEqual(carriers.state(self.get(rec), time.time() + 61), carriers.Carrier(False, False, False))
        self.subagent('a1')
        self.assertEqual(self.state(self.get(rec)), (True, False, True))

    def test_a_session(self):
        rec = self.carried('session', 'local_a', host=None)
        self.assertEqual(self.state(rec), (None, False, True))
        self.alive('cli-a', 'local_a')
        self.assertEqual(self.state(rec), (True, False, True))
        self.session('cli-a', 'local_a', self.repo, app={'isArchived': True})
        self.assertEqual(self.state(rec), (False, True, True))
        self.assertEqual(self.state(self.carried('session', 'local_lost', host=None)), (None, False, False))

    def test_nobody_is_held_for_ever(self):
        rec = self.carried()
        for ago_s, gone in ((29 * 60, False), (31 * 60, True), (5, False)):
            self.subagent('a1', ago_s=ago_s)
            self.assertEqual(carriers.gone(rec), gone, ago_s)


class WaitTest(CarrierBase):
    """A carrier that is silent because it waits for its own work (H44)."""
    RUN, JOB = '20270101-100000-abcd', '20270101-100000-abcdef'

    def setUp(self):
        super().setUp()
        self.rec = self.carried()
        self.cloud, self.jobs = os.path.join(self.tmp, 'cloud'), os.path.join(self.tmp, 'jobs')
        patch = mock.patch.dict(os.environ, {'CLOUD_TESTS_STATE': self.cloud, 'HEAVY_JOB_DETACHED_DIR': self.jobs})
        patch.start()
        self.addCleanup(patch.stop)

    def iso(self, ago_s):
        return time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - ago_s))

    def background(self, command, ago_s, ended=False, host='cli-sup', output_ago_s=None, notified=False, name='a1', by='toolu_1'):
        """A subagent that left a command in the background and has written nothing since, `ago_s` seconds ago."""
        path = self.subagent(name, by, host=host, ago_s=ago_s).replace('.meta.json', '.jsonl')
        output = os.path.join(self.tmp, 'tasks', 'b1.output')
        parts = [('assistant', {'type': 'tool_use', 'id': 'toolu_b', 'name': 'Bash',
                                'input': {'command': command, 'run_in_background': True}}),
                 ('user', {'type': 'tool_result', 'tool_use_id': 'toolu_b', 'content':
                           f'Command running in background with ID: b1. Output is being written to: {output}. You will'})]
        parts += [('assistant', {'type': 'text', 'text': 'waiting'})] if ended else []
        text = ''.join(json.dumps({'type': kind, 'timestamp': self.iso(ago_s), 'message': {'role': kind, 'content': [part]}}) + '\n'
                       for kind, part in parts)
        if notified:
            text += json.dumps(
                {'type': 'user', 'timestamp': self.iso(ago_s), 'message': {'role': 'user', 'content': '<task-notification>'
                 '<tool-use-id>toolu_b</tool-use-id></task-notification>'}}) + '\n'
        self.write(path, text)
        os.utime(path, (time.time() - ago_s,) * 2)
        if output_ago_s is not None:
            self.write(output, 'x')
            os.utime(output, (time.time() - output_ago_s,) * 2)

    def running(self, command):
        """The command as the shell tool runs it, under the process of the session, which is this one."""
        proc = tied_popen(['bash', '-c', f': shell-snapshots; eval {shlex.quote(command)} ; :'], cwd=self.tmp,
                          stdout=subprocess.DEVNULL)
        self.addCleanup(proc.wait)
        self.addCleanup(os.killpg, proc.pid, 9)
        until = time.monotonic() + 10
        while not _arguments(proc.pid) and time.monotonic() < until:
            time.sleep(0.01)                    # the kernel writes its arguments a moment after Popen returns

    def gone(self, **fields):
        rec = missions.update(self.key, self.rec['id'], lambda one: one.update(fields)) if fields else self.get(self.rec)
        return carriers.gone(rec)

    def wait(self, kind='cloud', one=RUN, until_s=3600):
        return {'kind': kind, 'id': one, 'at': self.iso(7200), 'until': self.iso(-until_s)}

    def ledger(self, state, **extra):
        self.write(os.path.join(self.cloud, 'demo.json'), json.dumps({'runs': {self.RUN: dict({'state': state}, **extra)}}))

    def test_its_own_process_is_alive_and_then_it_is_not(self):
        command = f'python3 {self.tmp}/work.py'
        self.write(os.path.join(self.tmp, 'work.py'), 'import time\ntime.sleep(60)\n')
        for ended in (False, True):
            self.background(command, 7200, ended)
            self.assertTrue(self.gone(), ended)
            self.background(command, 7200, ended, output_ago_s=60)
            self.assertFalse(self.gone(), ended)            # it ended a minute ago: its carrier is about to hear it
            self.background(command, 7200, ended, output_ago_s=31 * 60)
            self.assertTrue(self.gone(), ended)
        self.running(command)
        for ended in (False, True):
            self.background(command, 7200, ended)
            self.assertFalse(self.gone(), ended)

    def test_a_cloud_run_it_waits_for(self):
        command = f'until grep -q done {self.tmp}/none; do sleep 5; done; : cloud-tests wait {self.RUN}'
        self.background(command, 7200)
        self.ledger('queued')
        self.running(command)
        self.assertFalse(self.gone())

    def test_a_wait_that_nothing_proves_lasts_until_its_limit(self):
        rec = self.carried(by='toolu_2', host='cli-lost')               # no record of the process of its session
        for limit_s, ago_s, gone in ((9000, 7200, False), (7200, 7300, False), (3600, 7200, True)):
            self.background(f'cloud-tests wait {self.RUN} --timeout {limit_s}', ago_s, host='cli-lost', name='a2', by='toolu_2')
            self.assertEqual(carriers.gone(rec), gone, (limit_s, ago_s))

    def test_what_does_not_bring_it_back(self):
        serve = f'python3 -m http.server --bind 127.0.0.1 --directory {self.tmp} 0'
        self.background(serve, 7200, ended=True)
        self.running(serve)
        self.assertTrue(self.gone())                        # a server left running is no wait
        self.background('make check', 7200, notified=True)
        self.assertTrue(self.gone())                        # it was told, and did nothing with it

    def test_it_died_with_its_session(self):
        rec = self.carried(by='toolu_3', host='cli-dead')
        self.session('cli-dead', 'local_dead', self.repo, pid=2 ** 22 + 1)
        self.background('cloud-tests wait x --timeout 9000', 600, ended=True, host='cli-dead', name='a3', by='toolu_3')
        self.assertTrue(carriers.gone(missions.update(self.key, rec['id'], lambda one: one.update(wait=self.wait('third')))))

    def test_the_wait_its_mission_declares(self):
        self.subagent('a1', ago_s=7200)
        self.ledger('queued')
        self.assertFalse(self.gone(wait=self.wait()))
        self.assertFalse(self.gone(wait=self.wait(until_s=-60)))            # its limit passed a minute ago
        self.assertTrue(self.gone(wait=self.wait(until_s=-31 * 60)))
        self.ledger('done', finished=time.time() - 60)
        self.assertFalse(self.gone(wait=self.wait()))
        for finished in (time.time() - 31 * 60, None):
            self.ledger('done', finished=finished)
            self.assertTrue(self.gone(wait=self.wait()))
        for one in (self.wait(one='20270101-100000-ffff'), self.wait('job', self.JOB)):
            self.assertFalse(self.gone(wait=one))                          # it cannot be read: until its limit
            self.assertTrue(self.gone(wait=dict(one, until=self.iso(31 * 60))))
        self.assertTrue(self.gone(wait={'kind': 'cloud', 'id': self.RUN}))

    def test_a_subagent_of_its_own(self):
        self.subagent('a1', ago_s=7200, ended=True)
        self.subagent('b1', 'toolu_9', parent='a1', ago_s=10)
        self.assertFalse(self.gone())
        self.subagent('b1', 'toolu_9', parent='a1', ago_s=31 * 60)
        self.assertTrue(self.gone())
        self.subagent('b1', 'toolu_9', parent='a1', ago_s=10, finished=True)
        self.assertTrue(self.gone())

    def test_a_second_launch_while_it_waits(self):
        self.subagent('a1', ago_s=7200)
        self.ledger('queued')
        self.assertFalse(self.gone(wait=self.wait()))
        self.assertIn('ya la lleva', self.launch(f'Mission: {self.rec["id"]}'))
