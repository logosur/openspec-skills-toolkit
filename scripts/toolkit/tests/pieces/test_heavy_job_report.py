"""Tests for `heavy-job report` (change heavy-job-queue-fairness, design D6): what the queue did, read from a fixture
ledger, fake detached directories and a fake journal; the anonymised trace and the simulation of the window.

Every test runs the real script in a subprocess with its own temporary state, ledger, detached directory and journal
file, so the machine's history is never read.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.paths import REPO_ROOT  # noqa: E402

SCRIPT = str(REPO_ROOT / 'global/scripts/heavy-job')
MIN = 60.0
HOUR = 3600.0


def jid(n):
    return f'20261212-0{n % 10}0000-{1000 + n}-ab{n:02d}'


class ReportCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='heavy-job-report-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ledger = os.path.join(self.tmp, 'history', 'history.jsonl')
        self.detached = os.path.join(self.tmp, 'detached')
        self.journal = os.path.join(self.tmp, 'journal.txt')
        os.makedirs(os.path.dirname(self.ledger))
        os.makedirs(os.path.join(self.tmp, 'config'))
        with open(self.journal, 'w') as handle:
            handle.write('')
        self.env = dict(os.environ, HOME=self.tmp, CLAUDE_TOOLKIT_CONFIG_DIR=os.path.join(self.tmp, 'config'),
                        HEAVY_JOB_DIR=os.path.join(self.tmp, 'state'), HEAVY_JOB_HISTORY=self.ledger,
                        HEAVY_JOB_DETACHED_DIR=self.detached, HEAVY_JOB_JOURNAL_FILE=self.journal,
                        HEAVY_JOB_SLOTS='2')
        self.base = time.time() - 24 * HOUR
        self.events = []

    def at(self, offset):
        return self.base + offset

    def add(self, event, job, offset, **fields):
        self.events.append(dict(fields, event=event, job=job, t=self.at(offset)))

    def job(self, n, queued, wait, run, pool='cpu', kind='test', weight=1, project='alpha', label=None, mode='run',
            short=False, **extra):
        job = jid(n)
        self.add('queued', job, queued, pool=pool, kind=kind, weight=weight, project=project, label=label or f'j{n}',
                 mode=mode, short=short, key=f'key-{n}', arrival=self.at(queued), **extra)
        if wait is None:
            return job
        self.add('admitted', job, queued + wait, slots=[0])
        if run is not None:
            self.add('ended', job, queued + wait + run, code=0, signal=None)
        return job

    def write(self):
        with open(self.ledger, 'w') as handle:
            for event in sorted(self.events, key=lambda e: e['t']):
                handle.write(json.dumps(event) + '\n')

    def report(self, *args):
        self.write()
        out = subprocess.run([sys.executable, SCRIPT, 'report', *args], capture_output=True, text=True,
                             env=self.env, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out

    def report_json(self, *args):
        return json.loads(self.report('--json', *args).stdout)


class ReportTest(ReportCase):

    def test_percentiles_per_group(self):
        for n, wait in enumerate((1 * MIN, 2 * MIN, 3 * MIN)):
            self.job(n, n * HOUR, wait, 10 * MIN)
        self.job(9, 5 * HOUR, 30 * MIN, 5 * MIN, kind='build', project='beta')
        data = self.report_json()
        cpu = data['groups']['pool']['cpu']
        self.assertEqual(cpu['jobs'], 4)
        self.assertEqual(cpu['done'], 4)
        self.assertAlmostEqual(cpu['wait_min']['p50'], 2.5, places=2)
        test = data['groups']['kind']['test']
        self.assertAlmostEqual(test['wait_min']['p50'], 2.0, places=2)
        self.assertAlmostEqual(test['run_min']['p50'], 10.0, places=2)
        self.assertEqual(data['groups']['project']['beta']['jobs'], 1)

    def test_slot_share_of_a_monopolist(self):
        self.job(1, 0, 0, 3 * HOUR, kind='ml', weight=2, label='monopolist')
        self.job(2, 4 * HOUR, 0, 1 * HOUR, label='small')
        data = self.report_json()
        top = data['top']['cpu']
        self.assertEqual(top[0]['label'], 'monopolist')
        self.assertAlmostEqual(top[0]['share_pct'], 85.7, places=1)
        self.assertAlmostEqual(data['groups']['pool']['cpu']['slot_hours'], 7.0, places=3)

    def test_slot_hours_split_at_a_demotion(self):
        job = self.job(1, 0, 0, None, weight=2)
        self.add('demoted', job, 1 * HOUR, **{'from': 2, 'to': 1})
        self.add('ended', job, 2 * HOUR, code=0, signal=None)
        data = self.report_json()
        self.assertAlmostEqual(data['groups']['pool']['cpu']['slot_hours'], 3.0, places=3)
        self.assertEqual(data['demotions'], 1)

    def test_cancelled_and_lost_queue_time_by_reason(self):
        a = self.job(1, 0, None, None)
        self.add('cancelled', a, 30 * MIN, reason='signal')
        b = self.job(2, 0, None, None)
        self.add('cancelled', b, 1 * HOUR, reason='max-wait')
        c = self.job(3, 0, None, None)
        self.add('cancelled', c, 2 * HOUR, reason='max-wait')
        data = self.report_json()
        self.assertEqual(data['cancelled'], {'signal': {'count': 1, 'queue_hours': 0.5},
                                             'max-wait': {'count': 2, 'queue_hours': 3.0}})

    def test_kept_and_lost_turns_and_overstays_are_counted(self):
        a = self.job(1, 0, 1 * MIN, 1 * MIN)
        self.add('kept-turn', a, 0, key='key-1', gap_s=10 * MIN, restores=1)
        b = self.job(2, 1 * HOUR, 1 * MIN, 1 * MIN)
        self.add('turn-lost', b, 1 * HOUR, key='key-2', gap_s=70 * MIN, why='window')
        c = self.job(3, 2 * HOUR, 0, None, pool='short', short=True)
        self.add('overstay', c, 2 * HOUR + 300, key='key-3', limit_s=300)
        self.add('ended', c, 2 * HOUR + 301, code=80, signal=None)
        data = self.report_json()
        self.assertEqual(data['turns']['kept'], 1)
        self.assertEqual(data['turns']['lost'], 1)
        self.assertAlmostEqual(data['turns']['kept_median_gap_min'], 10.0, places=2)
        self.assertAlmostEqual(data['turns']['lost_median_gap_min'], 70.0, places=2)
        self.assertEqual(data['overstays'], 1)

    def test_oom_from_the_journal_file(self):
        killed = self.job(1, 0, 0, None)
        self.job(2, 0, 0, 10 * MIN)
        with open(self.journal, 'w') as handle:
            handle.write(f'{self.at(30 * MIN):.6f} host systemd[1]: heavy-job-run-{killed}.scope: systemd-oomd killed '
                         '4 process(es) in this unit.\n')
        data = self.report_json()
        self.assertEqual(data['oom'], 1)
        self.assertEqual(data['died'], 0)

    def test_journal_unreadable_is_unknown(self):
        self.job(1, 0, 0, None)
        os.unlink(self.journal)
        data = self.report_json()
        self.assertEqual(data['oom'], 'unknown')
        self.assertEqual(data['died'], 1)
        self.assertIn('desconocido', self.report().stdout)

    def test_mode_detached_counts_only_detached_jobs(self):
        self.job(1, 0, 1 * MIN, 1 * MIN, mode='detached')
        self.job(2, 0, 1 * MIN, 1 * MIN, mode='run')
        self.job(3, 0, 1 * MIN, 1 * MIN, mode='hold')
        self.assertEqual(self.report_json('--mode', 'detached')['jobs'], 1)
        self.assertEqual(self.report_json('--mode', 'attached')['jobs'], 2)
        self.assertEqual(self.report_json()['jobs'], 3)

    def test_before_the_ledger_detached_directories_count(self):
        job = '20261211-080000-a1b2c3'
        base = os.path.join(self.detached, job)
        os.makedirs(base)
        requested = self.at(0)

        def iso(epoch):
            return time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(epoch)) + time.strftime('%z', time.localtime(epoch))
        with open(os.path.join(base, 'job.json'), 'w') as handle:
            json.dump({'id': job, 'kind': 'test', 'label': 'old', 'weight': None, 'project': 'alpha',
                       'requested': iso(requested), 'requested_ts': requested}, handle)
        with open(os.path.join(base, 'runner.json'), 'w') as handle:
            json.dump({'pid': 1, 'admitted': iso(requested + 20 * MIN)}, handle)
        with open(os.path.join(base, 'exit.json'), 'w') as handle:
            json.dump({'code': 0, 'ended': iso(requested + 30 * MIN)}, handle)
        data = self.report_json('--mode', 'detached')
        self.assertEqual(data['jobs'], 1)
        self.assertAlmostEqual(data['groups']['pool']['cpu']['wait_min']['p50'], 20.0, places=1)

    def test_report_is_read_only(self):
        self.job(1, 0, 1 * MIN, 1 * MIN)
        self.write()

        def snapshot():
            found = {}
            for root, dirs, files in os.walk(self.tmp):
                for name in dirs:
                    found[os.path.join(root, name)] = 'dir'
                for name in files:
                    path = os.path.join(root, name)
                    with open(path, 'rb') as handle:
                        found[path] = hashlib.sha256(handle.read()).hexdigest()
            return found
        before = snapshot()
        for args in ((), ('--json',), ('--trace',), ('--simulate',), ('--mode', 'detached', '--simulate', '--json')):
            out = subprocess.run([sys.executable, SCRIPT, 'report', *args], capture_output=True, text=True,
                                 env=self.env, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(snapshot(), before)

    def test_baseline_ratio_and_target_line(self):
        for n, wait in enumerate((5 * MIN, 10 * MIN, 15 * MIN)):
            self.job(n, n * HOUR, wait, 5 * MIN)
        self.job(8, 5 * HOUR, 5 * HOUR, 1 * HOUR, kind='ml', weight=2)     # ML waits never count
        self.job(9, 6 * HOUR, 2 * HOUR, 1 * MIN, pool='light', kind='lint')  # nor the light pool
        data = self.report_json('--baseline-wait-min', '27.2')
        acc = data['acceptance']
        self.assertEqual(acc['non_ml_jobs'], 3)
        self.assertAlmostEqual(acc['non_ml_median_wait_min'], 10.0, places=2)
        self.assertAlmostEqual(acc['ratio'], round(10 / 27.2, 3), places=3)
        self.assertTrue(acc['target_met'])
        self.assertIn('cumple el objetivo', self.report('--baseline-wait-min', '27.2').stdout)
        self.assertIn('NO cumple', self.report('--baseline-wait-min', '15').stdout)

    def test_json_output_parses_and_has_the_groups(self):
        self.job(1, 0, 1 * MIN, 1 * MIN)
        data = self.report_json('--hours', '48')
        for key in ('window', 'mode', 'jobs', 'groups', 'top', 'cancelled', 'turns', 'overstays', 'demotions', 'oom',
                    'acceptance'):
            self.assertIn(key, data)
        self.assertEqual(sorted(data['groups']), ['kind', 'pool', 'project'])
        self.assertEqual(data['window']['hours'], 48)


class WaitsReportTest(ReportCase):
    """R5.1: `report` sums the waits by block reason and counts the I/O escapes and the disk timeouts."""

    def admit(self, n, waits, **extra):
        job = jid(n)
        self.add('queued', job, 0, pool='cpu', kind='test', weight=1, project='alpha', label=f'j{n}', mode='run',
                 short=False, key=f'key-{n}', arrival=self.at(0))
        self.add('admitted', job, 1 * HOUR, slots=[0], waits=waits, **extra)
        self.add('ended', job, 2 * HOUR, code=0, signal=None)

    def test_report_sums_by_reason(self):
        self.admit(1, {'io-pressure': 600.0})
        self.admit(2, {'io-pressure': 1200.0, 'queue': 30.0}, io_escape=True)
        data = self.report_json()
        self.assertEqual(data['waits']['io-pressure'], {'jobs': 2, 'hours': 0.5, 'median_min': 15.0})
        self.assertEqual(data['waits']['queue'], {'jobs': 1, 'hours': 0.008, 'median_min': 0.5})
        self.assertEqual(data['io_escapes'], 1)
        self.assertEqual(data['disk_timeouts'], 0)

    def test_a_cancelled_job_counts_its_waits_and_a_disk_timeout_is_counted(self):
        job = self.job(3, 0, None, None)
        self.add('cancelled', job, 40 * MIN, reason='disk-timeout', waits={'disk': 2400.0})
        data = self.report_json()
        self.assertEqual(data['waits']['disk'], {'jobs': 1, 'hours': 0.667, 'median_min': 40.0})
        self.assertEqual(data['disk_timeouts'], 1)
        self.assertEqual(data['cancelled']['disk-timeout']['count'], 1)

    def test_a_ledger_without_waits_reports_none(self):
        self.job(4, 0, 5 * MIN, 10 * MIN)
        data = self.report_json()
        self.assertEqual((data['waits'], data['io_escapes'], data['disk_timeouts']), ({}, 0, 0))

    def test_the_text_says_the_waits_per_reason(self):
        self.admit(1, {'io-pressure': 600.0})
        self.admit(2, {'io-pressure': 1200.0}, io_escape=True)
        text = self.report().stdout
        self.assertRegex(text, r'io-pressure: 2 trabajos, 0\.5 h, mediana 15 min')
        self.assertIn('1 salida de emergencia', text)


class TraceTest(ReportCase):

    def test_trace_has_no_path_argv_or_project_name(self):
        self.job(1, 0, 1 * MIN, 2 * MIN, project='secret-project', label='secret-label /srv/example/repo')
        self.job(2, 1 * HOUR, 1 * MIN, 2 * MIN, project='other-secret')
        out = self.report('--trace').stdout
        self.assertNotIn('secret', out)
        self.assertNotIn('/', out)
        self.assertNotIn('key-', out)
        lines = [json.loads(line) for line in out.splitlines()]
        self.assertEqual([line['project'] for line in lines], ['p1', 'p2'])
        self.assertEqual(sorted(lines[0]), ['arrival', 'kind', 'need', 'outcome', 'pool', 'project', 'run', 'short',
                                            'weight'])
        self.assertAlmostEqual(lines[1]['arrival'] - lines[0]['arrival'], HOUR, places=1)

    def test_simulate_prints_old_and_new_medians_and_its_limits(self):
        self.job(0, 0, 0, 3 * HOUR, kind='ml', weight=2, project='alpha')
        for n in range(1, 9):
            self.job(n, n * 5 * MIN, 3 * HOUR - n * 5 * MIN, 2 * MIN, project=f'p{n % 3}')
        text = self.report('--simulate').stdout
        self.assertIn('Simulación de esta ventana', text)
        self.assertIn('política antigua', text)
        self.assertIn('no se simulan la memoria ni la presión', text)
        self.assertIn('cuenta como corto', text)
        sim = self.report_json('--simulate')['simulation']
        self.assertEqual(sim['records'], 9)
        self.assertGreater(sim['old_median_min'], sim['new_median_min'])
        self.assertIsNotNone(sim['ratio'])


if __name__ == '__main__':
    unittest.main()
