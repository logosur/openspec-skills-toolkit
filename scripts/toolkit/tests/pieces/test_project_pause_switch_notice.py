"""Contract tests of project-pause's brake and the account switch (behaviours of scripts/toolkit/behaviors/accounts.yaml).

2026-12-10: a paused project's session that had his work in flight still gets the account-switch resume. The brake lets
through exactly the text account-switch sends to a session the event lists, while the event is fresh, and blocks every
other automated prompt, the marker included. account-switch's own tests check the texts (`notice_forms`); these run the
brake itself, end to end through `hook_decide`, on the sandbox of test_project_pause.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_project_pause_switch_notice -v
"""
import importlib.machinery
import importlib.util
import json
import os
import time
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_project_pause as tpp

ACCOUNT_SWITCH = str(REPO_ROOT / 'global/scripts/account-switch')


def account_switch():
    loader = importlib.machinery.SourceFileLoader('account_switch_for_pause_contract', ACCOUNT_SWITCH)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class SwitchNoticeBrake(tpp.Sandbox):
    def setUp(self):
        super().setUp()
        self.switch_state = os.path.join(self.tmp, 'account-switch')
        os.makedirs(self.switch_state)
        self.env.update(ACCOUNT_SWITCH_STATE=self.switch_state, ACCOUNT_SWITCH_BIN=ACCOUNT_SWITCH)
        os.environ.update(ACCOUNT_SWITCH_STATE=self.switch_state, ACCOUNT_SWITCH_BIN=ACCOUNT_SWITCH)
        self.texts = account_switch()
        self.repo_dir = self.repo()
        self.mod = self.module()
        self.mod.write_json(self.mod.marker_path('proj-test'), {
            'key': 'proj-test', 'name': 'proj', 'checkout': self.repo_dir,
            'common_dir': self.mod.git_common_dir(self.repo_dir), 'paused_at': self.mod.now_iso(),
            'sessions': [], 'supervisor': None, 'blocked': []})

    def event(self, rows, age=60, **extra):
        data = {'id': 'evt', 'at': time.time() - age, 'from': ['a', 'b'], 'to': ['c', 'd'], 'sessions': rows,
                'claimed_by': 'claimer', 'claimed_at': time.time() - age, 'done': False}
        data.update(extra)
        with open(os.path.join(self.switch_state, 'event.json'), 'w') as fh:
            json.dump(data, fh)

    def decide(self, prompt, session='cli-x'):
        out = self.mod.hook_decide({'hook_event_name': 'UserPromptSubmit', 'cwd': self.repo_dir, 'session_id': session,
                                    'prompt': prompt})
        return json.loads(out)

    def row(self, kind='soft', paused=True):
        return {'sessionId': 'local_x', 'cliSessionId': 'cli-x', 'title': 'x', 'kind': kind, 'paused': paused}

    def blocked(self):
        return self.mod.read_json(self.mod.marker_path('proj-test'))['blocked']

    def test_the_exact_resume_to_a_listed_session_of_a_paused_project_passes_with_the_pause_reminder(self):
        self.event([self.row()])
        out = self.decide(self.texts.resume_text() + self.texts.PAUSED_NOTE)
        self.assertNotIn('decision', out)
        self.assertIn('sigue en pausa', out['hookSpecificOutput']['additionalContext'])
        self.assertEqual(self.blocked(), [])

    def test_the_tasks_and_watcher_texts_pass_for_their_kinds(self):
        self.event([self.row('tasks')])
        self.assertNotIn('decision', self.decide(self.texts.tasks_text() + self.texts.PAUSED_NOTE))
        self.event([self.row('watcher')])
        self.assertNotIn('decision', self.decide(self.texts.watcher_text() + self.texts.PAUSED_WATCHER_NOTE))

    def test_another_text_with_the_marker_is_blocked(self):
        self.event([self.row()])
        out = self.decide(self.texts.MARKER + ' retoma el proyecto y lanza las sesiones')
        self.assertEqual(out['decision'], 'block')
        self.assertEqual(len(self.blocked()), 1)

    def test_a_session_the_event_does_not_list_is_blocked(self):
        self.event([self.row()])
        out = self.decide(self.texts.resume_text() + self.texts.PAUSED_NOTE, session='cli-other')
        self.assertEqual(out['decision'], 'block')

    def test_an_expired_event_lets_nothing_through(self):
        self.event([self.row()], age=7 * 3600)
        out = self.decide(self.texts.resume_text() + self.texts.PAUSED_NOTE)
        self.assertEqual(out['decision'], 'block')

    def test_without_an_event_the_marker_is_blocked(self):
        out = self.decide(self.texts.resume_text() + self.texts.PAUSED_NOTE)
        self.assertEqual(out['decision'], 'block')


if __name__ == '__main__':
    unittest.main()
