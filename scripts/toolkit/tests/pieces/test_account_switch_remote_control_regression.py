"""REGRESSION, failing on purpose: Remote Control no longer comes back after an account switch.

From 82efdde (2026-12-03), the resume task turned Remote Control back on for each session it resumed: the first
attempt after a switch reuses the old account's bridge and fails, and the app retries only when the session receives
another message. a6f084d (2026-12-06) removed that step, because the app asks the developer before the tool in a
session started by a schedule. Only the sessions of a supervision got it back (their supervisor's RCOFF); any other
session that had Remote Control stays without it after a switch.

Before a6f084d the promise lived in step 5 of the resume task's prompt, not in account-switch: this test would fail on
a6f084d^ too. It does not replay the old mechanism (a scheduled session can no longer call that tool without a
dialog); it fixes where the repair can go. A session the developer opened can switch its own Remote Control on
without a dialog (openspec/changes/revive-task-never-prompts, design), so the text account-switch gives a resumed
session whose app record had it on (`remoteControlUserEnabled`) must tell it to switch it back on, and a session that
did not have it must not be told so. The owner of global/scripts/account-switch writes the fix; this test must not be
weakened to pass.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_remote_control_regression -v
"""
import re
import unittest

from scripts.toolkit.tests.pieces import test_account_switch_contract as contract

RC = r'(?:remote control|control remoto)'
ON = r'(?:act[ií]va(?:lo)?|vuelve a activar(?:lo)?|enci[eé]nde(?:lo)?|enable|turn (?:it )?on|switch (?:it )?on)'
# an instruction to switch it on, in either order, within one sentence
SWITCH_ON = re.compile(rf'{ON}[^.«»]{{0,80}}{RC}|{RC}[^.«»]{{0,80}}{ON}', re.I)
DONT = re.compile(rf'\bno\s+(?:lo\s+)?(?:cambies|actives|toques|enciendas)[^.«»]{{0,60}}{RC}|{RC}[^.«»]{{0,20}}\bno\s+lo\b', re.I)


class RemoteControlAfterSwitch(contract.Sandbox):
    def notice_for(self, cli, **record):
        """The text `mine` tells the claimant to send to local_<cli>, a session cut by the usage limit."""
        self.state_file(contract.ACCOUNT_A, contract.ORG_A)
        new = self.folder(contract.ACCOUNT_B, contract.ORG_B)
        self.record(new, cli, **record)
        self.transcript(cli, [contract.user('x'), contract.limit_answer()])
        self.assertEqual(self.run_cli('detect', '--account', contract.ACCOUNT_B, '--org', contract.ORG_B).returncode, 0)
        self.assertEqual(self.run_cli('brief', '--wait', '0', sid='claimer').returncode, 0)
        mine = self.run_cli('mine', sid='claimer')
        self.assertEqual(mine.returncode, 0, mine.stderr)
        blocks = [b for b in mine.stdout.split('Envía a ') if f'local_{cli}' in b]
        self.assertEqual(len(blocks), 1, mine.stdout)
        return blocks[0]

    def test_a_resumed_session_that_had_remote_control_is_told_to_get_it_back(self):
        text = self.notice_for('rc1', remoteControlUserEnabled=True)
        self.assertRegex(text, SWITCH_ON,
                         'a session that had Remote Control on gets no instruction to switch it back on after the switch')
        self.assertNotRegex(text, DONT)

    def test_a_session_without_remote_control_is_not_told_to_switch_it_on(self):
        text = self.notice_for('plain1')
        self.assertNotRegex(text, SWITCH_ON)


if __name__ == '__main__':
    unittest.main()
