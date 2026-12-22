"""A supervisor does not clear itself over what the developer has not seen (`recycle_unseen`): deliverables nobody showed
him (B14) and text addressed to him with no sign that he saw it (B15), in `recycle`, in `--apply` and in the PreToolUse
hook of the app's clear_session. What is carried over is shown first by the new conversation."""
import json
import os
import time
import unittest

from scripts.toolkit.tests.pieces import test_session_recycling_baton as bt
from scripts.toolkit.tests.pieces import test_session_recycling_hook as hk

CLEAR = 'mcp__ccd_session_mgmt__clear_session'
H = 60   # minutes
REPLY = 'The export is finished: three files changed and every check passed.'
TICK = 'Quiet round: nothing is waiting for you.'


class UnseenBase(hk.HookBase):
    def setUp(self):
        super().setUp()
        self.env.update(SUPERVISOR_UNSHOWN_TTL='0', SUPERVISOR_UNSHOWN_SETTLE_S='0')

    # --- what the conversation holds, `age` in minutes ------------------------------------------------------------
    @staticmethod
    def said(text, age, stop='end_turn'):
        return {'type': 'assistant', 'timestamp': bt.iso(time.time() - age * 60), 'message': {
            'model': 'm', 'stop_reason': stop, 'content': [{'type': 'text', 'text': text}]}}

    @staticmethod
    def tool(age, name='Bash', call='t1'):
        return {'type': 'assistant', 'timestamp': bt.iso(time.time() - age * 60), 'message': {
            'model': 'm', 'stop_reason': 'tool_use', 'content': [
                {'type': 'tool_use', 'id': call, 'name': name, 'input': {}}]}}

    @staticmethod
    def result(age, call='t1', error=False):
        return {'type': 'user', 'timestamp': bt.iso(time.time() - age * 60), 'message': {'role': 'user', 'content': [
            {'type': 'tool_result', 'tool_use_id': call, 'content': 'ok', 'is_error': error}]}}

    @staticmethod
    def typed(text, age):
        return {'type': 'user', 'timestamp': bt.iso(time.time() - age * 60), 'origin': {'kind': 'human'},
                'message': {'role': 'user', 'content': text}}

    @staticmethod
    def notice(age):
        return {'type': 'user', 'timestamp': bt.iso(time.time() - age * 60), 'origin': {'kind': 'task-notification'},
                'message': {'role': 'user', 'content': '<task-notification>watcher</task-notification>'}}

    def talk(self, *records, cli='cli-sup'):
        """The supervisor's conversation, big enough for T7: `records`, then the reading of its context."""
        return self.transcript(cli, *records, self.call(260000, bt.iso(time.time())))

    def focused(self, age, folder=None):
        """He brought the session on screen `age` minutes ago (in another account's copy of the record with `folder`)."""
        record = dict(titleSource='tool', cliSessionId='cli-sup', lastFocusedAt=int((time.time() - age * 60) * 1000))
        if folder is None:
            self.record('local_sup', 'Supervisora de demo', **record)
            return
        base = self.env['SUPERVISOR_APP_SESSIONS_GLOB']
        path = os.path.join(base.split('*')[0], folder, 'org', 'local_sup.json')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as handle:
            json.dump(dict(record, sessionId='local_sup', title='Supervisora de demo', lastActivityAt=1), handle)

    def deliverable(self):
        folder = os.path.join(self.repo_dir, 'videos', 'demo-a', 'final')
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, 'a.mp4')
        with open(path, 'w') as handle:
            handle.write('x')
        stamp = time.time() - 600
        os.utime(path, (stamp, stamp))
        return path

    # --- the two control points -------------------------------------------------------------------------------------
    def clear(self, target='self', session='cli-sup'):
        """The reason the hook denies the app's clear with, '' when it lets it pass."""
        out = self.hook('PreToolUse', session=session, tool_name=CLEAR, tool_input={'session_id': target})
        if not out:
            return ''
        self.assertEqual(out['hookSpecificOutput']['permissionDecision'], 'deny')
        return out['hookSpecificOutput']['permissionDecisionReason']

    def held(self):
        row = self.rows()['local_sup']
        self.assertEqual(row['runnable'], row['held'] is None)
        self.assertTrue(row['due'])
        return row['held']


class DeliverableTest(UnseenBase):
    def test_a_supervisor_with_an_unshown_deliverable_cannot_clear_itself(self):
        path = self.deliverable()
        for target in ('self', None, 'local_sup'):
            reason = self.clear(target)
            self.assertIn('held=B14', reason, target)
            self.assertIn(os.path.dirname(path), reason)
            self.assertIn('--waive', reason)
        self.assertIsNone(self.marker())

    def test_recycle_and_apply_say_why_and_how_to_resolve_it(self):
        self.deliverable()
        r = self.recycle(check_exit=10)
        self.assertIn('held=B14', r.stdout.splitlines()[0])
        self.assertTrue(r.stdout.splitlines()[1].startswith('HELD B14 '))
        self.assertIn('--waive', r.stdout)
        r = self.apply()
        self.assertEqual(r.returncode, 7)
        self.assertIn('held=B14 local_sup: ', r.stderr)
        self.assertIn('SendUserFile', r.stderr)
        self.assertIsNone(self.marker())

    def test_after_a_waiver_it_runs_and_the_clear_passes(self):
        path = self.deliverable()
        r = self.run_cli('unshown', '--dir', self.repo_dir, '--waive', path, '--why', 'an internal render nobody judges')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.apply().returncode, 0)
        self.assertEqual(self.clear(), '')

    def test_after_showing_it_the_clear_passes(self):
        path = self.deliverable()
        stamp = bt.iso(time.time() - 5)
        self.transcript('shower', {'type': 'assistant', 'timestamp': stamp, 'cwd': self.repo_dir, 'message': {'content': [
            {'type': 'tool_use', 'id': 's1', 'name': 'SendUserFile', 'input': {'files': [path]}}]}},
            {'type': 'user', 'timestamp': stamp, 'message': {'role': 'user', 'content': [
                {'type': 'tool_result', 'tool_use_id': 's1', 'content': '1 files delivered to user.'}]}})
        self.assertIsNone(self.held())
        self.assertEqual(self.clear(), '')

    def test_a_deliverable_made_after_the_apply_still_stops_the_clear(self):
        self.assertEqual(self.apply().returncode, 0)
        self.deliverable()
        reason = self.clear()
        self.assertIn('held=B14', reason)
        self.assertIn('--result declined', reason)

    def test_a_held_recycle_neither_wakes_nor_blocks_the_supervisor(self):
        self.talk()
        self.deliverable()
        r = self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup')
        self.assertNotIn('RECYCLE', r.stdout + r.stderr)
        r = self.run_cli('wait', '--dir', self.repo_dir, '--timeout', '1')
        self.assertNotIn('RECYCLE', r.stdout)
        self.assertNotIn('reciclaje de contexto pendiente', self.stop(armed=True))


class UnreadTextTest(UnseenBase):
    def test_a_reply_he_has_not_seen_holds_both_points(self):
        self.talk(self.typed('export it', 3 * H), self.said(REPLY, 170))
        self.assertEqual(self.held(), 'B15')
        self.assertIn('held=B15', self.clear())
        r = self.apply()
        self.assertEqual(r.returncode, 7)
        self.assertIn('held=B15 local_sup: ', r.stderr)

    def test_the_closing_text_of_an_automatic_turn_holds_too(self):
        self.talk(self.notice(3 * H), self.said(TICK, 170))
        self.assertEqual(self.held(), 'B15')

    def test_text_between_the_tools_of_an_automatic_turn_is_not_addressed_to_him(self):
        self.talk(self.notice(3 * H), self.said('Looking at the queue.', 170, 'tool_use'), self.tool(169), self.result(168))
        self.assertIsNone(self.held())
        self.assertEqual(self.clear(), '')
        self.talk(self.notice(3 * H), self.said('Clearing now.', 170, 'tool_use'))   # its tool call not written yet
        self.assertEqual(self.clear(), '')

    def test_a_reply_written_before_more_tool_calls_counts(self):
        self.talk(self.typed('export it', 3 * H), self.said(REPLY, 170, 'tool_use'), self.tool(169), self.result(168))
        self.assertEqual(self.held(), 'B15')

    def test_the_session_on_screen_after_the_text_releases_it_and_before_does_not(self):
        self.talk(self.typed('export it', 3 * H), self.said(REPLY, 170))
        self.focused(175)
        self.assertEqual(self.held(), 'B15')
        self.focused(60)
        self.assertIsNone(self.held())

    def test_the_newest_focus_among_the_copies_of_the_record_counts(self):
        self.talk(self.typed('export it', 3 * H), self.said(REPLY, 170))
        self.focused(175)
        self.focused(60, folder='other-account')
        self.assertIsNone(self.held())

    def test_his_later_message_or_answered_dialog_releases_it(self):
        self.talk(self.said(REPLY, 4 * H), self.typed('good', 3 * H))
        self.assertIsNone(self.held())
        self.talk(self.said(REPLY, 4 * H), self.tool(200, 'AskUserQuestion', 'q1'), self.result(3 * H, 'q1'))
        self.assertIsNone(self.held())
        self.talk(self.notice(5 * H), self.said(REPLY, 4 * H), self.notice(210), self.tool(200, 'AskUserQuestion', 'q1'),
                  self.result(3 * H, 'q1', error=True))
        self.assertEqual(self.held(), 'B15')   # a dialog he dismissed is no sign

    def test_the_wait_counts_from_the_oldest_text_so_new_turns_do_not_extend_it(self):
        self.talk(self.typed('export it', 10 * H), self.said(REPLY, 9 * H), self.notice(20), self.said(TICK, 10))
        self.assertIsNone(self.held())

    def test_the_wait_is_configurable_and_zero_never_holds(self):
        self.talk(self.typed('export it', 3 * H), self.said(REPLY, 170))
        self.write_config(unread_hold_min=160)
        self.assertIsNone(self.held())
        self.write_config(unread_hold_min=0)
        self.talk(self.typed('export it', 3 * H), self.said(REPLY, 1))
        self.assertIsNone(self.held())


class CarryOverTest(UnseenBase):
    def carried(self):
        self.talk(self.typed('export it', 10 * H), self.said(REPLY, 9 * H), self.notice(20), self.said(TICK, 10))
        r = self.apply()
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.marker()

    def cleared(self):
        """The app cleared it: a new conversation, and the skill read in it."""
        self.carried()
        self.record('local_sup', 'Supervisora de demo', titleSource='tool', cliSessionId='cli-new')
        self.transcript('cli-new', self.call(30000, bt.iso(time.time())))
        self.rows()   # any look at the record observes the clear
        self.assertIn('cleared_at', self.marker())
        path = os.path.join(self.supervisor, 'locks', self.key + '.json')
        lock = json.loads(self.read(path))
        lock.update(skill_seen=time.time() + 1, skill_seen_at=time.time() + 1)
        with open(path, 'w') as handle:
            json.dump(lock, handle)

    def test_past_the_wait_the_texts_are_kept_whole_in_a_private_file(self):
        marker = self.carried()
        path = marker['unread_path']
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        text = self.read(path)
        self.assertIn(REPLY, text)
        self.assertIn(TICK, text)
        self.assertEqual(text.count('enseñar primero'), 2)
        self.assertEqual(len(marker['unread_probes']), 2)
        self.assertEqual(self.clear(), '')

    def test_texts_that_were_on_screen_are_kept_but_not_owed(self):
        self.focused(60)
        self.talk(self.typed('export it', 3 * H), self.said(REPLY, 170))
        self.put(self.baton_text(orders='export it'))
        self.assertEqual(self.apply().returncode, 0)
        self.assertEqual(self.marker()['unread_probes'], [])
        self.assertIn(REPLY, self.read(self.marker()['unread_path']))
        self.assertIn('por si pregunta por ello', self.start('clear'))

    def test_a_clear_by_hand_with_texts_and_no_apply_is_denied(self):
        self.talk(self.typed('export it', 10 * H), self.said(REPLY, 9 * H))
        self.assertIn('recycle --apply', self.clear())

    def test_the_pickup_order_puts_the_texts_first(self):
        path = self.carried()['unread_path']
        text = self.start('clear')
        self.assertIn(path, text)
        self.assertIn('Antes que cualquier otra cosa que le cuentes', text)

    def test_the_new_conversation_owes_them_until_its_final_message_shows_them(self):
        self.cleared()
        path = self.marker()['unread_path']
        for _ in range(2):
            self.assertIn(path, self.stop(armed=True, session='cli-new'))
        self.assertNotIn(path, self.stop(armed=True, session='cli-new'))   # at most `stop_blocks_max` times
        self.assertIn('held=B15', self.clear(session='cli-new'))            # and it cannot clear itself again
        self.stop(armed=True, session='cli-new', last_assistant_message=f'This was left unseen:\n> {REPLY}\n> {TICK}')
        self.assertIn('unread_shown_at', self.marker())
        self.assertEqual(self.clear(session='cli-new'), '')


class UntouchedTest(UnseenBase):
    def test_helpers_and_sessions_without_the_lock_clear_themselves_as_before(self):
        self.deliverable()
        for cli in ('cli-box', 'cli-closer', 'cli-child', 'cli-stranger'):
            self.talk(self.typed('export it', 3 * H), self.said(REPLY, 170), cli=cli)
            self.assertEqual(self.clear(session=cli), '', cli)

    def test_with_recycling_off_nothing_changes(self):
        self.deliverable()
        self.talk(self.typed('export it', 3 * H), self.said(REPLY, 170))
        self.write_config(enabled=False)
        self.assertEqual(self.clear(), '')
        self.assertFalse(os.path.exists(os.path.join(self.supervisor, 'recycle')))

    def test_a_state_that_cannot_be_read_holds(self):
        folder = self.mkdir(os.path.join('home', '.claude', 'supervisor', 'unshown'))
        self.deliverable()
        os.rmdir(folder)
        with open(folder, 'w') as handle:   # a file where the state folder goes
            handle.write('x')
        self.assertEqual(self.held(), 'B14')
        self.assertIn('held=B14', self.clear())


if __name__ == '__main__':
    unittest.main()
