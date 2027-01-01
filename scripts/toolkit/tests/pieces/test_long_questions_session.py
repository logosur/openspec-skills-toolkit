"""A questions session whose thread is long never blocks the question it has to present (change account-switch-wakes): no notice
reopens it, its supervisor opens a fresh one by the verified relay, and what is missing is named as such.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_long_questions_session -v   (from the repository root)
"""
import json
import os
import re
import subprocess
import sys
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces import test_account_switch_hard_cases as hard
from scripts.toolkit.tests.pieces import test_resume_question_delivery as delivery
from scripts.toolkit.tests.pieces.test_resume_question_delivery import HOUR, LOCK, NOW, SCRIPT, batches, ledger
import resume_cost as cost
import resume_desk as desk

MODEL = 'claude-sonnet-5-6'
LIMITS = {'fresh_context_tokens': 200000, 'required_sonnet': MODEL, 'ask_from_tokens': 100000}


class LongQuestionsTests(delivery.DeliveryWorld):
    """The real commands and the real gate, with the limit of the long threads on."""

    def setUp(self):
        super().setUp()
        self.set_piece(LIMITS)
        self.cwd = self.project('proj-a')
        subprocess.run(['git', 'init', '-q', self.cwd], check=True)
        self.key = cost.supervisor_module('projects').resolve(self.cwd)['key']
        self.title = self.title_for('proj-a')
        self.lock_file = os.path.join(self.dirs['locks'], 'locks', self.key + '.json')
        os.makedirs(os.path.dirname(self.lock_file), exist_ok=True)
        self.registry('cli-sup', host='local_sup', cwd=self.cwd)
        self.app('local_sup', 'cli-sup', None, title='Supervisión de proj-a')
        owner = dict(cost.supervisor_module('projects').resolve(self.cwd), project='proj-a', session_id='local_sup', mailbox='local_q',
                     started='a', state='running', phase='F2', round=1,
                     heartbeat=cost.supervisor_module('util').now_iso())
        with open(self.lock_file, 'w') as fh:
            json.dump(owner, fh)

    def app(self, sid, cli, parent, **extra):
        path = os.path.join(self.dirs['app'], 'acct', 'org', sid + '.json')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as fh:
            json.dump(dict({'sessionId': sid, 'cliSessionId': cli, 'cwd': self.cwd, 'model': MODEL, 'createdAt': (NOW + 1) * 1000,
                            'lastActivityAt': NOW * 1000, 'isArchived': False},
                           **({'spawnedFrom': {'sessionId': parent}} if parent else {}), **extra), fh)

    def scene(self, ctx=300000):
        """A worker that waits for his yes, and a stopped questions session of `ctx` tokens that has to ask him."""
        self.waiting('proj-a', 'cli-a1', ctx=150000)
        self.questions_session('local_q', 'proj-a')
        self.asker(ctx)
        batches.sync(now=NOW)
        (bid,) = batches.open_batches()
        return bid

    def asker(self, ctx, *blocks):
        self.seed_stopped('cli-local_q', ctx, model='claude-opus-5-5', at=NOW - 3 * HOUR, host='local_q', cwd=self.cwd)
        self.transcript('cli-local_q', [{'type': 'assistant', 'message': {
            'usage': {'input_tokens': 1, 'cache_read_input_tokens': ctx}, 'content': list(blocks)}}],
            cwd=self.cwd, mtime=NOW - 3 * HOUR)

    def lock_cli(self, *args, code=0, session='cli-sup', host='local_sup'):
        env = dict(self.env, CLAUDE_CODE_SESSION_ID=session, CLAUDE_CODE_HOST_SESSION_ID=host, RESUME_APPROVAL_NOW=str(NOW))
        out = subprocess.run([sys.executable, LOCK, *args], capture_output=True, text=True, env=env, cwd=self.cwd, timeout=60)
        self.assertEqual(code, out.returncode, out.stdout + out.stderr)
        return out.stdout + out.stderr

    def test_no_pass_plans_a_notice_the_gate_refuses(self):
        self.scene()
        for _ in range(2):
            self.assertEqual([], json.loads(self.revive('--json'))['targets'])
            self.assertIn('LONG-QUESTION local_q', self.revive())
        with open(self.env['CROSS_PROJECT_GATE_REVIVE']) as fh:
            (entry,) = [e for e in json.load(fh).values() if e.get('kind') == 'resume-question']
        self.assertEqual(0, entry['attempts'])

    def test_a_short_one_is_told_as_always(self):
        bid = self.scene(ctx=150000)
        (target,) = json.loads(self.revive('--json'))['targets']
        self.assertEqual(('local_q', [bid]), (target['session_id'], target['batches']))
        self.assertEqual('allow', self.send('local_q', target['message']))

    def test_an_archived_one_is_brought_back_before_the_batch_is_delivered(self):
        bid = self.scene(ctx=150000)
        put = lambda archived: self.app('local_q', 'cli-local_q', None, title=self.title, isArchived=archived)
        put(True)
        beat = self.lock_cli('beat', '--session', 'local_sup')
        self.assertIn(f'ASKDUE {bid} ', beat)
        self.assertIn('`unarchive_session` de local_q', beat)
        self.assertEqual([], [t for t in json.loads(self.revive('--json'))['targets'] if t['session_id'] == 'local_q'])
        self.assertIn(bid, batches.open_batches())
        put(False)
        self.assertNotIn('unarchive_session', self.lock_cli('beat', '--session', 'local_sup'))
        (target,) = json.loads(self.revive('--json'))['targets']
        self.assertEqual(('local_q', [bid]), (target['session_id'], target['batches']))

    def test_the_refusal_says_who_will_ask(self):
        self.scene()
        reason = self.reason('local_q', batches.pending_wakes()[0]['text'], cwd=self.cwd)
        self.assertIn('handoff --questions', reason)
        self.assertIn('primera sesión de ese proyecto en la que él escriba', reason)

    def test_its_supervisor_opens_a_fresh_one_that_asks_at_once(self):
        bid = self.scene()
        self.admit('rc', ['local_q'])      # it is in its own batch too
        batches.sync(now=NOW)
        beat = self.lock_cli('beat', '--session', 'local_sup')
        self.assertIn('handoff --questions', beat)
        self.assertIn(bid, beat)
        text = self.lock_cli('handoff', '--questions', '--session', 'local_sup')
        self.assertIn('start_session', text)
        self.assertRegex(text, 'título "[^"]*proj-a"')
        nonce = re.search('--accept ([a-f0-9]+)', text)[1]
        created = cost.now_of(None) + 1
        self.app('local_new', 'cli-new', 'local_sup', title=self.title, createdAt=created * 1000)
        self.registry('cli-new', host='local_new', cwd=self.cwd)
        said = self.lock_cli('handoff', '--accept', nonce, '--session', 'local_new', session='cli-new', host='local_new')
        self.assertIn('RELEVO OK', said)
        self.assertIn(f'resume-approval show {bid} --dialog', said)
        with open(self.lock_file) as fh:
            self.assertEqual('local_new', json.load(fh)['mailbox'])
        batches.sync(now=NOW + 60)
        batch = batches.open_batches()[bid]
        self.assertEqual(['local_new'], [s['local'] for s in batch['questions_sessions']])
        self.assertEqual(['local_cli-a1'], [t for t in batch['targets']], 'the old one is nobody any more')
        self.assertTrue(batch['wake']['delivered_at'], 'it was just told')
        self.assertEqual([], json.loads(self.revive('--json'))['targets'])
        self.assertNotIn('handoff --questions', self.lock_cli('beat', '--session', 'local_sup'))

    def test_a_dialog_lost_with_its_process_does_not_hold_the_relay(self):
        self.scene()
        self.asker(300000, {'type': 'tool_use', 'id': 't1', 'name': 'AskUserQuestion', 'input': {}})
        self.assertIn('pregunta en curso', self.lock_cli('handoff', '--questions', '--session', 'local_sup', code=1))
        os.remove(os.path.join(self.dirs['sessions'], 'cli-local_q.json'))      # its process is gone, and the dialog with it
        self.assertIn('start_session', self.lock_cli('handoff', '--questions', '--session', 'local_sup'))

    def test_only_its_supervisor_and_only_for_a_long_one_that_is_stopped(self):
        self.scene(ctx=150000)
        self.assertIn('Relevo', self.lock_cli('handoff', '--questions', '--session', 'local_sup', code=1))
        self.asker(300000)
        self.assertIn('Relevo', self.lock_cli('handoff', '--questions', '--session', 'local_cli-a1', code=1))
        self.registry('cli-local_q', host='local_q', cwd=self.cwd, status='busy')
        self.assertIn('Relevo', self.lock_cli('handoff', '--questions', '--session', 'local_sup', code=1))
        self.assertFalse(cost.supervisor_module('handoff').read())

    def test_what_is_missing_is_named_and_he_is_told_once(self):
        log = self.notifier()
        self.set_piece(dict(LIMITS, notify=True))
        bid = self.scene()
        for n in range(3):
            batches.sync(now=NOW + n * 900)
        (notice,) = self.notified(log)
        self.assertIn('hilo largo', notice)
        self.assertIn('primera sesión de ese proyecto en la que escribas', notice)
        listed = subprocess.run([sys.executable, SCRIPT, 'list'], capture_output=True, text=True, env=self.env).stdout
        self.assertIn('hilo largo', next(x for x in listed.splitlines() if bid in x))

    def test_one_that_becomes_long_later_is_told_too_and_only_then(self):
        log = self.notifier()
        self.set_piece(dict(LIMITS, notify=True))
        self.scene(ctx=150000)
        self.assertNotIn('hilo largo', self.notified(log)[0])
        self.asker(300000)
        for n in range(1, 4):
            batches.sync(now=NOW + n * 900)
        self.assertEqual(2, len(self.notified(log)))
        self.assertIn('hilo largo', self.notified(log)[1])

    def test_he_is_asked_where_he_types_in_its_project_without_waiting_for_it(self):
        bid = self.scene()
        subprocess.run(['git', 'init', '-q', self.project('proj-c')], check=True)
        self.registry('other', host='local_other', cwd=self.project('proj-c'))
        self.registry('one', host='local_one', cwd=self.cwd)
        self.assertEqual([], desk.take('other', NOW))
        self.assertEqual([bid], desk.take('one', NOW))


class StatusTests(hard.World):

    def test_status_and_audit_say_that_the_question_has_not_reached_him(self):
        self.set_piece({'after_switch_supervisors': False})
        self.start(supervisors=2)
        self.claim('c0')
        ledger._write_json('batches.json', {'b1': {'status': 'open', 'targets': ['local_sup0', 'local_sup1']}})
        with mock.patch.object(batches, 'blocked', return_value='su sesión de preguntas tiene un hilo largo'):
            rows = self.mod.supervisors_stopped(self.event())
        self.assertEqual(2, len(rows))
        for row in rows:
            self.assertIn('la pregunta no te ha llegado', row['why'])
            self.assertIn('hilo largo', row['why'])


if __name__ == '__main__':
    unittest.main()
