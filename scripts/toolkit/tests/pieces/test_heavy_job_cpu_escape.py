#!/usr/bin/env python3
"""Tests of the CPU escape of the `heavy-job` piece (change route-by-capacity, LR13, LR17, LR18).
Run: python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_cpu_escape
Real runs of the real script over a temporary state directory; the CPU pressure is a file this test writes. The busy job is one
busy loop (one thread), and the limit is set below what one thread is of this machine, so no test loads it."""
import os
import signal
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))))

import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.tests.pieces.test_heavy_job import load_module  # noqa: E402
from scripts.toolkit.tests.pieces.test_heavy_job_io import IoCase, psi  # noqa: E402

HJ = load_module()
TICKS = os.sysconf('SC_CLK_TCK')
ONE_THREAD = 100.0 / (os.cpu_count() or 1)      # what one busy thread is of the whole machine
SPEC = {'name': HJ.CPU_POOL}


class EscapeCase(IoCase):
    def setUp(self):
        super().setUp()
        self.cpu_file = os.path.join(self.tmp, 'cpu.pressure')
        self.env.update(HEAVY_JOB_CPU_PRESSURE=self.cpu_file, HEAVY_JOB_SLOTS='2', HEAVY_JOB_CPU_USE_S='1')
        self.set_cpu(90)
        self.limits()

    def set_cpu(self, some):
        with open(self.cpu_file, 'w') as handle:
            handle.write(psi(0.0, some))

    def limits(self, **values):
        self.config_piece(**dict({'admission_cpu_some_max_pct': 50, 'admission_cpu_escape_after_min': 0.01,
                                  'admission_cpu_escape_jobs_max_pct': ONE_THREAD / 10}, **values))

    def hold_slot(self, text, *how):
        """A job that holds one of the two slots, started while the CPU was free, until the test ends."""
        self.set_cpu(5)
        started = os.path.join(self.tmp, 'started')
        proc = self.spawn(*(how or ('run',)), '--kind', 'tests', '--label', 'first', '--',
                          self.script('first.sh', f'touch {started}\n{text}'))
        self.wait_for(lambda: os.path.exists(started), 'the first job')
        self.set_cpu(90)
        return proc

    def second(self, wait='8', *extra):
        return self.hj('run', '--kind', 'tests', '--label', 'second', '--max-wait', wait, *extra, '--', self.script())

    def assert_waits(self, done):
        self.assertEqual(done.returncode, 75, done.stderr)
        self.assertIn('cpu-pressure', done.stderr)


class EscapeTest(EscapeCase):
    def test_a_light_job_no_longer_shuts_it(self):
        self.hold_slot('exec sleep 60')
        done = self.second('40')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIs(self.events('admitted')[-1]['cpu_escape'], True)
        self.assertNotIn('no corre ningún trabajo pesado', done.stderr)

    def test_a_job_that_is_the_cause_keeps_it_shut(self):
        self.hold_slot('while :; do :; done')
        self.assert_waits(self.second())

    def test_zero_means_any_job_keeps_it_shut(self):
        self.limits(admission_cpu_escape_jobs_max_pct=0)
        self.hold_slot('exec sleep 60')
        self.assert_waits(self.second())

    def test_only_a_held_emulator_opens_it_as_before(self):
        self.hold_slot('while :; do :; done', 'hold')
        done = self.second('40')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIs(self.events('admitted')[-1]['cpu_escape'], True)

    def test_the_clock_starts_again_after_each_start(self):
        self.limits(admission_cpu_escape_after_min=0.05)
        for _ in range(2):
            done = self.second('40')
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertGreaterEqual(self.events('admitted')[-1]['waits']['cpu-pressure'], 2)

    def test_a_suite_in_a_container_counts_as_busy(self):
        os.makedirs(os.path.join(self.work, 'bin'))
        client = self.script('bin/docker', 'sleep 60')
        self.hold_slot(f'{client} exec web phpunit')
        self.assert_waits(self.second())


class WithoutWaitingTest(EscapeCase):
    def test_every_try_exits_75_and_leaves_no_clock(self):
        begin = time.monotonic()
        while time.monotonic() - begin < 3:
            self.assertEqual(self.hj('run', '--no-wait', '--kind', 'tests', '--', 'true').returncode, 75)
        self.assertFalse(os.path.exists(os.path.join(self.state, HJ.CPU_WAIT_FILE)))

    def test_a_try_does_not_take_the_exit_from_a_job_that_waits(self):
        self.limits(admission_cpu_escape_after_min=5)
        waiter = self.spawn('run', '--kind', 'tests', '--', 'true')
        clock = os.path.join(self.state, HJ.CPU_WAIT_FILE)
        self.wait_for(lambda: os.path.exists(clock), 'the clock of the one that waits')
        os.kill(waiter.pid, signal.SIGSTOP)        # it keeps its place; only the try looks at the exit now
        self.addCleanup(os.kill, waiter.pid, signal.SIGCONT)
        self.limits()
        time.sleep(1)
        self.assertEqual(self.hj('run', '--no-wait', '--kind', 'tests', '--', 'true').returncode, 75)

    def test_the_same_with_the_io_pressure(self):
        self.limits(admission_cpu_some_max_pct=0, admission_io_full_max_pct=30, admission_io_escape_after_min=0.01)
        self.set_io(80)
        begin = time.monotonic()
        while time.monotonic() - begin < 3:
            self.assertEqual(self.hj('run', '--no-wait', '--kind', 'tests', '--', 'true').returncode, 75)
        self.assertFalse(os.path.exists(os.path.join(self.state, HJ.IO_WAIT_FILE)))


class MeasureCase(IoCase):
    """A made-up /proc, with the clock in the hands of the test: exact shares of the machine."""

    def setUp(self):
        super().setUp()
        self.proc, self.now = os.path.join(self.tmp, 'proc'), 1000.0
        for patch in (mock.patch.object(HJ, 'proc_root', return_value=self.proc), mock.patch.object(os, 'cpu_count', return_value=10),
                      mock.patch.object(HJ.time, 'monotonic', side_effect=lambda: self.now)):
            patch.start()
            self.addCleanup(patch.stop)
        HJ._CPU_USE.clear()
        self.addCleanup(HJ._CPU_USE.clear)

    def process(self, pid, seconds, ended=0, parent=1, argv=('sh',), waited=0):
        """A process that has used `seconds` of CPU itself, and `ended` through children that are gone, and whose only thread has
        `waited` for a processor."""
        thread = os.path.join(self.proc, str(pid), 'task', str(pid))
        os.makedirs(thread, exist_ok=True)
        fields = ['S', str(parent)] + ['0'] * 9 + [str(int(seconds * TICKS)), '0', str(int(ended * TICKS)), '0'] + ['0'] * 9
        for path, text in ((os.path.join(self.proc, str(pid), 'stat'), f'{pid} (a name) {" ".join(fields)}\n'),
                           (os.path.join(self.proc, str(pid), 'cmdline'), '\0'.join(argv) + '\0'),
                           (os.path.join(thread, 'schedstat'), f'{int(seconds * 1e9)} {int(waited * 1e9)} 7\n')):
            with open(path, 'w') as handle:
                handle.write(text)

    def job(self, pid):
        return {'pid': pid, 'started_ts': 1.0, 'mode': 'run'}


class MeasureTest(MeasureCase):
    """`jobs_cpu_pct`, the measure of the CPU escape."""

    def test_the_share_of_the_whole_machine(self):
        self.process(50, 0)
        self.process(51, 100, parent=50)
        self.assertIsNone(HJ.jobs_cpu_pct([self.job(50)]), 'the first look only starts the window')
        self.now += 9
        self.assertIsNone(HJ.jobs_cpu_pct([self.job(50)]), 'less than ten seconds')
        self.now += 11
        self.process(51, 110, parent=50)           # 10 s of CPU in 20 s, over 10 threads
        self.assertAlmostEqual(HJ.jobs_cpu_pct([self.job(50)]), 5.0, places=3)

    def test_a_child_that_ended_counts_through_its_parent(self):
        self.process(50, 0)
        HJ.jobs_cpu_pct([self.job(50)])
        self.now += 10
        self.process(50, 0, ended=60)
        self.assertAlmostEqual(HJ.jobs_cpu_pct([self.job(50)]), 60.0, places=3)

    def test_a_process_whose_parent_died_hangs_from_the_wrapper(self):
        """`run` is a child subreaper: what its command leaves behind becomes a child of the wrapper, beside the command."""
        job = dict(self.job(50), wrapper_pid=40)
        self.process(40, 0)
        self.process(50, 0, parent=40)
        self.process(51, 0, parent=40)
        HJ.jobs_cpu_pct([job])
        self.now += 10
        self.process(51, 60, parent=40)
        self.assertAlmostEqual(HJ.jobs_cpu_pct([job]), 60.0, places=3)

    def test_two_jobs_that_started_apart_are_added(self):
        """Polls every five seconds: the second job's window starts five seconds after the first one's."""
        self.process(50, 0)
        self.process(60, 0)
        HJ.jobs_cpu_pct([self.job(50)])
        found = []
        for step in range(1, 5):
            self.now += 5
            self.process(50, 5 * step)
            self.process(60, 10 * step)
            found.append(HJ.jobs_cpu_pct([self.job(50), self.job(60)]))
        self.assertEqual(found[:2], [None, None])
        self.assertAlmostEqual(found[2], 30.0, places=3)

    def test_an_old_window_is_not_used(self):
        """Idle for an hour and busy now: the average of the hour would say idle."""
        self.process(50, 0)
        HJ.jobs_cpu_pct([self.job(50)])
        self.now += 3600
        self.assertIsNone(HJ.jobs_cpu_pct([self.job(50)]))

    def test_what_cannot_be_read_is_unknown(self):
        self.process(50, 0)
        for jobs in ([self.job(50), None], [self.job(50), self.job(99)], [self.job(50), {'mode': 'run'}]):
            HJ._CPU_USE.clear()
            HJ.jobs_cpu_pct(jobs)
            self.now += 10
            self.assertIsNone(HJ.jobs_cpu_pct(jobs), jobs)

    def test_a_container_client_anywhere_in_the_tree(self):
        for argv in (('docker', 'exec', 'web', 'phpunit'), ('/usr/bin/docker', 'run', 'x'), ('bash', '/opt/bin/ddev', 'exec'),
                     ('/usr/libexec/docker/cli-plugins/docker-compose', 'up')):
            HJ._CPU_USE.clear()
            self.process(50, 0)
            self.process(51, 0, parent=50, argv=argv)
            HJ.jobs_cpu_pct([self.job(50)])
            self.now += 10
            self.assertIsNone(HJ.jobs_cpu_pct([self.job(50)]), argv)
        HJ._CPU_USE.clear()
        self.process(51, 0, parent=50, argv=('grep', 'x', 'docker'))
        HJ.jobs_cpu_pct([self.job(50)])
        self.now += 10
        self.assertEqual(HJ.jobs_cpu_pct([self.job(50)]), 0.0, 'the word alone is not a client')

    def test_a_held_slot_without_information_keeps_it_shut(self):
        settings = dict(HJ.IO_DEFAULTS, admission_cpu_some_max_pct=50)
        for runs, used, opens in (([], None, True), ([None], None, False), ([self.job(50)], 24.9, True), ([self.job(50)], 25.0, False)):
            with mock.patch.object(HJ, 'wait_since', return_value=0), mock.patch.object(HJ, 'gated_runs', return_value=runs), \
                    mock.patch.object(HJ, 'jobs_cpu_pct', return_value=used):
                self.assertIs(HJ.cpu_escape_open(SPEC, self.state, [], settings, 20 * 60), opens, (runs, used))
                self.assertFalse(HJ.cpu_escape_open(SPEC, self.state, [], settings, 20 * 60 - 1), 'before its time')


if __name__ == '__main__':
    unittest.main()
