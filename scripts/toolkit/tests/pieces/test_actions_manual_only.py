"""CI workflows that run on their own, under the option `actions_manual_only` of the config piece `supervision`.

Piece 1.1: the tolerant reader of a workflow's triggers (`global/scripts/lib/workflow_triggers.py`) and
`supervisor-lock workflows`. Everything runs in a throwaway HOME with synthetic repositories; the option is switched on
through a temporary config directory and nothing reads the machine's own state.
"""
import datetime
import glob
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_supervisor_lock as sl

LIB = REPO_ROOT / 'global/scripts/lib/workflow_triggers.py'
spec = importlib.util.spec_from_file_location('workflow_triggers', LIB)
wt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wt)

try:
    import yaml
except ImportError:  # the toolkit itself needs it, but a runtime copy of these tests may not
    yaml = None


def yaml_triggers(text):
    """What a real YAML loader says the triggers are (PyYAML reads the bare key `on` as True)."""
    data = yaml.safe_load(text)
    value = data.get('on', data.get(True))
    if isinstance(value, str):
        return [value]
    return list(value) if isinstance(value, (list, dict)) else None


SAMPLES = {
    'scalar': ('on: push\njobs: {}\n', ['push']),
    'scalar with a comment': ('on: push  # every push\n', ['push']),
    'quoted scalar': ('on: "push"\n', ['push']),
    'flow list': ('on: [push, workflow_dispatch]\n', ['push', 'workflow_dispatch']),
    'flow list, quoted and spaced': ("on: [ 'push' ,  \"pull_request\" ]\n", ['push', 'pull_request']),
    'multi-line flow list': ('on: [push,\n    pull_request]\n', ['push', 'pull_request']),
    'block list': ('on:\n  - push\n  - pull_request\n', ['push', 'pull_request']),
    'block list at the indent of the key': ('on:\n- push\n- workflow_dispatch\njobs: {}\n', ['push', 'workflow_dispatch']),
    'flow mapping': ('on: {push: {branches: [main]}, workflow_dispatch: }\n', ['push', 'workflow_dispatch']),
    'block mapping': ('on:\n  push:\n    branches: [main]\n  pull_request:\n', ['push', 'pull_request']),
    'dispatch with inputs': ('on:\n  workflow_dispatch:\n    inputs:\n      tag:\n        required: true\n',
                             ['workflow_dispatch']),
    'schedule with a cron list': ('on:\n  schedule:\n    - cron: "0 3 * * *"\n  workflow_call:\n',
                                  ['schedule', 'workflow_call']),
    'quoted key': ('"on":\n  push:\n', ['push']),
    'single-quoted key': ("'on':\n  release:\n    types: [published]\n", ['release']),
    'comments and blank lines': ('# a workflow\n\non:  # triggers\n  # by hand\n  workflow_dispatch:\n\n  push:\n',
                                 ['workflow_dispatch', 'push']),
    'document start': ('---\nname: ci\non:\n  push:\n', ['push']),
    'CRLF': ('name: ci\r\non:\r\n  push:\r\n  workflow_dispatch:\r\njobs: {}\r\n', ['push', 'workflow_dispatch']),
    'tabs are read as spaces': ('on:\n\tpush:\n', ['push']),
    'on after other keys': ('name: ci\nenv:\n  A: 1\non:\n  pull_request:\njobs:\n  a:\n    runs-on: x\n', ['pull_request']),
    'repeats are removed': ('on: [push, push]\n', ['push']),
}


class TriggerParserTest(unittest.TestCase):
    def test_every_shape_of_on(self):
        for name, (text, want) in SAMPLES.items():
            with self.subTest(name):
                self.assertEqual(wt.triggers(text), want)

    @unittest.skipIf(yaml is None, 'PyYAML is not installed')
    def test_the_reader_agrees_with_a_real_yaml_loader(self):
        for name, (text, want) in SAMPLES.items():
            if name in ('tabs are read as spaces', 'repeats are removed'):   # not valid YAML / not a set
                continue
            with self.subTest(name):
                self.assertEqual(wt.triggers(text), list(dict.fromkeys(yaml_triggers(text))))

    def test_an_on_inside_a_job_or_a_step_is_not_the_workflow_trigger(self):
        text = 'name: x\njobs:\n  a:\n    on: push\n    steps:\n      - run: echo\n        on: [schedule]\n'
        self.assertIsNone(wt.triggers(text))
        text = 'on: workflow_dispatch\njobs:\n  a:\n    env:\n      on: push\n'
        self.assertEqual(wt.triggers(text), ['workflow_dispatch'])

    def test_only_the_first_document_counts(self):
        self.assertEqual(wt.triggers('on: workflow_dispatch\n---\non: push\n'), ['workflow_dispatch'])

    def test_unreadable_is_none_and_never_a_guess(self):
        for text in ('', 'name: x\njobs: {}\n', 'on:\n', 'on: *defaults\n', 'on: |\n  push\n', 'on: &a [push]\n',
                     'not yaml at all {{{', 'on: []\n'):
            with self.subTest(text=text):
                self.assertIsNone(wt.triggers(text))

    def test_automatic_means_anything_but_dispatch_and_call(self):
        self.assertEqual(wt.automatic(['workflow_dispatch', 'workflow_call']), [])
        self.assertEqual(wt.automatic(['push', 'workflow_dispatch', 'schedule']), ['push', 'schedule'])
        self.assertEqual(wt.automatic(None), [])

    def test_a_workflow_path_is_a_yaml_file_directly_under_the_workflows_folder(self):
        yes = ('/r/.github/workflows/ci.yml', '/r/.github/workflows/ci.yaml', '.github/workflows/a.yml',
               '/r/sub/.github/workflows/x.yml')
        no = ('/r/.github/workflows/ci.txt', '/r/.github/workflows/nested/ci.yml', '/r/.github/ci.yml',
              '/r/github/workflows/ci.yml', '/r/.github/workflows', '')
        for path in yes:
            self.assertTrue(wt.is_workflow_path(path), path)
        for path in no:
            self.assertFalse(wt.is_workflow_path(path), path)


def seal(env, epoch=1.0):
    """Point the override's state at the temp HOME and record a cutoff long past: every declaration a test writes is
    newer, so none is kept from before the developer's approval became necessary (unless the test backdates it)."""
    state = os.path.join(env['HOME'], '.claude', 'state', 'project-override')
    env['CLAUDE_PROJECT_OVERRIDE_STATE'] = state
    os.makedirs(state, exist_ok=True)
    with open(os.path.join(state, 'entries-baseline.json'), 'w') as handle:
        json.dump({'cutoff_epoch': epoch, 'cutoff': 'test', 'projects': {}}, handle)
    return state


class WorkflowsBase(sl.Base):
    def setUp(self):
        super().setUp()
        self.project = self.repo('demo')
        self.state = seal(self.env)

    def approve(self, root=None):
        import subprocess
        r = subprocess.run([sys.executable, str(REPO_ROOT / 'global/scripts/project-override'), 'approve', '--note',
                            'his order', 'supervision'], cwd=root or self.project, capture_output=True, text=True,
                           env=self.env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def option(self, **values):
        with open(os.path.join(self.config, 'supervision.json'), 'w') as handle:
            json.dump(values, handle)

    def workflow(self, name, body, root=None):
        folder = os.path.join(root or self.project, '.github', 'workflows')
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, 'w') as handle:
            handle.write(body)
        return path

    def workflows(self, *args, root=None):
        return self.run_cli('workflows', '--dir', root or self.project, *args)


class WorkflowsCommandTest(WorkflowsBase):
    def test_option_off_by_default_is_silent_about_workflows(self):
        self.workflow('ci.yml', 'on: push\n')
        r = self.workflows()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('AUTO', r.stdout)
        self.assertIn('actions_manual_only is off', r.stdout)
        data = json.loads(self.workflows('--json').stdout)
        self.assertEqual((data['auto'], data['allowed']), ([], []))

    def test_an_automatic_workflow_is_listed_and_the_exit_is_one(self):
        self.option(actions_manual_only=True)
        ci = self.workflow('ci.yml', 'on:\n  push:\n    branches: [main]\n  workflow_dispatch:\n')
        self.workflow('release.yaml', 'on: workflow_dispatch\n')
        self.workflow('lib.yml', 'on: [workflow_call]\n')
        self.workflow('nightly.yml', 'on:\n  schedule:\n    - cron: "0 3 * * *"\n')
        r = self.workflows()
        self.assertEqual(r.returncode, 1, r.stderr)
        lines = r.stdout.splitlines()
        self.assertIn(f'AUTO {ci} push', lines)
        self.assertIn(f'AUTO {os.path.join(os.path.dirname(ci), "nightly.yml")} schedule', lines)
        self.assertEqual(len([line for line in lines if line.startswith('AUTO')]), 2)
        self.assertFalse([line for line in lines if 'release.yaml' in line or 'lib.yml' in line])

    def test_json_has_auto_allowed_and_notes(self):
        self.option(actions_manual_only=True)
        ci = self.workflow('ci.yml', 'on: [push, pull_request, workflow_dispatch]\n')
        odd = self.workflow('odd.yml', 'on: *defaults\n')
        r = self.workflows('--json')
        self.assertEqual(r.returncode, 1, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data['auto'], [{'path': ci, 'triggers': ['push', 'pull_request']}])
        self.assertEqual(data['allowed'], [])
        self.assertEqual(data['notes'], [f'{odd}: no readable `on:` trigger, not checked'])

    def test_only_manual_workflows_exit_zero(self):
        self.option(actions_manual_only=True)
        self.workflow('release.yml', 'on: workflow_dispatch\n')
        r = self.workflows()
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'OK no workflow runs on its own'))

    def test_a_project_without_workflows_exits_zero(self):
        self.option(actions_manual_only=True)
        self.assertEqual(self.workflows().returncode, 0)

    def test_the_main_checkout_is_read_from_a_linked_worktree(self):
        self.option(actions_manual_only=True)
        ci = self.workflow('ci.yml', 'on: push\n')
        linked = os.path.join(self.tmp, 'linked')
        import subprocess
        subprocess.run(['git', '-C', self.project, 'worktree', 'add', '-q', '-b', 'x', linked], check=True,
                       capture_output=True, env=self.env)
        r = self.workflows(root=linked)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn(f'AUTO {ci} push', r.stdout)

    def test_a_workspace_reads_the_repositories_inside_it(self):
        self.option(actions_manual_only=True)
        space = self.mkdir('space')
        with open(os.path.join(space, 'CLAUDE.md'), 'w') as handle:
            handle.write('x')
        inner = self.repo(os.path.join('space', 'api'))
        quiet = self.repo(os.path.join('space', 'web'))
        ci = self.workflow('ci.yml', 'on: push\n', root=inner)
        self.workflow('release.yml', 'on: workflow_dispatch\n', root=quiet)
        r = self.workflows(root=space)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertEqual([line for line in r.stdout.splitlines() if line.startswith('AUTO')], [f'AUTO {ci} push'])

    def test_exempt_paths_are_never_checked(self):
        self.workflow('ci.yml', 'on: push\n')
        self.option(actions_manual_only=True, actions_exempt_paths=[self.tmp])
        r = self.workflows()
        self.assertEqual((r.returncode, 'AUTO' in r.stdout), (0, False))
        self.option(actions_manual_only=True, actions_exempt_paths=['relative/dir', os.path.join(self.tmp, 'other')])
        self.assertEqual(self.workflows().returncode, 1, 'a relative entry and another folder exempt nothing')

    def test_a_mistyped_option_keeps_the_default(self):
        self.workflow('ci.yml', 'on: push\n')
        for value in ('yes', 1, None):
            self.option(actions_manual_only=value)
            self.assertEqual(self.workflows().returncode, 0, value)


class AllowListTest(WorkflowsBase):
    """`actions_auto_allowed` is a `grant-each` key: the project's supervisor declares each entry with a real reason and
    each one is in force only once the developer approved it, or when it was declared before that became necessary."""

    OVERRIDE = {'actions_auto_allowed': [{'workflow': 'ios.yml', 'why': 'the iOS build runs only on macOS'}]}

    def declare(self, content=None):
        folder = os.path.join(self.project, '.claude', 'toolkit-override')
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, 'supervision.json')
        with open(path, 'w') as handle:
            handle.write(content if isinstance(content, str) else json.dumps(content or self.OVERRIDE))
        return path

    def override_cli(self, *args):
        import subprocess
        return subprocess.run([sys.executable, str(REPO_ROOT / 'global/scripts/project-override'), *args],
                              cwd=self.project, capture_output=True, text=True, env=self.env)

    def setUp(self):
        super().setUp()
        self.option(actions_manual_only=True)
        self.ios = self.workflow('ios.yml', 'on:\n  push:\n    tags: ["v*"]\n')
        self.ci = self.workflow('ci.yml', 'on: pull_request\n')

    def test_a_new_declaration_is_pending_until_the_developer_approves_it(self):
        self.declare()
        r = self.workflows()
        self.assertEqual(r.returncode, 1)
        lines = r.stdout.splitlines()
        self.assertIn(f'AUTO {self.ios} push', lines, 'pending: still automatic and still offending')
        self.assertIn(f"PENDING {self.ios} — the iOS build runs only on macOS (declared; waits for the owner's "
                      'approval)', lines)
        data = json.loads(self.workflows('--json').stdout)
        self.assertEqual(data['allowed'], [])
        self.assertEqual([(row['workflow'], row['path']) for row in data['pending']], [('ios.yml', self.ios)])
        self.assertEqual([row.get('pending') for row in data['auto'] if row['path'] == self.ios],
                         ['the iOS build runs only on macOS'])
        self.approve()
        r = self.workflows()
        lines = r.stdout.splitlines()
        self.assertIn(f'ALLOWED {self.ios} push — the iOS build runs only on macOS', lines)
        self.assertIn(f'AUTO {self.ci} pull_request', lines)
        self.assertFalse([line for line in lines if line.startswith(('AUTO', 'PENDING')) and 'ios.yml' in line])

    def test_a_declaration_made_before_the_order_keeps_working_without_an_approval(self):
        os.remove(os.path.join(self.state, 'entries-baseline.json'))
        path = self.declare()
        os.utime(path, (1000, 1000))
        data = json.loads(self.workflows('--json').stdout)
        self.assertEqual([row['path'] for row in data['allowed']], [self.ios])
        self.assertEqual(data['pending'], [])
        self.assertFalse(os.path.exists(os.path.join(self.state, 'approved.json')), 'nothing was approved')
        self.declare({'actions_auto_allowed': self.OVERRIDE['actions_auto_allowed'] + [
            {'workflow': 'ci.yml', 'why': 'runs the contract probes on every pull request'}]})
        data = json.loads(self.workflows('--json').stdout)
        self.assertEqual([row['path'] for row in data['allowed']], [self.ios], 'the old one stays in force')
        self.assertEqual([row['workflow'] for row in data['pending']], ['ci.yml'], 'the new one waits')

    def test_a_pending_declaration_is_listed_even_without_its_workflow(self):
        os.remove(self.ios)
        os.remove(self.ci)
        self.declare()
        r = self.workflows('--json')
        data = json.loads(r.stdout)
        self.assertEqual((r.returncode, data['auto']), (0, []), 'nothing starts on its own')
        self.assertEqual([row['workflow'] for row in data['pending']], ['ios.yml'])

    def test_all_allowed_exits_zero(self):
        os.remove(self.ci)
        self.declare()
        self.approve()
        r = self.workflows('--json')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(json.loads(r.stdout)['allowed'][0]['why'], 'the iOS build runs only on macOS')

    def test_the_supervisor_may_withdraw_it_without_anybody(self):
        path = self.declare()
        self.approve()
        self.assertEqual(len(json.loads(self.workflows('--json').stdout)['allowed']), 1)
        with open(path, 'w') as handle:
            json.dump({'actions_auto_allowed': []}, handle)
        data = json.loads(self.workflows('--json').stdout)
        self.assertEqual((data['allowed'], data['pending'], len(data['auto'])), ([], [], 2))

    def test_a_filler_reason_stays_auto_and_the_detector_says_why(self):
        for why in ('needed', 'x', 'TODO', '<reason>', 'for the CI', 'todo todo todo todo todo',
                    'x x x x x x x x x x x x'):
            with self.subTest(why=why):
                self.declare({'actions_auto_allowed': [{'workflow': 'ios.yml', 'why': why}]})
                r = self.workflows('--json')
                data = json.loads(r.stdout)
                self.assertEqual(r.returncode, 1)
                self.assertIn(self.ios, [row['path'] for row in data['auto']])
                self.assertEqual(data['allowed'], [])
                self.assertEqual(len(data['notes']), 1, data['notes'])
                self.assertIn('actions_auto_allowed is not in force', data['notes'][0])
                self.assertIn('ios.yml: "why" is', data['notes'][0])
                check = self.override_cli('check')
                self.assertEqual(check.returncode, 1, check.stdout)
                self.assertIn('actions_auto_allowed', check.stdout)

    def test_a_bad_entry_voids_only_itself_and_the_detector_names_it(self):
        self.declare({'actions_auto_allowed': [{'workflow': 'ios.yml', 'why': 'the iOS build runs only on macOS'}]})
        self.approve()
        self.declare({'actions_auto_allowed': [
            {'workflow': 'ios.yml', 'why': 'the iOS build runs only on macOS'},
            {'workflow': 'ci.yml', 'why': 'todo todo todo todo todo'}]})
        r = self.workflows('--json')
        data = json.loads(r.stdout)
        self.assertEqual(r.returncode, 1)
        self.assertEqual([row['path'] for row in data['allowed']], [self.ios], 'the good entry stays in force')
        self.assertEqual([row['path'] for row in data['auto']], [self.ci], 'the bad one is still AUTO')
        self.assertEqual(len(data['notes']), 1, data['notes'])
        self.assertIn('ci.yml: "why" is too short to be a reason', data['notes'][0])
        self.assertNotIn('ios.yml', data['notes'][0])
        check = self.override_cli('check')
        self.assertEqual(check.returncode, 1, check.stdout)
        self.assertIn('ci.yml', check.stdout)

    def test_a_malformed_entry_is_a_problem_and_the_key_counts_as_absent(self):
        bad = ({'actions_auto_allowed': [{'workflow': 'ios.yml'}]},
               {'actions_auto_allowed': [{'workflow': ' ', 'why': 'the iOS build runs only on macOS'}]},
               {'actions_auto_allowed': ['ios.yml']},
               {'actions_auto_allowed': [{'workflow': '.github/workflows/ios.yml', 'why': 'x'}]},
               {'actions_auto_allowed': {'ios.yml': 'x'}})
        for content in bad:
            with self.subTest(content=content):
                self.declare(content)
                r = self.override_cli('check')
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn('actions_auto_allowed', r.stdout)
                self.assertEqual(json.loads(self.workflows('--json').stdout)['allowed'], [])

    def test_the_key_is_listed_as_granted_entry_by_entry(self):
        table = json.loads(self.override_cli('keys', '--json').stdout)
        self.assertEqual(table['supervision']['actions_auto_allowed']['class'], 'grant-each')
        self.declare()
        self.assertIn("ios.yml: NOT in force: waits for the owner's approval", self.override_cli('show').stdout)


class SignalAndGateTest(sl.TitlesBase):
    """Piece 1.3: `beat` shows the AUTO lines, `wait` announces a set once, the Stop hook blocks it at most twice."""

    def setUp(self):
        super().setUp()
        self.env.update(SUPERVISOR_SESSIONS_DIR=self.mkdir('cli-sessions'), SUPERVISOR_SELFTEST_NO_REPORT='1',
                        SUPERVISOR_SELFTEST_NO_TITLES='1')
        self.record('local_sup', 'Supervisora de demo', titleSource='tool', cliSessionId='cli-sup')
        self.write_config(actions_manual_only=True)
        self.take_lock()
        self.state = seal(self.env)
        self.queue = self.mkdir('ask-queue')
        self.env.update(ASK_QUEUE_DIR=self.queue, ASK_QUEUE_BIN=str(REPO_ROOT / 'global/scripts/ask-queue'))
        folder = os.path.join(self.repo_dir, '.github', 'workflows')
        os.makedirs(folder)
        self.ci = os.path.join(folder, 'ci.yml')
        with open(self.ci, 'w') as handle:
            handle.write('on: push\n')

    def write_config(self, **values):
        with open(os.path.join(self.config, 'supervision.json'), 'w') as handle:
            json.dump(values, handle)

    def add(self, name, body):
        path = os.path.join(self.repo_dir, '.github', 'workflows', name)
        with open(path, 'w') as handle:
            handle.write(body)
        return path

    def beat(self):
        return self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup')

    def wait(self):
        return self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--timeout', '3', '--interval',
                            '0.2')

    def stop(self, active=False, extra_env=None):
        payload = {'hook_event_name': 'Stop', 'session_id': 'cli-sup', 'cwd': self.repo_dir, 'stop_hook_active': active,
                   'last_assistant_message': 'Sigo con la supervisión.',
                   'background_tasks': [{'status': 'running', 'command':
                                         '~/.claude/scripts/supervisor-lock wait --owner local_sup --timeout 600'}]}
        r = self.run_cli('hook', stdin=json.dumps(payload), env=extra_env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        return json.loads(r.stdout)['reason'] if r.stdout.strip() else ''

    def test_beat_prints_the_auto_lines_on_stderr(self):
        r = self.beat()
        self.assertIn(f'AUTO {self.ci} push', r.stderr)
        self.assertNotIn('AUTO', r.stdout)

    def test_beat_is_silent_with_the_option_off(self):
        self.write_config(actions_manual_only=False)
        self.assertNotIn('AUTO', self.beat().stderr)

    def test_beat_does_not_list_a_manual_workflow(self):
        os.remove(self.ci)
        self.add('release.yml', 'on: workflow_dispatch\n')
        self.assertNotIn('AUTO', self.beat().stderr)

    def test_wait_ends_with_actions_once_per_distinct_set(self):
        first = self.wait()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn(f'ACTIONS 1 {self.ci}', first.stdout)
        again = self.wait()
        self.assertNotIn('ACTIONS', again.stdout, 'the same set is announced once')
        other = self.add('nightly.yml', 'on:\n  schedule:\n    - cron: "0 3 * * *"\n')
        third = self.wait()
        self.assertIn(f'ACTIONS 2 {self.ci},{other}', third.stdout)

    def queued(self):
        items = []
        for path in glob.glob(os.path.join(self.queue, '*.jsonl')):
            with open(path) as handle:
                items += [json.loads(line) for line in handle if line.strip()]
        return items

    def declare(self, entries):
        folder = os.path.join(self.repo_dir, '.claude', 'toolkit-override')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'supervision.json'), 'w') as handle:
            json.dump({'actions_auto_allowed': entries}, handle)

    def test_wait_registers_each_pending_exception_once_for_the_final_batch(self):
        import subprocess
        self.declare([{'workflow': 'ci.yml', 'why': 'runs the contract probes on every pull request'}])
        self.assertIn('ACTIONS 1', self.wait().stdout, 'still AUTO while it waits')
        self.wait()
        items = self.queued()
        self.assertEqual(len(items), 1, items)
        item = items[0]
        self.assertEqual((item['default'], item['status']), ('No aprobarla', 'open'))
        self.assertEqual(item['admitted'], 'authorization', 'with no reason no dialog could show it to him')
        self.assertTrue(item['blocks'].startswith('nada'), item['blocks'])
        self.assertIn('ci.yml', item['question'])
        self.assertIn('runs the contract probes on every pull request', item['question'])
        self.assertIn('--entry "ci.yml" supervision', item['question'], 'his yes approves only this exception')
        self.assertIn('Decisión del desarrollador', item['why'])
        due = subprocess.run([sys.executable, str(REPO_ROOT / 'global/scripts/ask-queue'), 'list', '--due', '--json'],
                             capture_output=True, text=True, env=self.env, cwd=self.tmp)
        self.assertEqual(due.returncode, 0, due.stderr)
        self.assertNotIn(item['id'], due.stdout, 'never in a partial batch')
        for path in glob.glob(os.path.join(self.queue, '*.jsonl')):
            os.remove(path)
        self.wait()
        self.assertEqual(self.queued(), [], 'an entry already registered is never registered again')
        self.declare([{'workflow': 'ci.yml', 'why': 'runs the contract probes on every pull request to main'}])
        self.wait()
        self.assertEqual(len(self.queued()), 1, 'a changed reason is a new entry')

    def test_an_approved_or_old_exception_is_never_queued(self):
        self.declare([{'workflow': 'ci.yml', 'why': 'runs the contract probes on every pull request'}])
        import subprocess
        r = subprocess.run([sys.executable, str(REPO_ROOT / 'global/scripts/project-override'), 'approve', '--note',
                            'his order', 'supervision'], cwd=self.repo_dir, capture_output=True, text=True,
                           env=self.env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn('ACTIONS', self.wait().stdout)
        self.assertEqual(self.queued(), [])

    def test_a_queue_that_cannot_be_reached_never_stops_the_detector(self):
        self.env['ASK_QUEUE_BIN'] = os.path.join(self.tmp, 'missing-ask-queue')
        self.declare([{'workflow': 'ci.yml', 'why': 'runs the contract probes on every pull request'}])
        r = self.wait()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('ACTIONS 1', r.stdout)
        self.env['ASK_QUEUE_BIN'] = str(REPO_ROOT / 'global/scripts/ask-queue')
        self.wait()
        self.assertEqual(len(self.queued()), 1, 'retried at the next scan')

    def test_wait_says_nothing_with_the_option_off_or_no_auto_workflow(self):
        self.write_config(actions_manual_only=False)
        self.assertNotIn('ACTIONS', self.wait().stdout)
        self.write_config(actions_manual_only=True)
        os.remove(self.ci)
        self.assertNotIn('ACTIONS', self.wait().stdout)

    def test_stop_blocks_twice_per_set_with_the_remedy_then_leaves_it(self):
        self.assertEqual(self.stop(active=True), '', 'a retry of the same stop is never blocked again')
        reason = self.stop()
        self.assertIn(self.ci, reason)
        for word in ('workflow_dispatch', 'gh workflow disable', 'cloud-tests', 'actions_auto_allowed', 'supervisora',
                     'panel', 'project-override approve', 'No aprobarla', 'no la vuelves a registrar'):
            self.assertIn(word, reason)
        for word in ('vale en cuanto', 'lo decides tú'):
            self.assertNotIn(word, reason)
        self.assertIn(self.ci, self.stop())
        self.assertEqual(self.stop(), '', 'the third time nothing blocks: no loop')
        self.add('nightly.yml', 'on: schedule\n')
        self.assertIn('nightly.yml', self.stop(), 'another set blocks again')

    def test_stop_does_not_block_with_the_option_off_or_a_clean_project(self):
        self.write_config(actions_manual_only=False)
        self.assertEqual(self.stop(), '')
        self.write_config(actions_manual_only=True)
        os.remove(self.ci)
        self.assertEqual(self.stop(), '')

    def test_stop_does_not_block_a_paused_project(self):
        fake = os.path.join(self.tmp, 'fake-pause')
        with open(fake, 'w') as handle:
            handle.write('def paused_marker(path):\n    return {"paused_at": "2026-12-01T10:00:00+01:00"}\n')
        self.assertEqual(self.stop(extra_env={'PROJECT_PAUSE_BIN': fake}), '')


HOOK = str(REPO_ROOT / 'global/hooks/actions-trigger-gate')


class HookTest(WorkflowsBase):
    """Piece 1.4: the PreToolUse hook denies writing a workflow whose resulting content starts on its own."""

    def setUp(self):
        super().setUp()
        self.option(actions_manual_only=True)
        self.env['ACTIONS_TRIGGER_GATE_STATE'] = self.mkdir('gate-state')
        self.path = os.path.join(self.project, '.github', 'workflows', 'ci.yml')

    def call(self, tool, tool_input, **extra):
        import subprocess
        payload = dict({'tool_name': tool, 'session_id': 's', 'cwd': self.project, 'tool_input': tool_input}, **extra)
        r = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True,
                           env=self.env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)['hookSpecificOutput']['permissionDecisionReason'] if r.stdout.strip() else ''

    def write(self, content, path=None):
        return self.call('Write', {'file_path': path or self.path, 'content': content})

    def test_a_write_with_an_automatic_trigger_is_denied_with_the_remedy(self):
        reason = self.write('on:\n  push:\n    branches: [main]\n')
        self.assertIn('would start on its own (push)', reason)
        for word in ('workflow_dispatch', 'cloud-tests', 'actions_auto_allowed', 'supervisor', 'developer approves',
                     'project-override approve'):
            self.assertIn(word, reason)
        for word in ('in force as written', 'no approval'):
            self.assertNotIn(word, reason)

    def test_manual_workflows_and_other_files_pass(self):
        self.assertEqual(self.write('on:\n  workflow_dispatch:\n'), '')
        self.assertEqual(self.write('on: [workflow_dispatch, workflow_call]\n'), '')
        self.assertEqual(self.write('on: push\n', os.path.join(self.project, 'docs', 'ci.yml')), '')
        self.assertEqual(self.write('on: push\n', os.path.join(self.project, '.github', 'workflows', 'ci.txt')), '')
        self.assertEqual(self.write('name: no trigger\n'), '', 'an unreadable `on` is never denied')
        self.assertEqual(self.call('Read', {'file_path': self.path}), '')

    def test_the_option_off_is_silent(self):
        self.option(actions_manual_only=False)
        self.assertEqual(self.write('on: push\n'), '')

    def test_a_relative_path_is_read_against_the_cwd(self):
        self.assertIn('would start on its own', self.write('on: push\n', '.github/workflows/ci.yml'))

    def test_edit_judges_the_resulting_content(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, 'w') as handle:
            handle.write('on:\n  push:\n  workflow_dispatch:\njobs: {}\n')
        keeps = self.call('Edit', {'file_path': self.path, 'old_string': 'jobs: {}', 'new_string': 'jobs: {a: 1}'})
        self.assertIn('(push)', keeps, 'the file keeps its push trigger')
        fixes = self.call('Edit', {'file_path': self.path, 'old_string': '  push:\n', 'new_string': ''})
        self.assertEqual(fixes, '')
        adds = self.call('Edit', {'file_path': self.path, 'old_string': '  workflow_dispatch:',
                                  'new_string': '  workflow_dispatch:\n  schedule:'})
        self.assertIn('push, schedule', adds)

    def test_multiedit_applies_every_edit_in_order(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, 'w') as handle:
            handle.write('on: [push, schedule]\n')
        both = self.call('MultiEdit', {'file_path': self.path, 'edits': [
            {'old_string': 'push, ', 'new_string': ''}, {'old_string': 'schedule', 'new_string': 'workflow_dispatch'}]})
        self.assertEqual(both, '')
        one = self.call('MultiEdit', {'file_path': self.path, 'edits': [{'old_string': 'push, ', 'new_string': ''}]})
        self.assertIn('(schedule)', one)

    def test_exempt_paths_do_not_apply(self):
        self.option(actions_manual_only=True, actions_exempt_paths=[self.project])
        self.assertEqual(self.write('on: push\n'), '')

    def test_a_declared_workflow_passes_only_once_approved_and_nothing_else(self):
        folder = os.path.join(self.project, '.claude', 'toolkit-override')
        os.makedirs(folder)
        with open(os.path.join(folder, 'supervision.json'), 'w') as handle:
            json.dump(AllowListTest.OVERRIDE, handle)
        ios = os.path.join(self.project, '.github', 'workflows', 'ios.yml')
        self.assertIn('would start on its own', self.write('on: push\n', ios), 'declared, not approved: denied')
        self.approve()
        self.assertEqual(self.write('on: push\n', ios), '', 'approved: in force')
        self.assertIn('would start on its own', self.write('on: push\n'), 'ci.yml is not on the list')

    def test_a_declaration_made_before_the_order_still_passes(self):
        os.remove(os.path.join(self.state, 'entries-baseline.json'))
        folder = os.path.join(self.project, '.claude', 'toolkit-override')
        os.makedirs(folder)
        path = os.path.join(folder, 'supervision.json')
        with open(path, 'w') as handle:
            json.dump(AllowListTest.OVERRIDE, handle)
        os.utime(path, (1000, 1000))
        ios = os.path.join(self.project, '.github', 'workflows', 'ios.yml')
        self.assertEqual(self.write('on: push\n', ios), '')

    def test_it_never_breaks_a_session(self):
        import subprocess
        for raw in ('{not json', '[]', '', 'null'):
            r = subprocess.run([sys.executable, HOOK], input=raw, capture_output=True, text=True, env=self.env)
            self.assertEqual((r.returncode, r.stdout), (0, ''), raw)
        self.assertEqual(self.call('Write', {'content': 'on: push\n'}), '', 'no path')
        self.assertEqual(self.call('Write', 'oops'), '', 'tool_input is not an object')


class DeclarationGateTest(sl.TitlesBase):
    """Who may write `actions_auto_allowed`: the project's supervisor (lock owner) or a session nobody supervises; a
    supervised child or the questions session is told that its supervisor decides."""

    ENTRY = [{'workflow': 'deps.yml', 'why': 'builds the cloud test image when the lock file changes'}]

    def setUp(self):
        super().setUp()
        self.env.update(SUPERVISOR_SESSIONS_DIR=self.mkdir('cli-sessions'), ACTIONS_TRIGGER_GATE_STATE=self.mkdir('gs'))
        with open(os.path.join(self.config, 'supervision.json'), 'w') as handle:
            json.dump({'actions_manual_only': True}, handle)
        self.record('local_sup', 'Supervisora de demo', titleSource='tool', cliSessionId='cli-sup')
        self.take_lock()
        self.path = os.path.join(self.repo_dir, '.claude', 'toolkit-override', 'supervision.json')

    def call(self, session, tool, tool_input, cwd=None):
        import subprocess
        payload = {'tool_name': tool, 'session_id': session, 'cwd': cwd or self.repo_dir, 'tool_input': tool_input}
        r = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True,
                           env=self.env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)['hookSpecificOutput']['permissionDecisionReason'] if r.stdout.strip() else ''

    def write(self, session, content, path=None, cwd=None):
        return self.call(session, 'Write', {'file_path': path or self.path, 'content': json.dumps(content)}, cwd)

    def existing(self, content):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, 'w') as handle:
            json.dump(content, handle)

    def test_a_supervised_child_is_told_that_its_supervisor_decides(self):
        reason = self.write('cli-child', {'actions_auto_allowed': self.ENTRY})
        self.assertIn("decided by the project's supervisor", reason)
        self.assertIn('actions_auto_allowed', reason)
        for word in ('ask-queue', 'owner'):
            self.assertNotIn(word, reason)
        rel = self.call('cli-child', 'Write', {'file_path': '.claude/toolkit-override/supervision.json',
                                               'content': json.dumps({'actions_auto_allowed': self.ENTRY})})
        self.assertIn("decided by the project's supervisor", rel, 'a relative path is the same file')

    def test_the_supervisor_declares_it(self):
        self.assertEqual(self.write('cli-sup', {'actions_auto_allowed': self.ENTRY}), '')

    def test_a_session_nobody_supervises_declares_it(self):
        other = self.repo('other')
        path = os.path.join(other, '.claude', 'toolkit-override', 'supervision.json')
        self.assertEqual(self.write('cli-free', {'actions_auto_allowed': self.ENTRY}, path=path, cwd=other), '')

    def test_the_questions_session_does_not_declare_it(self):
        self.record('local_box', 'Preguntas de la supervisión de demo', cliSessionId='cli-box')
        self.assertIn("decided by the project's supervisor", self.write('cli-box', {'actions_auto_allowed': self.ENTRY}))

    def test_a_child_may_edit_the_other_keys(self):
        self.existing({'actions_auto_allowed': self.ENTRY})
        self.assertEqual(self.write('cli-child', {'actions_auto_allowed': self.ENTRY, 'deploy_excluded': True}), '')
        edit = self.call('cli-child', 'Edit', {'file_path': self.path, 'old_string': '"actions_auto_allowed"',
                                               'new_string': '"deploy_excluded": true, "actions_auto_allowed"'})
        self.assertEqual(edit, '')
        removes = self.call('cli-child', 'Edit', {'file_path': self.path, 'old_string': 'deps.yml',
                                                  'new_string': 'other.yml'})
        self.assertIn("decided by the project's supervisor", removes, 'changing the entry is a decision too')

    DENIED = "decided by the project's supervisor"

    def existing_raw(self, data):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, 'wb') as handle:
            handle.write(data if isinstance(data, bytes) else data.encode('utf-8'))

    def test_option_off_and_other_files_pass(self):
        other = os.path.join(self.repo_dir, '.claude', 'toolkit-override', 'cloud-tests.json')
        self.assertEqual(self.write('cli-child', {'actions_auto_allowed': self.ENTRY}, path=other), '')
        with open(os.path.join(self.config, 'supervision.json'), 'w') as handle:
            json.dump({'actions_manual_only': False}, handle)
        self.assertEqual(self.write('cli-child', {'actions_auto_allowed': self.ENTRY}), '')

    def test_a_result_that_is_not_json_passes_when_the_file_declared_nothing(self):
        self.assertEqual(self.call('cli-child', 'Write', {'file_path': self.path, 'content': '{not json'}), '',
                         'no file yet: nothing is declared, nothing is lost')
        self.existing({'deploy_excluded': True})
        self.assertEqual(self.call('cli-child', 'Write', {'file_path': self.path, 'content': '{not json'}), '')
        self.existing_raw('{garbage')
        self.assertEqual(self.call('cli-child', 'Write', {'file_path': self.path, 'content': '[1, 2'}), '')

    def test_a_current_file_that_is_not_json_declares_nothing(self):
        """Write `{` first and the JSON with the key afterwards: the second write adds the key and is denied."""
        for current in ('{', '', '   \n', '[]', 'null', '"x"', b'\xff\xfe\x00', '\ufeff{'):
            with self.subTest(current=current):
                self.existing_raw(current)
                self.assertIn(self.DENIED, self.write('cli-child', {'actions_auto_allowed': self.ENTRY}))
                self.assertEqual(self.write('cli-sup', {'actions_auto_allowed': self.ENTRY}), '', 'the supervisor passes')
                self.assertEqual(self.write('cli-child', {'deploy_excluded': True}), '', 'another key is none of its business')

    def test_a_byte_order_mark_is_tolerated_when_reading(self):
        self.existing_raw('\ufeff' + json.dumps({'actions_auto_allowed': self.ENTRY}))
        edit = self.call('cli-child', 'Edit', {'file_path': self.path, 'old_string': '{"actions_auto_allowed"',
                                               'new_string': '{"deploy_excluded": true, "actions_auto_allowed"'})
        self.assertEqual(edit, '', 'the key is as it was: a child may edit the rest')
        removes = self.call('cli-child', 'Write', {'file_path': self.path, 'content': '\ufeff{}'})
        self.assertIn(self.DENIED, removes)

    def test_a_child_cannot_erase_a_declaration_with_something_that_is_not_json(self):
        self.existing({'actions_auto_allowed': self.ENTRY})
        for content in ('{', '', 'garbage', '[]', json.dumps({'actions_auto_allowed': 'x'}), '{}'):
            with self.subTest(content=content):
                self.assertIn(self.DENIED, self.call('cli-child', 'Write', {'file_path': self.path, 'content': content}))
        broken = self.call('cli-child', 'Edit', {'file_path': self.path, 'old_string': '[{', 'new_string': '{'})
        self.assertIn(self.DENIED, broken, 'an edit that breaks the JSON removes the declaration')
        self.assertEqual(self.call('cli-sup', 'Write', {'file_path': self.path, 'content': '{'}), '',
                         'the supervisor owns the file')
        same = self.call('cli-child', 'Write', {'file_path': self.path, 'content': json.dumps(
            {'actions_auto_allowed': self.ENTRY}, indent=4)})
        self.assertEqual(same, '', 'the same declaration, other formatting')

    def test_every_spelling_of_the_path_is_the_same_file(self):
        folder = os.path.dirname(self.path)
        os.makedirs(folder, exist_ok=True)
        link = os.path.join(self.repo_dir, 'innocent.json')
        os.symlink(self.path, link)
        dirlink = os.path.join(self.repo_dir, 'overrides')
        os.symlink(folder, dirlink)
        spellings = (folder + '//supervision.json', folder + '/./supervision.json',
                     os.path.join(self.repo_dir, '.claude', 'x', '..', 'toolkit-override', 'supervision.json'),
                     os.path.join(dirlink, 'supervision.json'), link, '.claude//toolkit-override/./supervision.json')
        for spelling in spellings:
            with self.subTest(path=spelling):
                self.assertIn(self.DENIED, self.write('cli-child', {'actions_auto_allowed': self.ENTRY}, path=spelling))
                self.assertEqual(self.write('cli-sup', {'actions_auto_allowed': self.ENTRY}, path=spelling), '')

    def test_the_workflow_path_is_normalised_too(self):
        folder = os.path.join(self.repo_dir, '.github', 'workflows')
        os.makedirs(folder)
        for spelling in (folder + '/./ci.yml', os.path.join(self.repo_dir, '.github', 'x', '..', 'workflows', 'ci.yml'),
                         os.path.join(self.repo_dir, '.github', 'workflows', '', 'ci.yml')):
            with self.subTest(path=spelling):
                reason = self.call('cli-child', 'Write', {'file_path': spelling, 'content': 'on: push\n'})
                self.assertIn('would start on its own', reason)

    def test_the_project_of_the_file_decides_not_the_cwd_of_the_session(self):
        elsewhere = self.mkdir('elsewhere')          # not under any lock
        reason = self.write('cli-child', {'actions_auto_allowed': self.ENTRY}, cwd=elsewhere)
        self.assertIn(self.DENIED, reason, 'a child whose cwd is outside the project writes the project file')
        self.assertEqual(self.write('cli-sup', {'actions_auto_allowed': self.ENTRY}, cwd=elsewhere), '')
        rel = self.call('cli-child', 'Write', {'file_path': os.path.relpath(self.path, elsewhere),
                                               'content': json.dumps({'actions_auto_allowed': self.ENTRY})}, cwd=elsewhere)
        self.assertIn(self.DENIED, rel)
        for stray in (os.path.dirname(self.repo_dir), '/', os.path.expanduser('~')):
            self.assertIn(self.DENIED, self.write('cli-child', {'actions_auto_allowed': self.ENTRY}, cwd=stray), stray)

    def test_the_supervisor_of_another_project_does_not_decide_here(self):
        other = self.repo('other')
        self.record('local_sup2', 'Supervisora de other', titleSource='tool', cliSessionId='cli-sup2', cwd=other)
        r = self.run_cli('acquire', '--dir', other, '--session', 'local_sup2')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(self.DENIED, self.write('cli-sup2', {'actions_auto_allowed': self.ENTRY}),
                      'it holds a lock, but not the lock of the project of this file')
        mine = os.path.join(other, '.claude', 'toolkit-override', 'supervision.json')
        self.assertEqual(self.write('cli-sup2', {'actions_auto_allowed': self.ENTRY}, path=mine, cwd=other), '')

    def test_a_linked_worktree_of_the_supervised_project_is_the_same_project(self):
        import subprocess
        linked = os.path.join(self.tmp, 'linked')
        subprocess.run(['git', '-C', self.repo_dir, 'worktree', 'add', '-q', '-b', 'x', linked], check=True,
                       capture_output=True, env=self.env)
        path = os.path.join(linked, '.claude', 'toolkit-override', 'supervision.json')
        self.assertIn(self.DENIED, self.write('cli-child', {'actions_auto_allowed': self.ENTRY}, path=path, cwd=linked))
        self.assertEqual(self.write('cli-sup', {'actions_auto_allowed': self.ENTRY}, path=path, cwd=linked), '')

    def test_a_stale_supervisor_of_the_project_may_still_declare(self):
        """`session_role` calls the owner of a stale lock `free`: nobody supervises, so nobody is kept from it."""
        # a lock whose heartbeat is older than its TTL but within the stale-supervision window
        lock = glob.glob(os.path.join(self.home, '.claude', 'supervisor', 'locks', '*.json'))[0]
        with open(lock) as handle:
            data = json.load(handle)
        data['heartbeat'] = (datetime.datetime.now().astimezone() - datetime.timedelta(hours=3)).isoformat(timespec='seconds')
        with open(lock, 'w') as handle:
            json.dump(data, handle)
        self.assertEqual(self.write('cli-sup', {'actions_auto_allowed': self.ENTRY}), '')
        self.assertIn(self.DENIED, self.write('cli-child', {'actions_auto_allowed': self.ENTRY}),
                      'a stale lock still supervises its project')


class GateFailureTest(unittest.TestCase):
    """The hook never breaks a session: when it cannot tell, it lets the call through and says why in errors.log."""

    def setUp(self):
        import importlib.machinery
        self.tmp = tempfile.mkdtemp(prefix='actions-gate-')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        loader = importlib.machinery.SourceFileLoader('actions_trigger_gate_under_test', HOOK)
        spec = importlib.util.spec_from_loader(loader.name, loader)
        self.hook = importlib.util.module_from_spec(spec)
        loader.exec_module(self.hook)
        self.hook.STATE_DIR = os.path.join(self.tmp, 'state')
        self.hook._load_config = lambda piece, defaults: {'actions_manual_only': True, 'actions_exempt_paths': []}
        self.path = os.path.join(self.tmp, 'p', '.claude', 'toolkit-override', 'supervision.json')
        self.payload = {'tool_name': 'Write', 'session_id': 'child', 'cwd': self.tmp, 'tool_input': {
            'file_path': self.path, 'content': json.dumps({'actions_auto_allowed': [{'workflow': 'a.yml',
                                                                                      'why': 'only this can build it'}]})}}

    def run_hook(self):
        out = io.StringIO()
        with mock.patch('sys.stdout', out):
            self.hook.decide(self.payload)
        return out.getvalue()

    def errors(self):
        try:
            with open(os.path.join(self.hook.STATE_DIR, 'errors.log')) as handle:
                return handle.read()
        except OSError:
            return ''

    def test_main_swallows_whatever_decide_raises(self):
        with mock.patch.object(self.hook, 'decide', side_effect=RuntimeError('boom')), \
                mock.patch('sys.stdin', io.StringIO(json.dumps(self.payload))), mock.patch('sys.stdout', io.StringIO()) as out:
            self.assertEqual(self.hook.main(), 0)
        self.assertEqual(out.getvalue(), '')
        self.assertIn('RuntimeError: boom', self.errors())

    def test_a_lock_lookup_that_fails_lets_the_write_through_and_says_so(self):
        import supervisor.lock
        with mock.patch.object(supervisor.lock, 'all_lock_files', side_effect=OSError('no lock directory')):
            self.assertEqual(self.run_hook(), '')
        self.assertIn('OSError: no lock directory', self.errors())
        self.assertIn('allow-unknown-role', self.decisions())

    def test_a_role_that_cannot_be_computed_lets_the_write_through_and_says_so(self):
        import supervisor.lock
        import supervisor.session_roles
        lock = {'key': 'k', 'checkout': self.tmp, 'heartbeat': '2999-01-01T00:00:00+00:00', 'state': 'running'}
        with mock.patch.object(supervisor.lock, 'all_lock_files', return_value=[lock]), \
                mock.patch.object(supervisor.lock, 'lock_containing', return_value=lock), \
                mock.patch.object(supervisor.session_roles, 'session_role', side_effect=ValueError('no role')):
            self.assertEqual(self.run_hook(), '')
        self.assertIn('ValueError: no role', self.errors())
        self.assertIn('allow-unknown-role', self.decisions())

    def test_a_missing_supervision_library_lets_the_write_through(self):
        with mock.patch.dict(sys.modules, {'supervisor': None, 'supervisor.lock': None, 'supervisor.session_roles': None}):
            self.assertEqual(self.run_hook(), '')
        self.assertIn('allow-unknown-role', self.decisions())

    def test_a_denial_is_still_a_denial_when_the_role_is_known(self):
        import supervisor.lock
        import supervisor.session_roles
        lock = {'key': 'k', 'checkout': self.tmp}
        with mock.patch.object(supervisor.lock, 'all_lock_files', return_value=[lock]), \
                mock.patch.object(supervisor.lock, 'lock_still_supervises', return_value=True), \
                mock.patch.object(supervisor.lock, 'lock_containing', return_value=lock), \
                mock.patch.object(supervisor.session_roles, 'session_role', return_value=('supervised', lock)):
            out = self.run_hook()
        self.assertIn("decided by the project's supervisor", out)
        self.assertIn('deny-declare-supervised', self.decisions())

    def decisions(self):
        try:
            with open(os.path.join(self.hook.STATE_DIR, 'decisions.log')) as handle:
                return handle.read()
        except OSError:
            return ''


class TextsTest(unittest.TestCase):
    """Every shipped text about an automatic workflow says the supervisor declares it and the developer approves it
    (his decision); the criterion lives in the skill's reference, not in its core. Reads
    files only."""

    SKILL = REPO_ROOT / 'global/skills/supervisa-sesiones'
    IN_FORCE_AS_WRITTEN = re.compile(r'in force as (soon as )?(it is )?written|nobody approves|without any approval|'
                                     r'no approval needed|vale en cuanto (la |lo )?(está|escrib)|nunca se le pide al due|'
                                     r'lo decides tú', re.I)

    def shipped(self):
        roots = [REPO_ROOT / 'global', REPO_ROOT / 'README.md']
        for root in roots:
            for path in ([root] if root.is_file() else sorted(p for p in root.rglob('*') if p.is_file())):
                try:
                    yield path, path.read_text(encoding='utf-8')
                except (UnicodeDecodeError, OSError):
                    continue

    def test_the_reload_step_reverses_the_old_one(self):
        """What that step asked for stands in the row of its signal: an automatic workflow goes, and only his approval keeps one."""
        text = (self.SKILL / 'reference/vigilancia.md').read_text(encoding='utf-8')
        (row,) = [line for line in text.splitlines() if line.startswith('| `ACTIONS <n> <rutas>`')]
        for word in ('$L workflows', 'PENDING', 'deja solo `workflow_dispatch`', 'solo vale cuando él aprueba', 'actions-trigger-gate'):
            self.assertIn(word, row)
        self.assertIsNone(self.IN_FORCE_AS_WRITTEN.search(row))

    def test_no_paragraph_about_the_key_says_it_needs_no_approval(self):
        for path, text in self.shipped():
            for block in re.split(r'\n\s*\n|\n(?=\s*(?:[-*|]|\d+\.)\s)', text):
                if 'actions_auto_allowed' in block:
                    with self.subTest(file=str(path.relative_to(REPO_ROOT)), block=block[:80]):
                        self.assertIsNone(self.IN_FORCE_AS_WRITTEN.search(block), block)

    def test_the_criterion_is_in_the_reference_and_not_in_the_core(self):
        text = (self.SKILL / 'reference/vigilancia.md').read_text(encoding='utf-8')
        start = text.index('### Workflows automáticos: la declara la supervisora y la aprueba el desarrollador')
        section = text[start:text.index('\n### ', start + 4)]
        for word in ('actions_auto_allowed', 'cloud-tests', 'panel', 'project-override approve', 'No aprobarla',
                     'PENDING'):
            self.assertIn(word, section)
        row = next(line for line in text.splitlines() if line.startswith('| `ACTIONS'))
        for word in ('PENDING', 'aprueba'):
            self.assertIn(word, row)
        self.assertNotIn('actions_auto_allowed', (self.SKILL / 'SKILL.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
