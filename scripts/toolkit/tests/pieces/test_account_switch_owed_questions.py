"""The questions sessions that owe a question about expensive resumes come back with the switch (change account-switch-wakes):
right after the supervisors, never held by the very answer they have to ask for, and told once.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_owed_questions -v   (from the repository root)
"""
import json
import os
import time

from scripts.toolkit.tests.pieces.test_cross_project_message_gate import switch_notice
from scripts.toolkit.tests.pieces.test_account_switch_end_to_end import SwitchWorld
from scripts.toolkit.tests.pieces.test_resume_question_delivery import DeliveryWorld
from scripts.toolkit.tests.pieces.test_resume_approval_batch import HOUR, NOW, batches, ledger


class OwedQuestionsTests(SwitchWorld):
    FRESH = 0

    def setUp(self):
        super().setUp()
        self.mod.settled = self.real_settled
        self.set_piece({'after_switch_supervisors': True, 'ask_from_tokens': 100000, 'fresh_context_tokens': self.FRESH})
        self.mod.supervisors_pass = lambda: True
        self.texts = {}

    def asker(self, name, project, ctx=150000, **row):
        """A stopped questions session of `project`, expensive to wake."""
        sid = f'local_{name}'
        self.questions_session(sid, project)
        self.seed_stopped(f'cli-{sid}', ctx, model='claude-opus-5-5', host=sid, cwd=self.project(project))
        self.transcript(f'cli-{sid}', [{'type': 'assistant', 'timestamp': self.iso(NOW - 3 * HOUR), 'message': {
            'usage': {'input_tokens': 1, 'cache_read_input_tokens': ctx}, 'content': []}}],
            cwd=self.project(project), mtime=NOW - 3 * HOUR)
        if row:
            self.event['sessions'].append(dict({'sessionId': sid, 'cliSessionId': f'cli-{sid}', 'title': 'Questions',
                                                'cwd': self.project(project)}, **row))
        return sid

    def old_batch(self, project='proj-old', cli='old-work'):
        """A question of some days ago that nobody presented."""
        self.waiting(project, cli, ctx=150000)
        batches.sync(now=NOW - 60)
        return next(bid for bid, b in batches.open_batches().items() if b['project'] == project)

    def transcript(self, cli, records, mtime=None, **where):
        """As the CLI writes it, without spaces: the script looks for the entries in the bytes of the file."""
        path = super().transcript(cli, records, mtime=mtime, **where)
        st = os.stat(path)
        with open(path, 'w') as fh:
            fh.writelines(json.dumps(rec, separators=(',', ':')) + '\n' for rec in records)
        os.utime(path, (st.st_atime, st.st_mtime))
        return path

    def deliver(self, sid, text):
        row = next(s for s in self.event['sessions'] if s['sessionId'] == sid)
        at = self.iso(self.now + 1)
        self.transcript(row['cliSessionId'], [
            {'type': 'user', 'timestamp': at, 'isMeta': True, 'origin': {'kind': 'peer', 'body': text}, 'message': {'content': text}},
            {'type': 'assistant', 'timestamp': self.iso(self.now + 2), 'message': {
                'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'Sigo.'}]}}], cwd=row['cwd'], mtime=self.now + 2)
        self.mod._TAILS.clear()
        self.texts[sid] = text

    def tick(self, minutes=11):
        self.now += minutes * 60
        os.environ['RESUME_APPROVAL_NOW'] = str(self.now)
        self.mod.admit_resume(self.event)
        wave = [s for s in self.event['sessions'] if not s.get('resume_deferred') and s.get('kind') != 'remote'
                and s['sessionId'] not in self.sent and not self.mod.settled(s, self.event['at'])]
        for s in wave:
            self.deliver(s['sessionId'], self.mod.row_text(s))
        self.sent += [s['sessionId'] for s in wave]
        return [s['sessionId'] for s in wave]

    def test_they_are_woken_right_after_the_supervisors_and_told_what_to_ask(self):
        self.asker('q0', 'proj-0'), self.asker('q9', 'proj-old')
        old = self.old_batch()
        waves = [self.tick() for _ in range(5)]
        self.assertTrue(all(len(w) <= 2 for w in waves), waves)
        self.assertEqual(set(self.sups), set(sum(waves[:3], [])), 'the supervisors first')
        self.assertEqual({'local_q0', 'local_q9'}, set(sum(waves[3:], [])), 'then the sessions that ask him')
        new = next(bid for bid, b in batches.open_batches().items() if b['project'] == 'proj-0')
        for sid, bid in (('local_q9', old), ('local_q0', new)):
            self.assertIn(f'resume-approval show {bid} --dialog', self.texts[sid])
            self.assertTrue(self.texts[sid].startswith(self.mod.MARKER))
            (form,) = self.mod.notice_forms(next(s for s in self.event['sessions'] if s['sessionId'] == sid))
            self.assertTrue(form.fullmatch(self.texts[sid]))
        self.tick()
        self.assertEqual([], batches.pending_wakes(), 'nobody has to tell them again')
        self.assertEqual(1, self.sent.count('local_q0'))

    def test_one_that_waits_in_its_own_batch_is_not_held_by_it(self):
        """It had another question open when the switch closed it, and waking it is itself expensive."""
        for kind in ({'kind': 'questions', 'asked': ['q1']}, {'kind': 'hard'}, {'kind': 'remote', 'wake': 'queued'}):
            with self.subTest(kind=kind):
                name = 'q-' + kind['kind']
                sid = self.asker(name, 'p-' + name, **kind)
                self.old_batch('p-' + name, 'w-' + name)
                self.assertEqual('WAIT approval', self.verdict_of(self.admit('rc', [sid]), sid)['verdict'])
                batches.sync(now=self.now)
        for _ in range(6):
            self.tick()
        for sid in ('local_q-questions', 'local_q-hard', 'local_q-remote'):
            self.assertIn(sid, self.sent)
            self.assertIn('resume-approval show', self.texts[sid])
        self.assertIn('ask-queue pending q1', self.texts['local_q-questions'], 'and the question it had open')

    def test_one_whose_batch_ended_before_its_place_presents_the_next_one(self):
        """What its batch asked about was solved while it waited for its place, and another question of its project was born."""
        sid = self.asker('q6', 'proj-6')
        first = self.old_batch('proj-6', 'work-a')
        self.tick()
        row = next(s for s in self.event['sessions'] if s['sessionId'] == sid)
        self.assertEqual(([first], True), (row['batches'], row['resume_deferred']))
        ledger.forget_pending(['local_work-a'])
        batches.sync(now=self.now)
        self.assertTrue(self.mod.settled(row, self.event['at']), 'nothing to ask: nobody wakes it for that')
        second = self.old_batch('proj-6', 'work-b')
        self.assertNotEqual(first, second)
        for _ in range(5):
            self.tick()
        self.assertEqual(1, self.sent.count(sid))
        self.assertIn(f'resume-approval show {second} --dialog', self.texts[sid])

    def test_one_alone_in_its_batch_does_not_wait_for_itself(self):
        sid = self.asker('q5', 'proj-5', kind='questions', asked=['q1'])
        for _ in range(5):
            self.tick()
        self.assertIn(sid, self.sent)
        self.assertNotIn('resume-approval show', self.texts[sid], 'there is nothing else to ask about')

    def test_one_asleep_archived_paused_or_working_is_left_alone(self):
        self.asker('q9', 'proj-old')
        self.old_batch()
        for name, value in (('leave_alone', lambda *a: True), ('paused_project', lambda cwd: True)):
            with self.subTest(name):
                real = getattr(self.mod, name)
                setattr(self.mod, name, value)
                self.assertFalse(self.mod.owed_questions(self.event))
                setattr(self.mod, name, real)
        self.registry('cli-local_q9', host='local_q9', status='busy', cwd=self.project('proj-old'))
        self.assertFalse(self.mod.owed_questions(self.event))

    def test_the_list_of_the_sender_gives_each_one_its_text(self):
        self.asker('q9', 'proj-old')
        bid = self.old_batch()
        self.assertTrue(self.mod.owed_questions(self.event))
        rows = [s for s in self.event['sessions'] if s['sessionId'] == 'local_q9']
        lines = '\n'.join(self.mod.send_blocks(rows))
        self.assertIn(f'show {bid} --dialog', lines)
        self.assertIn('local_q9', lines)
        self.assertNotIn('sin contestar: )', lines)


class OwedQuestionsWithTheLimitOfALongThread(OwedQuestionsTests):
    FRESH = 200000

    def test_a_long_one_is_not_reopened(self):
        """Its question goes another way (test_long_questions_session)."""
        sid = self.asker('q9', 'proj-old', ctx=300000)
        self.old_batch()
        for _ in range(5):
            self.tick()
        self.assertNotIn(sid, self.sent)
        self.assertFalse([s for s in self.event['sessions'] if s['sessionId'] == sid])


class GateTests(DeliveryWorld):
    """The real gate lets that notice out without the cost approval, and only that one."""
    CALLER = 'cccccccc-1111-4111-8111-111111111111'

    def switch_to(self, ctx, fresh):
        self.set_piece({'ask_from_tokens': 100000, 'fresh_context_tokens': fresh})
        self.questions_session('local_q', 'proj-a')
        self.waiting('proj-a', 'cli-a1', ctx=150000)
        self.seed_stopped('cli-local_q', ctx, model='claude-opus-5-5', host='local_q', cwd=self.project('proj-a'))
        self.transcript('cli-local_q', [{'type': 'assistant', 'message': {
            'usage': {'input_tokens': 1, 'cache_read_input_tokens': ctx}, 'content': []}}],
            cwd=self.project('proj-a'), mtime=NOW - 3 * HOUR)
        batches.sync(now=NOW)
        with open(os.path.join(self.dirs['config'], 'supervision.json'), 'w') as fh:
            json.dump({'message_exceptions': ['account_switch']}, fh)
        at = time.time()
        rows = [{'sessionId': 'local_q', 'cliSessionId': 'cli-local_q', 'title': 'q', 'kind': 'questions', 'cwd': self.project('proj-a')},
                {'sessionId': 'local_cli-a1', 'cliSessionId': 'cli-a1', 'title': 'w', 'kind': 'hard', 'cwd': self.project('proj-a')}]
        with open(os.path.join(self.dirs['acct'], 'event.json'), 'w') as fh:
            json.dump({'id': 'sw1', 'at': at - 60, 'claimed_by': self.CALLER, 'claimed_at': at - 30, 'done': False, 'sessions': rows}, fh)
        self.env.update(ACCOUNT_SWITCH_PROJECTS=self.dirs['projects'], RESUME_APPROVAL_NOW=str(at))

    def notice(self, kind='questions'):
        return switch_notice({'kind': kind, 'asked': ['q1']} if kind == 'questions' else {'kind': kind})

    def test_the_notice_of_the_switch_needs_no_approval_of_its_own(self):
        for fresh in (0, 200000):
            with self.subTest(fresh_context_tokens=fresh):
                self.switch_to(150000, fresh)
                self.assertEqual('allow', self.send('local_q', self.notice()))
                self.assertEqual('deny', self.send('local_cli-a1', self.notice('hard')), 'the one he is asked about still waits')
                self.assertEqual('deny', self.send('local_q', 'otra cosa'), 'and no other message wakes it')

    def test_a_long_one_is_still_refused(self):
        self.switch_to(300000, 200000)
        self.assertEqual('deny', self.send('local_q', self.notice()))


del SwitchWorld, DeliveryWorld


if __name__ == '__main__':
    import unittest
    unittest.main()
