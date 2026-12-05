"""Session recycling, the wake of the fresh context (task 4.3): the `recycled` reason of `revive` and the Remote Control
grace between the clear and the pick-up."""
import json
import os
import time

from scripts.toolkit.tests.pieces import test_remote_control_always as rcb
from scripts.toolkit.tests.pieces import test_session_recycling_apply as ap


class ReviveRecycledTest(ap.ApplyBase):
    def cleared(self, minutes_ago=3, cleared_ago=1, **extra):
        self.put_marker(applied_at=time.time() - minutes_ago * 60, cleared_at=time.time() - cleared_ago * 60,
                        role='supervisor', trigger='T7', ctx_before=260000, cli_before='cli-sup', transcript_before=None,
                        baton_path=os.path.join(self.folder, 'BATON-supervisor.md'), **extra)
        self.record('local_sup', 'Supervisora de demo', titleSource='tool', cliSessionId=None)

    def plan(self):
        r = self.run_cli('revive', '--json')
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def targets(self, plan=None):
        return [t for t in (plan or self.plan())['targets'] if t['reason'] == 'recycled']

    def state(self):
        with open(os.path.join(self.supervisor, 'revive.json')) as handle:
            return json.load(handle)

    def test_a_cleared_supervisor_is_named_with_the_whole_pickup_text(self):
        self.cleared()
        targets = self.targets()
        self.assertEqual(len(targets), 1)
        text = targets[0]['message']
        self.assertTrue(text.startswith('['), text[:40])
        for piece in ('1) invoca la skill supervisa-sesiones', '3) lee el testigo', '7) `~/.claude/scripts/supervisor-lock recycle',
                      'BATON-supervisor.md'):
            self.assertIn(piece, text)
        self.assertEqual(targets[0]['session_id'], 'local_sup')
        entry = self.state()[self.key]
        self.assertEqual((entry['kind'], entry['attempts']), ('recycled', 1))
        self.assertTrue(entry['message_sha'])

    def test_the_plain_output_names_the_reason(self):
        self.cleared()
        r = self.run_cli('revive')
        self.assertIn('RECYCLED local_sup', r.stdout)

    def test_nothing_is_named_before_the_clear_is_observed(self):
        self.put_marker(applied_at=time.time() - 120, role='supervisor', trigger='T7', ctx_before=260000,
                        cli_before='cli-sup', transcript_before=None)
        self.assertEqual(self.targets(), [])

    def test_a_picked_up_supervisor_is_not_named(self):
        self.cleared(picked_up_at=time.time() - 30)
        self.assertEqual(self.targets(), [])

    def test_a_declined_or_errored_recycle_is_not_named(self):
        self.cleared(declined_at=time.time() - 30)
        self.assertEqual(self.targets(), [])

    def test_with_the_option_off_nothing_is_named(self):
        self.cleared()
        self.write_config(enabled=False)
        plan = self.plan()
        self.assertEqual(self.targets(plan), [])
        self.assertFalse(any(isinstance(e, dict) and e.get('kind') == 'recycled'
                             for e in (self.state() if os.path.exists(os.path.join(self.supervisor, 'revive.json')) else {}).values()))

    def test_a_stale_marker_is_not_named(self):
        self.cleared(minutes_ago=26 * 60, cleared_ago=25 * 60)
        self.assertEqual(self.targets(), [])

    def test_a_second_run_waits_and_three_notices_give_up(self):
        self.cleared()
        self.assertEqual(len(self.targets()), 1)
        again = self.plan()
        self.assertEqual(self.targets(again), [])
        self.assertTrue(any(n.startswith('WAIT-RECYCLED local_sup') for n in again['notes']), again)
        data = self.state()
        data[self.key]['planned_at'] = time.time() - 3600
        data[self.key]['attempts'] = 3
        with open(os.path.join(self.supervisor, 'revive.json'), 'w') as handle:
            json.dump(data, handle)
        gave = self.plan()
        self.assertEqual(self.targets(gave), [])
        self.assertTrue(any(n.startswith('GIVEUP-RECYCLED') for n in gave['notes']), gave)

    def test_the_pickup_ends_the_notices_and_forgets_the_entry(self):
        self.cleared()
        self.assertEqual(len(self.targets()), 1)
        self.assertEqual(self.recycle('--picked-up').returncode, 0)
        self.assertEqual(self.targets(), [])
        self.assertNotIn(self.key, {k for k, v in self.state().items() if isinstance(v, dict) and v.get('kind') == 'recycled'})

    def test_a_paused_project_is_not_named(self):
        self.cleared()
        with open(os.path.join(self.pause_home, 'demo.json'), 'w') as handle:
            json.dump({'key': 'demo', 'name': 'demo', 'checkout': os.path.realpath(self.repo_dir),
                       'paused_at': '2026-12-01T10:00:00+00:00', 'blocked': []}, handle)
        self.assertEqual(self.targets(), [])


class RemoteControlGraceTest(rcb.Base):
    """The same fixtures as the Remote Control tests: a session cleared by a recycle is off until its pick-up."""
    def setUp(self):
        super().setUp()
        self.write_config(remote_control_always=True, rc_off_grace_min=10, recycle={'enabled': True})

    def wait(self):
        r = self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--timeout', '3', '--interval', '0.2')
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def off(self, sid, minutes):
        self.assertEqual(self.report(sid, 'off').returncode, 0)
        self.backdate(sid, minutes)

    def marker(self, **fields):
        folder = os.path.join(self.home, '.claude', 'supervisor', 'recycle')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'local_sup.json'), 'w') as handle:
            json.dump(dict({'applied_at': time.time() - 300, 'role': 'supervisor'}, **fields), handle)

    def test_a_supervisor_between_its_clear_and_its_pickup_is_not_signalled(self):
        self.off('local_sup', 20)
        self.marker(cleared_at=time.time() - 120)
        self.assertNotIn('RCOFF', self.wait())

    def test_after_the_pickup_deadline_it_is_signalled_again(self):
        self.off('local_sup', 40)
        self.marker(cleared_at=time.time() - 40 * 60)
        self.assertIn('RCOFF 1 local_sup', self.wait())

    def test_a_picked_up_session_that_stays_off_is_signalled(self):
        self.off('local_sup', 20)
        self.marker(cleared_at=time.time() - 120, picked_up_at=time.time() - 60)
        self.assertIn('RCOFF 1 local_sup', self.wait())

    def test_with_the_option_off_the_marker_changes_nothing(self):
        self.write_config(remote_control_always=True, rc_off_grace_min=10)
        self.off('local_sup', 20)
        self.marker(cleared_at=time.time() - 120)
        self.assertIn('RCOFF 1 local_sup', self.wait())
