"""What background work is told from the first day, what is only written down, and the check that switches the rest on: one
test for each scenario of R16 to R16d in
`openspec/changes/bound-background-work/specs/bounded-background-work/spec.md`, named after it.

Every record here is synthetic. `written` leaves the daily files as the watchers would have written them."""
import glob
import importlib
import json
import os
import re
import subprocess
import tempfile
import time
import unittest

from scripts.toolkit.tests.pieces.background_world import COMPILER, WORDS, simulate, unreadable
from scripts.toolkit.tests.pieces.test_background_attacks import answers, both, chain, heard
from scripts.toolkit.tests.pieces.test_background_replays import ReplayBase, answer, answering, refused, writes
from scripts.toolkit.tests.pieces.test_supervisor_waits import RUN_ID

DAY = 86400
HANGS = {'hang-still': 'still', 'hang-loop': 'loop', 'hang-wait': 'wait'}
PROVOKED = [word for name in HANGS for word in ('--provoked', name)]
# each job runs a program of its own: two with the same one are the same work
NEW, QUEUED_JOB = 'python3 crawl.py', '~/.claude/scripts/heavy-job run --label shots -- python3 {}.py'


def accounted(w, task, minute=None, *extra, **kw):
    """The session answers `correcto` with the whole account: the hour of `minute`, or what `extra` says instead."""
    hour = ('--until', w.case_time(minute)) if minute else ()
    before, w.accounts = w.accounts, False
    try:
        return answer(w, task, '--produced', f'tres pantallas nuevas del catálogo, la última {WORDS[len(w.done)]}', '--time-in',
                      f'espera al servidor de imágenes, que tarda con {WORDS[len(w.done) + 9]}', *hour, *extra, **kw)
    finally:
        w.accounts = before


def plain(w, task, **kw):
    """The session answers `correcto` and nothing else."""
    before, w.accounts = w.accounts, False
    try:
        return answer(w, task, **kw)
    finally:
        w.accounts = before


def folder(w):
    return os.path.join(w.case.env['SUPERVISOR_LOCK_HOME'], 'reviews', 'limits')


def events(w, kind='', **fields):
    """What the daily files have, in order."""
    out = []
    for path in sorted(glob.glob(os.path.join(folder(w), '*.jsonl'))):
        with open(path) as fh:
            out += [json.loads(line) for line in fh]
    return [e for e in out if (not kind or e['e'] == kind) and all(e.get(k) == v for k, v in fields.items())]


def minutes(w, found):
    return [round((e['t'] - w.start) / 60) for e in found]


def check(w, *extra):
    """(exit code, what it says, its figures)."""
    code, text = w.cli_call('limits-check', '--dir', w.case.repo_dir, *extra)
    figures = w.cli_call('limits-check', '--dir', w.case.repo_dir, '--json', *extra)[1]
    return code, text, json.loads(figures) if figures.startswith('{') else {}


def switched_on(w):
    return os.path.exists(os.path.join(folder(w), 'passed.json'))


def notice(t, task, age=30, **fields):
    return dict({'t': t, 'e': 'notice', 'rule': 1, 'cls': 'recorded', 'fact': 'limit', 'id': task, 'type': 'command', 'session': 'cli-x',
                 'project': 'demo', 'line': 'cli-x', 'mode': 'other', 'age': age * 60, 'counted': age * 60, 'limit': 1800,
                 'kind': 'still', 'measured': True}, **fields)


def ended(t, task, took=10, **fields):
    return dict({'t': t, 'e': 'ended', 'rule': 1, 'id': task, 'type': 'command', 'session': 'cli-x', 'project': 'demo', 'start': t - took * 60,
                 'at': t, 'code': 0, 'how': 'result', 'measured': True}, **fields)


def written(w, days=7, tasks=1000, more=(), hangs=True):
    """`days` whole days before today, with `tasks` tasks that ended well, and the notices of the three provoked hangs."""
    noon = time.mktime(time.localtime(w.now)[:3] + (12, 0, 0, 0, 0, -1))
    days_at = [noon - n * DAY for n in range(days, 0, -1)]
    rows = [{'t': at, 'e': 'look', 'rule': 1} for at in days_at]
    rows += [ended(days_at[n % days] + n % 3600, f'task-{n}') for n in range(tasks)]
    if hangs:
        rows += [notice(days_at[-1] + 60 * n, name, kind=kind) for n, (name, kind) in enumerate(HANGS.items())]
    rows += more(days_at) if callable(more) else more
    os.makedirs(folder(w), exist_ok=True)
    for row in rows:
        with open(os.path.join(folder(w), time.strftime('%Y-%m-%d', time.localtime(row['t'])) + '.jsonl'), 'a') as fh:
            fh.write(json.dumps(row) + '\n')
    return days_at


def asks(w):
    """The setting that asks for every notice."""
    from supervisor import settings
    settings.CONFIG['limits_mode'] = 'on'


class ShareBase(ReplayBase):
    maxDiff = None

    def replay(self, scenario, *args):
        """The check has not passed."""
        return simulate(self, scenario, *args, speaks=False)


class LooseTest(ShareBase):
    """A process left behind for hours: somebody says until when, and why, or its supervisor hears of it (R16a)."""
    HOURS = range(5, 16 * 60 + 1, 5)
    WORDS = ('--doing', 'sirve las capturas de la portada en el puerto de pruebas', '--as-ordered', 'yes', '--did',
             'abierta la portada y leído el registro del servidor: sin errores')

    def left(self, w, **kw):
        return w.loose(['python3', 'left_behind.py'], exe='/usr/bin/python3', **kw)

    def say(self, w, pid, *extra, by='cli-a'):
        """An answer with the name that the notice gave it."""
        return w.case_exit(re.search(rf'orden ({pid}:\d+)', ' '.join(t for *_, t in w.log))[1], *extra, by=by)

    def heard(self, w, *pids):
        """[(minute, who, which of them)] of what was said of these processes."""
        return [(m, who, tuple(n for n, pid in enumerate(pids) if str(pid) + ':' in t)) for m, who, t in w.log
                if any(str(pid) + ':' in t for pid in pids)]

    def test_r16_23_nobody_answers_for_it(self):
        def scenario(w):
            pids = self.left(w), self.left(w)           # the same order twice: two processes
            w.run(0, minutes=self.HOURS)
            kept = events(w, 'notice', cls='certain')
            return self.heard(w, *pids), [(e['fact'], e['loose'], m) for e, m in zip(kept, minutes(w, kept))], w.text('supervisor', 250)
        heard, kept, text = self.replay(scenario)
        self.assertEqual(heard, [(240, 'session', (0, 1)), (250, 'supervisor', (0, 1))])
        self.assertEqual(kept, [('old', True, 250)] * 2)
        self.assertIn('nadie ha dicho hasta qué hora sigue ni por qué', text)

    def test_r16_24_its_hour(self):
        def scenario(w):
            pid, said = self.left(w), {}

            def script(minute):
                if minute == 245:
                    hour = ('--until', w.case_time(600))
                    why = ('--reason', 'las capturas de la portada salen de este servidor hasta la cena')
                    for name, extra in (('none', ()), ('hour', hour), ('why', why), ('vague', hour + ('--reason', 'ok')),
                                        ('wrong', ('--until', '27:80') + why), ('more', ('--expect-min', '900')), ('both', hour + why)):
                        said[name] = self.say(w, pid, '--verdict', 'correcto', *self.WORDS, *extra)[0]
            w.run(0, script, self.HOURS)
            return self.heard(w, pid), said, w.text('supervisor', 610), w.case_time(600)
        heard, said, text, hour = self.replay(scenario)
        self.assertEqual(said, {'none': 2, 'hour': 2, 'why': 2, 'vague': 2, 'wrong': 2, 'more': 2, 'both': 0})
        self.assertEqual(heard, [(240, 'session', (0,)), (600, 'session', (0,)), (610, 'supervisor', (0,))])
        self.assertIn(f'tenía de hora hasta las {hour}', text)

    def test_r16_24_silent_also_once_the_limits_speak(self):
        def scenario(w, answers_it):
            pid = self.left(w)

            def script(minute):
                if minute == 245 and answers_it:
                    self.say(w, pid, '--verdict', 'correcto', *self.WORDS, '--until', w.case_time(600), '--reason',
                             'las capturas de la portada salen de este servidor hasta la cena')
            w.run(0, script, self.HOURS)
            return sorted({m for m, who, _ in self.heard(w, pid) if who == 'supervisor' and m > 240})
        self.assertEqual([m for m in simulate(self, scenario, True) if m < 600], [])
        self.assertIn(600, simulate(self, scenario, True))
        self.assertEqual(simulate(self, scenario, False)[:3], [250, 265, 280])      # from 40 on, as in R9

    def test_r16_25_its_session_has_ended(self):
        def scenario(w, listed):
            pid, said = self.left(w), []

            def script(minute):
                if minute == 100:
                    w.join('local_z', 'cli-z')
                    w.die()
                    if not listed:
                        w.rows[:] = [r for r in w.rows if r['cli'] != 'cli-a']
                if minute == 245:
                    said.append(self.say(w, pid, '--decide', 'justified', '--until', w.case_time(500), '--reason',
                                         'la portada se revisa con ella esta tarde', by='cli-sup')[0])
            w.run(0, script, self.HOURS)
            return self.heard(w, pid), said, w.text('supervisor', 240)
        for listed in (True, False):
            with self.subTest(listed=listed):
                heard, said, text = self.replay(scenario, listed)
                self.assertEqual((heard, said), ([(240, 'supervisor', (0,)), (500, 'supervisor', (0,))], [0]))
                self.assertIn('la sesión que lo lanzó ya no está', text)

    def test_r16_25_a_session_that_nobody_saw(self):
        """Only the process says whose it was: its folder says of which project, and another project hears nothing."""
        def scenario(w, mine):
            pid = self.left(w, session='cli-gone')
            if not mine:
                other, cwd = os.path.join(w.case.tmp, 'other'), os.path.join(w.case.proc, str(pid), 'cwd')
                os.makedirs(other)
                os.unlink(cwd)
                os.symlink(other, cwd)
            w.run(0, minutes=self.HOURS)
            return self.heard(w, pid)
        self.assertEqual(self.replay(scenario, True), [(240, 'supervisor', (0,))])
        self.assertEqual(self.replay(scenario, False), [])

    def test_what_was_called_stopped_and_goes_on(self):
        def scenario(w):
            pid = self.left(w)
            w.run(0, lambda m: m == 255 and self.say(w, pid, '--decide', 'stopped', by='cli-sup'), self.HOURS)
            return self.heard(w, pid), w.text('supervisor', 280)
        heard, text = self.replay(scenario)
        self.assertEqual(heard, [(240, 'session', (0,)), (250, 'supervisor', (0,)), (270, 'session', (0,)), (280, 'supervisor', (0,))])
        self.assertIn('se dio por parada', text)


class AccountTest(ShareBase):
    def test_r16_15_product_and_hour(self):
        def scenario(w):
            helper = w.helper('worker', 'implementar la pantalla')
            w.say('cli-a', 'espero')
            out = []

            def script(minute):
                if minute < 58:
                    writes(w, helper, minute)
                if minute == 15:
                    out.append(plain(w, 'worker')[0])
                if minute in (30, 45):
                    out.append(accounted(w, 'worker', 60)[0])
                if minute == 58:
                    w.say(helper, 'Pantalla implementada, con sus pruebas en verde.')
                    w.meta(helper, finished=True)
            w.run(75, script)
            return out, heard(w, 'supervisor'), w.told('supervisor')
        self.assertEqual(self.replay(scenario), ([0, 0, 0], [], []))

    def test_r16_16_its_hour_passed(self):
        def scenario(w):
            helper = w.helper('worker', 'implementar la pantalla')
            w.say('cli-a', 'espero')
            out = []

            def script(minute):
                writes(w, helper, minute)
                if minute == 15:
                    out.append(plain(w, 'worker')[0])
                if minute == 30:
                    out.append(accounted(w, 'worker', 50)[0])
            w.run(66, script)
            return out, heard(w, 'session', 'worker'), heard(w, 'supervisor', 'worker'), w.text('supervisor', 50), w.case_time(50)
        out, session, supervisor, text, hour = self.replay(scenario)
        self.assertEqual((out, supervisor), ([0, 0], [50, 65]))
        self.assertIn(50, session)
        self.assertIn(hour, text)
        self.assertNotIn('colgad', text)

    def test_r16_17_twice_with_nothing(self):
        def scenario(w):
            w.command('crawl', NEW).run()
            w.say('cli-a', 'espero')
            out = []

            def script(minute):
                if minute == 15:
                    out.append(plain(w, 'crawl')[0])
                if minute in (30, 45):
                    out.append(accounted(w, 'crawl', 60)[0])
            w.run(61, script)
            return out, heard(w, 'supervisor', 'crawl'), w.text('supervisor', 30)
        out, supervisor, text = self.replay(scenario)
        self.assertEqual((out, supervisor), ([0, 0, 0], [30, 60]))
        self.assertIn('tres pantallas nuevas', text)
        self.assertIn('no se puede ver si avanza', text)
        self.assertNotIn('colgad', text)

    def test_r16_18_no_account(self):
        def scenario(w):
            w.command('silent', NEW).run()
            w.command('hourless', 'python3 publish.py', ['python3', 'publish.py']).run()
            w.say('cli-a', 'espero')
            out = []
            w.run(56, lambda m: out.append(plain(w, 'hourless')) if m == 30 else None)
            return refused(out[0]), out[0][1], heard(w, 'supervisor', 'silent'), heard(w, 'supervisor', 'hourless')
        was_refused, why, silent, hourless = self.replay(scenario)
        self.assertEqual((was_refused, silent, hourless), (True, [40, 55], [40, 55]), why)

    def test_r16_19_in_a_queue_that_moves(self):
        def scenario(w):
            for n, name in enumerate(('placed', 'bare')):
                w.command(name, QUEUED_JOB.format(name)).queue(n + 1)
            w.say('cli-a', 'espero')
            out = {'placed': [], 'bare': []}

            def script(minute):
                if minute % 10 == 5:
                    w.moves()
                if minute == 15:
                    plain(w, 'placed'), plain(w, 'bare')
                elif minute and minute % 15 == 0:
                    out['placed'].append(accounted(w, 'placed', None, '--position', '1')[0])
                    out['bare'].append(refused(plain(w, 'bare')))
            w.run(60, script)
            return out, heard(w, 'supervisor', 'orden placed'), heard(w, 'supervisor', 'orden bare')
        out, placed, bare = self.replay(scenario)
        self.assertEqual(out, {'placed': [0, 0, 0], 'bare': [True, True, True]})
        self.assertEqual((placed, bare), ([], [40]))

    def reader(self, w, until, then=lambda minute: None):
        """A helper that only reads new files, accounted for at 30 and whenever its hour passes, with the latest hour."""
        helper, hours, self.out = w.helper('reader', 'revisar los textos'), [30], []
        w.say('cli-a', 'espero')

        def script(minute):
            w.call(helper, 'Read', {'file_path': f'/x/{WORDS[minute]}.py'},
                   f'     1\tdef {WORDS[minute]}():\n     2\t    return {WORDS[minute + 30]}')
            if minute == 15:
                plain(w, 'reader')
            if minute == hours[-1]:
                hours.append(minute + 30)
                self.out.append(accounted(w, 'reader', minute + 30)[0])
            then(minute)
        w.run(until, script)

    def test_r16_21_it_only_reads(self):
        def scenario(w):
            self.reader(w, 60)
            return self.out, heard(w, 'supervisor', 'reader'), w.text('supervisor', 60), [w.case_time(m) for m in (60, 90)]
        out, told, text, hours = self.replay(scenario)
        self.assertEqual((out, told), ([0, 0], [60]))
        for hour in hours:
            self.assertIn(hour, text)
        self.assertIn('sin resultado todavía', text)

    def test_r16_22_the_supervisor_decides(self):
        def scenario(w, how):
            holds = []

            def then(minute):
                if minute == 61:
                    holds.append('reader' in w.stop())
                    extra = ('--until', w.case_time(80), '--reason', 'los textos son largos y nadie más los espera hoy') \
                        if how == 'justified' else ()
                    holds.append(w.case_exit('reader', '--decide', how, *extra, by='cli-sup')[0])
                    holds.append('reader' in w.stop())
            self.reader(w, 84, then)
            return holds, heard(w, 'supervisor', 'reader')
        self.assertEqual(self.replay(scenario, 'justified'), ([True, 0, False], [60, 80]))
        self.assertEqual(self.replay(scenario, 'stopped'), ([True, 0, False], [60, 76]))


    def test_r16_22_what_is_not_a_decision(self):
        """Of the session itself, without a reason, and without an hour that can be read."""
        why = ('--reason', 'los textos son largos y nadie más los espera hoy')

        def scenario(w):
            codes = []

            def then(minute):
                if minute == 61:
                    for by, *extra in (('cli-a', '--until', w.case_time(80), *why), ('cli-sup', '--until', w.case_time(80)),
                                       ('cli-sup', *why),
                                       ('cli-sup', '--until', 'luego', *why)):
                        codes.append(w.case_exit('reader', '--decide', 'justified', *extra, by=by)[0])
                    codes.append('reader' in w.stop())
            self.reader(w, 77, then)
            return codes, heard(w, 'supervisor', 'reader')
        self.assertEqual(self.replay(scenario), ([2, 2, 2, 2, True], [60]))


    def test_the_hour_that_is_given(self):
        """The next moment in which the wall says it, also after midnight; neither one that passed nor what is not an hour."""
        def scenario(w):
            from supervisor.bounded import account
            late = time.mktime((2027, 1, 1, 23, 50, 0, 0, 0, -1))
            hours = [account.hour(text, late) for text in ('00:15', ' 23:55 ', '23:50', '23:40', '12:00', '25:00', 'luego', None)]
            return [h and round((h - late) / 60) for h in hours]
        self.assertEqual(self.replay(scenario), [25, 5, None, None, None, None, None, None])


class RecordTest(ShareBase):
    def test_r16_1_a_hung_command_below_the_most(self):
        def scenario(w, without):
            if without:
                from supervisor.bounded import engine
                w.reviews.bounded = lambda name, default, *args: default
                engine.lines_for = lambda *args: ('', [])
            work = w.command('crawl', NEW).run()
            answers(w)
            w.run(29 if without else 110)
            until = [(m, who, text.replace(w.case.tmp, '')) for m, who, text in w.log if m < 30]
            if without:
                return until, None
            work.end(notify=True, code=143)
            w.run(0, minutes=[111])
            kept = json.dumps(events(w))
            return until, (minutes(w, events(w, 'answer', id='crawl', why='still')), events(w, 'notice', id='crawl', cls='recorded'),
                           minutes(w, events(w, 'notice', id='crawl', cls='recorded')), events(w, 'ended', id='crawl'),
                           [word for word in ('crawl.py', 'python3', w.case.tmp) if word in kept])
        today, _ = self.replay(scenario, True)
        now, (refusals, notices, told, ends, leaked) = self.replay(scenario, False)
        self.assertEqual(now, today)
        self.assertEqual(refusals[:1], [20])
        self.assertEqual(told, [30, 45, 60, 75, 90, 105])
        self.assertEqual({(n['kind'], n['measured'], n['procs'] > 0) for n in notices}, {('still', False, True)})
        self.assertEqual([(e['how'], e['code']) for e in ends], [('cut', 143)])
        self.assertEqual(leaked, [])

    def test_r16_2_the_file_cannot_be_written(self):
        def scenario(w, refuses):
            if refuses:
                w.case.write(folder(w), '')         # a file where the folder goes: nobody can write in it, root neither
            w.command('crawl', NEW).run()
            lost = w.command('lost', 'python3 publish.py', ['python3', 'publish.py']).run()
            w.say('cli-a', 'espero')
            w.run(56, lambda m: lost.end() if m == 17 else None)
            if refuses:
                os.unlink(folder(w))
            w.now += DAY
            days = check(w)[2]['days']
            return [(m, who, text.replace(w.case.tmp, '')) for m, who, text in w.log], len(days)
        told, days = self.replay(scenario, False)
        self.assertTrue(told)
        self.assertEqual(days, 1)
        self.assertEqual(self.replay(scenario, True), (told, 0))

    def test_r16_5_a_setting_alone(self):
        def scenario(w, rule):
            if rule:
                w.passed(w.case, rule)
            asks(w)
            w.command('crawl', NEW).run()
            answers(w)
            w.run(41)
            return minutes(w, events(w, 'notice', id='crawl', cls='recorded')), \
                [t for m, who, t in w.log if who == 'supervisor' and 'Haz que cambie' in t], w.listing()
        for rule in (0, 2):
            with self.subTest(rule=rule):
                recorded, told, listing = self.replay(scenario, rule)
                self.assertEqual((recorded, told), ([30], []))
                self.assertIn('solo se registra', listing)

    def test_r16c_once_it_speaks_the_answers_are_recorded(self):
        def scenario(w):
            helper = w.helper('worker', 'implementar la pantalla')
            w.say('cli-a', 'espero')
            out = []

            def script(minute):
                if minute < 14:
                    writes(w, helper, minute)
                if minute in (15, 30):
                    out.append(answer(w, 'worker')[0])
                if minute == 31:
                    out.append(answer(w, 'worker', verdict='zombi')[0])
            w.run(32, script)
            found = events(w, 'answer', id='worker')
            return [code == 0 for code in out], [(m, e['why']) for m, e in zip(minutes(w, found), found)]
        codes, told = simulate(self, scenario)
        self.assertEqual((codes, told), ([True, False, True], [(15, ''), (30, 'still')]))

    def test_r16b_trees_that_nobody_launched(self):
        """A browser under a shell that was left behind: the list asks about it, and the ceiling of D15 counts it."""
        def scenario(w, browser):
            if browser is not None:
                top = w.loose(['bash', '-c', 'open the page'], exe='/usr/bin/bash')
                child = w.pid()
                w.case.add_proc(child, top, ['page'], age=0)
                w.belongs(child, exe='/opt/chrome/chrome' if browser else '/usr/bin/python3')
            answers(w)
            w.run(41)
            _, text, figures = check(w)
            return {e.get('tree') for e in events(w, 'notice', cls='recorded')}, len(figures['trees']), text
        for browser, seen, count, words in ((True, {True}, 1, 'nadie lanzó como trabajo: '), (False, {False}, 0, 'ninguno era'),
                                            (None, set(), 0, 'no tiene datos para este techo')):
            with self.subTest(browser=browser):
                trees, over, text = self.replay(scenario, browser)
                self.assertEqual((trees, over), (seen, count), text)
                self.assertIn(words, text)

    def test_r16_12_what_only_looks_old(self):
        def scenario(w):
            chain(w, lambda n: (f'sleep 840; cat f{n}.log', ['sleep', '840']), until=150, said='cat: f.log: No such file or directory')
            recorded = events(w, 'notice', cls='recorded')
            return events(w, 'notice', cls='certain'), \
                [(e['id'], m) for e, m in zip(recorded, minutes(w, recorded)) if e['id'].startswith('try')], \
                [t for _, who, t in w.log if who == 'supervisor' and ('en cola' in t or 'orden try' in t)]
        certain, chained, told = self.replay(scenario)
        # every other one ends while its review is owed: the minute is the one of R1.10, and then one more for each pair
        self.assertEqual(chained, [(f'try{n}', 30 + 14 * (n - 1)) for n in range(1, 10, 2)])
        self.assertEqual((certain, told), ([], []))


class CertainTest(ShareBase):
    def test_an_end_nobody_saw_waits_for_its_reader(self):
        """Until every end that was written is read (GAPS W-77), one that nobody saw is recorded and wakes nobody."""
        def scenario(w):
            lost = w.command('lost', NEW).run()
            w.say('cli-a', 'espero')
            w.run(40, lambda m: lost.end() if m == 5 else None)
            return both(w, 'orden lost'), [(r['e'], r['how']) for r in events(w) if r.get('id') == 'lost' and r.get('how')]
        self.assertEqual(self.replay(scenario), (([], []), [('ended', 'lost'), ('case', 'lost'), ('notice', 'lost')]))

    @unittest.expectedFailure                   # GAPS W-77: an end nobody saw is only recorded for now
    def test_r16_8_an_end_nobody_saw(self):
        def scenario(w):
            lost = w.command('lost', NEW).run()
            w.say('cli-a', 'espero')
            w.run(40, lambda m: lost.end() if m == 5 else None)
            return both(w, 'orden lost'), [w.case_exit('lost', '--exit', 'not-needed', '--reason', reason, by='cli-sup')[0]
                                           for reason in ('ya no hace falta', 'la captura de facturas se retiró del menú ayer')]
        told, closed = self.replay(scenario)
        self.assertEqual((told, closed), simulate(self, scenario))
        self.assertTrue(told[0] and told[1], told)
        self.assertEqual(closed, [2, 0])

    def test_r16_8_ends_without_a_result(self):
        def scenario(w):
            failed = w.helper('failed', 'comparar las capturas')
            w.say('cli-a', 'espero')
            w.run(40, lambda m: w.provider_error(failed) if m == 5 else None)
            return both(w, 'ayudante failed'), w.case_exit('failed', '--exit', 'replaced', '--by', 'nobody')[0]

        def restarted(w):
            w.command('cut', NEW).run()
            w.say('cli-a', 'espero')
            w.run(40, lambda m: w.die() if m == 5 else w.revive() if m == 12 else None)
            return both(w, 'orden cut'), 'orden cut' in w.gate()
        told, closed = self.replay(scenario)
        self.assertEqual((told, closed), simulate(self, scenario))
        self.assertTrue(told[0] and told[1], told)
        self.assertEqual(closed, 2)
        cut = self.replay(restarted)
        self.assertEqual(cut, simulate(self, restarted))
        self.assertTrue(cut[0][0] and cut[0][1] and cut[1], cut)

    def test_r16_9_a_wait_for_nothing(self):
        from scripts.toolkit.tests.pieces.test_supervisor_waits import JOB_ID

        def scenario(w):
            w.case.add_job(JOB_ID)
            w.case.write(os.path.join(w.case.jobs, JOB_ID, 'exit.json'), json.dumps({'code': 0, 'ended': w.iso(w.now - 3600)}))
            w.command('ended', f'~/.claude/scripts/heavy-job wait {JOB_ID} --timeout 7200').run()
            w.command('unknown', '~/.claude/scripts/heavy-job wait 20261130-101500-ffffff --timeout 7200').run()
            answers(w)
            w.run(31)
            return heard(w, 'supervisor', 'orden ended'), heard(w, 'supervisor', 'orden unknown')
        # refused at 15, because what it waits for is over, and then the grace
        self.assertEqual(self.replay(scenario), ([25], [25]))

    def test_r16_10_hours_of_approvals(self):
        names = ('crawl', 'job', 'suite', 'server')

        def scenario(w):
            works = {'crawl': w.command('crawl', NEW).run(), 'suite': w.command('suite', 'python3 -m pytest tests', 'test').run()}
            w.command('job', QUEUED_JOB.format('job')).queue()
            w.command('server', 'npm run dev', ['node', 'vite']).run().listens(5173)
            answers(w)

            def script(minute):
                if works['suite'].alive:
                    works['suite'].advance()
                    works['crawl'].print(f'{minute + 1}/300 pages')
                if minute % 10 == 5:
                    w.moves()
                if minute == 226:
                    for name in ('crawl', 'suite'):
                        works[name].end(notify=True)
                    w.queue.pop('job')
                    w.works[2].end(notify=True)
            w.run(281, script)
            last = {name: [good for _, task, good, _ in w.answered if task == name][-1] for name in names}
            return {name: heard(w, 'supervisor', f'orden {name} ') for name in names}, last, \
                [(m, t) for m, who, t in w.log if who == 'supervisor']
        told, last, log = self.replay(scenario)
        for name, first in (('job', 120), ('crawl', 130), ('suite', 130), ('server', 250)):
            with self.subTest(name):
                until = 281 if name == 'server' else 226
                self.assertEqual([m for m in told[name] if m >= first], list(range(first, until, 15)))
                before = [t for m, t in log if m < first and f'orden {name} ' in t]
                self.assertEqual([t for t in before if 'dijo que acababa' not in t], [])
        self.assertEqual(last, dict.fromkeys(names, False))

    def test_r16_11_the_look_fails(self):
        def scenario(w):
            w.command('crawl', NEW).run()
            w.child_awake = False
            w.run(2)
            held = w.busy()
            w.run(5, None, range(3, 6))
            for handle in held:
                handle.close()
            return [m for m in w.told('supervisor', 'TASKOVERDUE')], w.text('supervisor', 4)
        told, text = self.replay(scenario)
        self.assertEqual(told, [4])
        self.assertIn('no se puede mirar', text)

    def test_r16c_a_look_that_fails_is_recorded(self):
        def scenario(w):
            w.command('crawl', NEW).run()
            w.child_awake = False
            w.run(2)
            held = w.busy()
            w.run(5, None, range(3, 6))
            for handle in held:
                handle.close()
            found = events(w, 'notice', fact='look')
            return minutes(w, found), [(e['cls'], e['session'], e['error']) for e in found], check(w)[2]['certain'].get('look')
        for speaks in (False, True):
            with self.subTest(speaks=speaks):
                self.assertEqual(simulate(self, scenario, speaks=speaks), ([4], [('certain', 'cli-a', 'TimeoutError')], 1))

    def test_r16_8_a_joined_session_closes_with_its_command(self):
        def scenario(w):
            w.join('local_b', 'cli-b')
            w.command('cut', NEW, session='cli-b').run()
            w.say('cli-b', 'espero')
            w.run(40, lambda m: w.die('cli-b') if m == 5 else w.revive('cli-b') if m == 12 else None)
            return heard(w, 'supervisor', 'orden cut'), 'orden cut' in w.gate('cli-b')
        told = self.replay(scenario)
        self.assertEqual(told, simulate(self, scenario))
        self.assertTrue(told[0] and told[1], told)


class RealCasesTest(ShareBase):
    """Four pieces of work that lasted for hours while their session called them correct, as they would go on the first day:
    the check has not passed, and the session answers `correcto` and nothing else."""

    def hears(self, scenario):
        def whole(w):
            w.child = lambda text: [plain(w, name, session=session) for name, session in going if f' {name}' in text]
            going = scenario(w)
            w.run(100)
            w.run(0, minutes=range(33 * 60 - 30, 33 * 60))
            told = heard(w, 'supervisor', f' {going[0][0]} ')
            return [m for m in told if m <= 100], [m for m in told if m > 100], w.text('supervisor', 40)
        return self.replay(whole)

    def every_fifteen(self, told, late):
        self.assertEqual(told, [40, 55, 70, 85, 100])
        self.assertEqual(len(late), 2, late)                # and 33 hours later it still does

    def test_a_cloud_build_that_never_starts(self):
        def scenario(w):
            w.cloud('queued')
            w.command('pump', f'~/.claude/scripts/cloud-tests build-wait {RUN_ID} --timeout 7200').run()
            return [(RUN_ID, 'cli-a')]                         # the wait and its run are one piece of work (R0c)
        told, late, _ = self.hears(scenario)
        self.every_fifteen(told, late)

    def test_a_job_queued_with_free_slots(self):
        def scenario(w):
            w.command('job', QUEUED_JOB.format('shots')).queue()
            w.holder = None
            return [('job', 'cli-a')]
        told, late, _ = self.hears(scenario)
        self.every_fifteen(told, late)

    def test_a_run_of_a_commit_left_behind(self):
        def scenario(w):
            w.cloud('sent')
            w.command('wait', f'~/.claude/scripts/cloud-tests wait {RUN_ID} --timeout 7200').run()
            return [(RUN_ID, 'cli-a')]
        told, late, _ = self.hears(scenario)
        self.every_fifteen(told, late)

    def test_a_run_that_this_machine_executes_is_one_piece(self):
        def scenario(w):
            w.cloud('sent', known=False)
            w.detached('20270101-090000-abcdef', ['python3', 'cloud-tests', '--repo', '/x', 'here-run', RUN_ID, 'a1b2token'])
            return [(RUN_ID, 'cli-a')]
        told, late, text = self.hears(scenario)
        self.every_fifteen(told, late)
        self.assertNotIn('here-run', text)

    def test_how_a_job_and_a_run_end(self):
        """What their own records say. A run that `cloud-tests` itself left out, as nobody waited for it, was not cut."""
        jobs = {'good': '20270101-090000-aaaaaa', 'red': '20270101-090000-bbbbbb', 'killed': '20270101-090000-cccccc'}
        runs = {'passed': ('done', {'result': {'exit': 0}}), 'here': ('local', {'result': {'exit': 1}}),
                'expired': ('expired', {}), 'outdated': ('expired', {'expired_reason': 'outdated'})}

        def scenario(w):
            works = {name: w.detached(job, ['python3', f'{name}.py']) for name, job in jobs.items()}
            for name in runs:
                w.cloud('sent', run=f'run-{name}')
            path = os.path.join(w.case.cloud_state_dir, f'{w.case.key}.json')

            def script(minute):
                if minute != 5:
                    return
                for (name, job), code in zip(jobs.items(), (0, 1, 137)):
                    w.remove(works[name])
                    w.remove(json.load(open(os.path.join(w.case.jobs, job, 'runner.json')))['pid'])
                    w.case.write(os.path.join(w.case.jobs, job, 'exit.json'), json.dumps({'code': code, 'ended': w.now}))
                table = json.load(open(path))
                for name, (state, more) in runs.items():
                    table['runs'][f'run-{name}'].update(more, state=state, finished=w.iso())
                w.case.write(path, json.dumps(table))
            w.run(40, script)
            names = {**{job: name for name, job in jobs.items()}, **{f'run-{name}': name for name in runs}}
            return {names[e['id']]: (e['how'], e['code']) for e in events(w, 'ended')}
        self.assertEqual(self.replay(scenario), {'good': ('result', 0), 'red': ('result', 1), 'killed': ('cut', 137), 'passed': ('result', 0),
                                                 'here': ('result', 1), 'expired': ('cut', None), 'outdated': ('neither', None)})

    def test_a_helper_that_fails_between_two_looks(self):
        """It was never seen alive: it is told all the same, once its session has had its time to take it up."""
        def scenario(w, fails):
            w.say('cli-a', 'espero')

            def script(minute):
                if minute == 3:
                    helper = w.helper('brief', 'comparar las capturas')
                    w.provider_error(helper) if fails else w.say(helper, 'Comparadas: no hay diferencias.')
                    w.meta(helper, finished=True)
            w.run(40, script)
            return [e['how'] for e in events(w, 'ended', id='brief')], [bool(t) for t in both(w, 'ayudante brief')]
        self.assertEqual(self.replay(scenario, True), (['environment'], [True, True]))
        self.assertEqual(self.replay(scenario, False), ([], [False, False]))

    def test_what_would_be_answered_of_a_test(self):
        """Only recorded: one that advances would be given the time it needs, and one that stopped would not."""
        def scenario(w, until):
            work = w.command('suite', 'bash run_suite.sh', 'test').run()
            w.say('cli-a', 'espero')
            w.run(100, lambda m: work.advance() if m < until else None)
            return [(m, e['why']) for e in events(w, 'answer', id='suite') for m in minutes(w, [e])]
        # at its limit both get time, as both had advanced; the one that stopped is not correct any more at the next one
        self.assertEqual(self.replay(scenario, 999), [(30, '')])
        self.assertEqual(self.replay(scenario, 20), [(30, ''), (60, 'still'), (75, 'still'), (90, 'still')])

    def test_who_gives_time_after_three_cut_tries(self):
        """Not its session: whoever supervises it (R15)."""
        def scenario(w):
            runs, given = [], []

            def script(minute):
                if minute % 5 == 0 and minute <= 15:
                    if runs:
                        runs[-1].end(notify=True, code=137)
                    runs.append(w.command(f'run{minute}', 'timeout 900 node shots.js').run())
                if minute == 18:
                    given.extend(answer(w, 'run15', '--expect-min', '40', by=by)[:2] for by in ('cli-a', 'cli-sup'))
            w.run(20, script)
            return given
        own, other = simulate(self, scenario)
        self.assertEqual((own[0], other[0]), (2, 0))
        self.assertIn('intentos cortados', own[1])

    def test_an_error_does_not_end_the_watcher_in_silence(self):
        """Neither one of the cleaning nor one of a look: the next look goes on. One that lasts ends it, and says so."""
        def scenario(w, broken, times):
            w.command('index', 'python3 index.py', ['python3', 'index.py']).run()
            w.child_awake = False
            w.run(16)
            real, calls = getattr(w.reviews, broken), []

            def failing(*args, **kw):
                calls.append(1)
                if len(calls) <= times:
                    raise OSError('the disk does not answer')
                return real(*args, **kw)
            setattr(w.reviews, broken, failing)
            w.watcher(False)
            try:
                return 'orden index' in w.reviews.watch('cli-a', w.case.repo_dir, 0), len(calls)
            except OSError:
                return 'raised', len(calls)
        for speaks in (True, False):
            self.assertEqual(simulate(self, scenario, 'sweep', 1, speaks=speaks), (True, 1))
            self.assertEqual(simulate(self, scenario, 'due_now', 2, speaks=speaks), (True, 3))
        raised, looks = self.replay(scenario, 'due_now', 10 ** 6)
        self.assertEqual(raised, 'raised')
        self.assertLessEqual(looks, 60)

    def test_what_cannot_be_parked(self):
        """What executes, and what waits in a queue while its session does nothing else."""
        def scenario(w):
            w.command('index', 'python3 index.py', ['python3', 'index.py']).run()
            w.command('shots', QUEUED_JOB.format('shots')).queue()
            w.say('cli-a', 'espero')
            w.run(20)
            return [answer(w, name, '--exit', 'park', verdict='atascada')[:2] for name in ('index', 'shots')]
        (runs, said), (idle, why) = simulate(self, scenario)
        self.assertEqual((runs, idle), (2, 2))
        self.assertIn('solo se aparca lo que espera en una cola', said)
        self.assertIn('habéis producido nada en otra cosa', why)

    def test_a_file_that_starts_again(self):
        """A program that writes its log anew goes on being read: its counter is over what it had reached."""
        def scenario(w):
            work = w.command('index', 'python3 index.py', ['python3', 'index.py']).run()

            def script(minute):
                if minute <= 5:
                    work.print(f'{minute}/900 ' + 'página leída del catálogo ' * 20)
                if minute == 12:
                    w.case.write(work.output, '400/900 páginas\n')
                    os.utime(work.output, (w.now, w.now))
            w.say('cli-a', 'espero')
            w.run(14, script)
            return w.listing(), [w.case_time(m) for m in (5, 12)]
        text, (before, after) = simulate(self, scenario)
        self.assertIn(f'último avance medido a las {after}', text)

    def test_the_list_of_tasks_once_the_limits_speak(self):
        """The work that is owed, the one that is not, and the case of what nobody saw ending, in both forms of the list."""
        def scenario(w):
            lost = w.command('lost', NEW).run()
            w.command('index', 'python3 index.py', ['python3', 'index.py']).run()
            w.say('cli-a', 'espero')
            w.run(22, lambda m: lost.end() if m == 3 else None)
            w.command('fresh', 'python3 fresh.py', ['python3', 'fresh.py']).run()
            w.run(0, minutes=range(23, 25))
            shown = w.cli_call('review', '--session', 'cli-a', '--dir', w.case.repo_dir)
            return shown, json.loads(w.cli_call('review', '--session', 'cli-a', '--dir', w.case.repo_dir, '--json')[1])
        (code, text), rows = simulate(self, scenario)
        self.assertEqual(code, 0)
        self.assertRegex(text, r'(?m)^DUE .*index')
        self.assertRegex(text, r'(?m)^OK .*fresh')
        self.assertRegex(text, r'(?m)^CASO .*lost')
        # a case has no clock of its own: it is open until somebody closes it, and says how its work ended
        self.assertEqual({r['id']: r.get('how') or bool(r['due']) for r in rows}, {'index': True, 'fresh': False, 'lost': 'lost'})

    def test_a_helper_session_that_only_waits(self):
        def scenario(w):
            w.join('local_b', 'cli-b')
            w.command('idle', 'until [ -f /tmp/next-order ]; do sleep 20; done', ['sleep', '20'], session='cli-b').run()
            return [('idle', 'cli-b')]
        told, late, text = self.hears(scenario)
        self.every_fifteen(told, late)
        self.assertIn('local_b', text)


class CheckTest(ShareBase):
    def test_r16_3_too_few_records(self):
        def scenario(w, case):
            if case == 'half':
                days = written(w)
                path = os.path.join(folder(w), time.strftime('%Y-%m-%d', time.localtime(days[0])) + '.jsonl')
                os.truncate(path, os.path.getsize(path) // 2 - 7)
            elif case != 'none':
                written(w, days=6 if case == 'day' else 7, tasks=999 if case == 'task' else 1000)
            asks(w)
            code, text, _ = check(w, *PROVOKED)
            return code, switched_on(w), text
        for case, words in (('none', ['0 de 7', '0 de 1000']), ('half', ['6 de 7']), ('day', ['6 de 7']), ('task', ['999 de 1000'])):
            with self.subTest(case):
                code, on, text = self.replay(scenario, case)
                self.assertEqual((code, on), (1, False), text)
                for word in words:
                    self.assertIn(word, text)

    def over(self, more):
        """(exit code, switched on, text, figures, records kept) of a check with enough records and `more`."""
        def scenario(w):
            written(w, more=more)
            before = len(events(w))
            asks(w)
            failed = w.helper('failed', 'comparar las capturas')
            code, text, figures = check(w, *PROVOKED)
            w.say('cli-a', 'espero')
            w.run(26, lambda m: w.provider_error(failed) if m == 2 else None)
            return code, switched_on(w), text, figures, len(events(w)) >= before, bool(heard(w, 'supervisor', 'ayudante failed'))
        return self.replay(scenario)

    def test_r16_4_over_a_ceiling(self):
        def hung(count):
            # one line for each, a few a day, in so many projects that only the share of the tasks counts
            return lambda days: [notice(days[n % 7] + n % 3600, f'task-{n}', project=f'p{n}') for n in range(count)]
        code, on, text, figures, kept, certain = self.over(hung(51))
        self.assertEqual((code, on, kept, certain), (1, False, True, True), text)
        for word in ('51 de 1000', '5 %', 'task-50'):
            self.assertIn(word, text)
        self.assertEqual(self.over(hung(50))[0], 0)

        def lines(count, **fields):
            return lambda days: [notice(days[2] + 900 * n, 'task-2', age=30 + 15 * n, **fields) for n in range(count)]
        code, on, text, figures, kept, certain = self.over(lines(9))
        self.assertEqual((code, on, kept, certain), (1, False, True, True), text)
        for word in ('9 líneas', 'máximo 8', 'task-2'):
            self.assertIn(word, text)
        self.assertEqual(self.over(lines(8))[0], 0)
        # those of an account or of the age count as well
        self.assertEqual(self.over(lines(9, cls='certain', fact='account'))[0], 1)

    def test_r16_4_past_their_limit_they_count(self):
        """Tasks that were past the most when they were told are in the 5 % as the others."""
        code, _, text, figures, *_ = self.over(lambda days: [
            notice(days[n % 7] + n % 3600, f'task-{n}', age=130, project=f'p{n}', limit=7200) for n in range(51)])
        self.assertEqual((code, figures['hung']['told']), (1, 51), text)

    def test_r16_4_answers_refused(self):
        def rows(count):
            return lambda days: [ended(days[0] + n, f'helper-{n}', type='agent') for n in range(100)] + [
                {'t': days[0] + n, 'e': 'answer', 'rule': 1, 'id': f'helper-{n}', 'type': 'agent', 'session': 'cli-x',
                 'project': 'demo', 'why': 'still' if n < count else ''} for n in range(100)]
        code, _, text, *_ = self.over(rows(6))
        self.assertEqual(code, 1, text)
        self.assertIn('6 de 100', text)
        self.assertEqual(self.over(rows(5))[0], 0)

    def test_r16_6_a_rule_that_never_speaks(self):
        def scenario(w, extra):
            written(w, hangs=False)
            code, text, _ = check(w, *extra)
            return code, switched_on(w), text
        code, on, text = self.replay(scenario, PROVOKED)
        self.assertEqual((code, on), (1, False), text)
        for name in HANGS:
            self.assertIn(name, text)
        code, on, text = self.replay(scenario, [])
        self.assertEqual((code, on), (1, False), text)
        self.assertIn('--provoked', text)

    def test_r16_7_it_passes(self):
        def scenario(w):
            written(w)
            asks(w)
            code, text, _ = check(w, *PROVOKED)
            w.command('crawl', NEW).run()
            answers(w)
            w.run(31)
            return code, text, switched_on(w), both(w, 'orden crawl')
        code, text, on, told = self.replay(scenario)
        self.assertEqual((code, on, told), (0, True, ([15, 20], [30])), text)

    def test_r16_13_the_end_was_seen_later(self):
        def scenario(w):
            written(w)
            works = {name: w.command(name, f'python3 {name}.py', ['python3', f'{name}.py']).run() for name in ('early', 'other')}
            w.say('cli-a', 'espero')

            def script(minute):
                if minute == 10:
                    works['early'].end()
                if minute == 30:
                    works['other'].end()
                if minute == 40:
                    w.now -= 30 * 60                     # the notice says when the command ended, not when it was read
                    w.notify('cli-a', works['early'].call, 'early', 0)
                    w.now += 30 * 60
            w.run(45, script)
            code, text, figures = check(w, *PROVOKED)
            return code, switched_on(w), text, figures, heard(w, 'supervisor', 'orden other'), w.case_time(10)
        # with the limits switched on before: while they record, an end nobody saw is told to nobody for now (GAPS W-77)
        code, on, text, figures, other, seen = simulate(self, scenario)
        self.assertEqual((code, on, len(figures['false'])), (1, True, 1), text)
        self.assertEqual(figures['false'][0]['id'], 'early')
        self.assertIn('1 aviso seguro falso', text)
        self.assertIn(seen, text)
        self.assertTrue(other)

    def test_r16_14_healthy_and_very_long(self):
        def scenario(w):
            written(w)
            build = w.command('build', 'gradle assembleDebug', COMPILER).run()
            answers(w)

            def script(minute):
                if minute < 150:
                    build.advance()
                elif minute == 150:
                    build.end(notify=True)
            w.run(152, script)
            _, text, figures = check(w, *PROVOKED)
            return heard(w, 'supervisor', 'orden build'), figures, text
        told, figures, text = self.replay(scenario)
        self.assertIn(130, told)
        self.assertEqual(figures['false'], [], text)
        self.assertEqual(sum(sum(days.values()) for days in figures['lines'].values()), len(told), text)

    def test_r16_20_a_replay_that_could_not_measure(self):
        def scenario(w):
            noon = time.mktime(time.localtime(w.now)[:3] + (12, 0, 0, 0, 0, -1))
            silent = 60
            rows = []
            for n in range(1050):
                took = 40 if n < silent else 5
                start = noon - (7 - n % 7) * DAY + 30 * (n // 7)
                call, task = f'toolu_old{n}', f'old{n}'
                rows += [(start, 'assistant', [{'type': 'tool_use', 'id': call, 'name': 'Bash', 'input':
                                                {'command': f'python3 {WORDS[n % 300]}{WORDS[n // 300]}.py', 'run_in_background': True}}]),
                         (start + 1, 'user', [{'type': 'tool_result', 'tool_use_id': call,
                                               'content': f'Command running in background with ID: {task}'}]),
                         (start + took * 60, 'user', f'<task-notification><task-id>{task}</task-id><tool-use-id>{call}</tool-use-id>'
                                                     '<summary>completed (exit code 0)</summary></task-notification>')]
            for at, kind, content in sorted(rows, key=lambda r: r[0]):
                w.record('cli-old', kind, content, at)
            code, text, figures = check(w, '--replay', *PROVOKED)
            return code, switched_on(w), text, figures
        code, on, text, figures = self.replay(scenario)
        self.assertEqual((code, on), (1, False), text)
        self.assertEqual((figures['tasks'], len(figures['days']), figures['hung']['told'], figures['hung']['unmeasured']),
                         (1050, 7, 60, 60), text)
        # nobody knows of those 60: of the rest, none was told, and the check still fails (R16b)
        self.assertEqual((figures['hung']['known'], figures['hung']['known_of']), (0, 990))
        self.assertIn('60 de ellas sin medir: no se sabe si avanzaban', text)
        self.assertRegex(text, r'60 de 1050 .*60 de ellas sin medir')

    def rebuilt(self, build):
        """(the rows of each task, the days that count, the notes) of a replay of what `build(w, noon)` left, a day before."""
        def scenario(w):
            from supervisor.bounded import replay
            build(w, time.mktime(time.localtime(w.now)[:3] + (12, 0, 0, 0, 0, -1)) - DAY)
            rows, days, notes = replay.rebuilt(w.now, 7)
            return [{k: r.get(k) for k in ('id', 'e', 'why', 't', 'start', 'queued', 'line', 'mode', 'how', 'code', 'measured')}
                    for r in rows], days, notes
        return self.replay(scenario)

    def test_r16b_a_helper_woken_the_next_day_is_another_time(self):
        """The hours between its last answer and the next are nobody's work, also when what woke it was not kept."""
        def build(w, noon):
            path = w.helper('sleeper', 'implementar la pantalla')
            os.truncate(w.transcript(path), 0)

            def turn(begin, message):
                for n in range(10):
                    at, call = begin + 300 * n, f'{message}-{n}'
                    w.record(path, 'assistant', [{'type': 'tool_use', 'id': call, 'name': 'Write', 'input': {
                        'file_path': f'/x/{call}.py', 'content': f'def {WORDS[n]}_{message}(): pass'}}], at)
                    w.record(path, 'user', [{'type': 'tool_result', 'tool_use_id': call, 'content': 'ok'}], at + 1)
                w.record(path, 'assistant', [{'type': 'text', 'text': 'Hecho.'}], begin + 3000,
                         message={'id': message, 'role': 'assistant', 'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'Hecho.'}]})
            w.record(path, 'user', 'implementar la pantalla', noon - 20 * 3600)
            turn(noon - 20 * 3600 + 5, 'alpha')
            turn(noon, 'beta')
            w.meta(path, finished=True)
        rows, _, _ = self.rebuilt(build)
        mine = [r for r in rows if r['id'] == 'sleeper']
        self.assertEqual([r['how'] for r in mine if r['e'] == 'ended'], ['result', 'result'])
        self.assertEqual({r['why'] for r in mine if r['e'] == 'answer'}, {''})
        self.assertEqual([r for r in mine if r['e'] == 'notice'], [])

    def test_r16b_it_reads_the_queue_and_the_cloud(self):
        def build(w, noon):
            w.record('cli-old', 'assistant', [{'type': 'tool_use', 'id': 'call-job', 'name': 'Bash', 'input': {
                'command': QUEUED_JOB.format('shots'), 'run_in_background': True}}], noon)
            w.record('cli-old', 'user', [{'type': 'tool_result', 'tool_use_id': 'call-job',
                                          'content': 'Command running in background with ID: job'}], noon + 1)
            w.record('cli-old', 'user', '<task-notification><task-id>job</task-id><status>completed</status><summary>completed '
                                        '(exit code 0)</summary></task-notification>', noon + 3600)
            steps = [('mine', 'queued', 5), ('mine', 'admitted', 2700), ('mine', 'ended', 3590)]
            steps += [(f'other{n}', kind, 600 * n + 10 * k) for n in range(1, 5) for k, kind in enumerate(('queued', 'admitted', 'ended'))]
            w.case.write(w.case.env['HEAVY_JOB_HISTORY'], 'not a record\n' + ''.join(
                json.dumps({'job': job, 'event': kind, 't': noon + at, 'pool': 'heavy', 'label': 'shots' if job == 'mine' else 'x'}) + '\n'
                for job, kind, at in sorted(steps, key=lambda s: s[2])))
            w.cloud('done')
            path = os.path.join(w.case.cloud_state_dir, f'{w.case.key}.json')
            table = json.load(open(path))
            table['runs'][RUN_ID].update(created=w.iso(noon), dispatched=w.iso(noon + 2400), finished=w.iso(noon + 4200),
                                         result={'exit': 0})
            w.case.write(path, json.dumps(table))
        rows, _, _ = self.rebuilt(build)
        for task, pool in (('job', 'heavy'), (RUN_ID, 'nube ')):
            with self.subTest(task):
                mine = [r for r in rows if r['id'] == task]
                waited = [r for r in mine if r['e'] == 'answer' and r['queued']]
                self.assertTrue(waited and all(r['line'].startswith(pool) for r in waited), mine)
                self.assertEqual([(r['how'], r['code']) for r in mine if r['e'] == 'ended'], [('result', 0)])

    def test_r16b_a_day_that_cannot_be_read_does_not_count(self):
        def build(w, noon):
            for n in range(6):
                w.record('cli-old', 'user', 'hola', noon - n * DAY)
            with open(w.transcript('cli-old'), 'a') as fh:
                fh.write('{"type":"user","timestamp":"' + time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(noon)) + '","mess\n')
        _, days, notes = self.rebuilt(build)
        self.assertEqual(len(days), 5)
        self.assertEqual(len(notes), 2, notes)
        self.assertTrue(any('no se pudo leer entero' in n for n in notes) and any('no queda ningún registro' in n for n in notes), notes)


if __name__ == '__main__':
    import unittest
    unittest.main()


class OwnerTest(ShareBase):
    """Past the most, the hour is signed by somebody else; without one, the owner of the machine hears of it once (R16e)."""
    WHY = ('--reason', 'hoy')

    def dog(self, w, minute):
        """The timer of the watchdog, every 10 minutes, through its own command."""
        if minute % 10 == 0:
            w.cli_call('watchdog', '--notify')

    def owner(self, w):
        return [(m, text) for m, who, text in w.log if who == 'owner' and ('La supervisión ha fallado' in text or 'cortado' in text)]

    def hangs(self, w, whose):
        """A command that prints nothing, of each one of R16.27, and a look at the machine each 10 minutes."""
        session = 'cli-sup' if whose == 'own' else 'cli-a'
        if whose == 'own':
            w.rows.append({'id': 'local_sup', 'cli': 'cli-sup', 'cwd': w.case.repo_dir, 'live': True, 'title': 'Supervisión',
                           'transcript': None})
        work = w.command('crawl', NEW, session=session).run()
        if whose in ('alone', 'dead'):
            w.unsupervised()
        return work

    def signed(self, w, thread, *extra, session='cli-a', task='crawl'):
        """`--decide` ordered by a thread, as the CLI writes it before it runs."""
        call = w.call(thread, 'Bash', {'command': f'supervisor-lock review --session {session} --task {task} --decide justified'},
                      result=None)
        out = w.case_exit(task, '--decide', 'justified', *extra, *self.WHY, by=session, session=session)
        w.answer(thread, call)
        return out

    def test_r16_26_nobody_approves_its_own(self):
        def scenario(w, whose):
            session, said = 'cli-sup' if whose == 'own' else 'cli-a', {}
            if whose == 'own':
                w.rows.append({'id': 'local_sup', 'cli': 'cli-sup', 'cwd': w.case.repo_dir, 'live': True, 'title': 'Supervisión',
                               'transcript': None})
            else:
                w.unsupervised()
            helper = w.helper('worker', 'implementar la pantalla', session=session)
            judge = w.helper('judge', 'revisar lo que tarda', session=session)

            def script(minute):
                writes(w, helper, minute)
                if minute == 125:
                    hour = ('--until', w.case_time(200))
                    said['self'] = self.signed(w, session, *hour, session=session, task='worker')[0]
                    said['more'] = answer(w, 'worker', '--expect-min', '150', session=session)[0]
                    said['helper'] = self.signed(w, helper, *hour, session=session, task='worker')[0]
                    said['nobody'] = w.case_exit('worker', '--decide', 'justified', *hour, *self.WHY, by=session, session=session)[0]
                    said['judge'] = self.signed(w, judge, *hour, session=session, task='worker')[0]
            w.run(0, script, range(5, 130, 5))
            return said
        for whose in ('own', 'alone'):
            with self.subTest(whose=whose):
                self.assertEqual(self.replay(scenario, whose), {'self': 2, 'more': 2, 'helper': 2, 'nobody': 2, 'judge': 0})

    def test_r16_27_one_notice(self):
        def scenario(w, whose):
            self.hangs(w, whose)

            def script(minute):
                if minute == 20 and whose == 'dead':        # what the session left goes on without it
                    w.detached('left', ['python3', 'publish.py'], kind='other')
                if minute == 30 and whose == 'dead':
                    w.die()
                self.dog(w, minute)
            w.run(0, script, range(0, 28 * 60 + 1, 10))
            return self.owner(w)
        for whose, at in (('own', 180), ('alone', 180), ('dead', 200), ('silent', 180)):
            with self.subTest(whose=whose):
                told = self.replay(scenario, whose)
                self.assertEqual([m for m, _ in told], [at])
                self.assertIn('demo', told[0][1])
                self.assertIn('3 h', told[0][1])

    def test_r16_44_the_first_hour_of_the_rule(self):
        """Work that was already past its most when the rule arrived: its supervision is asked first, and has its hour."""
        def scenario(w, decided):
            self.hangs(w, 'silent')
            w.case.write(os.path.join(w.case.env['SUPERVISOR_LOCK_HOME'], 'reviews', 'first-round.json'), json.dumps({'at': w.case.now + 200 * 60}))

            def script(minute):
                if minute == 230 and decided:
                    w.case_exit('crawl', '--decide', 'justified', '--until', w.case_time(300), *self.WHY, by='cli-sup')
                if minute >= 200:
                    self.dog(w, minute)
            w.run(0, script, range(0, 291, 10))
            return [m for m, _ in self.owner(w)]
        self.assertEqual(self.replay(scenario, False), [260])
        self.assertEqual(self.replay(scenario, True), [])

    def test_r16_28_decided(self):
        def scenario(w, ends):
            work = self.hangs(w, 'silent')

            def script(minute):
                if minute == 150:
                    w.case_exit('crawl', '--decide', 'justified', '--until', w.case_time(300), *self.WHY, by='cli-sup')
                if minute == ends:
                    work.end()
                self.dog(w, minute)
            w.run(0, script, range(0, 421, 10))
            return [m for m, _ in self.owner(w)]
        self.assertEqual(self.replay(scenario, None), [360])
        self.assertEqual(self.replay(scenario, 290), [])

    def test_r16_28_said_that_it_was_stopped(self):
        """It puts the notice off once, and not each time that it is said."""
        def scenario(w):
            self.hangs(w, 'silent')

            def script(minute):
                if minute in (170, 230, 290):
                    w.case_exit('crawl', '--decide', 'stopped', by='cli-sup')
                self.dog(w, minute)
            w.run(0, script, range(0, 421, 10))
            return [m for m, _ in self.owner(w)]
        self.assertEqual(self.replay(scenario), [250])

    def test_r16_29_several_at_once(self):
        def scenario(w, paused):
            w.loose(['python3', 'left_behind.py'], exe='/usr/bin/python3', session='cli-gone')
            if paused:
                w.providers.pause_of = lambda checkout: {'paused_at': 'x'}

            def script(minute):
                if minute == 120:
                    self.hangs(w, 'alone')
                self.dog(w, minute)
            w.run(0, script, range(0, 361, 10))
            return self.owner(w)
        told = self.replay(scenario, False)
        self.assertEqual([m for m, _ in told], [300])
        self.assertIn('crawl', told[0][1])
        self.assertIn('left_behind', told[0][1])
        self.assertEqual(self.replay(scenario, True), [])

    def test_r16_33_cut_with_its_session(self):
        """Only a session that died by itself, with long work, interrupts the owner, and it asks him nothing."""
        def scenario(w, alone, at, archived, supervised):
            w.command('crawl', NEW).run()
            if not supervised:
                w.unsupervised()

            def script(minute):
                if minute == at:
                    w.die(alone=alone)
                    if archived:
                        path = os.path.join(w.case.tmp, 'app', 'x', 'y', 'local_a.json')
                        with open(path) as fh:
                            record = dict(json.load(fh), isArchived=True)
                        w.case.write(path, json.dumps(record))
                self.dog(w, minute)
            w.run(0, script, range(0, 26 * 60 + 1, 10))
            from supervisor.bounded import owner as bounded
            from supervisor import report_render
            cut = bounded.cut(bounded.goals.key_of(w.case.repo_dir), w.start + at * 60 + 7200)
            return self.owner(w), list(w.screen.values()), [c['title'] for c in cut], report_render._section_work(
                {'work': {'cut': [{'title': c['title'], 'at': '10:00'} for c in cut]}}, 8)
        told, screen, cut, shown = self.replay(scenario, True, 30, False, False)
        self.assertEqual([m for m, _ in told], [90])
        for word in ('crawl', 'demo', '«Capturas»', '21 min', 'No tienes que decidir nada'):
            self.assertIn(word, told[0][1])
        self.assertNotIn('needs', screen[0])
        self.assertEqual(len(cut), 1)
        self.assertIn('crawl', '\n'.join(shown))
        for name, case in (('closed', (False, 30, False, False)), ('short', (True, 10, False, False)),
                           ('archived', (True, 30, True, False)), ('supervised', (True, 30, False, True))):
            with self.subTest(name):
                told, _, cut, _ = self.replay(scenario, *case)
                self.assertEqual((told, len(cut)), ([], 1))

    def test_r16_34_one_notice_for_each_and_withdrawn(self):
        """With the notice center: a key for each, taken away when it is decided, when it is gone, and not when nobody could look."""
        def scenario(w, how):
            w.groups = True
            works, seen = [self.hangs(w, 'silent'), w.command('publish', 'python3 publish.py', ['python3', 'publish.py']).run()], {}

            def script(minute):
                if minute == 200 and how == 'decided':
                    w.case_exit('crawl', '--decide', 'justified', '--until', w.case_time(350), *self.WHY, by='cli-sup')
                if minute == 200 and how == 'gone':
                    works[0].end()
                if minute == 200 and how == 'blind':
                    engine = importlib.import_module(w.reviews.__package__ + '.bounded.engine')
                    engine.look = lambda *a: (_ for _ in ()).throw(PermissionError('denied'))
                self.dog(w, minute)
                seen[minute] = sorted(n['title'].rsplit(' ', 1)[-1].split('.')[0] for n in w.screen.values())
            w.run(0, script, range(0, 251, 10))
            return seen[170], seen[190], seen[210], all(n['needs'].startswith('hand:') for n in w.screen.values())
        for how, left in (('decided', ['publish']), ('gone', ['publish']), ('blind', ['crawl', 'publish'])):
            with self.subTest(how):
                self.assertEqual(self.replay(scenario, how), ([], ['crawl', 'publish'], left, True))

    def test_r16_34_through_the_notice_center(self):
        """The same with the real command of the center and its store."""
        def scenario(w, folder):
            for name, real in w.center.items():
                setattr(w.providers, name, real)
            os.environ.pop('SUPERVISOR_NOTIFY', None)
            os.environ.update(NOTICES_HOME=folder, NOTICES_NOTIFY_SEND='/nonexistent/notify-send')
            self.hangs(w, 'silent')
            seen = {}

            def opened():
                out = subprocess.run([w.providers._notices().NOTICE, 'list', '--json'], capture_output=True, text=True, timeout=30).stdout
                return [(i['key'], i['needs'][:5]) for i in json.loads(out) if i['key'].startswith('work:')]

            def script(minute):
                if minute == 200:
                    w.case_exit('crawl', '--decide', 'justified', '--until', w.case_time(350), *self.WHY, by='cli-sup')
                if minute >= 170:
                    self.dog(w, minute)
                    seen[minute] = opened()
            w.run(0, script, range(0, 211, 10))
            return seen[170], seen[190], seen[210]
        before, while_it_hangs, after = self.replay(scenario, tempfile.mkdtemp(prefix='center-', dir=self.tmp))
        self.assertEqual((before, [need for _, need in while_it_hangs], after), ([], ['hand:'], []))

    def test_r16_31_what_cannot_be_read(self):
        """A record that cannot be read, and a look that fails whole: an hour of it reaches the owner, once in a day."""
        def scenario(w, whole):
            helper = w.helper('worker', 'implementar la pantalla')
            w.unsupervised()
            path = w.transcript(helper)
            def script(minute):
                if minute == 20:
                    unreadable(path)
                if minute >= 20:                            # it goes on writing, and nobody can read it
                    os.utime(path, (w.now, w.now))
                if minute == 20 and whole:
                    engine = importlib.import_module(w.reviews.__package__ + '.bounded.engine')
                    engine.look = lambda *a: (_ for _ in ()).throw(PermissionError('denied'))
                self.dog(w, minute)
            w.run(0, script, range(0, 181, 10))
            return self.owner(w)
        for whole in (False, True):
            with self.subTest(whole=whole):
                told = self.replay(scenario, whole)
                self.assertEqual([m for m, _ in told], [80])
                self.assertIn('no se puede leer', told[0][1])

    def test_r16_31_its_own_record(self):
        """What the record of the session itself does not say hides nothing of its work, with the check passed or not."""
        def scenario(w):
            w.command('crawl', NEW).run()
            w.say('cli-a', 'espero')
            w.run(5)
            path = w.transcript('cli-a')
            unreadable(path)
            w.now = w.case.now = w.start + 20 * 60
            return 'crawl' in w.reviews.due_now('cli-a', w.case.repo_dir, True, w.now, w.reviews.stalls.Machine())[1]
        self.assertTrue(self.replay(scenario))
        self.assertTrue(simulate(self, scenario))

    def test_r16_32_a_review_that_nobody_attends_within_the_hour(self):
        """The hour quiets the supervisor only while the session answers (the contract of the backup)."""
        def scenario(w, answers):
            w.command('crawl', NEW).run()
            if answers:
                answering(w, 'crawl')

            def script(minute):
                if minute == 41:
                    w.case_exit('crawl', '--decide', 'justified', '--until', w.case_time(160), *self.WHY, by='cli-sup')
            w.run(155, script)
            return [m for m in w.told('supervisor') if m > 41]
        self.assertEqual(simulate(self, scenario, True), [])
        self.assertNotEqual(simulate(self, scenario, False), [])

    def test_r16_30_the_hours_of_a_supervisor(self):
        def scenario(w):
            helper, said = w.helper('worker', 'implementar la pantalla'), {}
            w.command('web', 'python3 serve.py', ['python3', 'serve.py']).run().listens(8123)

            def script(minute):
                writes(w, helper, minute)
                if minute == 60:
                    for hours in (5, 3):
                        for task in ('worker', 'web'):
                            said[task, hours] = w.case_exit(task, '--decide', 'justified', '--until', w.case_time(60 + hours * 60),
                                                            '--reason', f'para {task}', by='cli-sup')[0]
            w.run(0, script, range(0, 66, 5))
            from supervisor import lock, report_render, reports
            owner = next(iter(lock.read_locks().values()))
            shown = '\n'.join(report_render._section_work({'work': {'justified': reports._justified(owner, w.now)}}, 8))
            w.now += 4 * 3600
            return said, shown, [w.case_time(240)], reports._justified(owner, w.now)
        said, shown, hours, later = self.replay(scenario)
        self.assertEqual(said, {('worker', 5): 2, ('web', 5): 0, ('worker', 3): 0, ('web', 3): 0})
        for word in ('para worker', 'para web', *hours):
            self.assertIn(word, shown)
        self.assertEqual(later, [])
