"""Tests for `supervisor-lock wake-next` (lib/supervisor/wake_next.py, lib/supervisor/wake_budget.py).

The held sessions of an ended fallback episode are handed out one per call that the cold-wake budget grants. Everything is
synthetic: a throwaway HOME, app records and CLI records of a throwaway repository, a `held-<episode>.jsonl` journal and a
fake heavy-job whose `wake-admit` grants as many targets as the test allows; no session is ever woken.
"""
import json
import os
import sys
import unittest

# The safety defaults of the suite (scripts/toolkit/tests/__init__.py) also apply when this file runs as a loose script.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.tests.pieces.test_supervisor_lock import ApiErrorBase, LOADER  # noqa: E402

FAKE_HEAVY_JOB = '''#!/usr/bin/env python3
import json, os, sys
calls, allow = os.environ['FAKE_WAKE_LOG'], os.environ['FAKE_WAKE_ALLOW']
args = sys.argv[1:]
with open(calls, 'a') as fh:
    fh.write(' '.join(args) + '\\n')
if args[:1] != ['wake-admit']:
    sys.exit(2)
targets = args[args.index('--target') + 1:]
targets = [t for t in targets if not t.startswith('--')]
try:
    left = int(open(allow).read())
except (OSError, ValueError):
    left = 0
results = []
for target in targets:
    if left > 0:
        left -= 1
        results.append({'target': target, 'verdict': 'GRANT', 'reason': 'ok'})
    else:
        results.append({'target': target, 'verdict': 'WAIT', 'reason': 'budget'})
with open(allow, 'w') as fh:
    fh.write(str(left))
done = all(r['verdict'] == 'GRANT' for r in results)
print(json.dumps({'enabled': True, 'source': args[args.index('--source') + 1], 'results': results, 'all_granted': done}))
sys.exit(0 if done else 75)
'''


class WakeNextBase(ApiErrorBase):
    EPISODE = 4

    def setUp(self):
        super().setUp()
        self.state_dir = os.path.join(self.home, '.claude', 'state', 'fallback-mode')
        os.makedirs(self.state_dir, exist_ok=True)
        self.calls = os.path.join(self.tmp, 'wake-calls.log')
        self.allow = os.path.join(self.tmp, 'wake-allow')
        self.fake = os.path.join(self.tmp, 'fake-heavy-job')
        with open(self.fake, 'w') as fh:
            fh.write(FAKE_HEAVY_JOB)
        os.chmod(self.fake, 0o755)
        self.env.update(FALLBACK_MODE_HOME=self.state_dir, FAKE_WAKE_LOG=self.calls, FAKE_WAKE_ALLOW=self.allow)
        self.repo_dir = self.repo('proj')
        self.end_episode()

    def grants(self, n):
        with open(self.allow, 'w') as fh:
            fh.write(str(n))

    def budget_on(self):
        self.env['SUPERVISOR_WAKE_BUDGET'] = self.fake

    def end_episode(self, active=False):
        key = self.python(LOADER + f'''
lock = load('supervisor_lock')
print(lock._module('projects').resolve({self.repo_dir!r})['key'])
''').strip()
        folder = os.path.join(self.home, '.claude', 'supervisor', 'fallback')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, key + '.json'), 'w') as fh:
            json.dump({'active': active, 'episode': self.EPISODE}, fh)

    def held(self, *sessions):
        with open(os.path.join(self.state_dir, f'held-{self.EPISODE}.jsonl'), 'w') as fh:
            for n, session in enumerate(sessions):
                fh.write(json.dumps({'session_id': session, 'time': 100 + n, 'prompt': 'synthetic notice'}) + '\n')

    def cold(self, local):
        self.session(local, 'cli-' + local, self.repo_dir, 'proj · ' + local, [], live=False)

    def alive(self, local):
        self.session(local, 'cli-' + local, self.repo_dir, 'proj · ' + local, [], live=True)

    def wake_next(self, *extra):
        r = self.run_cli('wake-next', '--project', self.repo_dir, *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def log(self):
        try:
            with open(self.calls) as fh:
                return [line.strip() for line in fh]
        except OSError:
            return []


class WakeNextTest(WakeNextBase):
    def test_one_by_one_across_windows_a_live_one_is_skipped_and_none_closes(self):
        self.cold('local_a')
        self.alive('local_b')
        self.cold('local_c')
        self.cold('local_d')
        self.held('local_a', 'local_b', 'local_c', 'local_d')
        self.budget_on()
        self.grants(1)
        first = self.wake_next()
        self.assertTrue(first.startswith('SEND local_a | '), first)
        self.assertIn('TEXT: ', first)
        self.assertNotIn('synthetic notice', first, 'what a held notice said is data and is never forwarded')
        second = self.wake_next()   # the window's grant is spent
        self.assertTrue(second.startswith('WAIT budget'), second)
        self.assertEqual(self.wake_next().split()[0], 'WAIT', 'asking again in the same window changes nothing')
        self.grants(1)   # the next window
        self.assertTrue(self.wake_next().startswith('SEND local_c | '), 'local_b is alive: settled, skipped')
        self.grants(1)
        self.assertTrue(self.wake_next().startswith('SEND local_d | '))
        self.grants(5)
        last = self.wake_next()
        self.assertTrue(last.startswith('NONE'), last)
        self.assertIn('sent=3 alive=1', last)
        self.assertEqual(self.log().count('wake-admit --source wake-next --target local_a --json'), 1)

    def test_a_leftover_helper_is_not_handed_out_where_its_role_is_off(self):
        self.cold('local_closer')
        self.cold('local_reports')
        self.cold('local_a')
        self.held('local_closer', 'local_reports', 'local_a')
        locks = os.path.join(self.home, '.claude', 'supervisor', 'locks')
        os.makedirs(locks, exist_ok=True)
        with open(os.path.join(locks, 'demo.json'), 'w') as fh:
            json.dump({'key': 'demo', 'project': 'demo', 'session_id': 'local_sup', 'closer': 'local_closer',
                       'reports': 'local_reports'}, fh)
        self.env.update(TOOLKIT_MACHINE_RAM_GIB='15.3', TOOLKIT_MACHINE_THREADS='8')
        self.assertTrue(self.wake_next().startswith('SEND local_a | '))
        self.assertTrue(self.wake_next().startswith('NONE'))

    def test_one_left_asleep_by_his_order_is_not_handed_out(self):
        self.cold('local_quiet')
        self.cold('local_a')
        self.held('local_quiet', 'local_a')
        folder = os.path.join(self.repo_dir, '.claude', 'toolkit-override')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'supervision.json'), 'w') as fh:
            json.dump({'asleep': ['local_quiet']}, fh)
        self.assertTrue(self.wake_next().startswith('SEND local_a | '))
        self.assertTrue(self.wake_next().startswith('NONE'))

    def test_budget_off_hands_out_every_session_without_asking_anything(self):
        self.cold('local_a')
        self.cold('local_b')
        self.held('local_a', 'local_b')
        self.assertTrue(self.wake_next().startswith('SEND local_a | '))
        self.assertTrue(self.wake_next().startswith('SEND local_b | '))
        self.assertTrue(self.wake_next().startswith('NONE'))
        self.assertEqual(self.log(), [])

    def test_a_missing_heavy_job_is_the_same_as_off(self):
        self.cold('local_a')
        self.held('local_a')
        self.env['SUPERVISOR_WAKE_BUDGET'] = os.path.join(self.tmp, 'no-such-heavy-job')
        self.assertTrue(self.wake_next().startswith('SEND local_a | '))

    def test_a_heavy_job_that_does_not_know_the_command_is_the_same_as_off(self):
        self.cold('local_a')
        self.held('local_a')
        old = os.path.join(self.tmp, 'old-heavy-job')
        with open(old, 'w') as fh:
            fh.write('#!/bin/sh\necho "usage: heavy-job" >&2\nexit 2\n')
        os.chmod(old, 0o755)
        self.env['SUPERVISOR_WAKE_BUDGET'] = old
        self.assertTrue(self.wake_next().startswith('SEND local_a | '))
        self.assertIn('unusable (exit 2)', self.budget_log())

    def budget_log(self):
        try:
            with open(os.path.join(self.home, '.claude', 'supervisor', 'wake-budget.log')) as fh:
                return fh.read()
        except OSError:
            return ''

    def test_an_answer_the_client_cannot_use_fails_open_and_is_written_down(self):
        self.cold('local_a')
        self.cold('local_b')
        self.held('local_a', 'local_b')
        for number, (body, session) in enumerate((('exit 3', 'local_a'), ('echo "not json"; exit 0', 'local_b'))):
            broken = os.path.join(self.tmp, f'broken-heavy-job-{number}')
            with open(broken, 'w') as fh:
                fh.write(f'#!/bin/sh\n{body}\n')
            os.chmod(broken, 0o755)
            self.env['SUPERVISOR_WAKE_BUDGET'] = broken
            self.assertTrue(self.wake_next().startswith(f'SEND {session} | '), 'the wake is granted, not held back')
        log = self.budget_log()
        self.assertIn('unusable (exit 3): 1 target(s) of wake-next granted unasked', log)
        self.assertIn('unusable (an answer that is not JSON)', log)

    def test_a_budget_that_is_off_writes_no_unusable_line(self):
        self.cold('local_a')
        self.held('local_a')
        off = os.path.join(self.tmp, 'off-heavy-job')
        with open(off, 'w') as fh:
            fh.write('#!/bin/sh\necho \'{"enabled": false, "results": []}\'\nexit 0\n')
        os.chmod(off, 0o755)
        self.env['SUPERVISOR_WAKE_BUDGET'] = off
        self.assertTrue(self.wake_next().startswith('SEND local_a | '))
        self.assertEqual(self.budget_log(), '')

    def test_the_project_is_named_with_project_or_with_dir(self):
        self.cold('local_a')
        self.cold('local_b')
        self.held('local_a', 'local_b')
        by_project = self.wake_next()
        r = self.run_cli('wake-next', '--dir', self.repo_dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(by_project.startswith('SEND local_a | '), by_project)
        self.assertTrue(r.stdout.startswith('SEND local_b | '), r.stdout)   # the same project: the next held session

    def test_json_output_names_the_session_the_text_and_the_wait_reason(self):
        self.cold('local_a')
        self.held('local_a', 'local_a')
        self.budget_on()
        self.grants(0)
        waiting = json.loads(self.wake_next('--json'))
        self.assertEqual((waiting['status'], waiting['reason']), ('wait', 'budget'))
        self.grants(1)
        sent = json.loads(self.wake_next('--json'))
        self.assertEqual((sent['status'], sent['session'], sent['episode']), ('send', 'local_a', self.EPISODE))
        self.assertIn('2 avisos', sent['text'])

    def test_wait_flag_asks_again_inside_and_is_bounded(self):
        self.cold('local_a')
        self.held('local_a')
        self.budget_on()
        self.grants(0)
        self.env['SUPERVISOR_WAKE_BUDGET_TIMEOUT'] = '5'
        start = __import__('time').time()
        out = self.wake_next('--wait', '2')
        self.assertTrue(out.startswith('WAIT budget'), out)
        self.assertLess(__import__('time').time() - start, 30)
        self.assertGreaterEqual(len(self.log()), 2, 'it asked again while waiting')

    def test_nothing_is_handed_out_while_the_episode_runs_or_without_a_journal(self):
        self.cold('local_a')
        self.held('local_a')
        self.end_episode(active=True)
        self.assertTrue(self.wake_next().startswith('NONE'))
        self.end_episode(active=False)
        os.remove(os.path.join(self.state_dir, f'held-{self.EPISODE}.jsonl'))
        self.assertTrue(self.wake_next().startswith('NONE'))

    def test_a_held_session_with_no_record_left_is_gone(self):
        self.cold('local_a')
        self.held('local_ghost', 'local_a')
        out = self.wake_next()
        self.assertTrue(out.startswith('SEND local_a | '), out)
        self.assertTrue(self.wake_next().startswith('NONE'))

    def test_a_new_episode_forgets_what_the_last_one_handed_out(self):
        self.cold('local_a')
        self.held('local_a')
        self.assertTrue(self.wake_next().startswith('SEND local_a'))
        self.assertTrue(self.wake_next().startswith('NONE'))
        self.EPISODE = 5
        self.end_episode()
        self.held('local_a')
        self.assertTrue(self.wake_next().startswith('SEND local_a'))


class WakeNextApprovalTest(WakeNextBase):
    """5.4: a session whose resume would cost much waits for the developer's approval before `wake-next` hands it out."""

    def setUp(self):
        super().setUp()
        from scripts.toolkit.tests.pieces._fake_approval import FakeApproval
        self.approval = FakeApproval(self.tmp)
        self.env['SUPERVISOR_RESUME_APPROVAL'] = self.approval.path

    def test_an_expensive_session_waits_with_a_peek_and_its_text(self):
        self.cold('local_a')
        self.held('local_a')
        self.approval.verdicts({'local_a': ['WAIT approval', '400 000 tokens']})
        out = self.wake_next()
        self.assertTrue(out.startswith('WAIT approval'), out)
        call = self.approval.admits()[0]
        self.assertIn('--peek', call['args'])
        self.assertEqual('wake-next', call['args'][call['args'].index('--source') + 1])
        self.assertIn('episodio', call['texts'])
        self.approval.verdicts({})   # his yes came
        self.assertTrue(self.wake_next().startswith('SEND local_a | '))

    def test_a_session_waiting_for_approval_never_spends_a_grant_of_the_wake_budget(self):
        self.budget_on()
        self.grants(5)
        self.cold('local_a')
        self.held('local_a')
        self.approval.verdicts({'local_a': ['WAIT approval', '400 000 tokens']})
        self.assertTrue(self.wake_next().startswith('WAIT approval'))
        self.assertEqual([], self.log(), 'the budget was not asked for a wake he has not approved')
        self.approval.verdicts({})   # his yes came: now the budget is asked, once
        self.assertTrue(self.wake_next().startswith('SEND local_a | '))
        self.assertEqual(1, len(self.log()))

    def test_a_granted_wake_that_the_budget_defers_does_not_spend_the_approval(self):
        self.budget_on()
        self.grants(0)
        self.cold('local_a')
        self.held('local_a')
        self.assertTrue(self.wake_next().startswith('WAIT budget'))
        self.assertTrue(all('--peek' in call['args'] for call in self.approval.admits()), 'only looked: nothing spent')

    def test_a_refused_session_says_denied(self):
        self.cold('local_a')
        self.held('local_a')
        self.approval.verdicts({'local_a': ['DENIED', 'denied']})
        self.assertTrue(self.wake_next().startswith('WAIT denied'))

    def test_the_approval_off_asks_nothing(self):
        self.cold('local_a')
        self.held('local_a')
        self.env['SUPERVISOR_RESUME_APPROVAL'] = 'off'
        self.assertTrue(self.wake_next().startswith('SEND local_a | '))
        self.assertEqual([], self.approval.calls())


if __name__ == '__main__':
    unittest.main()
