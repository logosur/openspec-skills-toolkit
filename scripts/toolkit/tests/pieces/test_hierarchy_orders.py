"""An order of the developer that is not done stays in sight (H46 of supervision-hierarchy): what set it aside and how
long its branch has not moved. `mission park` writes the record; whether a pause still holds is said by
`mission_progress.park_due`.

Synthetic machine only, with a clock the tests move.
"""
import json
import os
import time
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_hierarchy_findings import FindingsBase, missions, watch
from scripts.toolkit.tests.pieces.test_mission_progress import iso


class OrdersBase(FindingsBase):
    def orders(self, later=0):
        return [line for line in self.lines(later) if line.startswith('ORDER')]

    def parked(self, by='hour', minutes=60):
        """A parked order with the record `mission park` writes."""
        park = {'by': by, 'why': 'behind the release', 'at': iso(self.now), 'times': 1}
        if by == 'hour':
            park['until'] = iso(self.now + minutes * 60)
        elif by == 'words':
            park['words'] = 'leave it for next week'
        return self.mission(state='parked', park=park if by else None)

    def committed(self, minutes_ago):
        """The branch of the mission, whose last commit is that old."""
        when = f'@{int(self.now - minutes_ago * 60)} +0000'
        with mock.patch.dict(self.env, {'GIT_COMMITTER_DATE': when, 'GIT_AUTHOR_DATE': when}):
            self.write(os.path.join(self.tree, 'part.txt'), f'{minutes_ago}\n')
            self.commit('a part', cwd=self.tree)

    def aged(self, rec, minutes):
        """Opened and last moved that long ago."""
        old = iso(self.now - minutes * 60)
        return self.change(rec, opened=old, progress=dict(rec['progress'], at=old, tip=None))


class SetAsideTest(OrdersBase):
    def test_a_pause_inside_its_hour_says_nothing(self):
        self.parked()
        self.assertEqual(self.orders(), [])

    def test_it_is_a_finding_when_the_hour_passes(self):
        rec = self.parked()
        line = self.orders(later=61)
        self.assertEqual([one.split(':')[0] for one in line], [f'ORDER {rec["id"]} set aside'])
        self.assertIn('behind the release', line[0])

    def test_his_words_hold_it_whatever_its_age(self):
        self.committed(600)
        self.parked('words')
        self.assertEqual(self.orders(later=600), [])

    def test_parked_with_nothing_but_a_reason(self):
        rec = self.parked(by=None)
        self.assertEqual([one.split(':')[0] for one in self.orders()], [f'ORDER {rec["id"]} set aside'])

    def test_a_mission_that_is_no_order_of_his_stays_quiet(self):
        rec = self.parked()
        self.change(rec, source={'kind': 'backlog', 'ref': 'x'})
        self.assertEqual(self.orders(later=61), [])

    def test_the_report_to_him_names_it_with_its_reason_and_hour(self):
        self.parked()
        said = watch.with_minutes({'key': self.key, 'checkout': self.repo}, 'write the report')
        until = time.strftime('%H:%M', time.localtime(self.now + 3600))
        self.assertIn('Apartado de lo que pediste', said)
        self.assertIn(f'«g»: behind the release (se retoma a las {until})', said)

    def test_the_passed_hour_holds_the_end_of_a_turn(self):
        self.parked()
        later = self.now + 61 * 60
        watch.mark(self.key, watch.news(self.key, later), later)
        with open(self.lock_file) as fh:
            owner = json.load(fh)
        self.assertIn('set aside', watch.stop_block(owner, 'local_sup', later))


class IdleTest(OrdersBase):
    def test_a_branch_without_a_commit_is_idle_whatever_was_typed(self):
        self.committed(200)
        rec = self.aged(self.carried('session', 'local_w', host=None), 300)
        self.change(rec, wait={'kind': 'third', 'id': 'them', 'until': iso(self.now + 3600), 'at': iso(self.now)})
        sha = self.git('rev-parse', '--short', 'fix/y').strip()
        when = time.strftime('%H:%M', time.localtime(self.now - 200 * 60))
        self.assertEqual(self.orders(), [f'ORDER {rec["id"]} idle 200 min: último commit {sha} a las {when}'])

    def test_a_commit_inside_the_time_says_nothing_and_closes_it(self):
        self.committed(200)
        self.aged(self.carried('session', 'local_w', host=None), 300)
        self.assertEqual(len(self.orders()), 1)
        self.committed(5)
        self.assertEqual(self.orders(), [])

    def test_an_order_just_opened_on_an_old_branch_is_not_idle(self):
        self.committed(600)
        self.mission()
        self.assertEqual(self.orders(), [])
        self.assertEqual(len(self.orders(later=121)), 1)

    def test_parked_until_an_hour_is_still_counted(self):
        self.committed(200)
        rec = self.aged(self.parked(minutes=600), 300)
        self.assertEqual([line.split()[:3] for line in self.orders()], [['ORDER', rec['id'], 'idle']])

    def test_without_a_branch_the_last_progress_counts(self):
        rec = self.aged(self.mission(worktree=False), 130)
        when = time.strftime('%H:%M', time.localtime(self.now - 130 * 60))
        self.assertEqual(self.orders(), [f'ORDER {rec["id"]} idle 130 min: sin avance en disco desde las {when}'])

    def test_an_order_without_any_date_is_unknown_and_never_a_number(self):
        for opened, progress in ((None, None), ('soon', ''), ('1970-01-01T00:00:00+00:00', '1970-01-01T00:02:00+00:00')):
            rec = self.mission(worktree=False)
            self.change(rec, opened=opened, progress={'print': '', 'at': progress})
            said = [line for line in self.lines() if rec['id'] in line and not line.startswith('MISSION')]
            self.assertEqual(said, [f'ORDER {rec["id"]} idle unknown since when: nada suyo en disco tiene fecha; mira qué hay '
                                    'hecho y déjalo escrito en su misión'], (opened, progress))
            os.remove(missions.path_of(self.key, rec['id']))

    def test_one_date_is_enough_to_count_from_it(self):
        rec = self.aged(self.mission(worktree=False), 130)
        self.change(rec, opened=None)
        self.assertIn(f'ORDER {rec["id"]} idle 130 min', self.orders()[0])


if __name__ == '__main__':
    unittest.main()
