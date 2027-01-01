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
        """The notice of its own command is not an order of whoever launched it."""
        self.assertTrue(simulate(self, self.rounds, 'task-notification', 15))

    def test_r16_48_one_that_the_report_of_its_own_helper_wakes_for_ever_is_told(self):
        self.assertTrue(simulate(self, self.rounds, 'peer', 15))


class WatcherTest(total.TotalBase):
    def waiting(self, w, before):
        """Who hears of a supervisor's own watcher of three hours, launched with `before` in front."""
        w.timer = True
        w.own_watcher(before + '~/.claude/scripts/supervisor-lock wait --owner local_a', above=before.split())
        w.run(0, None, range(0, 181, 10))
        return sorted({who for _, who, _ in w.log})

    def test_r16_a_watcher_of_the_supervision_is_not_work(self):
        self.assertEqual(simulate(self, self.waiting, ''), [])

    def test_r16_a_watcher_with_its_limit_in_front_is_not_work_either(self):
        """Every wait in the background has to carry its limit, and `timeout` is one of the forms."""
        self.assertEqual(simulate(self, self.waiting, 'timeout 22000 '), [])


    def test_r16_work_that_names_a_watcher_is_work(self):
        """With the same limit in front, and with the words of a watcher in its text."""
        def scenario(w):
            w.timer = True
            w.command('crawl', 'timeout 22000 python3 crawl.py --note "supervisor-lock wait --owner local_a"', 'plain').run()
            w.run(0, None, range(0, 181, 10))
            return 'supervisor' in {who for _, who, text in w.log if ' crawl ' in text}
        self.assertTrue(simulate(self, scenario))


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
