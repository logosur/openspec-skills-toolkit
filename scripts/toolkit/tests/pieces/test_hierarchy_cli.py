"""The commands of the hierarchy from `supervisor-lock` itself (change supervision-hierarchy, H3, H4, H20, H22, H37)."""
import json
import os
import time

from scripts.toolkit.tests.pieces import test_supervisor_lock as base
from scripts.toolkit.tests.pieces.test_supervisor_lock import ENTRY, LOADER  # noqa: F401


class HierarchyCli(base.SubprojectSessionsBase):
    def setUp(self):
        super().setUp()
        self.acquire('main', 'local_root')
        self.session('local_root')
        self.env['CLAUDE_CODE_SESSION_ID'] = 'cli_local_root'

    def cmd(self, *args, code=0):
        r = self.run_cli(*args)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        return r.stdout + r.stderr

    def support(self, *extra, goal='tidy the readme'):
        said = self.cmd('mission', 'open', '--goal', goal, '--source', 'order:message 1', '--kind', 'support', '--finish',
                        'file:README.md', '--dir', self.repo_path, *extra)
        return next(line.split()[1] for line in said.splitlines() if line.startswith('OPENED'))

    def carried(self, local, *extra, **given):
        """A support mission that this session carries."""
        made = self.support(*extra, **given)
        folder = os.path.join(self.home, '.claude', 'supervisor', 'missions')
        path = next(os.path.join(at, name) for at, _, names in os.walk(folder) for name in names if name == f'{made}.json')
        with open(path) as fh:
            record = json.load(fh)
        record['carrier'] = {**(record.get('carrier') or {}), 'kind': 'session', 'id': local}
        with open(path, 'w') as fh:
            json.dump(record, fh)
        return made


class MissionTest(HierarchyCli):
    def test_it_opens_and_lists(self):
        made = self.support()
        self.assertIn(made, self.cmd('mission', 'list', '--dir', self.repo_path))

    def test_what_is_missing_exits_two_and_writes_nothing(self):
        said = self.cmd('mission', 'open', '--goal', 'x', '--source', 'order:m', '--kind', 'support', '--dir', self.repo_path, code=2)
        self.assertIn('finish', said)
        self.assertNotIn('M1', self.cmd('mission', 'list', '--dir', self.repo_path))

    def test_a_mission_that_is_not_there(self):
        self.cmd('mission', 'show', 'M99', '--dir', self.repo_path, code=2)


class AuditTest(HierarchyCli):
    def asleep(self, *entries):
        folder = os.path.join(self.repo_path, '.claude', 'toolkit-override')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'supervision.json'), 'w') as fh:
            json.dump({'asleep': list(entries)}, fh)

    def test_what_he_left_asleep_is_only_said(self):
        self.session('local_idle', os.path.join(self.repo_path, 'marketing'))
        self.session('local_other')
        self.assertIn('PROPOSE local_idle', self.cmd('mission', 'audit', '--dir', self.repo_path))
        self.asleep('marketing')
        said = self.cmd('mission', 'audit', '--dir', self.repo_path)
        self.assertNotIn('PROPOSE local_idle', said)
        self.assertEqual(said.count('LEFT OUT'), 1)
        self.assertIn('LEFT OUT marketing', said)
        self.assertIn('PROPOSE local_other', said)
        self.assertNotIn('NOT KNOWN', said)

    def test_the_lock_of_a_scope_asleep_is_not_a_finding(self):
        self.acquire('marketing', 'local_gone')
        self.asleep('marketing')
        self.assertNotIn('LOCK marketing', self.cmd('mission', 'audit', '--dir', self.repo_path))


class RoleTest(HierarchyCli):
    def role(self, session):
        return json.loads(self.cmd('role', '--session', session, '--json'))['in_project']

    def test_the_root_from_its_lock(self):
        self.assertEqual(self.role('local_root')['role'], 'root')
        self.assertIn('en el proyecto: root', self.cmd('role', '--session', 'local_root'))

    def test_who_carries_a_mission(self):
        self.session('local_w')
        made = self.carried('local_w')
        said = self.role('cli_local_w')
        self.assertEqual((said['role'], said['owner'], said['mission'], said['finish']),
                         ('support', 'root', made, ['file:README.md']))
        self.assertGreater(said['deadline'], time.strftime('%Y-%m-%d'))

    def test_a_session_nobody_gave_anything(self):
        self.session('local_w')
        self.assertEqual(self.role('local_w')['role'], 'none')


class SessionsTest(HierarchyCli):
    def rows(self):
        out = self.cmd('sessions', '--dir', self.repo_path)
        return {line.split(' | ')[0]: line for line in out.splitlines() if line.startswith('local_')}

    def test_the_five_columns_of_each_row(self):
        self.session('local_w')
        self.session('local_idle')
        made = self.carried('local_w')
        rows = self.rows()
        self.assertIn(' | role=root owner=- mission=- finish=- deadline=-', rows['local_root'])
        self.assertIn(f' | role=support owner=root mission={made} finish=file:README.md deadline=20', rows['local_w'])
        self.assertIn(' | role=none owner=- mission=-', rows['local_idle'])
        found = {row['id']: row for row in json.loads(self.cmd('sessions', '--dir', self.repo_path, '--json'))}
        self.assertEqual((found['local_w']['role'], found['local_w']['mission']), ('support', made))
        self.assertEqual(found['local_idle']['role'], 'none')

    def test_a_record_that_cannot_be_read_does_not_cost_the_listing(self):
        self.session('local_w')
        made = self.support()
        folder = os.path.join(self.home, '.claude', 'supervisor', 'missions')
        path = next(os.path.join(at, name) for at, _, names in os.walk(folder) for name in names if name == f'{made}.json')
        with open(path, 'w') as fh:
            fh.write('{')
        self.assertIn('role=unknown', self.rows()['local_w'])


class RootGateTest(HierarchyCli):
    def setUp(self):
        super().setUp()
        folder = os.path.join(self.home, '.claude', 'supervisor', 'root-gate')
        os.makedirs(folder, exist_ok=True)
        now = time.time()
        rows = [{'at': now - 30 * 3600, 'action': 'count', 'cls': 'inline', 'word': 'python3', 'sign': 'write'},
                {'at': now - 60, 'action': 'would-deny', 'cls': 'merge', 'word': 'git', 'sign': ''}]
        with open(os.path.join(folder, self.base['key'] + '.jsonl'), 'w') as fh:
            fh.write(''.join(json.dumps(row) + '\n' for row in rows))

    def test_the_report_of_a_period(self):
        said = self.cmd('root-gate', '--report', '--dir', self.repo_path)
        self.assertIn('would-deny merge: 1', said)
        self.assertNotIn('inline', said)
        self.assertIn('count inline: 1', self.cmd('root-gate', '--report', '--hours', '48', '--dir', self.repo_path))

    def test_by_itself_it_says_the_mode(self):
        self.assertIn('count', self.cmd('root-gate', '--dir', self.repo_path))
