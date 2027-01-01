"""What the waking task, the timer and the command get from the recovery (R1, R5, R6, R8; design D6, D7, D10)."""
import argparse
import contextlib
import io
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_recovery_attempt import MIN, NOW, AttemptBase, Machine, module


class TaskMachine(Machine):
    def __init__(self):
        super().__init__()
        self.listed = []
        self.unproven = None
        self.tried = {}

    def rows(self):
        return self.listed

    def not_proven(self, project):
        return self.unproven

    def row(self, session, reason='quiet'):
        return {'format': 1, 'app_session': session, 'project': self.supervisors[session]['project'], 'reason': reason}


class RunBase(AttemptBase):
    def setUp(self):
        super().setUp()
        self.machine = TaskMachine()
        self.machine.add('local_a')
        self.machine.listed = [self.machine.row('local_a')]
        self.config = {'mode': 'on'}
        patch = mock.patch.object(module('recovery.run'), 'config', side_effect=lambda: self.config)
        patch.start()
        self.addCleanup(patch.stop)

    def attempts(self):
        return self.record.load()['attempts']


class TaskTest(RunBase):
    def test_a_hung_supervisor_gets_one_attempt(self):
        found = self.run_.for_task(self.machine)
        self.assertEqual([(one['session'], one['do']) for one in found], [('local_a', 'begin')])
        self.assertIn(f'recover {found[0]["id"]} --begin', found[0]['command'])
        self.assertEqual([one['id'] for one in self.run_.for_task(self.machine)], [found[0]['id']])
        self.assertEqual(len(self.attempts()), 1)

    def test_rows_that_are_not_of_silence_and_a_list_that_cannot_be_read(self):
        self.machine.listed = [self.machine.row('local_a', reason) for reason in ('dead', 'no-watcher', 'approval')]
        self.assertEqual(self.run_.for_task(self.machine), [])
        self.machine.listed = None
        self.assertEqual(self.run_.for_task(self.machine), [])
        self.assertEqual(self.attempts(), {})
        self.assertIn('could not be read', self.record.load()['last']['why'])

    def test_look_writes_what_it_would_do_and_gives_nothing(self):
        for config, unproven in (({'mode': 'look'}, None), ({'mode': 'nonsense'}, None), ({}, None),
                                 ({'mode': 'on'}, 'the probe has not passed')):
            with self.subTest(config=config, unproven=unproven):
                self.config, self.machine.unproven = config, unproven
                self.assertEqual(self.run_.for_task(self.machine), [])
                self.assertEqual(self.record.load()['looked']['local_a']['finding'], 'hung')
                self.assertEqual(self.attempts(), {})
        self.config, self.machine.unproven = {'mode': 'look', 'on': ['alpha']}, None
        self.assertEqual(len(self.run_.for_task(self.machine)), 1)

    def test_off_wins_over_the_list(self):
        self.config = {'mode': 'off', 'on': ['alpha']}
        self.assertEqual(self.run_.for_task(self.machine), [])
        self.assertNotIn('looked', self.record.load())

    def test_what_is_owed_goes_even_when_switched_off(self):
        self.machine.supervisors['local_a']['holds'] = {'usage': False}
        rid, _ = self.stopped()
        self.machine.supervisors['local_a']['holds'] = {}
        self.config = {'mode': 'off'}
        found = self.run_.for_task(self.machine)
        self.assertEqual([(one['id'], one['do']) for one in found], [(rid, 'send')])

    def test_three_hung_at_once_give_one(self):
        for session, project in (('local_b', 'beta'), ('local_c', 'gamma')):
            self.machine.add(session, project=project)
        self.machine.listed = [self.machine.row(one) for one in ('local_a', 'local_b', 'local_c')]
        self.assertEqual(len(self.run_.for_task(self.machine)), 1)

    def test_a_finding_for_the_owner_is_told_once(self):
        self.machine.supervisors['local_a']['facts'] = {'person': 'dialog'}
        self.assertEqual(self.run_.for_task(self.machine), [])
        self.run_.for_task(self.machine)
        self.assertEqual(len(self.machine.notices), 1)
        self.assertIn('waits for you', self.machine.notices[0][1])

    def test_the_fourth_of_a_day_is_not_made(self):
        with self.record.locked() as data:
            for hours in (6, 4, 2):
                rid = self.record.add(data, {'session': 'local_a', 'project': 'alpha', 'at': NOW - hours * 3600})
                data['attempts'][rid].update(step='ended', outcome='recovered')
        self.assertEqual(self.run_.for_task(self.machine), [])
        self.assertIn('no more attempts', self.machine.notices[-1][1])
        self.run_.rearm(self.machine, 'alpha')
        self.assertEqual(len(self.run_.for_task(self.machine)), 1)


class TimerTest(RunBase):
    def test_the_owner_hears_of_what_is_not_recovered_once(self):
        self.machine.listed = [dict(self.machine.row('local_a'), last_step={'at': int(NOW - 46 * MIN)}, told=[])]
        self.run_.for_timer(self.machine)
        self.run_.for_timer(self.machine)
        self.assertEqual([text for _title, text in self.machine.notices if 'not proven' in text].__len__(), 1)

    def test_an_attempt_without_a_row_is_still_told_of(self):
        rid = self.run_.for_task(self.machine)[0]['id']
        self.run_.begin(self.machine, rid)
        self.machine.listed = None                                   # the machine cannot be read
        self.machine.time += 31 * MIN                                # last step 16 + 31 = 47 min ago
        self.run_.for_timer(self.machine)
        self.run_.for_timer(self.machine)
        self.assertEqual(sum('not proven' in text for _title, text in self.machine.notices), 1)

    def test_not_said_twice_when_the_inventory_told_it(self):
        self.machine.listed = [dict(self.machine.row('local_a'), last_step={'at': int(NOW - 46 * MIN)},
                                    told=[{'party': 'owner', 'at': int(NOW)}])]   # as `inventory --hung --json` gives it
        self.run_.for_timer(self.machine)
        self.assertEqual(self.machine.notices, [])

    def test_a_row_only_its_supervisor_was_told_of_still_reaches_him(self):
        self.machine.listed = [dict(self.machine.row('local_a'), last_step={'at': int(NOW - 46 * MIN)},
                                    told=[{'party': 'supervisor', 'at': int(NOW)}])]
        self.run_.for_timer(self.machine)
        self.assertEqual(len(self.machine.notices), 1)

    def test_a_notice_is_repeated_until_proven_or_acknowledged(self):
        self.machine.supervisors['local_a']['facts'] = {'person': 'dialog'}
        self.run_.for_task(self.machine)
        self.machine.time += 239 * MIN
        self.run_.for_timer(self.machine)
        self.assertEqual(len(self.machine.notices), 1)
        self.machine.time += 2 * MIN
        self.run_.for_timer(self.machine)
        self.assertEqual(len(self.machine.notices), 2)
        self.run_.ack('alpha')
        self.machine.time += 300 * MIN
        self.run_.for_timer(self.machine)
        self.assertEqual(len(self.machine.notices), 2)

    def test_still_is_told_and_a_result_that_comes_later_closes_it(self):
        rid, _ = self.stopped()
        self.machine.deliver('local_a', self.of(rid)['digest'])
        self.machine.listed = []
        self.machine.time += 9 * MIN
        self.run_.for_timer(self.machine)
        self.assertEqual(self.of(rid)['outcome'], 'still')
        self.assertIn('has not moved', self.machine.notices[-1][1])
        self.machine.supervisors['local_a']['success'] = {'product_at': self.machine.time}
        self.run_.for_timer(self.machine)
        self.assertEqual(self.of(rid)['outcome'], 'recovered')
        self.assertEqual(self.record.load()['notices'], {})


    def test_a_project_is_named_by_its_folder_or_its_path(self):
        self.machine.add('local_p', project='/repo/beta')['facts'] = {'person': 'dialog'}
        self.machine.listed = [self.machine.row('local_p')]
        self.run_.for_task(self.machine)
        self.run_.rearm(self.machine, 'beta')
        self.assertEqual(self.record.load()['notices'], {})
        self.assertIn('/repo/beta', self.record.load()['rearmed'])


class CommandTest(RunBase):
    def command(self, **given):
        args = argparse.Namespace(**dict({'id': None, 'begin': False, 'answer': None, 'prove': False, 'show': False,
                                          'list': False, 'keep': None, 'ack': None, 'rearm': None, 'order': None}, **given))
        out = io.StringIO()
        code = 0
        with mock.patch.object(module('recovery.facts'), 'Machine', return_value=self.machine), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                self.run_.cmd_recover(args)
            except SystemExit as leaving:
                code = leaving.code
        return code, out.getvalue()

    def test_begin_answer_show_and_list(self):
        rid = self.run_.for_task(self.machine)[0]['id']
        self.assertEqual(self.command(id=rid, begin=True), (0, 'STOP local_a\n'))
        self.machine.stop('local_a')
        code, out = self.command(id=rid, answer='Stopped the session.')
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith('SEND local_a\n'))
        self.assertIn('take a census', out)
        self.assertIn('build.py', self.command(id=rid, show=True)[1])
        self.assertIn(f'{rid} local_a alpha sent', self.command(list=True)[1])

    def test_what_is_refused_says_why(self):
        self.assertEqual(self.command(id='r-none', begin=True), (0, 'NONE not-planned\n'))
        self.assertNotEqual(self.command(begin=True)[0], 0)

    def test_the_orders_of_the_owner_take_his_words(self):
        with mock.patch.object(module('recovery.run'), 'owner_said', return_value=False):
            self.assertNotEqual(self.command(ack='alpha', order='seen')[0], 0)
            self.assertNotEqual(self.command(rearm='alpha', order='again')[0], 0)
        with mock.patch.object(module('recovery.run'), 'owner_said', return_value=True):
            self.assertEqual(self.command(ack='alpha', order='seen')[0], 0)
            self.assertEqual(self.command(rearm='alpha', order='again')[0], 0)
        self.assertNotEqual(self.command(ack='alpha')[0], 0)

    def test_a_helper_left_behind_is_kept(self):
        self.assertEqual(self.command(keep='helper-1')[0], 0)
        self.assertEqual(self.record.load()['kept'], ['helper-1'])

    def test_the_command_is_in_supervisor_lock(self):
        parser = module('cli').build_parser()
        args = parser.parse_args(['recover', 'r-1', '--answer', 'x'])
        self.assertEqual((args.id, args.answer), ('r-1', 'x'))


if __name__ == '__main__':
    unittest.main()
