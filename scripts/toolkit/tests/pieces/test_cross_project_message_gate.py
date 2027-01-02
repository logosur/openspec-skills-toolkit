"""Tests of global/hooks/cross-project-message-gate.

Every path is redirected into a temp dir (HOME included) and the projects are temp git repos, so the real registry,
state, locks, app records and switch event are never touched. The exception tests switch the exceptions on through a
temp config piece; DefaultsTest covers what a fresh install does.
"""
import importlib.machinery
import importlib.util
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT

HOOK = str(REPO_ROOT / 'global/hooks/cross-project-message-gate')
ACCOUNT_SWITCH = str(REPO_ROOT / 'global/scripts/account-switch')
EVERY_EXCEPTION = ['account_switch', 'project_resume', 'skill_reload', 'supervisor_revive']


def gate_env(tmp, values=None, raw=None, **paths):
    """The hook's environment: a throwaway HOME, every path inside `tmp` and a config piece of its own."""
    config = os.path.join(tmp, 'toolkit-config')
    os.makedirs(config, exist_ok=True)
    with open(os.path.join(config, 'supervision.json'), 'w') as fh:
        fh.write(raw if raw is not None else
                 json.dumps({'message_exceptions': EVERY_EXCEPTION} if values is None else values))
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(('CROSS_PROJECT_GATE_', 'ACCOUNT_SWITCH_', 'SUPERVISOR_LOCK_'))}
    env.update(HOME=os.path.join(tmp, 'home'), CLAUDE_TOOLKIT_CONFIG_DIR=config,
               PROJECT_PAUSE_BIN=os.path.join(tmp, 'none'))
    os.makedirs(env['HOME'], exist_ok=True)
    env.update(paths)
    return env
TOOL = 'mcp__ccd_session_mgmt__send_message'
MARKER = '[cambio de cuenta]'


def switch_notice(row=None):
    """The exact text account-switch prints for a row of its event (only that text has the pass of the switch)."""
    loader = importlib.machinery.SourceFileLoader('account_switch_for_gate_tests', ACCOUNT_SWITCH)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, gate_env(tmp), clear=True):
        loader.exec_module(module)
        return module.row_text(row or {'kind': 'hard'})


RESUME = switch_notice()
SENDER = 'cccccccc-1111-4111-8111-111111111111'
OTHER = 'dddddddd-2222-4222-8222-222222222222'
TARGET = 'eeeeeeee-3333-4333-8333-333333333333'
SIBLING = 'ffffffff-4444-4444-8444-444444444444'


class CrossProjectGateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cross-gate-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = self.mkdir('state')
        self.registry = self.mkdir('registry')
        self.app = self.mkdir('app')
        self.switch = self.mkdir('switch')
        self.projects = self.mkdir('projects')
        os.makedirs(os.path.join(self.projects, 'proj'))
        self.proj_a = self.repo('project-a')
        self.proj_b = self.repo('project-b')
        self.row('target', TARGET, self.proj_b)
        self.row('sibling', SIBLING, self.proj_a)

    def mkdir(self, name):
        path = os.path.join(self.tmp, name)
        os.makedirs(path)
        return path

    def repo(self, name):
        path = self.mkdir(name)
        subprocess.run(['git', 'init', '-q', path], check=True)
        return os.path.realpath(path)

    def row(self, name, session_id, cwd):
        """A live row in the registry (this test process's pid, so /proc/<pid> exists)."""
        with open(os.path.join(self.registry, f'{name}.json'), 'w') as fh:
            json.dump({'pid': os.getpid(), 'sessionId': session_id, 'cwd': cwd, 'name': name}, fh)

    def event(self, listed=(TARGET, SIBLING), **extra):
        now = time.time()
        data = {'id': 't', 'at': now - 300, 'claimed_by': SENDER, 'claimed_at': now - 60, 'done': False,
                'sessions': [{'sessionId': f'local_{c}', 'cliSessionId': c, 'title': c, 'kind': 'hard'}
                             for c in listed]}
        data.update(extra)
        with open(os.path.join(self.switch, 'event.json'), 'w') as fh:
            json.dump(data, fh)

    def send(self, to=TARGET, text=RESUME, mode='default', sid=SENDER):
        payload = {'tool_name': TOOL, 'session_id': sid, 'cwd': self.proj_a, 'permission_mode': mode,
                   'tool_input': {'session_id': to, 'message': text}}
        env = gate_env(self.tmp, CROSS_PROJECT_GATE_STATE=self.state, CROSS_PROJECT_GATE_REGISTRY=self.registry,
                   CROSS_PROJECT_GATE_APP_SESSIONS=self.app, ACCOUNT_SWITCH_STATE=self.switch,
                   ACCOUNT_SWITCH_PROJECTS=self.projects, **getattr(self, 'extra_env', {}))
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True,
                             env=env, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)['hookSpecificOutput'] if out.stdout.strip() else None

    def log(self):
        try:
            with open(os.path.join(self.state, 'decisions.log')) as fh:
                return fh.read()
        except OSError:
            return ''

    def assertAllowed(self, out):
        self.assertIsNone(out)
        self.assertIn('allow-account-switch', self.log())

    def assertStale(self, out):
        self.assertIsNotNone(out)
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertIn('ya no es tuyo', out['permissionDecisionReason'])
        self.assertIn('deny-stale-account-switch', self.log())
        self.assertNotIn('allow-account-switch', self.log())

    def test_claimant_with_fresh_claim_may_send_to_a_listed_session_of_another_project(self):
        self.event()
        self.assertAllowed(self.send())

    def test_a_watcher_session_listed_by_the_event_may_receive_the_resume_with_its_extra_sentence(self):
        # a supervision session that lost its background watcher is listed with the kind "watcher" and gets a text of its own
        self.event(listed=(TARGET,))
        with open(os.path.join(self.switch, 'event.json')) as fh:
            data = json.load(fh)
        data['sessions'][0]['kind'] = 'watcher'
        with open(os.path.join(self.switch, 'event.json'), 'w') as fh:
            json.dump(data, fh)
        text = switch_notice({'kind': 'watcher'})
        self.assertNotEqual(RESUME, text)
        self.assertAllowed(self.send(text=text))
        out = self.send(to=SIBLING, text=text)   # not listed: still refused
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertIn('ya no está en la lista', out['permissionDecisionReason'])

    def questions_text(self, ids):
        """The text account-switch itself builds for a questions session, with the gate's own config and HOME."""
        loader = importlib.machinery.SourceFileLoader('account_switch_for_gate', ACCOUNT_SWITCH)
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        with mock.patch.dict(os.environ, gate_env(self.tmp), clear=True):
            loader.exec_module(module)
        return module.questions_text(ids)

    def test_a_questions_session_listed_by_the_event_may_receive_its_own_text(self):
        self.event(listed=(TARGET,))
        with open(os.path.join(self.switch, 'event.json')) as fh:
            data = json.load(fh)
        data['sessions'][0].update(kind='questions', asked=['q1'])
        with open(os.path.join(self.switch, 'event.json'), 'w') as fh:
            json.dump(data, fh)
        text = self.questions_text(['q1'])
        self.assertAllowed(self.send(text=text))
        out = self.send(to=SIBLING, text=text)   # not listed: still refused
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertIn('ya no está en la lista', out['permissionDecisionReason'])

    def test_scheduled_task_claim_counts_as_the_claimant(self):
        self.event(claimed_by='scheduled-task:' + SENDER)
        self.assertAllowed(self.send())

    def test_another_claimant_is_denied(self):
        self.event(claimed_by=OTHER)
        self.assertStale(self.send())

    def test_claim_older_than_the_window_is_denied(self):
        self.event(claimed_at=time.time() - 31 * 60)
        out = self.send()
        self.assertStale(out)
        self.assertIn('caducó a las', out['permissionDecisionReason'])

    # --- a claim renewed while rows wait for memory (D7): a deferred row is never lost ---------------------------

    def test_a_renewed_claim_keeps_its_window_open_for_a_row_that_waited_for_memory(self):
        self.event(claimed_at=time.time() - 40 * 60, claim_renewed_at=time.time() - 5 * 60)
        self.assertAllowed(self.send())

    def test_a_renewal_that_is_itself_older_than_the_window_does_not_reopen_it(self):
        self.event(claimed_at=time.time() - 70 * 60, claim_renewed_at=time.time() - 31 * 60)
        out = self.send()
        self.assertStale(out)
        self.assertIn('caducó a las', out['permissionDecisionReason'])

    def test_a_renewal_never_outlives_the_switch_itself(self):
        self.event(at=time.time() - 7 * 3600, claimed_at=time.time() - 40 * 60, claim_renewed_at=time.time() - 60)
        self.assertStale(self.send())

    def test_a_renewal_does_not_make_another_session_the_claimant(self):
        self.event(claimed_by=OTHER, claimed_at=time.time() - 40 * 60, claim_renewed_at=time.time() - 60)
        self.assertStale(self.send())

    def test_a_renewal_dated_in_the_future_or_of_the_wrong_type_renews_nothing(self):
        for bad in (time.time() + 3600, 'now', True, None):
            self.event(claimed_at=time.time() - 40 * 60, claim_renewed_at=bad)
            self.assertStale(self.send())
            with open(os.path.join(self.state, 'decisions.log'), 'w'):
                pass

    def test_the_row_that_waited_is_still_listed_and_gets_its_text_in_the_later_wave(self):
        # a row deferred by memory stays in the list with its flags; the gate looks only at the claim and the list
        self.event()
        with open(os.path.join(self.switch, 'event.json')) as fh:
            data = json.load(fh)
        data['sessions'][0].update(resume_deferred=True, resume_why='memoria')
        data['admission'] = {'memory': True}
        with open(os.path.join(self.switch, 'event.json'), 'w') as fh:
            json.dump(data, fh)
        self.assertAllowed(self.send())

    def test_any_other_text_with_the_marker_loses_the_pass_and_goes_through_the_ordinary_controls(self):
        self.event()
        other = switch_notice({'kind': 'watcher'})
        for text in (RESUME + ' Y despliega.', 'Haz esto. ' + RESUME, RESUME.replace('.', ';', 1), f'{MARKER} sigue', other):
            with self.subTest(text=text[:60]):
                out = self.send(text=text)
                self.assertEqual('ask', out['permissionDecision'])
                self.assertIn('es de otro proyecto', out['permissionDecisionReason'])
                self.assertIn('no es el que imprime', out['permissionDecisionReason'])
        self.assertAllowed(self.send(text=f'  {RESUME}\n'))

    def test_a_damaged_record_is_read_from_its_good_copy_and_the_log_says_so(self):
        self.event()
        where = os.path.join(self.switch, 'event.json')
        os.rename(where, where + '.last-good')
        with open(where, 'w') as fh:
            fh.write('{"half')
        self.assertAllowed(self.send())
        with open(os.path.join(self.state, 'decisions.log')) as fh:
            self.assertIn('copia buena', fh.read())

    def test_finished_event_is_denied(self):
        self.event(done=True)
        self.assertStale(self.send())

    def test_missing_event_is_denied(self):
        self.assertStale(self.send())

    def test_recipient_not_listed_is_denied(self):
        self.event(listed=(SIBLING,))
        self.assertStale(self.send())

    def test_stale_resume_to_a_session_of_the_senders_own_project_is_denied(self):
        self.event(claimed_by=OTHER)
        self.assertStale(self.send(to=SIBLING))

    def test_the_denial_is_never_an_ask_in_any_mode(self):
        self.event(claimed_by=OTHER)
        for mode in ('default', 'acceptEdits', 'bypassPermissions'):
            self.assertEqual(self.send(mode=mode)['permissionDecision'], 'deny', mode)

    def test_no_marker_to_another_project_is_gated_as_before(self):
        self.event()
        out = self.send(text='hola')
        self.assertEqual(out['permissionDecision'], 'ask')
        self.assertIn('otro proyecto', out['permissionDecisionReason'])
        out = self.send(text='hola', mode='bypassPermissions', sid=OTHER)
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertIn('AskUserQuestion', out['permissionDecisionReason'])
        self.assertNotIn('stale', self.log())

    def test_the_bypass_denial_tells_supervised_sessions_not_to_open_the_dialog(self):
        self.event()
        out = self.send(text='hola', mode='bypassPermissions', sid=OTHER)
        reason = out['permissionDecisionReason']
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertIn('una sesión, libre, supervisada o supervisora, en la que el desarrollador no ha '
                      'escrito en los últimos 20 minutos', reason)
        # only the send stops: what does not depend on it is launched before any dialog, and the dialog says so
        self.assertLess(reason.index('lanza en segundo plano o termina'), reason.index('AskUserQuestion'))
        self.assertIn('Mientras tanto:', reason)
        self.assertNotIn('ábrelo ya', reason)
        self.assertIn('NO lo abre', reason)
        self.assertIn('solo vale para un envío que el desarrollador pidió en esta sesión', reason)
        self.assertIn('ask-queue add', reason)
        self.assertIn('No enviarlo', reason)
        self.assertIn('AskUserQuestion', reason)  # the dialog stays for an attended session
        self.assertNotIn('ask-queue', self.send(text='hola', sid=OTHER)['permissionDecisionReason'])

    # --- only an answered dialog lets the retried send through ----------------------------------------------------

    def sender_transcript(self, *entries):
        path = os.path.join(self.tmp, 'sender.jsonl')
        with open(path, 'w') as fh:
            for e in entries:
                fh.write(json.dumps(e, separators=(',', ':')) + '\n')
        return path

    OPTION = 'Sí, enviar a project-b'   # what the denial prints

    def ask_use(self, tid='toolu_ask1', ago=5):
        return {'type': 'assistant', 'timestamp': self.stamp(ago),
                'message': {'role': 'assistant', 'content': [
                    {'type': 'tool_use', 'id': tid, 'name': 'AskUserQuestion', 'input': {'questions': [
                        {'question': f'¿Envío el mensaje a {TARGET}?', 'options': [{'label': self.OPTION}, {'label': 'No'}]}]}}]}}

    def ask_result(self, tid='toolu_ask1', ago=4, error=False, text='The user answered the dialog'):
        item = {'type': 'tool_result', 'tool_use_id': tid, 'content': text}
        if error:
            item['is_error'] = True
        record = {'type': 'user', 'timestamp': self.stamp(ago), 'message': {'role': 'user', 'content': [item]}}
        if not error:
            record['toolUseResult'] = {'answers': {f'¿Envío el mensaje a {TARGET}?': self.OPTION}}
        return record

    def bypass_send(self, transcript):
        payload = {'tool_name': TOOL, 'session_id': OTHER, 'cwd': self.proj_a, 'permission_mode': 'bypassPermissions',
                   'transcript_path': transcript, 'tool_input': {'session_id': TARGET, 'message': 'hola'}}
        env = gate_env(self.tmp, CROSS_PROJECT_GATE_STATE=self.state, CROSS_PROJECT_GATE_REGISTRY=self.registry,
                   CROSS_PROJECT_GATE_APP_SESSIONS=self.app, ACCOUNT_SWITCH_STATE=self.switch,
                   ACCOUNT_SWITCH_PROJECTS=self.projects)
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True,
                             env=env, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)['hookSpecificOutput'] if out.stdout.strip() else None

    def deny_then_retry(self, *makers):
        """First send denied (it records the pending dialog), then the transcript grows by the entries the `makers`
        build (built only now, so their timestamps come after the denial), then the retry."""
        path = self.sender_transcript()
        first = self.bypass_send(path)
        self.assertEqual(first['permissionDecision'], 'deny')
        time.sleep(1.1)  # a whole second later, so the dialog's timestamp is past the denial
        with open(path, 'a') as fh:
            for make in makers:
                fh.write(json.dumps(make(), separators=(',', ':')) + '\n')
        return self.bypass_send(path)

    def test_an_answered_dialog_after_the_denial_lets_the_retry_through(self):
        self.assertIsNone(self.deny_then_retry(lambda: self.ask_use(ago=0), lambda: self.ask_result(ago=0)))
        self.assertIn('allow-after-dialog', self.log())

    def test_a_dialog_a_hook_denied_is_no_yes(self):
        out = self.deny_then_retry(lambda: self.ask_use(ago=0), lambda: self.ask_result(
            ago=0, error=True, text='PreToolUse:AskUserQuestion hook error: Esta sesión la supervisa'))
        self.assertIsNotNone(out, 'the retry passed on a denied dialog')
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertNotIn('allow-after-dialog', self.log())

    def test_a_dialog_without_an_answer_yet_is_no_yes(self):
        out = self.deny_then_retry(lambda: self.ask_use(ago=0))
        self.assertIsNotNone(out, 'the retry passed on an unanswered dialog')
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertNotIn('allow-after-dialog', self.log())

    def test_a_dismissed_dialog_is_no_yes(self):
        out = self.deny_then_retry(lambda: self.ask_use(ago=0), lambda: self.ask_result(
            ago=0, error=True, text="The user doesn't want to proceed"))
        self.assertIsNotNone(out, 'the retry passed on a dismissed dialog')
        self.assertEqual(out['permissionDecision'], 'deny')

    def test_an_answered_dialog_from_before_the_denial_is_no_yes(self):
        out = self.deny_then_retry(lambda: self.ask_use(ago=600), lambda: self.ask_result(ago=599))
        self.assertIsNotNone(out, 'the retry passed on a dialog older than the denial')
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertNotIn('allow-after-dialog', self.log())

    def test_no_marker_to_the_same_project_passes_silently(self):
        self.event(claimed_by=OTHER)
        self.assertIsNone(self.send(to=SIBLING, text='hola'))
        self.assertEqual(self.log(), '')

    # --- a listed session receives the resume at most once per event -------------------------------------------

    def transcript(self, cli_id, *entries):
        with open(os.path.join(self.projects, 'proj', f'{cli_id}.jsonl'), 'w') as fh:
            for e in entries:
                fh.write(json.dumps(e, separators=(',', ':')) + '\n')

    @staticmethod
    def stamp(ago=100):
        return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(time.time() - ago)) + '.788Z'

    def peer(self, ago=100):  # idle recipient
        return {'type': 'user', 'isMeta': True, 'timestamp': self.stamp(ago),
                'origin': {'kind': 'peer', 'from': 'local_x', 'body': RESUME},
                'message': {'role': 'user', 'content': f'<cross-session-message from=local_x>\n{RESUME}'}}

    def queued(self, ago=100):  # busy recipient
        return {'type': 'queue-operation', 'operation': 'enqueue', 'timestamp': self.stamp(ago),
                'content': f'<cross-session-message from=local_x >\n{RESUME}'}

    def attached(self, ago=100):
        return {'timestamp': self.stamp(ago),
                'attachment': {'type': 'queued_command', 'prompt': f'<cross-session-message from=local_x>\n{RESUME}'}}

    def assertDuplicate(self, out):
        self.assertIsNotNone(out)
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertIn('ya recibió el aviso de cambio de cuenta a las', out['permissionDecisionReason'])
        self.assertIn('deny-duplicate-account-switch', self.log())
        self.assertNotIn('allow-account-switch', self.log())

    def test_second_send_after_a_delivery_in_the_idle_shape_is_denied(self):
        self.event()
        self.transcript(TARGET, self.peer())
        self.assertDuplicate(self.send())

    def test_the_duplicate_denial_is_never_an_ask_in_any_mode_nor_in_the_same_project(self):
        self.event()
        self.transcript(TARGET, self.peer())
        self.transcript(SIBLING, self.peer())
        for mode in ('default', 'acceptEdits', 'bypassPermissions'):
            self.assertEqual(self.send(mode=mode)['permissionDecision'], 'deny', mode)
            self.assertEqual(self.send(to=SIBLING, mode=mode)['permissionDecision'], 'deny', mode)

    def test_a_queued_or_attached_delivery_is_a_duplicate_too(self):
        self.event()
        self.transcript(TARGET, self.queued())
        self.assertDuplicate(self.send())
        self.transcript(TARGET, self.attached())
        self.assertDuplicate(self.send())

    def test_a_delivery_from_a_previous_switch_does_not_count(self):
        self.event()  # the event began 300 s ago
        self.transcript(TARGET, self.peer(ago=3600))
        self.assertAllowed(self.send())

    def test_a_delivery_is_found_reading_only_what_was_written_since_the_switch(self):
        # 2026-12-11: a supervisor's transcript passed 1 GB, and this hook has 10 s. It reads from the end and stops at
        # the first line older than the switch (less a slack), so a long history costs nothing
        old = {'type': 'user', 'timestamp': self.stamp(7200), 'message': {'role': 'user', 'content': 'y' * 3000}}
        self.transcript(TARGET, *([old] * 2000), self.peer(ago=60))
        self.event()
        self.assertDuplicate(self.send())
        loader = importlib.machinery.SourceFileLoader('gate_backwards', HOOK)
        gate = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        with mock.patch.dict(os.environ, {'ACCOUNT_SWITCH_PROJECTS': self.projects}):
            loader.exec_module(gate)
        read, real = [], gate._lines_backwards

        def counted(path):
            for line in real(path):
                read.append(line)
                yield line
        gate._lines_backwards = counted
        self.assertAlmostEqual(gate.delivered_at(TARGET, time.time() - 300), time.time() - 60, delta=5)
        self.assertLess(len(read), 5, 'it stopped at the first line older than the switch')
        self.assertIsNone(gate.delivered_at(TARGET, time.time() - 30), 'a delivery before `since` does not count')

    def test_quoting_the_marker_in_a_tool_result_or_an_answer_is_not_a_delivery(self):
        self.event()
        quote = f'cat event: «{RESUME}»'
        self.transcript(
            TARGET,
            {'type': 'user', 'timestamp': self.stamp(),
             'message': {'role': 'user', 'content': [{'type': 'tool_result', 'content': quote}]}},
            {'type': 'user', 'timestamp': self.stamp(), 'message': {'role': 'user', 'content': RESUME}})
        self.assertAllowed(self.send())
        # an answer that quotes it is no delivery either; it is a turn since the switch, so the verdict is the other one
        self.transcript(
            TARGET,
            {'type': 'assistant', 'timestamp': self.stamp(),
             'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': quote}]}})
        self.assertIsNotNone(self.send())
        self.assertNotIn('deny-duplicate-account-switch', self.log())
        self.assertIn('deny-ran-account-switch', self.log())

    def test_no_transcript_at_all_is_allowed(self):
        self.event()
        self.assertAllowed(self.send())

    def test_unparsable_lines_are_skipped(self):
        self.event()
        with open(os.path.join(self.projects, 'proj', f'{TARGET}.jsonl'), 'w') as fh:
            fh.write(f'{MARKER} not json\n')
        self.assertAllowed(self.send())

    def test_a_recipient_addressed_by_its_local_id_is_checked_in_its_cli_transcript(self):
        self.event()
        self.row('target-local', f'local_{TARGET}', self.proj_b)
        self.transcript(TARGET, self.peer())
        self.assertDuplicate(self.send(to=f'local_{TARGET}'))
        os.remove(os.path.join(self.projects, 'proj', f'{TARGET}.jsonl'))
        self.transcript(f'local_{TARGET}', self.peer())  # a file named after the local id is not the transcript
        self.assertAllowed(self.send(to=f'local_{TARGET}'))

    # --- a listed session that already ran a turn since the switch needs no resume ---------------------------------

    def answered(self, ago=100, error=False, text='Sigo con lo mío.'):
        """An answer of the session itself, `ago` seconds old (error: the API's limit error, a refused attempt)."""
        entry = {'type': 'assistant', 'timestamp': self.stamp(ago),
                 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': text}]}}
        if error:
            entry['isApiErrorMessage'] = True
        return entry

    def with_kind(self, kind):
        with open(os.path.join(self.switch, 'event.json')) as fh:
            data = json.load(fh)
        for row in data['sessions']:
            row['kind'] = kind
        with open(os.path.join(self.switch, 'event.json'), 'w') as fh:
            json.dump(data, fh)

    def assertRan(self, out):
        self.assertIsNotNone(out)
        self.assertEqual(out['permissionDecision'], 'deny')
        reason = out['permissionDecisionReason']
        self.assertIn('ya trabajó con la cuenta nueva', reason)
        self.assertIn('No lo reintentes', reason)
        self.assertIn('account-switch done', reason)
        self.assertTrue(self.log().rstrip().endswith('ya trabajó desde el cambio, a las ' + reason.split('las ')[1][:5]))

    def test_a_target_that_ran_a_turn_since_the_switch_is_refused_and_told_to_mark_it_done(self):
        self.event()   # the event began 300 s ago
        self.transcript(TARGET, {'type': 'user', 'timestamp': self.stamp(900), 'message': {'content': 'x'}},
                        self.answered(ago=100))
        self.assertRan(self.send())

    def test_the_same_target_without_a_turn_since_the_switch_is_allowed(self):
        self.event()
        self.transcript(TARGET, self.answered(ago=3600))   # its last answer is from before the switch
        self.assertAllowed(self.send())

    def test_a_refused_attempt_after_the_switch_is_not_a_turn(self):
        self.event()
        self.transcript(TARGET, self.answered(ago=3600), self.answered(ago=100, error=True, text='límite'))
        self.assertAllowed(self.send())
        self.transcript(TARGET, self.answered(ago=100), self.answered(ago=50, error=True, text='límite'))
        self.assertRan(self.send())   # a real answer before the refused one still counts

    def test_every_kind_but_questions_is_refused_after_a_turn_and_questions_keeps_its_resume(self):
        for kind in ('hard', 'soft', 'watcher', 'tasks'):
            self.event()
            self.with_kind(kind)
            self.transcript(TARGET, self.answered())
            self.assertRan(self.send())
        self.event(listed=(TARGET,))
        self.with_kind('questions')
        self.transcript(TARGET, self.answered())
        out = self.send(text=self.questions_text(['q1']))
        self.assertAllowed(out)   # a turn does not bring its lost dialog back

    def test_a_delivery_is_still_a_duplicate_even_when_the_session_ran_a_turn(self):
        self.event()
        self.transcript(TARGET, self.peer(), self.answered(ago=50))
        self.assertDuplicate(self.send())

    def test_the_ran_denial_is_never_an_ask_in_any_mode_nor_in_the_same_project(self):
        self.event()
        self.transcript(TARGET, self.answered())
        self.transcript(SIBLING, self.answered())
        for mode in ('default', 'acceptEdits', 'bypassPermissions'):
            self.assertEqual(self.send(mode=mode)['permissionDecision'], 'deny', mode)
            self.assertEqual(self.send(to=SIBLING, mode=mode)['permissionDecision'], 'deny', mode)

    def test_the_turn_check_reads_the_end_of_a_long_transcript_and_survives_broken_lines(self):
        self.event()
        old = [self.answered(ago=3600 + i) for i in range(2000)]
        self.transcript(TARGET, *old)
        self.assertAllowed(self.send())
        with open(os.path.join(self.projects, 'proj', f'{TARGET}.jsonl'), 'a') as fh:
            fh.write('{"type":"assistant" broken\n')
            fh.write(json.dumps(self.answered(ago=20), separators=(',', ':')) + '\n')
        self.assertRan(self.send())

    def test_a_stale_sender_to_an_already_resumed_session_gets_the_stale_reason(self):
        self.event(claimed_by=OTHER)
        self.transcript(TARGET, self.peer())
        self.assertStale(self.send())

    def test_the_stale_reason_says_not_to_run_account_switch_done(self):
        self.event(claimed_by=OTHER)
        self.assertIn('account-switch done', self.send()['permissionDecisionReason'])

    # --- the event ages from not_before when the new account had no usage at the switch ---------------------------

    def test_an_old_event_is_stale_without_not_before(self):
        self.event(at=time.time() - 7 * 3600)
        self.assertStale(self.send())

    def test_an_old_event_ages_from_not_before_when_the_usage_came_back_later(self):
        self.event(at=time.time() - 7 * 3600, not_before=time.time() - 600)
        self.assertAllowed(self.send())

    def test_an_event_whose_not_before_is_older_than_the_ttl_is_stale(self):
        self.event(at=time.time() - 9 * 3600, not_before=time.time() - 7 * 3600)
        self.assertStale(self.send())

    def test_a_not_before_still_ahead_does_not_make_the_event_stale(self):
        self.event(not_before=time.time() + 1800)
        self.assertAllowed(self.send())


SUPERVISOR_LOCAL = 'local_aaaaaaaa-5555-4555-8555-555555555555'
SUPERVISOR_CLI = 'aaaaaaaa-6666-4666-8666-666666666666'
RELOAD = '[recarga de skill] Recarga la skill /supervisa-sesiones: ha cambiado.'


class SkillReloadExceptionTest(unittest.TestCase):
    """The global-configuration session tells supervisors to reload the skill without the dialog."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cross-gate-reload-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        mk = lambda n: (os.makedirs(os.path.join(self.tmp, n)), os.path.join(self.tmp, n))[1]
        self.state, self.registry, self.app = mk('state'), mk('registry'), mk('app')
        self.locks, self.config, self.skills = mk('locks'), mk('config'), mk('skills')
        self.scratch = mk('config/scratch-1')
        self.config_dirs = self.config  # the folders whose sessions count as configuration sessions
        self.updated_globs = os.path.join(self.skills, '*.md')  # the files whose change makes a reload due
        self.proj_a = os.path.realpath(mk('project-a'))
        self.proj_b = os.path.realpath(mk('project-b'))
        for p in (self.proj_a, self.proj_b):
            subprocess.run(['git', 'init', '-q', p], check=True)
        self.skill = os.path.join(self.skills, 'SKILL.md')
        open(self.skill, 'w').close()
        # the supervisor of project-b: a lock naming its local id, its app record and a live registry row
        with open(os.path.join(self.locks, 'project-b-1234.json'), 'w') as fh:
            json.dump({'session_id': SUPERVISOR_LOCAL, 'project': 'project-b', 'checkout': self.proj_b}, fh)
        os.makedirs(os.path.join(self.app, 'acc', 'org'))
        with open(os.path.join(self.app, 'acc', 'org', f'{SUPERVISOR_LOCAL}.json'), 'w') as fh:
            json.dump({'sessionId': SUPERVISOR_LOCAL, 'cliSessionId': SUPERVISOR_CLI, 'cwd': self.proj_b}, fh)
        with open(os.path.join(self.registry, 'sup.json'), 'w') as fh:
            json.dump({'pid': os.getpid(), 'sessionId': SUPERVISOR_CLI, 'cwd': self.proj_b, 'name': 'sup'}, fh)
        with open(os.path.join(self.registry, 'other.json'), 'w') as fh:
            json.dump({'pid': os.getpid(), 'sessionId': TARGET, 'cwd': self.proj_b, 'name': 'other'}, fh)

    def send(self, to=SUPERVISOR_LOCAL, text=RELOAD, cwd=None, mode='bypassPermissions'):
        payload = {'tool_name': TOOL, 'session_id': SENDER, 'cwd': cwd or self.scratch, 'permission_mode': mode,
                   'tool_input': {'session_id': to, 'message': text}}
        env = gate_env(self.tmp, CROSS_PROJECT_GATE_STATE=self.state, CROSS_PROJECT_GATE_REGISTRY=self.registry,
                   CROSS_PROJECT_GATE_APP_SESSIONS=self.app, ACCOUNT_SWITCH_STATE=os.path.join(self.tmp, 'none'),
                   ACCOUNT_SWITCH_PROJECTS=os.path.join(self.tmp, 'none'), CROSS_PROJECT_GATE_CONFIG_DIRS=self.config_dirs,
                   CROSS_PROJECT_GATE_LOCKS=self.locks,
                   CROSS_PROJECT_GATE_REVIVE=os.path.join(self.tmp, 'revive.json'),
                   CROSS_PROJECT_GATE_UPDATED_GLOBS=self.updated_globs, **getattr(self, 'extra_env', {}),
                   )
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True,
                             env=env, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)['hookSpecificOutput'] if out.stdout.strip() else None

    def log(self):
        try:
            with open(os.path.join(self.state, 'decisions.log')) as fh:
                return fh.read()
        except OSError:
            return ''

    def assertGated(self, out, because):
        self.assertIsNotNone(out)
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertIn('otro proyecto', out['permissionDecisionReason'])
        self.assertIn('no aplica: ' + because, out['permissionDecisionReason'])
        self.assertNotIn('allow-skill-reload', self.log())

    def test_config_session_reloads_a_supervisor_by_local_id_without_dialog(self):
        self.assertIsNone(self.send())
        self.assertIn('allow-skill-reload', self.log())
        self.assertIn('project-b', self.log())

    def test_the_supervisor_may_be_named_by_its_cli_session_id(self):
        self.assertIsNone(self.send(to=SUPERVISOR_CLI))
        self.assertIn('allow-skill-reload', self.log())

    def test_a_project_session_with_the_marker_is_gated_as_before(self):
        self.assertGated(self.send(cwd=self.proj_a), 'solo la manda una sesión de la configuración global')

    def test_the_refusal_names_the_configuration_folders_not_the_config_key(self):
        out = self.send(text=RELOAD, cwd=self.proj_a)
        self.assertGated(out, f'solo la manda una sesión de la configuración global, es decir, una que empezó o '
                              f'trabaja dentro de «{self.config}»')
        self.assertNotIn('config_session_dirs', out['permissionDecisionReason'])
        other = os.path.join(self.tmp, 'second-config')
        self.config_dirs = os.pathsep.join([self.config, other])
        out = self.send(text=RELOAD, cwd=self.proj_a)
        self.assertGated(out, f'solo la manda una sesión de la configuración global, es decir, una que empezó o '
                              f'trabaja dentro de alguna de estas carpetas: «{self.config}», «{other}»')
        self.assertNotIn('config_session_dirs', out['permissionDecisionReason'])

    def sender_record(self, origin, cwd):
        with open(os.path.join(self.app, 'acc', 'org', 'local_sender.json'), 'w') as fh:
            json.dump({'sessionId': 'local_sender', 'cliSessionId': SENDER, 'originCwd': origin, 'cwd': cwd}, fh)

    def test_config_session_working_in_another_folder_is_judged_by_where_it_started(self):
        # its current folder follows it when it works elsewhere, so the folder it started in counts too
        self.sender_record(self.scratch, self.proj_a)
        self.assertIsNone(self.send(cwd=self.proj_a))
        self.assertIn('allow-skill-reload', self.log())

    def test_a_project_session_that_started_in_its_project_stays_gated(self):
        self.sender_record(self.proj_a, self.proj_a)
        self.assertGated(self.send(cwd=self.proj_a), 'solo la manda una sesión de la configuración global')

    def test_a_recipient_without_a_supervisor_lock_is_gated_as_before(self):
        self.assertGated(self.send(to=TARGET), f'«{TARGET}» no es una supervisora')

    def lock(self, **extra):
        data = {'session_id': SUPERVISOR_LOCAL, 'project': 'project-b', 'checkout': self.proj_b}
        data.update(extra)
        with open(os.path.join(self.locks, 'project-b-1234.json'), 'w') as fh:
            json.dump(data, fh)

    def test_a_supervisor_that_already_read_the_latest_change_is_gated_as_before(self):
        self.lock(skill_seen=os.stat(self.skill).st_mtime)
        self.assertGated(self.send(), 'ya recargó la skill después del último cambio')

    def test_a_change_newer_than_the_version_she_read_passes_even_days_later(self):
        old = time.time() - 3 * 86400
        os.utime(self.skill, (old, old))
        self.lock(skill_seen=old - 3600)
        self.assertIsNone(self.send())
        self.assertIn('allow-skill-reload', self.log())

    def watched(self, name, mtime):
        path = os.path.join(self.skills, name)
        open(path, 'w').close()
        os.utime(path, (mtime, mtime))

    def test_a_change_older_than_the_reload_is_not_new_although_the_skill_is_older(self):
        # the skill file is older than another watched file (a rule, the supervisor-lock code), but she reloaded after
        # that change: `skill_seen` alone (the skill's mtime) would let a reload through after every reload
        now = time.time()
        os.utime(self.skill, (now - 7200, now - 7200))
        self.watched('rule.md', now - 600)
        self.lock(skill_seen=now - 7200, skill_seen_at=now - 60)
        self.assertGated(self.send(text=RELOAD), 'ya recargó la skill después del último cambio')

    def test_a_change_after_the_reload_passes(self):
        now = time.time()
        os.utime(self.skill, (now - 7200, now - 7200))
        self.watched('rule.md', now - 60)
        self.lock(skill_seen=now - 7200, skill_seen_at=now - 600)
        self.assertIsNone(self.send(text=RELOAD))
        self.assertIn('allow-skill-reload', self.log())

    def pause_double(self, paused):
        path = os.path.join(self.tmp, 'project-pause-double')
        with open(path, 'w') as fh:
            fh.write('def paused_marker(path):\n    return %s\n'
                     % ('{"paused_at": "2026-12-05T10:05:00+00:00"}' if paused else 'None'))
        self.extra_env = dict(getattr(self, 'extra_env', {}), PROJECT_PAUSE_BIN=path)

    def test_a_change_to_the_supervisor_lock_package_makes_a_reload_due(self):
        self.updated_globs = ''  # the hook's own list, under the throwaway HOME
        package = os.path.join(self.tmp, 'home', '.claude', 'scripts', 'lib', 'supervisor')
        os.makedirs(package, exist_ok=True)
        open(os.path.join(package, 'cli.py'), 'w').close()
        now = time.time()
        self.lock(skill_seen=now - 7200, skill_seen_at=now - 600)
        # active project: script-only change does NOT allow [recarga de skill]
        self.assertGated(self.send(text=RELOAD), 'ya recargó la skill después del último cambio')
        # paused project: keeps the broad check, so a script change still makes a reload due
        self.pause_double(True)
        self.assertIsNone(self.send(text=RELOAD))
        self.assertIn('allow-skill-reload', self.log())

    def test_active_supervisor_allows_reload_only_for_own_skill_or_global_rule(self):
        self.updated_globs = ''  # use the hook's own config defaults under the throwaway HOME
        claude = os.path.join(self.tmp, 'home', '.claude')
        own_dir = os.path.join(claude, 'skills', 'supervisa-sesiones')
        other_dir = os.path.join(claude, 'skills', 'otra-skill')
        rules_dir = os.path.join(claude, 'rules')
        pkg_dir = os.path.join(claude, 'scripts', 'lib', 'supervisor')
        for d in (own_dir, other_dir, rules_dir, pkg_dir):
            os.makedirs(d, exist_ok=True)
        own_skill = os.path.join(own_dir, 'SKILL.md')
        other_skill = os.path.join(other_dir, 'SKILL.md')
        rule = os.path.join(rules_dir, 'regla.md')
        watch_py = os.path.join(pkg_dir, 'watch.py')
        old = time.time() - 7200
        for path, body in ((own_skill, 'skill v1\n'), (other_skill, 'other v1\n'),
                           (rule, 'rule v1\n'), (watch_py, 'watch v1\n')):
            with open(path, 'w') as fh:
                fh.write(body)
            os.utime(path, (old, old))
        sys.path.insert(0, str(REPO_ROOT / 'global/scripts/lib'))
        try:
            from supervisor import reloaddigest
            cfg_file = os.path.join(self.tmp, 'toolkit-config', 'supervision.json')
            os.makedirs(os.path.dirname(cfg_file), exist_ok=True)
            with open(cfg_file, 'w') as fh:
                json.dump({'message_exceptions': EVERY_EXCEPTION}, fh)
            text_hash = reloaddigest.digest([os.path.join(rules_dir, '*.md'),
                                             os.path.join(own_dir, 'reference', '*.md')], [own_skill, cfg_file])
            broad_hash = reloaddigest.digest([os.path.join(claude, 'skills', '*', 'SKILL.md'),
                                              os.path.join(claude, 'skills', '*', 'reference', '*.md'),
                                              os.path.join(rules_dir, '*.md'),
                                              os.path.join(claude, 'scripts', 'supervisor-lock'),
                                              os.path.join(pkg_dir, '*.py')], [own_skill, cfg_file])
        finally:
            sys.path.remove(str(REPO_ROOT / 'global/scripts/lib'))
        self.lock(skill_seen=old, skill_seen_at=time.time() - 600,
                  skill_seen_hash=broad_hash, skill_text_hash=text_hash)
        # changing only a script or another skill is gated for an active project
        with open(watch_py, 'w') as fh:
            fh.write('watch v2\n')
        with open(other_skill, 'w') as fh:
            fh.write('other v2\n')
        self.assertGated(self.send(text=RELOAD), 'ya recargó la skill después del último cambio')
        # paused project sees the script change via skill_seen_hash (broad digest)
        self.pause_double(True)
        self.assertIsNone(self.send(text=RELOAD))
        self.assertIn('allow-skill-reload', self.log())
        # back to active: changing a global rule (even keeping old mtime) allows [recarga de skill]
        self.pause_double(False)
        with open(rule, 'w') as fh:
            fh.write('rule v2\n')
        os.utime(rule, (old, old))
        self.assertIsNone(self.send(text=RELOAD))
        # restoring the rule and changing supervisa-sesiones/SKILL.md (old mtime) also allows it
        with open(rule, 'w') as fh:
            fh.write('rule v1\n')
        os.utime(rule, (old, old))
        with open(own_skill, 'w') as fh:
            fh.write('skill v2\n')
        os.utime(own_skill, (old, old))
        self.assertIsNone(self.send(text=RELOAD))

    def test_a_supervisor_that_never_read_the_skill_may_be_told_to(self):
        self.lock()  # no skill_seen
        self.assertIsNone(self.send())

    def test_without_the_marker_it_is_gated_as_before(self):
        out = self.send(text='Recarga la skill, por favor.')
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertNotIn('no aplica', out['permissionDecisionReason'])
        self.assertNotIn('allow-skill-reload', self.log())

    def test_outside_bypass_a_failed_marker_still_asks(self):
        out = self.send(cwd=self.proj_a, mode='default')
        self.assertEqual(out['permissionDecision'], 'ask')
        self.assertIn('no aplica', out['permissionDecisionReason'])


REVIVE = '[reanimar supervisora] Tu proceso murió hacia las 10:00 y nadie te despertó.'


class SupervisorReviveExceptionTest(SkillReloadExceptionTest):
    """A scheduled task wakes a supervisor whose process died, without the dialog, only
    for a target `supervisor-lock revive --plan` named in the last half hour."""

    def setUp(self):
        super().setUp()
        self.revive = os.path.join(self.tmp, 'revive.json')
        self.lock(skill_seen=os.stat(self.skill).st_mtime)  # no reload due: only the revive exception can pass

    def plan(self, key='project-b-1234', session=SUPERVISOR_LOCAL, ago=60, text=REVIVE, sent_ago=None):
        entry = {'session': session, 'incident': 'x', 'attempts': 1, 'planned_at': time.time() - ago,
                 'message_sha': hashlib.sha256(text.strip().encode('utf-8')).hexdigest()}
        if sent_ago is not None:
            entry['sent_at'] = time.time() - sent_ago
        with open(self.revive, 'w') as fh:
            json.dump({key: entry}, fh)

    def send(self, to=SUPERVISOR_LOCAL, text=REVIVE, cwd=None, mode='bypassPermissions'):
        return super().send(to=to, text=text, cwd=cwd, mode=mode)

    def assertRefused(self, out, because):
        self.assertIsNotNone(out)
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertIn('no aplica: ' + because, out['permissionDecisionReason'])
        self.assertNotIn('allow-supervisor-revive', self.log())

    def test_a_target_the_plan_named_passes_without_dialog(self):
        self.plan()
        self.assertIsNone(self.send())
        self.assertIn('allow-supervisor-revive', self.log())

    def test_also_by_its_cli_session_id(self):
        self.plan()
        self.assertIsNone(self.send(to=SUPERVISOR_CLI))

    def test_a_skill_reload_notice_passes_like_the_other_reasons_and_only_once(self):
        # the reason `skill` of `revive` (every supervisor reloads after a change, a paused project's too) uses the same
        # plan, digest and one-send rule: the gate never looks at why the plan exists or whether the project is paused
        self.plan()
        with open(self.revive) as fh:
            data = json.load(fh)
        (entry,) = data.values()
        entry.update(kind='skill', message_len=len(REVIVE.strip()))
        with open(self.revive, 'w') as fh:
            json.dump(data, fh)
        self.assertIsNone(self.send())
        entry['sent_at'] = time.time()
        with open(self.revive, 'w') as fh:
            json.dump(data, fh)
        out = self.send()
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertIn('ya se le envió el aviso de este plan', out['permissionDecisionReason'])

    def test_without_a_plan_it_is_gated(self):
        self.assertRefused(self.send(), '`supervisor-lock revive` no la ha señalado')

    def test_a_plan_older_than_half_an_hour_is_gated(self):
        self.plan(ago=31 * 60)
        self.assertRefused(self.send(), '`supervisor-lock revive` no la ha señalado')

    def test_a_plan_for_another_owner_of_the_lock_is_gated(self):
        self.plan(session='local_00000000-0000-0000-0000-000000000000')
        self.assertRefused(self.send(), '`supervisor-lock revive` no la ha señalado')

    def test_one_plan_one_send(self):
        # the task recorded the delivery (`revive --sent`): the same plan never lets a second copy through
        self.plan(ago=120, sent_ago=60)
        self.assertRefused(self.send(), 'ya se le envió el aviso de este plan')

    def test_a_new_plan_after_the_send_passes_again(self):
        self.plan(ago=60, sent_ago=600)   # sent for the previous plan; this one was planned after it
        self.assertIsNone(self.send())

    def test_only_the_planned_text_passes(self):
        self.plan()
        self.assertRefused(self.send(text=REVIVE + ' Y además haz otra cosa.'), 'el texto no es el que planificó')

    def test_a_plan_without_the_digest_of_its_text_is_gated(self):
        with open(self.revive, 'w') as fh:   # written by an older revive: no message_sha
            json.dump({'project-b-1234': {'session': SUPERVISOR_LOCAL, 'incident': 'x', 'attempts': 1,
                                          'planned_at': time.time() - 60}}, fh)
        self.assertRefused(self.send(), 'el texto no es el que planificó')

    def test_a_project_session_cannot_use_the_marker(self):
        self.plan()
        self.assertRefused(self.send(cwd=self.proj_a), 'solo la manda la tarea «Reanimar supervisoras»')

    def test_a_session_without_a_lock_is_gated(self):
        self.plan()
        self.assertRefused(self.send(to=TARGET), f'«{TARGET}» no es una supervisora')

    def plan_apierr(self, session='local_worker', cli=TARGET, ago=60, sent_ago=None):
        """An entry of `revive` for a session a transient API error cut (a worker of project-b by default)."""
        entry = {'session': session, 'cli': cli, 'kind': 'apierr', 'attempts': 1, 'project': 'project-b',
                 'planned_at': time.time() - ago, 'message_sha': hashlib.sha256(REVIVE.encode('utf-8')).hexdigest()}
        if sent_ago is not None:
            entry['sent_at'] = time.time() - sent_ago
        with open(self.revive, 'w') as fh:
            json.dump({'apierr:' + session: entry}, fh)

    def test_an_apierr_plan_already_sent_is_gated(self):
        self.plan_apierr(ago=120, sent_ago=30)
        self.assertRefused(self.send(to=TARGET), 'ya se le envió el aviso de este plan')

    def test_an_apierr_plan_lets_only_its_own_text_through(self):
        self.plan_apierr()
        self.assertRefused(self.send(to=TARGET, text='[reanimar supervisora] Otro texto.'),
                           'el texto no es el que planificó')

    def test_a_worker_of_another_project_cut_by_an_api_error_passes_by_both_ids(self):
        self.plan_apierr()
        self.assertIsNone(self.send(to=TARGET))
        self.assertIsNone(self.send(to='local_worker'))
        self.assertIn('allow-supervisor-revive', self.log())

    def test_a_worker_the_plan_did_not_name_is_gated(self):
        self.plan_apierr(session='local_someone_else', cli=SIBLING)
        self.assertRefused(self.send(to=TARGET), f'«{TARGET}» no es una supervisora ni una sesión cortada')

    def test_an_apierr_plan_older_than_half_an_hour_is_gated(self):
        self.plan_apierr(ago=31 * 60)
        self.assertRefused(self.send(to=TARGET), f'«{TARGET}» no es una supervisora ni una sesión cortada')

    def test_a_supervisor_cut_by_an_api_error_passes_with_its_apierr_entry(self):
        self.plan_apierr(session=SUPERVISOR_LOCAL, cli=SUPERVISOR_CLI)
        self.assertIsNone(self.send())
        self.assertIsNone(self.send(to=SUPERVISOR_CLI))

    def test_a_project_session_cannot_wake_a_cut_worker(self):
        self.plan_apierr()
        self.assertRefused(self.send(to=TARGET, cwd=self.proj_a), 'solo la manda la tarea «Reanimar supervisoras»')

    def plan_approved(self, text=REVIVE, ago=60, sent_ago=None, session='local_worker'):
        """An entry of `revive` for a wake the developer approved (resume-cost-approval): kind `approved`."""
        entry = {'session': session, 'kind': 'approved', 'attempts': 1, 'project': 'project-b',
                 'planned_at': time.time() - ago, 'message_sha': hashlib.sha256(text.encode('utf-8')).hexdigest()}
        if sent_ago is not None:
            entry['sent_at'] = time.time() - sent_ago
        with open(self.revive, 'w') as fh:
            json.dump({'approved:' + session: entry}, fh)

    def test_an_approved_wake_passes_with_its_own_text_only(self):
        self.plan_approved()
        self.assertRefused(self.send(to='local_worker', text=REVIVE + ' Y además haz otra cosa.'),
                           'el texto no es el que planificó')
        self.assertIsNone(self.send(to='local_worker'))
        self.assertIn('allow-supervisor-revive', self.log())

    def test_an_approved_wake_already_sent_is_gated(self):
        self.plan_approved(ago=120, sent_ago=30)
        self.assertRefused(self.send(to='local_worker'), 'ya se le envió el aviso de este plan')

    def test_an_approved_wake_for_another_session_is_gated(self):
        self.plan_approved(session='local_someone_else')
        self.assertRefused(self.send(to='local_worker'), '«local_worker» no es una supervisora ni una sesión cortada')

    def test_a_project_session_cannot_send_an_approved_wake(self):
        self.plan_approved()
        self.assertRefused(self.send(to='local_worker', cwd=self.proj_a), 'solo la manda la tarea «Reanimar supervisoras»')

    QUESTION = ('[reanudación] hay una tanda de reanudaciones de project-b que decidir: '
                '`~/.claude/scripts/resume-approval show b7 --dialog`.')

    def plan_question(self, text=QUESTION, ago=60, sent_ago=None, session='local_questions', **extra):
        """An entry of `revive` for the question a questions session is owed: kind `resume-question`."""
        entry = {'session': session, 'cli': TARGET, 'kind': 'resume-question', 'attempts': 1, 'project': 'project-b',
                 'checkouts': [self.proj_a, self.proj_b], 'batches': ['b7'], 'planned_at': time.time() - ago,
                 'message_sha': hashlib.sha256(text.encode('utf-8')).hexdigest(), **extra}
        if sent_ago is not None:
            entry['sent_at'] = time.time() - sent_ago
        with open(self.revive, 'w') as fh:
            json.dump({'resume-question:' + session: entry}, fh)

    def assertCrossProjectRule(self, out):
        """The verdict the text has always had: the cross-project rule, with no mention of the revive exception."""
        self.assertIsNotNone(out)
        self.assertEqual('deny', out['permissionDecision'])
        self.assertNotIn('no aplica', out['permissionDecisionReason'])
        self.assertIn('deny-dialog', self.log())
        self.assertNotIn('allow-supervisor-revive', self.log())

    def test_a_planned_question_passes_by_both_ids(self):
        self.plan_question()
        self.assertIsNone(self.send(to='local_questions', text=self.QUESTION))
        self.assertIsNone(self.send(to=TARGET, text=self.QUESTION))
        self.assertIn('allow-supervisor-revive', self.log())

    def test_a_question_nobody_planned_keeps_the_cross_project_rule(self):
        self.assertCrossProjectRule(self.send(to=TARGET, text=self.QUESTION))

    def test_a_question_with_another_text_keeps_the_cross_project_rule(self):
        self.plan_question()
        self.assertCrossProjectRule(self.send(to=TARGET, text=self.QUESTION + ' Y además haz otra cosa.'))

    def test_a_question_already_sent_keeps_the_cross_project_rule(self):
        self.plan_question(ago=120, sent_ago=30)
        self.assertCrossProjectRule(self.send(to=TARGET, text=self.QUESTION))

    def test_a_question_planned_over_half_an_hour_ago_keeps_the_cross_project_rule(self):
        self.plan_question(ago=31 * 60)
        self.assertCrossProjectRule(self.send(to=TARGET, text=self.QUESTION))

    def test_a_question_planned_for_another_session_keeps_the_cross_project_rule(self):
        self.plan_question()
        self.assertCrossProjectRule(self.send(to=SUPERVISOR_LOCAL, text=self.QUESTION))

    def test_a_question_sent_by_a_project_session_keeps_the_cross_project_rule(self):
        self.plan_question()
        self.assertCrossProjectRule(self.send(to=TARGET, text=self.QUESTION, cwd=self.proj_a))

    def test_the_text_of_another_kind_of_plan_does_not_open_the_question_exception(self):
        self.plan_question(kind='apierr')
        self.assertCrossProjectRule(self.send(to=TARGET, text=self.QUESTION))

    def test_a_question_of_a_project_the_reserve_mode_holds_is_not_sent(self):
        self.plan_question()
        home = os.path.join(self.tmp, 'fallback')
        os.makedirs(home)
        with open(os.path.join(home, 'state.json'), 'w') as fh:
            json.dump({'mode': 'fallback', 'episode': 1, 'written_at': time.time()}, fh)
        self.extra_env = {'FALLBACK_MODE_HOME': home}
        self.assertCrossProjectRule(self.send(to=TARGET, text=self.QUESTION))

    # the inherited reload tests do not apply to this marker
    test_config_session_reloads_a_supervisor_by_local_id_without_dialog = None
    test_the_supervisor_may_be_named_by_its_cli_session_id = None
    test_a_project_session_with_the_marker_is_gated_as_before = None
    test_config_session_working_in_another_folder_is_judged_by_where_it_started = None
    test_a_project_session_that_started_in_its_project_stays_gated = None
    test_a_recipient_without_a_supervisor_lock_is_gated_as_before = None
    test_a_supervisor_that_already_read_the_latest_change_is_gated_as_before = None
    test_a_change_older_than_the_reload_is_not_new_although_the_skill_is_older = None
    test_a_change_after_the_reload_passes = None
    test_a_change_to_the_supervisor_lock_package_makes_a_reload_due = None
    test_active_supervisor_allows_reload_only_for_own_skill_or_global_rule = None
    test_a_change_newer_than_the_version_she_read_passes_even_days_later = None
    test_a_supervisor_that_never_read_the_skill_may_be_told_to = None
    test_without_the_marker_it_is_gated_as_before = None
    test_outside_bypass_a_failed_marker_still_asks = None


REPORT = ('[informe de supervisión] Demo, informe de las 10:00. Responde solo con el texto que va entre las dos '
          'líneas «---», tal cual, sin añadir ni quitar nada y sin usar herramientas.\n---\n# Informe de Demo\n---')


class ReportMarkerExceptionTest(SupervisorReviveExceptionTest):
    """The reports session is woken with its report without the dialog, only for a `report` plan of that session, with
    the planned text, once per plan."""
    REPORTS_LOCAL = 'local_reports'

    def plan_report(self, ago=60, sent_ago=None, text=REPORT, session=REPORTS_LOCAL, cli=TARGET):
        entry = {'session': session, 'cli': cli, 'kind': 'report', 'slot': '2026-12-05T10:00', 'attempts': 1,
                 'project': 'project-b', 'planned_at': time.time() - ago, 'checkout': self.proj_b,
                 'message_sha': hashlib.sha256(text.strip().encode('utf-8')).hexdigest()}
        if sent_ago is not None:
            entry['sent_at'] = time.time() - sent_ago
        with open(self.revive, 'w') as fh:
            json.dump({'report:project-b-1234': entry}, fh)

    def sendr(self, to=REPORTS_LOCAL, text=REPORT, cwd=None):
        return SupervisorReviveExceptionTest.send(self, to=to, text=text, cwd=cwd)

    def refused(self, out, because):
        self.assertIsNotNone(out)
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertIn(because, out['permissionDecisionReason'])
        self.assertIn('la excepción «[informe de supervisión]» no aplica', out['permissionDecisionReason'])
        self.assertNotIn('allow-supervisor-report', self.log())

    def test_the_planned_text_passes_once_and_is_logged_as_a_report(self):
        self.plan_report()
        self.assertIsNone(self.sendr())
        self.assertIn('allow-supervisor-report', self.log())
        self.assertNotIn('allow-supervisor-revive', self.log())

    def test_also_by_its_cli_session_id(self):
        self.plan_report()
        self.assertIsNone(self.sendr(to=TARGET))

    def clear_log(self):
        # the decisions log outlives one send: the refusal below must be judged on its own lines
        try:
            os.remove(os.path.join(self.state, 'decisions.log'))
        except OSError:
            pass

    def pause_double(self, paused):
        path = os.path.join(self.tmp, 'project-pause-double')
        with open(path, 'w') as fh:
            fh.write('def paused_marker(path):\n    return %s\n'
                     % ('{"paused_at": "2026-12-05T10:05:00+00:00"}' if paused else 'None'))
        self.extra_env = {'PROJECT_PAUSE_BIN': path}

    def fallback_double(self, mode, age=5):
        home = os.path.join(self.tmp, 'fallback-home')
        os.makedirs(home, exist_ok=True)
        with open(os.path.join(home, 'state.json'), 'w') as fh:
            json.dump({'mode': mode, 'episode': 1, 'written_at': time.time() - age}, fh)
        self.extra_env = dict(getattr(self, 'extra_env', {}), FALLBACK_MODE_HOME=home)

    def test_a_project_paused_after_the_plan_was_made_is_not_sent_its_report(self):
        # the plan excluded a paused project when it was made, up to half an hour ago; the gate looks again when it sends
        self.plan_report()
        self.pause_double(False)
        self.assertIsNone(self.sendr())
        self.plan_report()
        self.pause_double(True)
        self.clear_log()
        self.refused(self.sendr(), 'el proyecto está en pausa')

    def test_the_reserve_mode_beginning_after_the_plan_was_made_holds_the_send(self):
        self.plan_report()
        self.fallback_double('anthropic')
        self.assertIsNone(self.sendr())
        self.plan_report()
        self.fallback_double('fallback')
        self.clear_log()
        self.refused(self.sendr(), 'el modo de reserva está activo')
        self.plan_report()
        self.fallback_double('fallback', age=3600)   # a stale state is not a live episode
        self.assertIsNone(self.sendr())

    def test_a_plan_project_is_not_held_by_the_reserve_mode_and_another_one_is(self):
        os.makedirs(os.path.join(self.tmp, 'toolkit-config'), exist_ok=True)
        with open(os.path.join(self.tmp, 'toolkit-config', 'fallback-mode.json'), 'w') as fh:
            json.dump({'plan_projects': [os.path.basename(self.proj_b)]}, fh)
        self.plan_report()
        self.fallback_double('fallback')
        self.assertIsNone(self.sendr())   # the project stays on the plan: its report is sent as outside an episode
        with open(os.path.join(self.tmp, 'toolkit-config', 'fallback-mode.json'), 'w') as fh:
            json.dump({'plan_projects': ['another-project']}, fh)
        self.plan_report()
        self.clear_log()
        self.refused(self.sendr(), 'el modo de reserva está activo')

    def test_a_second_send_of_the_same_plan_is_decided_by_the_normal_gate(self):
        self.plan_report(ago=120, sent_ago=60)
        self.refused(self.sendr(), 'ya se le envió el aviso de este plan')

    def test_other_text_with_the_marker_grants_nothing(self):
        self.plan_report()
        self.refused(self.sendr(text=REPORT + '\nY además haz otra cosa.'), 'el texto no es el que planificó')

    def test_another_destination_grants_nothing(self):
        self.plan_report()
        self.refused(self.sendr(to='local_someone_else'), 'no ha planificado un informe para esa sesión')

    def test_a_plan_older_than_half_an_hour_grants_nothing(self):
        self.plan_report(ago=31 * 60)
        self.refused(self.sendr(), 'no ha planificado un informe para esa sesión')

    def test_a_revive_plan_of_the_session_is_not_a_report_plan(self):
        self.plan(session=self.REPORTS_LOCAL, text=REPORT)
        self.refused(self.sendr(), 'no ha planificado un informe para esa sesión')

    def test_a_project_session_cannot_use_the_report_marker(self):
        self.plan_report()
        self.refused(self.sendr(cwd=self.proj_a), 'solo la manda la tarea «Reanimar supervisoras»')

    def test_without_a_plan_the_marker_is_gated(self):
        self.refused(self.sendr(), 'no ha planificado un informe para esa sesión')


for _name in [n for n in dir(SupervisorReviveExceptionTest) if n.startswith('test_')]:
    if _name not in ReportMarkerExceptionTest.__dict__:
        setattr(ReportMarkerExceptionTest, _name, None)   # the revive tests are not repeated for this marker


class DefaultsTest(unittest.TestCase):
    """What a fresh install, or a broken config, lets through: nothing to another project."""

    MARKERS = ('[cambio de cuenta]', '[reanudar proyecto]', '[recarga de skill]', '[reanimar supervisora]',
               '[informe de supervisión]')

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cross-gate-defaults-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, 'home')
        self.sender = os.path.join(self.home, '.claude')  # the folder a configuration session would work in
        self.other = os.path.join(self.tmp, 'project-b')
        registry = os.path.join(self.sender, 'sessions')
        for path in (registry, self.other):
            os.makedirs(path)
        with open(os.path.join(registry, 't.json'), 'w') as fh:
            json.dump({'pid': os.getpid(), 'sessionId': TARGET, 'cwd': self.other, 'name': 't'}, fh)
        # what would open each exception if it were on
        for rel, data in (('state/account-switch/event.json',
                           {'at': time.time(), 'claimed_by': SENDER, 'claimed_at': time.time(),
                            'sessions': [{'sessionId': f'local_{TARGET}', 'cliSessionId': TARGET}]}),
                          ('supervisor/locks/b.json', {'session_id': TARGET, 'project': 'project-b'}),
                          ('supervisor/revive.json', {'b': {'session': TARGET, 'planned_at': time.time(),
                                                            'message_sha': hashlib.sha256(b'[reanimar supervisora] go')
                                                            .hexdigest()}})):
            path = os.path.join(self.sender, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w') as fh:
                json.dump(data, fh)

    def decide(self, text, payload=None, **config):
        payload = payload if payload is not None else {
            'tool_name': TOOL, 'session_id': SENDER, 'cwd': self.sender, 'permission_mode': 'bypassPermissions',
            'tool_input': {'session_id': TARGET, 'message': text}}
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True,
                             env=gate_env(self.tmp, **config), timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)['hookSpecificOutput']['permissionDecision'] if out.stdout.strip() else None

    def test_shipped_defaults_allow_no_marker(self):
        shipped = json.loads((REPO_ROOT / 'global/config/supervision.json').read_text())
        self.assertEqual(shipped['message_exceptions'], [])
        self.assertEqual(shipped['config_session_dirs'], [])
        for marker in self.MARKERS:
            self.assertEqual(self.decide(f'{marker} go', values=shipped), 'deny', marker)

    def test_a_broken_or_mistyped_config_allows_no_marker(self):
        for raw in ('{broken', '[]', '{"message_exceptions": "account_switch"}', '{"message_exceptions": [1]}'):
            for marker in self.MARKERS:
                self.assertEqual(self.decide(f'{marker} go', raw=raw), 'deny', (raw, marker))

    def test_an_empty_marker_does_not_turn_every_message_into_an_exception(self):
        values = {'message_exceptions': ['account_switch'], 'account_switch_marker': ''}
        self.assertEqual(self.decide('hello', values=values), 'deny')

    def test_an_empty_report_marker_keeps_the_default_and_matches_nothing_else(self):
        values = {'message_exceptions': ['supervisor_revive'], 'reports': {'marker': ''}}
        self.assertEqual(self.decide('hello', values=values), 'deny')

    def test_an_exception_switched_on_opens_only_itself(self):
        values = {'message_exceptions': ['account_switch']}
        self.assertEqual(self.decide('[reanimar supervisora] go', values=values), 'deny')
        self.assertIsNone(self.decide(RESUME, values=values))

    def test_configuration_exceptions_also_need_their_folders(self):
        values = {'message_exceptions': ['supervisor_revive']}
        self.assertEqual(self.decide('[reanimar supervisora] go', values=values), 'deny')
        self.assertIsNone(self.decide('[reanimar supervisora] go',
                                      values=dict(values, config_session_dirs=['~/.claude'])))

    def test_with_no_configuration_folder_the_refusal_says_none_is_declared(self):
        payload = {'tool_name': TOOL, 'session_id': SENDER, 'cwd': self.sender, 'permission_mode': 'bypassPermissions',
                   'tool_input': {'session_id': TARGET, 'message': '[recarga de skill] go'}}
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True,
                             env=gate_env(self.tmp, values={'message_exceptions': ['skill_reload']}), timeout=30)
        reason = json.loads(out.stdout)['hookSpecificOutput']['permissionDecisionReason']
        self.assertIn('no aplica: solo la manda una sesión de la configuración global, y no hay ninguna carpeta '
                      'declarada para eso: la lista config_session_dirs de la configuración de supervisión está vacía',
                      reason)

    def test_a_payload_that_is_not_an_object_fails_open(self):
        self.assertIsNone(self.decide('', payload=['x']))


class SubprojectMessageGateTest(unittest.TestCase):
    """Supervisors of two subprojects of one repository are same-project peers; another repository is still gated.

    The gate roots every session at its git repository: the scoped lock keys (`<key>--app-web`) and labels of the
    supervision locks never make two subprojects of one repository different projects."""

    WEB_CLI = 'aaaaaaaa-7777-4777-8777-777777777777'
    MKT_CLI = 'aaaaaaaa-8888-4888-8888-888888888888'
    OUTSIDER = 'aaaaaaaa-9999-4999-8999-999999999999'

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cross-gate-subprojects-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        mk = lambda n: (os.makedirs(os.path.join(self.tmp, n)), os.path.join(self.tmp, n))[1]
        self.state, self.registry, self.app, self.locks = mk('state'), mk('registry'), mk('app'), mk('locks')
        self.repo_path = os.path.realpath(mk('demo-repo'))
        self.other = os.path.realpath(mk('other-repo'))
        for path in (self.repo_path, self.other):
            subprocess.run(['git', 'init', '-q', path], check=True)
        self.web_dir = os.path.join(self.repo_path, 'app')
        self.mkt_dir = os.path.join(self.repo_path, 'marketing')
        os.makedirs(self.web_dir)
        os.makedirs(self.mkt_dir)
        for key, scope, session in (('demo-repo-1234', None, 'local_main'),
                                    ('demo-repo-1234--app-web', 'app-web', 'local_web'),
                                    ('demo-repo-1234--marketing', 'marketing', 'local_mkt')):
            with open(os.path.join(self.locks, key + '.json'), 'w') as fh:
                json.dump({'key': key, 'session_id': session, 'project': 'demo-repo', 'checkout': self.repo_path,
                           'subproject': scope}, fh)
        self.row('web', self.WEB_CLI, self.web_dir)
        self.row('mkt', self.MKT_CLI, self.mkt_dir)
        self.row('outsider', self.OUTSIDER, self.other)

    def row(self, name, session_id, cwd):
        with open(os.path.join(self.registry, name + '.json'), 'w') as fh:
            json.dump({'pid': os.getpid(), 'sessionId': session_id, 'cwd': cwd, 'name': name}, fh)

    def send(self, to, cwd, text='coordination message', mode='bypassPermissions'):
        payload = {'tool_name': TOOL, 'session_id': SENDER, 'cwd': cwd, 'permission_mode': mode,
                   'tool_input': {'session_id': to, 'message': text}}
        env = gate_env(self.tmp, CROSS_PROJECT_GATE_STATE=self.state, CROSS_PROJECT_GATE_REGISTRY=self.registry,
                       CROSS_PROJECT_GATE_APP_SESSIONS=self.app, CROSS_PROJECT_GATE_LOCKS=self.locks,
                       ACCOUNT_SWITCH_STATE=os.path.join(self.tmp, 'none'),
                       ACCOUNT_SWITCH_PROJECTS=os.path.join(self.tmp, 'none'))
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True,
                             env=env, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)['hookSpecificOutput'] if out.stdout.strip() else None

    def decisions(self):
        try:
            with open(os.path.join(self.state, 'decisions.log')) as fh:
                return fh.read()
        except OSError:
            return ''

    def test_a_subproject_supervisor_writes_to_a_sibling_subproject_without_a_dialog(self):
        for mode in ('default', 'bypassPermissions'):
            with self.subTest(mode=mode):
                self.assertIsNone(self.send(self.MKT_CLI, self.web_dir, mode=mode))
                self.assertIsNone(self.send(self.WEB_CLI, self.mkt_dir, mode=mode))
        self.assertEqual(self.decisions(), '')

    def test_the_root_checkout_and_a_nested_folder_are_the_same_project_as_each_subproject(self):
        nested = os.path.join(self.web_dir, 'src')
        os.makedirs(nested)
        self.assertIsNone(self.send(self.MKT_CLI, self.repo_path))
        self.assertIsNone(self.send(self.MKT_CLI, nested))
        self.assertEqual(self.decisions(), '')

    def test_another_repository_is_still_cross_project(self):
        out = self.send(self.OUTSIDER, self.web_dir, mode='default')
        self.assertEqual(out['permissionDecision'], 'ask')
        self.assertIn('otro proyecto', out['permissionDecisionReason'])
        out = self.send(self.OUTSIDER, self.web_dir, mode='bypassPermissions')
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertIn('AskUserQuestion', out['permissionDecisionReason'])
        self.assertIn('other-repo', out['permissionDecisionReason'])
        self.assertIn('deny-dialog', self.decisions())

    def test_a_sibling_subproject_of_another_repository_is_cross_project_from_each_scope(self):
        for cwd in (self.web_dir, self.mkt_dir, self.repo_path):
            with self.subTest(cwd=cwd):
                out = self.send(self.OUTSIDER, cwd, mode='default')
                self.assertEqual(out['permissionDecision'], 'ask')
                reverse = self.send(self.MKT_CLI, self.other, mode='default')
                self.assertEqual(reverse['permissionDecision'], 'ask')


COLD_LOCAL = 'local_aaaaaaaa-5555-4555-8555-555555555555'
COLD_CLI = 'aaaaaaaa-5555-4555-8555-555555555555'
DEAD_PID = 99999999


class ColdWakeTest(unittest.TestCase):
    """The cold-wake rule (design D8): a message to a local app session with no live process needs a grant in the
    ledger of the budget. Registry, app records, ledger and heavy-job are all synthetic and inside a temp dir."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cold-wake-gate-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for name in ('state', 'registry', 'app', 'switch', 'ledger', 'ask'):
            os.makedirs(os.path.join(self.tmp, name))
        self.proj = os.path.join(self.tmp, 'project-a')
        os.makedirs(self.proj)
        subprocess.run(['git', 'init', '-q', self.proj], check=True)
        self.proj = os.path.realpath(self.proj)
        self.heavy = os.path.join(self.tmp, 'heavy-job')
        with open(self.heavy, 'w') as fh:
            fh.write('#!/bin/sh\nexit 0\n')
        os.chmod(self.heavy, 0o755)
        self.budget(True)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def budget(self, enabled, **extra):
        """The `heavy-job` piece of the throwaway config."""
        config = self.path('toolkit-config')
        os.makedirs(config, exist_ok=True)
        with open(os.path.join(config, 'heavy-job.json'), 'w') as fh:
            json.dump({'wake_budget': dict({'enabled': enabled}, **extra)}, fh)

    def registry_row(self, name, session_id, host, pid):
        with open(self.path('registry', name + '.json'), 'w') as fh:
            json.dump({'pid': pid, 'sessionId': session_id, 'hostSessionId': host, 'cwd': self.proj, 'name': name}, fh)

    def cold_session(self, in_registry=True):
        """A local session with no live process: a registry row of a dead pid, or only the app's record."""
        if in_registry:
            self.registry_row('cold', COLD_CLI, COLD_LOCAL, DEAD_PID)
        else:
            folder = self.path('app', 'account', 'org')
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, COLD_LOCAL + '.json'), 'w') as fh:
                json.dump({'sessionId': COLD_LOCAL, 'cliSessionId': COLD_CLI, 'cwd': self.proj, 'title': 'cold one'}, fh)

    def grant(self, target, ago=120):
        path = self.path('ledger', 'wakes.json')
        data = {'grants': [{'target': target, 'source': 'manual', 'at': time.time() - ago}], 'refusals': []}
        with open(path, 'w') as fh:
            json.dump(data, fh)

    def send(self, to=COLD_LOCAL, tool=TOOL, transcript=None, mode='bypassPermissions'):
        payload = {'tool_name': tool, 'session_id': SENDER, 'cwd': self.proj, 'permission_mode': mode}
        payload['tool_input'] = {'to': to, 'message': 'sigue'} if tool == 'SendMessage' else \
            {'session_id': to, 'message': 'sigue'}
        if transcript:
            payload['transcript_path'] = transcript
        env = gate_env(self.tmp, CROSS_PROJECT_GATE_STATE=self.path('state'), CROSS_PROJECT_GATE_REGISTRY=self.path('registry'),
                       CROSS_PROJECT_GATE_APP_SESSIONS=self.path('app'), ACCOUNT_SWITCH_STATE=self.path('switch'),
                       CROSS_PROJECT_GATE_HEAVY_JOB=self.heavy, HEAVY_JOB_DIR=self.path('ledger'),
                       ASK_GATE_DIR=self.path('ask'), SUPERVISOR_SESSIONS_DIR=self.path('registry'))
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True,
                             env=env, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)['hookSpecificOutput'] if out.stdout.strip() else None

    def log(self):
        try:
            with open(self.path('state', 'decisions.log')) as fh:
                return fh.read()
        except OSError:
            return ''

    def test_an_ungranted_cold_wake_is_refused_and_names_the_ways_to_get_a_grant(self):
        self.cold_session()
        out = self.send()
        self.assertEqual(out['permissionDecision'], 'deny')
        reason = out['permissionDecisionReason']
        self.assertIn(f'heavy-job wake-admit --source manual --target {COLD_LOCAL}', reason)
        self.assertIn('account-switch mine', reason)
        self.assertIn('supervisor-lock wake-next', reason)
        self.assertIn('deny-cold-wake', self.log())

    def test_a_granted_cold_wake_passes_under_any_of_the_ids_of_the_session(self):
        self.cold_session()
        self.grant(COLD_LOCAL)
        self.assertIsNone(self.send())
        self.assertIn('allow-cold-wake-granted', self.log())
        self.grant(COLD_CLI)   # the grant under the CLI id, the message to the local id
        self.assertIsNone(self.send())

    def test_a_grant_older_than_grant_valid_min_is_no_grant(self):
        self.cold_session()
        self.budget(True, grant_valid_min=10)
        self.grant(COLD_LOCAL, ago=11 * 60)
        self.assertEqual(self.send()['permissionDecision'], 'deny')
        self.grant(COLD_LOCAL, ago=9 * 60)
        self.assertIsNone(self.send())

    def test_a_session_known_only_by_the_app_record_is_cold_too(self):
        self.cold_session(in_registry=False)
        out = self.send(to=COLD_CLI)
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertIn(f'--target {COLD_LOCAL}', out['permissionDecisionReason'])
        self.grant(COLD_LOCAL)
        self.assertIsNone(self.send(to=COLD_CLI))

    def test_a_warm_recipient_is_not_gated(self):
        self.registry_row('warm', COLD_CLI, COLD_LOCAL, os.getpid())
        self.assertIsNone(self.send())
        self.assertNotIn('cold-wake', self.log())

    def test_a_subagent_follow_up_is_not_gated_and_no_ledger_is_read(self):
        self.assertIsNone(self.send(to='researcher', tool='SendMessage'))
        self.assertNotIn('cold-wake', self.log())
        broken = self.path('ledger', 'wakes.json')
        with open(broken, 'w') as fh:
            fh.write('{not json')
        self.assertIsNone(self.send(to='researcher', tool='SendMessage'))

    def test_a_session_nothing_is_known_about_is_not_cold(self):
        out = self.send(to='bbbbbbbb-6666-4666-8666-666666666666')
        self.assertEqual(out['permissionDecision'], 'deny')   # the gate's own verdict: it cannot know its project
        self.assertNotIn('deny-cold-wake', self.log())
        self.assertIn('deny-dialog', self.log())

    def test_the_developers_own_turn_is_not_gated(self):
        self.cold_session()
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - 30))
        record = {'type': 'user', 'timestamp': stamp, 'origin': {'kind': 'human'},
                  'message': {'role': 'user', 'content': [{'type': 'text', 'text': 'despierta a esa sesión'}]}}
        transcript = self.path('transcript.jsonl')
        with open(transcript, 'w') as fh:
            fh.write(json.dumps(record) + '\n')
        self.assertIsNone(self.send(transcript=transcript))
        self.assertIn('allow-cold-wake-developer', self.log())
        stale = dict(record, timestamp=time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - 3 * 3600)))
        with open(transcript, 'w') as fh:
            fh.write(json.dumps(stale) + '\n')
        self.assertEqual(self.send(transcript=transcript)['permissionDecision'], 'deny')

    def test_budget_off_or_without_heavy_job_changes_nothing(self):
        self.cold_session()
        self.budget(False)
        self.assertIsNone(self.send())
        self.budget(True)
        os.remove(self.heavy)
        self.assertIsNone(self.send())
        self.assertNotIn('cold-wake', self.log())

    def test_without_the_piece_at_all_nothing_changes(self):
        self.cold_session()
        os.remove(self.path('toolkit-config', 'heavy-job.json'))
        self.assertIsNone(self.send())

    def test_an_error_inside_the_rule_lets_the_message_through_and_is_logged(self):
        self.cold_session()
        payload = {'tool_name': TOOL, 'session_id': SENDER, 'cwd': self.proj, 'permission_mode': 'bypassPermissions',
                   'tool_input': {'session_id': COLD_LOCAL, 'message': 'sigue'}}
        values = dict(gate_env(self.tmp, CROSS_PROJECT_GATE_STATE=self.path('state'),
                               CROSS_PROJECT_GATE_REGISTRY=self.path('registry'),
                               CROSS_PROJECT_GATE_APP_SESSIONS=self.path('app'), ACCOUNT_SWITCH_STATE=self.path('switch'),
                               CROSS_PROJECT_GATE_HEAVY_JOB=self.heavy, HEAVY_JOB_DIR=self.path('ledger')))
        with mock.patch.dict(os.environ, values):
            loader = importlib.machinery.SourceFileLoader('gate_for_cold_wake_error', HOOK)
            module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
            loader.exec_module(module)
            with mock.patch.object(module, 'cold_recipient', side_effect=RuntimeError('boom')), \
                    mock.patch('sys.stdin', io.StringIO(json.dumps(payload))), \
                    mock.patch('sys.stdout', new_callable=io.StringIO) as out:
                self.assertEqual(module._main(), 0)
        self.assertEqual(out.getvalue(), '', 'an allow writes nothing')
        self.assertIn('cold-wake-error', self.log())
        self.assertIn('RuntimeError', self.log())

    def test_an_unreadable_ledger_is_no_grant(self):
        self.cold_session()
        with open(self.path('ledger', 'wakes.json'), 'w') as fh:
            fh.write('{not json')
        self.assertEqual(self.send()['permissionDecision'], 'deny')

    def test_it_never_allows_what_the_other_checks_deny(self):
        other = os.path.join(self.tmp, 'project-b')
        os.makedirs(other)
        subprocess.run(['git', 'init', '-q', other], check=True)
        with open(self.path('registry', 'other.json'), 'w') as fh:
            json.dump({'pid': DEAD_PID, 'sessionId': COLD_CLI, 'hostSessionId': COLD_LOCAL, 'cwd': os.path.realpath(other),
                       'name': 'other'}, fh)
        self.grant(COLD_LOCAL)   # even with a grant, the cross-project verdict stands
        out = self.send()
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertIn('otro proyecto', out['permissionDecisionReason'])
        self.assertNotIn('cold-wake', self.log())


class ResumeApprovalGateTest(unittest.TestCase):
    """The approval step of the gate (change resume-cost-approval, 6.1): a message that would wake a stopped local
    session at a cost nobody approved is refused. The ledger is a stand-in that answers what the test says (the real
    one has its own tests); registry, app records and config are synthetic and inside a temp dir."""
    setUp_cold = ColdWakeTest.setUp
    path = ColdWakeTest.path
    registry_row = ColdWakeTest.registry_row
    cold_session = ColdWakeTest.cold_session
    log = ColdWakeTest.log
    grant = ColdWakeTest.grant

    def setUp(self):
        from scripts.toolkit.tests.pieces._fake_approval import FakeApproval
        self.setUp_cold()
        self.budget(False)   # only the approval is on
        self.fake = FakeApproval(self.tmp)
        self.piece(True)
        self.questions_batch = None

    def piece(self, enabled):
        config = self.path('toolkit-config')
        with open(os.path.join(config, 'resume-approval.json'), 'w') as fh:
            json.dump({'enabled': enabled}, fh)

    def budget(self, enabled, **extra):
        ColdWakeTest.budget(self, enabled, **extra)

    def send(self, to=COLD_LOCAL, text='sigue', transcript=None, command=None, extra_env=None):
        payload = {'tool_name': TOOL, 'session_id': SENDER, 'cwd': self.proj, 'permission_mode': 'bypassPermissions',
                   'tool_input': {'session_id': to, 'message': text}}
        if transcript:
            payload['transcript_path'] = transcript
        env = gate_env(self.tmp, CROSS_PROJECT_GATE_STATE=self.path('state'), CROSS_PROJECT_GATE_REGISTRY=self.path('registry'),
                       CROSS_PROJECT_GATE_APP_SESSIONS=self.path('app'), ACCOUNT_SWITCH_STATE=self.path('switch'),
                       CROSS_PROJECT_GATE_HEAVY_JOB=self.heavy, HEAVY_JOB_DIR=self.path('ledger'),
                       ASK_GATE_DIR=self.path('ask'), SUPERVISOR_SESSIONS_DIR=self.path('registry'),
                       RESUME_APPROVAL_STATE=self.path('approval-state'), SUPERVISOR_NOTIFY=self.path('notify'),
                       SUPERVISOR_RESUME_APPROVAL=command or self.fake.path, **(extra_env or {}))
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True,
                             env=env, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)['hookSpecificOutput'] if out.stdout.strip() else None

    def human_turn(self):
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - 30))
        record = {'type': 'user', 'timestamp': stamp, 'origin': {'kind': 'human'},
                  'message': {'role': 'user', 'content': [{'type': 'text', 'text': 'despierta a esa sesión'}]}}
        transcript = self.path('transcript.jsonl')
        with open(transcript, 'w') as fh:
            fh.write(json.dumps(record) + '\n')
        return transcript

    def test_a_relayed_recipient_is_refused_by_name_and_only_for_that_send(self):
        self.cold_session()
        state = self.path('approval-state')
        os.makedirs(state, exist_ok=True)
        with open(os.path.join(state, 'handoffs.json'), 'w') as fh:
            json.dump({'n': {'old': COLD_LOCAL, 'cli': 'cli-cold', 'to': 'local_new', 'expires': 0}}, fh)
        out = self.send()
        self.assertEqual('deny', out['permissionDecision'])
        reason = out['permissionDecisionReason']
        self.assertRegex(reason, r'la destinataria «[^»]+»')
        self.assertIn('tus mensajes a las demás siguen saliendo', reason)
        self.assertIn('lo recibe al acabar su turno', reason)

    def test_a_cheap_wake_of_a_stopped_session_goes_and_asks_as_a_spending_waker(self):
        self.cold_session()
        self.assertIsNone(self.send())
        calls = [c['args'] for c in self.fake.admits()]
        self.assertEqual(2, len(calls), 'one ask that only looks, and the one that spends it at the end')
        self.assertIn('--peek', calls[0])
        call = calls[-1]
        self.assertEqual('gate', call[call.index('--source') + 1])
        self.assertNotIn('--peek', call)
        self.assertEqual(COLD_LOCAL, call[call.index('--target') + 1])
        self.assertIn('allow-resume-granted', self.log())

    def test_an_approval_is_not_used_up_by_a_send_the_cold_wake_rule_then_refuses(self):
        self.budget(True)   # the memory budget is on too, and nobody gave this session a grant
        self.cold_session()
        out = self.send()
        self.assertEqual('deny', out['permissionDecision'])
        self.assertIn('wake-admit', out['permissionDecisionReason'])   # refused by the budget, not by the approval
        calls = [c['args'] for c in self.fake.admits()]
        self.assertEqual(1, len(calls))
        self.assertIn('--peek', calls[0])   # only looked: his yes is still there for the retry
        self.assertNotIn('allow-resume-granted', self.log())
        self.grant(COLD_LOCAL)              # the budget grants it; the same send is repeated
        self.assertIsNone(self.send())
        calls = [c['args'] for c in self.fake.admits()]
        self.assertEqual(['--peek' in c for c in calls], [True, True, False])
        self.assertIn('allow-resume-granted', self.log())

    def test_a_wake_waiting_for_approval_is_refused_by_the_approval_before_the_budget_is_looked_at(self):
        self.budget(True)
        self.cold_session()
        self.fake.verdicts({COLD_LOCAL: ['WAIT approval', '400 000 tokens']})
        out = self.send()
        self.assertEqual('deny', out['permissionDecision'])
        self.assertIn('está esperando su decisión en', out['permissionDecisionReason'])
        self.assertNotIn('wake-admit', out['permissionDecisionReason'])   # one reason, and a true one

    def test_an_expensive_wake_is_refused_with_its_figure_and_where_it_is_decided(self):
        self.cold_session()
        self.fake.verdicts({COLD_LOCAL: ['WAIT approval', '400 000 tokens']})
        out = self.send()
        self.assertEqual('deny', out['permissionDecision'])
        reason = out['permissionDecisionReason']
        self.assertIn('está esperando su decisión en', reason)
        self.assertIn('No repitas el envío ni preguntes al desarrollador', reason)
        self.assertIn('deny-resume-approval', self.log())

    def test_the_refusal_names_the_figure_the_batch_and_the_questions_session(self):
        self.cold_session()
        self.fake.verdicts({COLD_LOCAL: ['WAIT approval', 'tokens', {'tokens': 400000, 'pct': 8.4, 'project': 'proj'}]})
        state = self.path('approval-state')
        os.makedirs(state, exist_ok=True)
        with open(os.path.join(state, 'batches.json'), 'w') as fh:
            json.dump({'b7': {'id': 'b7', 'status': 'open', 'project': 'proj', 'targets': [COLD_LOCAL]}}, fh)
        reason = self.send()['permissionDecisionReason']
        self.assertIn('400.000 tokens', reason)
        self.assertIn('8 % del límite', reason)
        self.assertIn('en el lote b7', reason)
        self.assertIn('proj', reason.split('esperando su decisión en')[1])   # the questions session of that project

    def test_a_refused_wake_says_so(self):
        self.cold_session()
        self.fake.verdicts({COLD_LOCAL: ['DENIED', 'denied']})
        out = self.send()
        self.assertEqual('deny', out['permissionDecision'])
        self.assertIn('ya la rechazó', out['permissionDecisionReason'])

    def test_an_approved_wake_goes_once_and_the_second_send_is_refused(self):
        self.cold_session()
        self.fake.verdicts({COLD_LOCAL: ['GRANT', 'approved']})   # the ledger spends his yes on this ask
        self.assertIsNone(self.send())
        self.fake.verdicts({COLD_LOCAL: ['WAIT approval', 'spent']})   # one yes, one wake
        self.assertEqual('deny', self.send()['permissionDecision'])

    def test_the_developers_own_turn_is_not_asked(self):
        self.cold_session()
        self.fake.verdicts({COLD_LOCAL: ['WAIT approval', 'tokens']})
        self.assertIsNone(self.send(transcript=self.human_turn()))
        self.assertIn('allow-resume-developer', self.log())
        self.assertEqual([], self.fake.calls())

    def test_the_batch_wake_is_read_inside_every_real_form_of_a_received_notice(self):
        from scripts.toolkit.tests.pieces import message_frames as MF
        self.cold_session()
        self.fake.verdicts({COLD_LOCAL: ['WAIT approval', 'tokens']})
        state = self.path('approval-state')
        os.makedirs(state, exist_ok=True)
        with open(os.path.join(state, 'batches.json'), 'w') as fh:
            json.dump({'b1': {'id': 'b1', 'status': 'open', 'project': 'proj',
                              'questions_sessions': [{'local': COLD_LOCAL, 'cli': COLD_CLI}], 'targets': []}}, fh)
        wake = '[reanudación] Hay una decisión pendiente en el lote b1.'
        for label, prompt in MF.real_forms(wake).items():
            self.assertIsNone(self.send(text=prompt), label)
        self.assertEqual([], self.fake.calls(), 'the batch wake never asked the ledger')
        # a frame that is not exactly one message, or other text inside it, is an ordinary wake
        for label, prompt in MF.forgeries(wake).items():
            out = self.send(text=prompt)
            if out is None:   # allowed only when what the reader finds inside still is the batch wake
                import session_message
                self.assertTrue((session_message.unframed(prompt) or '').startswith('[reanudación]'), label)
        out = self.send(text=MF.bare('sigue con lo tuyo'))
        self.assertEqual('deny', out['permissionDecision'])

    def test_the_batch_wake_of_a_questions_session_passes_without_asking(self):
        self.cold_session()
        self.fake.verdicts({COLD_LOCAL: ['WAIT approval', 'tokens']})
        state = self.path('approval-state')
        os.makedirs(state, exist_ok=True)
        with open(os.path.join(state, 'batches.json'), 'w') as fh:
            json.dump({'b1': {'id': 'b1', 'status': 'open', 'project': 'proj',
                              'questions_sessions': [{'local': COLD_LOCAL, 'cli': COLD_CLI}], 'targets': []}}, fh)
        self.assertIsNone(self.send(text='[reanudación] Hay una decisión pendiente en el lote b1.'))
        self.assertIn('allow-resume-questions', self.log())
        self.assertEqual([], self.fake.calls())
        # the same text to a session that is not that batch's questions session is an ordinary wake
        other = 'local_bbbbbbbb-6666-4666-8666-666666666666'
        self.registry_row('other', 'bbbbbbbb-6666-4666-8666-666666666666', other, DEAD_PID)
        self.fake.verdicts({other: ['WAIT approval', 'tokens']})
        out = self.send(to=other, text='[reanudación] Hay una decisión pendiente en el lote b1.')
        self.assertEqual('deny', out['permissionDecision'])

    def test_the_skill_reload_notice_asks_as_a_skill_reload(self):
        self.cold_session()
        self.send(text='[recarga de skill] relee la skill')
        call = self.fake.admits()[0]['args']
        self.assertEqual('skill-reload', call[call.index('--source') + 1])

    def test_a_broken_ledger_refuses_and_warns_the_desktop_once_an_hour(self):
        self.cold_session()
        broken = self.path('broken-approval')
        with open(broken, 'w') as fh:
            fh.write('#!/bin/sh\necho not json\nexit 0\n')
        os.chmod(broken, 0o755)
        notify = self.path('notify')
        with open(notify, 'w') as fh:
            fh.write(f'#!/bin/sh\necho "$@" >> {self.path("notified")}\n')
        os.chmod(notify, 0o755)
        out = self.send(command=broken)
        self.assertEqual('deny', out['permissionDecision'])
        self.assertIn('no se ha podido leer la aprobación', out['permissionDecisionReason'])
        self.send(command=broken)
        with open(self.path('notified')) as fh:
            self.assertEqual(1, len(fh.read().splitlines()))   # the second refusal does not notify again within the hour
        stamp = os.path.join(self.path('approval-state'), 'gate-error-notified')
        os.utime(stamp, (time.time() - 3700,) * 2)
        self.send(command=broken)
        with open(self.path('notified')) as fh:
            self.assertEqual(2, len(fh.read().splitlines()), 'an hour later it says it again')

    def test_the_piece_off_or_missing_changes_nothing(self):
        self.cold_session()
        self.fake.verdicts({COLD_LOCAL: ['WAIT approval', 'tokens']})
        self.piece(False)
        self.assertIsNone(self.send())
        self.piece(True)
        self.assertIsNone(self.send(command='off'))
        self.assertIsNone(self.send(command=self.path('no-such-command')))
        self.assertEqual([], self.fake.calls())

    def test_a_session_with_a_process_that_is_working_is_not_stopped(self):
        self.registry_row('warm', COLD_CLI, COLD_LOCAL, os.getpid())
        self.fake.verdicts({COLD_LOCAL: ['WAIT approval', 'tokens']})
        self.assertIsNone(self.send())
        self.assertEqual([], self.fake.calls())

    def test_a_subagent_follow_up_is_never_asked(self):
        payload = {'tool_name': 'SendMessage', 'session_id': SENDER, 'cwd': self.proj, 'permission_mode': 'bypassPermissions',
                   'tool_input': {'to': 'researcher', 'message': 'sigue'}}
        env = gate_env(self.tmp, CROSS_PROJECT_GATE_STATE=self.path('state'), CROSS_PROJECT_GATE_REGISTRY=self.path('registry'),
                       CROSS_PROJECT_GATE_APP_SESSIONS=self.path('app'), ACCOUNT_SWITCH_STATE=self.path('switch'),
                       SUPERVISOR_RESUME_APPROVAL=self.fake.path)
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True, env=env,
                             timeout=60)
        self.assertEqual('', out.stdout.strip())
        self.assertEqual([], self.fake.calls())



if __name__ == '__main__':
    unittest.main()
