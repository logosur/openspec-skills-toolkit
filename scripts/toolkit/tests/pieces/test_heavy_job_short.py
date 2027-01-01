"""Tests for the short lane of global/scripts/heavy-job (change heavy-job-queue-fairness, design D2): `run --short`,
its eligibility, its admission shared with the build-and-tests pool, one slot per repository, the hold for a reserved
cpu head, nested runs, the `short_max_s` limit (exit 80) and the ban of an overstaying command.

Every test runs the real script in a subprocess with its own temporary HEAVY_JOB_DIR, config directory and ledger, so
the machine's queue and history are never touched; HEAVY_JOB_SCAN=0 keeps the machine's real heavy jobs out.
"""
import json
import os
import shlex
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.tests.pieces.test_heavy_job_fairness import SCRIPT, SECOND, QueueCase  # noqa: E402
from scripts.toolkit.tests.pieces._tied import tied_popen


class ShortCase(QueueCase):
    """Two cpu slots, one short slot; helpers for the short lane's queue and for jobs started in another directory."""

    def setUp(self):
        super().setUp()
        self.env['HEAVY_JOB_REAP_GRACE'] = '1'
        self.configure()

    def configure(self, **values):
        super().configure(**dict({'short_slots': 1}, **values))

    def short_dir(self):
        return os.path.join(self.dir, 'short')

    def spawn_in(self, cwd, *args):
        proc = tied_popen([sys.executable, SCRIPT, *args], env=self.env, cwd=cwd,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.procs.append(proc)
        return proc

    def ticket(self, proc, pool='short'):
        directory = self.queue_dir(pool)
        for name in os.listdir(directory) if os.path.isdir(directory) else []:
            if name.endswith(f'-{proc.pid}.ticket'):
                try:
                    with open(os.path.join(directory, name)) as handle:
                        return json.load(handle)
                except (OSError, ValueError):
                    return None
        return None

    def reason_of(self, proc, pool='short'):
        return (self.ticket(proc, pool) or {}).get('reason')

    def short_holder(self, name='S', cwd=None, sleep=30):
        marker = os.path.join(self.tmp, f'started-{name}')
        code = f'import time; open({marker!r}, "w").write(repr(time.time())); time.sleep({sleep})'
        proc = self.spawn_in(cwd or self.tmp, 'run', '--short', '--label', name, '--', sys.executable, '-c', code)
        return proc, marker

    def set_meminfo(self, gib_available):
        path = os.path.join(self.tmp, 'meminfo')
        with open(path, 'w') as handle:
            handle.write(f'MemTotal:       15000000 kB\nMemAvailable:   {int(gib_available * 1048576)} kB\n'
                         'SwapTotal:      16000000 kB\nSwapFree:        6000000 kB\n')
        self.env['HEAVY_JOB_MEMINFO'] = path

    def both_cpu_slots_held(self):
        first, release_first = self.holder('A')
        second, release_second = self.holder('B')
        self.wait_held(0)
        self.wait_held(1)
        return release_first, release_second


class ShortLaneTest(ShortCase):

    def test_a_short_job_runs_while_both_cpu_slots_are_held(self):
        self.both_cpu_slots_held()
        waiters = [self.starter(f'W{i}')[0] for i in range(3)]
        for waiter in waiters:
            self.wait_registered(waiter)
        before = sorted(os.listdir(self.queue_dir()))
        out = self.hj('run', '--short', '--', 'sh', '-c', 'echo short-ran', timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('short-ran', out.stdout)
        self.assertEqual(sorted(os.listdir(self.queue_dir())), before)
        self.assertTrue(all(w.poll() is None for w in waiters))

    def test_lane_off_sends_it_to_the_cpu_queue(self):
        self.configure(short_slots=0)
        self.both_cpu_slots_held()
        waiter = self.spawn('run', '--short', '--', 'true')
        self.wait_registered(waiter)
        waiter.kill()
        _out, err = waiter.communicate(timeout=10)
        self.assertIn('carril de trabajos cortos está apagado', err)

    def test_hold_short_and_weight_two_short_exit_2(self):
        hold = self.hj('hold', '--short', '--', 'true')
        self.assertEqual(hold.returncode, 2, hold.stderr)
        self.assertIn('--short', hold.stderr)
        heavy = self.hj('run', '--short', '--weight', '2', '--', 'true')
        self.assertEqual(heavy.returncode, 2, heavy.stderr)
        detached = self.hj('run', '--detach', '--short', '--weight', '2', '--', 'true')
        self.assertEqual(detached.returncode, 2, detached.stderr)

    def test_an_excluded_kind_exits_2(self):
        for kind in ('ml', 'emulator', 'render', 'e2e'):
            out = self.hj('run', '--short', '--kind', kind, '--', 'true')
            self.assertEqual(out.returncode, 2, (kind, out.stderr))

    def test_a_light_command_ignores_short(self):
        out = self.hj('run', '--short', '--kind', 'lint', '--', 'sh', '-c', 'echo "pool=$HEAVY_JOB_POOL"')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('pool=light', out.stdout)
        self.assertIn('ignoro --short', out.stderr)
        self.assertEqual(out.stderr.count('ignoro --short'), 1)

    def test_short_admission_applies_the_cpu_memory_rule(self):
        self.set_meminfo(1.0)
        self.env['HEAVY_JOB_MIN_AVAIL_GIB'] = '2.5'
        self.holder('A')
        self.wait_held(0)
        waiter, marker = self.short_holder('S')
        self.wait_registered(waiter, pool='short')
        self.wait_until(lambda: self.reason_of(waiter) == 'memory', what='the short head waiting for memory')
        self.assertIsNone(self.started_at(marker))

    def test_cpu_admission_counts_short_holders(self):
        self.set_meminfo(1.0)
        self.env['HEAVY_JOB_MIN_AVAIL_GIB'] = '2.5'
        short, marker = self.short_holder('S')
        self.wait_until(lambda: self.started_at(marker), what='the short job starting')
        out = self.hj('run', '--no-wait', '--', 'true')
        self.assertEqual(out.returncode, 75, out.stderr)
        self.assertIn('memoria disponible 1.0 GiB', out.stderr)

    def test_a_reserved_cpu_head_blocked_by_memory_holds_the_lane(self):
        self.configure(pass_after_min=SECOND, reserve_after_min=2 * SECOND)
        self.set_meminfo(8.0)                    # about 56 % of the RAM available: a need of 80 % never fits
        head = self.spawn('run', '--need-memory', '80', '--label', 'H', '--', 'true')
        self.wait_registered(head)
        self.wait_until(lambda: self.reason_of(head, pool='') == 'need-memory', what='the cpu head waiting for memory')
        time.sleep(2.3)                          # past reserve_after_min: its turn is reserved
        waiter, marker = self.short_holder('S')
        self.wait_registered(waiter, pool='short')
        self.wait_until(lambda: self.reason_of(waiter) == 'reserved', what='the short waiter held back')
        self.assertIsNone(self.started_at(marker))
        self.assertTrue(os.listdir(os.path.join(self.short_dir(), 'queue')))

    def test_a_nested_run_inside_a_short_job_does_not_queue_again(self):
        self.both_cpu_slots_held()
        inner = f'{shlex.quote(sys.executable)} {shlex.quote(SCRIPT)} run --no-wait -- echo inner-ran'
        out = self.hj('run', '--short', '--', 'sh', '-c', inner, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('inner-ran', out.stdout)
        self.assertIn('no pido otro', out.stderr)

    def test_one_short_slot_per_repository(self):
        self.configure(short_slots=2)
        repo_a = os.path.join(self.tmp, 'repo-a')
        repo_b = os.path.join(self.tmp, 'repo-b')
        os.makedirs(repo_a)
        os.makedirs(repo_b)
        first, first_marker = self.short_holder('A1', cwd=repo_a)
        self.wait_until(lambda: self.started_at(first_marker), what="A's first short job")
        second, second_marker = self.short_holder('A2', cwd=repo_a)
        self.wait_registered(second, pool='short')
        third, third_marker = self.short_holder('B1', cwd=repo_b)
        self.wait_until(lambda: self.started_at(third_marker), what="B's short job starting ahead")
        self.assertIsNone(self.started_at(second_marker))
        self.assertEqual(self.reason_of(second), 'repo')
        os.killpg(first.pid, 15)
        self.wait_until(lambda: self.started_at(second_marker), what="A's second short job after the first ends")

    def test_env_has_heavy_job_slot_and_pool_short(self):
        out = self.hj('run', '--short', '--', 'sh', '-c', 'echo "slot=$HEAVY_JOB_SLOT pool=$HEAVY_JOB_POOL"')
        self.assertEqual(out.returncode, 0, out.stderr)
        line = out.stdout.strip()
        self.assertRegex(line, r'^slot=\d+ pool=short$')
        status = self.status_json()
        self.assertEqual(int(line.split()[0].split('=')[1]), status['short']['first_slot'])


class OverstayTest(ShortCase):

    def setUp(self):
        super().setUp()
        self.configure(short_max_s=1)

    def test_overstay_exits_80_and_leaves_no_process(self):
        pids = os.path.join(self.tmp, 'pids')
        started = time.monotonic()
        out = self.hj('run', '--short', '--', 'sh', '-c', f'sleep 30 & echo $! $$ > {shlex.quote(pids)}; sleep 30',
                      timeout=30)
        elapsed = time.monotonic() - started
        self.assertEqual(out.returncode, 80, out.stderr)
        self.assertLess(elapsed, 1 + 1 + 5)
        with open(pids) as handle:
            for pid in map(int, handle.read().split()):
                alive = os.path.exists(f'/proc/{pid}')
                if alive:
                    with open(f'/proc/{pid}/stat') as stat:
                        alive = stat.read().rsplit(')', 1)[1].split()[0] not in ('Z', 'X')
                self.assertFalse(alive, f'pid {pid} outlived its short job')

    def test_overstay_is_in_the_ledger(self):
        out = self.hj('run', '--short', '--', 'sleep', '30', timeout=30)
        self.assertEqual(out.returncode, 80, out.stderr)
        overstays = self.jobs_of('overstay')
        self.assertEqual(len(overstays), 1)
        ended = [e for e in self.events(overstays[0]) if e['event'] == 'ended']
        self.assertEqual([e['code'] for e in ended], [80])

    def test_a_banned_key_runs_in_the_cpu_queue_with_a_note(self):
        fast = os.path.join(self.tmp, 'fast')
        command = ['sh', '-c', f'test -f {shlex.quote(fast)} || sleep 30; echo "pool=$HEAVY_JOB_POOL"; exit 3']
        first = self.hj('run', '--short', '--', *command, timeout=30)
        self.assertEqual(first.returncode, 80, first.stderr)
        with open(fast, 'w') as handle:
            handle.write('1')
        again = self.hj('run', '--short', '--', *command, timeout=30)
        self.assertEqual(again.returncode, 3, again.stderr)
        self.assertIn('pool=cpu', again.stdout)
        self.assertIn('no vuelve a él', again.stderr)

    def test_detached_wait_returns_80(self):
        out = self.hj('run', '--detach', '--short', '--', 'sleep', '30')
        self.assertEqual(out.returncode, 0, out.stderr)
        job_id = out.stdout.strip().splitlines()[0]
        waited = self.hj('wait', job_id, '--timeout', '30', timeout=40)
        self.assertEqual(waited.returncode, 80, waited.stderr)


if __name__ == '__main__':
    unittest.main()
