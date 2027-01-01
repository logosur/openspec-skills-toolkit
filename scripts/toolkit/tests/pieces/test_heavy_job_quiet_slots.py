#!/usr/bin/env python3
"""Tests of the quiet jobs of the `heavy-job` piece (change route-by-capacity, LR21, LR22, LR23).
Run: python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_quiet_slots
The measure is tested over a made-up /proc with the clock in the hands of the test; the admission with real runs of the real
script over a temporary state directory, where a minute is two seconds and a job that works is a loop that rests half the time."""
import json
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))))

import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.tests.pieces.test_heavy_job_cpu_escape import HJ, SPEC, MeasureCase  # noqa: E402
from scripts.toolkit.tests.pieces.test_heavy_job_io import IoCase  # noqa: E402

JOB = '''touch {name}.started
while :; do
  if [ -e {name}.works ]; then i=0; while [ $i -lt 50000 ]; do i=$((i+1)); done; sleep 0.02; else sleep 0.5; fi
done'''


class UseCase(MeasureCase):
    """In this process: a made-up /proc, and a state directory and a config folder that belong to the test."""

    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ, {'HEAVY_JOB_DIR': self.tmp, 'CLAUDE_TOOLKIT_CONFIG_DIR': self.config,
                                             'HEAVY_JOB_SLOTS': '2', 'HEAVY_JOB_LIGHT_SLOTS': '0'})
        patch.start()
        self.addCleanup(patch.stop)

    def cores(self, *jobs, look=True):
        uses = HJ.jobs_use(jobs, look)
        return [uses[HJ.holder_key(job)]['cores'] for job in jobs]


class UseTest(UseCase):
    """`jobs_use`: what each running job used over the last minute."""

    def test_the_threads_over_a_minute(self):
        self.process(50, 5)
        self.process(51, 100, parent=50)
        self.assertEqual(self.cores(self.job(50)), [None], 'the first look only starts the minute')
        self.now += 59
        self.assertEqual(self.cores(self.job(50)), [None])
        self.now += 11
        self.process(51, 121, parent=50)        # 21 s of CPU in 70 s
        self.assertAlmostEqual(self.cores(self.job(50))[0], 0.3, places=3)

    def test_an_old_idle_hour_does_not_hide_that_it_works(self):
        self.process(50, 0)
        self.cores(self.job(50))
        self.now += 3600
        self.assertEqual(self.cores(self.job(50)), [None])

    def test_the_minute_moves(self):
        """Looked at every five seconds: idle for two minutes, one thread for the next ones."""
        self.process(50, 0)
        for step in range(25):
            self.cores(self.job(50))
            self.now += 5
        self.assertEqual(self.cores(self.job(50)), [0.0])
        for step in range(1, 16):
            self.now += 5
            self.process(50, 5 * step)
            found = self.cores(self.job(50))[0]
        self.assertAlmostEqual(found, 1.0, places=2)

    def test_what_cannot_be_measured_is_never_quiet(self):
        self.process(50, 0)
        self.process(51, 0, parent=50, argv=('docker', 'exec', 'web', 'phpunit'))
        for job in (self.job(50), self.job(99)):
            self.cores(job)
            self.now += 60
            uses = HJ.jobs_use([job, None])
            self.assertIsNone(uses[HJ.holder_key(job)]['cores'])
            self.assertEqual(HJ.quiet_keys(uses), set())

    def test_a_try_without_waiting_uses_only_a_fresh_measure(self):
        self.process(50, 0)
        job = self.job(50)
        self.assertEqual(self.cores(job, look=False), [None])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, HJ.USE_FILE)), 'it measures nothing')
        self.cores(job)
        self.now += 60
        self.assertEqual(self.cores(job), [0.0])
        self.now += 59
        self.assertEqual(self.cores(job, look=False), [0.0])
        self.assertEqual(self.cores(dict(job, started_ts=2.0), look=False), [None], 'another job with the same pid')
        self.now += 1
        self.assertEqual(self.cores(job, look=False), [None], 'a minute old')


class SettingsTest(UseCase):
    def test_the_places_follow_the_config_and_the_count_does_not(self):
        for extra, places in ((0, 2), (3, 5), (-1, 2), (1.5, 2), ('2', 2), (True, 2)):
            self.config_piece(quiet_extra_slots=extra)
            with mock.patch.object(sys, 'stderr'):
                spec = HJ.pool_spec(HJ.CPU_POOL)
                self.assertEqual((spec['n'], spec['places'], HJ.slot_budget(), HJ.slot_count()), (2, places, 2, places), extra)

    def test_what_is_hardly_using_the_processor(self):
        uses = {'idle': {'cores': 0.0}, 'some': {'cores': 0.4}, 'half': {'cores': 0.5}, 'unknown': {'cores': None}}
        for limit, quiet in ((None, {'idle', 'some'}), (0.1, {'idle'}), (0, set()), ('x', {'idle', 'some'})):
            self.config_piece(**({} if limit is None else {'quiet_job_max_cores': limit}))
            with mock.patch.object(sys, 'stderr'):
                self.assertEqual(HJ.quiet_keys(uses), quiet, limit)


class TwoSlotJobTest(UseCase):
    """LR23: a job of weight 2 writes the same json in both of its slots."""

    def setUp(self):
        super().setUp()
        HJ.write_infos(self.tmp, [0, 1], dict(self.job(50), slots=[0, 1], weight=2))
        HJ.write_info(self.tmp, 2, self.job(60))
        self.process(50, 0)
        self.process(60, 0)

    def test_its_use_is_added_once(self):
        with mock.patch.object(HJ, 'light_slot_count', return_value=0), mock.patch.object(HJ, 'short_slot_count', return_value=0):
            runs = HJ.gated_runs(SPEC, self.tmp, [0, 1, 2, 3])
        self.assertEqual([info and info['pid'] for info in runs], [None, 50, 60], 'slot 3 has no json: it stays a job nobody knows')
        HJ.jobs_cpu_pct(runs[1:])
        self.now += 20
        self.process(50, 30)                # 15 % of ten threads
        self.process(60, 2)                 # 1 %
        self.assertAlmostEqual(HJ.jobs_cpu_pct(runs[1:]), 16.0, places=3)

    def test_it_is_measured_once_and_leaves_both_places(self):
        spec = {'name': HJ.CPU_POOL, 'n': 2, 'places': 4}
        infos = [HJ.read_info(self.tmp, i) for i in (0, 1, 2)]
        HJ.jobs_use(infos)
        self.now += 60
        self.process(50, 24)                # 0.4 threads: twice that would not be quiet
        self.process(60, 60)
        uses = HJ.jobs_use(infos)
        self.assertEqual(sorted(use['cores'] for use in uses.values()), [0.4, 1.0])
        self.assertEqual(HJ.busy_slots(self.tmp, [0, 1, 2], HJ.quiet_keys(uses)), [2])
        self.assertEqual(HJ.free_weight(2, spec, [0, 1, 2], [2], 0), 1)


class AtOnceTest(UseCase):
    """Two that look at the same time at a pool whose count has room for one more."""

    def setUp(self):
        super().setUp()
        self.spec = {'name': HJ.CPU_POOL, 'n': 1, 'places': 4}
        self.process(50, 0)
        self.quiet = {HJ.holder_key(self.job(50))}
        self.fds = []
        self.addCleanup(lambda: [os.close(fd) for fd in self.fds])

    def hold(self, slot):
        HJ.write_info(self.tmp, slot, self.job(50))
        fds, slots, _held = HJ.probe_slots(self.tmp, 4, 1)
        self.assertEqual(slots, [slot])
        return fds[0]

    def probe(self):
        fds, slots, _held, _busy = HJ.probe_budget(self.spec, self.tmp, 1, 1, self.quiet)
        self.fds += fds
        return slots

    def test_the_second_finds_the_first_before_it_writes_its_json(self):
        self.fds.append(self.hold(0))
        self.assertEqual(self.probe(), [1], 'the quiet one does not count')
        self.assertEqual(self.probe(), [])

    def test_the_second_looks_while_the_first_one_judges(self):
        """The whole look of the second falls between the locks of the first and its verdict."""
        self.fds.append(self.hold(0))
        real, second = HJ.busy_slots, []

        def judge(*args):
            if not second:
                second.append(None)
                second[0] = self.probe()
            return real(*args)
        with mock.patch.object(HJ, 'busy_slots', side_effect=judge):
            first = self.probe()
        self.assertEqual((first, second), ([1], [[]]))

    def test_the_quiet_one_ends_between_the_two(self):
        """The first tried place 0 while the quiet job had it, and the second takes that place once it is free."""
        quiet, real, second = self.hold(0), HJ.probe_slots, []

        def probe(*args):
            found = real(*args)
            if not second:
                second.append(None)
                os.close(quiet)
                os.remove(os.path.join(self.proc, '50', 'stat'))
                second[0] = self.probe()
            return found
        with mock.patch.object(HJ, 'probe_slots', side_effect=probe):
            first = self.probe()
        self.assertEqual((first, second), ([], [[]]), 'each one finds the other, and both look again')
        self.assertEqual(self.probe(), [0])


class QuietCase(IoCase):
    def pool(self, slots, **values):
        """A pool of this count, with the config piece in `values`. A job is quiet below a tenth of a thread for 2 s."""
        self.env.update(HEAVY_JOB_SLOTS=str(slots), HEAVY_JOB_QUIET_S='2')
        self.config_piece(**dict({'quiet_job_max_cores': 0.1}, **values))

    def job(self, name, works=False, text=JOB):
        """A running job, until the test ends: it works while the file `<name>.works` exists."""
        if works:
            self.works(name)
        proc = self.spawn('run', '--kind', 'tests', '--label', name, '--', self.script(f'{name}.sh', text.format(name=name)))
        self.wait_for(lambda: os.path.exists(os.path.join(self.work, f'{name}.started')), f'the job {name}', 30)
        return proc

    def works(self, name, yes=True):
        path = os.path.join(self.work, f'{name}.works')
        if yes:
            open(path, 'w').close()
        else:
            os.remove(path)

    def status(self):
        return json.loads(self.hj('status', '--json').stdout)

    def counting(self):
        return sorted(job['label'] for job in self.status()['jobs'] if job['counts'])

    def another(self, wait='20', *extra):
        return self.hj('run', '--kind', 'tests', '--label', 'another', '--max-wait', wait, *extra, '--', 'true').returncode


class AdmissionTest(QuietCase):
    def test_two_quiet_jobs_and_somebody_waiting(self):
        self.pool(3, quiet_extra_slots=1)
        running = [self.job('a', works=True), self.job('b'), self.job('c')]
        self.assertEqual(self.another(), 0)
        self.assertEqual([proc.poll() for proc in running], [None] * 3)

    def test_they_work_again(self):
        self.pool(3, quiet_extra_slots=2)
        running = [self.job('a', works=True), self.job('b'), self.job('c'), self.job('d', works=True)]
        self.works('b')
        self.works('c')
        self.wait_for(lambda: self.counting() == ['a', 'b', 'c', 'd'], 'the four to count', 40)
        self.assertEqual(self.another('5'), 75)
        self.assertEqual([proc.poll() for proc in running], [None] * 4, 'none of them is stopped')
        self.works('b', False)
        self.assertEqual(self.another('5'), 75, 'three of them still use the processor')
        self.works('c', False)
        self.assertEqual(self.another(), 0)

    def test_turned_off_and_then_on_for_the_one_that_waits(self):
        self.pool(1)
        self.job('a')
        waiter = self.spawn('run', '--kind', 'tests', '--label', 'another', '--', 'true')
        self.wait_for(lambda: waiter.pid in self.tickets(), 'the ticket')
        for _ in range(4):                      # two minutes of the test: the job is idle and known to be
            time.sleep(1)
            status = self.status()
        self.assertIsNone(waiter.poll())
        self.assertEqual((len(status['slots']), status['free_effective'], self.counting()), (1, 0, ['a']))
        self.pool(1, quiet_extra_slots=1)
        self.assertEqual(waiter.wait(30), 0)
        self.assertEqual([event['label'] for event in self.events('queued')].count('another'), 1, 'the same turn')

    def test_a_job_in_a_container_counts(self):
        self.pool(1, quiet_extra_slots=1)
        os.makedirs(os.path.join(self.work, 'bin'))
        client = self.script('bin/docker', 'sleep 60')
        self.job('a', text='touch {name}.started\n' + client + ' exec web phpunit')
        self.assertEqual(self.another('7'), 75)
        self.assertEqual(self.counting(), ['a'])
        self.assertRegex(self.hj('status').stdout, r'Cuentan: pid \d+ «a»: \? hilos')

    def test_without_waiting(self):
        """It has no time to measure: it enters on what a `status` of the last minute left, and only then."""
        self.pool(1, quiet_extra_slots=1)
        self.env['HEAVY_JOB_QUIET_S'] = '5'
        self.job('a')
        self.assertEqual(self.another('20', '--no-wait'), 75, 'nobody has looked yet')
        self.wait_for(lambda: self.counting() == [], 'a measured minute', 40)
        self.assertEqual(self.another('20', '--no-wait'), 0)
        time.sleep(5)
        self.assertEqual(self.another('20', '--no-wait'), 75, 'that measure is old')

    def test_only_one_of_several_enters_at_a_time(self):
        """A quiet job, a count of 1 and room in the files for three more: tries without waiting, all at once, and waiters."""
        self.pool(1, quiet_extra_slots=3)
        self.job('a')
        self.wait_for(lambda: self.counting() == [], 'a measured minute', 40)
        log = os.path.join(self.work, 'log')
        mark = self.script('mark.sh', f'echo + >> {log}\nsleep 0.7\necho - >> {log}')
        tries = [self.spawn('run', '--no-wait', '--kind', 'tests', '--', mark) for _ in range(3)]
        waiters = [self.spawn('run', '--kind', 'tests', '--max-wait', '40', '--', mark) for _ in range(3)]
        entered = [proc.wait(60) for proc in tries]
        self.assertEqual([proc.wait(60) for proc in waiters], [0, 0, 0])
        self.assertLessEqual(set(entered), {0, 75})
        with open(log) as handle:
            marks = handle.read().split()
        self.assertEqual(marks, ['+', '-'] * (3 + entered.count(0)))


class StatusTest(QuietCase):
    """LR22: a wait names what it waits for."""

    def test_a_full_pool_names_who_counts(self):
        self.pool(3)
        for name in 'abc':
            self.job(name, works=True)
        waiter = self.spawn('run', '--kind', 'tests', '--label', 'another', '--', 'true')
        self.wait_for(lambda: waiter.pid in self.tickets(), 'the ticket')
        status = self.status()
        self.assertEqual((status['head']['pid'], status['head']['reason']), (waiter.pid, 'slots'))
        self.assertEqual([(job['label'], job['counts']) for job in status['jobs']], [('a', True), ('b', True), ('c', True)])
        for job in status['jobs']:
            self.assertGreater(job['cores'], 0.1)
        text = self.hj('status').stdout
        self.assertIn('El primero espera por: sin hueco libre: los que cuentan ocupan 3 de 3 y necesita 1.', text)
        line = next(line for line in text.splitlines() if 'Cuentan: ' in line)
        for job in status['jobs']:
            self.assertRegex(line, rf'pid {job["pid"]} «{job["label"]}»: [0-9.]+ hilos')

    def test_a_measured_rule_says_its_value_and_its_limit(self):
        self.pool(2, admission_io_full_max_pct=30, admission_io_escape_after_min=0)
        self.job('a')
        self.set_io(80)
        waiter = self.spawn('run', '--kind', 'tests', '--label', 'another', '--', 'true')
        self.wait_for(lambda: waiter.pid in self.tickets(), 'the ticket')
        head = self.status()['head']
        self.assertEqual((head['pid'], head['reason']), (waiter.pid, 'io-pressure'))
        self.assertIn('80 % > 30 %', head['text'])
        text = self.hj('status').stdout
        self.assertIn(f'El primero espera por: {head["text"]}', text)
        self.assertNotIn('Cuentan: ', text, 'there is a free slot')


if __name__ == '__main__':
    unittest.main()
