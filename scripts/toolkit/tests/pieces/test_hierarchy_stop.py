"""The end of a turn under the hierarchy (H16, H17, H24 of supervision-hierarchy).

Synthetic machine only, with a clock the tests move and no desktop notice: `notify` is a double.
"""
import importlib
import json
import os
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_hierarchy_findings import FindingsBase
from scripts.toolkit.tests.pieces.test_mission_progress import iso
from scripts.toolkit.tests.pieces.test_work_role import library

missions, watch, hook = (importlib.import_module(f'{library().__name__}.{name}')
                         for name in ('missions', 'mission_watch', 'hook'))

ROUND = 30                      # the minutes of `round_min` shipped


class StopBase(FindingsBase):
    def setUp(self):
        super().setUp()
        notice = mock.patch.object(watch.providers, 'notify', return_value=True)
        self.notify = notice.start()
        self.addCleanup(notice.stop)
        # the work session of the base project is carried by a parked mission, so nobody has to speak about it
        self.parked_work(self.carried('session', 'local_a', host=None, worktree=False))

    def parked_work(self, rec):
        """Set aside work that nobody asked for in words: an order set aside would be a finding (H46)."""
        self.change(rec, state='parked', source={'kind': 'backlog', 'ref': 'r'},
                    park={'by': 'hour', 'why': 'w', 'at': self.stamp(0), 'until': self.stamp(12 * 3600), 'times': 1})

    def stamp(self, seconds):
        return iso(self.now + seconds)

    def stop(self, session):
        return {'session_id': session, 'cwd': self.repo, 'hook_event_name': 'Stop'}

    def print_to_root(self, later=0):
        """What its watcher does: print the news and record it."""
        found = watch.news(self.key, self.now + later * 60)
        watch.mark(self.key, found, self.now + later * 60)
        return [one.text for one in found]

    def hold(self, later=0):
        with open(self.lock_file) as fh:
            owner = json.load(fh)
        return watch.stop_block(owner, 'local_sup', self.now + later * 60)

    def due(self):
        """A mission due to be ordered, already printed; nothing else is pending."""
        rec = self.idle(self.worker())
        self.parked_work(self.mission(slug='old', worktree=False, kind='support'))
        self.assertIn(f'MISSION {rec["id"]} due:order', self.print_to_root())
        return rec


class RootTest(StopBase):
    def test_what_was_never_printed_holds_nothing(self):
        self.idle(self.worker())
        self.assertEqual(self.hold(), '')

    def test_held_once_for_a_set_and_again_after_a_round(self):
        rec = self.due()
        text = self.hold()
        self.assertIn(f'MISSION {rec["id"]} due:order', text)
        self.assertEqual(self.hold(), '')
        self.assertEqual(self.hold(ROUND - 1), '')
        self.assertIn(rec['id'], self.hold(ROUND + 1))

    def test_attended_the_turn_ends(self):
        rec = self.due()
        self.change(rec, order={'at': None, 'until': self.stamp(1800), 'message': 'finish the export now'})
        self.assertEqual(self.hold(), '')

    def test_three_ignored_rounds_are_one_line_to_the_developer(self):
        rec = self.due()
        self.change(rec, goal='export the invoices')
        for round_ in range(2):
            self.assertTrue(self.hold(round_ * (ROUND + 1)))
        self.notify.assert_not_called()
        self.assertTrue(self.hold(2 * (ROUND + 1)))
        self.assertTrue(self.hold(3 * (ROUND + 1)))
        self.assertEqual(self.notify.call_count, 1)
        title, said = self.notify.call_args[0][:2]
        self.assertIn('demo', title)
        self.assertIn('export the invoices', said)
        self.assertNotIn('\n', said)

    def test_commits_are_held_once_and_then_settled(self):
        self.mission(slug='old', worktree=False)
        self.print_to_root()
        self.write(os.path.join(self.repo, 'src', 'a.py'), '3\n')
        self.commit('by hand')
        self.assertTrue(any(' commits ' in line for line in self.print_to_root(2)))
        self.assertIn('NOMISSION commits', self.hold(2))
        self.assertEqual(self.nomission(2), [])
        self.assertEqual(self.hold(ROUND + 3), '')

    def test_a_state_that_cannot_be_written_holds_nothing_and_is_logged(self):
        self.due()
        with mock.patch.object(watch.util, 'write_json_atomic', side_effect=OSError(30, 'read-only')), \
                mock.patch.object(watch.util, 'hook_log') as log:
            self.assertEqual(self.hold(), '')
        self.assertTrue(log.called)

    def test_a_store_that_cannot_be_read_holds_nothing(self):
        self.due()
        with mock.patch.object(watch.missions, 'all', side_effect=watch.missions.MissionError(5, 'unreadable')):
            self.assertEqual(self.hold(), '')

    def test_the_hook_holds_the_root(self):
        rec = self.due()
        with mock.patch.object(hook, 'wait_armed', return_value=True), \
                mock.patch.object(hook.lint, 'skill_newer', return_value=None), \
                mock.patch.object(hook.recycle_hook, 'skill_missing_after_clear', return_value=False), \
                mock.patch.object(hook.guard_report, 'report_block', return_value=''):
            out = hook.hook_decide(json.dumps(self.stop('cli-sup')))
        self.assertIn(f'MISSION {rec["id"]} due:order', json.loads(out)['reason'])


class PrecedenceTest(StopBase):
    """The line about missions never takes the place of another control of the end of a turn."""

    CONTROLS = (('developer', 'developer_block'), ('recycle_unseen', 'stop_block'), (None, 'paused_limit_block'),
                ('interrupted', 'cut_block'), ('waits', 'stop_block'), ('fairness', 'queue_block'),
                ('fairness', 'slot_block'), ('titles', 'stop_block'), ('recycle', 'role_text_block'),
                ('recycle', 'stop_block'), ('actions', 'stop_block'), ('rc', 'stop_block'), ('unshown', 'stop_block'),
                ('closable', 'closable_block'), ('cloud', 'cloud_block'), ('backlog', 'guard_block'),
                ('backlog', 'idle_block'), ('language', 'english_block'), ('guard_report', 'report_block'))

    def reason(self):
        with mock.patch.object(hook, 'wait_armed', return_value=True), \
                mock.patch.object(hook.lint, 'skill_newer', return_value=None), \
                mock.patch.object(hook.recycle_hook, 'skill_missing_after_clear', return_value=False):
            out = hook.hook_decide(json.dumps(self.stop('cli-sup')))
        return json.loads(out)['reason'] if out else ''

    def test_every_other_control_speaks_first(self):
        rec = self.due()
        for module, name in self.CONTROLS:
            holder = getattr(hook, module) if module else hook
            with self.subTest(control=f'{module}.{name}'), \
                    mock.patch.object(holder, name, return_value='the other control'):
                self.assertTrue(self.reason().startswith('the other control'))
        # none of those turns counted as holding the mission: it is still due once nothing else pends
        with mock.patch.object(hook.guard_report, 'report_block', return_value=''):
            self.assertIn(f'MISSION {rec["id"]} due:order', self.reason())

    def test_off_adds_nothing_to_the_end_of_a_turn_or_to_the_watcher(self):
        self.due()
        project = {'key': self.key, 'checkout': self.repo, 'subproject': None}
        self.assertTrue(watch.watches_as_root(project, 'local_sup'))
        with mock.patch.object(watch.settings, 'hierarchy_on', return_value=False):
            self.assertNotIn('MISSION', self.reason())
            self.assertFalse(watch.watches_as_root(project, 'local_sup'))


class ScopeTest(StopBase):
    """The supervisor of a scope `mkt`, whose own work is a mission."""

    def setUp(self):
        super().setUp()
        with open(self.lock_file) as fh:
            owner = json.load(fh)
        self.write(os.path.join(os.path.dirname(self.lock_file), f'{self.key}--mkt.json'),
                   dict(owner, key=f'{self.key}--mkt', subproject='mkt', session_id='local_mkt'))
        self.alive('cli-mkt', 'local_mkt')

    def mission_of_mkt(self, state):
        rec = self.change(self.mission(), scope='mkt', carrier={'kind': 'session', 'id': 'local_mkt', 'host': None})
        return rec if state == 'open' else self.change(rec, state=state)

    def turn(self, event='Stop'):
        out = hook.hook_decide(json.dumps(dict(self.stop('cli-mkt'), hook_event_name=event)))
        return json.loads(out) if out else None

    def test_whoever_ended_is_told_once_to_release_and_then_rests(self):
        self.mission_of_mkt('done')
        said = self.turn()['reason']
        self.assertIn('release', said)
        self.assertIn('--handover', said)
        self.assertNotIn('supervisor-lock wait', said)
        self.assertIsNone(self.turn())

    def test_its_start_does_not_tell_it_to_rearm(self):
        self.mission_of_mkt('done')
        context = self.turn('SessionStart')['hookSpecificOutput']['additionalContext']
        self.assertNotIn('supervisor-lock wait', context)
        self.assertIn('--handover', context)

    def test_a_live_one_is_held_as_before(self):
        self.mission_of_mkt('open')
        with mock.patch.object(hook.lint, 'skill_newer', return_value=None), \
                mock.patch.object(hook.recycle_hook, 'skill_missing_after_clear', return_value=False):
            self.assertIn('supervisor-lock wait', self.turn()['reason'])

    def test_off_gives_back_the_old_controls(self):
        self.mission_of_mkt('done')
        with mock.patch.object(watch.settings, 'hierarchy_on', return_value=False):
            with open(os.path.join(os.path.dirname(self.lock_file), f'{self.key}--mkt.json')) as fh:
                self.assertFalse(watch.ended(json.load(fh), 'local_mkt'))


if __name__ == '__main__':
    unittest.main()
