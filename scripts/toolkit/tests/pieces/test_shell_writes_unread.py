"""What the reader of shell commands says it could not read, and the commands and shell files it finds (H37, H43)."""
from __future__ import annotations

import unittest

from scripts.toolkit.tests.pieces.test_shell_writes import Base, shell_writes


class UnreadTest(Base):
    def found(self, command, cwd=None):
        return shell_writes.changes(command, cwd or str(self.root))

    def test_what_it_cannot_read_is_said(self):
        for command, reason in (('echo x > "$(make target)"', 'target'), ('ls | xargs rm', 'target'), ('echo x > $UNSET_X', 'target'),
                                ('cp a "$UNSET_X"', 'target'), ('$UNSET_X push', 'program'), ('"$(which git)" push', 'program'),
                                ('eval "$UNSET_X"', 'program'), ('bash -c "$UNSET_X"', 'program'), ('curl x | sh', 'program'),
                                ('bash "$UNSET_X"', 'program'), ('bash <(make script)', 'program'), ('. "$UNSET_X"', 'program'),
                                ("echo 'a", 'syntax'), ('echo "$(echo', 'syntax'), ('x' * (shell_writes.MAX_TEXT + 1), 'long')):
            with self.subTest(command=command[:40]):
                self.assertIn(reason, self.found(command).unread)
        nested = 'git status'
        for _ in range(12):
            nested = f'echo $({nested})'
        self.assertIn('depth', self.found(nested).unread)

    def test_a_plain_command_says_nothing(self):
        for command in ('git status', 'ls > out', "python3 - <<'E'\nx = $(\nE", 'echo "$HOME"', 'echo "$(date)"', 'cat a | grep b',
                        'git commit -m "$(cat text)"', 'make 2>&1 | tail', 'bash -c "ls"', 'echo ls | cat', "bash <<'E'\nls\nE", ''):
            self.assertEqual(self.found(command).unread, [], command)

    def test_it_finds_no_more_than_before(self):
        self.assertFalse(self.found('"$(which git)" push'))
        self.assertFalse(self.found('git push origin main'))


class RunTest(Base):
    def runs(self, command, cwd=None):
        return [(run.prog, run.args) for run in shell_writes.changes(command, cwd or str(self.root)).runs]

    def test_behind_what_hides_it(self):
        for command in ('git push origin main', 'true && git push origin main', 'ls | git push origin main', '(git push origin main)',
                        'if x; then git push origin main; fi', 'echo "$(git push origin main)"', 'echo `git push origin main`',
                        'env A=1 git push origin main', 'A=1 git push origin main', 'timeout 60 git push origin main',
                        'flock -w 9 /tmp/l git push origin main', "flock /tmp/l -c 'git push origin main'",
                        "env -S 'git push origin main'", 'heavy-job run --kind x --label "a b" -- git push origin main',
                        "bash -c 'git push origin main'", "sh -lc 'git push origin main'", "eval 'git push origin main'",
                        "bash <<'E'\ngit push origin main\nE", 'cat <<E\n$(git push origin main)\nE', '/usr/bin/git push origin main',
                        'git -C . push origin main', 'git -c a.b=c push origin main', 'git --no-pager push origin main',
                        'git -c alias.p=push p origin main', "git -c alias.p='!git push origin main' p", 'g=git; $g push origin main',
                        'f() { git push origin main; }; f', 'function f { git push origin main; }; f',
                        "trap 'git push origin main' EXIT", 'coproc git push origin main', 'command git push origin main',
                        'nohup git push origin main &', 'case a in a) git push origin main;; esac', 'git \\\n push origin main',
                        "g''it pu\"sh\" origin main", 'port-lease exec -- git push origin main', 'while :; do git push origin main; done',
                        'find . -maxdepth 0 -exec git push origin main \\;', 'systemd-run --user --unit x git push origin main'):
            with self.subTest(command=command):
                self.assertIn(('git', ['push', 'origin', 'main']), self.runs(command))

    def test_what_only_mentions_it(self):
        for command in ("echo 'git push origin main'", 'echo git push origin main', '# git push origin main', 'ls # git push origin main',
                        "cat <<'E'\ngit push origin main\nE", "cat > n.md <<'E'\n$(git push origin main)\nE", 'grep "git push" a',
                        "python3 - <<'E'\ngit push origin main\nE", 'git log --grep "git push origin main"',
                        'git commit -m "do not git push origin main"', "printf '%s' 'a; git push origin main'"):
            with self.subTest(command=command):
                self.assertFalse([run for run in self.runs(command) if run[0] == 'git' and 'push' in run[1][:1]])

    def test_the_folder_and_the_text(self):
        (self.root / 'sub').mkdir()
        run, = shell_writes.changes('cd sub && git -C .. status', str(self.root)).runs[1:]
        self.assertEqual(run.folder, str(self.root))
        for command in ("python3 - <<'E'\nopen('x')\nE", 'python3 -c "open(\'x\')"', "python3 <<< 'open(\"x\")'"):
            found = [run for run in shell_writes.changes(command, str(self.root)).runs if run.prog == 'python3']
            self.assertIn('open(', found[0].text, command)

    def test_an_unknown_word_is_none(self):
        self.assertEqual(self.runs('git push origin "$UNSET_X"'), [('git', ['push', 'origin', None])])
        self.assertIn(('git', ['push', 'origin', 'main', None]), self.runs('ls | xargs git push origin main'))
        self.assertEqual(self.runs('echo main | xargs git push origin')[1], ('git', ['push', 'origin', None]))

    def test_the_shell_files_it_runs(self):
        for command in ('bash src/x.sh a', 'bash -e src/x.sh', 'source src/x.sh', '. src/x.sh', 'bash < src/x.sh', 'sudo bash src/x.sh',
                        'cd src && bash x.sh', 'bash -o pipefail src/x.sh'):
            found = shell_writes.changes(command, str(self.root))
            self.assertEqual([path for path, _folder in found.scripts], [str(self.root / 'src/x.sh')], command)
            self.assertEqual(found.unread, [], command)
        self.assertEqual(shell_writes.changes('bash -c "ls" src/x.sh', str(self.root)).scripts, [])

    def test_a_shell_file(self):
        def found(name, text, given=True):
            (self.root / name).write_bytes(text)
            return shell_writes.of_script(str(self.root / name), str(self.root), given)
        push = ('git', ['push', 'origin', 'main'])
        for name, text, given in (('a', b'#!/bin/sh\ngit push origin main\n', False), ('b.sh', b'git push origin main', False),
                                  ('c', b'#!/usr/bin/env -S bash -e\ngit push origin main', False), ('d', b'git push origin main', True)):
            self.assertIn(push, [(run.prog, run.args) for run in found(name, text, given).runs], name)
        quiet = found('e.sh', b'#!/bin/bash\n# git push origin main\necho "git push origin main"\n')
        self.assertEqual([run.prog for run in quiet.runs], ['echo'])
        for name, text, given in (('f.py', b'#!/usr/bin/env python3\n', False), ('g', b'ls', False), ('h', b'\x7fELF\0', True),
                                  ('i', b'x' * (shell_writes.MAX_TEXT + 1), True)):
            self.assertIsNone(found(name, text, given), name)
        self.assertIsNone(shell_writes.of_script(str(self.root / 'none'), str(self.root)))


if __name__ == '__main__':
    unittest.main()
