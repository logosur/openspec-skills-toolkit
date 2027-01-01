"""Tests of `app-relaunch` (global/scripts/app-relaunch): detector, launcher, hold, brake, trail and dry run.

Nothing here can reach the real app or the real systemd: every run has a throwaway HOME, a synthetic process table
(`APP_RELAUNCH_PROC_ROOT`), its own config, lock and pause directories, a fixed clock (`APP_RELAUNCH_NOW`), and a PATH
made ONLY of fake `loginctl`, `systemctl`, `systemd-run`, `gtk-launch`, `gio` and `notify-send` that record their argv.
The script is run with this interpreter, so no real program is on PATH at all.

Run from the repository root:  python3 -m unittest scripts.toolkit.tests.pieces.test_app_relaunch
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT

# the user manager's unit name, written so that it is not read as an e-mail address by the privacy check
USER_MANAGER = 'user' + chr(64) + '1000.service'

ENTRY = str(REPO_ROOT / 'global/scripts/app-relaunch')
PAUSE = str(REPO_ROOT / 'global/scripts/project-pause')
SHIPPED = str(REPO_ROOT / 'global/config')
HOST = 'test-host'
T0 = 1_900_000_000.0
DESKTOP_ID = 'com.anthropic.Claude'
X11 = 'Type=x11\nClass=user\nActive=yes\nRemote=no\nLockedHint=no\n'


class Relaunch(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='app-relaunch-test-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.fakes = os.path.join(self.tmp, 'fakes')        # data the fakes read and the calls they record
        self.bin = os.path.join(self.tmp, 'bin')
        self.proc = os.path.join(self.tmp, 'proc')
        self.state = os.path.join(self.tmp, 'state')
        self.config_dir = os.path.join(self.tmp, 'config')
        self.locks = os.path.join(self.tmp, 'supervisor')
        self.pauses = os.path.join(self.tmp, 'pauses')
        self.checkout = os.path.join(self.tmp, 'project')
        for d in (self.fakes, self.bin, self.proc, self.config_dir, os.path.join(self.locks, 'locks'), self.pauses,
                  self.checkout, os.path.join(self.tmp, 'share', 'applications'), os.path.join(self.tmp, 'home')):
            os.makedirs(d, exist_ok=True)
        self.calls = os.path.join(self.fakes, 'calls')
        rec = f'printf "%s\\n" "${{0##*/}} $*" >> {self.calls}\n'
        self.fake('loginctl', f'''
case "$1" in
  show-user) [ -f {self.fakes}/sessions ] && while IFS= read -r l; do printf "%s\\n" "$l"; done < {self.fakes}/sessions; exit 0;;
  show-session) f={self.fakes}/session-$2; [ -f "$f" ] || exit 1; while IFS= read -r l; do printf "%s\\n" "$l"; done < "$f"; exit 0;;
esac
exit 1
''')
        self.fake('systemctl', f'''
[ -f {self.fakes}/env-fail ] && exit 1
[ -f {self.fakes}/appear ] && {{ /bin/mkdir -p {self.proc}/777; printf "Uid:\\t{os.getuid()}\\t0\\t0\\t0\\nState:\\tS (sleeping)\\n" > {self.proc}/777/status; printf "/opt/app/claude-desktop\\0" > {self.proc}/777/cmdline; }}
printf "DISPLAY=:9\\nXDG_SESSION_TYPE=x11\\nMANAGER_ONLY=yes\\n"
''')
        self.fake('systemd-run', rec + f'export -p > {self.fakes}/systemd-run-env\n'
                                       f'[ -f {self.fakes}/run-exit ] && exit $(while read c; do printf "%s" "$c"; done < {self.fakes}/run-exit)\nexit 0\n')
        for name in ('gtk-launch', 'gio', 'notify-send'):
            self.fake(name, rec + 'exit 0\n')
        self.entry = os.path.join(self.tmp, 'share', 'applications', DESKTOP_ID + '.desktop')
        with open(self.entry, 'w') as fh:
            fh.write('[Desktop Entry]\nName=Claude\nExec=claude-desktop %U\nType=Application\n')
        self.configure()
        self.session(X11)
        self.lock('demo')
        self.clock = T0

    # ------------------------------------------------------------ fixtures

    def fake(self, name, body):
        path = os.path.join(self.bin, name)
        with open(path, 'w') as fh:
            fh.write('#!/bin/sh\n' + body)
        os.chmod(path, 0o755)

    def configure(self, **values):
        piece = {'enabled': True, 'after_min': 3, 'max_per_hour': 3, 'hold_max_min': 120}
        piece.update(values)
        with open(os.path.join(self.config_dir, 'app-relaunch.json'), 'w') as fh:
            json.dump(piece, fh)

    def session(self, props, sid='4'):
        with open(os.path.join(self.fakes, 'sessions'), 'w') as fh:
            fh.write(sid + '\n')
        with open(os.path.join(self.fakes, f'session-{sid}'), 'w') as fh:
            fh.write(props)

    def lock(self, key, host=HOST, checkout=None, heartbeat='2000-01-01T00:00:00+00:00'):
        with open(os.path.join(self.locks, 'locks', key + '.json'), 'w') as fh:
            json.dump({'key': key, 'host': host, 'checkout': checkout or self.checkout, 'heartbeat': heartbeat,
                       'state': 'running'}, fh)

    def process(self, pid, argv, exe=None, uid=None, state='S (sleeping)'):
        base = os.path.join(self.proc, str(pid))
        os.makedirs(base, exist_ok=True)
        with open(os.path.join(base, 'status'), 'w') as fh:
            fh.write(f'Name:\t{os.path.basename(argv[0])[:15]}\nState:\t{state}\nUid:\t{os.getuid() if uid is None else uid}\t0\t0\t0\n')
        with open(os.path.join(base, 'cmdline'), 'wb') as fh:
            fh.write(b'\0'.join(a.encode() for a in argv) + b'\0')
        if exe:
            os.symlink(exe, os.path.join(base, 'exe'))

    def process_raw(self, pid, cmdline: bytes, exe):
        """A process whose /proc/<pid>/cmdline is exactly these bytes (Electron's helpers write ONE string with spaces
        inside and a single trailing NUL, not one NUL-separated argument each)."""
        base = os.path.join(self.proc, str(pid))
        os.makedirs(base, exist_ok=True)
        with open(os.path.join(base, 'status'), 'w') as fh:
            fh.write(f'Name:\tclaude-desktop\nState:\tS (sleeping)\nUid:\t{os.getuid()}\t0\t0\t0\n')
        with open(os.path.join(base, 'cmdline'), 'wb') as fh:
            fh.write(cmdline)
        os.symlink(exe, os.path.join(base, 'exe'))

    def real_helpers(self):
        """The helpers of the real app, as its process table shows them."""
        exe = '/opt/app/claude-desktop'
        for pid, args in ((10, '--type=zygote --no-zygote-sandbox'), (11, '--type=zygote'),
                          (12, '--type=gpu-process --gpu-recent-crash-count=0 --ozone-platform=x11'),
                          (13, '--type=utility --utility-sub-type=network.mojom.NetworkService --lang=en-US'),
                          (14, '--type=renderer --crashpad-handler-pid=99 --enable-crash-reporter=x')):
            self.process_raw(pid, f'{exe} {args}'.encode() + b'\0', exe)

    def app_alive(self, pid=4242, exe='/opt/app/claude-desktop'):
        self.process(pid, [exe], exe=exe)

    def app_gone(self):
        shutil.rmtree(self.proc)
        os.makedirs(self.proc)

    def env(self, extra=None):
        env = {'PATH': self.bin, 'HOME': os.path.join(self.tmp, 'home'), 'APP_RELAUNCH_HOME': self.state,
               'APP_RELAUNCH_PROC_ROOT': self.proc, 'APP_RELAUNCH_NOW': str(self.clock), 'APP_RELAUNCH_HOST': HOST,
               'SUPERVISOR_LOCK_HOME': self.locks, 'PROJECT_PAUSE_BIN': PAUSE, 'PROJECT_PAUSE_HOME': self.pauses,
               'CLAUDE_TOOLKIT_CONFIG_DIR': self.config_dir, 'XDG_DATA_DIRS': os.path.join(self.tmp, 'share'),
               'XDG_DATA_HOME': os.path.join(self.tmp, 'home', 'share'), 'CLAUDECODE': '1',
               'CLAUDE_CODE_ENTRYPOINT': 'cli', 'LANG': 'C.UTF-8',
               'NOTICE_BIN': os.path.join(self.bin, 'notice')}     # only NoticeCenter has one; without it, notify-send
        env.update(extra or {})
        return env

    def run_script(self, *args, extra=None):
        r = subprocess.run([sys.executable, ENTRY, *args], capture_output=True, text=True, env=self.env(extra),
                           timeout=60)
        return r.returncode, r.stdout + r.stderr

    def check(self, *args, extra=None):
        return self.run_script('check', *args, extra=extra)

    def recorded(self):
        try:
            with open(self.calls) as fh:
                return fh.read().splitlines()
        except FileNotFoundError:
            return []

    def read_state(self):
        with open(os.path.join(self.state, 'state.json')) as fh:
            return json.load(fh)

    def write_state(self, data):
        os.makedirs(self.state, exist_ok=True)
        with open(os.path.join(self.state, 'state.json'), 'w') as fh:
            json.dump(data, fh)

    def pressure(self, avg10, text=None):
        """The kernel's memory pressure file of the synthetic /proc: `some avg10` is the number that counts."""
        os.makedirs(os.path.join(self.proc, 'pressure'), exist_ok=True)
        with open(os.path.join(self.proc, 'pressure', 'memory'), 'w') as fh:
            fh.write(text if text is not None else
                     f'some avg10={avg10:.2f} avg60=1.00 avg300=0.50 total=123\nfull avg10=0.50 avg60=0.10 avg300=0.00 total=45\n')

    def missing_long_enough(self):
        """The app missing for 10 minutes with the graphical session seen as long."""
        self.write_state({'missing_since': self.clock - 600, 'session_since': self.clock - 600, 'launches': []})

    def launches(self):
        return [c for c in self.recorded() if c.startswith('systemd-run ')]

    def assertNoFakeRan(self):
        self.assertEqual([c for c in self.recorded() if not c.startswith(('loginctl', 'systemctl'))], [])


class Off(Relaunch):
    def test_the_shipped_piece_is_off_and_check_touches_nothing(self):
        with open(os.path.join(SHIPPED, 'app-relaunch.json')) as fh:
            self.assertIs(json.load(fh)['enabled'], False)
        self.missing_long_enough()
        shutil.rmtree(self.state)
        code, out = self.check(extra={'CLAUDE_TOOLKIT_CONFIG_DIR': SHIPPED})
        self.assertEqual(code, 0, out)
        self.assertTrue(out.startswith('OFF'), out)
        self.assertEqual(self.recorded(), [])
        self.assertFalse(os.path.exists(self.state))


class Detector(Relaunch):
    def test_the_app_runs(self):
        self.app_alive()
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertTrue(out.startswith('ALIVE pid=4242'), out)
        self.assertEqual(self.read_state()['last_seen_alive'], T0)
        self.assertEqual(self.launches(), [])

    def test_missing_for_less_than_after_min_waits(self):
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn('MISSING', out)
        self.assertIn('WAIT', out)
        self.assertEqual(self.read_state()['missing_since'], T0)
        self.assertEqual(self.launches(), [])

    def test_missing_long_enough_relaunches_once(self):
        code, out = self.check()
        self.clock += 200
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertTrue(out.startswith('RELAUNCHED'), out)
        self.assertEqual(len(self.launches()), 1)
        with open(os.path.join(self.state, 'log')) as fh:
            self.assertEqual(sum(1 for line in fh if ' RELAUNCHED ' in line), 1)

    def test_helpers_alone_do_not_count(self):
        for pid, kind in ((10, 'zygote'), (11, 'renderer'), (12, 'gpu-process')):
            self.process(pid, ['/opt/app/claude-desktop', f'--type={kind}'], exe='/opt/app/claude-desktop')
        code, out = self.check()
        self.assertIn('WAIT', out)

    def test_helpers_in_the_shape_the_real_app_shows_them_do_not_count(self):
        # the real helpers: ONE string with spaces and one trailing NUL, so argv[1:] is empty when split on NULs
        self.real_helpers()
        code, out = self.check()
        self.assertIn('WAIT', out)
        self.assertNotIn('ALIVE', out)
        self.assertEqual(self.launches(), [])

    def test_only_helpers_left_means_dead_and_relaunches(self):
        self.real_helpers()
        self.missing_long_enough()
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)

    def test_the_main_process_among_real_helpers_is_the_app(self):
        self.real_helpers()
        self.process_raw(9, b'/opt/app/claude-desktop\0', '/opt/app/claude-desktop')
        code, out = self.check()
        self.assertTrue(out.startswith('ALIVE pid=9'), out)

    def test_other_users_and_zombies_do_not_count(self):
        self.process(20, ['/opt/app/claude-desktop'], exe='/opt/app/claude-desktop', uid=os.getuid() + 1)
        self.process(21, ['/opt/app/claude-desktop'], exe='/opt/app/claude-desktop', state='Z (zombie)')
        code, out = self.check()
        self.assertIn('WAIT', out)

    def test_a_binary_replaced_by_an_upgrade_still_counts(self):
        self.process(30, ['/opt/app/claude-desktop'], exe='/opt/app/claude-desktop (deleted)')
        code, out = self.check()
        self.assertTrue(out.startswith('ALIVE pid=30'), out)

    def test_no_graphical_session(self):
        self.missing_long_enough()
        for props in ('Type=tty\nClass=user\nActive=yes\nRemote=no\n', 'Type=x11\nClass=user\nActive=no\nRemote=no\n',
                      'Type=x11\nClass=user\nActive=yes\nRemote=yes\n', 'Type=x11\nClass=greeter\nActive=yes\nRemote=no\n'):
            self.session(props)
            code, out = self.check()
            self.assertEqual(code, 0, out)
            self.assertIn('NO-SESSION', out, props)
        os.remove(os.path.join(self.fakes, 'sessions'))
        code, out = self.check()
        self.assertIn('NO-SESSION', out)
        self.assertEqual(self.launches(), [])

    def test_a_wayland_session_counts(self):
        self.missing_long_enough()
        self.session('Type=wayland\nClass=user\nActive=yes\nRemote=no\n')
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)

    def test_a_locked_screen_does_not_stop_the_relaunch(self):
        self.missing_long_enough()
        self.session(X11.replace('LockedHint=no', 'LockedHint=yes'))
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)

    def test_after_a_new_login_the_clock_starts_again(self):
        self.write_state({'missing_since': self.clock - 7200, 'session_since': None, 'launches': []})
        code, out = self.check()
        self.assertIn('WAIT', out)
        self.clock += 181
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)

    def test_no_lock_paused_lock_or_another_hosts_lock(self):
        self.missing_long_enough()
        os.remove(os.path.join(self.locks, 'locks', 'demo.json'))
        code, out = self.check()
        self.assertIn('NO-SUPERVISION', out)
        self.lock('elsewhere', host='other-host')
        code, out = self.check()
        self.assertIn('NO-SUPERVISION', out)
        self.lock('demo')
        with open(os.path.join(self.pauses, 'demo.json'), 'w') as fh:
            json.dump({'key': 'demo', 'checkout': self.checkout}, fh)
        code, out = self.check()
        self.assertIn('NO-SUPERVISION', out)
        self.assertEqual(self.launches(), [])
        os.remove(os.path.join(self.pauses, 'demo.json'))
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)

    # ------------------------------------------------------------ only locks that name another host

    def only_a_foreign_lock(self, checkout=None):
        os.remove(os.path.join(self.locks, 'locks', 'demo.json'))
        self.lock('elsewhere', host='other-host', checkout=checkout)

    def notices(self):
        return [line for line in self.recorded() if line.startswith('notify-send')]

    def test_only_foreign_locks_are_told_once_per_outage(self):
        self.only_a_foreign_lock()
        self.missing_long_enough()
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn('NO-SUPERVISION', out)
        self.assertIn('FOREIGN', out)
        self.assertEqual(len(self.notices()), 1, self.recorded())
        self.assertIn('-a app-relaunch -u critical -- La app de Claude está cerrada y no se reabre sola', self.notices()[0])
        self.clock += 60
        code, out = self.check()
        self.assertIn('NO-SUPERVISION', out)
        self.assertNotIn('FOREIGN', out)
        self.assertEqual(len(self.notices()), 1)
        self.assertEqual(self.launches(), [])

    def test_the_next_outage_is_told_again(self):
        self.only_a_foreign_lock()
        self.missing_long_enough()
        self.check()
        self.app_alive()
        self.clock += 60
        self.check()
        self.app_gone()
        self.clock += 60
        self.check()
        self.clock += 181
        code, out = self.check()
        self.assertIn('FOREIGN', out)
        self.assertEqual(len(self.notices()), 2, self.recorded())

    def test_foreign_locks_are_not_told_before_a_relaunch_would_be_due(self):
        self.only_a_foreign_lock()
        self.write_state({'missing_since': self.clock - 60, 'session_since': self.clock - 60, 'launches': []})
        code, out = self.check()
        self.assertIn('NO-SUPERVISION', out)
        self.assertEqual(self.notices(), [])

    def test_no_notice_when_the_foreign_lock_would_not_count_anyway(self):
        self.only_a_foreign_lock(checkout=os.path.join(self.tmp, 'gone'))
        self.missing_long_enough()
        self.check()
        self.lock('elsewhere', host='other-host')
        with open(os.path.join(self.pauses, 'demo.json'), 'w') as fh:
            json.dump({'key': 'demo', 'checkout': self.checkout}, fh)
        self.check()
        os.remove(os.path.join(self.locks, 'locks', 'elsewhere.json'))
        code, out = self.check()
        self.assertIn('NO-SUPERVISION', out)
        self.assertEqual(self.notices(), [])

    def test_a_lock_of_this_host_beside_a_foreign_one_relaunches_without_a_notice(self):
        self.lock('abroad', host='other-host')        # read first: it must not hide the lock of this host
        self.missing_long_enough()
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)
        self.assertIn('lock demo', out)
        self.assertEqual(self.notices(), [])

    def test_a_dry_run_only_says_it_would_tell(self):
        self.only_a_foreign_lock()
        code, out = self.check('--dry-run', '--missing-for', '9999')
        self.assertIn('NO-SUPERVISION', out)
        self.assertIn('would notify once', out)
        self.assertEqual(self.notices(), [])
        self.assertFalse(os.path.exists(os.path.join(self.state, 'state.json')))

    def test_without_a_sender_the_notice_is_recorded_as_not_sent_and_not_retried(self):
        os.remove(os.path.join(self.bin, 'notify-send'))
        self.only_a_foreign_lock()
        self.missing_long_enough()
        code, out = self.check()
        self.assertIn('notified=no', out)
        self.clock += 60
        code, out = self.check()
        self.assertNotIn('FOREIGN', out)

    def test_a_mark_from_the_future_does_not_silence_the_notice(self):
        self.only_a_foreign_lock()
        self.write_state({'missing_since': self.clock - 600, 'session_since': self.clock - 600, 'launches': [],
                          'foreign_notified_at': self.clock + 86400})
        self.check()
        self.assertEqual(len(self.notices()), 1, self.recorded())

    def test_a_stale_lock_still_counts(self):
        self.missing_long_enough()
        self.lock('demo', heartbeat='1999-01-01T00:00:00+00:00')
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)


class UnknownTable(Relaunch):
    """A process table that cannot be read says nothing about the app: it is not a dead app."""

    def gone(self):
        return {'APP_RELAUNCH_PROC_ROOT': os.path.join(self.tmp, 'no-such-proc')}

    def test_an_unreadable_table_launches_nothing_and_traces_once(self):
        self.missing_long_enough()
        before = self.read_state()
        outs = []
        for _ in range(3):
            outs.append(self.check(extra=self.gone()))
            self.clock += 60
        self.assertEqual(self.launches(), [])
        for code, out in outs:
            self.assertEqual(code, 0, out)
            self.assertTrue(out.startswith('UNKNOWN'), out)
        with open(os.path.join(self.state, 'log')) as fh:
            self.assertEqual([line.split()[2] for line in fh], ['UNKNOWN'])
        after = self.read_state()
        self.assertEqual(after['missing_since'], before['missing_since'])    # the clocks were left alone
        self.assertEqual(after['launches'], [])

    def test_the_table_readable_again_decides_as_usual(self):
        self.missing_long_enough()
        self.check(extra=self.gone())
        self.clock += 60
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)
        self.assertNotIn('proc_unknown_since', self.read_state())
        self.app_alive()
        self.clock += 60
        self.check(extra=self.gone())                # a second episode traces again
        self.clock += 60
        self.check()
        with open(os.path.join(self.state, 'log')) as fh:
            self.assertEqual(sum(1 for line in fh if ' UNKNOWN ' in line), 2)      # one per episode

    def test_the_table_vanishing_between_the_first_scan_and_the_launch_launches_nothing(self):
        self.missing_long_enough()
        # the fake systemctl (run for the user manager's environment, between the two scans) takes the table away
        self.fake('systemctl', f'/bin/rm -rf {self.proc}\nprintf "DISPLAY=:9\\n"\n')
        code, out = self.check()
        self.assertTrue(out.startswith('UNKNOWN'), out)
        self.assertEqual(self.launches(), [])

    def test_a_table_that_lists_processes_and_lets_none_be_read_is_unknown_not_dead(self):
        self.missing_long_enough()
        for pid in (500, 501):
            os.makedirs(os.path.join(self.proc, str(pid)))              # listed, but no `status` can be read
        code, out = self.check()
        self.assertTrue(out.startswith('UNKNOWN'), out)
        self.assertEqual(self.launches(), [])
        self.app_alive()                                                # one readable process makes the table readable
        code, out = self.check()
        self.assertTrue(out.startswith('RETURNED'), out)

    def test_an_unreadable_table_for_a_quarter_of_an_hour_is_told_once(self):
        self.missing_long_enough()
        self.check(extra=self.gone())
        self.clock += 14 * 60
        self.check(extra=self.gone())
        self.assertEqual([c for c in self.recorded() if c.startswith('notify-send')], [])
        self.clock += 60
        self.check(extra=self.gone())
        self.clock += 60
        self.check(extra=self.gone())
        notices = [c for c in self.recorded() if c.startswith('notify-send')]
        self.assertEqual(len(notices), 1, notices)
        self.assertIn('no se relanza nada', notices[0])
        self.assertEqual(self.launches(), [])
        self.check()                                                    # readable again: the episode is over
        self.assertNotIn('unknown_notified_at', self.read_state())
        self.clock += 3600
        self.check(extra=self.gone())
        self.clock += 15 * 60
        self.check(extra=self.gone())
        self.assertEqual(len([c for c in self.recorded() if c.startswith('notify-send')]), 2)

    def test_a_rehearsal_never_notifies_about_an_unreadable_table(self):
        self.write_state({'proc_unknown_since': self.clock - 3600, 'launches': []})
        self.check('--dry-run', extra=self.gone())
        self.assertEqual([c for c in self.recorded() if c.startswith('notify-send')], [])

    def test_status_says_unknown(self):
        code, out = self.run_script('status', '--json', extra=self.gone())
        self.assertEqual(json.loads(out)['app_state'], 'unknown')
        code, out = self.run_script('status', extra=self.gone())
        self.assertIn('app: unknown', out)


class Launcher(Relaunch):
    def test_the_exact_launcher_and_its_environment(self):
        self.missing_long_enough()
        code, out = self.check()
        self.assertEqual(code, 0, out)
        unit = f'app-relaunch-{DESKTOP_ID}-{int(T0)}'
        self.assertEqual(self.launches(), [
            f'systemd-run --user --scope --quiet --collect --slice=app.slice --unit={unit} '
            f'--description=Claude desktop app relaunched by app-relaunch -- {self.bin}/gtk-launch {DESKTOP_ID}'])
        with open(os.path.join(self.fakes, 'systemd-run-env')) as fh:
            env = fh.read()
        self.assertIn('MANAGER_ONLY', env)          # the user manager's environment...
        self.assertIn("DISPLAY=':9'", env)
        self.assertNotIn('CLAUDECODE', env)        # ...never the caller's
        self.assertNotIn('CLAUDE_CODE_ENTRYPOINT', env)
        self.assertNotIn('APP_RELAUNCH', env)

    def test_without_gtk_launch_it_uses_gio(self):
        os.remove(os.path.join(self.bin, 'gtk-launch'))
        self.missing_long_enough()
        code, out = self.check()
        self.assertTrue(self.launches()[0].endswith(f'-- {self.bin}/gio launch {self.entry}'), self.launches())

    def test_a_dash_in_the_desktop_id_is_escaped_in_the_unit_name(self):
        os.rename(self.entry, os.path.join(self.tmp, 'share', 'applications', 'my-app.desktop'))
        self.configure(desktop_id='my-app')
        self.missing_long_enough()
        code, out = self.check()
        self.assertIn('--unit=app-relaunch-my\\x2dapp-', self.launches()[0])

    def test_the_app_appears_right_before_launching(self):
        self.missing_long_enough()
        open(os.path.join(self.fakes, 'appear'), 'w').close()   # the fake systemctl creates the process
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn('RETURNED', out)
        self.assertIn('ALIVE pid=777', out)
        self.assertEqual(self.launches(), [])
        self.assertEqual(self.read_state()['last_return']['by'], 'other')

    def test_waiting_for_a_launched_app_to_start(self):
        self.missing_long_enough()
        self.check()
        self.clock += 60
        code, out = self.check()
        self.assertTrue(out.startswith('STARTING'), out)
        self.assertEqual(len(self.launches()), 1)
        self.clock += 130
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)
        self.assertEqual(len(self.launches()), 2)

    def test_no_desktop_entry(self):
        os.remove(self.entry)
        self.missing_long_enough()
        code, out = self.check()
        self.assertIn('NO-ENTRY', out)
        self.assertEqual(self.launches(), [])

    def test_no_user_manager_environment(self):
        open(os.path.join(self.fakes, 'env-fail'), 'w').close()
        self.missing_long_enough()
        code, out = self.check()
        self.assertIn('NO-ENV', out)
        self.assertEqual(self.launches(), [])

    def test_a_failed_launcher_is_logged_and_counted(self):
        with open(os.path.join(self.fakes, 'run-exit'), 'w') as fh:
            fh.write('1\n')
        self.missing_long_enough()
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertTrue(out.startswith('FAILED launcher exit 1'), out)
        self.assertEqual(self.read_state()['launches'], [T0])
        with open(os.path.join(self.state, 'log')) as fh:
            self.assertIn(' FAILED launcher exit 1', fh.read())


class StateTrouble(Relaunch):
    """A relaunch the brake cannot see is a loop: when the attempt cannot be remembered, nothing is launched."""

    def ticks(self, count, step=181):
        outs = []
        for _ in range(count):
            outs.append(self.check())
            self.clock += step
        return outs

    @unittest.skipIf(os.getuid() == 0, 'a read-only directory does not stop root')
    def test_a_state_folder_that_cannot_be_written_launches_nothing(self):
        self.missing_long_enough()
        open(os.path.join(self.state, '.lock'), 'w').close()
        os.chmod(self.state, 0o555)
        self.addCleanup(os.chmod, self.state, 0o755)
        outs = self.ticks(6)
        self.assertEqual(self.launches(), [])
        for code, out in outs:
            self.assertEqual(code, 1, out)
            self.assertIn('NO-STATE', out)

    @unittest.skipIf(os.getuid() == 0, 'a read-only directory does not stop root')
    def test_a_state_folder_that_cannot_even_be_locked_launches_nothing(self):
        os.makedirs(self.state)
        os.chmod(self.state, 0o555)
        self.addCleanup(os.chmod, self.state, 0o755)
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn('NO-STATE', out)
        self.assertEqual(self.launches(), [])

    def test_a_log_that_cannot_be_written_does_not_skip_the_brake(self):
        self.missing_long_enough()
        os.makedirs(os.path.join(self.state, 'log'))       # a directory where the log file should be
        outs = self.ticks(8)                                # 8 ticks, 181 s apart: 24 minutes
        self.assertEqual(len(self.launches()), 3)           # max_per_hour 3, not one per tick
        self.assertTrue(any(out.startswith('BRAKE') for _, out in outs[3:]), outs)
        self.assertEqual(len(self.read_state()['launches']), 3)
        self.assertIn('WARN the log', outs[0][1])

    def test_the_attempt_is_in_the_state_when_the_launcher_fails(self):
        with open(os.path.join(self.fakes, 'run-exit'), 'w') as fh:
            fh.write('1\n')
        self.missing_long_enough()
        self.ticks(3)
        self.assertEqual(self.read_state()['launches'], [T0, T0 + 181, T0 + 362])


class StateTroubleNotice(Relaunch):
    """2026-12-06 (review): with a state that cannot be written the app stayed dead and nobody knew. Once per episode a
    desktop notification, a mark in $XDG_RUNTIME_DIR, and `status` says it."""

    def setUp(self):
        super().setUp()
        self.runtime = os.path.join(self.tmp, 'runtime')
        os.makedirs(self.runtime)
        self.extra = {'XDG_RUNTIME_DIR': self.runtime}
        self.mark = os.path.join(self.runtime, 'app-relaunch-state.json')

    def notices(self):
        return [c for c in self.recorded() if c.startswith('notify-send ')]

    @unittest.skipIf(os.getuid() == 0, 'a read-only directory does not stop root')
    def test_one_notification_per_episode_a_mark_and_status_saying_it(self):
        self.missing_long_enough()
        open(os.path.join(self.state, '.lock'), 'w').close()
        os.chmod(self.state, 0o555)
        self.addCleanup(os.chmod, self.state, 0o755)
        for _ in range(4):
            code, out = self.check(extra=self.extra)
            self.assertEqual(code, 1, out)
            self.clock += 181
        self.assertEqual(self.launches(), [])
        self.assertEqual(len(self.notices()), 1, 'once per episode, not once per tick')
        self.assertIn('La reapertura automática de la app no puede funcionar', self.notices()[0])
        with open(self.mark) as fh:
            self.assertEqual(json.load(fh)['since'], T0)
        code, out = self.run_script('status', extra=self.extra)
        self.assertIn('state: CANNOT BE WRITTEN since', out)
        report = json.loads(self.run_script('status', '--json', extra=self.extra)[1])
        self.assertEqual(report['state_trouble']['since'], T0)

    @unittest.skipIf(os.getuid() == 0, 'a read-only directory does not stop root')
    def test_the_mark_goes_when_the_state_can_be_written_again_and_the_next_episode_notifies_again(self):
        self.missing_long_enough()
        os.chmod(self.state, 0o555)
        self.check(extra=self.extra)
        os.chmod(self.state, 0o755)
        self.assertTrue(os.path.exists(self.mark))
        self.clock += 181
        code, out = self.check(extra=self.extra)
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.exists(self.mark))
        self.assertNotIn('CANNOT BE WRITTEN', self.run_script('status', extra=self.extra)[1])
        os.chmod(self.state, 0o555)
        self.clock += 2000
        self.check(extra=self.extra)
        os.chmod(self.state, 0o755)
        self.assertEqual(len(self.notices()), 2)

    @unittest.skipIf(os.getuid() == 0, 'a read-only directory does not stop root')
    def test_a_quiet_tick_that_writes_nothing_does_not_end_the_episode(self):
        """The mark goes only after a write that worked. With the app alive and nothing to change a tick writes
        nothing; it must not take the mark off then, and must write (and only then clear it) once it can."""
        self.app_alive()
        self.assertEqual(self.check(extra=self.extra)[0], 0)
        with open(self.mark, 'w') as fh:
            json.dump({'since': T0, 'why': 'disk full'}, fh)
        os.chmod(self.state, 0o555)
        self.addCleanup(os.chmod, self.state, 0o755)
        self.clock += 60
        code, out = self.check(extra=self.extra)
        self.assertEqual(code, 1, out)
        self.assertTrue(os.path.exists(self.mark), 'nothing could be written: the episode is not over')
        os.chmod(self.state, 0o755)
        self.clock += 60
        code, out = self.check(extra=self.extra)
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.exists(self.mark), 'the state was written again')

    def test_a_quiet_tick_without_a_mark_still_writes_nothing(self):
        self.app_alive()
        self.check(extra=self.extra)
        before = os.stat(os.path.join(self.state, 'state.json')).st_mtime_ns
        self.clock += 60
        self.assertEqual(self.check(extra=self.extra), (0, ''))
        self.assertEqual(os.stat(os.path.join(self.state, 'state.json')).st_mtime_ns, before)

    @unittest.skipIf(os.getuid() == 0, 'a read-only directory does not stop root')
    def test_without_a_runtime_dir_it_still_refuses_to_launch_and_does_not_fail_on_the_mark(self):
        self.missing_long_enough()
        os.chmod(self.state, 0o555)
        self.addCleanup(os.chmod, self.state, 0o755)
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn('NO-STATE', out)
        self.assertEqual(self.launches(), [])

    @unittest.skipIf(os.getuid() == 0, 'a read-only directory does not stop root')
    def test_a_dry_run_neither_notifies_nor_leaves_a_mark(self):
        self.missing_long_enough()
        os.chmod(self.state, 0o555)
        self.addCleanup(os.chmod, self.state, 0o755)
        self.check('--dry-run', extra=self.extra)
        self.assertEqual(self.notices(), [])
        self.assertFalse(os.path.exists(self.mark))

    def leave_a_mark(self):
        with open(self.mark, 'w') as fh:
            json.dump({'since': T0, 'why': 'disk full'}, fh)

    def test_turning_the_piece_off_takes_the_mark_off(self):
        """Third review: with the piece off no tick writes the state, so the mark of an old episode stayed and `status`
        went on saying the state cannot be written."""
        self.app_alive()
        self.check(extra=self.extra)
        self.leave_a_mark()
        self.configure(enabled=False)
        self.clock += 60
        code, out = self.check(extra=self.extra)
        self.assertEqual(code, 0, out)
        self.assertTrue(out.startswith('OFF'), out)
        self.assertFalse(os.path.exists(self.mark))
        self.assertNotIn('CANNOT BE WRITTEN', self.run_script('status', extra=self.extra)[1])

    def test_a_tick_that_wrote_nothing_and_did_not_fail_leaves_the_mark(self):
        """The condition `State.writes`: a rejected invocation (`--missing-for` outside a dry run) ends with code 2 before
        it touches the state, so it proves nothing about the state being writable again."""
        self.app_alive()
        self.check(extra=self.extra)
        self.leave_a_mark()
        code, out = self.check('--missing-for', '5', extra=self.extra)
        self.assertEqual(code, 2, out)
        self.assertTrue(os.path.exists(self.mark))

    def test_a_dry_run_leaves_the_mark_of_an_episode_alone(self):
        self.app_alive()
        self.check(extra=self.extra)
        self.leave_a_mark()
        self.clock += 60
        self.assertEqual(self.check('--dry-run', extra=self.extra)[0], 0)
        self.assertTrue(os.path.exists(self.mark))


class QuietTick(Relaunch):
    """2026-12-06 (review): with the app alive and nothing to change, a tick wrote an ALIVE line to the journal and
    rewrote state.json every minute (about 4,000 lines a day)."""

    def state_stamp(self):
        stat = os.stat(os.path.join(self.state, 'state.json'))
        return stat.st_mtime_ns, stat.st_ino

    def test_the_first_sighting_says_alive_and_the_next_ticks_say_and_write_nothing(self):
        self.app_alive()
        code, out = self.check()
        self.assertTrue(out.startswith('ALIVE pid=4242'), out)
        before = self.state_stamp()
        for _ in range(4):
            self.clock += 60
            code, out = self.check()
            self.assertEqual((code, out), (0, ''), out)
        self.assertEqual(self.state_stamp(), before, 'state.json was not rewritten')
        self.assertFalse(os.path.exists(os.path.join(self.state, 'log')))
        self.clock += 60                               # five minutes on: the refresh is written, still no line
        self.assertEqual(self.check(), (0, ''))
        self.assertEqual(self.read_state()['last_seen_alive'], T0 + 300)

    def test_last_seen_alive_is_refreshed_every_few_minutes_not_every_tick(self):
        self.app_alive()
        self.check()
        self.clock += 120
        self.check()
        self.assertEqual(self.read_state()['last_seen_alive'], T0)
        self.clock += 200
        self.check()
        self.assertEqual(self.read_state()['last_seen_alive'], T0 + 320)

    def test_an_outage_still_records_when_it_was_last_seen_and_when_it_came_back(self):
        self.app_alive()
        self.check()
        self.clock += 400
        self.check()                                   # refreshed: T0 + 400
        self.app_gone()
        self.clock += 60
        self.check()
        self.app_alive()
        self.clock += 60
        code, out = self.check()
        self.assertIn('RETURNED pid=4242 by=other', out)
        last = self.read_state()['last_return']
        self.assertEqual(last['last_seen_alive'], T0 + 400)
        self.assertEqual(last['at'], T0 + 520)

    def test_the_dry_run_still_says_alive_and_writes_nothing(self):
        self.app_alive()
        self.check()
        before = self.state_stamp()
        code, out = self.check('--dry-run')
        self.assertTrue(out.startswith('ALIVE'), out)
        self.assertEqual(self.state_stamp(), before)


class Pressure(Relaunch):
    """Relaunching into a memory that is still under pressure only feeds the next kill."""

    def defer_lines(self):
        with open(os.path.join(self.state, 'log')) as fh:
            return [line for line in fh if ' DEFER ' in line]

    def test_high_pressure_postpones_without_using_a_slot_and_traces_once(self):
        self.pressure(45.0)
        self.missing_long_enough()
        outs = []
        for _ in range(3):
            outs.append(self.check())
            self.clock += 60
        self.assertEqual(self.launches(), [])
        for code, out in outs:
            self.assertEqual(code, 0, out)
            self.assertTrue(out.startswith('DEFER'), out)
        self.assertEqual(self.read_state()['launches'], [])
        self.assertEqual(len(self.defer_lines()), 1)        # one trail line per episode, not one per tick

    def test_when_the_pressure_drops_it_relaunches(self):
        self.pressure(45.0)
        self.missing_long_enough()
        self.check()
        self.clock += 60
        self.pressure(3.0)
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)
        self.assertIn('postponed 60s for memory pressure', out)
        self.assertEqual(len(self.launches()), 1)
        self.assertIsNone(self.read_state()['defer_since'])

    def test_the_limit_itself_does_not_postpone(self):
        self.pressure(30.0)
        self.missing_long_enough()
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)

    def test_after_the_cap_it_relaunches_anyway(self):
        self.pressure(80.0)
        self.missing_long_enough()
        self.check()
        self.clock += 15 * 60 - 1
        code, out = self.check()
        self.assertTrue(out.startswith('DEFER'), out)
        self.clock += 1
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)
        self.assertIn('postponed 15m for memory pressure', out)
        self.assertEqual(len(self.launches()), 1)

    def test_the_cap_and_the_limit_come_from_the_config(self):
        self.configure(max_memory_pressure_pct=60, pressure_defer_max_min=2)
        self.pressure(45.0)
        self.missing_long_enough()
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)
        self.app_gone()
        self.clock += 4000
        self.missing_long_enough()
        self.pressure(70.0)
        self.check()
        self.clock += 119
        code, out = self.check()
        self.assertTrue(out.startswith('DEFER'), out)
        self.clock += 1
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)

    def test_the_postponement_starts_again_after_a_stretch_that_was_not_waiting_for_memory(self):
        self.pressure(90.0)
        self.missing_long_enough()
        code, out = self.check()
        self.assertTrue(out.startswith('DEFER'), out)
        lock = os.path.join(self.locks, 'locks', 'demo.json')
        with open(lock) as fh:
            saved = fh.read()
        os.remove(lock)                                  # hours without a supervisor on this host
        self.clock += 3 * 3600
        code, out = self.check()
        self.assertTrue(out.startswith('NO-SUPERVISION'), out)
        self.assertIsNone(self.read_state()['defer_since'])
        with open(lock, 'w') as fh:
            fh.write(saved)
        code, out = self.check()
        self.assertTrue(out.startswith('DEFER'), out)    # a fresh postponement, not a cap already used up
        self.assertEqual(self.launches(), [])
        self.assertEqual(len(self.defer_lines()), 2)

    def test_the_postponement_starts_again_after_a_hold_too(self):
        """A tick held by the developer's hold waits for him, not for memory: the minutes it lasts do not count against
        the cap, so the first tick after the hold postpones afresh instead of relaunching at once."""
        self.pressure(90.0)
        self.missing_long_enough()
        code, out = self.check()
        self.assertTrue(out.startswith('DEFER'), out)
        self.assertEqual(self.run_script('--hold', '100', '--reason', 'package upgrade')[0], 0)
        self.clock += 60
        code, out = self.check()
        self.assertTrue(out.startswith('HELD'), out)
        self.assertIsNone(self.read_state()['defer_since'])
        self.clock += 100 * 60
        code, out = self.check()
        self.assertIn('DEFER', out)                      # a fresh postponement, not a cap already used up
        self.assertNotIn('RELAUNCHED', out)
        self.assertEqual(self.launches(), [])
        self.assertEqual(len(self.defer_lines()), 2)

    def test_the_cap_has_a_ceiling_whatever_the_config_says(self):
        self.configure(pressure_defer_max_min=100000)
        self.pressure(90.0)
        self.missing_long_enough()
        self.check()
        self.clock += 120 * 60 - 1
        code, out = self.check()
        self.assertTrue(out.startswith('DEFER'), out)
        self.clock += 1
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)

    def test_zero_turns_the_check_off(self):
        self.configure(max_memory_pressure_pct=0)
        self.pressure(99.0)
        self.missing_long_enough()
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)

    def test_no_pressure_file_or_a_garbled_one_never_postpones(self):
        self.missing_long_enough()                     # the synthetic /proc has no pressure/memory at all
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)
        for text in ('', 'garbage\n', 'some avg10=abc avg60=1\n', 'some avg60=9 avg300=9\n', 'some avg10=nan avg60=1\n'):
            self.app_gone()
            self.clock += 4000
            self.pressure(0, text)
            self.missing_long_enough()
            code, out = self.check()
            self.assertTrue(out.startswith('RELAUNCHED'), (text, out))

    def test_the_brake_is_checked_before_the_pressure(self):
        self.pressure(90.0)
        self.write_state({'missing_since': T0 - 600, 'session_since': T0 - 600,
                          'launches': [T0 - 3000, T0 - 2000, T0 - 1000], 'last_launch': T0 - 1000})
        code, out = self.check()
        self.assertTrue(out.startswith('BRAKE'), out)

    def test_the_app_coming_back_ends_the_postponement(self):
        self.pressure(90.0)
        self.missing_long_enough()
        self.check()
        self.clock += 60
        self.app_alive()
        self.check()
        self.assertIsNone(self.read_state()['defer_since'])

    def test_a_rehearsal_says_defer_and_writes_nothing(self):
        self.pressure(90.0)
        shutil.rmtree(self.state, True)
        code, out = self.check('--dry-run', '--missing-for', '600')
        self.assertTrue(out.startswith('DEFER'), out)
        self.assertNoFakeRan()
        self.assertFalse(os.path.exists(self.state))


class Cost(Relaunch):
    """The scan reads as little as it can: another user's command line is never opened."""

    def load(self):
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader('app_relaunch_under_test', ENTRY)
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
        return module

    def test_the_command_line_of_other_users_processes_is_never_read(self):
        import builtins
        module = self.load()
        self.process(20, ['/opt/app/claude-desktop'], exe='/opt/app/claude-desktop', uid=os.getuid() + 1)
        self.process(21, ['/opt/app/claude-desktop'], exe='/opt/app/claude-desktop', state='Z (zombie)')
        self.app_alive(pid=22)
        opened = []
        real_open = builtins.open

        def spy(path, *args, **kwargs):
            opened.append(str(path))
            return real_open(path, *args, **kwargs)

        builtins.open = spy
        try:
            pids = module.app_pids(self.proc, 'claude-desktop')
        finally:
            builtins.open = real_open
        self.assertEqual(pids, [22])
        read = [os.path.relpath(p, self.proc) for p in opened]
        self.assertIn('22/cmdline', read)
        self.assertNotIn('20/cmdline', read)        # another user's
        self.assertNotIn('21/cmdline', read)        # a zombie has none worth reading


class Hold(Relaunch):
    def test_held_then_released(self):
        self.missing_long_enough()
        code, out = self.run_script('--hold', '30', '--reason', 'package upgrade')
        self.assertEqual(code, 0, out)
        self.assertIn('HOLD', out)
        code, out = self.check()
        self.assertTrue(out.startswith('HELD'), out)
        self.assertIn('package upgrade', out)
        self.assertEqual(self.launches(), [])
        code, out = self.run_script('--release')
        self.assertIn('RELEASE', out)
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)

    def test_an_expired_hold_relaunches(self):
        self.missing_long_enough()
        self.run_script('--hold', '30', '--reason', 'package upgrade')
        self.clock += 31 * 60
        code, out = self.check()
        self.assertIn('RELEASE hold expired', out)
        self.assertIn('RELAUNCHED', out)

    def test_capped_and_refused(self):
        code, out = self.run_script('--hold', '600', '--reason', 'x')
        self.assertEqual(code, 0, out)
        self.assertIn('capped at hold_max_min 120', out)
        self.assertEqual(self.read_state()['hold']['until'], T0 + 120 * 60)
        before = self.read_state()
        for args in (('--hold', '10'), ('--hold', '10', '--reason', '   '), ('--hold', '0', '--reason', 'y')):
            code, out = self.run_script(*args)
            self.assertEqual(code, 2, out)
        self.assertEqual(self.read_state(), before)

    def test_closed_by_hand_without_a_hold_comes_back(self):
        self.app_alive()
        self.check()
        self.app_gone()
        self.clock += 60
        code, out = self.check()
        self.assertIn('WAIT', out)
        self.clock += 180
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)


class Brake(Relaunch):
    def test_the_fourth_is_braked_with_one_notification(self):
        self.write_state({'missing_since': T0 - 600, 'session_since': T0 - 600,
                          'launches': [T0 - 3000, T0 - 2000, T0 - 1000], 'last_launch': T0 - 1000})
        code, out = self.check()
        self.assertTrue(out.startswith('BRAKE'), out)
        self.clock += 60
        code, out = self.check()
        self.assertTrue(out.startswith('BRAKE'), out)
        self.assertEqual(len([c for c in self.recorded() if c.startswith('notify-send')]), 1)
        self.assertEqual(self.launches(), [])

    def test_a_slot_frees_and_the_next_brake_notifies_again(self):
        self.write_state({'missing_since': T0 - 600, 'session_since': T0 - 600,
                          'launches': [T0 - 3000, T0 - 2000, T0 - 1000], 'last_launch': T0 - 1000})
        self.check()
        self.clock = T0 + 601                    # the oldest launch is now 3601 s old
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)
        self.clock += 200                        # three in the window again, and one more due
        code, out = self.check()
        self.assertTrue(out.startswith('BRAKE'), out)
        self.assertEqual(len([c for c in self.recorded() if c.startswith('notify-send')]), 2)


class NoticeCenter(Relaunch):
    """What reaches the notice center, and that it is taken back when it stops being true."""

    def setUp(self):
        super().setUp()
        self.fake('notice', f'printf "%s\\n" "notice $*" >> {self.calls}\n')
        self.braked = {'missing_since': T0 - 600, 'session_since': T0 - 600, 'last_launch': T0 - 1000,
                       'launches': [T0 - 3000, T0 - 2000, T0 - 1000]}

    def notices(self):
        return [c for c in self.recorded() if c.startswith('notice ')]

    def assert_resolved(self, *keys):
        self.assertEqual(self.notices()[-1], f'notice resolve -- {" ".join(keys)}')

    def test_an_app_that_does_not_stay_open_needs_the_developer_until_it_is_back(self):
        self.write_state(self.braked)
        self.check()
        self.assertEqual(len(self.notices()), 1)
        self.assertIn('--severity high --needs=hand:it was reopened 3 times', self.notices()[0])
        self.assertIn('--until-resolved -- app:brake La app de Claude no se queda abierta', self.notices()[0])
        self.app_alive()
        self.clock += 60
        self.check()
        self.assert_resolved('app:brake', 'app:foreign')
        self.clock += 60
        self.check()
        self.assertEqual(len(self.notices()), 2, 'nothing to take back on the next ticks')

    def test_reopening_it_again_takes_the_notice_back(self):
        self.write_state(self.braked)
        self.check()
        self.clock = T0 + 601
        self.assertTrue(self.check()[1].startswith('RELAUNCHED'))
        self.assert_resolved('app:brake', 'app:foreign')

    def test_an_unreadable_table_is_news_until_it_can_be_read(self):
        gone = {'APP_RELAUNCH_PROC_ROOT': os.path.join(self.tmp, 'no-proc')}
        self.write_state({'proc_unknown_since': T0 - 3600, 'launches': []})
        self.check(extra=gone)
        self.assertIn('notice post --severity normal --app=app-relaunch --until-resolved -- app:unknown', self.notices()[0])
        self.check('--dry-run')
        self.assertEqual(len(self.notices()), 1, 'a rehearsal takes nothing back')
        self.check()
        self.assert_resolved('app:unknown')

    @unittest.skipIf(os.getuid() == 0, 'a read-only directory does not stop root')
    def test_a_state_that_cannot_be_written_is_taken_back_once_it_can(self):
        runtime = os.path.join(self.tmp, 'runtime')
        os.makedirs(runtime)
        self.write_state({'missing_since': T0 - 600, 'session_since': T0 - 600, 'launches': []})
        os.chmod(self.state, 0o555)
        self.addCleanup(os.chmod, self.state, 0o755)
        self.check(extra={'XDG_RUNTIME_DIR': runtime})
        self.assertIn('--until-resolved -- app:state', self.notices()[0])
        os.chmod(self.state, 0o755)
        self.clock += 60
        self.check(extra={'XDG_RUNTIME_DIR': runtime})
        self.assertEqual(self.notices()[1:], ['notice resolve -- app:state'])


class Clock(Relaunch):
    """A clock that jumped back leaves marks in the future: they are invalid, not a reason to stay stopped."""

    def test_a_missing_since_in_the_future_is_forgotten_and_the_wait_restarts(self):
        self.write_state({'missing_since': self.clock + 7200, 'session_since': self.clock + 7200, 'launches': []})
        code, out = self.check()
        self.assertIn('WAIT', out)
        self.assertEqual(self.read_state()['missing_since'], T0)
        self.clock += 181
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)

    def test_future_launches_do_not_brake_or_make_it_wait_for_a_start(self):
        self.write_state({'missing_since': T0 - 600, 'session_since': T0 - 600, 'last_launch': T0 + 500,
                          'launches': [T0 + 100, T0 + 200, T0 + 300, T0 + 500]})
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)
        self.assertEqual(self.read_state()['launches'], [T0])

    def test_a_hold_from_the_future_is_capped_by_hold_max_min(self):
        self.write_state({'missing_since': T0 - 600, 'session_since': T0 - 600, 'launches': [],
                          'hold': {'until': T0 + 36000, 'reason': 'x', 'since': T0 - 5}})
        code, out = self.check()
        self.assertTrue(out.startswith('HELD'), out)
        self.assertEqual(self.read_state()['hold']['until'], T0 + 120 * 60)
        self.clock += 121 * 60
        code, out = self.check()
        self.assertIn('RELAUNCHED', out)                    # after the line that says the hold expired

    def test_a_second_brake_episode_notifies_again_once_the_app_has_been_back(self):
        full = {'missing_since': T0 - 600, 'session_since': T0 - 600, 'last_launch': T0 - 1000,
                'launches': [T0 - 3000, T0 - 2000, T0 - 1000]}
        self.write_state(full)
        self.check()
        self.assertEqual(len([c for c in self.recorded() if c.startswith('notify-send')]), 1)
        self.app_alive()
        self.clock += 60
        self.check()                                        # the app is back: the episode is over
        self.assertIsNone(self.read_state()['brake_notified_at'])
        self.app_gone()
        self.clock += 60
        state = self.read_state()
        state.update(missing_since=self.clock - 600, session_since=self.clock - 600)
        self.write_state(state)                             # still three launches inside the hour
        code, out = self.check()
        self.assertTrue(out.startswith('BRAKE'), out)
        self.assertEqual(len([c for c in self.recorded() if c.startswith('notify-send')]), 2)


class Locks(Relaunch):
    def test_a_lock_whose_checkout_no_longer_exists_does_not_count(self):
        self.missing_long_enough()
        self.lock('gone', checkout=os.path.join(self.tmp, 'deleted-checkout'))
        os.remove(os.path.join(self.locks, 'locks', 'demo.json'))
        code, out = self.check()
        self.assertIn('NO-SUPERVISION', out)
        self.assertEqual(self.launches(), [])
        self.lock('demo')                                   # a live one next to it brings the relaunch back
        code, out = self.check()
        self.assertTrue(out.startswith('RELAUNCHED'), out)

    def test_a_pause_script_that_fails_counts_as_not_paused(self):
        # relaunching the app wakes no paused project by itself, so a project-pause that cannot answer must not stop it
        broken = os.path.join(self.tmp, 'broken-project-pause')
        with open(broken, 'w') as fh:
            fh.write('raise RuntimeError("boom")\n')
        self.missing_long_enough()
        code, out = self.check(extra={'PROJECT_PAUSE_BIN': broken})
        self.assertTrue(out.startswith('RELAUNCHED'), out)


class Trail(Relaunch):
    def test_status_after_a_relaunch_and_a_return(self):
        self.missing_long_enough()
        self.check()
        self.clock += 90
        self.app_alive()
        code, out = self.check()
        self.assertIn('RETURNED pid=4242 by=relaunch', out)
        code, out = self.run_script('status', '--json')
        self.assertEqual(code, 0, out)
        report = json.loads(out)
        self.assertEqual(report['last_return']['by'], 'relaunch')
        self.assertEqual(report['last_return']['missing_since'], T0 - 600)
        self.assertEqual(report['last_return']['at'], T0 + 90)
        self.assertEqual(report['launches_last_hour'], 1)
        self.assertEqual(report['app_pid'], 4242)
        code, out = self.run_script('status')
        self.assertIn('relaunched', out)
        self.assertIn('1 in the last hour', out)
        with open(os.path.join(self.state, 'log')) as fh:
            events = [line.split()[2] for line in fh]
        self.assertEqual(events, ['RELAUNCHED', 'RETURNED'])


class DryRun(Relaunch):
    def test_rehearsal_against_an_empty_process_table(self):
        shutil.rmtree(self.state, True)
        code, out = self.check('--dry-run', '--missing-for', '600')
        self.assertEqual(code, 0, out)
        self.assertIn(f'would relaunch with: {self.bin}/systemd-run --user --scope', out)
        self.assertIn(f'gtk-launch {DESKTOP_ID}', out)
        self.assertNoFakeRan()
        self.assertFalse(os.path.exists(self.state))

    def test_rehearsal_with_the_app_running(self):
        self.app_alive()
        code, out = self.check('--dry-run')
        self.assertTrue(out.startswith('ALIVE'), out)
        self.assertNoFakeRan()
        self.assertFalse(os.path.exists(os.path.join(self.state, 'state.json')))

    def test_missing_for_needs_the_dry_run(self):
        code, out = self.check('--missing-for', '600')
        self.assertEqual(code, 2, out)
        self.assertEqual(self.launches(), [])


class Deaths(Relaunch):
    """The death record: why the app disappeared, from the user journal only (design D9). The journal is a fake
    `journalctl` that prints the files this test writes and records its calls; `/proc` is synthetic."""

    MAIN = 'app-com.anthropic.Claude-4242.scope'
    LAUNCHER = 'app-relaunch-com.anthropic.Claude-1700000000.scope'
    KILLED = 'systemd-oomd killed some process(es) in this unit.'

    def setUp(self):
        super().setUp()
        self.journal = os.path.join(self.fakes, 'journal-user')
        self.system_journal = os.path.join(self.fakes, 'journal-system')
        self.fake('journalctl', f"""rec={self.calls}
printf '%s\\n' "${{0##*/}} $*" >> "$rec"
[ -f {self.fakes}/journal-fail ] && exit 3
if [ "$1" = "--user" ]; then f={self.fakes}/journal-user; else f={self.fakes}/journal-system; [ -f {self.fakes}/system-fail ] && exit 1; fi
[ -f "$f" ] && while IFS= read -r l; do printf '%s\\n' "$l"; done < "$f"
exit 0
""")
        self.extra = {'APP_RELAUNCH_JOURNALCTL': os.path.join(self.bin, 'journalctl'),
                      'APP_RELAUNCH_MEMINFO': self.write_file('meminfo', f'MemTotal: {16 * 1024 * 1024} kB\n')}

    def write_file(self, name, text):
        path = os.path.join(self.fakes, name)
        with open(path, 'w') as fh:
            fh.write(text)
        return path

    def in_cgroup(self, pid, unit, argv=None):
        """A process of the app (helpers included) living in `unit`."""
        exe = '/opt/app/claude-desktop'
        self.process(pid, argv or [exe], exe=exe)
        with open(os.path.join(self.proc, str(pid), 'cgroup'), 'w') as fh:
            fh.write(f'0::/user.slice/user-1000.slice/{USER_MANAGER}/app.slice/{unit}\n')

    def alive_in_two_cgroups(self):
        """The main process in its scope and a helper left in the launcher's scope, seen alive at the current clock."""
        self.in_cgroup(4242, self.MAIN)
        self.in_cgroup(4300, self.LAUNCHER, ['/opt/app/claude-desktop --type=zygote --no-zygote-sandbox'])
        code, out = self.check(extra=self.extra)
        self.assertEqual(code, 0, out)

    def tick(self, advance=0, *args):
        self.clock += advance
        return self.check(*args, extra=self.extra)

    def kill_line(self, at, unit=None, wording=None):
        return f'{at:.6f} host systemd[3400]: {unit or self.MAIN}: {wording or self.KILLED}\n'

    def die_after(self, seconds=120):
        """The app is gone `seconds` after it was last seen alive."""
        self.app_gone()
        self.clock += seconds

    def trail(self):
        with open(os.path.join(self.state, 'log')) as fh:
            return [line.split()[2] for line in fh]

    def test_the_app_alive_stores_the_cgroups_of_all_its_processes(self):
        self.alive_in_two_cgroups()
        state = self.read_state()
        self.assertEqual(state['app_units'], sorted([self.MAIN, self.LAUNCHER]))
        self.assertEqual(state['last_seen_alive'], T0)

    def test_an_oomd_kill_is_recognised_recorded_and_told_once(self):
        self.alive_in_two_cgroups()
        self.write_file('journal-user', self.kill_line(T0 + 60))
        self.die_after(120)
        code, out = self.check(extra=self.extra)
        self.assertEqual(code, 0, out)
        deaths = self.read_state()['deaths']
        self.assertEqual([(x['cause'], x['unit'], x['at']) for x in deaths], [('oomd', self.MAIN, T0 + 60)])
        self.assertEqual([e for e in self.trail() if e in ('KILLED', 'GONE')], ['KILLED'])
        self.assertIn(f'KILLED oomd {self.MAIN}', out)
        self.assertEqual(len([c for c in self.recorded() if c.startswith('notify-send ')]), 1)
        self.assertIn('La app de Claude se cerró por falta de memoria', ' '.join(self.recorded()))
        self.tick(60)                                        # the second tick of the same outage
        self.assertEqual(len(self.read_state()['deaths']), 1)
        self.assertEqual(len([c for c in self.recorded() if c.startswith('notify-send ')]), 1)
        self.assertEqual(len([c for c in self.recorded() if c.startswith('journalctl --user')]), 1, self.recorded())

    def test_the_count_in_the_sentence_does_not_matter(self):
        self.alive_in_two_cgroups()
        self.write_file('journal-user', self.kill_line(T0 + 30, self.LAUNCHER, 'systemd-oomd killed 254 process(es) in this unit.'))
        self.die_after(120)
        self.check(extra=self.extra)
        death = self.read_state()['deaths'][0]
        self.assertEqual((death['cause'], death['unit']), ('oomd', self.LAUNCHER))

    def test_a_kill_of_another_unit_is_not_this_death(self):
        self.alive_in_two_cgroups()
        self.write_file('journal-user', self.kill_line(T0 + 30, 'app-org.chromium.Chromium-340710.scope'))
        self.die_after(120)
        self.check(extra=self.extra)
        self.assertEqual(self.read_state()['deaths'][0]['cause'], 'unknown')

    def test_no_line_no_guess(self):
        self.alive_in_two_cgroups()
        self.die_after(120)
        code, out = self.check(extra=self.extra)
        death = self.read_state()['deaths'][0]
        self.assertEqual(death['cause'], 'unknown')
        self.assertNotIn('unit', death)
        self.assertEqual([e for e in self.trail() if e in ('KILLED', 'GONE')], ['GONE'])
        self.assertIn('GONE unknown', out)
        self.assertEqual([c for c in self.recorded() if c.startswith('notify-send ')], [])
        code, out = self.run_script('status', extra=self.extra)
        self.assertIn('cause unknown', out)

    def test_a_journal_that_fails_is_unknown_and_never_a_kill(self):
        self.alive_in_two_cgroups()
        self.write_file('journal-user', self.kill_line(T0 + 60))
        self.write_file('journal-fail', '')
        self.die_after(120)
        self.check(extra=self.extra)
        self.assertEqual(self.read_state()['deaths'][0]['cause'], 'unknown')
        self.assertEqual([c for c in self.recorded() if c.startswith('notify-send ')], [])

    def test_without_a_journalctl_the_cause_is_unknown(self):
        self.alive_in_two_cgroups()
        self.die_after(120)
        code, out = self.check()                             # PATH has no journalctl and no override is set
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read_state()['deaths'][0]['cause'], 'unknown')

    def test_an_app_never_seen_alive_has_no_cgroups_to_name_and_the_journal_is_not_read(self):
        self.write_file('journal-user', self.kill_line(T0 - 30))
        code, out = self.check(extra=self.extra)
        self.assertEqual(self.read_state()['deaths'][0]['cause'], 'unknown')
        self.assertEqual([c for c in self.recorded() if c.startswith('journalctl ')], [])

    def test_pressure_and_size_come_only_from_a_readable_system_journal(self):
        self.alive_in_two_cgroups()
        self.write_file('journal-user', self.kill_line(T0 + 60))
        self.write_file('journal-system', (
            'Considered 71 cgroups for killing, top candidates were:\n'
            f'\tPath: /user.slice/user-1000.slice/{USER_MANAGER}/app.slice/{self.MAIN}\n'
            '\t\tMemory Pressure Limit: 0.00%\n\t\tPressure: Avg10: 40.75 Avg60: 24.92 Avg300: 7.55 Total: 8min 46s\n'
            '\t\tCurrent Memory Usage: 8.0G\n'
            f'\tPath: /user.slice/user-1000.slice/{USER_MANAGER}/app.slice/app-org.chromium.Chromium-1.scope\n'
            '\t\tPressure: Avg10: 99.00 Avg60: 1 Avg300: 1 Total: 1s\n\t\tCurrent Memory Usage: 1.4G\n'))
        self.die_after(120)
        self.check(extra=self.extra)
        death = self.read_state()['deaths'][0]
        self.assertEqual((death['pressure_pct'], death['size_pct']), (40.75, 50.0))   # 8 GiB of 16 GiB

    def test_an_unreadable_system_journal_leaves_them_absent_not_zero(self):
        self.alive_in_two_cgroups()
        self.write_file('journal-user', self.kill_line(T0 + 60))
        self.write_file('system-fail', '')
        self.die_after(120)
        self.check(extra=self.extra)
        death = self.read_state()['deaths'][0]
        self.assertEqual(death['cause'], 'oomd')
        self.assertNotIn('pressure_pct', death)
        self.assertNotIn('size_pct', death)

    def slurp(self, name):
        try:
            with open(os.path.join(self.state, name)) as fh:
                return fh.read()
        except FileNotFoundError:
            return ''

    def test_a_dry_run_prints_the_cause_and_writes_nothing(self):
        self.alive_in_two_cgroups()
        self.write_file('journal-user', self.kill_line(T0 + 60))
        self.die_after(120)
        before = (self.slurp('state.json'), self.slurp('log'))
        notified = len([c for c in self.recorded() if c.startswith('notify-send ')])
        code, out = self.check('--dry-run', extra=self.extra)
        self.assertEqual(code, 0, out)
        self.assertIn(f'KILLED oomd {self.MAIN}', out)
        self.assertEqual((self.slurp('state.json'), self.slurp('log')), before)
        self.assertEqual(len([c for c in self.recorded() if c.startswith('notify-send ')]), notified)

    def test_status_shows_the_death_the_return_and_the_counts(self):
        self.alive_in_two_cgroups()
        self.write_file('journal-user', self.kill_line(T0 + 60))
        self.die_after(120)
        self.check(extra=self.extra)
        code, out = self.run_script('status', extra=self.extra)
        self.assertIn(f'cause systemd-oomd killed {self.MAIN}', out)
        self.assertIn('not back yet', out)
        self.assertIn('oomd kills of the app: 1 in 24 h, 1 in 7 days', out)
        self.in_cgroup(5000, self.MAIN)                      # the app comes back
        self.tick(240)
        report = json.loads(self.run_script('status', '--json', extra=self.extra)[1])
        self.assertEqual(report['last_death']['cause'], 'oomd')
        self.assertEqual(report['last_death']['back_at'], self.clock)
        self.assertIn(report['last_death']['back_by'], ('relaunch', 'other'))   # who brought it back, for the supervisors' words
        self.assertEqual((report['oomd_kills_24h'], report['oomd_kills_7d']), (1, 1))
        self.assertIn('back at', self.run_script('status', extra=self.extra)[1])

    def test_old_deaths_are_pruned_to_a_week_and_twenty(self):
        old = [{'at': T0 - 8 * 86400, 'cause': 'oomd', 'missing_since': 1}]
        recent = [{'at': T0 - 3600 * (i + 1), 'cause': 'unknown', 'missing_since': 2 + i} for i in range(25)]
        self.write_state({'launches': [], 'last_seen_alive': T0 - 5, 'deaths': old + recent})
        self.app_alive()
        self.check(extra=self.extra)
        deaths = self.read_state()['deaths']
        self.assertEqual(len(deaths), 20)
        self.assertTrue(all(x['at'] > T0 - 7 * 86400 for x in deaths))

    def heavy_job_fake(self, exit_code=0):
        path = os.path.join(self.fakes, 'heavy-job')
        with open(path, 'w') as fh:
            fh.write(f'import sys\nopen({os.path.join(self.fakes, "hj-calls")!r}, "a").write(" ".join(sys.argv[1:]) + "\\n")\n'
                     f'sys.exit({exit_code})\n')
        return path

    def hj_calls(self):
        try:
            with open(os.path.join(self.fakes, 'hj-calls')) as fh:
                return fh.read().splitlines()
        except FileNotFoundError:
            return []

    def comes_back_after_a_death(self, **piece):
        """The heavy-job config piece is `piece`; the app dies, is recorded dead, and is seen alive again."""
        with open(os.path.join(self.config_dir, 'heavy-job.json'), 'w') as fh:
            json.dump(piece, fh)
        if 'APP_RELAUNCH_HEAVY_JOB' not in self.extra:
            self.extra['APP_RELAUNCH_HEAVY_JOB'] = self.heavy_job_fake()
        self.alive_in_two_cgroups()
        self.die_after(120)
        self.check(extra=self.extra)
        self.in_cgroup(5000, self.MAIN)
        return self.tick(120)

    def test_back_alive_it_applies_the_app_only_protection_in_mode_app(self):
        self.comes_back_after_a_death(oom_avoid_mode='app')
        self.assertEqual(self.hj_calls(), ['oom-avoid apply --app-only'])
        with open(os.path.join(self.state, 'log')) as fh:
            self.assertIn('AFTER-RETURN', fh.read())

    def test_back_alive_it_reaps_session_scopes_only_when_they_are_on(self):
        self.comes_back_after_a_death(session_scopes=True)
        self.assertEqual(self.hj_calls(), ['session-scope --reap'])

    def test_with_the_default_heavy_job_config_nothing_is_called(self):
        self.comes_back_after_a_death()
        self.assertEqual(self.hj_calls(), [])

    def test_a_missing_subcommand_is_told_in_the_trail_and_does_not_fail_the_tick(self):
        self.extra['APP_RELAUNCH_HEAVY_JOB'] = self.heavy_job_fake(exit_code=2)
        code, out = self.comes_back_after_a_death(oom_avoid_mode='app')
        self.assertEqual(code, 0, out)
        self.assertIn('not available or failed', out)

    def test_a_missing_heavy_job_is_told_too(self):
        self.extra['APP_RELAUNCH_HEAVY_JOB'] = os.path.join(self.fakes, 'does-not-exist')
        code, out = self.comes_back_after_a_death(oom_avoid_mode='app')
        self.assertEqual(code, 0, out)
        self.assertIn('skipped', out)


if __name__ == '__main__':
    unittest.main()
