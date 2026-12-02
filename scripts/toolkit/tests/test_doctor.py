"""`doctor` and `manifest`. A throwaway HOME, and a PATH that holds only fake binaries: nothing depends on this machine."""
from __future__ import annotations

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout

from scripts.toolkit import cli, manifest as manifest_mod
from scripts.toolkit.tests import test_installer as base

SECRET = 'sk-secret-value-that-must-never-leave-the-machine'


class DoctorBase(base.Sandbox):
    modules = 'core'

    def setUp(self):
        super().setUp()
        self.bin = self.tmp / 'fakebin'
        self.bin.mkdir()
        os.environ['PATH'] = str(self.bin)            # only what a test puts here exists
        (self.bin / 'python3').symlink_to(sys.executable)
        for name in ('git', 'gh', 'pgrep', 'claude'):
            self.fake(name, 'echo "$0 1.2.3"\n')
        self.fake('systemctl', 'case "$2" in is-enabled) echo enabled;; esac\nexit 0\n')
        self.fake('loginctl', 'echo yes\n')

    def fake(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text('#!/bin/sh\n' + body)
        path.chmod(0o755)

    def declare(self, text: str) -> None:
        self.write('override.yaml', 'schema: 1\n' + text, self.override)

    def run_main(self, *args: str, override: bool = False) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        argv = [*args, '--target', str(self.target), '--override', str(self.override) if override else '']
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue() + err.getvalue()

    def doctor(self, *args: str, override: bool = False) -> tuple[int, dict[str, str], str]:
        code, out = self.run_main('doctor', *args, override=override)
        lines = {}
        for line in out.splitlines():
            level, _, rest = line.partition(' ')
            if level in ('OK', 'WARN', 'FAIL'):
                lines[rest.strip()] = level
        return code, lines, out

    def level_of(self, lines: dict[str, str], start: str) -> str | None:
        found = [lvl for text, lvl in lines.items() if text.startswith(start)]
        return found[0] if found else None


class Dependencies(DoctorBase):
    def test_no_install_is_a_failure_with_the_command_to_run(self):
        code, lines, out = self.doctor()
        self.assertEqual(code, 1, out)
        self.assertIn('FAIL the toolkit is not installed in', out)
        self.assertIn('./install.sh install', out)

    def test_a_clean_core_install_passes_and_the_output_is_one_line_per_check(self):
        self.run_cli('install')
        code, lines, out = self.doctor()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.level_of(lines, 'git found'), 'OK')
        self.assertEqual(self.level_of(lines, "settings.json keeps attribution empty"), 'OK')
        for line in out.splitlines():
            self.assertRegex(line, r'^(OK|WARN|FAIL) |^doctor: ')

    def test_the_role_of_the_machine_is_printed_active_by_default_and_standby_when_set(self):
        self.run_cli('install')
        os.environ.pop('MACHINE_ROLE_HOST', None)
        code, lines, out = self.doctor()
        self.assertEqual(self.level_of(lines, 'machine role: active'), 'OK')
        host = 'doctor-test-host'
        piece = self.target / 'toolkit/config/machine-role.json'
        piece.write_text(json.dumps({'hosts': {host: 'standby'}, 'default': 'active'}))
        os.environ['MACHINE_ROLE_HOST'] = host
        self.addCleanup(os.environ.pop, 'MACHINE_ROLE_HOST', None)
        code, lines, out = self.doctor()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.level_of(lines, 'machine role: standby'), 'OK')
        self.assertIn('machine-role set active', out)
        piece.write_text('{broken')
        code, lines, out = self.doctor()
        self.assertEqual(self.level_of(lines, 'machine role: active'), 'OK')

    def test_a_missing_helper_of_an_installed_module_is_a_warning_and_a_fix(self):
        self.modules = 'core,supervision'
        self.run_cli('install')
        code, lines, out = self.doctor()
        self.assertEqual(self.level_of(lines, 'flock not found'), 'WARN')
        self.assertIn('apt install util-linux', out)
        self.fake('flock', 'exit 0\n')
        code, lines, out = self.doctor()
        self.assertEqual(self.level_of(lines, 'flock found'), 'OK')

    def test_claude_is_required_by_routines_and_only_advised_otherwise(self):
        self.run_cli('install')
        (self.bin / 'claude').unlink()
        code, lines, out = self.doctor()
        self.assertEqual((code, self.level_of(lines, 'claude not found')), (0, 'WARN'))
        self.modules = 'core,routines'
        self.run_cli('install')
        code, lines, out = self.doctor()
        self.assertEqual((code, self.level_of(lines, 'claude not found')), (1, 'FAIL'))

    def test_the_fallback_sandbox_needs_bwrap_socat_and_a_user_namespace(self):
        self.modules = 'core,accounts,provider-fallback'
        self.run_cli('install')
        code, lines, out = self.doctor()
        self.assertEqual(self.level_of(lines, 'bwrap not found'), 'FAIL')
        self.assertEqual(self.level_of(lines, 'socat not found'), 'FAIL')
        self.fake('socat', 'exit 0\n')
        self.fake('bwrap', 'echo "bwrap: No permissions to create new namespace" >&2\nexit 1\n')
        code, lines, out = self.doctor()
        self.assertEqual(code, 1)
        self.assertEqual(self.level_of(lines, 'bwrap cannot create a user namespace'), 'FAIL')
        self.assertIn('apparmor_restrict_unprivileged_userns', out)
        self.fake('bwrap', 'exit 0\n')
        code, lines, out = self.doctor()
        self.assertEqual(self.level_of(lines, 'unprivileged user namespaces work'), 'OK')

    def test_systemd_session_and_linger(self):
        self.modules = 'core,routines'
        self.run_cli('install')
        self.fake('loginctl', 'echo no\n')
        code, lines, out = self.doctor()
        self.assertEqual(self.level_of(lines, 'linger is no'), 'WARN')
        self.assertIn('sudo loginctl enable-linger', out)
        self.fake('systemctl', 'exit 1\n')
        code, lines, out = self.doctor()
        self.assertEqual((code, self.level_of(lines, 'no systemd user session')), (1, 'FAIL'))

    def test_attribution_turned_on_is_a_failure(self):
        self.run_cli('install')
        live = self.settings()
        live['attribution'] = {'commit': 'Co-Authored-By: someone', 'pr': ''}
        self.write('settings.json', json.dumps(live))
        code, lines, out = self.doctor()
        self.assertEqual((code, self.level_of(lines, 'settings.json turns commit or PR attribution on')), (1, 'FAIL'))

    def test_doctor_reads_only(self):
        self.run_cli('install')
        before = base.snapshot(self.target)
        self.doctor()
        self.assertEqual(base.snapshot(self.target), before)


class ServicesState(DoctorBase):
    modules = 'core,routines'

    def test_units_not_written_then_written_and_enabled(self):
        self.run_cli('install')
        code, lines, out = self.doctor()
        self.assertEqual(self.level_of(lines, 'unit claude-routines.timer is not written'), 'WARN')
        self.assertIn('./install.sh services --enable', out)
        self.run_main('services')
        code, lines, out = self.doctor()
        self.assertEqual(self.level_of(lines, 'unit claude-routines.timer enabled'), 'OK')    # the fake says enabled
        self.fake('systemctl', 'echo disabled\nexit 1\n')
        code, lines, out = self.doctor()
        self.assertEqual(self.level_of(lines, 'unit claude-routines.timer is written but not enabled'), 'WARN')


class OverrideDeclarations(DoctorBase):
    def test_wrappers_and_extra_tools_the_override_declares(self):
        self.declare('machine:\n  bin:\n    - name: ddev\n      why: DDEV with the name guard\n'
                     '      requires: ["~/.local/libexec/ddev-name-guard"]\n  tools: {rclone: the drive backup, gpg: ""}\n')
        self.run_cli('install', override=True)
        code, lines, out = self.doctor(override=True)
        self.assertEqual(code, 1, out)
        self.assertEqual(self.level_of(lines, '~/.local/bin/ddev is missing'), 'FAIL')
        self.assertEqual(self.level_of(lines, 'rclone not found'), 'FAIL')
        self.assertEqual(self.level_of(lines, 'gpg not found'), 'FAIL')
        wrapper = self.home / '.local/bin/ddev'
        wrapper.parent.mkdir(parents=True)
        wrapper.write_text('#!/bin/sh\n')
        wrapper.chmod(0o755)
        self.fake('rclone', 'exit 0\n')
        self.fake('gpg', 'exit 0\n')
        code, lines, out = self.doctor(override=True)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.level_of(lines, '~/.local/bin/ddev present'), 'OK')
        self.assertEqual(self.level_of(lines, '~/.local/libexec/ddev-name-guard is missing, so the ddev wrapper silently skips'), 'WARN')
        guard = self.home / '.local/libexec/ddev-name-guard'
        guard.parent.mkdir(parents=True)
        guard.write_text('x')
        code, lines, out = self.doctor(override=True)
        self.assertEqual(self.level_of(lines, '~/.local/libexec/ddev-name-guard present'), 'OK')

    def test_leftovers_the_installer_skipped_are_reported_again_by_doctor(self):
        self.write('files/rules/old.md.bak-1', 'x', self.override)
        self.run_cli('install', override=True)
        code, lines, out = self.doctor(override=True)
        self.assertEqual(self.level_of(lines, 'override files/rules/old.md.bak-1 is a backup copy'), 'WARN')


class SupervisionSkillLint(DoctorBase):
    modules = 'core,supervision'

    def test_the_installed_skill_passes_and_an_override_past_the_compaction_cut_fails(self):
        self.run_cli('install')
        code, lines, out = self.doctor()
        self.assertEqual(self.level_of(lines, 'supervision skill passes skill-lint'), 'OK', out)
        shipped = (self.target / 'skills/supervisa-sesiones/SKILL.md').read_text(encoding='utf-8')
        self.write('files/skills/supervisa-sesiones/SKILL.md', shipped + '\n' + 'x' * 18000 + '\n', self.override)
        self.run_cli('install', override=True)
        code, lines, out = self.doctor(override=True)
        self.assertEqual(code, 1, out)
        self.assertEqual(self.level_of(lines, 'supervision skill fails skill-lint: CORE_TOO_LONG'), 'FAIL', out)
        self.assertIn('reference/', out)

    def test_without_the_supervision_module_there_is_no_skill_check(self):
        self.modules = 'core'
        self.run_cli('install')
        code, lines, out = self.doctor()
        self.assertIsNone(self.level_of(lines, 'supervision skill'), out)


class Manifest(DoctorBase):
    modules = 'core,routines'

    def setUp(self):
        super().setUp()
        self.out = self.tmp / 'scratch' / 'machine.json'
        self.write('settings.json', json.dumps({'defaults': {'theme': 'dark', 'env': {'TOKEN': SECRET}}, 'managed': {'model': 'sonnet'}}), self.override)
        self.write('config/routines.json', json.dumps({'vault_dir': f'/srv/{SECRET}'}), self.override)
        self.declare('machine:\n  bin: [rc]\n')
        self.run_cli('install', override=True)

    def make(self) -> dict:
        code, out = self.run_main('manifest', '--out', str(self.out), override=True)
        self.assertEqual(code, 0, out)
        return json.loads(self.out.read_text())

    def test_content_and_no_secret_or_file_content(self):
        m = self.make()
        text = self.out.read_text()
        self.assertNotIn(SECRET, text)
        self.assertNotIn('Co-Authored', text)
        self.assertEqual(m['modules'], ['core', 'routines'])
        self.assertIn('rules/autoria-commits.md', m['files'])
        self.assertRegex(m['files']['rules/autoria-commits.md'], r'^[0-9a-f]{64}$')
        self.assertEqual(sorted(k for k in m['settings_keys'] if k in ('model', 'theme', 'env', 'hooks', 'attribution')),
                         ['attribution', 'env', 'hooks', 'model', 'theme'])
        self.assertTrue(m['override']['hash'])
        self.assertEqual(m['bin']['rc'], {'present': False, 'symlink': False})
        self.assertEqual(m['binaries']['git'], '1.2.3')
        self.assertIsNone(m['binaries']['jq'])
        self.assertTrue(m['units']['claude-routines.timer']['enabled'])
        self.assertTrue(m['host'])

    def test_it_writes_only_the_out_file_and_refuses_one_inside_the_claude_dir(self):
        before = base.snapshot(self.target)
        self.make()
        self.assertEqual(base.snapshot(self.target), before)
        code, out = self.run_main('manifest', '--out', str(self.target / 'toolkit' / 'm.json'), override=True)
        self.assertEqual(code, 2, out)
        self.assertFalse((self.target / 'toolkit' / 'm.json').exists())

    def test_the_override_hash_follows_the_override_content_not_its_lock_or_secrets(self):
        first = self.make()['override']['hash']
        self.write('secrets/token', SECRET, self.override)
        (self.override / 'override.lock.json').write_text('{"files": {}}')
        self.assertEqual(self.make()['override']['hash'], first)
        self.write('files/rules/mine.md', 'new\n', self.override)
        self.assertNotEqual(self.make()['override']['hash'], first)

    def test_without_out_it_prints_json(self):
        code, out = self.run_main('manifest', override=True)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['schema'], manifest_mod.SCHEMA)


class Against(DoctorBase):
    modules = 'core,routines'

    def setUp(self):
        super().setUp()
        self.run_cli('install')
        code, out = self.run_main('manifest')
        self.old = json.loads(out)
        self.path = self.tmp / 'other-machine.json'

    def against(self, old: dict | None = None) -> tuple[int, dict[str, str], str]:
        self.path.write_text(json.dumps(old or self.old))
        return self.doctor('--against', str(self.path))

    def test_the_same_machine_has_no_differences_and_lists_the_manual_steps(self):
        code, lines, out = self.against()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.level_of(lines, 'all '), 'OK')
        self.assertEqual(self.level_of(lines, 'same modules'), 'OK')
        self.assertIn('manual steps', out)
        for step in ('claude auth login', 'gh auth login', 'routines login', 'connectors', 'account-switch-resume', 'rclone OAuth'):
            self.assertIn(step, out)

    def test_differences_are_listed_with_what_to_do(self):
        old = json.loads(json.dumps(self.old))
        old['modules'].append('supervision')
        old['files']['rules/only-there.md'] = 'a' * 64
        old['files']['rules/autoria-commits.md'] = 'b' * 64
        old['settings_keys'] += ['remoteControlAtStartup']
        old['units']['supervisor-watchdog.timer'] = {'enabled': True}
        old['bin'] = {'rc': {'present': True, 'symlink': False, 'sha256': 'c' * 64}}
        old['binaries']['jq'] = '1.7'
        old['toolkit']['commit'] = 'f' * 40
        old['override']['hash'] = 'd' * 64
        self.fake('systemctl', 'case "$3" in supervisor-watchdog.timer) echo disabled; exit 1;; *) echo enabled;; esac\n')
        code, lines, out = self.against(old)
        self.assertEqual(code, 1, out)
        self.assertEqual(self.level_of(lines, 'modules installed there and not here: supervision'), 'FAIL')
        self.assertEqual(self.level_of(lines, '1 installed file(s) there are missing here, e.g. rules/only-there.md'), 'FAIL')
        self.assertEqual(self.level_of(lines, '1 installed file(s) differ in content'), 'WARN')
        self.assertEqual(self.level_of(lines, 'settings keys there and not here: remoteControlAtStartup'), 'WARN')
        self.assertEqual(self.level_of(lines, 'unit supervisor-watchdog.timer is enabled there and not here'), 'WARN')
        self.assertEqual(self.level_of(lines, '~/.local/bin/rc exists there and not here'), 'FAIL')
        self.assertEqual(self.level_of(lines, 'jq 1.7 is installed there and missing here'), 'WARN')
        self.assertEqual(self.level_of(lines, 'toolkit commit differs'), 'WARN')
        self.assertEqual(self.level_of(lines, 'the override differs'), 'WARN')
        self.assertIn('./install.sh services --enable', out)

    def test_a_manifest_that_cannot_be_read_is_an_error(self):
        self.path.write_text('{not json')
        code, out = self.run_main('doctor', '--against', str(self.path))
        self.assertEqual(code, 2, out)
        self.assertIn('cannot read the manifest', out)


if __name__ == '__main__':
    unittest.main()
