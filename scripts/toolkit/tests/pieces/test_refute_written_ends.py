"""Cases that try to break the reading of written ends (R1c)."""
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

    def test_two_equal_background_commands_and_the_second_dies(self):
        self.assertIn(('two', 'lost'), self.twins(dies='two', ends_well='one'))

    def test_two_equal_background_commands_and_the_first_dies(self):
        self.assertIn(('one', 'lost'), self.twins(dies='one', ends_well='two'))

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


def redirect(w, work, target):
    """The shell of a command sends its own output elsewhere, as `exec >` does, or its file is taken away."""
    path = os.path.join(w.case.proc, str(work.shell), 'fd', '1')
    os.unlink(path)
    os.symlink(target.format(work.output), path)


MOVED_AWAY = {'redirected': '/x/other.log', 'deleted': '{0} (deleted)', 'renamed': '{0}.old', 'pipe': 'pipe:[9]'}


class IdentityTest(ShareBase):
    """A command whose output is no longer the file of its task."""

    def one(self, target, when, ends_well, helper=False):
        def scenario(w):
            thread = w.helper('deep', 'comparar las capturas') if helper else None
            work = in_background(w, 'one', thread) if helper else w.command('one', NEW).run()
            if when == 0:
                redirect(w, work, target)
            w.say('cli-a', 'espero')

            def script(minute):
                if minute == when:
                    redirect(w, work, target)
                if minute == 5:
                    work.end()
                    if ends_well:
                        w.notify('cli-a', work.call, 'one', 0)
                if helper and minute in (8, 12):
                    w.call(thread, 'Read', {'file_path': f'/{minute}'})
            w.run(30, script)
            return [r['how'] for r in events(w, 'ended')]
        return simulate(self, scenario)

    def check(self, ends_well, helper=False):
        wrong = []
        for name, target in MOVED_AWAY.items():
            for when in (0, 3):
                found = self.one(target, when, ends_well, helper)
                good = bool(found) and ('lost' not in found if ends_well else found == ['lost'])
                if not good:
                    wrong.append((name, when, found))
        self.assertEqual(wrong, [])

    def test_a_death_is_told_whatever_became_of_the_output(self):
        self.check(ends_well=False)

    def test_a_death_in_a_helper_is_told_whatever_became_of_the_output(self):
        self.check(ends_well=False, helper=True)

    def test_an_end_with_its_notice_is_not_told(self):
        self.check(ends_well=True)

    def twins(self, dies, ends_well, ends_at, dies_at):
        def scenario(w):
            first = w.command('one', NEW).run()
            w.now += 0.25
            second = w.command('two', NEW).run()
            w.now -= 0.25
            work = {'one': first, 'two': second}
            for each in work.values():
                redirect(w, each, '/x/{0}.log'.replace('{0}', '%d' % each.shell))
            w.say('cli-a', 'espero')

            def script(minute):
                if minute == ends_at:
                    work[ends_well].end(notify=True)
                if minute == dies_at:
                    work[dies].end()
            w.run(40, script)
            ids = {f'{work[n].shell}:': n for n in work}
            return sorted((next(n for k, n in ids.items() if r['id'].startswith(k)), r['how']) for r in events(w, 'ended'))
        return dict(simulate(self, scenario))

    def test_of_two_equal_ones_without_a_file_the_dead_one_is_told(self):
        for dies, ends_well in (('two', 'one'), ('one', 'two')):
            for ends_at, dies_at in ((3, 6), (6, 3), (4, 4)):
                self.assertEqual(self.twins(dies, ends_well, ends_at, dies_at).get(dies), 'lost', (dies, ends_at, dies_at))

    @unittest.expectedFailure  # without a task file its notice is read by the call, and its equal still runs: told lost (also before)
    def test_of_two_equal_ones_without_a_file_the_one_that_ends_well_is_not_told(self):
        found = self.twins(dies='two', ends_well='one', ends_at=3, dies_at=20)
        self.assertNotEqual(found.get('one'), 'lost', found)

    @unittest.expectedFailure  # the record takes the name of the process and the stop names the task: told lost (also before)
    def test_one_stopped_after_its_output_was_deleted_is_not_told(self):
        def scenario(w):
            work = w.command('one', NEW).run()

            def script(minute):
                if minute == 3:
                    redirect(w, work, '{0} (deleted)')
                if minute == 5:
                    work.end()
                    stopped(w, 'cli-a', 'one', json.dumps(
                        {'message': f'Successfully stopped task: one ({NEW})', 'task_id': 'one'}))
            w.run(30, script)
            return [r['how'] for r in events(w, 'ended')]
        self.assertNotIn('lost', simulate(self, scenario))


class TurnTwinTest(ShareBase):
    def test_a_background_death_beside_two_equal_ends_in_a_turn(self):
        def scenario(w):
            helper = w.helper('deep', 'comparar las capturas')
            work = w.command('one', NEW).run()
            calls = [w.call(name, 'Bash', {'command': NEW}, None) for name in ('cli-a', helper)]
            redirect(w, work, '/x/other.log')
            w.say('cli-sup', 'miro')

            def script(minute):
                if minute == 5:
                    work.end()
                    for name, call in zip(('cli-a', helper), calls):
                        w.answer(name, call, 'capturas hechas')
            w.run(30, script)
            return [r['how'] for r in events(w, 'ended')]
        self.assertEqual(simulate(self, scenario), ['lost'])


class WaitTest(ShareBase):
    """A wait for a job of the queue that was taken for a wait for nothing, and is followed as work from then."""
    ID = '20270101-090000-abcdef'

    def wait(self, ends_well, job_appears):
        def scenario(w):
            work = w.command('one', f'~/.claude/scripts/heavy-job wait {self.ID} --timeout 3600').run()
            w.say('cli-a', 'espero')

            def script(minute):
                if minute == 3 and job_appears:
                    w.detached(self.ID, ['node', 'capture.js'], kind='other')
                if minute == 6:
                    work.end(notify=ends_well)
            w.run(30, script)
            return [(r['id'], r['how']) for r in events(w, 'ended') if r['id'] == 'one']
        return simulate(self, scenario)

    def test_one_that_dies_is_told(self):
        self.assertEqual([self.wait(False, a) for a in (False, True)], [[('one', 'lost')]] * 2)

    def test_one_that_ends_well_is_not(self):
        found = [self.wait(True, a) for a in (False, True)]
        self.assertFalse([f for f in found if ('one', 'lost') in f], found)


class OtherWaitTest(ShareBase):
    def dies(self, command, before):
        def scenario(w):
            before(w)
            work = w.command('one', command).run()
            w.say('cli-a', 'espero')

            def script(minute):
                if minute == 6:
                    work.end()
            w.run(30, script)
            return [r['how'] for r in events(w, 'ended') if r['id'] == 'one']
        return simulate(self, scenario)

    def test_a_cloud_wait_for_nothing_that_dies_is_told(self):
        self.assertEqual(self.dies('~/.claude/scripts/cloud-tests wait 20270101-090000-abcd --timeout 3600', lambda w: None),
                         ['lost'])

    def test_a_wait_for_a_running_job_has_no_record_of_its_own(self):
        """The job is what is followed: a wait for it that dies is not told, as before."""
        job = WaitTest.ID
        self.assertEqual(self.dies(f'~/.claude/scripts/heavy-job wait {job} --timeout 3600',
                                   lambda w: w.detached(job, ['node', 'capture.js'], kind='other')), [])


class ClockTest(ShareBase):
    def test_the_age_of_a_long_command_stays_after_jumps_of_the_clock(self):
        def scenario(w):
            work = w.command('one', NEW).run()
            ages = []

            def age():
                path = os.path.join(w.case.env['SUPERVISOR_LOCK_HOME'], 'reviews', 'cli-a.bounded.json')
                with open(path) as fh:
                    rec = json.load(fh)['tasks']['one']
                return round((rec['looked'] - rec['start']) / 60)

            def script(minute):
                if minute == 10:
                    w.back(3600)
                    w.listing()
                if minute in (9, 12, 25):
                    ages.append((minute, age()))
            w.run(26, script)
            return ages, [r['how'] for r in events(w, 'ended')]
        ages, how = simulate(self, scenario)
        self.assertEqual(how, [])
        self.assertLessEqual(abs((ages[-1][1] - ages[0][1]) - (ages[-1][0] - ages[0][0])), 2, ages)

if __name__ == '__main__':
    unittest.main()
