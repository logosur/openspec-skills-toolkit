"""The machine-queue half of the supervision: the vitals in QUEUED and SLOTHELD, repository streaks, QUEUESTALL, the
slot-holder decision and ALLIDLE masking (global/scripts/lib/supervisor/machine_queue.py).

heavy-job's answer is a synthetic JSON, the project is a throwaway git repository, HOME and the supervisor home are
temporary and each run happens in its own interpreter."""
import json
import os
import subprocess
import sys
import textwrap

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_supervisor_waits import LIB, WaitsBase

NOW_TS = 1_800_000_000.0
PRELUDE = '''
import json, sys, time
sys.path.insert(0, %(lib)r)
from supervisor import machine_queue as mq, projects
project = projects.resolve(%(repo)r)
NOW = %(now)r
mq.proc_cwd = lambda pid: %(repo)r

def iso(ago):
    return time.strftime('%%Y-%%m-%%dT%%H:%%M:%%S', time.localtime(NOW - ago))
'''


class QueueBase(WaitsBase):
    def setUp(self):
        super().setUp()
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull, SUPERVISOR_USAGE='unknown')
        self.repo_dir = self.mkdir('proj')
        subprocess.run(['git', 'init', '-q', self.repo_dir], check=True, env=self.env)
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '--allow-empty', '-m', 'i'],
                       cwd=self.repo_dir, check=True, capture_output=True, env=self.env)

    def run_py(self, code, env=None):
        prog = PRELUDE % {'lib': LIB, 'repo': self.repo_dir, 'now': NOW_TS} + textwrap.dedent(code) + \
            '\nprint(json.dumps(result))\n'
        r = subprocess.run([sys.executable, '-c', prog], capture_output=True, text=True, timeout=60, cwd=self.tmp,
                           env=dict(self.env, **(env or {})))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)


class VitalsInLinesTest(QueueBase):
    def state(self, vitals):
        holder = {'pid': 8, 'slots': [0], 'shown_slots': [0], 'label': 'held', 'project': 'proj',
                  'cwd': self.repo_dir, 'started_ts': NOW_TS - 3 * 3600}
        if vitals is not None:
            holder['vitals'] = vitals
        return {'queue': [{'pid': 7, 'position': 1, 'label': 'mine', 'project': 'proj', 'queued': 'ISO'}],
                'jobs': [holder], 'light': {'queue': [], 'jobs': []}}

    def lines(self, vitals):
        return self.run_py('''
            state = %r
            state['queue'][0]['queued'] = iso(1800)
            result = mq.heavy_events(project, state, NOW)
            ''' % (self.state(vitals),))

    def test_slotheld_carries_the_tree_figures(self):
        lines = self.lines({'verdict': 'progressing', 'tree_cpu_pct': 200.0, 'tree_rss_kib': 3984588,
                            'output_age_s': 120})
        held = [l for l in lines if l.startswith('SLOTHELD')]
        self.assertEqual(len(held), 1, lines)
        for part in ('vitals=progressing', 'cpu=200%', 'rss=3.8GiB', 'output=2min'):
            self.assertIn(part, held[0])

    def test_queued_describes_the_holder_with_the_same_figures(self):
        lines = self.lines({'verdict': 'stalled', 'tree_cpu_pct': 0.0, 'tree_rss_kib': 1048576, 'output_age_s': None})
        queued = [l for l in lines if l.startswith('QUEUED')]
        self.assertEqual(len(queued), 1, lines)
        self.assertIn('vitals=stalled cpu=0% rss=1.0GiB', queued[0])
        self.assertNotIn('output=', queued[0])

    def alone(self, vitals, extra=''):
        state = self.state(vitals)
        state['queue'] = []
        return self.run_py('''
            state = %r
            %s
            result = mq.heavy_events(project, state, NOW)
            ''' % (state, extra))

    def test_a_stalled_holder_is_signalled_with_nobody_in_the_queue(self):
        lines = self.alone({'verdict': 'stalled', 'tree_cpu_pct': 0.0, 'tree_rss_kib': 1048576, 'output_age_s': 7200})
        held = [l for l in lines if l.startswith('SLOTHELD')]
        self.assertEqual(len(held), 1, lines)
        self.assertIn('vitals=stalled', held[0])
        self.assertIn('waiting=0', held[0])
        self.assertNotIn('decision=needed', held[0])

    def test_the_idle_line_does_not_hold_back_the_line_that_owes_a_decision(self):
        # second review: both lines used to share an announcement key, so the decision waited up to 120 min
        out = self.run_py('''
            state = %r
            queued = state['queue']
            state['queue'] = []
            first = mq.heavy_events(project, state, NOW)
            state['queue'] = queued
            state['queue'][0]['queued'] = iso(1800)
            result = [first, mq.heavy_events(project, state, NOW + 30)]
            ''' % (self.state({'verdict': 'stalled', 'tree_cpu_pct': 0.0, 'tree_rss_kib': 1, 'output_age_s': 7200}),))
        first, second = out
        idle = [l for l in first if l.startswith('SLOTHELD')]
        self.assertEqual(len(idle), 1, first)
        self.assertIn('waiting=0', idle[0])
        self.assertIn('no se registra decisión', idle[0])
        held = [l for l in second if l.startswith('SLOTHELD')]
        self.assertEqual(len(held), 1, second)
        self.assertIn('decision=needed', held[0])
        self.assertNotIn('waiting=0', held[0])

    def test_a_progressing_holder_with_nobody_queued_stays_quiet(self):
        lines = self.alone({'verdict': 'progressing', 'tree_cpu_pct': 90.0, 'tree_rss_kib': 1, 'output_age_s': 3})
        self.assertEqual(lines, [])

    def test_an_unqueued_stalled_holder_owes_no_decision(self):
        state = self.state({'verdict': 'stalled', 'tree_cpu_pct': 0.0, 'tree_rss_kib': 1, 'output_age_s': None})
        state['queue'] = []
        out = self.run_py('''
            from supervisor import fairness
            state = %r
            mq.heavy_events(project, state, NOW)
            result = fairness.read_cache(project['key'], NOW)
            ''' % (state,))
        self.assertEqual(out['slots'], [])

    def test_without_vitals_nothing_is_claimed(self):
        lines = self.lines(None)
        self.assertTrue(all('vitals=unknown' in l for l in lines), lines)
        self.assertFalse(any('progressing' in l or 'stalled' in l for l in lines))

    def test_a_missing_process_stays_a_separate_fact(self):
        out = self.run_py('''
            state = %r
            state['queue'][0]['queued'] = iso(1800)
            mq.census.pid_alive = lambda pid: False
            result = mq.heavy_events(project, state, NOW)
            ''' % (self.state({'verdict': 'progressing', 'tree_cpu_pct': 50.0, 'tree_rss_kib': 1, 'output_age_s': None}),))
        queued = [l for l in out if l.startswith('QUEUED')]
        self.assertIn('vitals=progressing cpu=50% rss=0.0GiB (SU PROCESO NO EXISTE)', queued[0])
