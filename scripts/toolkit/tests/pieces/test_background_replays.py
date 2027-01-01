"""Background work on a simulated clock: three real nights replayed minute by minute, then one test for each scenario of
`openspec/changes/bound-background-work/specs/bounded-background-work/spec.md`, named after it. Each one says at which
minute each party hears about the work, and what an answer gets."""
import json
import os

from scripts.toolkit.tests.pieces.background_world import WORDS, WorldCase, simulate
from scripts.toolkit.tests.pieces.test_supervisor_waits import RUN_ID

MEANWHILE = 'la sesión adelanta otras tareas mientras espera su turno'
UNNEEDED = 'la pantalla que capturaba se retiró del menú'
OLD_RUN = '20261101-101500-aaaa'


def sentence(n):
    """A review with words never used before: its form is always right."""
    a, b = WORDS[n % len(WORDS)], WORDS[(n * 7 + 3) % len(WORDS)]
    return f'la batería de capturas sigue con {a} y {b}', f'leí su salida y la cola: {b} después de {a}'


def answer(w, task, *extra, verdict='correcto', session='cli-a', by=None):
    doing, did = sentence(len(w.done))
    return w.review(task, doing, did, verdict, session, 'yes', *extra, by=by)


def answering(w, *tasks, verdict='correcto', **kw):
    """The session records an answer about each of `tasks` that a notice names."""
    def child(text):
        for task in tasks:
            if f'orden {task} ' in text or f'ayudante {task} ' in text or f'orden {task}:' in text:
                answer(w, task, verdict=verdict, **kw)
    w.child = child
    return child


def parks(w, task, *others):
    """The session parks `task` the first time it is asked, and answers `correcto` for it and for `others` after that."""
    answering(w, task, *others)
    later = w.child

    def child(text):
        if f'orden {task} ' in text and not any(what == 'review' for _, what, *_ in w.done):
            answer(w, task, '--exit', 'park', verdict='atascada')
        else:
            later(text)
    w.child = child


def codes(w):
    return [code for *_, code, _ in w.done]


def refused(result):
    """Refused by the rules, not because the program does not know the option."""
    return result[0] == 2 and 'unrecognized' not in result[1] and 'invalid choice' not in result[1]


def killed(work):
    work.end(notify=True, code=143)


def writes(w, helper, minute, folder='docs'):
    """A helper writes something new."""
    w.call(helper, 'Write', {'file_path': f'/x/{folder}/{minute}.md', 'content': f'{WORDS[minute % len(WORDS)]} {minute}'})


class ReplayBase(WorldCase):
    def replay(self, scenario, *args):
        return simulate(self, scenario, *args)


# ---------------------------------------------------------------- the three nights

def night(w, supervisor=None, until=234):
    """A screenshot battery that advances for 15 minutes, waits 210 in the queue and goes on. The session has nothing
    else to do and answers every question."""
    battery = w.command('battery', 'bash capture_all.sh', 'screenshots').run()

    def script(minute):
        if minute < 15 or minute >= 225:
            if minute == 225:
                battery.run()
            battery.print(f'captura {minute + 1}/300')
        elif minute == 15:
            battery.rest()
            battery.queue()
    answering(w, 'battery')
    w.sup = supervisor and (lambda lines: supervisor(w, battery))
    w.say('cli-a', 'lanzada; espero')
    w.run(until, script)
    return {'session': w.told('session'), 'supervisor': w.told('supervisor', 'TASKOVERDUE local_a'), 'done': w.done,
            'log': w.log}


class December29Test(ReplayBase):
    def test_the_supervisor_hears_at_the_limit_and_every_fifteen_until_it_ends(self):
        out = self.replay(night)
        self.assertEqual(out['session'], list(range(15, 234, 15)))
        # approved at 15 with progress, and no account of it was accepted since 30
        self.assertEqual(out['supervisor'], list(range(40, 234, 15)))
        self.assertEqual([m for m, _, code, _ in out['done'] if not code], [15], 'approved past its limit')
        first = next(t for _, who, t in out['log'] if who == 'supervisor')
        self.assertIn('40 min', first)
        self.assertIn('cola', first)

    def test_a_false_exit_is_refused_and_silences_nothing(self):
        def claims(w, battery):
            w.done.append((w.minute, 'exit') + w.exit_queue(battery, 'other-work', MEANWHILE))
        out = self.replay(night, claims, 100)
        self.assertEqual({code for _, what, code, _ in out['done'] if what == 'exit'}, {2})
        self.assertEqual(out['supervisor'], [40, 55, 70, 85, 100])

    def test_the_turn_of_the_supervisor_is_held_twice_for_each_step(self):
        def scenario(w):
            night(w, None, 45)
            first = [w.stop() for _ in range(3)]
            w.run(60, None, range(46, 61))
            return first, w.stop()
        first, later = self.replay(scenario)
        self.assertEqual(['orden battery' in x for x in first], [True, True, False], first)
        self.assertIn('orden battery', later)

    def test_moved_to_the_cloud_it_is_over(self):
        def moves(w, battery):
            if not w.moved:
                killed(battery)
                w.cloud('sent')
                w.moved = w.case_exit('battery', '--exit', 'replaced', '--by', RUN_ID)

        def scenario(w):
            w.moved = None
            out = night(w, moves, 72)
            return w.moved, out['supervisor']
        moved, told = self.replay(scenario)
        self.assertEqual((moved and moved[0], told), (0, [40]), moved)


class December5Test(ReplayBase):
    """Loops that waited over 200 minutes for something that had ended, and waits on jobs still in the queue."""

    def night_of(self, command, prepare=lambda w: None):
        def scenario(w):
            prepare(w)
            w.command('loop', command, ['sleep', '60']).run()
            answering(w, 'loop')
            w.say('cli-a', 'espero')
            w.run(212)
            return w.told('session'), w.told('supervisor', 'TASKOVERDUE local_a'), [m for m, _, code, _ in w.done if not code]
        return self.replay(scenario)

    def test_a_loop_that_waits_for_a_word_that_never_comes(self):
        session, supervisor, approved = self.night_of('until grep -q passed /tmp/none.log; do sleep 60; done')
        self.assertEqual(session, [15] + list(range(20, 212, 15)))
        self.assertEqual((supervisor, approved), (list(range(30, 212, 15)), [15]))

    def test_a_wait_of_the_toolkit_on_a_queued_job(self):
        def queued(w):
            w.case.write(f'{w.case.jobs}/j1/job.json', json.dumps({'kind': 'test', 'requested_ts': w.now}))
            w.case.add_proc(990, 1, ['python3', 'heavy-job', '_detached', 'j1'], age=0)
            w.case.write(f'{w.case.jobs}/j1/runner.json', json.dumps({'pid': 990, 'admitted': None}))
        session, supervisor, approved = self.night_of('heavy-job wait j1 --timeout 28800', queued)
        self.assertEqual((session[:3], supervisor[:3], approved), ([15, 20, 35], [30, 45, 60], [15]))


class December22Test(ReplayBase):
    def test_a_helper_with_55_minutes_of_short_waits(self):
        def scenario(w):
            helper, waiting = w.helper('shots', 'comparar las capturas'), []

            def script(minute):
                if minute % 4 == 0:
                    if waiting:
                        w.answer(helper, waiting.pop())
                    waiting.append(w.call(helper, 'Bash', {'command': 'sleep 230; cat result.txt'}, None))
                    w.remove(4000)
                    w.case.add_wait(4000, w.cli['cli-a'], 'sleep 230; cat result.txt', age=0, cwd=w.case.repo_dir)
            answering(w, 'shots')
            w.say('cli-a', 'el ayudante sigue')
            w.run(55, script)
            return w.told('session'), w.told('supervisor', 'TASKOVERDUE local_a'), [m for m, _, code, _ in w.done if not code]
        self.assertEqual(self.replay(scenario), ([15, 30, 45], [25, 40, 55], []))


# ---------------------------------------------------------------- R0 to R2d: what counts, its clock and its limit

class WhatCountsTest(ReplayBase):
    def test_r0_1_a_detached_job_nobody_waits_for(self):
        def scenario(w):
            w.detached('d1', ['node', 'capture.js'], queued=True)
            w.run(31)
            return w.told('session', 'orden d1')[:1], w.told('supervisor', 'orden d1')[:1]
        self.assertEqual(self.replay(scenario), ([15], [25]))

    def test_r0_2_a_helper_silent_for_four_hours(self):
        def scenario(w):
            w.call(w.helper('shots', 'comparar las capturas'), 'Read', {'file_path': '/x/a.png'})
            w.run(241, minutes=[0, 241])
            return w.listing()
        listed = self.replay(scenario)
        self.assertIn('shots', listed)
        self.assertIn('LÍMITE', listed)

    def test_r0_3_a_watcher_with_company(self):
        def scenario(w):
            w.command('both', '~/.claude/scripts/supervisor-lock wait --owner local_a && node collect.js').run()
            return w.run(16).told('session', 'orden both')
        self.assertEqual(self.replay(scenario), [15])


class ClockTest(ReplayBase):
    def test_r1_1_requeued_under_another_label(self):
        def scenario(w):
            heavy = '~/.claude/scripts/heavy-job run --kind e2e --label'
            work = [w.command('one', f'{heavy} shots-a -- bash a.sh', 'test').queue(2)]

            def script(minute):
                if minute == 14:
                    killed(work.pop())
                    w.command('two', f'{heavy} shots-b --weight 1 -- bash a.sh --retries 2', 'test').queue(5)
            w.run(15, script)
            return w.told('session'), w.text('session', 15)
        told, text = self.replay(scenario)
        self.assertEqual(told, [15])
        self.assertIn('orden two', text)
        self.assertIn('15 min', text)

    def test_r1_2_another_session_goes_on_with_it(self):
        def scenario(w):
            w.join('local_b', 'cli-b')
            work = w.command('one', 'node shots.js').run()
            w.child = lambda _: w.minute == 15 and answer(w, 'one')

            def script(minute):
                if minute == 20:
                    killed(work)
                    w.command('again', 'node shots.js', session='cli-b').run()
            w.run(30, script)
            return w.told('supervisor'), w.text('supervisor', 30)
        told, text = self.replay(scenario)
        self.assertEqual(told, [30])
        for word in ('TASKOVERDUE local_b', '30 min', '2 intentos'):
            self.assertIn(word, text)

    def test_r1_3_a_test_of_every_edit(self):
        def scenario(w):
            runs = []

            def script(minute):
                if minute % 6 == 0:
                    w.call('cli-a', 'Edit', {'file_path': '/x/a.py', 'new_string': str(minute)})
                    runs.append(w.command(f'run{minute}', 'bash run_suite.sh', 'test').run())
                elif minute % 6 == 2:
                    runs.pop().end(notify=True, code=1)
            return w.run(60, script).log
        self.assertEqual(self.replay(scenario), [])

    def test_r1_4_it_hangs_again_and_again(self):
        def scenario(w):
            runs = []

            def script(minute):
                if minute % 5 == 0:
                    if runs:
                        killed(runs.pop())
                    runs.append(w.command(f'run{minute}', 'timeout 900 node shots.js').run())
            answering(w, *(f'run{m}' for m in range(0, 55, 5)))
            w.run(52, script)
            return w.told('supervisor'), w.text('supervisor', 40), [code for m, _, code, _ in w.done if m >= 15]
        told, text, approvals = self.replay(scenario)
        self.assertEqual(told, [25, 40])
        self.assertIn('intentos', text)
        self.assertEqual(text.count('orden run'), 1, 'one case')
        self.assertEqual(set(approvals), {2}, 'the session may not approve it')

    def test_r1_5_two_worktrees(self):
        def scenario(w):
            work = w.command('one', 'node shots.js').run()
            tree = w.worktree('other')

            def script(minute):
                if minute == 20:
                    killed(work)
                if minute == 21:
                    w.command('two', 'node shots.js', cwd=tree).run()
            w.run(52, script)
            return w.told('supervisor', 'orden one'), w.told('supervisor', 'orden two'), w.told('session', 'orden two')[:1]
        self.assertEqual(self.replay(scenario), ([25, 40], [46], [36]))

    def test_r1_6_killed_inside_a_pipe(self):
        def scenario(w):
            work = w.command('piped', 'node shots.js | tail -5', ['node', 'shots.js']).run()
            w.run(31, lambda m: m == 20 and work.end(notify=True, code=0))
            return w.told('supervisor', 'orden piped'), w.listing()
        told, listed = self.replay(scenario)
        self.assertEqual(told, [25])
        self.assertIn('piped', listed)

    def test_r1_18_past_its_review_it_ends_with_0_and_says_so(self):
        def scenario(w):
            work = w.command('slept', 'sleep 1800; echo finished fine', ['sleep', '1800']).run()

            def script(minute):
                if minute == 30:
                    work.print('finished fine')
                    work.end(notify=True, code=0)
            w.run(46, script)
            return w.told('supervisor', 'orden slept'), 'slept' in w.listing()
        self.assertEqual(self.replay(scenario), ([25], False))

    def test_r1_19_killed_inside_a_pipe_that_prints_part(self):
        def scenario(w):
            work = w.command('partial', 'echo saving the shots; node shots.js | tail -5', ['node', 'shots.js']).run()

            def script(minute):
                if minute == 30:
                    work.print('saving the shots')
                    work.end(notify=True, code=0)
            w.run(31, script)
            return w.told('supervisor', 'orden partial'), 'partial' in w.listing()
        self.assertEqual(self.replay(scenario), ([25], True))

    def test_r1_7_waits_in_pieces(self):
        def scenario(w):
            helper, waiting = w.helper('shots', 'comparar las capturas'), []

            def script(minute):
                if minute % 5 == 0:
                    if waiting:
                        w.answer(helper, waiting.pop())
                    waiting.append(w.call(helper, 'Bash', {'command': 'sleep 300; cat result.txt'}, None))
            w.run(31, script)
            return w.told('session')[:1], w.told('supervisor', 'TASKOVERDUE')[:1]
        self.assertEqual(self.replay(scenario), ([15], [25]))


class LimitTest(ReplayBase):
    def helper_that_advances(self, w, until, sup=None):
        helper = w.helper('docs', 'escribir la guía')
        answering(w, 'docs')
        w.sup = sup
        w.run(until, lambda m: writes(w, helper, m))

    def test_r2_6_a_healthy_helper(self):
        def scenario(w):
            self.helper_that_advances(w, 130)
            return w.told('session'), w.told('supervisor')
        self.assertEqual(self.replay(scenario), (list(range(15, 121, 15)), [60, 90, 120, 130]))

    def test_r2_7_a_test_then_work(self):
        def scenario(w):
            helper, test = w.helper('fix', 'arreglar la captura'), []

            def script(minute):
                if minute < 10:
                    writes(w, helper, minute)
                elif minute == 10:
                    test.append(w.command('suite', 'python3 -m pytest tests', 'test', visible=False, thread=helper).run())
                elif minute < 35:
                    test[0].burn(30)
                elif minute == 35:
                    test[0].end()
                    writes(w, helper, minute)
            answering(w, 'fix')
            w.run(36, script)
            return w.told('session'), w.told('supervisor'), w.listing()
        session, supervisor, listed = self.replay(scenario)
        self.assertEqual((session, supervisor), ([], []))
        self.assertNotIn('LÍMITE', listed)

    def test_r2_1_a_long_good_test_beside_a_hung_one(self):
        def scenario(w):
            runs = {}

            def script(minute):
                for name, command, start, every, lasts in (('long', 'bash run_long.sh', 0, 40, 40),
                                                           ('short', 'bash run_short.sh', 0, 6, 5)):
                    for n in range(3):
                        key = f'{name}{n}'
                        if minute == start + n * every:
                            runs[key] = w.command(key, command, 'test').run()
                        elif minute == start + n * every + lasts:
                            runs.pop(key).end(notify=True)
                if minute == 121:
                    runs['long'] = w.command('long-now', 'bash run_long.sh', 'test').run()
                if minute == 151:
                    runs['short'] = w.command('short-now', 'bash run_short.sh', 'test').run()
                for key, work in runs.items():
                    if key != 'short':
                        work.advance()
            w.run(176, script)
            return (w.told('session', 'orden long-now'), w.told('supervisor', 'orden long-now'),
                    w.told('session', 'orden short-now'), w.told('supervisor', 'orden short-now'))
        self.assertEqual(self.replay(scenario), ([], [], [166], [176]))

    def test_r2_2_a_test_nobody_knows(self):
        def scenario(w):
            work = w.command('suite', 'bash run_suite.sh', 'test').run()
            w.run(41, lambda m: work.advance())
            return w.told('session'), w.told('supervisor')
        self.assertEqual(self.replay(scenario), ([30], [40]))

    def test_r2_8_a_long_queue_first(self):
        def scenario(w):
            work = w.command('suite', 'bash run_suite.sh', 'test').queue(2)

            def script(minute):
                if minute % 5 == 0:
                    writes(w, 'cli-a', minute)
                if minute == 100:
                    work.run()
                if minute > 100:
                    work.advance()
            parks(w, 'suite')
            w.run(120, script)
            return w.told('session'), w.told('supervisor'), codes(w)
        # parked, it is still asked every 15 minutes (R8); nothing once it executes, which is from 100
        self.assertEqual(self.replay(scenario), (list(range(15, 100, 15)), [], [0] * 6))

    def test_r2_9_hung_again(self):
        def scenario(w):
            runs = [w.command('suite', 'bash run_suite.sh', 'test').run()]

            def script(minute):
                if minute == 29:
                    killed(runs.pop())
                    w.command('again', 'bash run_suite.sh', 'test').run()
            w.run(41, script)
            return w.told('session')[:1], w.told('supervisor')
        self.assertEqual(self.replay(scenario), ([30], [40]))

    def test_r2_3_called_a_test(self):
        def scenario(w):
            w.detached('d1', ['sleep', '600'], kind='test')
            work = w.command('npm', 'npm test', ['npm', 'test']).run()
            w.case.add_proc(w.pid(), work.leaf, ['sleep', '600'], age=0)
            w.run(16)
            return w.told('session', 'orden d1'), w.told('session', 'orden npm')
        self.assertEqual(self.replay(scenario), ([15], [15]))

    def test_r2_4_queued_first(self):
        def scenario(w):
            work = w.command('suite', 'bash run_suite.sh', 'test').queue(2)

            def script(minute):
                if minute == 14:
                    work.run()
                if minute > 14:
                    work.advance()
            w.run(39, script)
            return w.log, w.listing()
        log, listed = self.replay(scenario)
        self.assertEqual(log, [])
        self.assertIn('39 min', listed)

    def test_r2_10_queued_in_the_cloud(self):
        def scenario(w):
            w.cloud('queued')
            w.child = lambda _: answer(w, RUN_ID)
            w.run(31)
            return w.told('supervisor', RUN_ID)
        self.assertEqual(self.replay(scenario), [30])

    def test_r2_5_a_server_and_a_held_slot(self):
        def scenario(w):
            hold = '~/.claude/scripts/heavy-job hold --kind emulator --label'
            w.command('web-long', 'npm run dev', ['node', 'vite']).run().listens(5173)
            w.command('web-plain', 'php -S localhost:8000 -t public', ['php', '-S', 'localhost:8000']).run().listens(8000)
            for name, command in (('avd-long', f'{hold} avd -- emulator-stub phone'),
                                  ('avd-plain', f'{hold} tablet -- emulator-stub tablet')):
                w.command(name, command, ['emulator-stub']).queue().run().held()
                w.queue.pop(name, None)

            def child(text):
                for name in ('web-long', 'web-plain', 'avd-long', 'avd-plain'):
                    if f'orden {name} ' in text:
                        long = ('--expect-min', '90') if name.endswith('long') and w.minute == 15 else ()
                        answer(w, name, *long)
            w.child = child
            w.run(100)
            return {name: (w.told('session', f'orden {name} '), w.told('supervisor', f'orden {name} ')[:1])
                    for name in ('web-long', 'web-plain', 'avd-long', 'avd-plain')}
        told = self.replay(scenario)
        for name, first in (('web-plain', 40), ('avd-plain', 40), ('web-long', 100), ('avd-long', 100)):
            self.assertEqual(told[name], ([15, 30, 45, 60, 75, 90], [first]), name)

    def test_r2_11_a_service_in_name_only(self):
        def scenario(w):
            w.command('server', 'npm run dev', ['node', 'vite']).run()
            w.run(15)
            return answer(w, 'server', '--expect-min', '90')
        result = self.replay(scenario)
        self.assertTrue(refused(result), result)


# ---------------------------------------------------------------- R3 to R4b: the session and what is progress

class SessionTest(ReplayBase):
    def hanging(self, w, until, child=None):
        w.command('piece', 'python3 crawl.py').run()
        if child:
            child(w)
        w.say('cli-a', 'lanzada; espero')
        return w.run(until)

    def test_r3_2_approved_with_nothing_to_show(self):
        def scenario(w):
            self.hanging(w, 29, lambda w: answering(w, 'piece'))
            return w.told('session'), w.told('supervisor')
        self.assertEqual(self.replay(scenario), ([15, 20], []))

    def test_r3_1_a_command_that_hangs(self):
        def scenario(w):
            self.hanging(w, 29)
            return w.told('session'), w.told('supervisor'), w.text('session', 15)
        session, supervisor, text = self.replay(scenario)
        self.assertEqual((session, supervisor), ([15], [25]))
        self.assertIn('15 min', text)

    def test_r3_3_nothing_alive_and_a_case_open(self):
        def scenario(w):
            work = w.command('piece', 'python3 crawl.py').run()
            w.run(21, lambda m: m == 20 and killed(work))
            return w.gate(), w.hook_of_session()
        gate, hook = self.replay(scenario)
        self.assertIn('orden piece', gate)
        self.assertIn('orden piece', hook)

    def test_r3_4_a_hung_command_below_a_helper_that_writes(self):
        def scenario(w):
            helper = w.helper('docs', 'escribir la guía')

            def script(minute):
                if minute == 20:
                    w.command('render', 'node render.js', ['node', 'render.js'], visible=False, thread=helper).run()
                writes(w, helper, minute)
            answering(w, 'docs')
            w.run(36, script)
            return w.told('session', '«node render.js»: ')
        self.assertEqual(self.replay(scenario)[:1], [35])

    def test_r3_5_before_stopping(self):
        def scenario(w):
            self.hanging(w, 31)
            return w.text('session', 30)
        text = self.replay(scenario)
        for word in ('límite de uso', 'diálogo', 'herramienta larga', 'merge', 'guarda'):
            self.assertIn(word, text)


class ProgressTest(ReplayBase):
    def approvals(self, until, script_of, command='python3 crawl.py', worker='plain'):
        """What each answer `correcto` of the session got, and when its supervisor heard."""
        def scenario(w):
            work = w.command('piece', command, worker).run()
            script = script_of(w, work)
            answering(w, 'piece')
            w.run(until, script)
            return [(m, code) for m, _, code, _ in w.done], w.told('supervisor')
        return self.replay(scenario)

    def test_r4_2_a_counter(self):
        def script(w, work):
            return lambda m: work.print(f'step {12 if m < 20 else 40}/90') if m else None
        done, _ = self.approvals(46, script)
        self.assertEqual(done, [(15, 0), (30, 0), (45, 2)])

    def test_r4_4_a_test_that_writes_to_a_log(self):
        def asked(w, grows):
            log = os.path.join(w.case.tmp, 'run.log')
            work = w.command('suite', 'bash run_suite.sh', 'test').run().writes(log)

            def script(minute):
                work.burn(20)
                if grows:
                    work.append(log, f'PASS {WORDS[minute % len(WORDS)]}_{minute}')
            w.run(31, script)
            return answer(w, 'suite', '--expect-min', '60')[0]
        self.assertEqual((self.replay(asked, True), self.replay(asked, False)), (0, 2))

    def test_r4_17_what_a_file_had_before(self):
        """A file that the work opens and never writes: what it says is of weeks ago."""
        def asked(w, age):
            log = os.path.join(w.case.tmp, 'old.log')
            w.command('suite', 'bash run_suite.sh').run().writes(log).append(log, 'step 12/90')
            os.utime(log, (w.now - age, w.now - age))
            w.run(15)
            return 'último avance medido' in ' '.join(text for _, _, text in w.log)
        self.assertEqual((self.replay(asked, 30 * 86400), self.replay(asked, 0)), (False, True))

    def moved(self, writes, until=70, before=''):
        """The minutes at which something advanced in a command that holds a log open: `writes(minute)` is what is added to it,
        or ('w', text) what it is written again with."""
        def scenario(w):
            from supervisor import util
            log, out = os.path.join(w.case.tmp, 'crawl.log'), []
            w.case.write(log, before)
            os.utime(log, (w.now - 86400, w.now - 86400))
            work = w.command('crawl', 'python3 crawl.py >> crawl.log').run()
            work.open(log, '0102001')

            def script(minute):
                data = util.read_json(os.path.join(w.case.env['SUPERVISOR_LOCK_HOME'], 'reviews', 'cli-a.bounded.json'), {})
                seen = next(iter((data.get('tasks') or {}).values()), {}).get('seen') or {}
                at = seen.get('advanced') and round((seen['advanced'] - w.start) / 60)
                if at is not None and at not in out:
                    out.append(at)
                text = writes(minute)
                if isinstance(text, tuple):
                    w.case.write(log, text[1])
                    os.utime(log, (w.now, w.now))
                elif text:
                    work.append(log, text)
            w.run(until, script)
            return out
        return self.replay(scenario)

    def test_r4_18_a_counter_that_begins_again(self):
        """Each pass counts from its first number, however many there are: a batch and a loop say the same here. What never ends is
        for the total of its time (R16f)."""
        two = self.moved(lambda m: f'processed {m % 30 + 1}/1000', 59)
        self.assertEqual(two, list(range(59)))
        phase = self.moved(lambda m: f'copied {m + 1}/40' if m < 20 else f'checked {m - 19}/90', 40)
        self.assertEqual(phase, list(range(40)))
        for before in ('', 'processed 900/1000\n'):
            self.assertEqual(self.moved(lambda m: f'processed {m % 5 + 1}/1000', 70, before), list(range(70)))

    def test_r4_18_written_by_something_else_once(self):
        """It may count once, and it does not hide what the work does later."""
        def work(minute):
            return f'processed {minute + 1}/1000' + ('\nprocessed 950/1000' if minute == 20 else '')
        self.assertEqual(self.moved(work, 60), list(range(60)))
        self.assertEqual(self.moved(lambda m: 'processed 950/1000' if m == 20 else '', 60, 'processed 900/1000\n'), [20])
        self.assertEqual(self.moved(lambda m: 'a note' if m == 20 else '', 60, 'processed 900/1000\n'), [])

    def test_r4_18_written_again_with_the_same(self):
        for text in ('processed 45/90\n', 'processed 44/90\nprocessed 45/90\n'):
            self.assertEqual(self.moved(lambda m: ('w', text + '.' * (m % 2)), 60), [0])
            self.assertEqual(self.moved(lambda m: ('w', text + '.' * (m % 2 + 1)) if m else '', 60, text), [])

    def test_r4_5_a_helper_that_only_reads(self):
        def scenario(w):
            helper = w.helper('review', 'revisar las pantallas')
            answering(w, 'review')
            w.run(40, lambda m: m % 2 == 0 and w.call(helper, 'Read', {'file_path': f'/x/screens/{m}.md'},
                                                      f'pantalla {WORDS[m]}, con {WORDS[m * 3]}'))
            return [(m, code) for m, _, code, _ in w.done], w.told('supervisor')
        self.assertEqual(self.replay(scenario), ([(15, 0), (30, 0)], []))

    def test_r4_1_a_loop_that_writes(self):
        for line in (lambda m: f'12:{m + 10} still here', lambda m: f'retrying, attempt {m}: {WORDS[m]}'):
            done, told = self.approvals(31, lambda w, work: lambda m: work.print(line(m)))
            self.assertEqual([code for _, code in done], [0, 2], line(1))

    def test_r4_3_a_helper_that_repeats_a_failure(self):
        def scenario(w):
            helper = w.helper('fix', 'arreglar la captura')

            def script(minute):
                if minute % 3 == 0:
                    writes(w, helper, minute)
                    w.call(helper, 'Bash', {'command': 'node shots.js'}, 'Exit code 1\nTimeout: no window', error=True)
            w.run(31, script)
            return w.listing(), [w.case_time(3), w.case_time(6)]
        listed, early = self.replay(scenario)
        self.assertTrue(any(f'último avance medido a las {at}' in listed for at in early), listed)

    def test_r4_6_edit_and_test(self):
        def scenario(w):
            helper = w.helper('fix', 'arreglar la captura')

            def script(minute):
                if minute % 5 == 0 and minute < 30:
                    writes(w, helper, minute)
                    result = 'ok' if minute == 25 else f'Exit code 1\n{WORDS[minute]} failed'
                    w.call(helper, 'Bash', {'command': 'node --test'}, result, error=minute != 25)
            answering(w, 'fix')
            w.run(31, script)
            return codes(w), ' '.join(t for _, who, t in w.log)
        approved, text = self.replay(scenario)
        self.assertEqual(approved, [0, 0])
        self.assertNotIn('bucle', text.replace('bucle|', ''))


# ---------------------------------------------------------------- R5 to R6b: the answers

class AnswerTest(ReplayBase):
    def test_r5_1_seventeen_approvals(self):
        def scenario(w):
            w.command('piece', 'python3 crawl.py').run()
            answering(w, 'piece')
            w.run(46)
            return codes(w), w.told('supervisor')
        self.assertEqual(self.replay(scenario), ([0, 2, 2], [30, 45]))

    def test_r5_2_says_it_goes_well(self):
        def scenario(w):
            helper = w.helper('fix', 'arreglar la captura')
            answering(w, 'fix')
            w.run(16, lambda m: w.call(helper, 'Bash', {'command': 'node shots.js'}, 'sin cambios'))
            return w.done
        done = self.replay(scenario)
        self.assertEqual(done[0][2], 2, done)
        self.assertIn('misma orden', done[0][3])

    def test_r5_3_stuck_and_nothing_done(self):
        def scenario(w):
            w.command('piece', 'python3 crawl.py').run()
            answering(w, 'piece', verdict='bucle')
            w.run(46)
            return codes(w), w.told('session'), w.told('supervisor')
        self.assertEqual(self.replay(scenario), ([0, 0, 0], [15, 30, 45], [30, 45]))

    def test_r5_4_a_loop_with_new_words(self):
        def scenario(w):
            work = w.command('piece', 'python3 crawl.py').run()
            answering(w, 'piece')
            w.run(46, lambda m: work.print(f'{WORDS[m]} {WORDS[(m * 3) % len(WORDS)]}'))
            return [(m, code) for m, _, code, _ in w.done][:2], w.told('supervisor')[:1]
        self.assertEqual(self.replay(scenario), ([(15, 0), (20, 2)], [30]))

    def build(self, w, until, stops=999, text=None):
        work = w.command('build', 'bash make_app.sh', 'build').run()

        def script(minute):
            work.burn(30)
            if minute < stops:
                work.print(text(minute) if text else f'compiling step {minute}/400')
        w.run(until, script)
        return work

    def test_r6_1_a_build_that_advances(self):
        def scenario(w, stops, until):
            w.child = lambda _: answer(w, 'build', '--expect-min', str(70 if w.minute < 70 else 80))
            self.build(w, until, stops)
            return w.told('session'), w.told('supervisor'), codes(w)
        self.assertEqual(self.replay(scenario, 999, 79), ([30, 70], [], [0, 0]))
        # it stops at 45: at 70 its last progress is too old for a second extension
        self.assertEqual(self.replay(scenario, 45, 80), ([30, 70], [80], [0, 2]))

    def test_r6_2_a_test_that_hung(self):
        def scenario(w):
            work = w.command('suite', 'bash run_suite.sh', 'test').run()
            work.print('PASS one_thing')
            w.run(30, lambda m: (work.burn(30), work.print('PASS one_thing')))
            return (answer(w, 'suite', '--expect-min', '60'), answer(w, 'suite', '--expect-min', '60', by='cli-sup'))
        for result in self.replay(scenario):
            self.assertTrue(refused(result), result)

    def test_r6_4_it_hangs_after_the_extension(self):
        def scenario(w):
            w.child = lambda _: w.minute == 30 and answer(w, 'build', '--expect-min', '120')
            self.build(w, 75, 36)
            return codes(w), w.told('session'), w.told('supervisor')[:1]
        self.assertEqual(self.replay(scenario), ([0], [30, 65], [75]))

    def silent_test(self, w, until):
        work = w.command('suite', 'bash run_suite.sh', 'test').run()
        w.run(until, lambda m: work.burn(30))
        return work

    def test_r6_3_output_nobody_can_read(self):
        def scenario(w):
            self.silent_test(w, 30)
            return (answer(w, 'suite', '--expect-min', '60'), answer(w, 'suite', '--expect-min', '60', by='cli-sup'))
        own, other = self.replay(scenario)
        self.assertTrue(refused(own), own)
        self.assertEqual(other[0], 0, other)

    def test_r6_5_a_helper_of_150_minutes(self):
        def scenario(w):
            given = []

            def gives(lines):
                if w.minute == 130:
                    given.append(answer(w, 'docs', '--expect-min', '150', by='cli-sup')[0])
                    given.append(w.case_exit('docs', '--decide', 'justified', '--until', w.case_time(150), '--reason',
                                             'avanza y le falta la última página', by='cli-sup')[0])
            LimitTest.helper_that_advances(self, w, 160, gives)
            return given, w.told('session'), w.told('supervisor')
        self.assertEqual(self.replay(scenario), ([2, 0], [*range(15, 151, 15)], [60, 90, 120, 130, 150]))

    def test_r6_6_nobody_above(self):
        def scenario(w):
            w.unsupervised()
            work = self.silent_test(w, 30)
            first = answer(w, 'suite', '--expect-min', '60')
            w.run(60, lambda m: work.burn(30), range(31, 61))
            return first, answer(w, 'suite', '--expect-min', '90')
        first, second = self.replay(scenario)
        self.assertEqual(first[0], 0, first)
        self.assertTrue(refused(second), second)


# ---------------------------------------------------------------- R7 to R7e: how a case ends

class CaseTest(ReplayBase):
    def test_r7_5_corrected(self):
        def scenario(w):
            helper = w.helper('fix', 'arreglar la captura')

            def script(minute):
                if minute < 16:
                    w.call(helper, 'Bash', {'command': 'node shots.js'}, 'sin cambios')
                else:
                    writes(w, helper, minute)
                if minute == 20:
                    answer(w, 'fix')
            w.child = lambda _: w.minute == 15 and answer(w, 'fix', verdict='bucle')
            w.run(34, script)
            return codes(w), w.told('supervisor'), w.told('session')
        self.assertEqual(self.replay(scenario), ([0, 0], [], [15]))

    def cut(self, w, until=62, at=31, then=None):
        """A command without progress whose session kills it at minute `at` with its review owed."""
        work = w.command('a', 'node capture.js').run()

        def script(minute):
            if minute == at:
                killed(work)
            if then:
                then(minute)
        w.run(until, script)

    def test_r7_10_a_dead_task_is_told_with_what_closes_it(self):
        def scenario(w):
            work = w.command('gone', 'node shots.js').run()
            w.run(31, lambda m: m == 20 and killed(work))
            return ' '.join(t for _, who, t in w.log if who == 'supervisor' and 'sin cerrar' in t)
        text = self.replay(scenario)
        self.assertIn('--exit not-needed --reason', text)
        self.assertIn('--exit replaced --by', text)
        self.assertNotIn('--decide relieved', text)
        self.assertNotIn('Haz que cambie', text)

    def test_r7_11_the_end_of_turn_does_not_ask_to_decide_a_dead_one(self):
        def scenario(w):
            work = w.command('gone', 'node shots.js').run()
            w.run(200, lambda m: m == 160 and killed(work))
            return ' '.join(t for m, who, t in w.log if who == 'supervisor' and m < 160), w.stop()
        before, held = self.replay(scenario)
        self.assertIn('--decide stopped', before, 'while it lives it is the way')
        self.assertIn('--exit not-needed', held)
        self.assertNotIn('--decide relieved', held)
        self.assertNotIn('--decide stopped', held)

    def test_r7_1_killed_and_not_redone(self):
        def scenario(w):
            self.cut(w)
            return w.told('supervisor', 'orden a')
        self.assertEqual(self.replay(scenario), [25, 40, 55])

    def test_r7_4_killed_before_anybody_asked(self):
        def scenario(w):
            runs = [w.command('a', 'node capture.js').run()]

            def script(minute):
                if minute == 10:
                    killed(runs[0])
                if minute == 20:
                    w.command('b', 'node capture.js').run()
            w.run(26, script)
            return w.told('session'), w.told('supervisor'), w.text('session', 25)
        session, supervisor, text = self.replay(scenario)
        self.assertEqual((session, supervisor), ([25], []))
        self.assertIn('15 min', text)

    def test_r7_7_the_application_restarts(self):
        def scenario(w, again):
            work = w.command('suite', 'bash run_suite.sh', 'test').run()
            w.command('wait', 'until test -f done; do sleep 60; done', ['sleep', '60']).run()
            held = []

            def script(minute):
                if minute < 10:
                    work.advance()
                if minute == 10:
                    w.die()
                if minute == 12 and again:
                    w.revive()
                    held.append(w.gate())
            w.run(30, script)
            return held, w.told('supervisor'), w.text('supervisor', 25)
        held, _, _ = self.replay(scenario, True)
        for word in ('orden suite', 'orden wait'):
            self.assertIn(word, held[0])
        _, told, text = self.replay(scenario, False)
        self.assertEqual(told, [25])
        for word in ('orden suite', 'orden wait'):
            self.assertIn(word, text)

    def test_r7_2_replaced_by_nothing(self):
        def scenario(w):
            works = [w.command(n, f'node {n}{n}.js').run() for n in ('a', 'b')]
            w.cloud('done', run=OLD_RUN, created=w.start - 7 * 86400)

            def script(minute):
                if minute == 31:
                    killed(works[0])
                    killed(works[1])
                if minute == 32:
                    w.command('c', 'node cc.js').run()
                if minute == 33:
                    w.case_exit('a', '--exit', 'replaced', '--by', 'nothing-of-the-kind')
                    w.case_exit('a', '--exit', 'replaced', '--by', OLD_RUN)
                    w.case_exit('a', '--exit', 'replaced', '--by', 'c')
                    w.case_exit('b', '--exit', 'replaced', '--by', 'c')
            w.run(33, script)
            return w.done
        missing, old, good, taken = [(code, out) for *_, code, out in self.replay(scenario)]
        for result in (missing, old, taken):
            self.assertTrue(refused(result), result)
        self.assertEqual(good[0], 0, good)

    def test_r7_3_a_replacement_that_hangs_too(self):
        def scenario(w):
            def then(minute):
                if minute == 32:
                    w.command('b', 'node other.js').run()
                if minute == 33:
                    w.case_exit('a', '--exit', 'replaced', '--by', 'b')
            self.cut(w, then=then)
            return codes(w), w.told('supervisor', 'orden b'), w.text('supervisor', 40)
        done, told, text = self.replay(scenario)
        self.assertEqual((done, told), ([0], [40, 55]))
        self.assertIn('39 min', text)

    def test_r7_9_said_by_the_one_that_stopped_it(self):
        def scenario(w):
            def then(minute):
                if minute == 33:
                    w.case_exit('a', '--exit', 'not-needed', '--reason', UNNEEDED)
                if minute == 46:
                    w.case_exit('a', '--exit', 'not-needed', '--reason', UNNEEDED, by='cli-sup')
            self.cut(w, then=then)
            return codes(w), w.told('session'), w.told('supervisor'), w.text('supervisor', 40)
        done, session, supervisor, text = self.replay(scenario)
        self.assertEqual(done, [0, 0], done)
        self.assertEqual(([m for m in session if m > 33], supervisor), ([], [25, 40]))
        self.assertIn(UNNEEDED, text)


# ---------------------------------------------------------------- R8: other work

class OtherWorkTest(ReplayBase):
    def parked(self, w, until, stops=999, extra=None):
        """A queued job that its session parks at 15; the main thread writes until `stops`."""
        job = w.command('piece', 'bash a.sh', 'test').queue(2)

        def script(minute):
            if minute < stops:
                writes(w, 'cli-a', minute)
            if extra:
                extra(minute, job)

        parks(w, 'piece')
        w.run(until, script)
        return job

    def test_r8_1_nobody_works(self):
        def scenario(w):
            job = w.command('piece', 'bash a.sh', 'test').queue(2)
            answering(w, 'piece')
            out = []

            def script(minute):
                if minute == 20:
                    from supervisor import fairness
                    out.append(w.exit_queue(job, 'other-work', MEANWHILE))
                    out.append(fairness.valid_record(w.case.key, 'exits', str(job.inner), w.now))
            w.run(31, script)
            return out, w.told('session'), w.told('supervisor')
        (result, record), session, supervisor = self.replay(scenario)
        self.assertTrue(refused(result), result)
        self.assertEqual((record, session, supervisor), (None, [15, 20], [30]))

    def test_r8_2_the_work_stops(self):
        def scenario(w):
            self.parked(w, 66, 41)
            return codes(w)[0], w.told('supervisor'), answer(w, 'piece', '--exit', 'park', verdict='atascada')
        first, told, again = self.replay(scenario)
        self.assertEqual(first, 0)
        self.assertEqual(told, [65])
        self.assertTrue(refused(again), again)

    def test_r8_3_real_work_goes_on(self):
        def scenario(w):
            helper = w.helper('docs', 'escribir la guía')
            job = w.command('piece', 'bash a.sh', 'test').queue(2)

            parks(w, 'piece', 'docs')
            w.run(146, lambda m: m % 2 == 0 and writes(w, helper, m))
            return w.told('session', 'orden piece '), w.told('supervisor', 'orden piece ')
        self.assertEqual(self.replay(scenario), (list(range(15, 136, 15)), [145]))

    def test_r8_4_a_hung_command(self):
        def scenario(w):
            w.command('piece', 'python3 crawl.py').run()
            w.run(15, lambda m: writes(w, 'cli-a', m))
            return answer(w, 'piece', '--exit', 'park', verdict='atascada')
        result = self.replay(scenario)
        self.assertTrue(refused(result), result)


# ---------------------------------------------------------------- R9 to R9c: the supervisor

class SupervisorLineTest(ReplayBase):
    def test_r9_1_the_night_of_the_queue(self):
        def scenario(w):
            w.command('battery', 'bash capture_all.sh', 'screenshots').queue()
            answering(w, 'battery')
            w.run(225)
            return w.told('session'), w.told('supervisor'), [m for m, _, code, _ in w.done if not code]
        session, supervisor, approved = self.replay(scenario)
        self.assertEqual(session, [15] + list(range(20, 226, 15)))
        self.assertEqual((supervisor, approved), (list(range(30, 226, 15)), [15]))

    def lines(self, w, until, names, late=0):
        """Silent commands; the last one is launched `late` minutes after the others."""
        def script(minute):
            for name in names:
                if minute == (late if name == names[-1] else 0):
                    w.command(name, f'node {name}{name}.js').run()
        w.run(until, script)
        return [(m, t) for m, who, t in w.log if who == 'supervisor']

    def test_r9_2_one_step_one_line(self):
        told = self.replay(self.lines, 39, ('a', 'b', 'c'))
        self.assertEqual([m for m, _ in told], [25])
        for name in ('a', 'b', 'c'):
            self.assertIn(f'orden {name} ', told[0][1])

    def test_r9_5_a_second_one(self):
        told = self.replay(self.lines, 32, ('a', 'b'), 1)
        self.assertEqual([m for m, _ in told], [25, 26])
        self.assertIn('orden b ', told[1][1])

    def test_r9_4_behind_another_project(self):
        def scenario(w):
            w.command('suite', 'bash run_suite.sh', 'test').queue(2)
            answering(w, 'suite')
            w.run(30)
            return w.text('supervisor', 30), w.case_time(0)
        text, since = self.replay(scenario)
        for word in ('TASKOVERDUE', 'cola', 'other', since):
            self.assertIn(word, text)

    def test_r9_3_the_turn_of_the_supervisor(self):
        def scenario(w):
            w.command('piece', 'python3 crawl.py').run()
            w.run(30)
            first = [w.stop() for _ in range(3)]
            w.run(45, None, range(31, 46))
            return first, w.stop()
        first, later = self.replay(scenario)
        self.assertEqual(['orden piece' in x for x in first], [True, True, False], first)
        self.assertIn('orden piece', later)

    def test_r9_6_just_closed(self):
        def scenario(w, ends):
            work = w.command('piece', 'python3 crawl.py').run()
            w.run(30)
            w.now = w.case.now = w.start + 70 * 60
            if ends:
                work.print('listo: informe escrito')   # ending with nothing new while owed would be a cut (R1c)
                work.end(notify=True)
            return w.stop()
        self.assertIn('orden piece', self.replay(scenario, False))
        self.assertNotIn('orden piece', self.replay(scenario, True))


# ---------------------------------------------------------------- R10, R13 and R14

class OwnWorkTest(ReplayBase):
    def test_r10_1_it_approves_itself(self):
        def scenario(w):
            w.command('own', 'python3 crawl.py', session='cli-sup').run()
            w.rows.append({'id': 'local_sup', 'cli': 'cli-sup', 'cwd': w.case.repo_dir, 'live': True, 'transcript': None})
            w.sup = lambda lines: answer(w, 'own', session='cli-sup')
            w.run(41)
            return w.told('supervisor', 'TASKREVIEW'), codes(w)
        self.assertEqual(self.replay(scenario), ([15, 20, 35], [0, 2, 2]))

    def test_r10_2_a_relay(self):
        def scenario(w):
            w.command('piece', 'python3 crawl.py').run()

            def script(minute):
                if minute == 46:
                    w.owner = 'local_sup2'
            w.run(61, script)
            return w.told('supervisor'), w.text('supervisor', 55)
        told, text = self.replay(scenario)
        self.assertEqual(told, [25, 40, 55])
        for word in ('aviso 3', '55 min'):
            self.assertIn(word, text)


class FailingLookTest(ReplayBase):
    def test_r13_1_a_record_that_cannot_be_read(self):
        def scenario(w):
            w.join('local_b', 'cli-b')
            w.command('piece', 'python3 crawl.py', session='cli-b').run()
            from supervisor.bounded import worklist
            listing = worklist.tasks_of

            def broken(session, *args):
                if session == 'cli-a':
                    raise ValueError('registro roto')
                return listing(session, *args)
            worklist.tasks_of = broken
            w.child_awake = False
            w.run(31)
            return w.told('supervisor', 'registro roto'), w.text('supervisor', 1), w.told('supervisor', 'local_b')
        broken, text, other = self.replay(scenario)
        self.assertEqual((broken, other), ([1, 16, 31], [25]))
        self.assertIn('TASKOVERDUE local_a', text)

    def test_the_turn_is_still_held_when_the_look_fails(self):
        def scenario(w):
            w.command('piece', 'python3 crawl.py').run()
            w.run(30)

            def broken(*args):
                raise ValueError('registro roto')
            from supervisor.bounded import engine
            engine.look = broken
            return w.stop()
        self.assertIn('orden piece', self.replay(scenario))

    def test_r13_2_a_plain_folder(self):
        def scenario(w):
            plain = os.path.join(w.case.tmp, 'plain')
            os.makedirs(plain)
            w.rows[0]['cwd'] = plain
            w.command('wait', f'~/.claude/scripts/cloud-tests wait {RUN_ID} --timeout 28800', ['sleep', '60'],
                      cwd=plain).run()
            w.run(31)
            return w.told('session')[:1], w.told('supervisor', 'TASKOVERDUE')
        self.assertEqual(self.replay(scenario), ([15], [25]))


class QuietTest(ReplayBase):
    def test_r14_1_reviewed_and_advancing(self):
        def scenario(w):
            LimitTest.helper_that_advances(self, w, 29)
            return w.told('session'), w.told('supervisor'), codes(w)
        self.assertEqual(self.replay(scenario), ([15], [], [0]))

    def test_r14_2_the_owner_drives(self):
        def scenario(w):
            w.command('piece', 'python3 crawl.py').run()
            w.rows[0]['transcript'] = w.transcript('cli-a')
            w.run(50, lambda m: m % 5 == 0 and w.record('cli-a', 'user', 'sigue con eso', origin={'kind': 'human'}))
            return w.told('session'), w.told('supervisor')
        session, supervisor = self.replay(scenario)
        self.assertEqual((session[:2], supervisor), ([15, 30], []))

    def test_r14_3_the_pause_or_the_episode_ends(self):
        def scenario(w, name):
            w.command('piece', 'python3 crawl.py').run()
            still = getattr(w.providers, name)

            def script(minute):
                if minute == 0:
                    setattr(w.providers, name, lambda *a, **k: {'since': 'x'})
                if minute == 40:
                    setattr(w.providers, name, still)
            w.run(40, script)
            return w.log
        for name in ('pause_of', 'fallback_of'):
            log = self.replay(scenario, name)
            self.assertEqual([(m, who) for m, who, _ in log], [(40, 'session'), (40, 'supervisor')], name)
            self.assertIn('40 min', log[1][2])


class ThirdTryTest(ReplayBase):
    def test_r15_2_three_restarts(self):
        def scenario(w):
            w.command('one', 'node crawl.js').run()

            def script(minute):
                if minute in (5, 11, 17):
                    w.die()
                if minute in (6, 12, 18):
                    w.revive()
                    w.command(f'run{minute}', 'node crawl.js').run()
            w.run(20, script)
            return w.listing(), w.told('supervisor')
        listed, told = self.replay(scenario)
        self.assertIn('17 min', listed)
        self.assertNotIn('intentos', listed)
        self.assertEqual(told, [])
