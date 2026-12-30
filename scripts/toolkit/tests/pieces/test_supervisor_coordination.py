"""The local IDE channel is scoped, bounded and never wakes the supervisor."""
import json
import os
from pathlib import Path
from unittest.mock import patch

from scripts.toolkit.tests.pieces import test_supervisor_lock as sl


class CoordinationTests(sl.Base):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, self.env, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.root = Path(self.mkdir('project'))
        (self.root / 'CLAUDE.md').touch()
        self.coord = sl.load_entry('coord_test')._module('coordination')
        self.project = self.coord.projects.resolve(str(self.root))
        self.base = ['coordinate', '--dir', str(self.root)]
        self.owner = dict(self.project, session_id='local_owner', state='running', round=1,
                          heartbeat=self.coord.util.now_iso())
        self.store(self.owner)

    def store(self, owner):
        with self.coord.lock.Store() as store:
            store.write(self.project['key'], owner)

    def test_one_delivery_and_one_answer(self):
        def send():
            result = self.run_cli(*self.base, '--send', 'local update')
            self.assertEqual(0, result.returncode, result.stderr)
            return result.stdout.strip()
        ref = send()
        self.assertEqual(ref, send())
        path = self.coord.path_for(self.project['key'])
        self.assertEqual(0o600, path.stat().st_mode & 0o777)
        answer = [*self.base, '--reply', ref, '--text', 'received', '--session', 'local_owner']
        self.assertNotEqual(0, self.run_cli(*answer).returncode)
        beat = ['beat', '--session', 'local_owner', '--dir', str(self.root)]
        result = self.run_cli(*beat)
        self.assertIn('local update', result.stderr)
        self.assertNotIn('local update', self.run_cli(*beat).stderr)
        self.assertNotEqual(0, self.run_cli(*answer[:-1], 'local_other').returncode)
        self.assertEqual(0, self.run_cli(*answer).returncode)
        self.assertNotEqual(0, self.run_cli(*answer).returncode)
        result = json.loads(self.run_cli(*self.base, '--read', ref).stdout)
        self.assertEqual({'state': 'answered', 'reply': 'received'}, result)

    def test_stale_paused_wrong_scope_and_size(self):
        self.assertNotEqual(0, self.run_cli(*self.base, '--send', 'x' * 481).returncode)
        ref = self.run_cli(*self.base, '--send', 'limited').stdout.strip()
        self.coord.offer(dict(self.owner, state='paused'))
        self.assertEqual('queued', json.loads(self.run_cli(*self.base, '--read', ref).stdout)['state'])
        self.store(dict(self.owner, session_id='local_other'))
        self.coord.offer(self.owner)
        self.assertEqual('owner-changed', json.loads(self.run_cli(*self.base, '--read', ref).stdout)['state'])
        other = Path(self.mkdir('other'))
        (other / 'CLAUDE.md').touch()
        self.assertNotEqual(0, self.run_cli('coordinate', '--dir', str(other), '--read', ref).returncode)
        self.assertFalse(self.coord.load(self.coord.path_for(self.project['key']), float('inf')))
