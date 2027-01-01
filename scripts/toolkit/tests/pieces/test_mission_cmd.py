"""`supervisor-lock mission` (H4, H8, H13, H14, H22 of supervision-hierarchy), over its own parser."""
import contextlib
import importlib
import io
import json
import os
import shlex
import subprocess
import sys
import time
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_mission_progress import Base, iso
from scripts.toolkit.tests.pieces.test_supervised_skills_gate import LIB
from scripts.toolkit.tests.pieces.test_work_role import library

missions, progress, command, projects, signing = (importlib.import_module(f'{library().__name__}.{name}')
                                         for name in ('missions', 'mission_progress', 'mission_cmd', 'projects', 'signing'))
ASK_QUEUE = os.path.join(os.path.dirname(LIB), 'ask-queue')
ORDER = 'Run the export test and commit it before the hour.'


def signed_item(project, status='open'):
    """A question of the queue that may be shown to him: only behind one of those can a mission wait (I19)."""
    from supervisor import interruptions
    item = {'id': 'q-1', 'status': status, 'admitted': 'authorization', 'project': project}
    return {**item, 'signed': {'seal': interruptions.seal(item)}}


class CommandBase(Base):
    def setUp(self):
        super().setUp()
        env = {'ASK_QUEUE_BIN': ASK_QUEUE, 'ASK_QUEUE_DIR': os.path.join(self.home, 'queue'),
               'PROJECT_PAUSE_BIN': os.path.join(self.home, 'no-pause'), 'CLAUDE_CODE_SESSION_ID': 'cli-sup',
               'CLAUDE_CODE_HOST_SESSION_ID': 'local_sup'}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        self.key = projects.resolve(self.repo)['key']

    def run_(self, *argv, code=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                got = command.main([*argv])
            except SystemExit as exit_:
                got = exit_.code
        self.assertEqual(got or 0, code, f'{argv}\n{out.getvalue()}{err.getvalue()}')
        return out.getvalue() + err.getvalue()

    def open(self, *extra, slug='export-invoices', code=0, source='order:message 1', raw=False):
        argv = ['open', '--goal', 'export the invoices', '--source', source, '--dir', self.repo]
        argv += ['--slug', slug] if slug else []
        votes = ['--votes', 'steps', 'steps', 'steps'] if slug else []
        text = self.run_(*argv, *extra, *votes, code=code)
        if code or raw:
            return text
        made = next(line for line in text.splitlines() if line.startswith('OPENED'))
        return missions.get(self.key, made.split()[1])

    def carried_feature(self):
        """A feature mission with its worktree, branch and a session that carries it."""
        self.branch()
        made = self.open('--worktree', self.tree, '--branch', 'feature/export')
        signed = {part: {'session': 'cli-check', 'agent': ''} for part in ('proofs', 'deployment')}

        def carry(rec):
            missions.set_carrier(rec, 'session', 'cli-w')
            rec['signed'] = signed                  # whoever checked it; `mission sign` has its own test
        return missions.update(self.key, made['id'], carry)

    def get(self, made):
        return missions.get(self.key, made['id'])

    def idle(self, made, minutes=90):
        """The mission as if nothing had moved for this long."""
        return missions.update(self.key, made['id'], lambda rec: rec['progress'].update(at=iso(time.time() - minutes * 60)))

    def told(self, text, carrier='cli-w'):
        row = {'type': 'user', 'timestamp': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime()),
               'message': {'role': 'user', 'content': text}}
        self.write(os.path.join(self.home, 'projects', 'demo'), f'{carrier}.jsonl', json.dumps(row) + '\n')


class OpenTest(CommandBase):
    def test_one_line_opens_and_the_command_fills_the_rest(self):
        self.branch()
        brief = self.write(self.home, 'brief.md', 'do the export\n')
        made = self.open('--worktree', self.tree, '--branch', 'feature/export', '--brief', brief)
        self.assertEqual((made['kind'], made['owner'], made['source']), ('feature', 'root', {'kind': 'order', 'ref': 'message 1'}))
        self.assertEqual(made['finish'], ['steps', 'tasks', 'integration', 'proofs'])    # no deployment is authorised here
        self.assertEqual((made['repo'], made['worktree'], made['branch']), (self.repo, self.tree, 'feature/export'))
        with open(made['brief']) as fh:
            self.assertEqual(fh.read(), 'do the export\n')
        self.assertTrue(made['progress']['print'].startswith('commit='))

    def test_the_deployment_is_asked_where_it_is_authorised(self):
        with mock.patch.object(command.settings, 'DEPLOY_PREAUTHORISED', True):
            self.assertEqual(self.open()['finish'], ['steps', 'tasks', 'integration', 'deployment', 'proofs'])
            with mock.patch.object(command.settings, 'EXCLUDED_PROJECTS', ('repo',)):
                self.assertNotIn('deployment', self.open(slug='other')['finish'])

    def test_what_is_missing_is_named_and_nothing_is_recorded(self):
        for argv, word in ((['--source', 'order:x'], '--goal'), (['--goal', 'g'], '--source')):
            self.assertIn(word, self.run_('open', *argv, '--dir', self.repo, code=2))
        self.assertIn('source', self.open(source='the chat', code=2))
        self.assertIn('finish', self.open(slug=None, code=2))
        self.assertIn('finish', self.open('--finish', 'look into it', code=2))
        self.assertIn('--worktree', self.open('--worktree', os.path.join(self.home, 'no'), code=2))
        self.assertIn('--brief', self.open('--brief', os.path.join(self.home, 'no'), code=2))
        self.assertEqual(missions.all(self.key), [])

    def test_the_same_change_twice(self):
        first = self.open()
        self.assertIn(first['id'], self.open(code=3))

    def test_a_mission_supervisor_hangs_what_it_opens_from_its_own(self):
        top = self.open()
        missions.update(self.key, top['id'], lambda rec: missions.set_carrier(rec, 'session', 'local_sup'))
        self.assertEqual(self.open('--finish', 'commit', slug=None)['owner'], top['id'])

    def test_the_module_alone_runs_nothing(self):
        done = subprocess.run([sys.executable, '-m', 'supervisor.mission_cmd', 'open', '--goal', 'g', '--source', 'spec:s',
                               '--finish', 'commit', '--dir', self.repo], capture_output=True, text=True, timeout=60,
                              env=dict(os.environ, PYTHONPATH=LIB))
        self.assertEqual((done.returncode, done.stdout), (2, ''))
        self.assertIn('supervisor-lock mission', done.stderr)
        self.assertEqual(missions.all(self.key), [])


class ListTest(CommandBase):
    def test_list_and_show_say_what_there_is_and_what_cannot_be_read(self):
        made = self.open()
        gone = self.open(slug='other', source='backlog:row 2')
        self.run_('close', gone['id'], '--why', 'dropped', '--dir', self.repo)
        text = self.run_('list', '--dir', self.repo)
        self.assertIn(made['id'], text)
        self.assertNotIn(gone['id'], text)
        self.assertIn(gone['id'], self.run_('list', '--all', '--dir', self.repo))
        shown = self.run_('show', made['id'], '--dir', self.repo)
        self.assertIn('"goal": "export the invoices"', shown)
        self.assertIn('tasks (', shown)
        self.write(os.path.dirname(missions.path_of(self.key, made['id'])), 'm-bad00000.json', '{')
        self.assertIn('UNREADABLE m-bad00000', self.run_('list', '--dir', self.repo))
        self.run_('show', 'm-bad00000', '--dir', self.repo, code=5)
        self.run_('show', 'm-00000000', '--dir', self.repo, code=2)


class StepTest(CommandBase):
    def order(self, made, *extra, code=0, message=ORDER):
        return self.run_('step', made['id'], 'order', '--action', 'run the export test', '--proof', 'the commit', '--message',
                         message, '--dir', self.repo, *extra, code=code)

    def test_the_workplace_is_said_before_the_launch(self):
        self.branch()
        made = self.open()
        self.run_('step', made['id'], '--worktree', self.tree, '--branch', 'feature/export', '--dir', self.repo)
        self.assertEqual((self.get(made)['worktree'], self.get(made)['branch']), (self.tree, 'feature/export'))
        self.run_('step', made['id'], '--dir', self.repo, code=2)

    def test_an_order_needs_its_time_and_to_have_been_sent(self):
        made = self.carried_feature()
        self.told(ORDER)
        self.assertIn('not due', self.order(made, code=3))
        made = self.idle(made)
        self.assertIn('transcript', self.order(made, code=3, message='Something nobody ever sent to it.'))
        self.assertIn('60', self.order(made, '--minutes', '90', code=2))
        self.told(ORDER)
        self.order(made)
        order = self.get(made)['order']
        self.assertEqual((order['action'], order['proof']), ('run the export test', 'the commit'))
        self.assertAlmostEqual(progress._moment(order['until']), time.time() + 3600, delta=30)
        self.assertIn('already', self.order(made, code=3))

    def test_progress_ends_the_order(self):
        made = self.idle(self.carried_feature())
        self.commit(self.tree, 'work')
        self.told(ORDER)
        self.assertIn('progress', self.order(made, code=3))
        self.assertGreater(progress._moment(self.get(made)['progress']['at']), time.time() - 60)

    def test_replace_waits_for_the_hour_or_for_the_carrier_to_be_gone(self):
        made = self.idle(self.carried_feature())
        self.write(os.path.join(self.home, 'cli-sessions'), 'w.json', json.dumps(
            {'sessionId': 'cli-w', 'pid': os.getpid(), 'cwd': self.tree, 'procStart': library().census.proc_start(os.getpid())}))
        self.told(ORDER)
        self.assertIn('order', self.run_('step', made['id'], 'replace', '--dir', self.repo, code=3))
        self.order(made)
        self.assertIn('until', self.run_('step', made['id'], 'replace', '--dir', self.repo, code=3))
        missions.update(self.key, made['id'], lambda rec: rec['order'].update(until=iso(time.time() - 60)))
        self.run_('step', made['id'], 'replace', '--dir', self.repo)
        made = self.get(made)
        self.assertEqual((made['carrier'], [one['id'] for one in made['past_carriers']], made['order']['until']),
                         (None, ['cli-w'], None))


class ReplaceGoneTest(CommandBase):
    order = StepTest.order

    def test_a_carrier_that_is_gone_is_replaced_before_its_hour(self):
        made = self.carried_feature()
        missions.update(self.key, made['id'], missions.drop_carrier)
        made = missions.update(self.key, made['id'], lambda rec: missions.set_carrier(rec, 'session', 'local_w'))
        record = {'sessionId': 'local_w', 'cliSessionId': 'cli-w', 'cwd': self.tree}
        app = self.write(os.path.join(self.home, 'app'), 'local_w.json', json.dumps(record))
        made = self.idle(made)
        self.told(ORDER)
        self.order(made)
        self.run_('step', made['id'], 'replace', '--dir', self.repo, code=3)
        with open(app, 'w') as fh:
            json.dump(dict(record, isArchived=True), fh)
        self.run_('step', made['id'], 'replace', '--dir', self.repo)
        self.assertIsNone(self.get(made)['carrier'])


class WaitTest(CommandBase):
    def wait(self, made, *extra, code=0):
        return self.run_('wait', made['id'], *extra, '--dir', self.repo, code=code)

    def test_a_wait_has_what_it_waits_for_and_its_end(self):
        made = self.open()
        missions.update(self.key, made['id'], lambda rec: rec['history'].append(
            {'at': iso(time.time()), 'what': 'third party confirmed', 'who': 'the store'}))
        self.wait(made, '--on', 'third:the store', '--minutes', '120')
        self.assertTrue(progress.waiting(self.get(made), time.time() + 7000))
        self.wait(made, '--clear')
        self.assertIsNone(self.get(made)['wait'])
        self.wait(made, '--on', 'third:the store', code=2)                       # no end
        self.wait(made, '--on', 'hope:x', '--minutes', '5', code=2)
        self.wait(made, '--on', 'cloud:run-9', '--minutes', '5', code=2)          # there is no such run
        self.wait(made, '--on', 'job:job-9', '--minutes', '5', code=2)
        self.wait(made, '--on', f'mission:{made["id"]}', '--minutes', '5', code=2)
        self.wait(made, '--on', 'third:x', '--until', '2001-01-01T00:00:00+00:00', code=2)
        self.write(os.path.join(self.home, 'cloud'), 'demo.json', json.dumps({'runs': {'run-1': {'state': 'sent'}}}))
        self.wait(made, '--on', 'cloud:run-1', '--minutes', '30')


    def test_a_job_that_runs_and_a_mission_that_is_open_are_waited_for_and_ended_ones_are_not(self):
        made, other = self.open(), self.open('--finish', 'commit', slug=None, source='backlog:row 2')
        job = os.path.join(self.home, 'jobs', 'job-1')
        self.write(job, 'job.json', json.dumps({'requested_ts': time.time()}))
        for target in ('job:job-1', f'mission:{other["id"]}'):
            with self.subTest(target):
                self.wait(made, '--on', target, '--minutes', '30')
                self.assertTrue(progress.waiting(self.get(made)))
        self.write(job, 'exit.json', json.dumps({'code': 0}))
        self.run_('close', other['id'], '--why', 'dropped', '--dir', self.repo)
        self.assertFalse(progress.waiting(self.get(made)))
        self.write(os.path.join(self.home, 'cloud'), 'demo.json', json.dumps({'runs': {'run-2': {'state': 'done'}}}))
        for target in ('job:job-1', f'mission:{other["id"]}', 'cloud:run-2'):
            with self.subTest(ended=target):
                self.assertIn('ended', self.wait(made, '--on', target, '--minutes', '30', code=2))


class DoneTest(CommandBase):
    def done(self, made, *extra, code=0):
        return self.run_('done', made['id'], *extra, '--dir', self.repo, code=code)

    def finished(self):
        """A feature with everything but its publication."""
        made = self.carried_feature()
        self.flow(self.tree)
        self.commit(self.tree, 'work')
        self.merge()
        return made

    def deploy_missing(self):
        made = self.finished()
        missions.update(self.key, made['id'], lambda rec: rec.update(finish=[*rec['finish'], 'deployment']))
        self.flow(self.tree, said='READY TO DEPLOY')
        self.commit(self.tree, 'verdict')
        self.merge()
        return made

    def test_done_lists_what_is_missing(self):
        made = self.carried_feature()
        self.flow(self.tree, states=('proved', 'pending'))
        text = self.done(made, code=6)
        self.assertIn('X2 The totals', text)
        self.assertEqual(self.get(made)['state'], 'open')

    def test_a_finish_proved_is_done(self):
        made = self.finished()
        self.done(made)
        self.assertEqual(self.get(made)['state'], 'done')
        self.done(made, code=3)

    def test_the_rest_of_a_third_party_passes_to_the_root_with_a_day(self):
        made = self.deploy_missing()
        self.done(made, code=6)
        self.assertIn('--where', self.done(made, '--remaining', 'publication', 'the review of the store', code=2))
        self.done(made, '--remaining', 'publication', 'the review of the store', '--where', 'the store console')
        made = self.get(made)
        rest = made['remaining']
        self.assertEqual((rest['what'], rest['who'], rest['mission']), ('publication', 'the review of the store', None))
        self.assertEqual((rest['where'], rest['confirmed']), ('the store console', False))
        audit = self.run_('audit', '--dir', self.repo)
        self.assertIn(f'CONFIRM {made["id"]}', audit)
        self.assertIn('the store console', audit)
        self.run_('wait', made['id'], '--confirm', '--dir', self.repo)
        self.assertNotIn('CONFIRM', self.run_('audit', '--dir', self.repo))
        self.run_('wait', made['id'], '--confirm', '--dir', self.repo, code=3)
        self.assertAlmostEqual(progress._moment(rest['next']), time.time() + 86400, delta=60)
        self.assertFalse(progress.rest_due(made))
        self.assertTrue(progress.rest_due(made, time.time() + 90000))
        # closing the mission does not lose what is left, and settling it ends it
        self.run_('close', made['id'], '--dir', self.repo)
        self.assertTrue(progress.rest_due(self.get(made), time.time() + 90000))
        self.run_('wait', made['id'], '--settled', 'it was published', '--dir', self.repo)
        self.assertIsNone(self.get(made)['remaining'])
        self.assertFalse(progress.rest_due(self.get(made), time.time() + 90000))
        self.run_('wait', made['id'], '--settled', 'again', '--dir', self.repo, code=3)

    def test_the_rest_left_to_the_root_names_the_open_mission_that_does_it(self):
        made = self.deploy_missing()
        self.assertIn('--by', self.done(made, '--remaining', 'publication', 'root', code=6))
        self.done(made, '--remaining', 'publication', 'root', '--by', 'm-00000000', code=6)
        self.done(made, '--remaining', 'publication', 'root', '--by', made['id'], code=6)
        other = self.open('--finish', 'commit', slug=None)
        self.done(made, '--remaining', 'publication', 'root', '--by', other['id'])
        rest = self.get(made)['remaining']
        self.assertEqual((rest['who'], rest['mission']), ('root', other['id']))

    def test_what_is_its_own_or_not_queued_does_not_pass(self):
        made = self.carried_feature()
        self.flow(self.tree, ticked=False)
        self.commit(self.tree, 'work')
        self.assertIn('tasks', self.done(made, '--remaining', 'task 1.1', 'the review of the store', '--where', 'there',
                                         code=6))
        self.flow(self.tree)
        self.commit(self.tree, 'work')
        self.merge()
        for who in ('me', 'cli-w', made['id'], 'the developer', 'ask:q-nothing'):
            with self.subTest(who=who):
                self.done(made, '--remaining', 'the signature', who, '--where', 'x', code=6)
        self.assertIsNone(self.get(made)['remaining'])

    def test_a_hard_limit_that_is_in_the_queue(self):
        made = self.deploy_missing()
        queue = library().providers.ask_queue_module()
        path = queue.queue_path(queue.project_root(self.repo))
        self.write(os.path.dirname(path), os.path.basename(path),
                   json.dumps(signed_item(queue.project_root(self.repo))) + '\n')
        self.done(made, '--remaining', 'the signature', 'ask:q-1')
        self.assertEqual(self.get(made)['remaining']['class'], 'ask')

    def test_a_day_put_off_twice_says_what_was_answered_and_where(self):
        made = self.deploy_missing()
        self.done(made, '--remaining', 'publication', 'the store', '--where', 'the console', '--day', '2999-01-01')
        self.run_('wait', made['id'], '--day', '2999-01-02', '--dir', self.repo)
        self.assertEqual(self.get(made)['remaining']['where'], 'the console')    # a first put off keeps it
        text = self.run_('wait', made['id'], '--day', '2999-01-03', '--dir', self.repo, code=3)
        self.assertIn('--answered', text)
        self.assertIn('--where', text)
        self.run_('wait', made['id'], '--day', '2999-01-03', '--answered', 'still in review', '--where', 'the console',
                  '--dir', self.repo)
        rest = self.get(made)['remaining']
        self.assertEqual((rest['next'][:7], rest['answered'], rest['where']), ('2999-01', 'still in review', 'the console'))
        self.assertFalse(progress.rest_due(self.get(made), '2999-01-01T00:00:00+00:00'))
        self.run_('wait', made['id'], '--day', '2001-01-01', '--dir', self.repo, code=2)


class CloseTest(CommandBase):
    def test_close_looks_at_the_disk_reopen_brings_it_back_and_park_sets_it_aside(self):
        made = self.open(source='backlog:row 1')
        self.assertIn('--why', self.run_('close', made['id'], '--dir', self.repo, code=6))
        self.run_('close', made['id'], '--why', 'he cancelled it', '--dir', self.repo)
        self.assertEqual(self.get(made)['state'], 'closed')
        self.run_('reopen', made['id'], '--dir', self.repo, code=2)
        self.run_('reopen', made['id'], '--why', 'the totals are wrong', '--dir', self.repo)
        made = self.get(made)
        self.assertEqual((made['state'], made['order']['until']), ('open', None))
        self.assertEqual(made['progress']['at'][:4], '1970')         # due at once
        self.assertIn('totals', json.dumps(made['history']))
        self.run_('park', made['id'], '--why', 'waits for the design', '--minutes', '60', '--dir', self.repo)
        self.assertEqual(self.get(made)['state'], 'parked')


class SignTest(CommandBase):
    """H13 and I19: who checked a feature is who the hook saw, and never its carrier."""

    def seen(self, made, session, agent=''):
        command_line = f'supervisor-lock mission sign {made["id"]} proofs'
        signing.note({'session_id': session, 'agent_id': agent, 'tool_input': {'command': command_line}})

    def sign(self, made, session, code=0):
        with mock.patch.dict(os.environ, {'CLAUDE_CODE_SESSION_ID': session}):
            return self.run_('sign', made['id'], 'proofs', '--dir', self.repo, code=code)

    def test_the_carrier_does_not_sign_and_another_does(self):
        self.branch()
        made = self.open('--worktree', self.tree, '--branch', 'feature/export')
        made = missions.update(self.key, made['id'], lambda rec: missions.set_carrier(rec, 'session', 'cli-w'))
        with mock.patch.dict(os.environ, {'ASK_QUEUE_DIR': os.path.join(self.home, 'ask')}):
            self.assertIn('no control saw', self.sign(made, 'cli-check', code=3))
            self.seen(made, 'cli-w')
            self.assertIn('another one', self.sign(made, 'cli-w', code=3))
            self.assertNotIn('signed', self.get(made))
            self.seen(made, 'cli-w', agent='agent-reviewer')       # a subagent of the carrier that checks it
            self.sign(made, 'cli-w')
        self.assertEqual(self.get(made)['signed']['proofs']['agent'], 'agent-reviewer')

    def test_a_launch_not_yet_linked_does_not_sign_and_another_does(self):
        """H42: the session that a launch started is its carrier before the record links them."""
        self.branch()
        made = self.open('--worktree', self.tree, '--branch', 'feature/export')
        made = missions.update(self.key, made['id'], lambda rec: missions.set_pending(rec, 'toolu_start', host='cli-sup'))
        self.told(f'Export the invoices.\nMission: {made["id"]}\n')
        self.told('Look at what was delivered.', carrier='cli-other')
        with mock.patch.dict(os.environ, {'ASK_QUEUE_DIR': os.path.join(self.home, 'ask')}):
            for agent in ('', 'agent-helper'):
                self.seen(made, 'cli-w', agent)
                self.assertIn('another one', self.sign(made, 'cli-w', code=3))
            self.seen(made, 'cli-unknown')
            self.assertIn('nobody can know', self.sign(made, 'cli-unknown', code=3))
            self.assertNotIn('signed', self.get(made))
            for session in ('cli-other', 'cli-sup'):
                self.seen(made, session)
                self.sign(made, session)
                self.assertEqual(self.get(made)['signed']['proofs']['session'], session)


class SetAsideTest(CommandBase):
    """H46: an order of the developer is never set aside in silence."""

    def said(self, text, cli='cli-sup', typed=True):
        row = {'type': 'user', 'timestamp': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime()),
               'message': {'role': 'user', 'content': text}}
        if typed:
            row['origin'] = {'kind': 'human'}
        folder = os.path.join(self.home, 'projects', 'demo')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, f'{cli}.jsonl'), 'a') as fh:
            fh.write(json.dumps(row) + '\n')

    def park(self, made, *extra, code=0, verb='park'):
        return self.run_(verb, made['id'], '--why', 'behind other work', '--dir', self.repo, *extra, code=code)

    def test_a_reason_of_its_own_does_not_park_an_order(self):
        made = self.open()
        text = self.park(made, code=2)
        for flag in ('--his-words', '--limit', '--until'):
            self.assertIn(flag, text)
        self.assertEqual(self.get(made)['state'], 'open')
        other = self.open(slug='other', source='backlog:row 3')      # not an order of his: a reason and an hour
        self.assertIn('--minutes', self.park(other, code=2))
        self.park(other, '--minutes', '60')

    def test_his_words_have_to_be_words_he_typed(self):
        made = self.open()
        self.said('leave the invoices for the next week, please', typed=False)
        self.park(made, '--his-words', 'leave the invoices for the next week', code=3)
        self.park(made, '--his-words', 'yes', code=3)
        self.said('Leave the invoices for the next week, please.')
        self.park(made, '--his-words', 'leave the invoices for the next week', code=3)   # not literal
        self.park(made, '--his-words', 'Leave the invoices for the next week')
        made = self.get(made)
        self.assertEqual((made['state'], made['park']['by']), ('parked', 'words'))
        self.assertIsNone(progress.park_due(made, time.time() + 10 ** 7))

    def test_the_same_words_for_two_missions(self):
        first, second = self.open(), self.open(slug='other')
        self.said('Leave both of them for the next week.')
        self.park(first, '--his-words', 'Leave both of them for the next week')
        self.assertIn(first['id'], self.park(second, '--his-words', 'Leave both of them for the next week'))
        self.assertEqual(self.get(second)['state'], 'parked')

    def test_a_hard_limit_holds_it_only_while_it_is_asked(self):
        made = self.open()
        self.park(made, '--limit', 'ask:q-1', code=3)
        queue = library().providers.ask_queue_module()
        root = queue.project_root(self.repo)
        path = queue.queue_path(root)
        item = signed_item(root)
        self.write(os.path.dirname(path), os.path.basename(path), json.dumps(item) + '\n')
        self.park(made, '--limit', 'ask:q-1')
        self.assertIsNone(progress.park_due(self.get(made)))
        self.write(os.path.dirname(path), os.path.basename(path), json.dumps(dict(item, status='answered')) + '\n')
        self.assertIn('q-1', progress.park_due(self.get(made)))

    def test_any_other_pause_has_an_hour_and_is_told_when_it_passes(self):
        made = self.open()
        self.park(made, '--minutes', str(60 * 25), code=2)                   # a pause of days is not a pause
        self.park(made, '--until', '2001-01-01T00:00:00+00:00', code=2)
        self.assertIn('next message', self.park(made, '--minutes', '30'))
        made = self.get(made)
        self.assertIsNone(progress.park_due(made))
        self.assertNotIn('SET ASIDE', self.run_('list', '--dir', self.repo))
        self.assertIn('passed', progress.park_due(made, time.time() + 3600))
        self.assertIn('clock', progress.park_due(made, time.time() - 3600))  # a clock stepped back ends nothing
        missions.update(self.key, made['id'], lambda rec: rec['park'].update(until=iso(time.time() - 60)))
        self.assertIn(f'SET ASIDE {made["id"]}', self.run_('list', '--dir', self.repo))

    def test_what_was_parked_before_this_rule_and_what_cannot_be_read(self):
        made = self.open()
        missions.update(self.key, made['id'], lambda rec: rec.update(state='parked'))
        self.assertIn(f'SET ASIDE {made["id"]}', self.run_('list', '--dir', self.repo))
        self.write(os.path.dirname(missions.path_of(self.key, made['id'])), 'm-bad00000.json', '{')
        self.run_('park', 'm-bad00000', '--why', 'x', '--minutes', '5', '--dir', self.repo, code=5)

    def test_closing_it_unproved_is_setting_it_aside_too(self):
        made = self.open()
        self.assertIn('--his-words', self.park(made, verb='close', code=2))
        self.said('Drop the export of the invoices.')
        self.park(made, '--his-words', 'Drop the export of the invoices', verb='close')
        self.assertEqual(self.get(made)['state'], 'closed')


class PathsTest(CommandBase):
    """H48: a mission records what it will change and names the open ones that change the same."""

    def test_an_open_mission_that_shares_a_path_is_named_first(self):
        first = self.open('--paths', 'src/a.py', './docs/')
        self.assertEqual(first['paths'], ['src/a.py', 'docs'])
        for given, shared in ((os.path.join(self.repo, 'src', 'a.py'), 'src/a.py'), ('docs/x.md', 'docs/x.md'), ('.', 'src/a.py, docs')):
            with self.subTest(given):
                text = self.open('--paths', given, '--finish', 'commit', slug=None, code=0, raw=True)
                self.assertLess(text.index(f'SHARES {shared} with {first["id"]}'), text.index('OPENED'))
        text = self.open('--paths', 'src/b.py', 'doc', '--finish', 'commit', slug=None, raw=True)
        self.assertNotIn(f'with {first["id"]}', text)               # a name that only begins alike shares nothing

    def test_only_open_missions_count_and_what_cannot_be_read_is_said(self):
        first = self.open('--paths', 'a.py', source='backlog:row 1')
        self.run_('park', first['id'], '--why', 'later', '--minutes', '60', '--dir', self.repo)
        self.assertNotIn('SHARES', self.open('--paths', 'a.py', '--finish', 'commit', slug=None, raw=True))
        other = self.open('--finish', 'commit', slug=None)
        self.write(os.path.dirname(missions.path_of(self.key, first['id'])), 'm-bad00000.json', '{')
        self.assertIn('NOT KNOWN', self.run_('step', other['id'], '--paths', 'c.py', '--dir', self.repo))

    def test_the_paths_said_later_are_checked_too(self):
        first = self.open('--paths', 'a.py')
        second = self.open(slug='other')
        self.assertIn(f'SHARES a.py with {first["id"]}', self.run_('step', second['id'], '--paths', 'a.py', '--dir',
                                                                  self.repo))
        self.assertEqual(self.get(second)['paths'], ['a.py'])


class RejectedTest(CommandBase):
    """H49: after two deliveries he rejected, the third is shown to him before more changes."""

    minute = None       # of the first message: the same words with the same second are the same message, whatever the clock does

    def rejected(self, made, words, code=0, second=0):
        self.minute = self.minute or time.strftime('%Y-%m-%dT%H:%M:', time.gmtime())
        row = {'type': 'user', 'origin': {'kind': 'human'},
               'timestamp': self.minute + f'{second:02d}.999Z',
               'message': {'role': 'user', 'content': words}}
        folder = os.path.join(self.home, 'projects', 'demo')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'cli-sup.jsonl'), 'a') as fh:
            fh.write(json.dumps(row) + '\n')
        return self.run_('reject', made['id'], '--his-words', words, '--dir', self.repo, code=code)

    def delivered(self, made, code=0):
        return self.run_('done', made['id'], '--dir', self.repo, code=code)

    def finished(self):
        made = self.open('--finish', 'file:out.txt', slug=None)
        self.write(self.repo, 'out.txt', 'x\n')
        return made

    def test_the_third_delivery_waits_until_he_has_seen_it(self):
        made = self.finished()
        self.delivered(made)
        self.rejected(made, 'That is not what I asked for.', second=1)
        self.assertEqual(self.get(made)['state'], 'open')
        self.rejected(made, 'That is not what I asked for.', code=3, second=1)    # one message is one rejection
        self.delivered(made)                                                    # the second delivery needs nothing
        self.rejected(made, 'Still wrong, the totals are missing.', second=2)
        text = self.delivered(made, code=6)
        self.assertIn('mission present', text)
        self.assertIn('mission present', self.run_('close', made['id'], '--why', 'x', '--limit', 'ask:q', '--dir', self.repo,
                                                   code=6))
        self.run_('present', made['id'], '--what', os.path.join(self.home, 'no'), '--dir', self.repo, code=2)
        self.run_('present', made['id'], '--what', os.path.join(self.repo, 'out.txt'), '--dir', self.repo)
        self.delivered(made)
        self.rejected(made, 'No, the dates are wrong as well.', second=3)       # what was shown was the one before
        self.delivered(made, code=6)

    def test_a_new_mission_of_the_same_change_does_not_start_before_it(self):
        made = self.open(source='backlog:row 1')
        self.rejected(made, 'That is not what I asked for.', second=1)
        self.rejected(made, 'Still wrong, the totals are missing.', second=2)
        self.run_('close', made['id'], '--why', 'start again', '--dir', self.repo, code=6)
        missions.update(self.key, made['id'], lambda rec: rec.update(state='closed'))
        self.assertIn(made['id'], self.open(code=3))

    def test_words_he_did_not_type_reject_nothing(self):
        made = self.finished()
        self.run_('reject', made['id'], '--his-words', 'I never wrote any of this', '--dir', self.repo, code=3)
        self.assertFalse(self.get(made).get('rejected'))


class VoteTest(CommandBase):
    """H50: the size of the process of a feature is voted."""

    def voted(self, *votes, code=0, slug='export-invoices'):
        argv = ['open', '--goal', 'g', '--source', 'spec:s', '--kind', 'feature', '--dir', self.repo]
        argv += ['--slug', slug] if slug else []
        text = self.run_(*argv, *(['--votes', *votes] if votes else []), code=code)
        return missions.get(self.key, text.split()[1]) if not code else text

    def test_a_feature_without_the_vote_of_three_or_five_does_not_open(self):
        for votes in ((), ('steps',), ('steps', 'steps'), ('steps',) * 4, ('steps', 'steps', 'perhaps')):
            with self.subTest(votes=votes):
                self.assertIn('vote', self.voted(*votes, code=2))
        self.assertEqual(missions.all(self.key), [])

    def test_the_vote_is_kept_and_says_how_it_ends(self):
        made = self.voted('steps', 'direct', 'steps')
        self.assertEqual(made['vote'], {'votes': ['steps', 'direct', 'steps'], 'result': 'steps'})
        self.assertIn('tasks', made['finish'])
        made = self.voted('direct', 'direct', 'steps', 'direct', 'steps', slug=None)
        self.assertEqual((made['vote']['result'], made['finish']), ('direct', ['integration']))

    def test_support_needs_none(self):
        self.open('--finish', 'commit', slug=None)


class QuestionFormTest(CommandBase):
    """The queue refuses «nothing» as what a question blocks only while a record names it as `ask:<id>`: nothing else may be
    written for a question, or the work that waits for it would not be seen."""

    def queued(self, status='open'):
        queue = library().providers.ask_queue_module()
        root = queue.project_root(self.repo)
        path = queue.queue_path(root)
        self.write(os.path.dirname(path), os.path.basename(path),
                   json.dumps(signed_item(root, status)) + '\n')

    def names_it(self, made):
        """What the queue reads of a record, as it reads it."""
        rec = self.get(made)
        return 'ask:q-1' in json.dumps([rec.get(part) for part in ('goal', 'wait', 'remaining')])

    def test_a_parked_order_and_a_wait_name_the_question_in_one_form(self):
        self.queued()
        parked, waits = self.open(), self.open(slug='other')
        self.run_('park', parked['id'], '--why', 'a hard limit', '--limit', 'ask:q-1', '--dir', self.repo)
        self.assertEqual(self.get(parked)['park']['limit'], 'ask:q-1')
        self.assertTrue(self.names_it(parked))
        self.assertIsNone(progress.park_due(self.get(parked)))
        self.run_('wait', waits['id'], '--on', 'ask:q-1', '--minutes', '30', '--dir', self.repo)
        self.assertEqual(self.get(waits)['wait']['id'], 'ask:q-1')
        self.assertTrue(self.names_it(waits))
        self.assertTrue(progress.waiting(self.get(waits)))
        self.queued('answered')
        self.assertFalse(progress.waiting(self.get(waits)))
        self.assertIn('ask:q-1', progress.park_due(self.get(parked)))

    def test_any_other_form_is_refused(self):
        self.queued()
        made = self.open()
        for given in ('q-1', 'ASK:q-1', 'ask q-1', 'ask:ask:q-1', 'ask:q-1 and another'):
            with self.subTest(given=given):
                self.run_('park', made['id'], '--why', 'x', '--limit', given, '--dir', self.repo, code=3)
        for given in ('third:q-1', 'third:ask:q-1', 'third:the answer to ask: q-1', 'ask:q-2'):
            with self.subTest(given=given):
                self.run_('wait', made['id'], '--on', given, '--minutes', '30', '--dir', self.repo, code=2)
        self.assertEqual((self.get(made)['state'], self.get(made)['wait']), ('open', None))

    def test_a_parked_mission_keeps_the_question_it_waits_for(self):
        self.queued()
        made = self.open()
        self.run_('park', made['id'], '--why', 'a hard limit', '--limit', 'ask:q-1', '--dir', self.repo)
        for extra in (('--clear',), ('--on', 'third:a signature', '--minutes', '30')):
            self.run_('wait', made['id'], *extra, '--dir', self.repo, code=3)
        self.assertTrue(self.names_it(made))

    def test_a_rest_names_the_question_in_one_form_too(self):
        made = self.open('--finish', 'proofs', 'deployment')
        self.flow(self.repo, said='READY TO DEPLOY')
        self.queued()
        for given in ('q-1', 'ASK:q-1', 'ask q-1'):
            with self.subTest(given=given):
                self.run_('done', made['id'], '--remaining', 'the signature', given, '--where', 'x', '--dir', self.repo,
                          code=6)
        self.run_('done', made['id'], '--remaining', 'the signature', 'ask:q-1', '--dir', self.repo)
        self.assertTrue(self.names_it(made))


class HoldTest(CommandBase):
    """No deadline is put off for ever."""

    def test_a_wait_lasts_a_day_at_most_and_a_third_party_is_one_already_known(self):
        made = self.open()
        self.run_('wait', made['id'], '--on', 'third:x', '--minutes', '100000', '--dir', self.repo, code=2)
        self.assertIn('third party', self.run_('wait', made['id'], '--on', 'third:x', '--minutes', '60', '--dir', self.repo,
                                               code=2))
        other = self.open('--finish', 'commit', slug=None, source='backlog:row 2')
        missions.update(self.key, other['id'], lambda rec: rec['history'].append(
            {'at': iso(time.time()), 'what': 'third party confirmed', 'who': 'The Store'}))
        self.run_('wait', made['id'], '--on', 'third:the store', '--minutes', '1440', '--dir', self.repo)
        self.assertTrue(progress.waiting(self.get(made)))
        far = missions.update(self.key, made['id'], lambda rec: rec['wait'].update(until=iso(time.time() + 90 * 86400)))
        self.assertFalse(progress.waiting(far, time.time() + 25 * 3600))

    def test_a_progress_already_seen_is_not_progress_again(self):
        made = self.carried_feature()
        self.run_('show', made['id'], '--dir', self.repo)
        command._noted_progress(self.key, self.get(made))
        for name, moved in (('a.py', True), (None, False), ('undo', False), ('redo', False)):
            with self.subTest(step=name):
                if name == 'a.py' or name == 'redo':
                    self.write(self.tree, 'a.py', 'x\n')
                    self.commit(self.tree, 'work')
                elif name == 'undo':
                    self.git(self.tree, 'rm', '-q', 'a.py')
                    self.commit(self.tree, 'undone')
                else:
                    self.commit(self.tree, 'nothing', empty=True)
                self.assertEqual(command._noted_progress(self.key, self.get(made))[1], moved)

    def test_one_session_carries_one_open_mission(self):
        first = self.open()
        take = lambda made: missions.update(self.key, made['id'],
                                            lambda rec: missions.set_carrier(rec, 'session', 'cli-w'))
        take(first)
        second = self.open('--finish', 'commit', slug=None, source='backlog:row 2')
        with self.assertRaises(missions.MissionError):
            take(second)
        missions.update(self.key, first['id'], lambda rec: rec.update(state='closed'))
        take(second)
        text = self.run_('reopen', first['id'], '--why', 'again', '--dir', self.repo)
        self.assertIn('cli-w', text)
        self.assertEqual((self.get(first)['state'], missions.carrier_of(self.get(first))), ('open', None))


class AuditTest(CommandBase):
    def session(self, cli, local, cwd, title):
        self.write(os.path.join(self.home, 'cli-sessions'), f'{cli}.json', json.dumps(
            {'sessionId': cli, 'hostSessionId': local, 'pid': os.getpid(), 'cwd': cwd}))
        self.write(os.path.join(self.home, 'app'), f'{local}.json', json.dumps(
            {'sessionId': local, 'cliSessionId': cli, 'cwd': cwd, 'title': title}))

    def snapshot(self):
        store = os.path.join(self.home, 'store')
        return sorted((os.path.join(top, name), os.path.getmtime(os.path.join(top, name)))
                      for top, _, names in os.walk(store) for name in names)

    def test_a_replaced_owner_written_as_its_identifier(self):
        """A lock may say who it was reclaimed from as the identifier alone."""
        self.session('cli-sup', 'local_sup', self.repo, 'the root')
        self.session('cli-old', 'local_old', self.repo, 'former supervisor')
        self.write(os.path.join(self.home, 'store', 'locks'), f'{self.key}.json', json.dumps(
            {'key': self.key, 'session_id': 'local_sup', 'checkout': self.repo,
             'common_dir': os.path.join(self.repo, '.git'), 'reclaimed_from': 'local_old'}))
        text = self.run_('audit', '--dir', self.repo)
        self.assertTrue(any(line.startswith('REPLACED local_old') for line in text.splitlines()), text)

    def test_it_proposes_and_writes_nothing(self):
        self.branch()
        self.flow(self.tree, ticked=False)
        self.commit(self.tree, 'work')
        self.session('cli-sup', 'local_sup', self.repo, 'the root')
        self.session('cli-w', 'local_w', self.tree, 'export invoices')
        self.session('cli-old', 'local_old', self.repo, 'former supervisor')
        self.session('cli-has', 'local_has', self.repo, 'with a mission')
        made = self.open('--finish', 'commit', slug=None)
        missions.update(self.key, made['id'], lambda rec: missions.set_carrier(rec, 'session', 'local_has'))
        self.write(os.path.join(self.home, 'store', 'locks'), f'{self.key}.json', json.dumps(
            {'key': self.key, 'session_id': 'local_sup', 'checkout': self.repo,
             'common_dir': os.path.join(self.repo, '.git'), 'reclaimed_from': {'session_id': 'local_old'}}))
        before = self.snapshot()
        text = self.run_('audit', '--dir', self.repo)
        self.assertEqual(self.snapshot(), before)
        lines = text.splitlines()
        proposed = [line for line in lines if line.startswith('PROPOSE')]
        self.assertEqual(len(proposed), 1, text)
        for part in ('local_w', 'export invoices', 'feature/export', 'export-invoices'):
            self.assertIn(part, text)
        self.assertTrue(any(line.startswith('REPLACED local_old') for line in lines), text)
        self.assertNotIn('local_has', text)
        self.assertNotIn('local_sup', text)
        self.session('cli-w', 'local_w', self.tree, 'fix `touch x` $(id) "now"')
        line = next(one for one in self.run_('audit', '--dir', self.repo).splitlines() if one.startswith('PROPOSE'))
        argv = shlex.split(line.split(': ', 1)[1])
        self.assertEqual(argv[argv.index('--goal') + 1], 'fix `touch x` $(id) "now"')
        self.assertNotIn('NOT KNOWN', text)
        self.assertNotIn('track 7', text)
        marker = self.write(self.home, 'pause.py', 'def paused_marker(path):\n    return {"by": "test"}\n')
        with mock.patch.dict(os.environ, {'PROJECT_PAUSE_BIN': marker}):
            library().providers._PAUSE.clear()
            self.addCleanup(library().providers._PAUSE.clear)
            text = self.run_('audit', '--dir', self.repo)
        self.assertIn('LEFT OUT', text)
        self.assertNotIn('PROPOSE', text)
        library().providers._PAUSE.clear()
        with mock.patch.object(library().providers, 'fallback_of', return_value={'episode': 4}):
            text = self.run_('audit', '--dir', self.repo)
        self.assertIn('reserve mode', text)
        self.assertNotIn('PROPOSE', text)

    def test_a_lock_whose_session_is_not_open_and_a_record_that_cannot_be_read(self):
        self.session('cli-w', 'local_w', self.repo, 'export invoices')
        self.write(os.path.join(self.home, 'store', 'locks'), f'{self.key}--web.json', json.dumps(
            {'key': f'{self.key}--web', 'subproject': 'web', 'session_id': 'local_gone', 'checkout': self.repo,
             'common_dir': os.path.join(self.repo, '.git')}))
        self.assertIn('LOCK web: its session local_gone', self.run_('audit', '--dir', self.repo))
        self.write(os.path.dirname(missions.path_of(self.key, 'm-bad00000')), 'm-bad00000.json', '{')
        text = self.run_('audit', '--dir', self.repo)
        self.assertIn('NOT KNOWN local_w', text)
        self.assertNotIn('PROPOSE local_w', text)


if __name__ == '__main__':
    unittest.main()
