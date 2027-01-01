"""The proof behind a question carries its date: older than a day, or from before a billing period, it is checked again
before the question is asked (change supervision-hierarchy)."""
import json
import os
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_question_queue import SESSION, QuestionBase

sys.path.insert(0, str(REPO_ROOT / 'global/scripts/lib'))
from supervisor import interruptions  # noqa: E402

LOCK = str(REPO_ROOT / 'global/scripts/supervisor-lock')


def at(text):
    return datetime.fromisoformat(text).timestamp()


class AgeTest(unittest.TestCase):
    def test_a_day_a_billing_period_and_no_date(self):
        for proved, now, want in (
                ('2027-01-10T10:00:00+00:00', '2027-01-11T09:59:00+00:00', ''),
                ('2027-01-10T10:00:00+00:00', '2027-01-11T10:01:00+00:00', 'day'),
                ('2026-12-31T23:30:00+00:00', '2027-01-01T00:10:00+00:00', 'period'),
                ('2027-01-01T00:30:00+01:00', '2027-01-01T01:10:00+01:00', 'period'),     # the period turns at 00:00 UTC
                ('2027-01-01T01:30:00+01:00', '2027-01-01T02:10:00+01:00', ''),
                ('', '2027-01-01T00:10:00+00:00', 'day'), ('yesterday', '2027-01-01T00:10:00+00:00', 'day')):
            self.assertEqual(interruptions.out_of_date(proved, at(now)), want, (proved, now))


class ProofDateTest(QuestionBase):
    def setUp(self):
        super().setUp()
        self.env.update(ASK_GATE_DIR=self.mkdir('gate'), ASK_GATE_XPROJECT_LOG=os.path.join(self.tmp, 'none.log'))
        self.path = self.talk(self.typed('sigue', 1))
        self.old = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat(timespec='seconds')

    def dialog(self, item_id):
        event = {'hook_event_name': 'PreToolUse', 'tool_name': 'AskUserQuestion', 'session_id': SESSION, 'cwd': self.project,
                 'transcript_path': self.path, 'tool_input': {'metadata': {'source': f'ask-queue:{item_id}'}, 'questions': [
                     {'question': 'Which phone goes on the page?\n\nMientras tanto: nada, porque todo está hecho.'}]}}
        done = subprocess.run([sys.executable, LOCK, 'hook'], input=json.dumps(event), capture_output=True, text=True,
                              env=self.env, timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return json.loads(done.stdout)['hookSpecificOutput']['permissionDecisionReason'] if done.stdout else ''

    def test_an_old_proof_closes_the_dialog_until_it_is_checked_again(self):
        item = self.admitted()
        self.assertTrue(self.items()[0]['proved_ts'])
        self.assertEqual(self.dialog(item), '')
        self.edit(proved_ts=self.old)
        told = self.dialog(item)
        self.assertIn('ask-queue recheck', told)
        self.assertIn(item, told)
        done = self.run_cli('asked', item, '--to', 'local_q')
        self.assertEqual(done.returncode, 2)
        self.assertIn('recheck', done.stderr)
        self.assertEqual(self.items()[0]['status'], 'open', 'a showing that would be denied does not close the window')
        done = self.run_cli('recheck', item, '--tried', 'looked again today in the site and the notes')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.dialog(item), '')
        self.assertEqual(self.items()[0]['tried'], 'looked again today in the site and the notes')
        self.assertEqual(self.run_cli('asked', item, '--to', 'local_q').returncode, 0)

    def test_the_same_question_added_again_with_its_proof_is_a_check_too(self):
        item = self.admitted()
        self.edit(proved_ts=self.old)
        self.assertEqual(self.admitted(), item)
        self.assertEqual(self.dialog(item), '')

    def test_what_no_longer_holds_is_no_longer_admitted(self):
        item = self.admitted('--reason', 'authorization', '--tried', 'read the rules of the project', '--rule', self.rule,
                             '--says', 'money outside an approved budget')
        with open(self.rule, 'w') as fh:
            fh.write('Nothing is reserved any more.')
        done = self.run_cli('recheck', item, '--tried', 'read the rules of the project again')
        self.assertEqual(done.returncode, 2)
        self.assertNotIn('admitted', self.items()[0])
        self.assertTrue(self.dialog(item))

    def test_a_proof_found_before_says_when_and_an_old_one_admits_nothing(self):
        flags = ('--reason', 'datum', '--tried', 'the minutes of the month were spent', '--looked', self.rule)
        for when in (self.old, 'yesterday', (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()):
            done = self.put(*flags, '--as-of', when)
            self.assertEqual(done.returncode, 2, when)
            self.assertIn('--as-of', done.stderr)
            self.assertNotIn('admitted', self.items()[0])
        now = datetime.now(timezone.utc).isoformat()
        self.assertEqual(self.put(*flags, '--as-of', now).returncode, 0)
        self.assertEqual(self.items()[0]['proved_ts'], now)

    def test_the_due_ones_say_which_proof_to_check(self):
        item = self.admitted('--order', 'do it')
        self.assertNotIn('recheck', self.run_cli('list', '--due').stdout)
        self.edit(proved_ts=self.old)
        said = self.run_cli('list', '--due').stdout
        self.assertIn(item, said)
        self.assertIn('ask-queue recheck', said)

    def test_what_it_refuses(self):
        self.assertEqual(self.run_cli('recheck', 'q20270101000000-ffffff', '--tried', 'looked in the notes').returncode, 2)
        self.put()
        bare = self.items()[0]['id']
        self.assertEqual(self.run_cli('recheck', bare, '--tried', 'looked in the notes').returncode, 2, 'it has no reason')
        item = self.admitted(question='Another one?')
        self.assertEqual(self.run_cli('recheck', item, '--tried', 'nothing').returncode, 2)
        self.run_cli('answer', item, '--text', 'yes')
        self.assertEqual(self.run_cli('recheck', item, '--tried', 'looked in the notes').returncode, 2)
        self.assertEqual({i['id']: i['status'] for i in self.items()}[item], 'answered')


if __name__ == '__main__':
    unittest.main()
