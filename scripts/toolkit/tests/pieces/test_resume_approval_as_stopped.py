"""`resume-approval admit --as-stopped`: the question the recovery of a hung supervisor asks before it stops it (change
recover-hung-supervisor, task 2.2b, R9). Synthetic world of `test_resume_approval`: no real session is read or asked."""
import json
import os
import unittest

from scripts.toolkit.tests.pieces.test_resume_approval import (HOUR, NOW, Harness, cost, iso, ledger)

LARGE, SMALL = 300000, 40000


class AsStoppedTest(Harness):
    def in_turn(self, cli, ctx, idle_s=600, status='busy'):
        """A live session in a turn whose last call is `idle_s` old."""
        self.registry(cli, status=status)
        path = self.transcript(cli, [{'type': 'assistant', 'timestamp': iso(NOW - idle_s),
                                      'message': {'model': 'claude-sonnet-5-5', 'usage': {'input_tokens': ctx}}}],
                               mtime=NOW - idle_s)
        self.calls_file([self.call(cli, NOW - idle_s, ctx=ctx)])
        return f'local_{cli}', path

    def ask(self, target, as_stopped=True, peek=True):
        return self.verdict_of(ledger.admit('revive', [target], now=NOW, peek=peek, as_stopped=as_stopped), target)

    def state(self, name):
        try:
            with open(os.path.join(self.dirs['piece'], name)) as fh:
                return json.load(fh)
        except OSError:
            return None

    def test_a_supervisor_in_a_turn_is_asked_as_if_its_process_had_ended(self):
        target, _ = self.in_turn('cli-hung', LARGE)
        self.assertEqual(self.ask(target, as_stopped=False)['reason'], 'not-stopped')
        row = self.ask(target)
        self.assertEqual((row['verdict'], row['cold_tokens']), (ledger.WAIT, LARGE))

    def test_a_cheap_one_is_let_through_by_the_rule(self):
        target, _ = self.in_turn('cli-small', SMALL)
        self.assertEqual(self.ask(target)['verdict'], ledger.BELOW)

    def test_the_question_leaves_nothing_in_his_batch_and_takes_nothing_out(self):
        target, _ = self.in_turn('cli-hung', LARGE)
        self.ask(target)
        self.assertEqual(self.state('pending.json'), {})
        self.ask(target, peek=False)                                  # a real question files it
        self.assertIn(target, self.state('pending.json'))
        ledger.record_decision(target, 'approve', estimate={'tokens': LARGE}, at=NOW - 60)
        self.assertEqual(self.ask(target)['verdict'], ledger.GRANT)
        self.assertIn(target, self.state('pending.json'))

    def test_an_approval_is_not_spent_by_looking(self):
        target, _ = self.in_turn('cli-hung', LARGE)
        ledger.record_decision(target, 'approve', estimate={'tokens': LARGE}, at=NOW - 60)
        for _ in range(2):
            self.assertEqual(self.ask(target)['reason'], 'approval')
        self.assertIsNone(self.state('approvals.json')[0]['spent_at'])

    def test_his_refusal_newer_than_its_last_stop_holds(self):
        target, _ = self.in_turn('cli-hung', LARGE, idle_s=2 * HOUR)
        ledger.record_decision(target, 'deny', at=NOW - 60)
        self.assertEqual(self.ask(target)['verdict'], ledger.DENIED)

    def test_it_is_never_more_permissive_than_the_ordinary_question(self):
        rank = {ledger.GRANT: 0, ledger.BELOW: 1, ledger.WAIT: 2, ledger.DENIED: 3}
        cases = [('cli-a', LARGE, 600, 'busy'), ('cli-b', SMALL, 600, 'busy'), ('cli-c', LARGE, 600, 'idle'),
                 ('cli-d', LARGE, 2 * HOUR, 'idle'), ('cli-e', SMALL, 2 * HOUR, 'idle')]
        for cli, ctx, idle_s, status in cases:
            with self.subTest(cli=cli):
                target, _ = self.in_turn(cli, ctx, idle_s, status)
                self.assertGreaterEqual(rank[self.ask(target)['verdict']],
                                        rank[self.ask(target, as_stopped=False)['verdict']])

    def test_the_command_takes_the_option_and_syncs_no_batch_when_it_only_looks(self):
        target, _ = self.in_turn('cli-hung', LARGE)
        proc = self.run_cli('admit', '--source', 'revive', '--target', target, '--as-stopped', '--peek', '--json')
        self.assertEqual(proc.returncode, 75, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)['results'][0]['verdict'], ledger.WAIT)
        self.assertEqual(self.state('pending.json'), {})
        self.assertFalse(os.path.exists(os.path.join(self.dirs['piece'], 'batches.json')))


if __name__ == '__main__':
    unittest.main()
