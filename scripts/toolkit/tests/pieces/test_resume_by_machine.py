"""With `decided_by: "machine"` no stopped session is ever a question for the developer (change resume-by-machine): an expensive
wake goes, or waits for use or for its turn; his refusals and what sleeps by his order stay as they were.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_resume_by_machine -v   (from the repository root)

The same synthetic world as the end to end of the approval: the real command, the real ask-queue and the real sender gate.
"""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_asleep_by_order import declare
from scripts.toolkit.tests.pieces.test_resume_approval import HOUR, NOW, iso
from scripts.toolkit.tests.pieces.test_resume_approval_batch import ASK_QUEUE
from scripts.toolkit.tests.pieces.test_resume_approval_end_to_end import OPUS, RealPieces

import resume_batch as batches   # noqa: E402
import resume_ledger as ledger   # noqa: E402

BIG = 250000
PACE = {'burst_tokens': 600000, 'burst_window_min': 5}
WEEK_ONLY = {'seven_day': {'utilization': 83, 'resets_at': iso(NOW + 40 * HOUR)}}


def load_switch():
    path = os.path.join(os.path.dirname(ASK_QUEUE), 'account-switch')
    spec = importlib.util.spec_from_loader('switch_words', importlib.machinery.SourceFileLoader('switch_words', path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ByMachine(RealPieces):

    def setUp(self):
        super().setUp()
        self.log = self.notifier()
        self.machine()

    def machine(self, **more):
        self.set_piece({'decided_by': 'machine', **PACE, **more})

    def use(self, **windows):
        os.environ['SUPERVISOR_ACCOUNT_SWITCH'] = self.fake_account_switch('org-seed', usage=windows or WEEK_ONLY)

    def stopped(self, cli, ctx=BIG):
        return self.seed_stopped(cli, ctx, model=OPUS, cwd=self.project('proj-e2e'))

    def wake(self, target, at=NOW, source='revive', **more):
        return self.admit_row(source, target, at, **more)

    def admit_row(self, source, target, at, **more):
        row = self.verdict_of(ledger.admit(source, [target], text='texto', now=at, **more), target)
        batches.sync(now=at)
        return row

    def no_question(self):
        self.assertEqual([], [i for i in self.queue_items('proj-e2e') if i['status'] in ('open', 'asked')])
        self.assertEqual({}, ledger.pending())
        self.assertEqual({}, batches.open_batches())
        self.assertEqual([], self.notified(self.log))

    def refuses(self, target, *words):
        reason = self.send(target)['permissionDecisionReason']
        for word in words:
            self.assertIn(word, reason)
        for word in ('visto bueno', 'esperando su decisión', 'sesión de preguntas de'):
            self.assertNotIn(word, reason)
        return reason


class NothingIsAsked(ByMachine):

    def test_a_long_session_goes(self):
        target = self.stopped('cli-long')
        self.assertEqual('GRANT below threshold', self.wake(target, peek=True)['verdict'])
        self.assertIsNone(self.send(target))
        self.no_question()

    def test_six_in_ten_minutes_go_without_a_window_to_empty(self):
        self.use()
        targets = [self.stopped(f'cli-{n}') for n in range(6)]
        self.assertEqual({'GRANT below threshold'}, {self.wake(t, NOW + n * 120)['verdict'] for n, t in enumerate(targets)})
        self.no_question()

    def test_six_in_ten_minutes_go_a_few_at_a_time_where_they_could_empty_the_window(self):
        waiting, rounds = [self.stopped(f'cli-{n}') for n in range(6)], []
        for minute in range(0, 11, 2):
            at = NOW + minute * 60
            row = {t: self.wake(t, at) for t in waiting}
            gone = [t for t in waiting if row[t]['verdict'].startswith('GRANT')]
            self.assertEqual({'pace'} if len(gone) < len(waiting) else set(), {r['rule'] for t, r in row.items() if t not in gone})
            waiting = [t for t in waiting if t not in gone]
            rounds.append(len(gone))
            self.no_question()
        self.assertEqual([2, 0, 0, 2, 0, 0], rounds)     # the next two, from the minute 11
        self.assertEqual(2, len(waiting))

    def test_one_that_is_larger_than_the_pace_goes(self):
        self.assertEqual('GRANT below threshold', self.wake(self.stopped('cli-huge', 900000))['verdict'])
        self.no_question()

    def test_an_unknown_cost_goes(self):
        self.registry('cli-unknown', cwd=self.project('proj-e2e'), status='idle')
        path = self.transcript('cli-unknown', [{'type': 'user', 'timestamp': iso(NOW - 5 * HOUR), 'message': {'content': 'x'}}],
                               cwd=self.project('proj-e2e'), mtime=NOW - 5 * HOUR)
        self.backdate(path, NOW - 5 * HOUR)
        row = self.wake('local_cli-unknown')
        self.assertIsNone(row['tokens'])
        self.assertEqual('GRANT below threshold', row['verdict'])
        self.no_question()

    def test_his_decisions_cannot_be_read(self):
        refused, other = self.stopped('cli-no'), self.stopped('cli-other')
        ledger.record_decision(refused, 'deny', at=NOW - 60)
        self.assertEqual('DENIED', self.wake(refused)['verdict'])
        for name in os.listdir(self.dirs['piece']):
            if name.startswith('approvals.json'):
                with open(os.path.join(self.dirs['piece'], name), 'w') as fh:
                    fh.write('{broken')
        self.assertEqual('GRANT below threshold', self.wake(other, NOW + 60)['verdict'])
        self.assertEqual('DENIED', self.wake(refused, NOW + 60)['verdict'])
        self.assertEqual({}, ledger.pending())
        self.assertEqual([], [i for i in self.queue_items('proj-e2e') if i['status'] == 'open'])

    def test_the_ones_he_was_being_asked_about_stop_being_a_question(self):
        self.set_piece({})
        target = self.waiting('proj-e2e', 'cli-old')
        batches.sync(now=NOW)
        self.assertEqual(1, len([i for i in self.queue_items('proj-e2e') if i['status'] == 'open']))
        self.machine()
        os.remove(self.log)
        batches.sync(now=NOW + 60)
        self.no_question()
        self.assertEqual('GRANT below threshold', self.wake(target, NOW + 60)['verdict'])


class WaitsForUse(ByMachine):

    def test_nothing_goes_into_an_account_without_use_and_nobody_is_asked(self):
        target = self.stopped('cli-long')
        for windows in ({'five_hour': {'utilization': 100, 'resets_at': iso(NOW + 2 * HOUR)}},
                        {'five_hour': {'utilization': 93, 'resets_at': iso(NOW + 2 * HOUR)}},
                        {'seven_day': {'utilization': 100, 'resets_at': iso(NOW + 9 * HOUR)}}):
            with self.subTest(windows):
                self.use(**windows)
                row = self.wake(target)
                self.assertEqual(('WAIT approval', 'hold'), (row['verdict'], row['rule']))
                self.assertGreater(row['until'], NOW)
                self.refuses(target, 'sale sola a las', 'desde lo que hay en disco', 'No preguntes al desarrollador')
                self.no_question()
        self.use(five_hour={'utilization': 100, 'resets_at': iso(NOW - 60)})
        self.assertEqual('GRANT below threshold', self.wake(target)['verdict'])


class StaysAsHeOrdered(ByMachine):

    def test_what_he_refused(self):
        target = self.stopped('cli-no')
        ledger.record_decision(target, 'deny', at=NOW - 60)
        self.assertEqual('DENIED', self.wake(target)['verdict'])
        self.refuses(target, 'ya la rechazó', 'desde lo que hay en disco')

    def test_what_sleeps_by_his_order(self):
        declare(self.project('proj-e2e'), ['*'])
        target = self.stopped('cli-asleep')
        self.assertEqual(('DENIED', 'asleep'), tuple(self.wake(target)[k] for k in ('verdict', 'rule')))
        self.refuses(target, 'duerme por orden del desarrollador', 'No la despiertes')


class NobodyNeedsItAwake(ByMachine):

    def useless(self, target, *words, source='revive'):
        row = self.wake(target, source=source)
        self.assertEqual(('DENIED', 'useless'), (row['verdict'], row['rule']))
        self.no_question()
        if source == 'gate':
            self.refuses(target, 'no hace falta despertarla', *words)

    def test_an_archived_one(self):
        self.app_record('local_cli-gone', 'proj-e2e', cliSessionId='cli-gone', isArchived=True)
        self.useless(self.stopped('cli-gone'), 'está archivada', source='gate')

    def test_a_helper_of_a_kind_that_is_off_on_a_large_machine(self):
        """The order says off; the size of the machine has nothing to say."""
        target = self.stopped('cli-reports')
        os.makedirs(os.path.join(self.dirs['locks'], 'locks'), exist_ok=True)
        with open(os.path.join(self.dirs['locks'], 'locks', 'k.json'), 'w') as fh:
            json.dump({'key': 'k', 'session_id': 'local_boss', 'reports': target, 'checkout': self.project('proj-e2e')}, fh)
        with open(os.path.join(self.dirs['config'], 'supervision.json'), 'w') as fh:
            json.dump({'message_exceptions': [], 'reports_sessions': 'off'}, fh)
        with mock.patch.dict(os.environ, TOOLKIT_MACHINE_RAM_GIB='128', TOOLKIT_MACHINE_THREADS='64'):
            self.useless(target, 'apagada', source='gate')

    def test_a_questions_session_with_nothing_to_show(self):
        target = 'local_questions'
        self.seed_stopped('cli-local_questions', BIG, host=target, cwd=self.project('proj-e2e'))
        self.useless(target, 'no hay ninguna que enseñar', source='gate')
        self.assertEqual(2, self.add_resume().returncode, 'no session can ask him about a resume by hand')
        self.no_question()
        self.set_piece({})
        self.assertEqual(0, self.add_resume().returncode)
        self.machine()
        self.assertEqual('GRANT below threshold', self.wake(target)['verdict'])

    def add_resume(self):
        return subprocess.run([sys.executable, ASK_QUEUE, 'add', '--project', self.project('proj-e2e'), '--question', '¿Sí?',
                               '--default', 'No', '--why', 'x', '--blocks', 'nada', '--key', 'k', '--resume'], capture_output=True)

    def test_a_finished_one(self):
        target = self.stopped('cli-done')
        os.makedirs(os.path.join(self.dirs['locks'], 'closable'), exist_ok=True)
        with open(os.path.join(self.dirs['locks'], 'closable', 'k.json'), 'w') as fh:
            json.dump({'time': NOW - 60, 'closable': [{'id': target, 'reason': 'terminada'}], 'cut': []}, fh)
        self.useless(target)
        self.assertIsNone(self.send(target), 'a message with new work still reaches it')


class WhatTheSwitchSays(ByMachine):

    def test_no_line_of_an_account_switch_waits_for_him(self):
        switch = load_switch()
        row = {'sessionId': 'local_x'}
        for more, asks in (({}, False), ({'decided_by': 'him'}, True)):
            self.set_piece({'decided_by': 'machine', **more})
            self.assertEqual(asks, 'visto bueno' in switch.approval_words(row), more)
            self.assertEqual(asks, switch.pass_off_words() is not None, more)


if __name__ == '__main__':
    unittest.main()
