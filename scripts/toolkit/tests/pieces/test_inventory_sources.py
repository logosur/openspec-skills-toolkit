"""The source of sessions of the supervision inventory: one thing is planted, and its row must say the facts.

Every test plants something in a throwaway machine (a synthetic /proc, records of sessions, locks, transcripts) and reads
what the source reports. The rows of helpers, commands and processes come with their sources (`V-nn`: verification plan)."""
import json
import os
import textwrap

from scripts.toolkit.tests.pieces import test_supervisor_stalls as stalls_base
from scripts.toolkit.tests.pieces.test_supervisor_waits_signal import spawn, stop

LOOK = '''
from dataclasses import asdict
from supervisor.inventory import sources
ctx = sources.context(NOW)
result = {t.id: asdict(t) for s in sources.sources() for t in (s.measure(ref, ctx) for ref in s.find(ctx))}
'''


class SessionWorld(stalls_base.StallBase):
    """A supervised project with a child session (`cli-a`) and a live supervisor at rest with its watcher."""

    def setUp(self):
        super().setUp()
        self.app_record('local_a', 'cli-a', title='child work')
        proc = spawn(['sleep', '600'])
        self.addCleanup(stop, proc)
        self.sup_pid = proc.pid
        self.add_session(self.sup_pid, session='cli-sup', host='local_sup', cwd=self.repo_dir)
        self.app_record('local_sup', 'cli-sup', title='supervisor')
        self.supervisor_did([(1, None, 'text', 'watching')])

    # ------------------------------------------------------------ planting

    def app_record(self, local, cli, title='', **more):
        self.write(os.path.join(self.tmp, 'app', 'one', 'two', f'{local}.json'), json.dumps(dict(
            {'sessionId': local, 'cliSessionId': cli, 'cwd': self.repo_dir, 'originCwd': self.repo_dir, 'title': title,
             'isArchived': False, 'lastActivityAt': int((self.now - 60) * 1000)}, **more)))

    def supervisor_did(self, events):
        return self.place(os.path.join(self.folder(), 'cli-sup.jsonl'), events)

    def add_watcher(self, pid=99001):
        self.add_proc(pid, self.sup_pid, ['python3', '/h/.claude/scripts/supervisor-lock', 'wait', '--owner', 'local_sup'],
                      age=300, cwd=self.repo_dir)
        return pid

    # ------------------------------------------------------------ looking

    def look(self, before=''):
        return self.py(textwrap.dedent(before) + LOOK)

    def sup(self, **kw):
        return self.look(**kw)['session:local_sup']


class RowsTest(SessionWorld):
    def test_one_row_for_each_session_that_is_not_archived(self):           # V-01, V-02 (sessions)
        self.app_record('local_old', 'cli-old', isArchived=True)
        self.app_record('local_idle', 'cli-idle', title='left open')
        self.write(os.path.join(self.folder(), 'cli-idle.jsonl'), self.records([(600, None, 'text', 'done')]))
        rows = self.look()
        self.assertEqual(sorted(rows), ['session:local_a', 'session:local_idle', 'session:local_sup'])
        self.assertEqual({k: (r['kind'], r['state']) for k, r in rows.items()}, {
            'session:local_a': ('session', 'rest'), 'session:local_idle': ('session', 'rest'),
            'session:local_sup': ('supervisor', 'rest')})
        self.assertEqual((rows['session:local_a']['label'], rows['session:local_a']['project']),
                         ('child work', self.repo_dir))

    def test_the_watcher_is_its_live_process_and_the_lock_says_nothing(self):   # V-25, V-32, V-33
        self.assertIsNone(self.sup()['marks']['watcher'])
        pid = self.add_watcher()
        row = self.sup()
        self.assertEqual((row['marks']['watcher'], row['marks']['alive'], row['evidence']['watcher']),
                         (pid, True, {'pid': pid}))

    def test_a_hung_turn_says_its_last_step_and_what_it_had_running(self):  # V-26, V-27
        self.supervisor_did([(30, 0, 'Read', {'file_path': '/x'}), (25, None, 'Bash', 'cat /dev/stdin')])
        self.add_wait(99002, self.sup_pid, 'cat /dev/stdin', age=1500, cwd=self.repo_dir)
        self.add_watcher()
        self.agent('h1', [(2, None, 'Read', {'file_path': '/y'})])
        os.rename(os.path.join(self.folder(), 'cli-a', 'subagents'), os.path.join(self.tmp, 'sub'))
        os.makedirs(os.path.join(self.folder(), 'cli-sup'))
        os.rename(os.path.join(self.tmp, 'sub'), os.path.join(self.folder(), 'cli-sup', 'subagents'))
        row = self.sup()
        self.assertEqual((row['state'], row['waits']), ('turn', []))
        evidence = row['evidence']
        self.assertEqual(evidence['open_order']['kind'], 'Bash')
        self.assertTrue(evidence['open_order']['has_process'])
        self.assertEqual(evidence['last_step']['kind'], 'Bash')
        self.assertAlmostEqual(evidence['last_step']['at'], self.now - 25 * 60, delta=1)
        self.assertEqual([(b['kind'], b['label']) for b in evidence['background']],
                         [('command', 'cat /dev/stdin'), ('helper', 'pieza h1')])    # never its own watcher
        self.assertEqual((evidence['app_session'], evidence['cli_session'], evidence['pid']),
                         ('local_sup', 'cli-sup', self.sup_pid))
        self.assertTrue(evidence['pid_started'])

    def test_a_secret_in_a_command_is_not_shown(self):                       # V-57
        self.supervisor_did([(30, None, 'Bash', 'cat /dev/stdin')])
        self.add_wait(99002, self.sup_pid, 'mysql --password hunter2 TOKEN=hunter3 dump', age=1500, cwd=self.repo_dir)
        self.add_watcher()
        shown = json.dumps(self.sup())
        self.assertIn('mysql', shown)
        self.assertNotIn('hunter', shown)

    def test_a_long_turn_is_not_read_whole_for_its_waits_and_helpers(self):
        self.supervisor_did([(30, 30, 'Read', {'file_path': '/x'}), (25, None, 'Bash', 'cat /dev/stdin')])
        self.add_wait(99002, self.sup_pid, 'cat /dev/stdin', age=1500, cwd=self.repo_dir)
        self.add_watcher()
        row = self.sup(before='''
            from supervisor import stalls
            def never(path, now, main=False, since=None):
                assert not main, 'the main thread was scanned whole'
            stalls.scan = never
            ''')
        self.assertEqual([b['label'] for b in row['evidence']['background']], ['cat /dev/stdin'])   # null when it raised

    def test_a_test_that_runs_is_a_wait(self):                              # V-34
        self.supervisor_did([(30, 0, 'Read', {'file_path': '/x'}), (9, None, 'Bash', 'make test')])
        self.add_wait(99003, self.sup_pid, 'make test', age=540, cwd=self.repo_dir)
        wait, = self.sup()['waits']
        self.assertEqual(wait['kind'], 'running')
        self.assertAlmostEqual(wait['since'], self.now - 540, delta=2)

    def test_an_order_that_ends_at_once_open_and_without_a_process(self):   # V-30
        self.supervisor_did([(20, None, 'Read', {'file_path': '/x'})])
        row = self.sup()
        self.assertEqual(row['state'], 'approval')
        self.assertAlmostEqual(row['marks']['pending_since'], self.now - 1200, delta=1)
        self.supervisor_did([(20, None, 'AskUserQuestion', {'questions': []})])
        self.assertEqual(self.sup()['state'], 'dialog')

    def test_cut_in_the_middle(self):                                       # V-31
        os.remove(os.path.join(self.cli, f'{self.sup_pid}.json'))
        self.supervisor_did([(20, 0, 'Read', {'file_path': '/x'})])
        row = self.sup()
        self.assertEqual((row['state'], row['marks']['alive'], row['evidence']['pid']), ('dead', False, None))

    def test_a_supervision_whose_session_is_gone(self):
        os.remove(os.path.join(self.cli, f'{self.sup_pid}.json'))
        self.app_record('local_sup', 'cli-sup', isArchived=True)
        row = self.sup()
        self.assertEqual((row['kind'], row['state']), ('supervisor', 'vacant'))
        self.assertTrue(row['marks']['heartbeat'])

    def test_the_usage_limit_and_when_it_is_renewed(self):                  # V-37
        path = self.supervisor_did([(20, None, 'text', "You've hit your limit · resets 11:59pm (Europe/Madrid)")])
        with open(path) as fh:
            rec = json.loads(fh.read())
        rec.update(isApiErrorMessage=True, error='rate_limit')
        self.write(path, json.dumps(rec) + '\n')
        row = self.sup()
        self.assertEqual((row['state'], row['waits'][0]['kind']), ('limit', 'limit'))
        self.assertGreater(row['waits'][0]['until'], self.now - 1200)
        self.assertEqual(row['evidence']['limit_until'], row['waits'][0]['until'])

    def test_a_transcript_that_cannot_be_read(self):                        # V-12
        os.remove(os.path.join(self.folder(), 'cli-sup.jsonl'))
        self.assertIn('transcript', self.sup()['error'])

    def test_a_supervisor_left_asleep_by_order_is_no_row(self):
        rows = self.look(before='''
            import types, supervisor
            fake = types.ModuleType('supervisor.asleep')
            fake.lock = lambda owner: owner.get('session_id') == 'local_sup'
            sys.modules['supervisor.asleep'] = supervisor.asleep = fake
        ''')
        self.assertEqual(sorted(rows), ['session:local_a'])

    def test_looking_for_supervisors_only_opens_no_other_record(self):
        self.app_record('local_idle', 'cli-idle')
        result = self.py(textwrap.dedent('''
            from supervisor import census
            from supervisor.inventory import sources
            from supervisor.inventory.sources import sessions
            import os
            asked, real = [], census.read_json_files
            census.read_json_files = lambda pattern, **kw: asked.append(os.path.basename(pattern)) or real(pattern, **kw)
            ctx = sources.context(NOW)
            result = [[r['id'] for r in sessions.find(ctx, supervisors_only=True)], asked]
        '''))
        self.assertEqual(result[0], ['local_sup'])
        self.assertNotIn('local_*.json', result[1])

    def test_a_list_of_processes_that_comes_empty_is_a_failure(self):       # V-13
        result = self.py(textwrap.dedent('''
            import os
            from supervisor.inventory import sources
            os.environ['SUPERVISOR_PROC_ROOT'] = '/nowhere'
            try:
                sources.context(NOW)
                result = 'read'
            except OSError as exc:
                result = str(exc)
        '''))
        self.assertIn('processes', result)
