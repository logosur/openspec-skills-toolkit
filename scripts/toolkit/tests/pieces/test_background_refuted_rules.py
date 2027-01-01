"""Another agent against the counter of a label (R4.18)."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path


class LabelTest(unittest.TestCase):
    def moved(self, block, turns=10):
        """The turns at which a command that writes `block` again and again is seen to advance."""
        sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'global' / 'scripts' / 'lib'))
        from supervisor.bounded import progress
        with tempfile.TemporaryDirectory() as folder:
            path, seen, now, moved = os.path.join(folder, 'out'), {}, time.time(), []
            for minute in range(turns):
                with open(path, 'a') as fh:
                    fh.write(block)
                os.utime(path, (now + minute * 60,) * 2)
                before = seen.get('advanced')
                progress.output(seen, [path], now + minute * 60, False, now, path)
                if seen.get('advanced') != before:
                    moved.append(minute)
        return moved

    @unittest.expectedFailure
    def test_r4_18_two_rows_that_differ_only_in_a_number_of_their_label(self):
        """`shard 1` and `shard 2` read as one label with two figures, so a stuck one advances at every look."""
        self.assertLessEqual(len(self.moved('shard 1: 3/10\nshard 2: 7/10\n')), 1)


if __name__ == '__main__':
    unittest.main()
