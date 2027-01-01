"""What each piece of the toolkit tells through the notice center (change notice-center, D12): the real pieces against the
real `notice` and its store, with no service and no desktop. What counts is the matter they leave and when it goes away."""
import argparse
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_account_switch as switch_tests
from scripts.toolkit.tests.pieces import test_account_switch_hard_cases as hard
from scripts.toolkit.tests.pieces import test_resume_approval_batch as batch_tests
from scripts.toolkit.tests.pieces import test_supervisor_lock as lock_tests
from scripts.toolkit.tests.pieces import test_supervisor_memory_gate as memory_tests

GLOBAL = os.path.join(REPO_ROOT, 'global')
sys.path.insert(0, os.path.join(GLOBAL, 'scripts', 'lib'))
from notices import commands as notice_commands  # noqa: E402
from notices import store as notice_store  # noqa: E402
from supervisor import memory_gate  # noqa: E402
NOTICE = os.path.join(GLOBAL, 'scripts', 'notice')


def shipped(argv, lines):
    """Whether the list that the toolkit ships has this command, for a script where the installer leaves it."""
    with open(os.path.join(GLOBAL, 'config', 'notices.json')) as fh:
        return notice_commands.allowed([f'~/.claude/scripts/{os.path.basename(argv[0])}', *argv[1:]], json.load(fh)[lines])


class Store:
    """Mixin: a store of its own, read with the real command."""

    def open_store(self, tmp, env):
        """Point `env` at a store of this test and take out the notifier the fixture had put in place of the center."""
        env.update(NOTICES_HOME=os.path.join(tmp, 'notices'), NOTICES_NOTIFY_SEND='/bin/true')
        env.pop('SUPERVISOR_NOTIFY', None)
        config = env.get('CLAUDE_TOOLKIT_CONFIG_DIR')
        if not config or not config.startswith(tmp):
            config = env['CLAUDE_TOOLKIT_CONFIG_DIR'] = os.path.join(tmp, 'notice-config')
        os.makedirs(config, exist_ok=True)
        shutil.copy(os.path.join(GLOBAL, 'config', 'notices.json'), config)
        self.notice_env = env

    def matters(self):
        r = subprocess.run([sys.executable, NOTICE, 'list', '--json'], capture_output=True, text=True, env=dict(self.notice_env))
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = {i['key']: i for i in json.loads(r.stdout)}
        for item in rows.values():
            self.only_shipped_commands(item)
        return rows

    def only_shipped_commands(self, item):
        """Whatever a sender asks the center to run is in the list the toolkit ships; the store drops what is not."""
        chosen = [(item.get('action') or {}).get('argv'), *(o.get('argv') for o in item.get('options') or [])]
        for argv, lines in [(item.get('check'), 'checks'), *((a, 'commands') for a in chosen)]:
            if argv:
                self.assertTrue(shipped(argv, lines), argv)


class Commands(unittest.TestCase):
    def test_an_approval_is_neither_a_check_nor_a_command_without_his_words(self):
        approval = '~/.claude/scripts/resume-approval'
        for argv in (['answer', 'b', '--approve', 'x'], ['answer', 'b', '--deny', 'y', '--approve', 'x'], ['answer', 'b', '--app', 'x'],
                     ['answer', 'b', '--deny', 'y', '--sonnet=x'], ['approve', '--target', 'x']):
            self.assertFalse(shipped([approval, *argv], 'commands'), argv)
        for argv in (['answer', 'b', '--deny', 'x'], ['approve', '--target', 'x', '--order={order}']):
            self.assertTrue(shipped([approval, *argv], 'commands'), argv)
            self.assertFalse(shipped([approval, *argv], 'checks'), argv)


class Supervision(Store, memory_tests.MemoryGateTest):
    """`supervisor-lock watchdog` and the hook that closes a turn."""

    def setUp(self):
        super().setUp()
        self.env['SUPERVISOR_WATCHDOG_CLOUD'] = '0'
        self.open_store(self.tmp, self.env)
        self.take_lock()
        self.folder = os.path.join(self.home, '.claude', 'supervisor', 'locks')
        self.lock_file = next(os.path.join(self.folder, n) for n in os.listdir(self.folder) if n.endswith('.json'))
        self.key = os.path.basename(self.lock_file)[:-len('.json')]
        self.stopped = f'supervision:stopped:{self.key}'

    def lock(self, **fields):
        with open(self.lock_file) as fh:
            owner = json.load(fh)
        owner.update(fields)
        with open(self.lock_file, 'w') as fh:
            json.dump(owner, fh)
        return owner

    def live_transcript(self):
        """The supervisor's process is alive, and this is the file where the app writes its conversation."""
        folder = self.env['SUPERVISOR_SESSIONS_DIR']
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'sup.json'), 'w') as fh:
            json.dump({'sessionId': 'cli-sup', 'hostSessionId': 'local_sup', 'cwd': self.repo_dir, 'pid': os.getpid()}, fh)
        path = os.path.join(self.env['SUPERVISOR_PROJECTS_DIR'], 'demo', 'cli-sup.jsonl')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as fh:
            fh.write(json.dumps({'type': 'assistant', 'timestamp': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime()),
                                 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': 'Done.'}]}}) + '\n')
        return path

    def watchdog(self, *extra):
        r = self.run_cli('watchdog', '--notify', *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def still(self, kind='stopped'):
        r = self.run_cli('watchdog', '--still', f'{kind}:{self.key}')
        self.assertNotIn('Traceback', r.stderr)
        return r.returncode == 0

    def test_a_dead_supervision_nobody_woke_is_a_decision_until_it_beats_again(self):
        self.lock(heartbeat='2020-01-01T00:00:00+00:00')
        self.watchdog()
        item = self.matters()[self.stopped]
        self.assertTrue(item['needs'].startswith('hand:'), item)
        self.assertEqual((item['severity'], item['state'], item['expires_at']), ('high', 'DEAD', None))
        self.assertEqual(item['check'][1:], ['watchdog', '--still', f'stopped:{self.key}'])
        self.assertTrue(self.still())
        self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup', env={'SUPERVISOR_CLOUD_TESTS': ''})
        self.lock(heartbeat=time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(time.time() + 5)))
        self.assertFalse(self.still(), 'the center asks before it shows it')

    def test_a_stop_that_the_watchdog_found_ends_with_the_first_thing_the_session_writes(self):
        old = time.time() - 5000
        transcript = self.live_transcript()
        os.utime(transcript, (old, old))
        self.lock(heartbeat=time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(old)))
        self.watchdog()
        self.assertIn(self.stopped, self.matters())
        self.assertTrue(self.still())
        os.utime(transcript, (time.time() + 2,) * 2)
        self.assertFalse(self.still())
        self.watchdog()
        self.assertNotIn(self.stopped, self.matters())

    def asking(self, minutes):
        """The supervisor has waited this long for an answer of the developer."""
        old = time.time() - minutes * 60
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(old))
        transcript = self.live_transcript()
        with open(transcript, 'w') as fh:
            fh.write(json.dumps({'type': 'assistant', 'timestamp': stamp, 'message': {'role': 'assistant', 'content': [
                {'type': 'tool_use', 'id': 't1', 'name': 'AskUserQuestion', 'input': {}}]}}) + '\n')
        os.utime(transcript, (old, old))
        self.lock(heartbeat=time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(old)))

    def test_one_that_waits_for_his_answer_asks_for_him_at_once(self):
        self.asking(50)
        self.watchdog()
        item = self.matters()[self.stopped]
        self.assertEqual((item['state'], item['severity'], item['needs'].split(':')[0]), ('human', 'high', 'hand'))

    def test_a_stop_told_before_there_was_a_list_enters_it(self):
        self.asking(300)
        self.lock(alerted_at=time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(time.time() - 9000)), alert_kind='STALE', alert_reason='human')
        self.watchdog()
        self.assertEqual(self.matters()[self.stopped]['severity'], 'high')
        self.assertTrue(self.lock()['alert_needs'])

    def test_held_by_memory_it_informs_and_becomes_a_decision_when_nothing_holds_it(self):
        self.lock(heartbeat='2020-01-01T00:00:00+00:00')
        self.set_verdict('WAIT', some=2)
        self.plan()
        self.watchdog()
        item = self.matters()[self.stopped]
        self.assertEqual((item['needs'], item['severity']), ('', 'low'), 'it wakes by itself: there is nothing to decide')
        os.unlink(os.path.join(self.home, '.claude', 'supervisor', memory_gate.HOLD_FILE))
        self.watchdog()
        self.assertTrue(self.matters()[self.stopped]['needs'].startswith('hand:'))

    def test_one_without_questions_session_is_only_in_the_list(self):
        self.live_transcript()
        self.lock(mailbox='', started='2020-01-01T00:00:00+00:00', heartbeat=time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime()))
        self.watchdog()
        item = self.matters()[f'supervision:no-questions:{self.key}']
        self.assertEqual((item['needs'], item['severity']), ('', 'low'), 'its supervisor opens it')
        self.assertTrue(self.still('no-questions'))

    def test_still_stopped_after_a_pause_it_is_told_again(self):
        script = os.path.join(self.tmp, 'project-pause')
        with open(script, 'w') as fh:
            fh.write(f'import os\ndef paused_marker(path):\n    return {{"at": "x"}} if os.path.exists({script + ".on"!r}) else None\n')
        self.env['PROJECT_PAUSE_BIN'] = script
        self.lock(heartbeat='2020-01-01T00:00:00+00:00')
        self.watchdog()
        self.assertIn(self.stopped, self.matters())
        open(script + '.on', 'w').close()
        self.run_cli('watchdog')
        self.assertIn('alerted_at', self.lock(), 'only the one that notifies touches it')
        self.watchdog()
        self.assertNotIn(self.stopped, self.matters())
        self.assertNotIn('alerted_at', self.lock())
        os.unlink(script + '.on')
        self.watchdog()
        self.assertTrue(self.matters()[self.stopped]['needs'].startswith('hand:'))

    def test_a_lock_that_is_gone_or_paused_holds_nothing(self):
        self.lock(heartbeat='2020-01-01T00:00:00+00:00')
        self.watchdog()
        os.unlink(self.lock_file)
        self.assertFalse(self.still())
        self.assertFalse(self.still('no-questions'))

    def test_a_turn_that_ended_without_a_watcher_informs_and_the_watchdog_knows_it(self):
        owner = self.lock()
        code = ('import sys; sys.path.insert(0, sys.argv[1]); from supervisor import watchdog; '
                'import json; watchdog.tell_unwatched(json.loads(sys.argv[2]), "local_sup")')
        env = {**os.environ, **self.env}
        env.pop('SUPERVISOR_NOTIFY', None)
        r = subprocess.run([sys.executable, '-c', code, os.path.join(GLOBAL, 'scripts', 'lib'),
                            json.dumps({**owner, 'key': self.key})], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        item = self.matters()[self.stopped]
        self.assertEqual((item['needs'], item['state'], item['severity']), ('', 'no-watcher', 'low'))
        self.assertEqual(self.lock()['alert_kind'], 'STALE')
        # the app goes on writing the end of that turn, and the next pass of the watchdog finds the lock with a recent beat
        transcript = self.live_transcript()
        self.assertTrue(self.still(), 'nothing has moved since')
        self.watchdog()
        self.assertIn(self.stopped, self.matters())
        old = time.time() - 5000                    # an hour later nothing has woken it
        os.utime(transcript, (old, old))
        self.lock(heartbeat=time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(old)))
        self.watchdog()
        item = self.matters()[self.stopped]
        self.assertEqual((item['needs'].split(':')[0], item['severity'], item['shown_at']), ('hand', 'high', None))
        os.utime(transcript, (time.time() + 300,) * 2)
        self.assertFalse(self.still(), 'it works again')
        self.watchdog()
        self.assertNotIn(self.stopped, self.matters())


class Resumes(Store, batch_tests.BatchHarness):
    """Batches of expensive resumes: one matter each, with what he can choose, gone when the batch is answered."""

    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        self.open_store(self.tmp, os.environ)

    def sync(self, **kw):
        return batch_tests.batches.sync(now=batch_tests.NOW, **kw)

    def resumes(self):
        return {k: v for k, v in self.matters().items() if k.startswith('resume:')}

    def test_each_project_has_its_matter_and_answering_takes_it_away(self):
        target = self.waiting('proj-a', 'cli-a1')
        self.waiting('proj-b', 'cli-b1')
        self.sync()
        rows = self.resumes()
        batches = batch_tests.batches.open_batches()
        self.assertEqual(set(rows), {'resume:proj-a', 'resume:proj-b'})
        mine = next(b for b, row in batches.items() if target in row['targets'])
        item = rows['resume:proj-a']
        self.assertEqual(item['needs'], f'resume:{mine}')
        self.assertIn(target, item['detail'])
        self.assertEqual(item['options'][0]['argv'][1:], ['approve', '--target', target, '--order={order}', '--notice', mine],
                         'his yes takes his words')
        self.assertNotIn('resume-approval', item['detail'], 'the explanation copies no command from the data')
        self.assertEqual(item['options'][1]['argv'][1:], ['answer', mine, '--deny', target])
        self.assertEqual(item['check'][1:], ['still', mine])
        with mock.patch.object(batch_tests.batches, '_may_approve', side_effect=lambda batch_id, batch, *a: batch):
            batch_tests.batches.answer(mine, deny=[target], now=batch_tests.NOW)
        self.assertNotIn('resume:proj-a', self.resumes())
        self.assertEqual(len(self.resumes()), 1, 'the other project still waits')

    def test_two_projects_with_one_name_have_a_matter_each(self):
        batches = batch_tests.batches
        first = self.waiting('proj-a', 'cli-a1')
        self.sync()
        self.projects['proj-a'] = os.path.join(self.tmp, 'more', 'proj-a')
        os.makedirs(self.projects['proj-a'])
        second = self.waiting('proj-a', 'cli-a2')
        self.sync()
        rows = self.resumes()
        self.assertEqual(2, len(rows))
        its = next(k for k in rows if k != 'resume:proj-a')
        self.assertIn(first, rows['resume:proj-a']['detail'])
        self.assertNotIn(second, rows['resume:proj-a']['detail'])
        self.assertIn(second, rows[its]['detail'])
        self.assertIn(self.projects['proj-a'], rows[its]['title'])
        batches.answer(rows['resume:proj-a']['needs'].split(':', 1)[1], deny=[first], now=batch_tests.NOW)
        self.sync()
        self.assertEqual({its}, set(self.resumes()), 'answering one leaves the other')

    def test_a_notice_of_an_older_version_is_rewritten_without_coming_back(self):
        """It had no mark of the notice in its yes, and could promise a question that no session makes."""
        batches = batch_tests.batches
        self.waiting('proj-a', 'cli-a1')
        self.sync()
        shutil.rmtree(self.projects['proj-a'])
        stored = batches._batches()
        (batch,) = stored.values()
        batch['notice_as'] = batch['notice_as'][:3]
        batch.pop('notice')
        batch_tests.ledger._write_json('batches.json', stored)
        notice_store.Store(os.environ['NOTICES_HOME']).mark(['resume:proj-a'], shown_at=1.0, seen_at=1.0)
        self.sync()
        item = self.resumes()['resume:proj-a']
        self.assertTrue(item['seen_at'])
        self.assertIn('Ninguna sesión te lo puede preguntar', item['text'])
        self.assertIn('Se contesta en su aviso del escritorio', item['text'])
        self.assertIn('the only place', item['detail'])

    def test_what_he_already_answered_leaves_the_notice_and_a_new_session_brings_it_back(self):
        batches = batch_tests.batches
        first, second = self.waiting('proj-a', 'cli-a1'), self.waiting('proj-a', 'cli-a2')
        self.sync()
        (key, item), = self.resumes().items()
        bid = item['needs'].split(':', 1)[1]
        notice_store.Store(os.environ['NOTICES_HOME']).mark([key], shown_at=1.0, seen_at=1.0)
        self.assertEqual(item['options'][1]['argv'][4:], sorted([first, second]))
        with mock.patch.object(batches, '_may_approve', side_effect=lambda batch_id, batch, *a: batch):
            batches.answer(bid, deny=[first], now=batch_tests.NOW)
        self.sync()
        item = self.resumes()[key]
        self.assertEqual(item['options'][1]['argv'][4:], [second], 'the one he refused is not asked about again')
        self.assertNotIn(first, item['detail'])
        self.assertTrue(item['seen_at'], 'one less is nothing new')
        self.assertTrue(batches.still(bid))
        third = self.waiting('proj-a', 'cli-a3')
        self.sync()
        item = self.resumes()[key]
        self.assertEqual((item['seen_at'], item['options'][1]['argv'][4:]), (None, sorted([second, third])))
        batches.ledger.forget_pending([second, third])
        self.assertFalse(batches.still(bid))

    def test_one_that_runs_and_stops_again_between_two_passes_is_asked_about_again(self):
        batches = batch_tests.batches
        target = self.waiting('proj-a', 'cli-a1')
        self.sync()
        (key, item), = self.resumes().items()
        bid = item['needs'].split(':', 1)[1]
        batches.ledger.forget_pending([target])     # the dialog saw it running, and nothing synchronised
        self.assertFalse(batches.still(bid))
        notice_store.Store(os.environ['NOTICES_HOME']).end({key: item['rev']})      # so the center ended the matter
        with mock.patch.object(batches.ledger, '_iso', return_value='2026-01-01T09:30:00+00:00'):
            self.waiting('proj-a', 'cli-a1')
        self.sync()
        self.assertEqual(list(self.resumes()), [key])
        self.sync()
        self.assertEqual(self.resumes()[key]['count'], 1, 'once')

    def closed(self, key):
        notice_store.Store(os.environ['NOTICES_HOME']).mark([key], shown_at=1.0, seen_at=1.0)

    def test_what_he_closed_stays_closed_while_the_same_sessions_come_and_go(self):
        batches = batch_tests.batches
        target = self.waiting('proj-a', 'cli-a1')
        self.sync()
        self.closed('resume:proj-a')
        batches.ledger.forget_pending([target])
        self.sync()
        self.assertEqual(self.resumes(), {}, 'nothing waits')
        self.waiting('proj-a', 'cli-a1')
        self.sync()
        self.assertTrue(self.resumes()['resume:proj-a']['seen_at'], 'another batch with the same session')
        batches.ledger.forget_pending([target])
        self.sync()
        self.waiting('proj-a', 'cli-a2')
        self.sync()
        self.assertIsNone(self.resumes()['resume:proj-a']['seen_at'], 'another session is news')

    def test_one_that_stops_again_after_his_answer_is_another_question(self):
        batches = batch_tests.batches
        target = self.waiting('proj-a', 'cli-a1')
        self.sync()
        self.closed('resume:proj-a')
        batches.ledger.record_decision(target, 'approve', at=batch_tests.NOW + 1, cfg=batch_tests.cost.load())
        batches.ledger.forget_pending([target])
        self.sync()
        batches.ledger._write_json('approvals.json', [
            {**a, 'spent_at': batch_tests.NOW + 2} for a in batches.ledger._read_json('approvals.json', [])])
        self.waiting('proj-a', 'cli-a1')
        self.sync()
        self.assertIsNone(self.resumes()['resume:proj-a']['seen_at'])

    def test_it_says_which_sessions_by_their_title(self):
        target = self.waiting('proj-a', 'cli-a1')
        batches = batch_tests.batches
        pending = batches.ledger.pending()
        batches.ledger._write_json('pending.json', {**pending, target: {**pending[target], 'title': 'Payments of the shop'}})
        self.sync()
        self.assertIn('Payments of the shop', self.resumes()['resume:proj-a']['detail'])

    def test_the_session_that_writes_the_reports_is_not_worth_his_screen_when_it_is_asked_elsewhere(self):
        batches = batch_tests.batches
        target = self.waiting('proj-a', 'cli-a1')
        pending = batches.ledger.pending()
        title = batch_tests.cost.supervisor_module('settings').reports_title('proj-a')
        batches.ledger._write_json('pending.json', {**pending, target: {**pending[target], 'title': title}})
        self.sync()
        self.assertEqual(self.resumes()['resume:proj-a']['severity'], 'normal', 'nobody else asks him')
        self.questions_session('local_q', 'proj-a')
        self.sync()
        self.assertEqual(self.resumes()['resume:proj-a']['severity'], 'low')
        self.waiting('proj-a', 'cli-a2')
        self.sync()
        self.assertEqual(self.resumes()['resume:proj-a']['severity'], 'normal', 'there is work that waits')

    def test_a_paused_project_does_not_ask_for_his_screen(self):
        self.waiting('proj-a', 'cli-a1')
        providers = batch_tests.cost.supervisor_module('providers')
        with mock.patch.object(providers, 'pause_of', return_value={'at': 'x'}):
            self.sync()
            self.assertEqual(self.resumes()['resume:proj-a']['severity'], 'low')
        self.sync()
        self.assertEqual(self.resumes()['resume:proj-a']['severity'], 'normal', 'resumed')

    def test_a_batch_told_by_an_older_version_gets_its_matter_once(self):
        batches = batch_tests.batches
        self.waiting('proj-a', 'cli-a1')
        self.sync()
        stored = batches._batches()
        for batch in stored.values():
            batch.pop('notice_as'), batch.pop('notice_state')
        batches.ledger._write_json('batches.json', stored)
        notice_store.Store(os.environ['NOTICES_HOME']).resolve('resume:*')
        for _ in range(2):
            self.sync()
        self.assertEqual([i['count'] for i in self.resumes().values()], [1])

    def test_those_without_a_project_are_all_named_with_their_option(self):
        batches, cfg = batch_tests.batches, batch_tests.cost.load()
        batches._note_unresolved(['cli-x1'], batch_tests.NOW, cfg)
        notice_store.Store(os.environ['NOTICES_HOME']).mark(['resume:unknown-project'], shown_at=1.0, seen_at=1.0)
        batches._note_unresolved(['cli-x1', 'cli-x2'], batch_tests.NOW, cfg)
        item = self.resumes()['resume:unknown-project']
        self.assertEqual((item['seen_at'], item['options'][0]['argv'][3:5]), (None, ['cli-x1', 'cli-x2']))
        self.assertIn('cli-x1, cli-x2', item['text'])
        notice_store.Store(os.environ['NOTICES_HOME']).mark(['resume:unknown-project'], shown_at=2.0, seen_at=2.0)
        for _ in range(2):
            batches._note_unresolved(['cli-x2'], batch_tests.NOW + 60, cfg)
        left = self.resumes()['resume:unknown-project']
        self.assertEqual((left['seen_at'], left['options'][0]['argv'][2:4]), (2.0, ['--target', 'cli-x2']), 'one that left is not approved, and it is no news')
        self.assertEqual(left['count'], item['count'] + 1, 'written again once')
        batches._note_unresolved(['cli-x1', 'cli-x2'], batch_tests.NOW + 120, cfg)
        self.assertIsNone(self.resumes()['resume:unknown-project']['seen_at'], 'one that is back is news')

    def test_one_notice_for_several_projects_only_where_nothing_groups_them(self):
        log = self.notifier()
        self.waiting('proj-a', 'cli-a1')
        self.waiting('proj-b', 'cli-b1')
        self.sync()
        self.assertEqual(len(self.notified(log)), 1)
        self.assertEqual(self.resumes(), {})


class Accounts(Store, unittest.TestCase):
    """`account-switch`, with the real notices in place of the double of its own tests."""
    mkdir, write_event, saved_event = (getattr(switch_tests.ModuleTest, n) for n in ('mkdir', 'write_event', 'saved_event'))

    def setUp(self):
        switch_tests.ModuleTest.setUp(self)
        del self.mod.notices_over
        self.mod.notices_over = lambda *keys: self.mod.notice_client.resolve(*keys)
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        self.open_store(self.tmp, os.environ)
        self.write_event()
        self.event = self.saved_event()

    def test_no_usage_ends_by_itself_and_asks_for_nothing(self):
        until = time.time() + 3600
        with mock.patch.object(self.mod, 'note_limit', return_value=True):
            self.mod.follow_limit({**self.event, 'not_before': until, 'limit_what': 'five_hour'})
        item = self.matters()['account:usage']
        self.assertEqual(item['needs'], '')
        self.assertAlmostEqual(item['expires_at'], until, delta=1)
        self.mod.follow_limit({**self.event, 'not_before': None, 'limit_followed': until})
        self.assertNotIn('account:usage', self.matters(), 'the use came back before that hour')

    def test_the_last_resort_is_a_decision_that_ends_with_the_switch(self):
        self.mod.last_resort(self.event)
        item = self.matters()['account:incomplete']
        self.assertTrue(item['needs'].startswith('hand:'))
        self.assertEqual((item['severity'], item['state']), ('high', 'stopped'))
        self.assertIn('/tmp', item['detail'])
        self.assertAlmostEqual(item['expires_at'], self.event['at'] + self.mod.EVENT_TTL, delta=1)
        self.assertEqual(self.mod.cmd_done(mock.Mock(session=None, force=True)), 0)
        self.assertNotIn('account:incomplete', self.matters())

    def test_differences_wait_for_him_until_an_audit_finds_none(self):
        check = {'check': 'sessions', 'title': 'Sesiones', 'status': 'difference', 'details': ['falta una']}
        self.mod.audit_notify(self.event, [check])
        self.assertIn('falta una', self.matters()['account:differences']['text'])
        args = mock.Mock(event=None, json=True, notify=True)
        with mock.patch.object(self.mod, 'run_audit', return_value=([dict(check, status='ok', details=[])], None)), \
                mock.patch('builtins.print'):
            self.assertEqual(self.mod.cmd_audit(args), 0)
        self.assertNotIn('account:differences', self.matters())

    def test_the_notice_of_the_differences_has_all_that_still_holds_and_nothing_else(self):
        def audit(name, *who, status='difference'):
            rows = [{'id': f'local_{w}', 'name': w, 'why': '', 'stop': 5.0} for w in who]
            self.mod.audit_notify(self.saved_event(), [{'check': name, 'title': name, 'wrong': name, 'status': status, 'details': [], 'rows': rows}])
            return self.matters().get('account:differences')
        both = audit('supervisors', 'ana', 'berta')
        notice_store.Store(os.environ['NOTICES_HOME']).mark(['account:differences'], shown_at=2.0, seen_at=2.0)
        left = audit('supervisors', 'berta')
        self.assertNotIn('ana', left['text'])
        self.assertEqual((left['seen_at'], left['changed_at']), (2.0, both['changed_at']), 'one that is back is not news')
        self.assertEqual(audit('supervisors', 'berta')['count'], left['count'], 'nothing changed: nothing is written')
        more = audit('remote_control', 'carla')
        self.assertIsNone(more['seen_at'])
        for name in ('berta', 'carla'):
            self.assertIn(name, more['text'], 'the audit of one check keeps what another one found')
        self.assertIn('berta', audit('remote_control')['text'])
        self.assertIsNone(audit('supervisors'), 'nothing is left')

    def test_it_waits_for_him_only_while_there_is_a_step_for_him(self):
        row = {'id': 'local_a', 'name': 'ana', 'why': '', 'stop': 5.0}
        for check, rows, his in (('remote_control', [row], False), ('records', None, False), ('sidebar', None, True),
                                 ('unanswered', [row], True), ('found_late', [row], True), ('supervisors', [row], True)):
            found = {'check': check, 'title': check, 'wrong': check, 'status': 'difference', 'details': ['falta una']}
            with mock.patch.object(self.mod, 'sidebar_due', lambda event: True):
                self.mod.audit_notify(self.saved_event(), [{**found, 'rows': rows} if rows else found])
            self.assertEqual(bool(self.matters()['account:differences']['needs']), his, check)
        self.assertIn('«continúa»', self.matters()['account:differences']['text'], 'and it says the step')

    def test_two_news_in_the_same_second_are_both_news(self):
        second = int(time.time())
        for n, who in enumerate(('ana', 'berta')):
            rows = [{'id': f'local_{w}', 'name': w, 'why': '', 'stop': 5.0} for w in ('ana', 'berta')[:n + 1]]
            with mock.patch.object(self.mod, 'now', lambda: second + 0.1 + n * 0.4):
                self.mod.audit_notify(self.saved_event(), [{'check': 'supervisors', 'title': 's', 'wrong': 's', 'status': 'difference',
                                                            'details': [], 'rows': rows}])
            item = self.matters()['account:differences']
            self.assertIn(who, item['text'])
            self.assertIsNone(item['seen_at'], who)
            notice_store.Store(os.environ['NOTICES_HOME']).mark(['account:differences'], shown_at=2.0, seen_at=2.0)

    def test_the_session_of_an_explanation_is_nobody_s_work_to_resume(self):
        folder = os.path.join(os.environ['NOTICES_HOME'], 'explanations')
        self.assertTrue(self.mod.is_scheduled_run({'sessionId': 'local_x', 'cwd': folder}))
        self.assertFalse(self.mod.is_scheduled_run({'sessionId': 'local_x', 'cwd': self.tmp}))
        from supervisor import revival
        self.assertIsNone(revival.apierr_candidate('local_x', {'cliSessionId': 'x', 'cwd': folder}, time.time(), {}))


class SwitchNotice(hard.World):
    """The notice of what an account switch left stopped, through the tick of the watchdog, on the clock of the store."""
    KEY = 'account:differences'
    RECORDS = {'check': 'records', 'title': 'Registros', 'status': 'difference', 'details': ['falta uno']}

    def setUp(self):
        super().setUp()
        self.store = notice_store.Store(os.path.join(self.tmp, 'notices'), clock=lambda: self.now)
        self.news = []       # (hours since the switch, key) of each time something came out as new

        def post(key, title, text, instead='', **fields):
            if self.store.post(key, title, text, **fields)['shown_at'] is None:
                self.news.append((round((self.now - hard.NOW) / 3600, 2), key))
            return True
        for where, name, value in ((self.mod, 'notify', lambda title, text, key, **f: post(key, title, text, **f)),
                                   (self.mod, 'notices_over', lambda *keys: [self.store.resolve(k) for k in keys]),
                                   (self.mod.notice_client, 'grouped', lambda *a: True), (self.mod.notice_client, 'post', post)):
            patch = mock.patch.object(where, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def open(self):
        return {i['key']: i for i in self.store.open_items()}

    def tick(self, hours):
        """One look of the watchdog at that hour; he sees what there is."""
        self.clock(hard.NOW + hours * 3600)
        self.mod.supervisors_notice()
        for key in self.open():
            self.store.mark([key], shown_at=self.now, seen_at=self.now)
        return self.open().get(self.KEY)

    def audit(self, *found, notify=True):
        checks = [self.mod.audit_supervisors(self.event()), *found]
        with mock.patch.object(self.mod, 'run_audit', lambda event: (checks, None)), contextlib.redirect_stdout(io.StringIO()):
            return self.mod.cmd_audit(argparse.Namespace(json=True, notify=notify, event=None))

    def told_at(self, *hours):
        self.news.clear()
        for h in hours:
            self.tick(h)
        return [h for h, key in self.news if key == self.KEY]

    def test_one_that_is_back_leaves_it_also_when_the_others_get_more_time(self):
        self.start(supervisors=2)
        both = self.tick(0.6)['text']
        self.assertTrue('local_sup0' in both and 'local_sup1' in both)
        self.say('sup0', self.now + 30)
        left = self.tick(0.7)
        self.assertEqual(('local_sup0' in left['text'], 'local_sup1' in left['text']), (False, True), 'nobody is late now, and one is still stopped')
        self.say('sup1', self.now + 30)
        self.assertIsNone(self.tick(0.8))
        self.assertEqual(len(self.news), 1, 'told once')

    def test_an_audit_that_tells_nothing_new_still_puts_right_what_was_said(self):
        self.start(supervisors=1)
        self.clock(hard.NOW + 0.1 * 3600)
        order = {'check': 'projects_order', 'title': 'Orden', 'status': 'difference', 'details': ['no lo tiene']}
        self.audit(self.RECORDS)
        self.store.mark([self.KEY], shown_at=self.now, seen_at=self.now)
        self.audit({**self.RECORDS, 'details': ['faltan dos']}, order, notify=False)
        item = self.open()[self.KEY]
        self.assertEqual((item['text'].count('faltan dos'), 'falta uno' in item['text'], 'Orden' in item['text']), (1, False, False))
        self.assertEqual(len(self.news), 1)
        self.audit({**self.RECORDS, 'status': 'ok', 'details': []}, order, notify=False)
        self.assertEqual(self.open(), {}, 'nothing of what it said is left')
        self.audit(order)
        self.assertIn('Orden', self.open()[self.KEY]['text'], 'the one that it did not say is still to be told')

    def test_what_nobody_looks_at_any_more_leaves_it(self):
        """A supervisor stays stopped past the life of the switch, and the watchdog goes on looking only at it."""
        self.start(supervisors=1)
        remote = {'check': 'remote_control', 'title': 'RC', 'status': 'difference', 'wrong': 'Sin Remote Control', 'details': ['w1'],
                  'rows': [{'id': 'w1', 'name': 'w1', 'why': '', 'stop': 0}]}
        with mock.patch.object(self.mod, 'audit_remote', return_value=remote):
            for hours in (1.1, 5.5):
                self.clock(hard.NOW + hours * 3600)
                self.mod.tell_stopped()
            self.assertIn('Sin Remote Control: w1', self.open()[self.KEY]['text'])
            self.clock(hard.NOW + 7 * 3600)
            self.assertTrue(self.mod.event_expired(self.event()))
            self.mod.tell_stopped()
        text = self.open()[self.KEY]['text']
        self.assertEqual(('w1' in text, 'sup0' in text), (False, True), text)

    def last_resort(self, hours=0.6):
        self.clock(hard.NOW + hours * 3600)
        self.mod.last_resort(self.event())
        self.assertIn('account:incomplete', self.open())

    def test_one_the_last_resort_told_of_is_told_again_when_its_notice_is_over(self):
        self.start(supervisors=1)
        self.last_resort()
        self.assertEqual(self.told_at(0.8, 3, 5.9, 6.1, 7, 200), [6.1], 'nobody took the switch: when it ends')
        self.assertIsNone(self.open()[self.KEY]['expires_at'], 'until it is back')
        self.say('sup0', self.now - 5)
        self.assertIsNone(self.tick(201))

    def taken_and_not_finished(self, pct):
        self.start(supervisors=1)
        self.last_resort()
        self.pct = pct
        self.clock(hard.NOW + 0.7 * 3600)
        self.claim('c1')
        self.assertNotIn('account:incomplete', self.open())
        self.assertEqual(self.told_at(0.8, 1.1, 1.3, 2, 7, 100), [1.3], 'who took it has the time of any stop')

    def test_one_that_the_quota_holds_after_somebody_took_the_switch_is_told_soon(self):
        self.taken_and_not_finished(90)

    def test_one_that_nobody_wakes_after_somebody_took_the_switch_is_told_soon(self):
        self.taken_and_not_finished(0)

    def test_one_held_by_the_quota_past_the_end_of_that_notice_is_told_too(self):
        self.start(supervisors=1)
        self.pct = 90
        self.clock(hard.NOW + 180)
        self.claim('c1')
        self.last_resort(0.45)
        self.assertEqual(self.told_at(1, 5.9, 6.1, 7, 100), [6.1])

    def test_one_cut_later_than_the_others_is_not_told_twice(self):
        self.start(supervisors=2)
        self.say('sup0', hard.NOW + 0.2 * 3600, limit=True)
        self.last_resort(0.25)
        self.assertEqual(self.told_at(0.55, 0.6, 0.75, 0.9, 1.5), [], 'the last resort named both')
        self.assertEqual(self.told_at(6.1, 7), [6.1])

    def test_one_dropped_from_the_list_of_the_switch_is_not_back_for_that(self):
        self.start(supervisors=1)
        event = self.event()
        self.mod.save(self.mod.EVENT, dict(event, sessions=[], woken=event['sessions']))
        self.assertIn('local_sup0', self.tick(0.6)['text'])
        self.assertIn('local_sup0', self.tick(2)['text'])
        self.say('sup0', self.now + 5)
        self.assertIsNone(self.tick(2.1), 'only its own work says that it is back')

    def test_the_last_resort_ends_when_who_takes_the_switch_finds_everybody_back(self):
        self.start(supervisors=1)
        self.last_resort()
        self.say('sup0', self.now + 30)
        self.clock(hard.NOW + 0.7 * 3600)
        self.assertFalse(self.claim('c1'))
        self.assertTrue(self.event()['done'])
        self.assertEqual(self.open(), {})

    def stops_while_an_audit_looks(self, notify):
        self.start(supervisors=1)
        self.say('sup0', hard.NOW + 0.7 * 3600, limit=True)
        self.clock(hard.NOW + 1.3 * 3600)

        def run_audit(event):
            self.assertIsNone(self.tick(1.3), 'the watchdog leaves it for its next tick')
            return [self.mod._check('supervisors', 's', 'ok', rows=[])], None
        with mock.patch.object(self.mod, 'run_audit', run_audit), contextlib.redirect_stdout(io.StringIO()) as out:
            code = self.mod.cmd_audit(argparse.Namespace(json=True, notify=notify, event=None))
        said = json.loads(out.getvalue())
        self.assertEqual((code, said['exit'], said['result'], said['checks'][0]['status'], self.event()['audit']['result']),
                         (1, 1, 'diferencias', 'difference', 'diferencias'), 'one verdict, of what it ends up saying')
        self.assertEqual(self.KEY in self.open(), notify)
        self.assertIn('local_sup0', self.tick(1.4)['text'])
        self.assertEqual(len(self.news), 1, 'told once')

    def test_one_told_while_an_audit_looks_stays_told(self):
        self.stops_while_an_audit_looks(notify=False)

    def test_one_that_stops_while_an_audit_that_tells_looks_is_told_once(self):
        self.stops_while_an_audit_looks(notify=True)

    def test_the_watchdog_tells_nothing_between_the_verdict_of_an_audit_and_its_notice(self):
        self.start(supervisors=1)
        self.clock(hard.NOW + 0.45 * 3600)
        over, look, seen = self.mod.notices_over, self.mod.audit_supervisors, []

        def slow_over(*keys):
            with mock.patch.object(self.mod, 'audit_supervisors', look):
                seen.append(self.tick(0.6))      # late by now, and the audit found all well
            over(*keys)
        with mock.patch.object(self.mod, 'notices_over', slow_over), \
                mock.patch.object(self.mod, 'audit_supervisors', lambda event: self.mod._check('supervisors', 's', 'ok', rows=[])):
            self.assertEqual(self.audit(), 0)
        self.assertEqual(seen, [None], 'the watchdog leaves it for its next tick')
        for hours in (0.7, 3, 50):
            self.assertIn('local_sup0', self.tick(hours)['text'], 'still stopped, so still said')

    def test_an_audit_waits_for_the_watchdog_that_is_looking(self):
        self.start(supervisors=2)
        self.say('sup0', hard.NOW + 0.3 * 3600, limit=True)
        self.tick(0.6)
        look, codes = self.mod.audit_supervisors, []
        audit = threading.Thread(target=lambda: codes.append(self.audit(self.RECORDS)), daemon=True)

        def slow_look(event):
            found = look(event)
            if threading.current_thread() is not audit and not audit.ident:
                audit.start()
                audit.join(0.5)
                self.assertTrue(audit.is_alive(), 'it waits')
            return found
        with mock.patch.object(self.mod, 'audit_supervisors', slow_look):
            self.tick(0.9)
            audit.join(20)
        self.assertEqual(codes, [1])
        for part in ('local_sup0', 'local_sup1', 'falta uno'):
            self.assertIn(part, self.open()[self.KEY]['text'])

    def while_the_watchdog_looks(self, hours, happens):
        """A tick with `happens()` after its look at the supervisors, before it says anything."""
        look = self.mod.audit_supervisors

        def slow_look(event):
            found = look(event)
            happens()
            return found
        with mock.patch.object(self.mod, 'audit_supervisors', slow_look):
            return self.tick(hours)

    def test_a_claim_while_the_watchdog_looks_still_ends_the_last_resort(self):
        self.start(supervisors=2)
        self.last_resort()
        self.say('sup1', self.now + 30)
        self.while_the_watchdog_looks(0.7, lambda: self.claim('c1'))
        self.assertNotIn('account:incomplete', self.open())
        self.assertEqual(self.told_at(0.8, 1.1, 1.3, 2, 7), [1.3], 'as if the claim had come a moment before')

    def test_what_the_last_resort_says_while_the_watchdog_looks_is_not_repeated(self):
        self.start(supervisors=1)
        self.clock(hard.NOW + 0.6 * 3600)
        self.assertIsNone(self.while_the_watchdog_looks(0.6, lambda: self.mod.last_resort(self.event())))
        self.assertIn('account:incomplete', self.open())
        self.assertEqual(self.told_at(0.8, 3, 5.9), [])

    def test_a_frozen_look_does_not_keep_the_watchdog_quiet_for_good(self):
        self.start(supervisors=1)
        self.clock(hard.NOW + 0.5 * 3600)
        with self.mod.telling(wait=True):
            self.assertIsNone(self.tick(0.6))
            self.assertIn('local_sup0', self.tick(0.8)['text'])

    def test_an_audit_that_froze_tells_and_withdraws_nothing_when_it_goes_on(self):
        self.start(supervisors=1)
        frozen = self.mod.TELLING_MAX + 60
        for looks, told in (([60], {}), ([frozen, frozen], {'account:differences'}), ([frozen, 60], {})):
            at, left = [hard.NOW + 3600], list(looks)
            self.clock(at[0])
            self.mod.notify('Differences', 'Told by the watchdog meanwhile', self.mod.DIFFERENCES, until_resolved=True, needs='hand:x')

            def run_audit(event):
                at[0] += left.pop(0)
                self.clock(at[0])
                return [], None
            with mock.patch.object(self.mod, 'run_audit', run_audit), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(self.mod.cmd_audit(argparse.Namespace(json=True, notify=True, event=None)), 0)
            self.assertEqual((set(self.open()), left), (set(told), []), 'a second look is fresh; there is no third')

    def test_an_audit_of_the_switch_before_says_nothing(self):
        self.start(supervisors=1)
        self.clock(hard.NOW + 3600)

        def run_audit(event):
            self.mod.save(self.mod.EVENT, dict(event, id='another'))
            return [self.RECORDS], None
        with mock.patch.object(self.mod, 'run_audit', run_audit), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_audit(argparse.Namespace(json=True, notify=True, event=None)), 1)
        self.assertEqual(self.open(), {})

    def test_that_it_may_be_working_is_said_only_while_it_may(self):
        self.start(supervisors=1)
        event = self.event()
        for s in event['sessions']:
            s.update(resume_deferred=True, resume_why='reciente')
        self.mod.save(self.mod.EVENT, event)
        for hours in (0.6, 30):
            text = self.tick(hours)['text']
            self.assertIn('local_sup0', text)
            self.assertNotIn('acaba de escribir', text)

    def test_sessions_that_answered_no_notice_are_named_until_they_are_back(self):
        """Not supervisors: `audit_unanswered` names them, all of them, and the one that came back leaves."""
        self.start(supervisors=0, workers=5)
        event = self.event()
        for s in event['sessions']:
            s['sent'] = [hard.NOW + 60, hard.NOW + 700]
        self.mod.save(self.mod.EVENT, event)
        ids = [s['sessionId'] for s in event['sessions'] if s['kind'] != 'remote']
        text = self.tick(0.6)['text']
        for sid in ids:
            self.assertIn(sid, text)
        for sid in ids[1:]:
            self.say(sid.removeprefix('local_'), self.now + 5)
        self.assertEqual(ids[:1], [sid for sid in ids if sid in self.tick(0.7)['text']])
        self.say(ids[0].removeprefix('local_'), self.now + 5)
        self.tick(0.8)
        self.assertEqual({}, self.open())

    def test_a_notice_without_its_record_goes_with_an_audit_that_finds_all_well(self):
        self.start(supervisors=1)
        with mock.patch.object(self.mod, 'mark_told'):      # whoever told him died before keeping it
            self.assertIn('local_sup0', self.tick(0.6)['text'])
        self.say('sup0', self.now + 5)
        self.assertEqual(self.audit(), 0)
        self.assertNotIn(self.KEY, self.open())

    def all_well_again(self, notify):
        self.start(supervisors=1)
        self.clock(hard.NOW + 0.6 * 3600)
        self.assertEqual(self.audit(self.RECORDS), 1)
        self.assertIn('falta uno', self.open()[self.KEY]['text'])
        self.say('sup0', self.now + 60)
        self.clock(hard.NOW + 3600)
        self.assertEqual(self.audit(dict(self.RECORDS, status='ok', details=[]), notify=notify), 0)
        self.assertEqual(self.told_at(1.05, 1.3, 2), [])
        self.assertNotIn(self.KEY, self.open())
        self.say('sup0', self.now - 60, limit=True)
        self.assertNotIn('falta uno', self.tick(3)['text'])

    def test_an_audit_that_finds_all_well_forgets_what_it_said(self):
        self.all_well_again(notify=True)

    def test_so_does_one_that_somebody_runs_only_to_look(self):
        self.all_well_again(notify=False)

    def test_one_part_put_right_leaves_the_notice_whoever_audits(self):
        self.start(supervisors=1)
        self.clock(hard.NOW + 0.6 * 3600)
        self.audit(self.RECORDS)
        self.assertEqual(self.audit(dict(self.RECORDS, status='ok', details=[]), notify=False), 1)
        text = self.open()[self.KEY]['text']
        self.assertNotIn('falta uno', text)
        self.assertIn('sup0', text)

    def test_one_that_no_wake_reaches_stays_in_the_notice_after_the_switch(self):
        self.start(supervisors=2)
        os.remove(os.path.join(self.dirs['app'], 'b', 'o2', 'local_sup1.json'))
        self.mod.save(self.mod.EVENT, dict(self.event(), sessions=self.rows[:1]))
        self.say('sup0', hard.NOW + 30)
        for hours in (0.6, 5.9, 6.1, 100):
            self.assertIn('local_sup1', self.tick(hours)['text'], hours)
        self.assertEqual(self.news, [(0.6, self.KEY)], 'one stop, told once')
        os.remove(os.path.join(self.dirs['locks'], 'locks', 'p-sup1.json'))
        self.assertIsNone(self.tick(101), 'its supervision was closed')

    def test_where_nothing_groups_the_notices_each_one_says_only_what_is_new(self):
        said = []
        with mock.patch.object(self.mod.notice_client, 'grouped', lambda *a: False), \
                mock.patch.object(self.mod, 'notify', lambda title, text, key, **fields: said.append((text, fields['severity']))):
            self.start(supervisors=2)
            self.say('sup1', hard.NOW + 30)
            self.tick(0.6)
            self.say('sup1', hard.NOW + 2400, limit=True)
            self.tick(2)
        self.assertEqual([('sup0' in text, 'sup1' in text, severity) for text, severity in said],
                         [(True, False, 'high'), (False, True, 'high')])


class Fallback(Store, unittest.TestCase):
    """The reserve mode: what the opposite event takes away."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='notice-senders-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        patch = mock.patch.dict(os.environ, HOME=self.tmp)
        patch.start()
        self.addCleanup(patch.stop)
        self.open_store(self.tmp, os.environ)
        from fallback_mode import notify
        self.notify = notify
        patch = mock.patch.object(notify.st, 'log_flip')
        patch.start()
        self.addCleanup(patch.stop)

    def say(self, kind):
        self.assertTrue(self.notify.announce(kind, time.time(), 1))

    def test_what_asks_for_him_and_what_ends_it(self):
        for kind, key, asks in (('credit-out', 'fallback:credit', True), ('credential-rejected', 'fallback:credential', True),
                                ('provider-down', 'fallback:down', False)):
            self.say(kind)
            item = self.matters()[key]
            self.assertEqual((bool(item['needs']), item['expires_at']), (asks, None), kind)
        self.say('exit')
        rows = self.matters()
        self.assertEqual(set(rows), {'fallback:mode', 'fallback:credential'}, 'the credential is still wrong on the plan')
        self.notify.over(self.notify.CREDENTIAL)
        self.assertEqual(set(self.matters()), {'fallback:mode'})


class SingleDoor(unittest.TestCase):
    """Nobody else puts notices on the screen: that is what made a queue of old ones."""
    DOOR = {'scripts/notice', 'scripts/lib/notice_client.py', 'scripts/notify-send-gate'}
    LAUNCH = re.compile(r'''["'](?:/usr/bin/)?notify-send["']|^\s*(?:exec\s+|/usr/bin/)?notify-send\s|[;&|(]\s*notify-send\s'''
                        r'''|org\.freedesktop\.Notifications|["']routines["'],\s*["']notify["']|scripts/routines notify''')

    def offenders(self, root):
        found = []
        for folder, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d != '__pycache__']
            for name in names:
                path = os.path.join(folder, name)
                rel = os.path.relpath(path, root)
                if rel in self.DOOR or rel.startswith('scripts/lib/notices/') or name.endswith(('.md', '.yaml', '.json', '.pyc')):
                    continue
                try:
                    with open(path, encoding='utf-8') as fh:
                        found += [f'{rel}:{n}' for n, line in enumerate(fh, 1) if self.LAUNCH.search(line)]
                except (UnicodeDecodeError, OSError):
                    continue
        return found

    def test_only_the_client_and_the_center_show_notices(self):
        self.assertEqual(self.offenders(GLOBAL), [])

    def test_a_planted_call_is_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, line in (('a.py', "subprocess.run(['notify-send', 'x'])"), ('b', 'notify-send "x" "y"'),
                               ('c.sh', 'true && notify-send x'), ('d', 'cmd = "~/.claude/scripts/routines notify"')):
                with open(os.path.join(tmp, name), 'w') as fh:
                    fh.write(f'#!/bin/sh\n{line}\n')
            self.assertEqual(sorted(self.offenders(tmp)), ['a.py:2', 'b:2', 'c.sh:2', 'd:2'])


if __name__ == '__main__':
    unittest.main()
