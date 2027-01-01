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
