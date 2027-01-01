"""One pass of the supervision inventory after another: sources that fail, unknown kinds, what is remembered, who is told,
and that a pass changes nothing but its own files.

The tests skipped here were written for sources that are not built. They stay as they were, each with its reason: `BORDER`
(helpers and processes as rows of their own: the limits of background work cover them) and `LATER` (the second delivery:
containers, and what is owed when a thing ends)."""
import json
import os
import textwrap
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_inventory_sources as base
from scripts.toolkit.tests.pieces.test_supervisor_waits_signal import spawn, stop

BORDER = 'rows of processes are outside this change: the limits of background work cover them'
LATER = 'second delivery (tasks.md 5): container engine, and the work owed by what ended'

FAKES = '''
    from supervisor.inventory import sources
    from supervisor.inventory.sources import Thing, sessions
    class Fake:
        NAME = 'fake'
        def __init__(self, *answers): self.answers = list(answers)
        def find(self, ctx, supervisors_only=False):
            answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
            if isinstance(answer, Exception): raise answer
            if callable(answer): return answer()
            return answer
        def measure(self, ref, ctx):
            return Thing(id='session:' + ref['id'], kind=ref['kind'], state='rest', project=%(repo)r,
                         label='thing ' + ref['id'], started=NOW - 60)
    def things(*ids, kind='session'):
        return [{'id': i, 'kind': kind} for i in ids]
    fake = Fake(%(plan)s)
    sources.sources = lambda: (sessions, fake)
'''


class PassBase(base.SessionWorld):
    """The supervisor of `SessionWorld` with its watcher, the inventory on and a desktop that records its notices."""

    def setUp(self):
        super().setUp()
        self.notices = os.path.join(self.tmp, 'notices.log')
        self.notifier = os.path.join(self.tmp, 'notify')
        self.set_notifier(0)
        self.env['SUPERVISOR_NOTIFY'] = self.notifier
        self.add_watcher()
        self.set_config(mode='on')

    def set_config(self, **inventory):
        self.write(os.path.join(self.env['CLAUDE_TOOLKIT_CONFIG_DIR'], 'supervision.json'),
                   json.dumps({'inventory': inventory}))

    def set_notifier(self, code):
        self.write(self.notifier, f'#!/bin/sh\nprintf "%s|%s\\n" "$1" "$2" >> {self.notices}\nexit {code}\n')
        os.chmod(self.notifier, 0o755)

    def notified(self):
        try:
            with open(self.notices) as fh:
                return fh.read()
        except OSError:
            return ''

    def hang(self, minutes=20):
        """The child session: a turn whose only order has no result and no process."""
        self.write(os.path.join(self.folder(), 'cli-a.jsonl'), self.records([(minutes, None, 'Bash', 'make build')]))

    def passes(self, *minutes, before=''):
        """The memory each pass leaves, one pass at each of those minutes from NOW."""
        return self.py(textwrap.dedent(before) + textwrap.dedent('''
            from supervisor.inventory import run
            result = [run.one_pass(NOW + m * 60) for m in %r]
            ''' % (list(minutes),)))

    def fake(self, plan, *minutes):
        """Passes with one more source, that answers what `plan` says."""
        return self.passes(*minutes, before=textwrap.dedent(FAKES) % {'repo': self.repo_dir, 'plan': plan})

    def said(self, *minutes, supervisor='local_sup'):
        return self.py(textwrap.dedent('''
            from supervisor.inventory import run
            result = [run.notice(%r, NOW + m * 60) for m in %r]
            ''' % (supervisor, list(minutes))))

    def memory_file(self):
        return os.path.join(self.tmp, 'state', 'supervision', 'inventory.json')

    @staticmethod
    def reason(row):
        return row['alarm'] and row['alarm']['reason']


class WaitsForHimTest(PassBase):
    """A session that is not doing anything because he ordered it, or because it waits for his answer, is never said."""

    def open_session(self, local, cli, title):
        proc = spawn(['sleep', '600'])
        self.addCleanup(stop, proc)
        self.add_session(proc.pid, session=cli, host=local, cwd=self.repo_dir)
        self.app_record(local, cli, title=title)
        self.write(os.path.join(self.folder(), f'{cli}.jsonl'),
                   self.records([(90, None, 'AskUserQuestion', {'questions': []})]))

    def test_the_questions_session_at_its_dialog_waits_for_him(self):
        self.open_session('local_q', 'cli-q', 'Preguntas de la supervisión de demo')
        self.open_session('local_b', 'cli-b', 'another piece')
        data, = self.passes(0)
        self.assertEqual({k: self.reason(data['rows'][f'session:{k}']) for k in ('local_q', 'local_b')},
                         {'local_q': None, 'local_b': 'approval'})
        line, = self.said(1)
        self.assertNotIn('local_q', line)

    def test_a_session_asleep_by_his_order_is_no_row(self):
        self.hang()
        self.write(os.path.join(self.repo_dir, '.claude', 'toolkit-override', 'supervision.json'),
                   json.dumps({'asleep': ['cli-a']}))
        data, = self.passes(0)
        self.assertNotIn('session:local_a', data['rows'])
        self.assertIn('session:local_sup', data['rows'])


class UnknownTest(PassBase):
    def test_a_new_type_nobody_wrote_rules_for(self):
        data, = self.fake("things('x', kind='teapot')", 0)
        row = data['rows']['session:x']
        self.assertEqual((row['kind'], self.reason(row)), ('teapot', 'unknown-kind'))

    def test_it_reaches_the_supervisor(self):
        data = self.fake("things('x', kind='teapot')", 0, 3)
        self.assertNotIn('supervisor', data[0]['rows']['session:x']['tell'])
        self.assertIn('supervisor', data[1]['rows']['session:x']['tell'])


class FailingSourceTest(PassBase):
    def failed(self, data, name='fake'):
        row = data['rows'][f'source:{name}']
        self.assertEqual((row['kind'], self.reason(row)), ('source', 'unreadable'))
        return row

    def test_it_raises(self):
        first, second = self.fake("things('x'), RuntimeError('boom')", 0, 3)
        self.assertNotIn('source:fake', first['rows'])
        self.assertIn('boom', self.failed(second)['label'])
        self.assertTrue(second['rows']['session:x']['stale_since'])
        self.assertIn('session:local_a', second['rows'])

    def test_it_never_returns(self):
        self.set_config(mode='on', source_budget_s=3)
        data, = self.fake('lambda: __import__("time").sleep(30)', 0)
        self.failed(data)
        self.assertIn('session:local_a', data['rows'])

    def test_it_answers_rubbish(self):                      # an empty list is an answer: there is nothing
        for rubbish in ('None', '[{}]', "'hello'", '[None]'):
            data, = self.fake(f'lambda: {rubbish}', 0)
            self.failed(data)

    def test_it_comes_back(self):
        _, second, third = self.fake("things('x'), RuntimeError('boom'), things('x')", 0, 3, 6)
        self.failed(second)
        self.assertNotIn('source:fake', third['rows'])
        self.assertFalse(third['rows']['session:x']['stale_since'])

    @unittest.skip(LATER)
    def test_the_container_engine(self):
        self.containers(self.stack(self.repo_dir))
        self.passes(0)
        self.containers(code=1)
        data, = self.passes(3)
        self.failed(data, 'containers')
        self.assertIn(f'container:{self.repo_dir}', data['rows'])

    @unittest.skip(LATER)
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

    @unittest.skip(LATER)
    def test_an_engine_that_answers_something_else(self):
        self.containers(raw='Cannot connect\n')
        self.assertTrue([r for r in self.rows().values() if r['kind'] in ('source', 'record')])

    def test_no_process_can_be_read(self):
        self.passes(0)
        self.env['SUPERVISOR_PROC_ROOT'] = os.path.join(self.tmp, 'no-proc')
        data, = self.passes(3)
        self.failed(data, 'processes')
        self.assertEqual((data['rows']['session:local_a']['state'], bool(data['rows']['session:local_a']['stale_since'])),
                         ('rest', True))                   # nothing is taken as dead

    def test_a_row_that_cannot_be_read_twice_is_unread(self):
        os.remove(os.path.join(self.folder(), 'cli-sup.jsonl'))
        first, second = self.passes(0, 3)
        self.assertIsNone(first['rows']['session:local_sup']['alarm'])
        self.assertEqual(self.reason(second['rows']['session:local_sup']), 'unread')

    def test_a_pass_out_of_time_keeps_what_it_remembered(self):
        self.passes(0)
        self.set_config(mode='on', pass_budget_s=-1)
        data, = self.passes(3)
        self.assertEqual(data['rows']['session:local_a']['looked_at'], data['rows']['session:local_sup']['looked_at'])
        self.assertLess(data['complete_at'], data['makers']['timer']['end'])


class ClockTest(PassBase):
    def test_a_relay_does_not_move_the_age(self):
        self.hang()
        first, = self.passes(0)
        row = first['rows']['session:local_a']
        released = self.cli_run('release', '--dir', self.repo_dir, '--session', 'local_sup', '--verdict', 'RELAY',
                                '--open-ok', 'the next supervisor takes them over')
        self.assertEqual(released.returncode, 0, released.stdout + released.stderr)
        self.app_record('local_next', 'cli-next', title='next supervisor')
        self.write(os.path.join(self.folder(), 'cli-next.jsonl'), self.records([(1, None, 'text', 'taking over')]))
        self.assertEqual(self.cli_run('acquire', '--dir', self.repo_dir, '--session', 'local_next').returncode, 0)
        later = self.passes(40)[0]['rows']['session:local_a']
        self.assertEqual((later['alarm'], later['answers']), (row['alarm'], 'local_next'))

    def test_after_a_long_gap_what_was_in_time_gets_one_quiet_limit(self):
        self.hang(minutes=1)
        first, woke, later = self.passes(0, 480, 495)
        self.assertIsNone(first['rows']['session:local_a']['alarm'])
        self.assertIsNone(woke['rows']['session:local_a']['alarm'])
        self.assertEqual(self.reason(later['rows']['session:local_a']), 'quiet')

    @unittest.skip(BORDER)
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

    @unittest.skip(BORDER)
    def test_busy_for_ever(self):
        self.add_proc(700, 1, ['python3', 'spin.py'], age=30, cwd=self.repo_dir)
        self.carries(700, 'cli-a')
        for minute in range(0, 131, 10):
            self.set_cpu(700, 30 + minute * 58)
            row = self.one(self.passes(minute)[0]['rows'], 'process')
            self.assertEqual(self.reason(row), 'overdue' if minute >= 120 else None, minute)

    @unittest.skip(BORDER)
    def test_a_loop_that_sleeps_is_not_busy(self):
        self.add_proc(700, 1, ['bash', 'poll.sh'], age=30, cwd=self.repo_dir)
        self.carries(700, 'cli-a')
        for minute in (0, 10, 20):
            self.set_cpu(700, 1 + minute * 0.1)
            row = self.one(self.passes(minute)[0]['rows'], 'process')
        self.assertEqual(self.reason(row), 'overdue')

class ToldTest(PassBase):
    def test_the_supervisor_hears_once_and_again_after_the_repeat(self):
        self.hang()
        self.passes(0)
        first, second, third = self.said(1, 2, 125)
        self.assertTrue(first.startswith('UNACCOUNTED 1 not advancing: session:local_a'), first)
        self.assertIsNone(second)
        self.assertTrue(third)

    def test_a_row_is_said_once_and_again_when_its_reason_changes(self):
        self.hang()
        self.passes(0)
        first, = self.said(1)
        self.assertIn('(quiet since', first)
        self.write(os.path.join(self.folder(), 'cli-a.jsonl'), self.records([(20, None, 'Read', {'file_path': '/x'})]))
        self.passes(3)
        changed, again = self.said(4, 5)
        self.assertIn('(approval since', changed or '')
        self.assertIsNone(again)

    def test_the_owner_hears_after_half_an_hour_and_not_again_for_hours(self):
        self.hang()
        self.passes(0, 10)
        self.assertEqual(self.notified(), '')
        self.passes(30, 40, 50)
        self.assertEqual(self.notified().count('session:local_a'), 1)
        self.passes(280)
        self.assertEqual(self.notified().count('session:local_a'), 2)

    def test_a_notice_that_cannot_be_shown_is_sent_again(self):
        self.hang()
        self.set_notifier(1)
        data = self.passes(30, 33, 36)
        row = data[-1]['rows']['session:local_a']
        self.assertEqual([t['party'] for t in row['told']], [])
        self.assertTrue(row['undelivered'])
        self.assertEqual(self.notified().count('session:local_a'), 3)        # once at each pass until it is shown
        self.assertIn('its notice could not be shown', self.cli_run('inventory').stdout)

    def test_the_rows_the_recovery_reads_say_who_was_told(self):
        self.supervisor_did([(30, 0, 'Read', {'file_path': '/x'}), (25, None, 'Bash', 'cat /dev/stdin')])
        self.passes(0, 30)
        result = self.cli_run('inventory', '--hung', '--json')
        row, = json.loads(result.stdout)
        self.assertEqual([t['party'] for t in row['told']], ['owner'])
        self.assertIsInstance(row['told'][0]['at'], int)

    def test_two_passes_at_once_and_only_one_writes(self):              # V-67
        busy = textwrap.dedent('''
            from supervisor.inventory import memory
            memory.LOCK_WAIT_S = 0.2
            other = memory.locked()
            other.__enter__()
            ''')
        self.assertEqual(self.passes(0, before=busy), [None])
        self.assertFalse(os.path.exists(self.memory_file()))

    def test_a_memory_that_is_damaged_or_gone_is_said(self):
        self.passes(0)
        with open(self.memory_file(), 'w') as fh:
            fh.write('{"rows": ')
        data, = self.passes(3)
        self.assertEqual(self.reason(data['rows']['memory:lost']), 'memory-lost')
        self.assertTrue(os.path.exists(self.memory_file() + '.damaged'))
        os.remove(self.memory_file())
        data, = self.passes(6)
        self.assertEqual(self.reason(data['rows']['memory:lost']), 'memory-lost')


class EndedTest(PassBase):
    def test_what_nobody_was_told_about_just_closes(self):
        self.hang()
        self.passes(0)
        self.app_record('local_a', 'cli-a', isArchived=True)
        os.remove(os.path.join(self.cli, f'{self.cli_pid}.json'))
        self.assertNotIn('session:local_a', self.passes(3)[0]['rows'])

    def test_a_source_that_fails_closes_nothing(self):
        data = self.fake("things('x'), RuntimeError('boom'), RuntimeError('boom')", 0, 3, 6)
        self.assertIn('session:x', data[-1]['rows'])

    @unittest.skip(LATER)
    def test_its_work_is_owed(self):
        self.told_and_gone(700)
        first, later = self.passes(17, 50)
        row, = self.ended(first)
        self.assertIsNone(row['alarm'])
        row, = self.ended(later)
        self.assertEqual(self.reason(row), 'no-outcome')
        self.assertIn('loader700', row['label'])

    @unittest.skip(LATER)
    def test_an_outcome_closes_it(self):
        self.told_and_gone(700)
        row, = self.ended(self.passes(17)[0])
        r = self.cli_run('inventory', 'outcome', row['id'], '--result', 'redone', '--evidence', 'commit 1234abc of the loader')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data, = self.passes(50)
        self.assertEqual(self.ended(data), [])
        self.assertEqual([(c['result'], c['said_by_claim']) for c in data['closed']], [('redone', True)])

    @unittest.skip(LATER)
    def test_twelve_cleaned_by_hand_leave_their_trace(self):
        self.told_and_gone(*range(700, 712))
        rows = self.ended(self.passes(17)[0])
        self.assertEqual(len(rows), 12)
        self.assertTrue(all(r['label'] and r['started'] and 'launched_by' in r for r in rows))

    @unittest.skip(LATER)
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
        for root in (self.proc, self.jobs, self.cli, self.projects, self.cloud_state_dir, os.path.join(self.tmp, 'app'),
                     self.env['SUPERVISOR_LOCK_HOME']):
            for folder, _, names in os.walk(root):
                for name in names:
                    path = os.path.join(folder, name)
                    if os.path.isfile(path):
                        with open(path, 'rb') as fh:
                            out[path] = fh.read()
        return out

    def test_ten_passes_with_everything_in_alarm(self):
        self.hang(90)
        self.supervisor_did([(90, 0.1, 'Edit', {'file_path': '/x'}), (89, None, 'mcp__tool__ask', {})])
        before = self.machine()
        self.passes(*range(0, 100, 10))
        self.assertEqual(self.machine(), before)
        self.assertIsNone(self.child_proc.poll())

    def test_shadow_writes_down_and_tells_nobody(self):
        self.set_config(mode='shadow')
        self.hang()
        self.passes(0, 3, 14, 25, 50)
        self.assertEqual(self.notified(), '')
        self.assertEqual(self.said(51), [None])
        would = self.cli_run('inventory', '--would').stdout
        for party in ('supervisor', 'owner'):          # the task that wakes supervisors as a party is LATER
            self.assertIn(party, would)

    def test_off_is_what_the_toolkit_ships(self):      # design D9; shadow is set on one machine
        with open(REPO_ROOT / 'global/config/supervision.json') as fh:
            self.assertEqual(json.load(fh)['inventory']['mode'], 'off')

    def test_off_does_nothing(self):
        self.set_config(mode='off')
        self.assertEqual(self.passes(0), [None])
        self.assertFalse(os.path.exists(self.memory_file()))


if __name__ == '__main__':
    unittest.main()
