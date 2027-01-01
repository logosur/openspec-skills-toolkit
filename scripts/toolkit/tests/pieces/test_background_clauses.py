"""The clauses of `openspec/changes/bound-background-work/specs/bounded-background-work/spec.md` that no other test
covered: one test for each scenario, named after it. The minutes are the ones of design D2."""
from scripts.toolkit.tests.pieces.test_background_attacks import AttackBase, answers, both, heard, verdicts
from scripts.toolkit.tests.pieces.test_background_replays import UNNEEDED, answer, killed, refused, writes


class LimitTest(AttackBase):
    def test_r2_12_the_longest_one(self):
        def scenario(w):
            runs = []

            def before(minute):
                if minute % 110 == 0:
                    runs.append(w.command(f'run{minute}', 'bash run_suite.sh', 'test').run())
                elif minute % 110 == 100:
                    runs[-1].end(notify=True)
                runs[-1].alive and runs[-1].advance()
            w.run(0, before, [m for m in range(330) if m % 110 <= 100 and m % 5 == 0])
            long = w.command('long', 'bash run_suite.sh', 'test')
            w.run(0, lambda m: long.run() if m == 330 else long.advance(), range(330, 462))
            return both(w, 'orden long ')
        self.assertEqual(self.replay(scenario), ([330 + 120], [330 + 130]))

    def server(self, w, until, script=None):
        w.command('web', 'npm run dev', ['node', 'vite']).run().listens(5173)
        return w.run(until, script)

    def test_r2_14_too_long(self):
        def scenario(w):
            self.server(w, 15)
            return answer(w, 'web', '--expect-min', '241'), answer(w, 'web', '--expect-min', '240')
        more, most = self.replay(scenario)
        self.assertTrue(refused(more), more)
        self.assertEqual(most[0], 0, most)

    def test_r6_7_more_than_the_most(self):
        def scenario(w):
            work = w.command('build', 'bash make_app.sh', 'build').run()
            w.run(30, lambda m: work.print(f'compiling step {m}/400'))
            return answer(w, 'build', '--expect-min', '121'), answer(w, 'build', '--expect-min', '120')
        more, most = self.replay(scenario)
        self.assertTrue(refused(more), more)
        self.assertEqual(most[0], 0, most)

    def test_r6_8_a_server_for_longer(self):
        def scenario(w):
            w.child = lambda _: answer(w, 'web', *(('--expect-min', '60') if w.minute == 15 else ()))
            self.server(w, 60)
            return (answer(w, 'web', '--expect-min', '90'), answer(w, 'web', '--expect-min', '90', by='cli-sup'),
                    w.run(0, None, range(61, 101)).told('supervisor'))
        own, other, told = self.replay(scenario)
        self.assertTrue(refused(own), own)
        self.assertEqual((other[0], told), (0, [100]), other)


class SessionTest(AttackBase):
    def test_r3_4_a_helper_and_its_command(self):
        def scenario(w):
            helper = w.helper('docs', 'escribir la guía')

            def script(minute):
                if minute == 2:
                    w.command('render', 'node render.js', ['node', 'render.js'], visible=False, thread=helper).run()
            w.run(17, script)
            return [text for m, who, text in w.log if m == 17 and who == 'session']
        told = self.replay(scenario)
        self.assertEqual(len(told), 1)
        helper, command = told[0].index('ayudante docs «'), told[0].index('node render.js')
        self.assertIn('17 min', told[0][helper:command] if helper < command else told[0][helper:])
        self.assertIn('15 min', told[0][command:] if helper < command else told[0][command:helper])

    def test_r3_6_it_advances(self):
        def scenario(w):
            helper = w.helper('docs', 'escribir la guía')
            answers(w)
            return both(w.run(44, lambda m: writes(w, helper, m)))
        self.assertEqual(self.replay(scenario), ([15, 30], []))

    def test_r4_7_nothing_to_measure(self):
        def scenario(w, prints):
            work = w.command('piece', 'python3 crawl.py').run()
            w.run(15, lambda m: prints and work.print('step 3/90'))
            return w.text('session', 15)
        never, once = self.replay(scenario, False), self.replay(scenario, True)
        self.assertIn('no puede medir su avance', never)
        self.assertNotIn('sin ningún avance', never)
        self.assertNotIn('no puede medir su avance', once)

    def test_r5_5_no_process_left(self):
        def scenario(w):
            work = w.command('piece', 'python3 crawl.py').run()
            answers(w)
            w.run(15, lambda m: m == 5 and work.rest())
            return verdicts(w), w.answered[0][3]
        given, why = self.replay(scenario)
        self.assertEqual(given, [(15, False)])
        self.assertIn('procesos ya no existen', why)

    def test_r9_7_nobody_answers(self):
        def scenario(w):
            helper = w.helper('docs', 'escribir la guía')

            def script(minute):
                writes(w, helper, minute)
                if minute == 42:
                    answer(w, 'docs')
            w.run(60, script)
            return w.done[0][2], heard(w, 'supervisor')
        self.assertEqual(self.replay(scenario), (0, [25, 40]))

    def test_r9_8_what_launched_it_is_gone(self):
        def scenario(w, ends):
            w.detached('d1', ['node', 'capture.js'], queued=True)
            w.run(25, lambda m: ends and m == 20 and w.die())
            return w.text('supervisor', 25)
        self.assertIn('la sesión que lo lanzó ya no está', self.replay(scenario, True))
        self.assertNotIn('ya no está', self.replay(scenario, False))


class CaseTest(AttackBase):
    def open_case(self, w):
        work = w.command('a', 'node capture.js').run()
        w.run(17, lambda m: m == 16 and killed(work))

    def test_r7_11_a_sentence_for_anything(self):
        def scenario(w):
            self.open_case(w)
            return (w.case_exit('a', '--exit', 'not-needed', '--reason', 'ya no hace falta, todo está bien'),
                    w.case_exit('a', '--exit', 'not-needed', '--reason', 'ya no hace falta, todo está bien', by='cli-sup'),
                    'orden a' in w.gate())
        own, other, still = self.replay(scenario)
        self.assertTrue(refused(own) and refused(other), (own, other))
        self.assertTrue(still)

    def test_r7_12_nobody_above(self):
        def scenario(w):
            w.unsupervised()
            self.open_case(w)
            before = 'orden a' in w.gate()
            done = w.case_exit('a', '--exit', 'not-needed', '--reason', UNNEEDED)
            return before, done[0], 'orden a' in w.gate(), 'orden a' in w.listing()
        self.assertEqual(self.replay(scenario), (True, 0, False, False))
