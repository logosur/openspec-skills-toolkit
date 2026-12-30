"""Background work that went on for hours, replayed minute by minute on a simulated clock: the queue and the dead waits of
5 December, the chained waits of 22 December and the night of 29 December, and the four rules that end them. Each test
says at which minute each party hears about it."""
import json

from scripts.toolkit.tests.pieces.background_world import WORDS, simulate
from scripts.toolkit.tests.pieces.test_supervisor_stalls import StallBase
from scripts.toolkit.tests.pieces.test_supervisor_waits import RUN_ID

MEANWHILE = 'la sesión adelanta otras tareas mientras espera su turno'


def answer(w, task, *extra, verdict='correcto', session='cli-a', by=None):
    """A review with a sentence never used before: its form is always right."""
    n = len(w.done)
    a, b = WORDS[n % len(WORDS)], WORDS[(n * 7 + 3) % len(WORDS)]
    return w.review(task, f'la batería de capturas sigue con {a} y {b}', f'leí su salida y la cola: {b} después de {a}', verdict,
                    session, 'yes', *extra, by=by)


class ReplayBase(StallBase):
    def replay(self, scenario, *args):
        return simulate(self, scenario, *args)


def night(w, supervisor=None, until=234):
    """234 minutes: a first half that advances for 15, 210 in the queue, and a second half. The session has nothing else
    to do and answers every question."""
    battery = w.command('battery', 'bash capture_all.sh', 'screenshots').run()
    idle = {}

    def script(minute):
        if minute < 15 or minute >= 225:
            if minute == 225:
                battery.run()
            battery.advance()
        elif minute == 15:
            battery.rest()
            battery.queue()
        idle[minute] = w.idle() if minute % 30 == 20 else None
    w.child = lambda _: answer(w, 'battery')
    w.sup = supervisor and (lambda lines: supervisor(w, battery))
    w.say('cli-a', 'lanzada; espero')
    w.run(until, script)
    return {'session': w.told('session'), 'supervisor': w.told('supervisor', 'TASKOVERDUE local_a'), 'done': w.done,
            'log': w.log, 'idle': idle}


class December29Test(ReplayBase):
    def test_the_supervisor_hears_at_thirty_and_every_fifteen_until_it_ends(self):
        out = self.replay(night)
        self.assertEqual(out['session'], list(range(15, 234, 15)))
        self.assertEqual(out['supervisor'], list(range(30, 234, 15)))
        self.assertEqual([m for m, _, code, _ in out['done'] if not code], [15], 'approved past its limit')
        first = next(t for _, who, t in out['log'] if who == 'supervisor')
        self.assertIn('30 min', first)
        self.assertIn('cola', first)

    def test_a_false_exit_is_refused_and_silences_nothing(self):
        def claims(w, battery):
            w.done.append((w.minute, 'exit') + w.exit_queue(battery, 'other-work', MEANWHILE))
        out = self.replay(night, claims, 100)
        self.assertEqual({code for _, what, code, _ in out['done'] if what == 'exit'}, {2})
        self.assertEqual(out['supervisor'], [30, 45, 60, 75, 90])

    def test_answering_reviews_is_not_activity(self):
        self.assertEqual({m: i for m, i in self.replay(night, None, 120)['idle'].items() if i is not None},
                         {20: 20, 50: 50, 80: 80, 110: 110})

    def test_the_turn_of_the_supervisor_is_held_twice_for_each_step(self):
        def scenario(w):
            night(w, None, 30)
            from supervisor import bounded
            owner = dict(w.project, project='demo')
            first = [bounded.stop_block(owner, 'local_sup') for _ in range(3)]
            w.run(45, None, range(31, 46))
            return first, bounded.stop_block(owner, 'local_sup')
        first, later = self.replay(scenario)
        self.assertEqual([bool(x) for x in first], [True, True, False])
        self.assertIn('battery', first[0])
        self.assertTrue(later)

    def test_moved_to_the_cloud_it_is_over(self):
        def moves(w, battery):
            w.cloud('sent')
            answer(w, 'battery', '--exit', 'cloud', '--run', RUN_ID, verdict='atascada')
            w.moved = battery

        def scenario(w):
            w.moved = None
            out = night(w, moves, 32)
            if w.moved:
                w.moved.end(notify=True)
            w.run(90, None, range(33, 91))
            return out, w.told('supervisor')
        out, told = self.replay(scenario)
        self.assertEqual((out['done'][-1][2], told), (0, [30]), out['done'])


class December5Test(ReplayBase):
    """Loops that waited over 200 minutes for something that had ended, and waits on jobs still in the queue."""

    def told(self, command, prepare=lambda w: None):
        def scenario(w):
            prepare(w)
            w.command('loop', command, ['sleep', '60']).run()
            w.child = lambda _: answer(w, 'loop')
            w.say('cli-a', 'espero')
            w.run(212)
            return w.told('session'), w.told('supervisor', 'TASKOVERDUE local_a'), [m for m, _, code, _ in w.done if not code]
        return self.replay(scenario)

    def test_a_loop_that_waits_for_a_word_that_never_comes(self):
        session, supervisor, approved = self.told('until grep -q passed /tmp/none.log; do sleep 60; done')
        self.assertEqual((session[0], supervisor[:3], approved), (15, [30, 45, 60], [15]))
        self.assertEqual(supervisor[-1], 210)

    def test_a_wait_of_the_toolkit_on_a_queued_job(self):
        def queued(w):
            w.case.write(f'{w.case.jobs}/j1/job.json', json.dumps({'kind': 'test', 'requested_ts': w.now}))
            w.case.add_proc(990, 1, ['python3', 'heavy-job', '_detached', 'j1'], age=0)
            w.case.write(f'{w.case.jobs}/j1/runner.json', json.dumps({'pid': 990, 'admitted': None}))
        session, supervisor, approved = self.told('heavy-job wait j1 --timeout 28800', queued)
        self.assertEqual((session[0], supervisor[:3], approved), (15, [30, 45, 60], [15]))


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
            w.child = lambda _: answer(w, 'shots')
            w.say('cli-a', 'el ayudante sigue')
            w.run(55, script)
            return w.log, w.done
        log, done = self.replay(scenario)
        self.assertEqual([m for m, who, _ in log if who == 'session'], [15, 30, 45])
        self.assertEqual([m for m, who, _ in log if who == 'supervisor'], [30, 45])
        self.assertEqual([m for m, _, code, _ in done if not code], [15])


class OtherWorkTest(ReplayBase):
    """«I do other work meanwhile» holds while the program sees that work."""

    def scenario(self, w, stops, by, way='other-work'):
        job, helper = w.command('piece', 'bash a.sh', 'test').queue(2), w.helper('docs', 'escribir la guía')
        out = []

        def script(minute):
            if minute < stops:
                w.call(helper, 'Write', {'file_path': f'/x/{WORDS[minute]}.md'})
            if minute == 20 and by == 'queue-exit':
                out.append(w.exit_queue(job, way, MEANWHILE)[0])
            if minute == 65:
                from supervisor import fairness
                out.append(bool(fairness.valid_record(w.case.key, 'exits', str(job.inner), w.now)))

        def child(text):
            for task in ('piece', 'docs'):
                if f' {task}' in text:
                    out.append(answer(w, task, *(('--exit', 'park') if task == 'piece' else ('--expect-min', '60')))[0])
        w.child = child if by == 'review' else None
        w.run(65, script)
        return out, w.told('supervisor', ' piece')

    def test_the_session_really_works(self):
        out, told = self.replay(self.scenario, 99, 'review')
        self.assertEqual((set(out[:-1]), told), ({0}, []))

    def test_the_work_stops_and_the_alarm_returns(self):
        out, told = self.replay(self.scenario, 32, 'review')
        self.assertEqual(told[0], 46)                                       # the last file was written at 31
        self.assertIn(2, out)

    def test_the_exit_of_the_queue(self):
        for way in ('other-work', 'park'):
            self.assertEqual(self.replay(self.scenario, 99, 'queue-exit', way)[0], [0, True], way)
            self.assertEqual(self.replay(self.scenario, 40, 'queue-exit', way)[0], [0, False], way)
            self.assertEqual(self.replay(self.scenario, 0, 'queue-exit', way)[0], [2, False], way)

    def test_notes_and_orders_of_the_supervision_are_not_work(self):
        def scenario(w, command):
            job = w.command('piece', 'bash a.sh', 'test').queue(2)
            w.now += 20 * 60
            w.call('cli-a', 'Bash', {'command': command})
            return w.exit_queue(job, 'other-work', MEANWHILE)[0]
        for command, code in (('python3 build.py', 0), ('git commit -qm x', 0), ('~/.claude/scripts/heavy-job stop 12', 2),
                              ('~/.claude/scripts/vault-search --add n.md --title t <<< "sigue en cola"', 2),
                              ('~/.claude/scripts/supervisor-lock review --session a --task b', 2), ('cat a.log', 2)):
            self.assertEqual(self.replay(scenario, command), code, command)

    def test_a_cloud_run_that_is_not_in_flight_is_no_exit(self):
        def scenario(w, state):
            job = w.command('piece', 'bash a.sh', 'test').queue(2)
            w.cloud(state)
            return w.exit_queue(job, 'cloud', 'x', '--run', RUN_ID)[0], answer(w, 'piece', '--exit', 'cloud', '--run', RUN_ID)[0]
        for state, code in (('queued', 0), ('sent', 0), ('done', 2), ('expired', 2)):
            self.assertEqual(self.replay(scenario, state), (code, code), state)


class RunningTestTest(ReplayBase):
    def scenario(self, w, until, script=None, child=None, worker='test', queue=0):
        work = w.command('suite', 'bash run_suite.sh', worker)
        work.queue(2) if queue else work.run()
        w.child = child and (lambda _: child(w))

        def step(minute):
            if queue and minute == queue:
                work.run()
            if minute >= queue:
                work.advance()
        w.run(until, step)
        return w.told('session'), w.told('supervisor'), [code for _, _, code, _ in w.done]

    def test_quiet_until_thirty_then_the_session_and_the_supervisor(self):
        for worker in ('test', 'build'):
            session, supervisor, _ = self.replay(self.scenario, 51, None, None, worker)
            self.assertEqual((session, supervisor), ([30, 45], [30, 45]), worker)

    def test_a_declared_time_moves_the_limit_once_and_has_a_ceiling(self):
        def declares(w):
            answer(w, 'suite', '--expect-min', '70')
        session, supervisor, codes = self.replay(self.scenario, 80, None, declares)
        self.assertEqual((session, supervisor, codes), ([30, 70], [70], [0, 2]))
        session, _, codes = self.replay(self.scenario, 31, None, lambda w: answer(w, 'suite', '--expect-min', '400'))
        self.assertEqual((session, codes), ([30], [2]))

    def test_the_time_in_the_queue_is_not_the_time_of_the_test(self):
        session, supervisor, _ = self.replay(self.scenario, 69, None, None, 'test', 40)
        self.assertEqual((session, supervisor), ([15, 30], [30]))

    def test_no_declaration_lasts_more_than_two_hours_in_all(self):
        def declares(w):
            answer(w, 'suite', '--expect-min', '110')
        _, supervisor, codes = self.replay(self.scenario, 125, None, declares, 'test', 25)
        self.assertEqual((supervisor, codes), ([120], [2, 0, 2]))

    def test_work_that_is_no_test_gets_half_an_hour_more_at_a_time(self):
        for minutes, code in (('45', 0), ('46', 2)):
            child = lambda w: answer(w, 'suite', '--expect-min', minutes)
            self.assertEqual(self.replay(self.scenario, 15, None, child, 'plain')[2], [code], minutes)

    def test_a_time_declared_as_a_test_ends_with_the_test(self):
        def scenario(w):
            work = w.command('suite', 'bash run_suite.sh', 'test').run()

            def script(minute):
                work.advance()
                if minute == 40:
                    work.rest()
                    work.run(['node', 'upload.js'])
            w.child = lambda _: answer(w, 'suite', '--expect-min', '110')
            w.run(50, script)
            return w.told('supervisor')
        self.assertEqual(self.replay(scenario), [45])

    def test_the_kind_of_a_detached_job_proves_nothing(self):
        def scenario(w, worker):
            w.case.write(f'{w.case.jobs}/j1/job.json', json.dumps({'kind': 'test', 'requested_ts': w.now}))
            w.case.add_proc(990, 1, ['python3', 'heavy-job', '_detached', 'j1'], age=0)
            w.case.add_proc(991, 990, worker, age=0)
            w.case.write(f'{w.case.jobs}/j1/runner.json', json.dumps({'pid': 990, 'admitted': 'x'}))
            w.command('wait', 'heavy-job wait j1 --timeout 3600', ['sleep', '60']).run()
            return w.run(29).told('session')
        self.assertEqual(self.replay(scenario, ['python3', '-m', 'pytest']), [])
        self.assertEqual(self.replay(scenario, ['node', 'render.js']), [15])


class AgeTest(ReplayBase):
    def test_requeued_before_its_turn_it_keeps_its_age(self):
        def scenario(w):
            work = [w.command('one', 'bash a.sh', 'test').queue(2)]

            def script(minute):
                if minute == 14:
                    work.pop().end(notify=True, code=143)
                    w.command('two', 'bash a.sh', 'test').queue(5)
            w.run(31, script)
            return w.told('session'), w.told('supervisor')
        self.assertEqual(self.replay(scenario), ([15, 30], [30]))

    def test_the_same_test_run_again_and_again_is_not_one_long_task(self):
        def scenario(w):
            runs = []

            def script(minute):
                if minute % 6 == 0:
                    w.call('cli-a', 'Edit', {'file_path': '/x/a.py'})
                    runs.append(w.command(f'run{minute}', 'bash run_suite.sh', 'test').run())
                elif minute % 6 == 2:
                    runs.pop().end(notify=True, code=1)
            return w.run(90, script).log
        self.assertEqual(self.replay(scenario), [])

    def test_a_server_and_a_held_slot_declare_their_limit(self):
        def scenario(w, command, *extra):
            w.command('server', command, ['node', 'vite']).run()
            w.child = lambda _: answer(w, 'server', *extra)
            w.run(100)
            return w.told('session'), w.told('supervisor')
        for command in ('npm run dev', '~/.claude/scripts/heavy-job hold --kind emulator --label avd -- node vite'):
            self.assertEqual(self.replay(scenario, command)[1], [30, 45, 60, 75, 90], command)
            self.assertEqual(self.replay(scenario, command, '--expect-min', '90'), ([15, 90], [90]), command)
            self.assertEqual(self.replay(scenario, command, '--expect-min', '300')[1][0], 30, command)

    def test_the_clock_and_the_count_follow_the_work_to_another_session(self):
        def scenario(w, second, how):
            w.join('local_b', 'cli-b')
            work = [w.command('one', 'cd /x/a && ~/.claude/scripts/heavy-job run --kind e2e --label shots-a -- node shots.js', 'plain').run()]

            def script(minute):
                if minute == 14:
                    work[0].end(notify=True, code=how)
                    w.call('cli-a', 'Edit', {'file_path': '/x/shots.js'})
                if minute == 20:
                    work.append(w.command('two', second, 'plain', session='cli-b').run())
            w.run(52, script)
            return [(m, t) for m, who, t in w.log if who == 'supervisor']
        again = '~/.claude/scripts/heavy-job run --kind test --label other -- node shots.js'
        told = self.replay(scenario, again, 143)
        self.assertEqual([m for m, _ in told], [36, 51])                   # 14 minutes of the first try and 16 of the second
        self.assertIn('2 intentos', told[0][1])
        self.assertEqual([m for m, _ in self.replay(scenario, again, 1)], [50])            # that one ended by itself
        self.assertEqual([m for m, _ in self.replay(scenario, 'node other.js', 143)], [50])

    def test_something_that_hangs_again_and_again_is_one_case(self):
        def scenario(w):
            runs = []

            def script(minute):
                if minute % 12 == 0:
                    if runs:
                        runs.pop().end(notify=True, code=143)
                    runs.append(w.command(f'run{minute}', 'timeout 900 node shots.js', 'plain').run())
            w.run(70, script)
            return [(m, t) for m, who, t in w.log if who == 'supervisor']
        told = self.replay(scenario)
        self.assertEqual([m for m, _ in told], [30, 45, 60])
        self.assertIn('5 intentos', told[-1][1])
        self.assertIn('aviso 3', told[-1][1])

    def test_a_session_the_owner_drives_is_not_reported(self):
        def scenario(w):
            w.command('piece', 'python3 crawl.py').run()
            w.rows[0]['transcript'] = w.transcript('cli-a')
            w.run(50, lambda m: m % 5 == 0 and w.record('cli-a', 'user', 'sigue con eso', origin={'kind': 'human'}))
            return w.told('supervisor')
        self.assertEqual(self.replay(scenario), [])


class ActionTest(ReplayBase):
    """A case ends with an action that the program sees, never with a sentence."""

    def cut(self, w, minute, *extra, replacement=None):
        """A queued job that is killed; the session then closes the case with `extra`."""
        job, codes = w.command('piece', 'bash a.sh', 'test').queue(2), []

        def script(now):
            if now == minute:
                job.end(notify=True, code=143)
            if now == minute + 1 and replacement:
                w.command('again', replacement).run()
            if now == minute + 2 and extra:
                codes.append(w.cli_call('review', '--session', 'cli-a', '--dir', w.case.repo_dir, '--task', 'piece', *extra)[0])
        w.run(62, script)
        return codes, w.told('supervisor', ' piece')

    def test_killed_and_not_redone_stays_open(self):
        for minute in (20, 31):
            self.assertEqual(self.replay(self.cut, minute), ([], [30, 45, 60]), minute)

    def test_it_closes_with_what_replaces_it_or_why_it_is_not_needed(self):
        def cut(*extra, **kw):
            def scenario(w):
                return self.cut(w, 31, *extra, **kw)
            return self.replay(scenario)
        self.assertEqual(cut('--exit', 'replaced', '--by', 'again'), ([2], [30, 45, 60]))
        self.assertEqual(cut('--exit', 'replaced', '--by', 'again', replacement='node b.js'), ([0], [30]))
        self.assertEqual(cut('--exit', 'not-needed', '--reason', 'ya no'), ([2], [30, 45, 60]))
        self.assertEqual(cut('--exit', 'not-needed', '--reason', 'la pantalla que capturaba se retiró del menú'), ([0], [30]))
        self.assertEqual(cut(replacement='bash a.sh'), ([], [30]))         # the same work again is seen without a word

    def test_a_replacement_takes_the_age_with_it(self):
        def scenario(w):
            self.cut(w, 31, '--exit', 'replaced', '--by', 'again', replacement='node b.js')
            return w.told('supervisor', ' again')
        self.assertEqual(self.replay(scenario), [45, 60])

    def test_killed_before_anybody_asked_is_nobody_s_case(self):
        self.assertEqual(self.replay(self.cut, 10), ([], []))

    def test_a_bad_verdict_leaves_it_open_until_something_is_done(self):
        def scenario(w):
            work = w.command('piece', 'python3 crawl.py').run()
            w.child = lambda _: answer(w, 'piece', verdict='bucle')
            w.run(50, lambda m: m == 47 and work.end(notify=True, code=0))
            return w.told('session'), w.told('supervisor'), {code for *_, code, _ in w.done}
        self.assertEqual(self.replay(scenario), ([15, 30, 45], [30, 45], {0}))


class ProgressTest(ReplayBase):
    """More time needs progress that was measured: text alone is not progress."""

    def asked(self, print_line, visible=True, by=None, worker='test'):
        def scenario(w):
            work = w.command('suite', 'bash run_suite.sh', worker, visible=visible).run()
            w.run(31, lambda m: print_line and work.print(print_line(m)))
            return answer(w, 'suite', '--expect-min', '60', by=by)[0]
        return self.replay(scenario)

    def test_what_is_and_what_is_not_progress(self):
        for text, line, code in (
                ('a counter that grows', lambda m: f'step {m}/40 {WORDS[m]}', 0),
                ('a percentage that grows', lambda m: f'compiling {m}%', 0),
                ('new names', lambda m: f'PASS {WORDS[m]}', 0),
                ('the same counter with other words', lambda m: f'step 3/40 trying {WORDS[m]}', 2),
                ('the same line with another time', lambda m: f'12:{m + 10} still here', 2),
                ('errors, each with its own words', lambda m: f'Error: cannot reach {WORDS[m]}', 2),
                ('attempts', lambda m: f'retrying {WORDS[m]}', 2),
                ('nothing', None, 2)):
            self.assertEqual(self.asked(line), code, text)

    def test_the_second_extension_needs_progress_after_the_first(self):
        def scenario(w, until):
            work = w.command('suite', 'bash run_suite.sh', 'test').run()
            w.child = lambda _: answer(w, 'suite', '--expect-min', str(w.minute + 10))
            w.run(41, lambda m: m < until and work.advance())
            return [code for *_, code, _ in w.done], w.told('supervisor')
        self.assertEqual(self.replay(scenario, 99), ([0, 0], []))
        self.assertEqual(self.replay(scenario, 30), ([0, 2], [40]))

    def test_what_cannot_be_read_is_extended_by_another_party_only(self):
        self.assertEqual((self.asked(None, False), self.asked(None, False, 'cli-sup')), (2, 0))

    def test_a_helper_that_repeats_the_same_failure_does_not_advance(self):
        def scenario(w, words):
            helper = w.helper('fix', 'arreglar la captura')

            def script(minute):
                if minute % 3 == 0:
                    w.call(helper, 'Edit', {'file_path': '/x/a.py'})
                    w.call(helper, 'Bash', {'command': 'node shots.js'}, words(minute), error=True)
            w.run(31, script)
            return answer(w, 'fix', '--expect-min', '60')[0]
        self.assertEqual(self.replay(scenario, lambda m: 'Exit code 1\nTimeout: no window'), 2)
        self.assertEqual(self.replay(scenario, lambda m: f'Exit code 1\n{WORDS[m]}'), 0)


class SixtyMinutesTest(ReplayBase):
    """A session with work available and more than 60 minutes without progress has to change."""

    def scenario(self, w, works=False, until=80):
        """Commands of ten minutes one after another: none gets old by itself."""
        runs = []

        def script(minute):
            if minute % 10 == 0:
                if runs:
                    runs.pop().end()
                runs.append(w.command(f'wait{minute}', f'sleep 600; tail -3 {WORDS[minute]}.log', ['sleep', '600']).run())
            if works and minute % 10 == 5:
                w.call('cli-a', 'Edit', {'file_path': '/x/a.py'})
        w.run(until, script)
        return w.log, answer(w, f'wait{until // 10 * 10}')[0]

    def test_a_change_is_forced(self):
        log, code = self.replay(self.scenario)
        self.assertEqual([m for m, who, _ in log if who == 'supervisor'][:2], [60, 75], log)
        self.assertIn('sin ningún avance', next(t for _, who, t in log if who == 'supervisor'))
        self.assertEqual(code, 2)

    def test_quiet_while_it_advances(self):
        self.assertEqual(self.replay(self.scenario, True), ([], 0))

    def test_a_turn_that_only_reads(self):
        def scenario(w):
            w.run(76, lambda m: w.call('cli-a', 'Read', {'file_path': f'/x/{m}'}))
            return w.log
        self.assertEqual([(m, who) for m, who, _ in self.replay(scenario)], [(60, 'supervisor'), (75, 'supervisor')])

    def test_a_session_that_finished_is_left_alone(self):
        self.assertEqual(self.replay(lambda w: (w.say('cli-a', 'terminado'), w.run(130).log)[1]), [])


class SupervisorTest(ReplayBase):
    """The same rules for the supervisor and its own tasks."""

    def test_its_own_task(self):
        def scenario(w):
            w.command('own', 'python3 crawl.py', session='cli-sup').run()
            w.rows.append({'id': 'local_sup', 'cli': 'cli-sup', 'cwd': w.case.repo_dir, 'live': True, 'transcript': None})
            w.sup = lambda lines: answer(w, 'own', session='cli-sup')
            w.run(62)
            return w.told('supervisor', 'TASKREVIEW'), [code for *_, code, _ in w.done]
        told, codes = self.replay(scenario)
        self.assertEqual((told, codes), ([15, 30, 45, 60], [0, 2, 2, 2]))

    def test_its_turn_is_held_by_its_own_task(self):
        def scenario(w):
            w.command('own', 'python3 crawl.py', session='cli-sup').run()
            w.now += 31 * 60
            flying = [{'type': 'shell', 'status': 'running'}]
            return w.reviews.gate({'session_id': 'cli-sup', 'cwd': w.case.repo_dir, 'background_tasks': flying}, w.now)
        self.assertIn('límite', self.replay(scenario))
