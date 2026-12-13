"""Tests for scripts.catalog_copies covering R1 through R4 on throwaway git repositories."""
from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from scripts import catalog_copies


def _git(repo: Path, *args: str) -> str:
    r = subprocess.run(
        ['git', '-C', str(repo), '-c', 'core.quotepath=off', *args],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise AssertionError(f'git {args} failed in {repo}: {r.stderr}')
    return r.stdout


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, 'init', '-b', 'main')
    _git(path, 'config', 'user.name', 'Test User')
    _git(path, 'config', 'user.email', 'test@example.com')
    return path


def _write(repo: Path, rel: str, content: str, *, executable: bool = False) -> Path:
    dest = repo / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content, encoding='utf-8')
    if executable:
        os.chmod(dest, 0o755)
    return dest


def _commit_all(repo: Path, message: str) -> str:
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-m', message)
    return _git(repo, 'rev-parse', 'HEAD').strip()


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    try:
        with redirect_stdout(out), redirect_stderr(err):
            rc = catalog_copies.main(argv)
    except SystemExit as exc:
        rc = exc.code if isinstance(exc.code, int) else 1
    return rc, out.getvalue(), err.getvalue()


class CatalogCopiesTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _make_toolkit(self) -> Path:
        tk = _init_repo(self.root / 'toolkit')
        _write(tk, '.claude/commands/alpha.md', 'alpha cmd v1\n')
        _write(tk, '.claude/skills/alpha/SKILL.md', 'alpha skill v1\n')
        _write(tk, '.claude/commands/beta.md', 'beta cmd v1\n')
        _write(tk, '.claude/skills/beta/SKILL.md', 'beta skill v1\n')
        _write(tk, '.cursor/skills/alpha/SKILL.md', 'cursor alpha v1\n')
        _write(tk, '.claude/commands/old-cmd.md', 'retired cmd v1\n')
        _commit_all(tk, 'v1')

        _write(tk, '.claude/commands/alpha.md', 'alpha cmd v2\n')
        _write(tk, '.claude/skills/alpha/SKILL.md', 'alpha skill v2\n')
        _commit_all(tk, 'v2')

        _write(tk, '.claude/commands/alpha.md', 'alpha cmd v3\n')
        _write(tk, '.claude/skills/alpha/SKILL.md', 'alpha skill v3\n')
        _write(tk, '.claude/skills/alpha/extra.md', 'alpha extra v3\n')
        _write(tk, '.claude/commands/beta.md', 'beta cmd v3\n')
        _write(tk, '.claude/skills/beta/SKILL.md', 'beta skill v3\n')
        _write(tk, '.cursor/skills/alpha/SKILL.md', 'cursor alpha v3\n')
        (tk / '.claude/commands/old-cmd.md').unlink()
        _commit_all(tk, 'v3')
        return tk

    # ---------------------------------------------------------------------------------------------------------- R1

    def test_r1_old_copy(self) -> None:
        tk = self._make_toolkit()
        proj = _init_repo(self.root / 'proj')
        _write(proj, '.claude/commands/alpha.md', 'alpha cmd v1\n')
        _write(proj, '.claude/skills/alpha/SKILL.md', 'alpha skill v1\n')
        _commit_all(proj, 'init')

        rc, out, _ = _run_cli(['plan', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--json'])
        self.assertEqual(rc, 0)
        doc = json.loads(out)
        t = doc['targets'][0]
        self.assertEqual(t['counts']['outdated'], 2)
        self.assertIn('.claude/commands/alpha.md', t['would_write'])
        self.assertIn('.claude/skills/alpha/SKILL.md', t['would_write'])

    def test_r1_adapted_copy(self) -> None:
        tk = self._make_toolkit()
        proj = _init_repo(self.root / 'proj')
        _write(proj, '.claude/commands/alpha.md', 'alpha cmd v1\ncustom line\n')
        _commit_all(proj, 'init')

        rc, out, _ = _run_cli(['plan', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--json'])
        self.assertEqual(rc, 0)
        t = json.loads(out)['targets'][0]
        self.assertEqual(t['counts']['adapted'], 1)
        self.assertEqual(t['would_write'], [])

    def test_r1_same_content_at_another_path(self) -> None:
        tk = self._make_toolkit()
        proj = _init_repo(self.root / 'proj')
        # Put beta's historical content at alpha's path: alpha never had this blob.
        _write(proj, '.claude/commands/alpha.md', 'beta cmd v1\n')
        _commit_all(proj, 'init')

        rc, out, _ = _run_cli(['plan', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--json'])
        self.assertEqual(rc, 0)
        t = json.loads(out)['targets'][0]
        self.assertEqual(t['counts']['adapted'], 1)
        self.assertEqual(t['would_write'], [])

    def test_r1_a_version_from_another_branch_counts_only_when_named(self) -> None:
        tk = self._make_toolkit()
        _git(tk, 'checkout', '-b', 'side', 'HEAD~1')
        _write(tk, '.claude/commands/beta.md', 'beta cmd side\n')
        _commit_all(tk, 'side')
        _git(tk, 'checkout', 'main')
        proj = _init_repo(self.root / 'proj')
        _write(proj, '.claude/commands/beta.md', 'beta cmd side\n')
        _commit_all(proj, 'init')

        base = ['plan', '--source', str(tk), '--ref', 'main', '--target', str(proj), '--json']
        for extra, state in (([], 'adapted'), (['--history-ref', 'side'], 'outdated')):
            rc, out, _ = _run_cli(base + extra)
            self.assertEqual((rc, json.loads(out)['targets'][0]['counts'][state]), (0, 1), extra)
        rc, _, err = _run_cli(base + ['--history-ref', 'no-such-branch'])
        self.assertEqual(rc, 2)
        self.assertIn('no-such-branch', err)

    def test_r1_dirty_toolkit_working_tree(self) -> None:
        tk = self._make_toolkit()
        # Uncommitted edit in toolkit working tree must be ignored.
        _write(tk, '.claude/commands/alpha.md', 'uncommitted dirty work\n')
        proj = _init_repo(self.root / 'proj')
        _write(proj, '.claude/commands/alpha.md', 'alpha cmd v3\n')
        _commit_all(proj, 'init')

        rc, out, _ = _run_cli(['plan', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--json'])
        self.assertEqual(rc, 0)
        t = json.loads(out)['targets'][0]
        self.assertEqual(t['counts']['current'], 1)
        self.assertEqual(t['counts']['outdated'], 0)

    # ---------------------------------------------------------------------------------------------------------- R2

    def test_r2_clean_unit_and_second_pass_writes_nothing(self) -> None:
        tk = self._make_toolkit()
        proj = _init_repo(self.root / 'proj')
        _write(proj, '.claude/commands/beta.md', 'beta cmd v1\n')
        _write(proj, '.claude/skills/beta/SKILL.md', 'beta skill v1\n')
        _commit_all(proj, 'init')

        rc1, out1, _ = _run_cli(['apply', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--json'])
        self.assertEqual(rc1, 0)
        t1 = json.loads(out1)['targets'][0]
        self.assertEqual(sorted(t1['written']), ['.claude/commands/beta.md', '.claude/skills/beta/SKILL.md'])
        self.assertEqual((proj / '.claude/commands/beta.md').read_text(encoding='utf-8'), 'beta cmd v3\n')
        self.assertEqual((proj / '.claude/skills/beta/SKILL.md').read_text(encoding='utf-8'), 'beta skill v3\n')

        # Second pass writes nothing (even if committed or uncommitted — commit first so it's not busy).
        _commit_all(proj, 'updated')
        rc2, out2, _ = _run_cli(['apply', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--json'])
        self.assertEqual(rc2, 0)
        t2 = json.loads(out2)['targets'][0]
        self.assertEqual(t2['written'], [])
        self.assertEqual(t2['would_write'], [])

    def test_r2_held_unit(self) -> None:
        tk = self._make_toolkit()
        proj = _init_repo(self.root / 'proj')
        _write(proj, '.claude/commands/beta.md', 'beta cmd v1\n')
        _write(proj, '.claude/skills/beta/SKILL.md', 'beta skill adapted\n')
        _commit_all(proj, 'init')

        rc, out, _ = _run_cli(['apply', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--json'])
        self.assertEqual(rc, 0)
        t = json.loads(out)['targets'][0]
        self.assertEqual(t['written'], [])
        self.assertEqual((proj / '.claude/commands/beta.md').read_text(encoding='utf-8'), 'beta cmd v1\n')
        self.assertEqual(len(t['held']), 1)
        self.assertEqual(t['held'][0]['slug'], 'beta')
        self.assertEqual(t['held'][0]['files'], ['.claude/skills/beta/SKILL.md'])

    def test_r2_trees_independent(self) -> None:
        tk = self._make_toolkit()
        proj = _init_repo(self.root / 'proj')
        _write(proj, '.claude/skills/alpha/SKILL.md', 'adapted claude alpha\n')
        _write(proj, '.cursor/skills/alpha/SKILL.md', 'cursor alpha v1\n')
        _commit_all(proj, 'init')

        rc, out, _ = _run_cli(['apply', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--json'])
        self.assertEqual(rc, 0)
        t = json.loads(out)['targets'][0]
        self.assertEqual(t['written'], ['.cursor/skills/alpha/SKILL.md'])
        self.assertEqual((proj / '.cursor/skills/alpha/SKILL.md').read_text(encoding='utf-8'), 'cursor alpha v3\n')
        self.assertEqual((proj / '.claude/skills/alpha/SKILL.md').read_text(encoding='utf-8'), 'adapted claude alpha\n')

    def test_r2_new_file_of_existing_skill_and_nested_skill_dir(self) -> None:
        tk = self._make_toolkit()
        _write(tk, '.claude/skills/group/gamma/SKILL.md', 'gamma v1\n')
        _commit_all(tk, 'add gamma v1')
        _write(tk, '.claude/skills/group/gamma/SKILL.md', 'gamma v2\n')
        _write(tk, '.claude/skills/group/gamma/helper.md', 'gamma helper v2\n')
        _commit_all(tk, 'update gamma v2')

        proj = _init_repo(self.root / 'proj')
        _write(proj, '.claude/skills/group/gamma/SKILL.md', 'gamma v1\n')
        _commit_all(proj, 'init')

        rc, out, _ = _run_cli(['apply', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--json'])
        self.assertEqual(rc, 0)
        t = json.loads(out)['targets'][0]
        self.assertEqual(
            sorted(t['written']),
            ['.claude/skills/group/gamma/SKILL.md', '.claude/skills/group/gamma/helper.md'],
        )
        self.assertEqual((proj / '.claude/skills/group/gamma/helper.md').read_text(encoding='utf-8'), 'gamma helper v2\n')

    def test_r2_skill_project_does_not_have(self) -> None:
        tk = self._make_toolkit()
        proj = _init_repo(self.root / 'proj')
        # Project only has .claude/beta, nothing in .cursor/.
        _write(proj, '.claude/commands/beta.md', 'beta cmd v3\n')
        _write(proj, '.claude/skills/beta/SKILL.md', 'beta skill v3\n')
        _commit_all(proj, 'init')

        rc1, out1, _ = _run_cli(['apply', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--json'])
        self.assertEqual(rc1, 0)
        t1 = json.loads(out1)['targets'][0]
        self.assertEqual(t1['written'], [])
        self.assertGreaterEqual(t1['counts']['new_units'], 1)
        self.assertFalse((proj / '.claude/skills/alpha/SKILL.md').exists())

        rc2, out2, _ = _run_cli(
            ['apply', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--with-new', '--json']
        )
        self.assertEqual(rc2, 0)
        t2 = json.loads(out2)['targets'][0]
        self.assertIn('.claude/skills/alpha/SKILL.md', t2['written'])
        # .cursor tree had no catalog files, so --with-new must NOT create it.
        self.assertFalse((proj / '.cursor/skills/alpha/SKILL.md').exists())

    def test_r2_retired_file(self) -> None:
        tk = self._make_toolkit()
        proj = _init_repo(self.root / 'proj')
        _write(proj, '.claude/commands/old-cmd.md', 'retired cmd v1\n')
        _commit_all(proj, 'init')

        rc, out, _ = _run_cli(['apply', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--json'])
        self.assertEqual(rc, 0)
        t = json.loads(out)['targets'][0]
        self.assertEqual(t['retired'], ['.claude/commands/old-cmd.md'])
        self.assertEqual((proj / '.claude/commands/old-cmd.md').read_text(encoding='utf-8'), 'retired cmd v1\n')

    # ---------------------------------------------------------------------------------------------------------- R3

    def test_r3_no_target(self) -> None:
        tk = self._make_toolkit()
        rc, _, _ = _run_cli(['apply', '--source', str(tk), '--ref', 'HEAD'])
        self.assertEqual(rc, 2)

    def test_r3_uncommitted_changes(self) -> None:
        tk = self._make_toolkit()
        proj = _init_repo(self.root / 'proj')
        _write(proj, '.claude/commands/alpha.md', 'alpha cmd v2\n')
        _write(proj, '.claude/skills/alpha/SKILL.md', 'alpha skill v2\n')
        _commit_all(proj, 'init')
        # Modify back to another old version without committing.
        _write(proj, '.claude/skills/alpha/SKILL.md', 'alpha skill v1\n')

        rc, out, _ = _run_cli(['apply', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--json'])
        self.assertEqual(rc, 0)
        t = json.loads(out)['targets'][0]
        self.assertEqual(t['written'], [])
        self.assertEqual(len(t['busy']), 1)
        self.assertEqual(t['busy'][0]['slug'], 'alpha')
        self.assertEqual((proj / '.claude/commands/alpha.md').read_text(encoding='utf-8'), 'alpha cmd v2\n')
        self.assertEqual((proj / '.claude/skills/alpha/SKILL.md').read_text(encoding='utf-8'), 'alpha skill v1\n')

    def test_r3_symlink_inside_copy(self) -> None:
        tk = self._make_toolkit()
        outside = self.root / 'outside'
        outside.mkdir()
        (outside / 'SKILL.md').write_text('alpha skill v1\n', encoding='utf-8')

        proj = _init_repo(self.root / 'proj')
        (proj / '.claude/skills').mkdir(parents=True)
        os.symlink(outside, proj / '.claude/skills/alpha')
        _commit_all(proj, 'init')

        rc, out, _ = _run_cli(['apply', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--json'])
        self.assertEqual(rc, 0)
        t = json.loads(out)['targets'][0]
        self.assertEqual(t['written'], [])
        self.assertEqual(len(t['held']), 1)
        self.assertEqual(t['held'][0]['slug'], 'alpha')
        self.assertEqual((outside / 'SKILL.md').read_text(encoding='utf-8'), 'alpha skill v1\n')

    def test_r3_refused_target_does_not_stop_others(self) -> None:
        tk = self._make_toolkit()
        merging = _init_repo(self.root / 'merging')
        _write(merging, '.claude/commands/beta.md', 'beta cmd v1\n')
        head = _commit_all(merging, 'init')
        (merging / '.git' / 'MERGE_HEAD').write_text(head + '\n', encoding='utf-8')

        clean = _init_repo(self.root / 'clean')
        _write(clean, '.claude/commands/beta.md', 'beta cmd v1\n')
        _write(clean, '.claude/skills/beta/SKILL.md', 'beta skill v1\n')
        _commit_all(clean, 'init')

        rc, out, _ = _run_cli([
            'apply', '--source', str(tk), '--ref', 'HEAD',
            '--target', str(merging), '--target', str(clean), '--json',
        ])
        self.assertEqual(rc, 1)
        targets = {t['target']: t for t in json.loads(out)['targets']}
        self.assertEqual(targets[str(merging)]['status'], 'refused')
        self.assertIn('merge', targets[str(merging)]['reason'])
        self.assertEqual(targets[str(clean)]['status'], 'ok')
        self.assertEqual((clean / '.claude/commands/beta.md').read_text(encoding='utf-8'), 'beta cmd v3\n')

    def test_r3_git_left_as_it_was(self) -> None:
        tk = self._make_toolkit()
        proj = _init_repo(self.root / 'proj')
        _write(proj, '.claude/commands/beta.md', 'beta cmd v1\n')
        _write(proj, '.claude/skills/beta/SKILL.md', 'beta skill v1\n')
        _commit_all(proj, 'init')

        branch_before = _git(proj, 'rev-parse', '--abbrev-ref', 'HEAD').strip()
        commit_before = _git(proj, 'rev-parse', 'HEAD').strip()
        index_before = _git(proj, 'ls-files', '--stage')

        rc, _, _ = _run_cli(['apply', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj)])
        self.assertEqual(rc, 0)

        self.assertEqual(_git(proj, 'rev-parse', '--abbrev-ref', 'HEAD').strip(), branch_before)
        self.assertEqual(_git(proj, 'rev-parse', 'HEAD').strip(), commit_before)
        self.assertEqual(_git(proj, 'ls-files', '--stage'), index_before)

    def _old_beta(self) -> Path:
        proj = _init_repo(self.root / 'proj')
        _write(proj, '.claude/commands/beta.md', 'beta cmd v1\n')
        _commit_all(proj, 'init')
        return proj

    def test_r3_unknown_git_status_refuses_the_target(self) -> None:
        tk, proj = self._make_toolkit(), self._old_beta()
        (proj / '.git/index').write_bytes(b'not an index')
        rc, out, _ = _run_cli(['apply', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--json'])
        t = json.loads(out)['targets'][0]
        self.assertEqual((rc, t['status'], t['reason']), (1, 'refused', 'git status failed'))
        self.assertEqual((proj / '.claude/commands/beta.md').read_text(encoding='utf-8'), 'beta cmd v1\n')

    def test_r3_a_file_edited_while_it_runs_is_not_overwritten(self) -> None:
        tk, proj = self._make_toolkit(), self._old_beta()
        read = catalog_copies.read_source_blobs

        def edit_then_read(source: Path, blobs: list[str]) -> dict[str, bytes]:
            _write(proj, '.claude/commands/beta.md', 'edited meanwhile\n')
            return read(source, blobs)

        with mock.patch.object(catalog_copies, 'read_source_blobs', edit_then_read):
            rc, out, _ = _run_cli(['apply', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--json'])
        t = json.loads(out)['targets'][0]
        self.assertEqual((rc, t['written']), (1, ['.claude/skills/beta/SKILL.md']))
        self.assertEqual(t['errors'], ['.claude/commands/beta.md: changed while the command ran; not written'])
        self.assertEqual((proj / '.claude/commands/beta.md').read_text(encoding='utf-8'), 'edited meanwhile\n')

    # ---------------------------------------------------------------------------------------------------------- R4

    def test_r4_text_plan_names_the_files(self) -> None:
        tk, proj = self._make_toolkit(), self._old_beta()
        rc, out, _ = _run_cli(['plan', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj)])
        self.assertEqual(rc, 0)
        self.assertIn('  write  .claude/commands/beta.md\n', out)

    def test_r4_the_default_base_is_next_to_the_main_checkout(self) -> None:
        tk = self._make_toolkit()
        linked = self.root / 'elsewhere' / 'linked'
        _git(tk, 'worktree', 'add', '--detach', str(linked))
        common = catalog_copies.git_common_dir(linked)
        self.assertEqual(catalog_copies.default_base(linked, common), self.root.resolve())

    def test_r4_json_of_plan(self) -> None:
        tk = self._make_toolkit()
        commit = _git(tk, 'rev-parse', 'HEAD').strip()
        proj = _init_repo(self.root / 'proj')
        _write(proj, '.claude/commands/alpha.md', 'alpha cmd v1\n')
        _write(proj, '.claude/skills/alpha/SKILL.md', 'alpha skill v1\n')
        _write(proj, '.claude/commands/beta.md', 'beta cmd v1\n')
        _write(proj, '.claude/skills/beta/SKILL.md', 'beta adapted\n')
        _commit_all(proj, 'init')

        rc, out, _ = _run_cli(['plan', '--source', str(tk), '--ref', 'HEAD', '--target', str(proj), '--json'])
        self.assertEqual(rc, 0)
        doc = json.loads(out)
        self.assertEqual(doc['commit'], commit)
        t = doc['targets'][0]
        self.assertEqual(t['target'], str(proj))
        self.assertIn('.claude/commands/alpha.md', t['would_write'])
        self.assertIn('.claude/skills/alpha/SKILL.md', t['would_write'])
        self.assertEqual(len(t['held']), 1)
        self.assertEqual(t['held'][0]['slug'], 'beta')
        self.assertEqual(t['held'][0]['reason'], 'adapted')

    def test_r4_list_filters_by_count_and_skips_worktrees(self) -> None:
        tk = self._make_toolkit()
        base = self.root / 'projects'
        base.mkdir()

        big = _init_repo(base / 'big')
        _write(big, '.claude/commands/alpha.md', 'alpha cmd v1\n')
        _write(big, '.claude/skills/alpha/SKILL.md', 'alpha skill v1\n')
        _write(big, '.claude/commands/beta.md', 'beta cmd v1\n')
        _write(big, '.claude/skills/beta/SKILL.md', 'beta skill v1\n')
        _commit_all(big, 'init')

        small = _init_repo(base / 'small')
        _write(small, '.claude/commands/alpha.md', 'alpha cmd v1\n')
        _commit_all(small, 'init')

        rc, out, _ = _run_cli([
            'list', '--source', str(tk), '--ref', 'HEAD',
            '--projects-base', str(base), '--json',
        ])
        self.assertEqual(rc, 0)
        targets = [t['target'] for t in json.loads(out)['targets']]
        self.assertEqual(targets, [str(big.resolve())])


if __name__ == '__main__':
    unittest.main()
