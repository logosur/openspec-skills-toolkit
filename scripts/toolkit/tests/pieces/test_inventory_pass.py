"""One pass of the supervision inventory after another: sources that fail, unknown kinds, what is remembered, what is owed
when a thing ends, and that a pass changes nothing but its own files."""
import json
import os

from scripts.toolkit.tests.pieces import test_inventory_sources as base

FAKES = '''
    import types
    from supervisor.inventory import model, registry
    THING = dict(folder=%(repo)r, claims={'session': 'local_a'})
    class Fake:
        NAME = 'fake'
        def __init__(self, *answers): self.answers = list(answers)
        def read(self, ctx):
            answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
            if isinstance(answer, Exception): raise answer
            if callable(answer): return answer()
            return answer
    def things(*ids, kind='process', **over):
        return model.Report([model.Thing(id=f'process:{i}', kind=kind, label=f'thing {i}', started=NOW - 60,
                                         **dict(THING, **over)) for i in ids])
'''


class PassBase(base.InventoryBase):
    def fake(self, plan, *minutes):
        """Passes with one more source, built by the expression `plan`."""
        return self.passes(*minutes, before=self.dedent(FAKES % {'repo': self.repo_dir})
                           + f'registry.SOURCES.append(Fake({plan}))\n')

    @staticmethod
    def dedent(text):
        import textwrap
        return textwrap.dedent(text)

    def leftover(self, pid=700, age=60):
        self.add_proc(pid, 1, ['python3', f'loader{pid}.py'], age=age, cwd=self.repo_dir)


class UnknownTest(PassBase):
    def test_a_new_type_nobody_wrote_rules_for(self):
        data, = self.fake("things('x', kind='teapot')", 0)
        row = data['rows']['process:x']
        self.assertEqual((row['kind'], self.reason(row)), ('teapot', 'unknown-kind'))

    def test_it_reaches_the_supervisor(self):
        data = self.fake("things('x', kind='teapot', claims={})", 0, 3)
        self.assertNotIn('supervisor', data[0]['rows']['process:x']['tell'])
        self.assertIn('supervisor', data[1]['rows']['process:x']['tell'])


class FailingSourceTest(PassBase):
    def failed(self, data, name='fake'):
        row = data['rows'][f'source:{name}']
        self.assertEqual((row['kind'], self.reason(row)), ('source', 'unreadable'))
        return row

    def test_it_raises(self):
        first, second = self.fake("things('x'), RuntimeError('boom')", 0, 3)
        self.assertNotIn('source:fake', first['rows'])
        self.assertIn('boom', self.failed(second)['label'])
        self.assertTrue(second['rows']['process:x']['stale_since'])
        self.assertIn('session:local_a', second['rows'])

    def test_it_never_returns(self):
        self.set_config(mode='on', source_budget_s=1)
        data, = self.fake('lambda: __import__("time").sleep(30)', 0)
        self.failed(data)
        self.assertIn('session:local_a', data['rows'])

    def test_it_answers_rubbish(self):
        for rubbish in ('None', '[]', "'hello'", "model.Report([None])"):
            data, = self.fake(f'lambda: {rubbish}', 0)
            self.failed(data)

    def test_it_comes_back(self):
        _, second, third = self.fake("things('x'), RuntimeError('boom'), things('x')", 0, 3, 6)
        self.failed(second)
        self.assertNotIn('source:fake', third['rows'])
        self.assertFalse(third['rows']['process:x']['stale_since'])

    def test_the_container_engine(self):
        self.containers(self.stack(self.repo_dir))
        self.passes(0)
        self.containers(code=1)
        data, = self.passes(3)
        self.failed(data, 'containers')
        self.assertIn(f'container:{self.repo_dir}', data['rows'])

    def test_an_engine_that_was_never_here_and_one_that_left(self):
        self.env['SUPERVISOR_DOCKER'] = os.path.join(self.tmp, 'nothing')
        self.env['SUPERVISOR_DOCKER_SOCKET'] = os.path.join(self.tmp, 'no-socket')
        data, = self.passes(0)
        self.assertNotIn('source:containers', data['rows'])
        self.assertEqual(data['sources']['containers']['status'], 'absent')
        self.env['SUPERVISOR_DOCKER'] = self.docker
        self.passes(3)
        self.env['SUPERVISOR_DOCKER'] = os.path.join(self.tmp, 'nothing')
        self.failed(self.passes(6)[0], 'containers')

    def test_an_engine_that_answers_something_else(self):
        self.containers(raw='Cannot connect\n')
        self.assertTrue([r for r in self.rows().values() if r['kind'] in ('source', 'record')])

    def test_no_process_can_be_read(self):
        self.env['SUPERVISOR_PROC_ROOT'] = os.path.join(self.tmp, 'no-proc')
        self.failed(self.passes(0)[0], 'processes')


class ClockTest(PassBase):
    def test_a_relay_does_not_move_the_age(self):
        self.leftover()
        first, = self.passes(0)
        row = self.one(first['rows'], 'process')
        self.assertEqual(self.cli_run('release', '--dir', self.repo_dir, '--session', 'local_sup', '--verdict', 'RELAY').returncode, 0)
        self.session('next', [(1, None, 'text', 'relevo')])
        self.assertEqual(self.cli_run('acquire', '--dir', self.repo_dir, '--session', 'local_next').returncode, 0)
        later = self.one(self.passes(40)[0]['rows'], 'process')
        self.assertEqual((later['alarm'], later['answers']), (row['alarm'], 'local_next'))

    def test_a_long_test_that_works_next_to_a_hung_one(self):
        for pid in (201, 301):
            self.running(pid, 'python3 -m pytest tests', age=30)
            self.add_proc(pid + 1, pid, ['python3', '-m', 'pytest', 'tests'], age=30)
        for minute in range(0, 51, 10):
            self.set_cpu(202, 30 + minute * 55)
            rows = self.passes(minute)[0]['rows']
            good, hung = (next(r for r in rows.values() if r['id'].startswith(f'command:{pid}-')) for pid in (201, 301))
            self.assertIsNone(good['alarm'], minute)
        self.assertEqual(self.reason(hung), 'overdue')

    def test_busy_for_ever(self):
        self.add_proc(700, 1, ['python3', 'spin.py'], age=30, cwd=self.repo_dir)
        self.carries(700, 'cli-a')
        for minute in range(0, 131, 10):
            self.set_cpu(700, 30 + minute * 58)
            row = self.one(self.passes(minute)[0]['rows'], 'process')
            self.assertEqual(self.reason(row), 'overdue' if minute >= 120 else None, minute)

    def test_a_loop_that_sleeps_is_not_busy(self):
        self.add_proc(700, 1, ['bash', 'poll.sh'], age=30, cwd=self.repo_dir)
        self.carries(700, 'cli-a')
        for minute in (0, 10, 20):
            self.set_cpu(700, 1 + minute * 0.1)
            row = self.one(self.passes(minute)[0]['rows'], 'process')
        self.assertEqual(self.reason(row), 'overdue')


class EndedTest(PassBase):
    def told_and_gone(self, *pids):
        for pid in pids:
            self.leftover(pid)
        self.passes(0, 3, 14)
        for pid in pids:
            self.end(pid)

    def ended(self, data):
        return [r for r in data['rows'].values() if r['state'] == 'ended']

    def test_what_nobody_was_told_about_just_closes(self):
        self.leftover()
        self.passes(0)
        self.end(700)
        self.assertEqual(self.ended(self.passes(3)[0]), [])

    def test_its_work_is_owed(self):
        self.told_and_gone(700)
        first, later = self.passes(17, 50)
        row, = self.ended(first)
        self.assertIsNone(row['alarm'])
        row, = self.ended(later)
        self.assertEqual(self.reason(row), 'no-outcome')
        self.assertIn('loader700', row['label'])

    def test_an_outcome_closes_it(self):
        self.told_and_gone(700)
        row, = self.ended(self.passes(17)[0])
        r = self.cli_run('inventory', 'outcome', row['id'], '--result', 'redone', '--evidence', 'commit 1234abc of the loader')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data, = self.passes(50)
        self.assertEqual(self.ended(data), [])
        self.assertEqual([(c['result'], c['said_by_claim']) for c in data['closed']], [('redone', True)])

    def test_twelve_cleaned_by_hand_leave_their_trace(self):
        self.told_and_gone(*range(700, 712))
        rows = self.ended(self.passes(17)[0])
        self.assertEqual(len(rows), 12)
        self.assertTrue(all(r['label'] and r['started'] and 'launched_by' in r for r in rows))

    def test_a_source_that_fails_closes_nothing(self):
        self.containers(self.stack(self.mkdir('demo/x')))
        self.passes(0, 3)
        self.containers(code=1)
        self.assertEqual(self.ended(self.passes(6)[0]), [])

    def test_the_third_time_asks_for_the_cause(self):
        for turn, pid in enumerate((700, 710, 720)):
            self.add_proc(pid, 1, ['python3', 'loader.py', 'batch'], age=30, cwd=self.repo_dir)
            self.carries(pid, 'cli-a')
            row = [r for r in self.passes(turn * 40, turn * 40 + 15)[1]['rows'].values() if r['kind'] == 'process'
                   and r['state'] != 'ended'][0]
            self.assertEqual(row['times'], turn + 1)
            self.end(pid)
        self.assertIn('supervisor', row['tell'])


class OnlyLooksTest(PassBase):
    def machine(self):
        out = {}
        for root in (self.proc, self.jobs, self.cli, self.projects, self.cloud_state_dir, os.path.join(self.tmp, 'app')):
            for folder, _, names in os.walk(root):
                for name in names:
                    path = os.path.join(folder, name)
                    if os.path.isfile(path):
                        with open(path, 'rb') as fh:
                            out[path] = fh.read()
        return out

    def test_ten_passes_with_everything_in_alarm(self):
        self.leftover()
        self.containers(self.stack(self.mkdir('demo/x')))
        self.add_job(state='dead')
        self.main_transcript([(90, 0.1, 'Edit', {'file_path': '/x'}), (89, None, 'mcp__tool__ask', {})])
        before = self.machine()
        self.passes(*range(0, 100, 10))
        self.assertEqual(self.machine(), before)
        self.assertIsNone(self.child_proc.poll())

    def test_shadow_writes_down_and_tells_nobody(self):
        self.set_config(mode='shadow')
        self.leftover()
        self.passes(0, 3, 14, 25, 50)
        self.assertEqual(self.notified(), '')
        self.assertEqual([l for l in self.watch(timeout='1') if l.startswith('UNACCOUNTED')], [])
        would = self.cli_run('inventory', '--would').stdout
        for party in ('supervisor', 'wake', 'owner'):
            self.assertIn(party, would)

    def test_shadow_is_what_the_toolkit_ships(self):
        from scripts.toolkit.paths import REPO_ROOT
        with open(REPO_ROOT / 'global/config/supervision.json') as fh:
            self.assertEqual(json.load(fh)['inventory']['mode'], 'shadow')

    def test_off_does_nothing(self):
        self.set_config(mode='off')
        self.assertEqual(self.passes(0), [None])
        self.assertFalse(os.path.exists(os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'inventory', 'rows.json')))


if __name__ == '__main__':
    import unittest
    unittest.main()
