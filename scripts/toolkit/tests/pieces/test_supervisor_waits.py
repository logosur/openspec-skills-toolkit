"""The waits detector of the supervision library (global/scripts/lib/supervisor/waits.py): finding the waits of
every session, bounds, targets, classes and developer paths.

Every run uses a throwaway HOME and a synthetic /proc (SUPERVISOR_PROC_ROOT), a fake detached store
(HEAVY_JOB_DETACHED_DIR) and a fake cloud-tests (CLOUD_TESTS_BIN); the code under test runs in its own interpreter."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces._tied import tied_popen

LIB = str(REPO_ROOT / 'global/scripts/lib')
BTIME = 1_000_000
NOW = BTIME + 100_000
JOB_ID = '20261201-101500-a1b2c3'
RUN_ID = '20261201-101500-d4e5'


def bash_argv(command):
    """argv of the shell the Bash tool starts for `command`."""
    quoted = "'" + command.replace("'", "'\\''") + "'"
    return ['bash', '-c', f'source /h/.claude/shell-snapshots/snapshot-bash-1.sh 2>/dev/null || true && '
            f'shopt -u extglob 2>/dev/null || true && eval {quoted} \\< /dev/null && pwd -P >| /tmp/claude-cwd']


class WaitsBase(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='waits-test-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.btime, self.now = BTIME, NOW
        self.home = self.mkdir('home')
        self.proc = self.mkdir('proc')
        self.jobs = self.mkdir('jobs')
        self.cli = self.mkdir('cli')
        self.set_clock(BTIME, NOW)
        # the cloud ledger the code reads (no process is ever started for it) and a `cloud-tests` that records its calls
        self.cloud_state_dir = self.mkdir('cloud-ledger')
        self.cloud_calls = os.path.join(self.tmp, 'cloud-calls.log')
        self.fake_cloud = os.path.join(self.tmp, 'cloud-tests')
        self.write(self.fake_cloud, f'#!/bin/sh\necho "$@" >> {self.cloud_calls}\necho \'{{"state": "queued"}}\'\n')
        os.chmod(self.fake_cloud, 0o755)
        self.set_cloud({})
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(('SUPERVISOR_', 'HEAVY_JOB_', 'CLOUD_TESTS_', 'CLAUDE_TOOLKIT_', 'XDG_'))}
        self.env.update(HOME=self.home, CLAUDE_TOOLKIT_CONFIG_DIR=self.mkdir('toolkit-config'),
                        SUPERVISOR_LOCK_HOME=self.mkdir('lock-home'), SUPERVISOR_PROC_ROOT=self.proc,
                        SUPERVISOR_SESSIONS_DIR=self.cli, HEAVY_JOB_DETACHED_DIR=self.jobs,
                        CLOUD_TESTS_BIN=self.fake_cloud, CLOUD_TESTS_STATE=self.cloud_state_dir,
                        XDG_DOWNLOAD_DIR=self.mkdir('home/Downloads'))

    def mkdir(self, name):
        path = os.path.join(self.tmp, name)
        os.makedirs(path, exist_ok=True)
        return path

    def set_cloud(self, states, key='proj-1234'):
        """The ledger of one project, with the runs of `states` ({run: state}), as `cloud-tests` writes it."""
        self.write(os.path.join(self.cloud_state_dir, f'{key}.json'),
                   json.dumps({'project': key, 'runs': {r: {'run': r, 'state': st} for r, st in states.items()}}))

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as fh:
            fh.write(text)

    # -------------------------------------------------------- the synthetic /proc

    def set_clock(self, btime, now):
        """Boot time of the synthetic machine and the moment `now` of the code under test."""
        self.btime, self.now = btime, now
        with open(os.path.join(self.proc, 'stat'), 'w') as fh:
            fh.write(f'cpu 1 2 3\nbtime {btime}\n')

    def add_proc(self, pid, ppid, argv, age=0, cwd=None, fds=(), pgid=0):
        """A process `age` seconds old at NOW; `fds` are paths it has open; `pgid` its process group."""
        base = os.path.join(self.proc, str(pid))
        os.makedirs(os.path.join(base, 'fd'), exist_ok=True)
        with open(os.path.join(base, 'cmdline'), 'wb') as fh:
            fh.write(b'\0'.join(a.encode() for a in argv) + b'\0')
        start_ticks = int((self.now - age - self.btime) * os.sysconf('SC_CLK_TCK'))
        fields = ['S', str(ppid), str(pgid)] + ['0'] * 16 + [str(start_ticks)] + ['0'] * 5
        with open(os.path.join(base, 'stat'), 'w') as fh:
            fh.write(f'{pid} (proc) ' + ' '.join(fields) + '\n')
        if cwd:
            os.symlink(cwd, os.path.join(base, 'cwd'))
        for n, path in enumerate(fds):
            os.symlink(path, os.path.join(base, 'fd', str(3 + n)))

    def add_session(self, cli_pid, session='cli-a', host='local_a', cwd=None):
        self.add_proc(cli_pid, 1, ['claude'], age=9000)
        self.write(os.path.join(self.cli, f'{cli_pid}.json'),
                   json.dumps({'pid': cli_pid, 'sessionId': session, 'hostSessionId': host, 'cwd': cwd or self.tmp}))

    def add_wait(self, pid, parent, command, age=3000, cwd=None, fds=(), pgid=0):
        self.add_proc(pid, parent, bash_argv(command), age=age, cwd=cwd or self.tmp, fds=fds, pgid=pgid)

    def add_job(self, job_id=JOB_ID, state='finished', code=0):
        base = os.path.join(self.jobs, job_id)
        os.makedirs(base, exist_ok=True)
        self.write(os.path.join(base, 'job.json'), json.dumps({'id': job_id, 'requested_ts': self.now - 5000}))
        self.write(os.path.join(base, 'log'), 'step one\nlast line of the log\n')
        if state == 'finished':
            self.write(os.path.join(base, 'exit.json'), json.dumps({'code': code, 'ended': '2026-12-01T10:30:00+00:00'}))
        elif state in ('running', 'queued'):
            self.add_proc(900, 1, ['python3', 'heavy-job', '_detached', job_id], age=4000)
            self.write(os.path.join(base, 'runner.json'),
                       json.dumps({'pid': 900, 'admitted': 'x' if state == 'running' else None}))
        elif state == 'dead':
            self.write(os.path.join(base, 'runner.json'), json.dumps({'pid': 901, 'admitted': 'x'}))

    # -------------------------------------------------------- running the code under test

    def py(self, code, env=None):
        prog = ('import json, sys\nsys.path.insert(0, %r)\nfrom supervisor import waits\nNOW = %r\n' % (LIB, self.now)
                + textwrap.dedent(code) + '\nprint(json.dumps(result))\n')
        r = subprocess.run([sys.executable, '-c', prog], capture_output=True, text=True, timeout=60, cwd=self.tmp,
                           env=dict(self.env, **(env or {})))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def rows_for(self, *ids):
        return [{'id': f'local_{i}', 'cli': f'cli-{i}', 'live': True} for i in ids]

    def waits_of(self, rows=None):
        return self.py('''
            snap = waits.snapshot()
            rows = %r
            result = waits.session_waits(rows, snap, NOW)
            ''' % (rows or self.rows_for('a'),))

    def classify(self, command, pid=101, **cfg):
        """(class, proof) of the Bash-tool command running as `pid`."""
        return self.py('''
            snap = waits.snapshot()
            env = waits.Env(snap, NOW, **%r)
            wait = waits.parse_wait(%r)
            result = list(waits.classify(wait, %d, env))
            ''' % (cfg, command, pid))

    def parse(self, command):
        return self.py('result = waits.parse_wait(%r)' % command)


LOOP = 'until [ -f /tmp/some-result ]; do sleep 5; done'


class DiscoveryTest(WaitsBase):
    def test_a_childs_background_loop_is_found(self):
        self.add_session(100)
        self.add_wait(101, 100, LOOP)
        found = self.waits_of()
        self.assertEqual([(w['session'], w['pid'], w['shape']) for w in found], [('local_a', 101, 'poll loop')])

    def test_a_subagents_command_counts(self):
        self.add_session(100)
        self.add_proc(150, 100, ['node', 'worker'])          # an intermediate process between the CLI and the shell
        self.add_wait(151, 150, 'heavy-job wait %s --timeout 600' % JOB_ID)
        found = self.waits_of()
        self.assertEqual([(w['pid'], w['shape']) for w in found], [(151, 'heavy-job wait')])

    def test_the_watcher_itself_is_not_a_wait(self):
        self.add_session(100)
        self.add_wait(101, 100, '~/.claude/scripts/supervisor-lock wait --owner local_sup --dir /x')
        self.add_wait(102, 100, '~/.claude/scripts/supervisor-lock wait-closer --dir /x')
        self.assertEqual(self.waits_of(), [])

    def test_a_heavy_job_is_not_a_wait(self):
        self.add_session(100)
        self.add_wait(101, 100, "~/.claude/scripts/heavy-job run --kind test --label x -- bash -c 'sleep 4000'")
        self.add_wait(102, 100, 'heavy-job hold --kind emulator --label avd -- sleep 4000')
        self.assertEqual(self.waits_of(), [])

    def test_a_process_of_another_project_is_ignored(self):
        self.add_session(100)
        self.add_session(200, session='cli-other', host='local_other')
        self.add_wait(101, 100, LOOP)
        self.add_wait(201, 200, LOOP)
        found = self.waits_of(self.rows_for('a'))            # only the rows of this supervision are read
        self.assertEqual([w['pid'] for w in found], [101])

    def test_a_row_that_is_not_live_is_skipped(self):
        self.add_session(100)
        self.add_wait(101, 100, LOOP)
        self.assertEqual(self.waits_of([{'id': 'local_a', 'cli': 'cli-a', 'live': False}]), [])

    def test_the_body_of_a_heredoc_is_not_a_wait(self):
        # review C-e: a script being written is data; the command that runs it is judged as written
        self.add_session(100)
        self.add_wait(101, 100, "cat > x.sh <<'EOS'\n%s\nEOS\ntimeout 60 bash x.sh" % LOOP)
        self.assertEqual(self.waits_of(), [])
        self.add_wait(102, 100, "cat > x.sh <<EOS\n%s\nEOS\n%s" % (LOOP, LOOP.replace('some-result', 'other')))
        self.assertEqual([w['pid'] for w in self.waits_of()], [102])

    def test_the_body_of_a_heredoc_that_feeds_a_shell_is_a_wait(self):
        # second review: `bash <<EOF` and `cat <<EOF | bash` run their body, so the detector sees the loop in it
        self.add_session(100)
        self.add_wait(101, 100, "bash <<EOF\n%s\nEOF" % LOOP)
        self.add_wait(102, 100, "cat <<'EOF' | sh -s\n%s\nEOF" % LOOP.replace('some-result', 'other'))
        self.add_wait(103, 100, "python3 - <<EOF\n%s\nEOF" % LOOP.replace('some-result', 'third'))
        self.assertEqual([w['pid'] for w in self.waits_of()], [101, 102])

    def test_an_ordinary_command_is_not_a_wait(self):
        self.add_session(100)
        self.add_wait(101, 100, 'npm run build && echo done')
        self.assertEqual(self.waits_of(), [])


class BoundTest(WaitsBase):
    def test_unbounded_loop_has_no_bound(self):
        self.assertIsNone(self.parse(LOOP)['bound_s'])

    def test_timeout_before_the_loop_bounds_it(self):
        self.assertEqual(self.parse("timeout 600 bash -c 'until [ -f /x ]; do sleep 5; done'")['bound_s'], 600)
        self.assertEqual(self.parse('timeout -k 5 2h bash -c "until [ -f /x ]; do sleep 5; done"')['bound_s'], 7200)

    def test_a_timeout_after_the_loop_keyword_does_not_bound_it(self):
        self.assertIsNone(self.parse('until [ -f /x ]; do timeout 5 curl -s http://h; sleep 5; done')['bound_s'])

    def test_counted_for_loop_is_bounded_by_its_count(self):
        w = self.parse('for i in $(seq 1 60); do [ -f /x ] && break; sleep 10; done')
        self.assertEqual((w['shape'], w['bound_s']), ('poll loop', 600))
        w = self.parse('for i in {1..30}; do [ -f /x ] && break; sleep 2; done')
        self.assertEqual(w['bound_s'], 60)

    def test_heavy_job_wait_without_a_timeout_is_unbounded(self):
        w = self.parse('heavy-job wait %s' % JOB_ID)
        self.assertEqual((w['canonical'], w['bound_s']), ('heavy-job wait', None))
        self.assertEqual(self.parse('heavy-job wait %s --timeout 90' % JOB_ID)['bound_s'], 90)

    def test_cloud_tests_defaults(self):
        self.assertEqual(self.parse('cloud-tests wait %s' % RUN_ID)['bound_s'], 3600)
        self.assertEqual(self.parse('cloud-tests wait %s --timeout 7200' % RUN_ID)['bound_s'], 7200)
        self.assertEqual(self.parse('cloud-tests build-wait b1')['bound_s'], 5400)   # 60 min of the target + 2 × 15
        self.assertEqual(self.parse('cloud-tests build-wait b1 --timeout-min 30')['bound_s'], 1800)

    def test_options_are_read_as_each_cli_reads_them(self):
        # C4 of the review: argparse takes a unique prefix of a long option, `=` for the value, the last use of an
        # option, and `build-wait` counts minutes where the other waits count seconds
        bound = lambda cmd: self.parse(cmd)['bound_s']
        self.assertEqual(bound('cloud-tests build-wait %s --timeout 10800' % RUN_ID), 10800 * 60)
        self.assertEqual(bound('cloud-tests build-wait %s --timeout=5' % RUN_ID), 300)
        self.assertEqual(bound('cloud-tests build-wait %s --time 5' % RUN_ID), 300)
        self.assertEqual(bound('cloud-tests build-wait %s --timeout-min 30' % RUN_ID), 1800)
        self.assertEqual(bound('cloud-tests wait %s --time 7200' % RUN_ID), 7200)
        self.assertEqual(bound('cloud-tests wait %s --timeout=7200 --interval 30' % RUN_ID), 7200)
        self.assertEqual(bound('cloud-tests wait %s --interval 30' % RUN_ID), 3600)
        self.assertEqual(bound('cloud-tests --repo /x wait %s --timeout 600' % RUN_ID), 600)
        self.assertEqual(bound('cloud-tests wait %s --timeout 600 --timeout 900' % RUN_ID), 900)
        self.assertEqual(bound('heavy-job wait %s --timeout=90' % JOB_ID), 90)
        self.assertEqual(bound('heavy-job wait --tim 90 %s' % JOB_ID), 90)
        self.assertEqual(bound('heavy-job wait %s -n 5 --timeout 90' % JOB_ID), 90)
        self.assertIsNone(bound('heavy-job wait %s -n 5' % JOB_ID))
        self.assertIsNone(bound('heavy-job wait %s --timeout 0' % JOB_ID))      # 0 means without limit for heavy-job
        self.assertEqual(bound('cloud-tests wait %s --timeout 0' % RUN_ID), 0)    # and «stop at once» for cloud-tests
        self.assertEqual(bound('heavy-job memory --need 3 --wait --max-wait 600'), 600)
        self.assertEqual(bound('heavy-job memory --wait --max 600'), 600)
        self.assertEqual(self.parse('heavy-job memory --need 3 --wa')['shape'], 'canonical')
        self.assertIsNone(self.parse('heavy-job memory --need 3'))

    def test_bare_sleep_and_follow(self):
        self.assertEqual(self.parse('sleep 90')['bound_s'], 90)
        self.assertEqual(self.parse('sleep 2m')['bound_s'], 120)
        w = self.parse('tail -f /tmp/some.log')
        self.assertEqual((w['shape'], w['bound_s']), ('follow', None))

    def test_unbounded_loop_past_the_limit(self):
        self.add_session(100)
        self.add_wait(101, 100, LOOP, age=30 * 60)
        self.assertEqual(self.classify(LOOP)[0], 'UNBOUNDED')

    def test_unbounded_loop_inside_the_limit_is_not_dead_yet(self):
        self.add_session(100)
        self.add_wait(101, 100, LOOP, age=10 * 60)
        self.assertEqual(self.classify(LOOP)[0], 'LIVE')

    def test_a_wait_next_to_other_work_is_still_judged(self):
        # B1 of the review: «other work» counts only inside a loop body, never around a wait
        cmd = 'make build; ' + LOOP
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=30 * 60)
        self.assertTrue(self.parse(cmd)['compound'])
        self.assertEqual(self.classify(cmd)[0], 'UNBOUNDED')

    def test_every_stage_that_waits_is_judged_whatever_surrounds_it(self):
        self._subtest_pids = []
        self.add_session(100)                  # the job named in the commands does not exist: nothing ends these waits
        for cmd in ('~/.claude/scripts/heavy-job wait %s' % JOB_ID, '/usr/local/bin/heavy-job wait %s' % JOB_ID,
                    'env FOO=1 heavy-job wait %s' % JOB_ID, 'nice -n 10 heavy-job wait %s' % JOB_ID,
                    'exec heavy-job wait %s' % JOB_ID, 'command heavy-job wait %s' % JOB_ID,
                    'heavy-job wait %s 2>&1 | tail -40' % JOB_ID,
                    'until grep -q Ready dev.log; do sleep 1; done; tail -5 dev.log',
                    'tail -f /tmp/x.log | grep ERR', 'cd /w && ' + LOOP + ' && date'):
            pid = 101 + len(self._subtest_pids)
            self._subtest_pids.append(pid)
            with self.subTest(cmd=cmd):
                self.add_wait(pid, 100, cmd, age=40 * 60)
                self.assertTrue(self.parse(cmd)['unbounded'])
                self.assertEqual(self.classify(cmd, pid=pid)[0], 'UNBOUNDED')

    def test_a_loop_that_does_its_own_work_is_never_a_dead_wait(self):
        cmd = 'while true; do ./snap.sh >> log; sleep 300; done'
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=3 * 3600)
        w = self.parse(cmd)
        self.assertEqual((w['bound_s'], w['unbounded'], w['works']), (None, False, True))
        cls, proof = self.classify(cmd)
        self.assertNotIn(cls, ('UNBOUNDED', 'JOB_DONE', 'TARGET_DEAD', 'STALE_OUTPUT', 'DEVELOPER'))
        self.assertNotIn('acotada', proof)

    def test_an_unbounded_loop_is_never_called_bounded(self):
        self.add_session(100)
        self.add_wait(101, 100, LOOP, age=10 * 60)
        cls, proof = self.classify(LOOP)
        self.assertEqual(cls, 'LIVE')
        self.assertNotIn('acotada', proof)

    def test_scaffolding_around_a_wait_is_not_other_work(self):
        for cmd in ('cd /tmp && ' + LOOP + ' && echo finished', "timeout 90 bash -c '" + LOOP + "'",
                    'F=/tmp/x; until [ -f $F ]; do sleep 5; done', 'cd /w && heavy-job wait %s' % JOB_ID):
            with self.subTest(cmd=cmd):
                self.assertFalse(self.parse(cmd)['compound'])

    def test_five_day_timeout(self):
        cmd = "timeout 5d bash -c 'until [ -f /tmp/some-result ]; do sleep 5; done'"
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=600)
        cls, proof = self.classify(cmd)
        self.assertEqual(cls, 'OVERLONG')
        self.assertIn('límite', proof)

    def test_a_canonical_wait_has_its_own_longer_cap(self):
        # review point 4: a cloud wait armed past an account's usage limit ends by itself, so it is not OVERLONG at 2 h
        cmd = 'cloud-tests wait %s --timeout 21600' % RUN_ID
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=600)
        self.assertEqual(self.classify(cmd)[0], 'LIVE')
        long_cmd = 'cloud-tests wait %s --timeout 36000' % RUN_ID
        self.add_wait(102, 100, long_cmd, age=600)
        cls, proof = self.classify(long_cmd, pid=102)
        self.assertEqual(cls, 'OVERLONG')
        self.assertIn('8 h', proof)

    def test_the_hand_made_cap_stays_at_its_own_value(self):
        cmd = "timeout 6h bash -c 'until [ -f /tmp/some-result ]; do sleep 5; done'"
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=600)
        self.assertEqual(self.classify(cmd)[0], 'OVERLONG')

    def test_the_canonical_cap_is_a_setting(self):
        cmd = 'heavy-job wait %s --timeout 7200' % JOB_ID
        self.add_job(state='running')
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=600)
        self.assertEqual(self.classify(cmd, max_canonical_s=3600)[0], 'OVERLONG')
        self.assertEqual(self.classify(cmd, max_canonical_s=7200)[0], 'LIVE')

    def test_heavy_job_wait_without_a_timeout_on_a_job_that_no_longer_exists(self):
        cmd = 'heavy-job wait %s' % JOB_ID
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=40 * 60)
        cls, proof = self.classify(cmd)
        self.assertEqual(cls, 'UNBOUNDED')
        self.assertTrue(self.waits_of()[0]['dead'])

    def test_heavy_job_wait_without_a_timeout_on_a_running_job_is_not_dead(self):
        # review C-a: `heavy-job wait` ends by itself when the job ends or dies; it is classified by its target
        cmd = 'heavy-job wait %s' % JOB_ID
        self.add_job(state='running')
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=40 * 60)
        cls, proof = self.classify(cmd)
        self.assertEqual(cls, 'LIVE')
        self.assertIn(JOB_ID, proof)
        self.assertIn('en marcha', proof)
        self.assertNotIn('acabar bien', proof)
        self.assertFalse(self.waits_of()[0]['dead'])

    def test_heavy_job_wait_without_a_timeout_on_a_job_queued_for_two_hours_is_not_dead(self):
        cmd = 'heavy-job wait %s' % JOB_ID
        self.add_job(state='queued')
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=2 * 3600)
        cls, proof = self.classify(cmd)
        self.assertEqual(cls, 'QUEUED_TARGET')
        self.assertFalse(self.waits_of()[0]['dead'])

    def test_a_wait_on_a_live_job_followed_by_a_report_is_not_dead(self):
        cmd = 'heavy-job wait %s 2>&1 | tail -5; echo fin' % JOB_ID
        self.add_job(state='running')
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=40 * 60)
        self.assertEqual(self.classify(cmd)[0], 'LIVE')

    def test_a_live_job_does_not_excuse_another_wait_of_the_command_without_a_limit(self):
        cmd = 'heavy-job wait %s; tail -f /tmp/x.log' % JOB_ID
        self.add_job(state='running')
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=40 * 60)
        self.assertEqual(self.classify(cmd)[0], 'UNBOUNDED')

    def test_a_follow_of_a_jobs_log_is_not_excused_by_the_job_being_alive(self):
        cmd = 'tail -f %s/%s/log' % (self.jobs, JOB_ID)
        self.add_job(state='running')
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=40 * 60)
        self.assertEqual(self.classify(cmd)[0], 'UNBOUNDED')

    def test_a_hand_poll_of_a_running_job_or_a_run_in_progress_is_not_dead(self):
        job_cmd = 'until [ -f %s/%s/exit.json ]; do sleep 30; done' % (self.jobs, JOB_ID)
        run_cmd = 'until cloud-tests result %s | grep -q done; do sleep 30; done' % RUN_ID
        self.add_job(state='running')
        self.set_cloud({RUN_ID: 'sent'})
        self.add_session(100)
        self.add_wait(101, 100, job_cmd, age=40 * 60)
        self.add_wait(102, 100, run_cmd, age=40 * 60)
        self.assertEqual(self.classify(job_cmd)[0], 'LIVE')
        cls, proof = self.classify(run_cmd, pid=102)
        self.assertEqual(cls, 'LIVE')
        self.assertIn(RUN_ID, proof)
        self.set_cloud({})
        self.assertEqual(self.classify(run_cmd, pid=102)[0], 'UNBOUNDED')

    def test_a_job_that_ended_is_still_dead_whatever_the_wait_says(self):
        cmd = 'heavy-job wait %s' % JOB_ID
        self.add_job(state='finished', code=0)
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=40 * 60)
        self.assertEqual(self.classify(cmd)[0], 'JOB_DONE')

    def test_the_turn_end_check_does_not_block_a_wait_on_a_live_job(self):
        cmd = 'heavy-job wait %s' % JOB_ID
        self.add_job(state='queued')
        self.add_session(100, session='cli-a')
        self.add_wait(101, 100, cmd, age=2 * 3600)
        self.assertEqual(self.py("result = waits.own_stop_block({'session_id': 'cli-a', 'cwd': %r}, NOW)" % self.tmp), '')


class StopAdviceTest(WaitsBase):
    """Review C-b: the advice to stop a dead wait must reach every member of its pipeline, not only the shell."""
    PIPE = 'tail -f /tmp/some.log | grep ERR'

    def text(self, **kw):
        records = self.waits_of()
        return self.py('result = waits.text_for("local_a", %r)' % records), records

    def pipeline(self, shell_pgid, others_pgid, cli_pgid=100):
        self.add_session(100)
        self.add_wait(101, 100, self.PIPE, age=40 * 60, pgid=shell_pgid)
        self.add_proc(102, 101, ['tail', '-f', '/tmp/some.log'], pgid=others_pgid)
        self.add_proc(103, 101, ['grep', 'ERR'], pgid=others_pgid)

    def test_a_shell_that_leads_its_group_is_stopped_by_the_group(self):
        self.pipeline(shell_pgid=101, others_pgid=101)
        text, records = self.text()
        self.assertEqual((records[0]['leader'], records[0]['pgid'], records[0]['members']), (True, 101, [101, 102, 103]))
        self.assertIn('`kill -- -101`', text)
        self.assertNotIn('`kill 101`', text)
        self.assertIn('TaskStop', text)

    def test_a_shell_that_does_not_lead_its_group_is_stopped_by_every_member(self):
        self.pipeline(shell_pgid=100, others_pgid=100)         # the group of the session's own process: never signalled
        text, records = self.text()
        self.assertFalse(records[0]['leader'])
        self.assertIn('`kill 101 102 103`', text)
        self.assertNotIn('kill -- -', text)

    def test_a_member_that_left_the_group_is_named_apart(self):
        self.pipeline(shell_pgid=101, others_pgid=101)
        self.add_proc(104, 102, ['setsid-child'], pgid=104)
        text, records = self.text()
        self.assertEqual(records[0]['strays'], [104])
        self.assertIn('`kill -- -101`', text)
        self.assertIn('`kill 104`', text)

    def test_a_passing_sleep_outside_the_group_is_not_called_a_stray(self):
        # second review: the `sleep 10` of a poll loop is gone before the advice is read; it did not «leave the group»
        self.add_session(100)
        self.add_wait(101, 100, 'until [ -f /tmp/some-result ]; do sleep 10; done', age=40 * 60, pgid=101)
        self.add_proc(105, 101, ['sleep', '10'], pgid=105)
        text, records = self.text()
        self.assertEqual((records[0]['strays'], records[0]['passers']), ([], [105]))
        self.assertIn('`kill -- -101`', text)
        self.assertNotIn('salieron de su grupo', text)
        self.assertNotIn('`kill 105`', text)
        self.assertIn('un `sleep` pasajero queda fuera', text)

    def test_the_group_claim_is_made_only_when_no_member_left_it(self):
        self.pipeline(shell_pgid=101, others_pgid=101)
        self.assertNotIn('alcanza a todos', self.text()[0])
        self.assertIn('los demás miembros que se ven en /proc están en él', self.text()[0])
        self.add_proc(104, 102, ['setsid-child'], pgid=104)
        text = self.text()[0]
        self.assertNotIn('están en él', text)
        self.assertIn('salieron de su grupo', text)
        self.assertIn('`kill 104`', text)

    def test_the_advice_never_uses_a_pattern_kill(self):
        self.pipeline(shell_pgid=100, others_pgid=100)
        text, _ = self.text()
        self.assertNotRegex(text, r'pkill|killall')

    def test_the_turn_end_reason_gives_the_same_advice(self):
        self.pipeline(shell_pgid=101, others_pgid=101)
        reason = self.py("result = waits.own_stop_block({'session_id': 'cli-a', 'cwd': %r}, NOW)" % self.tmp)
        self.assertIn('`kill -- -101`', reason)

    def test_the_group_is_read_from_a_real_pipeline(self):
        # a real process tree under a real /proc: `kill -- -<pgid>` of the leader reaches both stages of the pipe
        import signal
        import time
        proc = tied_popen(['bash', '-c', 'sleep 600 | sleep 601'])
        self.addCleanup(lambda: proc.poll() is None and os.killpg(proc.pid, signal.SIGKILL))
        children = '/proc/%d/task/%d/children' % (proc.pid, proc.pid)
        for _ in range(100):
            with open(children) as fh:
                if len(fh.read().split()) >= 2:
                    break
            time.sleep(0.05)
        info = self.py('snap = waits.snapshot("/proc")\nresult = waits.group_of(snap, %d)' % proc.pid,
                       env={'SUPERVISOR_PROC_ROOT': '/proc'})
        self.assertTrue(info['leader'])
        self.assertEqual(info['pgid'], proc.pid)
        self.assertEqual(len(info['members']), 3)
        self.assertEqual(info['strays'], [])
        os.killpg(info['pgid'], signal.SIGTERM)
        proc.wait(timeout=10)
        for member in info['members'][1:]:
            for _ in range(100):
                try:
                    with open('/proc/%d/stat' % member) as fh:
                        state = fh.read().rsplit(')', 1)[1].split()[0]
                except OSError:
                    break
                if state == 'Z':
                    break
                time.sleep(0.05)
            else:
                self.fail('member %d survived the group kill' % member)


class TargetTest(WaitsBase):
    def test_detached_job_id_is_a_target(self):
        w = self.parse('until grep -q "exit" ~/.local/state/heavy-job/detached/%s/exit.json; do sleep 5; done' % JOB_ID)
        self.assertEqual(w['jobs'], [JOB_ID])

    def test_pid_forms(self):
        self.assertEqual(self.parse('until ! kill -0 4242 2>/dev/null; do sleep 5; done')['pids'], ['4242'])
        self.assertEqual(self.parse('while ps -p 4243 >/dev/null; do sleep 5; done')['pids'], ['4243'])
        w = self.parse('while [ -d /proc/4244 ]; do sleep 5; done')
        self.assertEqual((w['pids'], w['absence']), (['4244'], True))
        w = self.parse('while kill -0 4245 2>/dev/null; do sleep 5; done')
        self.assertEqual((w['pids'], w['absence']), (['4245'], True))
        w = self.parse('until kill -0 4246 2>/dev/null; do sleep 5; done')
        self.assertEqual((w['pids'], w['absence']), (['4246'], False))

    def test_pgrep_pattern(self):
        w = self.parse('while pgrep -f "npm run build" >/dev/null; do sleep 5; done')
        self.assertEqual(w['pgreps'], [{'pattern': 'npm run build', 'full': True}])
        self.assertTrue(w['absence'])

    def test_file_forms_and_same_command_variables(self):
        w = self.parse('OUT=/tmp/run/out.log; until grep -q finished "$OUT"; do sleep 5; done')
        self.assertEqual(w['content'], ['/tmp/run/out.log'])
        w = self.parse('F=/tmp/run/flag; until [ -f $F ]; do sleep 5; done')
        self.assertEqual(w['files'], ['/tmp/run/flag'])

    def test_unresolved_target_is_unknown(self):
        cmd = "timeout 600 bash -c 'until curl -sf http://localhost:9/health; do sleep 5; done'"
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=600)
        self.assertEqual(self.classify(cmd)[0], 'UNKNOWN_TARGET')


class VariableTargetTest(WaitsBase):
    """Second review: `heavy-job wait "$ID"` names its job through a shell value; the command text alone cannot say which."""
    CMD = 'heavy-job wait "$ID"'

    def test_an_id_that_cannot_be_read_is_not_called_dead(self):
        self.add_session(100)
        self.add_wait(101, 100, self.CMD, age=4000)
        cls, proof = self.classify(self.CMD)
        self.assertEqual(cls, 'UNKNOWN_TARGET', proof)
        self.assertEqual(self.waits_of()[0]['dead'], False)

    def test_the_id_is_read_from_the_process_that_waits(self):
        self.add_job(state='running')
        self.add_session(100)
        self.add_wait(101, 100, self.CMD, age=4000)
        self.add_proc(102, 101, ['python3', 'heavy-job', 'wait', JOB_ID], age=4000)
        self.assertEqual(self.classify(self.CMD)[0], 'LIVE')

    def test_the_job_it_resolves_to_can_be_done(self):
        self.add_job(state='finished', code=0)
        self.add_session(100)
        self.add_wait(101, 100, self.CMD, age=4000)
        self.add_proc(102, 101, ['python3', 'heavy-job', 'wait', JOB_ID], age=4000)
        self.assertEqual(self.classify(self.CMD)[0], 'JOB_DONE')

    def test_another_open_wait_in_the_command_is_still_judged(self):
        command = 'until [ -f /tmp/x ]; do sleep 5; done; %s' % self.CMD
        self.add_job(state='running')
        self.add_session(100)
        self.add_wait(101, 100, command, age=4000)
        self.assertEqual(self.classify(command)[0], 'UNBOUNDED')


class ClassTest(WaitsBase):
    def test_job_already_ended(self):
        cmd = 'until [ -f %s/%s/never ]; do sleep 5; done' % (self.jobs, JOB_ID)
        self.add_job(state='finished', code=3)
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=1500)
        cls, proof = self.classify(cmd)
        self.assertEqual(cls, 'JOB_DONE')
        self.assertIn('código 3', proof)
        self.assertIn('last line of the log', proof)

    def test_a_job_that_died_without_an_exit_record(self):
        cmd = 'heavy-job wait %s --timeout 900' % JOB_ID
        self.add_job(state='dead')
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=1500)
        self.assertEqual(self.classify(cmd)[0], 'JOB_DONE')

    def test_a_young_wait_is_never_judged_dead(self):
        cmd = 'heavy-job wait %s --timeout 900' % JOB_ID
        self.add_job(state='finished')
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=30)               # about to end by itself
        self.assertNotEqual(self.classify(cmd)[0], 'JOB_DONE')

    def test_cloud_run_already_done(self):
        cmd = 'cloud-tests wait %s --timeout 900' % RUN_ID
        self.set_cloud({RUN_ID: 'done'})
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=1500)
        self.assertEqual(self.classify(cmd)[0], 'JOB_DONE')

    def test_a_live_request_before_the_wait_is_not_a_dead_wait(self):
        cmd = (f'cloud-tests request --suite full --why "the only failure of {RUN_ID} was a race" | tee f; '
               'R=$(grep -o "[0-9-]*" f | head -1); cloud-tests wait "$R" --timeout 4200')
        self.set_cloud({RUN_ID: 'done'})
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=1500)
        self.assertEqual(self.classify(cmd)[0], 'JOB_DONE')          # nothing is being requested any more
        self.add_proc(102, 101, ['python3', '/opt/scripts/cloud-tests', 'request', '--suite', 'full'], age=1500)
        self.assertEqual(self.classify(cmd)[0], 'LIVE')

    def test_cloud_run_state_is_read_without_starting_cloud_tests(self):
        # review C1: `cloud-tests result` takes the ledger lock exclusively and may wait for a pump that holds it
        cmd = 'cloud-tests wait %s --timeout 900' % RUN_ID
        self.set_cloud({RUN_ID: 'done'})
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=1500)
        self.assertEqual(self.classify(cmd)[0], 'JOB_DONE')
        self.assertFalse(os.path.exists(self.cloud_calls), 'cloud-tests must not be started to read a run')

    def test_the_run_state_is_not_asked_for_a_young_wait(self):
        cmd = 'cloud-tests wait %s --timeout 900' % RUN_ID
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=30)
        asked = self.py("""
            calls = []
            snap = waits.snapshot()
            env = waits.Env(snap, NOW, run_state=lambda run, cwd: calls.append(run) or 'done')
            waits.classify(waits.parse_wait(%r), 101, env)
            result = calls
            """ % cmd)
        self.assertEqual(asked, [])

    def test_a_ledger_that_cannot_be_read_gives_no_state(self):
        self.write(os.path.join(self.cloud_state_dir, 'broken.json'), '{"runs": ' + RUN_ID)
        self.write(os.path.join(self.cloud_state_dir, 'odd.json'), json.dumps({'runs': [RUN_ID]}))
        self.assertIsNone(self.py('result = waits.cloud_run_state(%r, None)' % RUN_ID))
        self.set_cloud({RUN_ID: 'expired'})
        self.assertEqual(self.py('result = waits.cloud_run_state(%r, None)' % RUN_ID), 'expired')

    def test_a_spent_budget_lets_the_wait_through(self):
        cmd = 'cloud-tests wait %s --timeout 900' % RUN_ID
        self.set_cloud({RUN_ID: 'done'})
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=1500)
        self.assertNotEqual(self.classify(cmd, budget_s=0)[0], 'JOB_DONE')

    def test_the_end_of_turn_check_gives_up_when_its_budget_is_spent(self):
        cmd = 'cloud-tests wait %s --timeout 900' % RUN_ID
        self.set_cloud({RUN_ID: 'done'})
        self.add_session(100, session='cli-a')
        self.add_wait(101, 100, cmd, age=1500)
        code = """
            waits.END_OF_TURN_BUDGET_S = %r
            result = waits.own_stop_block({'session_id': 'cli-a', 'cwd': %r}, NOW)
            """
        self.assertIn('espera muerta', self.py(code % (60.0, self.tmp)))
        self.assertEqual(self.py(code % (0.0, self.tmp)), '')

    def test_cloud_run_still_queued_is_live(self):
        cmd = 'cloud-tests wait %s --timeout 900' % RUN_ID
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=1500)
        self.assertEqual(self.classify(cmd)[0], 'LIVE')

    def test_pid_gone(self):
        cmd = "timeout 900 bash -c 'until ! kill -0 7777 2>/dev/null; do sleep 5; done; echo x; while kill -0 7777; do sleep 5; done'"
        cmd = 'while kill -0 7777 2>/dev/null; do sleep 5; done'
        self.add_session(100)
        self.add_wait(101, 100, 'timeout 900 ' + cmd, age=1500)
        cls, proof = self.classify('timeout 900 ' + cmd)
        self.assertEqual(cls, 'TARGET_DEAD')
        self.assertIn('7777', proof)

    def test_pid_alive_is_live(self):
        cmd = 'timeout 900 bash -c "while kill -0 7777 2>/dev/null; do sleep 5; done"'
        self.add_session(100)
        self.add_proc(7777, 1, ['sleep', '9999'])
        self.add_wait(101, 100, cmd, age=1500)
        self.assertEqual(self.classify(cmd)[0], 'LIVE')

    def test_pgrep_finds_its_own_loop(self):
        cmd = 'timeout 900 bash -c \'while pgrep -f "build-the-thing" >/dev/null; do sleep 5; done\''
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=1500)
        cls, proof = self.classify(cmd)
        self.assertEqual(cls, 'TARGET_DEAD')
        self.assertIn('build-the-thing', proof)

    def test_pgrep_with_a_real_target_is_live(self):
        cmd = 'timeout 900 bash -c \'while pgrep -f "build-the-thing" >/dev/null; do sleep 5; done\''
        self.add_session(100)
        self.add_proc(7778, 1, ['node', 'build-the-thing', '--watch'])
        self.add_wait(101, 100, cmd, age=1500)
        self.assertEqual(self.classify(cmd)[0], 'LIVE')

    def test_output_can_no_longer_change(self):
        log = os.path.join(self.tmp, 'out.log')
        self.write(log, 'working\n')
        os.utime(log, (self.now - 3000, self.now - 3000))
        cmd = 'timeout 900 bash -c \'until grep -q FINISHED %s; do sleep 5; done\'' % log
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=1500)
        cls, proof = self.classify(cmd)
        self.assertEqual(cls, 'STALE_OUTPUT')
        self.assertIn('out.log', proof)

    def test_output_still_written(self):
        log = os.path.join(self.tmp, 'out.log')
        self.write(log, 'working\n')
        os.utime(log, (self.now - 3000, self.now - 3000))
        cmd = 'timeout 900 bash -c \'until grep -q FINISHED %s; do sleep 5; done\'' % log
        self.add_session(100)
        self.add_proc(7779, 1, ['make', 'long'], fds=[log])      # a process outside the loop still holds the file
        self.add_wait(101, 100, cmd, age=1500)
        self.assertEqual(self.classify(cmd)[0], 'LIVE')

    def test_output_recently_written_is_live(self):
        log = os.path.join(self.tmp, 'out.log')
        self.write(log, 'working\n')
        os.utime(log, (self.now - 20, self.now - 20))
        cmd = 'timeout 900 bash -c \'until grep -q FINISHED %s; do sleep 5; done\'' % log
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=1500)
        self.assertEqual(self.classify(cmd)[0], 'LIVE')

    def test_bounded_live_job(self):
        cmd = 'heavy-job wait %s --timeout 900' % JOB_ID
        self.add_job(state='running')
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=1500)
        self.assertEqual(self.classify(cmd)[0], 'LIVE')

    def test_queued_job(self):
        cmd = 'heavy-job wait %s --timeout 900' % JOB_ID
        self.add_job(state='queued')
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=1500)
        self.assertEqual(self.classify(cmd)[0], 'QUEUED_TARGET')

    def test_precedence_job_done_beats_unbounded(self):
        cmd = 'heavy-job wait %s' % JOB_ID
        self.add_job(state='finished')
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=3 * 3600)
        self.assertEqual(self.classify(cmd)[0], 'JOB_DONE')

    def test_the_dead_flag_follows_the_class(self):
        self.add_session(100)
        self.add_wait(101, 100, LOOP, age=30 * 60)
        self.add_wait(102, 100, 'timeout 900 ' + LOOP, age=30 * 60)
        flags = {w['pid']: (w['class'], w['dead']) for w in self.waits_of()}
        self.assertEqual(flags, {101: ('UNBOUNDED', True), 102: ('LIVE', False)})


class DeveloperPathTest(WaitsBase):
    def test_a_file_expected_in_the_download_folder(self):
        target = os.path.join(self.home, 'Downloads', 'export.csv')
        cmd = 'timeout 900 bash -c \'until [ -f %s ]; do sleep 5; done\'' % target
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=600)
        cls, proof = self.classify(cmd)
        self.assertEqual(cls, 'DEVELOPER')
        self.assertIn('export.csv', proof)

    def test_a_file_elsewhere_is_not_a_developer_wait(self):
        cmd = 'timeout 900 bash -c \'until [ -f %s/other/export.csv ]; do sleep 5; done\'' % self.tmp
        self.add_session(100)
        self.add_wait(101, 100, cmd, age=600)
        self.assertEqual(self.classify(cmd)[0], 'LIVE')

    def test_the_xdg_token_falls_back_to_the_downloads_folder(self):
        got = self.py('result = waits.developer_paths(["$XDG_DOWNLOAD_DIR"])', env={'XDG_DOWNLOAD_DIR': ''})
        self.assertEqual(got[0], os.path.join(self.home, 'Downloads'))

    def test_a_literal_entry_is_expanded(self):
        got = self.py('result = waits.developer_paths(["~/Inbox", "$HOME/Other"])')
        self.assertEqual(got, [os.path.join(self.home, 'Inbox'), os.path.join(self.home, 'Other')])


if __name__ == '__main__':
    unittest.main()
