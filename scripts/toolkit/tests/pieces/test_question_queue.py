"""`ask-queue add --reason` and what it admits, with the real command over a throw-away home (change supervision-hierarchy:
I3, I6, I13). The conversation of the session is a transcript written by the test; the store of `resume-approval` is a
file. `QuestionBase` is also the ground of `test_question_gate.py`."""
import json
import os
import shlex
import subprocess
import sys
import time
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from scripts.toolkit.tests.pieces import test_ask_queue

SESSION = 'cli-asker'
SEEN_BY = str(test_ask_queue.REPO_ROOT / 'global/hooks/supervised-skills-gate')
RULE = 'Reserved to him:\n- money outside an approved budget, and\n  changes of the **whole server**, are his.\n'
RESERVED = 'money outside an approved budget, and changes of the whole server, are his'


def iso(hours_ago=0):
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat(timespec='seconds')


class QuestionBase(test_ask_queue.Base):
    def setUp(self):
        super().setUp()
        self.project = self.mkdir('project')
        self.transcripts = self.mkdir('transcripts')
        self.resumes = self.mkdir('resumes')
        self.env.update(SUPERVISOR_PROJECTS_DIR=self.transcripts, CLAUDE_CODE_SESSION_ID=SESSION, SUPERVISOR_NOTIFY='',
                        RESUME_APPROVAL_STATE=self.resumes, DBUS_SESSION_BUS_ADDRESS='unix:path=/nonexistent')
        self.rule = os.path.join(self.tmp, 'rule.md')
        with open(self.rule, 'w') as fh:
            fh.write(RULE)
        self.talk()

    # --- the conversation ---------------------------------------------------------------------------------------
    @staticmethod
    def stamp(minutes):
        return datetime.fromtimestamp(time.time() - minutes * 60, timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')

    def typed(self, text, minutes=90):
        return {'type': 'user', 'uuid': str(uuid.uuid4()), 'timestamp': self.stamp(minutes), 'origin': {'kind': 'human'},
                'message': {'role': 'user', 'content': [{'type': 'text', 'text': text}]}}

    def call(self, name, args, tid, minutes=60):
        return {'type': 'assistant', 'timestamp': self.stamp(minutes), 'message': {'role': 'assistant', 'content': [
            {'type': 'tool_use', 'id': tid, 'name': name, 'input': args}]}}

    def result(self, tid, text='ok', error=False, minutes=59):
        item = {'type': 'tool_result', 'tool_use_id': tid, 'content': text, **({'is_error': True} if error else {})}
        rec = {'type': 'user', 'timestamp': self.stamp(minutes), 'message': {'role': 'user', 'content': [item]}}
        return {**rec, **({'toolDenialKind': 'permission-rule'} if error else {})}

    def panel(self, members=3):
        return [self.call('Agent', {'description': f'Panel {n}: which one', 'prompt': 'p'}, f'toolu_p{n}')
                for n in range(members)]

    def talk(self, *records, session=SESSION):
        folder = os.path.join(self.transcripts, 'any')
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, session + '.jsonl')
        with open(path, 'w') as fh:
            for rec in records:
                fh.write(json.dumps(rec, separators=(',', ':')) + '\n')
        return path

    # --- the queue ----------------------------------------------------------------------------------------------
    def seen(self, *command, agent='', session=SESSION):
        """The hook sees the command that an agent of a session is about to run: '' is the session itself."""
        event = {'hook_event_name': 'PreToolUse', 'session_id': session, 'cwd': self.project, 'tool_name': 'Bash', 'tool_use_id': 't',
                 'tool_input': {'command': shlex.join(['ask-queue', *command])}, **({'agent_id': agent} if agent else {})}
        done = subprocess.run([sys.executable, SEEN_BY], input=json.dumps(event), text=True, capture_output=True, env=self.env)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, '', ''))

    def put(self, *flags, question='Which phone goes on the page?', default='Leave the gap', blocks='the page', project=None,
            agent=''):
        command = ('add', '--project', project or self.project, '--question', question, '--default', default, '--why', 'w',
                   '--blocks', blocks, *flags)
        self.seen(*command, agent=agent)
        return self.run_cli(*command)

    def sign(self, item_id, *flags, agent='another', why='nobody here can determine it', session=SESSION):
        command = ('sign', item_id, '--why', why, *flags)
        self.seen(*command, agent=agent, session=session)
        return subprocess.run([sys.executable, test_ask_queue.SCRIPT, *command], capture_output=True, text=True,
                              env={**self.env, 'CLAUDE_CODE_SESSION_ID': session})

    def admitted(self, *flags, **more):
        """The id of a new item with an admitted reason (a datum, unless the flags give another), signed by another agent."""
        flags = flags if '--reason' in flags else ('--reason', 'datum', '--tried', 'looked in the site and the notes',
                                                   '--looked', self.rule, *flags)
        done = self.put(*flags, **more)
        self.assertEqual(done.returncode, 0, done.stderr)
        item_id = done.stdout.strip()
        if 'nobody signed it' in done.stderr:
            signed = self.sign(item_id)
            self.assertEqual(signed.returncode, 0, signed.stderr)
        return item_id

    def items(self):
        return self.listing('--project', self.project)

    def edit(self, **changes):
        """Change every stored item of the queue as another version, or the time, would have."""
        for name in os.listdir(self.state):
            if name.endswith('.jsonl'):
                path = os.path.join(self.state, name)
                with open(path) as fh:
                    rows = [dict(json.loads(line), **changes) for line in fh]
                with open(path, 'w') as fh:
                    fh.writelines(json.dumps({k: v for k, v in r.items() if v is not None}) + '\n' for r in rows)

    def batch(self, batch_id, targets, status='open'):
        with open(os.path.join(self.resumes, 'batches.json'), 'w') as fh:
            json.dump({batch_id: {'id': batch_id, 'item': batch_id, 'project': 'project', 'cwd': self.project,
                                  'status': status, 'targets': targets}}, fh)


class ReasonTest(QuestionBase):
    def refused(self, done, told, stored):
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertNotIn('Traceback', done.stderr)
        self.assertIn(told, done.stderr)
        self.assertEqual(done.stdout, '')
        items = self.items()
        self.assertEqual(len(items), int(stored))
        self.assertFalse(any(i.get('admitted') for i in items))

    def test_each_reason_is_admitted_with_its_proof(self):
        self.talk(self.typed('Haz la web. Los textos quiero elegirlos yo.'), *self.panel(),
                  self.call('SendMessage', {'to': 'x'}, 'toolu_s'),
                  self.result('toolu_s', 'message-gate: «x» is of another project, and he confirms it', True))
        proofs = {
            'authorization': ('--rule', self.rule, '--says', RESERVED),
            'datum': ('--looked', self.rule), 'asked': ('--words', 'los textos quiero elegirlos yo'),
            'radical': ('--vote', 'radical', '--vote', 'radical', '--vote', 'radical', '--cost', 'three specs, 40 hours'),
            'undetermined': ('--sources', 'the two documents disagree', '--vote', 'undetermined', '--vote', 'undetermined',
                             '--vote', 'go on'),
        }
        for reason, flags in proofs.items():
            with self.subTest(reason=reason):
                done = self.put('--reason', reason, '--tried', 'read the rules and the notes', *flags, question=f'q {reason}')
                self.assertEqual(done.returncode, 0, done.stderr)
        denied = self.put('--reason', 'authorization', '--tried', 'sent it and was denied', '--denied',
                          'of another project, and he confirms it', question='q denied')
        self.assertEqual(denied.returncode, 0, denied.stderr)
        self.assertEqual([i['admitted'] for i in self.items()], [*proofs, 'authorization'])
        self.assertTrue(self.items()[3]['radical'])

    def test_what_is_missing_is_named_and_completing_it_admits_the_same_item(self):
        for flags, field, more in (
                (('--reason', 'datum', '--looked', self.rule), '--tried', ('--tried', 'looked in the contract and the notes')),
                (('--reason', 'authorization', '--tried', 'read the rules twice'), '--rule', ('--rule', self.rule, '--says', RESERVED)),
        ):
            with self.subTest(field=field):
                self.refused(self.put(*flags), field, stored=True)
                done = self.put(*flags, *more)
                self.assertEqual(done.returncode, 0, done.stderr)
                (item,) = self.items()
                self.assertEqual((item['id'], item['admitted']), (done.stdout.strip(), flags[1]))
                self.run_cli('close', item['id'])
                os.remove(os.path.join(self.state, next(n for n in os.listdir(self.state) if n.endswith('.jsonl'))))

    def test_a_rule_that_does_not_say_it_or_words_he_did_not_write(self):
        self.talk(self.typed('Debate it with me when something is not clear.'))
        tried = ('--tried', 'read the rules twice')
        self.refused(self.put('--reason', 'authorization', *tried, '--rule', self.rule, '--says', 'every label is his'),
                     'no está en el fichero', stored=True)
        self.refused(self.put('--reason', 'asked', *tried, '--words', 'I want to choose the colour'), 'ningún mensaje suyo', True)
        invited = self.put('--reason', 'asked', *tried, '--words', 'debate it with me', question='other')
        self.assertIn('nobody signed it', invited.stderr)       # whether his words ask for a question is for who signs

    def test_his_words_count_only_when_he_typed_them(self):
        hook = {'type': 'user', 'timestamp': self.stamp(5), 'message': {'role': 'user', 'content': [
            {'type': 'text', 'text': 'I want to choose the colour'}]}}
        self.talk(hook, {'type': 'assistant', 'timestamp': self.stamp(4), 'message': {'role': 'assistant', 'content': [
            {'type': 'text', 'text': 'I want to choose the colour (human)'}]}})
        self.refused(self.put('--reason', 'asked', '--tried', 'read the rules twice', '--words', 'I want to choose the colour'),
                     'ningún mensaje suyo', stored=True)

    def test_afraid_of_being_wrong(self):
        flags = ('--reason', 'undetermined', '--tried', 'read the rules twice', '--sources', 'the two documents disagree')
        self.refused(self.put(*flags), 'panel', stored=True)
        votes = ('--vote', 'undetermined', '--vote', 'undetermined', '--vote', 'undetermined')
        self.refused(self.put(*flags, *votes), 'panel', stored=True)        # votes of a panel nobody launched
        self.talk(*self.panel())
        self.refused(self.put(*flags, '--vote', 'the small one', '--vote', 'the small one', '--vote', 'undetermined'),
                     'aplica la opción que votó', stored=True)
        self.refused(self.put(*flags, *votes, '--option', 'go on (Recomendado)', '--option', 'wait'),
                     'quien puede recomendar, decide', stored=True)
        self.assertEqual(self.put(*flags, *votes, '--option', 'go on', '--option', 'wait').returncode, 0)

    def test_a_panel_whose_launch_was_denied_is_no_panel(self):
        self.talk(*self.panel(), *(self.result(f'toolu_p{n}', 'model-gate: no', True) for n in range(3)))
        self.refused(self.put('--reason', 'undetermined', '--tried', 'read the rules twice', '--sources', 'the two documents',
                              '--vote', 'undetermined', '--vote', 'undetermined'), 'panel', stored=True)

    def test_the_denial_of_a_question_admits_no_question(self):
        for name, args in (('AskUserQuestion', {'questions': []}), ('mcp__ccd_turn__wrap_up', {'ask': 'May I?'})):
            self.talk(self.call(name, args, 'toolu_q'), self.result('toolu_q', 'PreToolUse: no reason admits this dialog', True))
            self.refused(self.put('--reason', 'authorization', '--tried', 'asked and was denied', '--denied',
                                  'no reason admits this dialog'), 'ningún control ha denegado eso', stored=True)

    def test_a_confirmation_is_no_default(self):
        flags = ('--reason', 'datum', '--tried', 'looked in the notes', '--looked', self.rule)
        self.refused(self.put(*flags, default='Confirmar'), 'ask-queue decide', stored=True)
        self.assertNotEqual(self.put(*flags, '--default-kind', 'confirm', default='Confirmar').returncode, 0)

    def test_without_a_reason_it_is_stored_as_today_and_says_what_it_is_worth(self):
        done = self.put()
        self.assertEqual(done.returncode, 0)
        self.assertIn('no dialog may show it', done.stderr)
        self.assertEqual(self.items()[0]['id'], done.stdout.strip())
        self.assertIn('not admitted', self.run_cli('list', '--project', self.project).stdout)

    def test_an_admitted_item_whose_question_changes_is_judged_again(self):
        flags = ('--reason', 'authorization', '--tried', 'read the rules twice', '--rule', self.rule, '--says', RESERVED,
                 '--key', 'k')
        self.assertEqual(self.put(*flags).returncode, 0)
        self.assertEqual(self.put(*flags).returncode, 0)        # the same item and its proof still holds
        self.assertEqual(len(self.items()), 1)
        with open(self.rule, 'w') as fh:
            fh.write('nothing is reserved')
        self.assertEqual(self.put('--key', 'k').returncode, 0)  # without a reason there is no proof to look at
        self.assertEqual(self.items()[0]['admitted'], 'authorization')
        self.assertEqual(self.put('--key', 'k', question='Something else?').returncode, 2)
        self.assertNotIn('admitted', self.items()[0])

    def test_two_at_once_lose_nothing(self):
        command = [sys.executable, test_ask_queue.SCRIPT, 'add', '--project', self.project, '--default', 'Not done', '--why', 'w',
                   '--blocks', 'b', '--reason', 'datum', '--tried', 'looked in the notes', '--looked', self.rule]
        runs = [subprocess.Popen([*command, '--question', f'q{n}'], env=self.env, stdout=subprocess.DEVNULL) for n in range(6)]
        self.assertEqual([r.wait(60) for r in runs], [0] * 6)
        self.assertEqual(len([i for i in self.items() if i['admitted'] == 'datum']), 6)


class DueTest(QuestionBase):
    def due(self):
        return self.listing('--due', '--project', self.project)

    def test_an_order_and_a_day_of_blocked_work(self):
        ordered = self.admitted('--order', 'publish it today', question='ordered')
        self.assertEqual([i['id'] for i in self.due()], [ordered])
        self.run_cli('asked', ordered)
        blocked = self.admitted(question='blocked')
        self.edit(ts=iso(25), asked_ts=iso(13))
        self.assertEqual([i['id'] for i in self.due()], [blocked])
        self.assertIn('due now (1)', self.run_cli('list', '--due', '--project', self.project).stdout)

    def test_old_and_harmless_is_not_due(self):
        self.admitted(blocks='nothing')
        self.edit(ts=iso(72))
        self.assertEqual(self.due(), [])

    def test_old_and_without_a_reason_is_counted_apart(self):
        old = self.put().stdout.strip()
        self.edit(ts=iso(48), order='his words')
        self.assertEqual(self.due(), [])
        text = self.run_cli('list', '--due', '--project', self.project).stdout
        self.assertIn('(no items)', text)
        self.assertIn(f'to decide again or complete project: 1 without an admitted reason, never due: {old}', text)


class ResumeTest(QuestionBase):
    def resume(self, *flags, question='Wake them?'):
        return self.put('--reason', 'cost', *flags, question=question, default='Not done')

    def test_the_batch_is_the_proof(self):
        for flags in ((), ('--batch', 'q20270101000000-ffffff')):
            done = self.resume(*flags)
            self.assertEqual(done.returncode, 2)
            self.assertIn('--batch', done.stderr)
        self.batch('q20270101000000-ffffff', ['local_a'])
        done = self.resume('--batch', 'q20270101000000-ffffff')
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_two_sessions_ask_for_the_same_target(self):
        first = self.put('--resume', question='Wake two?').stdout.strip()
        self.batch(first, ['local_a', 'local_b'])
        other = self.mkdir('other')
        for flags in (('--target', 'local_b'), ('--batch', first)):
            done = self.put('--reason', 'cost', *flags, question='Wake b?', project=other)
            self.assertEqual((done.returncode, done.stdout.strip()), (0, first), done.stderr)
        self.assertEqual(len(self.listing()), 1)
        self.batch(first, [], status='answered')
        self.assertEqual(self.run_cli('answer', first, '--text', 'no').returncode, 0)
        self.assertEqual(self.put('--reason', 'cost', '--target', 'local_b', question='Wake b?', project=other).returncode, 2)

    def test_a_target_with_his_yes_or_in_a_paused_project_is_refused(self):
        self.batch('q20270101000000-ffffff', ['local_a'])
        with open(os.path.join(self.resumes, 'approvals.json'), 'w') as fh:
            json.dump([{'target': 'local_a', 'decision': 'approve', 'at': time.time(), 'expires': time.time() + 3600,
                        'spent_at': None}], fh)
        done = self.resume('--batch', 'q20270101000000-ffffff')
        self.assertEqual(done.returncode, 2)
        self.assertIn('ya tiene su sí', done.stderr)
        with open(os.path.join(self.resumes, 'approvals.json'), 'w') as fh:     # let out, and the session had no turn
            json.dump([{'target': 'local_a', 'decision': 'approve', 'at': time.time() - 1800, 'expires': time.time() + 3600,
                        'spent_at': time.time() - 1200}], fh)
        self.assertIn('ya tiene su sí', self.resume('--batch', 'q20270101000000-ffffff').stderr)
        os.remove(os.path.join(self.resumes, 'approvals.json'))
        with open(os.path.join(self.resumes, 'pending.json'), 'w') as fh:
            json.dump({'local_a': {'target': 'local_a', 'cwd': self.project}}, fh)
        pause = os.path.join(self.tmp, 'project-pause')
        with open(pause, 'w') as fh:
            fh.write('def paused_marker(path):\n    return {"checkout": path}\n')
        self.env['PROJECT_PAUSE_BIN'] = pause
        done = self.resume('--batch', 'q20270101000000-ffffff')
        self.assertIn('proyecto en pausa', done.stderr)
        self.assertEqual(self.items(), [])


if __name__ == '__main__':
    unittest.main()
