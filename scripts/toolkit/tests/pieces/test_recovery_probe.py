"""The probe of design D22 (R12): without a proven hold nothing is stopped. Synthetic machine only."""
import contextlib
import io
import json
import os
import shutil
import tempfile
import time
import unittest
from datetime import datetime, timezone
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
        for part in self.probe.PARTS:
            self.write(part, part)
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
        self.write('state/recovery/holds/cli-t.log',
                   json.dumps({'at': at, 'line': line, 'passed': passed, 'second': second}) + '\n')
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
        self.probe.check_records(turns, typed=lambda turn: turn['text'].startswith('carry'))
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


class LoadedTest(ProbeBase):
    def test_any_part_of_the_hook_changed_voids_the_result(self):
        for part in self.probe.PARTS:
            with self.subTest(part=part):
                self.passed()
                self.assertEqual(self.probe.not_passed(PROJECT), None)
                self.write(part, 'another')
                self.assertIn('another hook', self.probe.not_passed(PROJECT))
                self.write(part, part)
        os.remove(os.path.join(self.dir, self.probe.PARTS[2]))
        self.assertIn('not installed', self.probe.not_passed(PROJECT))


class AppRecordsTest(ProbeBase):
    def test_two_fields_are_read_without_parsing_the_record(self):
        records = module('recovery.records')
        self.write('app/a/b/local_a.json', '{"sessionId": "local_a", "cliSessionId": "cli-a", "isArchived": false}')
        self.write('app/a/b/local_b.json', '{"cliSessionId":"cli-b","isArchived":true,"rest":[{"cliSessionId":"x"}]}')
        self.write('app/a/b/local_c.json', '{not json at all')
        self.write('app/a/b/local_d.json', '{"sessionId": "local_d", "n": 1, "rest": [{"cliSessionId": "nested"}]}')
        with mock.patch.object(records.settings, 'APP_SESSIONS_GLOB', os.path.join(self.dir, 'app', '*', '*', 'local_*.json')), \
                mock.patch.object(records.util, 'read_json', wraps=records.util.read_json) as parsed:
            found = records.app_sessions()
        self.assertEqual(found, {'local_a': {'cliSessionId': 'cli-a', 'isArchived': False},
                                 'local_b': {'cliSessionId': 'cli-b', 'isArchived': True},
                                 'local_c': {'cliSessionId': None, 'isArchived': False},
                                 'local_d': {'cliSessionId': None, 'isArchived': False}})
        self.assertEqual([call.args[0][-12:] for call in parsed.call_args_list], ['local_d.json'])


class TimerRecordsTest(ProbeBase):
    """The timer: the holds that are over, the one that woke without his yes and the turns of the records."""

    def setUp(self):
        super().setUp()
        self.records, self.hold = module('recovery.records'), module('recovery.hold')
        self.transcript = os.path.join(self.dir, 'projects', 'p', 'cli-a.jsonl')
        self.apps = {'local_a': {'sessionId': 'local_a', 'cliSessionId': 'cli-a'}}
        self.told = []
        for target, name, value in ((self.records.transcripts, 'session_files', lambda *_: (self.transcript, [])),
                                    (self.records, 'app_sessions', lambda: self.apps)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.machine = mock.Mock(now=lambda: self.now, notify=lambda *said: self.told.append(said))

    def stamp(self, ago):
        return datetime.fromtimestamp(self.now - ago, timezone.utc).isoformat()

    def said(self, ago, text, opened='task_notification', **more):
        return {'type': 'user', 'timestamp': self.stamp(ago), 'turnOrigin': opened, 'entrypoint': 'claude-desktop',
                'message': {'content': text}, **more}

    def answer(self, ago, **more):
        return {'type': 'assistant', 'timestamp': self.stamp(ago),
                'message': {'model': 'm', 'usage': {'cache_creation_input_tokens': 900}}, **more}

    def transcript_of(self, *records):
        self.write('projects/p/cli-a.jsonl', ''.join(json.dumps(one) + '\n' for one in records))

    def held(self, **more):
        self.hold.change('cli-a', lambda _: {'session': 'local_a', 'project': 'alpha', 'since': self.now - 600,
                                             'answered': self.now - 7200, 'scheduled': [], **more})

    def test_the_summary_of_a_compaction_is_no_turn(self):
        self.transcript_of(self.answer(800), self.said(100, '<a-tag/>\nThe summary', isCompactSummary=True))
        self.assertEqual(list(self.records.turns(self.now - 1000)), [])

    def test_the_output_of_the_tools_and_the_later_answers_are_not_parsed(self):
        result = {'type': 'user', 'timestamp': self.stamp(700), 'message': {'content': [{'type': 'tool_result'}]}}
        wake = self.answer(600)
        wake['message']['content'] = [{'type': 'tool_use', 'name': 'ScheduleWakeup', 'input': {'prompt': 'look again'}}]
        self.transcript_of(self.said(900, 'do it', opened='human'), self.answer(800), *[result] * 50,
                           *[self.answer(700)] * 50, wake, self.said(100, '<task-notification>x'))
        with mock.patch.object(self.records.json, 'loads', wraps=json.loads) as parsed:
            turns = list(self.records.turns(self.now - 1000))
        self.assertEqual([one['text'] for one in turns], ['do it', '<task-notification>x'])
        self.assertEqual(turns[1]['scheduled'], ['look again'])
        self.assertEqual(parsed.call_count, 4)

    def sweep(self):
        self.passed()
        self.records.sweep(self.machine)
        return self.hold.read('cli-a'), (self.probe.load() or {}).get('void')

    def test_woke_cold_without_his_yes(self):
        self.held()
        self.transcript_of(self.said(60, '<task-notification>x</task-notification>'), self.answer(50))
        held, void = self.sweep()
        self.assertIsNone(held)
        self.assertIn('900 tokens', void['why'])
        self.assertIn('900 tokens', self.told[0][1])

    def test_his_turn_a_granted_wake_or_a_warm_one_are_no_escape(self):
        for name in ('his', 'granted', 'warm'):
            with self.subTest(name=name):
                self.held(**({'answered': self.now - 300} if name == 'warm' else {}))
                self.transcript_of(self.said(60, 'go', 'human' if name == 'his' else 'peer'), self.answer(50))
                if name == 'granted':
                    with open(self.hold.path('cli-a')[:-5] + '.log', 'w') as fh:
                        fh.write(json.dumps({'at': self.now - 60, 'line': 'granted', 'passed': True}) + '\n')
                self.assertEqual(self.sweep(), (None, None))

    def test_it_stays_while_the_model_has_not_answered_and_goes_with_its_session(self):
        self.held()
        self.transcript_of(self.answer(7200), self.answer(30, isApiErrorMessage=True))
        self.assertIsNotNone(self.sweep()[0])
        self.apps['local_a']['isArchived'] = True
        self.assertEqual(self.sweep(), (None, None))

    def test_one_that_escaped_stays_void_until_proven_again(self):
        self.probe.void('escaped', by='unasked')
        self.probe.check_records([], typed=lambda turn: False)
        self.assertEqual(self.probe.load()['void']['by'], 'unasked')

    def test_the_records_against_the_list(self):
        wake = {'type': 'tool_use', 'name': 'ScheduleWakeup', 'input': {'prompt': 'look at it'}}
        self.transcript_of(self.said(500, 'first of the session'), self.answer(400, message={'model': 'm', 'content': [wake]}),
                           self.said(300, '<task-notification>x</task-notification>'),
                           self.said(200, 'look at it', 'scheduled'), self.said(100, 'I wrote this', 'human'))
        self.records.check(self.now)
        self.assertIsNone(self.probe.load().get('void'))
        self.assertTrue(self.probe.load()['checked'])
        self.transcript_of(self.answer(400), self.said(-5, 'The application says something new', 'system'))
        self.records.check(self.now)
        self.assertIn('«The application says', self.probe.load()['void']['why'])

    def test_once_a_day_and_only_where_a_probe_was_made(self):
        with mock.patch.object(self.records, 'check') as check:
            self.records.daily(self.now)
            self.passed(checked=False)
            self.records.daily(self.now)
            self.passed()
            self.records.daily(self.now + 60)
        self.assertEqual(check.call_count, 1)

    def test_a_held_throwaway_session(self):
        self.write('projects/p/cli-a.jsonl', '')
        with mock.patch.object(self.hold.transcripts, 'session_files', lambda *_: (self.transcript, [])):
            self.assertIn('without', self.probe.set_hold('cli-a', without_second=True))
        held = self.hold.read('cli-a')
        self.assertTrue(held['probe'] and held['without_second'] and held['answered'] < self.now - 3600)
        self.assertEqual(self.sweep()[0]['probe'], True)


if __name__ == '__main__':
    unittest.main()
