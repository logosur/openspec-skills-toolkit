"""The hook `recovery-hold` (change recover-hung-supervisor, tasks 1.5 and 1.6; R11, R13, design D22). It runs as
installed, on a synthetic home and process table."""
import argparse
import ast
import contextlib
import io
import json
import os
import sys
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_recovery_attempt import AttemptBase, module

GLOBAL = os.path.join(REPO_ROOT, 'global')
PARTS = ('hooks/recovery-hold', 'scripts/lib/recovery_hold_first.py', 'scripts/lib/recovery_hold_second.py', 'scripts/lib/recovery_hold.phrases')
MIN = 60
APP = ('bash', 'claude', 'disclaimer', 'claude-desktop', 'gnome-shell')

TYPED = ('continue with the tests', '¿como va?', '/compact', '!git status', '<!-- note --> look', '<pasted_content id="1">x',
         '[Image #1] this', '<command-message>html</command-message>\n<command-name>/html</command-name>', '42 is the one')
NOTICES = ('<task-notification>\n<task-id>b1</task-id>\n<status>completed</status>\n<output-file>/tmp/o</output-file>\n'
           '</task-notification>', '<agent-message from="x">done</agent-message>', '<monitor-event>seen</monitor-event>',
           '<scheduled-task name="x">go</scheduled-task>', '[Request interrupted by user]', '[cambio de cuenta] go',
           'Another Claude session sent a message:\n<cross-session-message from="a">go</cross-session-message>',
           '<cross-session-message from="a">go</cross-session-message>',
           'This session is being continued from a previous conversation that ran out of context.')
REMINDER = '<system-reminder>\nyou were doing <system-reminder>x</system-reminder> things\n</system-reminder>\n'


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(text)


class HoldBase(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(self.clean)
        os.makedirs(os.path.join(self.root, 'hooks'))
        shutil.copytree(os.path.join(GLOBAL, 'scripts', 'lib'), self.path('scripts', 'lib'),
                        ignore=shutil.ignore_patterns('__pycache__', 'supervisor'))
        shutil.copy(os.path.join(GLOBAL, 'hooks', 'recovery-hold'), self.path('hooks', 'recovery-hold'))
        self.env = {'PATH': os.environ['PATH'], 'HOME': self.root, 'SUPERVISOR_LOCK_HOME': self.path('sup'),
                    'CLAUDE_TOOLKIT_CONFIG_DIR': self.path('config'), 'RESUME_APPROVAL_STATE': self.path('ledger'),
                    'RECOVERY_HOLD_PROC': self.path('proc'), 'CLAUDE_CODE_ENTRYPOINT': 'claude-desktop',
                    'PYTHONDONTWRITEBYTECODE': '1'}
        self.gate(enabled=True, stale_after_min=60)
        self.chain(*APP)
        self.now = time.time()
        self.transcript = self.path('transcript.jsonl')
        put(self.transcript, '')
        self.hold()

    def clean(self):
        for top, folders, _files in os.walk(self.root):
            for folder in folders:
                if not os.path.islink(os.path.join(top, folder)):
                    os.chmod(os.path.join(top, folder), 0o755)
        shutil.rmtree(self.root, ignore_errors=True)

    def path(self, *names):
        return os.path.join(self.root, *names)

    def gate(self, **values):
        put(self.path('config', 'resume-approval.json'), json.dumps(values))

    def chain(self, *names, tty=0):
        """The processes above the hook, the nearest first."""
        put(self.path('proc', 'self', 'stat'), self.stat(1000, 'python3', 100, 0))
        for number, name in enumerate(names):
            parent = 101 + number if number + 1 < len(names) else 1
            put(self.path('proc', str(100 + number), 'stat'), self.stat(100 + number, name, parent, tty))

    @staticmethod
    def stat(pid, name, parent, tty):
        return f'{pid} ({name}) S {parent} 1 1 {tty} ' + ' '.join(['0'] * 14) + f' {5000 + pid} 0 0\n'

    def hold(self, **changed):
        values = {'project': 'alpha', 'session': 'local_a', 'since': self.now - 5 * MIN,
                  'answered': self.now - 90 * MIN, 'process': [101, '5101'], 'scheduled': [], 'notices': [], 'more': 0}
        values.update(changed)
        put(self.path('sup', 'recovery', 'holds', 'cli-a.json'), json.dumps(values))

    def held(self):
        with open(self.path('sup', 'recovery', 'holds', 'cli-a.json'), encoding='utf-8') as fh:
            return json.load(fh)

    def log(self):
        with open(self.path('sup', 'recovery', 'holds', 'cli-a.log'), encoding='utf-8') as fh:
            return [json.loads(line) for line in fh]

    def send(self, prompt, session='cli-a', **more):
        payload = {'session_id': session, 'hook_event_name': 'UserPromptSubmit', 'prompt': prompt,
                   'transcript_path': self.transcript, **more}
        out = subprocess.run([self.path('hooks', 'recovery-hold')], input=json.dumps(payload), capture_output=True,
                             text=True, env=self.env, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout) if out.stdout.strip() else {}

    def passes(self, prompt, **more):
        said = self.send(prompt, **more)
        self.assertNotIn('decision', said, prompt)
        return (said.get('hookSpecificOutput') or {}).get('additionalContext')

    def blocked(self, prompt, **more):
        self.assertEqual(self.send(prompt, **more).get('decision'), 'block', prompt)

    def yes(self, ago=MIN, **row):
        os.makedirs(self.path('ledger'), exist_ok=True)
        with open(self.path('ledger', 'decisions.log'), 'a', encoding='utf-8') as fh:
            fh.write(json.dumps({'at': self.now - ago, 'target': 'local_a', 'verdict': 'GRANT', **row}) + '\n')

    def answer(self, ago, **more):
        stamp = datetime.fromtimestamp(self.now - ago, timezone.utc).isoformat().replace('+00:00', 'Z')
        record = {'type': 'assistant', 'timestamp': stamp, 'message': {'model': 'm'}, **more}
        put(self.transcript, json.dumps(record) + '\n')


class WayInTest(HoldBase):
    """R13: what he types goes in, whatever fails."""

    def both_ways(self):
        for prompt in (TYPED[0], REMINDER + TYPED[1]):
            self.passes(prompt)
        self.blocked(NOTICES[0])
        self.passes(TYPED[2])

    def test_every_form_he_types(self):
        for prompt in TYPED:
            with self.subTest(prompt=prompt):
                self.passes(prompt)
                self.passes(REMINDER + prompt)

    def test_an_image_alone(self):
        self.passes('', attachments=[{'type': 'image'}])
        self.passes('', attachments=[])

    def test_without_the_first_file(self):
        os.remove(self.path('scripts', 'lib', 'recovery_hold_first.py'))
        self.passes('continue')
        self.blocked(NOTICES[0])

    def test_without_the_second_part(self):
        os.remove(self.path('scripts', 'lib', 'recovery_hold_second.py'))
        self.both_ways()
        self.assertEqual({one['second'] for one in self.log()}, {False})

    def test_held_by_the_probe_without_it(self):
        self.hold(without_second=True)
        self.both_ways()
        self.assertEqual({one['second'] for one in self.log()}, {False})

    def test_second_part_late(self):
        put(self.path('scripts', 'lib', 'recovery_hold_second.py'), 'import time\ntime.sleep(20)\n')
        self.env['RECOVERY_HOLD_LIMIT'] = '0.3'
        started = time.time()
        self.both_ways()
        self.assertLess(time.time() - started, 15)

    def test_second_part_fails(self):
        put(self.path('scripts', 'lib', 'recovery_hold_second.py'), 'raise SystemExit(3)\n')
        self.both_ways()

    def test_hold_unreadable(self):
        put(self.path('sup', 'recovery', 'holds', 'cli-a.json'), '{broken')
        self.both_ways()

    def test_gate_configuration_unreadable(self):
        put(self.path('config', 'resume-approval.json'), '{broken')
        self.both_ways()

    @unittest.skipIf(os.geteuid() == 0, 'root writes anywhere')
    def test_nothing_can_be_written(self):
        os.chmod(self.path('sup', 'recovery', 'holds'), 0o500)
        self.both_ways()

    def test_phrases_missing(self):
        os.remove(self.path('scripts', 'lib', 'recovery_hold.phrases'))
        self.both_ways()
        self.blocked(NOTICES[-1])

    def test_not_even_python(self):
        put(self.path('bin', 'python3'), '#!/bin/sh\nexit 127\n')
        os.chmod(self.path('bin', 'python3'), 0o755)
        self.env['PATH'] = self.path('bin') + os.pathsep + self.env['PATH']
        self.passes('continue')
        self.passes('/compact')
        self.blocked(NOTICES[0])

    def test_processes_unreadable(self):
        self.env['RECOVERY_HOLD_PROC'] = self.path('nothing')
        self.both_ways()


# Forms of his that the hook does not know: a pasted block alone, the view of an artifact, and an image alone, which the
# event does not say it carries (with and without a reminder before it).
UNKNOWN = ('<document index="1">\nsome private words 4411\n</document>', '<artifact-view url="x">\nmore\n</artifact-view>',
           '', REMINDER)


class NeverBlocksHimTest(HoldBase):
    """The hold blocks only what it recognises as automatic."""

    def test_what_it_does_not_know_goes_in(self):
        for prompt in UNKNOWN:
            with self.subTest(prompt=prompt[:20]):
                self.passes(prompt)
        self.blocked(NOTICES[0])

    def test_and_also_when_the_hook_is_broken(self):
        os.remove(self.path('scripts', 'lib', 'recovery_hold_first.py'))
        for prompt in UNKNOWN:
            self.passes(prompt)
        self.blocked(NOTICES[0])
        self.blocked(NOTICES[7])

    def test_the_shape_is_written_and_never_the_text(self):
        for prompt in UNKNOWN + ('[Something new 12] private words 4411',):
            self.passes(prompt)
        with open(self.path('sup', 'recovery', 'unknown-forms.log'), encoding='utf-8') as fh:
            kept = fh.read()
        for shape in ('<document>', '<artifact-view>', 'empty', 'reminders only', '[aaaaaaaaa aaa 99]'):
            self.assertIn(shape, kept)
        self.assertNotIn('4411', kept)
        self.assertNotIn('private', kept)

    def test_what_each_list_of_the_toolkit_calls_automatic_is_recognised(self):
        prefixes = module('human_turns').NOT_HUMAN_PREFIXES
        for prefix in prefixes:
            with self.subTest(prefix=prefix):
                self.blocked(prefix + ' and the rest')

    def test_a_person_in_the_application_under_another_name_or_by_remote_control(self):
        self.chain('claude', 'disclaimer', 'electron')
        self.passes('carry on please')
        self.chain('claude', 'claude', 'systemd')
        put(self.path('proc', '101', 'cmdline'), 'claude\0remote-control\0')
        self.env['CLAUDE_CODE_ENTRYPOINT'] = 'cli'
        self.passes('carry on please')


class HoldEndTest(HoldBase):
    """A hold never outlives its day, whatever became of who set it."""

    def test_past_its_day_it_holds_nothing_and_goes(self):
        self.hold(since=self.now - 23 * 3600)
        self.blocked(NOTICES[0])
        self.hold(since=self.now - 25 * 3600)
        self.passes(NOTICES[0])
        self.assertFalse(os.path.exists(self.path('sup', 'recovery', 'holds', 'cli-a.json')))

    def test_one_that_cannot_be_read_ends_too(self):
        path = self.path('sup', 'recovery', 'holds', 'cli-a.json')
        put(path, '{broken')
        self.blocked(NOTICES[0])
        os.utime(path, (self.now - 25 * 3600, self.now - 25 * 3600))
        self.passes(NOTICES[0])


class HoldTest(HoldBase):
    """R11: what nobody typed does not open a cold turn."""

    def test_nobody_typed_it(self):
        for prompt in NOTICES:
            with self.subTest(prompt=prompt):
                self.blocked(prompt)
                self.blocked(REMINDER + prompt)
        self.assertEqual(len(self.held()['notices']), 18)
        self.assertEqual(self.log()[-1]['passed'], False)
        self.assertEqual({one['second'] for one in self.log()}, {False, True})

    def test_the_reason_says_how_to_get_in(self):
        self.assertIn('put a word before it', self.send(NOTICES[0])['reason'])

    def test_words_he_could_type_are_no_phrase_of_the_application(self):
        self.passes('Try again')

    def test_a_session_that_is_not_held_is_untouched(self):
        self.assertEqual(self.send(NOTICES[0], session='cli-b'), {})
        self.assertFalse(os.path.exists(self.path('sup', 'recovery', 'holds', 'cli-b.log')))

    def test_warm_answered_or_gate_off(self):
        for name, do in (('warm', lambda: self.hold(answered=self.now - 20 * MIN)),
                         ('answered', lambda: self.answer(2 * MIN)),
                         ('off', lambda: self.gate(enabled=False))):
            with self.subTest(name=name):
                self.setUp()
                do()
                self.passes(NOTICES[0])

    def test_an_api_error_is_not_an_answer(self):
        self.answer(2 * MIN, isApiErrorMessage=True)
        self.blocked(NOTICES[0])

    def test_cold_by_the_figure_of_the_gate(self):
        self.hold(answered=self.now - 45 * MIN)
        self.passes(NOTICES[0])
        self.gate(enabled=True, stale_after_min=30)
        self.blocked(NOTICES[0])
        self.gate(enabled=True, stale_after_min=90)
        self.passes(NOTICES[0])

    def test_cold_when_unknown_or_the_process_is_another(self):
        self.hold(answered=None)
        self.blocked(NOTICES[0])
        self.hold(answered=self.now - 20 * MIN, process=[999, '1'])
        self.blocked(NOTICES[0])

    def test_a_yes_of_the_gate_lets_one_message_in(self):
        self.yes()
        self.blocked(NOTICES[0])
        self.assertIn('b1 completed /tmp/o', self.passes(NOTICES[6]))
        self.blocked(NOTICES[6])

    def test_what_is_not_a_yes(self):
        for name, row in (('looked', {'peek': True}), ('wait', {'verdict': 'WAIT approval'}), ('old', {'ago': 400}),
                          ('before the hold', {'ago': 6 * MIN}), ('another', {'target': 'local_b'})):
            with self.subTest(name=name):
                self.setUp()
                self.yes(**row)
                self.blocked(NOTICES[7])

    def test_what_the_session_scheduled(self):
        self.hold(scheduled=['look at the   queue', '/loop 5m check', 'resume it'])
        for prompt in ('look at the queue', REMINDER + 'look at\nthe queue', '/loop 5m check', 'resume it',
                       '<command-message>loop</command-message>\n<command-name>/loop</command-name>\n'
                       '<command-args>5m check</command-args>'):
            with self.subTest(prompt=prompt):
                self.blocked(prompt)
        self.passes('look at the other queue')
        self.passes('/compact')

    def test_a_program_that_resumes_it(self):
        for name, chain, entry, tty, typed in (
                ('inside a session', ('bash', 'claude', 'bash', 'claude', 'disclaimer', 'claude-desktop'), 'sdk-cli', 0, False),
                ('inside a terminal one', ('claude', 'bash', 'claude', 'bash', 'gnome-terminal-'), 'cli', 34816, False),
                ('by a timer', ('claude', 'sh', 'systemd'), 'cli', 0, False),
                ('a person at a terminal', ('claude', 'bash', 'gnome-terminal-'), 'cli', 34816, True)):
            with self.subTest(name=name):
                self.chain(*chain, tty=tty)
                self.env['CLAUDE_CODE_ENTRYPOINT'] = entry
                (self.passes if typed else self.blocked)('carry on please')

    def test_more_than_can_be_kept(self):
        for _ in range(25):
            self.blocked(NOTICES[0])
        self.assertEqual((len(self.held()['notices']), self.held()['more']), (20, 5))
        self.assertIn('and 5 more', self.passes('what happened?'))


class ReleaseTest(HoldBase):
    """R13: the second way out, only by his order."""

    def release(self, said):
        run = module('recovery.run')
        arguments = dict.fromkeys(('probe', 'way', 'of', 'list', 'keep', 'ack', 'rearm', 'id'))
        out = io.StringIO()
        with mock.patch.dict(os.environ, {'SUPERVISOR_LOCK_HOME': self.path('sup')}), \
                mock.patch.object(run, 'owner_said', lambda words: said), contextlib.redirect_stdout(out):
            run.cmd_recover(argparse.Namespace(release='local_a', order='let it go', **arguments))
        return out.getvalue()

    def test_by_the_app_id_or_the_cli_id_with_what_was_kept(self):
        self.blocked(NOTICES[0])
        printed = self.release(True)
        self.assertIn('RELEASED cli-a', printed)
        self.assertIn('b1 completed', printed)
        self.passes(NOTICES[0])
        self.assertIn('NOT HELD', self.release(True))

    def test_without_his_order_nothing_is_released(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.release(False)
        self.blocked(NOTICES[0])

    def test_the_reason_of_a_block_names_the_way_out(self):
        self.assertIn('recover --release cli-a --order', self.send(NOTICES[0])['reason'])


class ShippedTest(unittest.TestCase):
    """R8: it ships looking, with every limit written."""

    def test_the_configuration(self):
        with open(os.path.join(GLOBAL, 'config', 'supervision.json'), encoding='utf-8') as fh:
            shipped = json.load(fh)['recovery']
        self.assertEqual((shipped.pop('mode'), shipped.pop('on')), ('look', []))
        self.assertEqual(shipped, module('recovery.rules').DEFAULTS)


class EntryTest(unittest.TestCase):
    def test_the_second_part_knows_the_verdicts_of_the_gate(self):
        with open(os.path.join(GLOBAL, 'scripts', 'lib', 'recovery_hold_second.py'), encoding='utf-8') as fh:
            said = re.search(r"^GRANTED = (\(.*?\))", fh.read(), re.M).group(1)
        with mock.patch.object(sys, 'path', [os.path.join(GLOBAL, 'scripts', 'lib')] + sys.path):
            self.assertEqual(ast.literal_eval(said), __import__('resume_ledger').GRANTED)

    def test_its_own_entry_with_room_for_both_parts(self):
        with open(os.path.join(GLOBAL, 'settings', 'hooks.supervision.json'), encoding='utf-8') as fh:
            groups = json.load(fh)['UserPromptSubmit']
        entries = [(len(group['hooks']), one) for group in groups for one in group['hooks']
                   if 'recovery-hold' in one['command']]
        self.assertEqual(entries, [(1, {'type': 'command', 'command': '~/.claude/hooks/recovery-hold',
                                        'timeout': 120})])

    def test_the_three_files_are_installed(self):
        with open(os.path.join(GLOBAL, 'modules', 'supervision.yaml'), encoding='utf-8') as fh:
            listed = fh.read()
        for part in PARTS:
            self.assertIn(f'{{src: global/{part}, dest: {part}', listed)

    def test_no_word_of_the_brake_of_pauses_is_missing(self):
        with open(os.path.join(GLOBAL, 'scripts', 'project-pause'), encoding='utf-8') as fh:
            block = re.search(r'NOT_HUMAN_PREFIXES = \((.*?)\)   #', fh.read(), re.S).group(1)
        plain = re.sub(r"CONFIG\['[^']*'\]", '', block)   # the markers of the configuration open with «[»
        words = [one for one in re.findall(r"'([^']*)'", plain) if one[:1].isalpha()]
        self.assertTrue(words)
        with open(os.path.join(GLOBAL, 'scripts', 'lib', 'recovery_hold_first.py'), encoding='utf-8') as fh:
            hook = fh.read()
        for word in words:
            self.assertIn(f'"{word}"', hook)


class StepThreeTest(AttemptBase):
    """The attempt writes the hold before the stop, and what was blocked goes with the message."""

    def test_the_hold_is_there_before_the_stop_and_its_notices_go_in_the_message(self):
        rid = self.plan()
        self.assertNotIn('hold', self.machine.supervisors['local_a'])
        self.assertEqual(self.run_.begin(self.machine, rid)['do'], 'stop')
        self.assertIn('hold', self.machine.supervisors['local_a'])
        self.machine.supervisors['local_a']['kept'] = ['task-notification b1 completed /tmp/o']
        self.machine.stop('local_a')
        sent = self.run_.answer(self.machine, rid, 'Stopped the session.')
        self.assertIn('Notices held since you were stopped', sent['text'])
        self.assertIn('b1 completed', sent['text'])

    def test_without_a_hold_nothing_is_stopped_and_he_is_told(self):
        self.machine.supervisors['local_a']['unheld'] = 'its hold cannot be written'
        rid = self.plan()
        done = self.run_.begin(self.machine, rid)
        self.assertEqual((done['do'], done['why']), ('none', 'its hold cannot be written'))
        self.assertEqual((self.of(rid)['step'], self.of(rid)['outcome']), ('ended', 'unheld'))
        self.assertIn('is not stopped: its hold cannot be written', self.machine.notices[-1][1])

    def test_the_schedule_cannot_be_read_again(self):
        self.machine.supervisors['local_a']['reread'] = False
        rid, sent = self.stopped()
        self.assertIn('Only what was scheduled before the stop is held', sent['text'])


class RealHoldTest(HoldBase):
    """What step 3 writes is what the hook reads."""

    def setUp(self):
        super().setUp()
        environment = mock.patch.dict(os.environ, {'SUPERVISOR_LOCK_HOME': self.path('sup')})
        environment.start()
        self.addCleanup(environment.stop)
        self.hold_module, facts = module('recovery.hold'), module('recovery.facts')
        self.machine = facts.Machine(now=lambda: self.now - 5 * MIN)
        stamp = datetime.fromtimestamp(self.now - 90 * MIN, timezone.utc).isoformat()
        self.asked = [{'type': 'assistant', 'timestamp': stamp, 'message': {'model': 'm', 'content': [
            {'type': 'tool_use', 'name': 'ScheduleWakeup', 'input': {'prompt': 'look at the queue'}}]}}]
        self.write()
        for name, value in (('live', lambda *_: {'sessionId': 'cli-a', 'pid': 101, 'procStart': '5101'}),
                            ('transcript', lambda *_: self.transcript)):
            patch = mock.patch.object(facts.Machine, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(self.hold_module.transcripts, 'session_files', lambda *_: (self.transcript, []))
        patch.start()
        self.addCleanup(patch.stop)
        os.remove(self.path('sup', 'recovery', 'holds', 'cli-a.json'))

    def write(self):
        put(self.transcript, ''.join(json.dumps(one) + '\n' for one in self.asked))

    def test_written_read_and_released(self):
        self.assertIsNone(self.machine.hold('local_a', 'alpha'))
        self.assertEqual(self.held()['scheduled'], ['look at the queue'])
        self.assertEqual(self.held()['process'], [101, '5101'])
        self.blocked('look at the queue')
        self.blocked(NOTICES[0])
        self.assertEqual(self.machine.kept('local_a'), ['text', 'task-notification b1 completed /tmp/o'])   # both blocked
        self.machine.unhold('local_a')
        self.passes(NOTICES[0])

    def test_what_cannot_be_held(self):
        self.asked[0]['message']['content'][0]['input']['prompt'] = '<<autonomous-loop>>'
        self.write()
        self.assertIn('a mark', self.machine.hold('local_a', 'alpha'))
        put(self.transcript, '{"CronCreate" broken\n')
        self.assertIn('cannot be read', self.machine.hold('local_a', 'alpha'))
        self.assertFalse(os.path.exists(self.path('sup', 'recovery', 'holds', 'cli-a.json')))


if __name__ == '__main__':
    unittest.main()
