"""Tests for the resume-cost-approval piece, part 2: the batch and its dialog (change resume-cost-approval, 4.x).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_resume_approval_batch -v   (from the repository root)

Same synthetic world as part 1 (throwaway HOME, fake registry, synthetic records) plus the repository's own
ask-queue pointed at a throwaway queue directory: nothing reaches an installed queue, a real session or the desktop.
"""
import json
import os
import subprocess
import sys

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_resume_approval import Harness, NOW, HOUR, LIB   # noqa: F401

import resume_batch as batches   # noqa: E402
import resume_cost as cost       # noqa: E402
import resume_ledger as ledger   # noqa: E402

ASK_QUEUE = os.path.join(REPO_ROOT, 'global', 'scripts', 'ask-queue')


class BatchHarness(Harness):
    """The part-1 world with a real ask-queue (the repository's) over a throwaway directory."""

    def setUp(self):
        super().setUp()
        self.keep_env = {k: os.environ.get(k) for k in ('ASK_QUEUE_BIN', 'ASK_QUEUE_DIR', 'SUPERVISOR_NOTIFY')}
        self.queue_dir = os.path.join(self.tmp, 'queue')
        os.environ['ASK_QUEUE_BIN'] = ASK_QUEUE
        os.environ['ASK_QUEUE_DIR'] = self.queue_dir
        self.addCleanup(self.restore_env)
        self.projects = {}

    def restore_env(self):
        for key, value in self.keep_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def project(self, name):
        if name not in self.projects:
            self.projects[name] = os.path.join(self.tmp, 'work', name)
            os.makedirs(self.projects[name])
        return self.projects[name]

    def waiting(self, project, cli, ctx=240000, source='revive', text='texto del despertador'):
        """A stopped session of `project` that is expensive to wake, left waiting by the ledger."""
        target = self.seed_stopped(cli, ctx, model='claude-opus-5-5', cwd=self.project(project))
        answer = self.admit(source, [target], text=text)
        self.assertEqual('WAIT approval', self.verdict_of(answer, target)['verdict'])
        return target

    def queue_items(self, project):
        out = subprocess.run([sys.executable, ASK_QUEUE, 'list', '--json', '--project', self.project(project)],
                             capture_output=True, text=True, env=dict(os.environ))
        self.assertEqual(0, out.returncode, out.stderr)
        return json.loads(out.stdout)

    def title_for(self, project):
        """The title the supervision gives to a project's questions session (whatever the machine configures)."""
        return cost.supervisor_module('settings').questions_title(project)

    def questions_session(self, local, project, title=None):
        directory = os.path.join(self.dirs['app'], 'acct', 'org')
        os.makedirs(directory, exist_ok=True)
        with open(os.path.join(directory, local + '.json'), 'w') as fh:
            json.dump({'sessionId': local, 'cliSessionId': 'cli-' + local, 'cwd': self.project(project),
                       'title': title or self.title_for(project), 'isArchived': False,
                       'lastActivityAt': int(NOW * 1000)}, fh)

    def app_record(self, local, project, **fields):
        directory = os.path.join(self.dirs['app'], 'acct', 'org')
        os.makedirs(directory, exist_ok=True)
        with open(os.path.join(directory, local + '.json'), 'w') as fh:
            json.dump({'sessionId': local, 'cwd': self.project(project), 'title': local, 'isArchived': False, **fields}, fh)

    def notifier(self):
        """A fake desktop notifier that appends what it was told to a file; returns that file's path."""
        log = os.path.join(self.tmp, 'notified.log')
        script = os.path.join(self.tmp, 'fake-notify')
        with open(script, 'w') as fh:
            fh.write(f'#!/bin/sh\nprintf "%s | %s\\n" "$1" "$2" >> {log}\n')
        os.chmod(script, 0o755)
        os.environ['SUPERVISOR_NOTIFY'] = script
        return log

    def notified(self, log):
        try:
            with open(log) as fh:
                return fh.read().splitlines()
        except OSError:
            return []


class BatchTests(BatchHarness):

    def test_the_waiting_targets_of_a_project_are_one_resume_item(self):
        a1 = self.waiting('proj-a', 'cli-a1')
        a2 = self.waiting('proj-a', 'cli-a2', ctx=300000)
        b1 = self.waiting('proj-b', 'cli-b1')
        result = batches.sync(now=NOW)
        self.assertTrue(result['enabled'])
        self.assertEqual({'proj-a', 'proj-b'}, {r['project'] for r in result['batches']})
        (item_a,) = self.queue_items('proj-a')
        self.assertIs(item_a['resume'], True)
        self.assertEqual('open', item_a['status'])
        self.assertEqual('resume-approval:proj-a', item_a['key'])
        self.assertIn('2 sesiones paradas de proj-a', item_a['question'])
        self.assertEqual('No reanudar', item_a['default'])
        (item_b,) = self.queue_items('proj-b')
        self.assertIn('1 sesión parada de proj-b', item_b['question'])
        stored = batches.open_batches()
        self.assertEqual({item_a['id'], item_b['id']}, set(stored))
        self.assertEqual(sorted([a1, a2]), stored[item_a['id']]['targets'])
        self.assertEqual([b1], stored[item_b['id']]['targets'])

    def test_syncing_again_keeps_one_item_and_a_new_target_updates_its_text(self):
        self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        (first,) = self.queue_items('proj-a')
        again = batches.sync(now=NOW)
        self.assertFalse(again['batches'][0]['new'])
        self.waiting('proj-a', 'cli-a2', ctx=300000)
        grown = batches.sync(now=NOW + 60)
        self.assertTrue(grown['batches'][0]['new'])
        (item,) = self.queue_items('proj-a')
        self.assertEqual(first['id'], item['id'])
        self.assertIn('2 sesiones paradas de proj-a', item['question'])
        self.assertEqual(1, len(batches.open_batches()))

    def test_a_session_that_was_archived_is_not_asked_about(self):
        gone, open_one = self.waiting('proj-a', 'cli-a1'), self.waiting('proj-b', 'cli-b1')
        batches.sync(now=NOW)
        self.app_record(gone, 'proj-a', isArchived=True)
        self.app_record(open_one, 'proj-b')
        batches.sync(now=NOW + 60)
        self.assertEqual([[open_one]], [b['targets'] for b in batches.open_batches().values()])
        self.assertEqual('closed', self.queue_items('proj-a')[0]['status'])
        self.admit('revive', [gone], text='otra vez')
        batches.sync(now=NOW + 120)
        self.assertEqual(1, len(self.queue_items('proj-a')), 'another attempt to wake it asks nothing either')
        self.app_record(gone, 'proj-a')
        self.admit('revive', [gone], text='otra vez')
        batches.sync(now=NOW + 180)
        self.assertEqual(2, len(batches.open_batches()), 'taken out of the archive, it counts again')

    def test_the_item_closes_when_nothing_is_left_and_a_new_batch_opens_after_an_answered_one(self):
        target = self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        (first,) = self.queue_items('proj-a')
        ledger.forget_pending([target])
        closed = batches.sync(now=NOW + 60)
        self.assertEqual('closed', closed['batches'][0]['status'])
        self.assertEqual('closed', self.queue_items('proj-a')[0]['status'])
        self.assertEqual({}, batches.open_batches())
        second = self.waiting('proj-a', 'cli-a2', ctx=300000)
        batches.sync(now=NOW + 120)
        open_now = batches.open_batches()
        self.assertEqual(1, len(open_now))
        self.assertNotIn(first['id'], open_now)
        self.assertEqual([second], list(open_now.values())[0]['targets'])

    def test_the_questions_session_is_named_for_the_wake_and_the_text_is_the_agreed_one(self):
        self.questions_session('local_q', 'proj-a')
        self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        (bid, batch), = batches.open_batches().items()
        self.assertEqual('local_q', batch['wake']['session'])
        self.assertTrue(batch['wake']['text'].startswith('[reanudación]'))
        self.assertIn(f'resume-approval show {bid} --dialog', batch['wake']['text'])
        lines = batches.tick_lines(now=NOW)
        self.assertEqual(1, len(lines))
        self.assertTrue(lines[0].startswith(f'RESUME-WAKE {bid} local_q | [reanudación]'), lines[0])
        out = self.run_cli('wake', '--now', str(NOW))
        self.assertIn(bid, out.stdout)
        self.assertEqual(0, self.run_cli('wake', '--done', bid).returncode)
        self.assertEqual([], batches.tick_lines(now=NOW))
        self.assertEqual('', self.run_cli('wake').stdout.strip())

    def test_the_questions_session_of_another_project_never_asks_whatever_is_configured(self):
        self.questions_session('local_other', 'proj-z')
        self.set_piece({'fallback_questions_project': 'proj-z'})
        self.project('proj-z')
        self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        (batch,) = batches.open_batches().values()
        self.assertEqual(([], None), (batch['questions_sessions'], batch['wake']))

    def test_a_name_that_is_a_word_of_another_project_is_not_that_project(self):
        for name in ('shop', 'shop.es'):
            subprocess.run(['git', 'init', '-q', self.project(name)], check=True)
        self.questions_session('local_es', 'shop.es')
        self.waiting('shop', 'cli-a1')
        batches.sync(now=NOW)
        (batch,) = batches.open_batches().values()
        self.assertEqual([], batch['questions_sessions'])
        stored = batches._batches()     # an older version had given it to that one
        for one in stored.values():
            one.update(questions_sessions=[{'local': 'local_es', 'cli': 'cli-local_es', 'title': 'x'}],
                       wake={'session': 'local_es', 'text': 'x', 'requested_at': NOW, 'delivered_at': None})
        ledger._write_json('batches.json', stored)
        batches.sync(now=NOW)
        self.assertEqual([], batches.pending_wakes())
        self.questions_session('local_shop', 'shop')
        batches.sync(now=NOW)
        (batch,) = batches.open_batches().values()
        self.assertEqual(['local_shop'], [s['local'] for s in batch['questions_sessions']])

    def test_without_any_questions_session_the_batch_is_listed_and_the_desktop_says_so(self):
        log = self.notifier()
        self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        (batch,) = batches.open_batches().values()
        self.assertIsNone(batch['wake'])
        (line,) = self.notified(log)
        self.assertIn('proj-a', line)
        self.assertIn('sin sesión de preguntas', line)
        self.assertIn('primera sesión de «proj-a» en la que escribas', line)
        listing = self.run_cli('list')
        self.assertEqual(0, listing.returncode, listing.stderr)
        self.assertIn('questions session: none found', listing.stdout)

    def test_the_desktop_is_notified_once_per_batch_with_its_figures_and_not_with_notify_off(self):
        log = self.notifier()
        self.questions_session('local_q', 'proj-a')
        self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        batches.sync(now=NOW + 60)
        (line,) = self.notified(log)
        self.assertIn('Reanudaciones esperando tu visto bueno: proj-a', line)
        self.assertIn('1 sesión,', line)
        self.assertIn('240', line)   # the tokens of the batch
        self.assertIn(self.title_for('proj-a'), line)
        self.waiting('proj-a', 'cli-a2', ctx=300000)
        batches.sync(now=NOW + 120)
        self.assertEqual(2, len(self.notified(log)))   # a grown batch is news again
        self.set_piece({'notify': False})
        self.waiting('proj-a', 'cli-a3', ctx=320000)
        batches.sync(now=NOW + 180)
        self.assertEqual(2, len(self.notified(log)))

    def test_without_an_ask_queue_the_entries_stay_pending_and_the_list_shows_them(self):
        os.environ['ASK_QUEUE_BIN'] = os.path.join(self.tmp, 'no-such-ask-queue')
        target = self.waiting('proj-a', 'cli-a1')
        result = batches.sync(now=NOW)
        self.assertEqual('unqueued', result['batches'][0]['status'])
        self.assertEqual({}, batches.open_batches())
        self.assertIn(target, ledger.pending())
        listing = self.run_cli('list', '--json')
        self.assertEqual([target], json.loads(listing.stdout)['unbatched'])

    def test_the_admit_command_queues_a_waiting_target_at_once(self):
        target = self.seed_stopped('cli-a1', 240000, model='claude-opus-5-5', cwd=self.project('proj-a'))
        out = self.run_cli('admit', '--source', 'revive', '--target', target, '--now', str(NOW))
        self.assertEqual(75, out.returncode, out.stderr)
        (item,) = self.queue_items('proj-a')
        self.assertIs(item['resume'], True)

    def test_two_targets_of_one_waker_both_wait_and_keep_their_titles(self):
        t1 = self.seed_stopped('cli-a1', 240000, model='claude-opus-5-5', cwd=self.project('proj-a'))
        t2 = self.seed_stopped('cli-a2', 300000, model='claude-opus-5-5', cwd=self.project('proj-a'))
        answer = self.admit('revive', [t1, t2])
        self.assertEqual(['WAIT approval'] * 2, [self.verdict_of(answer, t)['verdict'] for t in (t1, t2)])
        self.assertEqual('session cli-2', ledger.pending()[t2]['title'].replace('a', ''))

    def test_the_piece_off_batches_nothing(self):
        self.waiting('proj-a', 'cli-a1')
        self.set_piece({'enabled': False})
        self.assertEqual({'enabled': False, 'batches': []}, batches.sync(now=NOW))
        self.assertEqual([], self.queue_items('proj-a'))
        out = self.run_cli('batch')
        self.assertEqual(0, out.returncode)
        self.assertIn('off', out.stdout)


class DialogTests(BatchHarness):

    def open_batch(self, project, costs):
        targets = [self.waiting(project, f'cli-{n}', ctx=ctx) for n, ctx in costs]
        batches.sync(now=NOW)
        (bid,) = batches.open_batches()
        return bid, targets

    def test_the_dialog_text_has_the_figures_the_options_and_no_internal_code(self):
        bid, _ = self.open_batch('proj-a', [(1, 240000), (2, 300000)])
        out = self.run_cli('show', bid, '--dialog', '--now', str(NOW))
        self.assertEqual(0, out.returncode, out.stderr)
        text = out.stdout
        for needle in ('2 sesiones de «proj-a» paradas que se reanudarían solas', 'gasta tokens del plan', 'primera llamada al menos',
                       'En total:', 'Reanudar todas', 'Elegir cuáles', 'No reanudar ninguna'):
            self.assertIn(needle, text)
        prose = batches.dialog(bid, now=NOW)['text']
        self.assertNotIn('local_', prose)       # no internal id in the prose he reads
        self.assertIn('local_cli-2', text)      # the identifiers for `answer` come after it, labelled
        self.assertNotIn('Pasarlas a Sonnet', text)   # the switch is off
        self.assertLess(text.index('session cli-2'), text.index('session cli-1'))   # the most expensive first

    def test_the_percent_of_each_window_is_shown_when_it_is_calibrated(self):
        self.seed_windows()
        bid, _ = self.open_batch('proj-a', [(1, 240000)])
        view = batches.dialog(bid, now=NOW)
        self.assertIn('5 h', view['text'])
        self.assertIn('ahora 41', view['text'])

    def test_elegir_cuales_groups_the_sessions_by_four_most_expensive_first(self):
        bid, targets = self.open_batch('proj-a', [(n, 200000 + n * 10000) for n in range(1, 7)])
        view = batches.dialog(bid, now=NOW)
        self.assertEqual([4, 2], [len(g) for g in view['groups']])
        order = [t for g in view['groups'] for t in g]
        self.assertEqual(list(reversed(targets)), order)

    def test_the_sonnet_option_exists_only_with_its_switch_on(self):
        bid, targets = self.open_batch('proj-a', [(1, 240000)])
        self.assertNotIn('Pasarlas a Sonnet y reanudar', [c['label'] for c in batches.dialog(bid, now=NOW)['choices']])
        refused = self.run_cli('answer', bid, '--sonnet', targets[0], '--now', str(NOW))
        self.assertEqual(2, refused.returncode)
        self.assertIn('Sonnet path is off', refused.stderr)
        self.assertIn(targets[0], ledger.pending())
        self.set_piece({'sonnet_path': True})
        view = batches.dialog(bid, now=NOW)
        self.assertIn('Pasarlas a Sonnet y reanudar', [c['label'] for c in view['choices']])
        self.assertIn('Pasarlas a Sonnet costaría', view['text'])
        self.assertIsNotNone(view['sonnet'])

    def test_a_missing_batch_is_a_usage_error(self):
        self.assertEqual(2, self.run_cli('show', 'nope', '--dialog').returncode)
        self.assertEqual(2, self.run_cli('answer', 'nope', '--approve', 'x').returncode)


class AnswerTests(BatchHarness):

    def test_approve_and_deny_are_recorded_and_the_next_wake_reads_them(self):
        t1 = self.waiting('proj-a', 'cli-a1')
        t2 = self.waiting('proj-a', 'cli-a2', ctx=300000)
        t3 = self.waiting('proj-a', 'cli-a3', ctx=320000)
        batches.sync(now=NOW)
        (bid,) = batches.open_batches()
        out = self.run_cli('answer', bid, '--approve', t1, '--deny', t2, '--now', str(NOW))
        self.assertEqual(0, out.returncode, out.stderr)
        self.assertIn('approved 1', out.stdout)
        self.assertIn('denied 1', out.stdout)
        self.assertIn('still waiting 1', out.stdout)
        self.assertEqual([t3], list(ledger.pending()))
        self.assertEqual('open', batches.open_batches()[bid]['status'])
        self.assertEqual([t3], batches.open_batches()[bid]['targets'])
        later = self.admit('revive', [t1, t2], at=NOW + 60)
        self.assertEqual('GRANT', self.verdict_of(later, t1)['verdict'])
        self.assertEqual('DENIED', self.verdict_of(later, t2)['verdict'])

    def test_answering_every_session_answers_the_batch_and_its_queue_item(self):
        t1 = self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        (bid,) = batches.open_batches()
        done = batches.answer(bid, approve=[t1], now=NOW)
        self.assertEqual([], done['left'])
        self.assertEqual({}, batches.open_batches())
        self.assertEqual('answered', batches.find_batch(bid)['status'])
        (item,) = self.queue_items('proj-a')
        self.assertEqual('answered', item['status'])
        self.assertEqual({}, ledger.pending())

    def test_a_session_that_is_not_in_the_batch_or_is_named_twice_is_refused(self):
        t1 = self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        (bid,) = batches.open_batches()
        with self.assertRaises(batches.AnswerError):
            batches.answer(bid, approve=['local_somebody'], now=NOW)
        with self.assertRaises(batches.AnswerError):
            batches.answer(bid, approve=[t1], deny=[t1], now=NOW)
        self.assertIn(t1, ledger.pending())

    def test_required_sonnet_uses_version_order_and_verifies_before_approval_and_delivery(self):
        self.set_piece({'required_sonnet': 'claude-sonnet-5-5'})
        self.calls_file([self.call('earlier', NOW - 90, model='claude-sonnet-5-10'),
                         self.call('later', NOW - 30, model='claude-sonnet-5-6')])
        target = self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        (bid,) = batches.open_batches()
        latest = 'claude-sonnet-5-10'
        view = batches.dialog(bid, now=NOW)
        self.assertEqual(latest, view['required_model'])
        self.assertEqual(latest, view['sessions'][0]['model'])
        self.assertEqual(3, len(view['choices']))
        self.assertIn('set_session_model', self.run_cli('show', bid, '--dialog', '--now', str(NOW)).stdout)
        with self.assertRaises(batches.AnswerError):
            batches.answer(bid, approve=[target], now=NOW)
        self.assertIn(target, ledger.pending())

        def selected(model):
            directory = os.path.join(self.dirs['app'], 'acct', 'org')
            os.makedirs(directory, exist_ok=True)
            with open(os.path.join(directory, target + '.json'), 'w') as stream:
                json.dump({'sessionId': target, 'cliSessionId': 'cli-a1', 'cwd': self.project('proj-a'),
                           'model': model}, stream)

        selected(latest)
        result = batches.answer(bid, approve=[target], now=NOW)
        self.assertEqual([target], result['sonnet'])
        selected('claude-opus-5-5')
        held = self.admit('revive', [target], at=NOW + 20)
        self.assertEqual('WAIT approval', self.verdict_of(held, target)['verdict'])
        selected(latest)
        allowed = self.admit('revive', [target], at=NOW + 30)
        self.assertEqual('GRANT', self.verdict_of(allowed, target)['verdict'])
        self.assertAlmostEqual(240000 * 3.85 / 1e6, self.verdict_of(allowed, target)['price'])
        self.assertEqual('WAIT approval', self.verdict_of(self.admit('revive', [target], at=NOW + 40), target)['verdict'])

    def test_required_sonnet_does_not_change_cheap_wakes_or_require_a_switch_to_deny(self):
        self.set_piece({'required_sonnet': 'claude-sonnet-5-6'})
        cheap = self.seed_stopped('cli-b1', 100, model='claude-opus-5-5')
        self.assertEqual('GRANT below threshold', self.verdict_of(self.admit('revive', [cheap]), cheap)['verdict'])
        target = self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        (bid,) = batches.open_batches()
        batches.answer(bid, deny=[target], now=NOW)
        self.assertEqual('DENIED', self.verdict_of(self.admit('revive', [target], at=NOW + 1), target)['verdict'])

    def test_the_sonnet_choice_records_a_sonnet_decision_priced_on_sonnet(self):
        self.set_piece({'sonnet_path': True})
        t1 = self.waiting('proj-a', 'cli-a1')
        batches.sync(now=NOW)
        (bid,) = batches.open_batches()
        batches.answer(bid, sonnet=[t1], now=NOW)
        with open(os.path.join(self.dirs['piece'], 'approvals.json')) as fh:
            (entry,) = json.load(fh)
        self.assertEqual('sonnet', entry['decision'])
        self.assertEqual(bid, entry['batch'])
        self.assertIn('sonnet', entry['estimate']['model'])
