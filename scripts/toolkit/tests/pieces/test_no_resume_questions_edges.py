"""No damaged, incomplete or old configuration turns a wake into a question, wakes what he ordered to leave asleep, or loses
a resume he ordered.

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_no_resume_questions_edges -v   (from the repository root)

The same synthetic world as `test_resume_by_machine`: the real command, the real ask-queue and the real sender gate.
"""
import contextlib
import importlib.machinery
import importlib.util
import json
import os
import time
import unittest

from scripts.toolkit.tests.pieces.test_asleep_by_order import declare
from scripts.toolkit.tests.pieces.test_resume_approval import HOUR, NOW, SCRIPT, iso
from scripts.toolkit.tests.pieces.test_resume_approval_end_to_end import SENDER
from scripts.toolkit.tests.pieces.test_resume_by_machine import BIG, PACE, ByMachine

import resume_cost as cost   # noqa: E402
from supervisor import providers, resume_admit, revival   # noqa: E402

PAUSE = os.path.join(os.path.dirname(SCRIPT), 'project-pause')
FULL = {'five_hour': {'utilization': 95, 'resets_at': iso(NOW + 2 * HOUR)},
        'seven_day': {'utilization': 40, 'resets_at': iso(NOW + 40 * HOUR)}}


def real_time(seconds_ago=0):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - seconds_ago))


class Edges(ByMachine):

    def conf(self):
        return os.path.join(self.dirs['config'], 'resume-approval.json')

    def damage(self, text='{'):
        with open(self.conf(), 'w') as fh:
            fh.write(text)

    def asleep(self, ctx=BIG):
        target = self.stopped('cli-asleep', ctx)
        declare(self.project('proj-e2e'), ['*'])
        return target

    def he_says(self, text):
        self.transcript(SENDER, [{'type': 'user', 'origin': {'kind': 'human'}, 'timestamp': real_time(5),
                                  'message': {'content': text}}], cwd=self.project('proj-e2e'), mtime=time.time())


class OnlyTheExactWordAsks(Edges):

    def test_absent_empty_or_unknown_is_the_machine(self):
        target = self.stopped('cli-odd')
        for value in (None, '', 'Machine', 'auto', 7, 'HIM'):
            with self.subTest(value=value):
                self.machine(decided_by=value)
                self.assertTrue(self.wake(target, peek=True)['verdict'].startswith('GRANT'))
                self.no_question()
        self.set_piece({})                 # no `decided_by` of its own in the file below
        with open(self.conf()) as fh:
            values = json.load(fh)
        del values['decided_by']
        self.damage(json.dumps(values))
        self.assertTrue(self.wake(target, peek=True)['verdict'].startswith('GRANT'))
        self.no_question()

    def test_the_word_him_still_asks(self):
        self.machine(decided_by='him')
        self.assertEqual('WAIT approval', self.wake(self.stopped('cli-his'), peek=True)['verdict'])

    def test_the_toolkit_value_is_the_machine(self):
        root = os.path.dirname(os.path.dirname(SCRIPT))
        with open(os.path.join(root, 'config', 'resume-approval.json')) as fh:
            self.assertEqual('machine', json.load(fh)['decided_by'])
        self.assertEqual('machine', cost.DEFAULTS['decided_by'])


class ADamagedFileIsNotOff(Edges):

    def test_damaged_after_a_good_read_keeps_the_last_good_copy(self):
        target = self.asleep()
        self.refuses(target, 'duerme por orden')
        for broken in ('{', '[]', '{"enabled": "true"}', ''):
            with self.subTest(broken=broken):
                self.damage(broken)
                self.assertTrue(cost.load()['enabled'])
                self.assertEqual(PACE['burst_tokens'], cost.load()['burst_tokens'])
                self.refuses(target, 'duerme por orden')
        os.remove(self.conf())
        self.assertTrue(cost.load()['enabled'])

    def test_damaged_with_no_copy_is_the_defaults_switched_on(self):
        target = self.asleep()
        os.remove(self.conf())
        with contextlib.suppress(FileNotFoundError):
            os.remove(self.conf() + '.last-good')
        self.assertFalse(cost.load()['enabled'])          # never had one: off
        self.damage()
        self.assertTrue(cost.load()['enabled'])
        self.assertEqual('machine', cost.load()['decided_by'])
        self.refuses(target, 'duerme por orden')

    def test_switched_off_by_a_whole_file_is_off_but_what_sleeps_stays_asleep(self):
        target = self.asleep()
        self.machine(enabled=False)
        self.assertFalse(cost.load()['enabled'])
        self.refuses(target, 'duerme por orden')


class HeTypingDoesNotWakeTheSleeping(Edges):

    def test_a_message_of_his_that_does_not_name_it_wakes_nothing(self):
        target = self.asleep()
        self.he_says('revisa por qué fallan las pruebas')
        self.refuses(target, 'duerme por orden')

    def test_a_message_of_his_that_names_its_project_or_itself_wakes_it(self):
        target = self.asleep()
        for text in ('despierta la de proj-e2e', f'escribe a {target}'):
            with self.subTest(text=text):
                self.he_says(text)
                self.assertIsNone(self.send(target))
                self.assertIn('allow-resume-developer', self.gate_log())


class HisOrderedResumeIsNotLost(Edges):

    TEXT = '[reanudar proyecto] sigue'

    def setUp(self):
        super().setUp()
        os.environ['PROJECT_PAUSE_BIN'] = PAUSE
        os.environ['PROJECT_PAUSE_HOME'] = os.path.join(self.tmp, 'pauses')
        os.makedirs(os.environ['PROJECT_PAUSE_HOME'])
        with open(os.path.join(self.dirs['config'], 'supervision.json'), 'w') as fh:
            json.dump({'message_exceptions': ['project_resume']}, fh)
        loader = importlib.machinery.SourceFileLoader('pause_edges', PAUSE)
        self.pause = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(self.pause)
        providers._PAUSE.clear()
        self.addCleanup(providers._PAUSE.clear)

    def event(self):
        return os.path.join(os.environ['PROJECT_PAUSE_HOME'], 'resume-k.json')

    def resume(self, target, ago_s=10):
        with open(self.event(), 'w') as fh:
            json.dump({'key': 'k', 'name': 'proj', 'resumed_at': real_time(ago_s), 'order': 'continúa', 'owed': True,
                       'wake': [{'session': target, 'title': 't', 'text': self.TEXT, 'delivered_at': None}]}, fh)

    def hours_later(self, hours=3):
        with open(self.event()) as fh:
            event = json.load(fh)
        event['resumed_at'] = real_time(hours * 3600)
        with open(self.event(), 'w') as fh:
            json.dump(event, fh)

    def test_held_for_use_it_goes_when_there_is_use_again(self):
        target = self.stopped('cli-resumed')
        self.resume(target)
        self.use(**FULL)
        self.assertIn('casi no le queda uso', self.send(target, self.TEXT)['permissionDecisionReason'])
        self.hours_later()
        self.use()
        self.assertIsNone(self.send(target, self.TEXT))
        self.assertIn('allow-project-resume', self.gate_log())

    def test_one_nobody_held_keeps_its_window(self):
        target = self.stopped('cli-window')
        self.resume(target, ago_s=3 * 3600)
        self.assertFalse(self.pause.resume_allowed(target)[0])

    def test_a_later_pause_cancels_the_held_one(self):
        target = self.stopped('cli-repaused')
        self.resume(target, ago_s=3600)
        self.assertTrue(self.pause.resume_held(target))
        with open(self.pause.marker_path('k'), 'w') as fh:
            json.dump({'paused_at': real_time()}, fh)
        self.assertFalse(self.pause.resume_allowed(target)[0])
        self.assertEqual([], self.pause.resume_owed())

    def test_revive_sends_it_by_itself(self):
        target = self.stopped('cli-owed')
        self.resume(target, ago_s=3 * 3600)
        targets, lines, data = [], [], {}
        revival.plan_project_resumes(data, time.time(), targets, lines)
        self.assertEqual([(target, 'project-resume')], [(t['session_id'], t['reason']) for t in targets])
        self.assertIn(self.TEXT, targets[0]['message'])
        self.assertTrue(self.pause.resume_allowed(target)[0])
        self.assertEqual('proj', self.pause.mark_delivered(target))
        targets.clear()
        revival.plan_project_resumes(data, time.time(), targets, lines)
        self.assertEqual(([], {}), (targets, data))


class EveryOtherWakerAsksNothing(Edges):
    """The admission each of them asks, with an expensive session and a file that says nothing of `decided_by`."""

    def setUp(self):
        super().setUp()
        self.set_piece({})
        with open(self.conf()) as fh:
            values = json.load(fh)
        del values['decided_by']
        self.damage(json.dumps(values))
        self.big = self.stopped('cli-big', 900000)

    def goes(self, source):
        self.assertEqual((True, ''), resume_admit.admit_one(source, self.big, peek=True))
        self.no_question()

    def test_revive(self):
        self.goes('revive')

    def test_end_of_the_reserve_mode(self):
        self.goes('fallback-end')

    def test_remote_control(self):
        self.goes('rc')

    def test_recycling_opens_no_fresh_session_to_ask_about(self):
        self.assertFalse(cost.needs_fresh(900000, cost.load()))


if __name__ == '__main__':
    unittest.main()
