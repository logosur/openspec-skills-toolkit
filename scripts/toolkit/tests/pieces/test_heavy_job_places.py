"""Tests for the change places-from-memory: how many jobs a machine takes (PM1), the pause after a start (PM2) and who keeps the
threads busy (PM3).

The machine is made up: its memory, its processor pressure and its cgroups are files of a temporary directory.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.tests.pieces import test_heavy_job as base

HJ, GIB, NOW = base.HJ, 1048576, 10_000.0
threads = HJ.heavy_job_threads


class PlacesCase(base.SlotTestCase):
    """Six places over made memory figures, and settings of its own."""
    slots = '6'

    def setUp(self):
        super().setUp()
        config = os.path.join(self.dir, 'config')
        os.makedirs(config)
        self.piece = os.path.join(config, 'heavy-job.json')
        self.env.update(CLAUDE_TOOLKIT_CONFIG_DIR=config, HEAVY_JOB_SETTLE='30', HEAVY_JOB_MIN_AVAIL_GIB='2.5')

    def configure(self, **values):
        with open(self.piece, 'w') as handle:
            json.dump(values, handle)

    def memory(self, available, total=62.0):
        path = os.path.join(self.dir, 'meminfo')
        with open(path, 'w') as handle:
            handle.write(f'MemTotal: {int(total * GIB)} kB\n' + ('' if available is None else f'MemAvailable: {int(available * GIB)} kB\n'))
        self.env['HEAVY_JOB_MEMINFO'] = path

    def first(self, *args):
        self.spawn('run', *args, '--label', 'first', '--', 'sleep', '30')
        return self.wait_for_json(0)

    def second(self, *args):
        return self.hj('run', '--no-wait', *args, '--', 'true')


class CountTest(PlacesCase):
    """PM1: the cap by the threads, and the rules that stay."""

    def count(self, cpus, gib, value='auto'):
        self.memory(1, gib)
        with mock.patch.dict(os.environ, HEAVY_JOB_MEMINFO=self.env['HEAVY_JOB_MEMINFO']), mock.patch.object(HJ.os, 'cpu_count', return_value=cpus), \
                mock.patch.object(HJ, '_load_raw_config', return_value={'default_slots': value}):
            return HJ.configured_slots()

    def test_the_memory_decides_and_half_the_threads_is_the_most(self):
        self.assertEqual([self.count(*machine) for machine in ((12, 62.7), (8, 15.3), (8, 64), (4, 24))], [6, 1, 4, 2])

    def test_a_fixed_number_is_used_as_it_is(self):
        self.assertEqual(self.count(12, 62.7, 3), 3)

    def test_without_the_memory_there_is_one_for_every_four_threads(self):
        with open(os.path.join(self.dir, 'nothing'), 'w'):
            pass
        with mock.patch.dict(os.environ, HEAVY_JOB_MEMINFO=os.path.join(self.dir, 'nothing')), mock.patch.object(HJ.os, 'cpu_count', return_value=12):
            self.assertEqual(HJ.auto_slot_count(), 3)

    def test_a_full_processor_holds_who_waits_with_places_free(self):
        pressure = os.path.join(self.dir, 'cpu-pressure')
        with open(pressure, 'w') as handle:
            handle.write('some avg10=90.00 avg60=90.00 avg300=90.00 total=1\n')
        self.env.update(HEAVY_JOB_CPU_PRESSURE=pressure, HEAVY_JOB_SETTLE='0')
        self.memory(40)
        for i in range(4):
            self.spawn('run', '--label', f'job {i}', '--', 'sleep', '30')
            self.wait_for_json(i)
        self.configure(admission_cpu_some_max_pct=75)
        self.assertEqual(self.second().returncode, 75)
        self.assertEqual(self.status()['admission']['reason'], 'cpu-pressure')


class CoveredTest(unittest.TestCase):
    """PM2, the sum: what the jobs still in their pause may take, and what the one that waits needs of the rest."""

    def covered(self, available, holders, weight=1, need=None, total=62, minimum=2.5):
        mem = {'MemTotal': total and total * GIB, 'MemAvailable': available and available * GIB}
        return HJ.pause_covered(weight, need, holders, mem, minimum, 15, 45, NOW)

    @staticmethod
    def job(age=5, places=1, need=None):
        return {'pid': 7, 'started_ts': NOW - age, 'places': places, 'need': need}

    def test_enough_for_both(self):
        self.assertTrue(self.covered(35, [self.job()]))
        self.assertTrue(self.covered(16, [self.job()]))
        self.assertFalse(self.covered(15, [self.job()]))

    def test_every_job_in_its_pause_counts_and_every_place(self):
        three = [self.job(5), self.job(12), self.job(20)]
        self.assertTrue(self.covered(35, three))
        self.assertFalse(self.covered(35, three, weight=2))         # 11 left, and it may take 16
        self.assertFalse(self.covered(35, [self.job(places=4)]))

    def test_a_job_past_its_pause_does_not_count(self):
        self.assertTrue(self.covered(17, [self.job(), self.job(46), self.job(3600, places=3)]))

    def test_what_they_declare_counts_if_it_is_more_and_so_does_the_reserve(self):
        self.assertFalse(self.covered(38, [self.job(need=30)], need=30))    # 19.4 left, and it needs 27.9
        self.assertTrue(self.covered(47, [self.job(need=30)], need=30))
        self.assertFalse(self.covered(15, [self.job(need=1)], need=1))      # a place is the least

    def test_the_minimum_of_the_machine_counts_if_it_is_more(self):
        self.assertFalse(self.covered(20, [self.job()], minimum=13))

    def test_without_the_rule_or_a_reading_nothing_is_covered(self):
        self.assertFalse(self.covered(62, [self.job()], minimum=0))
        self.assertFalse(self.covered(None, [self.job()]))
        self.assertFalse(self.covered(62, [self.job(need=10)], total=None))

    def test_a_start_that_nobody_can_date_does_not_count(self):
        self.assertTrue(self.covered(8, [{'pid': None, 'started_ts': None, 'places': 1, 'need': None}]))


class PauseTest(PlacesCase):
    """PM2 with the real program."""

    def assert_pauses(self, out):
        self.assertEqual(out.returncode, 75, out.stderr)
        self.assertIn('pausa de 30 s', out.stderr)

    def test_with_the_memory_there_it_starts_at_once(self):
        self.memory(35)
        self.first()
        out = self.second()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(self.status()['admission']['admitted'])

    def test_with_little_memory_or_no_rule_or_no_reading_the_pause_stays(self):
        self.memory(12)
        self.first()
        self.assert_pauses(self.second())
        self.assertEqual(self.status()['admission']['reason'], 'settle')
        self.memory(None)
        self.assert_pauses(self.second())
        self.memory(35)
        self.env['HEAVY_JOB_MIN_AVAIL_GIB'] = '0'
        self.assert_pauses(self.second())

    def test_what_a_job_declared_is_known_from_the_moment_it_takes_its_place(self):
        self.memory(38)
        self.first('--need-memory', '30')
        self.assert_pauses(self.second('--need-memory', '30'))
        os.unlink(os.path.join(self.dir, 'slot-0.json'))            # as before its command has started
        self.assert_pauses(self.second('--need-memory', '30'))
        self.assertEqual(self.second().returncode, 0)

    def test_a_job_counts_the_places_it_asked_for_and_once(self):
        """Two places asked for, one got: 16 GiB. Two asked for and got, no json yet: 16 as well, not 32."""
        handles = [open(HJ.lock_path(self.dir, i), 'w+') for i in range(2)]
        self.addCleanup(lambda: [handle.close() for handle in handles])
        HJ.claim_slots([handles[0].fileno()], [0], self.dir, 'id-1', asked=2)
        self.assertEqual([(h['places'], h['need']) for h in HJ.slot_holders(self.dir, [0])], [(2, None)])
        HJ.claim_slots([h.fileno() for h in handles], [0, 1], self.dir, 'id-2', asked=2, need=30.0)
        self.assertEqual([(h['places'], h['need']) for h in HJ.slot_holders(self.dir, [0, 1])], [(2, 30.0)])
        self.assertEqual(HJ.lock_job_id(self.dir, 1), 'id-2')
        HJ.claim_slots([h.fileno() for h in handles], [0, 1], self.dir, None, asked=2)
        self.assertIsNone(HJ.lock_job_id(self.dir, 0))

    def test_a_stamp_of_the_version_before_counts_one_place_for_each_slot(self):
        for i in range(2):
            with open(HJ.lock_path(self.dir, i), 'w') as handle:
                handle.write('7 10.000 id-old\n')
        self.assertEqual([(h['places'], h['need']) for h in HJ.slot_holders(self.dir, [0, 1])], [(1, None)] * 2)

    def test_a_job_that_does_not_fit_counts_what_it_asked_for_also_for_the_short_lane(self):
        """Two places asked for and one there is: it may take 16 GiB, not 8."""
        self.env['HEAVY_JOB_SLOTS'] = '1'
        self.memory(20)
        self.first('--weight', '2')
        self.assert_pauses(self.second('--short'))
        self.memory(25)
        self.assertEqual(self.second('--short').returncode, 0)

    def test_the_rest_group_has_the_same_rule(self):
        self.env.update(HEAVY_JOB_LIGHT_SLOTS='3', HEAVY_JOB_LIGHT_SETTLE='30')
        self.memory(20)
        self.spawn('run', '--kind', 'lint', '--label', 'first', '--', 'sleep', '30')
        deadline = time.monotonic() + 10
        while not os.path.exists(os.path.join(self.dir, HJ.LIGHT_DIR, 'slot-0.json')) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(self.second('--kind', 'lint', '--weight', '1').returncode, 0)
        self.memory(12)
        self.assert_pauses(self.second('--kind', 'lint'))

    def could_start(self, need=None, **kw):
        """What the queue policy answers about a waiter behind the running job of slot 0."""
        with mock.patch.dict(os.environ, self.env):
            spec = HJ.pool_spec(HJ.CPU_POOL)
            ticket = HJ.ticket_of({'need': need, 'cwd': self.dir}, time.time_ns(), 1, HJ.CPU_POOL)
            return HJ.admission_context(spec, spec['dir'], spec['n'], [0], [], HJ.memory_settings, **kw)(ticket)

    def test_what_a_waiter_declares_and_the_reserve_count_for_its_turn_and_for_status(self):
        self.memory(35)                 # 27 GiB once the first one has its 8, and 27.9 to start with the reserve
        self.first()
        self.assertTrue(self.could_start())
        self.assertFalse(self.could_start(30), 'whoever gives way to it asks whether it starts now')
        self.assertTrue(self.could_start(30, pausing=True), 'nobody passes it for a pause')
        self.spawn('run', '--need-memory', '30', '--label', 'waits', '--', 'true')
        deadline = time.monotonic() + 10
        while not self.status()['queue'] and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(self.status()['head']['reason'], 'settle')

    def test_a_lighter_job_does_not_pass_the_first_one_while_it_pauses(self):
        """One that started would begin the pause of the first one again."""
        self.memory(20)
        self.configure(pass_after_min=0.005)
        self.first()
        self.spawn('run', '--weight', '2', '--label', 'two places', '--', 'true')
        deadline = time.monotonic() + 10
        while not self.status()['queue'] and time.monotonic() < deadline:
            time.sleep(0.05)
        out = self.hj('run', '--max-wait', '3', '--', 'true')
        self.assertEqual(out.returncode, 75, out.stderr)


class ThreadsTest(unittest.TestCase):
    """PM3: two looks over made cgroups."""
    APP = 'user.slice/user-1000.slice/app.slice'

    def setUp(self):
        self.top = tempfile.mkdtemp(prefix='heavy-job-threads-')
        self.addCleanup(shutil.rmtree, self.top, True)
        open(os.path.join(self.top, 'cgroup.controllers'), 'w').close()

    def cgroup(self, path, seconds, procs=''):
        where = os.path.join(self.top, path)
        os.makedirs(where, exist_ok=True)
        for name, text in (('cpu.stat', f'usage_usec {int(seconds * 1e6)}\nuser_usec 0\n'), ('cgroup.procs', procs)):
            with open(os.path.join(where, name), 'w') as handle:
                handle.write(text)
        return where

    def figures(self, use, busy, seconds=10.0):
        """The figures after `seconds` in which each cgroup of `use` kept its threads busy, and the machine `busy`."""
        for path in use:
            self.cgroup(path, 100)
        self.cgroup('', 1000)
        before = threads.take(self.top, 50.0)
        for path, cores in use.items():
            self.cgroup(path, 100 + cores * seconds)
        self.cgroup('', 1000 + busy * seconds)
        return threads.compare(before, threads.take(self.top, 50.0 + seconds), 12)

    def rounded(self, found, *keys):
        return [None if found[key] is None else round(found[key], 3) for key in keys]

    def test_each_one_has_its_own(self):
        found = self.figures({f'{self.APP}/heavy-job-a.service': 1, f'{self.APP}/claude-session-one.scope': 4,
                              f'{self.APP}/claude-session-two.scope': 1, 'system.slice/docker-0a1b.scope': 2,
                              'system.slice/cron.service': 1}, 9)
        self.assertEqual(self.rounded(found, 'busy', 'jobs', 'sessions', 'containers', 'rest', 'total'), [9, 1, 5, 2, 1, 12])
        self.assertEqual([(os.path.basename(path), round(used, 3)) for path, used in found['by_session']],
                         [('claude-session-one.scope', 4), ('claude-session-two.scope', 1)])

    def test_one_inside_another_counts_once_and_two_side_by_side_both(self):
        found = self.figures({f'{self.APP}/heavy-job-a.service': 2, f'{self.APP}/heavy-job-b.scope': 1, 'system.slice/docker-0a.scope': 2,
                              'system.slice/docker-0a.scope/docker/0b': 1}, 6)
        self.assertEqual(self.rounded(found, 'jobs', 'containers', 'rest'), [3, 2, 1])

    def test_the_other_layout_of_the_containers(self):
        self.assertEqual(self.rounded(self.figures({'docker': 2, 'docker/0a1b': 2}, 3), 'containers', 'rest'), [2, 1])

    def test_what_there_is_none_of_is_unknown(self):
        found = self.figures({'system.slice/cron.service': 4}, 9)
        self.assertEqual(self.rounded(found, 'jobs', 'sessions', 'containers', 'rest'), [0, None, None, 9])

    def test_one_that_starts_one_that_ends_and_one_that_starts_again(self):
        ended = self.cgroup(f'{self.APP}/heavy-job-old.scope', 100)
        self.cgroup('system.slice/docker-0a.scope', 100)
        self.cgroup('', 1000)
        before = threads.take(self.top, 50.0)
        shutil.rmtree(ended)
        self.cgroup(f'{self.APP}/heavy-job-new.scope', 20)
        self.cgroup('system.slice/docker-0a.scope', 10)
        self.cgroup('', 1030)
        self.assertEqual(self.rounded(threads.compare(before, threads.take(self.top, 60.0), 12), 'busy', 'jobs', 'containers', 'rest'), [3, 2, 0, 1])

    def test_the_parts_are_never_more_than_what_is_busy(self):
        found = self.figures({f'{self.APP}/claude-session-one.scope': 5}, 4.9)       # the clocks are not read at the same instant
        self.assertEqual(self.rounded(found, 'busy', 'sessions', 'rest'), [5, 5, 0])

    def test_without_the_figure_of_the_machine_or_time_between_there_is_nothing_to_say(self):
        look = {'at': 50.0, 'busy': 10.0, 'used': {}}
        self.assertIsNone(threads.compare(look, look, 12))
        self.assertIsNone(threads.compare(look, dict(look, at=60.0, busy=None), 12))
        self.assertIsNone(threads.compare(look, dict(look, at=60.0, busy=9.0), 12))

    def test_the_machine_without_a_cgroup_of_its_own(self):
        """/proc/stat of this machine: idle and waiting for a disk are not busy, so a look a moment later cannot say more than its threads."""
        os.unlink(os.path.join(self.top, 'cgroup.controllers'))
        found = threads.compare(dict(threads.take(self.top, 50.0), busy=0.0), threads.take(self.top, 60.0), 12)
        self.assertGreater(found['busy'], 0)
        self.assertEqual(self.rounded(found, 'jobs', 'sessions', 'containers'), [None] * 3)


class StatusThreadsTest(PlacesCase):
    """PM3: what `status` says."""
    FIGURES = {'total': 12, 'busy': 9.0, 'jobs': 1.0, 'sessions': 5.0, 'containers': 2.0, 'rest': 1.0, 'seconds': 0.5,
               'by_project': [{'project': 'shop', 'threads': 4.0}, {'project': 'blog', 'threads': 1.0}]}

    def test_the_text(self):
        text = HJ.threads_used_text(self.FIGURES)
        for part in ('9.0 de 12', 'trabajos 1.0', 'sesiones 5.0 (shop 4.0, blog 1.0)', 'contenedores 2.0', 'resto 1.0'):
            self.assertIn(part, text)
        self.assertNotIn('contenedores', HJ.threads_used_text(dict(self.FIGURES, containers=None)))
        text = HJ.threads_used_text(dict(self.FIGURES, sessions=None, by_project=[]))
        self.assertNotIn('sesiones 5', text)
        self.assertIn('con las sesiones', text)
        self.assertIn('no se puede leer', HJ.threads_used_text(None))

    def test_two_sessions_of_one_repository_are_one_line(self):
        """Each session is named by the folder of its own process; the second one works in another folder of the same repository."""
        shop, blog = (os.path.join(self.dir, name) for name in ('shop', 'blog'))
        for path in (shop, blog):
            subprocess.run(['git', 'init', '-q', path], check=True)
        os.makedirs(os.path.join(shop, 'deep'))
        found = {'by_session': [('a', 2.0), ('b', 1.5), ('c', 1.0), ('d', 0.5)]}
        where = {'a': blog, 'b': shop, 'c': os.path.join(shop, 'deep'), 'd': None}
        with mock.patch.object(HJ, 'session_directory', side_effect=lambda cgroup, names: where[cgroup]):
            self.assertEqual(HJ.threads_by_project(found['by_session']),
                             [{'project': 'shop', 'threads': 2.5}, {'project': 'blog', 'threads': 2.0}, {'project': None, 'threads': 0.5}])

    def test_the_directory_of_a_session_is_the_one_of_its_own_process(self):
        cgroup = os.path.join(self.dir, 'scope')
        os.makedirs(cgroup)
        name = os.path.basename(os.readlink(f'/proc/{os.getpid()}/exe'))
        with open(os.path.join(cgroup, 'cgroup.procs'), 'w') as handle:
            handle.write(f'1\n{os.getpid()}\n')
        with open('/proc/self/cmdline', 'rb') as handle:
            argv0 = os.path.basename(handle.read().split(b'\0')[0].decode())
        self.assertEqual(HJ.session_directory(cgroup, {name, argv0}), os.getcwd())
        self.assertIsNone(HJ.session_directory(cgroup, {'another-program'}))

    def test_a_reading_that_is_not_text_or_not_a_number_is_no_reading(self):
        for name, data in (('bytes', b'some avg10=\xff\xfe avg60=1.00\n'), ('nan', b'some avg10=nan avg60=nan\n'), ('inf', b'some avg10=inf avg60=inf\n')):
            path = os.path.join(self.dir, name)
            os.makedirs(path)
            for leaf in ('cpu.pressure', 'cgroup.procs'):
                with open(os.path.join(path, leaf), 'wb') as handle:
                    handle.write(data)
            with self.subTest(name):
                self.assertIsNone(HJ.parse_pressure_file(os.path.join(path, 'cpu.pressure')))
                self.assertIsNone(HJ.session_directory(path, {'any'}))

    def test_only_the_command_looks(self):
        found = self.status()['threads']
        self.assertEqual(set(found), set(self.FIGURES))
        self.assertLessEqual(found['busy'], os.cpu_count() + 1)
        self.assertIn('Hilos ocupados', self.hj('status').stdout)
        with mock.patch.dict(os.environ, self.env), mock.patch.object(threads, 'take', side_effect=AssertionError('a waiter looked')):
            self.assertNotIn('threads', HJ.collect_status())


if __name__ == '__main__':
    unittest.main()
