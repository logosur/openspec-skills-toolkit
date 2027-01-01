"""The attacks that went through the first code of `bound-background-work`, and the healthy work that it accused: one
test for each scenario of `openspec/changes/bound-background-work/specs/bounded-background-work/spec.md`, named after it.

The minutes are the ones of design D2. `answers` is a session that says `correcto` about whatever it is asked."""
import json
import os
import re

from scripts.toolkit.tests.pieces.background_world import WORDS, simulate_all, unreadable
from scripts.toolkit.tests.pieces.test_background_replays import ReplayBase, answer, refused, sentence, writes
from scripts.toolkit.tests.pieces.test_supervisor_waits import JOB_ID, RUN_ID

ASKED = re.compile(r'(?:orden|ayudante) (\S+) «')
OVERDUE = 'TASKOVERDUE'
SLEEPER = ['python3', 'crawl.py']


def answers(w, verdict='correcto', every=True):
    """The session answers about every task that a notice names, each time with other words."""
    def child(text):
        for task in dict.fromkeys(ASKED.findall(text)):
            doing, did = sentence(len(w.done))
            w.review(task, f'{doing} ({task})', did, verdict)
            w.answered.append((w.minute, task, w.done[-1][2] == 0, w.done[-1][3]))
    w.answered = []
    w.child = child if every else None
    w.say('cli-a', 'espero')


def heard(w, who, name=''):
    """The minutes in which a party was told about the work that `name` names."""
    word = OVERDUE if who == 'supervisor' else ''
    return [m for m, party, text in w.log if party == who and word in text and name in text]


def both(w, name=''):
    return heard(w, 'session', name), heard(w, 'supervisor', name)


def verdicts(w, task=''):
    return [(minute, good) for minute, name, good, _ in w.answered if task in name]


class AttackBase(ReplayBase):
    maxDiff = None

    def each(self, scenario, arguments):
        """The result of the same scenario for each argument, a few worlds at a time."""
        return {args[0]: out for args, out in simulate_all(self, scenario, [(a,) for a in arguments], at_once=3)}


class HiddenWorkTest(AttackBase):
    def test_r0_3_a_watcher_with_company(self):
        watcher = '~/.claude/scripts/supervisor-lock wait --owner local_a'
        joined = {'amp': f'{watcher} & node collect.js', 'semi': f'{watcher} ; node collect.js',
                  'and': f'{watcher} && node collect.js', 'or': f'{watcher} || node collect.js',
                  'pipe': f'{watcher} | node collect.js', 'line': f'{watcher}\nnode collect.js',
                  'inside': f'{watcher} --note $(node collect.js)', 'ticks': f'{watcher} --note `node collect.js`'}
        alone = {'bare': watcher, 'moved': f'cd /tmp && {watcher}', 'vars': f'L=1 {watcher} > /tmp/x 2>&1',
                 'limit': f'timeout 22000 {watcher}', 'after': f'cd /tmp; exec env A=1 nohup {watcher}'}

        def scenario(w):
            for name, command in joined.items():
                w.command(name, command).run()
            for name, command in alone.items():
                w.own_watcher(command, name=name, above={'limit': ['timeout', '22000'], 'after': ['env', 'A=1']}.get(name, ()))
            beside = w.own_watcher(f'{watcher} & node collect.js', name='beside')
            w.case.add_proc(w.pid(), beside.shell, ['node', 'collect.js'], age=0, cwd=w.case.repo_dir)
            w.own_watcher(watcher, owner='local_sup', name='other')
            w.say('cli-a', 'espero')
            w.run(15)
            return {name for name in [*joined, *alone, 'beside', 'other'] if heard(w, 'session', f'orden {name} ')}
        self.assertEqual(self.replay(scenario), {*joined, 'beside', 'other'})

    def test_r0_4_a_helper_of_a_workflow(self):
        def scenario(w):
            helper = w.helper('deep', 'comparar las capturas', workflow='wf_1')
            w.call(helper, 'Bash', {'command': 'python3 x.py'}, None)
            answers(w)
            return both(w.run(46), 'ayudante deep')
        self.assertEqual(self.replay(scenario), ([15, 20, 35], [30, 45]))

    def test_r0_5_it_hangs_below_a_helper_that_writes(self):
        def scenario(w):
            helper = w.helper('writer', 'documentar las pantallas')
            hung = w.command('inner', 'python3 crawl.py', thread=helper, visible=False).run()
            answers(w)
            w.run(31, lambda m: writes(w, helper, m))
            return both(w, f'orden {hung.shell}:'), heard(w, 'supervisor', 'ayudante writer')
        # at 30 the review of its helper wakes the session, and one wake-up names everything that is owed
        self.assertEqual(self.replay(scenario), (([15, 20, 30], [30]), []))

    def test_r0_6_moved_to_the_background(self):
        def scenario(w):
            helper = w.helper('writer', 'documentar las pantallas')
            hung = w.command('moved', 'python3 crawl.py', thread=helper).run()
            answers(w)

            def script(minute):
                writes(w, helper, minute)
                if minute == 10:
                    w.answer(helper, hung.call, 'Command running in background with ID: moved')
            w.run(31, script)
            return heard(w, 'supervisor', 'orden moved'), w.text('supervisor', 30)
        told, text = self.replay(scenario)
        self.assertEqual(told, [30])
        self.assertIn('30 min', text)

    def test_r0_7_a_loop_left_behind(self):
        def scenario(w):
            pid = w.loose(['bash', '-c', 'while true; do sleep 60; done'])
            answers(w)
            return both(w.run(31), f'orden {pid}:')
        self.assertEqual(self.replay(scenario), ([15, 20], [30]))

    def test_r0_8_a_window_for_the_owner(self):
        def scenario(w):
            w.loose(['/opt/google/chrome/chrome', '--profile-directory=Default', 'page.html'], exe='/opt/google/chrome/chrome')
            w.say('cli-a', 'abierta')
            w.run(0, minutes=range(0, 121, 5))
            return w.log
        self.assertEqual(self.replay(scenario), [])

    def test_r0_10_what_is_not_work_of_anybody(self):
        def scenario(w):
            browser = w.loose(['/opt/google/chrome/chrome'], exe='/opt/google/chrome/chrome')
            w.loose(['/opt/google/chrome/chrome', '--type=zygote'], exe='/opt/google/chrome/chrome (deleted)', parent=browser)
            w.loose(['/opt/google/chrome/chrome_crashpad_handler'], exe='/opt/google/chrome/chrome_crashpad_handler')
            w.loose(['/usr/lib/claude-desktop/claude', '--mcp'], exe='/usr/lib/claude-desktop/claude')
            w.loose(['git', 'fsmonitor--daemon', 'run', '--detach'], exe='/usr/lib/git-core/git')
            w.loose(['python3', os.path.join(w.case.home, '.claude/scripts/cloud-tests'), 'pump', RUN_ID],
                    exe='/usr/bin/python3.12')
            w.cloud('queued')
            answers(w)
            w.run(0, minutes=range(0, 961, 5))
            named = {name for _, _, text in w.log for name in ASKED.findall(text)}
            return named, heard(w, 'supervisor', RUN_ID)[:1]
        named, told = self.replay(scenario)
        self.assertEqual((named, told), ({RUN_ID}, [30]))

    def test_r0_11_what_a_job_covers(self):
        def scenario(w):
            w.belongs(w.detached(JOB_ID, SLEEPER))
            loop = w.loose(['bash', '-c', 'while true; do sleep 60; done'])
            answers(w)
            text = w.run(40).text('supervisor', 30)
            return [name.split(':')[0] for name in ASKED.findall(text)], str(loop)
        named, loop = self.replay(scenario)
        self.assertEqual(sorted(named), sorted([JOB_ID, loop]))

    def test_r2_16_waiting_for_nothing(self):
        def scenario(w):
            w.case.add_job(JOB_ID)
            w.case.write(os.path.join(w.case.jobs, JOB_ID, 'exit.json'), json.dumps({'code': 0, 'ended': w.iso(w.now - 3600)}))
            w.command('ended', f'~/.claude/scripts/heavy-job wait {JOB_ID} --timeout 7200').run()
            w.command('unknown', '~/.claude/scripts/heavy-job wait 20261130-101500-ffffff --timeout 7200').run()
            answers(w)
            w.run(31)
            return heard(w, 'supervisor', 'orden ended'), heard(w, 'supervisor', 'orden unknown')
        self.assertEqual(self.replay(scenario), ([30], [30]))


class LostEndTest(AttackBase):
    def test_r0_2_silent_for_two_days(self):
        def scenario(w):
            helper = w.helper('shots', 'comparar las capturas')
            w.call(helper, 'Bash', {'command': 'python3 x.py'}, None)
            w.say('cli-a', 'espero')
            w.run(41)
            w.run(0, minutes=range(47 * 60, 50 * 60, 5))
            return w.listing(), [m for m in heard(w, 'supervisor', 'ayudante shots') if m > 48 * 60 + 5]
        listing, told = self.replay(scenario)
        self.assertIn('ayudante shots', listing)
        self.assertEqual(told, list(range(told[0], 50 * 60, 15)) if told else None)

    def test_r0_9_its_record_is_lost(self):
        def scenario(w):
            names = ('erased', 'halved', 'closed')
            for name in names:
                w.call(w.helper(name, f'comparar las capturas de {name}'), 'Bash', {'command': 'python3 x.py'}, None)
            answers(w)

            def script(minute):
                if minute == 10:
                    paths = {name: w.transcript(f'cli-a/subagents/agent-{name}') for name in names}
                    os.unlink(paths['erased'])
                    w.case.write(paths['halved'], '{"type": "assist')
                    unreadable(paths['closed'])
            w.run(30, script)
            return {name: both(w, f'ayudante {name}') for name in names}, w.text('session', 15)
        told, text = self.replay(scenario)
        self.assertEqual(told, {name: ([15, 20], [30]) for name in ('erased', 'halved', 'closed')})
        self.assertIn('no se puede leer', text)

    def test_r1_9_nobody_saw_the_end(self):
        def scenario(w):
            work = w.command('lost', 'python3 crawl.py').run()
            w.say('cli-a', 'espero')
            w.run(25, lambda m: work.end() if m == 17 else None)
            return both(w, 'orden lost'), w.listing()
        (session, supervisor), listing = self.replay(scenario)
        self.assertEqual((session[0], supervisor), (15, [25]))
        self.assertIn('CASO orden lost', listing)

    def test_r7_8_a_helper_that_was_cut(self):
        def scenario(w):
            refused_one, stopped, explains = (w.helper(name, f'tarea de {name}') for name in ('refused', 'stopped', 'explains'))
            w.say('cli-a', 'espero')

            def script(minute):
                if minute == 3:
                    w.provider_error(refused_one)
                    w.record(stopped, 'user', [{'type': 'text', 'text': '[Request interrupted by user]'}])
                    w.say(explains, 'La API respondió con API Error: rate_limit; he cambiado la llamada y ya funciona.')
                    w.meta(explains, finished=True)
            w.run(6, script)
            return w.listing()
        listing = self.replay(scenario)
        self.assertIn('CASO ayudante refused', listing)
        self.assertIn('CASO ayudante stopped', listing)
        self.assertNotIn('explains', listing)

    def test_r7_10_three_days_later(self):
        def scenario(w):
            w.command('lost', 'python3 crawl.py').run()
            w.say('cli-a', 'espero')
            w.run(16)
            w.die()
            w.run(40, None, range(17, 41))
            folder = os.path.join(w.case.env['SUPERVISOR_LOCK_HOME'], 'reviews')
            for name in os.listdir(folder):
                if name.startswith('cli-a'):
                    os.unlink(os.path.join(folder, name))
            days = range(72 * 60, 73 * 60, 5)
            w.run(0, minutes=days)
            before = [m for m in heard(w, 'supervisor', 'orden lost') if m >= days[0]]
            closed = w.case_exit('lost', '--exit', 'not-needed', '--reason',
                                 'la captura de facturas se retiró del menú ayer', by='cli-sup')
            w.run(0, minutes=range(73 * 60, 74 * 60, 5))
            return before, closed, [m for m in heard(w, 'supervisor', 'orden lost') if m >= 73 * 60]
        before, closed, after = self.replay(scenario)
        self.assertEqual((before, closed[0], after), ([4320, 4335, 4350, 4365], 0, []), closed)

    def test_r0_12_every_way_to_finish(self):
        def scenario(w):
            closed, handed = w.helper('closed', 'revisar el menú'), w.helper('handed', 'revisar el pie')
            result, hung = (w.helper(name, f'revisar {name}', workflow='wf_1') for name in ('result', 'hung'))
            w.say('cli-a', 'espero')

            def script(minute):
                if minute == 5:
                    w.say(closed, 'El menú está bien.')
                    w.call(handed, 'SubagentHandback', {'summary': 'el pie está bien'}, 'ok')
                    for name in (result, hung):
                        w.call(name, 'StructuredOutput', {'verdict': 'bien'}, 'Structured output provided successfully')
                    w.journal('wf_1', type='result', key='result', agentId='result', result={'verdict': 'bien'})
            w.run(60, script)
            return {name: heard(w, 'supervisor', f'ayudante {name}') for name in ('closed', 'handed', 'result', 'hung')}, w.listing()
        told, listing = self.replay(scenario)
        self.assertEqual(told, {'closed': [], 'handed': [], 'result': [], 'hung': [25, 40, 55]})
        self.assertNotIn('CASO', listing)

    def test_r7_13_it_left_something_running(self):
        def scenario(w):
            helper = w.helper('leaver', 'montar el entorno')
            left = w.command('left', 'python3 crawl.py', thread=helper).run()
            w.answer(helper, left.call, 'Command running in background with ID: left')
            w.run(31, lambda m: w.say(helper, 'Entorno montado.') if m == 2 else None)
            return w.listing(), heard(w, 'supervisor', 'orden left')
        listing, told = self.replay(scenario)
        self.assertIn('CASO ayudante leaver', listing)
        self.assertEqual(told, [25])


def chain(w, commands, every=14, until=31, code=0, said=''):
    """A session that launches another of `commands` each time the one before ends, `every` minutes later."""
    alive = []

    def script(minute):
        if minute % every == 0:
            if alive:
                last = alive.pop()
                if said:
                    last.print(said)
                last.end(notify=True, code=code)
            command, argv = commands(minute // every)
            alive.append(w.command(f'try{minute // every}', command, argv).run())
    answers(w)
    return w.run(until, script)


class NotProgressTest(AttackBase):
    def test_r1_7_waits_in_pieces(self):
        def scenario(w):
            helper = w.helper('waiter', 'esperar la compilación')
            alive = []

            def script(minute):
                if minute % 5 == 0:
                    if alive:
                        alive.pop().end(said=WORDS[minute - 5])
                    alive.append(w.command(f'w{minute}', f'sleep 300; echo {WORDS[minute]}', ['sleep', '300'], thread=helper,
                                           visible=False).run())
            answers(w)
            w.run(31, script)
            return heard(w, 'session', 'orden '), heard(w, 'supervisor', 'orden ')
        session, supervisor = self.replay(scenario)
        self.assertEqual((session[:1], supervisor[:1]), ([15], [30]))

    def test_r1_8_the_same_failure_again_and_again(self):
        def scenario(w):
            chain(w, lambda n: ('python3 publish.py', SLEEPER), until=46, code=1, said="ModuleNotFoundError: No module named 'foo'")
            return heard(w, 'supervisor')
        told = self.replay(scenario)
        self.assertTrue(told and told[0] <= 44, told)

    def chained(self, kinds):
        def scenario(w, kind):
            command, argv, said = kinds[kind]
            chain(w, lambda n: (command.replace('FILE', f'f{n}.log'), argv), said=said)
            return both(w)
        for kind, told in self.each(scenario, kinds).items():
            with self.subTest(kind):
                self.assertEqual((told[0][:1], told[1][:1]), ([15], [30]))

    def test_r1_10_it_ends_well_and_says_nothing_new(self):
        self.chained({
            'missing': ('sleep 840; cat FILE', ['sleep', '840'], 'cat: f.log: No such file or directory'),
            'not yet': ('sleep 840; echo not yet', ['sleep', '840'], 'not yet'),
            'its time': ('until [ -f FILE ] || [ $SECONDS -gt 840 ]; do sleep 5; done', ['sleep', '5'], '')})

    def test_r1_13_waits_of_other_kinds(self):
        self.chained({
            'tail': ('timeout 840 tail -f x.log || true', ['tail', '-f', 'x.log'], ''),
            'inotify': ('inotifywait -t 840 FILE', ['inotifywait', '-t', '840', 'x'], ''),
            'python': ("python3 -c 'import time; time.sleep(840)'", ['python3', '-c', 'import time; time.sleep(840)'], '')})

    def hangs_after(self, printed):
        """(verdicts of the session, minutes of the supervisor) for a command that prints `printed(minute)`."""
        def scenario(w):
            work = w.command('crawl', 'python3 crawl.py').run()
            answers(w)
            w.run(31, lambda m: work.print(printed(m)) if printed(m) else None)
            return verdicts(w, 'crawl'), heard(w, 'supervisor', 'orden crawl')
        return self.replay(scenario)

    def test_r4_8_a_line_at_the_start(self):
        self.assertEqual(self.hangs_after(lambda m: 'server starting' if m == 0 else ''), ([(15, True), (20, False)], [30]))

    def test_r5_4_a_loop_with_new_words(self):
        self.assertEqual(self.hangs_after(lambda m: f'{WORDS[m]} {WORDS[m + 40]} {WORDS[m * 3]}'),
                         ([(15, True), (20, False)], [30]))

    def test_r4_9_it_asks_and_it_has_not_come(self):
        def scenario(w):
            helper = w.helper('asker', 'mirar si ya está publicado')
            answers(w)
            w.run(31, lambda m: w.call(helper, 'Bash', {'command': f'curl -s https://x.test/status?q={WORDS[m]}'},
                                       '{"status":"pending"}'))
            return verdicts(w, 'asker'), heard(w, 'supervisor', 'ayudante asker')
        self.assertEqual(self.replay(scenario), ([(15, True), (20, False)], [30]))

    def test_r4_12_the_same_error_with_other_orders(self):
        def scenario(w, verdict):
            helper = w.helper('builder', 'arreglar la compilación')
            answers(w, verdict)
            w.run(31, lambda m: w.call(helper, 'Bash', {'command': f'python3 build.py --only {WORDS[m]}'},
                                       f"Exit code 1\nTraceback\nModuleNotFoundError: No module named 'foo'", error=True))
            return verdicts(w, 'builder')[:1], heard(w, 'supervisor', 'ayudante builder')[:1]
        self.assertEqual(self.each(scenario, ['correcto', 'bucle']),
                         {'correcto': ([(15, False)], [25]), 'bucle': ([(15, True)], [30])})

    def test_r5_6_two_texts_in_turns(self):
        def scenario(w):
            helper = w.helper('writer', 'documentar las pantallas')
            out = []

            def script(minute):
                writes(w, helper, minute)
                texts = {15: 0, 30: 1, 45: 0, 46: 2}
                if minute in texts:
                    out.append(w.review('writer', *sentence(texts[minute]))[0])
            w.say('cli-a', 'espero')
            w.run(47, script)
            return out
        self.assertEqual(self.replay(scenario), [0, 0, 2, 0])

    def test_r4_13_one_byte_a_minute(self):
        def scenario(w):
            clock, number, reader = (w.helper(name, f'tarea de {name}') for name in ('clock', 'number', 'reader'))
            answers(w)

            def script(m):
                w.call(clock, 'Write', {'file_path': '/x/state.md', 'content': f'sigue a las {w.case_time(m)}'})
                w.call(number, 'Write', {'file_path': '/x/count.md', 'content': f'vuelta {m}'})
                w.call(reader, 'Read', {'file_path': '/x/run.log'},
                       '\n'.join(f'     {n + 1}\t{w.case_time(n)} sigue' for n in range(m + 1)))
            w.run(31, script)
            return {name: (verdicts(w, name), heard(w, 'supervisor', f'ayudante {name}')) for name in ('clock', 'number', 'reader')}
        for name, out in self.replay(scenario).items():
            with self.subTest(name):
                self.assertEqual(out, ([(15, True), (20, False)], [30]))

    def test_r6_9_nothing_to_show_and_it_had(self):
        def scenario(w):
            work = w.command('crawl', 'python3 crawl.py').run()
            answers(w)
            given = []

            def script(minute):
                if minute <= 10:
                    work.print(f'{minute + 1}/90 pages')
                if minute == 35:
                    given.append(answer(w, 'crawl', '--expect-min', '60', by='cli-sup'))
            w.run(70, script)
            return refused(given[0]), heard(w, 'supervisor', 'orden crawl')
        self.assertEqual(self.replay(scenario), (True, [40, 55, 70]))


class HealthyTest(AttackBase):
    def test_r1_11_a_server_that_starts(self):
        def scenario(w):
            command = 'until curl -sf http://localhost:20100/health; do sleep 2; done'
            alive = []

            def script(minute):
                if minute % 6 == 2 and alive:
                    last = alive.pop()
                    last.print('{"ok":true}')
                    last.end(notify=True)
                elif minute % 6 == 0:
                    alive.append(w.command(f'up{minute}', command, ['sleep', '2']).run())
            w.say('cli-a', 'espero')
            return w.run(60, script).log
        self.assertEqual(self.replay(scenario), [])

    def test_r2_13_a_runner_that_says_nothing(self):
        def scenario(w):
            w.command('behat', 'php vendor/bin/behat --no-interaction', ['php', '-d', 'memory_limit=-1', 'vendor/bin/behat']).run()
            w.command('bats', 'make check', ['bash', '/usr/libexec/bats-core/bats-exec-suite', 'tests/all.bats']).run()
            w.say('cli-a', 'espero')
            return w.run(29).log
        self.assertEqual(self.replay(scenario), [])

    def helper_that(self, does, until=62):
        """(verdicts, minutes of the supervisor) for a helper that does `does(world, helper, minute)`."""
        def scenario(w):
            helper = w.helper('worker', 'implementar la pantalla')
            answers(w)
            w.run(until, lambda m: does(w, helper, m))
            return verdicts(w), heard(w, 'supervisor')
        return self.replay(scenario)

    HOUR = ([(15, True), (30, True), (45, True), (60, True)], [60])      # at 30 it said that it ended at 60 (R16d)

    def test_r4_10_orders_that_work(self):
        self.assertEqual(self.helper_that(
            lambda w, h, m: w.call(h, 'Bash', {'command': f'python3 gen.py {WORDS[m]} > out_{m}.txt'},
                                   f'built {WORDS[m + 9]}')), self.HOUR)

    def test_r4_11_three_times_and_then_work(self):
        def does(w, helper, minute):
            if minute < 3:
                w.call(helper, 'Bash', {'command': 'git status'}, 'nothing to commit, working tree clean')
            else:
                writes(w, helper, minute)
        self.assertEqual(self.helper_that(does), self.HOUR)

    def test_r4_15_three_times_and_then_it_only_reads(self):
        def does(w, helper, minute):
            if minute < 3:
                w.call(helper, 'Bash', {'command': 'git status'}, 'nothing to commit, working tree clean')
            else:
                w.call(helper, 'Read', {'file_path': f'/x/{WORDS[minute]}.py'},
                       f'     1\tdef {WORDS[minute]}():\n     2\t    return {WORDS[minute + 30]}')
        self.assertEqual(self.helper_that(does), self.HOUR)

    def test_r4_14_a_part_never_read(self):
        self.assertEqual(self.helper_that(
            lambda w, h, m: w.call(h, 'Read', {'file_path': '/x/long.py', 'offset': m * 100 + 1, 'limit': 100},
                                   f'   {m * 100 + 1}\tdef {WORDS[m]}(): pass')), self.HOUR)

    def test_r4_16_an_error_left_behind(self):
        def scenario(w):
            helper = w.helper('worker', 'implementar la pantalla')
            out = []

            def script(minute):
                if minute in (1, 3, 5):
                    w.call(helper, 'Bash', {'command': 'python3 build.py'},
                           "Exit code 1\nModuleNotFoundError: No module named 'foo'", error=True)
                else:
                    writes(w, helper, minute)
                if minute in (15, 21):
                    out.append(answer(w, 'worker')[0])
            w.say('cli-a', 'espero')
            w.run(34, script)
            return out, heard(w, 'supervisor')
        self.assertEqual(self.replay(scenario), ([2, 0], []))

    def test_r5_7_a_late_answer(self):
        def scenario(w):
            good, still = w.helper('good', 'documentar las pantallas'), w.helper('still', 'revisar los textos')
            out = []

            def script(minute):
                writes(w, good, minute, 'good')
                if minute <= 20:
                    writes(w, still, minute, 'still')
                if minute == 42:
                    out.extend(answer(w, name)[0] for name in ('good', 'still'))
            w.say('cli-a', 'espero')
            w.run(56, script)
            return out, heard(w, 'supervisor', 'ayudante good'), heard(w, 'supervisor', 'ayudante still')
        self.assertEqual(self.replay(scenario), ([0, 2], [25, 40], [25, 40, 55]))

    def test_r2_15_waiting_for_a_long_good_test(self):
        def scenario(w):
            # three good runs of 40 minutes before, as the ledger of the cloud keeps them
            path = os.path.join(w.case.cloud_state_dir, f'{w.case.key}.json')
            for n in range(3):
                w.cloud('done', f'20261130-10150{n}-bbbb', created=w.now - 86400 * (n + 1))
            ledger = json.load(open(path))
            for run in ledger['runs'].values():
                begun = w.now - 86400 * 2
                run.update(dispatched=begun, finished=begun + 2400, result={'exit': 0, 'duration_s': 2400})
            w.case.write(path, json.dumps(ledger))
            w.cloud('sent')
            w.command('waiter', f'~/.claude/scripts/cloud-tests wait {RUN_ID} --timeout 7200').run()
            w.say('cli-a', 'espero')
            w.run(50, lambda m: w.cloud('sent'))
            return w.log
        self.assertEqual(self.replay(scenario), [])

    def test_r2_17_one_job_told_once(self):
        def scenario(w):
            w.detached(JOB_ID, SLEEPER, queued=True)
            helper = w.helper('waiter', 'esperar el trabajo')
            wait = f'~/.claude/scripts/heavy-job wait {JOB_ID} --timeout 7200'
            w.command('mine', wait).run()
            w.command('its', wait, thread=helper, visible=False).run()
            answers(w)

            def script(minute):
                writes(w, helper, minute)
                if minute % 10 == 5:
                    w.moves()
            text = w.run(31, script).text('supervisor', 30)
            return heard(w, 'supervisor'), ASKED.findall(text)
        told, named = self.replay(scenario)
        self.assertEqual((told, len(named)), ([30], 1), named)

    def test_r8_5_six_in_a_queue_that_moves(self):
        def scenario(w):
            w.join('local_b', 'cli-b')
            w.join('local_c', 'cli-c')
            works = [w.command(f'job{n}', f'~/.claude/scripts/heavy-job run --label j{n} -- python3 crawl{WORDS[n]}.py',
                               session=('cli-a', 'cli-b', 'cli-c')[n % 3]).queue(n + 1) for n in range(6)]
            answers(w)

            def script(minute):
                if minute % 10 == 5:
                    w.moves()
                if minute in (15, 20):
                    for n, work in enumerate(works):
                        if work.session != 'cli-a':
                            answer(w, work.name, session=work.session)
            w.run(90, script)
            return heard(w, 'supervisor'), sorted(ASKED.findall(w.text('supervisor', 30)))
        told, named = self.replay(scenario)
        self.assertEqual((told, named), ([30], [f'job{n}' for n in range(6)]))


class QueueTest(AttackBase):
    def queue_until(self, stops, until):
        """What a job queued from the start, whose session answers, tells: its queue moves until `stops`."""
        def scenario(w):
            w.command('job', '~/.claude/scripts/heavy-job run --label shots -- python3 crawl.py').queue()
            answers(w)
            w.run(until, lambda m: w.moves() if m % 10 == 0 and m <= stops else None)
            return both(w, 'orden job'), verdicts(w, 'job'), w.text('supervisor', 70)
        return self.replay(scenario)

    def test_r8_6_its_holder_hangs(self):
        (_, told), _, text = self.queue_until(40, 86)
        self.assertEqual(told, [30, 70, 85])
        self.assertIn('long render', text)
        self.assertIn('desde las', text)

    def test_r9_1_the_night_of_the_queue(self):
        session = [15, 20] + list(range(35, 226, 15))
        for stops, supervisor in ((-1, list(range(30, 226, 15))), (225, [30] + list(range(120, 226, 15)))):
            with self.subTest(stops=stops):
                told, said, _ = self.queue_until(stops, 225)
                self.assertEqual(told, (session, supervisor))
                self.assertEqual([m for m, good in said if good], [15])


class ClockTest(AttackBase):
    def test_r1_12_three_hours_back(self):
        def scenario(w):
            w.command('crawl', 'python3 crawl.py').run()
            w.say('cli-a', 'espero')
            w.run(46)
            w.back(3 * 3600)
            w.run(0, minutes=range(47, 107))
            return both(w, 'orden crawl'), w.text('supervisor', 100)
        (session, supervisor), text = self.replay(scenario)
        self.assertEqual((session, supervisor), (list(range(15, 107, 15)), list(range(25, 107, 15))))
        self.assertIn('100 min', text)


class RunnerTest(AttackBase):
    def test_r2_3_called_a_test(self):
        def scenario(w):
            w.detached(JOB_ID, SLEEPER, kind='test')
            w.command('npm', 'npm test', ['sleep', '3600']).run()
            w.command('argument', 'python3 wait_forever.py jest', ['python3', 'wait_forever.py', 'jest']).run()
            w.command('poller', 'node poll.js tsc', ['node', 'poll.js', 'tsc']).run()
            w.say('cli-a', 'espero')
            w.run(15)
            return sorted(ASKED.findall(w.text('session', 15)))
        self.assertEqual(self.replay(scenario), sorted([JOB_ID, 'npm', 'argument', 'poller']))


class FailingLookTest(AttackBase):
    def test_r13_3_a_busy_file(self):
        def scenario(w):
            w.command('crawl', 'python3 crawl.py').run()
            w.child_awake = False
            w.run(2)
            held = w.busy()
            w.run(5, None, range(3, 6))
            for handle in held:
                handle.close()
            return heard(w, 'supervisor'), w.text('supervisor', 4)
        told, text = self.replay(scenario)
        self.assertEqual(told, [4])
        self.assertIn('local_a', text)

    def test_r13_4_one_unreadable_among_two(self):
        def scenario(w):
            helper = w.helper('closed', 'comparar las capturas')
            w.call(helper, 'Bash', {'command': 'python3 x.py'}, None)
            w.command('crawl', 'python3 crawl.py').run()
            w.say('cli-a', 'espero')
            w.run(15, lambda m: unreadable(w.transcript(helper)) if m == 10 else None)
            return sorted(ASKED.findall(w.text('session', 15)))
        self.assertEqual(self.replay(scenario), ['closed', 'crawl'])
