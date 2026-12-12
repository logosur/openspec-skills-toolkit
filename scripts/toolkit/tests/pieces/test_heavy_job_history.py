"""Tests for global/scripts/lib/heavy_job_history.py: the durable ledger of heavy-job (one JSON line per event, rotated,
never harming a job), the fold of its events into one record per job (merged with the detached job directories) and the
read of systemd-oomd kills from the user journal.

Everything is synthetic: temporary ledger, temporary detached directories and a fake journal file
(`$HEAVY_JOB_JOURNAL_FILE`). The machine's own ledger and journal are never touched."""
import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from datetime import datetime, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.paths import REPO_ROOT  # noqa: E402

LIB = str(REPO_ROOT / 'global/scripts/lib')
sys.path.insert(0, LIB)
import heavy_job_history as history  # noqa: E402

JOB_A = '20261201-100000-1111-ab12'          # an attached job id (time, pid, random)
JOB_D = '20261201-110000-a1b2c3'             # a detached job id


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).astimezone().isoformat(timespec='seconds')


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='heavy-job-history-test-')
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = os.path.join(self.dir, 'history.jsonl')
        patch = unittest.mock.patch.dict(os.environ, {'HEAVY_JOB_HISTORY': self.path})
        patch.start()
        self.addCleanup(patch.stop)
        history._reset_warning()

    def lines(self, path=None):
        with open(path or self.path) as handle:
            return [json.loads(line) for line in handle if line.strip()]


class LedgerTest(Sandbox):
    def test_the_path_comes_from_the_environment_or_the_default(self):
        self.assertEqual(history.ledger_path(), self.path)
        with unittest.mock.patch.dict(os.environ):
            os.environ.pop('HEAVY_JOB_HISTORY')
            self.assertEqual(history.ledger_path(), os.path.expanduser('~/.local/state/heavy-job/history.jsonl'))

    def test_append_writes_one_json_line_with_mode_0600(self):
        self.assertTrue(history.append({'event': 'queued', 'job': JOB_A, 'pool': 'cpu'}))
        events = self.lines()
        self.assertEqual(len(events), 1)
        self.assertEqual((events[0]['event'], events[0]['job'], events[0]['pool']), ('queued', JOB_A, 'cpu'))
        self.assertIsInstance(events[0]['t'], float)          # the time is added when the caller gives none
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)
        with open(self.path) as handle:
            self.assertEqual(len(handle.read().splitlines()), 1)
        history.append({'event': 'ended', 'job': JOB_A, 't': 123.5})
        self.assertEqual(self.lines()[1]['t'], 123.5)

    def test_the_directory_is_created(self):
        nested = os.path.join(self.dir, 'a', 'b', 'history.jsonl')
        with unittest.mock.patch.dict(os.environ, {'HEAVY_JOB_HISTORY': nested}):
            self.assertTrue(history.append({'event': 'queued', 'job': JOB_A}))
        self.assertEqual(len(self.lines(nested)), 1)

    def test_concurrent_appends_do_not_interleave(self):
        code = ('import sys; sys.path.insert(0, sys.argv[1]); import heavy_job_history as h\n'
                'for i in range(200):\n'
                '    h.append({"event": "queued", "job": sys.argv[2], "n": i, "pad": "x" * 300})\n')
        procs = [subprocess.Popen([sys.executable, '-c', code, LIB, name], env=dict(os.environ))
                 for name in ('writer-a', 'writer-b')]
        for proc in procs:
            self.assertEqual(proc.wait(timeout=120), 0)
        events = self.lines()
        self.assertEqual(len(events), 400)
        for name in ('writer-a', 'writer-b'):
            self.assertEqual([e['n'] for e in events if e['job'] == name], list(range(200)))

    def test_rotation_keeps_the_old_lines_in_dot_one(self):
        for i in range(10):
            history.append({'event': 'queued', 'job': JOB_A, 'n': i}, max_lines=10)
        self.assertFalse(os.path.exists(self.path + '.1'))
        history.append({'event': 'queued', 'job': JOB_A, 'n': 10}, max_lines=10)
        self.assertEqual([e['n'] for e in self.lines(self.path + '.1')], list(range(10)))
        self.assertEqual([e['n'] for e in self.lines()], [10])
        self.assertEqual(stat.S_IMODE(os.stat(self.path + '.1').st_mode), 0o600)
        self.assertEqual([e['n'] for e in history.read()], list(range(11)))
        # one generation only: the next rotation replaces `.1`
        for i in range(11, 21):
            history.append({'event': 'queued', 'job': JOB_A, 'n': i}, max_lines=10)
        self.assertEqual([e['n'] for e in self.lines(self.path + '.1')], list(range(10, 20)))
        self.assertEqual([e['n'] for e in self.lines()], [20])
        self.assertEqual([e['n'] for e in history.read()], list(range(10, 21)))

    def test_an_unwritable_ledger_never_raises_and_warns_once(self):
        blocker = os.path.join(self.dir, 'a-file')
        open(blocker, 'w').close()
        code = ('import sys; sys.path.insert(0, sys.argv[1]); import heavy_job_history as h\n'
                'print([h.append({"event": "queued", "job": "x"}) for _ in range(3)])\n')
        env = dict(os.environ, HEAVY_JOB_HISTORY=os.path.join(blocker, 'history.jsonl'))
        out = subprocess.run([sys.executable, '-c', code, LIB], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), '[False, False, False]')
        self.assertEqual(len(out.stderr.strip().splitlines()), 1, out.stderr)
        self.assertIn('history', out.stderr)

    def test_an_event_that_is_not_json_serialisable_never_raises(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertFalse(history.append({'event': 'queued', 'job': JOB_A, 'bad': object()}))
        self.assertEqual(len(err.getvalue().strip().splitlines()), 1)
        self.assertFalse(os.path.exists(self.path) and os.path.getsize(self.path))

    def test_read_merges_dot_one_and_the_current_file(self):
        with open(self.path + '.1', 'w') as handle:
            handle.write(json.dumps({'event': 'queued', 'job': 'old', 't': 100.0}) + '\n')
            handle.write('not json at all\n')
            handle.write(json.dumps({'event': 'ended', 'job': 'old', 't': 200.0}) + '\n')
        with open(self.path, 'w') as handle:
            handle.write(json.dumps({'event': 'queued', 'job': 'new', 't': 300.0}) + '\n')
            handle.write('{"event": "ended", "job": "new", "t"')       # a line cut in the middle by a crash
        events = history.read()
        self.assertEqual([(e['job'], e['event']) for e in events],
                         [('old', 'queued'), ('old', 'ended'), ('new', 'queued')])
        self.assertEqual([e['job'] for e in history.read(since=150.0)], ['old', 'new'])
        self.assertEqual(history.read(since=1000.0), [])

    def test_reading_a_missing_ledger_gives_nothing(self):
        self.assertEqual(history.read(), [])


class JobsTest(Sandbox):
    def event(self, name, job, t, **fields):
        return dict(fields, event=name, job=job, t=t)

    def test_events_fold_into_one_job_record(self):
        events = [
            self.event('queued', JOB_A, 1000.0, key='k1', pool='cpu', kind='test', weight=1, short=False, need=None,
                       mode='run', project='p1', arrival=1000.0, kept_turn=None),
            self.event('kept-turn', JOB_A, 1000.5, key='k1', gap_s=300),
            self.event('admitted', JOB_A, 1090.0, slots=[0]),
            self.event('ended', JOB_A, 1390.0, code=3, signal=None),
            self.event('queued', 'job-b', 1100.0, key='k2', pool='cpu', kind='ml', weight=2, mode='detached', project='p2'),
            self.event('admitted', 'job-b', 1200.0, slots=[0, 1]),
            self.event('demoted', 'job-b', 2000.0, **{'from': 2, 'to': 1}),
            self.event('ended', 'job-b', 3000.0, code=0, signal=None),
            self.event('queued', 'job-c', 1100.0, key='k3', pool='cpu', kind='test', weight=1, mode='run', project='p1'),
            self.event('cancelled', 'job-c', 1700.0, reason='signal'),
            self.event('queued', 'job-d', 1100.0, key='k4', pool='short', kind='test', weight=1, short=True, mode='run',
                       project='p3'),
            self.event('admitted', 'job-d', 1101.0, slots=[0]),
            self.event('overstay', 'job-d', 1401.0),
            self.event('ended', 'job-d', 1402.0, code=80, signal=None),
            self.event('queued', 'job-e', 1100.0, key='k5', pool='cpu', kind='test', weight=1, mode='run', project='p3'),
            self.event('turn-lost', 'job-e', 1100.1, key='k5', gap_s=7000),
        ]
        jobs = history.fold(events)
        self.assertEqual(sorted(jobs), sorted([JOB_A, 'job-b', 'job-c', 'job-d', 'job-e']))
        a = jobs[JOB_A]
        self.assertEqual((a.pool, a.kind, a.weight, a.mode, a.project, a.key), ('cpu', 'test', 1, 'run', 'p1', 'k1'))
        self.assertEqual((a.queued_t, a.admitted_t, a.ended_t, a.code), (1000.0, 1090.0, 1390.0, 3))
        self.assertEqual((a.wait_s, a.run_s), (90.0, 300.0))
        self.assertTrue(a.kept_turn)
        self.assertEqual(a.kept_turn_gap_s, 300)
        self.assertEqual(a.state, 'ended')
        b = jobs['job-b']
        self.assertEqual((b.demoted_from, b.demoted_to, b.demoted_t), (2, 1, 2000.0))
        self.assertEqual(b.slots, [0, 1])
        self.assertEqual(b.state, 'ended')
        c = jobs['job-c']
        self.assertEqual((c.cancelled_reason, c.cancelled_t, c.admitted_t, c.state), ('signal', 1700.0, None, 'cancelled'))
        self.assertEqual(c.queued_s, 600.0)
        self.assertIsNone(c.wait_s)
        d = jobs['job-d']
        self.assertTrue(d.overstay)
        self.assertTrue(d.short)
        self.assertEqual(d.code, 80)
        self.assertTrue(jobs['job-e'].turn_lost)
        self.assertEqual(jobs['job-e'].state, 'queued')
        # an admitted job with no `ended` is running (or died): the report decides which
        self.assertEqual(history.fold([self.event('admitted', 'x', 5.0), self.event('queued', 'x', 1.0)])['x'].state,
                         'running')

    def make_detached(self, root, job_id, requested=1000.0, admitted=1100.0, ended=1400.0, code=0, kind='test',
                      weight=None, exit_json=True, runner=True):
        base = os.path.join(root, job_id)
        os.makedirs(base)
        with open(os.path.join(base, 'job.json'), 'w') as handle:
            json.dump({'id': job_id, 'argv': ['true'], 'cwd': '/x', 'requested_ts': requested, 'kind': kind,
                       'weight': weight, 'label': 'a label', 'project': 'proj', 'session': ''}, handle)
        if runner:
            with open(os.path.join(base, 'runner.json'), 'w') as handle:
                json.dump({'pid': 1, 'started': iso(requested + 1), 'admitted': iso(admitted) if admitted else None}, handle)
        if exit_json:
            with open(os.path.join(base, 'exit.json'), 'w') as handle:
                json.dump({'code': code, 'ended': iso(ended)}, handle)

    def test_detached_directories_fill_the_gap_and_the_ledger_wins(self):
        root = os.path.join(self.dir, 'detached')
        os.makedirs(root)
        only_dir = '20261201-120000-aaaaaa'
        both = '20261201-130000-bbbbbb'
        cancelled = '20261201-140000-cccccc'
        self.make_detached(root, only_dir, kind='ml', code=0)
        self.make_detached(root, both, requested=2000.0, admitted=2100.0, ended=2500.0, code=1)
        self.make_detached(root, cancelled, requested=3000.0, admitted=None, ended=3600.0, code=143)
        events = [{'event': 'queued', 'job': both, 't': 2000.0, 'pool': 'cpu', 'kind': 'build', 'weight': 1,
                   'mode': 'detached', 'project': 'ledger-project'},
                  {'event': 'admitted', 'job': both, 't': 2050.0, 'slots': [1]},
                  {'event': 'ended', 'job': both, 't': 2400.0, 'code': 0, 'signal': None}]
        jobs = history.fold(events, root)
        self.assertEqual(sorted(jobs), sorted([only_dir, both, cancelled]))
        d = jobs[only_dir]
        self.assertEqual((d.mode, d.kind, d.weight, d.project, d.pool), ('detached', 'ml', 2, 'proj', 'cpu'))
        self.assertAlmostEqual(d.queued_t, 1000.0)
        self.assertAlmostEqual(d.admitted_t, 1100.0)
        self.assertAlmostEqual(d.ended_t, 1400.0)
        self.assertEqual((d.code, d.wait_s, d.run_s, d.source), (0, 100.0, 300.0, 'detached'))
        b = jobs[both]                                  # the ledger wins where it has a value
        self.assertEqual((b.kind, b.project, b.admitted_t, b.ended_t, b.code, b.source),
                         ('build', 'ledger-project', 2050.0, 2400.0, 0, 'ledger'))
        self.assertEqual(b.label, 'a label')            # and the directory fills what the ledger lacks
        c = jobs[cancelled]                             # never admitted: cancelled while queued
        self.assertIsNone(c.admitted_t)
        self.assertEqual((c.state, c.code, c.cancelled_reason), ('cancelled', 143, 'signal'))
        self.assertEqual(c.queued_s, 600.0)

    def test_the_detached_weight_default_and_pool(self):
        root = os.path.join(self.dir, 'detached')
        os.makedirs(root)
        self.make_detached(root, '20261201-150000-dddddd', kind='lint', weight=None)
        self.make_detached(root, '20261201-160000-eeeeee', kind='test', weight=3)
        jobs = history.fold([], root)
        self.assertEqual((jobs['20261201-150000-dddddd'].pool, jobs['20261201-150000-dddddd'].weight), ('light', 1))
        self.assertEqual(jobs['20261201-160000-eeeeee'].weight, 3)

    def test_a_directory_without_a_readable_job_json_is_skipped(self):
        root = os.path.join(self.dir, 'detached')
        os.makedirs(os.path.join(root, 'junk'))
        os.makedirs(os.path.join(root, '20261201-170000-ffffff'))
        self.assertEqual(history.fold([], root), {})
        self.assertEqual(history.fold([], os.path.join(self.dir, 'missing')), {})

    def journal(self, lines):
        path = os.path.join(self.dir, 'journal')
        with open(path, 'w') as handle:
            handle.write('\n'.join(lines) + '\n')
        return path

    def test_oom_lines_map_service_and_scope_names(self):
        path = self.journal([
            f'1764590000.100000 host systemd[1]: heavy-job-{JOB_D}.service: systemd-oomd killed 3 process(es) in this unit.',
            f'1764590000.200000 host systemd[1]: heavy-job-{JOB_D}.service: Main process exited, code=killed, status=9/KILL',
            f'1764590100.000000 host systemd[1]: heavy-job-run-{JOB_A}.scope: systemd-oomd killed 1 process(es) in this unit.',
            f'1764590200.000000 host systemd[1]: some-other.service: systemd-oomd killed 5 process(es) in this unit.',
            f'heavy-job-20261201-190000-99999-cd34.scope: systemd-oomd killed 2 process(es) in this unit.',
        ])
        with unittest.mock.patch.dict(os.environ, {'HEAVY_JOB_JOURNAL_FILE': path}):
            kills = history.oom_kills(0, 5)
            self.assertEqual(kills, {JOB_D: 1, JOB_A: 1, '20261201-190000-99999-cd34': 1})
            self.assertEqual(history.oom_kills(1764590050.0, 5), {JOB_A: 1, '20261201-190000-99999-cd34': 1})

    def test_unreadable_journal_is_unknown(self):
        missing = os.path.join(self.dir, 'no-such-journal')
        with unittest.mock.patch.dict(os.environ, {'HEAVY_JOB_JOURNAL_FILE': missing}):
            self.assertIsNone(history.oom_kills(0, 5))
        empty = self.journal([''])
        with unittest.mock.patch.dict(os.environ, {'HEAVY_JOB_JOURNAL_FILE': empty}):
            self.assertEqual(history.oom_kills(0, 5), {})            # readable and nothing in it: zero kills, not unknown

    def test_the_real_journal_is_asked_with_a_timeout_and_a_failure_is_unknown(self):
        fake = os.path.join(self.dir, 'journalctl')
        with open(fake, 'w') as handle:
            handle.write('#!/bin/sh\necho "$@" > "$FAKE_ARGS"\nsleep "${FAKE_SLEEP:-0}"\n'
                         f'echo "1764590000.1 h systemd[1]: heavy-job-{JOB_D}.service: systemd-oomd killed 2 process(es)'
                         ' in this unit."\nexit "${FAKE_EXIT:-0}"\n')
        os.chmod(fake, 0o755)
        args = os.path.join(self.dir, 'args')
        env = {'HEAVY_JOB_JOURNAL_FILE': '', 'HEAVY_JOB_JOURNALCTL': fake, 'FAKE_ARGS': args}
        with unittest.mock.patch.dict(os.environ, env):
            self.assertEqual(history.oom_kills(1764000000, 10), {JOB_D: 1})
            with open(args) as handle:
                text = handle.read()
            for part in ('--user', '--since', '@1764000000', 'short-unix', '--no-pager', 'systemd-oomd killed'):
                self.assertIn(part, text)
            os.environ['FAKE_EXIT'] = '1'                         # journalctl's «-- No entries --» exit with a match filter
            self.assertEqual(history.oom_kills(1764000000, 10), {JOB_D: 1})
            os.environ['FAKE_EXIT'] = '2'
            self.assertIsNone(history.oom_kills(1764000000, 10))
            os.environ.update(FAKE_EXIT='0', FAKE_SLEEP='5')
            self.assertIsNone(history.oom_kills(1764000000, 0.5))          # past its timeout
        with unittest.mock.patch.dict(os.environ, {'HEAVY_JOB_JOURNAL_FILE': '',
                                                    'HEAVY_JOB_JOURNALCTL': os.path.join(self.dir, 'absent')}):
            self.assertIsNone(history.oom_kills(0, 5))


class WaitsFoldTest(unittest.TestCase):
    """R5.1: `admitted` and `cancelled` carry `waits` (seconds per block reason); `admitted` says `io_escape` when the job
    entered through the I/O escape. A record without them folds to an empty dict and False."""

    def event(self, name, job, t, **fields):
        return dict(fields, event=name, job=job, t=t)

    def test_admitted_keeps_its_waits_and_the_escape_flag(self):
        events = [self.event('queued', 'a', 1.0, pool='cpu'),
                  self.event('admitted', 'a', 9.0, slots=[0], waits={'queue': 2.5, 'io-pressure': 6}, io_escape=True)]
        rec = history.fold(events)['a']
        self.assertEqual(rec.waits, {'queue': 2.5, 'io-pressure': 6.0})
        self.assertIs(rec.io_escape, True)

    def test_cancelled_keeps_its_waits(self):
        events = [self.event('queued', 'b', 1.0, pool='cpu'),
                  self.event('cancelled', 'b', 5.0, reason='signal', waits={'disk': 3})]
        rec = history.fold(events)['b']
        self.assertEqual(rec.waits, {'disk': 3.0})
        self.assertIs(rec.io_escape, False)

    def test_a_record_without_them_has_empty_waits_and_no_escape(self):
        rec = history.fold([self.event('queued', 'c', 1.0), self.event('admitted', 'c', 2.0, slots=[0])])['c']
        self.assertEqual(rec.waits, {})
        self.assertIs(rec.io_escape, False)

    def test_malformed_waits_are_ignored(self):
        events = [self.event('admitted', 'd', 2.0, waits=['io-pressure', 3]),
                  self.event('admitted', 'e', 2.0, waits={'io-pressure': 'x', 'disk': True, 'queue': -1, 'ok': 4})]
        jobs = history.fold(events)
        self.assertEqual(jobs['d'].waits, {})
        self.assertEqual(jobs['e'].waits, {'ok': 4.0})


class PercentilesTest(unittest.TestCase):
    def test_five_waits(self):
        p = history.percentiles([1, 2, 3, 4, 10])
        self.assertEqual((p['n'], p['p50'], p['p75']), (5, 3, 4))
        self.assertTrue(4 < p['p90'] < 10)

    def test_empty_and_single(self):
        self.assertEqual(history.percentiles([]), {'n': 0, 'p50': None, 'p75': None, 'p90': None})
        self.assertEqual(history.percentiles([7]), {'n': 1, 'p50': 7, 'p75': 7, 'p90': 7})

    def test_the_input_is_not_changed_and_order_does_not_matter(self):
        values = [10, 1, 4, 2, 3]
        self.assertEqual(history.percentiles(values)['p50'], 3)
        self.assertEqual(values, [10, 1, 4, 2, 3])


if __name__ == '__main__':
    unittest.main()
