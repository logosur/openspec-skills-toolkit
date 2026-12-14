"""Focused tests for the state-keyed 30-minute throttle of backlog.idle_block.

Every run uses a throwaway HOME (see test_supervisor_lock.Base). `test_supervisor_lock` is imported as a module so
unittest discovery does not collect its test classes twice.
"""
import json
import os
import unittest
from datetime import datetime, timezone

from scripts.toolkit.tests.pieces import test_supervisor_lock as sl


class IdleBlockBase(sl.TitlesBase):
    def setUp(self):
        super().setUp()
        self.cli = self.mkdir('cli-sessions')
        self.env.update(SUPERVISOR_SESSIONS_DIR=self.cli, SUPERVISOR_SELFTEST_NO_REPORT='1')
        self.take_lock()
        self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup', '--phase', 'F6')
        self.record('local_sup', 'Supervisora de demo', cliSessionId='cli-sup')
        self.key = json.loads(self.run_cli('status', '--dir', self.repo_dir, '--json').stdout)['key']
        self.stamp = os.path.join(self.home, '.claude', 'supervisor', 'backlog', self.key + '.idle-blocked')
        self.wait_task = {'id': 'w1', 'type': 'shell', 'status': 'running',
                          'command': '~/.claude/scripts/supervisor-lock wait --owner local_sup --timeout 600'}

    def set_tasks(self, slug, open_tasks=(), done_tasks=()):
        folder = os.path.join(self.repo_dir, 'openspec', 'changes', slug)
        os.makedirs(folder, exist_ok=True)
        lines = [f'- [x] {t}' for t in done_tasks] + [f'- [ ] {t}' for t in open_tasks]
        with open(os.path.join(folder, 'tasks.md'), 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(lines) + ('\n' if lines else ''))

    def run_idle_steps(self, steps):
        """Run `backlog.idle_block(owner, 'local_sup', payload, now=now)` for each step in one interpreter.

        Each step is a dict with `now` and optional `tasks` ({slug: (open_list, done_list)}) and `busy` (bool).
        """
        out = self.python(sl.LOADER + f'''
import json, os
lock = load('supervisor_lock')
bl = lock._module('backlog')
owner = lock._module('lock').Store().read({self.key!r})
repo = {self.repo_dir!r}
cli_dir = {self.cli!r}
payload = {{'background_tasks': [{self.wait_task!r}]}}
results = []
for step in {steps!r}:
    for slug, pair in (step.get('tasks') or {{}}).items():
        open_t, done_t = pair
        folder = os.path.join(repo, 'openspec', 'changes', slug)
        os.makedirs(folder, exist_ok=True)
        lines = [f'- [x] {{t}}' for t in done_t] + [f'- [ ] {{t}}' for t in open_t]
        with open(os.path.join(folder, 'tasks.md'), 'w', encoding='utf-8') as fh:
            fh.write('\\n'.join(lines) + ('\\n' if lines else ''))
    worker = os.path.join(cli_dir, 'worker.json')
    if step.get('busy') is True:
        with open(worker, 'w', encoding='utf-8') as fh:
            json.dump({{'pid': os.getpid(), 'cwd': repo, 'hostSessionId': 'local_worker', 'status': 'busy',
                       'updatedAt': int(step['now'] * 1000), 'statusUpdatedAt': int(step['now'] * 1000)}}, fh)
    elif step.get('busy') is False and os.path.exists(worker):
        os.remove(worker)
    results.append(bl.idle_block(owner, 'local_sup', payload, now=step['now']))
print(json.dumps(results))
''')
        return json.loads(out)


class IdleBlockThrottleTest(IdleBlockBase):
    def test_same_state_inside_30_min_passes_even_if_task_wording_changes(self):
        t0 = 10_000.0
        reasons = self.run_idle_steps([
            {'now': t0, 'tasks': {'alpha': (['first task', 'second task'], []), 'beta': (['only task'], [])}},
            {'now': t0 + 1, 'tasks': {}},
            {'now': t0 + 1799, 'tasks': {}},
            # same open changes and same open counts per change, only wording changed -> still identical state
            {'now': t0 + 1799.5, 'tasks': {'alpha': (['reworded one', 'reworded two'], [])}},
        ])
        self.assertIn('no trabaja nadie', reasons[0])
        self.assertIn('2 change(s)', reasons[0])
        self.assertEqual(reasons[1:], ['', '', ''])

    def test_after_30_min_blocks_and_resets_the_30_min_window(self):
        t0 = 10_000.0
        reasons = self.run_idle_steps([
            {'now': t0, 'tasks': {'alpha': (['first task', 'second task'], [])}},
            {'now': t0 + 1799},
            {'now': t0 + 1800},
            {'now': t0 + 1801},   # right after the second block: must not fire every turn
            {'now': t0 + 3599},
            {'now': t0 + 3600},
        ])
        self.assertIn('no trabaja nadie', reasons[0])
        self.assertEqual(reasons[1], '')
        self.assertIn('no trabaja nadie', reasons[2])
        self.assertEqual(reasons[3], '')
        self.assertEqual(reasons[4], '')
        self.assertIn('no trabaja nadie', reasons[5])

    def test_changed_open_task_count_blocks_at_once(self):
        t0 = 10_000.0
        reasons = self.run_idle_steps([
            {'now': t0, 'tasks': {'alpha': (['t1', 't2'], [])}},
            {'now': t0 + 30},
            {'now': t0 + 60, 'tasks': {'alpha': (['t2'], ['t1'])}},   # 2 -> 1 open tasks
            {'now': t0 + 61},
            {'now': t0 + 120, 'tasks': {'alpha': (['t2', 't3', 't4'], ['t1'])}},   # 1 -> 3 open tasks
            {'now': t0 + 121},
        ])
        self.assertIn('no trabaja nadie', reasons[0])
        self.assertEqual(reasons[1], '')
        self.assertIn('no trabaja nadie', reasons[2])
        self.assertEqual(reasons[3], '')
        self.assertIn('no trabaja nadie', reasons[4])
        self.assertEqual(reasons[5], '')

    def test_added_or_removed_open_change_blocks_at_once(self):
        t0 = 10_000.0
        reasons = self.run_idle_steps([
            {'now': t0, 'tasks': {'alpha': (['t1', 't2'], [])}},
            {'now': t0 + 60, 'tasks': {'beta': (['b1'], [])}},          # new open change added
            {'now': t0 + 61},
            {'now': t0 + 120, 'tasks': {'beta': ([], ['b1'])}},         # beta completed, alpha still open
            {'now': t0 + 121},
        ])
        self.assertIn('no trabaja nadie', reasons[0])
        self.assertIn('2 change(s)', reasons[1])
        self.assertEqual(reasons[2], '')
        self.assertIn('1 change(s)', reasons[3])
        self.assertEqual(reasons[4], '')

    def test_emptying_work_and_reopening_same_state_inside_30_min_blocks_at_once(self):
        t0 = 10_000.0
        reasons = self.run_idle_steps([
            {'now': t0, 'tasks': {'alpha': (['t1', 't2'], [])}},
            {'now': t0 + 60, 'tasks': {'alpha': ([], ['t1', 't2'])}},   # no open work
            {'now': t0 + 120, 'tasks': {'alpha': (['t1', 't2'], [])}},  # same {alpha: 2} reappears
            {'now': t0 + 121},
        ])
        self.assertIn('no trabaja nadie', reasons[0])
        self.assertEqual(reasons[1], '')
        self.assertIn('no trabaja nadie', reasons[2])
        self.assertEqual(reasons[3], '')

    def test_busy_worker_on_changed_state_does_not_consume_the_block(self):
        t0 = 10_000.0
        reasons = self.run_idle_steps([
            {'now': t0, 'tasks': {'alpha': (['t1', 't2'], [])}},
            {'now': t0 + 60, 'tasks': {'alpha': (['t2'], ['t1'])}, 'busy': True},
            {'now': t0 + 120, 'busy': False},
            {'now': t0 + 121},
        ])
        self.assertIn('no trabaja nadie', reasons[0])
        self.assertEqual(reasons[1], '')
        self.assertIn('no trabaja nadie', reasons[2])
        self.assertEqual(reasons[3], '')

    def test_legacy_empty_and_corrupt_stamps_recover_cleanly(self):
        t0 = 10_000.0
        self.set_tasks('alpha', open_tasks=['t1'])
        os.makedirs(os.path.dirname(self.stamp), exist_ok=True)
        for raw in ('', '{not json', json.dumps({'at': t0, 'state': {'alpha': True}})):
            with self.subTest(raw=raw):
                with open(self.stamp, 'w', encoding='utf-8') as fh:
                    fh.write(raw)
                reasons = self.run_idle_steps([{'now': t0 + 10}, {'now': t0 + 20}])
                self.assertIn('no trabaja nadie', reasons[0])
                self.assertEqual(reasons[1], '')


class IdleBlockHookEndToEndTest(IdleBlockBase):
    def stop(self, transcript=None):
        payload = {'hook_event_name': 'Stop', 'session_id': 'cli-sup', 'cwd': self.repo_dir,
                   'last_assistant_message': 'En espera, no parada.', 'background_tasks': [self.wait_task]}
        if transcript is not None:
            payload['transcript_path'] = transcript
        r = self.run_cli('hook', stdin=json.dumps(payload))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        return json.loads(r.stdout)['reason'] if r.stdout.strip() else ''

    def read_stamp(self):
        with open(self.stamp, encoding='utf-8') as fh:
            return json.load(fh)

    def test_stop_hook_throttles_same_state_reblocks_after_30_min_and_on_change(self):
        self.set_tasks('alpha', open_tasks=['t1', 't2'])
        self.assertIn('no trabaja nadie', self.stop())
        saved = self.read_stamp()
        self.assertEqual(saved['state'], {'alpha': 2})

        # same state inside 30 min passes
        self.assertEqual(self.stop(), '')

        # 31 min passed -> blocks again and refreshes timestamp so the next turn passes
        saved['at'] -= 31 * 60
        with open(self.stamp, 'w', encoding='utf-8') as fh:
            json.dump(saved, fh)
        self.assertIn('no trabaja nadie', self.stop())
        refreshed = self.read_stamp()
        self.assertGreater(refreshed['at'], saved['at'])
        self.assertEqual(self.stop(), '')

        # state change inside 30 min -> blocks at once, then passes on repeat
        self.set_tasks('alpha', open_tasks=['t1', 't2', 't3'])
        self.assertIn('no trabaja nadie', self.stop())
        self.assertEqual(self.read_stamp()['state'], {'alpha': 3})
        self.assertEqual(self.stop(), '')

    def test_unanswered_developer_message_block_is_untouched(self):
        self.set_tasks('alpha', open_tasks=['t1'])
        self.assertIn('no trabaja nadie', self.stop())
        self.assertEqual(self.stop(), '')
        transcript = os.path.join(self.tmp, 'dev.jsonl')
        ts = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
        with open(transcript, 'w', encoding='utf-8') as fh:
            fh.write(json.dumps({'type': 'user', 'timestamp': ts, 'uuid': 'u-dev-1', 'origin': {'kind': 'human'},
                                 'message': {'role': 'user', 'content': 'Explica qué falta para publicar'}}) + '\n')
        reason = self.stop(transcript=transcript)
        self.assertIn('el desarrollador te ha escrito', reason)
        self.assertIn('Explica qué falta para publicar', reason)


if __name__ == '__main__':
    unittest.main()
