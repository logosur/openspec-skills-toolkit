"""An end that was written is read (R1c): each way in which the CLI writes the end of a command, and what else it writes beside
it. Every case here was first a command told as «nobody saw how it ended» whose end was in its thread; the last ones are
commands that really died without anybody seeing it, which are still told."""
import json
import os

from scripts.toolkit.tests.pieces.background_world import SUPERVISOR_LOCK, WATCHER, simulate
from scripts.toolkit.tests.pieces.test_background_attacks import both
from scripts.toolkit.tests.pieces.test_background_share import NEW, ShareBase, events

REVIEW = 'supervisor-lock review --task one --verdict correcto'
MOVED = 'Command did not complete within its 120s timeout and was moved to the background (ID: {0}). Output is being written to: x'


def copies(w, name, kind, *wanted):
    """What the CLI sends with its next request, written again beside the conversation in a line of its own."""
    with open(w.transcript(name)) as fh:
        found = [line for line in fh if any(word in line for word in wanted)]
    messages = [json.loads(line)['message'] for line in found]
    with open(w.transcript(name), 'a') as fh:
        fh.write(json.dumps({'type': kind, 'messages': messages}, separators=(',', ':')) + '\n')
        # and one of a kind that does not exist yet, with a record as it is in the conversation
        fh.write(json.dumps({'type': 'a-kind-to-come', 'timestamp': w.iso(), 'message': messages[0]}, separators=(',', ':')) + '\n')


def ends(w, *names):
    return [(r['id'], r['how'], r['code']) for r in events(w, 'ended') if not names or r['id'] in names]


class WrittenEndTest(ShareBase):
    def quiet(self, scenario, expected):
        """Nobody hears of it in either mode, and the record says how it ended."""
        for found in (self.replay(scenario), simulate(self, scenario)):
            self.assertEqual(found, (expected, ([], [])))

    def test_r1_14_a_copy_of_the_call_after_its_result(self):
        """A review of the supervisor: the look that it starts sees it, and the next request copies its call after its result."""
        def scenario(w):
            def script(minute):
                if minute == 3:
                    w.one = w.command('one', REVIEW, thread='cli-a').run()
                if minute == 4:
                    w.one.end()
                    w.answer('cli-a', w.one.call, 'review: registrada')
                    copies(w, 'cli-a', 'api-request-blob', REVIEW)
                    w.call('cli-a', 'Read', {'file_path': '/x'})
            w.run(20, script)
            return ends(w), both(w, 'orden one')
        self.quiet(scenario, [('one', 'result', 0)])

    def test_r1_14_the_call_of_a_helper_written_after_its_start(self):
        """The command begins, a look sees it in no thread, and then its call is written in that of the helper."""
        def scenario(w):
            helper = w.helper('deep', 'comparar las capturas')

            def script(minute):
                if minute == 3:
                    with open(w.transcript(helper)) as fh:
                        before = fh.read()
                    w.one = w.command('one', NEW, thread=helper).run()
                    with open(w.transcript(helper)) as fh:
                        w.line = fh.read()[len(before):]
                    w.case.write(w.transcript(helper), before)
                    os.utime(w.transcript(helper), (w.now, w.now))
                if minute == 4:
                    with open(w.transcript(helper), 'a') as fh:
                        fh.write(w.line)
                    w.one.end()
                if minute in (5, 9, 13):
                    w.call(helper, 'Read', {'file_path': f'/{minute}'})
            w.run(14, script)
            return ends(w), both(w, 'orden one')
        self.quiet(scenario, [('one', 'result', 0)])

    def test_r1_14_equal_calls_that_take_turns(self):
        """Two equal calls of one answer: the second waits three minutes for its turn, and each has its own result."""
        def scenario(w):
            helper = w.helper('deep', 'comparar las capturas')

            def script(minute):
                if minute == 3:
                    w.one = w.command('one', NEW, thread=helper).run()
                    w.second = w.call(helper, 'Bash', {'command': NEW}, None)
                if minute == 6:
                    w.one.end(code=3)
                    two = w.command('two', NEW, thread='spare').run()
                    two.thread, two.call, w.two = helper, w.second, two
                if minute == 9:
                    w.two.end()
                    w.call(helper, 'Read', {'file_path': '/x'})
            w.run(14, script)
            return ends(w), both(w, 'orden ')
        self.quiet(scenario, [('one', 'result', 3), ('two', 'result', 0)])

    def test_r1_15_work_that_turns_into_a_watcher_is_alive(self):
        """An order that does something and then stays as the watcher of the supervision leaves the list without ending."""
        def scenario(w):
            work = w.command('watch', f'python3 prepare.py; {WATCHER}').run()

            def script(minute):
                if minute == 2:
                    work.rest()
                    work.run(['python3', SUPERVISOR_LOCK, 'wait', '--owner', 'local_a'])
                if minute == 20:
                    work.end(notify=True)
            w.run(25, script)
            return ends(w), both(w, 'orden watch')
        self.quiet(scenario, [])

    def test_r1_14_the_answer_to_the_order_of_stopping_it(self):
        """A command that its session stops gets no notice: the answer to that order is its end."""
        def scenario(w):
            work = w.command('one', NEW).run()

            def script(minute):
                if minute == 4:
                    work.end()
                    w.call('cli-a', 'TaskStop', {'task_id': 'one'}, json.dumps({
                        'message': f'Successfully stopped task: one ({NEW})', 'task_id': 'one', 'task_type': 'local_bash'}))
            w.run(7, script)
            return ends(w), both(w, 'orden one')
        self.quiet(scenario, [('one', 'cut', None)])

    def test_r1_15_the_copy_of_a_shell_is_the_same_command(self):
        """A pipe or a `$( )` makes a copy of its shell with the same text. It is not one more command, nor does it end as one."""
        def scenario(w):
            work = w.command('one', NEW).run()
            copy = w.pid()
            w.case.add_wait(copy, work.shell, NEW, age=0, cwd=work.cwd)

            def script(minute):
                if minute == 4:
                    w.remove(copy)
                if minute == 8:
                    work.end(notify=True)
            w.run(14, script)
            return ends(w), both(w, 'orden ')
        self.quiet(scenario, [('one', 'neither', 0)])

    def test_r1_14_a_result_that_prints_the_words_of_the_background(self):
        """It looked for the words with which the CLI says that a command goes on in the background, and it ended."""
        def scenario(w):
            def script(minute):
                if minute == 3:
                    w.one = w.command('one', NEW, thread='cli-a').run()
                if minute == 6:
                    w.one.end()
                    w.answer('cli-a', w.one.call, 'running in the background\n' + MOVED.format('another'))
            w.run(12, script)
            return ends(w), both(w, 'orden one')
        self.quiet(scenario, [('one', 'result', 0)])

    def test_r1_14_a_call_that_was_interrupted(self):
        """Its result says that it was refused or interrupted: it was cut, and somebody saw it."""
        def scenario(w):
            def script(minute):
                if minute == 3:
                    w.one = w.command('one', NEW, thread='cli-a').run()
                if minute == 6:
                    w.one.end()
                    w.answer('cli-a', w.one.call, '[Request interrupted by user for tool use]', error=True)
            w.run(10, script)
            return ends(w), both(w, 'orden one')
        self.quiet(scenario, [('one', 'cut', None)])

    def test_r1_14_a_turn_that_went_on_saw_the_end(self):
        """The result is written in a way not known here, and the turn goes on: a turn does not without the end of its call."""
        def scenario(w):
            def script(minute):
                if minute == 3:
                    w.one = w.command('one', NEW, thread='cli-a').run()
                if minute == 6:
                    w.one.end()
                    w.record('cli-a', 'a-result-to-come', [{'type': 'outcome', 'of': w.one.call}])
                    w.record('cli-a', 'assistant', None, message={'id': 'msg_next', 'content': [{'type': 'text', 'text': 'sigo'}]})
            w.run(12, script)
            return [e[:2] for e in ends(w)], both(w, 'orden one')
        self.quiet(scenario, [('one', 'neither')])


class UnseenEndTest(ShareBase):
    """What really ends without anybody seeing it is told from the first day, as before."""

    def told(self, scenario):
        for speaks in (False, True):
            how, (session, supervisor) = simulate(self, scenario, speaks=speaks)
            self.assertEqual(how, [('one', 'lost', None)])
            self.assertTrue(session and supervisor, (speaks, session, supervisor))

    def dies(self, before=lambda w, work: None, after=lambda w, work: None, **fields):
        def scenario(w):
            work = w.command('one', NEW, **fields).run()
            before(w, work)
            w.say('cli-a', 'espero')

            def script(minute):
                if minute == 5:
                    work.end()
                    after(w, work)
            w.run(40, script)
            return ends(w), both(w, 'orden one')
        self.told(scenario)

    def test_r1_16_a_background_command_that_dies(self):
        self.dies()

    def test_r1_16_its_call_is_copied_and_it_dies(self):
        self.dies(after=lambda w, work: copies(w, 'cli-a', 'api-request-blob', NEW))

    def test_r1_16_one_moved_to_the_background_that_dies(self):
        self.dies(before=lambda w, work: w.answer('cli-a', work.call, 'first lines\n' * 60 + MOVED.format('one')),
                  thread='cli-a')

    def test_r1_16_somebody_reads_that_another_was_stopped(self):
        """The words of the order of stopping it, in what another command printed, are not its end."""
        self.dies(after=lambda w, work: w.call('cli-a', 'Bash', {'command': 'cat notes'},
                                               'notes: {"message":"Successfully stopped task: one (x)","task_id":"one"}'))


def told_ends(case, scenario):
    """[(name, how it ended)] of a scenario, with the limits speaking."""
    def body(w):
        scenario(w)
        return sorted((i, how) for i, how, _ in ends(w))
    return simulate(case, body)


class WhoseEndTest(ShareBase):
    """R1.17: the end of an order is never taken for that of another that is equal to it."""

    def both_helpers(self, script, minutes=14):
        def scenario(w):
            w.left, w.right = w.helper('left', 'capturar a la izquierda'), w.helper('right', 'capturar a la derecha')

            def at(minute):
                if minute == 3:
                    w.one = w.command('one', NEW, thread=w.left).run()
                    w.now += 0.25
                    w.two = w.command('two', NEW, thread=w.right).run()
                    w.now -= 0.25
                script(w, minute)
            w.run(minutes, at)
        return told_ends(self, scenario)

    def test_r1_17_two_helpers_wait_for_equal_orders(self):
        """Neither result names a task. The one that ends first is found because the other goes on, and its result is not that of the
        second, which was seen alive after it."""
        def script(w, minute):
            if minute == 5:
                w.one.end()
            if minute == 9:
                w.two.end(code=3)
        self.assertEqual(self.both_helpers(script), [('one', 'result'), ('two', 'result')])

        def second_dies(w, minute):
            if minute == 5:
                w.one.end()
            if minute == 9:
                w.two.thread = w.two.session            # its process goes, and nothing is written of it
                w.two.end()
        self.assertEqual(self.both_helpers(second_dies), [('one', 'result'), ('two', 'lost')])

    def test_r1_17_equal_orders_that_end_between_two_looks(self):
        """Both ends are written and nothing says which is whose: they ended, and neither counts as a good end."""
        def script(w, minute):
            if minute == 5:
                w.one.end()
                w.two.end(code=3)
        self.assertEqual(self.both_helpers(script), [('one', 'neither'), ('two', 'neither')])

    def test_r1_17_the_name_of_the_task_cannot_be_read(self):
        """The result of its call in the background says it in other words: the end of the equal order of the main thread, written in
        the minute in which this one died, is not its end."""
        def scenario(w):
            helper = w.helper('deep', 'comparar las capturas')

            def script(minute):
                if minute == 3:
                    w.main = w.command('main', NEW, thread='cli-a').run()
                    w.one = w.command('one', NEW, thread='spare').run()
                    w.one.call = w.call(helper, 'Bash', {'command': NEW, 'run_in_background': True}, 'it goes on by itself')
                    w.one.thread = w.one.session
                if minute == 7:
                    w.main.end()
                    w.one.end()
                if minute in (8, 12, 16):
                    w.call(helper, 'Read', {'file_path': f'/{minute}'})
            w.run(20, script)
        found = dict(told_ends(self, scenario))
        self.assertEqual(found['one'], 'lost')

    def test_r1_17_its_process_number_is_used_again(self):
        """Another process takes the number of one that died: that is not the command, alive."""
        def scenario(w):
            work = w.command('one', NEW).run()
            w.say('cli-a', 'espero')

            def script(minute):
                if minute == 5:
                    work.end()
                    w.case.add_proc(work.shell, 1, ['python3', 'another.py'], age=0)
            w.run(20, script)
        self.assertEqual(told_ends(self, scenario), [('one', 'lost')])

    def test_r1_17_a_second_order_with_the_same_text_below_the_first(self):
        """It is part of the first: its end is not one, and the first that dies afterwards is told once."""
        def scenario(w):
            work, below = w.command('one', NEW).run(), w.pid()
            w.case.add_wait(below, work.leaf, NEW, age=0, cwd=work.cwd)
            w.say('cli-a', 'espero')

            def script(minute):
                if minute == 4:
                    w.remove(below)
                if minute == 8:
                    work.end()
            w.run(20, script)
        self.assertEqual(told_ends(self, scenario), [('one', 'lost')])

    def test_r1_17_it_dies_while_the_turn_goes_on(self):
        """A turn that goes on with other calls has not seen the end of a command in the background."""
        def scenario(w):
            work = w.command('one', NEW).run()

            def script(minute):
                if minute == 5:
                    work.end()
                w.call('cli-a', 'Read', {'file_path': f'/{minute}'})
            w.run(20, script)
        self.assertEqual(told_ends(self, scenario), [('one', 'lost')])

    def test_r1_15_the_clock_goes_back_a_little(self):
        """Each time less than a minute, and it is out of the list: a process that is there has not ended."""
        for seconds in (5, 50, 200):
            def scenario(w):
                work = w.command('one', NEW).run()

                def script(minute):
                    if minute == 3:
                        w.remove(work.leaf)
                        w.remove(work.inner)
                        w.reparent(work.shell, 1)
                    if minute == 5:
                        w.back(seconds)
                w.run(14, script)
            with self.subTest(seconds=seconds):
                self.assertEqual(told_ends(self, scenario), [])

    def test_r1_17_a_wait_that_had_nothing_to_wait_for_and_then_dies(self):
        """It was listed, then its job came, and it left the list as the wait for it. Nothing else would tell of its death."""
        def scenario(w):
            job = '20270101-101010-7'
            work = w.command('one', f'~/.claude/scripts/heavy-job wait {job}').run()
            w.say('cli-a', 'espero')

            def script(minute):
                if minute == 3:
                    w.detached(job, ['python3', 'crawl.py'])
                if minute == 8:
                    work.end()
            w.run(14, script)
        self.assertEqual(told_ends(self, scenario), [('one', 'lost')])
