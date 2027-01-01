"""H47: one row for each order of the developer, its state read from disk and accepted by somebody who did not write it."""
import json
import os
import time
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_mission_cmd import CommandBase
from scripts.toolkit.tests.pieces.test_work_role import library

WORDS = 'Export the invoices to a file I can send'


class OrderRowsTest(CommandBase):
    def said(self, text=WORDS, cli='cli-sup', typed=True):
        row = {'type': 'user', 'timestamp': '2026-03-04T10:00:00.000Z', 'message': {'role': 'user', 'content': text}}
        if typed:
            row['origin'] = {'kind': 'human'}
        folder = os.path.join(self.home, 'projects', 'demo')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, f'{cli}.jsonl'), 'a') as fh:
            fh.write(json.dumps(row) + '\n')

    def add(self, words=WORDS, code=0):
        return self.run_('order-add', '--words', words, '--dir', self.repo, code=code)

    def row(self):
        self.said()
        return self.add().split()[1]

    def listed(self, row):
        text = self.run_('orders', '--dir', self.repo)
        return next(line for line in text.splitlines() if line.startswith(row))

    def carried(self, row, slug='export-invoices', branch='feature/export', tree=None, source=None):
        tree = tree or self.tree
        self.git(self.repo, 'worktree', 'add', '-q', '-b', branch, tree)
        return self.open('--worktree', tree, '--branch', branch, slug=slug, source=source or f'order:{row}')

    def installed(self, commit):
        self.write(os.path.join(self.home, '.claude', 'toolkit'), 'installed.json', json.dumps({'toolkit_version': commit}))

    def head(self, ref='HEAD'):
        return self.git(self.repo, 'rev-parse', '--short=8', ref).strip()

    def test_only_words_he_typed_make_a_row_and_once(self):
        self.said(typed=False)
        self.add(code=3)
        row = self.row()
        self.assertEqual(self.add().split()[1], row)
        line = self.listed(row)
        for part in ('2026-03-04', '| nobody |', WORDS):
            self.assertIn(part, line)

    def test_the_state_is_read_from_disk_and_merged_is_not_installed(self):
        row, before = self.row(), self.head()
        made = self.carried(row)
        self.assertIn('| nobody |', self.listed(row))            # a record that nobody carries, with no spec
        self.flow(self.tree)
        self.assertIn('| specified |', self.listed(row))
        self.commit(self.tree, 'work')
        self.assertIn('| in a branch |', self.listed(row))
        self.assertIn(made['id'], self.listed(row))
        self.merge()
        self.installed(before)
        self.assertIn('| in a branch |', self.listed(row))
        self.installed(self.head())
        self.assertIn('| installed |', self.listed(row))
        self.installed('no-such-commit')
        self.assertNotIn('| installed |', self.listed(row))

    def test_the_author_does_not_accept_its_own_work(self):
        row = self.row()
        made = self.carried(row)
        library().missions.update(self.key, made['id'], lambda rec: library().missions.set_carrier(rec, 'session',
                                                                                                   'local_w'))
        self.commit(self.tree, 'work')
        for env in ({'CLAUDE_CODE_SESSION_ID': 'cli-w', 'CLAUDE_CODE_HOST_SESSION_ID': 'local_w'},
                    {'CLAUDE_CODE_SESSION_ID': '', 'CLAUDE_CODE_HOST_SESSION_ID': ''}):
            with mock.patch.dict(os.environ, env):
                self.run_('order-accept', row, '--dir', self.repo, code=3)
        self.assertNotIn('accepted', self.listed(row))
        self.run_('order-accept', row, '--dir', self.repo)
        self.assertIn('accepted by local_sup', self.listed(row))

    def test_the_host_of_the_subagent_that_wrote_it_does_not_accept_it(self):
        row = self.row()
        made = self.carried(row)
        library().missions.update(self.key, made['id'], lambda rec: library().missions.set_carrier(
            rec, 'subagent', 'toolu_1', host='cli-sup'))
        self.run_('order-accept', row, '--dir', self.repo, code=3)

    def test_the_same_words_in_two_missions_are_one_row(self):
        row = self.row()
        first = self.carried(row)
        second = self.carried(row, slug='other', branch='feature/other', tree=os.path.join(self.home, 'trees', 'other'),
                              source=f'order:{WORDS}')
        self.commit(self.tree, 'work')
        self.merge()
        self.installed(self.head())
        line = self.listed(row)
        self.assertIn(first['id'], line)
        self.assertIn(second['id'], line)
        self.assertIn('| in a branch |', line)                   # half of it is not it

    def test_an_order_without_a_row_and_a_record_that_cannot_be_read(self):
        made = self.open(source='order:message 7')
        self.assertIn(f'NO ROW {made["id"]}', self.run_('orders', '--dir', self.repo))
        row = self.row()
        folder = os.path.dirname(library().missions.path_of(self.key, made['id']))
        self.write(folder, 'm-bad00000.json', '{')
        self.assertIn('| not known |', self.listed(row))
        self.run_('order-accept', row, '--dir', self.repo, code=5)

    def test_an_order_parked_before_this_rule_is_carried_by_nobody(self):
        row = self.row()
        made = self.open(source=f'order:{row}')
        library().missions.update(self.key, made['id'], lambda rec: rec.update(state='parked'))
        self.assertIn('| nobody |', self.listed(row))


if __name__ == '__main__':
    unittest.main()
