"""The rules of the supervision inventory, one by one: who answers, when something is late, who is told, and which module
may know which. They are functions of their arguments: no clock, no file and no process."""
import ast
import itertools
import os
import sys
import unittest

from scripts.toolkit.paths import REPO_ROOT

LIB = REPO_ROOT / 'global/scripts/lib'
PACKAGE = LIB / 'supervisor/inventory'
MIN = 60
T = 1_000_000
LIMITS = {'session': {'quiet': 14}, 'command': {'quiet': 14, 'total': 120}, 'test': {'quiet': 30, 'total': 120},
          'container': {'quiet': 60, 'follows': 'owner'}, 'watcher': {'why_none': 'its end is what matters'}}


def rule(name):
    if str(LIB) not in sys.path:
        sys.path.insert(0, str(LIB))
    return __import__(f'supervisor.inventory.{name}', fromlist=[name])


def row(**over):
    return dict({'id': 'command:1-1', 'kind': 'command', 'state': 'running', 'started': T, 'first_seen': T, 'result_at': None,
                 'activity_at': None, 'due': None, 'wrong': '', 'answers': 'local_a', 'launched_by': 'local_a',
                 'owner_progress': None, 'keeps': [], 'waits_for': None}, **over)


class DeadlineTest(unittest.TestCase):
    def judged(self, now, others=(), **over):
        return rule('state').judge(row(**over), LIMITS, T + now * MIN, list(others))

    def test_quiet(self):
        self.assertIsNone(self.judged(13)['alarm'])
        late = self.judged(20)
        self.assertEqual((late['alarm']['reason'], late['alarm']['since']), ('overdue', T + 14 * MIN))

    def test_activity_holds_it_only_until_the_total(self):
        self.assertIsNone(self.judged(119, activity_at=T + 118 * MIN)['alarm'])
        late = self.judged(125, activity_at=T + 124 * MIN)
        self.assertEqual(late['alarm'], {'reason': 'overdue', 'since': T + 120 * MIN})

    def test_a_result_renews_both(self):
        self.assertIsNone(self.judged(300, result_at=T + 290 * MIN)['alarm'])

    def test_a_test_has_its_own_limit(self):
        self.assertIsNone(self.judged(29, kind='test')['alarm'])
        self.assertEqual(self.judged(31, kind='test')['alarm']['since'], T + 30 * MIN)

    def test_the_deadline_of_the_record(self):
        self.assertEqual(self.judged(6, due=T + 5 * MIN)['alarm'], {'reason': 'overdue', 'since': T + 5 * MIN})

    def test_a_kind_without_limits_is_an_alarm(self):
        self.assertEqual(self.judged(0, kind='teapot')['alarm'], {'reason': 'unknown-kind', 'since': T})

    def test_a_limit_none_needs_its_reason(self):
        fine = self.judged(9999, kind='watcher')
        self.assertEqual((fine['alarm'], fine['deadline'], fine['why_no_deadline']), (None, None, 'its end is what matters'))
        bare = rule('state').judge(row(kind='watcher'), {'watcher': {}}, T, [])
        self.assertEqual(bare['alarm']['reason'], 'unknown-kind')

    def test_nothing_can_be_dated(self):
        self.assertEqual(self.judged(0, started=None, first_seen=T, kind='command', undated=True)['alarm']['reason'], 'no-proof')

    def test_what_is_wrong_counts_from_the_first_sight(self):
        for wrong in ('dead', 'unknown-state'):
            self.assertEqual(self.judged(3, wrong=wrong, first_seen=T + MIN)['alarm'], {'reason': wrong, 'since': T + MIN})

    def test_nobody_answers(self):
        self.assertEqual(self.judged(1, answers=None)['alarm'], {'reason': 'no-owner', 'since': T})

    def test_it_follows_its_owner(self):
        self.assertIsNone(self.judged(100, kind='container', owner_progress=T + 50 * MIN)['alarm'])
        self.assertEqual(self.judged(111, kind='container', owner_progress=T + 50 * MIN)['alarm']['since'], T + 110 * MIN)

    def test_waiting_for_something_listed(self):
        wants = {'session': 'local_a', 'kinds': ['command']}
        good = row(id='command:9-9', alarm=None, deadline=T + 50 * MIN)
        bad = dict(good, alarm={'reason': 'overdue', 'since': T + 14 * MIN})
        waiting = {'id': 'session:local_a', 'kind': 'session', 'waits_for': wants}
        self.assertIsNone(self.judged(40, [good], **waiting)['alarm'])
        self.assertEqual(self.judged(40, [good], **waiting)['deadline'], T + 50 * MIN)
        caused = self.judged(40, [bad], **waiting)
        self.assertEqual((caused['alarm'], caused['caused_by']), (None, 'command:9-9'))
        self.assertEqual(self.judged(40, [], **waiting)['alarm']['reason'], 'overdue')

    def test_an_extension(self):
        kept = [{'at': T + 10 * MIN, 'until': T + 60 * MIN, 'reason': 'x'}]
        self.assertIsNone(self.judged(59, keeps=kept)['alarm'])
        self.assertEqual(self.judged(61, keeps=kept)['alarm'], {'reason': 'overdue', 'since': T + 60 * MIN})

    def test_one_the_owner_declared(self):
        self.assertIsNone(self.judged(9999, answers=None, standing='a service of mine')['alarm'])


class LadderTest(unittest.TestCase):
    STEPS = {'session': 0, 'supervisor': 10, 'wake': 20, 'owner': 45}

    def told(self, age, session='able', supervisor='able', reason='overdue', deferred=False, passes=2, repeats=1):
        return rule('ladder').parties(
            {'reason': reason, 'since': T}, T + age * MIN, session=session, supervisor=supervisor,
            steps=self.STEPS, backstop=20 if deferred else 0, passes=passes, repeats=repeats)

    def test_every_combination(self):
        """The party with the last word at each age is the first one able to hear whose step has come."""
        for session, supervisor, age in itertools.product(('able', 'alarm', 'none'), ('able', 'alarm', 'none'),
                                                          (0, 9, 10, 19, 20, 44, 45, 500)):
            with self.subTest(session=session, supervisor=supervisor, age=age):
                expected = set()
                if session == 'able':
                    expected.add('session')
                if supervisor == 'able' and (age >= 10 or session != 'able'):
                    expected.add('supervisor')
                if supervisor != 'none' and (age >= 20 or (supervisor == 'alarm' and session != 'able')
                                             or (supervisor == 'alarm' and age >= 10)):
                    expected.add('wake')
                if age >= 45:
                    expected.add('owner')
                self.assertEqual(set(self.told(age, session, supervisor)), expected)

    def test_the_backstop_moves_every_step(self):
        self.assertEqual(self.told(19, session='none', deferred=True), [])
        self.assertEqual(self.told(20, session='none', deferred=True), ['supervisor'])
        self.assertNotIn('owner', self.told(64, deferred=True))
        self.assertIn('owner', self.told(65, deferred=True))

    def test_what_is_dead_does_not_wait_for_the_backstop(self):
        self.assertEqual(self.told(0, session='none', reason='dead', deferred=True), ['supervisor'])

    def test_what_has_no_deadline_waits_one_pass(self):
        for reason in ('no-owner', 'unknown-kind', 'unknown-state', 'no-proof', 'dead', 'unreadable'):
            self.assertEqual(self.told(5, session='none', reason=reason, passes=1), [], reason)
            self.assertEqual(self.told(5, session='none', reason=reason, passes=2), ['supervisor'], reason)

    def test_the_third_time_goes_to_the_supervisor(self):
        self.assertNotIn('supervisor', self.told(0, repeats=2))
        self.assertIn('supervisor', self.told(0, repeats=3, deferred=True))


class OwnerTest(unittest.TestCase):
    PEOPLE = {'local_a': {'live': True, 'folder': '/p/one', 'project': 'P'},
              'local_gone': {'live': False, 'folder': '/p/two', 'project': 'P'},
              'local_sup': {'live': True, 'folder': '/p', 'project': 'P', 'supervisor': True}}

    def owner(self, **claims):
        folder = claims.pop('folder', '')
        return rule('owners').owner_of({'kind': 'process', 'folder': folder, 'project': 'P', 'claims': claims}, self.PEOPLE,
                                       {'P': 'local_sup'})

    def test_the_one_that_launched_it(self):
        self.assertEqual(self.owner(session='local_a'), {'answers': 'local_a', 'launched_by': 'local_a', 'owned': True})

    def test_the_one_that_works_in_its_folder(self):
        self.assertEqual(self.owner(folder='/p/one/sub')['answers'], 'local_a')
        self.assertFalse(self.owner(folder='/p/onerous')['owned'])

    def test_the_supervisor_answers_and_does_not_own(self):
        for claims in ({'session': 'local_gone'}, {'session': 'never-seen'}, {'folder': '/p/two'}):
            got = self.owner(**claims)
            self.assertEqual((got['answers'], got['owned']), ('local_sup', False), claims)
        self.assertEqual(self.owner(session='local_gone')['launched_by'], 'local_gone')


class ShapeTest(unittest.TestCase):
    """The direction of the imports: a broken piece breaks alone."""
    PURE = ('model', 'owners', 'state', 'ladder')
    CLOCKS = {'time', 'os', 'subprocess', 'socket', 'datetime', 'pathlib', 'glob', 'random'}

    def names(self, path):
        found = set()
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.Import):
                found |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                base = '.' * node.level + (node.module or '')
                found |= {f'{base}:{a.name}' for a in node.names}
        return found

    def test_the_rules_know_no_source_and_no_machine(self):
        for name in self.PURE:
            names = self.names(PACKAGE / f'{name}.py')
            self.assertFalse({n.split(':')[0].split('.')[0] for n in names} & self.CLOCKS, name)
            self.assertFalse([n for n in names if n.startswith('.') and n != '.:model'], f'{name}: {names}')

    def test_a_source_knows_neither_another_nor_the_rules(self):
        sources = sorted(p for p in (PACKAGE / 'sources').glob('*.py') if p.name != '__init__.py')
        self.assertGreaterEqual(len(sources), 8)
        others = {p.stem for p in sources}
        inside = {p.stem for p in PACKAGE.glob('*.py')} - {'model'}
        for path in sources:
            for name in self.names(path):
                base, _, what = name.partition(':')
                if base == '.':
                    self.assertNotIn(what, others, f'{path.name} imports the source {what}')
                if base == '..':
                    self.assertNotIn(what, inside, f'{path.name} imports the rule {what}')

    def test_every_source_is_in_the_list(self):
        listed = {os.path.basename(m.__file__) for m in rule('registry').SOURCES}
        self.assertEqual(listed, {p.name for p in (PACKAGE / 'sources').glob('*.py')} - {'__init__.py'})

    def test_nothing_can_end_a_process(self):
        for path in PACKAGE.rglob('*.py'):
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if isinstance(node, ast.Attribute):
                    self.assertNotIn(node.attr, ('kill', 'killpg', 'terminate', 'send_signal'), path.name)


if __name__ == '__main__':
    unittest.main()
