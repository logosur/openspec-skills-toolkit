"""Who wrote a record of a conversation that carries no `origin`: the developer, a program, or nobody can tell.

Two questions, because their errors do not cost the same. `proven_human_input` is asked before something is granted on his
word (an approval, a resume, a place in a queue, a message to another project): doubt is «not him», or a `claude -p` of a
routine approves in his name. `human_input` is asked before something that protects him (not stopping the session he is
in, not losing his message): doubt is «it may be him».

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_human_turns -v   (from the repository root)

Every record here is synthetic and mimics only the shape of the real ones (types, marks, entry points and versions).
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_resume_approval import Harness, NOW as LEDGER_NOW, SCRIPT

LIB = str(REPO_ROOT / 'global/scripts/lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)
import resume_ledger as ledger              # noqa: E402
from supervisor import ask_gate, developer, human_turns   # noqa: E402

LOCK = str(REPO_ROOT / 'global/scripts/supervisor-lock')
NEW, OLD = '2.1.358', '2.1.90'
HUMAN = {'kind': 'human'}


def stamp(ago):
    return datetime.fromtimestamp(time.time() - ago, timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'


def prompt(entrypoint=None, version=None, source=None, origin=None, text='resume them all', ago=5):
    rec = {'type': 'user', 'timestamp': stamp(ago), 'message': {'role': 'user', 'content': text}}
    for key, value in (('entrypoint', entrypoint), ('version', version), ('promptSource', source), ('origin', origin)):
        if value is not None:
            rec[key] = value
    return rec


def queued(entrypoint='claude-desktop', version=NEW, **attachment):
    """A message that arrives in the middle of a turn."""
    return {'type': 'attachment', 'timestamp': stamp(5), 'entrypoint': entrypoint, 'version': version,
            'attachment': {'type': 'queued_command', 'prompt': 'stop that', **attachment}}


def dialog(error=False):
    result = {'type': 'tool_result', 'tool_use_id': 'toolu_1', 'content': 'ok', **({'is_error': True} if error else {})}
    return [{'type': 'assistant', 'timestamp': stamp(20), 'entrypoint': 'claude-desktop', 'version': NEW,
             'message': {'role': 'assistant', 'content': [
                 {'type': 'tool_use', 'name': 'AskUserQuestion', 'id': 'toolu_1', 'input': {'questions': []}}]}},
            {'type': 'user', 'timestamp': stamp(5), 'entrypoint': 'claude-desktop', 'version': NEW,
             'message': {'role': 'user', 'content': [result]}}]


# (what it is, record, it is proven to be him, it may be him)
RECORDS = (
    ('a headless run', prompt('sdk-cli', NEW, 'sdk'), False, False),
    ('a headless run without its source', prompt('sdk-cli', NEW), False, False),
    ('a headless run of an old version', prompt('sdk-cli', OLD), False, False),
    ('a run of the Python SDK', prompt('sdk-py', NEW), False, False),
    ('a run of the TypeScript SDK', prompt('sdk-ts', NEW), False, False),
    ('a headless run started from a terminal session', prompt('cli', NEW, 'sdk'), False, False),
    ('a headless run started from a desktop session', prompt('claude-desktop', NEW, 'sdk'), False, False),
    ('a desktop prompt with its mark', prompt('claude-desktop', NEW, origin=HUMAN), True, True),
    ('a desktop record without the mark', prompt('claude-desktop', NEW), False, False),
    ('a desktop record without the mark, first version seen to mark', prompt('claude-desktop', '2.1.309'), False, False),
    ('a desktop prompt of a version before the marks', prompt('claude-desktop', OLD), True, True),
    ('a desktop prompt before the marks, sent through the SDK', prompt('claude-desktop', OLD, 'sdk'), True, True),
    ('a desktop record with a version that cannot be read', prompt('claude-desktop', 'next'), False, True),
    ('a terminal prompt with its mark', prompt('cli', NEW, origin=HUMAN), True, True),
    ('a terminal prompt the program says was typed', prompt('cli', NEW, 'typed'), True, True),
    ('a terminal suggestion he accepted', prompt('cli', NEW, 'suggestion_accepted'), True, True),
    ('a terminal record the program wrote', prompt('cli', NEW, 'system'), False, False),
    ('a terminal record that waited in the queue', prompt('cli', NEW, 'queued'), False, True),
    ('a terminal record that says nothing', prompt('cli', NEW), False, True),
    ('a terminal prompt of a version before the marks', prompt('cli', OLD), True, True),
    ('an entry point nobody has looked at', prompt('claude-vscode', NEW), False, True),
    ('a record without entry point or version', prompt(), False, True),
    ('another session', prompt('claude-desktop', NEW, origin={'kind': 'peer'}), False, False),
    ('a notice in an old record', prompt('cli', OLD, text='<task-notification>done'), False, False),
    ('an interruption: him, or a stop from another session',
     prompt('claude-desktop', NEW, text='[Request interrupted by user]'), False, True),
    ('the interruption of a headless run', prompt('sdk-cli', NEW, text='[Request interrupted by user]'), False, False),
    ('a queued message with the mark', queued(origin=HUMAN), True, True),
    ('a queued message marked as his turn', queued(humanTurn=True), True, True),
    ('a queued message without the mark', queued(), False, False),
    ('a queued message of a headless run', queued('sdk-cli'), False, False),
    ('a queued message of a terminal without the mark', queued('cli'), False, True),
)


class Transcripts(unittest.TestCase):
    def write(self, *records, name='conversation.jsonl'):
        folder = tempfile.mkdtemp()
        self.addCleanup(subprocess.run, ['rm', '-r', folder], check=False)
        path = os.path.join(folder, name)
        with open(path, 'w') as fh:
            fh.writelines(json.dumps(rec, separators=(',', ':')) + '\n' for rec in records)   # as the program does
        return path


class WhoWrote(Transcripts):
    def test_each_record_answers_both_questions(self):
        for name, rec, proven, possible in RECORDS:
            with self.subTest(name):
                self.assertEqual((proven, possible), (human_turns.proven_human_input(rec), human_turns.human_input(rec)))

    def test_what_is_proven_is_also_possible(self):
        for name, rec, *_ in RECORDS:
            with self.subTest(name):
                self.assertFalse(human_turns.proven_human_input(rec) and not human_turns.human_input(rec))

    def test_the_scans_ask_the_same_two_questions(self):
        for name, rec, proven, possible in RECORDS:
            path = self.write(rec)
            with self.subTest(name):
                since = time.time() - 60
                self.assertEqual((proven, possible), (human_turns.last_proven_human_input(path, since) is not None,
                                                      human_turns.last_human_input(path, since) is not None))

    def test_a_doubtful_record_does_not_hide_the_proven_one_before_it(self):
        path = self.write(prompt('cli', NEW, 'typed', ago=30), prompt('cli', NEW, ago=5))
        self.assertAlmostEqual(time.time() - 30, human_turns.last_proven_human_input(path, time.time() - 60), delta=3)

    def test_an_answered_dialog_proves_him_and_a_denied_one_does_not(self):
        since = time.time() - 60
        self.assertIsNotNone(human_turns.last_proven_human_input(self.write(*dialog()), since))
        self.assertIsNotNone(human_turns.last_human_input(self.write(*dialog()), since))
        denied = self.write(*dialog(error=True))
        self.assertIsNone(human_turns.last_proven_human_input(denied, since))


class TheCallers(Transcripts):
    """The same doubtful record, seen by a caller that grants and by one that protects."""

    def verdict(self, rec, **how):
        path = self.write(rec)
        with mock.patch.object(ask_gate, 'recent_deny_dialog', return_value=False):
            return ask_gate.present_verdict({'transcript_path': path}, 'cli-x', time.time(), 20, **how)

    def test_presence_opens_a_dialog_on_doubt_and_grants_only_on_proof(self):
        doubt, proof = prompt('cli', NEW), prompt('cli', NEW, 'typed')
        self.assertIsNotNone(self.verdict(doubt))
        self.assertIsNone(self.verdict(doubt, proven=True))
        self.assertIsNotNone(self.verdict(proof, proven=True))

    def test_a_message_that_may_be_his_is_still_quoted_to_the_supervisor(self):
        quoted = lambda rec: [text for _, _, text in developer.developer_messages(self.write(rec))]   # noqa: E731
        self.assertEqual(['resume them all'], quoted(prompt('cli', NEW)))
        self.assertEqual(['resume them all'], quoted(prompt('claude-desktop', NEW, origin=HUMAN)))
        self.assertEqual([], quoted(prompt('sdk-cli', NEW, 'sdk')))


class ApprovalTest(Harness):
    """The reviewer's case: a simulated `claude -p` approves an expensive resume with the real commands."""

    def approve(self, rec):
        big, projects = self.seed_stopped('big', 400000), os.path.join(self.tmp, 'conversations')
        os.makedirs(os.path.join(projects, 'some-project'), exist_ok=True)
        with open(os.path.join(projects, 'some-project', 'cli-me.jsonl'), 'w') as fh:
            fh.write(json.dumps(rec) + '\n')
        env = dict(os.environ, SUPERVISOR_LOCK_BIN=LOCK, CLAUDE_CODE_SESSION_ID='cli-me', SUPERVISOR_PROJECTS_DIR=projects)
        done = subprocess.run([sys.executable, SCRIPT, 'approve', '--target', big, '--order', 'resume them all'],
                              capture_output=True, text=True, env=env, timeout=60, cwd=self.tmp)
        return done, [row['target'] for row in ledger.approved_unspent(now=LEDGER_NOW)] == [big]

    def test_a_headless_run_approves_nothing(self):
        for name, rec in (('claude -p', prompt('sdk-cli', NEW, 'sdk')),
                          ('claude -p under a desktop session', prompt('claude-desktop', NEW, 'sdk')),
                          ('a terminal record that says nothing', prompt('cli', NEW))):
            with self.subTest(name):
                done, recorded = self.approve(rec)
                self.assertEqual((3, False), (done.returncode, recorded), done.stdout + done.stderr)
                self.assertIn('REFUSED', done.stderr)

    def test_his_prompt_approves(self):
        done, recorded = self.approve(prompt('claude-desktop', NEW, origin=HUMAN))
        self.assertEqual((0, True), (done.returncode, recorded), done.stdout + done.stderr)


if __name__ == '__main__':
    unittest.main()
