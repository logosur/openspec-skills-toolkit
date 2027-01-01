"""Tests for the queue fairness of global/scripts/heavy-job (change heavy-job-queue-fairness): the history ledger
wiring, the fairness settings, the pass-by, the reservation, the demotion and the kept turn.

Every test runs the real script in a subprocess with its own temporary HEAVY_JOB_DIR, config directory and ledger
(HEAVY_JOB_HISTORY), so the machine's queue and history are never touched; HEAVY_JOB_SCAN=0 keeps the machine's real
heavy jobs out of the slot arithmetic.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.paths import REPO_ROOT  # noqa: E402
from scripts.toolkit.tests.pieces._tied import tied_popen

SCRIPT = str(REPO_ROOT / 'global/scripts/heavy-job')


class FairnessCase(unittest.TestCase):
    """A temporary slot dir, config dir and ledger; fast polling; kills its own leftovers by process group."""
    slots = '1'

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='heavy-job-fair-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.dir = os.path.join(self.tmp, 'state')
        self.config_dir = os.path.join(self.tmp, 'config')
        self.ledger = os.path.join(self.tmp, 'history', 'history.jsonl')
        os.makedirs(self.dir)
        os.makedirs(self.config_dir)
        self.env = dict(os.environ, HOME=self.tmp, CLAUDE_TOOLKIT_CONFIG_DIR=self.config_dir, HEAVY_JOB_DIR=self.dir,
                        HEAVY_JOB_SLOTS=self.slots, HEAVY_JOB_SCAN='0', HEAVY_JOB_POLL='0.2',
                        HEAVY_JOB_MIN_AVAIL_GIB='0', HEAVY_JOB_SETTLE='0', HEAVY_JOB_HISTORY=self.ledger,
                        HEAVY_JOB_SCAN_SCOPE=os.path.basename(self.tmp),
                        HEAVY_JOB_INTERVENTIONS_LOG=os.path.join(self.tmp, 'interventions.log'),
                        HEAVY_JOB_DETACHED_DIR=os.path.join(self.tmp, 'detached'),
                        HEAVY_JOB_DETACH_LAUNCHER='setsid',
                        PROJECT_PAUSE_BIN=os.path.join(self.tmp, 'none'),
                        CLOUD_TESTS_BIN=os.path.join(self.tmp, 'none'))
        for name in ('HEAVY_JOB_SLOT', 'HEAVY_JOB_ID', 'HEAVY_JOB_OWNER', 'HEAVY_JOB_STATE', 'HEAVY_JOB_POOL'):
            self.env.pop(name, None)
        self.procs = []
        self.addCleanup(self.kill_leftovers)

    def kill_leftovers(self):
        ddir = self.env['HEAVY_JOB_DETACHED_DIR']
        for name in (os.listdir(ddir) if os.path.isdir(ddir) else []):
            try:
                with open(os.path.join(ddir, name, 'runner.json')) as handle:
                    os.killpg(json.load(handle)['pid'], signal.SIGKILL)
            except (OSError, ValueError, KeyError):
                pass
        for proc in self.procs:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            proc.wait()
            for stream in (proc.stdout, proc.stderr):
                if stream:
                    stream.close()

    def configure(self, **values):
        with open(os.path.join(self.config_dir, 'heavy-job.json'), 'w') as handle:
            json.dump(values, handle)

    def hj(self, *args, timeout=60, env=None):
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, env=env or self.env,
                              timeout=timeout)

    def spawn(self, *args, env=None):
        proc = tied_popen([sys.executable, SCRIPT, *args], env=env or self.env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.procs.append(proc)
        return proc

    def queue_dir(self, pool=''):
        return os.path.join(self.dir, pool, 'queue') if pool else os.path.join(self.dir, 'queue')

    def wait_until(self, check, timeout=20, what='the condition'):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = check()
            if value:
                return value
            time.sleep(0.05)
        self.fail(f'{what} never happened')

    def wait_registered(self, proc, pool='', timeout=20):
        suffix = f'-{proc.pid}.ticket'

        def queued():
            self.assertIsNone(proc.poll(), 'the waiter ended instead of waiting')
            directory = self.queue_dir(pool)
            return os.path.isdir(directory) and any(n.endswith(suffix) for n in os.listdir(directory))
        self.wait_until(queued, timeout, f'the ticket of pid {proc.pid}')

    def wait_held(self, slot=0):
        path = os.path.join(self.dir, f'slot-{slot}.json')

        def held():
            try:
                with open(path) as handle:
                    return json.load(handle)
            except (OSError, ValueError):
                return None
        return self.wait_until(held, what=f'slot {slot} held')

    def events(self, job=None):
        out = []
        try:
            with open(self.ledger) as handle:
                for line in handle:
                    try:
                        record = json.loads(line)
                    except ValueError:
                        continue
                    if job is None or record.get('job') == job:
                        out.append(record)
        except OSError:
            pass
        return out

    def jobs_of(self, event):
        return [e['job'] for e in self.events() if e.get('event') == event]


class LedgerWiringTest(FairnessCase):
    """D6: `queued`, `admitted`, `cancelled` and `ended` reach the ledger; the ledger never changes a job's outcome."""

    def test_one_attached_run_writes_queued_admitted_ended(self):
        out = self.hj('run', '--kind', 'test', '--label', 'una', '--', sys.executable, '-c', 'raise SystemExit(3)')
        self.assertEqual(out.returncode, 3, out.stderr)
        jobs = set(e['job'] for e in self.events())
        self.assertEqual(len(jobs), 1, self.events())
        job = jobs.pop()
        kinds = [e['event'] for e in self.events(job)]
        self.assertEqual(kinds, ['queued', 'admitted', 'ended'])
        queued, admitted, ended = self.events(job)
        self.assertEqual(queued['pool'], 'cpu')
        self.assertEqual(queued['kind'], 'test')
        self.assertEqual(queued['weight'], 1)
        self.assertEqual(queued['mode'], 'run')
        self.assertRegex(queued['key'], r'^[0-9a-f]{16}$')
        self.assertLessEqual(queued['arrival'], admitted['t'])
        self.assertEqual(admitted['slots'], [0])
        self.assertEqual(ended['code'], 3)
        self.assertIsNone(ended['signal'])

    def test_a_signalled_waiter_writes_cancelled_signal(self):
        holder = self.spawn('run', '--label', 'holder', '--', 'sleep', '30')
        self.wait_held(0)
        waiter = self.spawn('run', '--label', 'waiter', '--', 'true')
        self.wait_registered(waiter)
        os.kill(waiter.pid, signal.SIGTERM)
        self.assertEqual(waiter.wait(timeout=20), 128 + signal.SIGTERM)
        cancelled = [e for e in self.events() if e['event'] == 'cancelled']
        self.assertEqual(len(cancelled), 1, self.events())
        self.assertEqual(cancelled[0]['reason'], 'signal')
        job = cancelled[0]['job']
        self.assertEqual([e['event'] for e in self.events(job)], ['queued', 'cancelled'])
        self.assertIsNone(holder.poll())

    def test_a_detached_job_uses_its_detached_id(self):
        out = self.hj('run', '--detach', '--label', 'D', '--', sys.executable, '-c', 'raise SystemExit(4)')
        self.assertEqual(out.returncode, 0, out.stderr)
        job_id = out.stdout.strip().splitlines()[0]
        self.assertEqual(self.hj('wait', job_id, '--timeout', '60').returncode, 4)
        self.wait_until(lambda: [e for e in self.events(job_id) if e['event'] == 'ended'], what='the ended event')
        events = self.events(job_id)
        self.assertEqual([e['event'] for e in events], ['queued', 'admitted', 'ended'])
        self.assertEqual(events[0]['mode'], 'detached')
        self.assertEqual(events[-1]['code'], 4)
        self.assertEqual(set(e['job'] for e in self.events()), {job_id})

    def test_an_unwritable_ledger_does_not_change_the_exit_code(self):
        blocker = os.path.join(self.tmp, 'not-a-dir')
        with open(blocker, 'w') as handle:
            handle.write('x')
        env = dict(self.env, HEAVY_JOB_HISTORY=os.path.join(blocker, 'history.jsonl'))
        out = self.hj('run', '--label', 'x', '--', sys.executable, '-c', 'print("ok"); raise SystemExit(5)', env=env)
        self.assertEqual(out.returncode, 5, out.stderr)
        self.assertIn('ok', out.stdout)
        warnings = [line for line in out.stderr.splitlines() if 'history' in line.lower() or 'historial' in line.lower()]
        self.assertLessEqual(len(warnings), 1, out.stderr)
        self.assertEqual(self.hj('run', '--label', 'y', '--', 'true', env=env).returncode, 0)


class SettingsWiringTest(FairnessCase):
    """A wrong value of a D8 key falls back to its default, with one stderr line however many times it is read."""

    def test_a_wrong_value_falls_back_with_one_stderr_line(self):
        self.configure(short_max_s='five')
        out = self.hj('run', '--label', 'x', '--', 'true')
        self.assertEqual(out.returncode, 0, out.stderr)
        lines = [line for line in out.stderr.splitlines() if 'short_max_s' in line]
        self.assertEqual(len(lines), 1, out.stderr)
        self.assertIn('300', lines[0])
        self.assertEqual([e['event'] for e in self.events()], ['queued', 'admitted', 'ended'])



SECOND = 1 / 60.0   # a minute setting of one second


class QueueCase(FairnessCase):
    """Two cpu slots and jobs that the test starts and ends: a holder that runs until its release file appears, and
    jobs that write the time they started to a marker file."""
    slots = '2'

    def holder(self, name='holder', weight=1, script=None):
        release = os.path.join(self.tmp, f'release-{name}')
        code = f'import os, time\nwhile not os.path.exists({release!r}): time.sleep(0.05)'
        args = ['run', '--label', name] + (['--weight', str(weight)] if weight > 1 else [])
        proc = self.spawn(*args, '--', sys.executable, '-c', code, script=script)
        return proc, release

    def starter(self, name, weight=1, extra=(), sleep=30, script=None):
        marker = os.path.join(self.tmp, f'started-{name}')
        code = f'import time; open({marker!r}, "w").write(repr(time.time())); time.sleep({sleep})'
        args = ['run', '--label', name] + (['--weight', str(weight)] if weight > 1 else []) + list(extra)
        return self.spawn(*args, '--', sys.executable, '-c', code, script=script), marker

    def spawn(self, *args, env=None, script=None):
        proc = tied_popen([sys.executable, script or SCRIPT, *args], env=env or self.env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.procs.append(proc)
        return proc

    @staticmethod
    def started_at(marker):
        try:
            with open(marker) as handle:
                return float(handle.read())
        except (OSError, ValueError):
            return None

    def release(self, path):
        with open(path, 'w') as handle:
            handle.write('go')

    def entry_of(self, proc):
        for entry in self.status_json()['queue']:
            if entry['pid'] == proc.pid:
                return entry
        return None

    def status_json(self):
        out = self.hj('status', '--json')
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def head_with_one_slot_held(self, script=None):
        """Slot 0 held by a holder; a weight-2 head F queued; returns (release file, F, F's marker)."""
        holder, release = self.holder(script=script)
        self.wait_held(0)
        head, head_marker = self.starter('F', weight=2, sleep=0, script=script)
        self.wait_registered(head)
        return release, head, head_marker


class PassByTest(QueueCase):
    """Design D3: a cpu waiter that waited `pass_after_min` probes when every ticket ahead of it cannot start now or
    fills the pool; nobody passes a reserved ticket."""

    def setUp(self):
        super().setUp()
        self.configure(pass_after_min=SECOND, reserve_after_min=3 * SECOND)

    def test_a_long_waiting_job_uses_the_slot_a_weight_two_head_cannot_use(self):
        release, head, head_marker = self.head_with_one_slot_held()
        waiter, marker = self.starter('W')
        self.wait_until(lambda: self.started_at(marker), timeout=20, what='W starting in the free slot')
        self.assertIsNone(self.started_at(head_marker))
        self.assertIsNone(head.poll())
        self.assertEqual(self.status_json()['queue'][0]['pid'], head.pid)   # F keeps the head of the queue

    def test_a_fresh_arrival_does_not_pass(self):
        self.configure()          # defaults: pass after 10 min
        release, head, head_marker = self.head_with_one_slot_held()
        waiter, marker = self.starter('W')
        self.wait_registered(waiter)
        time.sleep(1.5)
        self.assertIsNone(self.started_at(marker))
        entry = self.entry_of(waiter)
        self.assertEqual(entry['reason'], 'queue', entry)
        self.assertFalse(entry['reserved'])

    def test_a_full_pool_head_does_not_enter_over_a_long_waiting_backlog(self):
        holder, release = self.holder(weight=2)
        self.wait_held(1)
        head, head_marker = self.starter('F', weight=2, sleep=0)
        self.wait_registered(head)
        waiter, marker = self.starter('W', sleep=1)
        self.wait_registered(waiter)
        time.sleep(1.2)                                   # W has waited pass_after_min; F is not reserved yet
        self.release(release)
        self.assertEqual(waiter.wait(timeout=30), 0, waiter.stderr.read())
        self.assertEqual(head.wait(timeout=30), 0, head.stderr.read())
        self.assertLess(self.started_at(marker), self.started_at(head_marker))

    def test_order_is_kept_among_jobs_that_can_start(self):
        release, head, head_marker = self.head_with_one_slot_held()
        first, first_marker = self.starter('W1')
        self.wait_registered(first)
        second, second_marker = self.starter('W2')
        self.wait_registered(second)
        self.wait_until(lambda: self.started_at(first_marker), timeout=20, what='W1 starting')
        time.sleep(1.0)
        self.assertIsNone(self.started_at(second_marker))
        self.assertIsNone(second.poll())

    def test_a_passing_job_still_needs_its_own_admission(self):
        meminfo = os.path.join(self.tmp, 'meminfo')
        with open(meminfo, 'w') as handle:   # 20 % of the RAM available: short of 20 % plus the 15 % reserve
            handle.write('MemTotal: 33554432 kB\nMemFree: 1000 kB\nMemAvailable: 6710886 kB\n')
        pressure = os.path.join(self.tmp, 'pressure')
        with open(pressure, 'w') as handle:
            handle.write('some avg10=0.10 avg60=0.00 avg300=0.00 total=1\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=1\n')
        self.env.update(HEAVY_JOB_MEMINFO=meminfo, HEAVY_JOB_PRESSURE=pressure)
        release, head, head_marker = self.head_with_one_slot_held()
        waiter, marker = self.starter('W', extra=('--need-memory', '20'))
        self.wait_registered(waiter)
        self.wait_until(lambda: (self.entry_of(waiter) or {}).get('reason') == 'need-memory', timeout=20,
                        what='W reaching its own admission and failing its need')
        self.assertIsNone(self.started_at(marker))
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'slot-1.json')))

    def test_the_live_queue_takes_its_decision_from_the_policy(self):
        copy = os.path.join(self.tmp, 'scripts')
        os.makedirs(copy)
        shutil.copy2(SCRIPT, os.path.join(copy, 'heavy-job'))
        shutil.copytree(os.path.join(os.path.dirname(SCRIPT), 'lib'), os.path.join(copy, 'lib'),
                        ignore=shutil.ignore_patterns('__pycache__'))
        with open(os.path.join(copy, 'lib', 'heavy_job_policy.py'), 'a') as handle:
            handle.write('\n\ndef passable(*_args, **_kwargs):   # the test copy: nobody is ever passable\n'
                         '    return False\n')
        script = os.path.join(copy, 'heavy-job')
        release, head, head_marker = self.head_with_one_slot_held(script=script)
        waiter, marker = self.starter('W', script=script)
        self.wait_registered(waiter)
        time.sleep(2.5)                                  # past pass_after_min: the real policy lets W start by now
        self.assertIsNone(self.started_at(marker))
        self.assertIn(self.entry_of(waiter)['reason'], ('queue', 'reserved'))   # waiting its turn, never probing


class ReservationTest(QueueCase):
    """A ticket that waited `reserve_after_min`, or carries the developer's priority, is never passed."""

    def fake_ticket(self, info, ts_ns):
        """A live ticket of this test process (the format of `enqueue`): locked, written, renamed into place."""
        qdir = self.queue_dir()
        os.makedirs(qdir, exist_ok=True)
        hidden = os.path.join(qdir, f'.new-{os.getpid()}')
        fd = os.open(hidden, os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o600)
        self.addCleanup(os.close, fd)
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.write(fd, json.dumps(dict(info, pid=os.getpid(), queued_ts=ts_ns / 1e9)).encode())
        path = os.path.join(qdir, f'{ts_ns:020d}-{os.getpid()}.ticket')
        os.rename(hidden, path)
        self.addCleanup(lambda: os.path.exists(path) and os.unlink(path))
        return path

    def test_a_reserved_head_is_not_passed(self):
        self.configure(pass_after_min=SECOND, reserve_after_min=3 * SECOND)
        release, head, head_marker = self.head_with_one_slot_held()
        time.sleep(3.2)                                  # F is reserved
        waiter, marker = self.starter('W', sleep=0)
        self.wait_registered(waiter)
        time.sleep(2.0)                                  # W has waited pass_after_min
        self.assertIsNone(self.started_at(marker))
        entry = self.entry_of(head)
        self.assertTrue(entry['reserved'], entry)
        self.assertEqual(entry['reason'], 'reserved')
        self.release(release)
        self.assertEqual(head.wait(timeout=30), 0, head.stderr.read())
        self.assertEqual(waiter.wait(timeout=30), 0, waiter.stderr.read())
        self.assertLess(self.started_at(head_marker), self.started_at(marker))

    def test_a_priority_ticket_is_never_passed(self):
        self.configure(pass_after_min=SECOND, reserve_after_min=0.5)
        holder, release = self.holder()
        self.wait_held(0)
        self.fake_ticket({'mode': 'run', 'kind': 'test', 'label': 'priority', 'weight': 2, 'pool': 'cpu',
                          'priority': {'order': 'esto primero', 'at': '2026-12-12T10:00:00+01:00', 'by': 's'}},
                         time.time_ns())
        waiter, marker = self.starter('W', sleep=0)
        self.wait_registered(waiter)
        time.sleep(2.5)
        self.assertIsNone(self.started_at(marker))
        self.assertEqual(self.entry_of(waiter)['reason'], 'queue')

    def test_wrong_bounds_fall_back(self):
        self.configure(pass_after_min=50, reserve_after_min=45)
        out = self.hj('status', '--json')
        self.assertEqual(out.returncode, 0, out.stderr)
        fairness = json.loads(out.stdout)['fairness']
        self.assertEqual((fairness['pass_after_min'], fairness['reserve_after_min']), (10, 45))
        lines = [line for line in out.stderr.splitlines() if 'reserve_after_min' in line]
        self.assertEqual(len(lines), 1, out.stderr)


class PartialEntryRunTest(QueueCase):
    """LR24 (change route-by-capacity): a reserved first one that needs two slots does not keep the only free one empty. The
    rule, look by look, is in `test_heavy_job_quiet_slots.py`."""
    slots = '3'

    def test_three_slots_two_taken_and_four_behind_that_fit(self):
        self.configure(pass_after_min=2 * SECOND, reserve_after_min=3 * SECOND, reserved_partial_after_min=4 * SECOND,
                       full_pool_hold_max_min=SECOND)
        releases = [self.holder(name)[1] for name in ('one', 'two')]
        self.wait_held(0)
        self.wait_held(1)
        head, head_marker = self.starter('F', weight=2, sleep=3)
        self.wait_registered(head)
        time.sleep(3.2)                                  # F is reserved: none of the next ones passes it
        behind = [self.starter(f'W{i}', sleep=0) for i in range(4)]
        self.wait_until(lambda: self.started_at(head_marker), timeout=40, what='F starting with one slot')
        info = self.wait_held(2)
        self.assertEqual((info['label'], info['weight'], info['slots'], info['demoted_from']), ('F', 1, [2], 2))
        self.assertEqual([self.started_at(marker) for _proc, marker in behind], [None] * 4)
        for path in releases:
            self.release(path)
        self.assertEqual([proc.wait(timeout=60) for proc, _marker in behind], [0] * 4)
        self.assertEqual(head.wait(timeout=60), 0)
        self.assertIn('entro con 1 de los 2 huecos que pedí', head.stderr.read())
        events = self.events(info['job_id'])
        self.assertEqual([e['event'] for e in events], ['queued', 'admitted', 'demoted', 'ended'], 'reduced once')
        self.assertEqual((events[2]['from'], events[2]['to'], events[2]['partial']), (2, 1, True))


class LazyScanTest(unittest.TestCase):
    """The /proc walk of a waiter that asks whether it may pass is taken only when the answer needs it."""

    def setUp(self):
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader('heavy_job_lazy_scan_under_test', SCRIPT)
        self.hj = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(self.hj)
        self.tmp = tempfile.mkdtemp(prefix='heavy-job-lazy-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.walks = 0

        def walk():
            self.walks += 1
            return []
        for name, value in (('scan_unwrapped', walk), ('scan_enabled', lambda: True),
                            ('resource_block', lambda *args, **kwargs: None)):
            setattr(self.hj, name, value)

    def may_probe(self, *ages_s, weight=1):
        """May a job that waited 700 s pass tickets of these ages? One slot, free; pass after 10 min, reserve after 45."""
        now = time.time()
        policy = self.hj.policy
        fair = policy.settings({'pass_after_min': 10, 'reserve_after_min': 45})
        ahead = [self.hj.ticket_of({}, (now - age) * 1e9, weight, 'cpu') for age in ages_s]
        me = self.hj.ticket_of({}, (now - 700) * 1e9, 1, 'cpu')
        can_start = self.hj.lazy_admission(self.hj.pool_spec('cpu'), self.tmp, 1, dict)
        return policy.may_probe(me, ahead, now, fair, can_start)

    def test_behind_a_reserved_head_nothing_is_walked(self):
        self.assertFalse(self.may_probe(3000, 900, 800))
        self.assertEqual(self.walks, 0)

    def test_behind_an_unreserved_head_one_poll_walks_once(self):
        self.assertTrue(self.may_probe(900, 800, weight=2))     # they need two slots and there is one
        self.assertEqual(self.walks, 1)

    def test_a_head_that_can_start_is_not_passed(self):
        self.assertFalse(self.may_probe(900))
        self.assertEqual(self.walks, 1)


class DemotionTest(QueueCase):
    """Design D4: a full-pool run that held every slot for `full_pool_hold_max_min` while somebody waits gives back all
    its slots but one and runs on; once; a hold never."""

    def setUp(self):
        super().setUp()
        self.env['HEAVY_JOB_DEMOTE_POLL'] = '0.2'
        self.configure(full_pool_hold_max_min=SECOND)

    def slot_json(self, i):
        try:
            with open(os.path.join(self.dir, f'slot-{i}.json')) as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return None

    def demoted(self):
        info = self.slot_json(0)
        return info if info and info.get('demoted_from') else None

    def test_a_full_pool_run_gives_back_all_but_one_slot_while_someone_waits(self):
        big, big_marker = self.starter('F', weight=2)
        self.wait_until(lambda: self.started_at(big_marker), what='F starting')
        waiter, marker = self.starter('W')
        self.wait_until(lambda: self.started_at(marker), timeout=20, what='W starting in the slot F gave back')
        info = self.demoted()
        self.assertEqual((info['weight'], info['demoted_from'], info['slots']), (1, 2, [0]))
        self.assertNotEqual(self.slot_json(1)['pid'], info['pid'])
        self.assertIsNone(big.poll())                     # never signalled: it runs on

    def test_nobody_waits_nothing_changes(self):
        big, big_marker = self.starter('F', weight=2, sleep=2.5)
        self.wait_until(lambda: self.started_at(big_marker), what='F starting')
        time.sleep(1.8)                                   # past full_pool_hold_max_min, several polls
        self.assertEqual(self.slot_json(0)['weight'], 2)
        self.assertEqual(self.slot_json(1)['weight'], 2)
        self.assertEqual(big.wait(timeout=30), 0)
        self.assertNotIn('demoted', [e['event'] for e in self.events()])

    def test_a_detached_run_is_demoted_too(self):
        marker = os.path.join(self.tmp, 'started-D')
        out = self.hj('run', '--detach', '--weight', '2', '--label', 'D', '--', sys.executable, '-c',
                      f'import time; open({marker!r}, "w").write(repr(time.time())); time.sleep(30)')
        self.assertEqual(out.returncode, 0, out.stderr)
        job_id = out.stdout.strip().splitlines()[0]
        self.wait_until(lambda: self.started_at(marker), what='the detached job starting')
        waiter, waiter_marker = self.starter('W')
        self.wait_until(lambda: self.started_at(waiter_marker), timeout=20, what='W starting')
        info = self.demoted()
        self.assertEqual((info['demoted_from'], info.get('detached')), (2, job_id))
        self.assertEqual([e['to'] for e in self.events(job_id) if e['event'] == 'demoted'], [1])

    def test_a_hold_is_never_demoted_and_status_says_no_demote(self):
        holder = self.spawn('hold', '--weight', '2', '--label', 'emu', '--', 'sleep', '30')
        self.wait_held(1)
        waiter, marker = self.starter('W')
        self.wait_registered(waiter)
        time.sleep(1.8)
        self.assertIsNone(self.started_at(marker))
        self.assertEqual(self.slot_json(0)['weight'], 2)
        slot = self.status_json()['slots'][0]
        self.assertTrue(slot['holder']['no_demote'], slot)
        self.assertIn('no-demote', self.hj('status').stdout)
        self.assertIsNone(holder.poll())

    def test_status_does_not_list_the_demoted_job_on_a_released_slot(self):
        big, big_marker = self.starter('F', weight=2)
        self.wait_until(lambda: self.started_at(big_marker), what='F starting')
        command_pid = self.slot_json(0)['pid']
        waiter, marker = self.starter('W')
        self.wait_until(lambda: self.started_at(marker), timeout=20, what='W starting')
        slots = self.status_json()['slots']
        self.assertTrue(slots[1]['held'])
        self.assertNotIn(command_pid, slots[1]['fd_holders'])
        self.assertIn(self.slot_json(1)['pid'], slots[1]['fd_holders'])
        self.assertIn(command_pid, slots[0]['fd_holders'])

    def test_demotion_happens_once_and_is_in_the_ledger(self):
        big, big_marker = self.starter('F', weight=2)
        self.wait_until(lambda: self.started_at(big_marker), what='F starting')
        job = self.slot_json(0)['job_id']
        first, first_marker = self.starter('W1', sleep=0)
        self.assertEqual(first.wait(timeout=30), 0, first.stderr.read())
        second, second_marker = self.starter('W2', sleep=0)
        self.assertEqual(second.wait(timeout=30), 0, second.stderr.read())
        time.sleep(1.0)
        demoted = [e for e in self.events(job) if e['event'] == 'demoted']
        self.assertEqual([(e['from'], e['to']) for e in demoted], [(2, 1)])
        with open(self.env['HEAVY_JOB_INTERVENTIONS_LOG']) as handle:
            self.assertEqual(sum('demoted: job ' + job in line for line in handle), 1)
        self.assertIsNone(big.poll())


class DemotionInABiggerPoolTest(DemotionTest):
    """The same in a pool of three, where a run of weight 2 never holds every slot: what counts is that somebody waits for
    a slot. The tests of `DemotionTest` run here too, next to a job of weight 1 that fills the pool."""
    slots = '3'

    def setUp(self):
        super().setUp()
        self.third = None

    def starter(self, name, weight=1, extra=(), sleep=30, script=None):
        started = super().starter(name, weight, extra, sleep, script)
        if name == 'F':
            self.fill()
        return started

    def spawn(self, *args, **kwargs):
        proc = super().spawn(*args, **kwargs)
        if args[0] == 'hold':
            self.fill()
        return proc

    def hj(self, *args, **kwargs):
        out = super().hj(*args, **kwargs)
        if '--detach' in args:
            self.fill()
        return out

    def fill(self):
        """Once the job of weight 2 has its two slots, somebody else takes the third."""
        if self.third is None:
            self.third = ()
            self.wait_held(1)
            self.third = self.holder('third')
            self.wait_held(2)

    def test_who_waits_for_something_else_gets_no_slot(self):
        big, big_marker = self.starter('F', weight=2)
        self.release(self.third[1])
        self.third[0].wait(timeout=20)
        self.env['HEAVY_JOB_MIN_AVAIL_GIB'] = '100000'
        waiter, marker = self.starter('W')                # a slot is free: it waits for memory
        self.wait_until(lambda: (self.entry_of(waiter) or {}).get('reason') == 'memory', what='W waiting for memory')
        time.sleep(1.8)
        self.assertEqual(self.slot_json(0)['weight'], 2)
        self.assertIsNone(self.started_at(marker))


class KeepTurnTest(QueueCase):
    """Design D5: a job that leaves the queue unadmitted leaves a tombstone of its key; a re-request of the same job
    within the window gets its original stamp back, never ahead of a priority or reserved ticket."""
    slots = '1'
    fake_ticket = ReservationTest.fake_ticket

    def job(self, name, label=None, cwd=None, extra=()):
        """A waiter whose argv depends only on `name` (so a re-request is the same job): it writes when it started."""
        marker = os.path.join(self.tmp, f'started-{name}')
        code = f'import time; open({marker!r}, "w").write(repr(time.time()))'
        args = ['run', '--label', label or name, *extra, '--', sys.executable, '-c', code]
        proc = tied_popen([sys.executable, SCRIPT, *args], env=self.env, cwd=cwd or self.tmp,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.procs.append(proc)
        self.wait_registered(proc)
        return proc, marker

    def stamp_of(self, proc):
        for name in os.listdir(self.queue_dir()):
            if name.endswith(f'-{proc.pid}.ticket'):
                return int(name.split('-')[0])
        return None

    def cancel(self, proc, signum=signal.SIGTERM):
        proc.send_signal(signum)
        return proc.wait(timeout=20)

    def tombstones(self):
        directory = os.path.join(self.dir, 'tombstones')
        return [n for n in os.listdir(directory) if n.endswith('.json')] if os.path.isdir(directory) else []

    def labels_in_order(self):
        return [entry['label'] for entry in self.status_json()['queue']]

    def held(self):
        holder, release = self.holder()
        self.wait_held(0)
        return release

    def test_a_cancelled_job_requested_again_gets_its_original_stamp(self):
        self.held()
        first, _ = self.job('A')
        original = self.stamp_of(first)
        self.job('B')
        self.job('C')
        self.assertEqual(self.cancel(first), 128 + signal.SIGTERM)
        self.assertEqual(len(self.tombstones()), 1)
        again, _ = self.job('A')
        self.assertEqual(self.stamp_of(again), original)
        self.assertEqual(self.labels_in_order(), ['A', 'B', 'C'])
        self.assertEqual(self.tombstones(), [])
        kept = [e for e in self.events() if e['event'] == 'kept-turn']
        self.assertEqual([e['restores'] for e in kept], [1])

    def test_another_label_is_the_same_job(self):
        self.held()
        first, _ = self.job('A')
        original = self.stamp_of(first)
        self.job('B')
        self.cancel(first)
        again, _ = self.job('A', label='A-again')
        self.assertEqual(self.stamp_of(again), original)

    def test_another_repository_is_another_job(self):
        self.held()
        first, _ = self.job('A')
        original = self.stamp_of(first)
        second, _ = self.job('B')
        self.cancel(first)
        other = os.path.join(self.tmp, 'other-repo')
        os.makedirs(other)
        again, _ = self.job('A', cwd=other)
        self.assertGreater(self.stamp_of(again), self.stamp_of(second))
        self.assertNotEqual(self.stamp_of(again), original)

    def test_outside_the_window_is_stamped_now_and_logged_turn_lost(self):
        self.held()
        first, _ = self.job('A')
        second, _ = self.job('B')
        self.cancel(first)
        path = os.path.join(self.dir, 'tombstones', self.tombstones()[0])
        with open(path) as handle:
            record = json.load(handle)
        record['cancelled_ts'] -= 61 * 60
        with open(path, 'w') as handle:
            json.dump(record, handle)
        again, _ = self.job('A')
        self.assertGreater(self.stamp_of(again), self.stamp_of(second))
        lost = [e for e in self.events() if e['event'] == 'turn-lost']
        self.assertEqual(len(lost), 1)
        self.assertEqual(self.tombstones(), [])

    def test_two_takers_one_wins(self):
        self.held()
        first, _ = self.job('A')
        original = self.stamp_of(first)
        self.job('B')
        self.cancel(first)
        code = f'import time; open({os.path.join(self.tmp, "started-A")!r}, "w").write(repr(time.time()))'
        takers = [tied_popen([sys.executable, SCRIPT, 'run', '--label', 'A', '--', sys.executable, '-c', code],
                             env=self.env, cwd=self.tmp, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True) for _ in range(2)]
        self.procs.extend(takers)
        for taker in takers:
            self.wait_registered(taker)
        self.assertEqual(sorted(self.stamp_of(t) == original for t in takers), [False, True])

    def test_a_cloud_stop_leaves_no_tombstone(self):
        self.held()
        first, _ = self.job('A')
        notes = os.path.join(self.dir, 'cloud-stopped')
        os.makedirs(notes, exist_ok=True)
        with open(os.path.join(notes, f'{first.pid}.txt'), 'w') as handle:
            handle.write('the same suite runs in the cloud')
        self.assertEqual(self.cancel(first), 76)
        self.assertEqual(self.tombstones(), [])

    def test_no_wait_leaves_no_tombstone(self):
        self.held()
        out = self.hj('run', '--no-wait', '--', 'true')
        self.assertEqual(out.returncode, 75, out.stderr)
        self.assertEqual(self.tombstones(), [])

    def test_a_sigkilled_waiter_leaves_a_tombstone_when_pruned(self):
        self.held()
        first, _ = self.job('A')
        original = self.stamp_of(first)
        self.cancel(first, signal.SIGKILL)
        self.job('B')                                    # its queue read deletes the dead ticket
        self.wait_until(self.tombstones, what='the tombstone of the SIGKILLed waiter')
        again, _ = self.job('A')
        self.assertEqual(self.stamp_of(again), original)

    def test_max_restores_is_respected(self):
        self.configure(keep_turn_max_restores=1)
        self.held()
        first, _ = self.job('A')
        original = self.stamp_of(first)
        second, _ = self.job('B')
        self.cancel(first)
        again, _ = self.job('A')
        self.assertEqual(self.stamp_of(again), original)
        self.cancel(again)
        third, _ = self.job('A')
        self.assertGreater(self.stamp_of(third), self.stamp_of(second))
        lost = [e for e in self.events() if e['event'] == 'turn-lost']
        self.assertEqual([e['why'] for e in lost], ['restores'])

    def test_priority_stays_first(self):
        self.held()
        first, _ = self.job('A')
        self.cancel(first)
        priority_ts = time.time_ns()
        self.fake_ticket({'mode': 'run', 'kind': 'test', 'label': 'P', 'weight': 1, 'pool': 'cpu',
                          'priority': {'order': 'esto primero', 'at': '2026-12-12T10:00:00+01:00', 'by': 's'}},
                         priority_ts)
        again, _ = self.job('A')
        self.assertEqual(self.stamp_of(again), priority_ts + 1)
        self.assertEqual(self.labels_in_order(), ['P', 'A'])

    def test_a_restored_ticket_never_lands_ahead_of_a_reserved_one(self):
        self.configure(pass_after_min=SECOND, reserve_after_min=2 * SECOND)
        self.held()
        first, _ = self.job('A')
        original = self.stamp_of(first)
        reserved, _ = self.job('F')
        self.cancel(first)
        time.sleep(2.3)                                  # F waited reserve_after_min: reserved
        again, _ = self.job('A')
        self.assertGreater(self.stamp_of(reserved), original)
        self.assertEqual(self.stamp_of(again), self.stamp_of(reserved) + 1)
        self.assertEqual(self.labels_in_order(), ['F', 'A'])

    def test_the_key_ignores_options_before_the_command(self):
        self.held()
        first, _ = self.job('A', extra=('--max-wait', '900', '--kind', 'test'))
        original = self.stamp_of(first)
        self.job('B')
        self.cancel(first)
        again, _ = self.job('A', label='another label')
        self.assertEqual(self.stamp_of(again), original)

    def test_a_paused_project_still_waits_behind_active_ones(self):
        fake = os.path.join(self.tmp, 'project-pause')
        with open(fake, 'w') as handle:
            handle.write('def paused_marker(cwd):\n    return "paused-project" in str(cwd)\n')
        self.env['PROJECT_PAUSE_BIN'] = fake
        paused = os.path.join(self.tmp, 'paused-project')
        active = os.path.join(self.tmp, 'active-project')
        os.makedirs(paused)
        os.makedirs(active)
        release = self.held()
        first, _ = self.job('P', cwd=paused)
        original = self.stamp_of(first)
        self.cancel(first)
        other, other_marker = self.job('X', cwd=active)
        again, marker = self.job('P', cwd=paused)
        self.assertEqual(self.stamp_of(again), original)
        self.assertLess(original, self.stamp_of(other))
        self.release(release)
        self.assertEqual(again.wait(timeout=30), 0, again.stderr.read())
        self.assertLess(self.started_at(other_marker), self.started_at(marker))


if __name__ == '__main__':
    unittest.main()
