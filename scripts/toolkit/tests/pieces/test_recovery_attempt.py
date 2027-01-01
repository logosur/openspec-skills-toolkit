"""One attempt of recovery, from the plan to the message (R2, R3, R4, R6 of supervisor-recovery; design D5).

The machine is a double: processes, turns and transcripts are what the test says. The file of attempts is real, in a
temporary home.
"""
import importlib
import os
import shutil
import tempfile
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_work_role import library

NOW = 2_000_000_000.0
MIN = 60


def module(name):
    return importlib.import_module(f'{library().__name__}.{name}')


class Machine:
    """What `recovery.facts` reads, as a test says it."""

    def __init__(self):
        self.time = NOW
        self.supervisors, self.notices, self.sent = {}, [], []

    def add(self, session, project='alpha'):
        self.supervisors[session] = {
            'project': project, 'process': (4000 + len(self.supervisors), 'start-1'), 'in_turn': True,
            'last_step': NOW - 16 * MIN, 'arrived': set(), 'facts': {}, 'holds': {}, 'success': {},
            'saved': {'open_order': 'python3 build.py', 'commands': ['sh watch.sh'], 'helpers': ['census helper'],
                      'git_open': ['merge in the checkout'], 'changed': {'checkout': ['a.py']}, 'notices': [],
                      'alarms': []}}
        return self.supervisors[session]

    def now(self):
        return self.time

    def sleep(self, seconds):
        self.time += seconds

    def facts(self, session, row):
        one = self.supervisors[session]
        found = {'row': row, 'ordered': None, 'unreadable': [], 'step_after_row': False, 'same_process': True,
                 'in_turn': one['in_turn'], 'usage': True, 'service': True, 'person': None, 'owner_wrote_at': None,
                 'presence_s': 20 * MIN, 'handover': None, 'acts': [], 'tests_in_limit': False, 'helper_step_at': None,
                 'refused': False}
        return dict(found, **one['facts'])

    def machine(self, session):
        one = self.supervisors[session]
        return {'process': one['process'], 'in_turn': one['in_turn'], 'last_step': one['last_step']}

    def saved(self, session, row):
        return self.supervisors[session]['saved']

    def hold(self, session, project):
        why = self.supervisors[session].get('unheld')
        if not why:
            self.supervisors[session]['hold'] = self.time
        return why

    def rehold(self, session):
        return self.supervisors[session].get('reread', True)

    def unhold(self, session):
        self.supervisors[session].pop('hold', None)

    def kept(self, session):
        return self.supervisors[session].get('kept', [])

    def not_proven(self, project):
        return None

    def ordered(self, session, project):
        return self.supervisors.get(session, {}).get('ordered')     # apart from what holds a message

    def holds(self, session):
        found = {'ordered': None, 'gate': 'go', 'cold': False, 'usage': True, 'service': True, 'memory': True,
                 'account_switch': False}
        return dict(found, **self.supervisors[session]['holds'])

    def arrived(self, session, digest, since):
        return digest in self.supervisors[session]['arrived']

    def success(self, session, attempt):
        found = {'product_at': None, 'own_step_at': None, 'turn_ended': False, 'watcher': False, 'alarm_rows': 0,
                 'movable_order': False, 'saved_open': None}
        return dict(found, **self.supervisors[session]['success'])

    def notify(self, title, text):
        self.notices.append((title, text))

    # what happens outside the program
    def stop(self, session):
        self.supervisors[session]['in_turn'] = False

    def deliver(self, session, digest):
        self.supervisors[session]['arrived'].add(digest)


class AttemptBase(unittest.TestCase):
    def setUp(self):
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home)
        patch = mock.patch.object(module('util'), 'home', return_value=home)
        patch.start()
        self.addCleanup(patch.stop)
        self.home = home
        self.record = module('recovery.record')
        self.machine = Machine()
        self.machine.add('local_a')
        switched = mock.patch.object(module('recovery.run'), 'config', return_value={'mode': 'on'})
        switched.start()
        self.addCleanup(switched.stop)

    @property
    def run_(self):
        return module('recovery.run')

    def plan(self, session='local_a', project=None):
        project = project or self.machine.supervisors[session]['project']
        return self.run_.plan(self.machine, session, project, {'reason': 'quiet', 'session': session})

    def of(self, rid):
        return self.record.get(rid)

    def stopped(self, session='local_a'):
        """A begun attempt whose turn ended: the message is owed."""
        rid = self.plan(session)
        self.assertEqual(self.run_.begin(self.machine, rid)['do'], 'stop')
        self.machine.stop(session)
        return rid, self.run_.answer(self.machine, rid, 'Stopped the session.')


class RecordTest(AttemptBase):
    def test_what_is_written_and_what_cannot_be_read(self):
        self.assertEqual(self.record.load()['attempts'], {})
        with self.record.locked() as data:
            rid = self.record.add(data, {'session': 'local_a', 'project': 'alpha', 'at': NOW})
        self.assertEqual(self.record.get(rid)['step'], 'planned')
        self.assertIsNone(self.record.get('r-none'))
        with open(os.path.join(self.home, 'recovery', 'attempts.json'), 'w') as fh:
            fh.write('[]')
        self.assertIsNone(self.record.load())
        self.assertIsNone(self.record.get(rid))
        with self.assertRaises(self.record.Unwritable), self.record.locked():
            pass

    def test_which_is_in_course(self):
        with self.record.locked() as data:
            first = self.record.add(data, {'session': 'local_a', 'project': 'alpha', 'at': NOW})
            self.assertIsNone(self.record.in_course(data))
            data['attempts'][first]['step'] = 'stopped'
            self.assertEqual(self.record.in_course(data)['id'], first)
            data['attempts'][first]['held'] = 'pause'
            self.assertIsNone(self.record.in_course(data))
            self.assertEqual(self.record.open_of(data, 'local_a')['id'], first)
            data['attempts'][first]['step'] = 'ended'
            self.assertIsNone(self.record.open_of(data, 'local_a'))


class OneAttemptTest(AttemptBase):
    def test_from_the_plan_to_recovered(self):
        rid = self.plan()
        self.assertEqual(self.of(rid)['step'], 'planned')
        told = self.run_.begin(self.machine, rid)
        self.assertEqual((told['do'], told['session'], self.of(rid)['step']), ('stop', 'local_a', 'stopping'))
        self.assertEqual(self.of(rid)['saved']['open_order'], 'python3 build.py')
        self.machine.stop('local_a')
        sent = self.run_.answer(self.machine, rid, 'Stopped the session.')
        self.assertEqual((sent['do'], self.of(rid)['step']), ('send', 'sent'))
        self.assertEqual(sent['text'], self.of(rid)['message'])
        self.machine.deliver('local_a', self.of(rid)['digest'])
        self.machine.supervisors['local_a']['success'] = {'product_at': self.machine.time + 60}
        self.machine.time += 2 * MIN
        self.assertEqual(self.run_.advance(self.machine, rid)['do'], 'none')
        self.assertEqual((self.of(rid)['step'], self.of(rid)['outcome']), ('ended', 'recovered'))

    def test_the_stop_is_never_ordered_twice(self):
        rid = self.plan()
        self.assertEqual(self.run_.begin(self.machine, rid)['do'], 'stop')
        self.assertEqual(self.run_.begin(self.machine, rid)['do'], 'none')
        self.assertEqual(self.run_.advance(self.machine, rid)['do'], 'none')

    def test_a_plan_older_than_a_quarter_of_an_hour_begins_nothing(self):
        rid = self.plan()
        self.machine.time += 16 * MIN
        self.assertEqual(self.run_.begin(self.machine, rid), {'do': 'none', 'why': 'lapsed'})
        self.assertEqual(self.of(rid)['outcome'], 'lapsed')

    def test_another_start_of_the_process_is_not_stopped(self):
        rid = self.plan()
        real = self.machine.saved

        def restarted(session, row):
            self.machine.supervisors[session]['process'] = (4000, 'start-2')
            return real(session, row)
        self.machine.saved = restarted
        self.assertEqual(self.run_.begin(self.machine, rid), {'do': 'none', 'why': 'went-on'})

    def test_a_step_between_the_look_and_the_stop(self):
        rid = self.plan()
        real = self.machine.saved

        def stepped(session, row):
            self.machine.supervisors[session]['last_step'] = self.machine.time
            return real(session, row)
        self.machine.saved = stepped
        self.assertEqual(self.run_.begin(self.machine, rid), {'do': 'none', 'why': 'went-on'})

    def test_a_step_while_it_was_being_stopped_is_a_false_stop(self):
        rid = self.plan()
        self.run_.begin(self.machine, rid)
        self.machine.supervisors['local_a']['last_step'] = self.machine.time + 1
        self.machine.stop('local_a')
        sent = self.run_.answer(self.machine, rid, 'Stopped the session.')
        self.assertTrue(self.of(rid)['false_stop'])
        self.assertTrue(self.machine.notices)
        self.assertEqual(sent['do'], 'send')

    def test_it_says_that_it_stopped_it_and_it_goes_on(self):
        rid = self.plan()
        self.run_.begin(self.machine, rid)
        self.assertEqual(self.run_.answer(self.machine, rid, 'Stopped the session.')['do'], 'none')
        self.assertEqual(self.of(rid)['outcome'], 'not-executed')
        self.assertGreaterEqual(self.machine.time - NOW, 60)
        self.assertTrue(self.machine.notices)

    def test_the_turn_ends_late(self):
        rid = self.plan()
        self.run_.begin(self.machine, rid)
        self.run_.answer(self.machine, rid, 'Error: timed out')
        self.machine.stop('local_a')
        self.machine.time += 20 * MIN
        self.assertEqual(self.run_.advance(self.machine, rid)['do'], 'send')

    def test_the_record_cannot_be_written_so_nothing_is_stopped(self):
        rid = self.plan()
        with mock.patch.object(module('util'), 'write_json_atomic', side_effect=OSError(30, 'read-only')):
            self.assertEqual(self.run_.begin(self.machine, rid), {'do': 'none', 'why': 'unrecorded'})

    def test_a_damaged_record_stops_nobody(self):
        os.makedirs(os.path.join(self.home, 'recovery'))
        with open(os.path.join(self.home, 'recovery', 'attempts.json'), 'w') as fh:
            fh.write('{')
        self.assertIsNone(self.plan())


class DiesTest(AttemptBase):
    def test_a_run_that_dies_after_each_step(self):
        rid = self.plan()
        self.machine.time += 16 * MIN                          # died after `planned`
        self.assertEqual(self.run_.advance(self.machine, rid)['do'], 'none')
        self.assertEqual(self.of(rid)['outcome'], 'lapsed')

    def test_died_after_the_order_to_stop_and_the_turn_ended(self):
        rid = self.plan()
        self.run_.begin(self.machine, rid)
        self.assertEqual(self.run_.advance(self.machine, rid)['do'], 'none')      # its run may still be at it
        self.machine.stop('local_a')
        self.machine.time += 16 * MIN
        self.assertEqual(self.run_.advance(self.machine, rid)['do'], 'send')

    def test_died_after_the_order_to_stop_and_the_turn_did_not_end(self):
        rid = self.plan()
        self.run_.begin(self.machine, rid)
        self.machine.time += 16 * MIN
        self.assertEqual(self.run_.advance(self.machine, rid)['do'], 'none')
        self.assertEqual(self.of(rid)['outcome'], 'not-executed')

    def test_printed_and_never_arrived_it_is_sent_again(self):
        rid, sent = self.stopped()
        again = self.run_.advance(self.machine, rid)
        self.assertEqual((again['do'], again['text']), ('send', sent['text']))
        self.machine.deliver('local_a', self.of(rid)['digest'])
        self.assertEqual(self.run_.advance(self.machine, rid)['do'], 'none')
        self.assertEqual(self.run_.advance(self.machine, rid)['do'], 'none')


class OwedTest(AttemptBase):
    def test_each_thing_that_holds_the_message_and_then_it_goes(self):
        for held, cause in (({'ordered': 'pause'}, 'pause'), ({'gate': 'wait'}, 'approval'), ({'usage': False}, 'usage'),
                            ({'service': False}, 'service'), ({'memory': False}, 'memory'),
                            ({'account_switch': True}, 'account-switch')):
            with self.subTest(cause):
                session = f'local_{cause}'
                self.machine.add(session, project=cause)['holds'] = held
                rid, told = self.stopped(session)
                self.assertEqual((told['do'], self.of(rid)['held'], self.of(rid)['outcome']), ('none', cause, 'held'))
                self.machine.supervisors[session]['holds'] = {}
                self.assertEqual(self.run_.advance(self.machine, rid)['do'], 'send')
                self.assertIsNone(self.of(rid)['held'])
                self.machine.deliver(session, self.of(rid)['digest'])
                self.machine.supervisors[session]['success'] = {'product_at': self.machine.time + 1}
                self.run_.advance(self.machine, rid)

    def test_a_pause_is_told_at_once_and_a_lack_of_usage_after_a_quarter_of_an_hour(self):
        self.machine.supervisors['local_a']['holds'] = {'usage': False}
        rid, _ = self.stopped()
        self.assertEqual(self.machine.notices, [])
        self.machine.time += 15 * MIN
        self.run_.advance(self.machine, rid)
        self.run_.advance(self.machine, rid)
        self.assertEqual(len(self.machine.notices), 1)
        self.machine.add('local_b', project='beta')['holds'] = {'ordered': 'pause'}
        self.stopped('local_b')
        self.assertEqual(len(self.machine.notices), 2)

    def test_the_gate_says_no_and_the_attempt_ends_held(self):
        self.machine.supervisors['local_a']['holds'] = {'gate': 'no'}
        rid, told = self.stopped()
        self.assertEqual((told['do'], self.of(rid)['step'], self.of(rid)['outcome']), ('none', 'ended', 'held'))
        self.machine.supervisors['local_a']['holds'] = {}
        self.assertEqual(self.run_.advance(self.machine, rid)['do'], 'none')

    def test_it_moved_by_itself_while_the_message_was_held(self):
        self.machine.supervisors['local_a']['holds'] = {'ordered': 'pause'}
        rid, _ = self.stopped()
        self.machine.supervisors['local_a']['last_step'] = self.machine.time + 30
        self.machine.time += MIN
        self.machine.supervisors['local_a']['holds'] = {}
        self.assertEqual(self.run_.advance(self.machine, rid)['do'], 'none')
        self.assertEqual(self.of(rid)['outcome'], 'went-on')

    def test_one_held_and_another_hung(self):
        self.machine.supervisors['local_a']['holds'] = {'ordered': 'pause'}
        self.stopped()
        self.machine.add('local_b', project='beta')
        self.assertEqual(self.run_.begin(self.machine, self.plan('local_b'))['do'], 'stop')

    def test_one_attempt_in_course_on_the_machine(self):
        self.run_.begin(self.machine, self.plan())
        self.machine.add('local_b', project='beta')
        self.assertEqual(self.run_.begin(self.machine, self.plan('local_b')), {'do': 'none', 'why': 'another-first'})


if __name__ == '__main__':
    unittest.main()
