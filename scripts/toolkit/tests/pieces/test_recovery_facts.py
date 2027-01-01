"""What the recovery reads of the machine and of the inventory (task 2.2; design D4, D11).

A temporary home, temporary repositories and processes of this test. The reader of steps is a double: it belongs to the
inventory.
"""
import hashlib
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from collections import namedtuple
from unittest import mock

from scripts.toolkit.tests.pieces.test_work_role import library

Turn = namedtuple('Turn', 'open started_at ended_at steps last_step products pending')
Step = namedtuple('Step', 'at kind command')
Product = namedtuple('Product', 'at kind')
Order = namedtuple('Order', 'at kind command id')


def module(name):
    return importlib.import_module(f'{library().__name__}.{name}')


def iso(at):
    return time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(at))


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.home = self.path('supervisor')
        environment = mock.patch.dict(os.environ, {
            'SUPERVISOR_LOCK_HOME': self.home, 'SUPERVISOR_SESSIONS_DIR': self.path('sessions'),
            'SUPERVISOR_USAGE': 'yes', 'SUPERVISOR_MEMORY_GATE': 'off', 'SUPERVISOR_NOTIFY': '',
            'PROJECT_PAUSE_BIN': self.path('no-such-script'), 'SUPERVISOR_FALLBACK_MODE': self.path('no-such-script'),
            'SUPERVISOR_APP_SESSIONS_GLOB': self.path('app', '*.json'), 'SUPERVISOR_RESUME_APPROVAL': self.path('none')})
        environment.start()
        self.addCleanup(environment.stop)
        self.facts = module('recovery.facts')
        self.project = self.repo('project')
        self.now = time.time()

    def path(self, *parts):
        return os.path.join(self.root, *parts)

    def repo(self, name):
        path = self.path(name)
        subprocess.run(['git', 'init', '-q', path], check=True)
        return path

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as fh:
            fh.write(text)
        return path


class InventoryTest(Base):
    def answer(self, text, code=0):
        script = self.write(self.path('inventory.py'), f'import sys\nprint({text!r})\nsys.exit({code})\n')
        with mock.patch.dict(os.environ, {'SUPERVISOR_INVENTORY': f'{sys.executable} {script}'}):
            return self.facts.Machine().rows()

    def test_format_one(self):
        row = {'format': 1, 'app_session': 'local_a', 'reason': 'quiet', 'project': self.project}
        self.assertEqual(self.answer(json.dumps([row])), [row])
        self.assertEqual(self.answer('[]'), [])

    def test_the_rows_of_a_project_and_a_post_without_a_session(self):
        script = self.write(self.path('inventory.py'), 'import json, sys\nprint(json.dumps([{"format": 1, '
                            '"app_session": None, "reason": "vacant", "args": sys.argv[1:]}]))\n')
        with mock.patch.dict(os.environ, {'SUPERVISOR_INVENTORY': f'{sys.executable} {script}'}):
            self.assertEqual(self.facts.Machine().rows()[0]['args'], ['--hung', '--json'])
            self.assertEqual(self.facts.Machine().rows('/repo')[0]['args'], ['--project', '/repo', '--json'])

    def test_another_format_or_no_answer_is_not_read(self):
        for text, code in ((json.dumps([{'format': 2, 'app_session': 'local_a'}]), 0), ('{}', 0), ('nonsense', 0),
                           ('[]', 2), ('', 1), (json.dumps(['x']), 0)):
            with self.subTest(text=text, code=code):
                self.assertIsNone(self.answer(text, code))

    def test_without_the_reader_of_steps_there_is_no_turn(self):
        inventory = self.facts.__name__.rsplit('.', 2)[0] + '.inventory'
        with mock.patch.dict(sys.modules, {inventory: None}):     # importing it fails
            self.assertIsNone(self.facts.Machine().turn(self.write(self.path('t.jsonl'), '')))


class SupervisorTest(Base):
    def setUp(self):
        super().setUp()
        self.process = subprocess.Popen(['sleep', '60'])
        self.addCleanup(self.process.wait)
        self.addCleanup(self.process.kill)
        self.started = module('census').proc_start(self.process.pid)
        self.write(self.path('sessions', 'a.json'), json.dumps(
            {'pid': self.process.pid, 'procStart': self.started, 'sessionId': 'cli-a', 'cwd': self.project,
             'hostSessionId': 'local_a'}))
        self.transcript = self.path('a.jsonl')
        self.records([('assistant', self.now - 20 * 60, 'looking')])
        self.write(os.path.join(self.home, 'locks', 'alpha.json'), json.dumps(
            {'session_id': 'local_a', 'checkout': self.project, 'key': 'alpha'}))
        self.row = {'format': 1, 'app_session': 'local_a', 'cli_session': 'cli-a', 'reason': 'quiet',
                    'project': self.project, 'pid': self.process.pid, 'pid_started': self.started,
                    'since': int(self.now - 60), 'last_step': {'at': int(self.now - 16 * 60), 'kind': 'Bash'},
                    'limit_until': None, 'background': []}
        self.turn = Turn(True, self.now - 1800, None, [], Step(self.now - 16 * 60, 'Bash', 'ls'), [], [])
        self.machine = self.facts.Machine()
        self.machine.rows = lambda project=None: []
        self.machine.turn = lambda path: self.turn
        self.machine.transcript = lambda session, cli=None, cwd=None: self.transcript

    def records(self, said):
        self.write(self.transcript, ''.join(json.dumps(
            {'type': kind, 'timestamp': iso(at), 'message': {'content': [{'type': 'text', 'text': text}]}}) + '\n'
            for kind, at, text in said))

    def read(self, **row):
        return self.machine.facts('local_a', dict(self.row, **row))

    def test_everything_read_and_nothing_to_hold(self):
        found = self.read()
        self.assertEqual(found['unreadable'], [])
        self.assertEqual((found['ordered'], found['step_after_row'], found['same_process'], found['in_turn']),
                         (None, False, True, True))
        self.assertEqual((found['usage'], found['service'], found['person'], found['handover'], found['acts']),
                         (True, True, None, None, []))
        rules = module('recovery.rules')
        found.update(another=None, budget={'blocked': None, 'nth': 1})
        self.assertEqual(rules.finding(found, rules.limits(None), self.machine.now()), 'hung')

    def test_what_changed_since_the_row(self):
        self.assertFalse(self.read(pid_started='1')['same_process'])
        self.turn = self.turn._replace(last_step=Step(self.now, 'Bash', 'ls'))
        self.assertTrue(self.read()['step_after_row'])
        self.turn = self.turn._replace(open=False, ended_at=self.now)
        self.assertFalse(self.read()['in_turn'])

    def test_what_cannot_be_read_is_named(self):
        self.turn = None
        self.assertEqual(self.read()['unreadable'], ['steps'])
        self.turn = Turn(True, None, None, [], None, [], None)
        self.assertEqual(self.read(background=None)['unreadable'], ['background'])

    def test_limit_helper_and_owner(self):
        self.assertFalse(self.read(limit_until=int(self.now + 3600))['usage'])
        rows = [{'kind': 'helper', 'step_at': int(self.now - 60)}, {'kind': 'helper', 'step_at': None},
                {'kind': 'command', 'step_at': int(self.now)}]
        self.assertEqual(self.read(background=rows)['helper_step_at'], int(self.now - 60))
        self.records([('user', self.now - 120, 'how is it going?')])
        self.assertAlmostEqual(self.read()['owner_wrote_at'], self.now - 120, delta=1)

    def test_what_the_owner_ordered(self):
        providers = module('providers')
        with mock.patch.object(providers, 'pause_of', return_value={'order': 'x'}):
            self.assertEqual(self.read()['ordered'], 'pause')
        with mock.patch.object(providers, 'machine_standby', return_value=True):
            self.assertEqual(self.read()['ordered'], 'standby')
        with mock.patch.object(providers, 'fallback_of', return_value={'mode': 'reserve'}):
            self.assertEqual(self.read()['ordered'], 'reserve')

    def test_what_runs_below_the_session(self):
        table = [{'pid': 10, 'command': 'git -C /x push origin main', 'since': self.now - 600},
                 {'pid': 11, 'command': 'bash scripts/deploy.sh', 'since': self.now - 60},
                 {'pid': 12, 'command': 'git log --oneline', 'since': self.now},
                 {'pid': 13, 'command': 'python3 server.py', 'since': self.now}]
        self.machine.processes = lambda pid: table
        self.assertEqual([(act['kind'], act['since']) for act in self.read()['acts']],
                         [('git', self.now - 600), ('deploy', self.now - 60)])

    def test_what_was_running_is_saved(self):
        self.turn = self.turn._replace(pending=[Order(self.now - 900, 'Bash', 'python3 build.py', 't1')])
        with open(self.path('project', '.git', 'MERGE_HEAD'), 'w') as fh:
            fh.write('0' * 40)
        self.write(self.path('project', 'a.py'), 'x = 1\n')
        saved = self.machine.saved('local_a', dict(self.row, background=[
            {'kind': 'command', 'label': 'sh watch.sh'}, {'kind': 'helper', 'label': 'census helper'}]))
        self.assertEqual((saved['open_order'], saved['commands'], saved['helpers']),
                         ('python3 build.py', ['sh watch.sh'], ['census helper']))
        self.assertEqual(saved['git_open'], [f'MERGE_HEAD in {os.path.realpath(self.project)}'])
        self.assertIn('a.py', saved['changed'][os.path.realpath(self.project)])

    def test_the_rows_of_its_project_in_alarm(self):
        self.machine.rows = lambda project=None: [
            {'row': 'session:local_w', 'app_session': 'local_w', 'reason': 'no-product', 'alarm': True},
            {'row': 'session:local_h', 'app_session': 'local_h', 'reason': 'quiet', 'alarm': True},
            {'row': 'session:local_a', 'app_session': 'local_a', 'reason': 'quiet', 'alarm': True},
            {'row': 'session:local_o', 'app_session': 'local_o', 'reason': None, 'alarm': False}]
        self.assertEqual(self.machine.saved('local_a', self.row)['alarms'],
                         ['session:local_h: quiet', 'session:local_w: no-product'])
        self.assertEqual(self.machine.success('local_a', {'sent_at': self.now, 'project': self.project})['alarm_rows'], 3)

    def test_what_is_unknown_is_not_taken_for_nothing(self):
        self.machine.rows = lambda project=None: None
        saved = self.machine.saved('local_a', dict(self.row, background=None))
        self.assertIn('could not be read', saved['alarms'][0])
        self.assertIn('could not be read', saved['commands'][0])
        self.assertIsNone(self.machine.success('local_a', {'sent_at': self.now, 'project': self.project})['alarm_rows'])

    def test_the_message_arrived(self):
        digest = hashlib.sha256(b'take a census').hexdigest()
        self.records([('user', self.now - 5, '<cross-session-message from="x">take a census</cross-session-message>')])
        self.assertTrue(self.machine.arrived('local_a', digest, self.now - 60))
        self.assertFalse(self.machine.arrived('local_a', digest, self.now))
        self.records([('user', self.now - 5, 'take a census')])
        self.assertTrue(self.machine.arrived('local_a', digest, self.now - 60))

    def test_success_is_what_the_turn_shows_after_the_message(self):
        sent = self.now - 600
        self.turn = self.turn._replace(
            steps=[Step(sent - 10, 'Bash', 'git commit'), Step(sent + 30, 'Bash', 'supervisor-lock wait'),
                   Step(sent + 20, 'Edit', None)], products=[Product(sent - 5, 'commit')], ended_at=sent - 1)
        seen = self.machine.success('local_a', {'sent_at': sent})
        self.assertEqual((seen['own_step_at'], seen['product_at'], seen['turn_ended']), (sent + 20, None, False))
        self.assertEqual((seen['alarm_rows'], seen['movable_order'], seen['saved_open']), (None, None, None))

    def gate_answer(self, verdict=None, reason='', rule=None):
        return {'enabled': True, 'results': [{'target': 'local_a', 'verdict': verdict, 'reason': reason, 'rule': rule}]}

    def test_the_gate_of_costs_is_asked_as_stopped_and_only_looks(self):
        admit = module('resume_admit')
        for said, gate in ((None, 'go'), (self.gate_answer('GRANT'), 'go'), (self.gate_answer('GRANT below threshold'), 'go'),
                           (self.gate_answer('DENIED', 'denied'), 'no'),
                           (self.gate_answer('DENIED', 'replaced by fresh session'), 'replaced'),
                           (self.gate_answer('WAIT approval', 'cost', 'tokens'), 'wait'),
                           (self.gate_answer('WAIT approval', 'fresh', 'handoff'), 'handoff'),
                           ({'error': {'local_a': ('WAIT', admit.ERROR_REASON)}}, None),
                           ({'enabled': True, 'results': []}, None)):
            with self.subTest(said=said), mock.patch.object(admit, 'ask', return_value=said) as ask:
                self.assertEqual(self.machine.gate('local_a'), gate)
                ask.assert_called_once_with('revive', ['local_a'], peek=True, as_stopped=True)

    def asked_to_send(self, answered_s_ago, said):
        """The questions `holds` asks of the gate when the last answer of the model is this old."""
        admit = module('resume_admit')
        records = [] if answered_s_ago is None else [{'type': 'assistant', '_ts': time.time() - answered_s_ago}]
        with mock.patch.object(admit, 'ask', return_value=said) as ask, \
                mock.patch.object(self.facts.transcripts, 'conv_records', return_value=records), \
                mock.patch.object(self.machine, 'service', return_value=True):
            holds = self.machine.holds('local_a')
        return holds, [(call.kwargs['as_stopped'], call.kwargs['peek']) for call in ask.call_args_list]

    def test_at_the_send_a_warm_one_is_asked_the_ordinary_question(self):
        holds, asked = self.asked_to_send(40 * 60, self.gate_answer('GRANT', 'not-stopped'))
        self.assertEqual((holds['cold'], holds['gate'], asked), (False, 'go', [(False, True)]))

    def test_at_the_send_a_cold_or_unknown_one_is_asked_as_stopped(self):
        for age in (90 * 60, None):
            with self.subTest(age=age):
                holds, asked = self.asked_to_send(age, self.gate_answer('GRANT', 'approval'))
                self.assertEqual((holds['cold'], holds['gate'], asked), (True, 'go', [(True, True)]))

    def test_a_cold_one_that_waits_is_filed_for_him_to_answer(self):
        holds, asked = self.asked_to_send(90 * 60, self.gate_answer('WAIT approval', 'cost', 'tokens'))
        self.assertEqual((holds['gate'], asked), ('wait', [(True, True), (True, False)]))

    def test_no_answer_of_the_gate_makes_the_machine_unreadable(self):
        admit = module('resume_admit')
        with mock.patch.object(admit, 'ask', return_value={'error': {'local_a': ('WAIT', admit.ERROR_REASON)}}):
            self.assertIn('gate', self.read()['unreadable'])


class ProvenTest(Base):
    def test_an_attempt_needs_the_inventory_on_and_the_probe(self):
        settings, machine = module('settings'), self.facts.Machine()
        for inventory, why in ((None, 'inventory'), ({'mode': 'look'}, 'inventory'), ({'mode': 'on'}, 'probe'),
                               ({'mode': 'look', 'on': ['project']}, 'probe')):
            with self.subTest(inventory=inventory), \
                    mock.patch.object(settings, '_load_raw', return_value={'inventory': inventory}):
                self.assertIn(why, machine.not_proven(self.project))


class ReadersTest(Base):
    def test_the_readers_of_fallback_gate_load_from_its_file(self):
        gate = self.facts.gate_readers()
        self.assertFalse(gate.deploy_lock_held({'deploy_lock_paths': []}, os.getpid()))

    def test_the_processes_below_one(self):
        child = subprocess.Popen(['sleep', '30'])
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        time.sleep(0.05)
        found = [one for one in self.facts.Machine().processes(os.getpid()) if one['pid'] == child.pid]
        self.assertEqual([one['command'] for one in found], ['sleep 30'])
        self.assertAlmostEqual(found[0]['since'], time.time(), delta=5)

    def test_open_git_operations_by_checkout(self):
        recycle = module('recycle')
        self.assertEqual(recycle.open_git(self.project), {})
        for name in ('MERGE_HEAD', 'REVERT_HEAD'):
            with open(self.path('project', '.git', name), 'w') as fh:
                fh.write('0' * 40)
        self.assertEqual(recycle.open_git(self.project), {os.path.realpath(self.project): ['MERGE_HEAD', 'REVERT_HEAD']})
        self.assertTrue(recycle.git_blocker({'checkout': self.project}))
        self.assertIsNone(recycle.open_git(self.path('nowhere')))


if __name__ == '__main__':
    unittest.main()
