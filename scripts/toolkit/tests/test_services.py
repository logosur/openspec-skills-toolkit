"""`./install.sh services`: units and timers per installed module. Always a throwaway HOME and a fake `systemctl`
and `loginctl` first on PATH: nothing here can reach the real systemd."""
from __future__ import annotations

import io
import json
import os
import re
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from scripts.toolkit import cli, services
from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests import test_installer as base

MODULES = 'core,supervision,heavy-jobs,accounts,routines,usage,provider-fallback'


class ServicesBase(base.Sandbox):
    modules = MODULES

    def setUp(self):
        super().setUp()
        self.bin = self.tmp / 'fakebin'
        self.bin.mkdir()
        self.log = self.tmp / 'systemctl.log'
        self.fake('systemctl', f'echo "systemctl $*" >> {self.log}\nexit 0\n')
        self.fake('loginctl', 'echo yes\n')
        os.environ['PATH'] = f'{self.bin}{os.pathsep}{os.environ["PATH"]}'
        self.units = self.home / '.config/systemd/user'

    def fake(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text('#!/bin/sh\n' + body)
        path.chmod(0o755)

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []

    def install(self, override: bool = False) -> None:
        code, out = self.run_cli('install', override=override)
        self.assertEqual(code, 0, out)

    def svc(self, *args: str, override: bool = False) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        argv = ['services', *args, '--target', str(self.target), '--override', str(self.override) if override else '']
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue() + err.getvalue()


class Templates(unittest.TestCase):
    def test_every_template_uses_the_home_specifier_and_renders_completely(self):
        for path in sorted((REPO_ROOT / 'global' / 'systemd').glob('*.in')):
            text = path.read_text()
            self.assertNotRegex(text, r'/home/|/Users/', path.name)
            filled = re.sub(r'@[A-Z_]+@', 'x', text)
            self.assertNotIn('@', filled, path.name)
        out = services.render('claude-routines.service.in', {'CLAUDE_DIR': '%h/.claude'})
        self.assertIn('ExecStart=/usr/bin/env python3 %h/.claude/scripts/routines tick', out)

    def test_an_unfilled_placeholder_is_an_error(self):
        with self.assertRaises(RuntimeError):
            services.render('claude-rc.service.in', {})


def start_limit_s(template: str) -> int:
    """TimeoutStartSec of a rendered unit template, in seconds; 0 when it has none."""
    text = services.render(template, {'CLAUDE_DIR': '%h/.claude', 'CLOUD_TESTS_SWEEP': '', 'MEMORY_SAMPLE': ''}
                           if template.startswith('supervisor') else {'CLAUDE_DIR': '%h/.claude'})
    found = re.search(r'(?m)^TimeoutStartSec=(\d+)(s|min)$', text)
    return int(found.group(1)) * (60 if found.group(2) == 'min' else 1) if found else 0


class StartLimits(unittest.TestCase):
    """A oneshot has no start timeout by default: a hung pass keeps the unit active and its timer starts no other. The
    limit applies to each ExecStart on its own, and must leave room for the slowest honest one."""

    def test_the_watchdog_pass_has_a_limit_above_its_longest_single_wait(self):
        limit = start_limit_s('supervisor-watchdog.service.in')
        self.assertGreater(limit, 120 * 2)          # the nudge alone may take its own 120 s
        self.assertLessEqual(limit, 15 * 60)        # a hung pass is over soon after the next one was due

    def test_the_routines_tick_has_a_limit_above_its_own_waits(self):
        limit = start_limit_s('claude-routines.service.in')
        self.assertGreater(limit, (60 + 10 + 10) * 2)      # auth status, network probe, notification
        self.assertLessEqual(limit, 10 * 60)


class Write(ServicesBase):
    def test_without_an_install_it_stops_with_exit_2(self):
        code, out = self.svc()
        self.assertEqual(code, 2, out)
        self.assertFalse(self.units.exists())

    def test_files_only_by_default_no_systemctl_call_from_the_installer_or_the_pieces(self):
        self.install()
        code, out = self.svc()
        self.assertEqual(code, 0, out)
        self.assertIn('nothing was enabled', out)
        names = sorted(p.name for p in self.units.iterdir())
        self.assertEqual(names, ['claude-routines.service', 'claude-routines.timer', 'claude-sessions-sync.service',
                                 'supervisor-watchdog.service', 'supervisor-watchdog.timer',
                                 'usage-watch.service', 'usage-watch.timer'])
        self.assertEqual(self.calls(), [])
        watchdog = (self.units / 'supervisor-watchdog.service').read_text()
        self.assertIn('ExecStart=/usr/bin/env python3 %h/.claude/scripts/supervisor-lock watchdog --notify --nudge', watchdog)
        self.assertIn('ExecStart=-/usr/bin/env python3 %h/.claude/scripts/cloud-tests sweep', watchdog)   # heavy-jobs is in
        self.assertIn('ExecStart=-/usr/bin/env python3 %h/.claude/scripts/heavy-job sample', watchdog)   # so is heavy-job
        for name in ('claude-routines.service', 'claude-routines.timer', 'supervisor-watchdog.service', 'supervisor-watchdog.timer'):
            text = (self.units / name).read_text()
            self.assertNotIn(str(self.home), text, name)
            self.assertNotIn('/home/', text, name)
            self.assertNotIn('@', text, name)

    def test_the_cloud_tests_sweep_and_memory_sample_lines_only_exist_with_the_heavy_jobs_module(self):
        self.modules = 'core,supervision'
        self.install()
        self.svc()
        watchdog = (self.units / 'supervisor-watchdog.service').read_text()
        self.assertNotIn('cloud-tests', watchdog)
        self.assertNotIn('heavy-job', watchdog)
        self.assertFalse((self.units / 'claude-routines.timer').exists())      # routines is not installed

    def test_a_second_run_changes_nothing(self):
        self.install()
        self.svc()
        before = {p.name: p.read_text() for p in self.units.iterdir()}
        code, out = self.svc()
        self.assertEqual(code, 0, out)
        self.assertIn('same     ~/.config/systemd/user/claude-routines.timer', out)
        self.assertEqual({p.name: p.read_text() for p in self.units.iterdir()}, before)

    def test_dry_run_prints_and_writes_nothing(self):
        self.install()
        code, out = self.svc('--dry-run', '--enable')
        self.assertEqual(code, 0, out)
        self.assertIn('unit     ~/.config/systemd/user/claude-routines.timer', out)
        self.assertIn('skip     fallback-mode', out)
        self.assertFalse(self.units.exists())
        self.assertEqual(self.calls(), [])

    def test_the_linger_check_reports_and_never_runs_sudo(self):
        self.install()
        self.fake('loginctl', 'echo no\n')
        code, out = self.svc('--dry-run')
        self.assertIn('WARN linger is no', out)
        self.assertIn('sudo loginctl enable-linger', out)
        self.fake('loginctl', 'echo yes\n')
        code, out = self.svc('--dry-run')
        self.assertNotIn('WARN linger', out)

    def test_a_foreign_unit_is_moved_aside_and_comes_back_on_uninstall(self):
        self.install()
        self.units.mkdir(parents=True)
        (self.units / 'claude-routines.timer').write_text('[Timer]\nOnCalendar=hourly\n')
        code, out = self.svc()
        self.assertIn('the old one is', out)
        self.assertEqual(len(list(self.units.glob('claude-routines.timer.bak-*'))), 1)
        code, out = self.run_cli('uninstall')
        self.assertEqual(code, 0, out)
        self.assertEqual((self.units / 'claude-routines.timer').read_text(), '[Timer]\nOnCalendar=hourly\n')
        self.assertFalse((self.units / 'claude-routines.service').exists())


class Enable(ServicesBase):
    def test_enable_reloads_and_enables_every_timer_and_uninstall_disables_them(self):
        self.install()
        code, out = self.svc('--enable')
        self.assertEqual(code, 0, out)
        calls = self.calls()
        self.assertIn('systemctl --user daemon-reload', calls)
        self.assertIn('systemctl --user enable --now claude-routines.timer', calls)
        self.assertIn('systemctl --user enable --now supervisor-watchdog.timer', calls)
        self.assertIn('systemctl --user enable --now usage-watch.timer', calls)           # the piece's own installer
        self.assertIn('systemctl --user enable claude-sessions-sync.service', calls)
        self.log.unlink()
        code, out = self.run_cli('uninstall')
        self.assertEqual(code, 0, out)
        calls = self.calls()
        for unit in ('claude-routines.timer', 'supervisor-watchdog.timer', 'usage-watch.timer', 'claude-sessions-sync.service'):
            self.assertIn(f'systemctl --user disable --now {unit}', calls)
        self.assertEqual(list(self.units.glob('*')), [])

    def test_a_broken_user_session_is_an_error_not_a_silent_success(self):
        self.install()
        self.fake('systemctl', 'exit 1\n')
        code, out = self.svc('--enable')
        self.assertEqual(code, 1, out)
        self.assertIn('daemon-reload', out)


class Uninstall(ServicesBase):
    def test_uninstall_without_enable_removes_the_files_and_runs_no_real_systemctl(self):
        self.install()
        self.svc()
        code, out = self.run_cli('uninstall')
        self.assertEqual(code, 0, out)
        self.assertEqual(list(self.units.glob('*')), [])
        self.assertEqual(self.calls(), [])
        self.assertFalse((self.target / 'toolkit/services.json').exists())

    def test_a_unit_edited_after_services_is_kept(self):
        self.install()
        self.svc()
        mine = self.units / 'supervisor-watchdog.timer'
        mine.write_text(mine.read_text().replace('10min', '20min'))
        code, out = self.run_cli('uninstall')
        self.assertIn('kept      ~/.config/systemd/user/supervisor-watchdog.timer (edited after services)', out)
        self.assertTrue(mine.is_file())


class RemoteControl(ServicesBase):
    modules = 'core,routines'

    def declare(self, text: str) -> None:
        self.write('override.yaml', 'schema: 1\n' + text, self.override)

    def test_claude_rc_is_generated_only_when_the_override_provides_the_script(self):
        self.declare('machine:\n  services: [claude-rc]\n  bin:\n    - {name: rc, why: keeps remote control alive}\n')
        self.install(override=True)
        code, out = self.svc(override=True)
        self.assertIn('skip     claude-rc: ~/.local/bin/rc is declared by the override but is missing', out)
        self.assertFalse((self.units / 'claude-rc.service').exists())
        rc = self.home / '.local/bin/rc'
        rc.parent.mkdir(parents=True)
        rc.write_text('#!/bin/sh\n')
        rc.chmod(0o755)
        code, out = self.svc(override=True)
        self.assertEqual(code, 0, out)
        service = (self.units / 'claude-rc.service').read_text()
        # a machine on standby must keep no remote-control session alive, so the unit runs through machine-role
        self.assertIn('ExecStart=/usr/bin/env python3 %h/.claude/scripts/machine-role exec-if-active -- '
                      '%h/.local/bin/rc autostart', service)
        self.assertNotIn(str(self.home), service)
        self.assertIn('OnUnitActiveSec=5min', (self.units / 'claude-rc.timer').read_text())

    def test_claude_rc_runs_bare_when_the_override_removes_machine_role(self):
        self.declare('machine:\n  services: [claude-rc]\n  bin: [rc]\nremove: [scripts/machine-role]\n')
        self.install(override=True)
        self.assertFalse((self.target / 'scripts/machine-role').exists())
        rc = self.home / '.local/bin/rc'
        rc.parent.mkdir(parents=True)
        rc.write_text('#!/bin/sh\n')
        rc.chmod(0o755)
        code, out = self.svc(override=True)
        self.assertEqual(code, 0, out)
        self.assertIn('ExecStart=%h/.local/bin/rc autostart\n', (self.units / 'claude-rc.service').read_text())

    def test_without_a_declaration_nothing_about_rc_is_written(self):
        self.install()
        code, out = self.svc()
        self.assertNotIn('claude-rc', out)
        self.assertFalse((self.units / 'claude-rc.service').exists())

    def test_declared_but_not_listed_as_a_service_is_not_generated(self):
        self.declare('machine:\n  bin: [rc]\n')
        self.install(override=True)
        rc = self.home / '.local/bin/rc'
        rc.parent.mkdir(parents=True)
        rc.write_text('#!/bin/sh\n')
        rc.chmod(0o755)
        self.svc(override=True)
        self.assertFalse((self.units / 'claude-rc.service').exists())

    def test_a_bad_machine_section_is_an_override_error(self):
        self.declare('machine:\n  bin: [{name: ../rc}]\n')
        code, out = self.run_cli('install', override=True)
        self.assertEqual(code, 2, out)
        self.assertIn('machine.bin', out)


class AppRelaunchIsGatedByItsConfig(ServicesBase):
    modules = 'core,supervision'

    def test_no_unit_while_off_and_both_units_once_its_config_turns_it_on(self):
        self.install()
        code, out = self.svc()
        self.assertEqual(code, 0, out)
        self.assertIn('skip     app-relaunch: its config piece has enabled false', out)
        self.assertFalse((self.units / 'app-relaunch.service').exists())
        self.assertFalse((self.units / 'app-relaunch.timer').exists())
        self.write('config/app-relaunch.json', json.dumps({'enabled': True}), self.override)
        self.install(override=True)
        code, out = self.svc(override=True)
        self.assertEqual(code, 0, out)
        service = (self.units / 'app-relaunch.service').read_text()
        # a machine on standby relaunches nothing, and the app never inherits a PATH set by this unit
        self.assertIn('ExecStart=/usr/bin/env python3 %h/.claude/scripts/machine-role exec-if-active -- '
                      '/usr/bin/env python3 %h/.claude/scripts/app-relaunch check', service)
        self.assertNotRegex(service, r'(?m)^Environment=')
        self.assertNotIn(str(self.home), service)
        self.assertRegex(service, r'(?m)^TimeoutStartSec=\d+(s|min)$')       # a oneshot has no start timeout by default
        timer = (self.units / 'app-relaunch.timer').read_text()
        self.assertIn('OnUnitActiveSec=1min', timer)
        self.assertIn('AccuracySec=5s', timer)
        self.assertEqual(self.calls(), [])
        code, out = self.svc('--enable', override=True)
        self.assertEqual(code, 0, out)
        self.assertIn('systemctl --user enable --now app-relaunch.timer', self.calls())


class AppRelaunchTurnedOffAgain(ServicesBase):
    """Turning the piece off after it was on must leave nothing ticking: a timer that keeps firing prints `OFF` forever."""
    modules = 'core,supervision'

    def turn(self, value: bool) -> None:
        self.write('config/app-relaunch.json', json.dumps({'enabled': value}), self.override)
        self.install(override=True)

    def setUp(self):
        super().setUp()
        self.turn(True)

    def test_enabled_then_off_disables_and_removes_both_units(self):
        code, out = self.svc('--enable', override=True)
        self.assertEqual(code, 0, out)
        self.assertTrue((self.units / 'app-relaunch.timer').is_file())
        before = len(self.calls())
        self.turn(False)
        code, out = self.svc(override=True)
        self.assertEqual(code, 0, out)
        self.assertIn('skip     app-relaunch: its config piece has enabled false', out)
        self.assertIn('removed  ', out)
        self.assertFalse((self.units / 'app-relaunch.service').exists())
        self.assertFalse((self.units / 'app-relaunch.timer').exists())
        later = self.calls()[before:]
        self.assertEqual(later, ['systemctl --user disable --now app-relaunch.timer', 'systemctl --user daemon-reload'])
        record = json.loads((self.target / 'toolkit/services.json').read_text())
        self.assertEqual([u['path'] for u in record['units'] if 'app-relaunch' in u['path']], [])
        code, out = self.svc(override=True)                   # a second run has nothing left to retire
        self.assertNotIn('removed', out)
        self.assertEqual(self.calls()[before + 2:], [])

    def test_written_without_enable_then_off_removes_the_files_and_calls_no_systemctl(self):
        code, out = self.svc(override=True)
        self.assertTrue((self.units / 'app-relaunch.timer').is_file())
        self.turn(False)
        code, out = self.svc(override=True)
        self.assertEqual(code, 0, out)
        self.assertFalse((self.units / 'app-relaunch.timer').exists())
        self.assertFalse((self.units / 'app-relaunch.service').exists())
        self.assertEqual(self.calls(), [])

    def test_a_unit_edited_by_hand_stays(self):
        self.svc('--enable', override=True)
        (self.units / 'app-relaunch.service').write_text('[Service]\nExecStart=/bin/true\n')
        self.turn(False)
        code, out = self.svc(override=True)
        self.assertIn('kept     ', out)
        self.assertTrue((self.units / 'app-relaunch.service').is_file())
        self.assertFalse((self.units / 'app-relaunch.timer').exists())

    def hand_enable(self) -> Path:
        """What `systemctl --user enable` leaves behind: a symlink in the timer's `.wants` folder."""
        wants = self.units / 'timers.target.wants'
        wants.mkdir(parents=True)
        link = wants / 'app-relaunch.timer'
        link.symlink_to('../app-relaunch.timer')
        return link

    def test_a_timer_enabled_by_hand_is_disabled_and_the_manager_reloaded_before_it_goes(self):
        self.svc(override=True)                                # written, never enabled by this command
        link = self.hand_enable()
        self.turn(False)
        code, out = self.svc(override=True)
        self.assertEqual(code, 0, out)
        self.assertFalse((self.units / 'app-relaunch.timer').exists())
        self.assertEqual(self.calls(), ['systemctl --user disable --now app-relaunch.timer', 'systemctl --user daemon-reload'])
        self.assertTrue(link.is_symlink())                     # the fake systemctl removes nothing: only the calls matter

    def test_uninstall_disables_a_timer_enabled_by_hand_too(self):
        self.svc(override=True)
        self.hand_enable()
        code, out = self.run_cli('uninstall')
        self.assertEqual(code, 0, out)
        self.assertIn('systemctl --user disable --now app-relaunch.timer', self.calls())
        self.assertIn('systemctl --user daemon-reload', self.calls())

    def test_the_unit_that_was_moved_aside_comes_back_when_the_piece_goes_off(self):
        self.units.mkdir(parents=True)
        (self.units / 'app-relaunch.timer').write_text('[Timer]\nOnCalendar=hourly\n')
        code, out = self.svc(override=True)
        self.assertIn('the old one is', out)
        self.assertEqual(len(list(self.units.glob('app-relaunch.timer.bak-*'))), 1)
        self.turn(False)
        code, out = self.svc(override=True)
        self.assertEqual(code, 0, out)
        self.assertIn('restored ', out)
        self.assertEqual((self.units / 'app-relaunch.timer').read_text(), '[Timer]\nOnCalendar=hourly\n')
        self.assertEqual(list(self.units.glob('*.bak-*')), [])
        self.assertFalse((self.units / 'app-relaunch.service').exists())

    def own_timer_enabled_by_hand(self) -> None:
        """The developer's own unit under the name of ours, enabled by hand: services moves it aside when it first writes."""
        self.units.mkdir(parents=True)
        (self.units / 'app-relaunch.timer').write_text('[Timer]\nOnCalendar=hourly\n')
        self.hand_enable()
        code, out = self.svc(override=True)
        self.assertIn('the old one is', out)

    def test_an_own_timer_enabled_by_hand_is_enabled_again_when_it_comes_back(self):
        self.own_timer_enabled_by_hand()
        before = len(self.calls())
        self.turn(False)
        code, out = self.svc(override=True)
        self.assertEqual(code, 0, out)
        self.assertEqual((self.units / 'app-relaunch.timer').read_text(), '[Timer]\nOnCalendar=hourly\n')
        self.assertEqual(self.calls()[before:], ['systemctl --user disable --now app-relaunch.timer', 'systemctl --user daemon-reload',
                                                 'systemctl --user enable --now app-relaunch.timer'])
        self.assertIn('enabled  app-relaunch.timer (it was enabled before', out)

    def test_uninstall_enables_that_timer_again_too(self):
        self.own_timer_enabled_by_hand()
        before = len(self.calls())
        code, out = self.run_cli('uninstall')
        self.assertEqual(code, 0, out)
        self.assertEqual((self.units / 'app-relaunch.timer').read_text(), '[Timer]\nOnCalendar=hourly\n')
        later = self.calls()[before:]
        self.assertEqual(later[-1], 'systemctl --user enable --now app-relaunch.timer', later)

    def test_our_own_timer_edited_by_the_owner_is_not_enabled_again_after_the_piece_goes_off(self):
        """`services --enable` enabled our timer; the owner edits it; the next run moves the edited copy aside. The link
        in `*.wants` is ours, not the owner's: the copy that comes back must not be enabled without its service."""
        code, out = self.svc('--enable', override=True)
        self.assertEqual(code, 0, out)
        self.hand_enable()                                     # the link `enable` leaves (the fake systemctl makes none)
        timer = self.units / 'app-relaunch.timer'
        timer.write_text(timer.read_text() + '# edited by the owner\n')
        code, out = self.svc(override=True)
        self.assertIn('the old one is', out)
        record = json.loads((self.target / 'toolkit/services.json').read_text())
        ours = [u for u in record['units'] if u['path'].endswith('app-relaunch.timer')][0]
        self.assertFalse(ours['backup_enabled'])
        before = len(self.calls())
        self.turn(False)
        code, out = self.svc(override=True)
        self.assertEqual(code, 0, out)
        self.assertFalse((self.units / 'app-relaunch.service').exists())
        self.assertNotIn('systemctl --user enable --now app-relaunch.timer', self.calls()[before:])
        self.assertIn('systemctl --user disable --now app-relaunch.timer', self.calls()[before:])

    def test_uninstall_does_not_enable_our_own_edited_timer_either(self):
        self.svc('--enable', override=True)
        self.hand_enable()
        timer = self.units / 'app-relaunch.timer'
        timer.write_text(timer.read_text() + '# edited by the owner\n')
        self.svc(override=True)
        before = len(self.calls())
        code, out = self.run_cli('uninstall')
        self.assertEqual(code, 0, out)
        self.assertNotIn('systemctl --user enable --now app-relaunch.timer', self.calls()[before:])

    def edit_our_timer(self) -> None:
        timer = self.units / 'app-relaunch.timer'
        timer.write_text(timer.read_text() + '# edited by the owner\n')

    def our_record(self) -> dict:
        record = json.loads((self.target / 'toolkit/services.json').read_text())
        return [u for u in record['units'] if u['path'].endswith('app-relaunch.timer')][0]

    def test_our_timer_enabled_by_hand_and_edited_is_not_enabled_again_without_its_service(self):
        """No `--enable`: the owner enables our timer with `systemctl --user enable` and edits it. The record has the path,
        so the edited copy moved aside is our unit, not one of the owner's: it must not come back enabled."""
        self.svc(override=True)
        self.hand_enable()
        self.edit_our_timer()
        code, out = self.svc(override=True)
        self.assertIn('the old one is', out)
        self.assertFalse(self.our_record()['backup_enabled'])
        before = len(self.calls())
        self.turn(False)
        code, out = self.svc(override=True)
        self.assertEqual(code, 0, out)
        self.assertFalse((self.units / 'app-relaunch.service').exists())
        later = self.calls()[before:]
        self.assertNotIn('systemctl --user enable --now app-relaunch.timer', later)
        self.assertIn('systemctl --user disable --now app-relaunch.timer', later)

    def test_uninstall_does_not_enable_our_timer_the_owner_enabled_by_hand_and_edited(self):
        self.svc(override=True)
        self.hand_enable()
        self.edit_our_timer()
        self.svc(override=True)
        before = len(self.calls())
        code, out = self.run_cli('uninstall')
        self.assertEqual(code, 0, out)
        self.assertNotIn('systemctl --user enable --now app-relaunch.timer', self.calls()[before:])

    def test_an_own_timer_enabled_by_hand_still_comes_back_enabled_after_services_enable(self):
        """The record did not have the path when the owner's file was moved aside, so that link was the owner's."""
        self.own_timer_enabled_by_hand()
        self.svc('--enable', override=True)
        self.assertTrue(self.our_record()['backup_enabled'])
        before = len(self.calls())
        self.turn(False)
        code, out = self.svc(override=True)
        self.assertEqual(code, 0, out)
        self.assertEqual((self.units / 'app-relaunch.timer').read_text(), '[Timer]\nOnCalendar=hourly\n')
        self.assertEqual(self.calls()[before:][-1], 'systemctl --user enable --now app-relaunch.timer')

    def test_a_second_move_aside_keeps_the_owner_own_timer_saved_by_the_first(self):
        """The owner's timer was moved aside once; our unit, edited later, is moved aside the second time. The first copy
        is the one that comes back (and is enabled again); the second never replaces it in the record."""
        self.own_timer_enabled_by_hand()
        first = list(self.units.glob('app-relaunch.timer.bak-*'))
        self.assertEqual(len(first), 1)
        self.svc('--enable', override=True)
        self.edit_our_timer()
        code, out = self.svc(override=True)
        self.assertIn('stays saved', out)
        record = self.our_record()
        self.assertEqual(Path(record['backup']), first[0])
        self.assertTrue(record['backup_enabled'])
        before = len(self.calls())
        self.turn(False)
        code, out = self.svc(override=True)
        self.assertEqual(code, 0, out)
        self.assertEqual((self.units / 'app-relaunch.timer').read_text(), '[Timer]\nOnCalendar=hourly\n')
        self.assertFalse(first[0].exists())
        edited = list(self.units.glob('app-relaunch.timer.bak-*'))      # the owner's edits to our unit are not thrown away
        self.assertEqual(len(edited), 1)
        self.assertIn('# edited by the owner', edited[0].read_text())
        self.assertEqual(self.calls()[before:][-1], 'systemctl --user enable --now app-relaunch.timer')

    def test_a_moved_aside_timer_that_was_not_enabled_stays_disabled_when_it_comes_back(self):
        self.units.mkdir(parents=True)
        (self.units / 'app-relaunch.timer').write_text('[Timer]\nOnCalendar=hourly\n')
        self.svc(override=True)
        before = len(self.calls())
        self.turn(False)
        self.svc(override=True)
        self.assertNotIn('systemctl --user enable --now app-relaunch.timer', self.calls()[before:])
        self.assertEqual((self.units / 'app-relaunch.timer').read_text(), '[Timer]\nOnCalendar=hourly\n')

    def test_an_edited_timer_keeps_its_service_so_it_never_fires_a_unit_that_is_gone(self):
        self.svc(override=True)
        timer = self.units / 'app-relaunch.timer'
        timer.write_text(timer.read_text().replace('1min', '2min'))
        self.turn(False)
        code, out = self.svc(override=True)
        self.assertEqual(code, 0, out)
        self.assertTrue(timer.is_file())
        self.assertTrue((self.units / 'app-relaunch.service').is_file())
        self.assertIn('its timer stays', out)

    def test_a_dry_run_names_what_it_would_retire_and_removes_nothing(self):
        self.svc('--enable', override=True)
        self.turn(False)
        before = len(self.calls())
        code, out = self.svc('--dry-run', override=True)
        self.assertIn('retire   ', out)
        self.assertTrue((self.units / 'app-relaunch.timer').is_file())
        self.assertEqual(self.calls()[before:], [])

    def test_off_from_the_start_has_nothing_to_retire(self):
        self.turn(False)
        code, out = self.svc(override=True)
        self.assertNotIn('removed', out)
        self.assertNotIn('retire', out)


class NoticeCenterStaysRunning(ServicesBase):
    """`claude-notices` has no timer: it is enabled itself, and what it has loaded is replaced only by a restart."""
    modules = 'core,notices'
    UNIT = 'claude-notices.service'

    def enable(self) -> list[str]:
        before = len(self.calls())
        code, out = self.svc('--enable', override=True)
        self.assertEqual(code, 0, out)
        return [c for c in self.calls()[before:] if self.UNIT in c]

    def setUp(self):
        super().setUp()
        self.install(override=True)

    def test_the_unit_says_ready_has_a_watchdog_and_does_not_insist_where_it_cannot_run(self):
        code, out = self.svc(override=True)
        self.assertEqual(code, 0, out)
        unit = (self.units / self.UNIT).read_text()
        for line in ('Type=notify', 'WatchdogSec=120', 'Restart=on-failure', 'RestartPreventExitStatus=78', 'StartLimitBurst=5',
                     'ExecStart=/usr/bin/python3 %h/.claude/scripts/notice serve', 'WantedBy=default.target'):
            self.assertIn(line + '\n', unit)
        self.assertEqual(self.calls(), [])

    def test_it_is_started_once_and_again_only_when_what_it_runs_changed(self):
        self.assertEqual(self.enable(), [f'systemctl --user enable {self.UNIT}', f'systemctl --user restart {self.UNIT}'])
        self.assertEqual(self.enable(), [f'systemctl --user enable --now {self.UNIT}'])
        self.write('config/notices.json', json.dumps({'group_wait_s': 31}), self.override)
        self.install(override=True)
        self.assertEqual(self.enable(), [f'systemctl --user enable {self.UNIT}', f'systemctl --user restart {self.UNIT}'])
        self.assertEqual(self.enable(), [f'systemctl --user enable --now {self.UNIT}'])

    def test_files_written_in_between_do_not_hide_the_change(self):
        self.enable()
        self.write('config/notices.json', json.dumps({'group_wait_s': 31}), self.override)
        self.install(override=True)
        self.svc(override=True)
        self.assertIn(f'systemctl --user restart {self.UNIT}', self.enable())

    def test_a_start_that_fails_is_said_and_tried_again_the_next_time(self):
        self.fake('systemctl', f'echo "systemctl $*" >> {self.log}\ncase "$*" in *restart*) exit 1;; esac\n')
        code, out = self.svc('--enable', override=True)
        self.assertEqual(code, 1)
        self.assertIn(f'FAILED   systemctl --user enable and start {self.UNIT}', out)
        self.fake('systemctl', f'echo "systemctl $*" >> {self.log}\n')
        self.assertIn(f'systemctl --user restart {self.UNIT}', self.enable())

    def test_uninstall_stops_and_removes_it(self):
        self.enable()
        code, out = self.run_cli('uninstall')
        self.assertEqual(code, 0, out)
        self.assertIn(f'systemctl --user disable --now {self.UNIT}', self.calls())
        self.assertFalse((self.units / self.UNIT).exists())

    def test_without_its_module_it_is_retired_and_then_forgotten(self):
        self.enable()
        self.modules = 'core'
        self.install(override=True)
        code, out = self.svc(override=True)
        self.assertEqual(code, 0, out)
        self.assertIn('skip     claude-notices: its module is no longer installed', out)
        self.assertIn(f'systemctl --user disable --now {self.UNIT}', self.calls())
        self.assertFalse((self.units / self.UNIT).exists())
        self.assertNotIn('claude-notices', self.svc(override=True)[1])


class FallbackIsGatedByItsConfig(ServicesBase):
    modules = 'core,accounts,provider-fallback'

    def test_it_is_skipped_while_inert_and_run_once_its_config_turns_it_on(self):
        self.install()
        code, out = self.svc()
        self.assertIn('skip     fallback-mode: its config piece has enabled false', out)
        self.assertFalse((self.units / 'fallback-mode.timer').exists())
        self.write('config/fallback-mode.json', json.dumps({'enabled': True, 'bin_links': [], 'bin_dir': str(self.home / '.local/bin')}),
                   self.override)
        self.install(override=True)
        code, out = self.svc(override=True)
        self.assertEqual(code, 0, out)
        self.assertTrue((self.units / 'fallback-mode.timer').is_file())
        self.assertEqual(self.calls(), [])


if __name__ == '__main__':
    unittest.main()
