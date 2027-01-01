"""An entry of the record of the switch that is not a session counts as no entry: the others are woken all the same."""
import argparse
import contextlib
import io
import json
import os

from scripts.toolkit.tests.pieces import test_account_switch_hard_cases as hard
from scripts.toolkit.tests.pieces import test_cross_project_message_gate as gate

BAD = (None, 'local_x', 7, ['local_x'], {}, {'sessionId': 'local_x'}, {'sessionId': None, 'cliSessionId': 'x'})
LEFT_OUT = 'Entradas del registro que no dicen de qué sesión son'
LISTS = ('sessions', 'woken', 'found_late')


def places(rows):
    """The same rows with the bad ones before, among and after them."""
    half = len(rows) // 2
    return {'first': [*BAD, *rows], 'in the middle': [*rows[:half], *BAD, *rows[half:]], 'last': [*rows, *BAD]}


class Program(hard.World):
    """`mine`, `status`, `audit` and the rescue, run on the record as it is on the disk."""

    def write(self, only=False, **change):
        """The record with those values. `only`: with no good copy left."""
        event = {**self.event(), **change}
        with open(self.mod.EVENT, 'w') as fh:
            json.dump(event, fh)
        if only and os.path.exists(self.mod.EVENT + '.last-good'):
            os.remove(self.mod.EVENT + '.last-good')

    def run_cmd(self, command, **args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = command(argparse.Namespace(**args))
        return code, out.getvalue()

    def everything(self):
        """What each command does with the record as it is now: its code and its words."""
        mod = self.mod
        before = self.event()
        found = {}
        for name, command, args in (('status', mod.cmd_status, {}), ('audit', mod.cmd_audit, {'json': True, 'notify': False, 'event': None}),
                                    ('mine', mod.cmd_mine, {'session': 'caller', 'force': False, 'wait': 0}),
                                    ('rescue', mod.cmd_brief, {'session': 'scheduled-task:rescue', 'rescue': True, 'scheduled': True, 'task': '',
                                                               'force': False, 'wait': 0}),
                                    ('rescue-check', mod.cmd_rescue_check, {'event': 'sw1'})):
            with open(mod.EVENT, 'w') as fh:
                json.dump(before, fh)
            found[name] = self.run_cmd(command, **args)
        with open(mod.EVENT, 'w') as fh:
            json.dump(before, fh)
        return found

    def test_mine_names_the_good_ones_wherever_the_bad_one_is(self):
        self.start(supervisors=2)
        self.claim()
        rows = self.event()['sessions']
        names = [r['sessionId'] for r in rows]
        code, told = self.run_cmd(self.mod.cmd_mine, session='caller', force=False, wait=0)
        self.assertEqual(0, code)
        for where, mixed in places(rows).items():
            with self.subTest(where):
                self.write(sessions=mixed)
                self.assertEqual((0, told), self.run_cmd(self.mod.cmd_mine, session='caller', force=False, wait=0))
                self.assertEqual(names, [r['sessionId'] for r in self.mod.load(self.mod.EVENT, None)['sessions']])
        for name in names:
            self.assertIn(name, told)

    def test_every_command_says_the_same_as_without_them(self):
        for lists in (('sessions',), LISTS):
            self.setUp()
            self.start(supervisors=1, workers=2)
            self.claim()
            self.clock(hard.NOW + 2 * hard.HOUR)
            self.write(woken=[], found_late=[])
            right = self.everything()
            for where in places([1, 2]):
                with self.subTest(where, lists=lists):
                    whole = self.event()
                    self.write(**{name: places(whole.get(name) or [])[where] for name in lists})
                    found = self.everything()
                    code, said = found['status']
                    self.assertIn(f'{LEFT_OUT}, y que se dejan fuera: {len(BAD) * len(lists)}\n', said)
                    found['status'] = (code, ''.join(line for line in said.splitlines(True) if LEFT_OUT not in line))
                    self.assertEqual(right, found)
                    self.write(**{name: whole.get(name) for name in LISTS})

    def test_how_many_were_left_out_is_still_known_when_it_is_written_again(self):
        self.start(workers=1)
        self.claim()
        self.write(sessions=[*BAD, *self.event()['sessions']])
        for _ in range(2):
            self.mod.save(self.mod.EVENT, self.mod.load(self.mod.EVENT, None))
            self.assertEqual((1, len(BAD)), (len(self.event()['sessions']), self.event()['left_out']))

    def test_with_only_bad_rows_the_record_is_damaged(self):
        """It does not pass for a switch with nobody to bring back: that would close it, and nobody would be told."""
        self.start(workers=1)
        self.claim()
        self.write(only=True, sessions=list(BAD))
        self.assertIsNone(self.mod.load(self.mod.EVENT, None))
        code, said = self.run_cmd(self.mod.cmd_status)
        self.assertEqual(0, code)
        self.assertIn('dañado', said)
        self.assertIn('no hay copia buena', said)
        self.assertEqual(1, len([n for n in self.notes if 'dañado' in n[0]]), 'and he is told, once')

    def test_with_only_bad_rows_the_good_copy_brings_them_back(self):
        self.start(supervisors=2)
        names = self.claim()
        self.assertEqual(2, len(names))
        self.write(sessions=list(BAD))
        self.assertEqual(names, self.mine())
        self.assertIn('se sigue con la última copia buena', self.run_cmd(self.mod.cmd_status)[1])

    def test_a_record_that_is_not_an_object(self):
        for text in ('[]', '7', '"x"', 'null', '[{"sessionId": "local_x"}]'):
            with self.subTest(text):
                self.start(workers=1)
                with open(self.mod.EVENT, 'w') as fh:
                    fh.write(text)
                os.remove(self.mod.EVENT + '.last-good')
                self.assertIn('dañado', self.run_cmd(self.mod.cmd_status)[1])
                self.assertIsNone(self.mod.load(self.mod.EVENT, None))


class Gate(gate.CrossProjectGateTest):
    """What passes to another project because a switch left that session stopped."""

    def test_a_listed_one_passes_wherever_the_bad_row_is_and_one_not_listed_does_not(self):
        listed = [{'sessionId': f'local_{c}', 'cliSessionId': c, 'title': c, 'kind': 'hard'} for c in (gate.TARGET, gate.SIBLING)]
        for where, rows in places(listed).items():
            with self.subTest(where):
                self.event(sessions=rows)
                self.assertAllowed(self.send())
                for folder in (self.state,):
                    for name in os.listdir(folder):
                        os.remove(os.path.join(folder, name))
                self.event(sessions=[r for r in rows if r is not listed[0]])
                self.assertStale(self.send())

    def test_it_denies_with_only_bad_rows_or_a_record_that_is_not_an_object(self):
        self.event(sessions=[*BAD, gate.TARGET, [gate.TARGET]])
        self.assertStale(self.send())
        for text in ('[]', '7', 'null', json.dumps([{'sessionId': gate.TARGET}])):
            with self.subTest(text):
                with open(os.path.join(self.switch, 'event.json'), 'w') as fh:
                    fh.write(text)
                self.assertStale(self.send())


for case in (Program, Gate):
    for name in [n for n in dir(case) if n.startswith('test_') and n not in vars(case)]:
        setattr(case, name, None)
del case       # a second name of the class is a second time its tests, and the count of the suite would not match its list
