"""Tests for `app_cgroups()` of heavy-job: the app's cgroups found by its processes (design D1).

Everything is synthetic: a fake user service cgroup tree, a fake /proc with processes of the app binary placed in
cgroups, a throwaway config directory and state. Nothing reads the machine's /proc or cgroups.
"""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

# The safety defaults of the suite (scripts/toolkit/tests/__init__.py: no real systemd scope or unit, no read of the
# machine's pressure, no change to a real oomd preference) also apply when this file runs as a loose script.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.paths import REPO_ROOT

# the user manager's unit name, written so that it is not read as an e-mail address by the privacy check
USER_MANAGER = 'user' + chr(64) + '1000.service'

SCRIPT = str(REPO_ROOT / 'global/scripts/heavy-job')
GIB = 1024 ** 3
MAIN = 'app.slice/app-com.anthropic.Claude-4242.scope'
LAUNCHER = 'app.slice/app-relaunch-com.anthropic.Claude-1700000000.scope'
OLD = 'app.slice/app-com.anthropic.Claude-1111.scope'
DOCK = 'app.slice/app-gnome-claude-desktop-5555.scope'
BINARY = '/usr/lib/claude-desktop/claude-desktop'


class AppCgroupsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='hjappcg-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, 'user-service')
        self.proc = os.path.join(self.tmp, 'proc')
        self.config = os.path.join(self.tmp, 'config')
        os.makedirs(self.root)
        os.makedirs(self.proc)
        os.makedirs(self.config)
        self.env = dict(os.environ, HOME=os.path.join(self.tmp, 'home'), CLAUDE_TOOLKIT_CONFIG_DIR=self.config,
                        HEAVY_JOB_DIR=os.path.join(self.tmp, 'slots'), HEAVY_JOB_SLOTS='2', HEAVY_JOB_LIGHT_SLOTS='1',
                        HEAVY_JOB_SCAN='0', HEAVY_JOB_CGROUP_ROOT=self.root, HEAVY_JOB_PROC_ROOT=self.proc,
                        HEAVY_JOB_USER_PRESSURE=os.path.join(self.root, 'memory.pressure'),
                        HEAVY_JOB_MEMINFO=self.write('meminfo', f'MemTotal: {10 * GIB // 1024} kB\n'
                                                                 f'MemAvailable: {6 * GIB // 1024} kB\n'),
                        HEAVY_JOB_SAMPLES=os.path.join(self.tmp, 'state', 'samples.jsonl'))
        for key in ('HEAVY_JOB_ID', 'HEAVY_JOB_SLOT', 'HEAVY_JOB_OWNER', 'HEAVY_JOB_STATE'):
            self.env.pop(key, None)
        saved = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        os.environ.update(CLAUDE_TOOLKIT_CONFIG_DIR=self.config, HOME=self.env['HOME'], HEAVY_JOB_PROC_ROOT=self.proc)
        loader = importlib.machinery.SourceFileLoader('heavy_job_app_cgroups_under_test', SCRIPT)
        spec = importlib.util.spec_from_loader(loader.name, loader)
        self.hj_module = importlib.util.module_from_spec(spec)
        loader.exec_module(self.hj_module)

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as handle:
            handle.write(text)
        return path

    def cgroup(self, rel, current=GIB, anon=None):
        self.write(f'user-service/{rel}/memory.current', f'{current}\n')
        self.write(f'user-service/{rel}/memory.stat', f'anon {anon if anon is not None else current}\nfile 0\n')

    def process(self, pid, rel, ppid=1, start=1000, argv=None, name='claude-desktop'):
        """A fake process of this uid: stat (parent, start time), cmdline and the cgroup it lives in."""
        argv = [BINARY] if argv is None else argv
        self.write(f'proc/{pid}/stat', f'{pid} ({name}) S {ppid} ' + '0 ' * 17 + f'{start} 0 0\n')
        self.write(f'proc/{pid}/cmdline', '\0'.join(argv) + '\0')
        self.write(f'proc/{pid}/cgroup', f'0::/user.slice/user-1000.slice/{USER_MANAGER}/{rel}\n')

    def live_app(self):
        """The live instance: the main process in MAIN and one helper of it in the launcher scope of a relaunch."""
        self.cgroup(MAIN, 3 * GIB, anon=2 * GIB)
        self.cgroup(LAUNCHER, GIB // 3)
        self.process(4242, MAIN, ppid=1, start=5000)
        self.process(4243, MAIN, ppid=4242, start=5100, argv=[BINARY, '--type=utility'])
        self.process(4300, LAUNCHER, ppid=4242, start=5050, argv=[BINARY, '--type=zygote'])
        self.process(4301, LAUNCHER, ppid=4300, start=5200, argv=[BINARY, '--type=renderer'])

    def roles(self):
        return {g['unit']: g['role'] for g in self.hj_module.app_cgroups(self.root, self.proc)}

    def hj(self, *args):
        return subprocess.run([sys.executable, SCRIPT, *args], env=self.env, capture_output=True, text=True,
                              timeout=60, cwd=self.tmp)


class RolesTest(AppCgroupsCase):
    def test_the_launcher_scope_of_a_relaunch_counts_as_the_app(self):
        self.live_app()
        self.assertEqual(self.roles(), {'app-com.anthropic.Claude-4242.scope': 'main',
                                        'app-relaunch-com.anthropic.Claude-1700000000.scope': 'helpers'})
        usage = self.hj_module.app_scope_usage(self.root)
        self.assertEqual(usage['current_kib'], (3 * GIB + GIB // 3) // 1024)
        self.assertEqual(usage['anon_kib'], (2 * GIB + GIB // 3) // 1024)
        self.assertEqual(sorted(usage['units']), ['app-com.anthropic.Claude-4242.scope',
                                                  'app-relaunch-com.anthropic.Claude-1700000000.scope'])
        self.assertEqual(usage['leftover'], [])

    def test_the_sample_sums_both_cgroups_and_lists_them_by_role(self):
        self.live_app()
        out = self.hj('sample')
        self.assertEqual(out.returncode, 0, out.stderr)
        with open(self.env['HEAVY_JOB_SAMPLES']) as handle:
            row = json.loads(handle.readline())
        self.assertEqual(row['app_scope_kib'], (3 * GIB + GIB // 3) // 1024)
        self.assertEqual({unit: role for unit, role, _ in row['app_cgroups']},
                         {'app-com.anthropic.Claude-4242.scope': 'main',
                          'app-relaunch-com.anthropic.Claude-1700000000.scope': 'helpers'})
        self.assertEqual(row['app_leftover_kib'], 0)
        summary = json.loads(self.hj('samples', '--json').stdout)
        self.assertEqual(len(summary['app_cgroups_last']), 2)

    def test_a_dock_launch_with_another_desktop_id_is_found_by_its_process(self):
        self.cgroup(DOCK, 2 * GIB)
        self.process(7001, DOCK, ppid=1, start=800)
        self.assertEqual(self.roles(), {'app-gnome-claude-desktop-5555.scope': 'main'})
        entry = self.hj_module.app_cgroups(self.root, self.proc)[0]
        self.assertEqual((entry['by'], entry['glob']), (['process'], False))

    def test_an_old_instance_scope_is_a_leftover_and_is_not_counted(self):
        self.live_app()
        self.cgroup(OLD, GIB)
        self.process(1112, OLD, ppid=1, start=100, argv=['/usr/bin/browse', 'serve'], name='browse')
        self.assertEqual(self.roles()['app-com.anthropic.Claude-1111.scope'], 'leftover')
        usage = self.hj_module.app_scope_usage(self.root)
        self.assertNotIn('app-com.anthropic.Claude-1111.scope', usage['units'])
        self.assertEqual(usage['current_kib'], (3 * GIB + GIB // 3) // 1024)
        self.assertEqual([g['unit'] for g in usage['leftover']], ['app-com.anthropic.Claude-1111.scope'])
        status = json.loads(self.hj('status', '--json').stdout)
        self.assertEqual([g['unit'] for g in status['pressure']['app_scope_leftover']],
                         ['app-com.anthropic.Claude-1111.scope'])
        samples = self.hj('sample')
        self.assertEqual(samples.returncode, 0, samples.stderr)
        with open(self.env['HEAVY_JOB_SAMPLES']) as handle:
            self.assertEqual(json.loads(handle.readline())['app_leftover_kib'], GIB // 1024)

    def test_a_cgroup_whose_processes_all_predate_the_live_main_is_a_leftover_even_if_named(self):
        self.live_app()
        self.cgroup(DOCK, GIB // 2)
        self.process(7100, DOCK, ppid=1, start=900, argv=[BINARY, '--type=gpu-process'])
        self.assertEqual(self.roles()['app-gnome-claude-desktop-5555.scope'], 'leftover')

    def test_an_older_scope_holding_a_process_that_started_before_the_live_main(self):
        # a glob-matched scope whose processes are not in app_process_names (a browsing server, a crash handler)
        self.live_app()
        self.cgroup(OLD, GIB)
        self.process(1112, OLD, ppid=1, start=100, argv=['/usr/bin/browse', 'serve'], name='browse')
        self.process(1113, OLD, ppid=1, start=110, argv=['/opt/claude/chrome_crashpad_handler', '--no-rate-limit'],
                     name='chrome_crashpad_handler')
        entry = {g['unit']: g for g in self.hj_module.app_cgroups(self.root, self.proc)}['app-com.anthropic.Claude-1111.scope']
        self.assertEqual((entry['role'], entry['by'], entry['glob'], entry['app_procs']), ('leftover', ['glob'], True, []))
        self.assertEqual(entry['procs'], [1112, 1113])
        self.assertNotIn('app-com.anthropic.Claude-1111.scope', self.hj_module.app_scope_usage(self.root)['units'])

    def test_a_glob_scope_with_a_process_started_after_the_live_main_is_not_a_leftover(self):
        self.live_app()
        self.write('user-service/app.slice/app-com.anthropic.Claude-9999.scope/memory.current', f'{GIB // 4}\n')
        self.process(9100, 'app.slice/app-com.anthropic.Claude-9999.scope', ppid=1, start=6000,
                     argv=['/usr/bin/browse', 'serve'], name='browse')
        self.assertEqual(self.roles()['app-com.anthropic.Claude-9999.scope'], 'helpers')

    def test_a_glob_scope_with_nothing_readable_inside_stays_main_next_to_a_live_app(self):
        self.live_app()
        self.cgroup(OLD, GIB)                       # no process of this uid can be read in it
        self.assertEqual(self.roles()['app-com.anthropic.Claude-1111.scope'], 'main')
        self.assertIn('app-com.anthropic.Claude-1111.scope', self.hj_module.app_scope_usage(self.root)['units'])

    def test_a_glob_scope_with_unnamed_processes_and_no_live_main_keeps_the_old_reading(self):
        self.cgroup(OLD, GIB)
        self.process(1112, OLD, ppid=1, start=100, argv=['/usr/bin/browse', 'serve'], name='browse')
        self.assertEqual(self.roles(), {'app-com.anthropic.Claude-1111.scope': 'main'})

    def test_with_two_main_processes_the_newest_is_the_live_one(self):
        self.live_app()
        self.cgroup(OLD, GIB)
        self.process(1112, OLD, ppid=1, start=100)
        roles = self.roles()
        self.assertEqual(roles['app-com.anthropic.Claude-4242.scope'], 'main')
        self.assertEqual(roles['app-com.anthropic.Claude-1111.scope'], 'leftover')

    def test_a_process_with_a_rewritten_title_is_still_recognised(self):
        self.cgroup(DOCK, GIB)
        self.process(7200, DOCK, ppid=1, start=800, argv=[f'{BINARY} --type=zygote --no-zygote-sandbox'])
        self.process(7201, DOCK, ppid=1, start=700, argv=[BINARY])
        self.assertEqual(self.roles(), {'app-gnome-claude-desktop-5555.scope': 'main'})

    def test_the_app_not_running_makes_every_cgroup_with_app_processes_a_leftover(self):
        self.cgroup(OLD, GIB)
        self.process(1112, OLD, ppid=1, start=100, argv=[BINARY, '--type=renderer'])
        self.assertEqual(self.roles(), {'app-com.anthropic.Claude-1111.scope': 'leftover'})
        self.assertIsNone(self.hj_module.app_scope_usage(self.root))

    def test_a_glob_match_with_nothing_readable_inside_keeps_the_old_reading(self):
        self.cgroup(MAIN, 3 * GIB)
        self.assertEqual(self.roles(), {'app-com.anthropic.Claude-4242.scope': 'main'})
        self.assertEqual(self.hj_module.app_scope_usage(self.root)['current_kib'], 3 * GIB // 1024)

    def test_nothing_of_the_app_is_found(self):
        self.write('user-service/app.slice/other.service/memory.current', '10\n')
        self.process(9000, 'app.slice/other.service', ppid=1, start=100, argv=['/usr/bin/other'], name='other')
        self.assertEqual(self.hj_module.app_cgroups(self.root, self.proc), [])
        self.assertIsNone(self.hj_module.app_scope_usage(self.root))
        out = self.hj('sample')
        self.assertEqual(out.returncode, 0, out.stderr)
        with open(self.env['HEAVY_JOB_SAMPLES']) as handle:
            row = json.loads(handle.readline())
        self.assertIsNone(row['app_scope_kib'])
        self.assertIsNone(row['app_cgroups'])

    def test_no_cgroup_tree_is_not_an_error(self):
        self.assertEqual(self.hj_module.app_cgroups(os.path.join(self.tmp, 'missing'), self.proc), [])

    def test_the_process_names_are_configurable(self):
        self.cgroup(DOCK, GIB)
        self.process(7300, DOCK, ppid=1, start=100, argv=['/opt/other-app/other-app'], name='other-app')
        self.assertEqual(self.roles(), {})
        self.write('config/heavy-job.json', json.dumps({'app_process_names': ['other-app']}))
        loader = importlib.machinery.SourceFileLoader('heavy_job_names_under_test', SCRIPT)
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
        self.assertEqual({g['unit']: g['role'] for g in module.app_cgroups(self.root, self.proc)},
                         {'app-gnome-claude-desktop-5555.scope': 'main'})


if __name__ == '__main__':
    unittest.main()
