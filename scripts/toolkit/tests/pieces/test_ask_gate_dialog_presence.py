"""The ask gate's optional dialog window (`dialog_presence_min`, change message-gate-dialog-presence).

With the option off (the default) nothing changes: a dialog the developer answered still counts as input for the fresh
window only, like a typed message. With it on, a dialog answered inside the window counts as the developer being in
front of the session, for a free session, a supervised one and the supervisor itself. The hook is driven through
`supervisor-lock hook` with a throwaway HOME, a transcript written by the test and the roles built from real locks.

Since the change supervision-hierarchy presence decides only where an admitted question is shown (I5), so every question here
names an item of the queue admitted as `asked`; `test_question_gate.py` has the ones that are not.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from unittest import mock

from scripts.toolkit.tests.pieces.test_supervisor_lock import ENTRY, LOADER, TitlesBase

ASK = 'AskUserQuestion'
WRAP_UP = 'mcp__ccd_turn__wrap_up'


class DialogPresenceBase(TitlesBase):
    def setUp(self):
        super().setUp()
        self.gate_dir = self.mkdir('ask-gate')
        self.cli = self.mkdir('cli-sessions')
        self.xlog = os.path.join(self.tmp, 'xproject.log')
        self.env.update(ASK_GATE_DIR=self.gate_dir, SUPERVISOR_SESSIONS_DIR=self.cli, ASK_GATE_XPROJECT_LOG=self.xlog)
        self.counter = 0

    # --- the queue ---------------------------------------------------------------------------------------------
    def stored(self, question='Which one?', admitted='asked', **more):
        return self.admitted_question(question, admitted, **more)

    def admit(self, tool, tool_input, **more):
        """The input of a question with every one of its texts standing on an admitted item."""
        if tool == ASK and 'metadata' not in tool_input:
            texts = [q.get('question') for q in tool_input.get('questions') or [] if isinstance(q, dict)] or ['Which one?']
            return {**tool_input, 'metadata': {'source': 'ask-queue:' + ','.join(self.stored(t, **more) for t in texts)}}
        if tool == WRAP_UP and tool_input.get('ask'):
            return {**tool_input, 'ask': f'{tool_input["ask"]} [{self.stored(tool_input["ask"], **more)}]'}
        return tool_input

    # --- transcript builders -----------------------------------------------------------------------------------
    @staticmethod
    def stamp(mins):
        return datetime.fromtimestamp(time.time() - mins * 60, timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')

    def typed(self, mins, text='sigue'):
        return {'type': 'user', 'timestamp': self.stamp(mins), 'origin': {'kind': 'human'},
                'message': {'role': 'user', 'content': [{'type': 'text', 'text': text}]}}

    def tool(self, mins, name='Bash', tid='toolu_b1'):
        return {'type': 'assistant', 'timestamp': self.stamp(mins),
                'message': {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': tid, 'name': name, 'input': {}}]}}

    def result(self, mins, tid, error=False):
        item = {'type': 'tool_result', 'tool_use_id': tid, 'content': 'ok'}
        if error:
            item['is_error'] = True
        return {'type': 'user', 'timestamp': self.stamp(mins), 'message': {'role': 'user', 'content': [item]}}

    def dialog(self, answered_mins_ago, tid='toolu_q1', error=False):
        """An AskUserQuestion asked a little before it was answered (or failed, when `error`)."""
        return [self.tool(answered_mins_ago + 0.2, ASK, tid), self.result(answered_mins_ago, tid, error)]

    def busy(self):
        return [self.tool(0.9, tid='toolu_b2'), self.result(0.8, 'toolu_b2')]

    def transcript(self, records):
        self.counter += 1
        path = os.path.join(self.tmp, f'transcript-{self.counter}.jsonl')
        with open(path, 'w') as fh:
            for rec in records:
                fh.write(json.dumps(rec, separators=(',', ':')) + '\n')
        return path

    def config_piece(self, **values):
        with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
            json.dump(values, fh)

    # --- the hook ----------------------------------------------------------------------------------------------
    def ask(self, records, session='cli-free', env=None, tool=ASK, tool_input=None):
        payload = {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'session_id': session, 'cwd': self.repo_dir,
                   'transcript_path': self.transcript(records),
                   'tool_input': self.admit(tool, tool_input or {'questions': []})}
        r = self.run_cli('hook', stdin=json.dumps(payload), env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        out = json.loads(r.stdout)['hookSpecificOutput'] if r.stdout.strip() else None
        whole = os.path.join(self.gate_dir, 'why', session + '.txt')
        if out and f'`cat {whole}`' in out['permissionDecisionReason']:      # I11: a short denial names the file with the whole one
            with open(whole) as fh:
                out['permissionDecisionReason'] = fh.read().rstrip('\n')
        return out

    def decisions(self):
        path = os.path.join(self.gate_dir, 'decisions.log')
        if not os.path.exists(path):
            return []
        with open(path) as fh:
            return [ln.split('\t') for ln in fh.read().splitlines()]

    def last_decision(self):
        return self.decisions()[-1]

    def assertDenied(self, out):
        self.assertIsNotNone(out)
        self.assertEqual(out['permissionDecision'], 'deny')

    def supervise(self):
        """A live supervisor of the project: `cli-sup` is its owner, every other session of the folder is supervised."""
        self.take_lock()
        with open(os.path.join(self.cli, 'cli-sup.json'), 'w') as fh:
            json.dump({'sessionId': 'cli-sup', 'hostSessionId': 'local_sup', 'name': 'sup', 'cwd': self.repo_dir,
                       'pid': 999999999}, fh)


ON = {'ASK_GATE_DIALOG_PRESENCE_MIN': '15'}
FOREVER = {'ASK_GATE_DIALOG_PRESENCE_MIN': 'no-limit'}
HOURS = 60


class FreeSessionTest(DialogPresenceBase):
    def test_off_by_default_an_answered_dialog_counts_only_inside_the_fresh_window(self):
        # today's behaviour, unchanged: an answered dialog is input, so it opens the gate for the fresh window (3 min)
        self.assertIsNone(self.ask([self.typed(30)] + self.dialog(1) + self.busy()))
        self.assertEqual(self.last_decision()[2], 'allow-fresh')
        for ago in (5, 8):
            with self.subTest(answered=ago):
                self.assertDenied(self.ask([self.typed(30)] + self.dialog(ago) + self.busy()))
                self.assertEqual(self.last_decision()[2], 'deny-stale-presence')

    def test_off_a_zero_in_the_config_or_the_environment_changes_nothing(self):
        self.config_piece(dialog_presence_min=0)
        self.assertDenied(self.ask([self.typed(30)] + self.dialog(8) + self.busy()))
        self.config_piece(dialog_presence_min=15)
        self.assertDenied(self.ask([self.typed(30)] + self.dialog(8) + self.busy(), env={'ASK_GATE_DIALOG_PRESENCE_MIN': '0'}))

    def test_on_a_dialog_answered_inside_the_window_lets_the_session_ask(self):
        self.assertIsNone(self.ask([self.typed(30)] + self.dialog(8) + self.busy(), env=ON))
        decision = self.last_decision()
        self.assertEqual(decision[2], 'allow-dialog-answered')
        self.assertIn('developer answered a dialog', decision[4])

    def test_on_through_the_config_piece(self):
        self.config_piece(dialog_presence_min=15)
        self.assertIsNone(self.ask([self.typed(30)] + self.dialog(8) + self.busy()))
        self.assertEqual(self.last_decision()[2], 'allow-dialog-answered')

    def test_on_a_stale_typed_message_newer_than_the_dialog_does_not_hide_it(self):
        self.assertIsNone(self.ask([self.typed(30)] + self.dialog(9) + [self.typed(5)] + self.busy(), env=ON))
        self.assertEqual(self.last_decision()[2], 'allow-dialog-answered')

    def test_on_a_dialog_with_no_typed_input_at_all_counts(self):
        self.assertIsNone(self.ask(self.dialog(8) + self.busy(), env=ON))

    def test_on_a_dialog_older_than_the_window_does_not(self):
        self.assertDenied(self.ask([self.typed(30)] + self.dialog(20) + self.busy(), env=ON))

    def test_on_a_dialog_that_failed_or_was_dismissed_does_not(self):
        out = self.ask([self.typed(30)] + self.dialog(8, error=True) + self.busy(), env=ON)
        self.assertDenied(out)
        self.assertEqual(self.last_decision()[2], 'deny-absent')   # the typed message is outside the presence window

    def test_on_a_dialog_without_an_answer_yet_does_not(self):
        self.assertDenied(self.ask([self.typed(30), self.tool(8, ASK, 'toolu_open')] + self.busy(), env=ON))

    def test_on_a_window_wider_than_the_presence_window_still_finds_the_dialog(self):
        env = dict(ON, ASK_GATE_PRESENCE_MIN='5')
        self.assertIsNone(self.ask(self.dialog(8) + self.busy(), env=env))
        self.assertDenied(self.ask(self.dialog(8) + self.busy(), env={'ASK_GATE_PRESENCE_MIN': '5'}))

    def test_on_the_deny_texts_name_the_dialog_window_and_off_they_do_not(self):
        off = self.ask([self.typed(30)] + self.busy())['permissionDecisionReason']
        on = self.ask([self.typed(30)] + self.busy(), env=ON)['permissionDecisionReason']
        stale_off = self.ask([self.typed(30), self.typed(5)] + self.busy())['permissionDecisionReason']
        stale_on = self.ask([self.typed(30), self.typed(5)] + self.busy(), env=ON)['permissionDecisionReason']
        for text in (off, stale_off):
            self.assertNotIn('diálogo en esta sesión', text)
        for text in (on, stale_on):
            self.assertIn('ni ha contestado un diálogo en esta sesión hace menos de 15 min', text)
        self.assertIn('no ha escrito en esta sesión en los últimos 20 min', off)   # the old wording is intact

    def test_a_scan_over_budget_counts_as_away(self):
        self.assertEqual(self.run_with_args(ON).strip(), 'deny')

    def test_his_last_message_is_found_from_the_end_however_big_the_conversation(self):
        """I11: here when he wrote 2 minutes ago, away when it was 3 hours ago, and away when it cannot be read in time."""
        item = self.stored()
        source = {'questions': [], 'metadata': {'source': f'ask-queue:{item}'}}
        filler = json.dumps({**self.result(0, 'toolu_x'), 'timestamp': 'WHEN', 'toolUseResult': 'x' * 100_000}, separators=(',', ':'))
        for name, his, since, until, decision in (('here', 2, 180, 3, 'allow-fresh'), ('3 h ago', 181, 180, 0.1, 'deny-absent'),
                                                  ('not read', 19, 15, 0.1, 'deny-timeout')):
            with self.subTest(name):
                records = self.transcript([])
                with open(records, 'w') as fh:
                    lines = [(since - n * (since - until) / 1100, None) for n in range(1100)] + [(his, self.typed(his))]
                    for mins, record in sorted(lines, key=lambda one: -one[0]):
                        fh.write((json.dumps(record) if record else filler.replace('WHEN', self.stamp(mins))) + '\n')
                self.assertGreater(os.path.getsize(records), 100 << 20)
                began = time.monotonic()
                with mock.patch.object(self, 'transcript', lambda _: records):
                    out = self.ask([], tool_input=source)
                self.assertLess(time.monotonic() - began, 6)        # the whole process, on a machine with other work
                os.unlink(records)
                self.assertEqual(self.last_decision()[2], decision)
                self.assertEqual(out is None, name == 'here')
                with open(os.path.join(self.env['ASK_QUEUE_DIR'], 'p-x.jsonl')) as fh:
                    self.assertEqual(json.loads(fh.read())['status'], 'open')
        self.assertIn('Repite la pregunta una vez', out['permissionDecisionReason'])
        self.assertIn('No se ha podido leer a tiempo', out['permissionDecisionReason'])

    def run_with_args(self, env):
        code = LOADER + '''
import json, os, sys, time
lock = load('supervisor_lock')
gate, turns = lock._module('ask_gate'), lock._module('human_turns')
turns.last_human_input = lambda *a: None
def over(*a):
    raise TimeoutError('over budget')
turns.last_dialog_answer = over
payload = {'tool_name': 'AskUserQuestion', 'session_id': 'cli-free', 'transcript_path': sys.argv[2], 'cwd': sys.argv[3],
           'tool_input': {'questions': [], 'metadata': {'source': 'ask-queue:' + sys.argv[4]}}}
out = gate.ask_gate_decide(payload, {})
print(json.loads(out)['hookSpecificOutput']['permissionDecision'] if out else 'allowed')
'''
        path = self.transcript(self.dialog(8))
        r = subprocess.run([sys.executable, '-c', code, ENTRY, path, self.repo_dir, self.stored()], capture_output=True, text=True,
                           env=dict(self.env, **env), timeout=60, cwd=self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout


class SupervisedSessionTest(DialogPresenceBase):
    def setUp(self):
        super().setUp()
        self.supervise()

    def test_off_a_dialog_older_than_the_fresh_window_is_denied_as_today(self):
        self.assertDenied(self.ask([self.typed(30)] + self.dialog(8) + self.busy(), session='cli-work'))
        self.assertEqual(self.last_decision()[2], 'deny-supervised')

    def test_off_a_dialog_inside_the_fresh_window_opens_the_gate_as_today(self):
        self.assertIsNone(self.ask([self.typed(30)] + self.dialog(1) + self.busy(), session='cli-work'))
        self.assertEqual(self.last_decision()[2], 'allow-present-supervised')

    def test_on_a_dialog_inside_the_window_lets_a_supervised_session_ask(self):
        self.assertIsNone(self.ask([self.typed(30)] + self.dialog(8) + self.busy(), session='cli-work', env=ON))
        decision = self.last_decision()
        self.assertEqual(decision[2], 'allow-present-supervised')
        self.assertIn('developer answered a dialog', decision[4])

    def test_on_a_dialog_that_failed_or_is_too_old_is_denied(self):
        self.assertDenied(self.ask([self.typed(30)] + self.dialog(8, error=True) + self.busy(), session='cli-work', env=ON))
        self.assertDenied(self.ask([self.typed(30)] + self.dialog(20) + self.busy(), session='cli-work', env=ON))
        text = self.ask([self.typed(30)] + self.busy(), session='cli-work', env=ON)['permissionDecisionReason']
        self.assertIn('ni ha contestado un diálogo en esta sesión hace menos de 15 min', text)

    def test_off_the_supervised_deny_text_does_not_mention_it(self):
        text = self.ask([self.typed(30)] + self.busy(), session='cli-work')['permissionDecisionReason']
        self.assertNotIn('diálogo en esta sesión', text)

    def test_on_the_cross_project_dialog_branch_opens_with_dialog_presence(self):
        """The branch that lets a session ask for an order given here needs presence; a dialog is presence."""
        with open(self.xlog, 'w') as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time() - 120))}\tcli-work\tdeny-dialog\tx\twhy\n")
        short = {'ASK_GATE_PRESENCE_MIN': '5'}   # the dialog is older than the presence window
        records = self.dialog(8) + self.busy()
        self.assertDenied(self.ask(records, session='cli-work', env=short))
        self.assertIsNone(self.ask(records, session='cli-work', env=dict(short, **ON)))
        self.assertEqual(self.last_decision()[2], 'allow-dialog-supervised')


class OwnerTest(DialogPresenceBase):
    def setUp(self):
        super().setUp()
        self.supervise()

    def test_off_the_supervisor_is_denied_after_the_fresh_window_as_today(self):
        self.assertDenied(self.ask([self.typed(30)] + self.dialog(8) + self.busy(), session='cli-sup'))
        self.assertEqual(self.last_decision()[2], 'owner-deny')

    def test_on_a_dialog_inside_the_window_lets_the_supervisor_ask(self):
        self.assertIsNone(self.ask([self.typed(30)] + self.dialog(8) + self.busy(), session='cli-sup', env=ON))
        self.assertEqual(self.last_decision()[2], 'allow-present-owner')

    def test_on_a_failed_or_old_dialog_does_not_and_the_text_names_the_window(self):
        out = self.ask([self.typed(30)] + self.dialog(8, error=True) + self.busy(), session='cli-sup', env=ON)
        self.assertDenied(out)
        self.assertIn('o un diálogo que haya contestado aquí hace menos de 15 min', out['permissionDecisionReason'])
        self.assertDenied(self.ask([self.typed(30)] + self.dialog(20) + self.busy(), session='cli-sup', env=ON))

    def test_off_the_supervisor_text_does_not_mention_it(self):
        out = self.ask([self.typed(30)] + self.busy(), session='cli-sup')
        self.assertNotIn('un diálogo que haya contestado', out['permissionDecisionReason'])


class NoLimitTest(DialogPresenceBase):
    """`no-limit`: the presence a dialog gives never expires (the developer's decision: the dialogs wait for him)."""

    def test_a_dialog_answered_five_hours_ago_still_counts_for_a_free_session(self):
        self.config_piece(dialog_presence_min='no-limit')
        self.assertIsNone(self.ask([self.typed(30 * HOURS)] + self.dialog(5 * HOURS) + self.busy()))
        decision = self.last_decision()
        self.assertEqual(decision[2], 'allow-dialog-answered')
        self.assertIn('developer answered a dialog', decision[4])

    def test_it_does_not_expire_after_days_and_needs_no_typed_message_at_all(self):
        self.config_piece(dialog_presence_min='no-limit')
        self.assertIsNone(self.ask(self.dialog(3 * 24 * HOURS) + self.busy()))

    def test_the_environment_takes_the_same_word(self):
        self.assertIsNone(self.ask([self.typed(30 * HOURS)] + self.dialog(5 * HOURS) + self.busy(), env=FOREVER))
        self.config_piece(dialog_presence_min='no-limit')
        self.assertDenied(self.ask(self.dialog(5 * HOURS) + self.busy(), env={'ASK_GATE_DIALOG_PRESENCE_MIN': '0'}))

    def test_an_environment_value_that_is_neither_a_number_nor_the_word_is_ignored(self):
        self.assertDenied(self.ask(self.dialog(5 * HOURS) + self.busy(), env={'ASK_GATE_DIALOG_PRESENCE_MIN': 'forever'}))
        self.config_piece(dialog_presence_min='no-limit')
        self.assertIsNone(self.ask(self.dialog(5 * HOURS) + self.busy(), env={'ASK_GATE_DIALOG_PRESENCE_MIN': 'forever'}))

    def test_a_dialog_that_failed_or_never_got_an_answer_still_does_not_count(self):
        self.config_piece(dialog_presence_min='no-limit')
        self.assertDenied(self.ask(self.dialog(5 * HOURS, error=True) + self.busy()))
        self.assertDenied(self.ask([self.tool(5 * HOURS, ASK, 'toolu_open')] + self.busy()))
        self.assertDenied(self.ask([self.typed(30 * HOURS)] + self.busy()))   # no dialog at all

    def test_a_stale_typed_message_newer_than_the_dialog_does_not_hide_it(self):
        self.config_piece(dialog_presence_min='no-limit')
        self.assertIsNone(self.ask(self.dialog(9 * HOURS) + [self.typed(5)] + self.busy()))
        self.assertEqual(self.last_decision()[2], 'allow-dialog-answered')

    def test_a_supervised_session_and_the_supervisor_may_ask_too(self):
        self.config_piece(dialog_presence_min='no-limit')
        self.supervise()
        records = [self.typed(30 * HOURS)] + self.dialog(5 * HOURS) + self.busy()
        self.assertIsNone(self.ask(records, session='cli-work'))
        self.assertEqual(self.last_decision()[2], 'allow-present-supervised')
        self.assertIsNone(self.ask(records, session='cli-sup'))
        self.assertEqual(self.last_decision()[2], 'allow-present-owner')

    def test_the_deny_texts_say_no_dialog_was_ever_answered(self):
        self.config_piece(dialog_presence_min='no-limit')
        free = self.ask([self.typed(30 * HOURS)] + self.busy())['permissionDecisionReason']
        self.assertIn('ni ha contestado ningún diálogo en esta sesión', free)
        self.assertNotIn('de inf min', free)
        self.supervise()
        sup = self.ask([self.typed(30 * HOURS)] + self.busy(), session='cli-work')['permissionDecisionReason']
        self.assertIn('ni ha contestado ningún diálogo en esta sesión', sup)
        owner = self.ask([self.typed(30 * HOURS)] + self.busy(), session='cli-sup')['permissionDecisionReason']
        self.assertIn('o un diálogo que haya contestado aquí', owner)
        self.assertNotIn('aquí hace menos de', owner)

    def test_a_value_that_is_not_a_number_of_minutes_or_the_word_is_off(self):
        # the dialog was answered 20 minutes ago: only a window without a limit would still count it
        for value in ('No-Limit', 'NO-LIMIT', ' no-limit', 'no limit', 'nolimit', 'forever', 'inf', 'ten', '', '15', -5,
                      True, False, None, [], {}, ['no-limit'], float('inf'), float('nan')):
            with self.subTest(value=value):
                self.config_piece(dialog_presence_min=value)
                self.assertDenied(self.ask([self.typed(30)] + self.dialog(20) + self.busy()))
        self.assertNotIn('allow-dialog-answered', [d[2] for d in self.decisions()])

    def test_a_number_still_means_minutes(self):
        self.config_piece(dialog_presence_min=600)
        self.assertIsNone(self.ask([self.typed(30 * HOURS)] + self.dialog(5 * HOURS) + self.busy()))
        self.assertDenied(self.ask([self.typed(30 * HOURS)] + self.dialog(11 * HOURS) + self.busy()))

    def test_a_scan_over_budget_still_counts_as_away(self):
        self.assertEqual(FreeSessionTest.run_with_args(self, FOREVER).strip(), 'deny')
