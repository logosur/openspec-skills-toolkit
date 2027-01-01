"""The rules of the recovery of a hung supervisor (R1, R3, R5, R6 of supervisor-recovery; design D4 to D7).

Functions of their arguments: no machine, no file, and the time is given.
"""
import ast
import importlib
import os
import unittest

from scripts.toolkit.tests.pieces.test_work_role import library

NOW = 2_000_000_000.0
MIN = 60
PACKAGE = os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'global', 'scripts', 'lib', 'supervisor',
                       'recovery')


def module(name):
    return importlib.import_module(f'{library().__name__}.recovery.{name}')


def facts(**changed):
    """A supervisor that hangs and nothing else."""
    return dict({'row': {'reason': 'quiet'}, 'ordered': None, 'unreadable': [], 'step_after_row': False,
                 'same_process': True, 'in_turn': True, 'usage': True, 'service': True, 'person': None,
                 'owner_wrote_at': None, 'presence_s': 20 * MIN, 'handover': None, 'acts': [], 'tests_in_limit': False,
                 'helper_step_at': None, 'refused': False, 'another': None,
                 'budget': {'blocked': None, 'nth': 1}}, **changed)


def act(minutes, command='git push origin main', kind='git'):
    return {'kind': kind, 'command': command, 'since': NOW - minutes * MIN}


HOLDS = (    # each one alone, in the order of design D4
    ('quiet-ordered', {'ordered': 'pause'}),
    ('unreadable', {'unreadable': ['usage']}),
    ('went-on', {'step_after_row': True}),
    ('usage-limit', {'usage': False}),
    ('service-down', {'service': False}),
    ('person', {'person': 'dialog'}),
    ('owner-here', {'owner_wrote_at': NOW - 5 * MIN}),
    ('handover', {'handover': 'recycle'}),
    ('act-too-long', {'acts': [act(31)]}),
    ('working', {'acts': [act(10)]}),
    ('refused', {'refused': True}),
    ('another-first', {'another': 'r-1'}),
    ('budget', {'budget': {'blocked': 'day', 'nth': 4}}),
)


class FindingTest(unittest.TestCase):
    def setUp(self):
        self.rules = module('rules')

    def found(self, **changed):
        return self.rules.finding(facts(**changed), self.rules.limits(None), NOW)

    def test_hung_with_nothing_else(self):
        self.assertEqual(self.found(), 'hung')

    def test_each_finding_alone(self):
        for name, changed in HOLDS:
            with self.subTest(name):
                self.assertEqual(self.found(**changed), name)

    def test_the_first_of_two_decides(self):
        for at, (name, changed) in enumerate(HOLDS):
            for _other, second in HOLDS[at + 1:]:
                if set(changed) & set(second):
                    continue
                with self.subTest(name, second=sorted(second)):
                    self.assertEqual(self.found(**changed, **second), name)

    def test_the_other_ways_to_hold(self):
        for name, changed in (('went-on', {'same_process': False}), ('went-on', {'in_turn': False}),
                              ('usage-limit', {'usage': None}), ('service-down', {'service': None}),
                              ('person', {'person': 'permission'}), ('working', {'tests_in_limit': True}),
                              ('working', {'helper_step_at': NOW - 13 * MIN})):
            with self.subTest(changed=changed):
                self.assertEqual(self.found(**changed), name)
        self.assertEqual(self.found(helper_step_at=NOW - 15 * MIN), 'hung')
        self.assertEqual(self.found(owner_wrote_at=NOW - 21 * MIN), 'hung')

    def test_a_fact_that_is_not_there_was_not_read(self):
        for name in facts():
            if name == 'row':
                continue
            short = facts()
            del short[name]
            with self.subTest(name):
                self.assertEqual(self.rules.finding(short, self.rules.limits(None), NOW), 'unreadable')

    def test_rows_that_are_not_of_silence_are_not_examined(self):
        for reason in ('no-product', 'approval', 'dead', 'vacant', 'no-watcher', 'something-new'):
            with self.subTest(reason):
                self.assertIsNone(self.found(row={'reason': reason}))

    def test_who_hears_and_who_is_looked_at_again(self):
        self.assertEqual(sorted(self.rules.TOLD), ['act-too-long', 'budget', 'person', 'refused', 'unreadable'])
        self.assertEqual(sorted(self.rules.LOOK_AGAIN),
                         ['handover', 'owner-here', 'service-down', 'usage-limit', 'working'])


def tried(minutes_ago, outcome='recovered'):
    return {'at': NOW - minutes_ago * MIN, 'outcome': outcome}


class BudgetTest(unittest.TestCase):
    def setUp(self):
        self.rules = module('rules')

    def budget(self, *attempts, **kwargs):
        return self.rules.budget(list(attempts), NOW, self.rules.limits(None), **kwargs)

    def test_the_second_the_third_and_the_fourth(self):
        self.assertEqual(self.budget(), {'blocked': None, 'nth': 1})
        self.assertEqual(self.budget(tried(120)), {'blocked': None, 'nth': 2})
        self.assertEqual(self.budget(tried(240), tried(120)), {'blocked': None, 'nth': 3})
        self.assertEqual(self.budget(tried(360), tried(240), tried(120))['blocked'], 'day')

    def test_the_gap_between_two(self):
        self.assertEqual(self.budget(tried(59))['blocked'], 'gap')
        self.assertIsNone(self.budget(tried(60))['blocked'])
        self.assertEqual(self.budget(tried(5, 'not-executed'))['blocked'], 'gap')

    def test_what_does_not_count_for_the_day(self):
        past = [tried(600, outcome) for outcome in ('not-executed', 'not-stopped', 'went-on')]
        self.assertEqual(self.budget(*past), {'blocked': None, 'nth': 1})

    def test_it_ends_after_a_day_or_by_his_order(self):
        old = [tried(1441), tried(1300), tried(1200)]
        self.assertIsNone(self.budget(*old)['blocked'])
        recent = [tried(360), tried(240), tried(120)]
        self.assertEqual(self.budget(*recent, rearmed=NOW - 60), {'blocked': None, 'nth': 1})

    def test_limits_of_each_key(self):
        given = {name: 7 for name in self.rules.DEFAULTS}
        self.assertEqual(self.rules.limits(given), given)
        for bad in (0, -1, 'ten', None, True, 1.5):
            with self.subTest(bad=bad):
                self.assertEqual(self.rules.limits({name: bad for name in self.rules.DEFAULTS}), self.rules.DEFAULTS)
        self.assertEqual(self.rules.DEFAULTS, {'gap_min': 60, 'day_max': 3, 'moving_min': 8, 'result_min': 15,
                                               'tell_by_min': 45, 'stop_proof_s': 60, 'step_max_min': 15,
                                               'owed_max_min': 15, 'act_max_min': 30})


class StopTest(unittest.TestCase):
    def setUp(self):
        self.rules = module('rules')

    def verdict(self, answer, ended, waited=0):
        return self.rules.stop_verdict(self.rules.answer_outcome(answer), ended, waited, self.rules.limits(None))

    def test_each_answer_of_the_application(self):
        for text, outcome in (('Stopped the session.', 'stopped'),
                              ('The session is idle: left alone.', 'went-on'),
                              ('The session is still starting.', 'went-on'),
                              ('The session is archived.', 'went-on'),
                              ('The session is waiting for a person.', 'not-stopped'),
                              ('It holds a message that the user typed.', 'not-stopped'),
                              ('Error: timed out', 'not-executed'),
                              ('Something nobody wrote down', 'unknown'), ('', 'unknown'), (None, 'unknown')):
            with self.subTest(text=text):
                self.assertEqual(self.rules.answer_outcome(text), outcome)

    def test_the_end_is_proven_by_the_machine(self):
        self.assertEqual(self.verdict('Stopped the session.', True), 'stopped')
        self.assertEqual(self.verdict('Error: timed out', True), 'stopped')
        self.assertEqual(self.verdict('Something nobody wrote down', True), 'stopped')
        self.assertIsNone(self.verdict('Stopped the session.', False, waited=30))
        self.assertEqual(self.verdict('Stopped the session.', False, waited=60), 'not-executed')
        self.assertEqual(self.verdict('Error: timed out', False), 'not-executed')
        self.assertEqual(self.verdict('Something nobody wrote down', False), 'unknown')
        self.assertEqual(self.verdict('Stopped the session.', None), 'unknown')
        self.assertEqual(self.verdict('The session is idle: left alone.', True), 'went-on')
        self.assertEqual(self.verdict('The session is waiting for a person.', False), 'not-stopped')


class HoldTest(unittest.TestCase):
    def setUp(self):
        self.rules = module('rules')

    def held(self, **changed):
        now = dict({'ordered': None, 'gate': 'go', 'cold': False, 'usage': True, 'service': True, 'memory': True,
                    'account_switch': False}, **changed)
        return self.rules.held(now)

    def test_nothing_holds_it(self):
        self.assertIsNone(self.held())
        self.assertIsNone(self.held(gate='handoff'))

    def test_each_thing_that_holds_the_message(self):
        for changed, cause, told in (({'ordered': 'pause'}, 'pause', 'now'), ({'ordered': 'standby'}, 'standby', 'now'),
                                     ({'gate': 'wait'}, 'approval', 'now'),
                                     ({'gate': 'handoff', 'cold': True}, 'handoff', 'now'),
                                     ({'gate': 'no'}, 'refused', 'now'), ({'gate': None}, 'approval-unread', 'late'),
                                     ({'usage': False}, 'usage', 'late'), ({'usage': None}, 'usage', 'late'),
                                     ({'service': False}, 'service', 'late'), ({'memory': False}, 'memory', 'late'),
                                     ({'account_switch': True}, 'account-switch', 'late')):
            with self.subTest(changed=changed):
                self.assertEqual(self.held(**changed), (cause, told))


class SuccessTest(unittest.TestCase):
    def setUp(self):
        self.rules = module('rules')

    def verdict(self, minutes, **changed):
        seen = dict({'sent_at': NOW - minutes * MIN, 'product_at': None, 'own_step_at': None, 'turn_ended': False,
                     'watcher': False, 'alarm_rows': 0, 'movable_order': False, 'saved_open': 0}, **changed)
        return self.rules.success(seen, NOW, self.rules.limits(None))

    def test_a_product_after_the_message(self):
        self.assertEqual(self.verdict(3, product_at=NOW - 60), 'recovered')
        self.assertIsNone(self.verdict(3, product_at=NOW - 5 * MIN))
        self.assertEqual(self.verdict(40, product_at=NOW - 60), 'recovered')

    def test_nothing_left_to_do_takes_all_of_it(self):
        done = {'turn_ended': True, 'watcher': True, 'own_step_at': NOW - 30}
        self.assertEqual(self.verdict(2, **done), 'recovered')
        for changed in ({'turn_ended': False}, {'watcher': False}, {'alarm_rows': 1}, {'alarm_rows': None},
                        {'movable_order': True}, {'movable_order': None}, {'saved_open': 1}, {'saved_open': None}):
            with self.subTest(changed=changed):
                self.assertIsNone(self.verdict(2, **dict(done, **changed)))

    def test_still_and_no_result(self):
        self.assertIsNone(self.verdict(7))
        self.assertEqual(self.verdict(8), 'still')
        self.assertIsNone(self.verdict(14, own_step_at=NOW - 60))
        self.assertEqual(self.verdict(15, own_step_at=NOW - 60), 'no-result')
        self.assertEqual(self.verdict(9, own_step_at=NOW - 10 * MIN), 'still')

    def test_the_commands_of_the_supervision_are_no_step(self):
        for command in ('supervisor-lock wait --session local_a', '~/.claude/scripts/supervisor-lock beat',
                        'supervisor-lock acquire', 'supervisor-lock census --json', 'supervisor-lock reclaim'):
            with self.subTest(command=command):
                self.assertFalse(self.rules.own_step(command))
        for command in ('git commit -am x', 'supervisor-lock mission open --goal g', 'python3 -m unittest a'):
            with self.subTest(command=command):
                self.assertTrue(self.rules.own_step(command))


class ClockTest(unittest.TestCase):
    """The timer passes every 10 minutes with an accuracy of one; whatever the offset and whatever failed, the owner hears
    or the supervisor is recovered before minute 60, and by minute 67 when a whole pass is lost."""

    def setUp(self):
        self.rules = module('rules')
        self.lim = self.rules.limits(None)

    def told_at(self, offset, period, lost=None):
        minute, passed = offset, 0
        while minute < 200:
            if passed != lost and self.rules.tell_due(NOW, NOW + minute * MIN, self.lim, outcome=None, told=False):
                return minute
            minute, passed = minute + period, passed + 1
        return None

    def test_every_offset_and_both_periods(self):
        for period in (10, 11):
            for offset in range(period):
                with self.subTest(period=period, offset=offset):
                    self.assertTrue(45 <= self.told_at(offset, period) <= 56)
                    first = (45 - offset + period - 1) // period
                    self.assertLessEqual(self.told_at(offset, period, lost=first), 67)

    def test_not_twice_and_not_once_recovered(self):
        self.assertFalse(self.rules.tell_due(NOW, NOW + 50 * MIN, self.lim, outcome='recovered', told=False))
        self.assertFalse(self.rules.tell_due(NOW, NOW + 50 * MIN, self.lim, outcome=None, told=True))
        self.assertTrue(self.rules.tell_due(NOW, NOW + 50 * MIN, self.lim, outcome='held', told=False))


class ImportsTest(unittest.TestCase):
    def imported(self, name):
        with open(os.path.join(PACKAGE, f'{name}.py'), encoding='utf-8') as fh:
            tree = ast.parse(fh.read())
        return [(node.level, node.module, [alias.name for alias in node.names]) if isinstance(node, ast.ImportFrom)
                else (0, None, [alias.name for alias in node.names])
                for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]

    def test_rules_and_texts_read_nothing(self):
        for name in ('rules', 'texts'):
            if not os.path.isfile(os.path.join(PACKAGE, f'{name}.py')):
                self.assertEqual(name, 'texts', 'rules.py is missing')
                continue
            with self.subTest(name):
                for level, source, names in self.imported(name):
                    self.assertEqual(level, 0)
                    self.assertFalse({source, *names} & {'os', 'io', 'subprocess', 'socket', 'pathlib', 'glob'})

    def test_no_module_is_imported_by_one_that_it_imports(self):
        modules = {name[:-3] for name in os.listdir(PACKAGE) if name.endswith('.py') and name != '__init__.py'}
        uses = {name: {used for level, source, names in self.imported(name) if level == 1
                       for used in ([source] if source else names) if used in modules} for name in modules}

        def reached(name, seen):
            for used in uses[name] - seen:
                seen.add(used)
                reached(used, seen)
            return seen
        for name in modules:
            with self.subTest(name):
                self.assertNotIn(name, reached(name, set()))
        self.assertEqual(uses['rules'] | uses['texts'] | uses['record'], set())


if __name__ == '__main__':
    unittest.main()
