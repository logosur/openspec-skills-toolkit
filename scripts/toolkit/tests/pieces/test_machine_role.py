"""Tests of the machine role: the helper (global/scripts/lib/machine_role.py), the `machine-role` command, and how the
installer and `services` treat it. The actors it holds on standby are tested next to their own pieces (test_routines,
test_fallback_mode, test_supervisor_lock, test_usage_watch).

Every run uses a throwaway HOME and its own config and override directories, and MACHINE_ROLE_HOST names the host, so
nothing here depends on the machine it runs on and nothing touches a real Claude dir.

Run from the repository root:  python3 -m unittest scripts.toolkit.tests.pieces.test_machine_role
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests import test_installer as base

ENTRY = str(REPO_ROOT / 'global/scripts/machine-role')
HELPER = REPO_ROOT / 'global/scripts/lib/machine_role.py'
HOST = 'test-host'
SCRUB = ('CLAUDE_TOOLKIT_', 'CLAUDE_CONFIG_DIR', 'MACHINE_ROLE_')


def load_helper():
    spec = importlib.util.spec_from_file_location('machine_role_under_test', HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)      # puts its own lib folder on sys.path, where toolkit_config lives
    return module


M = load_helper()


def write_piece(directory, values=None, raw=None, name='machine-role.json'):
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, name), 'w') as fh:
        fh.write(raw if raw is not None else json.dumps(values))


class Isolated(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='machine-role-test-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, 'home')
        self.config = os.path.join(self.tmp, 'config')
        self.override = os.path.join(self.tmp, 'override')
        os.makedirs(self.home)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(SCRUB)}
        self.env.update(HOME=self.home, CLAUDE_TOOLKIT_CONFIG_DIR=self.config, CLAUDE_TOOLKIT_OVERRIDE=self.override,
                        MACHINE_ROLE_HOST=HOST)

    def standby(self):
        write_piece(self.config, {'hosts': {HOST: 'standby'}, 'default': 'active'})

    def cli(self, *args, env=None):
        return subprocess.run([sys.executable, ENTRY, *args], capture_output=True, text=True, timeout=60,
                              env=dict(self.env, **(env or {})), cwd=self.tmp)


class HelperTest(Isolated):
    def role(self):
        with mock.patch.dict(os.environ, self.env):
            return M.resolve(), M.role(), M.is_standby()

    def test_shipped_defaults_make_every_host_active(self):
        shipped = json.loads((REPO_ROOT / 'global/config/machine-role.json').read_text())
        self.assertEqual(shipped, {'hosts': {}, 'default': 'active'})
        write_piece(self.config, shipped)
        (_, why), role, standby = self.role()
        self.assertEqual((role, standby), ('active', False))
        self.assertIn('default', why)

    def test_a_missing_piece_is_active(self):
        self.assertEqual(self.role()[1], 'active')

    def test_the_host_entry_wins_over_the_default(self):
        write_piece(self.config, {'hosts': {HOST: 'standby'}, 'default': 'active'})
        (_, why), role, standby = self.role()
        self.assertEqual((role, standby), ('standby', True))
        self.assertIn('own entry', why)
        write_piece(self.config, {'hosts': {HOST: 'active', 'other': 'standby'}, 'default': 'standby'})
        self.assertEqual(self.role()[1], 'active')

    def test_another_hosts_entry_does_not_apply(self):
        write_piece(self.config, {'hosts': {'other': 'standby'}, 'default': 'active'})
        self.assertEqual(self.role()[1], 'active')

    def test_the_default_applies_to_a_host_without_an_entry(self):
        write_piece(self.config, {'hosts': {}, 'default': 'standby'})
        self.assertEqual(self.role()[1], 'standby')

    def test_everything_unexpected_reads_as_active(self):
        for values in ({'hosts': {HOST: 'paused'}, 'default': 'standby'}, {'hosts': {HOST: None}},
                       {'hosts': {HOST: ['standby']}}, {'hosts': 'standby'}, {'hosts': [HOST]},
                       {'default': 'sleeping'}, {'default': 3}, {'hosts': None, 'default': None}, {}):
            write_piece(self.config, values)
            self.assertEqual(self.role()[1], 'active', values)
        for raw in ('{not json', '[]', '"standby"', ''):
            write_piece(self.config, raw=raw)
            self.assertEqual(self.role()[1], 'active', raw)

    def test_resolve_from_never_raises(self):
        for bad in (None, 5, 'x', [], {'hosts': {HOST: object()}}):
            self.assertEqual(M.resolve_from(bad, HOST)[0], 'active')

    def test_the_host_name_comes_from_the_machine_unless_overridden(self):
        with mock.patch.dict(os.environ, self.env), mock.patch.object(M.socket, 'gethostname', return_value='real'):
            self.assertEqual(M.hostname(), HOST)
            os.environ.pop('MACHINE_ROLE_HOST')
            self.assertEqual(M.hostname(), 'real')

    def test_a_notice_is_printed_once_per_interval_when_it_has_a_stamp(self):
        stamp = os.path.join(self.tmp, 'state', 'held.stamp')
        with mock.patch('builtins.print') as out:
            self.assertTrue(M.notice('held', stamp))
            self.assertFalse(M.notice('held', stamp))
            self.assertEqual(out.call_count, 1)
            os.utime(stamp, (1, 1))
            self.assertTrue(M.notice('held', stamp))
            self.assertTrue(M.notice('always'))
            self.assertTrue(M.notice('always'))

    def test_an_unwritable_stamp_never_raises(self):
        blocker = os.path.join(self.tmp, 'file')
        Path(blocker).write_text('x')
        with mock.patch('builtins.print'):
            self.assertTrue(M.notice('held', os.path.join(blocker, 'sub', 'held.stamp')))


class StatusTest(Isolated):
    def test_status_says_the_role_the_reason_and_what_is_held(self):
        self.standby()
        r = self.cli('status')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('role: standby', r.stdout)
        self.assertIn('own entry', r.stdout)
        self.assertIn('held on this machine (standby)', r.stdout)
        for actor in ('routines tick', 'watchdog', 'acquire and reclaim', 'usage-role --claim', 'claude-rc',
                      'fallback-mode tick'):
            self.assertIn(actor, r.stdout)

    def test_status_on_an_active_machine_says_nothing_is_held(self):
        r = self.cli('status')
        self.assertIn('role: active', r.stdout)
        self.assertIn('held only if this machine is set to standby', r.stdout)

    def test_status_json(self):
        self.standby()
        data = json.loads(self.cli('status', '--json').stdout)
        self.assertEqual((data['role'], data['host']), ('standby', HOST))
        self.assertEqual(len(data['held_on_standby']), len(M.HELD))
        self.assertEqual(json.loads(self.cli('status', '--json', env={'MACHINE_ROLE_HOST': 'x'}).stdout)['held_on_standby'], [])

    def test_a_corrupt_piece_is_active_and_status_still_works(self):
        write_piece(self.config, raw='{broken')
        r = self.cli('status')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('role: active', r.stdout)


class ExecIfActiveTest(Isolated):
    def test_it_runs_the_command_when_active_and_keeps_its_exit_code(self):
        r = self.cli('exec-if-active', '--', sys.executable, '-c', 'import sys; print("ran"); sys.exit(7)')
        self.assertEqual((r.returncode, r.stdout.strip()), (7, 'ran'))

    def test_arguments_that_look_like_options_reach_the_command(self):
        r = self.cli('exec-if-active', '--', sys.executable, '-c', 'import sys; print(sys.argv[1:])', '--json', '-x')
        self.assertEqual(r.stdout.strip(), "['--json', '-x']")

    def test_on_standby_it_logs_one_line_and_exits_0_without_running_it(self):
        self.standby()
        marker = os.path.join(self.tmp, 'ran')
        r = self.cli('exec-if-active', '--', sys.executable, '-c', f'open({marker!r}, "w").close()')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(r.stdout.strip().splitlines()), 1)
        self.assertIn('standby', r.stdout)
        self.assertFalse(os.path.exists(marker))

    def test_a_missing_command_is_127_and_no_command_is_a_usage_error(self):
        self.assertEqual(self.cli('exec-if-active', '--', '/nonexistent/command').returncode, 127)
        self.assertEqual(self.cli('exec-if-active', '--').returncode, 2)


class HookTest(Isolated):
    def test_the_hook_is_silent_when_active(self):
        r = self.cli('hook')
        self.assertEqual((r.returncode, r.stdout), (0, ''))

    def test_the_hook_names_the_role_and_the_way_back_on_standby(self):
        self.standby()
        r = self.cli('hook')
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)['hookSpecificOutput']
        self.assertEqual(out['hookEventName'], 'SessionStart')
        self.assertEqual(out['additionalContext'], M.MESSAGE)
        self.assertIn('`machine-role set active`', out['additionalContext'])
        self.assertIn('`machine-role set standby`', out['additionalContext'])


class SetTest(Isolated):
    def installed(self, values=None):
        write_piece(self.config, values if values is not None else {'hosts': {}, 'default': 'active'})

    def read(self, where):
        return json.loads(Path(where, 'machine-role.json').read_text())

    def test_it_writes_the_override_and_the_installed_piece(self):
        self.installed()
        os.makedirs(self.override)
        r = self.cli('set', 'standby')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.read(os.path.join(self.override, 'config'))['hosts'], {HOST: 'standby'})
        self.assertEqual(self.read(self.config), {'hosts': {HOST: 'standby'}, 'default': 'active'})
        self.assertEqual(self.cli('status').stdout.splitlines()[0], 'role: standby')
        self.assertEqual(self.cli('set', 'active').returncode, 0)
        self.assertEqual(self.read(self.config)['hosts'], {HOST: 'active'})
        self.assertEqual(self.cli('status').stdout.splitlines()[0], 'role: active')

    def test_other_hosts_and_other_keys_are_kept(self):
        self.installed({'hosts': {'other': 'standby'}, 'default': 'active'})
        write_piece(os.path.join(self.override, 'config'), {'hosts': {'other': 'standby'}, 'note': 'mine'})
        self.assertEqual(self.cli('set', 'standby').returncode, 0)
        self.assertEqual(self.read(os.path.join(self.override, 'config')),
                         {'hosts': {'other': 'standby', HOST: 'standby'}, 'note': 'mine'})
        self.assertEqual(self.read(self.config)['hosts'], {'other': 'standby', HOST: 'standby'})

    def test_without_an_override_directory_nothing_changes(self):
        self.installed()
        before = self.read(self.config)
        r = self.cli('set', 'standby')
        self.assertEqual(r.returncode, 2)
        self.assertIn('no override directory', r.stderr)
        self.assertEqual(self.read(self.config), before)
        self.assertFalse(os.path.exists(self.override))

    def test_without_an_installed_piece_nothing_changes(self):
        os.makedirs(self.override)
        r = self.cli('set', 'standby')
        self.assertEqual(r.returncode, 2)
        self.assertIn('missing or unreadable', r.stderr)
        self.assertEqual(os.listdir(self.override), [])

    def test_a_piece_that_cannot_be_read_is_never_overwritten(self):
        self.installed()
        write_piece(os.path.join(self.override, 'config'), raw='{broken')
        self.assertEqual(self.cli('set', 'standby').returncode, 2)
        self.assertEqual(Path(self.override, 'config', 'machine-role.json').read_text(), '{broken')
        self.installed({'hosts': ['x']})
        write_piece(os.path.join(self.override, 'config'), {'hosts': {}})
        self.assertEqual(self.cli('set', 'standby').returncode, 2)
        self.assertEqual(self.read(os.path.join(self.override, 'config')), {'hosts': {}})

    def test_an_unknown_role_is_refused(self):
        self.assertEqual(self.cli('set', 'paused').returncode, 2)


class Installed(base.Sandbox):
    """The installer, with the real install of the `core` module in a throwaway HOME."""
    modules = 'core'

    def setUp(self):
        super().setUp()
        self.override.mkdir()
        self.write('override.yaml', 'schema: 1\n', self.override)
        code, out = self.run_cli('install', override=True)
        self.assertEqual(code, 0, out)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(SCRUB)}
        self.env.update(HOME=str(self.home), CLAUDE_TOOLKIT_OVERRIDE=str(self.override), MACHINE_ROLE_HOST=HOST)

    def machine_role(self, *args):
        return subprocess.run([sys.executable, str(self.target / 'scripts/machine-role'), *args], capture_output=True,
                              text=True, timeout=60, env=self.env, cwd=str(self.tmp))

    def test_the_core_module_installs_the_command_the_helper_the_piece_and_the_hook(self):
        for rel in ('scripts/machine-role', 'scripts/lib/machine_role.py', 'toolkit/config/machine-role.json'):
            self.assertTrue((self.target / rel).is_file(), rel)
        self.assertTrue((self.target / 'scripts/machine-role').stat().st_mode & 0o100)
        self.assertEqual(json.loads((self.target / 'toolkit/config/machine-role.json').read_text()),
                         {'default': 'active', 'hosts': {}})
        starts = self.settings()['hooks']['SessionStart']
        commands = [h['command'] for entry in starts for h in entry['hooks']]
        self.assertIn('python3 ~/.claude/scripts/machine-role hook', commands)
        self.assertEqual(self.machine_role('status').stdout.splitlines()[0], 'role: active')

    def test_set_then_install_again_changes_nothing_and_leaves_no_drift(self):
        r = self.machine_role('set', 'standby')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.machine_role('status').stdout.splitlines()[0], 'role: standby')
        before = base.snapshot(self.target)
        code, out = self.run_cli('install', override=True)
        self.assertEqual(code, 0, out)
        self.assertIn('already installed', out)
        self.assertEqual(base.snapshot(self.target), before)
        code, out = self.run_cli('drift', override=True)
        self.assertEqual(code, 0, out)
        installed = json.loads((self.target / 'toolkit/config/machine-role.json').read_text())
        self.assertEqual(installed['hosts'], {HOST: 'standby'})

    def test_a_host_entry_already_in_the_override_is_what_an_install_writes(self):
        self.write('config/machine-role.json', json.dumps({'hosts': {HOST: 'standby'}}), self.override)
        code, out = self.run_cli('install', override=True)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.machine_role('status').stdout.splitlines()[0], 'role: standby')
        self.assertEqual(self.machine_role('hook').returncode, 0)


if __name__ == '__main__':
    unittest.main()
