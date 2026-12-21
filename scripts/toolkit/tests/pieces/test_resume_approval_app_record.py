"""Tests for a stopped session that has no process (change resume-cost-approval, group 9): its identity comes from the
desktop app's own record of it, so the question reaches the project's batch.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_resume_approval_app_record -v   (from the repository root)

After a reboot the CLI registry is empty: it names no session, no folder and no CLI id. The app keeps one record per
session (`local_<id>.json`, one copy per account folder). Everything here is synthetic and in a throwaway home.
"""
import json
import os
import subprocess

from scripts.toolkit.tests.pieces.test_resume_approval import HOUR, NOW
from scripts.toolkit.tests.pieces.test_resume_approval_batch import BatchHarness

import resume_batch as batches   # noqa: E402
import resume_cost as cost       # noqa: E402
import resume_ledger as ledger   # noqa: E402
from supervisor import stopped as stopped_mod   # noqa: E402

GIT = ['git', '-c', 'user.name=t', '-c', 'user.email=t@t']


class DeadSessionHarness(BatchHarness):

    def repo(self, name):
        """A real git repository of this name (so the supervision's project name for it is the folder's)."""
        path = self.project(name)
        if not os.path.isdir(os.path.join(path, '.git')):
            subprocess.run(['git', 'init', '-q', path], check=True)
            subprocess.run(GIT + ['commit', '-q', '--allow-empty', '-m', 'seed'], cwd=path, check=True,
                           capture_output=True)
        return path

    def worktree(self, name, branch):
        path = os.path.join(self.tmp, 'wt-' + branch)
        subprocess.run(GIT + ['worktree', 'add', '-q', '-b', branch, path], cwd=self.repo(name), check=True,
                       capture_output=True)
        return path

    def app_record(self, local, cli, cwd, title='a worker', copies=1, newer_cwd=None):
        """The app's record of a session, in `copies` account folders (the newest one wins)."""
        for n in range(copies):
            directory = os.path.join(self.dirs['app'], f'acct{n}', 'org')
            os.makedirs(directory, exist_ok=True)
            last = int(NOW * 1000) + n * 1000
            with open(os.path.join(directory, local + '.json'), 'w') as fh:
                json.dump({'sessionId': local, 'cliSessionId': cli, 'title': title, 'isArchived': False,
                           'cwd': newer_cwd if (newer_cwd and n == copies - 1) else cwd, 'lastActivityAt': last}, fh)

    def dead(self, cli, cwd, ctx=240000, model='claude-opus-5-5', title='a worker'):
        """A session whose process is gone: only its app record and its usage records (under its CLI id) remain."""
        local = 'local_' + cli
        self.app_record(local, cli, cwd, title=title)
        self.calls_file([self.call(cli, NOW - 3 * HOUR, ctx=ctx, model=model)])
        return local


class AppRecordTests(DeadSessionHarness):

    def test_a_dead_session_takes_its_cli_id_folder_and_title_from_the_app_record(self):
        repo = self.repo('proj-a')
        local = self.dead('cli-a1', repo, title='Supervision of proj-a')
        info = stopped_mod.stopped_info(local, rows=[], now=NOW)
        self.assertEqual(repo, info['cwd'])
        self.assertEqual([local, 'cli-a1'], info['ids'])
        self.assertEqual('Supervision of proj-a', info['title'])
        self.assertTrue(info['stopped'])

    def test_the_newest_copy_of_the_record_wins(self):
        repo, other = self.repo('proj-a'), self.repo('proj-b')
        self.app_record('local_cli-a2', 'cli-a2', other, copies=2, newer_cwd=repo)
        self.assertEqual(repo, stopped_mod.stopped_info('local_cli-a2', rows=[], now=NOW)['cwd'])

    def test_a_session_the_registry_knows_keeps_the_registry_row(self):
        repo = self.repo('proj-a')
        self.registry('cli-live', cwd=repo)
        self.app_record('local_cli-live', 'cli-other', os.path.join(self.tmp, 'elsewhere'))
        info = stopped_mod.stopped_info('local_cli-live', now=NOW)
        self.assertEqual(repo, info['cwd'])
        self.assertEqual(['local_cli-live', 'cli-live'], info['ids'])

    def test_a_dead_session_gets_its_real_estimate_and_activity_by_its_cli_id(self):
        repo = self.repo('proj-a')
        local = self.dead('cli-a3', repo, ctx=150000)
        self.calls_file([self.call('cli-a3', NOW - 2 * HOUR, ctx=170000, model='claude-opus-5-5', turn='t1'),
                         self.call('cli-a3', NOW - 2 * HOUR + 30, ctx=170000, model='claude-opus-5-5', turn='t1',
                                   out=500)])
        info = stopped_mod.stopped_info(local, rows=[], now=NOW)
        self.assertEqual(NOW - 2 * HOUR + 30, info['last_activity'])
        self.assertIn('idle', info['reasons'])
        est = cost.Estimator(now=NOW).estimate(local, info=info)
        self.assertFalse(est['unknown'])
        self.assertEqual(170000, est['context'])
        self.assertEqual('calls', est['source'])
        self.assertIsNotNone(est['typical'])
        self.assertEqual('proj-a', est['project'])

    def test_the_project_is_the_supervisions_for_a_worktree_too(self):
        repo = self.repo('proj-a')
        wt = self.worktree('proj-a', 'topic')
        for cli, cwd in (('cli-main', repo), ('cli-wt', wt)):
            local = self.dead(cli, cwd)
            info = stopped_mod.stopped_info(local, rows=[], now=NOW)
            self.assertEqual('proj-a', cost.Estimator(now=NOW).estimate(local, info=info)['project'])

    def test_a_removed_worktree_still_names_its_repository(self):
        repo = self.repo('proj-a')
        gone = os.path.join(repo, '.claude', 'worktrees', 'worktree-fix-20261201')
        local = self.dead('cli-gone', gone)
        info = stopped_mod.stopped_info(local, rows=[], now=NOW)
        self.assertEqual('proj-a', cost.Estimator(now=NOW).estimate(local, info=info)['project'])


class BatchOfDeadSessionsTests(DeadSessionHarness):

    def test_dead_sessions_of_one_repository_end_in_one_batch(self):
        repo = self.repo('proj-a')
        wt = self.worktree('proj-a', 'topic')
        targets = [self.dead('cli-s1', repo), self.dead('cli-s2', wt), self.dead('cli-s3', repo)]
        answer = self.admit('revive', targets, text='texto')
        self.assertEqual({'WAIT approval'}, {r['verdict'] for r in answer['results']})
        for target in targets:
            entry = ledger.pending()[target]
            self.assertEqual('proj-a', entry['project'])
            self.assertTrue(entry['cwd'])
        report = batches.sync(now=NOW)['batches']
        self.assertEqual(1, len(report))
        self.assertEqual('open', report[0]['status'])
        self.assertEqual(sorted(targets), report[0]['targets'])
        self.assertEqual(1, len(self.queue_items('proj-a')))

    def test_two_repositories_make_two_batches(self):
        a, b = self.repo('proj-a'), self.repo('proj-b')
        self.admit('revive', [self.dead('cli-x1', a), self.dead('cli-x2', b)])
        self.assertEqual({'proj-a', 'proj-b'}, {r['project'] for r in batches.sync(now=NOW)['batches']})

    def test_a_pending_entry_without_folder_or_project_is_completed_on_the_next_pass(self):
        repo = self.repo('proj-a')
        local = self.dead('cli-old', repo)
        ledger._write_json('pending.json', {local: {'target': local, 'project': None, 'cwd': None, 'source': 'revive',
                                                    'reasons': ['no-process'], 'title': None, 'text': 'texto',
                                                    'first_asked': '2026-12-21T03:00:00',
                                                    'last_asked': '2026-12-21T03:00:00', 'event': None,
                                                    'rule': 'tokens', 'estimate': {'tokens': 240000}}})
        report = batches.sync(now=NOW)['batches']
        self.assertEqual(['open'], [r['status'] for r in report])
        self.assertEqual(['proj-a'], [r['project'] for r in report])
        entry = ledger.pending()[local]
        self.assertEqual('proj-a', entry['project'])
        self.assertEqual(repo, entry['cwd'])
        self.assertEqual('texto', entry['text'])      # what the waker wrote is kept

    def test_a_session_that_cannot_be_placed_is_named_once_in_the_log_and_the_desktop(self):
        log = self.notifier()
        lost = 'local_cli-lost'
        self.calls_file([self.call('cli-lost', NOW - 3 * HOUR, ctx=240000, model='claude-opus-5-5')])   # no app record
        answer = self.admit('revive', [lost], text='texto')
        self.assertEqual('WAIT approval', self.verdict_of(answer, lost)['verdict'])
        first = batches.sync(now=NOW)['batches']
        self.assertEqual(['unresolved'], [r['status'] for r in first])
        self.assertEqual([lost], first[0]['targets'])
        for _ in range(3):                      # every tick of the watchdog
            batches.sync(now=NOW + 60)
        lines = self.notified(log)
        self.assertEqual(1, len(lines), lines)
        self.assertIn(lost, lines[0])
        with open(os.path.join(self.dirs['locks'], 'resume-approval.log')) as fh:
            self.assertIn(lost, fh.read())
        other = 'local_cli-other'
        self.calls_file([self.call('cli-other', NOW - 3 * HOUR, ctx=240000, model='claude-opus-5-5')])
        self.admit('revive', [other])
        batches.sync(now=NOW + 120)
        self.assertEqual(2, len(self.notified(log)))     # a new one is news; the first is not repeated
        self.assertNotIn(lost, self.notified(log)[1])

    def test_a_session_that_gets_placed_later_leaves_the_unresolved_list(self):
        log = self.notifier()
        repo = self.repo('proj-a')
        local = 'local_cli-late'
        self.calls_file([self.call('cli-late', NOW - 3 * HOUR, ctx=240000, model='claude-opus-5-5')])
        self.admit('revive', [local])
        self.assertEqual(['unresolved'], [r['status'] for r in batches.sync(now=NOW)['batches']])
        self.app_record(local, 'cli-late', repo)           # the app writes its record
        report = batches.sync(now=NOW + 60)['batches']
        self.assertEqual(['open'], [r['status'] for r in report])
