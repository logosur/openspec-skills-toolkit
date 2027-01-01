"""All the time that agents can give one piece of work, together (R16f): however many sign, however often and however it is
started again, it is cut. Only an order of the owner, named by the id of his message, lets it go on."""
import json
import os
import re
import time

from scripts.toolkit.tests.pieces.background_world import simulate
from scripts.toolkit.tests.pieces.test_background_attacks import AttackBase
from scripts.toolkit.tests.pieces.test_background_replays import answer, answering, killed, refused, writes

STEP = 5
WHY = ('--reason', 'avanza en cada paso y falta la última parte')
SPENT, CUT = 'ha gastado todo el tiempo que se le puede dar', 'se corta ahora'
LOOK = 'mira ahora si hay uno en curso'
FAILED = 'La supervisión ha fallado'


class TotalBase(AttackBase):
    def owner(self, w):
        return [m for m, who, text in w.log if who == 'owner' and FAILED in text]

    def start(self, w, kind, name='crawl'):
        """(the id of the work, what it does at each minute)."""
        if kind == 'loose':
            pid = w.loose(['python3', 'left_behind.py'], exe='/usr/bin/python3')
            from supervisor.bounded import worklist
            return worklist.process_id(w.reviews.stalls.Machine().snap, pid), lambda minute: None
        if kind == 'helper':
            helper = w.helper(name, 'implementar la pantalla')
            return name, lambda minute: writes(w, helper, minute)
        command, worker = {'other': ('python3 crawl.py', 'plain'), 'build': ('bash make_app.sh', 'build'),
                           'test': ('python3 -m pytest tests', 'test'), 'service': ('python3 serve.py', ['python3', 'serve.py'])}[kind]
        work = w.command(name, command, worker).run()
        if kind == 'service':
            work.listens(8123)
        return name, lambda minute: work.print(f'compiling step {minute}/90000')

    def extend(self, w, task, how='decide', by='cli-sup', hours=4):
        """The supervisor gives all that is accepted: [the minute at which it ends] or the refusal."""
        if how == 'expect':
            for more in (240, 120, 60, 30, 20, 10):
                out = answer(w, task, '--expect-min', str(int(w.minute) + more), by=by)
                if out[0] == 0:
                    return int(w.minute) + more
            return out[1]
        until = w.minute + hours * 60 - 1
        for _ in range(2):
            out = w.case_exit(task, '--decide', 'justified', '--until', w.case_time(until), *WHY, by=by)
            if out[0] == 0:
                return until
            most = re.search(r'solo se le puede dar hasta las (\d\d:\d\d)', out[1])
            until = next((m for m in range(int(w.minute) + 1, int(w.minute) + 1441) if most and w.case_time(m) == most[1]), until)
        return out[1]


class ForeverTest(TotalBase):
    """Work that always shows something new, and a supervisor that extends it each time that it is told of it."""

    def goes_on(self, w, kind, how, total):
        """A look each quarter of an hour until the notice of the owner, and then each two hours for one day more."""
        w.timer, given = True, []
        task, works = self.start(w, kind)
        for minute in [*range(0, total + 90, 15), *range(total + 120, total + 1561, 120)]:
            before = len(w.log)
            w.run(0, works, [minute])
            for _, who, text in w.log[before:]:
                if who == 'supervisor' and f' {task} ' in text:
                    given.append((minute, self.extend(w, task, how, hours=24 if kind in ('service', 'loose') else 4)))
                elif who == 'session' and f' {task} ' in text and kind != 'loose':
                    answer(w, task)
        hours_given = [until for _, until in given if not isinstance(until, str)]
        said = [(m, text) for m, who, text in w.log if who == 'supervisor' and SPENT in text]
        return hours_given, [out for _, out in given if isinstance(out, str)][-1:], said[:3], self.owner(w)

    def ends_at(self, kinds, total):
        for kind, (given, last, said, owner) in self.each(lambda w, kind: self.goes_on(w, kind, 'decide', total), kinds).items():
            with self.subTest(kind=kind):
                self.assertLessEqual(max(given), total)
                self.assertTrue(last)
                self.assertEqual([m for m, _ in said], [total, total + 15, total + 30])
                self.assertTrue(all(CUT in text and 'lista de lo que falta' in text and 'Decide sobre cada una' not in text for _, text in said))
                self.assertEqual(owner, [total + 60])

    def test_r16_37_signed_again_and_again(self):
        self.ends_at(('other', 'build', 'test', 'helper'), 360)

    def test_r16_37_the_minutes_of_expect_min(self):
        """They never go past the most of the work, and after it nobody gives them."""
        for kind, (given, last, _said, owner) in self.each(lambda w, kind: self.goes_on(w, kind, 'expect', 360), ('other', 'test')).items():
            with self.subTest(kind=kind):
                self.assertLessEqual(max(given, default=0), 120)
                self.assertTrue(given or kind == 'test')        # the supervisor hears of a test that answers only past its most
                self.assertIn('--decide justified', last[0])
                self.assertEqual(owner, [180])

    def test_r16_37_a_service_and_a_loose_process(self):
        self.ends_at(('service', 'loose'), 1680)

    def test_r16_37_while_the_rest_is_only_recorded(self):
        """The total needs no check passed before it is told."""
        for kind, total in (('other', 360), ('loose', 1680)):
            with self.subTest(kind=kind):
                given, last, said, owner = simulate(self, self.goes_on, kind, 'decide', total, speaks=False)
                self.assertEqual((max(given), len(last), [m for m, _ in said], owner),
                                 (total, 1, [total, total + 15, total + 30], [total + 60]))


class FirstRoundTest(TotalBase):
    """No work is judged by a total that did not exist when it began: what was already running counts from the first round of
    these limits on the machine (R16g). Each look here is that of a new process."""

    def told_of(self, w, kind, before, until, each=None):
        """(the first minute, from that round, at which the supervisor hears of a work that began `before` minutes earlier;
        the one at which it hears that it is cut; what the owner hears)."""
        from supervisor.bounded import first
        os.unlink(first.path())
        first._KNOWN.clear()
        w.timer, late, base = True, {}, abs(before)         # below 0, it begins after that round

        def script(minute):
            first._KNOWN.clear()
            if minute == before + 10 and each is None:
                late['mark'] = open(first.path()).read()
            if each:
                each(minute - before, first.path())
            works(minute)
        if before < 0:
            w.run(0, None, [0])                 # the first round finds nothing
            w.now = w.case.now = w.start + base * 60
        task, works = self.start(w, kind)
        w.run(0, script, range(base, base + until + 1, 10))
        if 'mark' in late:
            self.assertEqual(open(first.path()).read(), late['mark'])           # written once
        zero = max(before, 0)
        said = [(m - zero, SPENT in text) for m, who, text in w.log if who == 'supervisor' and f' {task} ' in text]
        return [m for m, cut in said if not cut][:1], [m for m, cut in said if cut][:1], [m - zero for m in self.owner(w)][:1]

    def test_r16_45_it_is_asked_and_not_cut(self):
        for kind, total in (('helper', 360), ('other', 360), ('build', 360), ('service', 1680), ('loose', 1680)):
            for speaks in (True, False):
                with self.subTest(kind=kind, speaks=speaks):
                    asked, cut, owner = simulate(self, self.told_of, kind, 30 * 60, total + 20, speaks=speaks)
                    self.assertTrue(asked and asked[0] <= 20, asked)
                    self.assertEqual(cut, [total])
                    self.assertEqual(owner, [60])           # nobody decided in an hour

    def test_r16_46_what_began_later_has_its_own_clock(self):
        asked, cut, _ = simulate(self, self.told_of, 'other', -60, 400)
        self.assertEqual(cut, [60 + 360])
        self.assertGreaterEqual(asked[0], 60 + 30)

    def test_r16_47_a_mark_that_is_gone_or_damaged(self):
        """It does not give the whole time anew at each round."""
        def gone(minute, path):
            if minute and os.path.exists(path):
                os.unlink(path)

        def damaged(minute, path):
            if minute:
                with open(path, 'w') as fh:
                    fh.write('{"at": ')
        for name, each in (('gone', gone), ('damaged', damaged)):
            with self.subTest(name):
                _asked, cut, _owner = simulate(self, self.told_of, 'other', 22 * 60, 60, each)
                self.assertEqual(cut, [10])

    def test_r16_45_written_with_the_present(self):
        """The replay of old records measures in the past, and may be the first to look."""
        def scenario(w):
            from supervisor.bounded import first
            os.unlink(first.path())
            first._KNOWN.clear()
            past = first.since(w.now - 9 * 86400, w.now - 8 * 86400) == w.now - 9 * 86400
            return past, first.at() == w.now, first.since(w.now - 86400, w.now) == w.now
        self.assertEqual(simulate(self, scenario), (True, True, True))

    def test_r16_47_a_mark_that_could_not_be_written(self):
        """A full disk at the first look: nothing is kept that makes the next one take the mark for lost."""
        def scenario(w):
            from supervisor import util
            from supervisor.bounded import first
            os.unlink(first.path())
            first._KNOWN.clear()
            write, w.timer = util.write_json_atomic, True
            _task, works = self.start(w, 'other')

            def full(path, data):
                if path == first.path():
                    raise OSError(28, 'No space left on device')
                write(path, data)
            util.write_json_atomic = full
            w.run(0, works, [22 * 60])
            kept = [n for n in os.listdir(os.path.dirname(first.path())) if n.endswith('.bounded.json') or n.startswith('goals-')]
            util.write_json_atomic, seen = write, len(w.log)
            w.run(0, works, range(22 * 60 + 10, 28 * 60 + 21, 10))
            return [n for n in kept if n.endswith('.json')], [m - 22 * 60 for m, _, text in w.log[seen:] if SPENT in text][:1]
        self.assertEqual(simulate(self, scenario), ([], [370]))


def given(w, helper, origin='coordinator'):
    """A helper answers, and something wakes it."""
    text = [{'type': 'text', 'text': 'Entregado.'}]
    w.record(helper, 'assistant', text, message={'role': 'assistant', 'content': text, 'stop_reason': 'end_turn'})
    w.record(helper, 'user', 'Otra pieza: la cabecera.', isMeta=True, origin={'kind': origin})


class AssignmentTest(TotalBase):
    """The time of a helper is that of its last order: the message that woke it after it had finished (R16f)."""

    def ordered(self, w, how, at, looks):
        """A helper launched at the start that gets a message at the minute `at`, with the looks of `looks`: (the first minute at
        which its supervisor hears that it is cut; the first at which the owner does; whether its own age is said)."""
        w.timer = True
        helper = w.helper('crawl', 'implementar la pantalla')

        def script(minute):
            writes(w, helper, minute)
            if minute != at:
                return
            if how != 'message':
                text = [{'type': 'text', 'text': 'Entregado.'}]
                cut = {'isApiErrorMessage': True, 'error': 'rate_limit'} if how == 'cut' else {}
                w.record(helper, 'assistant', text, message={'role': 'assistant', 'content': text, 'stop_reason': 'end_turn'}, **cut)
            woken = {'kind': 'task-notification' if how == 'notice' else 'coordinator'}
            w.record(helper, 'user', 'Otra pieza: la cabecera.', isMeta=True, origin=woken)
            writes(w, helper, minute + 1)
        for minute in (at, looks[0]) if looks[0] > at else ():
            w.now = w.case.now = w.start + minute * 60
            script(minute)
        w.run(0, script, looks)
        told = [(m, text) for m, who, text in w.log if who == 'supervisor' and ' crawl ' in text]
        return [m for m, text in told if SPENT in text][:1], self.owner(w)[:1], any('existe desde hace' in text for _, _, text in w.log)

    def test_r16_48_one_that_finished_and_was_given_another_piece(self):
        for speaks in (True, False):
            for how, expected in (('finished', ([660], [180], True)), ('message', ([360], [180], False)), ('notice', ([360], [180], False)),
                                  ('cut', ([360], [180], False))):
                with self.subTest(how=how, speaks=speaks):
                    self.assertEqual(simulate(self, self.ordered, how, 300, range(0, 691, 15), speaks=speaks), expected)

    def test_r16_48_before_the_first_look(self):
        """Twenty-five hours old and ten minutes into its last order: it is not late."""
        for how, expected in (('finished', [1670]), ('message', [1500 + 10])):
            with self.subTest(how=how):
                self.assertEqual(simulate(self, self.ordered, how, 1490, range(1500, 1691, 10), speaks=False)[1], expected)


    def test_r16_48_a_record_that_is_cut_short_or_damaged(self):
        """It was given another piece at 300. Once the record does not say it any more, its time is that from its launch."""
        def scenario(w, how):
            w.timer = True
            helper = w.helper('crawl', 'implementar la pantalla')
            path = w.transcript(helper)

            def script(minute):
                if minute == 300:
                    given(w, helper)
                if minute == 400 and how != 'whole':
                    with open(path) as fh:
                        lines = fh.read().splitlines()
                    if how == 'short':
                        lines = lines[-3:]
                    else:       # edited: its last order has no hour, or one that is still to come
                        at = next(n for n, line in enumerate(lines) if 'coordinator' in line)
                        lines = [line for n, line in enumerate(lines) if n % 2 or n >= at]
                        at = next(n for n, line in enumerate(lines) if 'coordinator' in line)
                        lines[at] = json.dumps(dict(json.loads(lines[at]), timestamp='mañana' if how == 'no hour' else '2099-01-01T00:00:00Z'))
                    w.case.write(path, '\n'.join(lines) + '\n')
                writes(w, helper, minute)
            w.run(0, script, range(0, 681, 20))
            return [m for m, who, text in w.log if who == 'supervisor' and SPENT in text][:1]
        for how, expected in (('whole', [660]), ('short', [400]), ('no hour', [400]), ('to come', [400])):
            with self.subTest(how=how):
                self.assertEqual(simulate(self, scenario, how, speaks=False), expected)

    def test_r16_48_one_that_waits_for_its_own_commands_is_asked_as_any_other(self):
        """It ends its turn while its own command works, and goes on: the same questions as one that never stops, and no more."""
        def scenario(w, stops):
            helper = w.helper('crawl', 'implementar la pantalla')
            answering(w, 'crawl')

            def script(minute):
                if minute % 20 == 5 and stops:
                    given(w, helper, 'task-notification')
                writes(w, helper, minute)
            w.run(100, script)
            return len([1 for _, who, text in w.log if who == 'session']), [m for m, who, _ in w.log if who != 'session']
        self.assertEqual(simulate(self, scenario, True), simulate(self, scenario, False))


class CutTest(TotalBase):
    def signed(self, w, task, *hours):
        """Given at each of those minutes until the next one."""
        given = dict(zip(hours, hours[1:]))
        return lambda minute: minute in given and w.case_exit(task, '--decide', 'justified', '--until', w.case_time(given[minute]), *WHY,
                                                              by='cli-sup')

    def test_r16_38_the_end_of_the_turn_says_it_and_nobody_signs(self):
        def scenario(w):
            task, works = self.start(w, 'other')
            gives, out = self.signed(w, task, 110, 340, 360), {}

            def script(minute):
                works(minute)
                gives(minute)
                if minute == 365:
                    out['turn'] = w.stop()
                    out['notice'] = w.gate()
                    for name, by in (('supervisor', 'cli-sup'), ('session', 'cli-a')):
                        out[name] = w.case_exit(task, '--decide', 'justified', '--until', w.case_time(400), *WHY, by=by)
                    out['stopped'] = w.case_exit(task, '--decide', 'stopped', by='cli-sup')[0]
            w.run(0, script, range(0, 370, STEP))
            return out
        out = self.replay(scenario)
        self.assertIn(CUT, out['turn'])
        self.assertIn(CUT, out['notice'])
        self.assertTrue(refused(out['supervisor']) and refused(out['session']))
        self.assertIn('párala, guarda lo hecho', out['supervisor'][1])
        self.assertEqual(out['stopped'], 0)

    def test_r16_39_started_again_it_keeps_its_clock(self):
        """Cut at its total and started again the same under another id, each time that it is cut."""
        def scenario(w, kind, closed):
            w.timer, said = True, {}
            task, works = self.start(w, kind, 'first')
            gives, names = self.signed(w, task, 110, 340, 360), iter(('second', 'third', 'fourth', 'fifth', 'sixth', 'seventh'))
            for minute in range(0, 481, STEP):
                if minute >= 380 and minute % 20 == 0:
                    if kind == 'loose':
                        w.remove(int(task.split(':')[0]))
                    else:
                        killed(w.works[-1])
                    w.run(0, None, [minute])
                    if closed:
                        w.case_exit(task, '--exit', 'not-needed', *WHY, by='cli-sup')
                    task, works = self.start(w, kind, next(names))
                w.run(0, lambda m: (works(m), gives(m)), [minute])
                if minute >= 380 and minute % 20 == 0:
                    said[minute] = (w.case_exit(task, '--decide', 'justified', '--until', w.case_time(minute + 15), *WHY, by='cli-sup')[0],
                                    any(m == minute and who == 'supervisor' and SPENT in text and task in text for m, who, text in w.log))
            return said, self.owner(w)
        for closed in (False, True):
            with self.subTest(closed=closed):
                said, owner = self.replay(scenario, 'other', closed)
                self.assertEqual(set(said.values()), {(2, True)})
                self.assertEqual(owner, [430 if closed else 420])      # without a case, the watchdog knows of it one look later

    def test_r16_39_a_loose_process_started_again(self):
        def scenario(w):
            first, _ = self.start(w, 'loose')
            out = {}
            w.run(0, lambda m: m == 235 and out.update(a=w.case_exit(first, '--decide', 'justified', '--until', w.case_time(1670), *WHY, by='cli-sup')[0]),
                  range(0, 1690, 15))
            w.remove(int(first.split(':')[0]))
            second, _ = self.start(w, 'loose')
            w.run(0, None, range(1695, 1726, 15))
            out['again'] = w.case_exit(second, '--decide', 'justified', '--until', w.case_time(1800), *WHY, by='cli-sup')[0]
            return out, [m for m, who, text in w.log if who == 'supervisor' and SPENT in text and second in text]
        out, told = self.replay(scenario)
        self.assertEqual(out['again'], 2)
        self.assertEqual(told[:1], [1695])


class OrderTest(TotalBase):
    """What the owner orders after the total, named by the id of his message."""

    def scenario(self, w, kind='other'):
        w.timer = True
        task, works = self.start(w, kind)
        gives, out = {110: 340, 340: 360}, {}

        def says(uuid, text, origin='human', name='cli-sup'):
            w.record(name, 'user', text, origin={'kind': origin}, uuid=uuid)

        def decide(minute, *extra, by='cli-sup'):
            return w.case_exit(task, '--decide', 'justified', '--until', w.case_time(minute), *WHY, *extra, by=by)

        def script(minute):
            works(minute)
            if minute in gives:
                decide(gives[minute])
            if minute == 300:
                says('m-early', 'que siga lo que haga falta')
            if minute == 365:
                says('m-peer', 'sigue', origin='peer')
                out['none'] = decide(500)
                says('m-other', '¿por qué tarda tanto?', name='cli-a')
                says('m-order', 'deja que el rastreo termine esta noche, aunque tarde')
                out['unnamed'] = decide(500)
                out['early'], out['peer'] = decide(500, '--order', 'm-early'), decide(500, '--order', 'm-peer')
                out['long'] = decide(365 + 300, '--order', 'm-order')
                out['order'] = decide(500, '--order', 'm-order')
                out['report'] = self.report(w)
            if minute == 505:
                out['again'] = decide(600, '--order', 'm-order')
        w.run(0, script, range(0, 581, STEP))
        return out, [m for m, who, text in w.log if who == 'supervisor' and SPENT in text], self.owner(w)

    def report(self, w):
        from supervisor import lock, report_render, reports
        owner = next(iter(lock.read_locks().values()))
        snap = {'work': {'justified': reports._justified(owner, w.now), 'unstopped': reports._unstopped(owner, w.now)}}
        return '\n'.join(report_render._section_work(snap, 8))

    def test_r16_40_his_order_gives_one_hour(self):
        out, told, owner = self.replay(self.scenario)
        self.assertEqual({name: out[name][0] for name in ('none', 'unnamed', 'early', 'peer', 'long', 'order', 'again')},
                         {'none': 2, 'unnamed': 2, 'early': 2, 'peer': 2, 'long': 2, 'order': 0, 'again': 2})
        self.assertIn('No ha escrito nada después', out['none'][1])
        self.assertIn('m-order', out['unnamed'][1])         # it is shown what he wrote, and it has to name one
        self.assertIn('m-other', out['unnamed'][1])
        self.assertIn('deja que el rastreo termine esta noche, aunque tarde', out['report'])
        self.assertEqual(told[:3], [360, 500, 515])
        self.assertEqual(owner, [560])

    def test_r16_43_what_was_used_is_known_or_nothing_is_a_yes(self):
        """One table for the machine: with it damaged no message is accepted, and the sweep of old files leaves it."""
        def scenario(w, harm):
            w.timer, out = True, []
            works = [w.command(name, f'python3 {name}.py').run() for name in ('crawl', 'index')]
            path = os.path.join(w.case.env['SUPERVISOR_LOCK_HOME'], 'reviews', 'used-orders.json')

            def decide(name, minute, *extra):
                return w.case_exit(name, '--decide', 'justified', '--until', w.case_time(minute), *WHY, *extra, by='cli-sup')

            def script(minute):
                for work in works:
                    work.print(f'step {minute}/90000')
                if minute in (110, 340):
                    for name in ('crawl', 'index'):
                        decide(name, 340 if minute == 110 else 360)
                if minute == 365:
                    w.record('cli-sup', 'user', 'que siga el rastreo', origin={'kind': 'human'}, uuid='m-one')
                    out.append(decide('crawl', 420, '--order', 'm-one')[0])
                if minute == 380:
                    if harm == 'old':
                        from supervisor import reviews
                        os.utime(path, (w.now - 9 * 86400,) * 2)
                        reviews.sweep(w.now)
                    else:
                        w.case.write(path, harm)
                    w.record('cli-sup', 'user', 'y que siga el índice', origin={'kind': 'human'}, uuid='m-two')
                    out.extend(decide('index', 430, '--order', name) for name in ('m-one', 'm-two'))
            w.run(0, script, range(0, 386, STEP))
            return out
        for harm in ('old', '{"used": [', '[]', '{"used": []}', '{"used": {"m-one": 3}}', '{}'):
            with self.subTest(harm=harm):
                first, used, new = simulate(self, scenario, harm)
                self.assertEqual((first, used[0], new[0]), (0, 2, 0 if harm == 'old' else 2))
                self.assertEqual('no se puede leer cuáles se usaron ya' in new[1], harm != 'old')

    def test_r16_43_a_busy_table_is_tried_again(self):
        def scenario(w):
            import types
            from unittest import mock
            from supervisor.bounded import engine, total
            his, out = [{'id': 'm', 'at': w.now, 'text': 'que siga'}], []

            def give():
                out.append(total.give(types.SimpleNamespace(order='m'), {}, w.now + 600, w.now - 1, 'cli-a', w.case.repo_dir, w.now))
            with mock.patch.object(total, 'messages', lambda *args: his), mock.patch.object(engine, 'LOCK_WAIT_S', 0.1):
                with engine.State(total.USED, ('used',)):
                    give()
                give()
            return out
        busy, free = simulate(self, scenario)
        self.assertIn('vuelve a intentarlo', busy)
        self.assertNotRegex(busy, 'páralo|se corta')
        self.assertEqual(free, '')

    def test_what_nobody_cut_stays_in_the_report(self):
        def scenario(w):
            w.timer = True
            self.start(w, 'other')
            w.run(0, None, range(0, 200, STEP))
            during = self.report(w)
            killed(w.works[0])
            w.run(0, None, range(200, 230, STEP))
            return self.owner(w), during, self.report(w)
        owner, during, after = self.replay(scenario)
        self.assertEqual(owner, [180])
        self.assertIn('tenía que haber parado', during)
        self.assertNotIn('tenía que haber parado', after)


class UnderWayTest(TotalBase):
    """A merge, a rebase or a deploy is never told to be cut, whatever its hour."""

    def told_of(self, w, command, worker, merging=False):
        w.timer = True
        if merging:
            helper = w.helper('crawl', 'integrar la rama')
            folder = os.path.join(w.case.tmp, 'copy')
            os.makedirs(os.path.join(folder, '.git'))
            os.system(f'git init -q {folder}')
        else:
            work = w.command('crawl', command, worker).run()

        def script(minute):
            if merging:
                w.record(helper, 'assistant', [{'type': 'text', 'text': f'parte {minute}'}], cwd=folder)
                path = os.path.join(folder, '.git', 'MERGE_HEAD')
                if merging == 'now' or minute == 0:
                    w.case.write(path, 'x')
                    os.utime(path, (w.now, w.now))
            else:
                work.print(f'step {minute}/90000')
        w.run(0, script, range(0, 421, STEP))
        told = [text for m, who, text in w.log if who == 'supervisor' and m >= 360]
        return [(CUT in t, 'Haz que cambie' in t, 'no se corta, sea la hora que sea' in t, LOOK in t) for t in told[:1]], \
            w.stop().count(CUT), self.owner(w)

    def test_r16_41_never_told_to_be_cut(self):
        for command, worker, merging in (('git rebase origin/main', ['git', 'rebase', 'origin/main'], False),
                                         ('bash scripts/deploy.sh', ['rsync', '-a', 'x', 'y'], False),
                                         ('npm run app:deploy', ['node', 'send.js'], False), ('', '', 'now')):
            with self.subTest(command=command or 'helper'):
                told, held, owner = self.replay(self.told_of, command, worker, merging)
                self.assertEqual((told, held, owner), ([(False, False, True, False)], 0, [180]))

    def test_r16_42_a_word_is_looked_at_before_the_cut(self):
        """Neither left alone for ever nor cut blind: whoever is told looks whether there is one."""
        wait = 'until git merge-base --is-ancestor HEAD origin/main; do sleep 30; done'
        for command, worker in (('python3 -m pytest tests/test_deploy.py', ['python3', 'crawl.py']),
                                ('node deployment_notes.js', ['node', 'deployment_notes.js']),
                                (wait, ['bash', '-c', wait]), ('tail -f logs/deploy.log', ['tail', '-f', 'logs/deploy.log'])):
            with self.subTest(command=command):
                told, held, owner = self.replay(self.told_of, command, worker)
                self.assertEqual((told, held, owner), ([(True, False, False, True)], 1, [180]))

    def test_r16_41_an_old_merge_is_not_one(self):
        self.assertEqual(self.replay(self.told_of, '', '', 'old')[:2], ([(True, False, False, False)], 1))

    def test_what_runs_is_one_only_when_it_is_the_whole_order(self):
        def scenario(w, extra):
            w.case.write(os.path.join(w.case.env['CLAUDE_TOOLKIT_CONFIG_DIR'], 'fallback-mode.json'), json.dumps({'deploy_patterns': extra}))
            from supervisor.bounded import total
            return {line: total.runs(line.split()) for line in (
                'git merge --no-ff x', 'git -C /x -c a.b=c rebase main', '/usr/bin/git cherry-pick abc', 'git am x.patch',
                'git merge-base a b', 'git log --merge', 'git -C merge status', 'git', 'bash scripts/deploy.sh', './deploy', 'npm run app:deploy',
                'make -s deploy', 'node deploy-notes.js', 'tail -f logs/deploy.log', 'grep -r deploy .', 'bash tools/send.sh now',
                '/usr/bin/kubectl apply -f x', 'echo kubectl apply')}
        for extra in (['kubectl apply', r'(^|[\s;&|/])tools/send\.sh\b', '('], 'damaged'):
            with self.subTest(extra=extra):
                found = simulate(self, scenario, extra)
                merges = {k for k, v in found.items() if v == 'un merge o un rebase'}
                self.assertEqual(merges, {'git merge --no-ff x', 'git -C /x -c a.b=c rebase main', '/usr/bin/git cherry-pick abc', 'git am x.patch'})
                deploys = {'bash scripts/deploy.sh', './deploy', 'npm run app:deploy', 'make -s deploy', '/usr/bin/kubectl apply -f x'}
                if extra != 'damaged':
                    deploys.add('bash tools/send.sh now')
                self.assertEqual({k for k, v in found.items() if v == 'un despliegue'}, deploys)
