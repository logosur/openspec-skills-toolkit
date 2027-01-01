"""The title of a session that carries a mission: project, role and mission (H3)."""
import json
import unittest

from scripts.toolkit.tests.pieces import test_supervisor_lock as base

LOADER = '''import importlib.util, sys
from importlib.machinery import SourceFileLoader
loader = SourceFileLoader('supervisor_lock', sys.argv[1])
spec = importlib.util.spec_from_loader('supervisor_lock', loader)
lock = importlib.util.module_from_spec(spec)
loader.exec_module(lock)
missions = lock._module('missions')
'''


class MissionTitleTest(base.TitlesBase):
    def setUp(self):
        super().setUp()
        self.take_lock()
        self.key = json.loads(self.run_cli('status', '--dir', self.repo_dir, '--json').stdout)['key']

    def mission(self, carrier, goal='export of invoices', kind='feature', closed=False):
        code = LOADER + f'''
rec = missions.open_({self.key!r}, goal={goal!r}, source={{'kind': 'order', 'ref': 'message'}}, finish=['integration'],
                     kind={kind!r}, owner='root')
missions.update({self.key!r}, rec['id'], lambda r: missions.set_carrier(r, 'session', {carrier!r}))
if {closed!r}:
    missions.update({self.key!r}, rec['id'], lambda r: r.update(state='closed'))
'''
        self.python(code)

    def renames(self):
        self.api()
        r = self.run_cli('titles')
        self.assertEqual(r.returncode, 0, r.stderr)
        return [line for line in r.stdout.splitlines() if line.startswith('RENAME ')]

    def of(self, local):
        return [line for line in self.renames() if line.split()[1] == local]

    def test_one_rename_with_project_role_and_mission(self):
        self.record('local_exp', 'fix things')
        self.mission('local_exp')
        self.assertEqual(self.of('local_exp'), ['RENAME local_exp mission «fix things» -> «demo · funcionalidad · export of invoices»'])

    def test_none_for_a_session_he_titled(self):
        self.record('local_exp', 'my own name', titleSource='user')
        self.mission('local_exp')
        self.assertEqual(self.of('local_exp'), [])

    def test_a_child_with_a_mission_gets_one_title_not_two(self):
        self.record('local_exp', 'fix things', spawnedFrom={'sessionId': 'local_sup'})
        self.mission('local_exp', kind='support')
        self.assertEqual(self.of('local_exp'), ['RENAME local_exp mission «fix things» -> «demo · apoyo · export of invoices»'])

    def test_a_title_that_already_says_it(self):
        self.record('local_exp', 'demo · consulta · why is it slow')
        self.mission('local_exp', goal='why is it slow', kind='answer')
        self.assertEqual(self.of('local_exp'), [])

    def test_a_closed_mission_renames_nothing(self):
        self.record('local_exp', 'fix things')
        self.mission('local_exp', closed=True)
        self.assertEqual(self.of('local_exp'), [])

    def test_a_supervisor_he_titled_is_left_alone(self):
        self.record('local_sup', 'the boss', titleSource='user')
        self.assertEqual(self.of('local_sup'), [])


if __name__ == '__main__':
    unittest.main()
