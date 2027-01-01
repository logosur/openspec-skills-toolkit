"""The root sees the whole project (change supervision-hierarchy, H5; MODIFIED subproject-membership).

`demo-repo` declares the subprojects `app-web` and `marketing`. The root is the owner of the `main` lock: its census,
its closable list and its backlog cover every scope, and a scoped view stays as it was.
"""
import json
import os
import unittest

from scripts.toolkit.tests.pieces import test_supervisor_lock as base
from scripts.toolkit.tests.pieces.test_supervisor_lock import ENTRY, LOADER  # noqa: F401


class Root(base.SubprojectSessionsBase):
    def setUp(self):
        super().setUp()
        self.acquire('main', 'local_root')
        self.session('local_root')
        self.marketing = os.path.join(self.repo_path, 'marketing')

    def lines(self, *args):
        r = self.run_cli(*args, '--dir', self.repo_path)
        self.assertIn(r.returncode, (0, 6, 7), r.stderr)
        return {line.split(' | ')[0]: line.split(' | ')[1] for line in r.stdout.splitlines()
                if line.startswith('local_')}

    def open_lines(self, scope='main'):
        r = self.run_cli('open', '--dir', self.repo_path, '--subproject', scope)
        self.assertIn(r.returncode, (0, 6), r.stderr)
        return [line.split(' | ') for line in r.stdout.splitlines() if line.startswith('OPEN ')]

    def closable(self, scope='main'):
        r = self.run_cli('closable', '--dir', self.repo_path, '--subproject', scope, '--json')
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        data = json.loads(r.stdout)
        return sorted(e['id'] for e in data['closable'])

    def change(self, slug, tasks=('1.1 a task',)):
        folder = os.path.join(self.repo_path, 'openspec', 'changes', slug)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'tasks.md'), 'w') as fh:
            fh.write(''.join(f'- [ ] {t}\n' for t in tasks))

    def work(self, scope='main', kind='work'):
        out = self.run_cli('backlog', '--dir', self.repo_path, '--subproject', scope, '--json').stdout
        return sorted(i['id'] for i in json.loads(out)[kind])

    def released(self, scope, owner, mailbox=None):
        closed = os.path.join(self.home, '.claude', 'supervisor', 'closed')
        os.makedirs(closed, exist_ok=True)
        key = f'{self.base["key"]}--{scope}'
        with open(os.path.join(closed, key + '.json'), 'w') as fh:
            fh.write(json.dumps({'key': key, 'session': owner, 'mailbox': mailbox, 'subproject': scope,
                                 'time': '2020-01-01T00:00:00+00:00', 'verdict': 'x'}) + '\n')


class CensusTest(Root):
    def test_a_scope_with_no_lock_is_listed_and_judged_like_main(self):
        self.session('local_idle', self.marketing)
        self.session('local_main_worker')
        listed = self.lines('sessions')
        self.assertEqual(listed['local_idle'], 'subproject=marketing')
        self.assertEqual(listed['local_main_worker'], 'subproject=main')
        self.assertEqual({r[0][len('OPEN '):]: r[1] for r in self.open_lines()},
                         {'local_idle': 'subproject=marketing', 'local_main_worker': 'subproject=main'})
        self.assertEqual(self.closable(), ['local_idle', 'local_main_worker'])

    def test_a_scoped_view_stays_as_it_was(self):
        self.session('local_idle', self.marketing)
        self.session('local_main_worker')
        r = self.run_cli('sessions', '--dir', self.repo_path, '--subproject', 'marketing')
        self.assertEqual([line.split(' | ')[0] for line in r.stdout.splitlines()], ['local_idle'])
        self.assertNotIn('subproject=', r.stdout)
        self.assertEqual([r[0] for r in self.open_lines('marketing')], ['OPEN local_idle'])
        self.assertTrue(self.open_lines('marketing')[0][1].startswith('live='))
        self.assertEqual(self.closable('marketing'), ['local_idle'])

    def test_the_supervisor_of_a_released_lock_is_listed(self):
        self.released('marketing', 'local_old_mkt')
        self.session('local_old_mkt', self.marketing)
        self.assertEqual(self.lines('sessions')['local_old_mkt'], 'subproject=marketing')

    def test_the_root_lists_the_supervisor_and_helpers_of_a_live_scope_and_closes_none(self):
        self.acquire('marketing', 'local_mkt_sup')
        r = self.run_cli('beat', '--dir', self.repo_path, '--session', 'local_mkt_sup', '--subproject', 'marketing',
                         '--mailbox', 'local_mkt_box', '--closer', 'local_mkt_closer')
        self.assertEqual(r.returncode, 0, r.stderr)
        for local in ('local_mkt_sup', 'local_mkt_box', 'local_mkt_closer', 'local_mkt_worker'):
            self.session(local, self.marketing)
        self.assertLessEqual({'local_mkt_sup', 'local_mkt_box', 'local_mkt_closer'}, set(self.lines('sessions')))
        self.assertEqual(self.closable(), ['local_mkt_worker'])

    def test_a_helper_of_a_scope_that_no_lock_registers_is_not_taken_for_work(self):
        self.session('local_mkt_ask', self.marketing, title='Preguntas de la supervisión de demo-repo · marketing')
        self.assertEqual(self.closable(), [])

    def test_a_hold_of_a_scope_parks_the_session_for_the_root_too(self):
        self.acquire('marketing', 'local_mkt_sup')
        self.session('local_mkt_worker', self.marketing)
        r = self.run_cli('hold', '--dir', self.repo_path, '--subproject', 'marketing', '--session', 'local_mkt_sup',
                         '--target', 'local_mkt_worker', '--reason', 'A documented rule keeps this one open')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.closable(), [])

    def test_a_hold_of_the_root_parks_it_for_the_scope(self):
        self.session('local_idle', self.marketing)
        r = self.run_cli('hold', '--dir', self.repo_path, '--session', 'local_root', '--target', 'local_idle',
                         '--reason', 'A documented rule keeps this one open', '--subproject', 'main')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.closable('marketing'), [])

    def test_another_project_is_never_listed(self):
        other = self.repo('other-repo')
        self.session('local_other', other)
        self.assertNotIn('local_other', self.lines('sessions'))
        self.assertNotIn('local_other', self.closable())

    def test_a_busy_session_of_a_scope_is_somebody_working(self):
        self.change('marketing-launch')
        self.session('local_mkt_worker', self.marketing, status='busy', updated=2 ** 42)
        lock = os.path.join(self.home, '.claude', 'supervisor', 'locks', self.base['key'] + '.json')
        r = self.module_run(f"""
import json
lock = load('supervisor_lock')
owner = json.load(open({lock!r}))
print(json.dumps(lock._module('backlog').idle_block(owner, 'local_root', {{'background_tasks': []}})))
""")
        self.assertEqual((r.returncode, json.loads(r.stdout)), (0, ''), r.stderr)


class BacklogTest(Root):
    def setUp(self):
        super().setUp()
        self.configure({'demo-repo': {
            'app-web': self.declaration(['app'], changes=['app-web-*']),
            'marketing': self.declaration(['marketing'], changes=['marketing-*']),
        }})
        for slug in ('app-web-ui', 'marketing-launch', 'shared-foundations'):
            self.change(slug)

    def park(self, scope, session, change):
        return self.run_cli('backlog', '--dir', self.repo_path, '--subproject', scope, '--session', session, '--park',
                            change, '--as', 'tercero', '--why', 'depende de un tercero que todavía no ha respondido')

    def test_the_root_lists_every_change_and_a_scope_its_own(self):
        self.assertEqual(self.work(), ['app-web-ui', 'marketing-launch', 'shared-foundations'])
        self.assertEqual(self.work('marketing'), ['marketing-launch'])

    def test_what_a_scope_parked_is_parked_for_the_root(self):
        self.acquire('marketing', 'local_mkt_sup')
        self.assertEqual(self.park('marketing', 'local_mkt_sup', 'marketing-launch').returncode, 0)   # nothing left
        self.assertEqual(self.work(), ['app-web-ui', 'shared-foundations'])
        self.assertEqual(self.work(kind='parked'), ['marketing-launch'])

    def test_the_root_parks_a_change_of_a_scope(self):
        r = self.park('main', 'local_root', 'app-web-ui')
        self.assertEqual(r.returncode, 7, r.stderr)   # the other two are still work
        self.assertEqual(self.work(), ['marketing-launch', 'shared-foundations'])
        self.assertEqual(self.work(kind='parked'), ['app-web-ui'])


if __name__ == '__main__':
    unittest.main()
