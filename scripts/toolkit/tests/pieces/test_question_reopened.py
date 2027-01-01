"""`ask-queue`: a question asked in a session that is gone is open again (change supervision-hierarchy, I16).

Whether a session is gone is the work of `kinds.gone`; here a double answers from a file, in a copy of the scripts, so that
the real command runs as a separate process."""
import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_ask_queue
from scripts.toolkit.tests.pieces.test_question_queue import QuestionBase

OLD, NEW = 'local_old', 'local_new'
DOUBLE = '''import json, os
def gone(session, key):
    with open(os.environ["GONE_STATE"]) as fh:
        state = json.load(fh)
    with open(os.environ["GONE_STATE"] + ".calls", "a") as fh:
        fh.write(f"{session} {key}\\n")
    return state.get(session, False)
'''


class GoneBase(QuestionBase):
    def setUp(self):
        super().setUp()
        scripts = os.path.join(self.tmp, 'scripts')
        shutil.copytree(REPO_ROOT / 'global/scripts/lib', os.path.join(scripts, 'lib'),
                        ignore=shutil.ignore_patterns('__pycache__', 'selftest.py'))
        shutil.copy(REPO_ROOT / 'global/scripts/ask-queue', scripts)
        self.double = os.path.join(scripts, 'lib', 'supervisor', 'kinds.py')
        with open(self.double, 'w') as fh:
            fh.write(DOUBLE)
        copy = mock.patch.object(test_ask_queue, 'SCRIPT', os.path.join(scripts, 'ask-queue'))
        copy.start()
        self.addCleanup(copy.stop)
        self.env['GONE_STATE'] = os.path.join(self.tmp, 'gone.json')
        os.makedirs(os.path.join(self.project, 'openspec'))     # a workspace, so that it has a key
        self.gone({})
        self.env['SUPERVISOR_APP_SESSIONS_GLOB'] = os.path.join(self.mkdir('app'), '*', '*', 'local_*.json')
        records = self.mkdir('app/a/o')
        for session in (OLD, NEW):      # the conversation of each one is there, and nobody answered a dialog in it
            cli = session.replace('local_', 'cli-')
            with open(os.path.join(records, session + '.json'), 'w') as fh:
                json.dump({'sessionId': session, 'cliSessionId': cli, 'cwd': self.project}, fh)
            self.talk(self.typed('go on'), session=cli)

    def lock_command(self):
        """The real `supervisor-lock` beside the copy of the queue, with the session double."""
        scripts = os.path.dirname(test_ask_queue.SCRIPT)
        shutil.copy(REPO_ROOT / 'global/scripts/supervisor-lock', scripts)
        self.env.update(ASK_QUEUE_BIN=test_ask_queue.SCRIPT, ASK_GATE_DIR=self.mkdir('gate'),
                        ASK_GATE_XPROJECT_LOG=os.path.join(self.tmp, 'none.log'))
        return os.path.join(scripts, 'supervisor-lock')

    def gone(self, state):
        with open(self.env['GONE_STATE'], 'w') as fh:
            json.dump(state, fh)

    def looked_up(self):
        """What the double was asked since the last time."""
        try:
            with open(self.env['GONE_STATE'] + '.calls') as fh:
                calls = fh.read().splitlines()
            os.unlink(self.env['GONE_STATE'] + '.calls')
            return calls
        except FileNotFoundError:
            return []

    def asked(self, *ids, to=OLD):
        done = self.run_cli('asked', *ids, '--to', to)
        self.assertEqual(done.returncode, 0, done.stderr)

    def status(self, item_id):
        return self.run_cli('pending', item_id).stdout.split()[1]

    def due(self):
        return self.run_cli('list', '--due', '--project', self.project).stdout


class ReopenedTest(GoneBase):
    def test_five_questions_of_a_replaced_session_are_open_and_due_at_once(self):
        ids = [self.admitted('--order', f'do piece {n}', question=f'Question number {n}?') for n in range(5)]
        self.asked(*ids)
        self.assertIn('(no items)', self.due())
        before = {i['id']: i for i in self.items()}
        self.gone({OLD: True})
        for item in self.items():
            was = before[item['id']]
            self.assertEqual((item['status'], item['asked_to'], item['asked_lost_ts']), ('open', OLD, was['asked_ts']))
            self.assertNotIn('asked_ts', item)
            self.assertEqual([item[k] for k in ('reason', 'admitted', 'order', 'tried')],
                             [was[k] for k in ('reason', 'admitted', 'order', 'tried')])
        said = self.due()
        self.assertIn('due now (5)', said)
        self.assertIn('which is gone', self.run_cli('list', '--project', self.project).stdout)
        self.asked(*ids, to=NEW)        # shown again, in a session that is alive
        self.assertEqual({i['status'] for i in self.items()}, {'asked'})
        self.assertNotIn('asked_lost_ts', self.items()[0])
        self.assertEqual(self.items()[0]['asked_n'], 2)

    def test_a_lost_showing_does_not_close_the_window(self):
        lost, waits = self.admitted(question='First one?'), self.admitted(question='Second one?')
        self.edit(ts='2026-01-01T00:00:00+00:00')
        self.asked(lost)
        self.assertIn('window closed', self.due())
        self.gone({OLD: True})
        self.assertIn('due now (2)', self.due())
        self.assertIn(waits, self.due())

    def test_alive_unknown_or_unreadable_stays_asked(self):
        item = self.admitted()
        self.asked(item)
        for state in ({}, {OLD: None}, {OLD: 'yes'}):
            self.gone(state)
            self.assertEqual(self.status(item), 'asked', state)
        os.unlink(self.env['GONE_STATE'])       # the double raises
        self.assertEqual(self.status(item), 'asked')
        os.unlink(self.double)                  # no such module
        self.assertEqual(self.status(item), 'asked')
        shutil.rmtree(os.path.dirname(self.double))     # no library at all
        self.assertEqual(self.status(item), 'asked')

    def test_a_name_that_is_no_session_is_never_gone(self):
        item = self.admitted()
        self.asked(item, to='the questions session')
        self.gone({'the questions session': True})
        self.assertEqual(self.status(item), 'asked')

    def test_a_late_answer_from_the_former_session_is_accepted(self):
        item = self.admitted()
        self.asked(item)
        self.gone({OLD: True})
        self.assertEqual(self.status(item), 'open')
        self.assertEqual(self.run_cli('answer', item, '--text', 'The blue one').returncode, 0)
        self.assertEqual(self.run_cli('pending', item).stdout.split('\t')[1], 'answered')
        self.assertEqual(self.items()[0]['answer'], 'The blue one')
        self.assertIn('(no items)', self.due())

    def test_answered_and_open_items_are_left_as_they_are(self):
        item, other = self.admitted(question='One?'), self.admitted(question='Another?')
        self.asked(item)
        self.run_cli('answer', item, '--text', 'yes')
        self.gone({OLD: True})
        self.looked_up()
        self.assertEqual([self.status(item), self.status(other)], ['answered', 'open'])
        self.assertEqual(self.looked_up(), [])

    def test_the_read_writes_nothing_and_a_session_that_comes_back_has_it_again(self):
        item = self.admitted()
        self.asked(item)
        path = next(os.path.join(self.state, n) for n in os.listdir(self.state) if n.endswith('.jsonl'))
        with open(path) as fh:
            written = fh.read()
        self.gone({OLD: True})
        self.assertEqual(self.status(item), 'open')
        with open(path) as fh:
            self.assertEqual(fh.read(), written)
        self.gone({OLD: False})
        self.assertEqual(self.status(item), 'asked')

    def test_a_closing_card_of_a_session_that_is_gone_may_be_shown_again(self):
        command = self.lock_command()
        former, now = (f'{n}0000000-0000-4000-8000-000000000000' for n in (1, 2))
        ask = f'Which phone goes on the page? [{self.admitted()}]'

        def denied(session, call):
            event = {'hook_event_name': 'PreToolUse', 'tool_name': 'mcp__ccd_turn__wrap_up', 'session_id': session,
                     'cwd': self.project, 'tool_use_id': call, 'tool_input': {'recap': 'r', 'ask': ask}}
            done = subprocess.run([sys.executable, command, 'hook'], input=json.dumps(event),
                                  capture_output=True, text=True, env=self.env, timeout=30)
            self.assertEqual((done.returncode, done.stderr), (0, ''))
            return bool(done.stdout)
        self.talk(self.typed('go on'), session=former)
        self.assertFalse(denied(former, 'toolu_1'))
        self.assertTrue(denied(now, 'toolu_2'))
        self.gone({former: True})
        self.assertFalse(denied(now, 'toolu_3'))
        self.assertTrue(denied(now, 'toolu_4'), 'and once there')

    def test_the_session_that_asks_is_recorded_and_looked_up_once(self):
        ids = [self.admitted(question=f'Number {n}?') for n in range(4)]
        self.env['CLAUDE_CODE_HOST_SESSION_ID'] = OLD
        self.assertEqual(self.run_cli('asked', *ids).returncode, 0)
        self.assertEqual({i['asked_to'] for i in self.items()}, {OLD})
        self.looked_up()
        self.items()
        calls = self.looked_up()
        self.assertEqual(len(calls), 1)
        self.assertRegex(calls[0], r'^local_old project-[0-9a-f]{8}$')      # the key of the repository


if __name__ == '__main__':
    unittest.main()
