"""The rules of the supervision inventory for the rows of sessions: when something is late, why, who answers and who is
told, and which module may know which. They are functions of their arguments: no clock, no file and no process.

The names `V-nn` are the rows of the verification plan. The rows of helpers, commands and processes come with their
sources; `pass` rows (memory, `together`, coming back) with the pass."""
import ast
import sys
import unittest

from scripts.toolkit.paths import REPO_ROOT

LIB = REPO_ROOT / 'global/scripts/lib'
PACKAGE = LIB / 'supervisor/inventory'
sys.path[:0] = [str(LIB)]
from supervisor.inventory import rules  # noqa: E402
from supervisor.inventory.sources import Thing  # noqa: E402

M = 60
NOW = 1_800_000_000


def ago(minutes):
    return NOW - minutes * M


def thing(kind='supervisor', state='turn', step=1, started=30, product=None, **over):
    marks = over.pop('marks', {})
    return Thing(**dict({'id': 'session:local_sup', 'kind': kind, 'state': state, 'project': '/p',
                         'started': ago(started), 'step_at': ago(step) if step is not None else None,
                         'product_at': ago(product) if product is not None else None, 'marks': marks}, **over))


def judged(one, others=(), config=None):
    verdicts, problems = rules.judge([one, *others], NOW, config or {})
    return verdicts[one.id]


def resting(watcher=None, alive=True, paused=False, ended=20, **over):
    return thing(state='rest', step=ended + 1, marks={'alive': alive, 'watcher': watcher, 'paused': paused,
                                                      'ended_at': ago(ended)}, **over)


class TurnTest(unittest.TestCase):
    def test_a_hung_session(self):                                          # V-27
        late = judged(thing('session', step=20))
        self.assertEqual((late.reason, late.since), ('quiet', ago(6)))
        self.assertIsNone(judged(thing('session', step=13)).reason)
        self.assertEqual(judged(thing('session', step=13)).deadline, ago(13) + 14 * M)

    def test_a_turn_that_just_began_has_no_step_yet(self):
        self.assertIsNone(judged(thing(step=None, started=5)).reason)
        self.assertEqual(judged(thing(step=None, started=20)).reason, 'quiet')
        self.assertIsNone(judged(thing(step=50, started=5)).reason)

    def test_repeating_is_said(self):                                       # V-20
        late = judged(thing('session', step=20, marks={'repeats': 9}))
        self.assertEqual((late.reason, late.repeats), ('quiet', True))

    def test_new_orders_without_a_product(self):                            # V-21
        late = judged(thing('session', step=1, started=70, product=65))
        self.assertEqual((late.reason, late.since), ('no-product', ago(5)))
        self.assertIsNone(judged(thing('session', step=1, started=200, product=59)).reason)     # V-23

    def test_a_supervisor_has_twice_as_long_and_the_start_is_a_product(self):
        self.assertIsNone(judged(thing(started=119)).reason)
        late = judged(thing(started=130))
        self.assertEqual((late.reason, late.since), ('no-product', ago(10)))
        self.assertIsNone(judged(thing(started=130, product=10)).reason)

    def test_without_a_start_or_a_date_nothing_is_in_time(self):            # V-64
        one = thing(step=None)
        one.started = None
        self.assertEqual(judged(one).reason, 'undated')
        self.assertEqual(judged(thing(step=-5)).reason, 'future-date')


class WaitTest(unittest.TestCase):
    def waiting(self, **wait):
        return thing('session', step=40, started=60, product=5, waits=[wait])

    def test_something_that_runs_excuses_within_its_limit(self):            # V-34, V-36
        self.assertIsNone(judged(self.waiting(kind='running', since=ago(39))).reason)
        self.assertIsNone(judged(self.waiting(kind='queue', since=ago(39))).reason)
        self.assertEqual(judged(self.waiting(kind='running', since=ago(121))).reason, 'quiet')

    def test_a_helper_excuses_while_it_advances(self):
        self.assertIsNone(judged(self.waiting(kind='helper', since=ago(39), step_at=ago(3))).reason)
        self.assertEqual(judged(self.waiting(kind='helper', since=ago(39), step_at=ago(20))).reason, 'quiet')

    def test_a_wait_stops_the_total_limit_too(self):
        one = thing('session', step=40, started=200, waits=[{'kind': 'running', 'since': ago(40)}])
        self.assertIsNone(judged(one).reason)

    def test_a_reason_out_of_the_list_excuses_nothing(self):                # V-38
        self.assertEqual(judged(self.waiting(kind='question', since=ago(1))).reason, 'quiet')

    def test_waiting_for_another_row(self):                                 # V-35
        waiter = thing('session', step=20, waits=[{'kind': 'row', 'row': 'session:other'}])
        fine = thing('session', step=1, id='session:other')
        hung = thing('session', step=30, id='session:other')
        self.assertIsNone(judged(waiter, [fine]).reason)
        verdicts, _ = rules.judge([waiter, hung], NOW, {})
        self.assertEqual([v.reason for v in verdicts.values()], [None, 'quiet'])
        self.assertEqual(judged(waiter).reason, 'quiet')                    # it waits for what is gone

    def test_waiting_for_each_other(self):
        a = thing('session', step=20, id='session:a', waits=[{'kind': 'row', 'row': 'session:b'}])
        b = thing('session', step=20, id='session:b', waits=[{'kind': 'row', 'row': 'session:a'}])
        verdicts, _ = rules.judge([a, b], NOW, {})
        self.assertEqual([v.reason for v in verdicts.values()], ['wait-cycle', 'wait-cycle'])


class StateTest(unittest.TestCase):
    def test_an_approval_nobody_sees(self):                                 # V-30
        late = judged(thing(state='approval', step=20, marks={'pending_since': ago(19)}))
        self.assertEqual((late.reason, late.since), ('approval', ago(5)))
        self.assertIsNone(judged(thing(state='approval', step=20, marks={'pending_since': ago(5)})).reason)

    def test_a_dialog_has_an_hour(self):
        self.assertIsNone(judged(thing(state='dialog', step=59, marks={'pending_since': ago(59)})).reason)
        self.assertEqual(judged(thing(state='dialog', step=61, marks={'pending_since': ago(61)})).reason, 'approval')

    def test_cut_in_the_middle(self):                                       # V-31
        late = judged(thing('session', state='dead', step=1))
        self.assertEqual((late.reason, late.since), ('dead', ago(1)))

    def test_a_supervision_whose_session_is_gone(self):
        late = judged(thing(state='vacant', step=None, marks={'heartbeat': ago(90)}))
        self.assertEqual((late.reason, late.since), ('vacant', ago(90)))

    def test_a_supervisor_at_rest_needs_its_watcher(self):                  # V-32, V-33
        late = judged(resting(watcher=None, ended=20))
        self.assertEqual((late.reason, late.since), ('no-watcher', ago(6)))
        self.assertIsNone(judged(resting(watcher=77, ended=180)).reason)
        self.assertIsNone(judged(resting(watcher=None, ended=13)).reason)
        self.assertIsNone(judged(resting(watcher=None, paused=True)).reason)
        self.assertEqual(judged(resting(watcher=77, alive=False)).reason, 'no-watcher')
        self.assertIsNone(judged(resting(kind='session', ended=900)).reason)

    def test_nothing_is_missing_from_a_supervision_held_back(self):         # V-31
        for mark in ('paused', 'standby'):
            for one in (thing(state='vacant', step=None, marks={mark: True}),
                        thing('session', state='dead', step=90, marks={mark: True})):
                self.assertEqual((judged(one).reason, judged(one).excused), (None, mark))
            self.assertEqual(judged(thing(step=20, marks={mark: True})).reason, 'quiet')    # a hung turn still is

    def test_the_usage_limit(self):                                         # V-37
        def cut(until, **over):
            return thing('session', state='limit', step=20, marks={'ended_at': ago(20)},
                         waits=[{'kind': 'limit', 'until': until}], **over)
        self.assertIsNone(judged(cut(NOW + 60 * M)).reason)
        self.assertIsNone(judged(cut(ago(14))).reason)
        self.assertEqual(judged(cut(ago(16))).reason, 'quiet')
        self.assertEqual(judged(cut(None)).reason, 'quiet')
        sup = thing(state='limit', step=20, marks={'ended_at': ago(20), 'alive': True})
        self.assertEqual(judged(sup).reason, 'no-watcher')

    def test_what_is_unknown_is_an_alarm(self):                             # V-14
        self.assertEqual(judged(thing('teapot')).reason, 'unknown-kind')
        self.assertEqual(judged(thing(state='dreaming')).reason, 'unknown-state')
        self.assertEqual(judged(thing(error='transcript not found')).reason, 'unread')

    def test_a_limit_raised_until_nothing_is_late(self):                    # V-15
        config = {'limits': {'session.turn': {'quiet': 100000, 'total': 'x'}}}
        verdicts, problems = rules.judge([thing('session', step=59, started=90, product=1)], NOW, config)
        self.assertIsNone(verdicts['session:local_sup'].reason)
        self.assertEqual(sorted(problems), [('limit-over-max', 'session.turn.quiet'),
                                            ('unknown-limit', 'session.turn.total')])
        verdicts, _ = rules.judge([thing('session', step=61, started=90, product=1)], NOW, config)
        self.assertEqual(verdicts['session:local_sup'].reason, 'quiet')


class OwnerTest(unittest.TestCase):
    def test_the_supervisor_of_its_project_answers_for_a_session(self):
        sup = thing()
        child = thing('session', id='session:child')
        elsewhere = thing('session', id='session:else', project='/q')
        self.assertEqual(rules.owner(child, [sup, child]), 'session:local_sup')
        self.assertEqual(rules.owner(elsewhere, [sup, elsewhere]), 'machine')
        self.assertEqual(rules.owner(sup, [sup]), 'machine')

    def test_who_is_told(self):                                             # V-65, rows of sessions
        sup = thing(step=20)
        child = thing('session', step=20, id='session:child')
        for age, want in ((0, []), (29, []), (30, ['owner'])):
            self.assertEqual(rules.party(sup, NOW - age * M, NOW, {}), want, age)
        for age, want in ((0, ['supervisor']), (30, ['supervisor', 'owner'])):
            self.assertEqual(rules.party(child, NOW - age * M, NOW, {}), want, age)

    def test_nobody_is_told_of_what_is_held_back(self):                     # V-60
        for mark in ('paused', 'standby', 'owner_present'):
            self.assertEqual(rules.party(thing('session', marks={mark: True}), ago(99), NOW, {}), [], mark)


class PartsTest(unittest.TestCase):
    def imports(self, path):
        names = set()
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                names.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                base = '.' * node.level + (node.module or '')
                names.update(f'{base}.{a.name}' if base.strip('.') == '' else base for a in node.names)
                names.update(a.name for a in node.names)
        return {part for name in names for part in name.split('.') if part}

    def test_nobody_mixes_them(self):                                       # V-63
        pure = self.imports(PACKAGE / 'rules.py')
        self.assertEqual(pure - {'dataclass', 'dataclasses', 'field'}, set())
        sources = [p for p in (PACKAGE / 'sources').glob('*.py') if p.name != '__init__.py']
        for path in sources:
            others = {p.stem for p in sources if p != path}
            self.assertEqual(self.imports(path) & (others | {'rules', 'output', 'run', 'memory'}), set(), path.name)


if __name__ == '__main__':
    unittest.main()
