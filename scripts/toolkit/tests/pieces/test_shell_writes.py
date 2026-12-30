"""The files a shell command changes, read from its text (SR4, SR5 of supervised-session-roles)."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

LIB = Path(__file__).resolve().parents[4] / 'global' / 'scripts' / 'lib' / 'supervisor'
sys.path.insert(0, str(LIB))
import shell_writes  # noqa: E402
sys.path.remove(str(LIB))

DIFF = '--- a/src/a.py\n+++ b/src/a.py\n@@ -1 +1 @@\n-1\n+2\n'


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(os.path.realpath(temp.name))
        for name in ('src/a.py', 'src/b.py', 'docs/c.md'):
            self.file(name)

    def file(self, name, text='1\n'):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def paths(self, command, cwd=None):
        """The files changed below the root, relative to it; the others as they are."""
        root = str(self.root) + os.sep
        found = shell_writes.changes(command, cwd or str(self.root)).paths
        return sorted(p[len(root):] if p.startswith(root) else p for p in found)

    def check(self, table):
        for command, expected in table:
            with self.subTest(command=command):
                self.assertEqual(self.paths(command), sorted(expected))


class RedirectionTest(Base):
    def test_each_operator(self):
        self.check([(f'echo x {op} src/a.py', ['src/a.py']) for op in ('>', '>>', '>|', '&>', '&>>', '1>', '2>>', '>&', '<>')])
        self.check([('echo x >src/a.py', ['src/a.py']), ('>src/a.py echo x', ['src/a.py']), ('> src/a.py', ['src/a.py']),
                    ('cmd >out 2>err', ['err', 'out']), ('cmd > out 2>&1', ['out']), ('cmd >&2', []), ('cmd 2>&-', [])])

    def test_quotes_and_comments(self):
        self.check([('echo "a > b"', []), ("echo 'a > b'", []), (r'echo a \> b', []), ('echo a # > b', []),
                    ('echo a#b > c', ['c']), ('echo x > "my file"', ['my file']), (r'echo x > my\ file', ['my file']),
                    ("echo $'a\\'b > c' > d", ['d']), ('echo "it\'s" > d', ['d'])])

    def test_the_text_after_a_newline_or_a_comment_still_counts(self):
        self.check([('echo a # it\'s > b\necho > c', ['c']), ('echo a \\\n > c', ['c'])])

    def test_heredocs(self):
        self.check([("cat > n.md <<'EOF'\nrm src/a.py\necho > x\nEOF\n", ['n.md']),
                    ('cat <<EOF > n.md\n$(touch t)\nEOF\necho > m', ['m', 'n.md', 't']),
                    ("cat <<'EOF' > n.md\n$(touch t)\nEOF", ['n.md']),
                    ('cat <<-EOF > n.md\n\tx\n\tEOF\necho > m', ['m', 'n.md']),
                    ('cat <<A <<B > n\nrm q\nA\nrm r\nB\ntouch s', ['n', 's']),
                    ('bash <<EOF\nrm src/a.py\nEOF', ['src/a.py']),
                    ("python3 - <<'EOF'\nopen('a > b')\nEOF", []),
                    ('cat <<EOF\na > b', [])])

    def test_substitutions(self):
        self.check([('echo $(echo x > src/a.py)', ['src/a.py']), ('echo "$(echo x > src/a.py)"', ['src/a.py']),
                    ('echo `echo x > src/a.py`', ['src/a.py']), ('X=$(echo x | tee src/a.py)', ['src/a.py']),
                    ("echo '$(echo x > src/a.py)'", []), ('diff <(sort a > s1) b', ['s1']),
                    ('echo $(( 3 > 2 ))', []), ('(( a > b ))', []), ('[[ a > b ]]', []), ('if [[ a > b ]]; then touch c; fi', ['c'])])

    def test_a_target_that_cannot_be_known_is_left_out(self):
        self.check([('echo > $UNKNOWN_NAME_X', []), ('echo > "$(mktemp)"', []), ('T=$(mktemp); echo > $T', []),
                    ('cd "$UNKNOWN_NAME_X" && echo > a.py', []), ('cd - && echo > a.py', []),
                    (f'cd "$UNKNOWN_NAME_X"; echo > {self.root}/z', ['z'])])

    def test_text_a_shell_would_refuse(self):
        self.check([("echo 'a > b", []), ('echo "$(a > b', []), ('', []), ('   ', []), ('>', []), (';;;', []), ('((', [])])
        for value in (None, 3, ['a'], 'x' * (1 << 19), '$(' * 4000, '(' * 5000, '\0 > a'):
            shell_writes.changes(value, str(self.root))


class CommandTest(Base):
    def test_each_command(self):
        self.check([
            ('tee src/a.py', ['src/a.py']), ('echo x | tee -a src/a.py src/b.py', ['src/a.py', 'src/b.py']),
            ("sed -i 's/1/2/' src/a.py src/b.py", ['src/a.py', 'src/b.py']), ("sed -i.bak -e s/1/2/ src/a.py", ['src/a.py']),
            ('sed -Ei s/1/2/ src/a.py', ['src/a.py']), ('sed --in-place=.b s/1/2/ src/a.py', ['src/a.py']),
            ('sed -n -i -f x.sed src/a.py', ['src/a.py']), ('sed s/1/2/ src/a.py', []),
            ("perl -pi -e 's/1/2/' src/a.py", ['src/a.py']), ("perl -i.bak -pe 's/1/2/' src/a.py", ['src/a.py']),
            ("perl -ne 'print' src/a.py", []), ('perl -Ilib -i x.pl src/a.py', ['src/a.py']),
            ('cp x src/new.py', ['src/new.py']), ('cp x y src', ['src/x', 'src/y']), ('cp -r x src/', ['src/x']),
            ('cp -t src x y', ['src/x', 'src/y']), ('cp --target-directory=src x', ['src/x']), ('cp -T x src', ['src']),
            ('mv src/a.py src/z.py', ['src/a.py', 'src/z.py']), ('mv src/a.py docs', ['docs/a.py', 'src/a.py']),
            ('rm -rf src/a.py docs', ['docs', 'src/a.py']), ('rm -- -x', ['-x']), ('unlink src/a.py', ['src/a.py']),
            ('install -m 644 x src/new.py', ['src/new.py']), ('install -d src/n', []),
            ('ln -s x src/l', ['src/l']), ('ln -sf ../x', ['x']), ('touch -d now src/a.py', ['src/a.py']),
            ('truncate -s 0 src/a.py', ['src/a.py']), ('dd if=x of=src/a.py bs=1', ['src/a.py']),
            ('git rm -q src/a.py', ['src/a.py']), ('git rm --cached src/a.py', []),
            ('git mv src/a.py src/z.py', ['src/a.py', 'src/z.py']), ('git -C src mv a.py z.py', ['src/a.py', 'src/z.py']),
            ('find src -name "*.py" -delete', ['src/*']), ('find src -exec sed -i s/1/2/ {} +', ['src/*']),
            ('find src -exec grep x {} \\;', [])])

    def test_patches(self):
        self.file('p.diff', DIFF)
        self.check([('patch -p1 < p.diff', ['src/a.py']), ('patch -i p.diff', ['src/a.py']), ('patch -p1 --dry-run < p.diff', []),
                    (f"patch -p1 <<'EOF'\n{DIFF}EOF", ['src/a.py']), ('patch src/b.py p.diff', ['src/b.py']),
                    ('patch -d src -p2 -i ../p.diff', []), ('patch -p1 < nothing.diff', [])])

    def test_git_patches_and_picks_in_a_repository(self):
        git = Repo(self.root)
        git('add', '-A'), git('commit', '-qm', 'one')
        self.file('src/a.py', '2\n')
        git('commit', '-qam', 'two')
        self.file('p.diff', DIFF)
        self.check([('git apply p.diff', ['src/a.py']), ('cd docs && git apply ../p.diff', ['src/a.py']),
                    ('git apply --check p.diff', []), ('git apply --stat p.diff', []), ('git am p.diff', ['src/a.py']),
                    ('git am --abort', []), ('git cherry-pick HEAD', ['src/a.py']), ('git cherry-pick HEAD~1..HEAD', ['src/a.py']),
                    ('git cherry-pick --abort', []), ('git cherry-pick nothing', []),
                    ('echo x > "$(git rev-parse --show-toplevel)/src/a.py"', ['src/a.py']), ('echo x > "$(pwd)/z"', ['z'])])

    def test_the_folder_is_followed(self):
        self.check([('cd src && printf x > a.py', ['src/a.py']), ('cd src; cd ..; touch z', ['z']),
                    ('(cd src; touch y); touch z', ['src/y', 'z']), ('pushd src; touch y', ['src/y']),
                    ('bash -c "cd src; touch y"; touch z', ['src/y', 'z']), (f'cd {self.root}/docs && touch y', ['docs/y']),
                    ('cd src || exit; touch y', ['src/y']), ('eval "cd src"; touch y', ['src/y'])])

    def test_variables_and_loops(self):
        self.check([('F=src/a.py; echo > $F', ['src/a.py']), ('D=src && echo > "${D}/a.py"', ['src/a.py']),
                    ('for f in src/a.py src/b.py; do sed -i s/1/2/ "$f"; done', ['src/a.py', 'src/b.py']),
                    ('for f in src/*.py; do echo > $f; done', ['src/a.py', 'src/b.py']), ('rm src/*.py', ['src/a.py', 'src/b.py']),
                    ('touch src/{x,y}.py', ['src/x.py', 'src/y.py']), ('rm "src/*.py"', ['src/*.py']),
                    ('export F=z; echo > $F', ['z']), ('echo > ${UNKNOWN_NAME_X:-z}', ['z'])])

    def test_a_pattern_costs_no_walk_of_the_disk(self):
        """`**` is a plain `*` in a shell, and what a program that changes nothing is given is not looked up."""
        self.file('src/deep/down/z.py')
        self.check([('rm **/*.py', ['src/a.py', 'src/b.py'])])
        with mock.patch.object(shell_writes.glob, 'iglob', side_effect=AssertionError('the disk was read')):
            self.check([('ls **/*.md', []), ('cat /usr/*/README | grep -l x ~/*/*/package.json', []), ('git log -- *.py', []),
                        ('grep x *.py $(echo > z) > y', ['y', 'z'])])

        def endless(*_args, **_options):
            yield from ['/x/y'] * 10000
            raise AssertionError('too much was read')
        with mock.patch.object(shell_writes.glob, 'iglob', endless):
            self.assertEqual(self.paths('rm *'), ['*', '/x/y'])

    def test_a_pattern_with_too_many_files_stands_for_them_all(self):
        for n in range(70):
            self.file(f'many/f{n:02}.txt')
        found = self.paths('rm many/*')
        self.assertIn('many/*', found)
        self.assertLessEqual(len(found), shell_writes.MAX_ALTERNATIVES)

    def test_wrappers_and_nested_shells(self):
        self.check([(f'{before} tee src/a.py', ['src/a.py']) for before in (
            'sudo -u x', 'env A=1', 'A=1', 'nice -n 5', 'timeout 5', 'timeout -k 1 5', 'nohup', 'command', 'exec', 'time',
            'stdbuf -oL', 'flock -w 3 l', 'heavy-job run --kind x -- ', 'setsid', 'if true; then', 'xargs -n 1', '!')])
        self.check([('bash -c "tee src/a.py"', ['src/a.py']), ("sh -lc 'echo > src/a.py'", ['src/a.py']),
                    ('bash -c "bash -c \'echo > src/a.py\'"', ['src/a.py']), ('eval "echo > src/a.py"', ['src/a.py']),
                    ('true && { echo > src/a.py; }', ['src/a.py']), ('a() { echo > src/a.py; }; a', ['src/a.py']),
                    ('bash <<< "echo > src/a.py"', ['src/a.py']), ('ssh host "echo > src/a.py"', []),
                    ('docker exec c sh -c "echo > src/a.py"', []), ('ssh host cat x > src/a.py', ['src/a.py'])])

    def test_what_else_it_reports(self):
        found = shell_writes.changes('cd src && openspec new change my-change', str(self.root))
        self.assertEqual(found.created, [(str(self.root / 'src'), 'my-change')])
        found = shell_writes.changes('npx openspec new change my-change', str(self.root))
        self.assertEqual(found.created, [(str(self.root), 'my-change')])
        for command in ('~/.claude/scripts/supervisor-lock role support --why "a b"', 'supervisor-lock role support --why "a b"',
                        'bash -c "supervisor-lock role support --why \'a b\'"', 'python3 /x/supervisor-lock role support --why "a b"'):
            self.assertEqual(shell_writes.changes(command, str(self.root)).lock_calls, [['role', 'support', '--why', 'a b']], command)
        self.assertEqual(shell_writes.changes('echo supervisor-lock role', str(self.root)).lock_calls, [])
        self.assertEqual(shell_writes.changes('cd src; make; git -C ../docs log', str(self.root)).folders,
                         [str(self.root), str(self.root / 'src'), str(self.root / 'docs')])
        found = shell_writes.changes('mkdir -p app/openspec/changes/one/specs/a openspec/changes/archive/x src/n', str(self.root))
        self.assertEqual((found.created, found.paths), ([(str(self.root / 'app'), 'one')], []))


class Repo:
    def __init__(self, root):
        self.root = root
        self.env = {'HOME': str(root), 'PATH': os.environ['PATH'], 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}
        self('init', '-q', '-b', 'main')

    def __call__(self, *args, ok=(0,)):
        done = subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.test', *args], env=self.env,
                              cwd=str(self.root), capture_output=True, text=True)
        assert done.returncode in ok, done.stderr
        return done.stdout


class CommitTest(Base):
    def setUp(self):
        super().setUp()
        self.git = Repo(self.root)
        self.git('add', '-A')
        self.git('commit', '-qm', 'one')

    def commits(self, command, cwd=None):
        found = shell_writes.changes(command, cwd or str(self.root)).commits
        return sorted(os.path.relpath(p, self.root) for commit in found for p in shell_writes.committed(commit))

    def test_what_is_staged(self):
        self.assertEqual(self.commits('git commit -m x'), [])
        self.file('src/a.py', '2\n'), self.file('src/b.py', '2\n'), self.file('new.py')
        self.git('add', 'src/a.py', 'new.py')
        self.assertEqual(self.commits('git commit -m "x > y"'), ['new.py', 'src/a.py'])
        self.assertEqual(self.commits('git commit -qm x', cwd=str(self.root / 'docs')), ['new.py', 'src/a.py'])
        self.assertEqual(self.commits('git commit --dry-run'), [])

    def test_all_paths_and_folder(self):
        self.file('src/a.py', '2\n'), self.file('src/b.py', '2\n')
        for command, expected in (
                ('git commit -am x', ['src/a.py', 'src/b.py']), ('git commit --all -m x', ['src/a.py', 'src/b.py']),
                ('git commit -m a', []), ('git commit -m x src/a.py', ['src/a.py']), ('git commit -m x -- src/b.py', ['src/b.py']),
                ('cd src && git commit -m x a.py', ['src/a.py']), ('git -C src commit -m x b.py', ['src/b.py']),
                (f'cd / && git -C {self.root} commit -am x', ['src/a.py', 'src/b.py']),
                ('git -c core.x=y commit -am x', ['src/a.py', 'src/b.py'])):
            with self.subTest(command=command):
                self.assertEqual(self.commits(command), expected)

    def test_an_amend_counts_what_it_adds(self):
        self.file('src/a.py', '2\n')
        self.git('commit', '-qam', 'two')
        self.assertEqual(self.commits('git commit --amend -m better'), [])
        self.file('src/b.py', '3\n')
        self.git('add', '-A')
        self.assertEqual(self.commits('git commit --amend --no-edit'), ['src/b.py'])

    def test_a_merge_counts_what_differs_from_both_sides(self):
        self.git('switch', '-qc', 'mine')
        self.file('docs/c.md', 'mine\n')
        self.git('commit', '-qam', 'mine')
        self.git('switch', '-q', 'main')
        self.file('docs/c.md', 'theirs\n'), self.file('src/a.py', 'theirs\n')
        self.git('commit', '-qam', 'theirs')
        self.git('switch', '-q', 'mine')
        self.git('merge', 'main', ok=(1,))
        self.file('docs/c.md', 'theirs\n')
        self.assertEqual(self.commits('git add -A && git commit --no-edit'), [])
        self.file('docs/c.md', 'both\n'), self.file('src/new.py')
        self.assertEqual(self.commits('git add -A && git commit --no-edit'), ['docs/c.md', 'src/new.py'])
        (self.root / 'src/new.py').unlink()
        self.git('add', '-A')
        self.assertEqual(self.commits('git commit --no-edit'), ['docs/c.md'])
        self.file('src/b.py', 'slipped in\n')
        self.git('add', '-A')
        self.assertEqual(self.commits('git commit --no-edit'), ['docs/c.md', 'src/b.py'])

    def test_what_the_command_itself_adds(self):
        self.file('.gitignore', 'build/\n')
        self.git('add', '-A')
        self.git('commit', '-qm', 'two')
        self.file('src/a.py', '2\n'), self.file('src/new.py'), self.file('docs/new.md'), self.file('build/x')
        (self.root / 'src/b.py').unlink()
        every = ['docs/new.md', 'src/a.py', 'src/b.py', 'src/new.py']
        for command, expected in (
                ('git add -A && git commit -m x', every), ('git add --all; git commit -m x', every),
                ('git stage -A && git commit -m x', every), ('git add . && git commit -m x', every),
                ('cd docs && git add -A && git commit -m x', every), ('cd docs && git add . && git commit -m x', ['docs/new.md']),
                ('git -C src add new.py && git commit -m x', ['src/new.py']),
                ('git add -A src && git commit -m x', every[1:]), ("git add '*.md' && git commit -m x", ['docs/new.md']),
                ('git add src/*.py && git commit -m x', ['src/a.py', 'src/new.py']),
                ("git add -A ':!src' && git commit -m x", ['docs/new.md']), ('git add :/src && git commit -m x', every[1:]),
                ('git add -u && git commit -m x', ['src/a.py', 'src/b.py']), ('git add -vA && git commit -m x', every),
                ('git add -f build && git commit -m x', ['build/x']), ('git add build/x && git commit -m x', []),
                ('git add -A && git commit -m x src/new.py', ['src/new.py']), ('git commit -m x src/new.py', []),
                ('git add docs && git commit -am x', ['docs/new.md', 'src/a.py', 'src/b.py']),
                ('git add docs && git commit -m x src/a.py', ['src/a.py']),
                ('git add docs && git commit -i -m x src/a.py', ['docs/new.md', 'src/a.py']),
                ('bash -c "git add docs" && git commit -m x', ['docs/new.md']),
                ('git add -n . && git commit -m x', []), ('git add && git commit -m x', []), ('git add -A', []),
                ('git commit -m x && git add -A', []), ('git add $UNKNOWN_NAME_X && git commit -m x', every),
                ('git add -A && git commit --dry-run', [])):
            with self.subTest(command=command):
                self.assertEqual(self.commits(command), expected)

    def test_a_set_that_cannot_be_resolved_is_everything_it_could_hold(self):
        for n in range(90):
            self.file(f'many/f{n:02}.txt')
        self.git('add', '-A')
        self.git('commit', '-qm', 'many')
        self.file('many/f79.txt', '2\n'), self.file('src/a.py', '2\n'), self.file('src/new.py')
        some, every, known = ['many/f79.txt'], ['many/f79.txt', 'src/a.py', 'src/new.py'], ['many/f79.txt', 'src/a.py']
        for command, expected in (
                ('git add many/* && git commit -m x', some), ('git add -- many/*.txt; git commit -m x', some),
                ('git commit -m x many/*', some), ('git add many/{f,g}* && git commit -m x', some),
                ('for f in many/*; do git add "$f"; done; git commit -m x', some),
                ('git add $(git ls-files -m) && git commit -m x', every), ('git add `cat list` && git commit -m x', every),
                ('git add -u $(cat list) && git commit -m x', known), ('git add src/a.py "$X_NOT_SET" && git commit -m x', every),
                ('git ls-files -m | xargs git add && git commit -m x', every), ('xargs -a list git add; git commit -m x', every),
                ('git ls-files -m | xargs -I{} git add {} && git commit -m x', every),
                ('git ls-files -m | xargs -I % sh -c "git add %" && git commit -m x', every),
                ('git ls-files -m | xargs --replace git add {} && git commit -m x', every),
                ("git ls-files -m | xargs sh -c 'git add \"$@\"' _ && git commit -m x", every),
                ('f=docs; git ls-files -m | while read -r f; do git add "$f"; done; git commit -m x', every),
                ('git add --pathspec-from-file=list && git commit -m x', every),
                ('git add --pathspec-from-file list && git commit -m x', every),
                ('git diff --name-only | git add --pathspec-from-file=- && git commit -m x', every),
                ('find src -name "*.py" -exec git add {} + && git commit -m x', every[1:]),
                ('git -C "$X_NOT_SET" add -A && git commit -m x', every),
                ('git commit -m x $(git ls-files -m)', known), ('git commit -m x --pathspec-from-file=list', known),
                ('git ls-files -m | xargs git commit -m x', known),
                ('git add docs && git commit -m "$(cat message)"', []), ('git commit -m"$(cat message)"', []),
                ('git commit --message="$(cat message)"', []), ('git ls-files -m | xargs git add', []),
                ('git ls-files -m | xargs grep x; git commit -m x', [])):
            with self.subTest(command=command):
                self.assertEqual(self.commits(command), expected)

    def test_it_says_when_a_commit_cannot_be_resolved(self):
        for command, vague in (('git add $(cat l) && git commit -m x', True), ('git commit -m x $(cat l)', True),
                               ('git add -A && git commit -m x', False), ('git add src/* && git commit -m x', False)):
            self.assertIs(shell_writes.changes(command, str(self.root)).commits[0].vague, vague, command)

    def test_what_is_added_to_another_repository_is_not_in_this_commit(self):
        with tempfile.TemporaryDirectory() as other:
            Repo(Path(os.path.realpath(other)))
            Path(other, 'n.py').write_text('1')
            self.assertEqual(self.commits(f'git -C {other} add -A && git commit -m x'), [])

    def test_no_repository_and_a_first_commit(self):
        with tempfile.TemporaryDirectory() as other:
            self.assertEqual(shell_writes.committed(shell_writes.Commit(other, False, False, ())), [])
            other = os.path.realpath(other)
            git = Repo(Path(other))
            Path(other, 'n.py').write_text('1')
            git('add', '-A')
            self.assertEqual(shell_writes.committed(shell_writes.Commit(other, False, False, ())), [os.path.join(other, 'n.py')])


READING = r'''
grep -n "a > b" src/a.py 2>/dev/null
grep -rn 'x >> y' src | head -20
rg "sed -i" src
cat src/a.py
head -n 5 src/a.py && tail -5 src/b.py
sed -n '1,20p' src/a.py
sed -n -e 's/a > b/c/p' src/a.py
sed 's/i/j/' src/a.py | sort | uniq -c
awk '$1 > 3 {print $2}' src/a.py
awk 'NR>1' src/a.py
perl -ne 'print if $. > 3' src/a.py
ls -la src > /dev/null
ls src 2>&1 | wc -l
find src -name '*.py' -newer docs/c.md
find src -type f -exec wc -l {} +
find . -name '*.md' | xargs grep -l foo
find src -print0 | xargs -0 -n1 md5sum
git status --short
git log --oneline -5 -- src/a.py
git log --format='%h > %s' | head
git diff HEAD~1 -- src/a.py
git show HEAD:src/a.py
git fetch origin
git merge origin/main
git pull --rebase
git rebase main
git switch develop
git switch -c feature/x
git checkout -- src/a.py
git restore src/a.py
git reset --hard HEAD~1
git stash
git add -A
git push origin HEAD
git branch -d old
git worktree list
git blame src/a.py | cut -c1-80
git rev-parse --show-toplevel
python3 -m pytest src -q -k 'a > b'
python3 -m unittest scripts.x 2>&1 | tail -3
python3 -c "print(1 > 2)"
python3 - <<'EOF'
node -e 'if (a > b) console.log(a >> 2)'
npm test -- --grep "x > y"
npx tsc --noEmit
make test 2>&1 | tail -20
[ 3 -gt 2 ] && echo yes
[[ "$a" > "$b" ]] && echo yes
if (( 3 > 2 )); then echo yes; fi
test -f src/a.py || echo missing
diff src/a.py src/b.py
diff <(sort src/a.py) <(sort src/b.py)
cmp -s src/a.py src/b.py; echo $?
jq '.a > 1' x.json
curl -s http://localhost/x?a=1&b=2
echo "use > to redirect" # not > this
printf '%s\n' "rm -rf src"
echo rm src/a.py
command -v sed -i
which tee
cd src && ls
for f in src/*.py; do echo "$f > x"; done
while read -r l; do echo "$l"; done < src/a.py
ps aux | grep "tee src/a.py"
docker compose exec php sh -c 'echo x > /var/www/a.php'
ssh host 'rm -rf /srv/a'
openspec validate x --strict
~/.claude/scripts/vault-search "how > what" --project demo
T=$(mktemp) && echo x > "$T"
cat > "$(mktemp)" <<< "x > y"
time ls
wc -l < src/a.py
sort src/a.py 2>/dev/null >/dev/null
cp --help
gh pr view 3 --json title --jq '.title > "a"'
tar tzf x.tgz
ddev exec 'rm -f x'
patch --dry-run -p1 < p.diff
sqlite3 db 'select * from t where a > 3'
'''


class ReadOnlyTest(Base):
    def test_reading_testing_and_scratch_commands_change_nothing(self):
        lines = [line for line in READING.strip().split('\n') if line]
        self.assertGreaterEqual(len(lines), 60)
        for line in lines:
            with self.subTest(command=line):
                found = shell_writes.changes(line, str(self.root))
                self.assertEqual([p for p in found.paths if p != '/dev/null'], [])
                self.assertEqual(found.commits, [])

    def test_a_scratch_file_is_reported_where_it_is(self):
        self.assertEqual(self.paths("cat > /tmp/note.md <<'EOF'\nrm src/a.py\nEOF"), ['/tmp/note.md'])


if __name__ == '__main__':
    unittest.main()
