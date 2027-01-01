"""Tests of global/scripts/lib/supervisor/remote_entries.py: which old entries of Remote Control are archived, and which stay.

The rule is tested as a table over made rows, in this process. What it does is tested with the real `supervisor-lock titles` and the real
`cloud-tests` over a made service (a JSON file), with a throwaway HOME. Nothing here reaches the network.
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_supervisor_lock as lock_tests

HOUR = 3600
NOW = 1_800_000_000
SUFFIX = ' (conexión anterior)'


def setUpModule():
    """The module under test, loaded as the package the program loads."""
    global remote_entries
    path = str(REPO_ROOT / 'global/scripts/lib')
    sys.path.insert(0, path)
    try:
        from supervisor import remote_entries
    finally:
        sys.path.remove(path)


def stamp(hours_ago, now=NOW):
    return datetime.fromtimestamp(now - hours_ago * HOUR, timezone.utc).isoformat().replace('+00:00', 'Z')


def row(entry, title='Uno', connection='disconnected', last=100, created=200, kind='bridge'):
    """A row of the kept list, in the shape `cloud.slim_cloud_session` gives; the dates in hours ago, None for a missing one."""
    return {'id': 'cse_' + entry, 'title': title, 'kind': kind, 'status': 'active', 'connection': connection,
            'last_event_at': None if last is None else stamp(last), 'created_at': None if created is None else stamp(created)}


def record(*entries):
    return {'title': 'Uno', 'bridgeSessionIds': ['session_' + e for e in entries]}


class VerdictTest(unittest.TestCase):
    """RE1 to RE4: the pure rule."""

    def verdicts(self, rows, records=None, owners=None, off=None, after_h=24):
        """{entry: (verdict, reason)}; `off` gives since how many hours each entry has been seen disconnected."""
        state = {e: {'off': NOW - h * HOUR} for e, h in (off or {}).items()}
        found = remote_entries.verdicts(rows, records or {}, owners or {}, state, NOW, after_h * HOUR)
        return {v['key']: (v['verdict'], v['reason']) for v in found}

    def test_an_older_entry_of_a_connected_session(self):
        old, new = row('old', 'Uno' + SUFFIX), row('new', connection='connected', last=0, created=100)
        two = {'local_a': record('old', 'new')}
        cases = (
            ('connected through a newer one', [old, new], two, 'archive'),
            ('the newer one is disconnected too', [old, row('new', last=0)], two, 'stay'),
            ('the connected one is the older', [old, row('new', connection='connected', last=300)], two, 'stay'),
            ('the newer one has no last event', [old, row('new', connection='connected', last=None)], two, 'stay'),
            ('it has no last event itself', [row('old', 'Uno' + SUFFIX, last=None), new], two, 'stay'),
            ('without the suffix yet', [row('old'), new], two, 'stay'),
            ('the same title, another session', [old, new], {'local_a': record('old'), 'local_b': record('new')}, 'stay'),
            ('named by two open sessions', [old, new], {**two, 'local_b': record('old')}, 'stay'),
            ('a cloud session, not an entry', [row('old', 'Uno' + SUFFIX, kind='anthropic_cloud'), new], two, None),
            ('connected', [row('old', 'Uno' + SUFFIX, connection='connected'), new], two, None),
            ('it does not say', [row('old', 'Uno' + SUFFIX, connection=None), new], two, None),
            ('another word', [row('old', 'Uno' + SUFFIX, connection='connecting'), new], two, None),
        )
        for name, rows, records, want in cases:
            with self.subTest(name):
                got = self.verdicts(rows, records, off={'old': 30})
                self.assertEqual(got.get('old', (None,))[0], want, got)
                self.assertNotIn('archive', [v for k, (v, _) in got.items() if k != 'old'])

    def test_the_day_of_an_older_entry_is_proven_by_the_creation_of_the_newer_one_or_by_what_was_seen(self):
        two = {'local_a': record('old', 'new')}
        for name, created, off, want in (('created four days ago', 100, {}, 'archive'), ('created an hour ago', 1, {}, None),
                                         ('created an hour ago, seen off for a day', 1, {'old': 25}, 'archive'),
                                         ('no date of creation', None, {}, None), ('seen off for an hour', None, {'old': 1}, None),
                                         ('created before the last event of the older one', 300, {}, None)):
            with self.subTest(name):
                got = self.verdicts([row('old', 'Uno' + SUFFIX, last=100 if created != 300 else 1), row('new', connection='connected', last=0, created=created)], two, off=off)
                self.assertEqual(got.get('old', (None,))[0], want, got)

    def test_the_entry_of_an_archived_session(self):
        cases = (('archived in every account', {'local_z': 'archived'}, 'archive', 'archived'),
                 ('open in one', {'local_z': 'open'}, 'stay', 'open'),
                 ('a record that cannot be read', {'local_z': 'unreadable'}, 'stay', 'cannot be read'),
                 ('two sessions', {'local_z': 'archived', 'local_y': 'archived'}, 'stay', 'more than one'),
                 ('no record on this machine', {}, 'stay', 'no session of this machine'))
        for name, owner, want, text in cases:
            with self.subTest(name):
                got = self.verdicts([row('x')], owners={'x': owner}, off={'x': 25})
                self.assertEqual(got['x'][0], want)
                self.assertIn(text, got['x'][1])

    def test_a_permanent_access_stays_whoever_names_it(self):
        for title in ('Control remoto de Uno', '  control  REMOTO de Uno', 'Control remoto de Uno' + SUFFIX):
            old, new = row('old', title), row('new', connection='connected', last=0, created=100)
            for rows, records, owner in (([old, new], {'local_a': record('old', 'new')}, {}), ([old], {}, {'old': {'local_z': 'archived'}}), ([old], {}, {})):
                with self.subTest(title, records=records, owner=owner):
                    self.assertEqual(self.verdicts(rows, records, owner, off={'old': 99})['old'], ('stay', 'it is a permanent access'))

    def test_an_entry_nobody_has_looked_up_asks_for_it_and_a_young_one_does_not(self):
        self.assertEqual(self.verdicts([row('x')], off={'x': 25})['x'][0], 'look')
        self.assertEqual(self.verdicts([row('x')], off={'x': 23}), {})
        self.assertEqual(self.verdicts([row('x')]), {}, 'a last event of four days ago proves nothing')

    def test_remote_control_switched_off_in_an_open_session(self):
        verdict, reason = self.verdicts([row('x')], {'local_a': record('x')}, off={'x': 170})['x']
        self.assertEqual(verdict, 'stay')
        self.assertIn('open', reason)

    def test_since_when_each_one_has_been_seen_disconnected(self):
        state = {}

        def see(at, *rows):
            remote_entries.note(list(rows), state, at)
            return {k: v.get('off') for k, v in state.items()}
        self.assertEqual(see(100, row('a'), row('b', connection='connected'), row('c', connection=None), row('d', kind='anthropic_cloud')), {'a': 100})
        self.assertEqual(see(200, row('a'), row('b')), {'a': 100, 'b': 200})
        self.assertEqual(see(300, row('a', connection=None), row('b', connection='connected')), {'a': 100}, 'a row that does not tell changes nothing')
        self.assertEqual(see(400, row('b')), {'a': 100, 'b': 400}, 'the list of another account does not have it')
        self.assertEqual(see(100 + 23 * HOUR, row('a'), row('b')), {'a': 100, 'b': 400})
        self.assertEqual(see(300 + 48 * HOUR, row('a')), {'a': 300 + 48 * HOUR}, 'nobody looked for more than a day')
        self.assertEqual(see(50, row('a')), {'a': 50}, 'the clock has gone back')


class OwnersTest(unittest.TestCase):
    """RE2: the sessions of an entry, from the files of every account folder. What names it finds the session; its id, the copies."""

    def setUp(self):
        self.app = tempfile.mkdtemp(prefix='remote-entries-test-')
        self.addCleanup(shutil.rmtree, self.app, True)

    def write(self, account, session, entries=(), archived=True, cut=False, **extra):
        folder = os.path.join(self.app, account, 'org')
        os.makedirs(folder, exist_ok=True)
        text = json.dumps({'sessionId': session, 'title': 'x', 'isArchived': archived, 'bridgeSessionIds': list(entries), **extra})
        with open(os.path.join(folder, session + '.json'), 'w') as fh:
            fh.write(text[:len(text) // 2] if cut else text)

    def owners(self, *keys):
        return remote_entries.owners(keys, os.path.join(self.app, '*', '*', 'local_*.json'))

    def test_the_state_of_a_session_over_its_copies(self):
        for n in 'abc':
            self.write(n, 'local_all', ['session_E1'])
            self.write(n, 'local_open', ['session_E2'], archived=n != 'b')
            self.write(n, 'local_cut', ['session_E3'], cut=n == 'c')
            self.write(n, 'local_silent', ['session_E4'] if n != 'a' else [], archived=n != 'a')
        self.write('a', 'local_two', ['cse_E1b', 'session_E5'])
        self.write('a', 'local_three', ['cse_E5'])
        self.assertEqual(self.owners('E1', 'E2', 'E3', 'E4', 'E5', 'E6'), {
            'E1': {'local_all': 'archived'}, 'E2': {'local_open': 'open'}, 'E3': {'local_cut': 'unreadable'},
            'E4': {'local_silent': 'open'}, 'E5': {'local_two': 'archived', 'local_three': 'archived'}, 'E6': {}})

    def test_a_folder_of_an_account_that_cannot_be_listed_is_not_passed_over(self):
        for n in 'ab':
            self.write(n, 'local_all', ['session_E1'], archived=n == 'a')
        real = os.scandir
        for locked in (os.path.join(self.app, 'b'), os.path.join(self.app, 'b', 'org')):
            def scandir(path='.'):
                if str(path).rstrip('/') == locked:
                    raise PermissionError(13, 'Permission denied', locked)
                return real(path)
            with self.subTest(locked), mock.patch('os.scandir', scandir), self.assertRaises(PermissionError):
                self.owners('E1')

    def test_an_id_written_in_a_conversation_is_not_an_entry_of_the_session(self):
        self.write('a', 'local_talk', text='see "bridgeSessionIds": ["session_E9"] and session_E9')
        self.assertEqual(self.owners('E9'), {'E9': {}})

    def test_with_nothing_to_look_up_it_opens_nothing(self):
        self.write('a', 'local_all', ['session_E1'])
        self.assertEqual(self.owners(), {})


class RunTest(lock_tests.TitlesBase):
    """RE3 and RE5 to RE7: the program against a made service. The steps of a case run in one process, which counts the looks."""

    DRIVER = lock_tests.LOADER + '''
import json, os
steps = json.loads(os.environ['STEPS'])
lock = load('supervisor_lock')
titles, providers, cloud, entries, settings = (lock._module(n) for n in ('titles', 'providers', 'cloud', 'remote_entries', 'settings'))
ct = providers.cloud_tests_module()
real, sent, looked, clock = ct.api_call, [], [], [0]
find = entries.owners
entries.owners = lambda keys, pattern=None: looked.append(sorted(keys)) or find(keys, pattern)
entries.now_s = lambda: NOW + clock[0]
NOW = float(os.environ['NOW_S'])
answers = {}
def api_call(method, path, body=None):
    if method == 'GET' and answers.get('list') == 'down':
        raise ct.ApiUnavailable('network: down')
    if method == 'POST':
        sid = path.split('/')[-2]
        sent.append(sid)
        code = answers.get(sid)
        if code == 'down':
            raise ct.ApiUnavailable('network: down')
        if code:
            return code, {}
    return real(method, path, body)
ct.api_call = api_call
out = []
for step in steps:
    answers.clear(); answers.update(step.get('answers') or {})
    clock[0] = step.get('at_h', 0) * 3600
    if 'after_h' in step:
        settings.REMOTE_ARCHIVE_AFTER_H = step['after_h']
    if 'service' in step:
        state = json.load(open(os.environ['CLOUD_TESTS_API_FAKE'])); state['sessions'] = step['service']
        json.dump(state, open(os.environ['CLOUD_TESTS_API_FAKE'], 'w'))
    if step.get('drop_kept'):
        path = os.path.join(cloud.cloud_dir(), 'active.json')
        os.path.exists(path) and os.remove(path)
    del sent[:], looked[:]
    lines = []
    if step.get('watchdog'):
        titles.watchdog_sync()
    else:
        titles.sync(step.get('fix', True), lines.append, **step.get('how', {}))
    out.append({'sent': list(sent), 'looked': [k for keys in looked for k in keys], 'lines': [l for l in lines if 'RENAME' not in l]})
print(json.dumps(out))
'''

    def setUp(self):
        super().setUp()
        self.now = time.time()

    def entry(self, name, title='Uno', connection='disconnected', last=100, created=200):
        """A row as the service gives it."""
        when = lambda hours: datetime.fromtimestamp(self.now - hours * HOUR, timezone.utc).isoformat().replace('+00:00', 'Z')
        return {**self.bridge('cse_' + name, title, last=when(last)), 'connection_status': connection, 'created_at': when(created)}

    def pair(self, old='old', new='new', session='local_a', title='Uno'):
        """An open session with an older entry and a connected one: what RE1 archives."""
        self.record(session, title, bridges=['session_' + old, 'session_' + new])
        return [self.entry(old, title + SUFFIX), self.entry(new, title, 'connected', last=0, created=100)]

    def steps(self, *steps, rows=()):
        self.api(*rows)
        out = self.python(self.DRIVER, env={**self.cloud_env, 'STEPS': json.dumps(steps), 'NOW_S': str(self.now)})
        return json.loads(out)

    def log(self):
        path = os.path.join(self.home, '.claude', 'supervisor', 'cloud-actions.log')
        if not os.path.exists(path):
            return []
        with open(path) as fh:
            return fh.read().splitlines()

    def test_it_is_archived_once_written_down_and_leaves_the_kept_list(self):
        rows = self.pair()
        first, second = self.steps({}, {}, rows=rows)
        self.assertEqual((first['sent'], second['sent']), (['cse_old'], []))
        self.assertEqual(len(self.log()), 1)
        self.assertRegex(self.log()[0], r'ARCHIVED \S+ cse_old .*Uno \(conexión anterior\).*connected')
        self.assertEqual(self.api_state()['archived'], ['cse_old'])

    def test_without_fix_it_says_what_it_would_do_and_sends_nothing(self):
        out, = self.steps({'fix': False}, rows=self.pair())
        self.assertEqual((out['sent'], self.log()), ([], []))
        self.assertTrue(any('cse_old' in l and 'archive' in l for l in out['lines']), out['lines'])

    def test_a_suffix_put_in_this_run_counts_from_the_next_one(self):
        self.record('local_a', 'Uno', bridges=['session_old', 'session_new'])
        rows = [self.entry('old'), self.entry('new', 'Uno', 'connected', last=0, created=100)]
        first, second = self.steps({}, {}, rows=rows)
        self.assertEqual((first['sent'], second['sent']), ([], ['cse_old']))
        self.assertIn(['cse_old', 'Uno' + SUFFIX], self.api_state()['renamed'])

    def test_a_permanent_access_is_neither_renamed_nor_archived(self):
        name = 'Control remoto de Uno'
        rows = self.pair() + [self.entry('kept', name), self.entry('shut', name)]
        self.record('local_a', 'Uno', bridges=['session_kept', 'session_old', 'session_new'])
        for account in ('acct', 'acct2'):
            self.record('local_z', 'Cerrada', bridges=['session_shut'], account=account, isArchived=True)
        runs = self.steps({}, {'at_h': 20}, {'at_h': 40}, {'at_h': 40, 'watchdog': True}, rows=rows)
        self.assertEqual([r['sent'] for r in runs], [['cse_old'], [], [], []])
        self.assertFalse([r for r in self.api_state().get('renamed') or [] if r[0] in ('cse_kept', 'cse_shut')])
        self.assertTrue(any('cse_kept' in l and 'permanent access' in l for l in runs[2]['lines']), runs[2]['lines'])

    def test_it_looks_at_the_service_again_before_archiving(self):
        rows = self.pair()
        again = [dict(rows[0], connection_status='connected'), rows[1]]
        newer_off = [rows[0], dict(rows[1], connection_status='disconnected')]
        for name, now_there in (('the old one has connected again', again), ('the newer one is off now', newer_off), ('it is gone', rows[1:])):
            with self.subTest(name):
                # the first step only keeps the list; then the service changes and the kept list does not know
                kept, out = self.steps({'fix': False}, {'service': now_there}, rows=rows)
                self.assertEqual(out['sent'], [])

    def test_two_entries_and_a_service_that_refuses_the_first(self):
        rows = self.pair('o1', 'n1', 'local_a', 'Uno') + self.pair('o2', 'n2', 'local_b', 'Dos')
        for code, word in ((500, 'HTTP 500'), (403, 'skipped'), (404, 'skipped')):
            with self.subTest(code):
                shutil.rmtree(os.path.join(self.home, '.claude', 'supervisor'), True)
                out, = self.steps({'answers': {'cse_o1': code}}, rows=rows)
                self.assertEqual(sorted(out['sent']), ['cse_o1', 'cse_o2'])
                self.assertEqual(self.api_state()['archived'], ['cse_o2'])
                self.assertTrue(any(word in l for l in out['lines']), out['lines'])

    def test_a_list_kept_with_a_clock_that_was_ahead_is_read_again_too(self):
        rows = self.pair()
        on = [dict(rows[0], connection_status='connected'), rows[1]]
        self.api(*on)
        folder = os.path.join(self.home, '.claude', 'supervisor', 'cloud')
        os.makedirs(folder)
        slim = [{'id': r['id'], 'title': r['title'], 'kind': 'bridge', 'status': 'active', 'connection': r['connection_status'],
                 'last_event_at': r['last_event_at'], 'created_at': r['created_at']} for r in rows]
        with open(os.path.join(folder, 'active.json'), 'w') as fh:
            json.dump({'fetched': self.now + 600, 'ok': True, 'sessions': slim}, fh)
        out, = self.steps({}, rows=on)
        self.assertEqual(out['sent'], [])

    def test_a_folder_that_cannot_be_written_is_a_line_and_not_a_failure(self):
        rows = self.pair()
        os.makedirs(os.path.join(self.home, '.claude', 'supervisor'))
        with open(os.path.join(self.home, '.claude', 'supervisor', 'cloud'), 'w') as fh:
            fh.write('a file where the folder goes')
        out, = self.steps({}, rows=rows)
        self.assertEqual(out['sent'], [])
        self.assertTrue(any('REMOTE' in l for l in out['lines']), out['lines'])

    def test_one_he_brings_back_is_not_archived_again(self):
        rows = self.pair()
        runs = self.steps({}, {'service': rows, 'drop_kept': True}, {'service': rows, 'drop_kept': True, 'at_h': 40}, rows=rows)
        self.assertEqual([r['sent'] for r in runs], [['cse_old'], [], []])
        self.assertTrue(any('brought it back' in l for l in runs[2]['lines']), runs[2]['lines'])

    def test_already_archived_counts_as_archived(self):
        out, = self.steps({'answers': {'cse_old': 409}}, rows=self.pair())
        self.assertEqual(out['sent'], ['cse_old'])
        self.assertEqual(len(self.log()), 1)

    def test_a_network_failure_counts_against_nobody(self):
        down = {'answers': {'cse_old': 'down'}, 'watchdog': True}
        *_, out = self.steps(down, down, down, down, {'watchdog': True}, rows=self.pair())
        self.assertEqual(out['sent'], ['cse_old'])
        self.assertEqual(self.api_state()['archived'], ['cse_old'])

    def test_after_three_refusals_it_says_so_and_the_watchdog_tries_once_a_day(self):
        no = {'answers': {'cse_old': 500}}     # the day between the fifth and the sixth is longer than what was seen is good for: RE1 needs none of it
        runs = self.steps({**no, 'watchdog': True}, {**no, 'watchdog': True}, {**no, 'watchdog': True}, {**no, 'watchdog': True}, {**no, 'fix': False},
                          {**no, 'watchdog': True, 'at_h': 25}, no, rows=self.pair())
        self.assertEqual([len(r['sent']) for r in runs], [1, 1, 1, 0, 0, 1, 1])
        self.assertTrue(any('cse_old' in l and 'refused' in l for l in runs[4]['lines']), runs[4]['lines'])

    def archived_everywhere(self, name='z', session='local_z'):
        for account in ('acct', 'acct2'):
            self.record(session, 'Cerrada', bridges=['session_' + name], account=account, isArchived=True)
        return self.entry(name, 'Cerrada')

    def test_the_entry_of_an_archived_session_a_day_after_it_is_first_seen(self):
        runs = self.steps({'watchdog': True}, {'watchdog': True, 'at_h': 23}, {'watchdog': True, 'at_h': 25}, rows=[self.archived_everywhere()])
        self.assertEqual([(r['sent'], r['looked']) for r in runs], [([], []), ([], []), (['cse_z'], ['z'])])
        self.assertIn('archived', self.log()[0])

    def test_a_list_that_fails_or_of_another_account_in_between_changes_nothing(self):
        rows = [self.archived_everywhere()]
        other = [self.entry('else', 'Otra', 'connected')]
        runs = self.steps({'watchdog': True}, {'watchdog': True, 'at_h': 8, 'drop_kept': True, 'answers': {'list': 'down'}},
                          {'watchdog': True, 'at_h': 15, 'drop_kept': True, 'service': other},
                          {'watchdog': True, 'at_h': 23, 'drop_kept': True, 'service': rows}, {'watchdog': True, 'at_h': 25, 'drop_kept': True}, rows=rows)
        self.assertEqual([r['sent'] for r in runs], [[], [], [], [], ['cse_z']])

    def test_one_of_a_closed_session_that_the_service_refuses_is_not_looked_up_every_time(self):
        for code, sent, looks in ((403, 1, 1), (500, 3, 3)):
            with self.subTest(code):
                no = {'answers': {'cse_z': code}, 'watchdog': True, 'at_h': 25}
                shutil.rmtree(os.path.join(self.home, '.claude', 'supervisor'), True)
                runs = self.steps({'watchdog': True}, {'watchdog': True, 'at_h': 12}, *[no] * 6, rows=[self.archived_everywhere()])
                self.assertEqual((sum(len(r['sent']) for r in runs), sum(len(r['looked']) for r in runs)), (sent, looks))

    def test_connected_in_between_starts_the_day_again(self):
        rows = [self.archived_everywhere()]
        on = [dict(rows[0], connection_status='connected')]
        runs = self.steps({'watchdog': True}, {'watchdog': True, 'at_h': 20, 'service': on, 'drop_kept': True},
                          {'watchdog': True, 'at_h': 21, 'service': rows, 'drop_kept': True}, {'watchdog': True, 'at_h': 30, 'drop_kept': True},
                          {'watchdog': True, 'at_h': 46, 'drop_kept': True}, rows=rows)
        self.assertEqual([r['sent'] for r in runs], [[], [], [], [], ['cse_z']])

    def test_one_that_stays_is_looked_up_once_a_day_by_the_watchdog(self):
        rows = [self.entry('nobody', 'Otra')]
        runs = self.steps({'watchdog': True}, {'watchdog': True, 'at_h': 20}, {'watchdog': True, 'at_h': 25}, {'at_h': 26, 'fix': False},
                          {'watchdog': True, 'at_h': 40}, {'watchdog': True, 'at_h': 50}, rows=rows)
        self.assertEqual([r['looked'] for r in runs], [[], [], ['nobody'], ['nobody'], [], ['nobody']])
        self.assertEqual([s for r in runs for s in r['sent']], [])
        self.assertTrue(any('cse_nobody' in l and 'no session of this machine' in l for l in runs[3]['lines']), runs[3]['lines'])

    def test_a_kept_list_that_does_not_say_is_read_again_and_nothing_is_archived_if_it_still_does_not(self):
        rows = self.pair()
        silent = [{k: v for k, v in r.items() if k != 'connection_status'} for r in rows]
        kept, still, told = self.steps({'fix': False}, {}, {'service': rows}, rows=silent)
        self.assertEqual((still['sent'], told['sent']), ([], ['cse_old']))
        self.assertTrue(any('does not say' in l for l in kept['lines']), kept['lines'])

    def test_off_and_the_runs_that_never_archive(self):
        self.take_lock()
        runs = self.steps({'after_h': 0}, {'after_h': 24, 'how': {'session': 'local_sup'}}, {'how': {'remote': False}}, {}, rows=self.pair())
        self.assertEqual([r['sent'] for r in runs], [[], [], [], ['cse_old']])
        self.assertFalse(any('cse_old' in l for l in runs[0]['lines']), runs[0]['lines'])

    def test_a_wrong_setting_is_the_default_and_zero_is_off(self):
        code = lock_tests.LOADER + "\nprint(load('supervisor_lock')._module('settings').REMOTE_ARCHIVE_AFTER_H)"
        for value, want in ((None, 24), (0, 0), (-3, 24), (48, 48), ('x', 24)):
            with self.subTest(value):
                with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
                    json.dump({} if value is None else {'remote_archive_after_h': value}, fh)
                self.assertEqual(float(self.python(code)), want)

    def test_two_runs_at_once_send_it_once(self):
        rows = self.pair()
        self.api(*rows)
        slow = ("\nimport time\nplain = ct.api_call\n"
                "ct.api_call = lambda m, p, b=None: (time.sleep(1.5) if m == 'POST' else None, plain(m, p, b))[1]\nout = []\n")
        code = self.DRIVER.replace('\nout = []\n', slow, 1)
        env = {**self.env, **self.cloud_env, 'STEPS': json.dumps([{}]), 'NOW_S': str(self.now)}
        import subprocess
        both = [subprocess.Popen([sys.executable, '-c', code, lock_tests.ENTRY], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
                                 cwd=self.tmp) for _ in range(2)]
        sent = []
        for run in both:
            out, err = run.communicate(timeout=60)
            self.assertEqual(run.returncode, 0, err)
            sent += json.loads(out)[0]['sent']
        self.assertEqual(sent, ['cse_old'])


if __name__ == '__main__':
    unittest.main()
