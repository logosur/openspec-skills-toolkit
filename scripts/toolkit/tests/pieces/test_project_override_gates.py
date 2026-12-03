"""The supervision pieces and the gates read what a project declares about itself (`.claude/toolkit-override/`).

Each case shows three things: with nothing declared the piece behaves as before; a restriction or a description counts
as written; a grant counts only while the machine's owner has approved the file, and stops counting when the file
changes. Everything runs in temp folders: throwaway repositories, a temp HOME, config and approval state.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_cross_project_gate_options as gate_options
from scripts.toolkit.tests.pieces import test_supervisor_lock as lock_tests

CLI = str(REPO_ROOT / 'global/scripts/project-override')
FOLDER = os.path.join('.claude', 'toolkit-override')


def declare(repo, piece, values):
    os.makedirs(os.path.join(repo, FOLDER), exist_ok=True)
    path = os.path.join(repo, FOLDER, f'{piece}.json')
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(values if isinstance(values, str) else json.dumps(values))
    return path


def approve(repo, env):
    done = subprocess.run([sys.executable, CLI, 'approve', '--project', repo, '--note', 'test'], env=env,
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stdout + done.stderr


class HookBase(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='override-gates-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, 'home')
        self.config = os.path.join(self.tmp, 'config')
        self.repo = os.path.join(self.tmp, 'demo')
        for path in (self.home, self.config, self.repo):
            os.makedirs(path)
        subprocess.run(['git', 'init', '-q', self.repo], check=True)
        self.env = dict(os.environ, HOME=self.home, CLAUDE_TOOLKIT_CONFIG_DIR=self.config,
                        CLAUDE_PROJECT_OVERRIDE_STATE=os.path.join(self.tmp, 'approvals'),
                        AGENT_MODEL_GATE_STATE=os.path.join(self.tmp, 'model-state'),
                        MAIL_SEND_GATE_STATE=os.path.join(self.tmp, 'mail-state'))

    def config_piece(self, piece, values):
        with open(os.path.join(self.config, f'{piece}.json'), 'w') as handle:
            json.dump(values, handle)

    def hook(self, name, payload):
        done = subprocess.run([sys.executable, str(REPO_ROOT / 'global/hooks' / name)], input=json.dumps(payload),
                              capture_output=True, text=True, env=self.env, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)['hookSpecificOutput']['permissionDecision'] if done.stdout.strip() else None


class AgentModelGate(HookBase):
    def call(self):
        return self.hook('agent-model-gate', {'tool_name': 'Agent', 'session_id': 's1', 'cwd': self.repo,
                                               'tool_input': {'description': 'x', 'prompt': 'y'}})

    def test_the_exemption_needs_the_owners_approval(self):
        self.config_piece('agent-model-gate', {'enabled': True})
        self.assertEqual(self.call(), 'deny', 'no model named: the gate denies')
        path = declare(self.repo, 'agent-model-gate', {'exempt': True})
        self.assertEqual(self.call(), 'deny', 'declared but not approved')
        approve(self.repo, self.env)
        self.assertIsNone(self.call(), 'approved: the gate does not apply here')
        with open(path, 'a') as handle:
            handle.write(' ')
        self.assertEqual(self.call(), 'deny', 'edited after the approval')

    def test_a_wrong_value_exempts_nothing(self):
        self.config_piece('agent-model-gate', {'enabled': True})
        declare(self.repo, 'agent-model-gate', {'exempt': 'true'})
        approve_done = subprocess.run([sys.executable, CLI, 'approve', '--project', self.repo, '--note', 't'],
                                      env=self.env, capture_output=True, text=True)
        self.assertEqual(approve_done.returncode, 1, 'a wrong file is not approved')
        self.assertEqual(self.call(), 'deny')


class MailSendGate(HookBase):
    def call(self):
        return self.hook('mail-send-gate', {'tool_name': 'Bash', 'session_id': 's1', 'cwd': self.repo,
                                             'tool_input': {'command': 'sendmail -t < msg.txt'}})

    def test_the_exemption_needs_the_owners_approval(self):
        self.assertEqual(self.call(), 'deny')
        declare(self.repo, 'mail-send-gate', {'exempt': True})
        self.assertEqual(self.call(), 'deny', 'declared but not approved')
        approve(self.repo, self.env)
        self.assertIsNone(self.call(), "approved: the project's own shell send flow is authorised")

    def test_a_connector_tool_is_never_exempted(self):
        declare(self.repo, 'mail-send-gate', {'exempt': True})
        approve(self.repo, self.env)
        decision = self.hook('mail-send-gate', {'tool_name': 'mcp__mail__send_email', 'session_id': 's1',
                                                 'cwd': self.repo, 'tool_input': {}})
        self.assertEqual(decision, 'deny')


class FreeMessages(gate_options.GateBase):
    def env(self):
        return dict(super().env(), CLAUDE_PROJECT_OVERRIDE_STATE=os.path.join(self.tmp, 'approvals'))

    def test_a_project_declares_itself_free_once_approved(self):
        self.options()
        self.assertIsNotNone(self.send(), 'nothing declared: another project is denied')
        path = declare(self.sender_repo, 'supervision', {'free_messages': True})
        self.assertIsNotNone(self.send(), 'declared but not approved')
        approve(self.sender_repo, self.env())
        self.assertIsNone(self.send())
        self.assertIsNone(self.send(to=gate_options.UNKNOWN))
        self.assertEqual(self.actions()[-2:], ['allow-free-project', 'allow-free-project'])
        with open(path, 'w') as handle:
            handle.write('{"free_messages": true, "deploy_excluded": true}')
        self.assertIsNotNone(self.send(), 'edited after the approval')

    def test_the_recipients_declaration_does_not_free_the_sender(self):
        self.options()
        declare(self.target_repo, 'supervision', {'free_messages': True})
        approve(self.target_repo, self.env())
        self.assertIsNotNone(self.send())


class Supervision(lock_tests.SubprojectBase):
    def setUp(self):
        super().setUp()
        self.env['CLAUDE_PROJECT_OVERRIDE_STATE'] = os.path.join(self.tmp, 'approvals')
        self.repo_path = self.repo('demo-repo')
        os.makedirs(os.path.join(self.repo_path, 'app'))
        os.makedirs(os.path.join(self.repo_path, 'web'))

    def selected(self):
        done = self.module_run(f'''
import json
lock = load('supervisor_lock')
p = lock._module('projects').resolve({self.repo_path!r})
print(json.dumps(lock._module('subprojects').select_declaration(p)))
''')
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_the_repository_declares_its_own_subprojects(self):
        self.assertIsNone(self.selected())
        declare(self.repo_path, 'supervision', {'subprojects': {'web': {'paths': ['web']}}})
        self.assertEqual(self.selected(), {'web': {'paths': ['web']}})
        scoped = self.run_cli('project', '--dir', self.repo_path, '--subproject', 'web', '--json')
        self.assertEqual(scoped.returncode, 0, scoped.stderr)
        self.assertEqual(json.loads(scoped.stdout).get('subproject'), 'web')

    def test_the_repositorys_own_declaration_comes_before_the_machines(self):
        self.configure({self.repo_path: {'app': self.declaration()}})
        self.assertEqual(self.selected(), {'app': {'paths': ['app']}})
        declare(self.repo_path, 'supervision', {'subprojects': {'web': {'paths': ['web']}}})
        self.assertEqual(self.selected(), {'web': {'paths': ['web']}}, 'not merged with the machine entry')
        declare(self.repo_path, 'supervision', {'subprojects': {}})
        self.assertEqual(self.selected(), {'app': {'paths': ['app']}}, 'an empty object declares none')
        declare(self.repo_path, 'supervision', {'subprojects': ['web']})
        self.assertEqual(self.selected(), {'app': {'paths': ['app']}}, 'a wrong shape declares none')

    def test_ask_queue_records_a_scope_where_the_repository_declares_subprojects(self):
        code = f'''
queue = load('ask_queue')
print(queue.subprojects_declared({self.repo_path!r}), queue.subprojects_declared({self.tmp!r}))
'''
        queue = str(REPO_ROOT / 'global/scripts/ask-queue')

        def declared():
            done = subprocess.run([sys.executable, '-c', lock_tests.LOADER + code, queue], capture_output=True,
                                  text=True, env=self.env, timeout=60, cwd=self.tmp)
            self.assertEqual(done.returncode, 0, done.stderr)
            return done.stdout.split()

        self.assertEqual(declared(), ['False', 'False'])
        declare(self.repo_path, 'supervision', {'subprojects': {'web': {'paths': ['web']}}})
        self.assertEqual(declared(), ['True', 'False'], 'only for the repository that declares them')

    def deploy_text(self, cwd, preauthorised=True):
        done = self.module_run(f'''
lock = load('supervisor_lock')
settings, deny = lock._module('settings'), lock._module('deny')
settings.DEPLOY_PREAUTHORISED = {preauthorised!r}
print(deny.deploy_sentence({cwd!r}))
print('---')
print(deny.deny_absent(20, cwd={cwd!r}))
''')
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.split('---')

    def test_a_project_excludes_itself_from_the_authorised_deploy(self):
        sentence, absent = self.deploy_text(self.repo_path)
        self.assertIn('ya está autorizado', sentence)
        self.assertNotIn('en este proyecto', absent)
        declare(self.repo_path, 'supervision', {'deploy_excluded': True})
        sentence, absent = self.deploy_text(self.repo_path)
        self.assertIn('se declara excluido del despliegue autorizado', sentence)
        self.assertNotIn('ya está autorizado', sentence)
        self.assertIn('push o deploy en este proyecto', absent)
        other = self.repo('other-repo')
        self.assertIn('ya está autorizado', self.deploy_text(other)[0], 'another project is not excluded by it')

    def test_without_an_authorised_deploy_the_text_does_not_change(self):
        before = self.deploy_text(self.repo_path, preauthorised=False)
        declare(self.repo_path, 'supervision', {'deploy_excluded': True})
        self.assertEqual(self.deploy_text(self.repo_path, preauthorised=False), before)


if __name__ == '__main__':
    unittest.main()
