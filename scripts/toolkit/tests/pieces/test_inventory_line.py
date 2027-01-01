"""What the watcher of a supervisor and the end of its turn print from the inventory. Synthetic machine only."""
import sys
import types
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_work_role import library

library()
NOW = 1_800_000_000


def module(name):
    return __import__(f'_roles_under_test.{name}', fromlist=['_'])


class InventoryLineTest(unittest.TestCase):
    """The watcher and the end of a turn ask the inventory, which is not part of this change: a double stands for it."""

    def ask(self, mode='on', ended_s_ago=None, may_pass=True, broken=False):
        calls, now = [], NOW

        def notice(supervisor):
            if broken:
                raise OSError('broken')
            calls.append(('notice', supervisor))
            return 'UNACCOUNTED 1 not advancing'
        makers = {} if ended_s_ago is None else {'timer': {'end': now - ended_s_ago}}
        inventory = module('inventory')
        memory = types.SimpleNamespace(read=lambda: ({'makers': makers}, ''))
        with mock.patch.object(module('inventory.run'), 'notice', notice, create=True), \
                mock.patch.object(module('inventory.run'), 'mode', lambda: mode, create=True), \
                mock.patch.object(module('inventory.run'), 'one_pass', lambda maker: calls.append(maker), create=True), \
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


if __name__ == '__main__':
    unittest.main()
