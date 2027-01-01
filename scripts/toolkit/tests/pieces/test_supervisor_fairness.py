"""Machine-queue fairness in the supervision: repository streaks, QUEUESTALL and `queue-exit`, the slot holder's
`slot-decision`, the Stop gates that ask for both, and ALLIDLE masking.

Everything is synthetic: heavy-job's answer is a JSON file a fake `heavy-job` prints, the projects are throwaway git
repositories, HOME and the supervisor home are temporary, and each run is its own interpreter."""
import json
import os
import subprocess
import sys
import time

from scripts.toolkit.tests.pieces.background_world import WORDS, simulate
from scripts.toolkit.tests.pieces.test_background_replays import answering
from scripts.toolkit.tests.pieces.test_supervisor_queue import NOW_TS, QueueBase
from scripts.toolkit.tests.pieces.test_supervisor_stalls import StallBase
from scripts.toolkit.tests.pieces.test_supervisor_waits_gates import GateBase
from scripts.toolkit.tests.pieces.test_supervisor_waits_signal import SignalBase


def holder(label='held', pid=8, started_ago=3 * 3600, cwd='', verdict='progressing', weight=1, **extra):
    job = {'pid': pid, 'slots': [pid % 2], 'shown_slots': [pid % 2], 'label': label, 'project': 'demo', 'cwd': cwd,
           'started_ts': NOW_TS - started_ago, 'weight': weight,
           'vitals': {'verdict': verdict, 'tree_cpu_pct': 100.0, 'tree_rss_kib': 1048576, 'output_age_s': 30}}
    job.update(extra)
    return job


class StreakTest(QueueBase):
    """6.1: the time a repository holds every slot of a pool, counted per repository from the git common dir."""

    def setUp(self):
        super().setUp()
        self.other_tree = os.path.join(self.tmp, 'tree-b')
        subprocess.run(['git', '-C', self.repo_dir, 'worktree', 'add', '-q', self.other_tree, '-b', 'second'],
                       check=True, env=self.env, capture_output=True)
        self.elsewhere = self.mkdir('elsewhere')

    def pool(self, *entries):
        return {'slot_count': 2, 'jobs': [holder(pid=10 + i, cwd=cwd, started_ago=NOW_TS - start)
                                          for i, (cwd, start) in enumerate(entries)]}

    def test_two_worktrees_one_repository(self):
        out = self.run_py('''
            from supervisor import fairness
            tree_a, tree_b = %r, %r
            first = NOW - (12 * 3600 + 25 * 60)             # the first job takes both slots
            switch = first + 10 * 3600 + 18 * 60 + 48       # a job of the other worktree takes them
            def pool(cwd, start):
                return {'slot_count': 2, 'jobs': [{'cwd': cwd, 'started_ts': start, 'weight': 1}, {'cwd': cwd, 'started_ts': start}]}
            cache, t = {}, first + 60
            while t <= NOW:
                cwd, start = (tree_a, first) if t < switch else (tree_b, switch)
                repo, streak = fairness.pool_streak('cpu', pool(cwd, start), cache, t)
                polled, t = t, t + 150
            result = {'streak': streak, 'same': fairness.repo_of(tree_a, {}) == fairness.repo_of(tree_b, {}),
                      'expected': polled - first, 'repo': repo == fairness.repo_of(tree_a, {})}
            ''' % (self.repo_dir, self.other_tree))
        self.assertTrue(out['same'])
        self.assertTrue(out['repo'])
        self.assertEqual(out['streak'], out['expected'])
        self.assertGreater(out['expected'], 12 * 3600 + 22 * 60)     # the last poll lies within 150 s of 14:00

    def test_a_gap_breaks_it(self):
        out = self.run_py('''
            from supervisor import fairness
            tree_a, tree_b, elsewhere = %r, %r, %r
            first = NOW - (12 * 3600 + 25 * 60)
            switch = first + 10 * 3600 + 18 * 60 + 48
            resume = switch + 600                           # ten minutes in which another project held a slot
            def pool(*cwds, start=0):
                return {'slot_count': 2, 'jobs': [{'cwd': c, 'started_ts': start, 'weight': 1} for c in cwds]}
            cache, t = {}, first + 60
            while t <= NOW:
                if t < switch:
                    p = pool(tree_a, tree_a, start=first)
                elif t < resume:
                    p = pool(tree_a, elsewhere, start=switch)
                else:
                    p = pool(tree_b, tree_b, start=resume)
                repo, streak = fairness.pool_streak('cpu', p, cache, t)
                polled, t = t, t + 150
            result = {'streak': streak, 'expected': polled - resume}
            ''' % (self.repo_dir, self.other_tree, self.elsewhere))
        self.assertEqual(out['streak'], out['expected'])

    def test_a_pool_nobody_holds_completely_has_no_streak(self):
        out = self.run_py('''
            from supervisor import fairness
            pool = {'slot_count': 2, 'jobs': [{'cwd': %r, 'started_ts': NOW - 5000, 'weight': 1}]}
            result = fairness.pool_streak('cpu', pool, {}, NOW)
            ''' % (self.repo_dir,))
        self.assertEqual(out, [None, 0])


class FakeHeavyMixin:
    """A fake heavy-job whose `status --json` is the JSON file `self.hj_json`."""

    def install_fake_heavy(self):
        self.hj_json = os.path.join(self.tmp, 'hj-state.json')
        fake = os.path.join(self.tmp, 'fake-heavy-job')
        self.write(fake, f'#!{sys.executable}\nimport sys\nsys.stdout.write(open({self.hj_json!r}).read())\n')
        os.chmod(fake, 0o755)
        self.env['SUPERVISOR_HEAVY_JOB'] = fake

    def iso(self, ago):
        return time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(time.time() - ago))

    def set_heavy(self, queue=(), jobs=(), slots=2):
        for job in jobs:
            job['started_ts'] = time.time() - job.pop('started_ago', 3 * 3600)
        self.write(self.hj_json, json.dumps({
            'slot_count': slots, 'jobs': list(jobs),
            'queue': [dict(q, position=i + 1, queued=self.iso(q.pop('waited', 1800))) for i, q in
                      enumerate(dict(entry) for entry in queue)],
            'light': {'queue': [], 'jobs': []}}))

    def waiter(self, pid=7, waited=1800, label='mine', cwd=None, **extra):
        return dict({'pid': pid, 'label': label, 'project': 'demo', 'cwd': cwd or self.repo_dir, 'waited': waited}, **extra)

    def busy(self, pid=8, started_ago=3 * 3600, cwd=None, label='held', verdict='progressing', **extra):
        job = holder(label=label, pid=pid, cwd=cwd or self.elsewhere_dir(), verdict=verdict, **extra)
        job['started_ago'] = started_ago
        return job

    def elsewhere_dir(self):
        path = os.path.join(self.tmp, 'elsewhere')
        os.makedirs(path, exist_ok=True)
        return path

    def pause_everything(self):
        """Every project is paused for the rest of the test (a project-pause stub, loaded as the real one is)."""
        stub = os.path.join(self.tmp, 'pause-stub.py')
        self.write(stub, 'def paused_marker(path):\n    return {"since": 1}\n')
        self.env['PROJECT_PAUSE_BIN'] = stub

    def records(self):
        path = os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'queue', f'{self.key}.records.json')
        if not os.path.exists(path):
            return {'exits': {}, 'decisions': {}}
        with open(path) as fh:
            return json.load(fh)


class QueueStallTest(QueueBase):
    """6.2: QUEUESTALL from the watcher's poll (heavy_events)."""

    def state(self, waited, cwd=None, extra_queue=()):
        return {'slot_count': 2, 'jobs': [holder(label='long job', pid=8, cwd=cwd or self.repo_dir)],
                'queue': [{'pid': 7, 'position': 1, 'label': 'mine', 'project': 'proj', 'queued': 'ISO', 'cwd': self.repo_dir,
                           '_waited': waited}], 'light': {'queue': [], 'jobs': []}}

    def lines(self, waited, code='', cwd=None):
        return self.run_py('''
            state = %r
            for q in state['queue']:
                q['queued'] = iso(q.pop('_waited'))
            %s
            first = mq.heavy_events(project, state, NOW)
            second = mq.heavy_events(project, state, NOW + 60)
            result = [first, second]
            ''' % (self.state(waited, cwd), code))

    def stalls(self, lines):
        return [l for l in lines if l.startswith('QUEUESTALL')]

    def test_one_hour_in_the_queue(self):
        first, second = self.lines(61 * 60)
        line, = self.stalls(first)
        self.assertRegex(line, r'^QUEUESTALL 7 1 h 01 min pos=1 ahead=0 holder=«long job» of demo streak=')
        self.assertIn('vitals=progressing', line)
        self.assertEqual(self.stalls(second), [])          # once per (job, renewal)

    def test_a_shorter_wait_is_not_a_stall(self):
        first, _ = self.lines(59 * 60)
        self.assertEqual(self.stalls(first), [])
        self.assertTrue(any(l.startswith('QUEUED') for l in first))

    def test_holder_without_a_supervisor(self):
        first, _ = self.lines(61 * 60, cwd=self.mkdir('elsewhere'))
        self.assertTrue(self.stalls(first)[0].endswith('holder unsupervised'), first)

    def test_holder_of_a_supervised_project_adds_nothing(self):
        first, _ = self.lines(61 * 60, code='''
            import os
            from supervisor import util
            checkout = %r
            os.makedirs(os.path.join(util.home(), 'locks'), exist_ok=True)
            util.write_json_atomic(os.path.join(util.home(), 'locks', 'k.json'), {
                'key': 'k', 'session_id': 'local_x', 'checkout': checkout, 'common_dir': projects.common_dir_of(checkout),
                'heartbeat': util.now_iso(), 'state': 'running'})
            ''' % (self.repo_dir,))
        self.assertTrue(self.stalls(first)[0].endswith('vitals=progressing'), first)

    def test_holder_paused(self):
        first, _ = self.lines(61 * 60, code="mq.providers.pause_of = lambda path: {'since': 1}")
        self.assertTrue(self.stalls(first)[0].endswith('holder paused'), first)

    def test_park_then_expiry(self):
        out = self.run_py('''
            from supervisor import fairness
            state = {'slot_count': 2, 'jobs': [], 'queue': [{'pid': 7, 'position': 1, 'label': 'mine', 'project': 'proj',
                     'queued': iso(3 * 3600), 'cwd': %r}], 'light': {'queue': [], 'jobs': []}}
            fairness.write_record(project['key'], 'exits', '7', {'exit': 'park', 'reason': 'x' * 30, 'at': NOW - 30 * 60})
            valid = [l for l in mq.heavy_events(project, state, NOW) if l.startswith('QUEUESTALL')]
            fairness.write_record(project['key'], 'exits', '7', {'exit': 'park', 'reason': 'x' * 30, 'at': NOW - 121 * 60})
            expired = [l for l in mq.heavy_events(project, state, NOW) if l.startswith('QUEUESTALL')]
            result = [valid, expired]
            ''' % (self.repo_dir,))
        self.assertEqual(out[0], [])
        self.assertEqual(len(out[1]), 1)


class QueueExitCommandTest(FakeHeavyMixin, SignalBase):
    def setUp(self):
        super().setUp()
        self.install_fake_heavy()
        self.set_heavy(queue=[self.waiter(waited=4000)], jobs=[self.busy()])

    def exit_(self, *args, session='local_sup'):
        return self.cli_run('queue-exit', '--dir', self.repo_dir, '--session', session, '--job', '7', *args)

    def test_a_reason_too_short(self):
        r = self.exit_('--exit', 'park', '--reason', 'later')
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(self.records()['exits'], {})

    def test_cloud_way_out_without_a_run(self):
        r = self.exit_('--exit', 'cloud', '--reason', 'the suite has a cloud recipe')
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn('--run', r.stderr)
        self.assertEqual(self.records()['exits'], {})

    def test_a_cloud_run_of_another_project_is_rejected(self):
        # review m7: the ledger of another project holds a run with that id; it is not this project's way out
        self.set_cloud({'run-9': 'queued'}, key='another-project-0000')
        r = self.exit_('--exit', 'cloud', '--run', 'run-9')
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(self.records()['exits'], {})
        self.set_cloud({'run-9': 'queued'}, key=self.key)
        self.assertEqual(self.exit_('--exit', 'cloud', '--run', 'run-9').returncode, 0)

    def test_cloud_with_a_run_and_the_other_ways(self):
        self.set_cloud({'run-1': 'queued'}, key=self.key)
        for args in (('--exit', 'cloud', '--run', 'run-1'),
                     ('--exit', 'other-work', '--reason', 'launching the child that reviews the other branch'),
                     ('--exit', 'park', '--reason', 'parked until the holder ends; the same session retakes it')):
            with self.subTest(args=args):
                r = self.exit_(*args)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertRegex(r.stdout, r'^QUEUE-EXIT 7 \S+ hasta \d\d:\d\d')
                self.assertEqual(self.records()['exits']['7']['exit'], args[1])

    def test_an_unknown_way_or_job_and_a_stranger(self):
        self.assertEqual(self.exit_('--exit', 'wait', '--reason', 'x' * 30).returncode, 2)
        self.assertEqual(self.cli_run('queue-exit', '--dir', self.repo_dir, '--session', 'local_sup', '--job', '99',
                                      '--exit', 'park', '--reason', 'x' * 30).returncode, 2)
        self.assertEqual(self.exit_('--exit', 'park', '--reason', 'x' * 30, session='local_other').returncode, 5)
        self.assertEqual(self.records()['exits'], {})


class QueueGateTest(FakeHeavyMixin, GateBase):
    """6.3: the owner's Stop hook asks for the recorded way out."""

    def setUp(self):
        super().setUp()
        self.install_fake_heavy()
        self.env['SUPERVISOR_NUDGE'] = ''
        self.set_heavy(queue=[self.waiter(waited=4000)], jobs=[self.busy()])
        lines = self.watch()
        self.assertEqual(len([l for l in lines if l.startswith('QUEUESTALL')]), 1, lines)

    def test_missing_record(self):
        reason = self.stop('cli-sup')
        self.assertIn('supervisor-lock queue-exit', reason)
        self.assertIn('--job 7', reason)
        self.assertIn('--exit cloud --run', reason)
        self.assertIn('other-work', reason)
        self.assertIn('park', reason)

    def test_recorded(self):
        r = self.cli_run('queue-exit', '--dir', self.repo_dir, '--session', 'local_sup', '--job', '7', '--exit',
                         'other-work', '--reason', 'launching the child that reviews the other branch')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.stop('cli-sup'), '')

    def test_bounded_per_job_and_renewal(self):
        first, second, third = (self.stop('cli-sup') for _ in range(3))
        self.assertIn('queue-exit', first)
        self.assertIn('queue-exit', second)
        self.assertEqual(third, '')

    def test_a_stale_snapshot_blocks_nothing(self):
        path = os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'queue', f'{self.key}.cache.json')
        with open(path) as fh:
            cache = json.load(fh)
        cache['time'] = time.time() - 3600
        with open(path, 'w') as fh:
            json.dump(cache, fh)
        self.assertEqual(self.stop('cli-sup'), '')

    def test_a_paused_project_is_left_alone(self):
        self.assertIn('queue-exit', self.stop('cli-sup'))
        self.pause_everything()
        self.assertEqual(self.stop('cli-sup'), '')


class SlotHolderTest(FakeHeavyMixin, GateBase):
    """6.4: SLOTHELD fields, the decision it owes and the command that records it."""

    def setUp(self):
        super().setUp()
        self.install_fake_heavy()
        self.env['SUPERVISOR_NUDGE'] = ''
        self.mine = self.repo_dir

    def seed_streak(self, seconds, repo=None):
        from_repo = repo or subprocess.run(['git', '-C', self.repo_dir, 'rev-parse', '--path-format=absolute',
                                            '--git-common-dir'], capture_output=True, text=True).stdout.strip()
        folder = os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'queue')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'streaks.json'), 'w') as fh:
            json.dump({'cpu': {'repo': os.path.realpath(from_repo), 'start': time.time() - seconds,
                               'last': time.time() - 30}}, fh)

    def waiters(self, count):
        return [self.waiter(pid=100 + i, waited=2000 + i, label=f'w{i}', cwd=self.elsewhere_dir()) for i in range(count)]

    def owed(self):
        path = os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'queue', f'{self.key}.cache.json')
        with open(path) as fh:
            return json.load(fh)['slots']

    def decide(self, *args, job='8', session='local_sup'):
        return self.cli_run('slot-decision', '--dir', self.repo_dir, '--session', session, '--job', job, *args)

    def test_twelve_hours_holding_both_slots(self):
        self.seed_streak(12 * 3600)
        self.set_heavy(queue=self.waiters(9), jobs=[self.busy(pid=8, cwd=self.mine, started_ago=3600),
                                                    self.busy(pid=9, cwd=self.mine, started_ago=3600, label='second')])
        lines = self.watch()
        held, = [l for l in lines if l.startswith('SLOTHELD pid=8')]
        for part in ('streak=12h', 'all=yes', 'waiting=9', 'oldest=', 'vitals=progressing', 'decision=needed'):
            self.assertIn(part, held)
        self.assertEqual(sorted(item['pid'] for item in self.owed()), [8, 9])
        reason = self.stop('cli-sup')
        self.assertIn('supervisor-lock slot-decision', reason)
        self.assertIn('continue|yield|cloud|stop-own', reason)
        for pid in ('8', '9'):
            r = self.decide('--decision', 'continue', '--reason', 'the suite is nearly done and cannot be split', job=pid)
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.stop('cli-sup'), '')
        self.watch(timeout='1')                     # the next poll sees the records
        self.assertEqual(self.owed(), [])

    def test_holding_one_slot_of_two(self):
        self.set_heavy(queue=self.waiters(2), jobs=[self.busy(pid=8, cwd=self.mine, started_ago=3 * 3600)])
        held, = [l for l in self.watch() if l.startswith('SLOTHELD')]
        self.assertIn('all=no', held)
        self.assertIn('streak=0m', held)
        self.assertEqual(self.owed(), [])
        self.assertEqual(self.stop('cli-sup'), '')

    def test_a_stalled_holder_owes_a_decision_whatever_the_streak(self):
        self.set_heavy(queue=self.waiters(2), jobs=[self.busy(pid=8, cwd=self.mine, verdict='stalled')])
        held, = [l for l in self.watch() if l.startswith('SLOTHELD')]
        self.assertIn('vitals=stalled', held)
        item, = self.owed()
        self.assertTrue(item['stalled'])
        self.assertIn('está parado', self.stop('cli-sup'))

    def test_a_job_of_another_repository_owes_nothing_here(self):
        self.set_heavy(queue=self.waiters(2), jobs=[self.busy(pid=8, started_ago=5 * 3600, verdict='stalled')])
        lines = self.watch()
        self.assertEqual([l for l in lines if l.startswith('SLOTHELD')], [])
        self.assertEqual(self.owed(), [])

    def test_yield_refused_for_a_non_resumable_job(self):
        self.set_heavy(queue=self.waiters(1), jobs=[self.busy(pid=8, cwd=self.mine)])
        r = self.decide('--decision', 'yield', '--reason', 'let the waiting suites go first, then resume')
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn('resumable', r.stderr)
        self.assertEqual(self.records()['decisions'], {})

    def test_decision_forms_are_checked(self):
        self.set_heavy(queue=self.waiters(1), jobs=[self.busy(pid=8, cwd=self.mine), self.busy(pid=9)])
        why = '--reason', 'long enough to say what happens and why'
        self.assertEqual(self.decide('--decision', 'cloud', *why).returncode, 2)                  # no run
        self.assertEqual(self.decide('--decision', 'continue', '--reason', 'short').returncode, 2)
        self.assertEqual(self.decide('--decision', 'stop-own', *why, job='9').returncode, 2)     # another repository
        self.assertEqual(self.decide('--decision', 'wait', *why).returncode, 2)
        self.assertEqual(self.decide('--decision', 'continue', *why, session='local_other').returncode, 5)
        self.assertEqual(self.records()['decisions'], {})
        self.set_cloud({'run-2': 'queued'}, key=self.key)
        self.assertEqual(self.decide('--decision', 'cloud', '--run', 'run-2', *why).returncode, 0)
        self.assertEqual(self.records()['decisions']['8']['decision'], 'cloud')
        self.assertEqual(self.decide('--decision', 'stop-own', *why).returncode, 0)


class PausedHolderTest(QueueBase):
    def test_a_paused_holder_owes_no_decision(self):
        out = self.run_py('''
            from supervisor import fairness
            state = {'slot_count': 2, 'jobs': [dict(%r, cwd=%r)], 'queue': [{'pid': 7, 'position': 1, 'label': 'w',
                     'project': 'x', 'queued': iso(1800), 'cwd': '/nowhere'}], 'light': {'queue': [], 'jobs': []}}
            state['jobs'][0]['vitals']['verdict'] = 'stalled'
            def snapshot():
                mq.heavy_events(project, state, NOW)
                return fairness.read_cache(project['key'], NOW)['slots']
            owed = snapshot()
            mq.providers.pause_of = lambda path: {'since': 1}
            paused = snapshot()
            result = [len(owed), paused]
            ''' % (holder(), self.repo_dir))
        self.assertEqual(out, [1, []])


class AllIdleMaskTest(QueueBase):
    """6.5: a queued job hides ALLIDLE while its wait is young or has a valid way out (wake-economy)."""

    def state(self, waited=None, held=False, cwd=None):
        queue = [] if waited is None else [{'pid': 7, 'position': 1, 'label': 'mine', 'project': 'proj',
                                            'queued': 'ISO', 'cwd': cwd or self.repo_dir, '_waited': waited}]
        return {'slot_count': 2, 'queue': queue, 'light': {'queue': [], 'jobs': []},
                'jobs': [holder(cwd=cwd or self.repo_dir, started_ago=100)] if held else []}

    def queued(self, waited=None, held=False, record_ago=None, state=None):
        return self.run_py('''
            from supervisor import fairness, util, watch
            util.write_json_atomic(watch.allidle_path(project['key']), {'activity': NOW - 4000, 'seen': NOW - 4000, 'at': None, 'count': 0})
            state = %r
            for q in state['queue'] if isinstance(state['queue'], list) else []:
                q['queued'] = iso(q.pop('_waited'))
            if %r is not None:
                fairness.write_record(project['key'], 'exits', '7', {'exit': 'park', 'reason': 'x' * 30, 'at': NOW - %r})
            masked = mq.project_job_queued(project, state, NOW)
            # the real consumer: ALLIDLE after the quiet time, asked through the same blocked() the watcher uses
            rows = [{'live': True, 'status': 'idle', 'idle_s': 4000}]
            line = watch.allidle_line(project['key'], rows, NOW, 60, 600, NOW - 4000,
                                      lambda: mq.project_job_queued(project, state, NOW))
            result = [masked, line]
            ''' % (state if state is not None else self.state(waited, held), record_ago, record_ago or 0))

    def test_a_job_waiting_thirty_minutes_hides_it(self):
        masked, line = self.queued(waited=30 * 60)
        self.assertTrue(masked)
        self.assertIsNone(line)

    def test_a_job_holding_a_slot_hides_it(self):
        fake = os.path.join(self.tmp, 'busy-heavy-job')
        self.write(fake, f'#!{sys.executable}\nprint("hueco 0 OCUPADO por pid 8 en proj")\n')
        os.chmod(fake, 0o755)
        out = self.run_py('''
            from supervisor import providers, util, watch
            util.write_json_atomic(watch.allidle_path(project['key']), {'activity': NOW - 4000, 'seen': NOW - 4000, 'at': None, 'count': 0})
            rows = [{'live': True, 'status': 'idle', 'idle_s': 4000}]
            result = watch.allidle_line(project['key'], rows, NOW, 60, 600, NOW - 4000,
                                        lambda: providers.heavy_job_busy(project) or mq.project_job_queued(project, {}, NOW))
            ''', env={'SUPERVISOR_HEAVY_JOB': fake})
        self.assertIsNone(out)

    def test_a_long_wait_without_a_way_out_no_longer_hides_it(self):
        masked, line = self.queued(waited=90 * 60)
        self.assertFalse(masked)
        self.assertRegex(line, r'^ALLIDLE ')

    def test_a_recorded_way_out_hides_it_until_it_expires(self):
        masked, line = self.queued(waited=90 * 60, record_ago=30 * 60)
        self.assertTrue(masked)
        self.assertIsNone(line)
        masked, line = self.queued(waited=90 * 60, record_ago=121 * 60)
        self.assertFalse(masked)
        self.assertRegex(line, r'^ALLIDLE ')

    def test_an_unreadable_queue_is_not_queued(self):
        masked, line = self.queued(state={'queue': 'x', 'jobs': 5})
        self.assertFalse(masked)
        self.assertRegex(line, r'^ALLIDLE ')


class TrueExitTest(StallBase):
    """«A way out of the queue counts while it is true» (bound-background-work), on the simulated machine."""

    REASON = 'la sesión adelanta otras tareas mientras espera su turno'

    def queued(self, w, until, stops=999, by=()):
        """A job queued from the start; `writer` writes a new file each minute until `stops`."""
        job = w.command('piece', 'bash a.sh', 'test').queue(2)
        w.join('local_b', 'cli-b')
        writer = 'cli-b' if by else 'cli-a'

        def script(minute):
            if minute < stops:
                w.call(writer, 'Write', {'file_path': f'/x/{minute}.md', 'content': f'sobre {WORDS[minute]}'})
        w.run(until, script)
        return job

    def signals(self, w):
        from supervisor import machine_queue
        return [line for line in machine_queue.heavy_events(w.project, w.heavy(), w.now) if 'QUEUESTALL' in str(line)]

    def valid(self, w, job):
        from supervisor import fairness
        return bool(fairness.valid_record(w.case.key, 'exits', str(job.inner), w.now))

    def test_other_work_that_nobody_does(self):
        def scenario(w):
            job = self.queued(w, 61, stops=0)
            code = w.exit_queue(job, 'other-work', self.REASON)[0]
            return code, self.valid(w, job), len(self.signals(w))
        self.assertEqual(simulate(self, scenario), (2, False, 1))

    def test_the_other_work_stops(self):
        def scenario(w):
            job = self.queued(w, 61, stops=61)
            code = w.exit_queue(job, 'other-work', self.REASON)[0]
            before = self.valid(w, job), len(self.signals(w))
            w.now = w.case.now = w.start + 77 * 60
            return code, before, self.valid(w, job), len(self.signals(w))
        self.assertEqual(simulate(self, scenario), (0, (True, 0), False, 1))

    def test_another_session_works(self):
        def scenario(w):
            job = self.queued(w, 61, stops=62, by=('--by', 'local_b'))
            result = w.exit_queue(job, 'other-work', self.REASON, '--by', 'local_b')
            here = self.valid(w, job)
            w.now = w.case.now = w.start + 90 * 60
            return result[0], here, self.valid(w, job)
        self.assertEqual(simulate(self, scenario), (0, True, False))

    def asked(self, w, until):
        """(minutes of TASKOVERDUE, minutes of QUEUESTALL, what holds the turn at 60) in a queue that moves, whose
        session answers and has nothing else to do."""
        job = w.command('piece', 'bash a.sh', 'test').queue(2)
        stalls, turn = [], []

        answering(w, 'piece')

        def script(minute):
            if minute % 10 == 5:
                w.moves()
            if self.signals(w):
                stalls.append(minute)
            if minute == 61:
                turn.append(w.stop())
        w.run(until, script)
        return w.told('supervisor', 'TASKOVERDUE'), stalls, str(job.inner) in turn[0] and 'queue-exit' in turn[0]

    def test_r8_7_the_signal_of_the_queue_goes_on(self):
        """What the queue says is, minute by minute, what it says of a session that the change does not look at."""
        def unseen(w):
            w.rows[0]['live'] = False
            return self.asked(w, 121)[1]
        self.assertEqual(simulate(self, self.asked, 121)[1], simulate(self, unseen))

    def test_both_ask_each_at_its_minute(self):
        self.assertEqual(simulate(self, self.asked, 121), ([30, 120], [60], True))
        # while the change only records: the hours that passed (R16d) and the work at its most
        self.assertEqual(simulate(self, self.asked, 121, speaks=False), ([60, 90, 120], [60], True))
