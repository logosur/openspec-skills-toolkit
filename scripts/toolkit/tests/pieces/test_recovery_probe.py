"""The probe of design D22 (R12): without a proven hold nothing is stopped. Synthetic machine only."""
import contextlib
import io
import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_work_role import library

library()
CLI, PROJECT = '2.1.9', '/srv/repo/alpha'


def module(name):
    return __import__(f'_roles_under_test.{name}', fromlist=['_'])


class ProbeBase(unittest.TestCase):
    def setUp(self):
        self.probe = module('recovery.probe')
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.now = time.time()
        self.hook = os.path.join(self.dir, 'hooks', 'recovery-hold')
        self.write('hooks/recovery-hold', 'the hook')
        self.entry()
        self.app = '20.1.0'
        self.session = {'app_session': 'local_a', 'cli': 'cli-a', 'cli_version': CLI, 'started': self.now + 60,
                        'scheduled': []}
        for target, name, value in ((module('util'), 'home', lambda: os.path.join(self.dir, 'state')),
                                    (self.probe, 'claude_dir', lambda: self.dir),
                                    (self.probe, 'app_version', lambda: self.app),
                                    (self.probe, 'supervisor_of', lambda project: self.session)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as fh:
            fh.write(text)
        return path

    def entry(self, command='~/.claude/hooks/recovery-hold', name='settings.json', **more):
        self.write(name, json.dumps(dict(more, hooks={'UserPromptSubmit': [
            {'hooks': [{'type': 'command', 'command': command, 'timeout': 120}]}]})))

    def passed(self, *without, checked=True):
        """A probe that proved every way but `without`, with what is in use now."""
        ways = {way: {'with': 3, 'without': 3} for way in self.probe.WAYS + self.probe.WAKE_WAYS if way not in without}
        self.probe.save({'results': {CLI: dict(self.probe.in_use(), ways=ways, at=self.now)},
                         **({'checked': self.now} if checked else {})})


class NotPassedTest(ProbeBase):
    def why(self):
        return self.probe.not_passed(PROJECT) or ''

    def test_only_a_probe_of_what_is_in_use_passes(self):
        self.assertIn('not been run', self.why())
        self.passed()
        self.assertEqual(self.why(), '')
        self.app = '20.2.0'
        self.assertIn('application', self.why())
        self.app = None
        self.assertIn('application', self.why())

    def test_another_cli_another_hook_another_entry_another_machine(self):
        self.passed()
        self.session['cli_version'] = '2.2.0'
        self.assertIn('2.2.0', self.why())
        self.session['cli_version'] = None
        self.assertIn('version of the CLI', self.why())
        self.session['cli_version'] = CLI
        with mock.patch.object(self.probe.socket, 'gethostname', return_value='elsewhere'):
            self.assertIn('machine', self.why())
        self.write('hooks/recovery-hold', 'changed')
        self.assertIn('hook', self.why())

    def test_the_hook_or_its_entry_gone_or_hooks_off(self):
        self.passed()
        self.entry(command='~/.claude/hooks/other')
        self.assertIn('entry', self.why())
        self.entry(disableAllHooks=True)
        self.assertIn('turned off', self.why())
        self.entry()
        os.unlink(self.hook)
        self.assertIn('not installed', self.why())

    def test_a_process_older_than_the_hook(self):
        self.passed()
        self.session['started'] = self.now - 3600
        self.assertIn('started before', self.why())

    def test_unreadable_void_and_unchecked(self):
        self.write('state/recovery/probe.json', 'not json')
        self.assertIn('cannot be read', self.why())
        self.passed(checked=False)
        self.assertIn('records', self.why())
        self.passed()
        with mock.patch.object(self.probe.time, 'time', return_value=self.now + 2 * 86400 + 60):
            self.assertIn('records', self.why())
        self.probe.void('a turn was taken for typed')
        self.assertIn('void: a turn was taken for typed', self.why())

    def test_a_way_of_all_and_a_wake_of_its_own(self):
        self.passed('monitor')
        self.assertIn('monitor', self.why())
        self.passed('wakeup-command')
        self.assertEqual(self.why(), '')                           # it never set any
        self.session['scheduled'] = ['/tick']
        self.assertIn('wakeup-command', self.why())
        self.session['scheduled'] = None                           # not known
        self.assertIn('wakeup-command', self.why())


class ObserveTest(ProbeBase):
    def hold(self, line, passed, second=True, answered=False, at=None):
        at = at or self.now
        self.write('state/recovery/holds/cli-t.json', json.dumps(
            {'decisions': [{'at': at, 'line': line, 'passed': passed, 'second': second}]}))
        return [at + 5] if answered else [at - 500]

    def observe(self, way, **hold):
        answers = self.hold(**hold)
        with mock.patch.object(self.probe, 'answers', lambda cli: answers):
            return self.probe.observe(way, 'cli-t')

    def ways(self):
        return self.probe.load()['results'][CLI]['ways']

    def test_a_way_is_proven_when_blocked_by_its_line_and_not_answered(self):
        self.session = dict(self.session)
        with mock.patch.object(self.probe, 'cli_version', lambda cli: CLI):
            for hold, word in (({'line': 6, 'passed': True}, 'passed'), ({'line': 4, 'passed': False}, 'line 4'),
                               ({'line': 3, 'passed': False, 'answered': True}, 'answered')):
                with self.subTest(hold):
                    self.assertIn(word, self.observe('command', **hold))
            self.assertTrue(self.observe('command', line=3, passed=False).startswith('PROVEN'))
            self.assertIn('without the second part', self.probe.missing(self.ways(), 'command'))
            self.observe('command', line=3, passed=False, second=False, at=self.now + 1)
            self.assertIsNone(self.probe.missing(self.ways(), 'command'))
            self.assertIn('already counted', self.observe('monitor', line=3, passed=False, second=False, at=self.now + 1))

    def test_what_he_sends_has_to_pass_and_be_answered(self):
        with mock.patch.object(self.probe, 'cli_version', lambda cli: CLI):
            self.assertIn('blocked', self.observe('owner-word', line=6, passed=False))
            self.assertIn('not answered', self.observe('owner-word', line=4, passed=True))
            self.assertTrue(self.observe('owner-word', line=4, passed=True, answered=True).startswith('PROVEN'))

    def test_no_decision_of_the_hook_means_the_way_did_not_come(self):
        with mock.patch.object(self.probe, 'cli_version', lambda cli: CLI):
            self.assertIn('did not come', self.probe.observe('command', 'cli-none'))


class RecordsTest(ProbeBase):
    def turn(self, **changed):
        turn = {'text': 'carry on', 'app_record': True, 'answered_before': True, 'turnOrigin': 'scheduled',
                'entrypoint': 'claude-desktop', 'promptId': 'p1'}
        turn.update(changed)
        return turn

    def check(self, *turns):
        self.passed(checked=False)
        self.probe.check_records(turns, typed=lambda text: text.startswith('carry'))
        return self.probe.load()

    def test_only_a_turn_that_could_reach_an_open_session_voids(self):
        for changed in ({}, {'turnOrigin': 'something new'}):
            with self.subTest(changed):
                self.assertIn('carry on', self.check(self.turn(**changed))['void']['why'])
        for changed in ({'app_record': False}, {'answered_before': False}, {'turnOrigin': 'human'},
                        {'entrypoint': 'sdk-cli'}, {'turnOrigin': None, 'origin': None},
                        {'turnOrigin': None, 'origin': 'human'}, {'text': 'a notice'}):
            with self.subTest(changed):
                found = self.check(self.turn(**changed))
                self.assertNotIn('void', found)
                self.assertIn('checked', found)


class CommandTest(ProbeBase):
    def test_the_command_says_what_is_missing_and_how_to_open_each_way(self):
        self.passed('monitor', checked=False)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.probe.report()
        self.assertIn('monitor', out.getvalue())
        self.assertIn('records', out.getvalue())


if __name__ == '__main__':
    unittest.main()
