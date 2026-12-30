"""Four real cases of background work nobody stopped, replayed minute by minute on a simulated clock. Each test says at
which minute each party hears about it, and how many times: one overdue task is one alert to one responsible session."""
from scripts.toolkit.tests.pieces.background_world import simulate
from scripts.toolkit.tests.pieces.test_supervisor_stalls import StallBase

QUEUED = ('la batería de capturas sigue en la cola, puesto {n} de la máquina',
          'leí la cola del semáforo a los {m} minutos y sigue detrás del render')


class ReplayBase(StallBase):
    def replay(self, scenario):
        return simulate(self, scenario)


def night(w, supervisor=None, until=234):
    """234 minutes: a first half that advances for 15, 210 in the queue, and a second half. The session has nothing else
    to do and answers every question with the position."""
    battery = w.command('battery', 'bash capture_all.sh', 'screenshots').run()

    def script(minute):
        if minute < 15 or minute >= 225:
            if minute == 225:
                battery.run()
            battery.advance()
        elif minute == 15:
            battery.rest()
            battery.queue()

    def child(_):
        n = len(w.done)
        w.review('battery', QUEUED[0].format(n=n + 1), QUEUED[1].format(m=w.minute))
    w.child, w.sup = child, supervisor and (lambda lines: supervisor(w, battery, lines))
    w.say('cli-a', 'lanzada; espero')
    w.run(until, script)
    return {'session': w.told('session'), 'supervisor': w.told('supervisor'), 'owner': w.told('owner'),
            'done': w.done, 'log': w.log}


class NightTest(ReplayBase):
    """The case that motivated the change: 234 minutes, with every scheduled question asked and answered."""

    def test_nobody_acts_and_each_party_hears_in_its_turn(self):
        out = self.replay(night)
        self.assertEqual(out['session'][0], 15)
        self.assertEqual(out['supervisor'][:4], [20, 35, 50, 65])
        self.assertEqual(out['owner'], [60])
        self.assertEqual([code for m, _, code, _ in out['done'] if m == 15], [0])
        self.assertTrue([m for m, _, code, _ in out['done'] if code], 'no equal answer was ever refused')
        self.assertFalse([m for m, _, code, _ in out['done'] if not code and 15 < m < 225], 'the queue was accepted again')

    def test_the_supervisor_is_told_who_holds_the_slot_and_the_whole_age(self):
        log = self.replay(night)['log']
        first = next((text for m, who, text in log if who == 'supervisor'), '')
        self.assertTrue(first.startswith('IDLEWAIT local_a'), first)
        self.assertIn('long render', first)
        self.assertIn('other', first)
        late = next((text for m, who, text in log if who == 'supervisor' and m == 110), '')
        self.assertRegex(late, '110 min|1 h 50|1h50m')

    def test_one_alert_per_step_not_one_per_level_per_minute(self):
        out = self.replay(night)
        hours = 234 / 60
        self.assertLessEqual(len(out['supervisor']), 4 * hours)
        gaps = [b - a for a, b in zip(out['supervisor'], out['supervisor'][1:])]
        self.assertTrue(gaps and min(gaps) >= 15, gaps)
        self.assertLessEqual(len(out['session']), 2)            # then the step belongs to the supervisor

    def test_a_supervisor_that_moves_it_ends_the_case(self):
        def moves(w, battery, lines):
            w.cloud('sent')
            w.act('battery', 'cloud', 'la batería pasa a la nube, donde hay sitio ahora', '--run', '20261201-101500-d4e5')
            battery.end(notify=True)
        out = self.replay(lambda w: night(w, moves, 80))
        self.assertEqual((out['supervisor'], out['owner']), ([20], []))
        self.assertEqual([code for _, what, code, _ in out['done'] if what == 'action'], [0], out['done'])

    def test_a_supervisor_that_approves_the_queue_is_told_again(self):
        def approves(w, battery, lines):
            w.act('battery', 'other-work', 'la sesión sigue con la documentación mientras espera el turno', '--until', w.case_time(80))
        out = self.replay(lambda w: night(w, approves, 90))
        self.assertGreaterEqual(len([m for m in out['supervisor'] if m <= 60]), 3, out['supervisor'])
        self.assertEqual(out['owner'], [60])


class FiftyOneMinutesTest(ReplayBase):
    def test_a_queue_of_51_minutes_whose_position_is_noted_every_ten(self):
        def scenario(w):
            w.command('suite', 'bash run_suite.sh', 'test').queue(3)
            w.child = lambda _: w.review('suite', 'la batería sigue en la cola, no está colgada', 'miré el puesto a las '
                                         f'{w.minute}: sigue detrás del render ajeno')
            w.say('cli-a', 'en cola')
            w.run(51, lambda m: w.queue['suite'].update(position=max(1, 3 - m // 10)))
            return w.log, w.done
        log, done = self.replay(scenario)
        self.assertEqual([m for m, who, _ in log if who == 'session'][0], 15)
        self.assertEqual([m for m, who, _ in log if who == 'supervisor'], [20, 35, 50])
        self.assertEqual([m for m, _, code, _ in done if not code], [15])


class ChainedWaitsTest(ReplayBase):
    def test_a_helper_with_55_minutes_of_short_waits(self):
        def scenario(w):
            helper = w.helper('shots', 'comparar las capturas')
            w.call(helper, 'Read', {'file_path': '/x'})
            waiting = []

            def script(minute):
                if minute % 4 == 0:
                    if waiting:
                        w.answer(helper, waiting.pop())
                    waiting.append(w.call(helper, 'Bash', {'command': 'sleep 230; cat result.txt'}, None))
                    w.remove(4000)
                    w.case.add_wait(4000, w.cli['cli-a'], 'sleep 230; cat result.txt', age=0, cwd=w.case.repo_dir)
            w.say('cli-a', 'el ayudante sigue')
            w.run(55, script)
            return w.log
        log = self.replay(scenario)
        self.assertEqual([m for m, who, _ in log if who == 'session'][0], 15)
        self.assertIn('posible bucle', next(t for _, who, t in log if who == 'session'))
        self.assertEqual([m for m, who, _ in log if who == 'supervisor'], [30, 45])


class QuickTestBehindJobsTest(ReplayBase):
    def scenario(self, w, move):
        quick = w.command('quick', 'bash one_test.sh', 'test').queue(16)

        def child(_):
            w.cloud('sent')
            w.review('quick', 'la prueba corta está detrás de quince trabajos ajenos', 'la pedí en la nube y retiré la local',
                     'atascada', 'cli-a', 'yes', '--action', 'cloud', '--run', '20261201-101500-d4e5')
            quick.end(notify=True)
        w.child = child if move else None
        w.say('cli-a', 'en cola')
        w.run(26, lambda m: 'quick' in w.queue and w.queue['quick'].update(position=max(1, 16 - m // 3)))
        return w.log, w.done

    def test_moved_to_the_cloud_at_the_first_question(self):
        log, done = self.replay(lambda w: self.scenario(w, True))
        self.assertEqual([(m, who) for m, who, _ in log], [(15, 'session')])
        self.assertEqual([(m, code) for m, _, code, _ in done], [(15, 0)], done)

    def test_left_there_the_supervisor_knows_before_the_26_minutes(self):
        log, _ = self.replay(lambda w: self.scenario(w, False))
        self.assertEqual([(m, who) for m, who, _ in log], [(15, 'session'), (20, 'supervisor')])


SENTENCES = [f'{a} {b} {c}' for a in ('captura portada', 'recorre catálogo', 'renderiza fichas')
             for b in ('tema claro', 'tema oscuro', 'alto contraste') for c in ('en tableta', 'en móvil')]


class ApprovedSeventeenTimesTest(ReplayBase):
    """The launcher approves its own task again and again, each time with another concrete sentence. Every review exists,
    so nothing was ever missing: only the lack of a result gives it away."""

    def scenario(self, w, advances, until=17 * 15 + 1):
        task = w.command('shots', 'bash capture_all.sh', 'screenshots').run()

        def script(minute):
            task.burn(30)                                   # it is alive and busy all the time
            if advances:
                task.advance()
            else:
                task.print(f'retrying page {minute} of the gallery')

        def child(_):
            what = SENTENCES[len(w.done) % len(SENTENCES)]
            w.review('shots', f'la tarea {what} y va como se pidió', f'leí su salida a los {w.minute}: {what}')
            w.call('cli-a', 'Edit', {'file_path': '/x/a.py'})       # and it goes on with something else
        w.child = child
        w.run(until, script)
        return w.log, w.done

    def test_the_text_does_not_back_an_approval_and_the_supervisor_hears(self):
        log, done = self.replay(lambda w: self.scenario(w, False))
        self.assertEqual([m for m, _, code, _ in done if not code], [], 'a repeated line was approved as progress')
        told = [m for m, who, _ in log if who == 'supervisor']
        self.assertEqual(told[:3], [30, 45, 60])
        self.assertTrue([t for _, who, t in log if who == 'supervisor' and 'TASKOVERDUE local_a' in t])

    def test_a_long_task_that_advances_is_approved_and_quiet_until_the_total_limit(self):
        log, done = self.replay(lambda w: self.scenario(w, True, 135))
        self.assertEqual([m for m, who, _ in log if who == 'session'], [15, 30, 45, 60, 75, 90, 105, 120, 135])
        self.assertEqual([code for _, _, code, _ in done], [0] * 9, done)
        self.assertEqual([m for m, who, _ in log if who == 'supervisor'], [120, 135])
        self.assertEqual([m for m, who, _ in log if who == 'owner'], [])
