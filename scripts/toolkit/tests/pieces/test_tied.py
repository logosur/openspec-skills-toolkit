"""`tied_popen`: what a test starts does not outlive it."""
import os
import re
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces._tied import tied_popen

CODE = ('import sys\nfrom scripts.toolkit.tests.pieces._tied import tied_popen\n'
        'proc = tied_popen([sys.executable, "-c", "import time; time.sleep(120)"])\nprint(proc.pid, flush=True)\nproc.wait()\n')
LOOSE = re.compile(r'\bstart_new_session=True\b')
# Where the process has to outlive who started it, because that is what the test looks at: {file: how many}.
ON_PURPOSE = {'_tied.py': 2, 'test_heavy_job.py': 1, 'test_heavy_job_orphans.py': 2}


def alive(pid):
    try:
        with open(f'/proc/{pid}/stat') as handle:
            return handle.read().rsplit(')', 1)[1].split()[0] not in ('Z', 'X')
    except OSError:
        return False


class TiedTest(unittest.TestCase):
    def test_it_ends_with_a_test_that_is_killed(self):
        for how in (signal.SIGKILL, signal.SIGTERM):
            with self.subTest(how=how), subprocess.Popen([sys.executable, '-c', CODE], stdout=subprocess.PIPE, text=True,
                                                         cwd=REPO_ROOT) as test:
                pid = int(test.stdout.readline())
                self.assertTrue(alive(pid))
                test.send_signal(how)
                test.wait(timeout=10)
                deadline = time.monotonic() + 10
                while alive(pid) and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertFalse(alive(pid))

    def test_it_has_a_session_of_its_own(self):
        proc = tied_popen(['sleep', '30'])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        self.assertEqual(os.getsid(proc.pid), proc.pid)

    def test_no_other_test_starts_a_loose_one(self):
        found = {}
        for path in sorted(Path(__file__).parent.glob('*.py')):
            count = len(LOOSE.findall(path.read_text(encoding='utf-8')))
            if count:
                found[path.name] = count
        self.assertEqual(found, ON_PURPOSE, 'use `tied_popen`, or say here why it must outlive the test')
