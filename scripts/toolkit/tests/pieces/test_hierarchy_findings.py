"""What the watcher of the root finds (H7, H8, H16, H20, H39, H42, H44 of supervision-hierarchy).

Synthetic machine only, with a clock the tests move: they look "now", and then some minutes later.
"""
import contextlib
import importlib
import io
import json
import os
import sys
import time
import types
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_carriers import CarrierBase
from scripts.toolkit.tests.pieces.test_mission_progress import iso
from scripts.toolkit.tests.pieces.test_work_role import library

missions, watch, census = (importlib.import_module(f'{library().__name__}.{name}')
                           for name in ('missions', 'mission_watch', 'census'))


class FindingsBase(CarrierBase):
    def setUp(self):
        super().setUp()
        # an author the machine exports would replace the one these commits are given
        for name in [name for name in self.env if name.startswith(('GIT_AUTHOR_', 'GIT_COMMITTER_'))]:
            del self.env[name]
            os.environ.pop(name, None)
        self.now = time.time()
        os.makedirs(os.path.join(self.repo, 'openspec', 'changes'), exist_ok=True)

    def lines(self, later=0):
        """The lines of what the root would find `later` minutes from now."""
        return [one.text for one in watch.findings(self.key, self.now + later * 60)]

    def of(self, rec, later=0):
        """The steps of the ladder for a mission; the lines of its clock and of its order have their own."""
        return [line for line in self.lines(later) if rec['id'] in line and not line.startswith(('CLOCK', 'ORDER'))]

    def nomission(self, later=0):
        return [line for line in self.lines(later) if line.startswith('NOMISSION')]

    def change(self, rec, **fields):
        return missions.update(self.key, rec['id'], lambda one: one.update(fields))

    def idle(self, rec, minutes=61):
        return missions.update(self.key, rec['id'], lambda one: one['progress'].update(at=iso(self.now - minutes * 60)))

    def transcript(self, cli, ago_s=3600, text='working'):
        """A session's own transcript, last written `ago_s` seconds ago."""
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(self.now - ago_s))
        path = os.path.join(self.env['SUPERVISOR_PROJECTS_DIR'], 'demo', f'{cli}.jsonl')
        self.write(path, json.dumps({'type': 'assistant', 'timestamp': stamp,
                                     'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': text}]}}) + '\n')
        os.utime(path, (self.now - ago_s, self.now - ago_s))
        return path

    def worker(self, **fields):
        """A support mission that an open session with a process carries, inside its deadline."""
        self.alive('cli-w', 'local_w')
        self.transcript('cli-w', ago_s=30)
        return self.carried('session', 'local_w', host=None, **fields)


class LadderTest(FindingsBase):
    def test_inside_its_deadline_nothing_is_said(self):
        rec = self.worker()
        self.assertEqual(self.of(rec), [])

    def test_order_then_replace(self):
        rec = self.idle(self.worker())
        self.assertEqual(self.of(rec), [f'MISSION {rec["id"]} due:order'])
        self.change(rec, order={'at': iso(self.now), 'until': iso(self.now + 1800), 'message': 'finish the export now'})
        self.assertEqual(self.of(rec, 5), [])
        self.assertEqual(self.of(rec, 31), [f'MISSION {rec["id"]} due:replace'])

    def test_a_commit_starts_the_deadline_again(self):
        rec = self.idle(self.worker())
        self.of(rec)                                # the watcher records the print it starts from
        rec = self.change(rec, order={'at': iso(self.now), 'until': iso(self.now + 1800), 'message': 'finish it today'})
        self.write(os.path.join(self.tree, 'src', 'new.py'), 'x = 1\n')
        self.commit('work', cwd=self.tree)
        self.assertEqual(self.of(rec, 5), [])
        self.assertIsNone(self.get(rec)['order']['until'])

    def test_a_carrier_that_ended_is_replaced_with_no_order_before(self):
        rec = self.carried()
        self.subagent('a1', ended=True)
        self.assertEqual(self.of(rec), [f'MISSION {rec["id"]} due:replace'])

    def test_an_archived_session_is_replaced(self):
        rec = self.worker()
        with mock.patch.object(watch.carriers, '_app_record', return_value={'cliSessionId': 'cli-w', 'isArchived': True}):
            self.assertEqual(self.of(rec), [f'MISSION {rec["id"]} due:replace'])

    def test_a_mission_nobody_carries_is_due_a_carrier_after_its_deadline(self):
        rec = self.mission()
        self.assertEqual(self.of(rec), [])
        self.assertEqual(self.of(rec, 61), [f'MISSION {rec["id"]} due:replace'])

    def test_a_new_carrier_is_not_due_for_the_silence_before_it(self):
        rec = self.idle(self.mission(), 300)
        self.change(rec, past_carriers=[{'kind': 'session', 'id': 'local_old', 'host': None, 'until': iso(self.now - 60)}])
        self.transcript('cli-b', ago_s=6 * 3600)    # an old session takes it over and has not written yet
        missions.update(self.key, rec['id'], lambda one: missions.set_carrier(one, 'session', 'cli-b'))
        self.assertEqual(self.of(rec), [])
        self.assertEqual(len(self.of(rec, 61)), 1)

    def test_a_launch_nobody_started_in_a_minute(self):
        rec = self.mission()
        missions.update(self.key, rec['id'], lambda one: missions.set_pending(one, 'toolu_9', host='cli-sup', now=self.now))
        self.assertEqual(self.of(rec), [])
        self.assertEqual(self.of(rec, 61 / 60), [f'MISSION {rec["id"]} due:replace'])

    def test_a_recorded_wait_holds_it_and_once_past_it_is_said_at_once(self):
        rec = self.worker()
        self.change(rec, wait={'kind': 'third', 'id': 'provider', 'until': iso(self.now + 7200), 'at': iso(self.now)})
        self.idle(rec, 90)
        self.assertEqual(self.of(rec), [])
        self.assertEqual(self.of(rec, 121), [f'MISSION {rec["id"]} due:order'])

    def test_a_session_that_is_expensive_to_wake_is_replaced_from_disk(self):
        rec = self.idle(self.carried('session', 'local_q', host=None))
        self.transcript('local_q', ago_s=30)
        self.assertEqual(self.of(rec), [f'MISSION {rec["id"]} due:order'])
        with self.assertRaises(missions.MissionError):
            watch.mission_cmd._step_replace(self.key, self.get(rec))
        with mock.patch.object(watch, 'costly', return_value=True):
            self.assertEqual(self.of(rec), [f'MISSION {rec["id"]} due:replace'])
            with contextlib.redirect_stdout(io.StringIO()):
                watch.mission_cmd._step_replace(self.key, self.get(rec))       # the command takes what the finding says
        self.assertIsNone(self.get(rec)['carrier'])

    def test_one_that_waits_for_the_approval_of_its_resume_is_expensive(self):
        ledger = watch._resume()[0]
        with mock.patch.object(ledger, 'pending', return_value={'local_q': {}}):
            self.assertTrue(watch.costly('local_q', self.now))
        with mock.patch.object(ledger, 'pending', return_value={}):
            self.assertFalse(watch.costly('local_q', self.now))

    def test_the_developer_is_writing_there(self):
        rec = self.idle(self.carried('session', 'cli-a', host=None))
        self.typed(session='cli-a', ago_s=300)
        self.assertEqual(self.of(rec), [])
        self.assertEqual(len(self.of(rec, 30)), 1)

    def test_everything_proved_on_disk_and_nobody_on_it(self):
        rec = self.carried()
        self.subagent('a1', ended=True)
        with mock.patch.object(watch.mission_progress, 'missing', return_value=[]):
            self.assertEqual(self.of(rec), [f'MISSION {rec["id"]} done'])


class EndedTest(FindingsBase):
    def test_done_until_it_is_closed_and_its_rest_when_due(self):
        rec = self.mission(state='done')
        self.assertEqual(self.of(rec), [f'MISSION {rec["id"]} done'])
        rest = {'what': 'the store review', 'who': 'the store', 'mission': None, 'class': 'third', 'moved': 0,
                'confirmed': True, 'next': iso(self.now + 3600)}
        self.change(rec, remaining=rest)
        missions.update(self.key, rec['id'], lambda one: (one.update(state='closed'), one['history'].append(
            {'at': iso(self.now), 'what': 'why closed', 'why': 'its rest is on record'})))
        self.assertEqual(self.of(rec), [])
        self.assertEqual(self.of(rec, 61), [f'MISSION {rec["id"]} rest «the store review» (the store)'])

    def test_a_third_party_nobody_confirmed_is_still_the_root_s_work(self):
        rest = {'what': 'the store review', 'who': 'the store', 'mission': None, 'class': 'third', 'moved': 0,
                'where': 'the console', 'confirmed': False, 'next': iso(self.now + 3600)}
        rec = self.change(self.mission(state='done'), remaining=rest)
        self.assertIn(f'MISSION {rec["id"]} rest «the store review» (the store), not confirmed', self.of(rec))
        self.change(rec, remaining=dict(rest, confirmed=True))
        self.assertEqual(self.of(rec), [f'MISSION {rec["id"]} done'])

    def test_a_parked_mission_says_nothing(self):
        rec = self.mission(state='parked')
        self.assertEqual(self.of(rec, 600), [])


class NobodySpecifiedTest(FindingsBase):
    def test_a_session_nobody_gave_a_mission(self):
        self.alive('cli-a', 'local_a')
        self.assertIn('NOMISSION session local_a', self.nomission())
        self.assertNotIn('NOMISSION session local_sup', self.nomission())
        self.carried('session', 'local_a', host=None)
        self.assertNotIn('NOMISSION session local_a', self.nomission())

    def test_the_session_in_which_he_is_writing_is_left_alone(self):
        self.alive('cli-a', 'local_a')
        self.typed(session='cli-a', ago_s=60)
        self.assertNotIn('NOMISSION session local_a', self.nomission())

    def test_an_approved_resume_that_nobody_delivered(self):
        owed = [{'target': 'local_q', 'key': self.key}, {'target': 'local_r', 'key': None}]
        with mock.patch.object(watch._resume()[0], 'undelivered', return_value=owed) as asked:
            self.assertEqual([line for line in self.nomission() if 'approval' in line], ['NOMISSION approval local_q'])
        self.assertEqual(asked.call_args.kwargs['after_s'], 30 * 60)

    def test_open_changes_nobody_carries_in_one_line(self):
        self.prepare(self.repo, 'two')
        self.prepare(self.repo, 'rest')
        self.prepare(self.repo, 'kept')
        parked = next(item for item in watch.backlog.backlog_items(self.repo) if item['id'] == 'rest')
        self.write(watch.backlog.backlog_path(self.key),
                   {'rest': {'digest': parked['digest'], 'until': self.now + 86400, 'kind': 'later', 'why': 'later'}})
        self.mission(slug='kept', worktree=False)
        self.assertEqual([line for line in self.nomission() if ' changes ' in line], ['NOMISSION changes old, two'])

    def test_an_unusable_record_is_said_and_hides_what_it_might_carry(self):
        self.write(missions.path_of(self.key, 'm-broken'), '{')
        lines = self.nomission()
        self.assertIn('NOMISSION records m-broken', lines)
        self.assertEqual([line for line in lines if ' changes ' in line], [])

    def test_commits_that_no_mission_explains(self):
        self.assertEqual([line for line in self.nomission() if ' commits ' in line], [])
        self.write(os.path.join(self.tree, 'src', 'b.py'), '2\n')
        self.commit('of the mission', cwd=self.tree)
        self.mission(kind='support')
        self.git('merge', '-q', '--no-ff', '-m', 'merge', 'fix/y')
        self.write(os.path.join(self.repo, 'src', 'a.py'), '3\n')
        self.commit('by hand')
        sha = self.git('rev-parse', '--short=8', 'HEAD').strip()
        self.assertEqual([line for line in self.nomission() if ' commits ' in line], [f'NOMISSION commits {sha}..{sha} by t'])
        found = [one for one in watch.findings(self.key, self.now) if one.kind == 'NOMISSION']
        watch.settle(self.key, found, self.now)
        self.assertEqual([line for line in self.nomission() if ' commits ' in line], [])

    def test_the_commits_of_a_deleted_branch_are_those_of_its_kept_tip(self):
        self.nomission()
        self.write(os.path.join(self.tree, 'src', 'b.py'), '2\n')
        self.commit('of the mission', cwd=self.tree)
        rec = self.mission()
        missions.update(self.key, rec['id'], lambda one: one['progress'].update(tip=self.git('rev-parse', 'fix/y').strip()))
        self.git('merge', '-q', '--no-ff', '-m', 'merge', 'fix/y')
        self.git('worktree', 'remove', '--force', self.tree)
        self.git('branch', '-q', '-D', 'fix/y')
        self.assertEqual([line for line in self.nomission() if ' commits ' in line], [])

    def test_callers_that_could_not_be_read(self):
        gate = types.ModuleType(f'{library().__name__}.root_gate')
        gate.unknown_callers = lambda key, since: 2
        with mock.patch.dict(sys.modules, {gate.__name__: gate}), \
                mock.patch.object(library(), 'root_gate', gate, create=True):
            self.assertIn('NOMISSION callers 2', self.nomission())

    def test_the_lock_of_a_scope_with_no_session_and_no_mission(self):
        with open(self.lock_file) as fh:
            owner = json.load(fh)
        self.write(os.path.join(os.path.dirname(self.lock_file), f'{self.key}--mkt.json'),
                   dict(owner, key=f'{self.key}--mkt', subproject='mkt', session_id='local_gone'))
        self.assertIn('NOMISSION lock mkt', self.nomission())


class LeftOutTest(FindingsBase):
    def test_asleep_by_order(self):
        rec = self.idle(self.worker())
        with mock.patch.object(watch, '_asleep_entries', return_value={'local_w'}):
            self.assertEqual(self.of(rec), [])
            self.assertNotIn('NOMISSION session local_w', self.lines())
            self.assertEqual(watch.left_out(self.key), 'LEFT OUT local_w: asleep by order')

    def test_a_paused_project_and_a_hierarchy_that_is_off(self):
        self.alive('cli-a', 'local_a')
        with mock.patch.object(watch.providers, 'pause_of', return_value={'paused_at': 'today'}):
            self.assertEqual(self.lines(), [])
        with mock.patch.object(watch.settings, 'hierarchy_on', return_value=False):
            self.assertEqual(self.lines(), [])

    def test_an_episode_of_the_reserve_mode_only_silences_a_project_subject_to_it(self):
        self.alive('cli-a', 'local_a')
        for episode, silent in (({'episode': 4}, True), (None, False)):
            with mock.patch.object(watch.providers, 'fallback_of', return_value=episode) as asked:
                self.assertEqual(self.lines() == [], silent)
                self.assertEqual(asked.call_args.kwargs, {'project': self.repo})

    def test_no_lock(self):
        os.remove(self.lock_file)
        self.assertEqual(self.lines(), [])


class ToldTest(FindingsBase):
    def news(self, later=0):
        found = watch.news(self.key, self.now + later * 60)
        watch.mark(self.key, found, self.now + later * 60)
        return [one.text for one in found if one.kind == 'MISSION']

    def test_once_for_the_same_facts_and_again_for_the_next_step(self):
        rec = self.idle(self.worker())
        self.assertEqual(self.news(), [f'MISSION {rec["id"]} due:order'])
        self.assertEqual(self.news(1), [])
        self.change(rec, order={'at': iso(self.now), 'until': iso(self.now + 600), 'message': 'finish it today'})
        self.assertEqual(self.news(2), [])
        self.assertEqual(self.news(11), [f'MISSION {rec["id"]} due:replace'])
        self.assertEqual(self.news(12), [])

    def test_the_list_of_changes_again_only_when_it_changes(self):
        def changes():
            found = watch.news(self.key, self.now)
            watch.mark(self.key, found, self.now)
            return [one.text for one in found if ' changes ' in one.text]
        self.assertEqual(changes(), ['NOMISSION changes old'])
        self.assertEqual(changes(), [])
        self.prepare(self.repo, 'two')
        self.assertEqual(changes(), ['NOMISSION changes old, two'])

    def test_not_told_until_printed(self):
        rec = self.idle(self.worker())
        first = watch.news(self.key, self.now)
        self.assertEqual(watch.news(self.key, self.now), first)
        self.assertIn(rec['id'], ' '.join(one.text for one in first))

    def test_a_state_that_cannot_be_written_says_nothing_and_is_logged(self):
        self.idle(self.worker())
        with mock.patch.object(watch.util, 'write_json_atomic', side_effect=OSError(30, 'read-only')), \
                mock.patch.object(watch.util, 'hook_log') as log:
            self.assertEqual(watch.news(self.key, self.now), [])
        self.assertTrue(log.called)


if __name__ == '__main__':
    unittest.main()
