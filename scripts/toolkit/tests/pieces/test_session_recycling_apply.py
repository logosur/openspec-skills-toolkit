"""Session recycling, applying (tasks 4.1, 4.5): the marker, the app's answer, the observed clear, the pick-up and the
text of a recycled helper."""
import hashlib
import json
import os
import time

from scripts.toolkit.tests.pieces import test_session_recycling_baton as bt
from scripts.toolkit.tests.pieces.test_session_recycling_detector import STAMP  # noqa: F401


class ApplyBase(bt.BatonBase):
    def setUp(self):
        super().setUp()
        self.supervisor = os.path.join(self.home, '.claude', 'supervisor')
        self.set_context(260000)
        self.put(self.baton_text())

    def apply(self, target='self', session='local_sup'):
        return self.recycle('--apply', '--target', target, session=session)

    def marker(self, sid='local_sup'):
        path = os.path.join(self.supervisor, 'recycle', sid + '.json')
        if not os.path.exists(path):
            return None
        with open(path) as handle:
            return json.load(handle)

    def put_marker(self, sid='local_sup', **fields):
        folder = self.mkdir(os.path.join('home', '.claude', 'supervisor', 'recycle'))
        with open(os.path.join(folder, sid + '.json'), 'w') as handle:
            json.dump(fields, handle)

    def lock_text(self):
        return self.read(os.path.join(self.supervisor, 'locks', self.key + '.json'))

    @staticmethod
    def read(path):
        with open(path) as handle:
            return handle.read()


class SupervisorApplyTest(ApplyBase):
    def test_a_runnable_supervisor_gets_a_marker_logs_and_the_clear_instruction(self):
        before = json.loads(self.run_cli('status', '--dir', self.repo_dir, '--json').stdout).get('skill_seen')
        r = self.apply()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('APPLIED local_sup supervisor T7 ctx=260000', r.stdout)
        self.assertIn('clear_session', r.stdout)
        self.assertIn('"self"', r.stdout)
        marker = self.marker()
        for key in ('applied_at', 'role', 'trigger', 'ctx_before', 'cli_before', 'baton_path', 'baton_sha'):
            self.assertIn(key, marker)
        self.assertEqual((marker['role'], marker['trigger'], marker['ctx_before'], marker['cli_before']),
                         ('supervisor', 'T7', 260000, 'cli-sup'))
        with open(marker['baton_path'], 'rb') as handle:
            self.assertEqual(marker['baton_sha'], hashlib.sha256(handle.read()).hexdigest())
        self.assertIn('applied local_sup', self.read(os.path.join(self.supervisor, 'recycle.log')))
        self.assertIn('applied local_sup', self.read(os.path.join(self.supervisor, 'history', self.key + '.log')))
        after = json.loads(self.run_cli('status', '--dir', self.repo_dir, '--json').stdout).get('skill_seen')
        self.assertEqual(after, before)

    def test_a_refusal_writes_nothing(self):
        self.merge_in_progress()
        lock_before = self.lock_text()
        r = self.apply()
        self.assertEqual(r.returncode, 7)
        self.assertIn('held=B4', r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.supervisor, 'recycle')))
        self.assertFalse(os.path.exists(os.path.join(self.supervisor, 'recycle.log')))
        self.assertEqual(self.lock_text(), lock_before)

    def test_a_baton_that_fails_the_lint_refuses_the_apply(self):
        os.unlink(os.path.join(self.folder, 'BATON-supervisor.md'))
        r = self.apply()
        self.assertEqual(r.returncode, 7)
        self.assertIn('BATON missing', r.stderr)
        self.assertIsNone(self.marker())

    def test_a_session_that_is_not_due_is_refused(self):
        self.set_context(120000)
        r = self.apply()
        self.assertEqual(r.returncode, 7)
        self.assertIn('NOT-DUE', r.stderr)

    def test_only_the_supervisor_recycles_itself(self):
        r = self.apply('local_sup', session='local_closer')
        self.assertEqual(r.returncode, 7)
        self.assertIn('B12', r.stderr)

    def test_a_session_outside_the_lock_is_b12(self):
        r = self.apply('local_ghost')
        self.assertEqual((r.returncode, 'held=B12' in r.stderr), (7, True))

    def test_off_refuses_and_writes_nothing(self):
        self.write_config(enabled=False)
        r = self.apply()
        self.assertEqual(r.returncode, 7)
        self.assertFalse(os.path.exists(os.path.join(self.supervisor, 'recycle')))


class ClearOrderTest(ApplyBase):
    def test_both_orders_say_remote_control_is_no_reason_and_only_a_refused_call_declines(self):
        own = self.apply().stdout
        self.set_context(140000, who='closer', idle_min=61)
        self.write_config(max_context_tokens=0)
        helper = self.apply('local_closer').stdout
        for text in (own, helper):
            self.assertIn('con él activado el vaciado funciona', text)
            self.assertIn('después de llamarla y que la propia app la rechace', text)


class DoneTest(ApplyBase):
    def done(self, result, *extra, target='self'):
        return self.recycle('--done', target, '--result', result, *extra)

    def test_queued_is_recorded(self):
        self.assertEqual(self.apply().returncode, 0)
        r = self.done('queued')
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'DONE local_sup'))
        self.assertIn('queued_at', self.marker())

    def test_a_self_clear_cannot_be_recorded_as_cleared(self):
        self.assertEqual(self.apply().returncode, 0)
        self.assertEqual(self.done('cleared').returncode, 7)
        self.assertNotIn('cleared_at', self.marker())

    def test_a_declined_clear_holds_b10_and_ends_b11(self):
        self.assertEqual(self.apply().returncode, 0)
        r = self.done('declined', '--why', 'remote control')
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'DECLINED local_sup'))
        self.assertIn('declined_at', self.marker())
        self.assertEqual(self.rows()['local_sup']['held'], 'B10')

    def test_done_without_a_marker_is_refused(self):
        self.assertEqual(self.done('queued').returncode, 7)

    def test_picked_up_needs_a_fresh_marker_and_records_the_pickup(self):
        self.assertEqual(self.recycle('--picked-up').returncode, 7)
        self.assertEqual(self.apply().returncode, 0)
        r = self.recycle('--picked-up')
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'PICKED-UP local_sup'))
        self.assertIn('picked_up_at', self.marker())
        self.assertEqual(self.recycle('--picked-up').returncode, 7)


class ObservedClearTest(ApplyBase):
    def applied(self, minutes_ago=3, **extra):
        self.put_marker(applied_at=time.time() - minutes_ago * 60, role='supervisor', trigger='T7', ctx_before=260000,
                        cli_before='cli-sup', transcript_before=None, **extra)

    def cleared_record(self):
        self.record('local_sup', 'Supervisora de demo', titleSource='tool', cliSessionId=None)

    def test_the_clear_is_observed_in_the_app_record_only(self):
        self.applied()
        self.rows()
        self.assertNotIn('cleared_at', self.marker())          # the app record still shows the old id
        self.cleared_record()
        self.rows()
        self.assertIn('cleared_at', self.marker())

    def test_a_new_cli_id_also_counts(self):
        self.applied()
        self.record('local_sup', 'Supervisora de demo', titleSource='tool', cliSessionId='cli-new')
        self.rows()
        self.assertIn('cleared_at', self.marker())

    def test_a_previous_recycle_not_picked_up_holds_b11(self):
        self.applied()
        self.assertEqual(self.rows()['local_sup']['held'], 'B11')

    def test_the_pickup_deadline_reports_failure_and_no_new_recycle(self):
        self.applied(minutes_ago=25)
        self.cleared_record()
        self.rows()
        self.marker_cleared = self.marker()
        with open(os.path.join(self.supervisor, 'recycle', 'local_sup.json'), 'w') as handle:
            json.dump(dict(self.marker_cleared, cleared_at=time.time() - 25 * 60), handle)
        r = self.recycle()
        self.assertIn('PICKUP-FAILED local_sup', r.stdout)
        self.assertNotIn('RECYCLE local_sup', r.stdout)
        self.assertEqual(r.returncode, 0)

    def test_a_pickup_inside_the_deadline_is_not_a_failure(self):
        self.applied(minutes_ago=5)
        self.cleared_record()
        self.assertNotIn('PICKUP-FAILED', self.recycle().stdout)

    def test_a_dropped_clear_with_a_developer_message_is_not_cleared_and_lifts_b11(self):
        path = self.transcript('cli-sup', self.call(260000, bt.iso(time.time() - 600)))
        later = time.time() - 60
        with open(path, 'a') as handle:
            handle.write(json.dumps({'type': 'user', 'timestamp': bt.iso(later), 'message': {
                'role': 'user', 'content': 'hola, sigues ahí?'}}) + '\n')
        self.put_marker(applied_at=time.time() - 120, role='supervisor', trigger='T7', ctx_before=260000,
                        cli_before='cli-sup', transcript_before=path)
        row = self.rows()['local_sup']
        self.assertIn('not_cleared_at', self.marker())
        self.assertEqual(row['held'], 'B2')       # B11 is lifted and the developer's message holds it now


class HelperTest(ApplyBase):
    def setUp(self):
        super().setUp()
        self.write_config(max_context_tokens=0)
        self.set_context(140000, who='closer', idle_min=61)

    def test_a_helper_apply_prints_the_message_and_no_clear_call(self):
        r = self.apply('local_closer')
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        self.assertTrue(lines[0].startswith('APPLIED local_closer closer T1'))
        self.assertTrue(lines[1].startswith('[reciclar sesión]'))
        self.assertNotIn('CLEAR self', r.stdout)
        marker = self.marker('local_closer')
        self.assertIsNone(marker['baton_path'])

    def test_the_wake_text_is_printed_once_and_names_the_brief(self):
        self.assertEqual(self.recycle('--wake-text', 'local_closer').returncode, 7)       # no marker yet
        self.assertEqual(self.apply('local_closer').returncode, 0)
        r = self.recycle('--wake-text', 'local_closer')
        self.assertEqual(r.returncode, 0)
        self.assertIn('wait-closer', r.stdout)
        self.assertIn('f4b-cierre-de-sesiones.md', r.stdout)
        self.assertEqual(self.recycle('--wake-text', 'local_closer').returncode, 7)       # delivered once

    def test_the_questions_text_names_its_queue_and_brief(self):
        self.set_context(140000, who='box', idle_min=61)
        self.assertEqual(self.apply('local_box').returncode, 0)
        r = self.recycle('--wake-text', 'local_box')
        self.assertIn('ask-queue', r.stdout)
        self.assertIn('f5-decisiones.md', r.stdout)
        self.assertNotIn('wait-closer', r.stdout)

    def test_a_supervisor_has_no_wake_text(self):
        self.assertEqual(self.recycle('--wake-text', 'local_sup').returncode, 7)

    def test_a_helper_clear_observed_ends_its_recycle_without_a_pickup(self):
        self.assertEqual(self.apply('local_closer').returncode, 0)
        self.set_context(140000, who='closer', idle_min=70)       # a later idle stretch: a new episode, due again
        self.assertEqual(self.rows()['local_closer']['held'], 'B11')
        self.record('local_closer', 'Cierre de sesiones de demo', titleSource='tool', cliSessionId=None)
        row = self.rows()['local_closer']
        self.assertNotEqual(row['held'], 'B11')
        self.assertFalse(row['pickup_failed'])

    def test_children_are_never_due_without_child_in_roles(self):
        self.set_context(260000, who='child', idle_min=90)
        self.assertNotIn('local_child', self.rows())
