"""heavy-job started with a shell (`bash heavy-job status`) runs as Python, never as shell text."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[4] / 'global' / 'scripts' / 'heavy-job'


class HeavyJobUnderBash(unittest.TestCase):
    def run_with(self, program):
        with tempfile.TemporaryDirectory() as home:
            bin_dir = Path(home, 'bin')
            bin_dir.mkdir()
            marker = Path(home, 'executed')
            # Harmless stand-ins: if the shell reads the docstring, the backquoted words land here.
            for name in ('systemd', 'import', 'npm', 'make', 'docker'):
                fake = bin_dir / name
                fake.write_text(f'#!/bin/sh\necho {name} >> "{marker}"\n')
                fake.chmod(0o755)
            # Only the stand-ins and Python are reachable, so a regression cannot run a real command.
            (bin_dir / 'python3').symlink_to(sys.executable)
            env = {'HOME': home, 'PATH': str(bin_dir), 'HEAVY_JOB_DIR': f'{home}/slots',
                   'XDG_RUNTIME_DIR': home, 'LC_ALL': 'C.UTF-8'}
            done = subprocess.run([shutil.which(program), str(SCRIPT), '--help'], env=env, cwd=home, text=True,
                                  stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
            return done, marker.read_text() if marker.exists() else ''

    def test_a_shell_hands_over_to_python(self):
        expected, _ = self.run_with('python3')
        self.assertEqual(expected.returncode, 0, expected.stderr)
        self.assertIn('usage: heavy-job', expected.stdout)
        for shell in ('bash', 'sh'):
            with self.subTest(shell=shell):
                done, executed = self.run_with(shell)
                self.assertEqual(executed, '')
                self.assertEqual((done.returncode, done.stdout), (0, expected.stdout), done.stderr)


if __name__ == '__main__':
    unittest.main()
