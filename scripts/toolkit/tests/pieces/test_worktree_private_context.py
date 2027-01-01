"""A session worktree does not receive `.claude/context/` of the main checkout.

The desktop app copies every git-ignored file under `.claude/` into a worktree it opens under
`<repo>/.claude/worktrees/`, after the worktree hook returns. `app_copy` stands for it: the same listing, and a writer
that refuses to go through a symbolic link.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
CLI = REPO_ROOT / 'global/scripts/worktree-location'


def app_copy(main, tree):
    entries = [f'.claude/{name}' for name in os.listdir(os.path.join(main, '.claude')) if name != 'worktrees']
    listed = subprocess.run(['git', '-C', main, '--literal-pathspecs', 'ls-files', '-z', '--others', '--ignored',
                             '--exclude-standard', '--', *entries], capture_output=True, text=True, check=True).stdout
    for name in filter(None, listed.split('\0')):
        *parents, leaf = name.split('/')
        at = os.open(tree, os.O_RDONLY | os.O_DIRECTORY)
        try:
            for part in parents:
                try:
                    os.mkdir(part, dir_fd=at)
                except FileExistsError:
                    pass
                step = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=at)
                os.close(at)
                at = step
            out = os.open(leaf, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=at)
            with os.fdopen(out, 'wb') as fh, open(os.path.join(main, name), 'rb') as src:
                shutil.copyfileobj(src, fh)
        except OSError:
            pass
        finally:
            os.close(at)


def reachable(tree):
    """The files a session finds under .claude/, following links (`context.own` is what those links point to)."""
    found = set()
    for root, dirs, names in os.walk(os.path.join(tree, '.claude'), followlinks=True):
        dirs[:] = [d for d in dirs if d != 'context.own']
        found |= {os.path.relpath(os.path.join(root, n), tree) for n in names if os.path.isfile(os.path.join(root, n))}
    return found


class PrivateContextTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='wt-context-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = {'PATH': os.environ['PATH'], 'HOME': self.tmp, 'CLAUDE_WORKTREES_STATE': f'{self.tmp}/state',
                    'CLAUDE_WORKTREES_ROOT': f'{self.tmp}/trees', 'GIT_CONFIG_NOSYSTEM': '1',
                    'GIT_CONFIG_GLOBAL': f'{self.tmp}/gitconfig'}
        Path(self.tmp, 'gitconfig').write_text('[user]\n name = t\n email = t@example.invalid\n')
        self.main = f'{self.tmp}/demo'
        self.put('.gitignore', '.claude/context/\n')
        self.put('.ddev/config.yaml', 'name: demo\n')
        self.git(self.main, 'init', '-q', '-b', 'main')
        self.git(self.main, 'add', '-A')
        self.git(self.main, 'commit', '-qm', 'start')

    def put(self, name, text, top=None):
        path = Path(top or self.main, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def git(self, top, *args):
        return subprocess.run(['git', '-C', top, *args], capture_output=True, text=True, check=True, env=self.env).stdout

    def opened(self, branch='topic'):
        r = subprocess.run([sys.executable, str(CLI), 'add', '--repo', self.main, branch], capture_output=True,
                           text=True, env=self.env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        tree = r.stdout.strip().splitlines()[-1]
        app_copy(self.main, tree)
        return tree

    def test_private_files_stay_in_the_main_checkout(self):
        self.put('.claude/context/private/a.txt', 'secret')
        self.put('.claude/context/b.txt', 'secret')
        tree = self.opened()
        self.assertEqual(reachable(tree), set())
        self.assertEqual(self.git(tree, 'status', '--porcelain'), '')

    def test_the_session_writes_its_own_notes_and_they_stay_in_its_worktree(self):
        self.put('.claude/context/private/a.txt', 'secret')
        tree = self.opened()
        self.put('.claude/context/own/note.md', 'mine', top=tree)
        self.put('.claude/context/private/b.md', 'mine', top=tree)       # under a name the main checkout uses too
        for name in ('own/note.md', 'private/b.md'):
            real = os.path.realpath(os.path.join(tree, '.claude/context', name))
            self.assertTrue(real.startswith(tree + os.sep), real)
            self.assertEqual(Path(real).read_text(), 'mine')
            self.assertFalse(Path(self.main, '.claude/context', name).exists())
        self.assertEqual(self.git(tree, 'status', '--porcelain'), '')

    def test_removing_the_worktree_leaves_the_files_of_the_main_checkout(self):
        self.put('.claude/context/private/a.txt', 'secret')
        self.put('.claude/context/kept/doc.md', 'versioned')
        self.git(self.main, 'add', '-f', '.claude/context/kept/doc.md')
        self.git(self.main, 'commit', '-qm', 'doc')
        self.put('.claude/context/kept/private.txt', 'secret')
        tree = self.opened()
        self.put('.claude/context/private/note.md', 'mine', top=tree)
        for root, dirs, names in os.walk(tree):                          # every link stays inside the worktree
            for path in (os.path.join(root, name) for name in dirs + names):
                if os.path.islink(path):
                    self.assertTrue(os.path.realpath(path).startswith(tree + os.sep), path)
        r = subprocess.run([sys.executable, str(CLI), 'hook-remove'], input=json.dumps({'worktree_path': tree}),
                           capture_output=True, text=True, env=self.env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(tree), r.stderr)
        for name in ('private/a.txt', 'kept/private.txt'):
            self.assertEqual(Path(self.main, '.claude/context', name).read_text(), 'secret')

    def test_what_the_project_lists_on_purpose_arrives(self):
        self.put('.claude/context/private/a.txt', 'secret')
        self.put('.claude/context/shared.txt', 'listed')
        self.put('.worktreeinclude', '.claude/context/shared.txt\n')
        tree = self.opened()
        self.assertEqual(reachable(tree), {'.claude/context/shared.txt'})

    def test_a_context_folder_with_tracked_files(self):
        self.put('.claude/context/kept/doc.md', 'versioned')
        self.git(self.main, 'add', '-f', '.claude/context/kept/doc.md')
        self.git(self.main, 'commit', '-qm', 'doc')
        self.put('.claude/context/kept/private.txt', 'secret')
        self.put('.claude/context/private/a.txt', 'secret')
        tree = self.opened()
        self.assertEqual(reachable(tree), {'.claude/context/kept/doc.md'})
        self.assertEqual(self.git(tree, 'status', '--porcelain'), '')

    def test_a_project_without_context_gets_nothing_new(self):
        tree = self.opened()
        self.assertFalse(os.path.lexists(os.path.join(tree, '.claude/context')))
        self.assertFalse(os.path.lexists(os.path.join(tree, '.claude/context.own')))


if __name__ == '__main__':
    unittest.main()
