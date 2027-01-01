"""What the watcher of a supervisor and the end of its turn print from the inventory. Synthetic machine only."""
import json
import os
import sys
import textwrap
import time
import types
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces import test_inventory_pass as world
from scripts.toolkit.tests.pieces.test_work_role import library

library()
NOW = 1_800_000_000


def module(name):
    return __import__(f'_roles_under_test.{name}', fromlist=['_'])


class InventoryLineTest(unittest.TestCase):
    """The watcher and the end of a turn ask the inventory, which is not part of this change: a double stands for it."""

    def ask(self, mode='on', ended_s_ago=None, may_pass=True, broken=False):
        calls, now = [], NOW

        def notice(supervisor, now=None, said=None):
            if broken:
                raise OSError('broken')
            calls.append(('notice', supervisor))
            return 'UNACCOUNTED 1 not advancing'
        makers = {} if ended_s_ago is None else {'timer': {'end': now - ended_s_ago}}
        inventory = module('inventory')
        memory = types.SimpleNamespace(read=lambda: ({'makers': makers}, ''))
        with mock.patch.object(module('accounting'), 'make_pass', calls.append), \
                mock.patch.object(module('inventory.run'), 'notice', notice, create=True), \
                mock.patch.object(module('inventory.run'), 'mode', lambda: mode, create=True), \
                mock.patch.object(inventory, 'memory', memory, create=True), \
                mock.patch.dict(sys.modules, {inventory.__name__ + '.memory': memory}), \
                mock.patch.object(module('util'), 'hook_log'):
            said = module('accounting').line('local_a', may_pass=may_pass, now=now)
        return said, calls

    def test_nothing_while_the_inventory_is_off(self):
        self.assertEqual(self.ask(mode='off'), (None, []))

    def test_a_watcher_makes_a_pass_only_when_none_is_recent(self):
        self.assertEqual(self.ask()[1], ['watcher', ('notice', 'local_a')])
        self.assertEqual(self.ask(ended_s_ago=11 * 60)[1], ['watcher', ('notice', 'local_a')])
        self.assertEqual(self.ask(ended_s_ago=5 * 60)[1], [('notice', 'local_a')])
        self.assertEqual(self.ask(may_pass=False)[1], [('notice', 'local_a')])

    def test_a_broken_inventory_breaks_nothing(self):
        self.assertIsNone(self.ask(broken=True)[0])


class RealInventoryTest(world.PassBase):
    """The same calls against the inventory itself, on its synthetic machine."""

    def test_the_watcher_line_makes_its_pass_and_is_given_once(self):
        self.hang()
        first, second = self.py(textwrap.dedent("""
            from supervisor import accounting
            result = [accounting.line('local_sup', now=NOW), accounting.line('local_sup', now=NOW + 60)]
            """))
        self.assertTrue(first.startswith('UNACCOUNTED 1 not advancing: session:local_a'), first)
        self.assertIsNone(second)

    def test_the_armed_watcher_prints_it(self):
        self.hang()
        out = self.cli_run('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--timeout', '20', '--interval', '0.2').stdout
        self.assertIn('UNACCOUNTED 1 not advancing: session:local_a', out)

    def line(self, minutes, events=()):
        return self.py(textwrap.dedent("""
            from supervisor import accounting
            result = accounting.line('local_sup', now=NOW + %d * 60, events=%r)
            """ % (minutes, list(events))))

    def test_what_another_signal_says_in_the_same_poll_is_not_said_twice(self):
        self.hang()
        self.assertIsNone(self.line(0, ['HUNG local_a idle_s=900']))
        self.assertIsNone(self.line(5))
        self.assertTrue(self.line(130))                      # still hung when its time to repeat comes

    def test_what_the_watcher_said_before_is_not_said_twice(self):
        self.hang()
        self.assertIsNone(self.py(textwrap.dedent("""
            from supervisor import accounting, lock, wakes
            key, = [o['key'] for o in lock.all_lock_files() if o['session_id'] == 'local_sup']
            wakes.record(key, 'local_sup', NOW - 900, NOW - 600, ['TASKOVERDUE local_a 1 tarea(s)'])
            result = accounting.line('local_sup', now=NOW)
            """)))

    def test_a_signal_about_something_else_silences_nothing(self):
        self.hang()
        line = self.line(0, ['TURN local_a 1->2', 'HUNG local_other idle_s=900'])
        self.assertIn('session:local_a', line)

    def test_the_end_of_a_turn_makes_no_pass_of_its_own(self):
        self.hang()
        self.assertIsNone(self.py(textwrap.dedent("""
            from supervisor import accounting
            result = accounting.line('local_sup', may_pass=False)
            """)))

    def test_the_timer_makes_a_remembered_pass_and_the_rows_are_read(self):
        self.hang()
        found = self.py(textwrap.dedent("""
            from supervisor.recovery import facts, run
            from supervisor.inventory import memory
            said = run.timer_pass()
            result = [said, sorted(memory.read()[0]['makers']), facts.Machine().rows(), facts.Machine().rows(%r)]
            """ % self.repo_dir))
        said, makers, hung, everyone = found
        self.assertEqual((said, makers), ([], ['timer']))
        self.assertIsInstance(hung, list)
        self.assertTrue(any(row['app_session'] == 'local_a' for row in everyone), everyone)

    def test_a_pass_that_hangs_does_not_stop_the_ones_that_follow(self):
        self.hang()
        found = self.py(textwrap.dedent("""
            import fcntl, os, time
            from supervisor.inventory import memory, run
            os.makedirs(memory.folder(), exist_ok=True)
            where = os.path.join(memory.folder(), 'inventory.lock')
            memory.LOCK_WAIT_S = 0.2
            hung = open(where, 'a')                      # another pass that never ends keeps the lock
            fcntl.flock(hung, fcntl.LOCK_EX)
            young = run.one_pass(NOW)
            os.utime(where, (time.time() - memory.STUCK_S - 5,) * 2)
            old = run.one_pass(NOW + 60)
            result = [young is None, sorted((old or {}).get('makers', {}))]
            """))
        self.assertEqual(found, [True, ['timer']])

    def test_a_pass_whose_lock_was_taken_away_writes_nothing(self):
        found = self.py(textwrap.dedent("""
            import os
            from supervisor.inventory import memory
            with memory.locked():
                memory.write(dict(memory.empty(), would=['kept']))
                os.unlink(os.path.join(memory.folder(), 'inventory.lock'))      # a later pass took it over
                memory.write(dict(memory.empty(), would=['stale']))
            result = memory.read()[0]['would']
            """))
        self.assertEqual(found, ['kept'])

    def typed(self, minutes):
        """A message of the developer in the transcript of the hung session, `minutes` ago."""
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - minutes * 60))
        with open(os.path.join(self.folder(), 'cli-a.jsonl'), 'a') as fh:
            fh.write(json.dumps({'type': 'user', 'timestamp': stamp, 'promptSource': 'typed', 'origin': {'kind': 'human'},
                                 'message': {'role': 'user', 'content': 'go on with it'}}) + chr(10))

    def test_no_alarm_is_raised_about_a_session_he_is_writing_in(self):
        for minutes, expected in ((19, False), (25, True)):
            with self.subTest(minutes=minutes):
                self.hang(40)
                path = os.path.join(self.folder(), 'cli-a.jsonl')
                with open(path) as fh:
                    before = fh.read()
                with open(path, 'w') as fh:
                    fh.write('')
                self.typed(minutes)
                with open(path) as fh:
                    first = fh.read()
                with open(path, 'w') as fh:
                    fh.write(first + before)
                held = self.py(textwrap.dedent("""
                    from supervisor.inventory import run
                    row = run.one_pass(NOW)['rows'].get('session:local_a') or {}
                    result = [bool(row.get('alarm')), row.get('held')]
                    """))
                self.assertEqual(held[0] and 'owner_present' not in held[1], expected, held)


if __name__ == '__main__':
    unittest.main()
