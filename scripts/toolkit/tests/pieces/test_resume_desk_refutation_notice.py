"""The options of the desktop notice work from the session that explains it, which is of no project.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_resume_desk_refutation_notice -v   (from the repository root)
"""
import json
import os
import subprocess
import sys
import time
import unittest
from datetime import datetime, timezone

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_resume_approval_batch import BatchHarness, NOW, batches, ledger

SCRIPT = os.path.join(REPO_ROOT, 'global', 'scripts', 'resume-approval')
LOCK_BIN = os.path.join(REPO_ROOT, 'global', 'scripts', 'supervisor-lock')


class NoticeOptionTests(BatchHarness):
    def choose(self, label, fresh):
        """He clicks the notice, a session opens in the folder of the notices, and he types his choice there."""
        self.set_piece({'notify': False, 'fresh_context_tokens': fresh, 'required_sonnet': 'claude-sonnet-5-6' if fresh else None})
        subprocess.run(['git', 'init', '-q', self.project('proj-a')], check=True)
        target = self.waiting('proj-a', 'aaa')
        batches.sync(now=NOW)
        ((bid, batch),) = batches.open_batches().items()
        fields = batches._notice_fields(bid, 'proj-a', [target], batches.figures([target], NOW, batches.cost.load()),
                                        batch['cwd'], '1', False)
        argv = next(o['argv'] for o in fields['options'] if o['label'] == label)
        folder = os.path.join(self.tmp, 'notices')
        os.makedirs(folder)
        self.registry('note', host='local_note', cwd=folder)
        record = os.path.join(self.dirs['app'], 'acct', 'org', 'local_note.json')
        os.makedirs(os.path.dirname(record), exist_ok=True)
        with open(record, 'w') as handle:
            json.dump({'sessionId': 'local_note', 'cliSessionId': 'note', 'model': 'claude-sonnet-5-6', 'cwd': folder}, handle)
        stamp = datetime.fromtimestamp(time.time(), timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.transcript('note', [{'type': 'user', 'timestamp': stamp, 'message': {'content': label}}], cwd=folder)
        out = subprocess.run([sys.executable, SCRIPT, *(a.replace('{order}', label) for a in argv[1:])], cwd=folder,
                             capture_output=True, text=True,
                             env=dict(os.environ, CLAUDE_CODE_SESSION_ID='note', SUPERVISOR_LOCK_BIN=LOCK_BIN))
        return out, target

    def test_yes(self):
        out, target = self.choose('Reanudarlas', 0)
        self.assertEqual(0, out.returncode, out.stderr)
        self.assertNotIn(target, ledger.pending())

    def test_no(self):
        out, target = self.choose('No reanudarlas', 0)
        self.assertEqual(0, out.returncode, out.stderr)
        self.assertNotIn(target, ledger.pending())

    @unittest.expectedFailure      # G: refused as of another project; before, it registered the relay
    def test_yes_to_one_that_needs_a_relay(self):
        out, _ = self.choose('Reanudarlas', 200000)
        self.assertEqual(0, out.returncode, out.stderr)
        self.assertIn('elevo', out.stdout)
