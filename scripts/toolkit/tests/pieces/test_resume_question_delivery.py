"""The question about expensive resumes reaches the questions session (change resume-question-delivery).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_resume_question_delivery -v   (from the repository root)

`BatchStoreTests` works on the real batch store and the repository's ask-queue; `ReviveQuestionTests` on `supervisor-lock
revive` against a stand-in `resume-approval`; `DeliveryEndToEnd` on the real command, the real revive and the real sender
gate. The HOME, the registry, the transcripts and the app records are synthetic: no real session is read or written to.
"""
import json
import os
import subprocess
import sys
import time
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces._fake_approval import FakeApproval
from scripts.toolkit.tests.pieces.test_resume_approval import HOUR, NOW, SCRIPT
from scripts.toolkit.tests.pieces.test_resume_approval_batch import ASK_QUEUE, BatchHarness
from scripts.toolkit.tests.pieces.test_supervisor_lock import ApiErrorBase

import resume_batch as batches   # noqa: E402
import resume_ledger as ledger   # noqa: E402

HOOK = str(REPO_ROOT / 'global' / 'hooks' / 'cross-project-message-gate')
LOCK = str(REPO_ROOT / 'global' / 'scripts' / 'supervisor-lock')
SEND_TOOL = 'mcp__ccd_session_mgmt__send_message'


class Base(BatchHarness):

    def back_at_work(self, cli, project='proj-a'):
        """The session has a process in a turn now: it is not stopped any more."""
        self.registry(cli, status='busy', cwd=self.project(project))

    def open_one(self):
        (pair,) = batches.open_batches().items()
        return pair

    def store(self, data):
        with open(os.path.join(self.dirs['piece'], 'batches.json'), 'w') as fh:
            json.dump(data, fh)

    def queue_item(self, project, key='resume-approval:proj-a', **env):
        out = subprocess.run([sys.executable, ASK_QUEUE, 'add', '--project', self.project(project), '--question', 'q?',
                              '--default', 'No reanudar', '--why', 'w', '--blocks', 'b', '--key', key, '--resume'],
                             capture_output=True, text=True, env=dict(os.environ, **env))
        self.assertEqual(0, out.returncode, out.stderr)
        return out.stdout.strip()


class BatchStoreTests(Base):

    def setUp(self):
        super().setUp()
        self.questions_session('local_q', 'proj-a')

    def refreshed(self):
        out = self.run_cli('wake', '--refresh', *batches.open_batches(), '--json', '--now', str(NOW))
        self.assertEqual(0, out.returncode, out.stderr)
        return json.loads(out.stdout)

    def test_a_batch_whose_sessions_are_all_back_owes_no_question(self):
        self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        bid, _ = self.open_one()
        self.assertEqual([bid], [w['batch'] for w in self.refreshed()])
        self.back_at_work('cli-a1')
        self.assertEqual([], self.refreshed())
        self.assertEqual({}, batches.open_batches())
        self.assertEqual('closed', self.queue_items('proj-a')[0]['status'])

    def test_a_session_that_is_cheap_now_leaves_the_batch_and_the_others_stay_with_their_waker_and_text(self):
        cheap = self.waiting('proj-a', 'cli-a1', source='rc', text='el de a1')
        dear = self.waiting('proj-a', 'cli-a2', ctx=300000, source='rc', text='el de a2')
        batches.sync(now=NOW)
        self.set_piece({'ask_from_tokens': 280000, 'ask_from_pct': 99})
        (wake,) = self.refreshed()
        self.assertEqual([dear], batches.open_batches()[wake['batch']]['targets'])
        self.assertNotIn(cheap, ledger.pending())
        self.assertEqual(('rc', 'el de a2'), (ledger.pending()[dear]['source'], ledger.pending()[dear]['text']))

    def test_the_questions_session_that_waits_in_its_own_batch_is_woken_and_is_not_asked_about(self):
        other = self.waiting('proj-a', 'cli-a1')
        asker = self.seed_stopped('cli-local_q', 300000, model='claude-opus-5-5', host='local_q', cwd=self.project('proj-a'))
        self.assertEqual('WAIT approval', self.verdict_of(self.admit('rc', [asker]), asker)['verdict'])
        batches.sync(now=NOW)
        (wake,) = self.refreshed()
        self.assertEqual('local_q', wake['session'])
        self.registry('cli-local_q', host='local_q', status='busy', cwd=self.project('proj-a'))   # the wake started it
        view = json.loads(self.run_cli('show', wake['batch'], '--json', '--now', str(NOW)).stdout)
        self.assertEqual([other], [s['session'] for s in view['sessions']])
        self.assertEqual([other], list(ledger.pending()))
        self.assertEqual([], batches.answer(wake['batch'], deny=[other], now=NOW)['left'])
        self.assertEqual({}, batches.open_batches())

    def test_the_session_that_runs_the_dialog_is_left_out_although_the_registry_does_not_show_its_turn(self):
        other = self.waiting('proj-a', 'cli-a1')
        asker = self.seed_stopped('cli-local_q', 300000, model='claude-opus-5-5', host='local_q', cwd=self.project('proj-a'))
        self.admit('rc', [asker])
        batches.sync(now=NOW)
        bid, _ = self.open_one()
        with mock.patch.dict(os.environ, CLAUDE_CODE_SESSION_ID='cli-local_q'):
            view = batches.dialog(bid, now=NOW)
        self.assertEqual([other], [s['session'] for s in view['sessions']])

    def test_a_batch_with_only_the_questions_session_owes_nothing(self):
        asker = self.seed_stopped('cli-local_q', 300000, model='claude-opus-5-5', host='local_q', cwd=self.project('proj-a'))
        self.admit('rc', [asker])
        batches.sync(now=NOW)
        self.assertEqual([], batches.pending_wakes())
        self.assertEqual([], batches.tick_lines(now=NOW))

    def test_the_questions_session_joining_its_batch_later_is_not_a_second_wake(self):
        self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        bid, _ = self.open_one()
        batches.wake_done(bid, now=NOW)
        asker = self.seed_stopped('cli-local_q', 300000, model='claude-opus-5-5', host='local_q', cwd=self.project('proj-a'))
        self.admit('rc', [asker])
        batches.sync(now=NOW + 60)
        self.assertEqual([], batches.pending_wakes())
        self.waiting('proj-a', 'cli-a2', ctx=300000)
        batches.sync(now=NOW + 120)
        self.assertEqual([bid], [w['batch'] for w in batches.pending_wakes()])

    def test_a_dialog_with_nothing_left_says_so_and_offers_nothing(self):
        self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        bid, _ = self.open_one()
        self.back_at_work('cli-a1')
        out = self.run_cli('show', bid, '--dialog', '--now', str(NOW))
        self.assertEqual(0, out.returncode, out.stderr)
        self.assertIn('Ya no hay nada que decidir', out.stdout)
        self.assertNotIn('Opciones', out.stdout)

    # -- one batch per project ---------------------------------------------------------------------------------------

    def duplicated(self, delivered=(None, None, None)):
        """Three open batches of one project that repeat its two sessions, as sessions of three subprojects left them."""
        t1, t2 = self.waiting('proj-a', 'cli-a1'), self.waiting('proj-a', 'cli-a2', ctx=300000)
        cwd = self.project('proj-a')
        data = {}
        for n, (targets, at) in enumerate(zip(([t1, t2], [t1], [t1, t2]), delivered)):
            bid = self.queue_item('proj-a') if n == 0 else f'q-old-{n}'
            data[bid] = {'id': bid, 'item': bid, 'project': 'proj-a', 'cwd': cwd, 'status': 'open', 'created': NOW - 9 + n,
                         'updated': NOW - 9, 'targets': targets, 'notified_at': None,
                         'questions_sessions': [{'local': 'local_q', 'cli': 'cli-local_q', 'title': 't'}],
                         'wake': {'session': 'local_q', 'text': f'[reanudación] {bid}', 'requested_at': NOW - 9,
                                  'delivered_at': at}}
        self.store(data)
        return [t1, t2], list(data)

    def test_the_open_batches_of_one_project_become_one_and_each_session_is_asked_about_once(self):
        targets, ids = self.duplicated()
        batches.sync(now=NOW)
        bid, batch = self.open_one()
        self.assertEqual(ids[0], bid)
        self.assertEqual(sorted(targets), batch['targets'])
        self.assertEqual([bid], [w['batch'] for w in batches.pending_wakes()])
        for old in ids[1:]:
            self.assertEqual(('closed', bid), (batches.find_batch(old)['status'], batches.find_batch(old)['merged_into']))

    def test_the_id_of_a_merged_batch_still_shows_and_answers_the_one_that_is_left(self):
        targets, ids = self.duplicated()
        batches.sync(now=NOW)
        self.assertEqual(ids[0], batches.dialog(ids[1], now=NOW)['batch'])
        self.assertEqual([], batches.answer(ids[2], deny=targets, now=NOW)['left'])
        self.assertEqual({}, batches.open_batches())

    def test_merging_does_not_ask_again_about_sessions_the_questions_session_was_told_of(self):
        self.duplicated(delivered=(None, None, NOW - 5))
        batches.sync(now=NOW)
        self.open_one()
        self.assertEqual([], batches.pending_wakes())

    def test_the_session_that_runs_the_sync_does_not_split_the_batch_of_a_project(self):
        self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        bid, _ = self.open_one()
        config = os.path.join(self.dirs['config'], 'supervision.json')
        with open(config, 'w') as fh:
            json.dump({'subprojects': {'proj-a': {'part': {'match': ['part']}}}}, fh)
        with mock.patch.dict(os.environ, CLAUDE_CODE_SESSION_ID='cli-part', CLAUDE_CODE_HOST_SESSION_ID='local_part'), \
                mock.patch.object(batches.subprocess, 'run', wraps=subprocess.run) as run:
            batches.sync(now=NOW + 60)
        self.assertEqual([bid], list(batches.open_batches()))
        queue = [call for call in run.call_args_list if ASK_QUEUE in call.args[0]]
        self.assertTrue(queue)
        for call in queue:
            self.assertFalse(set(batches.CALLER_ENV) & set(call.kwargs['env']), call)

    # -- who is told -------------------------------------------------------------------------------------------------

    def test_a_question_moves_to_the_questions_session_that_replaced_an_archived_one(self):
        self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        bid, _ = self.open_one()
        batches.wake_done(bid, now=NOW)
        os.unlink(os.path.join(self.dirs['app'], 'acct', 'org', 'local_q.json'))
        batches.sync(now=NOW + 60)
        self.assertEqual([], batches.pending_wakes(), 'nobody to ask yet: nothing changes')
        self.questions_session('local_new', 'proj-a')
        batches.sync(now=NOW + 120)
        self.assertEqual(['local_new'], [w['session'] for w in batches.pending_wakes()])

    def test_a_delivery_recorded_while_a_sync_runs_is_not_lost(self):
        self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        bid, _ = self.open_one()
        real = batches.figures

        def slow(*args, **kwargs):
            batches.wake_done(bid, now=NOW + 1)
            return real(*args, **kwargs)
        with mock.patch.object(batches, 'figures', slow):
            batches.sync(now=NOW + 60)
        self.assertEqual([], batches.pending_wakes())


class ReviveQuestionTests(ApiErrorBase):

    def setUp(self):
        super().setUp()
        self.fake = FakeApproval(self.tmp)
        self.env['SUPERVISOR_RESUME_APPROVAL'] = self.fake.path
        self.cwd = self.repo('proj-a')
        self.session('local_q', 'cli-q', self.cwd, 'Preguntas de la supervisión de proj-a', [self.said(9000)], live=False)

    def owe(self, *ids, session='local_q', cwd=None, at=1.0):
        return [{'session': session, 'batch': b, 'project': 'proj-a', 'cwd': cwd or self.cwd, 'requested_at': at,
                 'delivered_at': None, 'text': f'[reanudación] hay una tanda: `resume-approval show {b} --dialog`.'}
                for b in ids]

    def questions(self, out):
        return [t for t in out['targets'] if t['reason'] == 'resume-question']

    def note(self, out, start):
        self.assertTrue([n for n in out['notes'] if n.startswith(start)], out['notes'])

    def assertHeld(self, start):
        out = self.plan()
        self.assertEqual([], self.questions(out), out)
        self.note(out, start)
        self.assertEqual(0, self.revive_state()['resume-question:local_q']['attempts'])

    def test_an_owed_question_is_planned_with_its_text_its_batch_and_its_digest(self):
        self.fake.wakes(self.owe('b1'))
        (target,) = self.questions(self.plan())
        self.assertEqual(('local_q', 'resume-question:local_q', ['b1'], 1),
                         (target['session_id'], target['key'], target['batches'], target['attempt']))
        self.assertEqual(self.owe('b1')[0]['text'], target['message'])
        entry = self.revive_state()['resume-question:local_q']
        self.assertEqual(('resume-question', 'local_q', 'cli-q', ['b1']),
                         (entry['kind'], entry['session'], entry['cli'], entry['batches']))
        self.assertTrue(entry['message_sha'])
        self.assertEqual([], self.fake.admits(), 'the question itself asks for no approval')

    def test_one_message_names_every_batch_of_a_questions_session(self):
        self.fake.wakes(self.owe('b1', 'b2', 'b3'))
        (target,) = self.questions(self.plan())
        self.assertTrue(target['message'].startswith('[reanudación]'))
        for batch in ('b1', 'b2', 'b3'):
            self.assertIn(f'resume-approval show {batch} --dialog', target['message'])
        self.assertEqual(['b1', 'b2', 'b3'], target['batches'])

    def test_a_question_with_nothing_left_to_decide_is_not_planned(self):
        self.fake.wakes(self.owe('b1', 'b2'))
        self.fake.config(nothing_left=['b1'])
        (target,) = self.questions(self.plan())
        self.assertEqual(['b2'], target['batches'])
        self.fake.wakes(self.owe('b1', at=2.0))
        self.age_plans(3600)
        self.assertHeld('NONE-QUESTION local_q')

    def test_an_alive_and_idle_questions_session_is_told_and_one_in_a_turn_is_not(self):
        self.fake.wakes(self.owe('b1'))
        records = [self.said(9000)]
        self.session('local_q', 'cli-q', self.cwd, 'Preguntas de la supervisión de proj-a', records, status='busy')
        self.assertHeld('BUSY-QUESTION local_q')
        self.session('local_q', 'cli-q', self.cwd, 'Preguntas de la supervisión de proj-a', records)
        self.assertEqual(1, len(self.questions(self.plan())))

    def test_an_open_dialog_is_not_answered_by_the_message_and_a_lost_one_does_not_hold_it(self):
        self.fake.wakes(self.owe('b1'))
        asking = {'type': 'assistant', 'timestamp': self.stamp(300), 'message': {'role': 'assistant', 'content': [
            {'type': 'tool_use', 'id': 't1', 'name': 'AskUserQuestion', 'input': {}}]}}
        self.session('local_q', 'cli-q', self.cwd, 'Preguntas de la supervisión de proj-a', [asking])
        self.assertHeld('HUMAN-QUESTION local_q')
        os.unlink(os.path.join(self.cli, 'cli-q.json'))   # the app was reopened: its process, and the dialog, are gone
        self.assertEqual(1, len(self.questions(self.plan())))

    def test_a_missing_or_an_archived_questions_session_is_not_told(self):
        self.fake.wakes(self.owe('b1'))
        path = self.record('local_q', 'Preguntas de la supervisión de proj-a', cwd=self.cwd, isArchived=True)
        self.assertHeld('GONE-QUESTION local_q')
        os.unlink(path)
        self.assertHeld('GONE-QUESTION local_q')

    def test_a_paused_project_is_not_told_and_does_not_hold_another_one(self):
        other = self.repo('proj-b')
        paused = os.path.join(self.tmp, 'pause-bin')
        with open(paused, 'w') as fh:
            fh.write(f'def paused_marker(path):\n    return {{"by": "test"}} if str(path).startswith({other!r}) else None\n')
        self.env['PROJECT_PAUSE_BIN'] = paused
        self.fake.wakes(self.owe('b1', cwd=other))
        self.assertHeld('HOLD-QUESTION local_q')
        self.fake.wakes(self.owe('b1', cwd=other) + self.owe('b2'))
        (target,) = self.questions(self.plan())
        self.assertEqual(['b2'], target['batches'])

    def test_the_reserve_mode_holds_the_question_until_its_end(self):
        script = os.path.join(self.home, '.claude', 'scripts', 'fallback-mode')
        os.makedirs(os.path.dirname(script), exist_ok=True)
        with open(script, 'w') as fh:
            fh.write('# test double: only its presence matters\n')
        state = os.path.join(self.home, '.claude', 'state', 'fallback-mode', 'state.json')
        os.makedirs(os.path.dirname(state), exist_ok=True)
        with open(state, 'w') as fh:
            json.dump({'mode': 'fallback', 'episode': 4, 'since': time.time() - 300, 'written_at': time.time()}, fh)
        self.fake.wakes(self.owe('b1'))
        self.assertHeld('HOLD-QUESTION local_q')
        os.unlink(state)
        self.assertEqual(1, len(self.questions(self.plan())))

    def test_the_spacing_and_the_attempts_are_those_of_every_reason(self):
        self.fake.wakes(self.owe('b1'))
        for attempt in (1, 2, 3):
            (target,) = self.questions(self.plan())
            self.assertEqual(attempt, target['attempt'])
            again = self.plan()
            self.assertEqual([], self.questions(again))
            self.note(again, 'WAIT-QUESTION local_q' if attempt < 3 else 'GIVEUP-QUESTION local_q')
            self.age_plans(3600)
        out = self.plan()
        self.assertEqual([], self.questions(out))
        self.note(out, 'GIVEUP-QUESTION local_q')
        self.fake.wakes(self.owe('b1', at=2.0))   # the batch grew: a new question
        self.assertEqual(1, self.questions(self.plan())[0]['attempt'])

    def test_a_batch_that_grows_does_not_shorten_the_spacing(self):
        self.fake.wakes(self.owe('b1'))
        self.plan()
        self.fake.wakes(self.owe('b1', at=2.0))
        self.assertEqual([], self.questions(self.plan()))

    def test_a_delivered_question_is_settled_for_every_batch_and_not_told_again(self):
        self.fake.wakes(self.owe('b1', 'b2'))
        self.plan()
        sent = self.run_cli('revive', '--sent', 'local_q', '--delivery', 'delivered')
        self.assertEqual(0, sent.returncode, sent.stderr)
        self.assertEqual([], self.fake.wakes())
        self.age_plans(3600)
        self.assertEqual([], self.questions(self.plan()))
        self.assertNotIn('resume-question:local_q', self.revive_state())

    def test_a_send_that_failed_leaves_the_question_owed_for_the_next_pass(self):
        self.fake.wakes(self.owe('b1'))
        self.plan()
        self.run_cli('revive', '--sent', 'local_q', '--delivery', 'error')
        self.assertEqual(['b1'], [w['batch'] for w in self.fake.wakes()])
        self.age_plans(3600)
        self.assertEqual(2, self.questions(self.plan())[0]['attempt'])

    def test_the_question_goes_before_the_other_targets_when_the_list_is_cut(self):
        for n in range(3):
            self.session(f'local_w{n}', f'cli-w{n}', self.repo(f'proj-{n}'), f'proj-{n} · tarea', [self.error(300 + n)],
                         live=False)
        self.fake.wakes(self.owe('b1'))
        config = self.mkdir('config-one')
        with open(os.path.join(config, 'supervision.json'), 'w') as fh:
            json.dump({'revive_max_per_pass': 1}, fh)
        out = self.plan(CLAUDE_TOOLKIT_CONFIG_DIR=config)
        self.assertEqual(['resume-question'], [t['reason'] for t in out['targets']], out)

    def test_an_approval_that_is_off_or_does_not_answer_plans_nothing_and_forgets_nothing(self):
        self.fake.wakes(self.owe('b1'))
        self.plan()
        self.fake.config(crash=True)
        self.age_plans(3600)
        self.assertEqual([], self.questions(self.plan()))
        self.assertIn('resume-question:local_q', self.revive_state())
        self.assertEqual([], self.questions(self.plan(SUPERVISOR_RESUME_APPROVAL='off')))

    def test_the_plain_output_names_the_session_and_its_batches(self):
        self.fake.wakes(self.owe('b1', 'b2'))
        out = self.run_cli('revive')
        self.assertEqual(0, out.returncode, out.stderr)
        self.assertIn('QUESTION local_q batches=b1,b2 attempt=1/3', out.stdout)


class DeliveryEndToEnd(Base):
    """The real `resume-approval`, `supervisor-lock revive` and sender gate, from the owed wake to the settled one."""

    def setUp(self):
        super().setUp()
        self.config_dir = os.path.join(self.tmp, 'config-session')
        self.gate_state = os.path.join(self.tmp, 'gate-state')
        for path in (self.config_dir, self.gate_state):
            os.makedirs(path)
        with open(os.path.join(self.dirs['config'], 'supervision.json'), 'w') as fh:
            json.dump({'message_exceptions': ['supervisor_revive']}, fh)
        self.env = dict(os.environ, SUPERVISOR_RESUME_APPROVAL=SCRIPT, SUPERVISOR_MEMORY_GATE='', SUPERVISOR_HEAVY_JOB='',
                        SUPERVISOR_WAKE_BUDGET='off', SUPERVISOR_API_HOST='127.0.0.1', SUPERVISOR_API_PORT='9',
                        CROSS_PROJECT_GATE_STATE=self.gate_state, CROSS_PROJECT_GATE_REGISTRY=self.dirs['sessions'],
                        CROSS_PROJECT_GATE_APP_SESSIONS=self.dirs['app'], CROSS_PROJECT_GATE_CONFIG_DIRS=self.config_dir,
                        CROSS_PROJECT_GATE_REVIVE=os.path.join(self.dirs['locks'], 'revive.json'))

    def revive(self, *args):
        out = subprocess.run([sys.executable, LOCK, 'revive', *args], capture_output=True, text=True, env=self.env,
                             timeout=120)
        self.assertEqual(0, out.returncode, out.stderr)
        return out.stdout

    def send(self, target, text):
        payload = {'tool_name': SEND_TOOL, 'session_id': 'cccccccc-1111-4111-8111-111111111111', 'cwd': self.config_dir,
                   'permission_mode': 'bypassPermissions', 'tool_input': {'session_id': target, 'message': text}}
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True,
                             env=self.env, timeout=120)
        self.assertEqual(0, out.returncode, out.stderr)
        return json.loads(out.stdout)['hookSpecificOutput']['permissionDecision'] if out.stdout.strip() else 'allow'

    def test_the_question_reaches_a_questions_session_that_is_itself_stopped_and_expensive_exactly_once(self):
        self.questions_session('local_q', 'proj-a')
        self.waiting('proj-a', 'cli-a1')
        asker = self.seed_stopped('cli-local_q', 300000, model='claude-opus-5-5', at=NOW - 3 * HOUR, host='local_q',
                                  cwd=self.project('proj-a'))
        self.admit('rc', [asker])
        batches.sync(now=NOW)
        (target,) = json.loads(self.revive('--json'))['targets']
        self.assertEqual(('local_q', 'resume-question'), (target['session_id'], target['reason']))
        self.assertEqual('deny', self.send('local_q', target['message'] + ' Otra cosa.'))
        self.assertEqual('allow', self.send('local_q', target['message']))
        self.revive('--sent', 'local_q', '--delivery', 'delivered')
        self.assertEqual([], batches.pending_wakes())
        self.assertEqual('deny', self.send('local_q', target['message']), 'one plan, one send')
        self.assertEqual([], json.loads(self.revive('--json'))['targets'])
