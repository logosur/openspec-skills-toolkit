"""What a step and a product are (design D4). The recovery of a hung supervisor imports the same function, so these
cases are its contract too. Synthetic transcripts only; nothing here reads the machine."""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT

sys.path[:0] = [str(REPO_ROOT / 'global/scripts/lib')]
from supervisor.inventory import steps  # noqa: E402


class Transcript:
    def __init__(self, path, now):
        self.path, self.now, self.records, self.calls = path, now, [], 0

    def stamp(self, ago):
        at = self.now - ago * 60
        return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(at)) + '.%03dZ' % (at % 1 * 1000)

    def add(self, ago, kind, content, stop=None, **extra):
        message = {'role': kind, 'content': content}
        if kind == 'assistant':
            message['stop_reason'] = stop or ('tool_use' if any(c.get('type') == 'tool_use' for c in content) else 'end_turn')
        self.records.append(dict({'type': kind, 'timestamp': self.stamp(ago), 'message': message}, **extra))

    def prompt(self, ago, text='do it', **extra):
        self.add(ago, 'user', text, **extra)

    def say(self, ago, text='done', **extra):
        self.add(ago, 'assistant', [{'type': 'text', 'text': text}], **extra)

    def call(self, ago, tool, value, took=0, **result):
        """One order; `took` None leaves it open."""
        self.calls += 1
        use = f'toolu_{self.calls}'
        args = {'command': value} if tool == 'Bash' else value
        self.add(ago, 'assistant', [{'type': 'tool_use', 'id': use, 'name': tool, 'input': args}])
        if took is not None:
            self.add(ago - took, 'user', [dict({'type': 'tool_result', 'tool_use_id': use, 'content': 'ok'}, **result)])

    def read(self, **kw):
        with open(self.path, 'w') as fh:
            fh.write(''.join(json.dumps(r) + '\n' for r in self.records))
        return steps.read(self.path, self.now, **kw)


class StepsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = int(time.time())
        self.t = Transcript(os.path.join(tmp.name, 's.jsonl'), self.now)

    def ago(self, minutes):
        return self.now - minutes * 60

    def test_the_same_readings_again_are_not_steps(self):
        self.t.prompt(40)
        self.t.call(39, 'Read', {'file_path': '/a'})
        self.t.call(38, 'Bash', 'git status')
        for ago in (30, 20, 10):
            self.t.call(ago, 'Read', {'file_path': '/a'})
            self.t.call(ago - 1, 'Bash', 'git status')
        turn = self.t.read()
        self.assertTrue(turn.open)
        self.assertEqual((len(turn.steps), turn.last_step.at, turn.repeats), (2, self.ago(38), 6))

    def test_a_wait_is_not_a_step(self):
        self.t.prompt(40)
        self.t.call(39, 'Read', {'file_path': '/a'})
        self.t.call(20, 'Bash', 'until [ -f /tmp/x ]; do sleep 5; done', took=9)
        self.t.call(8, 'TaskOutput', {'task_id': 'b1', 'block': True}, took=None)
        turn = self.t.read()
        self.assertEqual(turn.last_step.at, self.ago(39))
        self.assertEqual([(o.kind, o.wait) for o in turn.pending], [('TaskOutput', True)])

    def test_a_step_is_dated_when_it_returns(self):
        self.t.prompt(30)
        self.t.call(25, 'Bash', 'python3 build.py', took=9)
        turn = self.t.read()
        self.assertEqual((turn.last_step.at, turn.last_step.kind, turn.last_step.command),
                         (self.ago(16), 'Bash', 'python3 build.py'))

    def test_only_the_open_turn_counts_and_an_answer_closes_it(self):
        self.t.prompt(90)
        self.t.call(89, 'Read', {'file_path': '/a'})
        self.t.say(88)
        self.t.prompt(20, 'and now')
        self.t.call(19, 'Read', {'file_path': '/a'})     # given in the turn before: a step of this one
        turn = self.t.read()
        self.assertEqual((turn.open, turn.started_at, len(turn.steps)), (True, self.ago(20), 1))
        self.t.say(18)
        turn = self.t.read()
        self.assertEqual((turn.open, turn.ended_at, turn.last_step.at), (False, self.ago(18), self.ago(19)))

    def test_feedback_of_a_stop_hook_continues_the_turn(self):
        self.t.prompt(30)
        self.t.call(29, 'Read', {'file_path': '/a'})
        self.t.say(28)
        self.t.prompt(27, 'Stop hook feedback:\narm your watcher', isMeta=True)
        turn = self.t.read()
        self.assertEqual((turn.open, turn.started_at, len(turn.steps)), (True, self.ago(30), 1))

    def test_a_local_command_does_not_open_a_turn(self):
        self.t.prompt(90)
        self.t.say(89)
        self.t.prompt(5, '<local-command-caveat>Caveat</local-command-caveat>', isMeta=True)
        self.t.prompt(5, '<command-name>/model</command-name>')
        self.t.prompt(5, '<local-command-stdout>Set model</local-command-stdout>')
        turn = self.t.read()
        self.assertEqual((turn.open, turn.ended_at), (False, self.ago(89)))

    def test_compaction_does_not_open_a_turn(self):
        self.t.prompt(90)
        self.t.say(89)
        self.t.records.append({'type': 'system', 'subtype': 'compact_boundary', 'timestamp': self.t.stamp(5)})
        self.t.prompt(5, 'This session is being continued', isCompactSummary=True)
        self.assertFalse(self.t.read().open)

    def test_an_interruption_and_an_error_of_the_api_end_the_turn(self):
        self.t.prompt(30)
        self.t.call(29, 'Bash', 'ls', took=None)
        self.t.prompt(28, '[Request interrupted by user for tool use]')
        self.assertFalse(self.t.read().open)
        self.t.prompt(20)
        self.t.say(19, "You've hit your limit", isApiErrorMessage=True, error='rate_limit', stop='stop_sequence')
        turn = self.t.read()
        self.assertEqual((turn.open, turn.api_error[1]), (False, 'rate_limit'))

    def test_products(self):
        self.t.prompt(60)
        self.t.call(50, 'Edit', {'file_path': '/a', 'old_string': '1', 'new_string': '2'})
        self.t.call(49, 'Edit', {'file_path': '/a', 'old_string': '2', 'new_string': '3'})
        self.t.call(45, 'Bash', 'git -C /repo commit -qm x')
        self.t.call(44, 'Write', {'file_path': '/a', 'content': 'y'})
        self.t.call(40, 'Bash', 'npm test')
        self.t.call(30, 'Agent', {'prompt': 'p', 'description': 'd'}, took=2)
        turn = self.t.read()
        self.assertEqual([(p.at, p.kind) for p in turn.products],
                         [(self.ago(50), 'change'), (self.ago(45), 'commit'), (self.ago(44), 'change'),
                          (self.ago(40), 'test'), (self.ago(28), 'helper')])

    def test_what_did_not_happen_is_not_a_product(self):
        self.t.prompt(60)
        self.t.call(50, 'Bash', 'git commit -m x', is_error=True, content='Exit code 1')
        self.t.call(45, 'Bash', 'npm test', is_error=True, content='Exit code 75')     # never got its turn
        self.t.call(40, 'Bash', 'pytest', took=None)
        self.t.call(35, 'Bash', 'echo "git commit"')
        self.t.call(30, 'Bash', 'cat notes.txt')
        self.assertEqual(self.t.read().products, [])

    def test_a_test_in_the_background_counts_when_it_ends(self):
        self.t.prompt(60)
        self.t.call(50, 'Bash', 'npm test', content='Command running in background with ID: b1')
        self.assertEqual(self.t.read().products, [])
        self.t.prompt(20, '<task-notification>\n<tool-use-id>toolu_1</tool-use-id>\nexit code 0\n</task-notification>',
                      origin={'kind': 'task-notification'})
        self.assertEqual([p.kind for p in self.t.read().products], ['test'])

    def test_the_notice_of_what_a_dead_process_left_opens_no_turn(self):
        self.t.prompt(60)
        self.t.say(50)
        self.t.prompt(40, '<task-notification>\n<task-id>__orphan_summary__:shell</task-id>\n<status>stopped</status>\n'
                          '</task-notification>')
        turn = self.t.read()
        self.assertEqual((turn.open, turn.ended_at), (False, self.ago(50)))

    def test_the_newest_product_is_found_without_reading_every_command(self):
        self.t.prompt(60)
        for ago in range(50, 30, -1):
            self.t.call(ago, 'Bash', f'npm test -- {ago}')
        self.t.call(20, 'Edit', {'file_path': '/a'})
        asked = []
        real = steps._heavy
        self.addCleanup(setattr, steps, '_heavy', real)
        steps._heavy = lambda command: asked.append(command) or real(command)
        turn = self.t.read()
        self.assertEqual((turn.last_product.kind, turn.last_product.at, asked), ('change', self.ago(20), []))

    def test_a_command_that_names_no_runner_is_not_given_to_the_classifier(self):
        import heavy_job_classifier
        seen = []
        with mock.patch.object(heavy_job_classifier, 'classify_command', lambda command: seen.append(command)):
            self.assertIsNone(steps._heavy('grep -rn thing .  # only reading'))
            steps._heavy('python3 -m pytest -q  # read by the classifier')
        self.assertEqual(seen, ['python3 -m pytest -q  # read by the classifier'])

    def test_unreadable_is_none_and_not_an_empty_turn(self):
        self.assertIsNone(steps.read(self.t.path + '.missing', self.now))


if __name__ == '__main__':
    unittest.main()
