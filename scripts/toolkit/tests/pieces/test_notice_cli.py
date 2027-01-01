"""The `notice` command (change notice-center, D1, D2, D8 to D10): what it stores, refuses, runs and delivers alone."""
import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
SCRIPT = os.path.join(REPO, 'global', 'scripts', 'notice')


class Base(unittest.TestCase):
    config = {}

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='notice-cli-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = os.path.join(self.tmp, 'state')
        self.log = os.path.join(self.tmp, 'sent')
        os.makedirs(os.path.join(self.tmp, 'config'))
        self.tool = self.program('tool', f'echo "$@" >> {self.tmp}/ran; printf "%s" "$CLAUDE_CODE_SESSION_ID" > {self.tmp}/session; '
                                         f'exit $(cat {self.tmp}/code 2>/dev/null || echo 0)')
        self.sender = self.program('sender', f'printf "%s\\n" "$*" >> {self.log}; echo 41')
        with open(os.path.join(self.tmp, 'config', 'notices.json'), 'w') as fh:
            json.dump({'checks': [f'{self.tool} still'], 'commands': [f'{self.tool} {words}' for words in ('answer', 'answer --no', 'answer --order')],
                       'app_sessions': os.path.join(self.tmp, 'app', 'local_*.json'), **self.config}, fh)
        self.env = {'PATH': '/usr/bin:/bin', 'HOME': self.tmp, 'NOTICES_HOME': self.state, 'NOTICES_NOTIFY_SEND': self.sender,
                    'CLAUDE_TOOLKIT_CONFIG_DIR': os.path.join(self.tmp, 'config'), 'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/nonexistent'}

    def program(self, name, body):
        path = os.path.join(self.tmp, name)
        with open(path, 'w') as fh:
            fh.write(f'#!/bin/sh\n{body}\n')
        os.chmod(path, 0o755)
        return path

    def notice(self, *args, code=0, **kwargs):
        r = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, env=self.env, timeout=60, **kwargs)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r

    def listed(self, *args):
        return {i['key']: i for i in json.loads(self.notice('list', '--json', *args).stdout)}

    def read(self, name):
        try:
            with open(os.path.join(self.tmp, name), encoding='utf-8') as fh:
                return fh.read()
        except FileNotFoundError:
            return ''

    def service(self, processed=None):
        """Hold the lock a service holds."""
        os.makedirs(self.state, exist_ok=True)
        fh = open(os.path.join(self.state, 'service.lock'), 'a')
        self.addCleanup(fh.close)
        fcntl.flock(fh, fcntl.LOCK_EX)
        if processed is not None:
            with open(os.path.join(self.state, 'service.json'), 'w') as out:
                json.dump({'processed_rev': processed}, out)


class Post(Base):
    def test_news_by_default_and_a_decision_that_says_what_was_tried(self):
        self.notice('post', 'n', 'Title', 'Text')
        self.notice('post', 'd', 'Title', 'Text', '--needs', 'hand:two restarts')
        items = self.listed()
        self.assertEqual((items['n']['needs'], items['n']['ttl']), ('', 600))
        self.assertEqual((items['d']['needs'], items['d']['expires_at']), ('hand:two restarts', None))

    def test_any_other_need_stays_informative_and_is_said(self):
        for value in ('queue:12', 'hand:', 'you'):
            r = self.notice('post', value or 'x', 'T', 'x', '--needs', value)
            self.assertIn('kept as informative', r.stderr)
        self.assertEqual({(i['needs'], i['expires_at']) for i in self.listed().values()}, {('', None)})
        self.assertEqual(self.read('sent'), '')

    def test_wrong_usage(self):
        for args in (('k', 'T'), ('', 'T', 'x'), ('k', 'T', 'x', '--severity', 'urgent'), ('k', 'T', 'x', '--option', '{'),
                     ('k', 'T', 'x', '--option', '{"effect": "x"}'), ('k', 'T', 'x', '--check', '{}'), ('k', 'T', 'x', '--ttl', '-4')):
            self.notice('post', *args, code=2)
        self.assertEqual(self.listed(), {})

    def test_a_command_that_is_not_in_the_list_is_left_out(self):
        bad = [self.tool, 'delete', 'all']
        r = self.notice('post', 'k', 'T', 'x', '--check', json.dumps(bad), '--action', json.dumps({'label': 'Go', 'argv': bad}),
                        '--option', json.dumps({'label': 'One', 'argv': bad}), '--option', json.dumps({'label': 'Two', 'argv': ['/bin/sh', 'answer']}))
        self.assertEqual(r.stderr.count('left out'), 4)
        item = self.listed()['k']
        self.assertEqual((item['check'], item['action'], [o['argv'] for o in item['options']]), (None, None, [None, None]))

    def test_what_records_an_answer_never_runs_by_itself_and_takes_no_other_option(self):
        for argv, right in ((['answer', 'b', '--no', 'x'], True), (['answer', 'b', '--yes', 'x'], False), (['answer', 'b', '--no', 'x', '--yes=y'], False),
                            (['answer', 'b', '--no', 'x', '-y'], False), (['still', 'x'], False)):
            with self.subTest(argv):
                text = json.dumps([self.tool, *argv])
                self.notice('post', 'k', 'T', 'x', '--check', text, '--option', json.dumps({'label': 'One', 'argv': [self.tool, *argv]}))
                item = self.listed()['k']
                self.assertEqual((bool(item['check']), bool(item['options'][0]['argv'])), (argv[0] == 'still', right))

    def test_the_stored_command_is_the_configured_script(self):
        link = os.path.join(self.tmp, 'link')
        os.symlink(self.tool, link)
        self.notice('post', 'k', 'T', 'x', '--check', json.dumps([link, 'still', 'x']))
        self.assertEqual(self.listed()['k']['check'], [self.tool, 'still', 'x'])

    def test_detail_from_standard_input(self):
        self.notice('post', 'k', 'T', 'x', '--detail', '-', input='line 1\nline 2')
        self.assertEqual(self.listed()['k']['detail'], 'line 1\nline 2')

    def test_resolve_by_pattern_and_of_nothing(self):
        for key in ('a:1', 'a:2', 'b'):
            self.notice('post', key, 'T', 'x')
        self.notice('resolve', 'a:*', 'nothing')
        self.assertEqual(set(self.listed()), {'b'})
        self.assertEqual(self.listed('--all')['a:1']['why'], 'resolved')


class Direct(Base):
    def test_decisions_without_a_service_share_one_notice(self):
        for n in range(5):
            self.notice('post', f'd{n}', f'Title {n}', 'Text', '--needs', 'hand:x')
        lines = self.read('sent').splitlines()
        self.assertEqual(sum(line.startswith('-p ') for line in lines), 5)
        calls = self.read('sent').split('-p -a Claude')[1:]
        self.assertNotIn('-r ', calls[0])
        self.assertTrue(all('-r 41' in c for c in calls[1:]))
        self.assertIn('5 matters need your decision', calls[-1])
        self.assertIn('notice open', calls[-1])

    def test_the_same_one_is_not_repeated(self):
        for _ in range(3):
            self.notice('post', 'd', 'Title', 'Text', '--needs', 'hand:x')
        self.assertEqual(self.read('sent').count('-p -a'), 1)
        self.notice('post', 'd', 'Title', 'Text', '--needs', 'hand:x', '--state', 'worse')
        self.assertEqual(self.read('sent').count('-p -a'), 2)

    def test_news_only_waits_in_the_list(self):
        self.notice('post', 'n', 'Title', 'Text')
        self.assertEqual(self.read('sent'), '')

    def test_a_service_that_works_does_it_itself(self):
        self.service(processed=0)
        self.notice('post', 'd', 'Title', 'Text', '--needs', 'hand:x')
        self.assertEqual(self.read('sent'), '')

    def test_a_service_that_is_stuck_does_not_count(self):
        self.notice('post', 'n', 'Title', 'Text')
        self.service(processed=0)
        path = next(os.path.join(self.state, 'items', n) for n in os.listdir(os.path.join(self.state, 'items')))
        with open(path) as fh:
            item = json.load(fh)
        with open(path, 'w') as fh:
            json.dump({**item, 'queued_at': time.time() - 30}, fh)
        self.notice('post', 'd', 'Title', 'Text', '--needs', 'hand:x')
        self.assertEqual(self.read('sent').count('-p -a'), 1)

    def test_what_cannot_be_stored_is_sent(self):
        with open(self.state, 'w'):
            pass                        # a file where the folder goes
        self.notice('post', 'n', 'Title', 'a < b')
        self.assertIn('a &lt; b', self.read('sent'))
        self.env['NOTICES_NOTIFY_SEND'] = '/nonexistent'
        self.notice('post', 'n', 'Title', 'Text', code=1)

    def test_the_stand_in_is_never_taken_for_the_real_one(self):
        gate = self.program('notify-send-gate', 'exit 9')
        link = os.path.join(self.tmp, 'notify-send')
        os.symlink(gate, link)
        self.env['NOTICES_NOTIFY_SEND'] = link
        self.assertIn('could not be sent', self.notice('post', 'd', 'T', 'x', '--needs', 'hand:x').stderr)


class Choose(Base):
    def setUp(self):
        super().setUp()
        self.notice('post', 'd', 'T', '$(touch x)', '--needs', 'resume:b1', '--option',
                    json.dumps({'label': 'Go on', 'effect': 'it goes on', 'argv': [self.tool, 'answer', 'b1', '--no', 'x']}),
                    '--option', json.dumps({'label': 'By hand'}))

    def test_it_runs_the_stored_command(self):
        self.assertIn('applied: Go on', self.notice('choose', 'd', '1').stdout)
        self.assertEqual(self.read('ran'), 'answer b1 --no x\n')

    def test_a_command_that_asks_for_his_words_gets_them_whole_and_runs_in_his_session(self):
        words = "sí, las dos; $(touch x) 'ya'"
        self.notice('post', 'w', 'T', 'x', '--needs', 'resume:b2', '--option',
                    json.dumps({'label': 'Yes', 'argv': [self.tool, 'answer', '--order={order}']}))
        self.env['CLAUDE_CODE_SESSION_ID'] = 'cli-here'
        version = f"{self.listed()['w']['changed_at']:.3f}"
        self.assertIn('--order', self.notice('choose', 'w', '1', version, code=2).stderr)
        self.assertIn('VERSION', self.notice('choose', 'w', '1', '--order', words, code=2).stderr)
        self.assertEqual(self.read('ran'), '')
        self.notice('choose', 'w', '1', version, '--order', words)
        self.assertEqual(self.read('ran'), f'answer --order={words}\n')
        self.assertEqual(self.read('session'), 'cli-here')

    def test_a_command_that_fails_leaves_the_matter_open(self):
        with open(os.path.join(self.tmp, 'code'), 'w') as fh:
            fh.write('5')
        self.notice('choose', 'd', '1', code=1)
        self.assertIn('d', self.listed())

    def test_what_does_not_exist_or_has_no_command(self):
        self.notice('choose', 'd', '2', code=1)
        for n in ('0', '3'):
            self.notice('choose', 'd', n, code=2)
        self.assertEqual(self.read('ran'), '')

    def test_what_is_offered_without_a_sender_s_option_is_done_by_hand(self):
        self.notice('post', 'bare', 'T', 'X', '--needs', 'hand:tried')
        self.assertIn('by hand', self.notice('choose', 'bare', '1', code=1).stdout)
        self.assertIsNone(self.listed()['bare']['left_at'])

    def test_what_he_leaves_as_it_is_stays_quiet_until_it_changes(self):
        post = ('post', 'bare', 'T', 'X', '--needs', 'hand:tried', '--state')
        self.notice(*post, 'a')
        self.assertIn('applied', self.notice('choose', 'bare', '2').stdout)
        self.notice(*post, 'a')
        item = self.listed()['bare']
        self.assertTrue(item['left_at'] and item['seen_at'], item)
        self.notice(*post, 'b')
        item = self.listed()['bare']
        self.assertEqual((item['left_at'], item['seen_at']), (None, None), 'it changed: it is told again')

    def test_too_late(self):
        self.notice('resolve', 'd')
        self.notice('choose', 'd', '1', code=3)
        self.notice('choose', 'never', '1', code=3)
        self.assertEqual(self.read('ran'), '')

    def test_one_that_changed_after_it_was_explained_runs_nothing_and_says_what_it_is_now(self):
        explained = f"{self.listed()['d']['changed_at']:.3f}"
        self.notice('post', 'd', 'T', 'Much worse', '--state', 'worse', '--needs', 'resume:b1', '--option',
                    json.dumps({'label': 'Go on', 'argv': [self.tool, 'answer', 'b2']}))
        out = self.notice('choose', 'd', '1', explained, code=3).stdout
        self.assertIn('Much worse', out)
        self.assertEqual(self.read('ran'), '')
        self.notice('choose', 'd', '1', json.loads(out[out.index('{'):])['version'])
        self.assertEqual(self.read('ran'), 'answer b2\n')

    def test_a_command_taken_off_the_list_later_is_not_run(self):
        with open(os.path.join(self.tmp, 'config', 'notices.json'), 'w') as fh:
            json.dump({'checks': [f'{self.tool} answer'], 'commands': []}, fh)
        self.notice('choose', 'd', '1', code=1)
        self.assertEqual(self.read('ran'), '')


class Sessions(Base):
    def setUp(self):
        super().setUp()
        self.notice('post', 'd', 'T', 'x', '--needs', 'hand:x')
        self.folder = os.path.join(self.state, 'explanations')
        now = time.time()
        self.record([{'id': 'one', 'matters': [['d', '', 'normal']], 'opened_at': now - 900},
                     {'id': 'old', 'matters': [['d', '', 'normal']], 'opened_at': now - 25 * 3600},
                     {'id': 'done', 'matters': [['gone', '', 'normal']], 'opened_at': now - 900}])
        os.makedirs(os.path.join(self.tmp, 'app'))
        for name, cli, cwd, age, archived in (('a', 'old', self.folder, 25, False), ('b', 'draft', self.folder, 30, False),
                                              ('one', 'one', self.folder, 0.25, False), ('done', 'done', self.folder, 0.25, False),
                                              ('c', 'fresh-draft', self.folder, 1, False), ('d', 'work', '/some/project', 90, False),
                                              ('e', 'gone-draft', self.folder, 90, True)):
            with open(os.path.join(self.tmp, 'app', f'local_{name}.json'), 'w') as fh:
                json.dump({'sessionId': 'local_' + name, 'cliSessionId': cli, 'cwd': cwd, 'createdAt': (now - age * 3600) * 1000,
                           'isArchived': archived}, fh)

    def record(self, sessions):
        with open(os.path.join(self.state, 'sessions.json'), 'w') as fh:
            json.dump({'sessions': sessions, 'drafted': {'d': time.time() - 3600}}, fh)

    def rows(self, *args):
        return {r['app'] or r['id'] for r in json.loads(self.notice('sessions', '--json', *args).stdout)}

    def test_finished_are_the_solved_the_forgotten_and_the_old_drafts(self):
        self.assertEqual(self.rows(), {'local_one', 'local_a', 'local_done', 'local_b', 'local_c'})
        self.assertEqual(self.rows('--finished'), {'local_a', 'local_done', 'local_b'})
        self.notice('resolve', 'd')
        self.assertIn('local_one', self.rows('--finished'))
        self.assertIn('local_c', self.rows('--finished'), 'what it was opened for is solved')

    def test_one_whose_decision_he_has_taken_is_finished_and_one_that_waits_for_it_is_not(self):
        self.assertNotIn('local_one', self.rows('--finished'))
        self.notice('choose', 'd', '2')
        self.assertIn('local_one', self.rows('--finished'), 'he left it as it is')

    def test_once_archived_it_is_not_listed_again(self):
        for ident in ('local_a', 'done', 'local_b'):    # by either of its identifiers
            self.notice('sessions', '--archived', ident)
        self.assertEqual(self.rows('--finished'), set())
        self.notice('sessions', '--archived', 'local_d', code=1)


class Inspect(Base):
    def test_doctor_names_what_is_missing(self):
        self.notice('post', 'k', 'T', 'x')
        with open(os.path.join(self.state, 'items', 'x.json'), 'w') as fh:
            fh.write('{')
        out = self.notice('doctor', code=1).stdout
        self.assertRegex(out, r'BAD service +not running')
        self.assertRegex(out, r'BAD desktop')
        self.assertRegex(out, r'BAD matters +1 open, 1 damaged')

    def test_replay(self):
        path = os.path.join(self.tmp, 'log')
        with open(path, 'w') as fh:
            for minute in range(60):
                fh.write(f'2027-01-01T08:{minute:02}:00+01:00\tWaiting {minute}\tsomething\n')
            fh.write('not a line of the log\n2027-01-01T20:00:00+01:00\tOther\tthing\n')
        result = json.loads(self.notice('replay', path, '--json').stdout)
        self.assertEqual(result, {'before': 61, 'matters': 2, 'after': 2})
        self.notice('replay', '/nonexistent', code=2)

    def test_open_with_nothing_waiting(self):
        self.assertIn('Already solved', self.notice('open').stdout)

    def test_open_ends_what_is_over_and_says_so(self):
        self.notice('post', 'k', 'T', 'x', '--needs', 'hand:x', '--check', json.dumps([self.tool, 'still']))
        self.program('tool', 'exit 1')
        self.assertIn('Already solved', self.notice('open').stdout)
        self.assertEqual(self.listed(), {})

    def test_what_he_opened_by_command_leaves_the_screen(self):
        self.program('claude', 'exit 1')
        self.program('systemd-run', 'while [ "$1" != -- ]; do shift; done; shift; exec "$@"')
        self.program('xdg-open', f'printf "%s" "$1" > {self.tmp}/opened')
        self.env['PATH'] = f'{self.tmp}:/usr/bin:/bin'
        self.notice('post', 'k', 'T', 'x', '--needs', 'hand:x')
        def revision():
            with open(os.path.join(self.state, 'rev.json')) as fh:
                return json.load(fh)['rev']
        before = revision()
        self.notice('open')
        self.assertIn('claude://code/new', self.read('opened'))
        self.assertTrue(self.listed()['k']['seen_at'])
        self.assertGreater(revision(), before, 'the service looks again')

    def test_the_list_says_why_nothing_comes_out_while_he_is_away(self):
        self.notice('post', 'k', 'T', 'x', '--needs', 'hand:x')
        self.service()
        with open(os.path.join(self.state, 'service.json'), 'w') as out:
            json.dump({'processed_rev': 1, 'present': False}, out)
        self.assertEqual(self.listed()['k']['why'], 'waiting for the return')


class Serve(Base):
    def test_a_second_one_does_not_start(self):
        self.service()
        self.assertIn('another one', self.notice('serve', code=78).stderr)

    def test_without_gio_it_says_so_and_does_not_insist(self):
        os.makedirs(os.path.join(self.tmp, 'gi'))
        with open(os.path.join(self.tmp, 'gi', '__init__.py'), 'w') as fh:
            fh.write('raise ImportError("no gi")')
        self.env['PYTHONPATH'] = self.tmp
        self.assertIn('python3-gi', self.notice('serve', code=78).stderr)


if __name__ == '__main__':
    unittest.main()
