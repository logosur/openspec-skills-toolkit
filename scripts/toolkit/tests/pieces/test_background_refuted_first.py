"""Another agent against the first round of these limits (R16g, the hour before the owner hears) and against what a held
file says (R4.17)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from scripts.toolkit.tests.pieces import test_background_replays as replays
from scripts.toolkit.tests.pieces import test_background_total as total
from scripts.toolkit.tests.pieces.background_world import LIB, simulate

BASE = 30 * 60          # the minute of the first round: everything here began 30 hours before
LOOKS = 'import sys, time; sys.path.insert(0, sys.argv[1]); from supervisor.bounded import first; ' \
        'time.sleep(max(0, float(sys.argv[2]) - time.time())); print(first.at())'


class HeldFileTest(total.TotalBase):
    def appending(self, w, before):
        """A command that appends a higher counter each minute to a log that held `before` since yesterday."""
        log = os.path.join(w.case.tmp, 'crawl.log')
        w.case.write(log, before)
        os.utime(log, (w.now - 86400, w.now - 86400))
        work = w.command('crawl', 'python3 crawl.py >> crawl.log', 'plain').run()
        work.open(log, '0102001')
        replays.answering(w, 'crawl')
        w.run(110, lambda minute: work.append(log, f'processed {minute + 1}/1000'))     # it says its first line when it starts
        return [(m, code) for m, _, code, _ in w.done], w.told('supervisor')

    def test_r4_17_what_it_writes_counts_in_a_log_that_held_a_higher_counter(self):
        fresh = simulate(self, self.appending, '')
        old = simulate(self, self.appending, 'processed 900/1000\n')
        self.assertEqual(old, fresh)


class MarkTest(unittest.TestCase):
    def test_many_first_looks_at_once_write_one_mark(self):
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home, True)
        env, go = dict(os.environ, SUPERVISOR_LOCK_HOME=home), str(time.time() + 2)
        looks = [subprocess.Popen([sys.executable, '-c', LOOKS, LIB, go], env=env, stdout=subprocess.PIPE, text=True) for _ in range(6)]
        seen = {float(look.communicate(timeout=60)[0]) for look in looks}
        with open(os.path.join(home, 'reviews', 'first-round.json')) as fh:
            self.assertEqual(seen, {json.load(fh)['at']})


class FirstHourTest(total.TotalBase):
    def arrive(self, w, groups, hours):
        """[(minute from the first round, notice)] of what the owner hears when nobody decides anything."""
        from supervisor.bounded import first
        os.unlink(first.path())
        first._KNOWN.clear()
        w.groups, w.timer = groups, True
        goes = w.command('goes', 'python3 crawl_goes.py', 'plain').run()
        ends = w.command('ends', 'python3 import_ends.py', 'plain').run()
        dies = w.command('dies', 'python3 export_dies.py', 'plain').run()
        writes = w.helper('pantalla', 'implementar la pantalla')
        answers = w.helper('revision', 'revisar las capturas')
        w.loose(['python3', 'left_stays.py'], exe='/usr/bin/python3')
        left = w.loose(['python3', 'left_ends.py'], exe='/usr/bin/python3')
        ghost = 'cli-a/subagents/agent-fantasma'
        w.record(ghost, 'user', 'encargo de anteayer que nunca contesto', at=w.start - 2 * 86400)
        w.meta(ghost, description='encargo de anteayer que nunca contesto')
        os.utime(w.transcript(ghost), (w.start - 2 * 86400, w.start - 2 * 86400))

        def script(minute):
            first._KNOWN.clear()
            goes.print(f'step {minute}/90000')
            replays.writes(w, writes, minute)
            if minute == BASE + 40:
                ends.end(notify=True)
                dies.end(notify=False)
                w.say(answers, 'Hecho: las capturas estan bien.')
                w.notify('cli-a', 'toolu_900', 'revision', 0)
                w.remove(left)
        w.run(0, script, range(BASE, BASE + hours * 60 + 1, 10))
        return [(m - BASE, text) for m, who, text in w.log if who == 'owner']

    def test_nothing_in_the_first_hour_then_once_for_each_work_that_goes_on(self):
        for groups in (True, False):
            with self.subTest(center=groups):
                heard = simulate(self, self.arrive, groups, 27)
                self.assertFalse([m for m, _ in heard if m < 60])
                heard = [(m, text) for m, text in heard if 'Informes de estado' not in text]     # the periodic report, not these limits
                told = ' '.join(text for _, text in heard)
                for gone in ('import_ends', 'export_dies', 'revisar las capturas', 'left_ends', 'anteayer'):
                    self.assertNotIn(gone, told)
                for name in ('crawl_goes', 'implementar la pantalla'):
                    self.assertEqual(sum(name in text for _, text in heard), 1, name)      # one notice for each work
