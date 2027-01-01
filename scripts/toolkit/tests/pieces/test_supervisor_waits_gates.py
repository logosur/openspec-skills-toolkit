"""The turn-end gates of dead waits: the lock owner's (reads the watcher's cache) and a supervised session's own
(reads only its own process subtree)."""
import json
import os
import shutil
import subprocess
import sys
import time

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_supervisor_waits import LOOP
from scripts.toolkit.tests.pieces.test_supervisor_waits_signal import SignalBase

WATCHER = '~/.claude/scripts/supervisor-lock wait --owner local_sup --timeout 600'


LIB = str(REPO_ROOT / 'global/scripts/lib')
CARRIED = '''
import sys
sys.path.insert(0, sys.argv[1])
from supervisor import missions
key = sys.argv[2]
for sid in sys.argv[3:]:
    rec = missions.open_(key, goal='the work of the test', source={'kind': 'backlog', 'ref': 'r'},
                         finish=['integration'], kind='support', owner='root')
    missions.update(key, rec['id'], lambda one: missions.set_carrier(one, 'session', sid))
    missions.update(key, rec['id'], lambda one: one.update(state='parked', park={'by': 'words', 'words': 'leave it', 'why': 'w',
                                                                             'at': one['opened'], 'times': 1}))
'''


class GateBase(SignalBase):
    def setUp(self):
        super().setUp()
        self.env.update(SUPERVISOR_SELFTEST_NO_REPORT='1', SUPERVISOR_SELFTEST_NO_TITLES='1',
                        SUPERVISOR_SESSIONS_DIR=self.cli)
        # the supervisor's own CLI process: a synthetic entry under the test runner's real pid
        self.owner_pid = os.getpid()
        self.add_session(self.owner_pid, session='cli-sup', host='local_sup', cwd=self.repo_dir)
        self.carried_by_a_mission('local_a')

    def carried_by_a_mission(self, *ids):
        """The hierarchy is on and each of these sessions carries a mission that is set aside, so only the controls under
        test speak: a session with no mission would add its own line (H7)."""
        subprocess.run([sys.executable, '-c', CARRIED, LIB, self.key, *ids], env=self.env, check=True, timeout=30)

    def stop(self, session, tasks=True):
        payload = {'hook_event_name': 'Stop', 'session_id': session, 'cwd': self.repo_dir, 'stop_hook_active': False,
                   'last_assistant_message': 'Sigo con ello.'}
        if tasks:
            payload['background_tasks'] = [{'status': 'running', 'command': WATCHER}]
        r = self.hook(payload)
        return json.loads(r.stdout)['reason'] if r.stdout.strip() else ''

    def hook(self, payload):
        import subprocess
        import sys
        from scripts.toolkit.tests.pieces.test_supervisor_waits_signal import ENTRY
        r = subprocess.run([sys.executable, ENTRY, 'hook'], input=json.dumps(payload), capture_output=True, text=True,
                           env=self.env, timeout=60, cwd=self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        return r


class OwnerGateTest(GateBase):
    def setUp(self):
        super().setUp()
        self.add_wait(101, self.cli_pid, LOOP, age=30 * 60, cwd=self.repo_dir)
        self.assertEqual(len(self.deadwaits(self.watch())), 1)     # announces and writes the cache the gate reads

    def test_unattended_dead_wait(self):
        reason = self.stop('cli-sup')
        self.assertIn('supervisor-lock waits --text local_a', reason)
        self.assertIn('--sent local_a --pid 101', reason)

    def test_attended(self):
        self.cli_run('waits', '--dir', self.repo_dir, '--sent', 'local_a', '--pid', '101', '--delivery', 'delivered')
        self.assertEqual(self.stop('cli-sup'), '')

    def test_a_failed_delivery_does_not_count(self):
        self.cli_run('waits', '--dir', self.repo_dir, '--sent', 'local_a', '--pid', '101', '--delivery', 'error')
        self.assertIn('waits --text local_a', self.stop('cli-sup'))

    def test_bounded(self):
        first, second, third = (self.stop('cli-sup') for _ in range(3))
        self.assertIn('waits --text local_a', first)
        self.assertIn('waits --text local_a', second)
        self.assertEqual(third, '')

    def test_a_corrupt_counter_file_cannot_make_the_block_repeat(self):
        # review m6: damaged counters are not «nothing counted yet»; the turn goes through and the file is reset
        blocks = os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'waits', f'{self.key}.blocks.json')
        self.assertIn('waits --text local_a', self.stop('cli-sup'))
        for damage in ('{not json', '[1, 2]', '"text"'):
            with self.subTest(damage=damage):
                with open(blocks, 'w') as fh:
                    fh.write(damage)
                self.assertEqual(self.stop('cli-sup'), '')
                with open(blocks) as fh:
                    self.assertIsInstance(json.load(fh), dict)

    def test_a_counter_that_is_not_a_whole_finite_number_resets_the_file(self):
        # second review: json reads NaN and Infinity; a count like that must never block for ever or never block
        blocks = os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'waits', f'{self.key}.blocks.json')
        self.assertIn('waits --text local_a', self.stop('cli-sup'))
        with open(blocks) as fh:
            written = json.load(fh)
        name = next(iter(written))
        for label, entry in (('NaN', '{"n": NaN, "at": 1e12}'), ('Infinity', '{"n": Infinity, "at": 1e12}'),
                             ('negative', '{"n": -5, "at": 1e12}'), ('text', '{"n": "two", "at": 1e12}'),
                             ('a float', '{"n": 0.5, "at": 1e12}'), ('an endless time', '{"n": 0, "at": Infinity}')):
            with self.subTest(label=label):
                with open(blocks, 'w') as fh:
                    fh.write('{%s: %s}' % (json.dumps(name), entry))
                self.assertEqual(self.stop('cli-sup'), '')
                with open(blocks) as fh:
                    self.assertEqual(json.load(fh), {})

    def test_every_dead_wait_is_in_one_block_and_the_limits_do_not_grow(self):
        # review C-c: one block per turn end for all of them, not one per wait on consecutive turn ends
        # younger than 40 minutes: from there the account that nobody gave (TASKOVERDUE) holds the turn on its own
        self.add_wait(102, self.cli_pid, 'until [ -f /tmp/second-result ]; do sleep 5; done', age=31 * 60, cwd=self.repo_dir)
        self.add_wait(103, self.cli_pid, 'until [ -f /tmp/third-result ]; do sleep 5; done', age=32 * 60, cwd=self.repo_dir)
        self.watch(timeout='2')
        first = self.stop('cli-sup')
        for pid in (101, 102, 103):
            self.assertIn(f'--sent local_a --pid {pid}', first)
        self.assertEqual(first.count('waits --text local_a'), 1)
        self.assertIn('waits --text local_a', self.stop('cli-sup'))          # the second block of the limit of 2
        self.assertEqual(self.stop('cli-sup'), '')                           # and no third, for any of the three

    def test_the_supervisors_own_dead_wait(self):
        self.cli_run('waits', '--dir', self.repo_dir, '--sent', 'local_a', '--pid', '101', '--delivery', 'delivered')
        self.add_wait(201, self.owner_pid, 'until [ -f /tmp/own-result ]; do sleep 5; done', age=30 * 60, cwd=self.repo_dir)
        self.watch(timeout='2')
        reason = self.stop('cli-sup')
        self.assertIn('espera propia muerta', reason)
        self.assertIn('kill 201', reason)

    def test_a_session_the_developer_drives_does_not_block(self):
        cache_path = os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'waits', f'{self.key}.cache.json')
        with open(cache_path) as fh:
            cache = json.load(fh)
        cache['waits'][0]['driven'] = True
        with open(cache_path, 'w') as fh:
            json.dump(cache, fh)
        self.assertEqual(self.stop('cli-sup'), '')

    def test_a_wait_that_ended_after_the_cache_was_written_blocks_nothing(self):
        # the watcher does not run during the supervisor's turn: the cache can name a process that is gone (review C2)
        shutil.rmtree(os.path.join(self.proc, '101'))
        self.assertEqual(self.stop('cli-sup'), '')
        self.assertEqual([w for w in self.cache()['waits'] if w['pid'] == 101], [])

    def test_a_reused_pid_is_not_the_wait_of_the_cache(self):
        shutil.rmtree(os.path.join(self.proc, '101'))
        self.add_wait(101, self.cli_pid, 'sleep 1', age=5, cwd=self.repo_dir)
        self.assertEqual(self.stop('cli-sup'), '')

    def test_a_wait_that_is_still_there_still_blocks(self):
        self.assertIn('waits --text local_a', self.stop('cli-sup'))

    def sent_path(self):
        return os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'waits', f'{self.key}.sent.json')

    def test_a_corrupt_record_of_deliveries_counts_as_none(self):
        # review C3: an entry that is not an object used to raise and end the whole chain of blocks
        wid = [w for w in self.cache()['waits'] if w['pid'] == 101][0]['wid']
        for body in (json.dumps({wid: 'garbage'}), json.dumps({wid: ['delivered']}), '{broken', json.dumps([1, 2])):
            with self.subTest(body=body):
                with open(self.sent_path(), 'w') as fh:
                    fh.write(body)
                self.assertIn('waits --text local_a', self.stop('cli-sup'))
                for name in os.listdir(os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'waits')):
                    if name.endswith('.blocks.json'):
                        os.unlink(os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'waits', name))

    def test_a_corrupt_count_of_blocks_does_not_stop_the_blocks(self):
        # second review: a count that is not a whole number is a damaged file: this turn goes through, the file is reset
        # and the blocks go on from nothing, so the damage neither repeats the block nor silences it
        with open(os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'waits', f'{self.key}.blocks.json'), 'w') as fh:
            wid = [w for w in self.cache()['waits'] if w['pid'] == 101][0]['wid']
            json.dump({f'{wid}#1': {'n': 'many', 'at': time.time()}}, fh)
        self.assertEqual(self.stop('cli-sup'), '')
        self.assertIn('waits --text local_a', self.stop('cli-sup'))

    def test_a_block_that_raises_does_not_silence_the_next(self):
        out = self.py("""
            from supervisor import hook
            def boom():
                raise ValueError('corrupt state file')
            result = [hook.first_block((('a', boom), ('b', lambda: ''), ('c', lambda: 'second'), ('d', lambda: 'third'))),
                      hook.first_block((('a', boom),))]
            """)
        self.assertEqual(out, ['second', ''])

    def test_a_stale_cache_blocks_nothing(self):
        cache_path = os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'waits', f'{self.key}.cache.json')
        with open(cache_path) as fh:
            cache = json.load(fh)
        cache['time'] = time.time() - 3600
        with open(cache_path, 'w') as fh:
            json.dump(cache, fh)
        self.assertEqual(self.stop('cli-sup'), '')

    def test_a_broken_cache_fails_open(self):
        with open(os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'waits', f'{self.key}.cache.json'), 'w') as fh:
            fh.write('{broken')
        self.assertEqual(self.stop('cli-sup'), '')


class OwnGateTest(GateBase):
    def test_a_child_ends_its_turn_with_a_dead_loop(self):
        self.add_wait(101, self.cli_pid, LOOP, age=30 * 60, cwd=self.repo_dir)
        reason = self.stop('cli-a', tasks=False)
        self.assertTrue(reason.startswith('[espera muerta]'), reason)
        self.assertIn('pid 101', reason)
        self.assertIn('UNBOUNDED', reason)

    def test_once_per_wait_and_class(self):
        self.add_wait(101, self.cli_pid, LOOP, age=30 * 60, cwd=self.repo_dir)
        self.assertNotEqual(self.stop('cli-a', tasks=False), '')
        self.assertEqual(self.stop('cli-a', tasks=False), '')
        self.add_wait(102, self.cli_pid, 'until [ -f /tmp/other-result ]; do sleep 5; done', age=40 * 60,
                      cwd=self.repo_dir)
        self.assertIn('pid 102', self.stop('cli-a', tasks=False))

    def test_several_dead_waits_give_one_block(self):
        # review C-c: a session with six dead waits used to get six blocks on six consecutive turn ends
        for n in range(6):
            self.add_wait(101 + n, self.cli_pid, 'until [ -f /tmp/result-%d ]; do sleep 5; done' % n, age=30 * 60 + n,
                          cwd=self.repo_dir)
        first = self.stop('cli-a', tasks=False)
        self.assertTrue(first.startswith('[espera muerta]'), first)
        for n in range(6):
            self.assertIn(f'pid {101 + n},', first)
        self.assertEqual(self.stop('cli-a', tasks=False), '')

    def test_a_legitimate_wait_does_not_block(self):
        self.add_wait(101, self.cli_pid, 'timeout 900 ' + LOOP, age=30 * 60, cwd=self.repo_dir)
        self.assertEqual(self.stop('cli-a', tasks=False), '')

    def test_only_its_own_subtree_is_read(self):
        self.add_wait(201, self.owner_pid, LOOP, age=30 * 60, cwd=self.repo_dir)     # the supervisor's, not the child's
        self.assertEqual(self.stop('cli-a', tasks=False), '')

    def test_the_questions_session_is_covered_too(self):
        self.add_session(os.getppid(), session='cli-box', host='local_box', cwd=self.repo_dir)
        self.write(os.path.join(self.tmp, 'app', 'acct', 'org', 'local_box.json'),
                   json.dumps({'sessionId': 'local_box', 'cliSessionId': 'cli-box', 'cwd': self.repo_dir,
                               'title': 'Preguntas de la supervisión de demo', 'lastActivityAt': 5}))
        self.add_wait(301, os.getppid(), LOOP, age=30 * 60, cwd=self.repo_dir)
        self.assertTrue(self.stop('cli-box', tasks=False).startswith('[espera muerta]'))

    def test_the_hook_stays_fast_with_two_thousand_processes(self):
        self.add_wait(101, self.cli_pid, LOOP, age=30 * 60, cwd=self.repo_dir)
        for n in range(2000):
            self.add_proc(10_000 + n, 1, ['worker', str(n)], age=100, fds=[])
        started = time.monotonic()
        reason = self.stop('cli-a', tasks=False)
        self.assertLess(time.monotonic() - started, 4.0)
        self.assertTrue(reason.startswith('[espera muerta]'), reason)
