"""Fresh sessions, tested without starting Claude or writing to a developer account."""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_resume_approval_batch import BatchHarness, NOW, batches, cost, ledger

handoff = cost.supervisor_module('handoff')
MODEL = 'claude-sonnet-5-6'


class FreshTests(BatchHarness):
    def setUp(self):
        # Save the real environment before the harness installs its temporary HOME.
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        super().setUp()
        self.set_piece({'fresh_context_tokens': 200000, 'required_sonnet': MODEL, 'notify': False})
        self.cwd = self.project('proj-a')
        Path(self.cwd, 'CLAUDE.md').touch()
        self.old = 'local_original'
        self.app(self.old, 'original')
        self.project_data = handoff.projects.resolve(self.cwd)
        self.key = self.project_data['key']
        self.owner = dict(self.project_data, session_id=self.old, mailbox='local_box', started='a',
                          skill_seen=100, phase='F2', state='running', round=4)
        with handoff.lock.Store() as store:
            store.write(self.key, self.owner)
        for key in ('CLAUDE_CODE_SESSION_ID', 'CLAUDE_CODE_HOST_SESSION_ID'):
            os.environ.pop(key, None)

    def app(self, sid='local_child', cli='child', parent='local_original', model=MODEL, **kwargs):
        path = Path(self.dirs['app'], 'acct', 'org', sid + '.json')
        path.parent.mkdir(parents=True, exist_ok=True)
        record = dict(sessionId=sid, cliSessionId=cli, model=model, cwd=self.cwd,
                      spawnedFrom={'sessionId': parent}, createdAt=(NOW + 1) * 1000)
        path.write_text(json.dumps(dict(record, **kwargs)))

    def ticket(self):
        text = handoff.reserve(self.old, MODEL, NOW)
        self.assertIn('start_session', text)
        self.assertIn('1600', text)
        return re.search('--accept ([a-f0-9]+)', text)[1]

    def test_batch_never_grants_original_and_preserves_a_bounded_packet(self):
        self.questions_session('local_box', 'proj-a')
        self.waiting('proj-a', 'original', ctx=200000)
        batches.sync(now=NOW)
        (bid,) = batches.open_batches()
        self.assertEqual([self.old], batches.dialog(bid, now=NOW)['fresh'])
        reply = batches.answer(bid, approve=[self.old], now=NOW)
        self.assertEqual([], reply['sonnet'])
        self.assertIn(self.old, ledger.pending())
        self.assertEqual([], ledger.approved_unspent(now=NOW))
        self.assertIn('start_session', reply['handoffs'][0])
        (nonce,) = handoff.read()
        self.app(parent='local_box')
        packet = handoff.accept(nonce, 'local_child', NOW + 2, self.cwd)
        self.assertIn('RELEVO OK', packet)
        self.assertIn('texto del despertador', packet)
        self.assertFalse(ledger.pending())
        self.assertFalse(batches.open_batches())
        self.assertTrue(handoff.protected([self.old]))
        for alias in (self.old, 'original'):
            self.assertEqual(ledger.DENIED, self.admit('revive', [alias])['results'][0]['verdict'])
        self.assertNotIn('despertador', handoff.state().read_text())

    def test_his_typed_order_in_another_session_of_the_project_opens_the_relay_from_there(self):
        self.order_from(self.cwd)
        (nonce,) = handoff.read()
        self.app(parent='local_here')
        self.assertIn('RELEVO OK', handoff.accept(nonce, 'local_child', NOW + 2, self.cwd))

    def test_his_typed_order_in_another_project_opens_nothing_and_says_where(self):
        other = self.project('proj-b')
        subprocess.run(['git', 'init', '-q', other], check=True)
        said = self.order_from(other, code=3)
        self.assertIn('«proj-a»', said)
        self.assertIn('Se contesta en', said)
        self.assertFalse(handoff.read())
        self.assertIn(self.old, ledger.pending())

    def test_his_press_on_the_notice_opens_the_relay_whatever_folder_it_opens_in(self):
        """The command of its option, run where the notice was explained to him: a folder of no project."""
        folder = os.path.join(self.tmp, 'explanations')
        os.makedirs(folder)
        self.order_from(folder, notice=True)
        (nonce,) = handoff.read()
        self.app(parent='local_other')
        with self.assertRaises(handoff.Refused):
            handoff.accept(nonce, 'local_child', NOW + 2, self.cwd)
        self.app(parent='local_here')
        self.assertIn('RELEVO OK', handoff.accept(nonce, 'local_child', NOW + 2, self.cwd))
        self.assertFalse(ledger.pending())

    def test_a_relay_that_cannot_be_says_why(self):
        """He is asked about a session of a folder without a project in that folder, and nothing can take it over there."""
        plain = os.path.join(self.tmp, 'plain')
        os.makedirs(plain)
        target = self.seed_stopped('pl', 240000, model='claude-opus-5-5', cwd=plain)
        self.app(target, 'pl', cwd=plain)
        self.admit('revive', [target])
        batches.sync(now=NOW)
        (bid,) = batches.open_batches()
        (said,) = batches.answer(bid, approve=[target], now=NOW)['handoffs']
        self.assertIn('no es un proyecto', said)
        self.assertIn(target, ledger.pending())

    def test_the_notice_of_one_batch_is_no_yes_for_another(self):
        other = self.project('proj-b')
        subprocess.run(['git', 'init', '-q', other], check=True)
        self.order_from(other, code=3, notice='another')
        self.assertFalse(handoff.read())

    def order_from(self, where, code=0, notice=None):
        from datetime import datetime, timezone
        self.waiting('proj-a', 'original', ctx=200000)
        batches.sync(now=NOW)
        self.registry('here', host='local_here', cwd=where)
        self.app('local_here', 'here', cwd=where)
        command = [sys.executable, os.path.join(REPO_ROOT, 'global', 'scripts', 'resume-approval'), 'approve', '--target',
                   self.old, '--order', 'resume it', '--now', str(NOW)]
        if notice:
            (bid,) = batches.open_batches()
            argv = batches._approve([self.old], bid if notice is True else notice)
            command = [*command[:2], *(a.replace('{order}', 'resume it') for a in argv[1:]), '--now', str(NOW)]
        env = dict(os.environ, CLAUDE_CODE_SESSION_ID='here', CLAUDE_CODE_HOST_SESSION_ID='local_here',
                   SUPERVISOR_LOCK_BIN=os.path.join(REPO_ROOT, 'global', 'scripts', 'supervisor-lock'))
        self.assertEqual(3, subprocess.run(command, env=env, capture_output=True).returncode, 'without his message: no')
        self.assertFalse(handoff.read())
        stamps = [datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') for t in (NOW - 60, time.time())]
        self.transcript('here', [{'type': 'user', 'origin': {'kind': 'human'}, 'timestamp': s, 'message': {'content': 'resume it'}}
                                 for s in stamps],
                        cwd=where)
        out = subprocess.run(command, env=env, capture_output=True, text=True, cwd=where)
        self.assertEqual(code, out.returncode, out.stderr)
        self.assertEqual(not code, 'start_session' in out.stdout)
        return out.stdout + out.stderr

    def test_recipient_model_parent_age_directory_expiry_and_replay(self):
        nonce = self.ticket()
        with self.assertRaises(handoff.Refused):
            self.ticket()
        for change in (dict(parent='local_other'), dict(model='claude-opus-5-6'), dict(model='claude-sonnet-5-5'),
                       dict(createdAt=1), dict(cwd=self.tmp), dict(isArchived=True), dict(isFork=True)):
            self.app(**change)
            with self.assertRaises(handoff.Refused, msg=change):
                handoff.accept(nonce, 'local_child', NOW + 2, self.cwd)
        self.app(model='claude-sonnet-5-10')
        with self.assertRaises(handoff.Refused):
            handoff.accept(nonce, 'local_child', NOW + 1000, self.cwd)
        self.assertIn(self.old, handoff.lock.read_locks())
        handoff.accept(nonce, 'local_child', NOW + 2, self.cwd)
        owner = handoff.lock.read_locks()['local_child']
        self.assertNotIn('skill_seen', owner)
        self.assertEqual(('local_box', 4), (owner['mailbox'], owner['round']))
        with self.assertRaises(handoff.Refused):
            handoff.accept(nonce, 'local_child', NOW + 2, self.cwd)

    def test_each_refusal_says_what_it_found_and_what_it_expected(self):
        nonce = self.ticket()
        ticket = handoff.read()[nonce]
        when = lambda at: time.strftime('%H:%M:%S', time.localtime(at))
        for change, found, expected in (
                (dict(sid=self.old), self.old, 'otra'), (dict(cli='original'), 'original', 'otra'),
                (dict(parent='local_other'), 'local_other', self.old), (dict(parent=None), 'nadie', self.old),
                (dict(createdAt=(NOW - 60) * 1000), when(NOW - 60), when(ticket['created'])),
                (dict(forkedFrom='cli-before'), 'cli-before', 'nueva'), (dict(isFork=True), 'bifurcación', 'nueva')):
            self.app(**change)
            with self.assertRaises(handoff.Refused, msg=change) as caught:
                handoff.accept(nonce, change.get('sid', 'local_child'), NOW + 2, self.cwd)
            self.assertIn(found, str(caught.exception))
            self.assertIn(expected, str(caught.exception))
        self.app(self.old, 'original')
        self.app()
        handoff.accept(nonce, 'local_child', NOW + 2, self.cwd)
        owner = handoff.lock.read_locks()['local_child']
        self.assertEqual(owner['reclaimed_from']['session_id'], self.old)

    def test_pause_fallback_and_concurrent_owner_change(self):
        nonce = self.ticket()
        self.app()
        for name in ('pause_of', 'fallback_of'):
            with patch.object(handoff.stopped.providers, name, return_value={'active': True}), self.assertRaises(handoff.Refused):
                handoff.accept(nonce, 'local_child', NOW + 2, self.cwd)
        with handoff.lock.Store() as store:
            store.write(self.key, dict(self.owner, session_id='local_other'))
        with self.assertRaises(handoff.Refused):
            handoff.accept(nonce, 'local_child', NOW + 2, self.cwd)
        self.assertIn('local_other', handoff.lock.read_locks())

    def test_human_hook_counts_cache_skips_children_and_does_not_store_prompt(self):
        payload = dict(session_id='original', prompt='private content')
        def check(ctx, **kw):
            path = self.transcript('original', [{'type': 'assistant', 'message': {'usage': {
                'input_tokens': 1, 'cache_read_input_tokens': ctx - 1}}}], cwd=self.cwd)
            return handoff.prompt(dict(payload, transcript_path=path, **kw))
        self.assertFalse(check(199999))
        self.assertFalse(check(200000, agent_id='a'))
        self.assertFalse(check(200000, prompt=handoff.MARK))
        self.assertIn('start_session', check(200000))
        self.assertNotIn('private content', handoff.state().read_text())
        self.assertNotIn('start_session', check(200001))

    def test_obsidian_and_history_are_scoped_and_exclude_tool_output(self):
        ctx = handoff.handoff_context
        notes = Path(self.tmp, 'notes', 'proj-a')
        notes.mkdir(parents=True)
        readme = notes / 'README.md'
        readme.write_text('---\nrepositorio: /elsewhere\n---')
        (notes / 'Estado.md').write_text('## 2026-01-02\ncurrent\n## 2026-01-01\nobsolete')
        with patch.dict(ctx.brief.settings.CONFIG, brief_notes_root=str(notes.parent)):
            self.assertIsNone(ctx.note(self.project_data))
            readme.write_text(f'---\nrepositorio: {self.cwd}\n---')
            self.assertEqual('## 2026-01-02\ncurrent', ctx.note(self.project_data)['extracto'])
        path = Path(self.dirs['projects'], ctx.transcripts.slug_of(self.cwd), 'original.jsonl')
        path.parent.mkdir()
        rows = [('user', 'x' * 100000), ('user', 'goal'), ('assistant', [{'type': 'text', 'text': 'done'}]),
                ('user', [{'type': 'tool_result', 'content': 'excluded'}])]
        path.write_text('\n'.join(json.dumps({'type': k, 'message': {'content': v}}) for k, v in rows))
        self.assertEqual({'user': 'goal', 'assistant': 'done'}, ctx.recent('original', self.cwd))

    def test_user_prompt_to_new_session_through_real_entry_points(self):
        main = REPO_ROOT / 'global'
        script = main / 'scripts' / 'supervisor-lock'
        hook = main / 'hooks' / 'ask-queue-prompt'
        env = dict(os.environ, SUPERVISOR_LOCK_BIN=str(script))
        path = self.transcript('original', [{'type': 'assistant', 'message': {'usage': {
            'input_tokens': 10, 'cache_read_input_tokens': 250000}}}], cwd=self.cwd)
        payload = dict(cwd=self.cwd, session_id='original', transcript_path=path, prompt='continue')

        def submit(**kw):
            return subprocess.run([sys.executable, hook], cwd=self.cwd, text=True, env=env,
                                  input=json.dumps(dict(payload, **kw)), capture_output=True, check=True).stdout
        self.assertFalse(submit(origin={'kind': 'agent'}))
        self.assertFalse(submit(prompt='<task-notification>'))
        text = json.loads(submit())['hookSpecificOutput']['additionalContext']
        nonce = re.search('--accept ([a-f0-9]+)', text)[1]
        self.app()
        env.update(CLAUDE_CODE_SESSION_ID='child', CLAUDE_CODE_HOST_SESSION_ID='local_child')
        result = subprocess.run([sys.executable, script, 'handoff', '--accept', nonce, '--session', 'local_child'],
                                cwd=self.cwd, env=env, text=True, capture_output=True)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn('RELEVO OK', result.stdout)
        self.assertNotIn('continue', result.stdout)

    def test_rejection_revokes_outstanding_ticket(self):
        self.questions_session('local_box', 'proj-a')
        self.waiting('proj-a', 'original')
        batches.sync(now=NOW)
        (bid,) = batches.open_batches()
        batches.answer(bid, approve=[self.old], now=NOW)
        (nonce,) = handoff.read()
        batches.answer(bid, deny=[self.old], now=NOW + 1)
        self.app(parent='local_box')
        with self.assertRaises(handoff.Refused):
            handoff.accept(nonce, 'local_child', NOW + 2, self.cwd)
        self.assertIn(self.old, handoff.lock.read_locks())

    def test_previous_approval_does_not_spend_on_a_long_context(self):
        self.seed_stopped('original', 200000, cwd=self.cwd)
        ledger.record_decision(self.old, 'approve', estimate={'tokens': 200000}, at=NOW)
        verdict = self.admit('revive', [self.old])['results'][0]
        self.assertEqual('handoff', verdict['rule'])
        self.assertEqual([], ledger.approved_unspent(now=NOW))
        self.assertTrue(handoff.protected([self.old]))

    def test_in_flight_work_is_checked_again_before_transferring_ownership(self):
        nonce = self.ticket()
        self.app()
        with patch.object(handoff, 'background_work', return_value=True), self.assertRaises(handoff.Refused):
            handoff.accept(nonce, 'local_child', NOW + 2, self.cwd)
        self.assertIn(self.old, handoff.lock.read_locks())
        self.assertNotIn('to', handoff.read()[nonce])

    def batch_ticket(self):
        self.questions_session('local_box', 'proj-a')
        self.waiting('proj-a', 'original', ctx=200000)
        batches.sync(now=NOW)
        (bid,) = batches.open_batches()
        batches.answer(bid, approve=[self.old], now=NOW)
        (nonce,) = handoff.read()
        self.app(parent='local_box')
        return bid, nonce

    def awake(self):
        return patch.object(handoff.stopped, 'stopped_info', return_value={'stopped': False, 'event': None, 'ids': []})

    def test_no_relay_when_the_original_woke_up_and_both_are_told(self):
        _, nonce = self.batch_ticket()
        # What it did in the background is not the reason to give: the original is at work again.
        with self.awake(), patch.object(handoff, 'background_work', return_value=True), \
                self.assertRaises(handoff.Refused) as refused:
            handoff.accept(nonce, 'local_child', NOW + 2, self.cwd)
        said = str(refused.exception)
        self.assertIn('ya está despierta', said)
        self.assertIn('archive_session', said)
        self.assertIn(self.old, [lock['session_id'] for lock in handoff.lock.all_lock_files()])
        with self.assertRaises(handoff.Refused):            # the original stops later: the dead ticket gives no second owner
            handoff.accept(nonce, 'local_child', NOW + 3, self.cwd)
        self.assertEqual('', handoff.refused_notice({'session_id': 'other'}, NOW + 4))
        notice = handoff.refused_notice({'session_id': 'original'}, NOW + 4)
        self.assertIn('local_child', notice)
        self.assertIn('ya está despierta', notice)
        self.assertEqual('', handoff.refused_notice({'session_id': 'original'}, NOW + 5))

    def test_a_refused_relay_does_not_block_the_next_one(self):
        _, nonce = self.batch_ticket()
        with self.awake(), self.assertRaises(handoff.Refused):
            handoff.accept(nonce, 'local_child', NOW + 2, self.cwd)
        self.assertIn('--accept', handoff.reserve(self.old, MODEL, NOW + 5))

    def test_a_lock_nobody_can_read_refuses_the_relay_and_tells_both(self):
        """Without it nobody knows what the original is responsible for: the project would be left without a supervisor."""
        _, nonce = self.batch_ticket()
        path = Path(self.dirs['locks']) / 'locks' / (self.key + '.json')
        good = path.read_text()
        path.write_text('{"half')
        with self.assertRaisesRegex(handoff.Refused, 'duplicado'):
            handoff.accept(nonce, 'local_child', NOW + 2, self.cwd)
        self.assertEqual('{"half', path.read_text(), 'nothing is written over it')
        self.assertFalse(handoff.redirected(handoff.read(), [self.old]))
        self.assertIn('local_child', handoff.refused_notice({'session_id': 'original'}, NOW + 3))
        with self.assertRaisesRegex(handoff.Refused, self.key):
            handoff.reserve(self.old, MODEL, NOW + 5)
        path.write_text(good)
        self.assertIn('--accept', handoff.reserve(self.old, MODEL, NOW + 5))

    def test_no_ticket_for_an_original_that_is_awake(self):
        self.questions_session('local_box', 'proj-a')
        self.waiting('proj-a', 'original', ctx=200000)
        batches.sync(now=NOW)
        (bid,) = batches.open_batches()
        with self.awake():
            reply = batches.answer(bid, approve=[self.old], now=NOW)
        self.assertIn('ya está despierta', reply['handoffs'][0])
        self.assertEqual({}, handoff.read())

    def test_a_stranger_cannot_kill_the_ticket(self):
        _, nonce = self.batch_ticket()
        self.app('local_x', 'x', parent='local_other')
        with self.awake(), self.assertRaises(handoff.Refused):
            handoff.accept(nonce, 'local_x', NOW + 2, self.cwd)
        self.assertNotIn('refused', handoff.read()[nonce])

    def test_the_refusal_reaches_the_original_in_any_turn_it_runs(self):
        _, nonce = self.batch_ticket()
        with self.awake(), self.assertRaises(handoff.Refused):
            handoff.accept(nonce, 'local_child', NOW + 2, self.cwd)
        main = REPO_ROOT / 'global'
        out = subprocess.run([sys.executable, main / 'hooks' / 'ask-queue-prompt'], cwd=self.cwd, text=True,
                             env=dict(os.environ, SUPERVISOR_LOCK_BIN=str(main / 'scripts' / 'supervisor-lock')),
                             input=json.dumps({'cwd': self.cwd, 'session_id': 'original', 'prompt': '<task-notification>'}),
                             capture_output=True, check=True).stdout
        self.assertIn('local_child', out)
