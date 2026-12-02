"""Tests for global/hooks/process-kill-gate (PreToolUse gate: a session only kills its own processes).

The hook only reads the command text and the live process table; nothing here runs a kill. Cases that depend on which
processes happen to run on the machine live in the hook's own `--self-test`; these are the ones that hold anywhere:
the shapes the gate must see (wrappers, shells, variables), the desktop killers and the tools it listens to.
"""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT

HOOK = str(REPO_ROOT / 'global/hooks/process-kill-gate')
MARKER = 'zz-no-such-process-marker-4f1c'


def load_hook():
    loader = importlib.machinery.SourceFileLoader('process_kill_gate_under_test', HOOK)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class RunHook(unittest.TestCase):
    def setUp(self):
        self.state = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.state, True)

    def run_hook(self, tool, command, raw=None):
        payload = raw if raw is not None else json.dumps(
            {'tool_name': tool, 'session_id': 't', 'tool_input': {'command': command}})
        env = dict(os.environ, PROCESS_KILL_GATE_STATE=self.state)
        proc = subprocess.run([sys.executable, HOOK], input=payload, capture_output=True, text=True, env=env,
                              timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout) if proc.stdout.strip() else None

    def denied(self, tool, command):
        out = self.run_hook(tool, command)
        self.assertIsNotNone(out, '%s %r was not denied' % (tool, command))
        self.assertEqual(out['hookSpecificOutput']['permissionDecision'], 'deny')
        return out['hookSpecificOutput']['permissionDecisionReason']


class TestToolsListenedTo(RunHook):
    TERMINAL = 'mcp__terminal__run_in_terminal'

    def test_kill_all_is_denied_through_every_shell_tool(self):
        for tool in ('Bash', 'Monitor', self.TERMINAL, 'mcp__other_app__run_in_terminal'):
            with self.subTest(tool=tool):
                self.denied(tool, 'kill -9 -1')

    def test_desktop_killer_is_denied_through_every_shell_tool(self):
        for tool in ('Bash', 'Monitor', self.TERMINAL):
            with self.subTest(tool=tool):
                self.denied(tool, 'loginctl terminate-user "$USER"')

    def test_other_tools_pass(self):
        for tool in ('Read', 'mcp__terminal__read_terminal', 'mcp__terminal__open_terminal_tab', 'Agent'):
            with self.subTest(tool=tool):
                self.assertIsNone(self.run_hook(tool, 'kill -9 -1'))

    def test_input_that_cannot_be_parsed_fails_open(self):
        for raw in ('{not json', '[1]', 'null', '{"tool_name": "Monitor"}',
                    '{"tool_name": "Monitor", "tool_input": "x"}',
                    '{"tool_name": "Monitor", "tool_input": {"ws": {"url": "wss://x"}}}',
                    '{"tool_name": "Monitor", "tool_input": {"command": 7}}', '{"tool_name": 5}'):
            with self.subTest(raw=raw):
                self.assertIsNone(self.run_hook('x', '', raw=raw))


class TestDesktopKillers(RunHook):
    def test_denied(self):
        for command in ('loginctl terminate-user someone', 'sudo loginctl kill-session 3',
                        'loginctl terminate-session self', 'loginctl kill-user someone', 'gnome-session-quit --force',
                        'sudo killall5 -9', 'systemctl --user restart gnome-shell',
                        'systemctl --user stop org.gnome.Shell.service',
                        'systemctl --user kill gnome-session.target', 'sudo systemctl stop gdm',
                        'sudo systemctl restart user-1000.slice', 'busybox killall5'):
            with self.subTest(command=command):
                self.denied('Bash', command)

    def test_harmless_neighbours_pass(self):
        for command in ('loginctl list-sessions', 'loginctl show-session 2',
                        'systemctl --user restart pipewire.service', 'systemctl --user status gnome-shell',
                        'systemctl list-units', 'echo "loginctl terminate-user x"',
                        'grep -rn "gnome-session-quit" docs/', 'git log --grep killall5'):
            with self.subTest(command=command):
                self.assertIsNone(self.run_hook('Bash', command))


@unittest.skipUnless(shutil.which('pgrep'), 'needs pgrep')
class TestShapesTheGateSees(unittest.TestCase):
    """analyse() must register a pattern kill however it is wrapped; the pattern matches nothing on any machine."""

    @classmethod
    def setUpClass(cls):
        cls.hook = load_hook()

    def seen(self, command):
        return bool(self.hook.analyse(command).targets)

    def test_plain(self):
        self.assertTrue(self.seen("pkill -f '%s'" % MARKER))

    def test_shell_command_options(self):
        for shell in ('bash -c', 'bash -lc', 'sh -ic', 'bash -ec', 'zsh -c', 'dash -c', 'bash -o pipefail -c',
                      'bash --norc -c', 'bash -x -c', 'ksh -c', 'busybox sh -c', 'su -c'):
            with self.subTest(shell=shell):
                self.assertTrue(self.seen('%s "pkill -f %s"' % (shell, MARKER)))

    def test_prefixes_before_the_shell_or_the_kill(self):
        for prefix in ('env FOO=1', 'env -i', 'env -u FOO', 'nohup', 'setsid', 'setsid -f', 'timeout 5',
                       'timeout -s KILL 5', 'stdbuf -oL', 'stdbuf -o L', 'nice -n 5', 'nice -5', 'ionice -c 3',
                       'sudo -n', 'command -p', 'exec -a x', 'time -p', 'sudo nohup setsid timeout 3 env A=b'):
            with self.subTest(prefix=prefix):
                self.assertTrue(self.seen('%s bash -c "pkill -f %s"' % (prefix, MARKER)))
                self.assertTrue(self.seen('%s pkill -f %s' % (prefix, MARKER)))

    def test_busybox_applets(self):
        self.assertTrue(self.seen('busybox pkill -f %s' % MARKER))
        self.assertTrue(self.seen('busybox killall %s' % MARKER))

    def test_shell_fed_by_a_pipe(self):
        self.assertTrue(self.seen('echo "pkill -f %s" | bash' % MARKER))
        self.assertTrue(self.seen('printf "pkill -f %s" | sh -s' % MARKER))

    def test_xargs_shell(self):
        self.assertTrue(self.seen('echo x | xargs bash -c "pkill -f %s"' % MARKER))

    def test_text_that_only_mentions_pkill_is_not_a_kill(self):
        for command in ('echo "pkill -f %s"' % MARKER, 'git log --grep "pkill -f %s"' % MARKER,
                        "grep -rn 'pkill -f' src/", "cat > note.md <<'EOF'\npkill -f %s\nEOF" % MARKER):
            with self.subTest(command=command):
                self.assertFalse(self.seen(command))


class TestVariables(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hook = load_hook()

    def test_literal_assignment_is_resolved(self):
        for command in ('PAT=%s; pkill -f "$PAT"' % MARKER, 'export PAT=%s && pkill -f $PAT' % MARKER,
                        "PAT='%s'\npkill -f \"${PAT}\"" % MARKER, 'declare -x PAT=%s; pkill -f "^$PAT"' % MARKER,
                        'A=%s; B=$A; pkill -f "$B"' % MARKER):
            with self.subTest(command=command):
                verdict = self.hook.analyse(command)
                self.assertTrue(verdict.targets, command)
                self.assertFalse(verdict.unresolved, command)

    def test_single_quotes_keep_the_text(self):
        self.assertEqual(self.hook.expand_vars("echo '$PAT' \"$PAT\" ${PAT}", {'PAT': 'x'}), "echo '$PAT' \"x\" x")

    def test_unresolved_pattern_is_flagged(self):
        for command in ('pkill -f "$PAT"', 'pkill -f "$(cat pat.txt)"', 'PAT=$(cat x); pkill -f "$PAT"',
                        'killall "$NAME"', 'kill $(pgrep -f "$X")', 'pgrep -f "$X" | xargs kill',
                        'for p in a; do P=$p; pkill -f "$P"; done', 'read PAT; pkill -f "$PAT"',
                        'PAT=x; unset PAT; pkill -f "$PAT"', 'bash -c \'pkill -f "$X"\''):
            with self.subTest(command=command):
                self.assertTrue(self.hook.analyse(command).unresolved, command)

    def test_own_pid_paths_pass(self):
        for command in ('pkill -P $PID', 'pkill -P "$SERVER_PID"', 'kill $PID', 'kill -9 $PID',
                        'kill $(cat "$PIDFILE")', 'kill $(cat serve.pid)', 'kill $(pgrep -P $$)',
                        'kill "$(cat "$DIR/serve.pid")"'):
            with self.subTest(command=command):
                self.assertFalse(self.hook.analyse(command).unresolved, command)

    def test_denial_text_names_the_remedy(self):
        reason, tag = self.hook.decide('pkill -f "$PAT"', own_root=os.getpid(), session_id='t')
        self.assertEqual(tag, 'deny-unresolved')
        self.assertIn('PID', reason)
        self.assertIn('matar-procesos-solo-propios', reason)


if __name__ == '__main__':
    unittest.main()
