"""The mission of a carrier reaches it at the end of its turn, and the root is told what to do after a relay."""
import importlib
import json
import os
import subprocess
import sys
import unittest

from scripts.toolkit.tests.pieces.test_supervisor_lock import ENTRY
from scripts.toolkit.tests.pieces.test_supervisor_own_sessions import OwnBase, missions
from scripts.toolkit.tests.pieces.test_work_role import library

mission_cmd = importlib.import_module(f'{library().__name__}.mission_cmd')


class CarrierIsToldTest(OwnBase):
    """Stop hook of a session that carries an open mission and never got its line."""

    def setUp(self):
        super().setUp()
        self.session('local_own', ago_h=3)
        self.typed('cli-local_own', 'make the video of the poster')
        self.mission = self.open('--carrier', 'local_own', '--finish', 'commit', slug=None,
                                 source='order:make the video of the poster')['id']

    def stop(self, cli='cli-local_own', **extra):
        event = {'hook_event_name': 'Stop', 'session_id': cli, 'cwd': self.repo, 'stop_hook_active': False, **extra}
        done = subprocess.run([sys.executable, ENTRY, 'hook'], input=json.dumps(event), capture_output=True, text=True,
                              timeout=120, cwd=self.repo, env=dict(os.environ))
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout).get('reason', '') if done.stdout.strip() else ''

    def test_it_is_told_once_with_what_it_needs(self):
        said = self.stop()
        self.assertIn(f'\nMission: {self.mission}\n', said)
        self.assertIn(f'mission done {self.mission}', said)
        self.assertNotIn(f'Mission: {self.mission}', self.stop())

    def test_not_while_he_writes_there_nor_when_it_already_has_it(self):
        self.typed('cli-local_own', 'wait', ago_s=30)
        self.assertNotIn(f'Mission: {self.mission}', self.stop())
        self.typed('cli-local_own', f'Mission: {self.mission}')
        self.assertNotIn(f'Mission: {self.mission}', self.stop())

    def test_not_to_one_asleep_by_order(self):
        self.write(os.path.join(self.repo, '.claude', 'toolkit-override'), 'supervision.json',
                   json.dumps({'asleep': ['*']}))
        self.assertNotIn(f'Mission: {self.mission}', self.stop())

    def test_what_the_end_of_the_turn_said_counts_as_received(self):
        said = self.stop()
        path = os.path.join(self.home, 'projects', 'demo', 'cli-local_own.jsonl')
        with open(path, 'a') as handle:
            handle.write(json.dumps({'type': 'user', 'isMeta': True, 'timestamp': '2999-01-01T00:00:00Z',
                                     'message': {'role': 'user', 'content': f'Stop hook feedback:\n{said}'}}) + '\n')
        self.assertTrue(mission_cmd._reached(path, f'Mission: {self.mission}', 0))


class ReplacedCarrierTest(OwnBase):
    """D took over from C, which still carries the mission."""

    def test_the_finding_gives_the_orders_and_they_work(self):
        self.session('local_old', ago_h=3)
        mission = self.open('--carrier', 'local_old', '--finish', 'commit', slug=None, source='order:make it')['id']
        self.session('local_new', ago_h=3, status='idle')
        state = os.path.join(self.home, 'approval')
        os.environ['RESUME_APPROVAL_STATE'] = state
        self.addCleanup(os.environ.pop, 'RESUME_APPROVAL_STATE', None)
        self.write(state, 'handoffs.json', json.dumps(
            {'n': {'old': 'local_old', 'cli': 'cli-local_old', 'to': 'local_new', 'expires': 0}}))
        said = '\n'.join(self.lines())
        self.assertIn('NOMISSION session local_new', said)
        self.assertIn(f'mission step {mission} replace', said)
        self.assertIn(f'«Mission: {mission}»', said)
        self.cli_('mission', 'step', mission, 'replace', '--dir', self.repo)
        self.assertIsNone(missions.carrier_of(missions.get(self.key, mission)))


if __name__ == '__main__':
    unittest.main()
