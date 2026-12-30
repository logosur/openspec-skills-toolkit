"""Who opened a turn decides how the session speaks in it (hooks/quiet-turns, scripts/quiet-turns).

The hook and the command run as processes over synthetic transcripts with the record shapes of the app. `TwoNights` rebuilds
two real sessions from `fixtures/quiet_turns_nights.json`, which keeps only times, kinds and lengths."""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_supervised_skills_gate import SkillsBase

BREACHES = ('between', 'closing', 'long', 'repeated', 'after_answer', 'unaccepted', 'observing')
HOOK = str(REPO_ROOT / 'global/hooks/quiet-turns')
COMMAND = str(REPO_ROOT / 'global/scripts/quiet-turns')
NIGHTS = REPO_ROOT / 'scripts/toolkit/tests/fixtures/quiet_turns_nights.json'

SILENT, HIS = '[turno automático]', '[turno suyo]'       # how each order begins
REST = '[turno suyo, ya contestado]'
WORDS = ('«Terminado:»', '«Fallo:»', '«Decisión:»', '«Corrección:»', '«Incumplimiento:»')
NO_TEXT, INSISTS, DUTY = 'acaba sin texto', '«Visto»', 'callarlo es peor que el ruido'
EMPTY = '[Your previous response had no visible output. Please continue and produce a user-visible response.]'
VOICE_NOTE = ('<system-reminder>\nThe first line of text after this note that is not a system reminder came from a voice '
              'call that the user started from this session.\n</system-reminder>\n')
NOTICE = '<task-notification>\n<task-id>t1</task-id>\n<status>completed</status>\n</task-notification>'
FAILED = NOTICE.replace('completed', 'failed')
AUTOMATIC = {
    'notification': NOTICE,
    'after a reminder': '<system-reminder>\nnote <system-reminder>nested</system-reminder>\n</system-reminder>\n' + NOTICE,
    'after a content mark': '<artifact-content-authored-by-others/>\n' + NOTICE,
    'system notice': '[SYSTEM NOTIFICATION - NOT USER INPUT]\nx',
    'peer': 'Another Claude session sent a message:\n<cross-session-message from="local_x">\nhola\n</cross-session-message>',
    'peer, bare': '<cross-session-message from="local_x">\nhola\n</cross-session-message>',
    'agent': '<agent-message from="a">x</agent-message>',
    'hand-back': '[Subagent hand-back] x',
    'side sessions': '<side-sessions-event>x</side-sessions-event>',
    'ci': '<ci-monitor-event>x</ci-monitor-event>',
    'delivery': '[Cross-session delivery notice] x',
    'not user': '[MESSAGE FROM NON-USER SOURCE - NOT USER INPUT]\nx',
    'scheduled': '<scheduled-task name="x" file="y">\nx\n</scheduled-task>',
    'brief': 'Background (from the session that started this one): x',
    'task brief': 'Task (from the session that started this one): x',
    'limit': 'I hit my usage limit while you were working, please continue',
    'quit': 'The app was quit while you were working. Please continue',
}


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'


class Transcript:
    """A transcript file that grows the way the app writes one. Times go one second apart from `start`."""

    def __init__(self, path, start=None):
        self.path, self.now, self.cwd, self.messages = path, start or time.time() - 3000, None, 0
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, 'a').close()

    def put(self, *records, at=None):
        with open(self.path, 'a') as fh:
            for record in records:
                self.now = at if at is not None else self.now + 1
                head = {'timestamp': iso(self.now), 'isSidechain': False}
                if self.cwd:
                    head['cwd'] = self.cwd
                fh.write(json.dumps(dict(head, **record)) + '\n')
        return self

    def opened(self, kind='task_notification', text=NOTICE, at=None, **extra):
        origin = {'human': 'human', 'peer': 'peer'}.get(kind, 'task-notification')
        return self.put(dict({'type': 'user', 'turnOrigin': kind, 'origin': {'kind': origin},
                              'message': {'role': 'user', 'content': text}}, **extra), at=at)

    def his(self, text='¿Cómo va?', at=None):
        return self.opened('human', text, at)

    def queued(self, kind='task-notification', text=NOTICE, at=None):
        att = {'type': 'queued_command', 'prompt': text, 'origin': {'kind': kind}, 'commandMode': 'prompt'}
        if kind == 'human':
            att['humanTurn'] = True
        return self.put({'type': 'attachment', 'attachment': att}, at=at)

    def said(self, text, stop='end_turn', at=None, message=None, **extra):
        self.messages += 1
        return self.put(dict({'type': 'assistant', 'message': {
            'id': message or f'm{self.messages}', 'role': 'assistant', 'model': 'claude-x', 'stop_reason': stop, 'content': [{'type': 'text', 'text': text}]}},
            **extra), at=at)

    def between(self, text, at=None, message=None):
        return self.said(text, 'tool_use', at, message)

    def silent_end(self, at=None):
        """The turn ends and the session wrote nothing."""
        return self.put({'type': 'system', 'subtype': 'stop_hook_summary'}, at=at)

    def insisted(self, at=None):
        return self.sent_back(EMPTY, at)

    def tool(self, name='Bash', ident='u1', at=None):
        return self.put({'type': 'assistant', 'message': {'role': 'assistant', 'model': 'claude-x', 'stop_reason': 'tool_use',
                         'content': [{'type': 'tool_use', 'id': ident, 'name': name, 'input': {}}]}}, at=at)

    def result(self, ident='u1', error=False, at=None):
        return self.put({'type': 'user', 'message': {'role': 'user', 'content': [
            {'type': 'tool_result', 'tool_use_id': ident, 'content': 'ok', 'is_error': error}]}}, at=at)

    def sent_back(self, text='Stop hook feedback:\nArma el vigilante.', at=None):
        return self.put({'type': 'user', 'isMeta': True, 'message': {'role': 'user', 'content': text}}, at=at)

    def compacted(self, kind=None, at=None):
        return self.put({'type': 'user', 'isCompactSummary': True, 'turnOrigin': kind, 'message': {
            'role': 'user', 'content': 'This session is being continued from a previous conversation'}}, at=at)

    def order(self, text, at=None):
        return self.put({'type': 'attachment', 'attachment': {
            'type': 'hook_additional_context', 'hookEvent': 'UserPromptSubmit', 'content': [text]}}, at=at)


class Base(unittest.TestCase):
    maxDiff = None

    def mkdir(self, name):
        path = os.path.join(self.tmp, name)
        os.makedirs(path, exist_ok=True)
        return path

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='quiet-turns-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, 'home')
        self.config = os.path.join(self.tmp, 'config')
        os.makedirs(self.home)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(('CLAUDE', 'SUPERVISOR_', 'FALLBACK_', 'XDG_'))}
        self.env.update(HOME=self.home, CLAUDE_TOOLKIT_CONFIG_DIR=self.config,
                        SUPERVISOR_LOCK_HOME=os.path.join(self.tmp, 'sup'))
        self.settings()
        self.log = self.new('s1')

    def settings(self, projects=('*',), **more):
        self.configure('quiet-turns', dict(more, projects=list(projects)))

    def configure(self, piece, values):
        os.makedirs(self.config, exist_ok=True)
        with open(os.path.join(self.config, piece + '.json'), 'w') as fh:
            fh.write(values if isinstance(values, str) else json.dumps(values))

    def new(self, session, start=None):
        return Transcript(os.path.join(self.home, '.claude/projects/-demo', session + '.jsonl'), start)

    @property
    def state(self):
        return os.path.join(self.home, '.claude/state/quiet-turns')

    def errors(self):
        path = os.path.join(self.state, 'errors.log')
        if not os.path.exists(path):
            return ''
        with open(path) as fh:
            return fh.read()

    def run_raw(self, stdin, argv=(HOOK,), **env):
        done = subprocess.run([sys.executable, *argv], input=stdin, capture_output=True, text=True, timeout=60,
                              cwd=self.tmp, env=dict(self.env, **env))
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        return done.stdout

    def hook(self, payload, **env):
        out = self.run_raw(json.dumps(payload), **env).strip()
        if not out:
            return ''
        got = json.loads(out)['hookSpecificOutput']
        self.assertEqual(got['hookEventName'], payload['hook_event_name'])
        return got['additionalContext']

    def prompt(self, text, log=None, env=None, **extra):
        log = log or self.log
        return self.hook(dict({'hook_event_name': 'UserPromptSubmit', 'prompt': text, 'cwd': log.cwd or self.tmp,
                               'session_id': os.path.basename(log.path)[:-6], 'transcript_path': log.path}, **extra),
                         **(env or {}))

    def compact(self, source='compact', **extra):
        return self.hook(dict({'hook_event_name': 'SessionStart', 'source': source, 'session_id': 's1', 'cwd': self.tmp,
                               'transcript_path': self.log.path}, **extra))

    def stop(self, last='', log=None, **extra):
        """The hook at the end of a turn: it never says anything."""
        log = log or self.log
        out = self.run_raw(json.dumps(dict({
            'hook_event_name': 'Stop', 'session_id': os.path.basename(log.path)[:-6], 'transcript_path': log.path,
            'cwd': log.cwd or self.tmp, 'last_assistant_message': last, 'stop_hook_active': False}, **extra)))
        self.assertEqual(out, '')

    def rows(self, name='breaches.jsonl'):
        path = os.path.join(self.state, name)
        if not os.path.exists(path):
            return []
        with open(path) as fh:
            return [json.loads(line) for line in fh]

    def count(self, *args, session='s1'):
        out = json.loads(self.run_raw('', (COMMAND, 'count', '--json', '--since', '24h', *args)))
        self.whole = out
        return next((s for s in out['sessions'] if s['session'] == session), None)

    def assertSilent(self, text, msg=None):
        self.assertTrue(text.startswith(SILENT), (msg, text))
        for part in (NO_TEXT, INSISTS, 'registro', 'dos frases', DUTY, 'sin comprobar', 'en observación') + WORDS:
            self.assertIn(part, text, msg)
        self.assertNotIn('una sola palabra', text, msg)

    def assertHis(self, text, msg=None):
        self.assertTrue(text.startswith(HIS), (msg, text))
        self.assertNotIn(NO_TEXT, text, msg)
        self.assertIn('contestarle entero' if 'termina de' in text else 'contéstale entero', text, msg)
        for part in ('después de contestarle', 'dos frases', 'cómo va', 'sin comprobar', 'en observación') + WORDS:
            self.assertIn(part, text, msg)

    def assertRest(self, text, msg=None):
        """He has his answer: silence until the closing, that is free."""
        self.assertTrue(text.startswith(REST), (msg, text))
        for part in ('hasta el cierre', 'dos frases', DUTY) + WORDS:
            self.assertIn(part, text, msg)
        self.assertNotIn('contestarle entero', text, msg)


class WhoOpened(Base):
    def tearDown(self):
        self.assertEqual(self.errors(), '')      # nothing here may pass because the hook failed

    def test_every_automatic_opener_gets_the_silence_order(self):
        for n, (name, text) in enumerate(AUTOMATIC.items()):
            log = self.new(f'auto{n}')
            log.his().said('Va bien.')
            self.assertSilent(self.prompt(text, log), name)

    def test_the_first_prompt_of_a_session_without_a_transcript_yet(self):
        self.assertSilent(self.prompt(AUTOMATIC['brief'], transcript_path=os.path.join(self.tmp, 'none.jsonl')))

    def test_what_he_writes_gets_a_full_answer_and_no_silence(self):
        for text in ('¿Cómo va?', '/cierra-sesion', '<bash-input>ls</bash-input>', '', 'mira esto: ' + NOTICE,
                     '<system-reminder>x</system-reminder>\nhola', '<command-message>qa</command-message>'):
            got = self.prompt(text)
            self.assertHis(got, text)
            self.assertIn('sin narrar', got)
            self.assertNotIn('más corto', got)

    def test_what_he_says_aloud_is_answered_shorter(self):
        for text in (VOICE_NOTE + 'cómo va eso', 'Spoken on a voice call, by a caller who may not know: cómo va'):
            got = self.prompt(text)
            self.assertHis(got)
            self.assertIn('más corto', got)
        # the words of a call inside an automatic notice do not make it his
        self.assertSilent(self.prompt(NOTICE + ' came from a voice call', self.new('call')))

    def test_a_list_of_blocks_is_read_too(self):
        self.assertSilent(self.prompt([{'type': 'text', 'text': NOTICE}]))
        self.assertHis(self.prompt([{'type': 'image'}, {'type': 'text', 'text': 'mira'}]))

    def test_a_notice_while_he_is_being_answered_does_not_silence_the_answer(self):
        self.log.his().tool()
        got = self.prompt(NOTICE)
        self.assertHis(got)
        self.assertIn('termina de contestarle entero', got)
        self.log.queued().result().said('Va bien: queda una parte.')
        self.assertSilent(self.prompt(NOTICE))

    def test_his_message_not_yet_in_the_transcript_counts(self):
        self.log.opened().said('Hecho.')
        self.assertHis(self.prompt('¿Cómo va?'))
        self.assertIn('termina de contestarle', self.prompt(NOTICE))
        self.log.now = time.time() + 2
        self.log.his().said('Bien.')
        self.assertSilent(self.prompt(NOTICE))

    def test_his_message_inside_an_automatic_turn_makes_it_his(self):
        self.log.opened().tool()
        self.assertHis(self.prompt('¿Cómo va?'))
        self.log.queued('human', '¿Cómo va?').result().tool(ident='u2')
        self.assertIn('termina de contestarle', self.prompt(NOTICE))

    def test_a_dialog_he_answers_makes_the_turn_his_and_a_denied_one_does_not(self):
        self.log.opened().tool('AskUserQuestion', 'q1').result('q1', error=True).tool()
        self.assertSilent(self.prompt(NOTICE))
        self.log.tool('AskUserQuestion', 'q2').result('q2').tool()
        self.assertIn('termina de contestarle', self.prompt(NOTICE))

    def test_a_running_automatic_turn_is_told_once(self):
        self.log.opened('peer').said('Hecho.')
        self.assertSilent(self.prompt(NOTICE))
        self.log.opened().tool()
        self.assertEqual(self.prompt(NOTICE), '')
        self.log.result().said('Hecho.')
        self.assertSilent(self.prompt(NOTICE))

    def test_a_turn_ends_with_its_last_message_its_stop_or_his_interruption(self):
        ends = {'message': lambda log: log.said('Bien.'),
                'stop': lambda log: log.put({'type': 'system', 'subtype': 'stop_hook_summary'}),
                'duration': lambda log: log.put({'type': 'system', 'subtype': 'turn_duration'}),
                'interrupted': lambda log: log.put({'type': 'user', 'message': {'role': 'user', 'content': [
                    {'type': 'text', 'text': '[Request interrupted by user for tool use]'}]}})}
        for name, end in ends.items():
            log = self.new('end-' + name)
            log.his().tool()
            end(log)
            self.assertSilent(self.prompt(NOTICE, log), name)
        log = self.new('reopened')
        log.his().said('Bien.').sent_back()        # sent back: still answering him
        self.assertIn('termina de contestarle', self.prompt(NOTICE, log))

    def test_a_subagent_line_does_not_count(self):
        self.log.opened().said('Hecho.').tool(at=None)
        self.log.said('x')
        self.log.put({'type': 'user', 'isSidechain': True, 'turnOrigin': 'human', 'message': {'content': 'x'}})
        self.assertSilent(self.prompt(NOTICE))

    def test_a_compaction_repeats_the_order_of_the_open_turn(self):
        self.assertEqual(self.compact(), '')                            # nothing open
        self.log.opened().tool()
        self.assertSilent(self.compact())
        self.assertEqual(self.compact(agent_id='a1'), '')
        self.assertEqual(self.compact(source='resume'), '')
        self.log.compacted('task_notification').tool()
        self.assertSilent(self.compact())
        self.log.queued('human', 'hola').tool()
        self.assertHis(self.compact())
        self.log.between('Va bien: queda una parte.')
        self.assertRest(self.compact())
        self.log.compacted('human').tool()
        self.assertRest(self.compact())
        self.log.queued('human', '¿y ahora?')
        self.assertHis(self.compact())
        self.log.said('Bien.')
        self.assertEqual(self.compact(), '')

    def test_a_notice_after_his_answer_asks_for_silence_until_the_closing(self):
        self.log.his().between('Va bien: queda una parte.').tool()
        self.assertRest(self.prompt(NOTICE))
        self.log.queued().result().tool('AskUserQuestion', 'q1').result('q1').tool()    # he answered a dialog
        self.assertIn('termina de contestarle entero', self.prompt(NOTICE))
        self.log.between('Hago lo segundo.').tool()
        self.assertRest(self.prompt(NOTICE))
        self.log.now = time.time() + 1
        self.log.said('Queda hecho.')
        self.assertSilent(self.prompt(NOTICE))

    def test_his_message_just_written_is_owed_even_after_an_older_answer(self):
        self.log.his().between('Va bien.').tool()
        self.assertHis(self.prompt('¿Y lo otro?'))
        self.assertIn('termina de contestarle', self.prompt(NOTICE))

    def test_a_turn_that_ends_without_text_is_over(self):
        for name, end in {'the app says it': lambda log: log.silent_end(), 'only the hook knows': lambda log: None}.items():
            log = self.new('silent-' + name[:3])
            log.opened().tool().result()
            self.prompt(NOTICE, log)
            end(log)
            self.stop(log=log)
            self.assertSilent(self.prompt(NOTICE, log), name)

    def test_a_turn_sent_back_after_the_stop_goes_on(self):
        self.log.opened().tool()
        self.assertSilent(self.prompt(NOTICE))
        self.stop()
        self.log.now = time.time() + 1
        self.log.sent_back()
        self.assertEqual(self.prompt(NOTICE), '')

    def test_who_receives_no_order(self):
        for name, kw in {'subagent': {'agent_id': 'a1'}, 'headless': {'env': {'CLAUDE_CODE_ENTRYPOINT': 'sdk-cli'}},
                         'reserve run': {'env': {'CLAUDE_FALLBACK_RUN': '1'}}}.items():
            self.assertEqual(self.prompt(NOTICE, **kw), '', name)
        report = 'Another Claude session sent a message:\n<cross-session-message from="local_x">\n{} demo, 10:00'
        self.assertEqual(self.prompt(report.format('[informe de supervisión]')), '')
        self.configure('supervision', {'reports': {'marker': '[parte]'}})
        self.assertEqual(self.prompt(report.format('[parte]')), '')
        self.assertSilent(self.prompt(report.format('[informe de supervisión]')))
        # the marker only counts where the message begins
        self.assertSilent(self.prompt(NOTICE + 'x' * 600 + '[parte]'))

    def test_an_opener_out_of_reach_is_not_silenced(self):
        self.log.tool()
        got = self.prompt(NOTICE)
        self.assertTrue(got.startswith(HIS), got)
        self.assertIn('Si en este turno el desarrollador te ha escrito, contéstale entero', got)
        self.assertIn(DUTY, got)

    def test_other_events_get_nothing(self):
        for event in ('Stop', 'SubagentStop', 'PreToolUse', ''):
            self.assertEqual(self.run_raw(json.dumps({'hook_event_name': event, 'prompt': NOTICE})), '')


def breaches(**kinds):
    return dict({name: kinds.get(name, 0) for name in BREACHES}, total=sum(kinds.values()))


class Count(Base):
    def test_each_kind_of_text(self):
        self.log.opened().between('Miro el registro.').between('Sigo.').said('Hecho.')
        self.log.opened('peer', AUTOMATIC['peer']).said('La suite sigue en cola. Miro luego.')
        self.log.his().between('Lo miro.').said('Va bien. Queda una parte. La acabo hoy.')
        got = self.count()
        self.assertEqual((got['visible'], got['one_word'], got['automatic_turns'], got['his_between']), (4, 1, 2, 1))
        self.assertEqual(got['breaches'], breaches(between=2, closing=1))
        self.assertEqual(got['declared'], {'done': 0, 'failure': 0, 'decision': 0, 'correction': 0, 'unmet': 0, 'total': 0})
        self.assertEqual(self.whole['totals'], {'visible': 4, 'declared': 0, 'breaches': 3})

    def test_a_declared_text_is_an_exception_wherever_it_is(self):
        words = {'done': 'Terminado', 'failure': 'Fallo', 'decision': 'Decisión', 'correction': 'Corrección',
                 'unmet': 'Incumplimiento'}
        for kind, word in words.items():
            for form in (f'{word}: ', f'**{word}:** ', f'**{word}**: ', f'{word.lower()}: '):
                for where in ('between', 'said'):
                    for sentences, long in ((1, 0), (2, 0), (3, 1)):
                        with self.subTest(form=form, where=where, sentences=sentences):
                            log = self.new('d')
                            os.truncate(log.path, 0)
                            log.opened()
                            getattr(log, where)(form + ' '.join(['El despliegue 1.2 va así.'] * sentences))
                            got = self.count(session='d')
                            self.assertEqual((got['declared'][kind], got['declared']['total']), (1, 1))
                            self.assertEqual(got['breaches'], breaches(long=long))

    def test_a_word_in_the_middle_declares_nothing(self):
        self.log.opened().said('He mirado el Fallo: era otro.')
        self.log.opened().said('Fallos: ninguno')
        got = self.count()
        self.assertEqual((got['declared']['total'], got['breaches']['closing']), (0, 2))

    def test_what_a_stop_hook_asked_for_is_not_a_breach(self):
        for n, asked in enumerate(('Antes de terminar el turno: toca parte de estado para el desarrollador',
                                   'hay un informe de estado que el desarrollador no ha recibido',
                                   'mensajes que no consta que el desarrollador haya visto')):
            log = self.new(f'a{n}')
            log.opened().said('Hecho.').sent_back('Stop hook feedback:\n' + asked).said('Uno dos. Tres. Cuatro.')
            log.opened().said('Uno dos. Tres. Cuatro.')         # the permission was for that text only
            got = self.count(session=f'a{n}')
            self.assertEqual((got['asked'], got['breaches']['total'], got['visible']), (1, 1, 3), asked)
        log = self.new('answer')
        log.opened().said('Hecho.').sent_back('Stop hook feedback:\nel desarrollador te ha escrito en esta sesión')
        log.said('Va bien. Queda una parte.')
        self.assertEqual(self.count(session='answer')['breaches']['total'], 0)
        log = self.new('other')
        log.opened().said('Hecho.').sent_back().said('Vigilante armado otra vez.')
        self.assertEqual(self.count(session='other')['breaches'], breaches(closing=1))

    def test_texts_after_he_writes_are_not_counted(self):
        self.log.opened().between('Uno dos.').queued('human', 'hola').between('Tres.').said('Cuatro cinco.')
        got = self.count()
        self.assertEqual((got['visible'], got['breaches']['total'], got['his_between']), (1, 1, 1))

    def test_progress_after_his_answer_is_a_breach_and_the_answer_and_the_closing_are_not(self):
        self.log.his().between('Va bien.').between('Miro el registro.').tool().between('Sigo.').said('Uno dos. Tres. Cuatro.')
        got = self.count()
        self.assertEqual((got['breaches'], got['visible'], got['his_between']), (breaches(after_answer=2), 0, 3))
        for name, again in {'message': lambda log: log.queued('human', 'hola'),
                            'dialog': lambda log: log.tool('AskUserQuestion', 'q').result('q')}.items():
            log = self.new(name)
            log.his().between('Va bien.')
            again(log)
            log.between('Hago lo segundo.').compacted('human').between('Sigo.').said('Queda hecho.')
            self.assertEqual(self.count(session=name)['breaches'], breaches(after_answer=1), name)

    def test_an_answer_of_two_blocks_is_one_answer(self):
        self.log.his().between('Va bien.', message='a').between('Queda una parte.', message='a').between('Sigo.', message='b')
        self.assertEqual(self.count()['breaches'], breaches(after_answer=1))

    def test_bad_news_after_the_answer_is_an_exception(self):
        self.log.his().between('Va bien.').between('Fallo: el pago no entra.').between('Fallo: uno. Dos. Tres.')
        got = self.count()
        self.assertEqual((got['breaches'], got['declared']['failure']), (breaches(long=1), 2))

    def test_a_turn_whose_beginning_is_not_known_blames_nothing(self):
        self.log.between('Uno dos.').between('Tres cuatro.')
        self.assertEqual(self.count()['breaches'], breaches())

    def test_a_turn_without_any_text_is_not_a_breach(self):
        self.log.opened().tool().result().silent_end()
        got = self.count()
        self.assertEqual((got['automatic_turns'], got['visible'], got['breaches']), (1, 0, breaches()))

    def test_what_the_app_insists_on_is_counted_apart(self):
        for n, (text, insisted, kinds) in enumerate((
                ('Visto', 1, {}), ('Nada nuevo por ahora, sigo.', 1, {}), ('Nada nuevo por ahora y sigo mirando.', 0, {'closing': 1}),
                ('Todo hecho por ahora.', 0, {'closing': 1}), ('Fallo: el pago no entra.', 0, {}))):
            log = self.new(f'i{n}')
            log.opened().silent_end().insisted().said(text)
            log.opened().said('Uno dos.')                       # the permission was for that text only
            got = self.count(session=f'i{n}')
            kinds = dict(kinds, closing=kinds.get('closing', 0) + 1)
            self.assertEqual((got['insisted'], got['breaches']), (insisted, breaches(**kinds)), text)

    def test_one_word_that_claims_an_end_is_not_proven(self):
        for n, (word, unproven) in enumerate((('Hecho.', 1), ('Terminado', 1), ('Listo.', 1), ('**Solucionado**', 1), ('Visto.', 0),
                                              ('Nada.', 0))):
            for opened in ('opened', 'his'):
                log = self.new(f'w{n}{opened}')
                getattr(log, opened)().said(word)
                got = self.count(session=f'w{n}{opened}')
                self.assertEqual((got['unproven'], got['breaches']['total']), (unproven, 0), (word, opened))

    def test_the_same_exception_twice_is_repeated(self):
        first = 'Fallo: el pago no entra desde las 10:30, con 3 errores.'
        cases = {first: 1, first.replace('10:30', '12:45'): 1, 'fallo: El pago no entra desde las 10:30 con 3 errores': 1,
                 first.replace('3', '4'): 0, first.replace('Fallo', 'Decisión'): 0}
        for n, (second, repeated) in enumerate(cases.items()):
            log = self.new(f'r{n}')
            log.cwd = f'/tmp/none/r{n}'
            log.opened().said(first)
            log.opened().said(second)
            got = self.count(session=f'r{n}')
            self.assertEqual((got['breaches'], got['declared']['total']), (breaches(repeated=repeated), 2), second)
        log = self.new('later', time.time() - 90000)
        log.opened().said(first)
        log.opened(at=log.now + 86401).said(first)
        self.assertEqual(self.count('--since', '2d', session='later')['breaches'], breaches())

    def test_the_answer_to_him_may_repeat(self):
        self.log.opened().said('Fallo: el pago no entra.')
        self.log.his().between('Fallo: el pago no entra.').said('Fallo: el pago no entra.')
        self.assertEqual(self.count()['breaches'], breaches())

    def test_how_often_he_asks_for_the_state(self):
        for text in ('¿Cómo va?', 'como va eso', '¿Has terminado ya?', '¿sigues ahí?', 'Spoken on a voice call: qué tal vamos'):
            self.log.his(text).said('Bien.')
        for text in ('Cambia el color.', 'explícame cómo se instala'):
            self.log.his(text).said('Bien.')
        self.assertEqual(self.count()['asks_state'], 5)

    def test_turns_of_unknown_origin_are_counted_apart(self):
        self.log.said('Uno dos.').opened('sdk', 'haz esto', origin=None).said('Uno dos.')
        got = self.count()
        self.assertEqual((got['visible'], got['unknown'], got['breaches']['total']), (0, 2, 0))

    def test_records_without_a_turn_origin_are_read_by_their_text(self):
        self.log.put({'type': 'user', 'message': {'role': 'user', 'content': NOTICE}}).said('Uno dos.')
        self.log.put({'type': 'user', 'message': {'role': 'user', 'content': 'hola'}}).said('Uno dos.')
        self.log.put({'type': 'user', 'isMeta': True, 'message': {'role': 'user', 'content': 'nota'}}).said('Uno dos.')
        got = self.count()
        self.assertEqual((got['visible'], got['automatic_turns']), (1, 1))

    def test_what_is_not_the_session_speaking_is_not_counted(self):
        self.log.opened().said('Uno dos.', isSidechain=True).said('  ').tool()
        self.log.said('API Error: x y', isApiErrorMessage=True)
        self.log.put({'type': 'assistant', 'message': {'model': '<synthetic>', 'stop_reason': 'end_turn',
                                                       'content': [{'type': 'text', 'text': 'No response requested.'}]}})
        self.assertEqual(self.count()['visible'], 0)

    def test_the_period(self):
        now = time.time()
        self.log.opened(at=now - 7200).said('Uno dos.', at=now - 7100).between('Tres cuatro.', at=now - 600)
        self.assertEqual(self.count()['visible'], 2)
        self.assertEqual(self.count('--since', '30m')['visible'], 1)
        self.assertEqual(self.count('--since', iso(now - 7150), '--until', iso(now - 700))['visible'], 1)
        self.assertEqual(self.count('--until', '1h')['visible'], 1)
        self.assertIsNone(self.count('--since', '5m'))

    def test_one_session_or_all(self):
        self.log.opened().said('Uno dos.')
        self.new('s2').opened().said('Uno dos.')
        self.assertIsNone(self.count('--session', 's2'))
        self.assertIsNotNone(self.count('--session', 's2', session='s2'))
        self.assertIsNotNone(self.count('--session', self.log.path))
        text = self.run_raw('', (COMMAND, 'count', '--since', '24h'))
        for part in ('s1', 's2', 'TOTAL'):
            self.assertIn(part, text)

    def test_a_bad_period_is_a_usage_error(self):
        done = subprocess.run([sys.executable, COMMAND, 'count', '--since', 'ayer'], capture_output=True, text=True,
                              env=self.env)
        self.assertEqual(done.returncode, 2)

    def test_a_damaged_line_is_skipped(self):
        self.log.opened()
        with open(self.log.path, 'a') as fh:
            fh.write('{"type": "assistant", broken\n[]\n{"type":"assistant","message":null}\n{"type":"attachment"}\n')
        self.log.said('Uno dos.')
        self.assertEqual(self.count()['visible'], 1)

    def test_automatic_turns_without_the_order_are_shown(self):
        order = self.prompt(NOTICE)
        self.log.opened().order(order).said('Hecho.')          # the app writes the order before or after the opener
        self.log.order(order).opened().said('Hecho.')
        self.log.opened().order('[otra cosa]').said('Hecho.')
        self.log.his().said('Bien.')
        got = self.count()
        self.assertEqual((got['automatic_turns'], got['without_order']), (3, 1))

    def test_a_failed_task_closed_in_silence_is_shown(self):
        self.log.opened(text=FAILED).said('Hecho.')
        self.log.opened(text=FAILED).said('Fallo: el pago no entra.')
        self.log.opened(text=FAILED).between('Terminado: la pieza.').said('Hecho.')
        self.log.opened().said('Hecho.')
        self.assertEqual(self.count()['failed_silent'], 2)

    def test_the_command_writes_nothing(self):
        self.prompt(NOTICE)
        self.log.opened().said('Uno dos.')

        def picture():
            return {p: (os.stat(p).st_mtime_ns, open(p, 'rb').read()) for p in glob.glob(self.home + '/**', recursive=True)
                    + glob.glob(self.home + '/.*/**', recursive=True) if os.path.isfile(p)}
        before = picture()
        self.count()
        self.assertEqual(picture(), before)


class TwoNights(Base):
    """The two sessions that were rejected: what each wrote, and what the hook would have told it."""

    def replay(self, name, quiet=False, on_open=lambda text, log: None):
        with open(NIGHTS) as fh:
            events = json.load(fh)[name]
        start = time.time() - 6 * 3600
        log, asked = self.new(name), False
        # the shape starts inside an automatic turn
        on_open(NOTICE, log)
        log.opened(at=start - 1)
        for at, kind, *rest in events:
            at += start
            if kind == 'open':
                text = AUTOMATIC['peer'] if rest[0] == 'peer' else NOTICE
                on_open(text, log)
                log.opened(rest[0], text, at)
            elif kind == 'queued':
                log.queued(rest[0].replace('_', '-'), at=at)
            elif kind == 'tool':
                log.tool(at=at)
            elif kind == 'compact':
                log.compacted('task_notification', at=at)
            elif kind == 'sent-back':
                asked = rest[0] == 'report'
                log.sent_back('Stop hook feedback:\n' + ('toca parte de estado' if asked else 'otra cosa'), at=at)
            else:
                words, sentences = rest
                body = ['pal'] * words
                for n in range(1, sentences):
                    body[n * words // sentences - 1] += '.'
                text = ' '.join(body) + '.'
                if quiet and not (kind == 'close' and asked):
                    if kind == 'between':
                        continue
                    text = 'Visto.'
                log.between(text, at) if kind == 'between' else log.said(text, at=at)
                asked = asked and kind == 'between'
        return self.count(session=name)

    def test_the_nights_as_they_were(self):
        for name, visible, asked in (('worker', 62, 0), ('supervisor', 27, 2)):
            got = self.replay(name)
            self.assertEqual((got['visible'], got['declared']['total'], got['asked']), (visible, 0, asked), name)
            self.assertEqual(got['breaches']['total'], visible - got['one_word'] - asked, name)
            self.assertGreater(got['breaches']['total'], visible * 0.8, name)

    def test_the_same_nights_without_noise(self):
        for name, asked in (('worker', 0), ('supervisor', 2)):
            got = self.replay(name, quiet=True)
            self.assertEqual((got['breaches']['total'], got['asked']), (0, asked), name)
            self.assertEqual(got['visible'], got['one_word'] + asked)

    def test_the_hook_answers_every_opening_of_both_nights_and_charges_each_text_once(self):
        for name in ('worker', 'supervisor'):
            told = []

            def on_open(text, log):
                got = self.prompt(text, log)
                self.assertSilent(got)
                told.append(charged(got))
            got = self.replay(name, on_open=on_open)
            last = charged(self.prompt(NOTICE, self.new(name)))
            self.assertEqual(sum(told) + last, got['breaches']['total'], name)
            self.assertEqual(self.errors(), '')


def charged(order):
    """How many texts the order holds against the session."""
    import re
    found = re.search(r'has escrito (\d+) texto', order)
    return int(found.group(1)) if found else 0


class Consequences(Base):
    def breach(self, log=None):
        (log or self.log).opened().between('Uno dos.').said('Tres cuatro.')

    def test_told_once_with_the_count_and_the_duty(self):
        self.assertEqual(charged(self.prompt(NOTICE)), 0)
        self.breach()
        got = self.prompt(NOTICE)
        self.assertEqual(charged(got), 2)
        self.assertSilent(got)
        self.assertIn('1 entre herramientas', got)
        self.assertIn('1 al cerrar', got)
        self.log.opened().said('Hecho.')
        self.assertEqual(charged(self.prompt(NOTICE)), 0)

    def test_a_long_exception_is_told_apart(self):
        self.prompt(NOTICE)
        self.log.opened().said('Fallo: uno. Dos. Tres.')
        got = self.prompt(NOTICE)
        self.assertEqual(charged(got), 1)
        self.assertIn('contarlo estaba bien', got)
        self.log.opened().said('Fallo: uno.')
        self.assertNotIn('contarlo estaba bien', self.prompt(NOTICE))

    def test_his_turn_does_not_carry_the_count_and_does_not_lose_it(self):
        self.prompt(NOTICE)
        self.breach()
        self.assertEqual(charged(self.prompt('hola')), 0)
        self.log.now = time.time() + 1
        self.log.his().said('Bien.')
        self.assertEqual(charged(self.prompt(NOTICE)), 2)

    def test_each_kind_is_named_with_what_was_right(self):
        self.prompt(NOTICE)
        for text, parts in {'Fallo: el pago no entra.': (), 'Fallo: el pago no entra. ': ('ya se lo habías dicho',),
                            'El pago no entra desde ayer.': ('si contaba un fallo', 'solo le faltaba su palabra')}.items():
            self.log.opened().said(text)
            got = self.prompt(NOTICE)
            self.assertEqual(charged(got), 1 if parts else 0, text)
            for part in parts:
                self.assertIn(part, got)
        self.log.his().between('Va bien.').between('Sigo mirando.').said('Queda hecho.')
        got = self.prompt(NOTICE)
        self.assertEqual(charged(got), 1)
        self.assertIn('después de contestarle', got)

    def test_what_another_session_of_the_project_told_is_repeated_too(self):
        text = 'Fallo: el pago no entra.'
        logs = {name: self.new(name, time.time() - 3000 + n * 100)
                for n, name in enumerate(('worker', 'copy', 'supervisor', 'other'))}
        for name, log in logs.items():
            log.cwd = self.mkdir('other' if name == 'other' else 'demo')
        git = os.path.join(logs['worker'].cwd, '.git/worktrees/w')          # `copy` is a worktree of the same project
        os.makedirs(git)
        logs['copy'].cwd = self.mkdir('copy')
        with open(git + '/commondir', 'w') as fh:
            fh.write('../..')
        with open(logs['copy'].cwd + '/.git', 'w') as fh:
            fh.write('gitdir: ' + git)
        for name, log in logs.items():
            self.prompt(NOTICE, log)
            log.opened().said(text)
            self.stop(text, log)
        got = {name: self.count(session=name)['breaches']['repeated'] for name in logs}
        self.assertEqual(got, {'worker': 0, 'copy': 1, 'supervisor': 1, 'other': 0})
        self.assertEqual(charged(self.prompt(NOTICE, logs['copy'])), 1)
        self.assertEqual(self.errors(), '')
        for row in self.rows('told.jsonl'):
            self.assertNotIn('pago', json.dumps(row))                       # digests, never the words

    def test_what_came_before_the_first_run_is_not_charged(self):
        self.breach()
        self.assertEqual(charged(self.prompt(NOTICE)), 0)
        self.breach()
        self.assertEqual(charged(self.prompt(NOTICE)), 2)

    def test_a_silent_failure_is_asked_about_once(self):
        self.prompt(NOTICE)
        self.log.opened(text=FAILED).said('Hecho.')
        got = self.prompt(NOTICE)
        self.assertIn('se abrió por una tarea fallida', got)
        self.assertIn('Fallo:', got)
        self.log.opened().said('Hecho.')
        self.assertNotIn('tarea fallida', self.prompt(NOTICE))
        self.log.opened(text=FAILED).said('Fallo: no entra.')
        self.assertNotIn('tarea fallida', self.prompt(NOTICE))

    def test_the_count_shows_the_notices_of_the_day(self):
        self.prompt(NOTICE)
        for _ in range(2):
            self.breach()
            self.prompt(NOTICE)
        self.assertEqual(self.count()['notices_24h'], 2)
        path, = glob.glob(self.state + '/sessions/s1.json')
        with open(path) as fh:
            state = json.load(fh)
        state['notices'][0] -= 25 * 3600
        with open(path, 'w') as fh:
            json.dump(state, fh)
        self.assertEqual(self.count()['notices_24h'], 1)

    def test_a_transcript_replaced_by_a_shorter_one_starts_again(self):
        self.prompt(NOTICE)
        for _ in range(20):
            self.log.opened().said('Hecho.')
        self.prompt(NOTICE)
        os.truncate(self.log.path, 0)
        self.breach()
        self.assertEqual(charged(self.prompt(NOTICE)), 0)
        self.breach()
        self.assertEqual(charged(self.prompt(NOTICE)), 2)
        self.assertEqual(self.errors(), '')

    def test_a_half_written_line_is_read_when_it_ends(self):
        self.prompt(NOTICE)
        self.log.opened()
        with open(self.log.path, 'rb') as fh:
            size = len(fh.read())
        self.log.said('Uno dos.')
        with open(self.log.path, 'rb') as fh:
            whole = fh.read()
        with open(self.log.path, 'wb') as fh:
            fh.write(whole[:size + 40])
        self.prompt(NOTICE)
        with open(self.log.path, 'wb') as fh:
            fh.write(whole)
        self.assertEqual(charged(self.prompt(NOTICE)), 1)


class Record(Base):
    """Every breach is written down when its turn ends, whoever made it and whether another turn comes or not."""

    def test_a_breach_is_recorded_by_the_stop_and_only_once(self):
        self.prompt(NOTICE)
        self.log.opened().between('Uno dos.').said('Tres cuatro.')
        self.stop('Tres cuatro.')
        row, = self.rows()
        self.assertEqual({k: row[k] for k in ('session', 'cwd', 'role', 'notices_24h') + BREACHES},
                         dict({k: 0 for k in BREACHES}, session='s1', cwd=self.tmp, role='free', notices_24h=0, between=1, closing=1))
        self.assertLess(abs(time.time() - row['at']), 60)
        self.stop('Tres cuatro.')
        self.assertEqual(charged(self.prompt(NOTICE)), 2)               # told as well, and not written again
        self.assertEqual(len(self.rows()), 1)

    def test_a_breach_that_no_stop_saw_is_recorded_at_the_next_turn_of_any_kind(self):
        for n, text in enumerate((NOTICE, 'hola')):
            log = self.new(f'n{n}')
            self.prompt(NOTICE, log)
            log.opened().said('Tres cuatro.')
            self.prompt(text, log)
            self.assertEqual([r['session'] for r in self.rows()][n:], [f'n{n}'])

    def test_a_closing_that_reaches_the_transcript_late_is_waited_for(self):
        self.prompt(NOTICE)
        self.log.opened()
        writer = threading.Timer(0.3, lambda: self.log.said('Tres cuatro.'))
        writer.start()
        self.stop('Tres cuatro.')
        writer.join()
        self.assertEqual(len(self.rows()), 1)
        began = time.monotonic()                                          # one that never comes does not hold the turn
        self.stop('Otra cosa.')
        self.assertLess(time.monotonic() - began, 2)

    def test_each_kind_has_its_field(self):
        self.prompt(NOTICE)
        self.log.opened().said('Fallo: uno. Dos. Tres.')
        self.log.opened().said('Fallo: el pago no entra.')
        self.log.opened().said('Fallo: el pago no entra.')
        self.log.his().between('Va bien.').between('Sigo.').said('Queda hecho.')
        self.stop('Queda hecho.')
        row, = self.rows()
        self.assertEqual({k: row[k] for k in BREACHES},
                         dict({k: 0 for k in BREACHES}, long=1, repeated=1, after_answer=1))

    def test_a_clean_turn_leaves_nothing_and_a_subagent_neither(self):
        self.prompt(NOTICE)
        self.log.opened().said('Visto.')
        self.stop('Visto.')
        self.log.opened().said('Uno dos.')
        self.stop('Uno dos.', agent_id='a1')
        self.assertEqual(self.rows(), [])

    def test_a_silent_failure_is_not_taken_from_a_turn_still_being_written(self):
        self.prompt(NOTICE)
        self.log.opened(text=FAILED)
        writer = threading.Timer(0.3, lambda: self.log.said('Fallo: el pago no entra.'))
        writer.start()
        self.stop('Fallo: el pago no entra.')
        writer.join()
        self.assertNotIn('tarea fallida', self.prompt(NOTICE))


class WhereItActs(Base):
    """The hook ships still: it acts in the projects the configuration names. The count works everywhere."""

    def try_in(self, cwd):
        self.log.cwd = cwd
        self.log.his().said('Bien.').opened().said('Uno dos.')
        got = [self.prompt(NOTICE), self.prompt('hola')]
        self.log.opened().said('Uno dos.')
        self.stop('Uno dos.')
        self.log.opened().tool()
        return got + [self.compact(cwd=cwd)]

    def test_only_in_the_projects_that_are_named(self):
        demo, other = self.mkdir('demo'), self.mkdir('other')
        os.makedirs(demo + '/.git')
        os.makedirs(demo + '/src')
        for projects, cwd, acts in (((), demo, False), ((other,), demo, False), ((demo,), demo, True),
                                    ((demo,), demo + '/src', True), ((demo + '/',), demo, True), (('*',), other, True)):
            shutil.rmtree(self.state, True)
            self.settings(projects)
            self.log = self.new('s1')
            os.truncate(self.log.path, 0)
            got = self.try_in(cwd)
            self.assertEqual([bool(text) for text in got], [acts] * 3, (projects, cwd))
            self.assertEqual(len(self.rows()), int(acts), (projects, cwd))
            self.assertEqual(self.count()['breaches']['closing'], 2)
            self.assertEqual(self.errors(), '')

    def test_as_it_ships_it_is_still(self):
        shipped = json.loads((REPO_ROOT / 'global/config/quiet-turns.json').read_text())
        self.assertEqual((shipped['projects'], shipped['notices']), ([], False))
        os.remove(os.path.join(self.config, 'quiet-turns.json'))
        self.assertEqual(self.try_in(self.tmp), ['', '', ''])
        self.assertEqual(self.errors(), '')

    def test_a_list_that_cannot_be_read_names_no_project_and_is_an_error(self):
        for bad in ('{broken', '[]', '{"projects": "*"}', '{"projects": [3]}'):
            shutil.rmtree(self.state, True)
            self.configure('quiet-turns', bad)
            self.assertEqual(self.try_in(self.tmp), ['', '', ''], bad)
            self.assertEqual(len(self.errors().splitlines()), 1, bad)       # once, not at every turn
            self.assertIn('quiet-turns', self.errors())


class Failures(Base):
    """An error of the hook never becomes silence, and never stays unseen."""

    def assertRecorded(self):
        self.assertNotEqual(self.errors(), '')
        self.count()
        self.assertGreaterEqual(self.whole['errors']['count'], 1)
        self.assertTrue(self.whole['errors']['last'])
        self.assertIn('ERRORES', self.run_raw('', (COMMAND, 'count')))

    def test_a_payload_that_is_not_json(self):
        for raw in ('{not json', '[]', '', 'null'):
            self.assertEqual(self.run_raw(raw), '')
        self.assertRecorded()

    def test_a_missing_library(self):
        alone = os.path.join(self.tmp, 'alone', 'hooks')
        os.makedirs(alone)
        shutil.copy(HOOK, alone)
        out = self.run_raw(json.dumps({'hook_event_name': 'UserPromptSubmit', 'prompt': NOTICE}),
                           (os.path.join(alone, 'quiet-turns'),))
        self.assertEqual(out, '')
        self.assertRecorded()

    def test_a_corrupt_state(self):
        self.prompt(NOTICE)
        path, = glob.glob(self.state + '/sessions/s1.json')
        for bad in ('{broken', '[]', '{"pos": "x"}', '{"pos": 0, "walk": 3, "notices": 4}', '{"notices": ["x"]}'):
            with open(path, 'w') as fh:
                fh.write(bad)
            self.assertSilent(self.prompt(NOTICE), bad)
        self.assertRecorded()

    def test_a_transcript_that_cannot_be_read_does_not_silence(self):
        bad = os.path.join(self.tmp, 'folder.jsonl')
        os.makedirs(bad)
        got = self.prompt(NOTICE, transcript_path=bad)
        self.assertFalse(got.startswith(SILENT), got)
        self.assertRecorded()

    def test_a_state_that_cannot_be_written_keeps_the_order(self):
        os.makedirs(os.path.dirname(self.state))
        with open(self.state, 'w') as fh:
            fh.write('a file where the folder goes')
        self.assertSilent(self.prompt(NOTICE))
        self.assertHis(self.prompt('hola'))

    def test_another_run_holding_the_state_does_not_stop_this_one(self):
        import fcntl
        self.prompt(NOTICE)
        self.log.opened().said('Uno dos.')
        with open(self.state + '/sessions/s1.lock', 'w') as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            began = time.monotonic()
            got = self.prompt(NOTICE)
            self.assertLess(time.monotonic() - began, 2)
        self.assertSilent(got)
        self.assertEqual(charged(got), 0)                       # told later, by the run that can write it down
        self.assertEqual(charged(self.prompt(NOTICE)), 1)

    def test_an_unsafe_session_id_leaves_the_folder_alone(self):
        self.assertSilent(self.prompt(NOTICE, session_id='../../x'))
        self.assertSilent(self.prompt(NOTICE, session_id=None))
        self.assertEqual(glob.glob(self.home + '/.claude/**/x*', recursive=True), [])


class Fast(Base):
    def test_a_60_mb_transcript(self):
        self.log.his().said('Bien.')
        filler = json.dumps({'type': 'user', 'timestamp': iso(time.time()), 'message': {'role': 'user', 'content': [
            {'type': 'tool_result', 'tool_use_id': 'z', 'content': 'x' * 100000}]}}) + '\n'
        with open(self.log.path, 'a') as fh:
            for _ in range(600):
                fh.write(filler)
        self.log.opened().between('Uno dos.').said('Hecho.')
        self.assertGreater(os.path.getsize(self.log.path), 60_000_000)
        for text in (NOTICE, NOTICE, 'hola'):
            began = time.monotonic()
            got = self.prompt(text)
            self.assertLess(time.monotonic() - began, 2)
            self.assertTrue(got)
        began = time.monotonic()
        self.stop('Hecho.')
        self.assertLess(time.monotonic() - began, 2)
        self.assertEqual(self.errors(), '')

    def test_the_opener_beyond_the_tail_is_unknown(self):
        self.log.his()
        with open(self.log.path, 'a') as fh:
            for _ in range(100):
                fh.write(json.dumps({'type': 'progress', 'x': 'x' * 100000}) + '\n')
        self.log.tool()
        got = self.prompt(NOTICE)
        self.assertIn('Si en este turno el desarrollador te ha escrito', got)


class Supervision(SkillsBase):
    """The supervisor `cli-sup` hears about its session `cli-a`; the session, never about itself being reported."""

    def setUp(self):
        super().setUp()
        self.write(os.path.join(self.config, 'quiet-turns.json'), {'projects': ['*']})
        folder = os.path.join(self.home, '.claude/projects/-demo')
        self.logs = {name: Transcript(os.path.join(folder, name + '.jsonl')) for name in ('cli-a', 'cli-sup', 'cli-f')}
        self.session('cli-f', 'local_f', self.elsewhere)

    def ask(self, session, text=NOTICE):
        cwd = self.elsewhere if session == 'cli-f' else self.repo
        out = self.run_hook([HOOK], {'hook_event_name': 'UserPromptSubmit', 'session_id': session, 'cwd': cwd,
                                     'prompt': text, 'transcript_path': self.logs[session].path})
        return out['hookSpecificOutput']['additionalContext'] if out else ''

    def breach(self, session, times=1):
        for _ in range(times):
            self.logs[session].opened().said('Uno dos.')
            self.ask(session)

    def test_the_second_notice_reaches_the_supervisor_once(self):
        self.ask('cli-a')
        self.breach('cli-a')
        self.assertNotIn('local_a', self.ask('cli-sup'))
        self.breach('cli-a')
        self.assertNotIn('local_a', self.ask('cli-sup', 'hola'))       # not while he is talking to it
        self.logs['cli-sup'].now = time.time() + 1
        self.logs['cli-sup'].his().said('Bien.')
        got = self.ask('cli-sup')
        self.assertTrue(got.startswith(SILENT))
        self.assertIn('local_a', got)
        self.assertIn('2 avisos', got)
        self.assertNotIn('local_a', self.ask('cli-sup'))
        self.breach('cli-a')
        self.assertIn('3 avisos', self.ask('cli-sup'))

    def test_every_role_gets_the_order_of_its_opener(self):
        for session in ('cli-a', 'cli-sup', 'cli-f'):
            self.assertTrue(self.ask(session).startswith(SILENT), session)
            self.assertTrue(self.ask(session, 'hola').startswith(HIS), session)

    def test_a_supervisor_and_a_session_on_its_own_are_told_and_reported_to_nobody(self):
        for session in ('cli-sup', 'cli-f'):
            self.ask(session)
            self.breach(session, 3)
        self.assertEqual(glob.glob(self.home + '/.claude/state/quiet-turns/told/*'), [])
        out = subprocess.run([sys.executable, COMMAND, 'count', '--json', '--since', '24h'], capture_output=True, text=True,
                             env=self.env, check=True).stdout
        self.assertEqual({s['session']: s['notices_24h'] for s in json.loads(out)['sessions']}, {'cli-sup': 3, 'cli-f': 3})

    def test_every_breach_leaves_a_record_that_others_can_read(self):
        for session in ('cli-a', 'cli-sup', 'cli-f'):
            self.ask(session)
            self.breach(session)
        path = self.home + '/.claude/state/quiet-turns/breaches.jsonl'
        with open(path) as fh:
            rows = [json.loads(line) for line in fh]
        self.assertEqual([(r['session'], r['role'], r['notices_24h']) for r in rows],
                         [('cli-a', 'supervised', 0), ('cli-sup', 'owner', 0), ('cli-f', 'free', 0)])
        self.assertEqual({k: rows[1][k] for k in ('between', 'closing', 'long', 'cwd')},
                         {'between': 0, 'closing': 1, 'long': 0, 'cwd': self.repo})
        self.assertLess(abs(time.time() - rows[1]['at']), 60)
        argv = [sys.executable, COMMAND, 'count', '--since', '24h']
        got = json.loads(subprocess.run(argv + ['--json'], capture_output=True, text=True, env=self.env, check=True).stdout)
        self.assertEqual(sorted((r['session'], r['role']) for r in got['nobody_above']), [('cli-f', 'free'), ('cli-sup', 'owner')])
        self.assertIn('SIN NADIE POR ENCIMA', subprocess.run(argv, capture_output=True, text=True, env=self.env).stdout)
        with open(path, 'a') as fh:
            fh.write('broken\n' + (json.dumps(dict(rows[0], at=1)) + '\n') * 1500)
        self.breach('cli-sup')
        with open(path) as fh:
            lines = fh.read().splitlines()
        self.assertEqual(len(lines), 1000)
        self.assertEqual(json.loads(lines[-1])['notices_24h'], 1)

    def test_the_supervisor_hears_of_the_errors_once(self):
        self.ask('cli-sup')
        subprocess.run([sys.executable, HOOK], input='{broken', text=True, env=self.env, check=True)
        self.assertNotIn('errors.log', self.ask('cli-a'))
        got = self.ask('cli-sup')
        self.assertIn('1 error', got)
        self.assertIn('errors.log', got)
        self.assertNotIn('errors.log', self.ask('cli-sup'))

    def test_without_the_supervision_module_the_session_is_still_told(self):
        import shutil as sh
        lone = os.path.join(self.tmp, 'lone')
        os.makedirs(lone + '/hooks')
        os.makedirs(lone + '/scripts/lib')
        sh.copy(HOOK, lone + '/hooks')
        for name in ('quiet_turns.py', 'toolkit_config.py', 'claims.py', 'project_override.py'):
            sh.copy(str(REPO_ROOT / 'global/scripts/lib' / name), lone + '/scripts/lib')
        payload = {'hook_event_name': 'UserPromptSubmit', 'session_id': 'cli-a', 'cwd': self.repo, 'prompt': NOTICE,
                   'transcript_path': self.logs['cli-a'].path}
        for _ in range(3):
            got = self.run_hook([lone + '/hooks/quiet-turns'], payload)['hookSpecificOutput']['additionalContext']
            self.logs['cli-a'].opened().said('Uno dos.')
        self.assertEqual(charged(got), 1)
        self.assertFalse(os.path.exists(self.home + '/.claude/state/quiet-turns/errors.log'))


class Installed(unittest.TestCase):
    def test_the_events_are_registered(self):
        with open(REPO_ROOT / 'global/settings/hooks.core.json') as fh:
            hooks = json.load(fh)
        ours = {event: [e.get('matcher') for e in entries for h in e['hooks'] if 'hooks/quiet-turns' in h['command']]
                for event, entries in hooks.items()}
        self.assertEqual({k: v for k, v in ours.items() if v}, {'UserPromptSubmit': [None], 'SessionStart': ['compact'], 'Stop': [None]})

    def test_it_knows_every_opener_the_supervision_knows(self):
        code = ('import json, quiet_turns as q; from supervisor import human_turns as h; '
                'print(json.dumps([p for p in h.NOT_HUMAN_PREFIXES if q.opener_of(p + " x") == "his"]))')
        env = dict(os.environ, PYTHONPATH=str(REPO_ROOT / 'global/scripts/lib'))
        out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, env=env, check=True).stdout
        self.assertEqual(json.loads(out), [])


if __name__ == '__main__':
    unittest.main()
