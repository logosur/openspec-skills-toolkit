"""A Python script of global/scripts started with a shell (`bash heavy-job status`) runs as Python, never as shell text.

Only a script that passes the static check of its second line is ever handed to a shell here: the text of an
unprotected one holds real commands."""
import ast
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[4] / 'global' / 'scripts'

# A harmless invocation of each script: (arguments, exit code, text its output holds). Every script needs its own entry,
# written after reading what these arguments do: `--help` is not harmless everywhere (claude-fallback and
# ddev-name-guard hand their arguments to another program).
HELP = ['--help']
PROBES = {
    'access-setup': (HELP, 0, 'access-setup'),
    'account-switch': (HELP, 0, 'usage: account-switch'),
    'actions-launch': (HELP, 0, 'usage: actions-launch'),
    'app-relaunch': (HELP, 0, 'usage: app-relaunch'),
    'ask-queue': (HELP, 0, 'usage: ask-queue'),
    'claude-desktop-provider': (HELP, 2, 'Usage: claude-desktop-provider'),
    'claude-fallback': (['--provider', 'no-such-provider'], 2, 'no reserve provider is called'),
    'claude-sessions-sync': (HELP, 0, 'usage: claude-sessions-sync'),
    'cloud-tests': (HELP, 0, 'usage: cloud-tests'),
    'ddev-name-guard': (HELP, 127, 'cannot find the real ddev'),   # no real ddev: see DDEV_NAME_GUARD_REAL below
    'ddev-name-lease': (HELP, 2, 'ddev-name-lease list'),
    'fallback-mode': (HELP, 0, 'usage: fallback-mode'),
    'fallback-opencode': (HELP, 3, 'takes only --provider'),
    'fallback-opencode-shell': (HELP, 126, 'this shell takes one command'),
    'handoff-guard': (HELP, 2, 'usage: handoff-guard'),
    'heavy-job': (HELP, 0, 'usage: heavy-job'),
    'machine-role': (HELP, 0, 'usage: machine-role'),
    'mailbox': (HELP, 0, 'usage: mailbox'),
    'port-lease': (HELP, 0, 'usage: port-lease'),
    'project-override': (HELP, 0, 'usage: project-override'),
    'project-pause': (HELP, 0, 'usage: project-pause'),
    'resume-approval': (HELP, 0, 'usage: resume-approval'),
    'routines': (HELP, 0, 'usage: routines'),
    'session-nudge': (HELP, 0, 'usage: session-nudge'),
    'stores': (HELP, 0, 'stores'),
    'supervisor-lock': (HELP, 0, 'usage: supervisor-lock'),
    'test-account': (HELP, 0, 'usage: test-account'),
    'usage-watch': (HELP, 0, 'usage: usage-watch'),
    'worktree-location': (HELP, 0, 'usage: worktree-location'),
}
# a piece that can be taken out keeps the probe of its script among its own fixtures, so no shared file names it
for extra in sorted(Path(__file__).resolve().parents[1].glob('fixtures/*/shell_probe.json')):
    PROBES.update({name: tuple(probe) for name, probe in json.loads(extra.read_text(encoding='utf-8')).items()})


def python_scripts():
    found = []
    for path in sorted(SCRIPTS.iterdir()):
        if path.is_file():
            first = path.read_bytes().split(b'\n', 1)[0]
            if first.startswith(b'#!') and b'python' in first:
                found.append(path)
    return found


def exec_line(shebang):
    """The second line a script with this shebang needs, the interpreter's options included."""
    words = shebang[2:].split()
    interpreter = next(i for i, word in enumerate(words) if Path(word).name.startswith('python'))
    return ' '.join(f'"{word}"' for word in ['exec', '/usr/bin/env', 'python3', *words[interpreter + 1:], '$0', '$@'])


def is_protected(path):
    lines = path.read_text(encoding='utf-8').split('\n', 2)
    return len(lines) > 1 and lines[1] == exec_line(lines[0])


def commands_in(source):
    """Words a shell could run if it read the text: the first of each line and each one after a backquote or `$(`."""
    return set(re.findall(r'(?:^\s*|`|\$\()([A-Za-z][\w.-]*)', source, re.M))


class EveryScriptHasTheExecLine(unittest.TestCase):
    def test_the_second_line_hands_a_shell_over_to_python(self):
        self.assertTrue(python_scripts())
        for path in python_scripts():
            with self.subTest(script=path.name):
                lines = path.read_text(encoding='utf-8').split('\n', 2)
                self.assertTrue(is_protected(path),
                                f'{path.name}: a shell given this file would run its text as commands. Add as line 2:\n'
                                f'{exec_line(lines[0])}\nand assign the docstring below it: __doc__ = """..."""')

    def test_the_docstring_is_still_the_modules_doc(self):
        for path in python_scripts():
            if not is_protected(path):
                continue
            with self.subTest(script=path.name):
                source = path.read_text(encoding='utf-8')
                compile(source, path.name, 'exec')   # `from __future__` stays ahead of every other statement
                body = ast.parse(source).body[1:]
                if isinstance(body[0], ast.ImportFrom) and body[0].module == '__future__':
                    body = body[1:]
                self.assertFalse(isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant),
                                 f'{path.name}: the exec line took the docstring\'s place; write __doc__ = """..."""')


class UnderAShell(unittest.TestCase):
    def run_with(self, program, script, home):
        bin_dir = Path(home, 'bin')
        marker = Path(home, 'executed')
        marker.unlink(missing_ok=True)
        env = {'HOME': home, 'PATH': str(bin_dir), 'HEAVY_JOB_DIR': f'{home}/slots', 'XDG_RUNTIME_DIR': home,
               'LC_ALL': 'C.UTF-8', 'PYTHONDONTWRITEBYTECODE': '1', 'DDEV_NAME_GUARD_REAL': f'{home}/no-ddev'}
        done = subprocess.run([shutil.which(program), str(script), *PROBES[script.name][0]], env=env, cwd=home,
                              text=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        return done, marker.read_text() if marker.exists() else ''

    def stand_ins(self, script, home):
        """Harmless programs: if a shell reads the text of the script, what it runs lands in the marker."""
        bin_dir = Path(home, 'bin')
        bin_dir.mkdir()
        names = commands_in(script.read_text(encoding='utf-8')) | {'systemd', 'import', 'npm', 'make', 'docker', 'git',
                                                                  'ddev', 'systemctl', 'claude', 'ssh', 'gh'}
        for name in names - {'python3'}:
            fake = bin_dir / name
            fake.write_text(f'#!/bin/sh\necho {name} >> "{home}/executed"\n')
            fake.chmod(0o755)
        # Only the stand-ins and Python are reachable, so a regression cannot run a real command.
        (bin_dir / 'python3').symlink_to(sys.executable)

    def test_every_script_has_a_probe(self):
        self.assertEqual(sorted(PROBES), [path.name for path in python_scripts()],
                         'PROBES lists each Python script of global/scripts once, with a harmless invocation')

    def test_a_shell_hands_over_to_python(self):
        for script in python_scripts():
            if script.name not in PROBES or not is_protected(script):
                continue   # reported by the two tests above; never handed to a shell
            _, code, text = PROBES[script.name]
            with self.subTest(script=script.name), tempfile.TemporaryDirectory() as home:
                self.stand_ins(script, home)
                expected, _ = self.run_with('python3', script, home)
                self.assertEqual(expected.returncode, code, expected.stderr)
                self.assertIn(text, expected.stderr if code else expected.stdout)
                for shell in ('bash', 'sh'):
                    with self.subTest(script=script.name, shell=shell):
                        done, executed = self.run_with(shell, script, home)
                        self.assertEqual(executed, '')
                        self.assertEqual((done.returncode, done.stdout, done.stderr),
                                         (expected.returncode, expected.stdout, expected.stderr))


if __name__ == '__main__':
    unittest.main()
