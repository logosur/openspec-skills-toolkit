"""How the work of each kind ends, and what that leaves to be told: a detached job, a run in the cloud, a helper that somebody
stopped or woke again, and a clock that is not inherited. And what breaks in a look, which silences nothing else.
`test_background_replays` has the ends of the commands."""
import importlib
import json
import os
import types

from scripts.toolkit.tests.pieces.test_background_attacks import AttackBase, both
from scripts.toolkit.tests.pieces.test_background_replays import answer, killed, refused, sentence, writes
from scripts.toolkit.tests.pieces.test_supervisor_waits import RUN_ID

JOB = '20270101-090000-abcdef'


class JobEndTest(AttackBase):
    def end_of(self, how):
        def scenario(w):
            w.detached(JOB, ['node', 'capture.js'], kind='other')

            def script(minute):
                if minute == 17:
                    base = os.path.join(w.case.jobs, JOB)
                    with open(os.path.join(base, 'runner.json')) as fh:
                        w.remove(json.load(fh)['pid'])
                    if how != 'gone':
                        w.case.write(os.path.join(base, 'exit.json'), json.dumps({'code': how, 'ended': w.now}))
            w.run(18, script)
            return JOB in w.gate()
        return self.replay(scenario)

    def test_a_job_that_gave_its_result_owes_nothing(self):
        self.assertEqual([self.end_of(code) for code in (0, 1)], [False, False])

    def test_a_job_that_was_killed_or_whose_runner_is_gone_is_a_case(self):
        self.assertEqual([self.end_of(how) for how in (143, 'gone')], [True, True])


class RunEndTest(AttackBase):
    def end_of(self, state, **fields):
        def scenario(w):
            w.cloud('queued')

            def script(minute):
                if minute == 17:
                    w.cloud(state)
                    path = os.path.join(w.case.cloud_state_dir, f'{w.case.key}.json')
                    with open(path) as fh:
                        data = json.load(fh)
                    for record in data['runs'].values():
                        record.update(fields, finished=w.iso())
                    w.case.write(path, json.dumps(data))
            w.run(18, script)
            return 'cloud-tests request' in w.gate()
        return self.replay(scenario)

    def test_a_run_with_its_result_owes_nothing_whatever_it_says(self):
        self.assertEqual([self.end_of('done', result={'exit': code}) for code in (0, 1)], [False, False])

    def test_a_run_that_expired_is_a_case_and_one_of_an_old_commit_is_not(self):
        self.assertEqual([self.end_of('expired'), self.end_of('expired', expired_reason='outdated')], [True, False])


class HelperEndTest(AttackBase):
    def test_the_owner_stopped_it(self):
        def scenario(w, by_owner):
            helper = w.helper('docs', 'escribir la guía')

            def script(minute):
                if minute <= 17:
                    writes(w, helper, minute)
                if minute == 17:
                    w.meta(helper, stoppedByUser=True) if by_owner else w.provider_error(helper)
            w.run(18, script)
            return 'ayudante docs' in w.gate()
        self.assertEqual([self.replay(scenario, by_owner) for by_owner in (True, False)], [False, True])

    def test_one_woken_again_counts_from_then(self):
        def scenario(w):
            helper = w.helper('docs', 'escribir la guía')

            def script(minute):
                if minute == 60:
                    w.meta(helper, finished=False)
                    w.record(helper, 'user', 'Ahora la portada.', isMeta=True, origin={'kind': 'coordinator'})
                if minute < 10 or minute >= 60:
                    writes(w, helper, minute)
                elif minute == 10:
                    done = [{'type': 'text', 'text': 'La guía está escrita.'}]
                    w.record(helper, 'assistant', done, message={'role': 'assistant', 'content': done, 'stop_reason': 'end_turn'})
                    w.meta(helper, finished=True)
            w.run(80, script)
            return both(w, 'ayudante docs')
        self.assertEqual(self.replay(scenario), ([75], []))


class CommandEndTest(AttackBase):
    def test_the_owner_stopped_it(self):
        def scenario(w, whom):
            work = w.command('a', 'node capture.js').run()

            def script(minute):
                if minute == 17:
                    work.end()
                    w.record('cli-a', 'user', '<task-notification><task-id>a</task-id><status>killed</status>'
                                              f'<summary>Background command was stopped{whom}</summary></task-notification>')
            w.run(18, script)
            return 'orden a' in w.gate()
        self.assertEqual([self.replay(scenario, whom) for whom in (' by the user', '')], [False, True])

    def test_one_moved_to_the_background_is_not_asked_about_twice(self):
        def scenario(w):
            work = w.command('a', 'node capture.js', visible=False).run()

            def script(minute):
                if minute == 16:                        # the CLI gives it a name and a file of its own
                    work.visible = True
                    for pid in (work.shell, work.leaf):
                        work.link(pid)
            return both(w.run(29, script), 'node capture.js'), both(w.run(0, None, [30]), 'orden a')[0]
        self.assertEqual(self.replay(scenario), (([15], [25]), [30]))

    def test_a_helper_cut_with_its_session_is_owed_when_it_is_back(self):
        def scenario(w):
            helper, held = w.helper('docs', 'escribir la guía'), []

            def script(minute):
                if minute < 10:
                    writes(w, helper, minute)
                if minute == 10:
                    w.die()
                if minute == 12:
                    w.revive()
                    w.case.add_proc(w.cli['cli-a'], 1, ['claude'])      # a process that was not there before
                    held.append(w.gate())
            w.run(13, script)
            return 'ayudante docs' in held[0]
        self.assertTrue(self.replay(scenario))


class BrokenLookTest(AttackBase):
    def hang(self, w):
        w.unsupervised()
        w.timer = True
        return w.command('crawl', 'python3 crawl.py').run()

    def owner(self, w):
        return [m for m, who, _ in w.log if who == 'owner']

    def library(self, w, name):
        return importlib.import_module(f'{w.reviews.__package__}.bounded.{name}')

    def test_the_watchdog_goes_on_without_the_notice_of_the_owner(self):
        def scenario(w):
            self.library(w, 'owner').tell = lambda *a: 1 / 0
            code = w.cli_call('watchdog', '--notify')[0]
            with open(os.path.join(w.case.env['SUPERVISOR_LOCK_HOME'], 'hook-errors.log')) as fh:
                return code, 'bounded-owner' in fh.read()
        self.assertEqual(self.replay(scenario), (0, True))

    def test_a_project_that_may_be_paused_or_not_is_looked_at(self):
        def scenario(w, breaks):
            self.hang(w)
            owner = self.library(w, 'owner')
            owner.reviews = types.SimpleNamespace(kept_still=(lambda cwd: 1 / 0) if breaks else (lambda cwd: True))
            w.run(0, None, range(0, 200, 10))
            return self.owner(w)
        self.assertEqual([self.replay(scenario, breaks) for breaks in (True, False)], [[180], []])

    def test_what_was_told_is_forgotten_two_days_after_it_ends(self):
        def scenario(w):
            work, path = self.hang(w), os.path.join(w.case.env['SUPERVISOR_LOCK_HOME'], 'reviews', 'owner.json')

            def kept():
                with open(path) as fh:
                    return len(json.load(fh)['told'])
            w.run(0, None, range(0, 200, 10))
            work.end(notify=True)
            return [(w.run(0, None, [minute]), kept())[1] for minute in (200, 180 + 2870, 180 + 2880)]
        self.assertEqual(self.replay(scenario), [1, 1, 0])

    def test_the_sessions_that_are_closed_cannot_be_looked_at(self):
        def scenario(w):
            w.command('crawl', 'python3 crawl.py').run()
            self.library(w, 'engine').left_behind = lambda *a: 1 / 0
            w.run(40)
            return w.told('supervisor', 'sesiones cerradas')[:1], bool(w.told('supervisor', 'orden crawl'))
        told, rest = self.replay(scenario)
        self.assertEqual(len(told), 1)
        self.assertTrue(rest)


class WatcherGoneTest(AttackBase):
    def test_a_turn_with_live_work_and_nobody_to_wake_it_is_held_and_not_for_ever(self):
        def scenario(w, alive):
            w.command('a', 'node capture.js').run()
            w.watcher(alive)
            w.run(3)
            return ['nada te despertará' in w.gate(tasks=[{'status': 'running'}]) for _ in range(6)]
        self.assertEqual(self.replay(scenario, True), [False] * 6)
        held = self.replay(scenario, False)
        self.assertTrue(held[0])
        self.assertFalse(held[-1])


class ClockLeftTest(AttackBase):
    def test_what_gave_nothing_passes_its_minutes_only_to_what_comes_soon(self):
        def scenario(w, again):
            def script(minute):
                if minute == 0:
                    w.first = w.command('a', 'python3 poll.py').run()
                elif minute == 10:
                    w.first.end(notify=True, said='')
                elif minute == again:
                    w.command('b', 'python3 poll.py').run()
            w.run(50, script)
            return both(w, 'orden b')[0][:1]
        self.assertEqual([self.replay(scenario, again) for again in (12, 30)], [[17], [45]])


class ThirdTryTest(AttackBase):
    def test_after_three_cuts_only_its_supervisor_gives_more_time_and_once(self):
        def scenario(w):
            def script(minute):
                if minute in (0, 20, 40, 60):
                    w.last = w.command(f'n{minute}', 'bash make_app.sh', 'build').run()
                elif minute in (16, 36, 56):
                    killed(w.last)
                elif minute > 60:
                    w.last.print(f'compiling step {minute}/400')
            w.run(70, script)
            return (answer(w, 'n60', '--expect-min', '75'), answer(w, 'n60', '--expect-min', '75', by='cli-sup'),
                    answer(w, 'n60', '--expect-min', '76', by='cli-sup'))
        own, above, again = self.replay(scenario)
        self.assertTrue(refused(own), own)
        self.assertEqual(above[0], 0, above)
        self.assertTrue(refused(again), again)


class RefusedAnswerTest(AttackBase):
    def test_an_answer_that_does_not_hold_together_is_not_taken(self):
        def scenario(w):
            work = w.command('a', 'bash make_app.sh', 'build').run()
            w.run(20, lambda minute: work.print(f'compiling step {minute}/400'))
            said = {'parts': w.cli_call('review', '--session', 'cli-a', '--dir', w.case.repo_dir, '--task', 'a', '--doing',
                                        'compila el paso veinte de la aplicación'),
                    'ordered': w.review('a', *sentence(50), 'correcto', 'cli-a', 'no'),
                    'way out': answer(w, 'a', '--exit', 'not-needed', '--reason', 'ya no hace falta', verdict='atascada'),
                    'unknown': answer(w, 'other')}
            return {name: (code, text) for name, (code, text) in said.items()}
        said = self.replay(scenario)
        for name, code, words in (('parts', 2, 'faltan datos'), ('ordered', 2, 'no puede ser «correcto»'),
                                  ('way out', 2, 'solo vale para una tarea cortada'), ('unknown', 1, 'no es una tarea viva')):
            with self.subTest(name):
                self.assertEqual(said[name][0], code, said[name])
                self.assertIn(words, said[name][1])

    def test_past_its_limit_it_gives_an_hour_that_is_to_come(self):
        def scenario(w):
            w.accounts = False
            helper = w.helper('a', 'escribir la guía')
            w.run(31, lambda minute: writes(w, helper, minute))
            why = ('--produced', 'nada nuevo desde que empezó la descarga', '--time-in', 'espera la respuesta del servidor de datos')
            return [answer(w, 'a', *why, *hour) for hour in ((), ('--until', 'tarde'), ('--until', w.case_time(50)))]
        without, wrong, _ = self.replay(scenario)
        self.assertIn('falta a qué hora acaba', without[1])
        self.assertIn('no es una hora que esté por venir', wrong[1])

    def test_a_way_out_through_a_run_that_is_over(self):
        def scenario(w, later):
            w.cloud('queued')
            job = w.command('piece', 'bash a.sh', 'test').queue(2)
            w.run(16)
            if not later:
                w.cloud('done')
            code = w.exit_queue(job, 'cloud', 'la misma suite está pedida en la nube para este commit', '--run', RUN_ID)[0]
            held = [bool(self.exit_of(w, job))]
            w.cloud('done')
            return code, held + [bool(self.exit_of(w, job))]
        self.assertEqual(self.replay(scenario, True), (0, [True, False]))
        self.assertEqual(self.replay(scenario, False), (2, [False, False]))

    def exit_of(self, w, job):
        from supervisor import fairness
        return fairness.valid_record(w.case.key, 'exits', str(job.inner), w.now)


class SilenceTest(AttackBase):
    def test_a_helper_that_was_asked_about_is_not_told_as_silent_too(self):
        def scenario(w):
            helper = w.helper('docs', 'escribir la guía')
            held = {}
            for minute in range(0, 41):
                w.run(0, None, [minute])
                held[minute] = w.reviews.covers('cli-a', os.path.basename(helper), w.now)
            return [held[minute] for minute in (14, 16, 29)], w.reviews.covers('cli-a', 'agent-other', w.now)
        self.assertEqual(self.replay(scenario), ([False, True, True], False))


class WaitingForTest(AttackBase):
    def test_a_command_that_waits_for_a_run_has_its_time_while_the_run_executes(self):
        def scenario(w, state):
            w.cloud(state, requester='cli-b')
            w.command('a', f'until cloud-tests status {RUN_ID} | grep -q done; do sleep 60; done; python3 collect.py', ['sleep', '60']).run()
            w.run(20)
            return w.told('session', 'orden a')
        self.assertEqual([self.replay(scenario, state) for state in ('sent', 'queued')], [[], [15]])

    def test_a_wait_for_a_run_that_ended_is_a_command_fifteen_minutes_later(self):
        def scenario(w):
            w.cloud('queued', requester='cli-b')
            w.command('a', f'~/.claude/scripts/cloud-tests wait {RUN_ID} --timeout 7200').run()

            def script(minute):
                if minute == 10:
                    w.cloud('done', requester='cli-b')
                    path = os.path.join(w.case.cloud_state_dir, f'{w.case.key}.json')
                    with open(path) as fh:
                        data = json.load(fh)
                    data['runs'][RUN_ID]['finished'] = w.iso()
                    w.case.write(path, json.dumps(data))
            w.run(40, script)
            return w.told('session', 'orden a')
        self.assertEqual(self.replay(scenario), [25, 40])

    def test_works_that_get_to_their_limit_in_the_same_queue_go_in_one_line(self):
        def scenario(w):
            w.command('first', 'bash a.sh', 'test').queue(1)
            w.run(56, lambda minute: w.command('second', 'bash b.sh', 'test').queue(2) if minute == 10 else None)
            return [(m, 'first' in t, 'second' in t) for m, who, t in w.log if who == 'supervisor']
        self.assertEqual(self.replay(scenario), [(25, True, False), (40, True, True), (55, True, True)])

    def test_a_command_that_waits_for_the_output_of_a_test_has_its_time(self):
        def scenario(w, argv):
            suite, log = w.pid(), os.path.join(w.case.tmp, 'suite.log')
            w.case.write(log, '')
            w.case.add_proc(suite, 1, argv, age=0, cwd=w.case.repo_dir, fds=[log])
            w.command('a', f'until grep -q passed {log}; do sleep 60; done; python3 collect.py', ['sleep', '60']).run()
            w.run(20)
            return w.told('session', 'orden a')
        self.assertEqual([self.replay(scenario, argv) for argv in (['python3', '-m', 'pytest', 'tests'], ['node', 'capture.js'])],
                         [[], [15]])


class LeftTest(AttackBase):
    def test_a_loose_process_that_is_gone_leaves_no_case(self):
        def scenario(w):
            pid = w.loose(['python3', 'left_behind.py'], exe='/usr/bin/python3')
            w.run(18, lambda minute: w.remove(pid) if minute == 17 else None)
            return 'left_behind' in w.gate(), 'left_behind' in w.listing()
        self.assertEqual(self.replay(scenario), (False, False))

    def test_what_gave_its_result_replaces_what_was_cut(self):
        def scenario(w):
            first = w.command('a', 'node capture.js').run()

            def script(minute):
                if minute == 17:
                    killed(first)
                if minute == 18:
                    w.second = w.command('b', 'bash make_other.sh', 'build').run()
                if minute == 19:
                    w.second.end(notify=True)
            w.run(20, script)
            return 'orden a' in w.gate(), w.case_exit('a', '--exit', 'replaced', '--by', 'b')[0], 'orden a' in w.gate()
        self.assertEqual(self.replay(scenario), (True, 0, False))
