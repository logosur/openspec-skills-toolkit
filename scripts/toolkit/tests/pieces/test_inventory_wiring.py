"""The command `supervisor-lock inventory` and the shape of its rows, which other code reads. It only reads.

The timer, the watcher and the end of a turn hear the inventory with the pass that remembers: they are not here yet."""
import json
import os
import subprocess
import sys

from scripts.toolkit.tests.pieces import test_inventory_sources as base
from scripts.toolkit.paths import REPO_ROOT

COMMAND = str(REPO_ROOT / 'global/scripts/supervisor-lock')
KEYS = {'format', 'row', 'project', 'app_session', 'cli_session', 'pid', 'pid_started', 'reason', 'since', 'last_step',
        'open_order', 'watcher', 'limit_until', 'background', 'told'}


class CommandTest(base.SessionWorld):
    def inventory(self, *args, env=None, cwd=None):
        return subprocess.run([sys.executable, COMMAND, 'inventory', *args], capture_output=True, text=True, timeout=120,
                              env=dict(self.env, **(env or {})), cwd=cwd or self.tmp)

    def rows(self, *args, **kw):
        result = self.inventory('--json', *args, **kw)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def hung(self, *args):
        return self.rows('--hung', *args)

    def freeze_supervisor(self):
        self.supervisor_did([(30, 0, 'Read', {'file_path': '/x'}), (25, None, 'Bash', 'cat /dev/stdin')])
        self.add_wait(99002, self.sup_pid, 'cat /dev/stdin', age=1500, cwd=self.repo_dir)

    def files(self):
        found = {}
        for folder in (self.env['SUPERVISOR_LOCK_HOME'], self.env['SUPERVISOR_PROJECTS_DIR'], self.cli,
                       os.path.join(self.tmp, 'app'), self.home):
            for top, _, names in os.walk(folder):
                for name in names:
                    path = os.path.join(top, name)
                    found[path] = os.stat(path).st_mtime_ns
        return found

    def test_nothing_hung_is_an_empty_list(self):
        self.add_watcher()
        self.assertEqual(self.hung(), [])

    def test_a_hung_supervisor_is_one_row_of_format_one(self):             # V-27
        self.freeze_supervisor()
        row, = self.hung()
        self.assertEqual(set(row), KEYS)
        self.assertEqual((row['format'], row['row'], row['project'], row['app_session'], row['cli_session'], row['pid']),
                         (1, 'session:local_sup', self.repo_dir, 'local_sup', 'cli-sup', self.sup_pid))
        self.assertTrue(row['pid_started'])
        # a Bash order that reads and still runs keeps the turn open: it is quiet after 14 minutes
        self.assertEqual((row['reason'], row['open_order']['kind'], row['open_order']['has_process']),
                         ('quiet', 'Bash', True))
        self.assertIsInstance(row['since'], int)
        self.assertIsInstance(row['last_step']['at'], int)
        self.assertIsInstance(row['open_order']['since'], int)
        self.assertEqual((row['watcher'], row['limit_until'], row['told']), (None, None, []))
        self.assertEqual([b['label'] for b in row['background']], ['cat /dev/stdin'])

    def test_a_supervisor_waiting_for_its_test_is_not_hung(self):           # V-34
        self.supervisor_did([(40, 0, 'Read', {'file_path': '/x'}), (30, None, 'Bash', 'make test')])
        self.add_wait(99003, self.sup_pid, 'make test', age=1800, cwd=self.repo_dir)
        self.assertEqual(self.hung(), [])

    def test_a_supervisor_without_a_watcher(self):                          # V-32
        self.supervisor_did([(20, None, 'text', 'done')])
        row, = self.hung()
        self.assertEqual((row['reason'], row['background']), ('no-watcher', []))

    def test_only_supervisors_are_hung_and_a_project_lists_its_sessions(self):
        self.add_watcher()
        self.write(os.path.join(self.folder(), 'cli-a.jsonl'), self.records([(40, None, 'Bash', 'make build')]))
        self.assertEqual(self.hung(), [])
        rows = {r['row']: r for r in self.rows('--project', self.repo_dir)}
        self.assertEqual({k: (r['alarm'], r['reason']) for k, r in rows.items()},
                         {'session:local_a': (True, 'quiet'), 'session:local_sup': (False, None)})
        self.assertEqual(set(rows['session:local_a']), KEYS | {'alarm'})
        self.assertIsNone(rows['session:local_sup']['since'])

    def test_a_worktree_names_its_project_and_another_project_has_no_rows(self):
        tree = os.path.join(self.tmp, 'tree')
        subprocess.run(['git', 'worktree', 'add', '-q', tree], cwd=self.repo_dir, check=True, capture_output=True,
                       env=self.env)
        self.assertEqual({r['row'] for r in self.rows('--project', tree)}, {'session:local_a', 'session:local_sup'})
        self.assertEqual(self.rows('--project', self.mkdir('elsewhere')), [])

    def test_it_only_reads(self):                                           # V-62
        self.freeze_supervisor()
        before = self.files()
        self.hung()
        self.rows('--project', self.repo_dir)
        self.inventory('--all')
        self.assertEqual(self.files(), before)

    def test_a_system_that_cannot_be_read_is_no_answer(self):               # V-13
        result = self.inventory('--hung', '--json', env={'SUPERVISOR_PROC_ROOT': os.path.join(self.tmp, 'nowhere')})
        self.assertEqual((result.returncode, result.stdout), (1, ''))
        self.assertIn('processes', result.stderr)

    def test_the_listing_says_what_it_does_not_look_at(self):              # V-02
        self.freeze_supervisor()
        result = self.inventory('--all')
        self.assertEqual(result.returncode, 0, result.stderr)
        for word in ('session:local_sup', 'session:local_a', 'quiet', 'Not looked at', 'helpers'):
            self.assertIn(word, result.stdout)
