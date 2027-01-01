#!/usr/bin/env python3
"""Tests of the quiet jobs of the `heavy-job` piece (change route-by-capacity, LR21, LR22, LR23).
Run: python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_quiet_slots
The measure is tested over a made-up /proc with the clock in the hands of the test; the admission with real runs of the real
script over a temporary state directory, where a minute is two seconds and a job that works is a loop that rests half the time."""
import contextlib
import io
import json
import os
import shutil
import signal
import sys
import time
import types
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


SYSTEMD_RUN = '''#!/bin/sh
# like `systemd-run --scope`: a cgroup with the name of the unit, and the command after `--`
for a; do shift; case $a in --unit=*) unit=${a#--unit=};; --) break;; esac; done
mkdir -p "$HEAVY_JOB_CGROUP_ROOT/app.slice/$unit"
echo 'some avg10=0.00 avg60=0.00 avg300=0.00 total=0' > "$HEAVY_JOB_CGROUP_ROOT/app.slice/$unit/cpu.pressure"
exec "$@"
'''


class UseCase(MeasureCase):
    """In this process: a made-up /proc and a made-up cgroup for each job, and a state directory and a config folder that
    belong to the test."""

    def setUp(self):
        super().setUp()
        self.cgroups = os.path.join(self.tmp, 'cgroup')
        patch = mock.patch.dict(os.environ, {'HEAVY_JOB_DIR': self.tmp, 'CLAUDE_TOOLKIT_CONFIG_DIR': self.config,
                                             'HEAVY_JOB_SLOTS': '2', 'HEAVY_JOB_LIGHT_SLOTS': '0',
                                             'HEAVY_JOB_CGROUP_ROOT': self.cgroups})
        patch.start()
        self.addCleanup(patch.stop)

    def pressure(self, unit, seconds):
        """The cgroup of that unit says that some process of it has waited this long for a processor."""
        folder = os.path.join(self.cgroups, 'app.slice', unit)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'cpu.pressure'), 'w') as handle:
            handle.write(f'some avg10=0.00 avg60=0.00 avg300=0.00 total={int(seconds * 1e6)}\n'
                         'full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n')

    def job(self, pid):
        unit = f'heavy-job-run-{pid}.scope'
        self.pressure(unit, 0)
        return dict(super().job(pid), scope=unit)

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

    def test_a_process_whose_parent_died_hangs_from_the_wrapper(self):
        job = dict(self.job(50), wrapper_pid=40)
        self.process(40, 0)
        self.process(50, 0, parent=40)
        self.process(51, 0, parent=40)
        self.cores(job)
        self.now += 60
        self.process(51, 54, parent=40)
        self.assertAlmostEqual(self.cores(job)[0], 0.9, places=3)

    def test_a_container_client_that_comes_and_goes(self):
        """What the container did while the client was there is in no sample: the minute starts again when it goes."""
        job = self.job(50)
        self.process(50, 0)
        self.cores(job)
        for _ in range(7):
            self.now += 10
            self.process(51, 0, parent=50, argv=('docker', 'exec', 'web', 'phpunit'))
            self.assertEqual(self.cores(job), [None])
        shutil.rmtree(os.path.join(self.proc, '51'))
        for _ in range(6):
            self.now += 10
            self.assertEqual(self.cores(job), [None])
        self.now += 10
        self.assertEqual(self.cores(job), [0.0])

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


class TurnTest(UseCase):
    """LR23 on a full machine: a job without its turn uses as little as an idle one, and it is not quiet."""

    def look(self, job, seconds=0):
        """(used, wanted, is it quiet) after `seconds` more."""
        self.now += seconds
        uses = HJ.jobs_use([job])
        use = uses[HJ.holder_key(job)]
        return use['cores'], use['wanted'] and round(use['wanted'], 3), bool(HJ.quiet_keys(uses))

    def thread(self, pid, tid, waited):
        path = os.path.join(self.proc, str(pid), 'task', str(tid))
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, 'schedstat'), 'w') as handle:
            handle.write(f'0 {int(waited * 1e9)} 7\n')

    def test_the_wait_of_every_thread_is_added(self):
        job = self.job(50)
        self.process(50, 0)
        self.process(51, 0, parent=50, waited=100)
        self.look(job)
        self.process(51, 6, parent=50, waited=124)
        self.thread(51, 52, 12)                     # one that started meanwhile
        self.assertEqual(self.look(job, 60), (0.1, 0.7, False))

    def test_an_idle_one_hardly_waits(self):
        job = self.job(50)
        self.process(50, 0, waited=100)
        self.look(job)
        self.process(50, 6, waited=106)
        self.assertEqual(self.look(job, 60), (0.1, 0.2, True))

    def test_the_wait_of_a_thread_that_ended_is_not_taken_from_the_others(self):
        job = self.job(50)
        self.process(50, 0)
        self.thread(50, 52, 500)
        self.look(job)
        self.process(50, 0, waited=36)
        shutil.rmtree(os.path.join(self.proc, '50', 'task', '52'))
        self.assertEqual(self.look(job, 60), (0.0, 0.6, False))

    def test_the_processes_that_ended_are_in_the_pressure_of_its_cgroup(self):
        """A chain of short commands: each look finds another one, which has hardly waited yet."""
        for names, unit in (({'scope': 'heavy-job-run-7.scope'}, 'heavy-job-run-7.scope'),
                            ({'detached': '7'}, 'heavy-job-7.service')):
            job = dict(self.job(50), **names)
            shutil.rmtree(self.proc, True)
            self.process(50, 0)
            self.pressure(unit, 1000)
            self.look(job)
            self.pressure(unit, 1030)
            self.process(50, 0, ended=6, waited=3)
            self.assertEqual(self.look(job, 60), (0.1, 0.6, False), unit)
            os.remove(os.path.join(self.tmp, HJ.USE_FILE))

    def test_a_job_without_a_cgroup_of_its_own_counts(self):
        """The same chain in a job that `run` started as a plain child: what those commands waited is nowhere."""
        job = self.job(50)
        plain = {key: value for key, value in job.items() if key != 'scope'}
        for name, other in (('plain child', plain), ('its cgroup is gone', dict(job, scope='heavy-job-run-8.scope')),
                            ('detached without a unit', dict(plain, detached='9'))):
            with self.subTest(name):
                self.process(50, 0)
                self.look(other)
                self.process(50, 0, ended=6, waited=3)
                self.assertEqual(self.look(other, 60), (None, None, False))

    def test_a_cgroup_that_is_lost_starts_the_minute_again(self):
        job, path = self.job(50), os.path.join(self.cgroups, 'app.slice', 'heavy-job-run-50.scope', 'cpu.pressure')
        self.process(50, 0)
        self.look(job)
        self.assertEqual(self.look(job, 60), (0.0, 0.0, True))
        os.remove(path)
        self.assertEqual(self.look(job, 10), (None, None, False))
        self.pressure('heavy-job-run-50.scope', 40)
        self.assertEqual(self.look(job, 10), (None, None, False))
        self.assertEqual(self.look(job, 60), (0.0, 0.0, True))

    def test_a_wait_that_cannot_be_read_counts(self):
        job, path = self.job(50), os.path.join(self.proc, '50', 'task', '50', 'schedstat')
        for text in (None, '0 0 0\n'):              # a kernel without it, and one with the accounting off
            for _ in range(2):
                self.process(50, 0)
                os.remove(path)
                if text:
                    with open(path, 'w') as handle:
                        handle.write(text)
                found = self.look(job, 60)
            self.assertEqual(found, (None, None, False), text)


class SettingsTest(UseCase):
    def test_the_places_follow_the_config_and_the_count_does_not(self):
        for extra, places in ((0, 2), (3, 5), (-1, 2), (1.5, 2), ('2', 2), (True, 2)):
            self.config_piece(quiet_extra_slots=extra)
            with mock.patch.object(sys, 'stderr'):
                spec = HJ.pool_spec(HJ.CPU_POOL)
                self.assertEqual((spec['n'], spec['places'], HJ.slot_budget(), HJ.slot_count()), (2, places, 2, places), extra)

    def test_what_is_hardly_using_the_processor(self):
        uses = {'idle': {'wanted': 0.0}, 'some': {'wanted': 0.4}, 'half': {'wanted': 0.5}, 'unknown': {'wanted': None}}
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


class PoolCase(UseCase):
    """Jobs in slots of a real pool that are only a lock, a json and a made-up process; no rule but the room holds anybody."""

    def setUp(self):
        super().setUp()
        for patch in (mock.patch.dict(os.environ, {'HEAVY_JOB_SCAN': '0'}), mock.patch.object(HJ, 'resource_block', return_value=None)):
            patch.start()
            self.addCleanup(patch.stop)
        self.open = set()
        self.addCleanup(lambda: [os.close(handle) for handle in self.open])

    def pool(self, count, extra):
        os.environ['HEAVY_JOB_SLOTS'] = str(count)
        self.config_piece(quiet_extra_slots=extra)
        return HJ.pool_spec(HJ.CPU_POOL)

    def take(self, slot, job):
        """That job in that slot, until its lock is closed."""
        handle = os.open(HJ.lock_path(self.tmp, slot), os.O_RDWR | os.O_CREAT, 0o600)
        self.open.add(handle)
        HJ.fcntl.flock(handle, HJ.fcntl.LOCK_EX | HJ.fcntl.LOCK_NB)
        HJ.claim_slots([handle], [slot], self.tmp, f'id-{slot}')
        HJ.write_info(self.tmp, slot, dict(job, slots=[slot]))
        return handle

    def end(self, handle):
        self.open.remove(handle)
        os.close(handle)

    def enters(self):
        """The slots that somebody who does not wait takes, and gives back; [] when there is no room."""
        with mock.patch.object(sys, 'stderr', io.StringIO()):
            try:
                found = HJ.wait_for_turn(self.tmp, 1, None, True, None)
            except SystemExit as error:
                self.assertEqual(error.code, 75)
                return []
        for handle in found[0]:
            os.close(handle)
        return list(found[1])

    def status_text(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            HJ.print_pool(HJ.collect_status(), '')
        return out.getvalue()


class ClosedPlaceTest(PoolCase):
    """A setting that is lowered closes places and stops nobody: a job in one of them goes on counting until it ends."""

    def test_everybody_sees_it_and_nobody_enters_over_it(self):
        for before, after in (((1, 1), (1, 0)), ((3, 0), (1, 0)), ((2, 1), (1, 1))):
            with self.subTest(before=before, after=after):
                slot = sum(before) - 1
                self.pool(*before)
                self.process(50, 0)
                held = self.take(slot, self.job(50))
                spec = self.pool(*after)
                self.assertGreaterEqual(slot, spec['places'])
                self.assertEqual(HJ.held_slots(self.tmp, spec['places']), [slot])
                self.assertEqual(HJ.live_job_ids([spec]), {f'id-{slot}'})
                self.assertEqual(HJ.held_jobs(), 1)
                self.assertEqual([info['pid'] for info in HJ.gated_runs({'name': HJ.SHORT_POOL}, self.tmp, [])], [50])
                status = HJ.collect_status()
                self.assertEqual(([job['pid'] for job in status['jobs']], status['free_effective']), ([50], 0))
                self.assertEqual(self.enters(), [])
                self.end(held)
                self.assertEqual(self.enters(), [0])
                self.assertEqual(len(HJ.collect_status()['slots']), spec['places'], 'the empty closed place is not shown')

    def test_an_empty_slot_that_nobody_can_take_is_not_called_free(self):
        self.pool(1, 1)
        self.process(50, 0)
        held = self.take(1, self.job(50))
        self.pool(1, 0)
        text = self.status_text()
        self.assertIn('hueco 0: vacío, pero no libre: los trabajos que cuentan ya llenan los 1 huecos\n', text)
        self.assertIn('hueco 1: OCUPADO', text)
        self.assertIn('Cuentan: pid 50', text)
        self.end(held)
        self.assertIn('hueco 0: libre\n', self.status_text())

    def test_a_quiet_job_in_a_closed_place_takes_no_open_one(self):
        """Two of extra, then one: places 0 to 2 are open, a quiet job is in 3 and one that works in 0."""
        self.pool(2, 2)
        self.process(50, 0)
        self.process(60, 0)
        self.take(0, self.job(60))
        self.take(3, self.job(50))
        spec = self.pool(2, 1)
        HJ.quiet_jobs(spec, self.tmp)
        self.now += 60
        self.process(60, 60)
        self.assertEqual(HJ.quiet_jobs(spec, self.tmp), {HJ.holder_key(self.job(50))})
        self.assertEqual(self.enters(), [1])
        self.take(1, self.job(70))
        self.assertEqual(self.enters(), [], 'two that count')


class CoveredEmulatorTest(PoolCase):
    """An emulator outside the semaphore in the folder of a job takes no slot because that job's counts for both (`mark_covered`)."""

    def setUp(self):
        super().setUp()
        self.spec = self.pool(1, 1)
        self.mine = dict(self.job(os.getpid()), cwd=self.work)      # `mark_covered` looks for it in the real /proc
        self.process(os.getpid(), 0)
        self.take(0, self.mine)
        HJ.quiet_jobs(self.spec, self.tmp)
        self.now += 60
        self.assertEqual(HJ.quiet_jobs(self.spec, self.tmp), {HJ.holder_key(self.mine)})

    def scans(self):
        """(what a look at the machine finds, is there room for one more)."""
        emulator = {'pid': 7, 'kind': 'emulator', 'cwd': self.work, 'pool': HJ.CPU_POOL, 'argv': ['emulator']}
        return ([], True), ([emulator], False)

    def test_the_job_counts_for_who_enters_and_for_status(self):
        os.environ['HEAVY_JOB_SCAN'] = '1'
        for items, room in self.scans():
            with mock.patch.object(HJ, 'shared_scan', side_effect=lambda age: ([dict(item) for item in items], self.now)):
                self.assertEqual(self.enters(), [1] if room else [])
                status = HJ.collect_status()
            self.assertEqual((status['free_effective'], status['jobs'][0]['counts']), (1, False) if room else (0, True))

    def test_the_job_counts_for_who_may_pass(self):
        os.environ['HEAVY_JOB_SCAN'] = '1'
        ticket = HJ.ticket_of({}, 1, 1, HJ.CPU_POOL)
        for items, room in self.scans():
            can_start = HJ.lazy_admission(self.spec, self.tmp, 1, dict, lambda: [dict(item) for item in items])
            self.assertIs(can_start(ticket), room)

    def test_the_job_counts_for_the_reserved_head(self):
        waiter = {'pid': 8, 'ts': 1, 'info': {'cwd': self.work}}
        for items, room in self.scans():
            with mock.patch.object(HJ, 'read_queue', return_value=[waiter]), mock.patch.object(HJ.policy, 'reserved', return_value=True):
                self.assertIs(HJ.reserved_cpu_head_fits(HJ.mark_covered([dict(item) for item in items]), 0, None), room)


class PartialEntryTest(PoolCase):
    """LR24: what a reserved first waiter that needs more does with the slots there are. The real loop of the waiter, one look
    after another, with its clock in the hands of the test; the two that run work."""

    def setUp(self):
        super().setUp()
        real = time.time() - self.now
        for patch in (mock.patch.object(HJ.time, 'time', side_effect=lambda: real + self.now),
                      mock.patch.dict(os.environ, {'PROJECT_PAUSE_BIN': os.path.join(self.tmp, 'none')})):
            patch.start()
            self.addCleanup(patch.stop)

    def machine(self, count=3, running=2, extra=0, **values):
        self.pool(count, extra)
        self.config_piece(quiet_extra_slots=extra, **values)
        for slot in range(running):
            self.process(50 + slot, 0)
            self.take(slot, self.job(50 + slot))

    def queued(self, weight, ago, mode='run'):
        """A ticket that arrived `ago` minutes ago."""
        info = {'mode': mode, 'weight': weight, 'pool': HJ.CPU_POOL, 'label': f'weight {weight}', 'cwd': self.work}
        ticket = HJ.enqueue(self.tmp, info, int((time.time() - ago * 60) * 1e9))
        self.addCleanup(lambda: os.path.exists(ticket['path']) and HJ.leave_queue(ticket))
        return ticket

    def wait(self, ticket, at=None, limit=3000):
        """(seconds waited, slots) of that ticket, or None when it is still waiting after `limit`. `at` has what happens
        meanwhile, by the seconds since the start."""
        start, events = self.now, sorted((at or {}).items())

        class Late(Exception):
            pass

        def sleep(seconds):
            self.now += seconds
            while events and self.now - start >= events[0][0]:
                events.pop(0)[1]()
            if self.now - start > limit:
                raise Late
        # a `sleep` of its own: the one of the module is also how `subprocess` waits for a program, which would move this clock
        clock = types.SimpleNamespace(**dict(vars(time), sleep=sleep))
        with mock.patch.object(HJ, 'time', clock), mock.patch.object(sys, 'stderr', io.StringIO()) as self.said:
            try:
                fds, slots, _dir, self.asked = HJ.wait_for_turn(self.tmp, ticket['info']['weight'], None, False, ticket, job_id='head')
            except Late:
                return None
        self.addCleanup(lambda: [os.close(handle) for handle in fds])
        return round(self.now - start), slots

    def test_it_enters_with_the_slot_there_is(self):
        """Three slots, two taken, a first one of weight 2 and four of weight 1 behind that fit."""
        self.machine()
        behind = [self.queued(1, ago) for ago in (40, 39, 38, 37)]
        head = self.queued(2, 50)
        self.assertIsNone(self.wait(behind[0], limit=300), 'nobody passes a reserved one')
        self.assertEqual(self.wait(head), (600, [2]))
        self.assertIn('entro con 1 de los 2 huecos que pedí', self.said.getvalue())
        info = HJ.build_info([2], self.asked, 'tests', 50, mock.Mock(cmd=['true'], label='head', need_memory=None), 'run')
        self.assertEqual((info['weight'], info['slots'], info['demoted_from']), (1, [2], 2))
        self.assertIn('pidió 2 huecos y entró con los que había', HJ.holder_text({'holder': info}))

    def test_its_turn_has_to_be_reserved(self):
        self.machine()
        self.assertEqual(self.wait(self.queued(2, 40)), (900, [2]), 'five minutes to be reserved, and ten more')

    def test_all_of_its_slots_as_soon_as_they_are_free(self):
        self.machine(running=1)
        busy = self.take(1, self.job(60))
        self.assertEqual(self.wait(self.queued(2, 50), {300: lambda: self.end(busy)}), (300, [1, 2]))

    def test_the_count_starts_again_when_the_slot_is_taken(self):
        self.machine()
        taken = []
        found = self.wait(self.queued(2, 50), {300: lambda: taken.append(self.take(2, self.job(60))), 320: lambda: self.end(taken[0])})
        self.assertEqual(found, (920, [2]))

    def test_a_lock_of_an_instant_does_not_start_it_again(self):
        """Who reads the slots takes the lock of a free one for a moment: the time around that look is not counted, no more."""
        self.machine()
        taken = []
        found = self.wait(self.queued(2, 50), {300: lambda: taken.append(self.take(2, self.job(60))), 305: lambda: self.end(taken[0])})
        self.assertEqual(found, (610, [2]))

    def test_every_other_rule_with_its_whole_weight(self):
        self.machine()
        ticket, denied = self.queued(2, 50), {'reason': 'memory', 'wait': None, 'text': 'memory: too little'}
        with mock.patch.object(HJ, 'resource_block', side_effect=lambda spec, weight, *_, **__: denied if weight == 2 else None):
            self.assertIsNone(self.wait(ticket))
            self.assertEqual(ticket['info']['reason'], 'slots')
            self.assertIn('necesita 2; con los que hay tampoco entra: memory: too little', self.status_text())

    def test_the_time_in_which_another_rule_says_no_is_not_counted(self):
        self.machine()
        denied = {'reason': 'memory', 'wait': None, 'text': 'memory: too little'}
        with mock.patch.object(HJ, 'resource_block', return_value=None) as rule:
            found = self.wait(self.queued(2, 50), {300: lambda: setattr(rule, 'return_value', denied),
                                                   900: lambda: setattr(rule, 'return_value', None)})
        self.assertEqual(found, (1205, [2]), '295 s before, and the rest from the first look without it')

    def gives_back(self, free_slot=False, weight=2, quiet=False, extra=0, **rule):
        """Does a job of weight 2, four hours in slots 0 and 1 of three, give one back to the first of the queue? `rule` is what
        `resource_block` answers."""
        for handle in list(self.open):
            self.end(handle)
        self.machine(running=2 if free_slot else 3, extra=extra)
        long_job = dict(self.job(50), started_ts=self.now - 4 * 3600, weight=2, slots=[0, 1])
        for slot in (0, 1):
            HJ.write_info(self.tmp, slot, long_job)
        key = {HJ.holder_key(long_job)} if quiet else set()
        with mock.patch.object(HJ, 'resource_block', **rule), mock.patch.object(HJ, 'quiet_jobs', return_value=key):
            ticket = self.queued(weight, 50)
            self.assertIsNone(self.wait(ticket, limit=60))
            self.assertEqual(ticket['info']['reason'], 'slots')
            due = HJ.demotion_due(HJ.pool_spec(HJ.CPU_POOL), self.tmp, [0, 1], long_job, HJ.fairness_settings())
        HJ.leave_queue(ticket)
        return due

    def test_a_long_job_gives_a_slot_to_who_enters_with_it(self):
        self.assertTrue(self.gives_back(return_value=None))
        self.assertTrue(self.gives_back(weight=1, return_value=None))

    def test_it_keeps_it_when_who_waits_lacks_anything_else(self):
        denied = {'reason': 'memory', 'wait': None, 'text': 'memory: too little'}
        self.assertFalse(self.gives_back(free_slot=True, return_value=denied))
        self.assertFalse(self.gives_back(return_value=denied), 'with no slot free, who waits has not asked for the memory yet')
        self.assertFalse(self.gives_back(weight=1, return_value=denied))

    def test_it_keeps_it_when_giving_it_makes_no_room(self):
        self.assertFalse(self.gives_back(weight=3, quiet=True, extra=2, return_value=None), 'the slots of a quiet job do not count')
        self.assertTrue(self.gives_back(quiet=True, return_value=None), 'but without extra places nobody else fits in them')

    def lane(self):
        """Why no short job may enter now, or None."""
        return HJ.short_lane_block(self.tmp, 1, None, HJ.fairness_settings(), HJ.time.time())

    def test_short_jobs_one_after_another_do_not_keep_it_waiting(self):
        """One starts in its own lane every 40 s, when the lane lets it, and each one begins a pause of 45 s."""
        self.machine()
        started, lanes = [-1000], []

        def short():
            lanes.append(self.lane())
            if lanes[-1] is None:
                started.append(self.now)

        def rule(*_, **__):
            left = started[-1] + 45 - self.now
            return {'reason': 'settle', 'wait': left, 'text': 'a pause'} if left > 0 else None
        with mock.patch.object(HJ, 'resource_block', side_effect=rule):
            waited, slots = self.wait(self.queued(2, 50), {when: short for when in range(40, 3000, 40)})
        self.assertEqual(slots, [2])
        self.assertTrue(600 <= waited <= 650, waited)
        self.assertEqual([lane['reason'] for lane in lanes if lane], ['reserved'], 'only while the last pause ends')

    def test_no_short_job_enters_while_another_rule_says_no(self):
        for denied, lane in (({'reason': 'memory', 'wait': None, 'text': 'memory: too little'}, 'reserved'), (None, None)):
            with self.subTest(denied=denied), mock.patch.object(HJ, 'resource_block', return_value=denied):
                for handle in list(self.open):
                    self.end(handle)
                self.machine()
                ticket = self.queued(2, 50)
                self.wait(ticket, limit=60)
                self.assertEqual((self.lane() or {}).get('reason'), lane)
                HJ.leave_queue(ticket)

    def test_status_says_how_long_is_left(self):
        self.machine()
        ticket, texts = self.queued(2, 50), []
        self.wait(ticket, {230: lambda: texts.append(self.status_text())})      # 370 s, give or take the rounding to a second
        self.assertIn('los que cuentan ocupan 2 de 3 y necesita 2; si sigue habiendo alguno libre, entra con los que haya dentro de 6 min',
                      texts[0])

    def test_who_does_not_enter_with_less(self):
        for name, mode, values in (('a hold', 'hold', {}), ('turned off', 'run', {'reserved_partial_after_min': 0})):
            with self.subTest(name):
                for handle in list(self.open):
                    self.end(handle)
                self.machine(**values)
                ticket = self.queued(2, 50, mode)
                self.assertIsNone(self.wait(ticket))
                self.assertIsNone(ticket['info'].get('partly'))
                HJ.leave_queue(ticket)

    def test_a_try_without_waiting(self):
        self.machine()
        with mock.patch.object(sys, 'stderr', io.StringIO()), self.assertRaises(SystemExit) as end:
            HJ.wait_for_turn(self.tmp, 2, None, True, None)
        self.assertEqual(end.exception.code, 75)

    def test_an_unwrapped_job_takes_its_slot(self):
        self.machine()
        os.environ['HEAVY_JOB_SCAN'] = '1'
        outside = [{'pid': 7, 'kind': 'tests', 'cwd': '/', 'pool': HJ.CPU_POOL, 'argv': ['pytest']}]
        for found, end in ((outside, None), ([], (600, [2]))):
            with mock.patch.object(HJ, 'shared_scan', side_effect=lambda age: ([dict(item) for item in found], self.now)):
                ticket = self.queued(2, 50)
                self.assertEqual(self.wait(ticket), end)
                HJ.leave_queue(ticket)

    def test_the_limit_with_quiet_jobs(self):
        """A count of 2, one that works and one quiet: it takes the slot that the quiet one leaves, and no more."""
        self.machine(count=2, extra=1)
        start, real = self.now, HJ.quiet_jobs

        def quiet(*args, **kwargs):
            self.process(50, self.now - start)
            return real(*args, **kwargs)
        with mock.patch.object(HJ, 'quiet_jobs', side_effect=quiet):
            waited, slots = self.wait(self.queued(2, 50))
        self.assertEqual(slots, [2])
        self.assertAlmostEqual(waited, 660, delta=10, msg='a minute to know that it is quiet, and ten more')


class QuietCase(IoCase):
    def setUp(self):
        """Each job in a made-up cgroup of its own, as on a machine with systemd."""
        super().setUp()
        self.script('systemd-run')
        with open(os.path.join(self.work, 'systemd-run'), 'w') as handle:
            handle.write(SYSTEMD_RUN)
        self.env.update(HEAVY_JOB_SCOPE_LAUNCHER='systemd', HEAVY_JOB_SYSTEMD_RUN=os.path.join(self.work, 'systemd-run'),
                        HEAVY_JOB_CGROUP_ROOT=os.path.join(self.tmp, 'cgroup'))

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

    def test_turned_off_with_a_job_in_the_extra_place(self):
        self.pool(1, quiet_extra_slots=1)
        first = self.job('a')
        self.wait_for(lambda: self.counting() == [], 'a measured minute', 40)
        second = self.job('b')
        self.pool(1)
        self.assertEqual(self.counting(), ['a', 'b'])
        os.killpg(first.pid, signal.SIGTERM)
        first.wait(30)
        self.assertEqual((self.counting(), self.status()['free_effective']), (['b'], 0))
        self.assertEqual(self.another('3'), 75)
        self.assertIsNone(second.poll())

    def test_what_a_job_leaves_behind_counts(self):
        """A process whose parent ended works, and the command of the job only waits."""
        self.pool(1, quiet_extra_slots=1)
        self.works('left')
        self.script('left.sh', JOB.format(name='left'))
        self.job('a', text='(./left.sh &)\ntouch {name}.started\nsleep 60')
        self.assertEqual(self.another('8'), 75)
        self.assertEqual(self.counting(), ['a'])

    def test_a_job_in_a_container_counts(self):
        self.pool(1, quiet_extra_slots=1)
        os.makedirs(os.path.join(self.work, 'bin'))
        client = self.script('bin/docker', 'sleep 60')
        self.job('a', text='touch {name}.started\n' + client + ' exec web phpunit')
        self.assertEqual(self.another('7'), 75)
        self.assertEqual(self.counting(), ['a'])
        self.assertRegex(self.hj('status').stdout, r'Cuentan: pid \d+ «a»: \? hilos')

    def test_a_job_without_a_cgroup_of_its_own_counts(self):
        self.env['HEAVY_JOB_SCOPE_LAUNCHER'] = 'none'
        self.pool(1, quiet_extra_slots=1)
        self.job('a')
        self.assertEqual(self.another('7'), 75)
        self.assertEqual(self.counting(), ['a'])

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

    def test_a_first_one_that_needs_more_room_than_there_is(self):
        self.pool(2)
        self.job('a')
        waiter = self.spawn('run', '--kind', 'tests', '--weight', '2', '--label', 'another', '--', 'true')
        self.wait_for(lambda: waiter.pid in self.tickets(), 'the ticket')
        status = self.status()
        self.assertEqual((status['free_effective'], status['head']['reason']), (1, 'slots'))
        text = self.hj('status').stdout
        self.assertIn('los que cuentan ocupan 1 de 2 y necesita 2', text)
        self.assertRegex(text, r'Cuentan: pid \d+ «a»: ')

    def test_a_measured_rule_says_its_value_and_its_limit(self):
        self.pool(2, admission_io_full_max_pct=30, admission_io_escape_after_min=0)
        self.job('a')
        self.set_io(80)
        waiter = self.spawn('run', '--kind', 'tests', '--label', 'another', '--', 'true')
        self.wait_for(lambda: waiter.pid in self.tickets(), 'the ticket')
        # each answer is asked again if the waiter had the free slot in its hand, to look, when it was given; each on its
        # own, because two in a row without that is a matter of luck on a loaded machine
        def head_seen():
            head = self.status()['head']
            return head['reason'] != 'slots' and head

        def text_seen():
            text = self.hj('status').stdout
            return 'holder desconocido' not in text and text
        head = self.wait_for(head_seen, 'what holds the first one', 60)
        text = self.wait_for(text_seen, 'the same in words', 60)
        self.assertEqual((head['pid'], head['reason']), (waiter.pid, 'io-pressure'))
        self.assertIn('80 % > 30 %', head['text'])
        self.assertIn(f'El primero espera por: {head["text"]}', text)
        self.assertNotIn('Cuentan: ', text, 'there is a free slot')


if __name__ == '__main__':
    unittest.main()
