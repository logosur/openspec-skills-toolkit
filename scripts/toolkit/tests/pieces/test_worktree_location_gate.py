"""Tests for global/hooks/worktree-location-gate (PreToolUse gate: worktrees go where the rule says).

The hook runs as a subprocess with synthetic JSON on stdin. HOME points into a temp dir whose
.claude/scripts/worktree-location is a link to the shipped script, CLAUDE_WORKTREES_ROOT is a temp folder and the
repository is a throwaway `git init`: no real worktree is ever created, the hook only reads the command text.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT

HOOK = str(REPO_ROOT / 'global/hooks/worktree-location-gate')
SCRIPT = REPO_ROOT / 'global/scripts/worktree-location'
TERMINAL = 'mcp__terminal__run_in_terminal'


class GateCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='wt-gate-')
        cls.home = os.path.join(cls.tmp, 'home')
        os.makedirs(os.path.join(cls.home, '.claude', 'scripts'))
        os.symlink(SCRIPT, os.path.join(cls.home, '.claude', 'scripts', 'worktree-location'))
        cls.root = os.path.join(cls.tmp, 'worktrees')
        os.makedirs(cls.root)
        cls.repo = os.path.join(cls.tmp, 'projects', 'demo')
        os.makedirs(cls.repo)
        env = dict(os.environ, HOME=cls.home, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
        subprocess.run(['git', 'init', '-q', cls.repo], check=True, env=env)
        cls.env = dict(env, CLAUDE_WORKTREES_ROOT=cls.root, CLAUDE_WORKTREES_STATE=os.path.join(cls.tmp, 'state'),
                       WORKTREE_LOCATION_GATE_STATE=os.path.join(cls.tmp, 'gate-state'),
                       CLAUDE_TOOLKIT_CONFIG_DIR=os.path.join(cls.tmp, 'config'))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_hook(self, command, tool='Bash', cwd=None, raw=None):
        payload = raw if raw is not None else json.dumps(
            {'tool_name': tool, 'cwd': cwd or self.repo, 'tool_input': {'command': command}})
        proc = subprocess.run([sys.executable, HOOK], input=payload, capture_output=True, text=True, env=self.env,
                              timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout) if proc.stdout.strip() else None

    def assert_denied(self, command, **kw):
        out = self.run_hook(command, **kw)
        self.assertIsNotNone(out, 'not denied: %r' % command)
        self.assertEqual(out['hookSpecificOutput']['permissionDecision'], 'deny')
        return out['hookSpecificOutput']['permissionDecisionReason']

    def assert_passes(self, command, **kw):
        self.assertIsNone(self.run_hook(command, **kw), 'denied: %r' % command)

    @property
    def inside(self):
        return os.path.join(self.root, 'demo', 'worktree-feat-20261202')


class TestDenied(GateCase):
    def test_destination_outside_the_folder(self):
        for command in ('git worktree add ../elsewhere -b feat', 'git worktree add /tmp/x', 'git worktree add -b b /tmp/x',
                        'git worktree add --detach /tmp/x HEAD', 'git worktree move old /tmp/z',
                        'git -C %s worktree add /tmp/x' % self.repo):
            with self.subTest(command=command):
                reason = self.assert_denied(command)
                self.assertIn('worktree-location add', reason)

    def test_through_the_other_shell_tools(self):
        for tool in ('Monitor', TERMINAL, 'mcp__other__run_in_terminal'):
            with self.subTest(tool=tool):
                self.assert_denied('git worktree add /tmp/x', tool=tool)

    def test_wrapped_and_chained(self):
        for command in ('sudo git worktree add /tmp/x', 'env A=1 git worktree add /tmp/x',
                        'command git worktree add /tmp/x', 'timeout 5 git worktree add /tmp/x',
                        'echo hi; git worktree add /tmp/x', 'true && git worktree add /tmp/x',
                        'cd /tmp && git -C %s worktree add ../y' % self.repo,
                        'bash -c "git worktree add /tmp/x"', "sh -lc 'git worktree add /tmp/x'",
                        'eval "git worktree add /tmp/x"', '(git worktree add /tmp/x)', '{ git worktree add /tmp/x; }',
                        'if true; then git worktree add /tmp/x; fi', 'FOO=1 git worktree add /tmp/x'):
            with self.subTest(command=command):
                self.assert_denied(command)

    def test_the_word_worktree_location_does_not_excuse_it(self):
        for command in ('git worktree add /tmp/x # worktree-location', 'echo worktree-location; git worktree add /tmp/x',
                        'git worktree add /tmp/x && ~/.claude/scripts/worktree-location where',
                        'git worktree add /tmp/x -b worktree-location', 'git worktree add /tmp/worktree-location'):
            with self.subTest(command=command):
                self.assert_denied(command)

    def test_a_substitution_that_is_not_worktree_location(self):
        self.assert_denied('git worktree add "$(mktemp -d)" -b feat')
        self.assert_denied('git worktree add $(echo worktree-location) -b feat')

    def test_a_variable_that_is_not_from_worktree_location(self):
        self.assert_denied('WT=$(mktemp -d); git worktree add "$WT" -b feat')
        self.assert_denied('git worktree add "$WT" -b feat')

    def test_a_directory_that_is_not_a_repository(self):
        reason = self.assert_denied('git worktree add /tmp/x', cwd=self.tmp)
        self.assertIn('could not tell', reason)


class TestPasses(GateCase):
    def test_destination_inside_the_folder(self):
        self.assert_passes('git worktree add %s -b feat' % self.inside)
        self.assert_passes('git -C %s worktree add -b feat %s' % (self.repo, self.inside))
        self.assert_passes('cd %s && git worktree add %s' % (self.repo, self.inside))

    def test_the_location_script_itself(self):
        for command in ('~/.claude/scripts/worktree-location add feat', 'python3 ~/.claude/scripts/worktree-location where',
                        'worktree-location path feat'):
            with self.subTest(command=command):
                self.assert_passes(command)

    def test_destination_from_the_script(self):
        self.assert_passes('git worktree add $(~/.claude/scripts/worktree-location path feat) -b feat')
        self.assert_passes('git worktree add "$(python3 ~/.claude/scripts/worktree-location path --repo . feat)" -b feat')
        self.assert_passes('git worktree add `~/.claude/scripts/worktree-location path feat` -b feat')
        self.assert_passes('WT=$(~/.claude/scripts/worktree-location path feat); git worktree add "$WT" -b feat')
        self.assert_passes('WT=%s && git worktree add "$WT" -b feat' % self.inside)

    def test_text_that_only_mentions_a_worktree_add(self):
        for command in ('git commit -m "docs: git worktree add /tmp/x is denied"', 'echo "git worktree add /tmp/x"',
                        "printf '%s' 'git worktree add /tmp/x'", 'grep -rn "worktree add /tmp/x" docs/',
                        'git log --grep="git worktree add /tmp/x"', "cat > note.md <<'EOF'\ngit worktree add /tmp/x\nEOF",
                        'cat >> README.md <<EOF\nRun: git worktree add ../x\nEOF',
                        'git commit -F - <<\'EOF\'\nfix: git worktree add ../x\nEOF', 'git worktree list',
                        'git worktree prune', 'git worktree remove %s' % self.inside, 'git worktree lock x',
                        'git status', 'ls'):
            with self.subTest(command=command):
                self.assert_passes(command)

    def test_a_heredoc_read_by_a_shell_is_still_checked(self):
        self.assert_denied("bash <<'EOF'\ngit worktree add /tmp/x\nEOF")


class TestFailsOpen(GateCase):
    def test_not_a_shell_call(self):
        for tool in ('Read', 'Write', 'mcp__terminal__read_terminal', 'mcp__terminal__open_terminal_tab', 'Agent'):
            with self.subTest(tool=tool):
                self.assert_passes('git worktree add /tmp/x', tool=tool)

    def test_payloads_that_cannot_be_parsed(self):
        for raw in ('{not json', '[1]', 'null', '"x"', '{"tool_name": "Monitor"}',
                    '{"tool_name": "Bash", "tool_input": "git worktree add /tmp/x"}',
                    '{"tool_name": "Monitor", "tool_input": {"ws": {"url": "wss://example.test"}}}',
                    '{"tool_name": "Bash", "tool_input": {"command": ["git"]}}', '{"tool_name": 7}',
                    '{"tool_name": "Bash", "cwd": 5, "tool_input": {"command": "ls"}}'):
            with self.subTest(raw=raw):
                self.assert_passes('', raw=raw)

    def test_an_unbalanced_command_does_not_break_the_hook(self):
        for command in ('git worktree add "/tmp/x', "git worktree add '/tmp/x", 'git worktree add $(', 'git worktree add `'):
            with self.subTest(command=command):
                out = self.run_hook(command)
                self.assertTrue(out is None or out['hookSpecificOutput']['permissionDecision'] == 'deny')


if __name__ == '__main__':
    unittest.main()
