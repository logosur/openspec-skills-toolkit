"""Each round shows the sessions whose model is off the one configured for their role, the root included."""
import json
import os
import time
import unittest

from scripts.toolkit.tests.pieces import test_supervisor_lock as base

GOOD, OTHER = 'model-of-the-role', 'model-of-another'


class ModelRoles(base.SubprojectSessionsBase):
    def setUp(self):
        super().setUp()
        r = self.run_cli('acquire', '--dir', self.repo_path, '--session', 'local_root', '--subproject', 'main')
        self.assertEqual(r.returncode, 0, r.stderr)

    def configure(self, roles):
        with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
            json.dump({'role_models': roles}, fh)

    def app_session(self, local, model):
        folder = os.path.join(self.app, 'account', 'org')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, local + '.json'), 'w') as fh:
            json.dump({'sessionId': local, 'cliSessionId': 'cli_' + local, 'cwd': self.repo_path, 'model': model,
                       'title': 'demo-repo · ' + local, 'lastActivityAt': int(time.time() * 1000)}, fh)
        self.session(local)

    def listing(self, *flags):
        r = self.run_cli('sessions', '--dir', self.repo_path, '--subproject', 'main', *flags)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        return r.stdout

    def off(self):
        return [line for line in self.listing().splitlines() if line.startswith('MODEL ')]

    def test_a_root_on_another_model_has_one_line_about_itself(self):
        self.configure({'root': GOOD})
        self.app_session('local_root', OTHER)
        self.assertEqual(self.off(), [f'MODEL local_root root: on {OTHER}, its role says {GOOD}'])
        rows = {row['id']: row for row in json.loads(self.listing('--json'))}
        self.assertEqual(rows['local_root']['model_off'], [GOOD])

    def test_the_accepted_models_of_a_role(self):
        self.configure({'root': [GOOD, OTHER], 'none': GOOD})
        self.app_session('local_root', OTHER + '[1m]')
        self.app_session('local_worker', OTHER)
        self.assertEqual(self.off(), [f'MODEL local_worker none: on {OTHER}, its role says {GOOD}'])

    def test_nothing_configured_says_nothing(self):
        self.app_session('local_root', OTHER)
        self.assertEqual(self.off(), [])
        self.assertNotIn('model_off', self.listing('--json'))


if __name__ == '__main__':
    unittest.main()
