"""Tests for the I/O pressure and free-disk admission of heavy-job (openspec change heavy-job-io-admission).

Everything is synthetic: the I/O pressure comes from a file named by HEAVY_JOB_IO_PRESSURE, the free space from a JSON
file named by HEAVY_JOB_DISK_FAKE, the limits from a temporary heavy-job.json (CLAUDE_TOOLKIT_CONFIG_DIR), and every
duration is a fraction of a minute. The machine's own pressure and disks are never read.
"""
import os
import sys
import unittest

# The safety defaults of the suite (scripts/toolkit/tests/__init__.py) also apply when this file runs as a loose script.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.paths import REPO_ROOT

SCRIPT = str(REPO_ROOT / 'global/scripts/heavy-job')


class SandboxDefaultsTest(unittest.TestCase):
    """R7: the suite reads neither the real I/O pressure nor the real disks unless a test names its own files."""

    def test_both_readings_name_paths_that_do_not_exist(self):
        for key in ('HEAVY_JOB_IO_PRESSURE', 'HEAVY_JOB_DISK_FAKE'):
            path = os.environ.get(key)
            self.assertTrue(path, f'{key} is not set by the test package')
            self.assertTrue(path.startswith(os.path.join(os.sep, 'nonexistent', 'heavy-job-tests') + os.sep), path)
            self.assertFalse(os.path.exists(path), path)


if __name__ == '__main__':
    unittest.main()
