"""Tests for global/hooks/actions-launch-gate: the only way through to a GitHub Actions run is the launcher.

The hook runs as a subprocess, with the JSON on stdin and a throwaway HOME that holds the installed launcher.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT

HOOK = str(REPO_ROOT / 'global/hooks/actions-launch-gate')
SKILL = 'expert-ci-cd-github-actions'


def skill_records(skill, call='toolu_1', error=False):
    return [{'type': 'assistant', 'message': {'content': [
                {'type': 'tool_use', 'name': 'Skill', 'id': call, 'input': {'skill': skill}}]}},
            {'type': 'user', 'message': {'content': [
                {'type': 'tool_result', 'tool_use_id': call, 'is_error': error, 'content': 'Launching skill'}]}}]


class GateCase(unittest.TestCase):
    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp(prefix='actions-launch-gate-'))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.transcript = os.path.join(self.home, 'projects', 'sess-1.jsonl')
        self.launcher = self.write('.claude/scripts/actions-launch', '#!/usr/bin/env python3\n')
        self.write(f'.claude/skills/{SKILL}/SKILL.md', '---\nname: x\n---\n')
        self.write('.claude/toolkit/config/actions-launch.json', '{"enabled": true}')
        self.preflight = self.write('.claude/scripts/github-actions-preflight', '#!/bin/sh\n')
        os.chmod(self.preflight, 0o755)
        self.records([])

    def write(self, name, text):
        path = os.path.join(self.home, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as handle:
            handle.write(text)
        return path

    def records(self, records, path=None):
        self.write(path or 'projects/sess-1.jsonl', ''.join(json.dumps(r) + '\n' for r in records))

    def run_hook(self, stdin):
        env = {k: v for k, v in os.environ.items() if not k.startswith(('CLAUDE', 'ACTIONS_LAUNCH'))}
        env['HOME'] = self.home
        return subprocess.run([sys.executable, HOOK], input=stdin if isinstance(stdin, str) else json.dumps(stdin),
                              capture_output=True, text=True, env=env, timeout=30)

    def call(self, command, tool='Bash', **extra):
        return self.run_hook({'tool_name': tool, 'tool_input': {'command': command}, 'session_id': 'sess-1',
                              'cwd': self.home, 'transcript_path': self.transcript, **extra})

    def denied(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout, 'nothing was denied')
        out = json.loads(result.stdout)['hookSpecificOutput']
        self.assertEqual((out['hookEventName'], out['permissionDecision']), ('PreToolUse', 'deny'))
        return out['permissionDecisionReason']

    def allowed(self, result):
        self.assertEqual((result.returncode, result.stdout), (0, ''), result.stderr)


class LaunchTest(GateCase):
    def test_a_launch_is_denied_in_every_tool_that_runs_a_command(self):
        for tool in ('Bash', 'Monitor', 'mcp__terminal__run_in_terminal'):
            with self.subTest(tool=tool):
                self.denied(self.call('timeout 9 gh workflow run a.yml', tool))
        self.allowed(self.call('gh workflow run a.yml', 'Read'))

    def test_the_reason_says_what_to_do_in_one_short_paragraph(self):
        reason = self.denied(self.call('gh run rerun 5'))
        for text in ('gh run rerun', SKILL, 'actions-launch'):
            self.assertIn(text, reason)
        self.assertNotIn('\n', reason)
        self.assertLess(len(reason), 700)

    def test_a_loaded_skill_does_not_open_the_direct_route(self):
        self.records(skill_records(SKILL))
        self.denied(self.call('gh workflow run a.yml'))

    def test_reading_and_mentioning_pass(self):
        for command in ('gh run list', 'echo gh workflow run a.yml', "cat > d.md <<'EOF'\ngh workflow run a.yml\nEOF"):
            with self.subTest(command=command):
                self.allowed(self.call(command))

    def test_a_script_written_before_is_read(self):
        self.write('go.sh', 'gh workflow run a.yml\n')
        self.assertIn('go.sh', self.denied(self.call('bash go.sh')))

    def test_the_tools_of_a_github_server_are_launches_too(self):
        for tool, tool_input, launches in (
                ('mcp__github__run_workflow', {}, True), ('mcp__github__rerun_failed_jobs', {}, True),
                ('mcp__github__rerun_workflow_run', {}, True),
                ('mcp__gh__actions_run_trigger', {'method': 'run_workflow'}, True),
                ('mcp__gh__actions_run_trigger', {'method': 'cancel_workflow_run'}, False),
                ('mcp__github__list_workflow_runs', {}, False)):
            with self.subTest(tool=tool, tool_input=tool_input):
                result = self.run_hook({'tool_name': tool, 'tool_input': tool_input, 'session_id': 'sess-1'})
                self.denied(result) if launches else self.allowed(result)

    def test_every_deny_is_logged(self):
        self.denied(self.call('gh workflow run a.yml'))
        with open(os.path.join(self.home, '.claude/state/actions-launch/gate.log')) as handle:
            self.assertIn('gh workflow run', handle.read())

    def test_what_cannot_be_read_passes(self):
        for stdin in ('{not json', '[]', '{"tool_name": "Bash"}', '{"tool_name": "Bash", "tool_input": {"command": 5}}'):
            with self.subTest(stdin=stdin):
                self.allowed(self.run_hook(stdin))
        self.allowed(self.call('gh workflow run "unterminated'))

    def test_it_is_off_until_the_machine_turns_it_on(self):
        for text in ('{"enabled": false}', '{"enabled": "yes"}', '{}', '{broken'):
            with self.subTest(config=text):
                self.write('.claude/toolkit/config/actions-launch.json', text)
                self.allowed(self.call('gh workflow run a.yml'))
        os.unlink(os.path.join(self.home, '.claude/toolkit/config/actions-launch.json'))
        self.allowed(self.call('gh workflow run a.yml'))
        with open(REPO_ROOT / 'global/config/actions-launch.json') as handle:
            self.assertIs(json.load(handle)['enabled'], False)

    def test_it_is_silent_where_the_preflight_tool_is_not_installed(self):
        os.chmod(self.preflight, 0o644)
        self.allowed(self.call('gh workflow run a.yml'))
        os.unlink(self.preflight)
        self.allowed(self.call('gh workflow run a.yml'))
        self.allowed(self.call(f'{self.launcher} --workflow a.yml --ref main --mode test'))


class SkillTest(GateCase):
    def launch(self, **extra):
        return self.call(f'{self.launcher} --workflow a.yml --ref main --mode test', **extra)

    def test_the_launcher_waits_for_the_skill(self):
        self.assertIn(SKILL, self.denied(self.launch()))
        self.records(skill_records('another-skill'))
        self.denied(self.launch())
        self.records(skill_records(SKILL, error=True))
        self.denied(self.launch())
        self.records([{'type': 'user', 'message': {'content': f'load the skill "{SKILL}" with "Skill"'}}])
        self.denied(self.launch())
        self.records(skill_records(SKILL))
        self.allowed(self.launch())

    def test_the_typed_command_counts_as_loading_it(self):
        self.records([{'type': 'user', 'message': {'content':
                       f'<command-message>x</command-message>\n<command-name>/{SKILL}</command-name>'}}])
        self.allowed(self.launch())

    def test_a_subagent_loads_it_itself(self):
        self.records(skill_records(SKILL))
        self.denied(self.launch(agent_id='a1'))
        self.records(skill_records(SKILL), 'projects/sess-1/subagents/agent-a1.jsonl')
        self.allowed(self.launch(agent_id='a1'))

    def test_an_unreadable_transcript_is_not_a_loaded_skill(self):
        os.unlink(self.transcript)
        self.denied(self.launch())

    def test_its_help_and_its_reports_need_nothing(self):
        for args in ('--help', 'doctor', 'log'):
            with self.subTest(args=args):
                self.allowed(self.call(f'{self.launcher} {args}'))

    def test_a_machine_without_the_skill_is_not_asked_for_it(self):
        shutil.rmtree(os.path.join(self.home, '.claude/skills'))
        self.allowed(self.launch())

    def test_the_launcher_is_not_called_with_another_environment(self):
        self.records(skill_records(SKILL))
        reason = self.denied(self.call(f'HOME=/tmp/x {self.launcher} --workflow a.yml'))
        self.assertIn('HOME', reason)


class SelfTestTest(GateCase):
    def test_the_self_test_passes(self):
        result = subprocess.run([sys.executable, HOOK, '--self-test'], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('0 failed', result.stdout)


if __name__ == '__main__':
    unittest.main()
