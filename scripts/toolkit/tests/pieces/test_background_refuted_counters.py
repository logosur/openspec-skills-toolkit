"""Another agent against the counters of each file (R4.18) and against a mark of the first round that cannot be written."""
import os
import unittest

from scripts.toolkit.tests.pieces import test_background_replays as replays
from scripts.toolkit.tests.pieces import test_background_total as total
from scripts.toolkit.tests.pieces.background_world import simulate


class BatchTest(total.TotalBase):
    def converting(self, w, points):
        """A command that converts one file after another, a new one every `len(points)` minutes, each with its own percentage."""
        work = w.command('convert', 'bash convert_all.sh', 'plain').run()
        replays.answering(w, 'convert')

        def script(minute):
            item, step = divmod(minute, len(points))
            for point in points[step]:
                work.print(f'clip_{item:03}.mp4: {point}% done')
        w.run(45, script)
        return [(m, code) for m, _, code, _ in w.done]

    def test_r4_18_a_batch_seen_halfway_through_each_file(self):
        """Fifteen files, three minutes each, a line a minute: each file is finished and the next one begins again."""
        self.assertEqual([c for _, c in simulate(self, self.converting, [(20,), (60,), (100,)])], [0, 0, 0])

    def test_r4_18_a_batch_of_a_whole_file_between_two_looks(self):
        """A file a minute: every look reads one whole file, from 10 to 100."""
        self.assertEqual([c for _, c in simulate(self, self.converting, [(10, 55, 100)])], [0, 0, 0])


class NoMarkTest(total.TotalBase):
    def blocked(self, w, broken):
        """With `broken`, the mark cannot be written and everything else can: its lock is a folder."""
        from supervisor.bounded import first
        if broken:
            os.unlink(first.path())
            os.makedirs(first.path()[:-len('.json')] + '.lock', exist_ok=True)
            first._KNOWN.clear()
        w.timer = True
        w.command('crawl', 'python3 crawl.py', 'plain').run()
        w.run(0, None, range(0, 101))
        return len([1 for _, party, _ in w.log if party == 'session'])

    @unittest.expectedFailure                   # a limit: GAPS W-70
    def test_r16_its_session_is_not_asked_every_minute_without_the_mark(self):
        self.assertLessEqual(simulate(self, self.blocked, True), 2 * simulate(self, self.blocked, False))
