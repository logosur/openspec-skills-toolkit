"""Tests for the vitals of `heavy-job status` (queue fairness: a job's liveness comes from its whole process tree).

Everything is synthetic: the process tree is a fake /proc (HEAVY_JOB_PROC_ROOT), the detached store and the state dir
are temporary, HOME and the config folder are temporary, and time is passed in. The real machine is never read.
"""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces._tied import tied_popen

SCRIPT = str(REPO_ROOT / 'global/scripts/heavy-job')
SANDBOX = tempfile.mkdtemp(prefix='heavy-job-vitals-home-')
SANDBOX_ENV = {'HOME': SANDBOX, 'CLAUDE_TOOLKIT_CONFIG_DIR': os.path.join(SANDBOX, 'config'),
               'PROJECT_PAUSE_BIN': os.path.join(SANDBOX, 'none'), 'CLOUD_TESTS_BIN': os.path.join(SANDBOX, 'none')}
CLK = os.sysconf('SC_CLK_TCK') or 100
JOB = '20990101-000000-abcdef'


def load_module():
    loader = importlib.machinery.SourceFileLoader('heavy_job_vitals', SCRIPT)
    spec = importlib.util.spec_from_loader('heavy_job_vitals', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


with mock.patch.dict(os.environ, SANDBOX_ENV):
    HJ = load_module()


def setUpModule():
    patcher = mock.patch.dict(os.environ, SANDBOX_ENV)
    patcher.start()
    unittest.addModuleCleanup(shutil.rmtree, SANDBOX, True)
    unittest.addModuleCleanup(patcher.stop)


class VitalsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='hjvit-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.proc = os.path.join(self.tmp, 'proc')
        self.state = os.path.join(self.tmp, 'state')
        self.detached = os.path.join(self.tmp, 'detached')
        for path in (self.proc, self.state, self.detached):
            os.makedirs(path)
        patcher = mock.patch.dict(os.environ, {'HEAVY_JOB_PROC_ROOT': self.proc, 'HEAVY_JOB_DIR': self.state,
                                               'HEAVY_JOB_DETACHED_DIR': self.detached, 'HEAVY_JOB_SCAN': '0'})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.now = time.time()

    def process(self, pid, ppid, ticks=0, rss_kib=0, state='S'):
        base = os.path.join(self.proc, str(pid))
        os.makedirs(base, exist_ok=True)
        with open(os.path.join(base, 'stat'), 'w') as handle:
            handle.write(f'{pid} (job) {state} {ppid} ' + ' '.join(['0'] * 9) + f' {ticks} 0 0 0 0\n')
        with open(os.path.join(base, 'status'), 'w') as handle:
            handle.write(f'Name:\tjob\nVmRSS:\t{rss_kib} kB\n')

    def store_sample(self, pid, started, ago, ticks, **more):
        with open(os.path.join(self.state, HJ.VITALS_FILE), 'w') as handle:
            json.dump({f'{pid}:{started}': {'ts': self.now - ago, 'ticks': ticks, **more}}, handle)

    def written(self, pid, kib):
        with open(os.path.join(self.proc, str(pid), 'io'), 'w') as handle:
            handle.write(f'rchar: 1\nwchar: 999999999\nread_bytes: 5\nwrite_bytes: {kib * 1024}\ncancelled_write_bytes: 0\n')

    def stored(self, pid, started):
        with open(os.path.join(self.state, HJ.VITALS_FILE)) as handle:
            return json.load(handle)[f'{pid}:{started}']

    def log(self, age_s):
        os.makedirs(os.path.join(self.detached, JOB), exist_ok=True)
        path = os.path.join(self.detached, JOB, 'log')
        with open(path, 'w') as handle:
            handle.write('output\n')
        os.utime(path, (self.now - age_s, self.now - age_s))

    def holder(self, pid=100, running_s=3600, detached=False):
        info = {'pid': pid, 'started_ts': self.now - running_s}
        if detached:
            info['detached'] = JOB
        return info

    def read(self, info, sleep=None):
        HJ.job_vitals([info], self.now, sleep=sleep or (lambda s: None))
        return info['vitals']


class TreeVitalsTest(VitalsCase):
    def test_idle_parent_busy_child(self):
        info = self.holder()
        self.process(100, 1, ticks=0)                                # the wrapper: idle
        self.process(101, 100, ticks=2000, rss_kib=3984588)          # its only child: busy
        self.store_sample(100, info['started_ts'], 10, 0)
        vitals = self.read(info)
        self.assertAlmostEqual(vitals['tree_cpu_pct'], 2000 / CLK * 10, delta=1)   # ticks over a 10 s window
        self.assertEqual(vitals['verdict'], 'progressing')
        self.assertEqual(vitals['tree_rss_kib'], 3984588)

    def test_descendants_of_other_jobs_are_not_counted(self):
        info = self.holder()
        self.process(100, 1, ticks=0, rss_kib=10)
        self.process(101, 100, ticks=0, rss_kib=20)
        self.process(102, 101, ticks=0, rss_kib=30)
        self.process(200, 1, ticks=99999, rss_kib=999)               # a stranger
        self.assertEqual(self.read(info)['tree_rss_kib'], 60)

    def test_nothing_moves(self):
        info = self.holder(running_s=1800, detached=True)
        self.process(100, 1, ticks=500)
        self.process(101, 100, ticks=1500)
        self.log(1200)
        self.store_sample(100, info['started_ts'], 60, 2000)         # same ticks a minute ago: no CPU used
        vitals = self.read(info)
        self.assertEqual(vitals['tree_cpu_pct'], 0.0)
        self.assertAlmostEqual(vitals['output_age_s'], 1200, delta=2)
        self.assertEqual(vitals['verdict'], 'stalled')

    def test_nothing_moves_read_on_the_spot(self):
        info = self.holder(running_s=1800, detached=True)
        self.process(100, 1, ticks=500)
        self.log(1200)
        slept = []
        vitals = self.read(info, sleep=slept.append)
        self.assertEqual(slept, [1.0])
        self.assertEqual(vitals['verdict'], 'stalled')

    def test_a_recent_output_is_progress_without_cpu(self):
        info = self.holder(running_s=1800, detached=True)
        self.process(100, 1, ticks=500)
        self.log(30)
        self.store_sample(100, info['started_ts'], 60, 500)
        self.assertEqual(self.read(info)['verdict'], 'progressing')

    def test_an_attached_job_needs_a_real_window_to_be_called_stalled(self):
        info = self.holder(running_s=1800)
        self.process(100, 1, ticks=500)
        self.assertIsNone(self.read(info, sleep=lambda s: None)['output_age_s'])
        self.assertEqual(info['vitals']['verdict'], 'unknown')        # one second of silence proves nothing
        info2 = self.holder(running_s=1800)
        self.store_sample(100, info2['started_ts'], 120, 500)
        self.assertEqual(self.read(info2)['verdict'], 'stalled')

    def test_a_job_that_has_just_started_is_not_stalled(self):
        self.process(100, 1, ticks=0)
        self.assertEqual(self.read(self.holder(running_s=30))['verdict'], 'unknown')

    def test_a_job_that_works_in_a_container_is_not_stalled(self):
        for argv, verdict in ((['docker', 'exec', 'web', 'make', 'test'], 'unknown'), (['make', 'test'], 'stalled')):
            info = self.holder(running_s=1800, detached=True)
            self.process(100, 1, ticks=500)
            self.process(101, 100, ticks=1500)                       # idle: what works hangs from the container's own daemon
            with open(os.path.join(self.proc, '101', 'cmdline'), 'w') as handle:
                handle.write('\0'.join(argv) + '\0')
            self.log(1200)
            self.store_sample(100, info['started_ts'], 120, 2000)
            vitals = self.read(info)
            self.assertEqual((vitals['verdict'], vitals.get('container')), (verdict, verdict == 'unknown'))
            self.assertEqual('en un contenedor' in HJ.vitals_text(vitals), vitals['container'])
        self.log(30)                                                 # its output says more than the tree
        self.assertEqual(self.read(info)['verdict'], 'progressing')

    def quiet_job(self, **sample):
        """A job without CPU and without output for twenty minutes, looked at two minutes ago."""
        info = self.holder(running_s=1800, detached=True)
        self.process(100, 1, ticks=500)
        self.process(101, 100, ticks=1500)
        self.log(1200)
        self.store_sample(100, info['started_ts'], 120, 2000, **sample)
        return info

    def test_a_job_that_writes_to_disk_is_not_stalled(self):
        for kib, verdict in ((9000, 'progressing'), (4010, 'unknown'), (4000, 'stalled')):
            info = self.quiet_job(written=4000)
            self.written(100, 0)
            self.written(101, kib)
            vitals = self.read(info)
            self.assertEqual((vitals['verdict'], vitals['written_kib']), (verdict, kib - 4000))
            self.assertEqual('escrito en disco' in HJ.vitals_text(vitals), kib != 4000)
        with open(os.path.join(self.state, HJ.VITALS_FILE)) as handle:
            self.assertEqual([sample['written'] for sample in json.load(handle).values()], [4000])

    def test_writes_that_cannot_be_told_are_not_called_stalled(self):
        info = self.quiet_job()                                       # a sample of the version before: no figure to compare
        self.written(101, 9000)
        self.assertEqual(self.read(info)['verdict'], 'unknown')
        info = self.quiet_job(written=4000)                            # a child that took its figure with it
        self.written(101, 100)
        vitals = self.read(info)
        self.assertEqual((vitals['verdict'], vitals['written_kib']), ('unknown', 0))
        info = self.quiet_job(written=4000)
        with mock.patch.object(HJ, 'tree_written', return_value=False):
            vitals = self.read(info)
        self.assertEqual((vitals['verdict'], vitals['written_kib']), ('unknown', None))
        os.remove(os.path.join(self.state, HJ.VITALS_FILE))             # one second is too short for who saves now and then
        self.written(101, 9000)
        self.assertEqual(self.read(info)['verdict'], 'unknown')

    def test_a_hung_job_that_wrote_once_is_stalled_however_far_apart_the_looks(self):
        """What it wrote is a running total: the last figure is good for the next look, also when its processor sample is old."""
        path = os.path.join(self.state, HJ.VITALS_FILE)
        for kib, verdict in ((9000, 'stalled'), (20000, 'unknown')):      # it wrote, but nobody knows when
            info = self.quiet_job(written=9000)
            self.written(101, kib)
            with open(path) as handle:
                stored = json.load(handle)
            for sample in stored.values():
                sample['ts'] -= 11 * 60
            with open(path, 'w') as handle:
                json.dump(stored, handle)
            self.assertEqual(self.read(info)['verdict'], verdict)

    def test_the_disk_of_this_process_is_read(self):
        path = os.path.join(self.tmp, 'file')
        before = HJ.tree_written('/proc', [os.getpid()])
        if before is None:
            self.skipTest('this kernel does not count what a process writes')
        with open(path, 'wb') as handle:
            handle.write(os.urandom(3 << 20))
            handle.flush()
            os.fsync(handle.fileno())
        after = HJ.tree_written('/proc', [os.getpid()])
        if os.stat(path).st_blocks and after == before:
            self.skipTest('the temporary folder is not on a disk')
        self.assertGreaterEqual(after - before, 3072)

    def test_unreadable_tree(self):
        info = self.holder(pid=4242)
        vitals = self.read(info)
        self.assertEqual(vitals['verdict'], 'unknown')
        self.assertIsNone(vitals['tree_cpu_pct'])
        self.assertIsNone(vitals['tree_rss_kib'])

    def test_a_zombie_wrapper_is_unreadable(self):
        info = self.holder()
        self.process(100, 1, state='Z')
        self.assertEqual(self.read(info)['verdict'], 'unknown')

    def test_a_stale_baseline_is_not_used(self):
        info = self.holder()
        self.process(100, 1, ticks=100000)
        self.store_sample(100, info['started_ts'], 3600, 0)          # an hour old: would read as a huge CPU figure
        slept = []
        vitals = self.read(info, sleep=slept.append)
        self.assertEqual(slept, [1.0])
        self.assertEqual(vitals['tree_cpu_pct'], 0.0)

    def test_the_baseline_moves_forward_only_after_a_real_window(self):
        info = self.holder()
        self.process(100, 1, ticks=100)
        self.store_sample(100, info['started_ts'], 5, 0)
        self.read(info)
        self.assertEqual(self.stored(100, info['started_ts'])['ticks'], 0)                           # five seconds: the old baseline stays
        self.store_sample(100, info['started_ts'], 90, 0)
        self.read(info)
        self.assertEqual(self.stored(100, info['started_ts'])['ticks'], 100)


class StatusTest(VitalsCase):
    def test_text_line(self):
        line = HJ.vitals_text({'verdict': 'progressing', 'tree_cpu_pct': 200.0, 'tree_rss_kib': 3984588,
                               'output_age_s': 125})
        self.assertEqual(line, 'vitales: progressing — CPU del árbol 200 %, RSS 3.8 GiB, salida hace 2 min')
        self.assertEqual(HJ.vitals_text({'verdict': 'unknown', 'tree_cpu_pct': None, 'tree_rss_kib': None,
                                         'output_age_s': None}), 'vitales: unknown')

    def test_status_of_a_real_held_slot_carries_the_vitals(self):
        env = dict(os.environ, HEAVY_JOB_SLOTS='1', HEAVY_JOB_LIGHT_SLOTS='0', HEAVY_JOB_POLL='0.2',
                   HEAVY_JOB_MIN_AVAIL_GIB='0', HEAVY_JOB_SETTLE='0')
        proc = tied_popen([sys.executable, SCRIPT, 'hold', '--label', 'emu', '--', 'sleep', '30'], env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        def stop():
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            proc.stdout.close()
            proc.stderr.close()
        self.addCleanup(stop)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not os.path.exists(os.path.join(self.state, 'slot-0.json')):
            time.sleep(0.05)
        self.process(proc.pid, 1, ticks=0, rss_kib=2048)
        self.process(proc.pid + 100000, proc.pid, ticks=5000, rss_kib=2048)
        out = subprocess.run([sys.executable, SCRIPT, 'status', '--json'], env=env, capture_output=True, text=True,
                             timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        holder = json.loads(out.stdout)['slots'][0]['holder']
        self.assertEqual(holder['pid'], proc.pid)
        self.assertEqual(holder['vitals']['tree_rss_kib'], 4096)
        self.assertIn(holder['vitals']['verdict'], ('progressing', 'unknown'))
        text = subprocess.run([sys.executable, SCRIPT, 'status'], env=env, capture_output=True, text=True,
                              timeout=30).stdout
        self.assertIn('vitales: ', text)


if __name__ == '__main__':
    unittest.main()
