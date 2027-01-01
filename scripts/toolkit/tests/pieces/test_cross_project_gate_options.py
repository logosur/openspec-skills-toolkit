"""The two optional exceptions of global/hooks/cross-project-message-gate (change message-gate-dialog-presence).

`prior_approval_min` lets a yes the developer gave BEFORE the denial open one send; `free_message_projects` lets the
sessions of a declared project write to any session. Both are off in the shipped config, and with the defaults the
gate must behave exactly as it did: the first group of tests pins that. Every path lives in a temp dir (HOME
included), the projects are temp git repos, and each test writes the config piece it needs.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_cross_project_message_gate import switch_notice

HOOK = str(REPO_ROOT / 'global/hooks/cross-project-message-gate')
TOOL = 'mcp__ccd_session_mgmt__send_message'
SENDER = 'cccccccc-1111-4111-8111-111111111111'
TARGET = 'eeeeeeee-3333-4333-8333-333333333333'
ELSEWHERE = 'ffffffff-4444-4444-8444-444444444444'
UNKNOWN = 'aaaaaaaa-5555-4555-8555-555555555555'
MARKER = '[cambio de cuenta] Sigue donde lo dejaste.'
RESUME = '[reanudar proyecto] Sigue.'
YES = 'Sí, enviar a project-b'   # the exact option the denial prints
GIT = ['git', '-c', 'user.name=t', '-c', 'user.email=t@t']


class GateBase(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='gate-options-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.mkdir('home')
        self.state = self.mkdir('state')
        self.registry = self.mkdir('registry')
        self.app = self.mkdir('app')
        self.switch = self.mkdir('switch')
        self.config = self.mkdir('config')
        self.sender_repo = self.repo('project-a')
        self.target_repo = self.repo('project-b')
        self.other_repo = self.repo('project-c')
        self.row('target', TARGET, self.target_repo)
        self.row('elsewhere', ELSEWHERE, self.other_repo)
        self.counter = 0

    def mkdir(self, name):
        path = os.path.join(self.tmp, name)
        os.makedirs(path, exist_ok=True)
        return path

    def repo(self, name, parent=None):
        path = os.path.join(parent or self.tmp, name)
        os.makedirs(path)
        subprocess.run(['git', 'init', '-q', path], check=True)
        subprocess.run(GIT + ['commit', '-q', '--allow-empty', '-m', 'i'], cwd=path, check=True, capture_output=True)
        return os.path.realpath(path)

    def row(self, name, session_id, cwd):
        with open(os.path.join(self.registry, f'{name}.json'), 'w') as fh:
            json.dump({'pid': os.getpid(), 'sessionId': session_id, 'cwd': cwd, 'name': name}, fh)

    def options(self, **values):
        """Write the config piece: every exception on (as the other gate tests do) plus the options under test."""
        values.setdefault('message_exceptions', ['account_switch', 'project_resume', 'skill_reload', 'supervisor_revive'])
        raw = values.pop('_raw', None)
        with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
            fh.write(raw if raw is not None else json.dumps(values))

    def env(self):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(('CROSS_PROJECT_GATE_', 'ACCOUNT_SWITCH_', 'SUPERVISOR_LOCK_'))}
        env.update(HOME=self.home, CLAUDE_TOOLKIT_CONFIG_DIR=self.config, PROJECT_PAUSE_BIN=os.path.join(self.tmp, 'none'),
                   CROSS_PROJECT_GATE_STATE=self.state, CROSS_PROJECT_GATE_REGISTRY=self.registry,
                   CROSS_PROJECT_GATE_APP_SESSIONS=self.app, ACCOUNT_SWITCH_STATE=self.switch,
                   ACCOUNT_SWITCH_PROJECTS=self.mkdir('projects'))
        return env

    def send(self, to=TARGET, transcript='', cwd=None, proc_cwd=None, mode='bypassPermissions', sid=SENDER, text='hola'):
        payload = {'tool_name': TOOL, 'session_id': sid, 'cwd': cwd or self.sender_repo, 'permission_mode': mode,
                   'transcript_path': transcript, 'tool_input': {'session_id': to, 'message': text}}
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True,
                             env=self.env(), timeout=30, cwd=proc_cwd or self.tmp)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)['hookSpecificOutput'] if out.stdout.strip() else None

    def actions(self):
        try:
            with open(os.path.join(self.state, 'decisions.log')) as fh:
                return [ln.split('\t')[2] for ln in fh.read().splitlines()]
        except OSError:
            return []

    def state_of(self, sid=SENDER):
        try:
            with open(os.path.join(self.state, f'{sid}.json')) as fh:
                return json.load(fh)
        except OSError:
            return {}

    def write_state(self, state, sid=SENDER):
        with open(os.path.join(self.state, f'{sid}.json'), 'w') as fh:
            json.dump(state, fh)

    def assertDenied(self, out):
        self.assertIsNotNone(out)
        self.assertEqual(out['permissionDecision'], 'deny')

    # --- transcripts -------------------------------------------------------------------------------------------
    @staticmethod
    def stamp(ago_min):
        return datetime.fromtimestamp(time.time() - ago_min * 60, timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')

    def question(self, text='¿Envío el aviso a la sesión del proyecto project-b?', header='Aviso', options=None, yes=YES):
        return {'question': text, 'header': header, 'multiSelect': False,
                'options': options or [{'label': yes, 'description': 'Se manda ahora.'},
                                       {'label': 'No', 'description': 'No se manda.'}]}

    def dialog(self, answered_ago=2, answer=YES, tid='toolu_a1', error=False, question=None, parsed=True, gap=0.5):
        """The two transcript records of an AskUserQuestion: the call and its result."""
        question = question or self.question()
        use = {'type': 'assistant', 'timestamp': self.stamp(answered_ago + gap),
               'message': {'role': 'assistant', 'content': [
                   {'type': 'tool_use', 'id': tid, 'name': 'AskUserQuestion', 'input': {'questions': [question]}}]}}
        item = {'type': 'tool_result', 'tool_use_id': tid, 'content': f'User has answered: "{answer}"'}
        if error:
            item['is_error'] = True
        result = {'type': 'user', 'timestamp': self.stamp(answered_ago), 'message': {'role': 'user', 'content': [item]}}
        if parsed and not error:
            result['toolUseResult'] = {'questions': [question], 'answers': {question['question']: answer}}
        return [use, result]

    def transcript(self, *records):
        self.counter += 1
        path = os.path.join(self.tmp, f'sender-{self.counter}.jsonl')
        with open(path, 'w') as fh:
            for rec in records:
                fh.write(json.dumps(rec, separators=(',', ':')) + '\n')
        return path

    def prior(self, **kw):
        """A transcript holding one answered dialog (see `dialog`)."""
        return self.transcript(*self.dialog(**kw))

    def age_approval(self, to=TARGET):
        """Make the approval window of this recipient run out, without waiting for it."""
        state = self.state_of()
        state['approved'] = {to: time.time() - 600}
        self.write_state(state)


class DefaultsTest(GateBase):
    """With the shipped defaults the gate is what it was: nothing of the new options is reachable."""

    def test_a_prior_answered_dialog_naming_the_project_does_not_allow(self):
        for config in ({}, {'prior_approval_min': 0}, {'_raw': '{not json'}):
            with self.subTest(config=config):
                self.options(**config)
                self.assertDenied(self.send(transcript=self.prior()))
        self.assertNotIn('allow-prior-dialog', self.actions())
        self.assertNotIn('consumed', self.state_of())

    def test_a_sender_of_the_project_is_not_free_with_an_empty_list(self):
        for config in ({}, {'free_message_projects': []}):
            with self.subTest(config=config):
                self.options(**config)
                self.assertDenied(self.send())
        self.assertNotIn('allow-free-project', self.actions())

    def test_a_wrongly_typed_config_allows_nothing(self):
        for value in ('abc', 7, {'x': 1}, [1], ['  '], None):
            with self.subTest(value=value):
                self.options(free_message_projects=value, prior_approval_min='ten')
                self.assertDenied(self.send(transcript=self.prior()))
        self.assertEqual([a for a in self.actions() if a.startswith('allow')], [])

    def test_deny_then_dialog_then_allow_is_unchanged_and_leaves_no_trace_of_the_new_state(self):
        """The dialog that opened the send is spent with the defaults too; nothing else of the options is written."""
        self.options()
        first = self.send()
        self.assertDenied(first)
        self.assertIn(f'«{YES}»', first['permissionDecisionReason'])
        self.assertNotIn('diálogo de esta sesión en los últimos', first['permissionDecisionReason'])
        self.assertNotIn('una sola vez', first['permissionDecisionReason'])
        time.sleep(1.1)   # the dialog must start after the denial, to the second
        path = self.prior(answered_ago=0, gap=0)
        self.assertIsNone(self.send(transcript=path))
        self.assertIsNone(self.send(transcript=path))   # the second firing of the same send
        self.assertEqual(self.actions(), ['deny-dialog', 'allow-after-dialog', 'allow-approved-window'])
        self.assertEqual(list(self.state_of()['consumed']), ['toolu_a1'])
        self.assertEqual(sorted(self.state_of()), ['approved', 'called', 'consumed', 'pending'])   # no `set_aside`

    def retry_after(self, *records, **kw):
        """A denied send, then dialogs opened after the denial, then the retry."""
        self.options()
        self.assertDenied(self.send())
        time.sleep(1.1)
        return self.send(transcript=self.transcript(*records) if records else self.prior(answered_ago=0, gap=0, **kw))

    def test_a_no_after_the_denial_does_not_open_the_send(self):
        for answer in ('No', 'No, déjalo', 'Mejor no', 'Ahora no', 'Cancelar', '', 'Nunca', 'Prefiero que no', 'Rechazar',
                       'Enviar más tarde', 'Solo anotarlo en la cola', 'Sí', 'Sí, envíalo', 'Sí, enviar a project-c',
                       YES + ', pero cambia el final', f'{YES}, No'):
            with self.subTest(answer=answer):
                out = self.retry_after(answer=answer)
                self.assertDenied(out)
                self.assertNotIn('allow-after-dialog', self.actions())
        self.assertIn('deny-after-no', self.actions())

    def test_after_a_no_the_text_does_not_send_the_session_to_another_dialog(self):
        out = self.retry_after(answer='No')
        self.assertIn('su respuesta no es un sí', out['permissionDecisionReason'])
        self.assertNotIn('pregúntaselo', out['permissionDecisionReason'])
        self.assertEqual(self.actions(), ['deny-dialog', 'deny-after-no'])   # no entry that opens the ask gate again

    def test_a_dialog_about_something_else_after_the_denial_does_not_open_the_send(self):
        out = self.retry_after(question=self.question('¿Qué color prefieres para la portada?', yes='Sí, el azul'), answer='Sí, el azul')
        self.assertDenied(out)
        self.assertEqual(self.actions(), ['deny-dialog', 'deny-dialog'])

        self.assertIn(f'no ofrecía la opción «{YES}»', out['permissionDecisionReason'])

    def test_a_yes_to_another_question_that_names_the_project_does_not_open_the_send(self):
        for text in ('¿Borro la rama vieja de project-b?', '¿Cancelo el envío a project-b?', '¿Lo envío a project-b?'):
            for yes in ('Sí', 'Sí, envíalo', 'Enviar a project-b', 'sí, enviar a project-b', YES + ' (Recomendado)'):
                with self.subTest(text=text, yes=yes):
                    self.assertDenied(self.retry_after(question=self.question(text, yes=yes), answer=yes))
        which = self.question('¿A quién se lo envío, a project-b o a project-c?', options=[
            {'label': 'project-b', 'description': ''}, {'label': 'project-c', 'description': ''}])
        self.assertDenied(self.retry_after(question=which, answer='project-c'))
        self.assertNotIn('allow-after-dialog', self.actions())

    def test_the_exact_words_typed_by_hand_are_not_the_option(self):
        self.assertDenied(self.retry_after(question=self.question(yes='Sí'), answer=YES))

    def test_a_no_in_a_dialog_without_the_option_is_not_asked_again(self):
        out = self.retry_after(question=self.question(yes='Sí'), answer='No')
        self.assertDenied(out)
        self.assertEqual(self.actions()[-1], 'deny-after-no')
        self.assertIn(f'«{YES}»', out['permissionDecisionReason'])   # in case he was answering something else

    def test_a_session_title_is_not_a_name(self):
        self.row('Tests', UNKNOWN, '')
        os.remove(os.path.join(self.registry, 'Tests.json'))
        with open(os.path.join(self.app, 'local_x.json'), 'w') as fh:
            json.dump({'sessionId': f'local_{UNKNOWN}', 'cliSessionId': UNKNOWN, 'title': 'Tests'}, fh)
        self.options()
        name = f'la sesión local_{UNKNOWN}'
        self.assertIn(f'«Sí, enviar a {name}»', self.send(to=f'local_{UNKNOWN}')['permissionDecisionReason'])
        time.sleep(1.1)
        for question, answer in ((self.question('¿Lanzo los tests?', yes='Sí'), 'Sí'),
                                 (self.question('¿Lo envío?', yes='Sí, enviar a Tests'), 'Sí, enviar a Tests')):
            self.assertDenied(self.send(to=f'local_{UNKNOWN}', transcript=self.prior(
                answered_ago=0, gap=0, question=question, answer=answer)))
        time.sleep(1.1)
        yes = f'Sí, enviar a {name}'
        self.assertIsNone(self.send(to=f'local_{UNKNOWN}', transcript=self.prior(
            answered_ago=0, gap=0, question=self.question('¿Lo envío?', yes=yes), answer=yes)))

    def test_a_removed_worktree_is_named_by_its_project(self):
        yes = 'Sí, enviar a project-d'
        for cwd in ('worktrees/project-d/worktree-x-20260101', 'project-d/.claude/worktrees/worktree-x-20260101'):
            for answer, passes in ((yes, True), ('No', False)):
                with self.subTest(cwd=cwd, answer=answer):
                    self.row('target', TARGET, os.path.join(self.tmp, cwd))
                    self.write_state({})
                    out = self.retry_after(question=self.question('¿Lo envío?', yes=yes), answer=answer)
                    self.assertIsNone(out) if passes else self.assertDenied(out)

    def test_one_yes_opens_one_recipient(self):
        second = 'bbbbbbbb-6666-4666-8666-666666666666'
        self.row('second', second, self.target_repo)
        self.options()
        self.assertIn(f'«{YES}»', self.send()['permissionDecisionReason'])
        own = f'{YES} ({second})'   # the name is taken: this recipient gets its own
        self.assertIn(f'«{own}»', self.send(to=second)['permissionDecisionReason'])
        time.sleep(1.1)
        path = self.prior(answered_ago=0, gap=0)
        self.assertDenied(self.send(to=second, transcript=path))   # it does not open the other one, whoever goes first
        self.assertIsNone(self.send(transcript=path))
        self.assertDenied(self.send(to=second, transcript=path))
        time.sleep(1.1)
        self.assertIsNone(self.send(to=second, transcript=self.prior(
            answered_ago=0, gap=0, tid='toolu_a2', question=self.question(yes=own), answer=own)))

    def test_a_dialog_with_an_option_for_each_recipient_opens_only_the_first(self):
        self.options()
        self.assertDenied(self.send())
        self.assertDenied(self.send(to=ELSEWHERE))
        time.sleep(1.1)
        one, two = self.question('¿A project-b?'), self.question('¿A project-c?', yes='Sí, enviar a project-c')
        records = self.dialog(answered_ago=0, gap=0, question=one)
        records[0]['message']['content'][0]['input']['questions'] = [one, two]
        records[1]['toolUseResult']['answers'][two['question']] = 'Sí, enviar a project-c'
        path = self.transcript(*records)
        self.assertIsNone(self.send(transcript=path))
        out = self.send(to=ELSEWHERE, transcript=path)
        self.assertDenied(out)
        self.assertIn('ya se ha usado en otro envío', out['permissionDecisionReason'])

    def test_an_answer_that_cannot_be_read_does_not_open_the_send(self):
        self.assertDenied(self.retry_after(parsed=False))
        self.assertEqual(self.actions(), ['deny-dialog', 'deny-dialog'])

    def test_the_newest_answer_about_the_recipient_decides_after_a_denial(self):
        self.options()
        self.assertDenied(self.send())
        time.sleep(1.1)
        no = self.dialog(answered_ago=0, gap=0, answer='No', tid='toolu_no')
        yes = self.dialog(answered_ago=0, gap=0, tid='toolu_yes')
        self.assertDenied(self.send(transcript=self.transcript(*yes, *no)))
        self.assertEqual(self.actions()[-1], 'deny-after-no')
        self.assertIsNone(self.send(transcript=self.transcript(*no, *yes)))

    def test_a_no_that_names_only_the_session_title_outweighs_an_older_yes(self):
        self.options(prior_approval_min=0)
        self.assertDenied(self.send())
        time.sleep(1.1)
        old_yes = self.dialog(answered_ago=600, gap=5, tid='toolu_old')
        no = self.dialog(answered_ago=0, gap=0, question=self.question(f'¿Se lo envío a {TARGET}?', yes='Sí'), answer='No', tid='toolu_no')
        self.options(prior_approval_min=60)
        self.assertDenied(self.send(transcript=self.transcript(*old_yes, *no)))
        self.assertIn('deny-after-no', self.actions())

    def test_a_newer_answer_that_names_it_without_the_option_outweighs_the_yes(self):
        for answer in ('Ni hablar', 'Sí', 'No'):
            for newest, check in (('other', self.assertDenied), ('yes', self.assertIsNone)):
                with self.subTest(answer=answer, newest=newest):
                    self.write_state({})     # each one after its own denial: a new denial leaves older dialogs behind
                    self.options()
                    self.assertDenied(self.send())
                    time.sleep(1.1)
                    yes = self.dialog(answered_ago=0, gap=0, tid='toolu_yes')
                    other = self.dialog(answered_ago=0, gap=0, tid='toolu_other', answer=answer,
                                        question=self.question('¿Lo mando a project-b?', yes='Sí'))
                    check(self.send(transcript=self.transcript(*(yes + other if newest == 'other' else other + yes))))

    def test_a_yes_to_another_recipient_of_the_project_does_not_close_this_one(self):
        second = 'bbbbbbbb-6666-4666-8666-666666666666'
        self.row('second', second, self.target_repo)
        self.options()
        self.assertDenied(self.send()), self.assertDenied(self.send(to=second))
        time.sleep(1.1)
        own = f'{YES} ({second})'
        path = self.transcript(*self.dialog(answered_ago=0, gap=0), *self.dialog(
            answered_ago=0, gap=0, tid='toolu_a2', question=self.question(yes=own), answer=own))
        self.assertIsNone(self.send(transcript=path))
        self.assertIsNone(self.send(to=second, transcript=path))

    def test_outside_bypass_a_no_still_ends_in_the_approval_card(self):
        self.options()
        self.assertDenied(self.send())
        time.sleep(1.1)
        out = self.send(transcript=self.prior(answered_ago=0, gap=0, answer='No'), mode='default')
        self.assertEqual(out['permissionDecision'], 'ask')


class PriorApprovalTest(GateBase):
    def setUp(self):
        super().setUp()
        self.options(prior_approval_min=10)

    def test_a_prior_answered_dialog_naming_the_recipients_project_allows(self):
        self.assertIsNone(self.send(transcript=self.prior()))
        self.assertEqual(self.actions(), ['allow-prior-dialog'])
        self.assertIn('toolu_a1', self.state_of()['consumed'])
        self.assertIn(TARGET, self.state_of()['approved'])

    def test_the_second_firing_of_the_hook_for_the_same_send_passes_inside_the_window(self):
        path = self.prior()
        self.assertIsNone(self.send(transcript=path))
        self.assertIsNone(self.send(transcript=path))
        self.assertEqual(self.actions(), ['allow-prior-dialog', 'allow-approved-window'])

    def test_the_dialog_is_not_accepted_again_once_the_window_ran_out(self):
        path = self.prior()
        self.assertIsNone(self.send(transcript=path))
        self.age_approval()
        out = self.send(transcript=path)
        self.assertDenied(out)
        self.assertEqual(self.actions(), ['allow-prior-dialog', 'deny-dialog'])

    def test_one_dialog_authorises_one_recipient(self):
        """A second session of the same project is a second recipient: it needs its own yes."""
        second = 'bbbbbbbb-6666-4666-8666-666666666666'
        self.row('second', second, self.target_repo)
        path = self.prior()
        self.assertIsNone(self.send(transcript=path))
        self.assertDenied(self.send(to=second, transcript=path))

    def test_a_dialog_about_another_project_does_not_open_this_recipient(self):
        yes = 'Sí, enviar a project-c'
        other = self.prior(question=self.question('¿Envío el aviso a project-c?', yes=yes), answer=yes)
        self.assertDenied(self.send(transcript=other))
        self.assertDenied(self.send(to=ELSEWHERE, transcript=self.prior()))   # project-b's yes does not open project-c

    def test_a_dialog_older_than_the_window_does_not_allow(self):
        self.assertDenied(self.send(transcript=self.prior(answered_ago=11)))
        self.assertIsNone(self.send(transcript=self.prior(answered_ago=9)))

    def test_the_age_counts_from_the_answer_not_from_the_question(self):
        # asked 40 minutes ago, answered 2 minutes ago: the yes is 2 minutes old
        records = self.dialog(answered_ago=2)
        records[0]['timestamp'] = self.stamp(40)
        self.assertIsNone(self.send(transcript=self.transcript(*records)))

    def test_a_dialog_that_does_not_name_the_project_or_the_recipient_does_not_allow(self):
        for yes in ('Sí, envíalo', 'Sí', 'Sí, enviar'):
            with self.subTest(yes=yes):
                generic = self.question('¿Envío el aviso que acabamos de redactar?', yes=yes)
                self.assertDenied(self.send(transcript=self.prior(question=generic, answer=yes)))

    def test_the_name_must_be_a_whole_token(self):
        near = ('myproject-b', 'my-project-b', 'project-bis', 'project-b2', 'project_b')
        for name in near:
            with self.subTest(name=name):
                text = f'¿Envío el aviso al proyecto {name}?'
                for yes in (f'Sí, enviar a {name}', 'Sí, envíalo'):
                    self.assertDenied(self.send(transcript=self.prior(question=self.question(text, yes=yes), answer=yes)))
                # and a refusal about the other project takes nothing from this one
                self.write_state({})
                no = self.dialog(answered_ago=1, answer='No', tid='toolu_no', question=self.question(text, yes='Sí'))
                self.assertIsNone(self.send(transcript=self.transcript(*self.dialog(answered_ago=5), *no)))
                self.write_state({})
        for text in ('¿Envío el aviso al proyecto Project-B?', '¿Envío el aviso (project-b)?', 'Aviso a project-b.'):
            with self.subTest(text=text):
                self.write_state({})
                self.assertIsNone(self.send(transcript=self.prior(question=self.question(text), tid='toolu_' + str(len(text)))))

    def test_the_name_may_appear_in_the_header_or_an_option(self):
        in_option = self.question('¿Lo envío?')
        self.assertIsNone(self.send(transcript=self.prior(question=in_option)))
        self.write_state({})
        loose = self.question('¿Lo envío?', header='project-b', yes='Sí, a project-b')   # it names it, and is no exact option
        self.assertDenied(self.send(transcript=self.prior(question=loose, answer='Sí, a project-b')))
        # the option names the project of a removed worktree, so only the header can name its folder
        self.row('target', TARGET, os.path.join(self.tmp, 'worktrees/project-d/worktree-x-20260101'))
        yes = 'Sí, enviar a project-d'
        for header, passes in (('Aviso', False), ('worktree-x-20260101', True)):
            with self.subTest(header=header):
                self.write_state({})
                out = self.send(transcript=self.prior(question=self.question('¿Lo envío?', header=header, yes=yes), answer=yes))
                self.assertIsNone(out) if passes else self.assertDenied(out)

    def test_an_answer_that_starts_with_no_is_no_yes(self):
        for answer in ('No', 'no', 'NO', 'No, mejor no', 'Nó', '  No envíes nada', 'No, gracias'):
            with self.subTest(answer=answer):
                self.assertDenied(self.send(transcript=self.prior(answer=answer)))
        self.assertNotIn('allow-prior-dialog', self.actions())

    def test_only_the_exact_option_counts(self):
        for text, yes in (('¿Envío el aviso a project-b?', 'Sí'), ('¿Envío el aviso a project-b?', 'Sí, envíalo'),
                          ('¿Borro la rama vieja de project-b?', 'Sí'), ('¿Lo envío?', 'Sí, enviar a my-project-b'),
                          ('¿Lo envío?', 'Sí, enviar a Project-B'), ('¿Lo envío?', 'Sí, a project-b')):
            with self.subTest(text=text, yes=yes):
                self.assertDenied(self.send(transcript=self.prior(question=self.question(text, yes=yes), answer=yes)))
        self.assertIsNone(self.send(transcript=self.prior(question=self.question('¿Lo envío?'))))

    def test_a_result_that_is_an_error_is_no_yes(self):
        self.assertDenied(self.send(transcript=self.prior(error=True)))
        self.assertDenied(self.send(transcript=self.prior(error=True, answer="The user doesn't want to proceed")))

    def test_a_dialog_without_an_answer_yet_is_no_yes(self):
        path = self.transcript(self.dialog()[0])
        self.assertDenied(self.send(transcript=path))

    def test_another_answer_is_no_yes(self):
        for answer in ('Nunca', 'Rechazar', 'Enviar más tarde', 'Solo anotarlo en la cola'):
            with self.subTest(answer=answer):
                self.assertDenied(self.send(transcript=self.prior(answer=answer)))
        self.assertNotIn('allow-prior-dialog', self.actions())

    def test_an_empty_or_unparsed_answer_is_no_yes(self):
        self.assertDenied(self.send(transcript=self.prior(answer='')))
        self.assertDenied(self.send(transcript=self.prior(parsed=False)))   # no toolUseResult.answers: not understood

    def test_the_newest_dialog_about_the_recipient_decides(self):
        refused = self.dialog(answered_ago=1, answer='No', tid='toolu_a2')
        yes = self.dialog(answered_ago=5, answer=YES, tid='toolu_a1')
        self.assertDenied(self.send(transcript=self.transcript(*(yes + refused))))
        self.assertEqual(self.actions(), ['deny-dialog'])

    def test_with_several_questions_every_one_that_names_the_project_must_be_a_yes(self):
        other = self.question('¿Envío el aviso a project-b?')
        second = self.question('¿Copio el aviso también a project-b?')
        question = [other, second]
        records = self.dialog(question=other)
        records[0]['message']['content'][0]['input']['questions'] = question
        records[1]['toolUseResult'] = {'questions': question, 'answers': {other['question']: YES,
                                                                          second['question']: 'No'}}
        self.assertDenied(self.send(transcript=self.transcript(*records)))

    def test_the_question_has_to_name_the_recipient_as_before(self):
        """The option alone was never enough: a name too short to be looked for, or the project of a removed worktree."""
        gone = os.path.join(self.tmp, 'worktrees/project-d/worktree-x-20260101')
        for cwd, yes in ((self.repo('ab'), 'Sí, enviar a ab'), (gone, 'Sí, enviar a project-d')):
            with self.subTest(yes=yes):
                self.row('target', TARGET, cwd)
                self.write_state({})
                self.assertDenied(self.send(transcript=self.prior(question=self.question('¿Lo mando?', yes=yes), answer=yes)))
                self.assertNotIn('allow-prior-dialog', self.actions())
                self.write_state({})
                named = self.question(f'¿Lo mando a {TARGET}?', yes=yes)
                self.assertIsNone(self.send(transcript=self.prior(question=named, answer=yes)))
                os.remove(os.path.join(self.state, 'decisions.log'))

    def test_every_question_that_names_it_has_to_be_a_yes(self):
        one, two = self.question('¿Lo mando a project-b?'), self.question('¿Borro la rama de project-b?', yes='Sí')
        records = self.dialog(question=one)
        records[0]['message']['content'][0]['input']['questions'] = [one, two]
        records[1]['toolUseResult']['answers'][two['question']] = 'No'
        self.assertDenied(self.send(transcript=self.transcript(*records)))

    def test_a_newer_answer_that_is_not_the_option_leaves_nothing(self):
        yes = self.dialog(answered_ago=9, tid='toolu_yes')
        for answer in ('Ni hablar', 'Por supuesto que no', 'Sí', 'Luego', ''):
            for text in ('¿Sigo con project-b?', f'¿Escribo a {TARGET}?'):
                with self.subTest(answer=answer, text=text):
                    self.write_state({})
                    later = self.dialog(answered_ago=5, tid='toolu_later', answer=answer, question=self.question(text, yes='Sí'))
                    self.assertDenied(self.send(transcript=self.transcript(*yes, *later)))
        self.write_state({})
        other = self.dialog(answered_ago=5, tid='toolu_later', answer='Ni hablar', question=self.question('¿Azul?', yes='Sí'))
        self.assertIsNone(self.send(transcript=self.transcript(*yes, *other)))

    def test_a_dialog_opened_after_a_denial_does_not_open_another_send_later(self):
        """One yes after a denial ends all the dialogs opened since then, for who had not been denied yet."""
        self.assertDenied(self.send())
        time.sleep(1.1)
        other = 'Sí, enviar a project-c'
        path = self.transcript(*self.dialog(answered_ago=0, gap=0), *self.dialog(
            answered_ago=0, gap=0, tid='toolu_c', question=self.question('¿A project-c?', yes=other), answer=other))
        self.assertIsNone(self.send(transcript=path))
        self.assertDenied(self.send(to=ELSEWHERE, transcript=path))
        self.assertNotIn('allow-prior-dialog', self.actions())

    def test_a_unknown_recipient_binds_only_through_its_own_id(self):
        """The project of an unknown session cannot be known, so the project name binds nothing."""
        self.assertDenied(self.send(to=UNKNOWN, transcript=self.prior()))
        named = self.question('¿Envío el aviso?', yes=f'Sí, enviar a la sesión {UNKNOWN}')
        self.assertIsNone(self.send(to=UNKNOWN, transcript=self.prior(
            question=named, answer=f'Sí, enviar a la sesión {UNKNOWN}')))
        self.assertEqual(self.actions()[-1], 'allow-prior-dialog')

    def test_the_dialog_that_opened_after_the_denial_is_spent_too(self):
        first = self.send()
        self.assertDenied(first)
        time.sleep(1.1)
        path = self.prior(answered_ago=0, gap=0)
        self.assertIsNone(self.send(transcript=path))
        self.assertEqual(self.actions(), ['deny-dialog', 'allow-after-dialog'])
        self.assertIn('toolu_a1', self.state_of()['consumed'])
        self.age_approval()
        self.assertDenied(self.send(transcript=path))   # the same dialog cannot be replayed through the prior path

    def test_spent_ids_older_than_a_day_are_forgotten(self):
        self.write_state({'consumed': {'toolu_old': time.time() - 90000, 'toolu_new': time.time() - 60}})
        self.assertIsNone(self.send(transcript=self.prior()))
        self.assertEqual(sorted(self.state_of()['consumed']), ['toolu_a1', 'toolu_new'])

    def test_a_mistyped_consumed_entry_is_ignored(self):
        self.write_state({'consumed': 'oops'})
        self.assertIsNone(self.send(transcript=self.prior()))

    def test_a_missing_transcript_finds_nothing(self):
        self.assertDenied(self.send(transcript=os.path.join(self.tmp, 'absent.jsonl')))
        self.assertDenied(self.send(transcript=''))

    def test_outside_bypass_the_prior_yes_also_lets_the_send_through(self):
        self.assertIsNone(self.send(transcript=self.prior(), mode='default'))

    def test_the_deny_text_tells_about_the_prior_yes_only_while_the_option_is_on(self):
        text = self.send()['permissionDecisionReason']
        self.assertIn('hace menos de 10 minutos', text)
        self.assertIn('una sola vez', text)


class PriorApprovalNoLimitTest(GateBase):
    """`no-limit`: a yes to a concrete send never expires and is spent by its first use (the developer's decision)."""
    HOURS = 60

    def setUp(self):
        super().setUp()
        self.options(prior_approval_min='no-limit')

    def test_a_yes_answered_five_hours_ago_allows_once(self):
        path = self.prior(answered_ago=5 * self.HOURS)
        self.assertIsNone(self.send(transcript=path))
        self.assertEqual(self.actions(), ['allow-prior-dialog'])
        self.assertIn('toolu_a1', self.state_of()['consumed'])

    def test_it_does_not_expire_after_days(self):
        self.assertIsNone(self.send(transcript=self.prior(answered_ago=3 * 24 * self.HOURS)))

    def test_the_second_send_needs_a_new_yes(self):
        path = self.prior(answered_ago=5 * self.HOURS)
        self.assertIsNone(self.send(transcript=path))
        self.age_approval()   # the second firing of the same send is over: this is a new send
        self.assertDenied(self.send(transcript=path))
        self.assertEqual(self.actions(), ['allow-prior-dialog', 'deny-dialog'])
        # a new yes, given later, opens the next send
        newer = self.transcript(*(self.dialog(answered_ago=5 * self.HOURS) + self.dialog(
            answered_ago=2 * self.HOURS, tid='toolu_a2')))
        self.assertIsNone(self.send(transcript=newer))
        self.assertIn('toolu_a2', self.state_of()['consumed'])

    def test_a_spent_yes_is_remembered_for_ever_not_only_for_a_day(self):
        self.write_state({'consumed': {'toolu_a1': time.time() - 40 * 86400}})
        self.assertDenied(self.send(transcript=self.prior(answered_ago=41 * 24 * self.HOURS)))
        self.assertIn('toolu_a1', self.state_of()['consumed'])   # still there after the state was saved again

    def test_a_refusal_newer_than_an_old_yes_leaves_nothing(self):
        refused = self.dialog(answered_ago=1 * self.HOURS, answer='No', tid='toolu_a2')
        yes = self.dialog(answered_ago=9 * self.HOURS, answer=YES, tid='toolu_a1')
        self.assertDenied(self.send(transcript=self.transcript(*(yes + refused))))

    def test_errors_and_other_projects_are_still_no_yes(self):
        self.assertDenied(self.send(transcript=self.prior(answered_ago=5 * self.HOURS, error=True)))
        other = self.question('¿Envío el aviso a project-c?', yes='Sí, enviar a project-c')
        self.assertDenied(self.send(transcript=self.prior(answered_ago=5 * self.HOURS, question=other,
                                                          answer='Sí, enviar a project-c')))
        self.assertNotIn('allow-prior-dialog', self.actions())

    def test_the_deny_text_gives_no_number_of_minutes(self):
        text = self.send()['permissionDecisionReason']
        self.assertIn('Un sí que el desarrollador contestó a un diálogo de esta sesión', text)
        self.assertIn('una sola vez', text)
        self.assertNotIn('hace menos de inf', text)
        self.assertNotIn('inf minutos', text)

    def test_a_value_that_is_not_a_number_of_minutes_or_the_word_is_off(self):
        # an old yes (answered 5 hours ago) is accepted only by a window without a limit
        for value in ('No-Limit', 'NO-LIMIT', ' no-limit', 'no limit', 'nolimit', 'forever', 'inf', 'ten', '', '10', -5,
                      True, False, None, [], {}, ['no-limit'], float('inf'), float('nan'), 0):
            with self.subTest(value=value):
                self.options(prior_approval_min=value)
                self.assertDenied(self.send(transcript=self.prior(answered_ago=5 * self.HOURS)))
        self.assertNotIn('allow-prior-dialog', self.actions())
        self.assertNotIn('consumed', self.state_of())

    def test_a_number_of_minutes_still_means_minutes_and_keeps_spent_ids_as_long_as_it_needs(self):
        self.options(prior_approval_min=5000)   # 3.5 days
        self.assertIsNone(self.send(transcript=self.prior(answered_ago=2 * 24 * self.HOURS)))
        self.age_approval()
        self.assertDenied(self.send(transcript=self.prior(answered_ago=4 * 24 * self.HOURS, tid='toolu_a9')))
        self.write_state({'consumed': {'toolu_a1': time.time() - 2 * 86400}})   # older than a day, inside the window
        self.assertDenied(self.send(transcript=self.prior(answered_ago=2 * 24 * self.HOURS)))
        self.assertIn('toolu_a1', self.state_of()['consumed'])


class DialogPresenceTextTest(GateBase):
    def test_the_deny_text_mentions_an_answered_dialog_only_when_that_option_is_on(self):
        self.options()
        off = self.send()['permissionDecisionReason']
        self.options(dialog_presence_min=15)
        on = self.send(sid='dddddddd-2222-4222-8222-222222222222')['permissionDecisionReason']
        self.assertIn('no ha escrito en los últimos 20 minutos, NO lo abre', off)
        self.assertNotIn('contestado un diálogo', off)
        self.assertIn('no ha escrito en los últimos 20 minutos ni ha contestado un diálogo de esta sesión en los '
                      'últimos 15 minutos, NO lo abre', on)

    def test_without_a_limit_the_text_says_no_dialog_was_ever_answered(self):
        self.options(dialog_presence_min='no-limit')
        text = self.send()['permissionDecisionReason']
        self.assertIn('no ha escrito en los últimos 20 minutos ni ha contestado ningún diálogo en esta sesión, NO lo abre',
                      text)
        self.assertNotIn('de inf', text)

    def test_a_value_that_is_not_a_number_or_the_word_says_nothing(self):
        for value in ('No-Limit', 'forever', -3, True, None, float('inf')):
            with self.subTest(value=value):
                self.options(dialog_presence_min=value)
                self.assertNotIn('contestado', self.send()['permissionDecisionReason'].split('NO lo abre')[0])


class FreeProjectsTest(GateBase):
    def free(self, *entries):
        self.options(free_message_projects=list(entries))

    def test_an_absolute_entry_equal_to_the_senders_project_allows_every_recipient(self):
        self.free(self.sender_repo)
        self.assertIsNone(self.send())
        self.assertIsNone(self.send(to=UNKNOWN))   # not even resolvable
        self.assertEqual(self.actions(), ['allow-free-project', 'allow-free-project'])

    def test_a_subfolder_of_the_project_is_the_same_project(self):
        sub = os.path.join(self.sender_repo, 'app', 'deep')
        os.makedirs(sub)
        self.free(self.sender_repo)
        self.assertIsNone(self.send(cwd=sub))
        self.free(sub)   # the entry may be a subfolder as well
        self.assertIsNone(self.send(cwd=self.sender_repo))

    def test_a_worktree_of_the_project_is_the_same_project(self):
        worktree = os.path.join(self.tmp, 'wt-a')
        subprocess.run(GIT + ['worktree', 'add', '-q', '-b', 'topic', worktree], cwd=self.sender_repo, check=True,
                       capture_output=True)
        self.free(self.sender_repo)
        self.assertIsNone(self.send(cwd=worktree))
        self.free(worktree)
        self.assertIsNone(self.send(cwd=self.sender_repo))

    def test_the_home_shorthand_expands(self):
        mine = self.repo('listed', parent=self.home)
        self.free('~/listed')
        self.assertIsNone(self.send(cwd=mine))

    def test_another_project_is_not_free(self):
        self.free(self.other_repo)
        self.assertDenied(self.send())
        self.assertNotIn('allow-free-project', self.actions())

    def test_a_relative_entry_never_allows_whatever_the_working_directory(self):
        # each of these resolves to the sender's project when read against the process working directory
        for entry, proc_cwd in (('.', self.sender_repo), ('project-a', self.tmp), ('../project-a', self.target_repo),
                                ('', self.sender_repo), ('project-a/', self.tmp)):
            with self.subTest(entry=entry, cwd=os.path.basename(proc_cwd)):
                self.free(entry)
                self.assertDenied(self.send(proc_cwd=proc_cwd))
        self.assertNotIn('allow-free-project', self.actions())

    def test_a_relative_entry_does_not_hide_an_absolute_one(self):
        self.free('project-a', self.sender_repo)
        self.assertIsNone(self.send(proc_cwd=self.tmp))

    def test_a_stale_account_switch_marker_is_still_refused_for_a_free_project(self):
        self.free(self.sender_repo)
        out = self.send(text=MARKER)   # no switch event: nothing pending
        self.assertDenied(out)
        self.assertIn('ya no es tuyo', out['permissionDecisionReason'])
        self.assertEqual(self.actions(), ['deny-stale-account-switch'])

    def test_a_repeated_account_switch_marker_is_still_refused_for_a_free_project(self):
        now = time.time()
        projects = self.mkdir('projects')
        os.makedirs(os.path.join(projects, 'p'), exist_ok=True)
        with open(os.path.join(projects, 'p', f'{TARGET}.jsonl'), 'w') as fh:
            fh.write(json.dumps({'type': 'user', 'isMeta': True, 'timestamp': self.stamp(1),
                                 'origin': {'kind': 'peer', 'body': MARKER}, 'message': {}}) + '\n')
        with open(os.path.join(self.switch, 'event.json'), 'w') as fh:
            json.dump({'id': 't', 'at': now - 300, 'claimed_by': SENDER, 'claimed_at': now - 60, 'done': False,
                       'sessions': [{'sessionId': f'local_{TARGET}', 'cliSessionId': TARGET, 'title': 't', 'kind': 'hard'}]}, fh)
        self.free(self.sender_repo)
        out = self.send(text=MARKER)
        self.assertDenied(out)
        self.assertIn('ya recibió el aviso', out['permissionDecisionReason'])
        self.assertEqual(self.actions(), ['deny-duplicate-account-switch'])

    def test_a_resume_marker_nobody_listed_is_still_refused_for_a_free_project(self):
        self.free(self.sender_repo)
        self.assertDenied(self.send(text=RESUME))
        self.assertEqual(self.actions(), ['deny-project-resume'])

    def test_a_valid_account_switch_resume_still_passes_and_is_logged_as_itself(self):
        now = time.time()
        with open(os.path.join(self.switch, 'event.json'), 'w') as fh:
            json.dump({'id': 't', 'at': now - 300, 'claimed_by': SENDER, 'claimed_at': now - 60, 'done': False,
                       'sessions': [{'sessionId': f'local_{TARGET}', 'cliSessionId': TARGET, 'title': 't', 'kind': 'hard'}]}, fh)
        self.free(self.sender_repo)
        self.assertIsNone(self.send(text=switch_notice()))
        self.assertEqual(self.actions(), ['allow-account-switch'])

    def test_a_non_list_value_allows_nothing(self):
        for value in (self.sender_repo, True, {self.sender_repo: 1}, [self.sender_repo, 3], 'all'):
            with self.subTest(value=value):
                self.options(free_message_projects=value)
                self.assertDenied(self.send())

    def test_a_workspace_entry_frees_the_projects_inside_it(self):
        workspace = self.mkdir('ws')
        os.makedirs(os.path.join(workspace, 'openspec'))   # a non-git folder that groups projects
        inside = self.repo('member', parent=workspace)
        self.free(workspace)
        self.assertIsNone(self.send(cwd=inside))
        self.assertDenied(self.send())   # project-a lies outside it

    def test_free_projects_and_prior_approval_do_not_depend_on_each_other(self):
        self.options(free_message_projects=[self.other_repo], prior_approval_min=10)
        self.assertDenied(self.send())                       # not listed, no dialog
        self.assertIsNone(self.send(transcript=self.prior()))   # not listed, but a prior yes
        self.assertEqual(self.actions(), ['deny-dialog', 'allow-prior-dialog'])


class PriorApprovalAfterCompactionTest(GateBase):
    """A compaction appends its summary stamped with the time of what it summarizes (change
    fix-skill-seen-after-compaction): a yes written just before it must still be found. The window is 10 minutes and
    the slack of a dialog left open is 60, so a record older than 70 minutes is stale."""

    def setUp(self):
        super().setUp()
        self.options(prior_approval_min=10)

    def record(self, ago_min, kind='assistant', **extra):
        rec = {'type': kind, 'timestamp': self.stamp(ago_min), 'message': {'role': kind, 'content': [
            {'type': 'text', 'text': 'x'}]}}
        rec.update(extra)
        return rec

    def compaction(self, summarized_ago_min=200, at_ago_min=1.5):
        """What the app writes when it compacts: the boundary, then the summary stamped with the summarized time, then
        an attachment and work with the real time."""
        return [{'type': 'system', 'subtype': 'compact_boundary', 'timestamp': self.stamp(at_ago_min)},
                {'type': 'user', 'message': {'role': 'user', 'content': 'This session is being continued.'},
                 'isCompactSummary': True, 'timestamp': self.stamp(summarized_ago_min), 'slug': 'a-slug'},
                {'type': 'attachment', 'timestamp': self.stamp(at_ago_min), 'attachment': {'type': 'skill_listing'}},
                self.record(1)]

    def stale(self, count, size=0):
        recs = [self.record(300 + n) for n in range(count)]
        for rec in recs:
            rec['pad'] = 'x' * size
        return recs

    def test_a_yes_before_a_compaction_still_allows(self):
        path = self.transcript(*self.dialog(answered_ago=2), *self.compaction())
        self.assertIsNone(self.send(transcript=path))
        self.assertEqual(self.actions(), ['allow-prior-dialog'])

    def test_a_yes_before_a_compaction_with_attachments_stamped_old_still_allows(self):
        old = [{'type': 'attachment', 'timestamp': self.stamp(90), 'attachment': {'type': 'skill_listing'}}] * 7
        path = self.transcript(*self.dialog(answered_ago=2), *self.compaction()[:3], *old, self.record(1))
        self.assertIsNone(self.send(transcript=path))

    def test_a_yes_older_than_the_window_still_does_not_count_after_a_compaction(self):
        for ago in (11, 69, 100):   # outside the window, inside the slack, and outside both
            with self.subTest(answered_ago=ago):
                path = self.transcript(*self.dialog(answered_ago=ago, tid=f'toolu_{ago}'), *self.compaction())
                self.assertDenied(self.send(transcript=path))

    def test_a_no_before_a_compaction_still_denies(self):
        path = self.transcript(*self.dialog(answered_ago=2, answer='No'), *self.compaction())
        self.assertDenied(self.send(transcript=path))

    def test_the_run_of_stale_records_is_bounded(self):
        self.assertIsNone(self.send(transcript=self.transcript(*self.dialog(answered_ago=2), *self.stale(63), self.record(1))))
        self.write_state({})
        self.assertDenied(self.send(transcript=self.transcript(*self.dialog(answered_ago=2), *self.stale(64), self.record(1))))

    def test_the_run_of_stale_records_is_bounded_in_bytes(self):
        one_mb = 1 << 20
        self.assertIsNone(self.send(transcript=self.transcript(*self.dialog(answered_ago=2), *self.stale(7, one_mb),
                                                              self.record(1))))
        self.write_state({})
        self.assertDenied(self.send(transcript=self.transcript(*self.dialog(answered_ago=2), *self.stale(20, one_mb),
                                                              self.record(1))))


class HorizonParityTest(unittest.TestCase):
    """The hook keeps its own copy of `human_turns.Horizon` (it is one file and does not import the supervisor
    library). Both must agree on the constants and on every verdict, so a change to one fails here until the other
    follows."""

    @classmethod
    def setUpClass(cls):
        import importlib.machinery
        import importlib.util
        sys.path.insert(0, str(REPO_ROOT / 'global/scripts/lib'))
        from supervisor import human_turns
        cls.lib = human_turns
        loader = importlib.machinery.SourceFileLoader('cross_project_message_gate_hook', HOOK)
        spec = importlib.util.spec_from_loader(loader.name, loader)
        cls.hook = importlib.util.module_from_spec(spec)
        loader.exec_module(cls.hook)

    def test_the_constants_are_equal(self):
        for name, hook_name in (('STALE_RUN_STOP', 'STALE_RUN_STOP'), ('STALE_RUN_MAX_BYTES', 'STALE_RUN_MAX_BYTES'),
                                ('_SUMMARY_KEY', '_SUMMARY_KEY'), ('_SUMMARY_EDGE', '_SUMMARY_EDGE')):
            with self.subTest(name=name):
                self.assertEqual(getattr(self.lib, name), getattr(self.hook, hook_name))
        self.assertEqual(self.lib._RE_COMPACT_SUMMARY.pattern, self.hook._RE_COMPACT_SUMMARY.pattern)

    def lines(self):
        summary = b'{"type":"user","message":{"content":"' + b'x' * 5000 + b'"},"isCompactSummary":true,"slug":"s"}'
        head = b'{"isCompactSummary":true,"type":"user","message":{"content":"' + b'x' * 5000 + b'"}}'
        middle = b'{"a":"' + b'y' * 3000 + b'","isCompactSummary":true,"b":"' + b'z' * 3000 + b'"}'
        false = b'{"type":"user","isCompactSummary":false,"message":{"content":"x"}}'
        return [b'{"type":"assistant"}', b'{"type":"assistant","pad":"' + b'p' * (1 << 20) + b'"}', summary, head, middle,
                false]

    def test_the_summary_test_agrees(self):
        for line in self.lines():
            with self.subTest(size=len(line), tail=line[-40:]):
                self.assertEqual(self.lib.is_compact_summary(line), self.hook._is_compact_summary(line))

    def test_the_verdicts_agree_over_random_scans(self):
        """Scans with every mix of fresh and stale records, from mostly fresh to all stale (the long runs that reach the
        count and the byte limits), over small, huge and summary lines."""
        import random
        rng = random.Random(20261210)
        lines = self.lines()
        stops = 0
        for scan in range(240):
            fresh = (0.5, 0.05, 0.02, 0.0)[scan % 4]
            lib, hook = self.lib.Horizon(100.0), self.hook._Horizon(100.0)
            for step in range(400):
                line = lines[rng.choice((0, 0, 0, 0, 0, 1, 2, 2, 3, 4, 5))]
                ts = None if rng.random() < 0.02 else (200.0 if rng.random() < fresh else 50.0)
                a, b = lib.reads(line, ts), hook.reads(line, ts)
                self.assertEqual(a, b, f'scan {scan} step {step}')
                if a == 'stop':
                    stops += 1
                    break
        self.assertGreater(stops, 100, 'the generated scans no longer reach the limits they are meant to compare')
