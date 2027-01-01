"""R3, R4, R5, R6 and R8 of proportionate-effort: `mission budget`, its four exits and who may record them.

Synthetic machine only.
"""
import contextlib
import importlib
import io
import os
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_effort_measure import EffortBase, effort
from scripts.toolkit.tests.pieces.test_mission_progress import iso
from scripts.toolkit.tests.pieces.test_work_role import library

missions, command, signing, mission_clock = (importlib.import_module(f'{library().__name__}.{name}')
                              for name in ('missions', 'mission_cmd', 'signing', 'mission_clock'))
ASKED = ['--needed', 'yes', '--elsewhere', 'no', '--cheaper', 'no', '--if-stopped', 'the export is lost']


class ExitBase(EffortBase):
    def run_(self, *argv, session='cli-sup', agent='', code=0):
        """One command as the hook sees it and as the session runs it."""
        signing.note({'session_id': session, 'agent_id': agent,
                      'tool_input': {'command': 'supervisor-lock mission ' + ' '.join(argv)}})
        out = io.StringIO()
        with mock.patch.dict(os.environ, {'CLAUDE_CODE_SESSION_ID': session, 'CLAUDE_CODE_HOST_SESSION_ID': ''}), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            got = command.main([*argv, '--dir', self.repo])
        self.assertEqual(got or 0, code, f'{argv}\n{out.getvalue()}')
        return out.getvalue()

    def over(self, **budget):
        return self.budgeted(self.worker(), **budget)

    def decide(self, rec, exit_, *extra, **kwargs):
        return self.run_('budget', rec['id'], '--decide', exit_, *ASKED, *extra, **kwargs)

    def budget(self, rec):
        return self.get(rec)['budget']


class ExitTest(ExitBase):
    def test_cut_starts_the_budget_again_with_what_is_left(self):
        rec = self.over()
        self.decide(rec, 'cut', '--drops', 'the second format', '--minutes', '60', code=3)
        self.decide(rec, 'cut', '--drops', 'the second format', '--minutes', '20')
        budget = self.budget(rec)
        self.assertEqual((budget['minutes'], budget['first']['minutes']), (20, 45))
        self.assertEqual((budget['exits'][0]['decide'], budget['exits'][0]['if_stopped']), ('cut', 'the export is lost'))

    def test_justified_once_with_a_datum_that_exists(self):
        rec = self.over()
        for datum in ((), ('--datum', 'it is going well'), ('--datum', 'commit:0000000'), ('--datum', 'file:nowhere')):
            self.decide(rec, 'justified', *datum, code=3)
        self.decide(rec, 'justified', '--datum', 'commit:HEAD')
        self.assertEqual(self.budget(rec)['minutes'], 45)
        self.assertIn('justified once', self.decide(rec, 'justified', '--datum', 'commit:HEAD', code=3))

    def test_a_cheaper_way_is_not_justified(self):
        rec = self.over()
        self.run_('budget', rec['id'], '--decide', 'justified', '--needed', 'yes', '--elsewhere', 'no', '--cheaper',
                  'one script does it', '--if-stopped', 'little', '--datum', 'commit:HEAD', code=3)

    def test_replaced_with_no_order_before(self):
        rec = self.over()
        self.decide(rec, 'replace')
        self.assertIsNone(self.get(rec)['carrier'])

    def test_enough_is_refused_while_the_finish_is_missing(self):
        rec = self.over()
        self.assertIn('integration', self.decide(rec, 'enough', code=6))
        with mock.patch.object(command.mission_progress, 'missing', return_value=[]):
            self.decide(rec, 'enough', '--noted', 'the rare case')
        done = self.get(rec)
        self.assertEqual((done['state'], done['budget']['exits'][0]['noted']), ('done', 'the rare case'))
        self.assertIn('spent', done['budget'])

    def test_high_damage_is_not_lowered_by_an_exit(self):
        rec = self.over(damage='high', check='full')
        self.decide(rec, 'cut', '--drops', 'one page', '--minutes', '10', '--check', 'touched', code=3)
        self.decide(rec, 'cut', '--drops', 'the backup before it', '--minutes', '10', code=3)

    def test_the_carrier_neither_decides_nor_raises_and_may_lower(self):
        rec = self.over(check='full', damage='low')
        self.assertIn('the root decides', self.decide(rec, 'justified', '--datum', 'commit:HEAD', session='cli-w', code=3))
        self.assertIn('only the root', self.run_('budget', rec['id'], '--raise', '--minutes', '90', '--why', 'more',
                                                 session='cli-w', code=3))
        self.run_('budget', rec['id'], '--lower', '--minutes', '90', '--why', 'more', session='cli-w', code=3)
        self.run_('budget', rec['id'], '--lower', '--check', 'touched', '--why', 'one module', session='cli-w')
        self.assertEqual((self.budget(rec)['check'], self.budget(rec)['from']), ('touched', 'carrier cli-w: one module'))
        self.run_('budget', rec['id'], '--raise', '--minutes', '90', '--why', 'a second part')
        self.assertEqual(self.budget(rec)['minutes'], 90)

    def test_a_task_is_decided_by_the_carrier_and_kept(self):
        rec = self.over()
        self.decide(rec, 'cut', '--task', 'a1', '--drops', 'the rest', session='cli-w')
        self.assertEqual(self.budget(rec)['tasks']['a1']['decide'], 'cut')

    def test_the_root_is_justified_only_by_another(self):
        argv = ['budget', 'root', '--decide', 'justified', *ASKED, '--datum', 'commit:HEAD']
        self.run_(*argv, code=3)
        self.run_(*argv, agent='a9')
        self.assertGreater(effort.load(self.key)['root_until'], self.now)

    def test_shown_in_the_record_and_in_the_report(self):
        rec = self.over()
        self.assertIn('Budget: 45 min', self.run_('show', rec['id']))
        self.assertIn('spent:', self.run_('budget', rec['id']))
        self.assertIn('of 45 min', '\n'.join(mission_clock.report_lines(self.key, self.now)))

    def test_done_keeps_what_was_spent(self):
        rec = self.over()
        with mock.patch.object(command.mission_progress, 'missing', return_value=[]):
            self.run_('done', rec['id'], session='cli-w')
        budget = self.budget(rec)
        self.assertEqual((budget['size'], sorted(budget['spent'])), ('small', ['at', 'minutes', 'tokens']))


if __name__ == '__main__':
    unittest.main()
