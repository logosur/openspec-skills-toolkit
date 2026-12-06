"""DEADWAIT: the watcher's poll, its escalation, the `waits` command and the delivery record.

A real project (a git repository with a supervisor lock) whose sessions are CLI records; the processes under the CLI
pid are a synthetic /proc whose clock is the real one."""
import json
import os
import signal
import subprocess
import sys
import time

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_supervisor_waits import LOOP, WaitsBase

ENTRY = str(REPO_ROOT / 'global/scripts/supervisor-lock')


def stop(proc):
    """End a process the test started itself (never anybody else's), with every process of its own group: the tests
    start each one in a new session, so the group is only theirs. Nothing they start inherits the runner's output, so
    a leftover could not keep a `| tee` of the suite open either."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        pass
    proc.wait()


def spawn(argv):
    """A process of the test, in its own session and without the runner's stdin, stdout or stderr."""
    return subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True)


class SignalBase(WaitsBase):
    """A supervised project with one child session whose CLI process (a real, live pid) has a wait under it."""

    def setUp(self):
        super().setUp()
        self.set_clock(int(time.time()) - 100_000, time.time())
        self.env.update(SUPERVISOR_APP_SESSIONS_GLOB=os.path.join(self.mkdir('app'), '*', '*', 'local_*.json'),
                        SUPERVISOR_NUDGE='', SUPERVISOR_NOTIFY='', SUPERVISOR_USAGE='unknown',
                        PROJECT_PAUSE_BIN=str(REPO_ROOT / 'global/scripts/project-pause'),
                        PROJECT_PAUSE_HOME=self.mkdir('pause'), GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_CONFIG_SYSTEM=os.devnull)
        self.repo_dir = self.mkdir('demo')
        subprocess.run(['git', 'init', '-q', self.repo_dir], check=True, env=self.env)
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '--allow-empty', '-m', 'i'],
                       cwd=self.repo_dir, check=True, capture_output=True, env=self.env)
        self.assertEqual(self.cli_run('acquire', '--dir', self.repo_dir, '--session', 'local_sup').returncode, 0)
        self.assertEqual(self.cli_run('beat', '--dir', self.repo_dir, '--session', 'local_sup',
                                      '--mailbox', 'local_box').returncode, 0)
        self.key = json.loads(self.cli_run('project', '--dir', self.repo_dir, '--json').stdout)['key']
        # the "CLI process" of the child is a real process, so the census sees the session as live
        self.child_proc = spawn(['sleep', '600'])
        self.addCleanup(stop, self.child_proc)
        self.cli_pid = self.child_proc.pid
        self.add_session(self.cli_pid, cwd=self.repo_dir)

    def cli_run(self, *args, timeout=120):
        return subprocess.run([sys.executable, ENTRY, *args], capture_output=True, text=True, env=self.env,
                              timeout=timeout, cwd=self.tmp)

    def watch(self, timeout='3', guard=True):
        extra = ['--guard'] if guard else []
        r = self.cli_run('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--interval', '0.2',
                         '--timeout', timeout, '--all-idle-after', '0', *extra, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.splitlines()

    def deadwaits(self, lines):
        return [l for l in lines if l.startswith('DEADWAIT')]

    def cache(self):
        with open(os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'waits', f'{self.key}.cache.json')) as fh:
            return json.load(fh)


class PollTest(SignalBase):
    def test_first_announcement(self):
        self.add_wait(101, self.cli_pid, LOOP, age=30 * 60, cwd=self.repo_dir)
        lines = self.deadwaits(self.watch())
        self.assertEqual(len(lines), 1, lines)
        self.assertRegex(lines[0], r'^DEADWAIT local_a UNBOUNDED pid=101 \d+ min step=1 «until \[ -f /tmp/some-result \]')
        self.assertIn('sin ningún límite de tiempo', lines[0])
        record, = self.cache()['waits']
        self.assertEqual((record['session'], record['class'], record['dead'], record['step']),
                         ('local_a', 'UNBOUNDED', True, 1))

    def test_a_live_wait_is_cached_and_never_signalled(self):
        self.add_wait(101, self.cli_pid, 'timeout 900 ' + LOOP, age=30 * 60, cwd=self.repo_dir)
        self.assertEqual(self.deadwaits(self.watch()), [])
        record, = self.cache()['waits']
        self.assertEqual((record['class'], record['dead']), ('LIVE', False))

    def test_not_repeated_inside_the_interval(self):
        self.add_wait(101, self.cli_pid, LOOP, age=30 * 60, cwd=self.repo_dir)
        self.assertEqual(len(self.deadwaits(self.watch())), 1)
        self.assertEqual(self.deadwaits(self.watch(timeout='1')), [])

    def test_escalation(self):
        self.add_wait(101, self.cli_pid, LOOP, age=30 * 60, cwd=self.repo_dir)
        out = self.py('''
            project = {'key': 'demo'}
            rows = [{'id': 'local_a', 'cli': 'cli-a', 'live': True}]
            first = waits.poll(project, 'local_sup', rows, NOW)
            same = waits.poll(project, 'local_sup', rows, NOW + 600)
            second = waits.poll(project, 'local_sup', rows, NOW + 31 * 60)
            third = waits.poll(project, 'local_sup', rows, NOW + 62 * 60)
            fourth = waits.poll(project, 'local_sup', rows, NOW + 93 * 60)
            result = [first, same, second, third, fourth]
            ''')
        first, same, second, third, fourth = out
        self.assertEqual((len(first), same, len(second), len(third), len(fourth)), (1, [], 1, 1, 1))
        self.assertIn('step=1', first[0])
        self.assertIn('step=2', second[0])
        self.assertIn('step=3', third[0])
        self.assertIn('step=3', fourth[0])           # the last step repeats

    def test_a_session_the_developer_drives_is_not_signalled(self):
        transcript = os.path.join(self.tmp, 'cli-a.jsonl')
        stamp = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        self.write(transcript, json.dumps({'type': 'user', 'timestamp': stamp, 'origin': {'kind': 'human'},
                                           'message': {'content': 'sigue con eso'}}) + '\n')
        self.add_wait(101, self.cli_pid, LOOP, age=30 * 60, cwd=self.repo_dir)
        out = self.py('''
            rows = [{'id': 'local_a', 'cli': 'cli-a', 'live': True, 'transcript': %r}]
            lines = waits.poll({'key': 'demo'}, 'local_sup', rows, NOW)
            cache = waits.read_cache('demo', now=NOW)
            result = [lines, cache['waits'][0]['driven']]
            ''' % transcript)
        self.assertEqual(out, [[], True])

    def test_paused_project(self):
        self.add_wait(101, self.cli_pid, LOOP, age=30 * 60, cwd=self.repo_dir)
        self.write(os.path.join(self.env['PROJECT_PAUSE_HOME'], 'demo.json'),
                   json.dumps({'key': 'demo', 'checkout': os.path.realpath(self.repo_dir)}))
        proc = subprocess.Popen([sys.executable, ENTRY, 'wait', '--dir', self.repo_dir, '--owner', 'local_sup',
                                 '--guard', '--interval', '0.1', '--timeout', '1', '--all-idle-after', '0'],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env, cwd=self.tmp)
        try:
            out, _ = proc.communicate(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()                                  # a paused project's watcher holds still
            out, _ = proc.communicate()
        self.assertEqual(self.deadwaits(out.splitlines()), [])
        self.assertFalse(os.path.exists(os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'waits')))


class CommandTest(SignalBase):
    def setUp(self):
        super().setUp()
        self.add_wait(101, self.cli_pid, LOOP, age=30 * 60, cwd=self.repo_dir)
        self.add_wait(102, self.cli_pid, 'timeout 900 ' + LOOP, age=30 * 60, cwd=self.repo_dir)

    def test_list_and_json(self):
        r = self.cli_run('waits', '--dir', self.repo_dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r'DEAD local_a UNBOUNDED pid=101 .* bound=sin límite')
        self.assertRegex(r.stdout, r'WAIT local_a LIVE pid=102 ')
        self.assertIn('waits: 2 in', r.stdout)
        data = json.loads(self.cli_run('waits', '--dir', self.repo_dir, '--json').stdout)
        self.assertEqual(sorted((w['pid'], w['dead']) for w in data['waits']), [(101, True), (102, False)])
        other = self.cli_run('waits', '--dir', self.repo_dir, '--session', 'local_nobody', '--json')
        self.assertEqual(json.loads(other.stdout)['waits'], [])

    def test_text_for_a_child(self):
        r = self.cli_run('waits', '--dir', self.repo_dir, '--text', 'local_a')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith('[espera muerta]'), r.stdout)
        for needle in ('pid 101', 'UNBOUNDED', 'kill 101', 'TaskStop', 'heavy-job wait <id> --timeout', 'ask-queue add'):
            self.assertIn(needle, r.stdout)
        self.assertNotIn('pid 102', r.stdout)            # the live wait is not mentioned
        none = self.cli_run('waits', '--dir', self.repo_dir, '--text', 'local_nobody')
        self.assertEqual(none.returncode, 1)

    def test_recording_the_delivery(self):
        self.assertEqual(len(self.deadwaits(self.watch())), 1)          # the watcher writes the cache the record needs
        r = self.cli_run('waits', '--dir', self.repo_dir, '--sent', 'local_a', '--pid', '101', '--delivery', 'delivered')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), 'SENT local_a pid=101 step=1 delivered')
        with open(os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'waits', f'{self.key}.sent.json')) as fh:
            sent = json.load(fh)
        record, = sent.values()
        self.assertEqual((record['session'], record['pid'], record['delivery']), ('local_a', 101, 'delivered'))
        listing = self.cli_run('waits', '--dir', self.repo_dir).stdout
        self.assertIn('attended(step 1)', listing)

    def test_a_delivery_that_failed_is_not_attention(self):
        self.watch()
        self.cli_run('waits', '--dir', self.repo_dir, '--sent', 'local_a', '--pid', '101', '--delivery', 'error')
        self.assertNotIn('attended', self.cli_run('waits', '--dir', self.repo_dir).stdout)

    def test_recording_needs_a_known_wait_and_a_valid_delivery(self):
        self.watch()
        for args in (('--sent', 'local_a', '--pid', '999', '--delivery', 'delivered'),
                     ('--sent', 'local_a', '--pid', '101', '--delivery', 'maybe'),
                     ('--sent', 'local_a', '--delivery', 'delivered')):
            r = self.cli_run('waits', '--dir', self.repo_dir, *args)
            self.assertNotEqual(r.returncode, 0, args)


LAUNCHER = ('import subprocess, sys, time\n'
            'subprocess.Popen(["bash", "-c", sys.argv[1]])\n'
            'time.sleep(600)\n')


class ClosableTest(SignalBase):
    """`closable` and `wait-closer` over real processes: a stand-in CLI process whose Bash-tool child runs one command."""

    def setUp(self):
        super().setUp()
        os.remove(os.path.join(self.cli, f'{self.cli_pid}.json'))
        del self.env['SUPERVISOR_PROC_ROOT']
        self.projects = self.mkdir('projects')
        self.snapshots = self.mkdir('home/.claude/shell-snapshots')
        self.write(os.path.join(self.snapshots, 's.sh'), 'true\n')
        self.env.update(SUPERVISOR_PROJECTS_DIR=self.projects, SUPERVISOR_WAITS_GRACE_S='0')
        self.assertEqual(self.cli_run('beat', '--dir', self.repo_dir, '--session', 'local_sup',
                                      '--closer', 'local_closer').returncode, 0)

    def start(self, command, verdict=None):
        """A quiet child (idle for 3 h) whose CLI process has `command` running as a Bash-tool command."""
        text = f'source {self.snapshots}/s.sh && eval {command!r} < /dev/null'
        launcher = spawn([sys.executable, '-c', LAUNCHER, text])
        self.addCleanup(stop, launcher)
        old = time.time() - 3 * 3600
        words = verdict or 'Terminé lo que me pediste.'
        folder = os.path.join(self.projects, ''.join(c if c.isalnum() or c == '-' else '-' for c in self.repo_dir))
        self.write(os.path.join(folder, 'cli-a.jsonl'), '\n'.join(json.dumps(r) for r in (
            {'type': 'user', 'timestamp': '2026-12-05T08:00:00Z', 'message': {'role': 'user', 'content': 'trabaja'}},
            {'type': 'assistant', 'timestamp': '2026-12-05T08:10:00Z', 'message': {'role': 'assistant', 'content': [
                {'type': 'tool_use', 'id': 't1', 'name': 'Bash', 'input': {'command': 'make'}}]}},
            {'type': 'user', 'timestamp': '2026-12-05T08:20:00Z', 'message': {'role': 'user', 'content': [
                {'type': 'tool_result', 'tool_use_id': 't1', 'content': 'ok'}]}},
            {'type': 'assistant', 'timestamp': '2026-12-05T08:30:00Z',
             'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': words}]}})) + '\n')
        os.utime(os.path.join(folder, 'cli-a.jsonl'), (old, old))
        self.write(os.path.join(self.cli, f'{launcher.pid}.json'),
                   json.dumps({'pid': launcher.pid, 'sessionId': 'cli-a', 'hostSessionId': 'local_a', 'cwd': self.repo_dir,
                               'status': 'idle', 'updatedAt': old * 1000, 'statusUpdatedAt': old * 1000}))
        time.sleep(1.0)    # the bash child needs to exist
        return launcher

    def closable(self):
        r = self.cli_run('closable', '--dir', self.repo_dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    DEAD_LOOP = 'until kill -0 99999999 2>/dev/null; do sleep 1; done'

    def test_stuck_child(self):
        self.start(self.DEAD_LOOP)
        out = self.closable()
        self.assertRegex(out, r'STUCK local_a TARGET_DEAD pid=\d+ ')
        self.assertNotIn('WORKING local_a', out)
        self.assertNotIn('CLOSABLE local_a', out)
        self.assertIn('1 stuck on dead waits', out)

    def report(self, budget):
        return self.py('''
            from supervisor import closable, lock, projects
            project = projects.resolve_supervision(%r, None)
            with lock.Store() as store:
                owner = store.read(project['key'])
            _, _, working, _ = closable.closable_report(project, owner, budget_s=%r)
            result = [{'id': e['id'], 'stuck': 'stuck' in e} for e in working]
            ''' % (self.repo_dir, budget))

    def test_the_closing_report_classifies_inside_a_budget(self):
        # review m5: past its budget a session with a command running is working, never stuck
        self.start(self.DEAD_LOOP)
        self.assertEqual(self.report(None), [{'id': 'local_a', 'stuck': True}])
        self.assertEqual(self.report(0), [{'id': 'local_a', 'stuck': False}])

    def test_finished_child_with_a_leftover_loop(self):
        self.start(self.DEAD_LOOP, verdict='Sí, puedes cerrar. Todo quedó verificado.')
        self.assertIn('CLOSABLE local_a deadwait', self.closable())
        r = self.cli_run('wait-closer', '--dir', self.repo_dir, '--session', 'local_closer', '--timeout', '5')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r'^CLOSABLE local_a deadwait ')

    def test_a_live_wait_is_still_work(self):
        self.start('sleep 300')
        out = self.closable()
        self.assertRegex(out, r'WORKING local_a quieta .* \(pid \d+\)')
        self.assertNotIn('STUCK', out)
        self.assertNotIn('CLOSABLE local_a', out)

    def test_a_dead_wait_next_to_other_work_is_still_work(self):
        self.start(f'({self.DEAD_LOOP}) & python3 -c "import time; time.sleep(300)"')
        out = self.closable()
        self.assertNotIn('STUCK', out)
        self.assertRegex(out, r'WORKING local_a ')
