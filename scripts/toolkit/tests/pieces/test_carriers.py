"""Who makes a call and whether the carrier of a mission is at work (H11, H39 of supervision-hierarchy)."""
import importlib
import json
import os
import time
from unittest import mock

from scripts.toolkit.tests.pieces.test_work_role import RoleBase, library

library()
carriers, missions, census = (importlib.import_module(f'{library().__name__}.{name}') for name in ('carriers', 'missions', 'census'))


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
