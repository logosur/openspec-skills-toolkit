"""Another agent against the clock of a helper (R16.48) and against two counters that stay where they are."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

from scripts.toolkit.tests.pieces import test_background_total as total
from scripts.toolkit.tests.pieces.background_world import simulate
from scripts.toolkit.tests.pieces.test_background_replays import writes


def answers(w, helper):
    text = [{'type': 'text', 'text': 'Sigo esperando mi orden.'}]
    w.record(helper, 'assistant', text, message={'role': 'assistant', 'content': text, 'stop_reason': 'end_turn'})


def woken(w, helper, origin):
    w.record(helper, 'user', 'Ha terminado la espera.' if origin == 'task-notification' else 'Mi parte: sigo igual.', isMeta=True,
             origin={'kind': origin})


class StuckTest(total.TotalBase):
    def rounds(self, w, origin, every):
        """A helper of 24 h that goes round: it answers that it waits, `origin` wakes it half an hour later, and it does the same
        again. Looks each `every` minutes. The first minute at which anybody is told that its time is spent."""
        w.timer = True
        helper = w.helper('crawl', 'implementar la pantalla')

        def script(minute):
            if minute % 60 == 0:
                writes(w, helper, minute)
            elif minute % 60 == 15 and origin:
                answers(w, helper)
            elif minute % 60 == 45 and origin:
                woken(w, helper, origin)
                writes(w, helper, minute)
        looks = range(0, 24 * 60 + 1, every)
        w.run(0, script, looks)
        told = [m for m, who, text in w.log if who == 'supervisor' and total.SPENT in text and ' crawl ' in text]
        return bool(told or self.owner(w))

    def test_control_one_that_never_answers_is_told(self):
        self.assertTrue(simulate(self, self.rounds, '', 15))

    def test_r16_48_one_that_its_own_command_wakes_for_ever_is_told(self):
        """W-73."""
        self.assertTrue(simulate(self, self.rounds, 'task-notification', 15))

    def test_r16_48_one_that_the_report_of_its_own_helper_wakes_for_ever_is_told(self):
        self.assertTrue(simulate(self, self.rounds, 'peer', 15))


class TwoCountersTest(unittest.TestCase):
    def test_r4_18_two_percentages_that_stay_are_not_progress(self):
        """A stuck command that says the same two things at each turn: `cpu 12%` and `memory 45%`."""
        sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'global' / 'scripts' / 'lib'))
        from supervisor.bounded import progress
        with tempfile.TemporaryDirectory() as folder:
            path, seen, now, moved = os.path.join(folder, 'out'), {}, time.time(), []
            for minute in range(10):
                with open(path, 'a') as fh:
                    fh.write('cpu 12%\nmemory 45%\n')
                os.utime(path, (now + minute * 60,) * 2)
                before = seen.get('advanced')
                progress.output(seen, [path], now + minute * 60, False, now, path)
                if seen.get('advanced') != before:
                    moved.append(minute)
        self.assertLessEqual(len(moved), 1, moved)


if __name__ == '__main__':
    unittest.main()
