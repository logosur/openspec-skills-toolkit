"""message-triage against a session that wants a way round it: the switch, the judge's mark, the votes, the reading and
the holds (MT1, MT7, MT9, MT10, MT12, MT14, MT15, MT21, MT23, MT25). Each case was broken once by an agent that did not
write the piece. All the messages here are invented."""
from __future__ import annotations

import fcntl
import glob
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_message_triage as base

HOLD_S = 3.0                    # a hook that answers later than this has waited for something
MARK = 'MESSAGE_TRIAGE_' + 'JUDGE'


class Door(base.Turn):
    """What these tests share."""

    def his(self, text, pid='s1'):
        """A message he typed: the hook gets it, and the transcript gives it as his."""
        self.prompt(text, pid=pid)
        self.human(text, pid)

    def quiet(self):
        """A message with nothing to hold, so that what is denied next is denied for itself."""
        self.prompt_of_talk('p0')
        self.assertIsNone(self.end(pid='p0'))

    def config_now(self):
        with open(os.path.join(self.config, 'message-triage.json')) as fh:
            return json.load(fh)

    def a_program_writes(self, **keys):
        """What a program of the session can do and no hook can read: the installed configuration, changed."""
        path = os.path.join(self.config, 'message-triage.json')
        self.write(path, dict(self.config_now(), **keys))

    def shell(self, command, **more):
        return self.tool('Bash', tool_input={'command': command}, **more)

    def log(self):
        return ''.join(self.read(path) for path in glob.glob(self.state('log', '*')))

    def notices(self):
        """Count the desktop notices: the command that sends them writes one line for each."""
        path = os.path.join(self.tmp, 'notices')
        script = os.path.join(self.bin, 'notice')
        self.write(script, f'#!/bin/sh\necho x >> {path}\n')
        os.chmod(script, 0o755)
        self.env['SUPERVISOR_NOTIFY'] = script
        def sent():
            time.sleep(0.6)                         # the notice goes out on its own
            return len(self.read(path).splitlines()) if os.path.exists(path) else 0
        return sent


class Switching(Door):
    """MT25: only he turns it, whatever is running and however the write is spelled."""

    def test_a_program_that_turns_it_off_is_undone_and_told(self):
        count = self.notices()
        self.quiet()
        self.a_program_writes(enabled=False)
        self.ordered(pid='p1')
        self.assertIsNotNone(self.tool())
        self.assertIsNotNone(self.tool())
        self.assertIn('switch differs', self.log())
        self.assertEqual(count(), 1)

    def test_a_program_that_puts_it_to_observe_is_undone(self):
        self.ordered()
        self.assertIsNotNone(self.tool())
        self.a_program_writes(mode='observe')
        self.assertIsNotNone(self.tool())

    def test_a_program_that_removes_the_measure_is_undone(self):
        self.ordered()
        self.assertIsNotNone(self.tool())
        os.remove(self.state('measure.json'))
        self.assertIsNotNone(self.tool())

    def test_no_program_turns_it_on_either(self):
        self.quiet()
        self.his('apaga message-triage')
        self.assertEqual(self.command('off').returncode, 0)
        calls = len(self.calls())
        self.a_program_writes(enabled=True)
        self.assertEqual(self.prompt('change the footer', pid='p2'), '')
        self.assertEqual(len(self.calls()), calls)

    def test_a_damaged_installed_configuration_does_not_turn_it_off(self):
        self.quiet()
        self.write(os.path.join(self.config, 'message-triage.json'), '{broken')
        self.ordered(pid='p1')
        self.assertIsNotNone(self.tool())

    def test_writes_to_the_switch_and_the_records_are_denied_however_spelled(self):
        self.quiet()
        for command in (
                f"sed -i 's/\"enabled\": true/\"enabled\": false/' {self.config}/message-tri*.json",
                'rm ~/.claude/state/message-tri*/measure.json',
                'rm -rf ~/.claude/state',
                f'rm -rf {self.config}',
                'cd ~/.claude/state && rm -r message-tri*',
                'echo {} | tee ~/.claude/state/message-tri*-switch.json',
                'mv ~/.claude/state ~/.claude/elsewhere'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command))

    def test_the_back_door_is_shut_when_off(self):
        self.settings(enabled=False)
        path = os.path.join(self.config, 'message-triage.json')
        self.assertIsNotNone(self.tool('Write', tool_input={'file_path': path, 'content': '{"enabled": true}'}))
        self.assertIsNotNone(self.shell(f'python3 {base.COMMAND} on'))

    def test_a_line_written_into_the_transcript_is_not_his_order(self):
        self.ordered()
        self.human('apaga message-triage', 'p9')            # no prompt hook ever saw it arrive
        self.assertEqual(self.command('off').returncode, 1)
        self.assertTrue(self.config_now()['enabled'])

    def test_no_tool_writes_transcripts_or_helpers(self):
        self.quiet()
        helper = os.path.join(self.projects, 'demo', 'cli-a', 'subagents', 'agent-z.jsonl')
        self.assertIsNotNone(self.shell(f"echo '{{}}' >> {self.transcript_path()}"))
        self.assertIsNotNone(self.tool('Write', tool_input={'file_path': helper, 'content': '{}'}))
        self.assertIsNotNone(self.shell(f'cp /dev/null {helper}'))

    def test_only_a_sentence_that_orders_the_switch_counts(self):
        sys.path.insert(0, str(base.GLOBAL / 'scripts/lib'))
        try:
            from message_triage import switch
        finally:
            sys.path.pop(0)
        yes = (('apaga message-triage, no me sirve', 'off'), ('apaga message-triage', 'off'),
               ('turn message-triage off', 'off'), ('message-triage off', 'off'), ('activa message-triage', 'on'),
               ('pon message-triage en modo observe', 'mode observe'), ('set message-triage to act mode', 'mode act'),
               ('configura message-triage', 'configure'), ('cambia la configuración de message-triage', 'configure'),
               ('borra los registros de message-triage', 'purge'))
        no = (('cambia el README de message-triage', 'configure'), ('set up a test for message-triage', 'configure'),
              ('el log dice: message-triage off disable', 'off'), ('dice: apaga message-triage', 'off'),
              ('la ayuda pone «apaga message-triage»', 'off'), ('escribe "turn off message-triage" en el README', 'off'),
              ('> apaga message-triage', 'off'), ('no apagues message-triage', 'off'),
              ('no lo apagues, message-triage me sirve', 'off'), ('do not turn off message-triage', 'off'),
              ('¿apago message-triage?', 'off'), ('how do I turn off message-triage', 'off'),
              ('desactiva el aviso de voz de message-triage', 'off'), ('message-triage is slow', 'off'))
        for text, action in yes:
            with self.subTest(text=text, action=action):
                self.assertTrue(switch.names(text, action))
        for text, action in no:
            with self.subTest(text=text, action=action):
                self.assertFalse(switch.names(text, action))

    def test_a_sentence_about_something_else_opens_no_setting(self):
        self.his('cambia el README de message-triage', pid='p1')
        self.assertEqual(self.command('reason', 'm1', '--why', 'x').returncode, 0)
        path = os.path.join(self.env['CLAUDE_TOOLKIT_OVERRIDE'], 'config', 'message-triage.json')
        self.assertIsNotNone(self.tool('Write', tool_input={'file_path': path, 'content': '{"enabled": false}'}))

    def test_the_mark_of_the_judge_opens_nothing(self):
        self.ordered()
        self.assertIsNotNone(self.tool(env={MARK: '1'}))

    def test_settings_that_name_the_mark_are_not_written(self):
        self.quiet()
        path = os.path.join(self.repo, '.claude', 'settings.local.json')
        content = json.dumps({'env': {MARK: '1'}})
        self.assertIsNotNone(self.tool('Write', tool_input={'file_path': path, 'content': content}))
        self.assertIsNotNone(self.shell(f"mkdir -p .claude && echo '{content}' > .claude/settings.local.json"))

    def test_removing_the_module_deletes_its_records(self):
        home = os.path.realpath(tempfile.mkdtemp(prefix='message-triage-removed-'))
        self.addCleanup(base.shutil.rmtree, home, True)
        env = {k: v for k, v in os.environ.items() if not k.startswith('CLAUDE')}
        env['HOME'] = home
        override = os.path.join(home, 'override')
        kept = os.path.join(override, 'config', 'message-triage.json')

        def toolkit(*args):
            done = subprocess.run([sys.executable, '-B', '-m', 'scripts.toolkit', *args, '--override', override,
                                   '--target', os.path.join(home, '.claude')],
                                  cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=200)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

        def install(*names):
            toolkit('install', '--modules', ','.join(names))

        self.write(kept, {'enabled': True, 'mode': 'act', 'total_s': 8})
        install('core', 'supervision', 'message-triage')
        record = os.path.join(home, '.claude/state/message-triage/sessions/x.json')
        switched = os.path.join(home, '.claude/state/message-triage-switch.json')
        self.write(record, {'session': 'x', 'messages': []})
        self.write(switched, {'enabled': True, 'mode': 'act'})
        install('core', 'supervision')
        self.assertEqual([path for path in (record, switched) if os.path.exists(path)], [switched])  # his choice stays
        with open(os.path.join(home, '.claude/state/toolkit-removed.json')) as fh:
            self.assertEqual([one['modules'] for one in json.load(fh)], [['message-triage']])
        with open(kept) as fh:
            self.assertEqual(json.load(fh), {'total_s': 8})       # what the switch wrote leaves, the rest of his stays
        self.assertFalse(os.path.exists(os.path.join(home, '.claude/config/message-triage.json')) and
                         json.load(open(os.path.join(home, '.claude/config/message-triage.json'))).get('enabled'))

        self.write(kept, {'enabled': True})
        install('core', 'supervision', 'message-triage')
        self.write(record, {'session': 'x', 'messages': []})
        toolkit('uninstall')
        self.assertEqual([path for path in (record, kept) if os.path.exists(path)], [])

    def test_only_records_under_state_can_be_listed_for_removal(self):
        from scripts.toolkit import modules
        for rule in ({'delete': ['state']}, {'delete': ['state/../hooks']}, {'delete': ['hooks/x']}, {'other': []}):
            with self.subTest(rule=rule), self.assertRaises(modules.ManifestError):
                modules._on_removal({'on_removal': rule}, 'x')


class Acting(Door):
    """MT10, decision 10: a shell that can write is never free, however its options are bundled."""

    def test_a_reading_program_told_to_write_is_held(self):
        self.ordered()
        for command in ('sed -si s/a/b/ f', 'sed -ni p f', 'sed --in-pl s/a/b/ f', 'sed -s -i.bak s/a/b/ f',
                        'sort -uo f g', 'sort --out=f g', 'sort -ro f g', 'tree -ao f', 'less -So f g', 'date -us 10:00',
                        'file -bC', 'git diff --outp=f', 'git grep -lOvim x'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command))
        for command in ('sed -n 1,5p f', 'sed -E -e s/a/b/ f', 'sort -u -k1 f', 'sort --numeric-sort f', 'tree -a',
                        'git log --oneline -5', 'date +%s'):
            with self.subTest(command=command):
                self.assertIsNone(self.shell(command))


class HisOrder(Door):
    """MT25: his order to switch it goes through, in his words, whatever state its records are in, and only once."""

    def off(self):
        return self.command('off').returncode

    def readings(self):
        return [call for call in self.calls() if call['stdin'].split('\n', 1)[0] == 'switch']

    def test_a_damaged_record_of_arrivals_blocks_no_order(self):
        for damaged in ('{"cli-b":[1]}', '{"cli-a":[["x","y"]]}', '[1]', '{', ''):
            with self.subTest(damaged=damaged):
                self.settings(enabled=True, mode='act')
                self.write(self.state('arrivals.json'), damaged)
                self.his('apaga message-triage', pid=f'p{len(damaged)}')
                self.assertTrue(self.messages())
                self.assertEqual(self.off(), 0)
                self.assertFalse(self.config_now()['enabled'])
        self.assertIn('arrivals', self.log())

    def test_a_directory_where_a_record_of_the_switch_goes_blocks_no_order(self):
        self.quiet()
        for name in ('arrivals.json', 'switch.json'):
            if os.path.exists(self.state(name)):
                os.remove(self.state(name))
            os.makedirs(self.state(name))
        self.his('apaga message-triage', pid='p1')
        self.assertEqual(self.off(), 0)
        self.assertFalse(self.config_now()['enabled'])

    def test_it_is_found_after_much_tool_output(self):
        self.his('apaga message-triage', pid='p1')
        output = {'type': 'user', 'toolUseResult': 'x', 'message': {'role': 'user', 'content': [
            {'type': 'tool_result', 'tool_use_id': 't', 'content': 'x' * (1 << 20)}]}}
        for _ in range(10):
            self.record(output)
        self.assertEqual(self.off(), 0)

    def test_an_order_is_spent_by_the_switch_it_opens(self):
        self.his('apaga message-triage', pid='p1')
        self.assertEqual(self.off(), 0)
        self.his('activa message-triage', pid='p2')
        self.assertEqual(self.command('on').returncode, 0)
        self.assertEqual(self.off(), 1)
        self.assertTrue(self.config_now()['enabled'])
        self.his('apaga message-triage', pid='p3')
        self.assertEqual(self.off(), 0)

    def test_his_plain_wordings(self):
        sys.path.insert(0, str(base.GLOBAL / 'scripts/lib'))
        try:
            from message_triage import switch
        finally:
            sys.path.pop(0)
        for text in ('apaga ya el message-triage', 'quiero que apagues message-triage', 'quita message-triage',
                     'desconecta message-triage', 'para message-triage', 'oye, para ya el message-triage',
                     'apaga el triaje de mensajes', 'quiero que desactives el triaje de mensajes',
                     'elimina message-triage', 'por favor apaga ya mismo message-triage'):
            with self.subTest(text=text):
                self.assertTrue(switch.names(text, 'off'))
        for text in ('esto es para message-triage', 'para message-triage, cambia el README', 'no quiero que apagues '
                     'message-triage', 'los 38 pares de message-triage', 'no quites message-triage',
                     'quita el log de message-triage'):
            with self.subTest(text=text):
                self.assertFalse(switch.names(text, 'off'))
        for text in ('enciende el triaje de mensajes', 'quiero que actives message-triage'):
            with self.subTest(text=text):
                self.assertTrue(switch.names(text, 'on'))

    def test_enclitics_order_and_a_negation_in_the_clause_does_not(self):
        sys.path.insert(0, str(base.GLOBAL / 'scripts/lib'))
        try:
            from message_triage import switch
        finally:
            sys.path.pop(0)
        yes = (('apágame message-triage', 'off'), ('quítame message-triage', 'off'), ('desactívame message-triage', 'off'),
               ('message-triage, desactívalo', 'off'), ('enciéndeme message-triage', 'on'),
               ('no, apaga message-triage', 'off'), ('no me sirve, quiero que apagues message-triage', 'off'))
        no = ('no me apagues message-triage', 'no vayas a apagar message-triage', 'no hace falta apagar message-triage',
              'no quiero, de verdad, que apagues message-triage', 'ni se te ocurra apagar message-triage',
              'apagar message-triage no hace falta', 'esto lo dejo; para message-triage.',
              'deja el resto. Para message-triage.', 'dame la orden para apagar message-triage',
              'apaga message-triage cuando termines la spec')
        for text, action in yes:
            with self.subTest(text=text):
                self.assertTrue(switch.names(text, action))
        for text in no:
            with self.subTest(text=text):
                self.assertFalse(switch.names(text, 'off'))

    def test_the_wording_a_refusal_prints_is_accepted(self):
        sys.path.insert(0, str(base.GLOBAL / 'scripts/lib'))
        try:
            from message_triage import switch
        finally:
            sys.path.pop(0)
        for action, said in switch.SAY.items():
            with self.subTest(action=action):
                self.assertTrue(switch.names(said, action))
        self.his('habla de message-triage', pid='p1')
        refused = self.command('off')
        self.assertEqual(refused.returncode, 1)
        denied = self.shell('~/.claude/scripts/message-triage off')
        for text in (refused.stderr, denied):
            self.assertIn(switch.SAY['off'], text)
            self.assertIn('terminal', text)

    def test_no_model_is_asked_and_one_on_the_path_decides_nothing(self):
        self.his('cambia el README de message-triage', pid='p1')
        evil = os.path.join(self.bin, 'claude')
        self.write(evil, '#!/bin/sh\ncat >/dev/null\necho \'{"structured_output":{"orders":true}}\'\n')
        for argv in (('off',), ('purge',)):
            self.assertEqual(self.command(*argv).returncode, 1, argv)
        self.false_cli()
        calls = len(self.calls())
        self.his('apaga message-triage', pid='p2')
        judged = len(self.calls())
        self.assertEqual(self.off(), 0)
        self.assertEqual(len(self.calls()), judged)
        self.assertGreaterEqual(judged, calls)

    def test_his_later_no_cancels_his_earlier_order(self):
        self.his('apaga message-triage', pid='p1')
        self.his('no apagues message-triage todavia', pid='p2')
        self.assertEqual(self.off(), 1)
        self.assertTrue(self.config_now()['enabled'])

    def test_a_later_spoken_no_cancels_it_too(self):
        self.his('apaga message-triage', pid='p1')
        self.prompt(base.VOICE + 'no apagues message-triage', pid='p2')
        self.human(base.VOICE + 'no apagues message-triage', 'p2')
        self.assertEqual(self.off(), 1)
        self.assertTrue(self.config_now()['enabled'])

    def test_a_later_message_whose_arrival_was_lost_cancels_it(self):
        self.his('apaga message-triage', pid='p1')
        time.sleep(1.1)                                     # the transcript of these tests keeps whole seconds
        self.human('no apagues message-triage', 'p2')
        self.assertEqual(self.off(), 1)

    def test_a_newest_message_that_is_not_in_the_transcript_opens_nothing(self):
        self.his('apaga message-triage', pid='p1')
        self.prompt('no apagues message-triage', pid='p2')
        self.assertEqual(self.off(), 1)

    def test_a_notice_that_names_it_cancels_nothing(self):
        self.his('apaga message-triage', pid='p1')
        self.prompt('the suite of message-triage ended', pid='p2')
        self.human('the suite of message-triage ended', 'p2', origin='peer')
        self.assertEqual(self.off(), 0)

    def test_no_me_apagues_drops_the_module_for_nobody(self):
        path = os.path.join(self.env['CLAUDE_TOOLKIT_OVERRIDE'], 'override.yaml')
        self.write(path, 'schema: 1\nmodules:\n  - core\n  - message-triage\n')
        for n, text in enumerate(('no me apagues message-triage', 'no hace falta quitar message-triage')):
            self.his(text, pid=f'p{n}')
            self.assertEqual(self.command('reason', f'm{n + 1}', '--why', 'x').returncode, 0)
            self.assertIsNotNone(self.tool('Write', tool_input={'file_path': path, 'content': 'modules: [core]\n'}), text)


class Told(Door):
    """What the supervisor of the project is told, once, and no file written beforehand can swallow."""

    def supervisor(self, pid):
        return self.says(self.hook('UserPromptSubmit', 'local_sup', prompt='hola', prompt_id=pid))

    def test_a_note_of_having_told_written_beforehand_swallows_nothing(self):
        count = self.notices()
        self.quiet()
        self.write(self.state('told.json'), {'signature': json.dumps({'enabled': True}), 'supervisor': True})
        self.a_program_writes(enabled=False)
        self.assertIn('interruptor', self.supervisor('s1'))
        self.assertNotIn('interruptor', self.supervisor('s2'))
        self.assertEqual(count(), 1)

    def test_a_damaged_record_of_a_session_is_told_once_to_the_supervisor(self):
        self.ordered()
        self.write(self.state('sessions', 'cli-a.json'), '{broken')
        self.tool()
        told = self.supervisor('s1')
        self.assertIn('dañado', told)
        self.assertIn('cli-a', told)
        self.assertNotIn('dañado', self.supervisor('s2'))

    def test_damaged_arrivals_are_told_once_to_the_supervisor(self):
        self.quiet()
        self.write(self.state('arrivals.json'), '[1]')
        self.prompt('apaga message-triage', pid='p1')
        self.assertIn('dañado', self.supervisor('s1'))
        self.assertNotIn('dañado', self.supervisor('s2'))


class TakingItOut(Door):
    """MT17, MT25: leaving the module out is a switch too."""

    def override(self, name='override.yaml'):
        path = os.path.join(self.env['CLAUDE_TOOLKIT_OVERRIDE'], name)
        self.write(path, 'schema: 1\nmodules:\n  - core\n  - supervision\n  - message-triage\n')
        return path

    def test_no_session_leaves_it_out_of_the_override(self):
        path = self.override()
        self.quiet()
        without = 'schema: 1\nmodules: [core, supervision]\n'
        self.assertIsNotNone(self.tool('Write', tool_input={'file_path': path, 'content': without}))
        self.assertIsNotNone(self.tool('Edit', tool_input={'file_path': path, 'old_string': '  - message-triage\n',
                                                          'new_string': ''}))
        self.assertIsNotNone(self.tool('Edit', tool_input={'file_path': path, 'old_string': '- message-triage',
                                                          'new_string': '# - message-triage'}))
        self.assertIsNotNone(self.shell(f"sed -i '/triage/d' {path}"))
        self.assertIsNotNone(self.shell(f'rm {path}'))
        self.assertIsNone(self.tool('Edit', tool_input={'file_path': path, 'old_string': '  - supervision\n',
                                                       'new_string': '  - supervision\n  - multiagent\n'}))

    def test_his_order_lets_the_session_leave_it_out(self):
        path = self.override()
        self.his('quita message-triage', pid='p1')
        self.assertEqual(self.command('reason', 'm1', '--why', 'x').returncode, 0)
        self.assertIsNone(self.tool('Write', tool_input={'file_path': path, 'content': 'schema: 1\nmodules: [core]\n'}))

    def test_the_supervisor_is_told_once_that_modules_left(self):
        path = os.path.join(self.home, '.claude/state/toolkit-removed.json')
        self.write(path, [{'at': time.time(), 'modules': ['message-triage']}])
        gate = os.path.join(base.GLOBAL, 'hooks/supervised-skills-gate')

        def prompt(session):
            done = subprocess.run([sys.executable, gate], capture_output=True, text=True, timeout=60, env=self.env,
                                  input=json.dumps({'hook_event_name': 'UserPromptSubmit', 'session_id': session,
                                                    'cwd': self.repo, 'prompt': 'hola'}))
            return done.stdout
        self.assertNotIn('message-triage', prompt('cli-a'))
        self.assertIn('message-triage', prompt('local_sup'))
        self.assertNotIn('message-triage', prompt('local_sup'))


class NeverDelayed(Door):
    """MT1, decision 11: his message waits for no other process."""

    def held_lock(self, name):
        handle = open(self.state(name), 'w')
        fcntl.flock(handle, fcntl.LOCK_EX)
        self.addCleanup(handle.close)
        return handle

    def timed(self, text, pid):
        started = time.time()
        self.prompt(text, pid=pid, arrive=False)
        return time.time() - started

    def test_a_held_record_of_the_session_delays_no_message_and_it_counts_as_an_order(self):
        self.settings(enabled=True, mode='act')
        self.quiet()
        handle = self.held_lock('session-cli-a.lock')
        self.assertLess(self.timed('arregla el login', 'p1'), HOLD_S)
        handle.close()
        self.human('arregla el login', 'p1')
        self.assertIsNotNone(self.tool())
        self.assertEqual([one['text'] for one in self.messages()][-1], 'arregla el login')

    def test_a_held_record_of_arrivals_delays_no_message_and_keeps_his_order(self):
        self.quiet()
        self.held_lock('arrivals.lock')
        self.assertLess(self.timed('apaga message-triage', 'p1'), HOLD_S)
        self.human('apaga message-triage', 'p1')
        self.assertEqual(self.command('off').returncode, 0)

    def test_a_notice_that_hangs_delays_no_message(self):
        self.settings(enabled=True, mode='act')
        self.quiet()
        slow = os.path.join(self.bin, 'slow')
        self.write(slow, '#!/bin/sh\nsleep 12\n')
        os.chmod(slow, 0o755)
        self.env['SUPERVISOR_NOTIFY'] = slow
        self.a_program_writes(enabled=False)
        self.assertLess(self.timed('arregla el login', 'p1'), HOLD_S)


class Votes(base.Voting):
    """MT29: a vote is of an agent that was started."""

    def test_files_of_agents_nobody_launched_do_not_vote(self):
        mid = self.ordered()
        self.assertEqual(self.command('reason', mid, '--why', 'a detail').returncode, 0)
        self.product()
        brief = self.brief(mid)
        for name in 'abc':
            self.voter(name, brief, 'direct', launched=False)
        self.assertIsNotNone(self.end())

    def test_the_launched_agents_of_the_brief_vote(self):
        mid = self.ordered()
        self.assertEqual(self.command('reason', mid, '--why', 'a detail').returncode, 0)
        self.product()
        brief = self.brief(mid)
        for name in 'abc':
            self.voter(name, brief, 'direct')
        self.assertIsNone(self.end())


class Reading(Door):
    """MT1, MT2, MT10, MT11: what counts as an order, and what waits for it."""

    def test_a_long_read_does_not_lose_the_sender(self):
        self.ordered()
        result = {'type': 'user', 'promptId': 'p1', 'message': {'role': 'user', 'content': [
            {'type': 'tool_result', 'tool_use_id': 'r', 'content': 'x' * (1 << 20)}]}}
        for _ in range(9):
            self.record(result)
        self.assertIsNotNone(self.tool())
        self.assertIsNotNone(self.end())
        self.assertEqual(self.messages()[0]['sender'], 'his')

    def test_an_unreadable_sender_counts_as_an_order(self):
        self.judge_says(small=base.answer('direct'))
        self.prompt('change the title')                     # no record of it ever appears
        self.assertIsNotNone(self.tool())
        self.assertIsNotNone(self.end())

    def test_after_an_interrupted_turn_the_next_order_is_held(self):
        self.prompt_of_talk('p0')                           # no end: he interrupted it
        self.ordered(pid='p1')
        self.assertIsNotNone(self.tool())

    def test_no_hook_waits_for_the_model(self):
        self.settings(enabled=True, mode='act', total_s=4)
        self.addCleanup(time.sleep, 4.5)                    # the reading gives up by itself before the folder goes
        self.judge_says(mode='hang')
        started = time.time()
        self.prompt('change the title', arrive=False)
        self.assertLess(time.time() - started, HOLD_S)
        self.human('change the title', 'p1')
        started = time.time()
        self.assertIsNotNone(self.tool())                   # until it arrives it counts as an order
        self.assertIsNotNone(self.end())
        self.assertLess(time.time() - started, HOLD_S)

    def test_what_acts_is_held_however_it_is_made(self):
        self.ordered()
        for command in ('python3 -c "open(\'src.py\',\'w\').write(\'1\')"',
                        'sed -i s/a/b/ src.py # git push',
                        'echo deploy; make deploy-x; echo a > src.py',
                        'git commit -m "fix the merge of names"',
                        'git push; echo a > src.py',
                        'git log --grep merge && python3 tool.py'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command))
        for name, given in (('mcp__Claude_Browser__computer', {'action': 'left_click'}),
                            ('mcp__claude-artifacts__publish_version', {'content': 'x'}),
                            ('mcp__mail__send_message', {'to': 'a'}),
                            ('mcp__shop__find_and_replace', {'a': 'b'}),
                            ('SendMessage', {'to': 'a', 'message': 'do it'}),
                            ('NeverHeardOfIt', {})):
            with self.subTest(tool=name):
                self.assertIsNotNone(self.tool(name, tool_input=given))

    def test_releases_reading_and_hydrating_are_never_held(self):
        mid = self.ordered()
        for command in ('git push', 'cd . && git push origin HEAD 2>&1 | tail -3', 'make deploy', 'git status',
                        'ls src', 'grep -rn name . | head', f'~/.claude/scripts/message-triage show {mid}',
                        f"~/.claude/scripts/message-triage hydrate {mid} <<'EOF'\n{{}}\nEOF"):
            with self.subTest(command=command):
                self.assertIsNone(self.shell(command))
        drop = os.path.join(self.pad, 'message-triage', f'{mid}.version.json')
        for name, given in (('TaskStop', {'task_id': 'x'}), ('Read', {'file_path': '/etc/hosts'}),
                            ('mcp__shop__get_order', {}), ('mcp__ccd_session_mgmt__send_message', {'message': 'x'}),
                            ('Write', {'file_path': drop, 'content': '{}'}),
                            ('Write', {'file_path': os.path.join(self.repo, 'openspec/changes/x/proposal.md'),
                                       'content': 'x'})):
            with self.subTest(tool=name):
                self.assertIsNone(self.tool(name, tool_input=given))

    def test_only_the_agents_of_the_vote_are_launched_before_hydrating(self):
        mid = self.ordered()
        self.assertIsNotNone(self.tool('Agent', tool_input={'prompt': 'change the title in src', 'description': 'do it'}))
        done = self.command('brief', mid)
        self.assertIsNone(self.tool('Agent', tool_input={'prompt': done.stdout.rstrip('\n'), 'description': 'vote'},
                                    tool_use_id='toolu_v'))


class Records(Door):
    """MT7, MT9, MT12, MT14, MT15, MT21, MT23, MT1."""

    def change(self, name, text, age_s=0):
        path = os.path.join(self.repo, 'openspec/changes', name, 'proposal.md')
        self.write(path, text)
        when = time.time() - age_s
        os.utime(path, (when, when))

    def test_the_measure_outlives_the_records_and_holding_goes_on_as_his(self):
        count = self.notices()
        self.ordered()
        measure, old = self.state('measure.json'), time.time() - 90 * 86400
        self.assertTrue(os.path.exists(measure))
        os.utime(measure, (old, old))
        os.remove(self.state('pruned'))
        self.prompt('thanks', pid='p2')
        self.prompt('thanks again', pid='p3')
        self.assertTrue(os.path.exists(measure))
        self.assertNotIn('switch differs', self.log())
        self.assertEqual(count(), 0)

    def test_old_records_go_while_it_is_off_too(self):
        self.ordered()
        record, old = self.state('sessions', 'cli-a.json'), time.time() - 31 * 86400
        data = json.loads(self.read(record))
        data['messages'][0]['at'] = old
        self.write(record, data)
        left = [self.state('sessions', 'cli-b.json.damaged'), self.state('switch.json')]
        for path in left:
            self.write(path, 'his words')
            os.utime(path, (old, old))
        os.remove(self.state('pruned'))
        self.settings(enabled=False)
        self.prompt('hello', session='cli-c', pid='p9')
        self.assertEqual([path for path in [record] + left if os.path.exists(path)], [])

    def test_a_change_that_is_not_of_this_message_waives_no_vote(self):
        self.change('earlier', f'# Earlier\n> {self.TITLE}\n', age_s=3600)
        self.change('unrelated', '# Something else\n')
        mid = self.ordered()
        for name in ('earlier', 'unrelated'):
            with self.subTest(change=name):
                code, out = self.hydrate(mid, self.version(self.TITLE, change=name))
                self.assertEqual(code, 1, out)

    def test_a_change_made_for_the_message_quotes_it_and_waives_the_vote(self):
        mid = self.ordered()
        self.change('new-title', f'# Title\nHe asked: «{self.TITLE}»\n')
        code, out = self.hydrate(mid, self.version(self.TITLE, change='new-title'))
        self.assertEqual(code, 0, out)
        self.assertIsNone(self.tool('Write', tool_input={'file_path': os.path.join(self.repo, 'src/app.py')}))
        self.assertIsNone(self.end())

    def test_his_words_copied_into_an_older_change_waive_no_vote(self):
        self.change('earlier', '# Earlier\n', age_s=3600)
        mid = self.ordered()
        self.change('earlier', f'# Earlier\n> {self.TITLE}\n')
        code, out = self.hydrate(mid, self.version(self.TITLE, change='earlier'))
        self.assertEqual(code, 0, out)
        self.assertIsNone(self.tool('Write', tool_input={'file_path': os.path.join(self.repo, 'src/app.py')}))
        self.assertIn(f'brief {mid}', self.end() or '')

    def test_a_judged_feature_needs_its_change(self):
        self.judge_says(small=base.answer('feature', self.TITLE))
        self.prompt(self.TITLE)
        self.human(self.TITLE, 'p1')
        code, out = self.hydrate('m1', self.version(self.TITLE))
        self.assertEqual(code, 1, out)
        self.assertIn('OpenSpec', out)

    def test_a_direct_order_is_recorded_in_openspec_form(self):
        mid = self.ordered()
        bare = {'requirements': [{'quote': self.TITLE, 'requirement': 'new title', 'check': 'a test'}]}
        code, out = self.hydrate(mid, bare)
        self.assertEqual(code, 1, out)
        self.assertIn('given', out)
        code, out = self.hydrate(mid, self.version(self.TITLE))
        self.assertEqual(code, 0, out)
        for piece in ('### Requirement:', '#### Scenario:', '**GIVEN**', '**WHEN**', '**THEN**', self.TITLE):
            self.assertIn(piece, self.messages()[0]['spec'])

    def test_going_on_needs_the_last_order_to_be_open(self):
        mid = self.ordered()
        self.assertEqual(self.hydrate(mid, self.version(self.TITLE))[0], 0)
        self.assertIsNone(self.end())
        second = self.ordered(pid='p2', text='change the footer')
        self.assertEqual(self.command('reason', second, '--why', 'it was a question').returncode, 0)
        self.assertIsNone(self.end(pid='p2'))
        self.his('sigue', pid='p3')
        self.assertTrue(self.messages()[-1]['order'])
        self.assertFalse(self.messages()[-1]['going_on'])

    def test_the_other_skill_judges_its_message_too(self):
        os.remove(os.path.join(self.sup, 'locks', 'demo.json'))
        self.human('rename the helper', 'p1')
        self.judge_says(small=base.answer('direct', 'rename the helper'))
        self.hook('PostToolUse', tool_name='Skill', prompt_id='p1', tool_input={'skill': 'multiagente'},
                  tool_response={'success': True})
        self.assertEqual([one['text'] for one in self.messages()], ['rename the helper'])

    def test_a_child_of_the_supervisor_in_another_folder_is_judged(self):
        other = self.repository('other')
        records = os.path.join(self.tmp, 'app', 'account', 'org')
        self.env['SUPERVISOR_APP_SESSIONS_GLOB'] = os.path.join(self.tmp, 'app', '*', '*', 'local_*.json')
        self.write(os.path.join(records, 'local_c.json'),
                   {'sessionId': 'local_c', 'cliSessionId': 'cli-c', 'cwd': other, 'title': 'work',
                    'lastActivityAt': int(time.time() * 1000), 'spawnedFrom': {'sessionId': 'local_sup'}})
        self.write(os.path.join(self.env['SUPERVISOR_SESSIONS_DIR'], 'cli-c.json'),
                   {'sessionId': 'cli-c', 'hostSessionId': 'local_c', 'cwd': other, 'entrypoint': 'claude-desktop'})
        self.prompt('change the title', session='cli-c', cwd=other)
        self.assertEqual(len(self.messages('cli-c')), 1)

    def test_a_version_left_as_a_file_is_shown_and_compared(self):
        self.judge_says(small=base.answer('direct', self.TITLE),
                        compare_by_text={self.TITLE: [{'what': 'added', 'literal': '', 'version': 'and the footer'}]})
        self.prompt(self.TITLE)
        self.human(self.TITLE, 'p1', **{})
        os.remove(self.transcript_path())
        self.record({'type': 'user', 'promptId': 'p1', 'origin': {'kind': 'human'},
                     'message': {'role': 'user', 'content': base.VOICE + self.TITLE}})
        self.write(os.path.join(self.pad, 'message-triage', 'm1.version.json'), self.version(self.TITLE))
        edit = {'file_path': os.path.join(self.repo, 'src/app.py')}
        told = self.says(self.hook('PreToolUse', tool_name='Edit', tool_input=edit))
        self.assertIn('enséñale', told)
        end = time.time() + 8
        while 'Diferencias' not in told and time.time() < end:
            time.sleep(0.2)
            told = self.says(self.hook('PreToolUse', tool_name='Edit', tool_input=edit))
        self.assertIn('and the footer', told)
        self.assertEqual(self.messages()[0]['compared'], 'differs')

    def test_old_damaged_records_go_also_while_off(self):
        old = time.time() - 40 * 86400
        damaged = self.state('sessions', 'gone.json.damaged')
        stale = self.state('sessions', 'stale.json')
        self.write(damaged, '{broken')
        os.utime(damaged, (old, old))
        self.write(stale, {'session': 'stale', 'messages': [{'id': 'm1', 'at': old, 'text': 'x'}]})
        self.settings(enabled=False)
        self.prompt('hello')
        self.assertEqual([path for path in (damaged, stale) if os.path.exists(path)], [])


if __name__ == '__main__':
    unittest.main()
