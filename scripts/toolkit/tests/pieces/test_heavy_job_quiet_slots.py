#!/usr/bin/env python3
"""Tests of the quiet jobs of the `heavy-job` piece (change route-by-capacity, LR21, LR22, LR23).
Run: python3 -m unittest scripts.toolkit.tests.pieces.test_heavy_job_quiet_slots
The measure is tested over a made-up /proc with the clock in the hands of the test; the admission with real runs of the real
script over a temporary state directory, where a busy job is one busy loop (one thread)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))))

import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.tests.pieces.test_heavy_job_cpu_escape import HJ, SPEC, MeasureCase  # noqa: E402


class TwoSlotJobTest(MeasureCase):
    def test_its_use_is_added_once(self):
        """LR23: a job of weight 2 writes the same json in both of its slots."""
        HJ.write_infos(self.tmp, [0, 1], dict(self.job(50), slots=[0, 1], weight=2))
        HJ.write_info(self.tmp, 2, self.job(60))
        with mock.patch.object(HJ, 'light_slot_count', return_value=0), mock.patch.object(HJ, 'short_slot_count', return_value=0):
            runs = HJ.gated_runs(SPEC, self.tmp, [0, 1, 2, 3])
        self.assertEqual([info and info['pid'] for info in runs], [None, 50, 60], 'slot 3 has no json: it stays a job nobody knows')
        self.process(50, 0)
        self.process(60, 0)
        HJ.jobs_cpu_pct(runs[1:])
        self.now += 20
        self.process(50, 30)                # 15 % of ten threads
        self.process(60, 2)                 # 1 %
        self.assertAlmostEqual(HJ.jobs_cpu_pct(runs[1:]), 16.0, places=3)


if __name__ == '__main__':
    unittest.main()
