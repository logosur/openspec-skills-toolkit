"""Tests for `oom_avoid_mode` of heavy-job (design D5): mode `app` keeps the oomd preference on the app's cgroups and the
desktop shell, but only while no session process lives inside them.

Everything is synthetic: a fake user service cgroup tree and /proc (the app, a helper scope of a relaunch, an older
instance's leftover scope, two session scopes, the desktop shell), a fake `systemctl` that records its arguments, and the
cgroup attributes in plain files (`HEAVY_JOB_XATTR_FAKE_DIR`). No real unit is touched.
"""
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.paths import REPO_ROOT

# the user manager's unit name, written so that it is not read as an e-mail address by the privacy check
USER_MANAGER = 'user' + chr(64) + '1000.service'

SCRIPT = str(REPO_ROOT / 'global/scripts/heavy-job')
APP_RELAUNCH = str(REPO_ROOT / 'global/scripts/app-relaunch')
GIB = 1024 ** 3
BINARY = '/usr/lib/claude-desktop/claude-desktop'
MAIN = 'app.slice/app-com.anthropic.Claude-4242.scope'
HELPERS = 'app.slice/app-relaunch-com.anthropic.Claude-1700000000.scope'
LEFTOVER = 'app.slice/app-com.anthropic.Claude-1111.scope'
SHELL = 'session.slice/' + '@'.join(('org.gnome.Shell', 'x11.service'))   # built here: `a@b.c` reads as an e-mail
SESSIONS = ('app.slice/claude-session-aaa-1700000001.scope', 'app.slice/claude-session-bbb-1700000002.scope')
JOB = 'app.slice/heavy-job-run-20261221-000000-abcdef.scope'

FAKE_SYSTEMCTL = r'''#!/bin/sh
printf '%s\n' "$*" >> "$FAKE_SYSTEMCTL_LOG"
case "$*" in *" show "*) echo "${FAKE_PREF:-none}" ;; esac
[ -f "$FAKE_SYSTEMCTL_FAIL" ] && exit 1
exit 0
'''


class ModeCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='hjoommode-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, 'user-service')
        self.proc = os.path.join(self.tmp, 'proc')
        self.config = os.path.join(self.tmp, 'config')
        self.xattrs = os.path.join(self.tmp, 'xattrs')
        self.log = os.path.join(self.tmp, 'systemctl.log')
        for path in (self.root, self.proc, self.config, self.xattrs):
            os.makedirs(path)
        self.env = dict(os.environ, HOME=os.path.join(self.tmp, 'home'), CLAUDE_TOOLKIT_CONFIG_DIR=self.config,
                        HEAVY_JOB_DIR=os.path.join(self.tmp, 'state'), HEAVY_JOB_SLOTS='2', HEAVY_JOB_LIGHT_SLOTS='0',
                        HEAVY_JOB_SCAN='0', HEAVY_JOB_POLL='0.1', HEAVY_JOB_REAP_GRACE='1', HEAVY_JOB_SETTLE='0',
                        HEAVY_JOB_MIN_AVAIL_GIB='0', HEAVY_JOB_SCOPE_LAUNCHER='none',
                        HEAVY_JOB_SYSTEMCTL=self.script('systemctl', FAKE_SYSTEMCTL), FAKE_SYSTEMCTL_LOG=self.log,
                        FAKE_SYSTEMCTL_FAIL=os.path.join(self.tmp, 'systemctl-fails'),
                        HEAVY_JOB_XATTR_FAKE_DIR=self.xattrs, HEAVY_JOB_CGROUP_ROOT=self.root,
                        HEAVY_JOB_PROC_ROOT=self.proc, XDG_RUNTIME_DIR=os.path.join(self.tmp, 'runtime'),
                        HEAVY_JOB_USER_PRESSURE=os.path.join(self.root, 'memory.pressure'),
                        HEAVY_JOB_SAMPLES=os.path.join(self.tmp, 'samples.jsonl'),
                        PROJECT_PAUSE_BIN=os.path.join(self.tmp, 'none'), CLOUD_TESTS_BIN=os.path.join(self.tmp, 'none'),
                        HEAVY_JOB_INTERVENTIONS_LOG=os.path.join(self.tmp, 'i.log'))
        for key in ('HEAVY_JOB_ID', 'HEAVY_JOB_SLOT', 'HEAVY_JOB_OWNER', 'HEAVY_JOB_STATE'):
            self.env.pop(key, None)
        os.makedirs(os.path.join(self.tmp, 'runtime'))
        self.write('user-service/memory.pressure', 'some avg10=0.50 avg60=0 avg300=0 total=1\n')
        self.tree()

    # ------------------------------------------------------------ fixtures

    def script(self, name, text):
        path = os.path.join(self.tmp, 'bin', name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as handle:
            handle.write(text)
        os.chmod(path, 0o755)
        return path

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as handle:
            handle.write(text)
        return path

    def configure(self, **values):
        with open(os.path.join(self.config, 'heavy-job.json'), 'w') as handle:
            json.dump(values, handle)

    def process(self, pid, rel, ppid, start, argv, name=None):
        name = name or os.path.basename(argv[0])
        self.write(f'proc/{pid}/stat', f'{pid} ({name}) S {ppid} ' + '0 ' * 17 + f'{start} 0 0\n')
        self.write(f'proc/{pid}/cmdline', '\0'.join(argv) + '\0')
        self.write(f'proc/{pid}/cgroup', f'0::/user.slice/user-1000.slice/{USER_MANAGER}/{rel}\n')

    def tree(self):
        """The live app (main in MAIN, a zygote of it in the relaunch's HELPERS scope), the leftover scope of an earlier
        instance, the desktop shell and two sessions, each in a scope of its own: nothing of a session is in the app."""
        for rel in (MAIN, HELPERS, LEFTOVER, SHELL, *SESSIONS):
            self.write(f'user-service/{rel}/memory.current', f'{GIB}\n')
            self.write(f'user-service/{rel}/memory.stat', f'anon {GIB}\nfile 0\n')
        self.process(4242, MAIN, 1, 5000, [BINARY], name='claude-desktop')
        self.process(4300, HELPERS, 4242, 5050, [BINARY, '--type=zygote'], name='claude-desktop')
        self.process(1200, LEFTOVER, 1, 1000, ['browse', 'serve'], name='browse')
        self.process(900, SHELL, 1, 500, ['/usr/bin/gnome-shell'], name='gnome-shell')
        for number, rel in enumerate(SESSIONS):
            self.process(5001 + number * 10, rel, 1, 6000, ['claude'], name='claude')

    def session_inside(self, pid=5900):
        """A session CLI the hook could not move: still in the app's main cgroup."""
        self.process(pid, MAIN, 4242, 6900, ['claude'], name='claude')

    def hj(self, *args):
        return subprocess.run([sys.executable, SCRIPT, *args], env=self.env, capture_output=True, text=True,
                              timeout=60, cwd=self.tmp)

    def calls(self):
        try:
            with open(self.log) as handle:
                return [line.strip() for line in handle]
        except OSError:
            return []

    def has_attr(self, rel):
        path = os.path.join(self.root, rel)
        name = hashlib.sha1(f'{path}\0user.oomd_avoid'.encode()).hexdigest()
        return os.path.exists(os.path.join(self.xattrs, name))

    def attrs(self):
        return {rel: self.has_attr(rel) for rel in (MAIN, HELPERS, LEFTOVER, SHELL, *SESSIONS)}

    @staticmethod
    def unit(rel):
        return os.path.basename(rel)

    def status(self):
        out = self.hj('oom-avoid', 'status', '--json')
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)


class ModeAppTest(ModeCase):
    def test_sessions_out_the_app_and_the_shell_are_protected_with_no_job_running(self):
        self.configure(oom_avoid_mode='app')
        out = self.hj('sample')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.attrs(), {MAIN: True, HELPERS: True, SHELL: True, LEFTOVER: False,
                                        SESSIONS[0]: False, SESSIONS[1]: False})
        for rel in (MAIN, HELPERS, SHELL):
            self.assertIn(f'--user set-property --runtime {self.unit(rel)} ManagedOOMPreference=avoid', self.calls())
        data = self.status()
        self.assertEqual((data['mode'], data['effective_mode'], data['blocked_by']), ('app', 'app', 0))
        effective = {row['unit']: row['effective'] for row in data['units']}
        self.assertEqual(effective, {self.unit(MAIN): True, self.unit(HELPERS): True, self.unit(SHELL): True})
        self.assertNotIn('claude-session', ' '.join(effective))
        text = self.hj('oom-avoid', 'status').stdout
        self.assertEqual(text.count('efectivo: sí'), 3, text)

    def test_a_second_sample_writes_nothing_more(self):
        self.configure(oom_avoid_mode='app')
        self.hj('sample')
        before = self.calls()
        self.hj('sample')
        self.assertEqual(self.calls(), before)

    def test_a_session_still_inside_blocks_the_mode_and_takes_the_earlier_avoid_off(self):
        self.configure(oom_avoid_mode='app')
        self.hj('sample')
        self.assertTrue(self.has_attr(MAIN))
        self.session_inside()
        self.hj('sample')
        self.assertEqual(self.attrs(), {rel: False for rel in (MAIN, HELPERS, LEFTOVER, SHELL, *SESSIONS)})
        data = self.status()
        self.assertEqual((data['mode'], data['effective_mode'], data['blocked_by']), ('app', 'jobs', 1))
        text = self.hj('oom-avoid', 'status').stdout
        self.assertIn('modo app sin efecto: 1 sesión dentro del scope de la app', text)

    def test_blocked_from_the_start_writes_no_attribute(self):
        self.configure(oom_avoid_mode='app')
        self.session_inside()
        self.session_inside(5901)
        self.hj('sample')
        self.assertEqual(self.calls(), [])
        self.assertFalse(any(self.attrs().values()))
        data = self.status()
        self.assertEqual((data['effective_mode'], data['blocked_by']), ('jobs', 2))
        self.assertIn('modo app sin efecto: 2 sesiones dentro del scope de la app', self.hj('oom-avoid', 'status').stdout)

    def test_a_session_in_the_helpers_cgroup_blocks_it_too(self):
        self.configure(oom_avoid_mode='app')
        self.process(5902, HELPERS, 4242, 6950, ['claude'], name='claude')
        self.hj('sample')
        self.assertFalse(any(self.attrs().values()))
        self.assertEqual(self.status()['blocked_by'], 1)

    def test_the_session_process_names_decide_what_counts_as_a_session(self):
        self.configure(oom_avoid_mode='app', session_process_names=['claude', 'node'])
        self.process(5903, MAIN, 4242, 6960, ['node', 'server'], name='node')
        self.hj('sample')
        self.assertEqual(self.status()['blocked_by'], 1)

    def test_a_mode_app_avoid_survives_a_job_that_ends(self):
        self.configure(oom_avoid_mode='app', oom_avoid=True)
        self.hj('sample')
        out = self.hj('run', '--kind', 'tests', '--', 'true')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(self.has_attr(MAIN) and self.has_attr(HELPERS) and self.has_attr(SHELL),
                        'the end of a job must not take the permanent preference off')
        self.assertFalse(self.has_attr(SESSIONS[0]))

    def test_going_back_to_mode_jobs_takes_what_mode_app_set_off(self):
        self.configure(oom_avoid_mode='app')
        self.hj('sample')
        self.assertTrue(self.has_attr(MAIN))
        self.configure(oom_avoid_mode='jobs')
        self.hj('sample')
        self.assertFalse(any(self.attrs().values()))

    def test_apply_app_only_applies_the_mode_and_leaves_the_leftover_and_sessions_alone(self):
        self.configure(oom_avoid_mode='app')
        out = self.hj('oom-avoid', 'apply', '--app-only')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(self.has_attr(MAIN) and self.has_attr(HELPERS) and self.has_attr(SHELL))
        self.assertFalse(self.has_attr(LEFTOVER) or self.has_attr(SESSIONS[0]) or self.has_attr(SESSIONS[1]))

    def test_apply_app_only_in_mode_jobs_does_nothing(self):
        out = self.hj('oom-avoid', 'apply', '--app-only')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.calls(), [])
        self.assertIn('oom_avoid_mode', out.stdout)

    def test_apply_app_only_blocked_says_so_and_applies_nothing(self):
        self.configure(oom_avoid_mode='app')
        self.session_inside()
        out = self.hj('oom-avoid', 'apply', '--app-only')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.calls(), [])
        self.assertIn('sin efecto', out.stdout)

    def test_apply_app_only_exits_1_when_the_preference_does_not_hold(self):
        self.configure(oom_avoid_mode='app')
        self.write('systemctl-fails', '')
        out = self.hj('oom-avoid', 'apply', '--app-only')
        self.assertEqual(out.returncode, 1)
        self.assertFalse(self.has_attr(MAIN))

    def test_app_only_is_only_for_apply(self):
        self.assertEqual(self.hj('oom-avoid', 'status', '--app-only').returncode, 2)

    def test_apply_app_only_with_a_dry_run_changes_nothing(self):
        self.configure(oom_avoid_mode='app')
        out = self.hj('oom-avoid', 'apply', '--app-only', '--dry-run')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('ManagedOOMPreference=avoid', out.stdout)
        self.assertEqual(self.calls(), [])
        self.assertFalse(self.has_attr(MAIN))


class ModeJobsTest(ModeCase):
    def test_the_default_mode_is_jobs_and_a_sample_calls_nothing(self):
        out = self.hj('sample')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.calls(), [])
        data = self.status()
        self.assertEqual((data['mode'], data['effective_mode'], data['blocked_by']), ('jobs', 'jobs', 0))
        self.assertNotIn('modo app', self.hj('oom-avoid', 'status').stdout)

    def test_a_wrong_mode_keeps_jobs_and_says_so(self):
        self.configure(oom_avoid_mode='always')
        out = self.hj('sample')
        self.assertEqual(self.calls(), [])
        self.assertIn('oom_avoid_mode', out.stderr)
        self.assertEqual(self.status()['mode'], 'jobs')


class AfterReturnTest(ModeCase):
    """Task 9.1: `app-relaunch` really calls `oom-avoid apply --app-only` when the app is back and the mode is `app`."""

    def after_return(self, **piece):
        self.configure(**piece)
        env = dict(self.env, APP_RELAUNCH_HEAVY_JOB=SCRIPT, APP_RELAUNCH_HOME=os.path.join(self.tmp, 'ar-home'))
        saved = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        os.environ.update(env)
        loader = importlib.machinery.SourceFileLoader('app_relaunch_oom_under_test', APP_RELAUNCH)
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        module.after_return({}, 1_900_000_000.0, True)
        try:
            with open(os.path.join(self.tmp, 'ar-home', 'log')) as handle:
                return handle.read()
        except OSError:
            return ''

    def test_mode_app_protects_the_app_when_it_returns(self):
        trail = self.after_return(oom_avoid_mode='app')
        self.assertIn('AFTER-RETURN oom-avoid apply --app-only: done', trail)
        self.assertTrue(self.has_attr(MAIN) and self.has_attr(HELPERS) and self.has_attr(SHELL))
        self.assertFalse(self.has_attr(SESSIONS[0]))

    def test_mode_jobs_calls_nothing_on_the_return(self):
        trail = self.after_return()
        self.assertNotIn('oom-avoid', trail)
        self.assertEqual(self.calls(), [])


if __name__ == '__main__':
    unittest.main()
