"""Refutation of «what the switch says of a session hides nothing that stops it later»: its supervisor hears of a limit or an error of
hours or days afterwards, and a git that is slow once does not end her watcher.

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


class GivenUp(effect.ByEffect):
    """Only its own cases: those of `ByEffect` run there."""

    def error(self, at, kind='invalid_request'):
        self.write(0, [{'type': 'assistant', 'timestamp': iso(at), 'isApiErrorMessage': True, 'error': kind,
                        'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': 'bad'}]}}])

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

    def test_one_that_worked_and_the_limit_stops_days_later(self):
        for late in (False, True):
            with self.subTest(late=late):
                self.fresh()
                owner = self.worked_since(late)
                self.error(NOW + 72 * HOUR - 10 * MIN, 'rate_limit')
                said, before = self.lines(owner, 72 * 60), len(self.notes)
                self.look(72 * 60 + 30)
                self.assertEqual([f'CUT {sid(0)} limit'], said, f'and he is told: {self.notes[before:]}')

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


class SlowGit(api.ApiErrorBase):

    def test_one_slow_answer_about_another_project_while_it_starts(self):
        """It only takes longer."""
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
