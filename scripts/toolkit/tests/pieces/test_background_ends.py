"""How the work of each kind ends, and what that leaves to be told: a detached job, a run in the cloud, a helper that somebody
stopped or woke again, and a clock that is not inherited. `test_background_replays` has the ends of the commands."""
import json
import os

from scripts.toolkit.tests.pieces.test_background_attacks import AttackBase, both
from scripts.toolkit.tests.pieces.test_background_replays import answer, killed, refused, writes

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
                if minute < 10 or minute >= 60:
                    writes(w, helper, minute)
                elif minute == 10:
                    w.say(helper, 'La guía está escrita.')
                    w.meta(helper, finished=True)
                if minute == 60:
                    w.meta(helper, finished=False)
            w.run(80, script)
            return both(w, 'ayudante docs')
        self.assertEqual(self.replay(scenario), ([75], []))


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
