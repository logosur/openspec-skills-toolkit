"""The minutes between two status reports of a supervisor (`status_report_min`, piece `supervision`)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'global', 'scripts', 'lib')
CODE = """
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
from supervisor import guard_report, language
language.final_text = lambda *a: 'Sigo.'
owner = {'key': 'k', 'checkout': sys.argv[2], 'phase': 'F6'}
stamp = guard_report.report_stamp(owner)
os.makedirs(os.path.dirname(stamp), exist_ok=True)
open(stamp, 'w').close()
now = time.time()
def due(minutes):
    return bool(guard_report.report_block(owner, 'local_x', {}, 'cli', now=now + minutes * 60))
print(json.dumps([due(29), due(31), due(119), due(121), guard_report.REPORT_EVERY_GUARD_S]))
"""


class StatusReportIntervalTest(unittest.TestCase):
    def answers(self, config):
        with tempfile.TemporaryDirectory() as home:
            folder = os.path.join(home, '.config', 'claude-toolkit', 'config')
            os.makedirs(folder)
            with open(os.path.join(folder, 'supervision.json'), 'w') as handle:
                json.dump(config, handle)
            env = {k: v for k, v in os.environ.items() if not k.startswith(('SUPERVISOR_', 'CLAUDE_', 'XDG_'))}
            env.update(HOME=home, CLAUDE_TOOLKIT_CONFIG_DIR=folder, SUPERVISOR_HOME=os.path.join(home, 'supervisor'))
            out = subprocess.run([sys.executable, '-c', CODE, LIB, home], env=env, capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            return json.loads(out.stdout)

    def test_default_is_thirty_minutes(self):
        self.assertEqual(self.answers({}), [False, True, True, True, 7200])

    def test_the_machine_can_ask_for_two_hours(self):
        self.assertEqual(self.answers({'status_report_min': 120}), [False, False, False, True, 7200])

    def test_on_guard_it_is_never_more_often_than_at_work(self):
        self.assertEqual(self.answers({'status_report_min': 180})[4], 10800)


if __name__ == '__main__':
    unittest.main()
