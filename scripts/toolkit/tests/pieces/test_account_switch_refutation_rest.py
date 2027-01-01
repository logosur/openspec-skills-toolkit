"""Refutation of what is left of the change once «who is told» is out: a record with a strange value in what the log said, or written by a
version that kept whom each supervisor was told of, and a questions session whose project he pauses while it waits for its place.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_refutation_rest -v   (from the repository root)
"""
import json
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces import test_account_switch_refutation_log_state as log_state
from scripts.toolkit.tests.pieces import test_account_switch_refutation_next_batch as next_batch
from scripts.toolkit.tests.pieces.test_account_switch_hard_cases import HOUR, NOW
from scripts.toolkit.tests.pieces.test_account_switch_refutation_recent import call, result
from scripts.toolkit.tests.pieces.test_account_switch_refutation_wakes import MIN, sid

STRANGE = (True, 'yes', [], {}, {'closed': None}, {'closed': []}, {'gone': None, 'closed': {}}, {'gone': 'x', 'closed': {}},
           {'gone': NOW, 'closed': {'local_other': None}}, {'gone': NOW, 'closed': {'local_other': 7}},
           {'gone': NOW, 'closed': {sid(0): ['x']}})


class Strange(log_state.Helpers):

    def put(self, **change):
        event = {**self.event(), **change}
        for end in ('', '.last-good'):
            with open(self.mod.EVENT + end, 'w') as fh:
                json.dump(event, fh)

    def late_record(self, **change):
        """Cut inside its turn at the switch; its record arrives twenty minutes later, with `change` in the record of the switch."""
        self.again()
        self.sends, self.trace = [], []
        self.notes.clear()
        self.use()
        self.make(0, False, [result(NOW - 3 * MIN), call(NOW - 2 * MIN)])
        arrive = self.hidden(0)
        self.closes(0, NOW - 2)
        self.closed()
        self.sends.clear()
        self.put(**change)
        self.passes(20 * MIN)
        arrive()
        self.passes(2 * HOUR)
        return self.sends

    @unittest.expectedFailure      # c9d5a32d; main passes
    def test_a_strange_value_in_what_the_log_said(self):
        for value in STRANGE:
            with self.subTest(value=value):
                self.assertEqual([sid(0)], self.late_record(log_read=value))

    def test_a_record_with_the_fields_of_the_part_that_is_out(self):
        given = {sid(0): {'at': NOW, 'told': True}}
        for change in ({'hers': given}, {'hers': 'x'}, {'hers': given, 'late_told_at': NOW, 'left_out': 'x'}, {'left_out': None}):
            with self.subTest(change):
                self.assertEqual([sid(0)], self.late_record(**change))


class PausedMeanwhile(next_batch.NextBatch):

    def pause(self):
        """He pauses its project: both readers of the mark, the switch and the supervision, see it."""
        marker = mock.Mock(paused_marker=lambda cwd: {'paused_at': self.iso(self.now)} if 'proj-6' in str(cwd) else None)
        from supervisor import providers
        for module in (self.mod, providers):
            patch = mock.patch.object(module, '_PAUSE', [marker])
            patch.start()
            self.addCleanup(patch.stop)

    @unittest.expectedFailure      # c9d5a32d; main passes
    def test_another_batch_of_a_project_he_paused_while_it_waited(self):
        """The batch it was listed for ended, so it was to stay quiet; a new one of a paused project does not bring it."""
        session = self.listed()
        self.pause()
        self.old_batch('proj-6', 'work-b')
        self.ticks()
        self.assertNotIn(session, self.sent)

    @unittest.expectedFailure      # as in main
    def test_the_same_batch_of_a_project_he_paused_while_it_waited(self):
        session = self.asker('q6', 'proj-6')
        self.old_batch('proj-6', 'work-a')
        self.tick()
        self.pause()
        self.ticks()
        self.assertNotIn(session, self.sent)


for case in (Strange, PausedMeanwhile):
    for name in [n for n in dir(case) if n.startswith('test_') and n not in vars(case)]:
        setattr(case, name, None)
del case


if __name__ == '__main__':
    unittest.main()
