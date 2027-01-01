"""Cases run against the total of one piece of work (R16f), all while the rest is only recorded, as installed."""
import glob
import os
import unittest

from scripts.toolkit.tests.pieces import test_background_total as total
from scripts.toolkit.tests.pieces.background_world import simulate
from scripts.toolkit.tests.pieces.test_background_replays import answer, killed

STEP = 5
CUT, SPENT, WHY = total.CUT, total.SPENT, total.WHY


def decide(w, task, minute, *extra):
    return w.case_exit(task, '--decide', 'justified', '--until', w.case_time(minute), *WHY, *extra, by='cli-sup')


def says(w, uuid, text):
    w.record('cli-sup', 'user', text, origin={'kind': 'human'}, uuid=uuid)


class Refuted(total.TotalBase):
    def run_as_installed(self, scenario, *args):
        return simulate(self, scenario, *args, speaks=False)

    def test_one_message_of_his_is_one_yes_for_two_pieces_of_work(self):
        """R16f: a message SHALL NOT be used twice."""
        def scenario(w):
            w.timer, out = True, {}
            works = [w.command(name, f'python3 {name}.py').run() for name in ('crawl', 'index')]

            def script(minute):
                for work in works:
                    work.print(f'step {minute}/90000')
                for name in ('crawl', 'index'):
                    if minute == 110:
                        decide(w, name, 340)
                    if minute == 340:
                        decide(w, name, 360)
                if minute == 365:
                    says(w, 'm-order', 'que el rastreo siga')
                    out.update({n: decide(w, n, 420, '--order', 'm-order')[0] for n in ('crawl', 'index')})
            w.run(0, script, range(0, 371, STEP))
            return out
        self.assertEqual(self.run_as_installed(scenario), {'crawl': 0, 'index': 2})

    def told_to_cut(self, w, command, argv):
        """(told to be cut, told to wait, the notices of the owner) of a command that never ends and that nobody signs after
        the total."""
        w.timer = True
        w.command('crawl', command, argv).run()

        def script(minute):
            if minute in (110, 340):
                decide(w, 'crawl', 340 if minute == 110 else 360)
        w.run(0, script, range(0, 461, STEP))
        told = [text for m, who, text in w.log if who == 'supervisor' and m >= 360]
        return any(CUT in t for t in told), any('no se corta, sea la hora que sea' in t for t in told), self.owner(w)

    def test_a_hung_wait_for_a_merge_is_cut(self):
        line = 'until git merge-base --is-ancestor HEAD origin/main; do sleep 30; done'
        self.assertEqual(self.run_as_installed(self.told_to_cut, line, ['bash', '-c', line])[:2], (True, False))

    def test_a_watcher_of_a_deploy_log_is_cut(self):
        argv = ['tail', '-f', 'logs/deploy.log']
        self.assertEqual(self.run_as_installed(self.told_to_cut, ' '.join(argv), argv)[:2], (True, False))

    def test_saying_stopped_while_it_goes_on_does_not_silence_it(self):
        def scenario(w, how):
            w.timer, said = True, []
            work = w.command('crawl', 'python3 crawl.py').run()

            def script(minute):
                work.print(f'step {minute}/90000')
                if minute in (110, 340):
                    decide(w, 'crawl', 340 if minute == 110 else 360)
                if minute > 360 and any(m >= minute - STEP and who == 'supervisor' and 'crawl' in text for m, who, text in w.log):
                    said.append(minute)
                    w.case_exit('crawl', '--decide', how, by='cli-sup')
            w.run(0, script, range(0, 541, STEP))
            return len([m for m, who, text in w.log if who == 'supervisor' and m > 480]), self.owner(w)
        for how in ('stopped', 'relieved'):
            with self.subTest(how=how):
                late, owner = self.run_as_installed(scenario, how)
                self.assertGreater(late, 0)
                self.assertEqual(len(owner), 1)

    def passes(self, w, minutes, count, code, worker='plain', command='python3 photos.py'):
        """`count` runs of the same command, one after the other, each ending by itself."""
        w.timer, work = True, None
        for minute in range(0, minutes * count, STEP):
            def script(m):
                nonlocal work
                if m % minutes == 0:
                    if work:
                        work.end(notify=True, code=code)
                    work = w.command(f'pass{m // minutes}', command, worker).run()
                work.print(f'photo {m % minutes}/260')
            w.run(0, script, [minute])
        return [m for m, who, text in w.log if who != 'owner' and (CUT in text or SPENT in text)], self.owner(w)

    def test_healthy_passes_and_full_suites_are_never_told_to_be_cut(self):
        for args in ((50, 10, 0), (15, 30, 1, 'test', 'python3 -m pytest tests')):
            with self.subTest(args=args):
                self.assertEqual(self.run_as_installed(self.passes, *args), ([], []))

    @unittest.expectedFailure       # W-61 in the GAPS of the change
    def test_passes_that_end_with_the_same_line_and_an_error_code(self):
        """Informative: R1c counts them as one piece of work that never ended."""
        self.assertEqual(self.run_as_installed(self.passes, 50, 10, 1), ([], []))

    def test_an_ml_job_of_three_hours_is_signed_and_never_told_to_be_cut(self):
        def scenario(w):
            w.timer, out = True, {}
            work = w.command('train', 'timeout 3h python3 train.py').run()

            def script(minute):
                work.print(f'epoch {minute}/180')
                if minute == 5:
                    out['expect'] = answer(w, 'train', '--expect-min', '180', by='cli-sup')[0]
                if minute == 125:
                    out['signed'] = decide(w, 'train', 190)[0]
            w.run(0, script, range(0, 176, STEP))
            work.end(notify=True, code=0)
            w.run(0, None, range(180, 300, STEP))
            return out, [m for m, who, text in w.log if CUT in text or SPENT in text], self.owner(w)
        out, cut, owner = self.run_as_installed(scenario)
        self.assertEqual((out, cut, owner), ({'expect': 2, 'signed': 0}, [], []))

    def test_started_again_from_another_session_it_keeps_its_clock(self):
        def scenario(w, command):
            w.timer = True
            first = w.command('first', 'python3 crawl.py').run()

            def script(minute):
                first.print(f'step {minute}/90000')
                if minute in (110, 340):
                    decide(w, 'first', 340 if minute == 110 else 360)
            w.run(0, script, range(0, 381, STEP))
            killed(first)
            w.run(0, None, [380, 385])
            w.join('local_b', 'cli-b')
            w.command('second', command, session='cli-b').run()
            w.run(0, None, range(390, 411, STEP))
            return w.case_exit('second', '--decide', 'justified', '--until', w.case_time(500), *WHY, by='cli-sup', session='cli-b')
        self.assertEqual(self.run_as_installed(scenario, 'python3 crawl.py')[0], 2)

    def test_the_same_work_under_a_changed_command_line(self):
        """Informative: what counts as the same goal (R1b)."""
        def scenario(w, command):
            w.timer = True
            first = w.command('first', 'python3 crawl.py').run()

            def script(minute):
                first.print(f'step {minute}/90000')
                if minute in (110, 340):
                    decide(w, 'first', 340 if minute == 110 else 360)
            w.run(0, script, range(0, 381, STEP))
            killed(first)
            w.run(0, None, [380, 385])
            w.command('second', command).run()
            w.run(0, None, range(390, 511, STEP))
            return decide(w, 'second', 600)[0]
        got = {c: self.run_as_installed(scenario, c) for c in ('python3 crawl.py --resume 7', 'cd . && python3 crawl.py')}
        self.assertEqual(got, dict.fromkeys(got, 2))

    def test_a_state_damaged_or_a_clock_that_goes_back(self):
        def scenario(w, harm):
            w.timer, out = True, {}
            work = w.command('crawl', 'python3 crawl.py').run()

            def script(minute):
                work.print(f'step {minute}/90000')
                if minute in (110, 340):
                    decide(w, 'crawl', 340 if minute == 110 else 360)
                if minute == 365:
                    says(w, 'm-order', 'que siga')
                    out['first'] = decide(w, 'crawl', 420, '--order', 'm-order')[0]
                if minute == 425:
                    folder = os.path.join(w.case.env['SUPERVISOR_LOCK_HOME'], 'reviews')
                    if harm == 'clock':
                        w.shift = 3 * 3600
                    else:
                        for path in glob.glob(os.path.join(folder, 'goals-*.json')):
                            if harm == 'gone':
                                os.remove(path)
                            else:
                                w.case.write(path, '{"goals": [')
                if minute == 440:
                    out['unsigned'] = decide(w, 'crawl', 500 if harm != 'clock' else 320)
                    out['same message'] = decide(w, 'crawl', 500 if harm != 'clock' else 320, '--order', 'm-order')
            w.run(0, script, range(0, 451, STEP))
            return {k: v if k == 'first' else (v[0], v[1][-160:]) for k, v in out.items()}
        for harm in ('gone', 'damaged', 'clock'):
            with self.subTest(harm=harm):
                out = self.run_as_installed(scenario, harm)
                self.assertEqual((out['unsigned'][0], out['same message'][0]), (2, 2))

    def test_a_signature_one_minute_before_the_total_and_a_message_of_a_third_session(self):
        def scenario(w):
            w.timer, out = True, {}
            work = w.command('crawl', 'python3 crawl.py').run()

            def script(minute):
                work.print(f'step {minute}/90000')
                if minute in (110, 340):
                    decide(w, 'crawl', 340 if minute == 110 else 355)
                if minute == 359:
                    out['past'] = decide(w, 'crawl', 362)[0]
                    out['to it'] = decide(w, 'crawl', 360)[0]
                if minute == 365:
                    w.join('local_b', 'cli-b')
                    w.record('cli-b', 'user', 'que siga', origin={'kind': 'human'}, uuid='m-third')
                    out['third'] = decide(w, 'crawl', 420, '--order', 'm-third')[0]
            w.run(0, script, [*range(0, 356, STEP), 359, 360, 365, 370])
            return out, [m for m, who, text in w.log if who == 'supervisor' and SPENT in text][:1]
        self.assertEqual(self.run_as_installed(scenario), ({'past': 2, 'to it': 0, 'third': 2}, [360]))
