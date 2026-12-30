"""The limits of background work, case by case, on the simulated machine of `background_world`. The combinations of
type, state and reviewer are in test_background_matrix.py; here is what depends on a history: queues that start, answers
that expire, actions nobody carried out, restarts, and everything that has to stay quiet."""
import unittest
import hashlib
import json
import os
import subprocess

from scripts.toolkit.tests.pieces.background_world import WORDS, simulate
from scripts.toolkit.tests.pieces.test_supervisor_stalls import StallBase
from scripts.toolkit.tests.pieces.test_supervisor_waits import RUN_ID

DOING, DID = 'recorre las fichas del catálogo de otoño', 'leí su registro y la última ficha es {}'


def ok(w, *extra, task='piece', verdict='correcto', word=None, session='cli-a'):
    """A review with a new concrete sentence."""
    word = word or WORDS[w.minute % len(WORDS)]
    return w.review(task, f'{DOING}, ficha {word}', DID.format(word), verdict, session, 'yes', *extra)


def who(log, *parties):
    return [(m, p) for m, p, _ in log if not parties or p in parties]


raise unittest.SkipTest('written for the whole design; what is not in test_background_replays waits for the audit')


class CaseBase(StallBase):
    def sim(self, scenario, *args):
        return simulate(self, scenario, *args)


class CheckedAgainstTheMachineTest(CaseBase):
    """What a review may not say, whatever its words."""

    def refused(self, step, *extra, verdict='correcto', worker='plain', at=15):
        def scenario(w):
            work = w.command('piece', 'python3 crawl.py --all', worker).run()
            out = []

            def script(minute):
                step(work, minute)
                if minute == at:
                    out.extend(ok(w, *extra, verdict=verdict))
            w.child_awake = w.sup_awake = False
            w.run(at, script)
            return out, w.tasks()
        (code, text), rows = self.sim(scenario)
        self.assertEqual(code, 2, text)
        self.assertEqual([r['checks'] for r in rows], [[]], 'a refused review left a trace of a check')
        return text

    def test_running_without_output_nor_cpu(self):
        self.assertIn('ni salida nueva ni CPU', self.refused(lambda work, m: None))

    def test_the_same_line_with_another_number(self):
        self.assertIn('bucle', self.refused(lambda work, m: (work.print(f'waiting for page {m}'), work.burn(9))))

    def test_a_command_whose_process_is_dead(self):
        self.assertIn('muerta', self.refused(lambda work, m: work.rest() if m == 3 else None))

    def test_a_finding_without_an_action(self):
        self.assertIn('--action', self.refused(lambda work, m: work.advance(), verdict='atascada'))

    def test_an_action_that_does_not_exist_for_the_tool(self):
        text = self.refused(lambda work, m: None, '--action', 'cloud', '--run', RUN_ID, verdict='atascada')
        self.assertIn(RUN_ID, text)

    def test_a_wait_in_a_queue_needs_its_estimated_start(self):
        def scenario(w):
            w.command('piece', 'bash a.sh', 'test').queue(2)
            w.child_awake = False
            w.run(15)
            until = w.case_time(25)
            return (ok(w, '--action', 'wait', '--until', until), ok(w, '--action', 'wait', '--until', w.case_time(80),
                    '--start', w.case_time(60)), ok(w, '--action', 'wait', '--until', until, '--start', w.case_time(24)))
        without, far, good = self.sim(scenario)
        self.assertEqual((without[0], far[0], good[0]), (2, 2, 0), (without, far, good))
        self.assertIn('--start', without[1])

    def test_the_activity_of_the_tool_is_shown_as_unknown_not_as_health(self):
        def scenario(w):
            work = w.command('piece', 'python3 crawl.py | tail -5', visible=False).run()
            w.child_awake = False
            w.run(16, lambda m: work.burn(20))
            return w.tasks()
        row, = self.sim(scenario)
        self.assertEqual((row['progress'], row['state'], row['due']), ('unknown', 'running', True), row)


class ActionsTest(CaseBase):
    """An action counts when it was carried out."""

    def test_stopped_only_on_paper(self):
        def scenario(w):
            w.command('piece', 'python3 crawl.py').run()
            w.child = lambda _: ok(w, '--action', 'stopped', verdict='atascada') if w.minute == 15 else None
            w.run(31)
            return w.log, w.done, w.tasks()
        log, done, rows = self.sim(scenario)
        self.assertEqual(done[0][2], 0, done)
        self.assertEqual(who(log), [(15, 'session'), (20, 'session'), (30, 'supervisor')])
        self.assertIn('no se ha cumplido', log[1][2])
        self.assertEqual([c['action'] for c in rows[0]['checks']], ['stopped'])

    def test_really_stopped(self):
        def scenario(w):
            work = w.command('piece', 'python3 crawl.py').run()

            def child(_):
                ok(w, '--action', 'stopped', verdict='atascada')
                w.later = w.minute + 2
            w.child, w.later = child, None
            w.run(75, lambda m: work.end(notify=True) if m == w.later else None)
            return w.log
        self.assertEqual(who(self.sim(scenario)), [(15, 'session')])

    def test_the_cut_off_passes_and_cannot_be_renewed(self):
        def scenario(w):
            w.command('piece', 'bash a.sh', 'test').queue(2)
            w.child = lambda _: ok(w, '--action', 'wait', '--until', w.case_time(w.minute + 10), '--start',
                                   w.case_time(w.minute + 8))
            w.call('cli-a', 'Read', {'file_path': '/x'}, None)             # its turn goes on
            w.run(31)
            return w.log, w.done
        log, done = self.sim(scenario)
        self.assertEqual([(m, code) for m, _, code, _ in done], [(15, 0), (25, 2)], done)
        self.assertEqual(who(log), [(15, 'session'), (25, 'session'), (30, 'supervisor')])

    def test_the_same_reason_twice(self):
        def scenario(w):
            w.command('piece', 'bash a.sh', 'test').queue(2)
            helper, out = w.helper('docs', 'escribir la guía'), []
            w.child_awake = w.sup_awake = False

            def script(minute):
                w.call(helper, 'Write', {'file_path': f'/x/{WORDS[minute]}.md'})
                if minute in (15, 30, 31):
                    reason = 'el ayudante escribe la guía de estilo mientras tanto' if minute < 31 else \
                        'queda la portada del manual, que escribe el mismo ayudante'
                    out.append(ok(w, '--action', 'other-work', '--until', w.case_time(minute + 14), '--reason', reason)[0])
            w.run(31, script)
            return out
        self.assertEqual(self.sim(scenario), [0, 2, 0])

    def test_after_two_void_decisions_a_new_one_does_not_hold_back_the_owner(self):
        def scenario(w):
            w.command('piece', 'python3 crawl.py').run()
            w.child_awake = False
            w.run(69, lambda m: w.act('piece', 'redirected', f'he pedido a la sesión que cambie la ficha {WORDS[m]} ahora')
                  if m in (31, 44, 57) else None)
            return w.log, w.done
        log, done = self.sim(scenario)
        self.assertEqual([code for *_, code, _ in done], [0, 0, 0], done)
        self.assertEqual([m for m, p, _ in log if p == 'owner'], [60])

    def test_a_documented_duration_moves_the_audit_and_never_removes_it(self):
        def scenario(w, minutes, source):
            work = w.command('piece', 'bash run_suite.sh', 'test').run()
            w.child = lambda _: ok(w, '--expect-min', str(minutes), '--source', source) if w.minute == 30 else None
            w.run(min(minutes, 125), lambda m: work.advance())
            return [m for m, p, _ in w.log if p == 'session'], w.done
        path = os.path.join(self.repo_dir, 'docs/times.md')
        self.write(path, '- run_suite.sh takes about 70 minutes on this machine\n- run_suite.sh with video: 400 minutes\n')
        self.assertEqual(self.sim(scenario, 70, 'docs/times.md')[1][0][2], 2)          # not committed: it proves nothing
        subprocess.run(['git', 'add', '-A'], cwd=self.repo_dir, check=True, env=self.env)
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'd'], cwd=self.repo_dir,
                       check=True, env=self.env)
        self.assertEqual(self.sim(scenario, 70, 'docs/times.md')[0], [30, 70])
        self.assertEqual(self.sim(scenario, 90, 'docs/times.md')[1][0][2], 2)          # another number
        self.assertEqual(self.sim(scenario, 400, 'docs/times.md')[0], [30, 120])       # the cap


class OtherWorkTest(CaseBase):
    """«I do other work meanwhile» is believed while somebody works."""

    def scenario(self, w, works, by='session'):
        job = w.command('piece', 'bash a.sh', 'test').queue(2)
        helper = w.helper('docs', 'escribir la guía') if works else None
        reason = 'el ayudante escribe la guía de estilo mientras espera'

        def child(_):
            if by == 'session' and w.minute == 15:
                ok(w, '--action', 'other-work', '--until', w.case_time(60), '--reason', reason)
        w.child = child
        if by == 'queue-exit':
            w.sup = lambda _: w.minute == 20 and w.done.append((w.minute, 'exit') + w.cli_call(
                'queue-exit', '--session', 'local_sup', '--dir', w.case.repo_dir, '--job', str(job.inner), '--exit',
                'other-work', '--reason', reason))
        w.say('cli-a', 'espero')

        def script(minute):
            if works:
                w.call(helper, 'Write', {'file_path': f'/x/{WORDS[minute]}.md'})
        w.run(61, script)
        rows = [r for r in w.tasks() if r['task'] == 'piece']
        return w.log, w.done, rows

    def test_nobody_works(self):
        log, done, _ = self.sim(self.scenario, False)
        self.assertEqual(done[0][2], 0, done)
        self.assertEqual([m for m, p, _ in log if p == 'supervisor'][0], 20)
        self.assertEqual([m for m, p, _ in log if p == 'owner'], [60])

    def test_somebody_works_until_the_cut_off(self):
        log, done, rows = self.sim(self.scenario, True)
        piece = [(m, p) for m, p, t in log if ' piece' in t and p != 'owner']
        self.assertEqual(piece, [(15, 'session'), (60, 'session')], [x for x in log])
        self.assertEqual(rows[0]['age_min'], 61)

    def test_the_answer_of_a_supervisor_is_checked_too(self):
        log, done, _ = self.sim(self.scenario, False, 'queue-exit')
        self.assertEqual([d[2] for d in done], [0], done)
        self.assertEqual([m for m, p, _ in log if p == 'supervisor'][:3], [20, 35, 50])


class QueueCasesTest(CaseBase):
    def test_queued_fourteen_minutes_then_the_test_starts(self):
        def scenario(w):
            work = w.command('piece', 'bash a.sh', 'test').queue(2)
            w.say('cli-a', 'espero')
            w.run(16, lambda m: work.run() if m == 14 else m > 14 and work.advance())
            row, = w.tasks()
            w.run(43, lambda m: work.advance(), range(17, 44))
            return w.log, row
        log, row = self.sim(scenario)
        self.assertEqual((log, row['age_min'], row['state']), ([], 16, 'testing'))

    def test_queued_forty_minutes_without_a_decision_then_it_starts(self):
        def scenario(w):
            work = w.command('piece', 'bash a.sh', 'test').queue(2)
            w.say('cli-a', 'espero')
            w.run(69, lambda m: work.run() if m == 40 else m > 40 and work.advance())
            return w.log, w.tasks()
        log, (row,) = self.sim(scenario)
        self.assertEqual(who(log), [(15, 'session'), (20, 'supervisor'), (35, 'supervisor')])
        self.assertEqual({x['who'] for x in row['missed']}, {'session', 'supervisor'}, row)

    def test_requeued_at_minute_fourteen(self):
        def scenario(w):
            work = [w.command('one', 'bash a.sh', 'test').queue(2)]
            w.child_awake = True

            def script(minute):
                if minute == 14:
                    work[0].end(notify=True, code=143)
                    work.append(w.command('two', 'bash a.sh', 'test').queue(5))
            w.run(15, script)
            return w.log, w.tasks()
        log, rows = self.sim(scenario)
        self.assertEqual(who(log), [(15, 'session')])
        self.assertEqual([(r['task'], r['age_min']) for r in rows if r['alive']], [('two', 15)])

    def test_requeued_after_half_an_hour_of_other_work(self):
        def scenario(w):
            first = w.command('one', 'bash a.sh', 'test').queue(2)
            w.sup_awake = False

            def script(minute):
                if minute == 10:
                    first.end(notify=True, code=143)
                if 10 < minute < 40:
                    w.call('cli-a', 'Edit', {'file_path': '/x/a.py'})
                if minute == 40:
                    w.command('two', 'bash a.sh', 'test').queue(5)
            w.run(41, script)
            return [(r['task'], r['age_min']) for r in w.tasks() if r['alive']], w.log
        rows, log = self.sim(scenario)
        self.assertEqual((rows, who(log)), ([('two', 41)], [(40, 'session')]))

    def test_the_holder_is_dead(self):
        def scenario(w):
            w.command('piece', 'bash a.sh', 'test').queue(1)
            w.remove(7)
            w.child_awake = False
            w.say('cli-a', 'espero')
            w.run(20)
            return w.log, ok(w, '--action', 'wait', '--until', w.case_time(30), '--start', w.case_time(29))
        log, (code, text) = self.sim(scenario)
        self.assertIn('cola está rota', log[0][2])
        self.assertEqual(code, 2)
        self.assertIn('rota', text)

    def test_one_line_for_a_job_that_two_detectors_see(self):
        def scenario(w):
            job = w.command('piece', 'bash a.sh', 'test').queue(1)
            w.say('cli-a', 'espero')
            w.child_awake = False
            w.run(25)
            from supervisor import machine_queue
            return w.log, job.inner, machine_queue.heavy_events(w.project, w.heavy(), w.now)
        log, pid, lines = self.sim(scenario)
        self.assertEqual(who(log), [(20, 'supervisor')])
        self.assertEqual([l for l in lines if str(pid) in l], [])


class TestsAndBuildsTest(CaseBase):
    def run_suite(self, w, until, advance, worker='test', took=None, answers=True, command='bash run_suite.sh'):
        if took:
            w.took(took)
        work = w.command('piece', command, worker).queue(1).run()
        w.child = (lambda _: ok(w)) if answers else None
        w.run(until, lambda m: advance(m) and work.advance())
        return w.log, w.done

    def test_a_suite_of_25_minutes_within_its_usual_time(self):
        self.assertEqual(self.sim(self.run_suite, 25, lambda m: True, 'test', 20), ([], []))

    def test_a_build_of_55_minutes_audited_at_30(self):
        log, done = self.sim(self.run_suite, 59, lambda m: True, 'build')
        self.assertEqual((who(log), [d[2] for d in done]), ([(30, 'session')], [0]))

    def test_the_audit_says_how_long_it_usually_takes(self):
        log, _ = self.sim(self.run_suite, 30, lambda m: True, 'test', 20)
        self.assertIn('suele durar 20 min', log[0][2])

    def test_three_minutes_became_fifteen(self):
        log, _ = self.sim(self.run_suite, 15, lambda m: True, 'test', 3)
        self.assertEqual(who(log), [(15, 'session')])
        log, _ = self.sim(self.run_suite, 29, lambda m: True, 'test', 16)      # not yet twice as long
        self.assertEqual(log, [])

    def test_a_suite_stuck_since_minute_fifteen_names_its_last_line(self):
        log, _ = self.sim(self.run_suite, 45, lambda m: m <= 15, 'test', None, False)
        self.assertEqual(who(log), [(30, 'session'), (45, 'supervisor')])
        self.assertIn('PASS ', log[0][2])

    def test_a_build_that_waits_for_a_lock(self):
        log, _ = self.sim(self.run_suite, 40, lambda m: m <= 5, 'build', None, False)
        self.assertEqual(who(log), [(20, 'session'), (35, 'supervisor')])

    def test_the_build_ended_and_the_job_went_on(self):
        def scenario(w):
            work = w.command('piece', 'bash all.sh', 'build').run()

            def script(minute):
                if minute == 12:
                    w.remove(work.leaf)
                    work.run(['node', 'capture.js'])
                work.advance()
            w.run(16, script)
            return w.log
        self.assertEqual(who(self.sim(scenario)), [(15, 'session')])

    def test_a_name_gives_nothing(self):
        def scenario(w):
            w.command('piece', 'bash run_all_tests.sh', ['sleep', '9000']).run()
            w.run(15)
            return w.log
        self.assertEqual(who(self.sim(scenario)), [(15, 'session')])


class SeveralTasksTest(CaseBase):
    def test_ten_at_once_and_a_record_for_one(self):
        def scenario(w):
            works = [w.command(f'piece-{x}', f'python3 crawl.py --part {x}').run() for x in 'abcdefghij']
            w.child = lambda _: ok(w, task='piece-c')
            w.sup_awake = True
            w.run(30, lambda m: [x.advance() for x in works])
            return w.log, [r['task'] for r in w.tasks() if r['due']]
        log, due = self.sim(scenario)
        self.assertEqual(who(log)[0], (15, 'session'))
        for x in 'abcdefghij':
            self.assertIn(f'piece-{x}', log[0][2])
        late, = [t for m, p, t in log if p == 'supervisor']
        self.assertNotIn('piece-c', late)
        self.assertEqual(late.count('piece-'), 9)
        self.assertEqual(len(due), 10)

    def test_one_hangs_among_others_that_end(self):
        def scenario(w):
            w.command('hung', 'python3 crawl.py --slow').run()
            short = []

            def script(minute):
                if minute % 5 == 0:
                    if short:
                        short.pop().end(notify=True)
                    short.append(w.command(f'quick{minute}', f'python3 step_{WORDS[minute]}.py').run())
                w.call('cli-a', 'Edit', {'file_path': '/x/a.py'})
            w.run(16, script)
            return w.log
        (minute, party, text), = self.sim(scenario)
        self.assertEqual((minute, party), (15, 'session'))
        self.assertIn('hung', text)
        self.assertNotIn('quick', text)

    def test_a_command_that_hangs_inside_a_reviewed_helper(self):
        def scenario(w):
            helper = w.helper('piece', 'preparar fichas')
            w.child = lambda _: ok(w) if w.minute == 15 else None

            def script(minute):
                if minute < 20:
                    w.call(helper, 'Write', {'file_path': f'/x/{WORDS[minute]}.py'})
                if minute == 20:
                    w.command('inner', 'python3 build_index.py --all', visible=False, thread=helper).run()
            w.run(36, script)
            return w.log
        log = self.sim(scenario)
        self.assertEqual([m for m, p, _ in log if p == 'session'], [15, 35] if len(log) > 1 else [15])
        self.assertIn('build_index.py', log[-1][2])


class LostWorkTest(CaseBase):
    def test_it_failed_and_the_session_did_not_react(self):
        def scenario(w):
            work = w.command('piece', 'python3 crawl.py').run()
            w.say('cli-a', 'espero')
            w.run(36, lambda m: work.end() if m == 4 else None)
            return w.log
        log = self.sim(scenario)
        self.assertEqual(who(log), [(19, 'session'), (34, 'supervisor')])
        self.assertIn('terminó', log[0][2])

    def test_it_ended_and_the_session_went_on(self):
        def scenario(w):
            work = w.command('piece', 'python3 crawl.py').run()

            def script(minute):
                if minute == 4:
                    work.end(notify=True)
                    w.record('cli-a', 'user', 'aviso')
                    w.say('cli-a', 'recogido')
            w.run(70, script)
            return w.log
        self.assertEqual(self.sim(scenario), [])

    def test_a_process_that_outlived_its_session(self):
        def scenario(w):
            work = w.command('piece', 'python3 crawl.py').run()

            def script(minute):
                if minute == 5:
                    w.reparent(work.shell, 1)
                    w.remove(w.cli['cli-a'])
                    os.unlink(os.path.join(w.case.cli, f'{w.case.cli_pid}.json'))
            w.run(31, script)
            return w.log, w.tasks('--all')
        log, rows = self.sim(scenario)
        self.assertEqual([p for _, p in who(log)][:1], ['supervisor'])
        self.assertLessEqual(log[0][0], 30)
        self.assertIn('huérfana', log[0][2])
        self.assertEqual([(r['session'], r['state']) for r in rows if r['alive']], [('local_a', 'orphan')])

    def test_the_machine_slept_for_an_hour(self):
        def scenario(w):
            w.command('piece', 'python3 crawl.py').run()
            w.run(65, None, [0, 5, 65])
            return w.log, w.tasks()
        log, (row,) = self.sim(scenario)
        self.assertEqual((log[0][:2], row['age_min']), ((65, 'session'), 65))


class QuietTest(CaseBase):
    """A control that makes noise gets switched off."""

    def test_ten_quick_runs_of_the_tests_with_edits_in_between(self):
        def scenario(w):
            runs = []

            def script(minute):
                if minute % 6 == 0:
                    w.call('cli-a', 'Edit', {'file_path': '/x/a.py'})
                    runs.append(w.command(f'run{minute}', 'bash run_suite.sh', 'test').run())
                elif minute % 6 == 2:
                    runs.pop().end(notify=True, code=1)
            w.run(60, script)
            return w.log
        self.assertEqual(self.sim(scenario), [])

    def test_the_same_failure_again_without_a_change(self):
        def scenario(w):
            runs = []

            def script(minute):
                if minute % 4 == 0:
                    if runs:
                        runs.pop().end(notify=True, code=1)
                    runs.append(w.command(f'run{minute}', 'python3 crawl.py --all').run())
            w.run(16, script)
            return w.log
        self.assertEqual(who(self.sim(scenario)), [(15, 'session')])

    def test_short_work_services_and_other_projects(self):
        def scenario(w):
            w.command('server', 'npm run dev', ['node', 'vite']).run()
            w.command('avd', "heavy-job hold --kind emulator --label avd -- sleep 9000", ['sleep', '9000']).run()
            w.case.add_proc(777, 1, ['claude'], age=9000)
            w.case.write(os.path.join(w.case.cli, '777.json'), json.dumps(
                {'pid': os.getpid(), 'sessionId': 'cli-x', 'hostSessionId': 'local_x', 'cwd': '/elsewhere'}))
            short = []

            def script(minute):
                if minute % 10 == 0:
                    short.append(w.command(f's{minute}', f'python3 step_{WORDS[minute % 90]}.py').run())
                if minute % 10 == 9:
                    short.pop().end(notify=True)
            w.run(180, script)
            return w.log, {r['task']: r['state'] for r in w.tasks() if r['alive']}
        log, states = self.sim(scenario)
        self.assertEqual(log, [])
        self.assertEqual((states['server'], states['avd']), ('service', 'service'))

    def test_a_supervisor_asleep_with_nothing_due(self):
        self.assertEqual(self.sim(lambda w: w.run(90).log), [])

    def nobody(self, prepare, until=75):
        def scenario(w):
            w.command('piece', 'python3 crawl.py').run()
            prepare(w)
            w.run(until)
            return w.log
        return self.sim(scenario)

    def test_paused_and_switched_off(self):
        def paused(w):
            w.case.write(os.path.join(w.case.env['PROJECT_PAUSE_HOME'], 'demo.json'),
                         json.dumps({'key': 'demo', 'checkout': os.path.realpath(w.case.repo_dir)}))
            w.child_awake = w.sup_awake = False                 # their watchers sleep: the machine's one still runs
        self.assertEqual(self.nobody(paused), [])
        self.write(os.path.join(self.env['CLAUDE_TOOLKIT_CONFIG_DIR'], 'supervision.json'), '{"task_review_min": 0}')
        self.assertEqual(self.nobody(lambda w: setattr(w, 'child_awake', False)), [])

    def test_a_session_the_owner_drives(self):
        def scenario(w):
            w.command('piece', 'python3 crawl.py').run()
            w.rows[0]['transcript'] = w.transcript('cli-a')
            w.run(75, lambda m: m % 5 == 0 and w.record('cli-a', 'user', 'sigue con eso', origin={'kind': 'human'}))
            return w.log, w.tasks()
        log, rows = self.sim(scenario)
        self.assertEqual({p for _, p in who(log)}, {'session'})
        self.assertEqual(rows[0]['age_min'], 75)


class MachineRoundTest(CaseBase):
    """The look that depends on no session."""

    def test_everybody_is_dead(self):
        def scenario(w):
            w.command('piece', 'bash a.sh', 'test').queue(2)
            w.child_awake = w.sup_awake = False
            w.say('cli-a', 'espero')
            w.run(130)
            return w.log
        log = self.sim(scenario)
        self.assertEqual(who(log), [(60, 'owner')])
        text = log[0][2]
        for word in ('demo', 'Capturas', 'bash a.sh'):
            self.assertIn(word, text)
        self.assertRegex(text, r'desde las \d\d:\d\d')

    def test_solved_in_time(self):
        def scenario(w):
            work = w.command('piece', 'python3 crawl.py').run()
            w.run(90, lambda m: work.end(notify=True) if m == 35 else None)
            return w.log
        self.assertEqual([p for _, p in who(self.sim(scenario), 'owner')], [])

    def test_at_most_three_notices_and_an_error_stops_nothing(self):
        def scenario(w):
            for x in 'abcde':
                w.command(f'piece-{x}', f'python3 crawl.py --part {x}').run()
            w.child_awake = w.sup_awake = False
            w.case.write(os.path.join(w.case.cli, 'bad.json'), json.dumps(
                {'pid': os.getpid(), 'sessionId': 7, 'hostSessionId': None, 'cwd': None}))
            w.run(70, None, [0, 60, 70])
            return w.log
        self.assertEqual([m for m, _ in who(self.sim(scenario))], [60] * 3 + [70] * 2)

    def test_a_task_of_the_supervisor_shows_its_missed_check(self):
        def scenario(w):
            w.command('piece', 'python3 crawl.py', session='cli-sup').run()
            w.child_awake = w.sup_awake = False
            w.run(40)
            return w.tasks('--all')
        row, = self.sim(scenario)
        self.assertEqual((row['session'], [x['who'] for x in row['missed']]), ('local_sup', ['supervisor']))

    def test_the_timer_runs_it(self):
        def scenario(w):
            w.command('piece', 'python3 crawl.py').run()
            w.now += 61 * 60
            w.case.now = w.now
            w.cli_call('watchdog', '--notify')
            return w.log
        self.assertEqual(len([1 for _, p, t in self.sim(scenario) if p == 'owner' and 'crawl.py' in t]), 1)


class SupervisorTurnTest(CaseBase):
    def test_a_turn_is_held_twice_for_each_signal_and_then_let_go(self):
        def scenario(w, acts):
            w.command('piece', 'python3 crawl.py').run()
            w.child_awake = False
            w.run(30)
            from supervisor import overdue
            owner = dict(w.project, project='demo')
            if acts:
                w.act('piece', 'redirected', 'he escrito a la sesión para que la pare y la lance por partes')
            return [overdue.stop_block(owner, 'local_sup') for _ in range(4)], w.done
        held, _ = self.sim(scenario, False)
        self.assertEqual([bool(x) for x in held], [True, True, False, False])
        self.assertIn('task-action', held[0])
        held, done = self.sim(scenario, True)
        self.assertEqual((held, done[0][2]), ([''] * 4, 0), done)

    def test_an_approval_without_progress_is_seen_as_the_supervisors_failure(self):
        def scenario(w):
            w.command('piece', 'bash a.sh', 'test').queue(2)
            w.say('cli-a', 'espero')
            w.child_awake = False
            w.sup = lambda _: w.minute == 20 and w.act('piece', 'other-work', 'la sesión escribe la guía mientras espera su turno',
                                                       '--until', w.case_time(60))
            w.run(36)
            return w.log, w.tasks(), w.done
        log, (row,), done = self.sim(scenario)
        self.assertEqual(done[0][2], 0, done)
        self.assertEqual([m for m, _ in who(log)], [20, 35])
        self.assertIn('supervisor', {x['who'] for x in row['missed']})
        self.assertEqual([a['void'] for a in row['actions']], [True])

    def test_who_may_act_and_on_what(self):
        def scenario(w):
            w.command('piece', 'python3 crawl.py').run()
            w.child_awake = False
            w.run(30)
            base = ('task-action', '--dir', w.case.repo_dir, '--target', 'local_a', '--action', 'redirected')
            return [w.cli_call(*base, '--session', sid, '--task', task, '--reason', reason) for sid, task, reason in (
                ('local_other', 'piece', 'he escrito a la sesión para que la pare y la parta'),
                ('local_sup', 'nothing', 'he escrito a la sesión para que la pare y la parta'),
                ('local_sup', 'piece', 'luego lo miro'))]
        self.assertTrue(all(code for code, _ in self.sim(scenario)))


class ListingTest(CaseBase):
    def test_it_changes_nothing_and_sees_every_project(self):
        def scenario(w):
            w.command('piece', 'python3 crawl.py').run()
            other = os.path.join(w.case.tmp, 'plain-folder')
            os.makedirs(other)
            w.case.add_proc(4321, 1, ['claude'], age=9000)
            w.case.write(os.path.join(w.case.cli, 'x.json'), json.dumps(
                {'pid': os.getpid(), 'sessionId': 'cli-x', 'hostSessionId': 'local_x', 'cwd': other}))
            w.case.add_proc(os.getpid(), 1, ['claude'], age=9000)
            w.case.add_wait(6001, os.getpid(), 'python3 far.py', age=0, cwd=other)
            w.case.add_proc(6002, 6001, ['python3', 'far.py'], age=0)
            w.child_awake = w.sup_awake = False
            w.watchdog_at = lambda m: False
            w.run(20)

            def digest():
                return {os.path.join(d, f): hashlib.sha1(open(os.path.join(d, f), 'rb').read()).hexdigest()
                        for d, _, files in os.walk(w.case.env['SUPERVISOR_LOCK_HOME']) for f in files}
            before = digest()
            rows, mine = w.tasks('--all'), w.tasks()
            text = w.cli_call('tasks', '--all')[1]
            return before == digest(), sorted(r['session'] for r in rows), [r['session'] for r in mine], text
        same, everybody, mine, text = self.sim(scenario)
        self.assertTrue(same)
        self.assertEqual((everybody, mine), (['local_a', 'local_x'], ['local_a']))
        self.assertIn('nadie la ha revisado', text)

    def test_what_was_done_with_a_task_that_ended(self):
        def scenario(w):
            work = w.command('piece', 'python3 crawl.py').run()

            def child(_):
                ok(w, '--action', 'stopped', verdict='atascada')
                work.end(notify=True)
            w.child = child
            w.run(120)
            return w.tasks(), w.cli_call('tasks', '--dir', w.case.repo_dir)[1]
        (row,), text = self.sim(scenario)
        self.assertEqual((row['alive'], [(c['verdict'], c['action']) for c in row['checks']]), (False, [('atascada', 'stopped')]))
        self.assertIn('stopped', text)

    def test_the_agents_listing_shows_a_queued_command_of_a_child(self):
        def scenario(w):
            w.command('piece', 'bash a.sh', 'test').queue(2)
            w.say('cli-a', 'espero')
            w.run(12)
            return w.cli_call('waits', '--agents', '--dir', w.case.repo_dir)[1]
        self.assertIn('bash a.sh', self.sim(scenario))


class FailureTest(CaseBase):
    def test_a_watcher_that_dies_without_a_word(self):
        def scenario(w):
            work = w.command('piece', 'bash run_suite.sh', 'test').run()
            w.say('cli-a', 'espero')

            def script(minute):
                work.advance()
                if minute == 6:
                    w.watcher(False)
                if minute == 24:
                    w.watcher(True)
            w.run(29, script)
            return w.log
        log = self.sim(scenario)
        self.assertEqual(who(log), [(21, 'supervisor')])
        self.assertTrue(log[0][2].startswith('REVIEWFAIL local_a'), log)

    def test_a_crash_is_told_until_a_healthy_run(self):
        def scenario(w):
            work = w.command('piece', 'bash run_suite.sh', 'test').run()
            from supervisor import reviews
            seen = []

            def script(minute):
                work.advance()
                if minute == 3:
                    w.child_awake = False
                    reviews.failed('cli-a', 'watch', 'RuntimeError: boom')
                if minute == 22:
                    w.child_awake = True
                seen.append(len(w.log))
            w.run(28, script)
            return w.log
        log = self.sim(scenario)
        self.assertEqual([m for m, _ in who(log)], [3, 18])
        self.assertIn('RuntimeError: boom', log[0][2])

    def test_a_plain_folder_with_a_cloud_status_command(self):
        def scenario(w):
            folder = os.path.join(w.case.tmp, 'plain')
            os.makedirs(folder)
            w.case.repo_dir = folder
            w.rows[0]['cwd'] = folder
            for name in ('cli-a', 'cli-sup'):
                w.say(name, 'empiezo')
            w.command('piece', 'while true; do cloud-tests status; sleep 60; done').run(['sleep', '60'])
            w.run(15)
            return w.log
        self.assertEqual(who(self.sim(scenario)), [(15, 'session')])
