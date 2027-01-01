"""Refutation of «a questions session whose batch ended before its turn presents the next one»: it stays quiet with nothing to ask, and
is told once.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_refutation_next_batch -v   (from the repository root)
"""
from unittest import mock

from scripts.toolkit.tests.pieces import test_account_switch_owed_questions as owed
from scripts.toolkit.tests.pieces.test_resume_approval_batch import batches, ledger


class NextBatch(owed.OwedQuestionsTests):

    def listed(self):
        """Its batch is closed while it waits for its place."""
        sid = self.asker('q6', 'proj-6')
        self.first = self.old_batch('proj-6', 'work-a')
        self.tick()
        self.end('local_work-a')
        return sid

    def end(self, *targets):
        ledger.forget_pending(list(targets))
        batches.sync(now=self.now)

    def ticks(self, n=6):
        for _ in range(n):
            self.tick()

    def test_nothing_open_it_stays_quiet(self):
        sid = self.listed()
        self.ticks()
        self.assertNotIn(sid, self.sent)

    def test_the_second_one_ends_too_and_the_third_is_presented_once(self):
        sid = self.listed()
        second = self.old_batch('proj-6', 'work-b')
        self.mod.owed_questions(self.event)
        self.end('local_work-b')
        third = self.old_batch('proj-6', 'work-c')
        self.ticks()
        self.assertEqual(1, self.sent.count(sid))
        self.assertIn(third, self.texts[sid])
        for gone in (self.first, second):
            if gone != third:
                self.assertNotIn(gone, self.texts[sid])

    def test_the_second_one_ends_and_there_is_no_third(self):
        sid = self.listed()
        self.old_batch('proj-6', 'work-b')
        self.mod.owed_questions(self.event)
        self.end('local_work-b')
        self.ticks()
        self.assertNotIn(sid, self.sent)

    def test_a_batch_of_another_project_does_not_bring_it(self):
        sid = self.listed()
        self.old_batch('proj-7', 'work-b')
        self.ticks()
        self.assertNotIn(sid, self.sent)

    def test_archived_or_asleep_it_stays_quiet(self):
        sid = self.listed()
        self.old_batch('proj-6', 'work-b')
        real = self.mod.leave_alone
        with mock.patch.object(self.mod, 'leave_alone', lambda s, *a: s == sid or real(s, *a)):
            self.ticks()
        self.assertNotIn(sid, self.sent)

    def test_told_already_it_is_not_told_again(self):
        sid = self.asker('q6', 'proj-6')
        self.old_batch('proj-6', 'work-a')
        self.ticks()
        self.assertEqual(1, self.sent.count(sid))
        self.end('local_work-a')
        self.old_batch('proj-6', 'work-b')
        row = next(s for s in self.event['sessions'] if s['sessionId'] == sid)
        self.ticks(3)
        self.assertTrue(self.mod.settled(row, self.event['at']))


for name in [n for n in dir(NextBatch) if n.startswith('test_') and n not in vars(NextBatch)]:
    setattr(NextBatch, name, None)
