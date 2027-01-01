"""The record of a mission and its legal transitions (H4, H13 of supervision-hierarchy; design D3).

A synthetic supervision home; the writers that must not step on each other are real processes."""
import fcntl
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_supervised_skills_gate import LIB
from scripts.toolkit.tests.pieces.test_work_role import library

missions = importlib.import_module(library().__name__ + '.missions')

KEY = 'demo-00000000'
ORDER = {'kind': 'order', 'ref': 'message 1'}
PREAMBLE = ('import sys; sys.path.insert(0, sys.argv[1]); from supervisor import missions as m\n'
            f'KEY = {KEY!r}\n')


class RecordBase(unittest.TestCase):
    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp(prefix='missions-'))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.env = dict(os.environ, SUPERVISOR_LOCK_HOME=self.home)
        patch = mock.patch.dict(os.environ, {'SUPERVISOR_LOCK_HOME': self.home})
        patch.start()
        self.addCleanup(patch.stop)

    def open(self, **changes):
        args = dict(goal='export of invoices', source=ORDER, finish=['tasks', 'integration'], kind='feature',
                    owner='root', slug='export-invoices')
        args.update(changes)
        return missions.open_(KEY, **args)

    def path(self, mission):
        return os.path.join(self.home, 'missions', KEY, mission['id'] + '.json')

    def bytes_of(self, mission):
        with open(self.path(mission), 'rb') as fh:
            return fh.read()

    def refused(self, code, fn, *args, **kwargs):
        with self.assertRaises(missions.MissionError) as caught:
            fn(*args, **kwargs)
        self.assertEqual(caught.exception.code, code, caught.exception.text)
        return caught.exception.text

    def process(self, script, *args):
        return subprocess.Popen([sys.executable, '-c', PREAMBLE + script, LIB, *args], env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


class OpenTest(RecordBase):
    def test_a_mission_is_written_with_everything_the_command_fills_in(self):
        made = self.open()
        with open(self.path(made)) as fh:
            self.assertEqual(json.load(fh), made)
        self.assertRegex(made['id'], r'^m-[0-9a-f]{8}$')
        self.assertEqual((made['key'], made['state'], made['owner'], made['scope'], made['slug']),
                         (KEY, 'open', 'root', 'main', 'export-invoices'))
        self.assertEqual((made['carrier'], made['past_carriers'], made['wait'], made['remaining']), (None, [], None, None))
        self.assertEqual(made['order'], {'at': None, 'until': None, 'message': None})
        self.assertEqual(made['progress'], {'print': '', 'at': made['opened']})
        self.assertEqual([one['what'] for one in made['history']], ['open'])
        self.assertEqual(missions.get(KEY, made['id']), made)
        self.assertEqual(missions.all(KEY), [made])

    def test_goal_source_and_finish_are_required(self):
        for changes, field in (({'goal': '  '}, 'goal'), ({'source': None}, 'source'),
                               ({'source': {'kind': 'hunch', 'ref': 'x'}}, 'source'),
                               ({'source': {'kind': 'order', 'ref': ' '}}, 'source'), ({'finish': []}, 'finish'),
                               ({'finish': ['look into it']}, 'finish'), ({'finish': ['file:']}, 'finish'),
                               ({'kind': 'task'}, 'kind'), ({'owner': ''}, 'owner'), ({'slug': '../x'}, 'slug'),
                               ({'kind': 'support', 'slug': None, 'finish': ['tasks']}, 'slug')):
            with self.subTest(changes=changes):
                self.assertIn(field, self.refused(2, self.open, **changes))
        self.assertEqual(missions.all(KEY), [])

    def test_a_question_needs_no_finish_and_a_support_mission_names_what_to_look_at(self):
        self.assertEqual(self.open(kind='answer', finish=[], slug=None)['finish'], [])
        made = self.open(kind='support', finish=['file:docs/audit.md', 'commit'], slug=None)
        self.assertEqual(made['finish'], ['file:docs/audit.md', 'commit'])

    def test_a_key_is_one_folder_name(self):
        for key in ('', '..', 'a/b'):
            with self.subTest(key=key):
                self.refused(2, missions.all, key)

    def test_the_same_change_has_one_open_mission(self):
        first = self.open()
        self.assertIn(first['id'], self.refused(3, self.open))
        missions.update(KEY, first['id'], lambda rec: rec.update(state='closed'))
        second = self.open()
        # nor by opening the first one again
        self.assertIn(second['id'], self.refused(3, missions.update, KEY, first['id'],
                                                 lambda rec: rec.update(state='open')))
        self.assertEqual(missions.get(KEY, first['id'])['state'], 'closed')


class TransitionTest(RecordBase):
    LEGAL = {'open': {'done', 'closed', 'parked'}, 'done': {'open', 'closed'}, 'parked': {'open', 'closed'},
             'closed': {'open'}}

    def test_only_the_legal_moves_are_written(self):
        for start, allowed in self.LEGAL.items():
            for end in ('open', 'done', 'closed', 'parked', 'gone'):
                if end == start:
                    continue
                with self.subTest(start=start, end=end):
                    made = self.open(slug=None, kind='support', finish=['commit'])
                    if start != 'open':
                        missions.update(KEY, made['id'], lambda rec, s=start: rec.update(state=s))
                    before = self.bytes_of(made)
                    move = lambda rec, e=end: rec.update(state=e)
                    if end in allowed:
                        after = missions.update(KEY, made['id'], move)
                        self.assertEqual(after['state'], end)
                        self.assertEqual((after['history'][-1]['what'], after['history'][-1]['from']), (end, start))
                    else:
                        self.refused(3, missions.update, KEY, made['id'], move)
                        self.assertEqual(self.bytes_of(made), before)

    def test_what_identifies_a_mission_does_not_change(self):
        made = self.open()
        for field, value in (('id', 'm-other'), ('key', 'other'), ('kind', 'answer'), ('version', 9)):
            with self.subTest(field=field):
                self.refused(3, missions.update, KEY, made['id'], lambda rec: rec.update({field: value}))

    def test_a_change_that_fails_or_changes_nothing_writes_nothing(self):
        made = self.open()
        before, stamp = self.bytes_of(made), os.stat(self.path(made)).st_mtime_ns

        def broken(rec):
            rec['goal'] = 'half done'
            raise RuntimeError('boom')
        with self.assertRaises(RuntimeError):
            missions.update(KEY, made['id'], broken)
        missions.update(KEY, made['id'], lambda rec: None)
        self.assertEqual((self.bytes_of(made), os.stat(self.path(made)).st_mtime_ns), (before, stamp))

    def test_there_is_nothing_to_update_without_a_record(self):
        for one in ('m-00000000', '../../x', ''):
            with self.subTest(id=one):
                self.assertIsNone(missions.get(KEY, one))
                self.refused(2, missions.update, KEY, one, lambda rec: None)


class CarrierTest(RecordBase):
    def carry(self, mission, kind, one, **where):
        return missions.update(KEY, mission['id'], lambda rec: missions.set_carrier(rec, kind, one, **where))

    def launch(self, mission, one, **extra):
        return missions.update(KEY, mission['id'], lambda rec: missions.set_pending(rec, one, **extra))

    def test_one_live_carrier_and_the_former_ones_are_kept(self):
        made = self.open()
        self.assertEqual((made['repo'], made['worktree'], made['branch'], made['brief'], made['pending']),
                         (None, None, None, None, None))
        self.assertIsNone(missions.carrier_of(made))
        made = missions.update(KEY, made['id'], lambda rec: rec.update(worktree='/w', branch='feature/x'))
        made = self.carry(made, 'subagent', 'toolu_1', host='local_root')
        self.assertEqual(missions.for_launch(KEY, 'toolu_1')['id'], made['id'])
        self.assertIsNone(missions.for_session(KEY, 'toolu_1'))
        self.refused(3, self.carry, made, 'subagent', 'toolu_2')
        # nor by writing the field by hand: the former one would be lost
        self.refused(3, missions.update, KEY, made['id'],
                     lambda rec: rec.update(carrier={'kind': 'session', 'id': 'local_b'}))
        made = missions.update(KEY, made['id'], missions.drop_carrier)
        self.assertIsNone(missions.carrier_of(made))
        self.assertIsNone(missions.for_launch(KEY, 'toolu_1'))
        self.assertEqual([one['id'] for one in made['past_carriers']], ['toolu_1'])
        made = self.carry(made, 'session', 'local_b')
        self.assertEqual(missions.for_session(KEY, 'local_b')['id'], made['id'])
        # the workplace is the mission's, whoever carries it
        self.assertEqual((made['worktree'], made['branch']), ('/w', 'feature/x'))

    def test_a_launch_is_pending_until_it_is_promoted_or_a_minute_passes_without_metadata(self):
        made = self.open()
        made = self.launch(made, 'toolu_1', host='local_root', now=1000.0)
        self.assertEqual(missions.pending_of(made)['id'], 'toolu_1')
        self.assertIsNone(missions.carrier_of(made))
        self.assertEqual(missions.for_launch(KEY, 'toolu_1')['id'], made['id'])    # its first call comes before promotion
        self.assertFalse(missions.pending_expired(made, now=1059.0))
        self.assertIn('toolu_1', self.refused(3, self.launch, made, 'toolu_2', started=False, now=1059.0))
        self.assertTrue(missions.pending_expired(made, now=1061.0))
        # age alone frees nothing: a subagent that only reads has made no call, and may well be working
        before = self.bytes_of(made)
        for started in (True, None):
            with self.subTest(started=started):
                self.refused(3, self.launch, made, 'toolu_2', started=started, now=1061.0)
        self.assertEqual(self.bytes_of(made), before)
        made = self.launch(made, 'toolu_2', started=False, now=1061.0)
        self.assertIsNone(missions.for_launch(KEY, 'toolu_1'))
        made = self.carry(made, 'subagent', 'toolu_2')
        self.assertEqual((made['pending'], made['carrier']['id']), (None, 'toolu_2'))

    def test_a_launch_over_a_carrier_needs_proof_that_it_is_gone(self):
        made = self.carry(self.open(), 'session', 'local_b')
        before = self.bytes_of(made)
        self.assertIn('alive', self.refused(3, self.launch, made, 'toolu_1', alive=True))
        self.assertIn('cannot be told', self.refused(3, self.launch, made, 'toolu_1', alive=None))
        self.refused(3, self.launch, made, 'toolu_1')     # saying nothing is not saying that it is gone
        self.assertEqual(self.bytes_of(made), before)
        made = self.launch(made, 'toolu_1', alive=False)
        self.assertIsNone(made['carrier'])
        self.assertEqual((made['pending']['id'], [one['id'] for one in made['past_carriers']]), ('toolu_1', ['local_b']))

    def test_a_clock_that_goes_back_does_not_keep_a_launch_pending_for_ever(self):
        made = self.launch(self.open(), 'toolu_1', now=100000.0)
        self.assertTrue(missions.pending_expired(made, now=50000.0))
        self.assertEqual(self.launch(made, 'toolu_2', started=False, now=50000.0)['pending']['id'], 'toolu_2')

    def test_a_mission_that_is_not_open_takes_no_carrier(self):
        made = self.open()
        missions.update(KEY, made['id'], lambda rec: rec.update(state='closed'))
        self.assertIn('closed', self.refused(3, self.carry, made, 'session', 'local_b'))
        self.assertIn('closed', self.refused(3, self.launch, made, 'toolu_1'))

    def test_a_carrier_says_what_it_is(self):
        made = self.open()
        self.refused(2, self.carry, made, 'thread', 'local_b')
        self.refused(2, self.carry, made, 'session', '')
        self.refused(2, self.launch, made, '')

    def test_the_open_mission_of_a_session_comes_first(self):
        old = self.open()
        self.carry(old, 'session', 'local_b')
        missions.update(KEY, old['id'], lambda rec: rec.update(state='closed'))
        new = self.open(slug='other')
        self.carry(new, 'session', 'local_b')
        self.assertEqual(missions.for_session(KEY, 'local_b')['id'], new['id'])
        self.assertIsNone(missions.for_session(KEY, ''))
        self.assertIsNone(missions.for_session(KEY, None))

    def test_a_folder_of_a_worktree_finds_its_mission(self):
        outer, inner = os.path.join(self.home, 'repo'), os.path.join(self.home, 'repo', 'trees', 'x')
        os.makedirs(os.path.join(inner, 'src'))
        os.makedirs(os.path.join(outer, '.git'))
        with open(os.path.join(inner, '.git'), 'w') as fh:
            fh.write('gitdir: ' + os.path.join(outer, '.git', 'worktrees', 'x'))
        made = self.open()
        missions.update(KEY, made['id'], lambda rec: rec.update(worktree=inner))
        link = os.path.join(self.home, 'link')
        os.symlink(inner, link)
        for path in (inner, os.path.join(inner, 'src'), os.path.join(inner, 'src', 'new.py'), link):
            with self.subTest(path=path):
                self.assertEqual(missions.for_worktree(KEY, path)['id'], made['id'])
        for path in (outer, inner + '-other', '', None):
            with self.subTest(path=path):
                self.assertIsNone(missions.for_worktree(KEY, path))
        # a nested checkout is not the worktree that holds it
        missions.update(KEY, made['id'], lambda rec: rec.update(worktree=outer))
        self.assertIsNone(missions.for_worktree(KEY, os.path.join(inner, 'src')))


class StoreTest(RecordBase):
    def test_twenty_writers_of_one_mission_lose_nothing(self):
        made = self.open()
        script = ('m.update(KEY, sys.argv[2], lambda r: r.setdefault("notes", []).append(sys.argv[3]))\n')
        runs = [self.process(script, made['id'], str(n)) for n in range(20)]
        for run in runs:
            self.assertEqual((run.communicate(timeout=60)[1], run.returncode), ('', 0))
        self.assertEqual(sorted(missions.get(KEY, made['id'])['notes'], key=int), [str(n) for n in range(20)])

    def test_two_processes_cannot_open_the_same_change(self):
        script = ('try:\n'
                  '    m.open_(KEY, goal="g", source={"kind": "order", "ref": "r"}, finish=["tasks"], kind="feature",\n'
                  '            owner="root", slug="same")\n'
                  'except m.MissionError as exc:\n'
                  '    sys.exit(exc.code)\n')
        runs = [self.process(script) for _ in range(8)]
        codes = []
        for run in runs:
            self.assertEqual(run.communicate(timeout=60)[1], '')
            codes.append(run.returncode)
        self.assertEqual(sorted(codes), [0] + [3] * 7)
        self.assertEqual(len(missions.all(KEY)), 1)

    def test_a_crash_between_write_and_rename_leaves_the_record_as_it_was(self):
        made = self.open()
        before = self.bytes_of(made)
        script = ('import os\n'
                  'os.replace = lambda *a: os._exit(9)\n'
                  'm.update(KEY, sys.argv[2], lambda r: r.update(goal="other"))\n')
        run = self.process(script, made['id'])
        run.communicate(timeout=60)
        self.assertEqual(run.returncode, 9)
        self.assertEqual(self.bytes_of(made), before)
        self.assertEqual(missions.all(KEY), [made])
        self.assertEqual(missions.damaged(KEY), [])
        self.assertEqual(missions.update(KEY, made['id'], lambda r: r.update(goal='next'))['goal'], 'next')

    def broken(self, text):
        one = {'id': 'm-bad00000'}
        os.makedirs(os.path.dirname(self.path(one)), exist_ok=True)
        with open(self.path(one), 'w') as fh:
            fh.write(text)
        return one

    def test_a_damaged_or_empty_record_is_not_known_and_never_overwritten(self):
        good = self.open()
        for text in ('', '{"id": "m-', '[]', '{"id": "m-someoneelse", "state": "open"}', '{"id": "m-bad00000"}'):
            with self.subTest(text=text):
                one = self.broken(text)
                self.assertIn('m-bad00000', self.refused(5, missions.get, KEY, one['id']))
                self.assertEqual(missions.all(KEY), [good])      # one bad file does not hide the rest
                self.assertEqual(missions.damaged(KEY), ['m-bad00000'])
                self.refused(5, missions.update, KEY, one['id'], lambda rec: rec.update(state='closed'))
                self.assertEqual(self.bytes_of(one), text.encode())
        self.assertIsNone(missions.get(KEY, 'm-0000nofile'))

    def test_a_lookup_says_not_known_and_never_none_when_a_bad_record_could_be_it(self):
        tree = os.path.join(self.home, 'tree')
        good = self.open()
        missions.update(KEY, good['id'], lambda rec: (rec.update(worktree=tree),
                                                      missions.set_carrier(rec, 'session', 'local_b')))
        good = missions.get(KEY, good['id'])
        self.broken('{"id": "m-')
        # what the good records answer is still answered
        self.assertEqual(missions.for_session(KEY, 'local_b'), good)
        self.assertEqual(missions.for_worktree(KEY, tree), good)
        for find, what in ((missions.for_session, 'local_c'), (missions.for_launch, 'toolu_1'),
                           (missions.for_worktree, self.home)):
            with self.subTest(find=find.__name__):
                self.assertIn('m-bad00000', self.refused(5, find, KEY, what))
        # nor is a second mission opened for a change that the bad record may hold
        self.assertIn('m-bad00000', self.refused(5, self.open, slug='other'))
        self.assertTrue(self.open(slug=None, kind='support', finish=['commit'])['id'])
        # a closed one is the answer only when no bad record could hold the open one
        missions.update(KEY, good['id'], lambda rec: rec.update(state='closed'))
        self.refused(5, missions.for_session, KEY, 'local_b')

    def test_a_bad_record_that_shows_it_is_another_one_does_not_hide_anything(self):
        self.broken(json.dumps({'id': 'm-bad00000', 'slug': 'else', 'state': 'open', 'worktree': None,
                                'carrier': {'kind': 'session', 'id': 'local_z'}, 'pending': None}))
        self.assertEqual(missions.damaged(KEY), ['m-bad00000'])
        self.assertIsNone(missions.for_session(KEY, 'local_b'))
        self.assertIsNone(missions.for_launch(KEY, 'toolu_1'))
        self.assertIsNone(missions.for_worktree(KEY, self.home))
        self.assertTrue(self.open()['id'])
        self.refused(5, missions.for_session, KEY, 'local_z')
        self.refused(5, self.open, slug='else')

    def test_a_record_of_a_newer_version_is_neither_read_nor_written(self):
        made = self.open()
        with open(self.path(made), 'w') as fh:
            json.dump(dict(made, version=2, added='later'), fh)
        before = self.bytes_of(made)
        self.assertIn('version', self.refused(5, missions.get, KEY, made['id']))
        self.assertEqual((missions.all(KEY), missions.damaged(KEY)), ([], [made['id']]))
        self.assertIn('version', self.refused(5, missions.update, KEY, made['id'], lambda rec: rec.update(goal='x')))
        self.assertIn(made['id'], self.refused(5, self.open))       # it holds the change, whatever else it says now
        self.assertEqual(self.bytes_of(made), before)

    def test_a_folder_that_cannot_be_read_is_an_error_and_not_an_empty_project(self):
        with open(os.path.join(self.home, 'missions'), 'w') as fh:
            fh.write('not a folder')
        self.refused(5, missions.all, KEY)
        self.refused(5, self.open)

    def test_a_writer_does_not_hang_behind_a_dead_lock(self):
        made = self.open()
        with open(os.path.join(os.path.dirname(self.path(made)), '.lock'), 'w') as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            with mock.patch.object(missions, 'LOCK_WAIT_S', 0.2):
                self.refused(5, missions.update, KEY, made['id'], lambda rec: rec.update(goal='x'))


if __name__ == '__main__':
    unittest.main()
