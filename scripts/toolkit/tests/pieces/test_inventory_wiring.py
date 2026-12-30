"""Who hears the supervision inventory and how: the timer, the watcher, the end of a turn, the task that wakes supervisors,
the desktop of the owner and the command."""
import json
import os
import subprocess

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_inventory_sources as base

PAUSE = str(REPO_ROOT / 'global/scripts/project-pause')


class WiringBase(base.InventoryBase):
    def leftover(self, pid=700):
        self.add_proc(pid, 1, ['python3', f'loader{pid}.py'], age=60, cwd=self.repo_dir)

    def rows_file(self):
        return os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'inventory', 'rows.json')

    def signals(self, **kw):
        return [l for l in self.watch(**dict({'timeout': '1'}, **kw)) if l.startswith('UNACCOUNTED')]

    def stop_hook(self, session):
        r = subprocess.run([base.stalls_base.sys.executable if hasattr(base.stalls_base, 'sys') else 'python3',
                            str(REPO_ROOT / 'global/scripts/supervisor-lock'), 'hook'],
                           input=json.dumps({'hook_event_name': 'Stop', 'session_id': session, 'cwd': self.repo_dir}),
                           capture_output=True, text=True, env=self.env, timeout=60, cwd=self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def shift(self, minutes):
        """Every time the inventory wrote, moved into the past: as if `minutes` had gone by since."""
        with open(self.rows_file()) as fh:
            data = json.load(fh)

        def back(value):
            if isinstance(value, dict):
                return {k: back(v) for k, v in value.items()}
            if isinstance(value, list):
                return [back(v) for v in value]
            return value - minutes * 60 if isinstance(value, (int, float)) and value > 10 ** 9 else value
        with open(self.rows_file(), 'w') as fh:
            json.dump(back(data), fh)

    def listing(self, *args):
        return json.loads(self.cli_run('inventory', '--json', '--dir', self.repo_dir, *args).stdout)


class TimerTest(WiringBase):
    def test_the_watchdog_makes_a_pass(self):
        self.cli_run('watchdog')
        with open(self.rows_file()) as fh:
            self.assertIn('session:local_a', json.load(fh)['rows'])

    def test_a_pass_that_breaks_does_not_break_the_watchdog(self):
        self.write(os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'inventory'), 'a file where the folder goes')
        plain = self.cli_run('watchdog')
        self.assertNotIn('Traceback', plain.stderr)
        self.assertIn('INVENTORY-FAILED', plain.stdout)


class WatcherTest(WiringBase):
    def test_it_was_true_before_the_watcher_started(self):
        self.leftover()
        self.passes(-13, -10, 0)
        line, = self.signals()
        self.assertIn('loader700', line)
        self.assertEqual(self.signals(), [])            # the same rows inside the interval

    def test_one_line_for_many(self):
        for n in range(30):
            self.leftover(700 + n)
        self.passes(-13, -10, 0)
        line, = self.signals()
        self.assertIn('30', line)
        self.assertLess(len(line), 700)
        self.assertEqual(sum(1 for r in self.listing()['rows'] if r['kind'] == 'process'), 30)

    def test_due_between_two_passes(self):
        self.main_transcript([(13, 0.1, 'Edit', {'file_path': '/x/a.py'}), (12.8, None, 'mcp__tool__ask', {'q': 'x'})])
        self.passes(0)
        self.main_transcript([(15, 0.1, 'Edit', {'file_path': '/x/a.py'}), (14.8, None, 'mcp__tool__ask', {'q': 'x'})])
        self.shift(2)
        line, = self.signals()
        self.assertIn('local_a', line)

    def test_it_advanced_in_between(self):
        self.main_transcript([(13, 0.1, 'Edit', {'file_path': '/x/a.py'}), (12.8, None, 'mcp__tool__ask', {'q': 'x'})])
        self.passes(0)
        self.shift(2)
        self.main_transcript([(1, 0.1, 'Edit', {'file_path': '/x/b.py'}), (0.8, None, 'mcp__tool__ask', {'q': 'x'})])
        self.assertEqual(self.signals(), [])

    def test_one_of_many_watchers_makes_the_pass(self):
        self.leftover()
        self.passes(0)
        self.shift(5)
        made = self.py('''
            import concurrent.futures as cf
            from supervisor.inventory import run, tell
            real, count = run.one_pass, []
            run.one_pass = lambda *a, **k: (count.append(1), real(*a, **k))[1]
            with cf.ThreadPoolExecutor(10) as pool:
                list(pool.map(lambda _: tell.signal({'key': %r}, 'local_sup'), range(10)))
            result = len(count)
            ''' % self.key)
        self.assertEqual(made, 1)

    def test_the_inventory_stopped(self):
        self.passes(0)
        self.shift(31)
        with open(self.rows_file()) as fh:
            data = json.load(fh)
        self.write(self.rows_file(), json.dumps(data))
        os.chmod(os.path.dirname(self.rows_file()), 0o500)          # and no watcher can make a pass either
        self.addCleanup(os.chmod, os.path.dirname(self.rows_file()), 0o700)
        line, = self.signals()
        self.assertIn('inventory', line)

    def test_it_never_ran(self):
        self.write(os.path.join(self.env['SUPERVISOR_LOCK_HOME'], 'inventory'), 'a file where the folder goes')
        line, = self.signals()
        self.assertIn('inventory', line)

    def test_a_paused_project_is_listed_and_silent(self):
        self.leftover()
        self.passes(-13, -10)
        self.py('''
            from supervisor import providers
            providers.pause_of('/')
            providers._PAUSE[0].write_marker(%r, 'orden') if hasattr(providers._PAUSE[0], 'write_marker') else None
            result = None
            ''' % self.repo_dir)
        rows = self.passes(60, before='''
            from supervisor import providers
            providers.pause_of = lambda path: {'since': 1}
            ''')[0]['rows']
        row = self.one(rows, 'process')
        self.assertEqual((self.reason(row), row['tell']), ('no-owner', []))
        self.assertEqual(self.notified(), '')

    def test_a_fallback_episode_and_a_standby_machine_are_silent(self):
        self.leftover()
        for quiet in ('providers.fallback_of = lambda *a, **k: {"mode": "fallback"}', 'providers.machine_standby = lambda: True'):
            rows = self.passes(0, 3, 60, before=f'from supervisor import providers\n{quiet}\n')[-1]['rows']
            self.assertEqual(self.one(rows, 'process')['tell'], [], quiet)
        self.assertEqual(self.notified(), '')


class EndOfTurnTest(WiringBase):
    def test_the_session_that_launched_it(self):
        self.add_proc(700, 1, ['python3', 'loader.py'], age=1200, cwd=self.repo_dir)
        self.carries(700, 'cli-a')
        self.main_transcript([(1, 0.1, 'Edit', {'file_path': '/x/a.py'}), (0.5, None, 'Bash', 'ls')])
        self.passes(0)
        self.assertIn('loader.py', self.stop_hook('cli-a'))
        self.assertNotIn('loader.py', self.stop_hook('cli-a'))      # held once

    def test_the_supervisor(self):
        self.leftover()
        self.passes(-13, -10, 0)
        self.assertIn('loader700', self.stop_hook('cli-sup'))


class WakeTest(WiringBase):
    def items(self):
        return self.py('''
            from supervisor import unattended
            result = [[k, [i for i, _ in items]] for k, _, items in unattended.unattended_supervisors(NOW)]
            ''')

    def test_a_supervisor_that_does_not_act(self):
        self.leftover()
        self.passes(-25, -22, 0)
        (key, ids), = self.items()
        self.assertEqual(key, self.key)
        self.assertTrue(ids[0].startswith('inventory:process:700-'), ids)

    def test_a_supervisor_that_only_looks_alive(self):
        self.supervisor_did([(20, 0.1, 'Edit', {'file_path': '/x/a.py'}), (19.5, None, 'mcp__tool__ask', {'q': 'x'})])
        self.leftover()
        self.passes(-3, 0)
        (_, ids), = self.items()
        self.assertEqual({i.split(':')[1] for i in ids}, {'session', 'process'})

    def test_busy_is_no_excuse_for_one_in_alarm(self):
        self.supervisor_did([(20, 0.1, 'Edit', {'file_path': '/x/a.py'}), (19.5, None, 'mcp__tool__ask', {'q': 'x'})])
        path = os.path.join(self.cli, f'{self.sup_pid}.json')
        with open(path) as fh:
            rec = json.load(fh)
        self.write(path, json.dumps(dict(rec, status='busy')))
        self.passes(0)
        out = self.cli_run('revive').stdout
        self.assertNotIn('BUSY local_sup', out)
        self.assertIn('local_sup', out)


class OwnerTest(WiringBase):
    def test_one_notice_for_all_and_once_a_day(self):
        for pid in (700, 701, 702):
            self.leftover(pid)
        self.passes(0, 3, 46, 56, 66)
        self.assertEqual(len(self.notified().splitlines()), 1, self.notified())
        self.assertIn('3', self.notified())
        self.passes(46 + 24 * 60 + 5)
        self.assertEqual(len(self.notified().splitlines()), 2)

    def test_two_projects_without_a_supervisor(self):
        self.assertEqual(self.cli_run('release', '--dir', self.repo_dir, '--session', 'local_sup', '--verdict', 'X').returncode, 0)
        other = self.mkdir('other')
        subprocess.run(['git', 'init', '-q', other], check=True, env=self.env)
        self.leftover()
        self.add_proc(800, 1, ['python3', 'far.py'], age=60, cwd=other)
        self.passes(0, 3, 30)
        self.assertEqual(self.notified(), '')
        self.passes(46)
        self.assertEqual(len(self.notified().splitlines()), 1)

    def test_a_desktop_that_refuses(self):
        self.leftover()
        self.set_notifier(1)
        self.passes(0, 3, 46)
        self.assertFalse(self.one(self.listing_rows(), 'process')['told'].get('owner'))
        self.set_notifier(0)
        self.passes(56)
        self.assertTrue(self.one(self.listing_rows(), 'process')['told'].get('owner'))

    def listing_rows(self):
        return {r['id']: r for r in self.listing()['rows']}

    def test_a_dialog_is_never_told_to_the_owner(self):
        self.main_transcript([(400, 0.1, 'Edit', {'file_path': '/x/a.py'}), (399, None, 'AskUserQuestion', {'questions': []})])
        row = self.one(self.passes(0, 10)[-1]['rows'], 'session')
        self.assertNotIn('owner', row['tell'])
        self.assertIn('supervisor', row['tell'])


class BackstopTest(WiringBase):
    def test_the_review_solved_it(self):
        self.running(101, 'python3 export.py', age=60)
        self.passes(0, 10, 20)
        self.end(101)
        rows = self.passes(30)[0]['rows']
        self.assertEqual([r for r in rows.values() if r['id'].startswith('command:101')], [])
        self.assertEqual(self.notified(), '')

    def test_the_review_never_spoke(self):
        self.running(101, 'python3 export.py', age=60)
        early, late = (next(r for r in d['rows'].values() if r['id'].startswith('command:101'))
                       for d in self.passes(0, 25, 45)[1:])
        self.assertEqual((self.reason(early), early['tell']), ('overdue', []))
        self.assertIn('supervisor', late['tell'])


class CommandTest(WiringBase):
    def row_id(self):
        return next(r['id'] for r in self.listing()['rows'] if r['kind'] == 'process')

    def keep(self, minutes=60, session='local_sup', reason='the nightly import of the catalogue, ends by itself'):
        until = self.py(f'import datetime; result = datetime.datetime.fromtimestamp(NOW + {minutes} * 60).isoformat()')
        return self.cli_run('inventory', 'keep', self.row_id(), '--session', session, '--until', until, '--reason', reason)

    def test_the_listing_has_everything_and_when_it_was_true(self):
        self.leftover()
        self.agent('good', [(1, 0.1, 'Write', {'file_path': '/x/b.py'}), (0.2, None, 'Read', {'file_path': '/x'})])
        self.containers(self.stack(self.mkdir('demo/x')))
        self.add_job(state='queued')
        self.passes(0)
        data = self.listing('--all')
        self.assertLessEqual({'session', 'supervisor', 'helper', 'process', 'container', 'job'}, {r['kind'] for r in data['rows']})
        self.assertAlmostEqual(data['at'], self.now, delta=2)
        self.assertIn('skipped', data)
        text = self.cli_run('inventory', '--dir', self.repo_dir).stdout
        for r in self.listing()['rows']:
            self.assertIn(r['id'].split(':', 1)[1][:8], text)

    def test_the_listing_changes_nothing(self):
        self.leftover()
        self.passes(0)
        with open(self.rows_file()) as fh:
            before = fh.read()
        self.cli_run('inventory', '--all')
        with open(self.rows_file()) as fh:
            self.assertEqual(fh.read(), before)

    def test_the_command_that_removes_it(self):
        self.leftover()
        folder = self.mkdir('demo/x')
        self.containers(self.stack(folder))
        self.passes(0)
        ends = {r['kind']: r.get('ends_with') for r in self.listing()['rows']}
        self.assertEqual(ends['process'], 'kill 700')
        self.assertEqual(ends['container'], f'docker compose --project-directory {folder} stop')
        self.assertIsNone(ends['session'])

    def test_two_extensions_at_most(self):
        self.add_proc(700, 1, ['python3', 'spin.py'], age=30, cwd=self.repo_dir)
        self.set_cpu(700, 10)
        self.passes(0)
        self.assertEqual(self.keep(60).returncode, 0)
        self.set_cpu(700, 600)
        self.assertIsNone(self.one(self.passes(5)[0]['rows'], 'process')['alarm'])
        self.assertEqual(self.keep(90).returncode, 0)
        self.set_cpu(700, 1200)
        self.passes(10)
        self.assertNotEqual(self.keep(110).returncode, 0)

    def test_extended_and_still_nothing(self):
        self.leftover()
        self.passes(0)
        self.assertEqual(self.keep(60).returncode, 0)
        self.passes(5)
        self.assertNotEqual(self.keep(90).returncode, 0)

    def test_extensions_that_are_refused(self):
        self.leftover()
        self.passes(0)
        self.assertNotEqual(self.keep(60, reason='sigue').returncode, 0)
        self.assertNotEqual(self.keep(600).returncode, 0)
        self.assertNotEqual(self.keep(60, session='local_a').returncode, 0)
        self.containers(code=1)
        self.passes(3)
        r = self.cli_run('inventory', 'keep', 'source:containers', '--session', 'local_sup', '--until', '2099-01-01T00:00',
                         '--reason', 'the engine is being updated this afternoon')
        self.assertNotEqual(r.returncode, 0)

    def test_only_the_machine_exempts_without_a_term(self):
        self.containers({'ID': 'c0ffee03', 'Names': 'loose', 'Image': 'redis'})
        rule = {'inventory': {'standing': [{'match': 'loose', 'reason': 'the cache of the owner'}]}}
        self.write(os.path.join(self.repo_dir, '.claude', 'toolkit-override', 'supervision.json'), json.dumps(rule))
        self.assertEqual(self.reason(self.one(self.rows(), 'container')), 'no-owner')
        self.set_config(mode='on', standing=rule['inventory']['standing'])
        row = self.one(self.rows(), 'container')
        self.assertEqual((self.reason(row), row['standing']), (None, 'the cache of the owner'))

    def test_an_outcome_needs_evidence(self):
        self.leftover()
        self.passes(0)
        r = self.cli_run('inventory', 'outcome', self.row_id(), '--result', 'redone', '--evidence', 'ok')
        self.assertNotEqual(r.returncode, 0)


if __name__ == '__main__':
    import unittest
    unittest.main()
