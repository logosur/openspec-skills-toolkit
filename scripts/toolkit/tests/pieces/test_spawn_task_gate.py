"""The gate of repeated proposal cards: a card counts once its launch succeeded, and a failed launch is no duplicate
(change supervision-hierarchy). The real hook as a separate process, with its state in a throw-away folder."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT

HOOK = str(REPO_ROOT / 'global/hooks/spawn-task-duplicate-gate')
CARD = {'initiation': 'own_initiative', 'title': 'Fix the parser of invoice_lines',
        'prompt': 'Fix `parse_invoice_lines` and `invoice_total` in billing'}


class SpawnTaskGateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='spawn-task-gate-')
        self.addCleanup(shutil.rmtree, self.tmp)
        self.env = {'PATH': os.environ['PATH'], 'HOME': self.tmp, 'SPAWN_TASK_GATE_STATE': os.path.join(self.tmp, 'state'),
                    'SPAWN_TASK_GATE_SESSIONS': os.path.join(self.tmp, 'sessions')}
        self.calls = 0

    def transcript(self, sid):
        return os.path.join(self.tmp, sid + '.jsonl')

    def card(self, sid='session-a', **more):
        """(the id of the call, the reason of the denial or '')."""
        self.calls += 1
        call = f'toolu_{self.calls}'
        event = {'hook_event_name': 'PreToolUse', 'tool_name': 'mcp__ccd_session__start_session', 'session_id': sid,
                 'cwd': self.tmp, 'tool_use_id': call, 'transcript_path': self.transcript(sid), 'tool_input': CARD, **more}
        done = subprocess.run([sys.executable, HOOK], input=json.dumps(event), capture_output=True, text=True, env=self.env,
                              timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return call, json.loads(done.stdout)['hookSpecificOutput']['permissionDecisionReason'] if done.stdout else ''

    def result(self, call, error, sid='session-a', before=''):
        with open(self.transcript(sid), 'a') as fh:
            fh.write(before + json.dumps({'type': 'user', 'message': {'role': 'user', 'content': [
                {'type': 'tool_result', 'tool_use_id': call, 'content': 'x', **({'is_error': True} if error else {})}]}}) + '\n')

    def test_a_failed_launch_tried_again_is_no_duplicate(self):
        for sid in ('session-a', 'session-b'):      # the same session, and another one
            call, denied = self.card()
            self.assertEqual(denied, '')
            self.result(call, True)
            call, denied = self.card(sid)
            self.assertEqual(denied, '', sid)
            self.result(call, True, sid)

    def test_a_launch_that_succeeded_is_one(self):
        call, _ = self.card()
        self.result(call, False)
        for sid in ('session-a', 'session-b'):
            self.assertIn('ya se ofreció', self.card(sid)[1])

    def test_a_launch_without_a_result_counts(self):
        self.card()
        self.assertTrue(self.card('session-b')[1], 'two sessions at once: the first one is being launched')
        self.result('toolu_9', True)
        self.assertTrue(self.card()[1], 'the error of another call says nothing')
        with open(self.transcript('session-a'), 'a') as fh:
            fh.write('{"toolu_1": broken\n[1]\n')
        self.assertTrue(self.card()[1])

    def test_a_result_after_much_conversation(self):
        with open(self.transcript('session-a'), 'w') as fh:
            fh.write('{"type": "x"}\n' * 1000)
        call, _ = self.card()
        self.result(call, True, before='{"type": "y"}\n' * 1000)
        self.assertEqual(self.card()[1], '')

    def test_a_call_without_id_or_transcript_counts_as_before(self):
        self.card(transcript_path=None, tool_use_id=None)
        self.assertTrue(self.card()[1])

    def test_a_denied_card_of_something_he_ordered_does_not_wait_for_a_click(self):
        self.card()
        self.assertIn('user_asked', self.card()[1])
        ordered = {**CARD, 'initiation': 'user_asked'}
        self.assertEqual(self.card(tool_input=ordered)[1], '')


if __name__ == '__main__':
    unittest.main()
