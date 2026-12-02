"""drift and the override lock: every override file that replaces a toolkit file has a recorded base, and a toolkit
change under a shadowed file is never reported as in-sync."""
from __future__ import annotations

import json
import subprocess
import unittest

from scripts.toolkit import drift, plan as plan_mod
from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests import test_installer as base

A, B = 'rules/autoria-commits.md', 'rules/worktrees-ubicacion.md'


def toolkit_sha(dest: str) -> str:
    return plan_mod.sha((REPO_ROOT / 'global' / dest).read_bytes())


class LockedAndUnlocked(base.Sandbox):
    modules = 'core'

    def setUp(self):
        super().setUp()
        self.write(f'files/{A}', 'my authorship rule\n', self.override)
        self.write(f'files/{B}', 'my worktree rule\n', self.override)
        self.lock_path = self.override / drift.LOCK

    def lock(self) -> dict:
        return json.loads(self.lock_path.read_text())['files']

    def set_lock(self, files: dict) -> None:
        self.lock_path.write_text(json.dumps({'files': files}))

    def drift(self, *args: str) -> tuple[int, str]:
        return self.run_cli('drift', *args, override=True)

    def test_install_records_the_base_of_every_shadowing_file_and_drift_is_then_clean(self):
        code, out = self.run_cli('install', override=True)
        self.assertEqual(code, 0, out)
        self.assertIn('recorded the toolkit base of 2 override file(s)', out)
        self.assertEqual(self.lock(), {A: toolkit_sha(f'rules/{A.split("/")[1]}'), B: toolkit_sha(f'rules/{B.split("/")[1]}')})
        code, out = self.drift()
        self.assertEqual(code, 0, out)

    def test_an_existing_base_is_never_overwritten_by_install_or_pull(self):
        self.set_lock({A: '0' * 64})
        self.run_cli('install', override=True)
        self.run_cli('install', '--overwrite-edited', override=True)
        self.assertEqual(self.lock()[A], '0' * 64)               # kept
        self.assertEqual(self.lock()[B], toolkit_sha('rules/worktrees-ubicacion.md'))   # the missing one was added
        self.write(A, 'edited live\n')
        code, out = self.run_cli('pull', A, override=True)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.lock()[A], '0' * 64)

    def test_unlocked_and_changed_bases_make_drift_fail_and_are_named(self):
        self.run_cli('install', override=True)
        files = self.lock()
        del files[B]
        files[A] = '0' * 64
        self.set_lock(files)
        code, out = self.drift()
        self.assertEqual(code, 1, out)
        self.assertRegex(out, rf'override-unlocked\s+{B}')
        self.assertRegex(out, rf'override-base-changed\s+{A}')
        self.assertIn('--adopt', out)

    def test_a_file_that_is_not_shadowed_is_not_reported(self):
        # a lock entry for a file the override no longer replaces says nothing
        self.run_cli('install', override=True)
        files = self.lock()
        files['rules/matar-procesos-solo-propios.md'] = '0' * 64
        self.set_lock(files)
        code, out = self.drift()
        self.assertEqual(code, 0, out)

    def test_adopt_records_the_named_files_and_all_when_none_is_named(self):
        self.run_cli('install', override=True)
        self.set_lock({A: '0' * 64})
        code, out = self.drift('--adopt', '--dry-run')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.lock(), {A: '0' * 64})             # dry run writes nothing
        code, out = self.drift('--adopt', B)
        self.assertEqual(code, 0, out)
        self.assertRegex(out, rf'recorded\s+{B}')
        self.assertEqual(self.lock()[A], '0' * 64)               # not named: untouched
        code, out = self.drift('--adopt')
        self.assertEqual(code, 0, out)
        self.assertRegex(out, rf'refreshed\s+{A}')
        self.assertEqual(self.lock()[A], toolkit_sha('rules/autoria-commits.md'))

    def test_adopt_refuses_a_file_the_override_does_not_replace_and_paths_need_adopt(self):
        self.run_cli('install', override=True)
        code, out = self.drift('--adopt', 'rules/correo-solo-lectura.md')
        self.assertEqual(code, 2, out)
        self.assertIn('is not an override file that replaces a toolkit file', out)
        code, out = self.drift(A)
        self.assertEqual(code, 2, out)

    def test_a_dry_run_install_does_not_write_the_lock(self):
        self.run_cli('install', '--dry-run', override=True)
        self.assertFalse(self.lock_path.exists())

    def test_no_override_means_no_lock(self):
        code, out = self.run_cli('install')
        self.assertEqual(code, 0, out)
        self.assertNotIn('lock     recorded', out)


class CommitsSinceTheBase(unittest.TestCase):
    def test_lists_the_toolkit_commits_after_the_version_the_base_hashes(self):
        src = REPO_ROOT / 'global' / 'scripts' / 'account-switch'
        rel = src.relative_to(REPO_ROOT).as_posix()
        log = subprocess.run(['git', '-C', str(REPO_ROOT), 'log', '--format=%h', '--', rel], capture_output=True, text=True).stdout.split()
        if len(log) < 3:
            self.skipTest('needs the history of this checkout')
        blob = subprocess.run(['git', '-C', str(REPO_ROOT), 'show', f'{log[2]}:{rel}'], capture_output=True).stdout
        lines = drift.toolkit_commits_since(src, plan_mod.sha(blob))
        self.assertEqual([line.split()[0] for line in lines], log[:2])

    def test_an_unknown_base_says_so_and_a_non_toolkit_path_gives_nothing(self):
        src = REPO_ROOT / 'global' / 'scripts' / 'account-switch'
        self.assertIn('not in this checkout', drift.toolkit_commits_since(src, '0' * 64)[0])
        self.assertEqual(drift.toolkit_commits_since(REPO_ROOT.parent / 'elsewhere', '0' * 64), [])


if __name__ == '__main__':
    unittest.main()
