"""Refutation of «a session the switch gave up is given to her as such, once, and he waits twenty minutes at most»: the event replaced
meanwhile, a wait nobody looks at, an error of days later, and the record another version left.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_refutation_given_up -v   (from the repository root)
"""
import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces import test_account_switch_refutation_by_effect as effect
from scripts.toolkit.tests.pieces import test_account_switch_refutation_recent as recent
from scripts.toolkit.tests.pieces import test_supervisor_lock as api
from scripts.toolkit.tests.pieces.test_account_switch_hard_cases import NOW, iso
from scripts.toolkit.tests.pieces.test_account_switch_refutation_wakes import HOUR, MIN, sid

SWITCH = f'CUT {sid(0)} switch'


class GivenUp(effect.ByEffect):
    """Only its own cases: those of `ByEffect` run there."""

    def error(self, at, kind='invalid_request'):
        self.write(0, [{'type': 'assistant', 'timestamp': iso(at), 'isApiErrorMessage': True, 'error': kind,
                        'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': 'bad'}]}}])

    def replaced(self, at):
        """Another switch is noticed then, to the same account: its record takes the place of this one."""
        event = self.event()
        new = {'id': 'next', 'at': at, 'from': event['from'], 'to': event['to'], 'sessions': [], 'woken': []}
        for path in (self.mod.EVENT, self.mod.EVENT + '.last-good'):
            with open(path, 'w') as fh:
                json.dump(new, fh)

    def test_the_event_is_replaced_within_the_wait(self):
        _, owner = self.start()
        self.assertEqual(0, self.look(50))
        self.replaced(NOW + 55 * MIN)
        self.clock(NOW + 56 * MIN)
        self.take('t2', False)
        said = [len(self.sends), self.look(60), self.look(90), self.look(200)], self.lines(owner, 201)
        self.assertTrue(said[0][0] > 2 or said[0][-1] or said[1], f'nobody hears of it: {said} {self.event()}')

    def test_nobody_looks_for_hours(self):
        """The machine slept: it wakes with the wait over."""
        _, owner = self.start()
        self.assertEqual([0, 1], [self.look(50), self.look(9 * 60)])
        self.assertEqual([SWITCH], self.lines(owner, 9 * 60 + 1))

    def test_a_census_that_always_fails(self):
        from supervisor import interrupted
        self.start()
        with mock.patch.object(interrupted, 'hers_to_hear', side_effect=OSError('broken')):
            self.assertEqual([0, 0, 1, 1], [self.look(at) for at in (50, 60, 71, 200)])

    @unittest.expectedFailure      # c4609468: he waits until the clock is back where it was
    def test_the_clock_goes_back_two_days_within_the_wait(self):
        self.start()
        self.assertEqual(0, self.look(50))
        looks = [self.look(at) for at in (50 - 2880, 80 - 2880, 600 - 2880)]
        self.assertEqual(1, looks[-1], looks)

    @unittest.expectedFailure      # c4609468: the switch hides the error, and nobody hears
    def test_an_error_of_three_days_later(self):
        """Her line was given, its pair is forgotten after two days, and then she writes to it and the API refuses."""
        from supervisor import interrupted
        _, owner = self.start()
        self.assertEqual([SWITCH], self.lines(owner, 45))
        self.assertEqual(0, self.look(46))
        self.clock(NOW + 72 * HOUR)
        interrupted.note_given('hers', ['local_other@1'], self.now)      # any other line given: the old pairs go
        self.error(NOW + 72 * HOUR - 10 * MIN)
        said = self.lines(owner, 72 * 60)
        self.assertEqual([f'CUT {sid(0)} api'], said, f'and he is told {self.look(72 * 60 + 30)} times')

    @unittest.expectedFailure      # c4609468: the switch hides the error; main told her
    def test_an_error_of_three_days_later_without_a_line_before(self):
        """Nobody supervised it then; now somebody does."""
        cwd = self.repo(self.cut())
        self.unanswered()
        owner = self.lock(cwd)
        self.error(NOW + 72 * HOUR - 10 * MIN)
        self.assertEqual([f'CUT {sid(0)} api'], self.lines(owner, 72 * 60))

    def worked_since(self, late):
        """It came back (he opened it) and worked; `late`: the switch had found it an hour late. Nobody had told her anything."""
        _, owner = self.start()
        if late:
            event = self.event()
            rows = (event.get('woken') or []) + event['sessions']
            event.update(found_late=[dict(rows[0], unproven=None)], sessions=[], woken=[])
            for path in (self.mod.EVENT, self.mod.EVENT + '.last-good'):
                with open(path, 'w') as fh:
                    json.dump(event, fh)
        self.write(0, [{'type': 'user', 'timestamp': iso(NOW + 48 * MIN), 'message': {'content': 'go on'}},
                       recent.block(NOW + 49 * MIN, 'text', 'end_turn')])
        self.assertEqual([], self.lines(owner, 50))
        return owner

    @unittest.expectedFailure      # c4609468: found late: she hears nothing; main told her `limit`
    def test_one_that_worked_and_the_limit_stops_days_later(self):
        for late in (False, True):
            with self.subTest(late=late):
                self.fresh()
                owner = self.worked_since(late)
                self.error(NOW + 72 * HOUR - 10 * MIN, 'rate_limit')
                said, before = self.lines(owner, 72 * 60), len(self.notes)
                self.look(72 * 60 + 30)
                self.assertEqual([f'CUT {sid(0)} limit'], said, f'and he is told: {self.notes[before:]}')

    @unittest.expectedFailure      # c4609468: found late: `switch` while there is no use, and nothing after; main told her `limit` then
    def test_one_that_worked_and_the_limit_stops_hours_later(self):
        """She can do nothing until there is use again: the line has to come then."""
        for late in (False, True):
            with self.subTest(late=late):
                self.fresh()
                owner = self.worked_since(late)
                self.error(NOW + 5 * HOUR, 'rate_limit')
                with mock.patch.dict(os.environ, SUPERVISOR_USAGE='no'):
                    early = self.lines(owner, 5 * 60 + 5)
                self.assertEqual(([], [f'CUT {sid(0)} limit']), (early, self.lines(owner, 8 * 60)))

    def fresh(self):
        self.again()
        self.sends, self.trace = [], []
        self.notes.clear()
        for name in ('cuts', 'holds'):
            shutil.rmtree(os.path.join(self.dirs['locks'], name), ignore_errors=True)

    def test_the_record_of_the_version_before(self):
        """The same pair without its mark: her line is given once more, and no more."""
        _, owner = self.start()
        folder = os.path.dirname(self.file(kind='cuts'))
        os.makedirs(folder, exist_ok=True)
        old = {f'local_{n}@{NOW - n}': NOW - n for n in range(500)}
        with open(self.file(kind='cuts'), 'w') as fh:
            json.dump(dict(old, **{f'{sid(0)}@{NOW}': NOW + 44 * MIN}), fh)
        self.assertEqual(([SWITCH], [], []), tuple(self.lines(owner, at) for at in (45, 46, 24 * 60)))

    def test_a_hold_then_she_is_gone_then_back(self):
        cwd, _ = self.start()
        path = self.file(kind='holds')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as fh:
            json.dump({sid(0): {'reason': 'x', 'until': iso(NOW + 11 * HOUR), 'until_epoch': NOW + 11 * HOUR}}, fh)
        self.assertEqual(0, self.look(50))
        os.remove(self.file())
        self.assertEqual(1, self.look(55))
        self.lock(cwd)
        self.assertEqual([1, 1, 1], [self.look(at) for at in (60, 300, 12 * 60)])


class SlowGit(api.ApiErrorBase):

    @unittest.expectedFailure      # c4609468: exit 1 with a traceback; main only took longer
    def test_one_slow_answer_about_another_project_while_it_starts(self):
        """The first census of the watcher is outside what puts up with a silent git."""
        self.take_lock()
        other = self.repo('elsewhere')
        self.session('local_other', 'cli-other', other, 'elsewhere', [self.said(900)])
        folder = os.path.join(self.tmp, 'slow')
        os.makedirs(folder)
        with open(os.path.join(folder, 'git'), 'w') as fh:
            fh.write(f'#!/bin/sh\ncase "$*" in *elsewhere*) [ -e {folder}/once ] || {{ touch {folder}/once; sleep 6; }};; esac\n'
                     f'exec {shutil.which("git")} "$@"\n')
        os.chmod(os.path.join(folder, 'git'), 0o755)
        said = subprocess.run([sys.executable, api.ENTRY, 'wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--interval', '0.1',
                               '--timeout', '1', '--all-idle-after', '0'], capture_output=True, text=True,
                              env=dict(self.env, PATH=folder + ':' + os.environ['PATH']), cwd=self.tmp)
        self.assertTrue(os.path.exists(os.path.join(folder, 'once')))
        self.assertEqual((0, 'TIMEOUT 1s'), (said.returncode, said.stdout.strip()), said.stderr[-300:])


for name in [n for n in dir(effect.ByEffect) if n.startswith('test_')]:
    setattr(GivenUp, name, None)
del name

if __name__ == '__main__':
    unittest.main()
