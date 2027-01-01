"""Cases that try to break the reading of written ends (R1c). An `expectedFailure` is a real fault, with its reason."""
import json
import os
import tempfile
import unittest

from scripts.toolkit.tests.pieces.background_world import simulate
from scripts.toolkit.tests.pieces.test_background_share import NEW, ShareBase, events
from scripts.toolkit.tests.pieces.test_background_written_ends import MOVED, ends
from scripts.toolkit.tests.pieces.test_supervisor_waits import LIB

STARTED = 'Command running in background with ID: {0}'


def told_of(w, name):
    """True when somebody was told of this command."""
    return any(f'orden {name} ' in text or f'orden {name}:' in text for *_, text in w.log)


def outcome_of(w):
    return sorted((r['id'], r['how']) for r in events(w, 'ended'))


def in_background(w, name, thread, command=NEW):
    """A background command that a helper launched."""
    work = w.command(name, command, thread='spare').run()
    work.call = w.call(thread, 'Bash', {'command': command, 'run_in_background': True}, STARTED.format(name))
    work.thread = work.session
    return work


def stopped(w, name, task, result, error=False):
    w.call(name, 'TaskStop', {'task_id': task}, result, error=error)


class TwinTest(ShareBase):
    def twins(self, dies, ends_well, helpers=False):
        def scenario(w):
            if helpers:
                left, right = w.helper('left', 'capturar a la izquierda'), w.helper('right', 'capturar a la derecha')
                first = in_background(w, 'one', left)
                w.now += 0.25                   # two calls are never written in the same millisecond
                second = in_background(w, 'two', right)
            else:
                first = w.command('one', NEW).run()
                w.now += 0.25
                second = w.command('two', NEW).run()
            w.now -= 0.25
            work = {'one': first, 'two': second}
            w.say('cli-a', 'espero')

            def script(minute):
                if minute == 3:
                    work[ends_well].end(notify=True)
                if minute == 6:
                    work[dies].end()
            w.run(40, script)
            return outcome_of(w)
        return simulate(self, scenario)

    @unittest.expectedFailure  # both processes are given the call of the first: its notice, read by the call, ends the second too
    def test_two_equal_background_commands_and_the_second_dies(self):
        self.assertIn(('two', 'lost'), self.twins(dies='two', ends_well='one'))

    def test_two_equal_background_commands_and_the_first_dies(self):
        self.assertIn(('one', 'lost'), self.twins(dies='one', ends_well='two'))

    @unittest.expectedFailure  # the same between two helpers that launch the same order at once
    def test_two_helpers_run_the_same_order_and_one_dies(self):
        found = self.twins(dies='two', ends_well='one', helpers=True)
        if ('two', 'lost') in found:                    # which thread is looked first follows the time of its file
            found = self.twins(dies='one', ends_well='two', helpers=True)
            self.assertIn(('one', 'lost'), found)
        else:
            self.assertIn(('two', 'lost'), found)


class OtherThreadTest(ShareBase):
    def scene(self, main_ends, helper_dies):
        """The main thread runs an order in its turn; meanwhile a helper launches the same one in the background."""
        def scenario(w):
            helper = w.helper('deep', 'comparar las capturas')
            work = {}

            def script(minute):
                if minute == 3:
                    work['main'] = w.command('main', NEW, thread='cli-a').run()
                if minute == 4:
                    # the world has one clock for each minute: the helper launches half a minute after the main thread
                    work['help'] = in_background(w, 'help', helper)
                if minute == main_ends:
                    work['main'].end()
                    w.answer('cli-a', work['main'].call, 'capturas hechas')
                if minute == helper_dies:
                    work['help'].end()
                if minute in (8, 12, 16):
                    w.call(helper, 'Read', {'file_path': f'/{minute}'})
            w.run(40, script)
            return outcome_of(w), told_of(w, 'help')
        return simulate(self, scenario)

    @unittest.expectedFailure  # the helper's background command is given the main thread's equal call and result (also before the change)
    def test_it_dies_after_the_equal_order_of_the_main_thread_ended(self):
        found, told = self.scene(main_ends=5, helper_dies=7)
        self.assertIn(('help', 'lost'), found)
        self.assertTrue(told)

    def test_it_dies_while_the_equal_order_of_the_main_thread_goes_on(self):
        found, told = self.scene(main_ends=20, helper_dies=7)
        self.assertIn(('help', 'lost'), found)


class HeldTest(ShareBase):
    def dies(self, after, before=lambda w, work: None):
        """`one` dies unseen at minute 5; returns how it was recorded."""
        def scenario(w):
            work = w.command('one', NEW).run()
            before(w, work)
            w.say('cli-a', 'espero')

            def script(minute):
                if minute == 5:
                    work.end()
                    after(w, work)
            w.run(30, script)
            return [r['how'] for r in events(w, 'ended') if r['id'] == 'one']
        self.assertEqual(simulate(self, scenario), ['lost'])

    def test_a_stop_of_a_longer_id(self):
        self.dies(lambda w, work: stopped(w, 'cli-a', 'one2', json.dumps(
            {'message': f'Successfully stopped task: one2 ({NEW})', 'task_id': 'one2'})))

    def test_a_refused_stop(self):
        self.dies(lambda w, work: stopped(w, 'cli-a', 'one', "The user doesn't want to proceed with this tool use.", True))

    def test_a_stop_that_failed(self):
        self.dies(lambda w, work: stopped(w, 'cli-a', 'one', 'Task one is not running (status: completed)', True))

    def test_another_result_with_its_id_and_the_words_of_the_background(self):
        self.dies(lambda w, work: w.call('cli-a', 'Bash', {'command': 'cat notes'}, MOVED.format('one')))

    def test_the_same_order_launched_again_after_the_death(self):
        def again(w, work):
            w.again = w.command('two', NEW).run()

        def scenario(w):
            work = w.command('one', NEW).run()

            def script(minute):
                if minute == 5:
                    work.end()
                if minute == 6:
                    again(w, work)
                if minute == 9:
                    w.again.end(notify=True)
            w.run(30, script)
            return [(i, how) for i, how in outcome_of(w)]
        found = simulate(self, scenario)
        self.assertIn(('one', 'lost'), found)
        self.assertNotIn(('two', 'lost'), found)


class AliveTest(ShareBase):
    @unittest.expectedFailure  # the clock goes back and a live unlisted command no longer matches its start: told lost (also before)
    def test_the_clock_goes_back_while_it_is_out_of_the_list(self):
        def scenario(w):
            work = w.command('watch', 'python3 prepare.py; ~/.claude/scripts/supervisor-lock wait --owner local_sup').run()

            def script(minute):
                if minute == 3:
                    # the shell stays, and what runs under it is not under the session any more for the list
                    w.remove(work.leaf)
                    w.remove(work.inner)
                    w.reparent(work.shell, 1)
                if minute == 5:
                    w.back(120)
            w.run(20, script)
            return [r['how'] for r in events(w, 'ended')]
        self.assertNotIn('lost', simulate(self, scenario))


class TypedTest(unittest.TestCase):
    def test_copies_results_and_notices_are_not_typed_and_what_he_typed_is_kept(self):
        import sys
        sys.path.insert(0, LIB)
        from supervisor import human_turns
        stamp = '2027-01-01T10:00:0{0}.000Z'
        typed = {'type': 'user', 'uuid': 'u1', 'timestamp': stamp.format(1), 'origin': {'kind': 'human'},
                 'message': {'content': '{"type":"api-request-blob" is what I typed'}}
        others = [
            {'type': 'api-request-blob', 'messages': [typed['message']]},
            {'type': 'user', 'timestamp': stamp.format(2), 'message': {'content': [
                {'type': 'tool_result', 'tool_use_id': 't', 'content': 'yes'}]}},
            {'type': 'user', 'timestamp': stamp.format(3), 'message': {'content': '<task-notification>x</task-notification>'}},
            {'type': 'user', 'timestamp': stamp.format(4), 'message': {'content': '<cross-session-message>yes</cross-session-message>'}},
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 's.jsonl')
            with open(path, 'w') as fh:
                for record in [typed, *others]:
                    fh.write(json.dumps(record, separators=(',', ':')) + '\n')
            found = [rec['uuid'] for _, rec in human_turns.typed_records(path, 0)]
            self.assertEqual(found, ['u1'])
            self.assertEqual(sum(b'"u1"' in line for line in human_turns.readable(path)), 1)


if __name__ == '__main__':
    unittest.main()
