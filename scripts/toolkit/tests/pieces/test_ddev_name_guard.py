"""Tests for global/scripts/ddev-name-guard and ddev-name-lease.

The guard runs as a subprocess in a throwaway HOME and state dir. The real ddev is a tiny shell script (set through
DDEV_NAME_GUARD_REAL) that records its argv and exits with FAKE_EXIT, so no DDEV, Docker or network is touched.
"""
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT

GUARD = REPO_ROOT / 'global/scripts/ddev-name-guard'
LEASE = REPO_ROOT / 'global/scripts/ddev-name-lease'
FAKE = '#!/bin/sh\necho "$*" >> "$FAKE_LOG"\nexit "${FAKE_EXIT:-0}"\n'


def load_guard():
    loader = SourceFileLoader('ddev_name_guard_under_test', str(GUARD))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp(prefix='ddev-guard-test-')))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp / 'home'
        self.state = self.tmp / 'state'
        self.leases = self.state / 'ddev-name-guard' / 'leases'
        self.log = self.tmp / 'ddev.log'
        self.fake = self.tmp / 'real-ddev'
        self.fake.write_text(FAKE)
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IXUSR)
        self.home.mkdir()

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith(('DDEV_', 'XDG_', 'FAKE_'))}
        env.update(HOME=str(self.home), XDG_STATE_HOME=str(self.state), DDEV_NAME_GUARD_REAL=str(self.fake),
                   FAKE_LOG=str(self.log))
        env.update({k: str(v) for k, v in extra.items()})
        return env

    def project(self, path, name=None, extra=None):
        path = Path(path)
        (path / '.ddev').mkdir(parents=True, exist_ok=True)
        (path / '.ddev' / 'config.yaml').write_text(f'name: {name}\ntype: php\n' if name else 'type: php\n')
        for fname, text in (extra or {}).items():
            (path / '.ddev' / fname).write_text(text)
        return path

    def guard(self, cwd, *args, **extra):
        return subprocess.run([sys.executable, '-B', str(GUARD), *args], cwd=str(cwd), env=self.env(**extra),
                              capture_output=True, text=True, timeout=30)

    def lease_tool(self, cwd, *args, **extra):
        return subprocess.run([sys.executable, '-B', str(LEASE), *args], cwd=str(cwd), env=self.env(**extra),
                              capture_output=True, text=True, timeout=30)

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def lease(self, name):
        return json.loads((self.leases / f'{name}.json').read_text())


class StartTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.main = self.project(self.tmp / 'site', 'shop')
        self.copy = self.project(self.tmp / 'site-copy', 'shop')

    def test_first_start_takes_the_lease_and_runs_ddev(self):
        r = self.guard(self.main, 'start', '-y')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.calls(), ['start -y'])
        self.assertEqual(self.lease('shop')['approot'], str(self.main))
        self.assertIn('since', self.lease('shop'))

    def test_owner_can_start_and_restart_again_and_keeps_its_date(self):
        self.guard(self.main, 'start')
        first = self.lease('shop')['since']
        self.assertEqual(self.guard(self.main, 'restart').returncode, 0)
        self.assertEqual(self.guard(self.main, 'start', 'shop').returncode, 0)
        self.assertEqual(self.lease('shop')['since'], first)
        self.assertEqual(self.calls(), ['start', 'restart', 'start shop'])

    def test_second_copy_with_the_same_name_is_refused_and_names_the_owner(self):
        self.guard(self.main, 'start')
        r = self.guard(self.copy, 'start')
        self.assertEqual(r.returncode, 3)
        self.assertIn(str(self.main), r.stderr)
        self.assertIn('ddev-name-lease list', r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1)
        self.assertEqual(self.calls(), ['start'])  # only the owner's start reached ddev
        self.assertEqual(self.lease('shop')['approot'], str(self.main))
        self.assertEqual(self.guard(self.copy, 'restart').returncode, 3)

    def test_a_different_name_does_not_clash(self):
        other = self.project(self.tmp / 'blog', 'blog')
        self.guard(self.main, 'start')
        self.assertEqual(self.guard(other, 'start').returncode, 0)
        self.assertEqual(self.lease('blog')['approot'], str(other))

    def test_stale_lease_is_taken_over_when_the_owner_directory_is_gone(self):
        self.guard(self.main, 'start')
        shutil.rmtree(self.main)
        r = self.guard(self.copy, 'start')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.lease('shop')['approot'], str(self.copy))

    def test_stale_lease_is_taken_over_when_the_owner_was_renamed(self):
        self.guard(self.main, 'start')
        self.project(self.main, 'shop-renamed')
        self.assertEqual(self.guard(self.copy, 'start').returncode, 0)
        self.assertEqual(self.lease('shop')['approot'], str(self.copy))

    def test_start_outside_a_project_passes_untouched(self):
        r = self.guard(self.tmp, 'start', 'whatever', '--profiles', 'x')
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.calls(), ['start whatever --profiles x'])
        self.assertFalse(self.leases.exists())

    def test_start_by_name_from_the_copy_is_refused_but_from_elsewhere_passes(self):
        self.guard(self.main, 'start')
        self.assertEqual(self.guard(self.copy, 'start', 'shop').returncode, 3)
        self.assertEqual(self.guard(self.copy, 'start', '--all').returncode, 3)
        self.assertEqual(self.guard(self.tmp, 'start', 'shop').returncode, 0)

    def test_ddev_exit_code_is_propagated(self):
        r = self.guard(self.main, 'start', FAKE_EXIT=7)
        self.assertEqual(r.returncode, 7)


class StopTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.main = self.project(self.tmp / 'site', 'shop')
        self.copy = self.project(self.tmp / 'site-copy', 'shop')
        self.guard(self.main, 'start')
        self.log.unlink()

    def test_another_copy_cannot_stop_or_unlist_the_owner_by_name(self):
        for args in (('stop', 'shop'), ('stop', '--unlist', 'shop'), ('stop', '-U', 'shop'), ('stop', '--all'),
                     ('stop',), ('pause', 'shop'), ('delete', 'shop'), ('delete', '-Oy'), ('stop', '--', 'shop'),
                     ('stop', 'other', 'shop'), ('-j', 'stop', 'shop'), ('rm', 'shop'), ('remove', 'shop')):
            with self.subTest(args=args):
                r = self.guard(self.copy, *args)
                self.assertEqual(r.returncode, 3, r.stderr)
                self.assertIn(str(self.main), r.stderr)
        self.assertEqual(self.calls(), [])

    def test_from_an_unrelated_directory_it_is_allowed(self):
        for args in (('stop', 'shop'), ('stop', '--unlist', 'shop'), ('stop', '--all')):
            with self.subTest(args=args):
                self.assertEqual(self.guard(self.tmp, *args).returncode, 0)
        self.assertEqual(len(self.calls()), 3)

    def test_from_a_project_with_another_name_it_is_allowed(self):
        other = self.project(self.tmp / 'blog', 'blog')
        self.assertEqual(self.guard(other, 'stop', 'shop').returncode, 0)
        self.assertEqual(self.guard(other, 'stop').returncode, 0)

    def test_the_owner_can_stop_and_keeps_the_lease(self):
        self.assertEqual(self.guard(self.main, 'stop').returncode, 0)
        self.assertEqual(self.guard(self.main, 'stop', '--unlist', 'shop').returncode, 0)
        self.assertEqual(self.lease('shop')['approot'], str(self.main))

    def test_a_copy_without_a_live_owner_is_not_blocked(self):
        shutil.rmtree(self.main)
        self.assertEqual(self.guard(self.copy, 'stop', 'shop').returncode, 0)

    def test_help_and_other_commands_are_never_checked(self):
        for args in (('stop', '--help'), ('help', 'stop'), ('list',), ('describe', 'shop'), ('exec', 'ls', '-la'),
                     ('delete', 'images'), ('stop', '--select'), ('--version',), ()):
            with self.subTest(args=args):
                self.assertEqual(self.guard(self.copy, *args).returncode, 0)
        self.assertEqual(self.calls()[:3], ['stop --help', 'help stop', 'list'])
        self.assertIn('exec ls -la', self.calls())


class DeleteTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.main = self.project(self.tmp / 'site', 'shop')
        self.guard(self.main, 'start')

    def test_successful_delete_releases_the_lease(self):
        r = self.guard(self.main, 'delete', '-Oy')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.leases / 'shop.json').exists())
        self.assertIn('delete -Oy', self.calls())

    def test_delete_by_own_name_releases_the_lease(self):
        self.assertEqual(self.guard(self.main, 'delete', 'shop').returncode, 0)
        self.assertFalse((self.leases / 'shop.json').exists())

    def test_failed_delete_keeps_the_lease_and_the_exit_code(self):
        r = self.guard(self.main, 'delete', FAKE_EXIT=4)
        self.assertEqual(r.returncode, 4)
        self.assertEqual(self.lease('shop')['approot'], str(self.main))

    def test_after_a_delete_another_copy_can_take_the_name(self):
        copy = self.project(self.tmp / 'site-copy', 'shop')
        self.guard(self.main, 'delete')
        self.assertEqual(self.guard(copy, 'start').returncode, 0)
        self.assertEqual(self.lease('shop')['approot'], str(copy))

    def test_delete_by_name_from_elsewhere_releases_that_name_only(self):
        blog = self.project(self.tmp / 'blog', 'blog')
        self.guard(blog, 'start')
        self.assertEqual(self.guard(self.tmp, 'delete', 'shop').returncode, 0)
        self.assertFalse((self.leases / 'shop.json').exists())
        self.assertTrue((self.leases / 'blog.json').exists())

    def test_delete_all_releases_every_lease(self):
        blog = self.project(self.tmp / 'blog', 'blog')
        self.guard(blog, 'start')
        self.assertEqual(self.guard(self.tmp, 'delete', '--all', '-y').returncode, 0)
        self.assertEqual([p.name for p in self.leases.glob('*.json')], [])


class SwitchAndFailOpenTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.main = self.project(self.tmp / 'site', 'shop')
        self.copy = self.project(self.tmp / 'site-copy', 'shop')
        self.guard(self.main, 'start')

    def test_off_switch_passes_everything_through(self):
        for args in (('start',), ('stop', 'shop'), ('delete',)):
            with self.subTest(args=args):
                self.assertEqual(self.guard(self.copy, *args, DDEV_NAME_GUARD='off').returncode, 0)
        self.assertEqual(self.lease('shop')['approot'], str(self.main))

    def test_a_corrupt_lease_file_fails_open_with_one_warning(self):
        (self.leases / 'shop.json').write_text('{not json')
        r = self.guard(self.copy, 'start', FAKE_EXIT=0)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(len([line for line in r.stderr.splitlines() if line.strip()]), 1)
        self.assertIn('warning', r.stderr)
        self.assertEqual(self.calls()[-1], 'start')

    def test_an_unwritable_state_dir_fails_open(self):
        blocker = self.tmp / 'blocker'
        blocker.write_text('a file where a directory should be')
        r = self.guard(self.copy, 'start', XDG_STATE_HOME=blocker)
        self.assertEqual(r.returncode, 0)
        self.assertIn('warning', r.stderr)

    def test_missing_real_ddev_is_exit_127(self):
        r = self.guard(self.main, 'start', DDEV_NAME_GUARD_REAL=self.tmp / 'nope')
        self.assertEqual(r.returncode, 127)
        self.assertIn('cannot find the real ddev', r.stderr)

    def test_real_ddev_that_is_the_guard_itself_is_refused(self):
        r = self.guard(self.main, 'list', DDEV_NAME_GUARD_REAL=GUARD)
        self.assertEqual(r.returncode, 127)

    def test_arguments_reach_ddev_exactly(self):
        r = self.guard(self.tmp, 'exec', '--', 'echo', 'a b', '--flag=1')
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.calls()[-1], 'exec -- echo a b --flag=1')


class NameTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.g = load_guard()

    def test_name_from_config_yaml_in_its_forms(self):
        for text, expected in (('name: shop\n', 'shop'), ('name: "shop"\n', 'shop'), ("name: 'shop'  # c\n", 'shop'),
                               ('type: php\nname: shop # c\nphp_version: "8.3"\n', 'shop'),
                               ('hooks:\n  name: nested\n', 'dirname'), ('name:\n', 'dirname'), ('', 'dirname')):
            with self.subTest(text=text):
                root = self.tmp / 'dirname'
                root.mkdir(exist_ok=True)
                (root / '.ddev').mkdir(exist_ok=True)
                (root / '.ddev' / 'config.yaml').write_text(text)
                self.assertEqual(self.g.config_name(str(root)), expected)

    def test_config_star_yaml_overrides_in_sorted_order(self):
        root = self.project(self.tmp / 'dirname', 'base', {'config.b.yaml': 'name: second\n',
                                                          'config.a.yaml': 'name: first\n',
                                                          'config.empty.yaml': 'type: php\n',
                                                          'config.yaml.bak': 'name: ignored\n'})
        self.assertEqual(self.g.config_name(str(root)), 'second')
        self.project(self.tmp / 'solo', 'base', {'config.local.yaml': 'name: local\n'})
        self.assertEqual(self.g.config_name(str(self.tmp / 'solo')), 'local')

    def test_override_name_is_the_one_leased(self):
        root = self.project(self.tmp / 'site', 'base', {'config.local.yaml': 'name: local\n'})
        self.guard(root, 'start')
        self.assertTrue((self.leases / 'local.json').exists())
        self.assertFalse((self.leases / 'base.json').exists())

    def test_project_root_walks_up_and_resolves_worktrees(self):
        repo = self.project(self.tmp / 'repo', 'shop')
        deep = repo / 'web' / 'modules'
        deep.mkdir(parents=True)
        self.assertEqual(self.g.project_root(str(deep)), str(repo))
        tree = self.project(repo / '.claude' / 'worktrees' / 'x', 'shop')
        self.assertEqual(self.g.project_root(str(tree / 'web')) if (tree / 'web').exists() else self.g.project_root(str(tree)),
                         str(tree))
        self.assertIsNone(self.g.project_root(str(self.tmp)))

    def test_project_root_follows_symlinks_to_the_real_path(self):
        repo = self.project(self.tmp / 'repo', 'shop')
        link = self.tmp / 'link'
        link.symlink_to(repo)
        self.assertEqual(self.g.project_root(str(link)), str(repo))

    def test_a_worktree_cannot_take_over_the_checkout(self):
        repo = self.project(self.tmp / 'repo', 'shop')
        tree = self.project(repo / '.claude' / 'worktrees' / 'worktree-x-20260101', 'shop')
        self.assertEqual(self.guard(repo, 'start').returncode, 0)
        r = self.guard(tree, 'start')
        self.assertEqual(r.returncode, 3)
        self.assertIn(str(repo), r.stderr)
        self.assertEqual(self.guard(tree, 'stop').returncode, 3)
        self.assertEqual(self.lease('shop')['approot'], str(repo))

    def test_unsafe_names_make_safe_lease_files(self):
        self.assertEqual(os.path.dirname(self.g.lease_path('../x')), self.g.LEASES)
        self.assertEqual(os.path.dirname(self.g.lease_path('.hidden')), self.g.LEASES)
        self.assertFalse(os.path.basename(self.g.lease_path('.hidden')).startswith('.'))


class ParseTests(unittest.TestCase):
    def setUp(self):
        self.g = load_guard()

    def test_parse(self):
        p = self.g.parse
        self.assertEqual(p(['start']), ('start', [], False))
        self.assertEqual(p(['add', 'a', 'b']), ('start', ['a', 'b'], False))
        self.assertEqual(p(['-j', '--skip-hooks', 'stop', 'a']), ('stop', ['a'], False))
        self.assertEqual(p(['start', '--profiles', 'x', 'a']), ('start', ['a'], False))
        self.assertEqual(p(['start', '--seed-snapshot=s', 'a']), ('start', ['a'], False))
        self.assertEqual(p(['stop', '--all']), ('stop', [], True))
        self.assertEqual(p(['stop', '-a']), ('stop', [], True))
        self.assertEqual(p(['stop', '-Oa']), ('stop', [], True))
        self.assertEqual(p(['stop', '-U', 'a']), ('stop', ['a'], False))
        self.assertEqual(p(['delete', '-Oy', 'a']), ('delete', ['a'], False))
        self.assertEqual(p(['stop', '--', '-odd']), ('stop', ['-odd'], False))
        self.assertEqual(p(['rm', 'a']), ('stop', ['a'], False))
        self.assertEqual(p(['pause', 'a']), ('pause', ['a'], False))

    def test_parse_ignores_what_it_does_not_decide(self):
        p = self.g.parse
        for argv in ([], ['-h'], ['--version'], ['list'], ['help', 'stop'], ['start', '-h'], ['stop', '--help'],
                     ['delete', 'images'], ['stop', '-s'], ['stop', '--select'], ['-j']):
            with self.subTest(argv=argv):
                self.assertIsNone(p(argv))


class RealDdevLookupTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.g = load_guard()

    def test_path_lookup_skips_the_wrapper_in_local_bin_and_the_guard(self):
        wrappers = self.home / '.local' / 'bin'
        wrappers.mkdir(parents=True)
        wrapper = wrappers / 'ddev'
        wrapper.write_text('#!/bin/sh\nexec python3 -B guard "$@"\n')
        wrapper.chmod(0o755)
        link = self.tmp / 'links'
        link.mkdir()
        (link / 'ddev').symlink_to(GUARD)
        real_dir = self.tmp / 'realbin'
        real_dir.mkdir()
        (real_dir / 'ddev').write_text(FAKE)
        (real_dir / 'ddev').chmod(0o755)
        path = os.pathsep.join([str(wrappers), str(link), str(real_dir)])
        env = {'HOME': str(self.home), 'PATH': path}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(self.g, 'DEFAULT_REAL', str(self.tmp / 'absent')):
            self.assertEqual(self.g.find_real(), str(real_dir / 'ddev'))

    def test_default_location_wins_over_path(self):
        with mock.patch.dict(os.environ, {'HOME': str(self.home), 'PATH': ''}, clear=True), \
                mock.patch.object(self.g, 'DEFAULT_REAL', str(self.fake)):
            self.assertEqual(self.g.find_real(), str(self.fake))

    def test_nothing_found(self):
        with mock.patch.dict(os.environ, {'HOME': str(self.home), 'PATH': str(self.tmp)}, clear=True), \
                mock.patch.object(self.g, 'DEFAULT_REAL', str(self.tmp / 'absent')):
            self.assertIsNone(self.g.find_real())


class LeaseToolTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.main = self.project(self.tmp / 'site', 'shop')
        self.copy = self.project(self.tmp / 'site-copy', 'shop')

    def test_list_on_an_empty_state_dir(self):
        r = self.lease_tool(self.tmp, 'list')
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'No leases.'))
        self.assertEqual(self.lease_tool(self.tmp).stdout.strip(), 'No leases.')

    def test_claim_list_and_state(self):
        r = self.lease_tool(self.main, 'claim')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('Leased "shop"', r.stdout)
        row = self.lease_tool(self.tmp, 'list').stdout.split('\t')
        self.assertEqual((row[0], row[1], row[3].strip()), ('shop', str(self.main), 'ok'))
        shutil.rmtree(self.main)
        self.assertIn('STALE', self.lease_tool(self.tmp, 'list').stdout)

    def test_claim_conflicts_until_release_and_stale_can_be_claimed(self):
        self.lease_tool(self.main, 'claim')
        r = self.lease_tool(self.copy, 'claim')
        self.assertEqual(r.returncode, 1)
        self.assertIn(str(self.main), r.stderr)
        self.assertEqual(self.lease_tool(self.tmp, 'release', 'shop').returncode, 0)
        self.assertEqual(self.lease_tool(self.copy, 'claim').returncode, 0)
        self.assertEqual(self.lease('shop')['approot'], str(self.copy))
        shutil.rmtree(self.copy)
        self.project(self.copy, 'shop')
        self.assertEqual(self.lease_tool(self.copy, 'claim').returncode, 0)

    def test_claim_makes_the_guard_refuse_the_copy(self):
        self.lease_tool(self.main, 'claim')
        self.assertEqual(self.guard(self.copy, 'start').returncode, 3)

    def test_release_unknown_and_claim_outside_a_project_fail(self):
        self.assertEqual(self.lease_tool(self.tmp, 'release', 'nope').returncode, 1)
        r = self.lease_tool(self.tmp, 'claim')
        self.assertEqual(r.returncode, 1)
        self.assertIn('Not inside a DDEV project', r.stderr)

    def test_corrupt_lease_is_listed_and_can_be_released(self):
        self.leases.mkdir(parents=True)
        (self.leases / 'shop.json').write_text('garbage')
        self.assertIn('CORRUPT', self.lease_tool(self.tmp, 'list').stdout)
        self.assertEqual(self.lease_tool(self.tmp, 'release', 'shop').returncode, 0)
        self.assertEqual(self.lease_tool(self.tmp, 'list').stdout.strip(), 'No leases.')

    def test_bad_usage_is_exit_2(self):
        self.assertEqual(self.lease_tool(self.tmp, 'bogus').returncode, 2)
        self.assertEqual(self.lease_tool(self.tmp, 'release').returncode, 2)

    def test_it_loads_the_guard_that_sits_next_to_it(self):
        bin_dir = self.tmp / 'installed'
        bin_dir.mkdir()
        shutil.copy(GUARD, bin_dir / 'ddev-name-guard')
        shutil.copy(LEASE, bin_dir / 'ddev-name-lease')
        r = subprocess.run([sys.executable, '-B', str(bin_dir / 'ddev-name-lease'), 'list'], cwd=str(self.tmp),
                           env=self.env(), capture_output=True, text=True, timeout=30)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'No leases.'))


if __name__ == '__main__':
    unittest.main()
