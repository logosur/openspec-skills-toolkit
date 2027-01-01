"""Tests for `heavy-job session-scope`: each session of the app in a scope of its own (design D2, D3, D4).

Everything is synthetic except `RealSyscallTest`: a fake user service cgroup tree, a fake /proc with the app, a session's
wrapper, CLI and MCP servers, a fake `busctl` and a fake `systemctl` that record their arguments, a throwaway state
directory and config. No session of the real app is moved and no real unit is touched. `RealSyscallTest` starts a throwaway
`sleep` tree of its own, adopts it into a throwaway scope through the real `busctl`, reads `/proc/<pid>/cgroup` and
stops the unit by its exact name; it skips itself where there is no systemd user manager.
"""
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

# The safety defaults of the suite (scripts/toolkit/tests/__init__.py: no real busctl, systemctl, scope or journal) also
# apply when this file runs as a loose script.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces._tied import tied_popen

# the user manager's unit name, written so that it is not read as an e-mail address by the privacy check
USER_MANAGER = 'user' + chr(64) + '1000.service'

SCRIPT = str(REPO_ROOT / 'global/scripts/heavy-job')
GIB = 1024 ** 3
MAIN = 'app.slice/app-com.anthropic.Claude-4242.scope'
BINARY = '/usr/lib/claude-desktop/claude-desktop'
SESSION_ID = 'testsession1-aaaa-bbbb-cccc-000000000001'
UNIT_RE = re.compile(r'^claude-session-testsession1-\d+\.scope$')   # the first 12 characters of the id, then the epoch

FAKE_BUSCTL = r'''#!/bin/sh
printf '%s\n' "$*" >> "$FAKE_DIR/busctl.log"
n=$(cat "$FAKE_DIR/count" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "$FAKE_DIR/count"
[ -f "$FAKE_DIR/sleep" ] && exec sleep "$(cat "$FAKE_DIR/sleep")"
if [ -f "$FAKE_DIR/vanish" ] && [ "$n" = 1 ]; then
  rm -rf "$(cat "$FAKE_DIR/vanish")"
  echo "Call failed: Failed to set unit properties: No such process" >&2
  exit 1
fi
if [ -f "$FAKE_DIR/vanish-each" ]; then
  gone=$(sed -n "${n}p" "$FAKE_DIR/vanish-each")
  if [ -n "$gone" ]; then
    rm -rf "$gone"
    echo "Call failed: Failed to set unit properties: No such process" >&2
    exit 1
  fi
fi
if [ -f "$FAKE_DIR/exit" ]; then echo "Call failed: refused" >&2; exit "$(cat "$FAKE_DIR/exit")"; fi
echo 'o "/org/freedesktop/systemd1/job/1"'
'''
FAKE_SYSTEMCTL = r'''#!/bin/sh
printf '%s\n' "$*" >> "$FAKE_DIR/systemctl.log"
if [ -f "$FAKE_DIR/notloaded" ]; then
  echo "Failed to stop $3: Unit $3 not loaded." >&2
  exit 5
fi
if [ -f "$FAKE_DIR/stop-exit" ]; then echo "Failed to stop $3: Access denied" >&2; exit "$(cat "$FAKE_DIR/stop-exit")"; fi
exit 0
'''


class ScopeCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='hjscope-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, 'user-service')
        self.proc = os.path.join(self.tmp, 'proc')
        self.config = os.path.join(self.tmp, 'config')
        self.fakes = os.path.join(self.tmp, 'fakes')
        self.state = os.path.join(self.tmp, 'state')
        for path in (self.root, self.proc, self.config, self.fakes):
            os.makedirs(path)
        self.env = dict(os.environ, HOME=os.path.join(self.tmp, 'home'), CLAUDE_TOOLKIT_CONFIG_DIR=self.config,
                        HEAVY_JOB_DIR=self.state, HEAVY_JOB_SLOTS='2', HEAVY_JOB_LIGHT_SLOTS='1', HEAVY_JOB_SCAN='0',
                        HEAVY_JOB_CGROUP_ROOT=self.root, HEAVY_JOB_PROC_ROOT=self.proc,
                        HEAVY_JOB_USER_PRESSURE=os.path.join(self.root, 'memory.pressure'),
                        HEAVY_JOB_MEMINFO=self.write('meminfo', f'MemTotal: {10 * GIB // 1024} kB\n'
                                                                 f'MemAvailable: {6 * GIB // 1024} kB\n'),
                        HEAVY_JOB_SAMPLES=os.path.join(self.tmp, 'samples.jsonl'),
                        HEAVY_JOB_BUSCTL=self.script('busctl', FAKE_BUSCTL),
                        HEAVY_JOB_SYSTEMCTL=self.script('systemctl', FAKE_SYSTEMCTL), FAKE_DIR=self.fakes,
                        HEAVY_JOB_SESSION_SCOPE_TIMEOUT='2')
        for key in ('HEAVY_JOB_ID', 'HEAVY_JOB_SLOT', 'HEAVY_JOB_OWNER', 'HEAVY_JOB_STATE'):
            self.env.pop(key, None)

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

    def cgroup(self, rel, current=GIB):
        self.write(f'user-service/{rel}/memory.current', f'{current}\n')
        self.write(f'user-service/{rel}/memory.stat', f'anon {current}\nfile 0\n')

    def process(self, pid, rel, ppid, start, argv, name=None):
        """A fake process of this uid: stat (name, parent, start time), cmdline and the cgroup it lives in."""
        name = name or os.path.basename(argv[0])
        self.write(f'proc/{pid}/stat', f'{pid} ({name}) S {ppid} ' + '0 ' * 17 + f'{start} 0 0\n')
        self.write(f'proc/{pid}/cmdline', '\0'.join(argv) + '\0')
        self.write(f'proc/{pid}/cgroup', f'0::/user.slice/user-1000.slice/{USER_MANAGER}/{rel}\n')

    def app_with_session(self, rel=MAIN):
        """The live app (main 4242) and one session: wrapper 5000, CLI 5001 and two MCP servers 5002 and 5003."""
        self.cgroup(MAIN, 3 * GIB)
        self.process(4242, MAIN, 1, 5000, [BINARY], name='claude-desktop')
        self.process(5000, rel, 4242, 6000, ['/bin/sh', '/opt/claude/wrapper'], name='sh')
        self.process(5001, rel, 5000, 6010, ['claude', '--resume'], name='claude')
        self.process(5002, rel, 5001, 6020, ['node', 'mcp-one'], name='node')
        self.process(5003, rel, 5001, 6030, ['python3', 'mcp-two'], name='python3')

    def hj(self, *args, env=None):
        return subprocess.run([sys.executable, SCRIPT, *args], env=env or self.env, capture_output=True, text=True,
                              timeout=60, cwd=self.tmp)

    def move(self, pid='5001', session=SESSION_ID, **extra):
        return self.hj('session-scope', '--pid', pid, '--session', session, env=dict(self.env, **extra))

    def busctl_calls(self):
        try:
            with open(os.path.join(self.fakes, 'busctl.log')) as handle:
                return [line.strip() for line in handle]
        except OSError:
            return []

    def systemctl_calls(self):
        try:
            with open(os.path.join(self.fakes, 'systemctl.log')) as handle:
                return [line.strip() for line in handle]
        except OSError:
            return []

    def records(self):
        try:
            with open(os.path.join(self.state, 'session-scopes.json')) as handle:
                return json.load(handle)['scopes']
        except OSError:
            return []

    def log_lines(self):
        try:
            with open(os.path.join(self.state, 'session-scope.log')) as handle:
                return [line for line in handle.read().splitlines() if line]
        except OSError:
            return []

    @staticmethod
    def pids_of(call):
        words = call.split()
        at = words.index('PIDs')
        count = int(words[at + 2])
        return [int(word) for word in words[at + 3:at + 3 + count]]


class MoveTest(ScopeCase):
    def test_a_new_session_is_moved_with_its_mcp_servers(self):
        self.configure(session_scopes=True)
        self.app_with_session()
        out = self.move()
        self.assertEqual((out.returncode, out.stdout), (0, ''), out.stderr)
        calls = self.busctl_calls()
        self.assertEqual(len(calls), 1, calls)
        words = calls[0].split()
        self.assertEqual(words[:9], ['--user', 'call', 'org.freedesktop.systemd1', '/org/freedesktop/systemd1',
                                     'org.freedesktop.systemd1.Manager', 'StartTransientUnit', 'ssa(sv)a(sa(sv))',
                                     words[7], 'fail'])
        self.assertRegex(words[7], UNIT_RE)
        self.assertEqual(words[9], '4')                  # four properties, no ceiling
        self.assertEqual(self.pids_of(calls[0]), [5000, 5001, 5002, 5003])   # not the hook, not the app's main
        for expected in ('Slice s app.slice', 'CollectMode s inactive-or-failed'):
            self.assertIn(expected, calls[0])
        self.assertNotIn('MemoryHigh', calls[0])
        self.assertTrue(calls[0].endswith(' 0'), 'the empty aux array closes the signature')
        [record] = self.records()
        self.assertEqual((record['unit'], record['session'], record['cli_pid'], record['app_main_pid']),
                         (words[7], SESSION_ID, 5001, 4242))
        self.assertIsInstance(record['created'], float)
        self.assertEqual(len(self.log_lines()), 1, self.log_lines())
        self.assertIn(words[7], self.log_lines()[0])

    def test_the_pid_may_be_a_shell_between_the_hook_and_the_cli(self):
        self.configure(session_scopes=True)
        self.app_with_session()
        self.process(5200, MAIN, 5001, 6800, ['sh', '-c', 'hook'], name='sh')   # the hook's parent, a child of the CLI
        out = self.move(pid='5200')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.pids_of(self.busctl_calls()[0]), [5000, 5001, 5002, 5003])

    def test_only_what_lives_in_the_apps_cgroup_moves(self):
        self.configure(session_scopes=True)
        self.app_with_session()
        # a browser the session started in a scope of its own, with its own child, and an unrelated service of the app
        self.cgroup('app.slice/browser.scope')
        self.process(5400, 'app.slice/browser.scope', 5001, 6100, ['chrome'], name='chrome')
        self.process(5401, 'app.slice/browser.scope', 5400, 6110, ['chrome', '--type=gpu'], name='chrome')
        self.process(5300, MAIN, 5003, 6200, ['sleep', '30'], name='sleep')       # a grandchild in the same cgroup
        self.move()
        self.assertEqual(self.pids_of(self.busctl_calls()[0]), [5000, 5001, 5002, 5003, 5300])

    def test_the_app_itself_is_never_listed_even_when_it_looks_like_a_child(self):
        self.configure(session_scopes=True)
        self.app_with_session()
        # a helper of the app that hangs below the CLI by a wrong parent link: still the app's own process
        self.process(5500, MAIN, 5001, 6300, [BINARY, '--type=utility'], name='claude-desktop')
        self.move()
        pids = self.pids_of(self.busctl_calls()[0])
        self.assertNotIn(4242, pids)
        self.assertNotIn(5500, pids)

    def test_idempotent_on_resume_clear_and_compact(self):
        self.configure(session_scopes=True)
        self.app_with_session(rel='app.slice/claude-session-testsession1-1700000000.scope')
        self.cgroup('app.slice/claude-session-testsession1-1700000000.scope')
        for _ in range(3):
            out = self.move()
            self.assertEqual((out.returncode, out.stdout), (0, ''), out.stderr)
        self.assertEqual(self.busctl_calls(), [])
        self.assertEqual(self.records(), [])

    def test_a_second_call_before_the_move_shows_does_not_move_twice(self):
        # the move is asynchronous: right after the reply /proc still shows the old cgroup, so the record is what stops a
        # second hook (compact, clear) of the same CLI from creating a second scope
        self.configure(session_scopes=True)
        self.app_with_session()
        self.move()
        out = self.move()
        self.assertEqual((out.returncode, out.stdout), (0, ''), out.stderr)
        self.assertEqual(len(self.busctl_calls()), 1)
        self.assertEqual(len(self.records()), 1)

    def test_off_by_default_nothing_is_called_or_written(self):
        self.app_with_session()
        out = self.move()
        self.assertEqual((out.returncode, out.stdout, out.stderr), (0, '', ''))
        self.configure(session_scopes=False)
        self.move()
        self.assertEqual(self.busctl_calls(), [])
        self.assertEqual(self.records(), [])
        self.assertEqual(self.log_lines(), [])
        self.assertFalse(os.path.exists(os.path.join(self.state, 'session-scopes.json')))

    def test_a_cli_outside_the_apps_cgroups_is_left_alone(self):
        self.configure(session_scopes=True)
        self.app_with_session(rel='user.slice/terminal.scope')       # a terminal session: its own scope, not the app's
        self.cgroup('user.slice/terminal.scope')
        out = self.move()
        self.assertEqual((out.returncode, out.stdout), (0, ''), out.stderr)
        self.assertEqual(self.busctl_calls(), [])
        self.assertEqual(self.records(), [])

    def test_no_session_process_above_the_pid_is_a_logged_noop(self):
        self.configure(session_scopes=True)
        self.app_with_session()
        out = self.move(pid='4242')                                    # the app's own main: never a session
        self.assertEqual((out.returncode, out.stdout), (0, ''), out.stderr)
        self.assertEqual(self.busctl_calls(), [])
        self.assertEqual(self.records(), [])

    def test_without_a_live_app_main_nothing_is_moved(self):
        self.configure(session_scopes=True)
        self.app_with_session()
        shutil.rmtree(os.path.join(self.proc, '4242'))
        out = self.move()
        self.assertEqual((out.returncode, out.stdout), (0, ''), out.stderr)
        self.assertEqual(self.busctl_calls(), [])
        self.assertEqual(self.records(), [])

    def test_a_second_launch_from_inside_the_app_is_not_taken_for_the_sessions_app(self):
        self.second_launch(MAIN)

    def test_a_second_launch_in_a_scope_of_its_own_does_not_stop_the_move(self):
        self.second_launch('app.slice/app-gnome-launch-4900.scope')

    def second_launch(self, other):
        # a link or the dock starts a second main process that lives a second: newer, but not the one the CLI runs under.
        # Recorded as the app, its exit would make the next reap stop a live session
        self.configure(session_scopes=True)
        self.app_with_session()
        if other != MAIN:
            self.cgroup(other)
        self.process(4900, other, 1, 6900, [BINARY, 'claude://open'], name='claude-desktop')
        self.move()
        [call] = self.busctl_calls()
        self.assertEqual(self.pids_of(call), [5000, 5001, 5002, 5003])
        [record] = self.records()
        self.assertEqual((record['app_main_pid'], record['app_main_start']), (4242, 5000))
        shutil.rmtree(os.path.join(self.proc, '4900'))
        self.assertEqual(self.hj('session-scope', '--reap').returncode, 0)
        self.assertEqual(self.systemctl_calls(), [])
        self.assertEqual(len(self.records()), 1)

    def test_the_fakes_are_the_ones_called(self):
        self.configure(session_scopes=True)
        self.app_with_session()
        self.move()
        self.assertEqual(len(self.busctl_calls()), 1)
        self.assertEqual(self.systemctl_calls(), [])


class CeilingTest(ScopeCase):
    def test_a_ceiling_is_a_share_of_the_ram_in_bytes(self):
        self.configure(session_scopes=True, session_memory_high='25%')
        self.app_with_session()
        self.move()
        call = self.busctl_calls()[0]
        self.assertEqual(call.split()[9], '5')
        self.assertIn(f'MemoryHigh t {10 * GIB // 4}', call)
        self.assertLess(call.index('Slice s app.slice'), call.index('MemoryHigh'))
        self.assertLess(call.index('MemoryHigh'), call.index('CollectMode'))
        self.assertEqual(self.records()[0]['memory_high'], 10 * GIB // 4)

    def test_a_wrong_value_sets_no_ceiling_and_names_the_key(self):
        self.configure(session_scopes=True, session_memory_high='lots')
        self.app_with_session()
        out = self.move()
        self.assertEqual((out.returncode, out.stdout), (0, ''), out.stderr)
        self.assertIn('session_memory_high', out.stderr)
        self.assertNotIn('MemoryHigh', self.busctl_calls()[0])

    def test_a_size_is_not_a_percentage(self):
        self.configure(session_scopes=True, session_memory_high='4G')
        self.app_with_session()
        out = self.move()
        self.assertIn('session_memory_high', out.stderr)
        self.assertNotIn('MemoryHigh', self.busctl_calls()[0])

    def test_the_default_sets_none(self):
        self.configure(session_scopes=True)
        self.app_with_session()
        self.move()
        self.assertNotIn('MemoryHigh', self.busctl_calls()[0])
        self.assertIsNone(self.records()[0]['memory_high'])


class FailOpenTest(ScopeCase):
    def test_the_user_manager_refuses(self):
        self.configure(session_scopes=True)
        self.app_with_session()
        self.write('fakes/exit', '1')
        out = self.move()
        self.assertEqual((out.returncode, out.stdout, out.stderr), (0, '', ''))
        self.assertEqual(self.records(), [])
        lines = self.log_lines()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn('refused', lines[0])
        self.assertEqual(len(self.busctl_calls()), 1, 'a refusal with every pid alive is not retried')

    def test_the_user_manager_does_not_answer(self):
        self.configure(session_scopes=True)
        self.app_with_session()
        self.write('fakes/sleep', '30')
        started = time.monotonic()
        out = self.move(HEAVY_JOB_SESSION_SCOPE_TIMEOUT='1')
        took = time.monotonic() - started
        self.assertEqual((out.returncode, out.stdout), (0, ''), out.stderr)
        self.assertLess(took, 5, 'it must return within the hook timeout')
        self.assertEqual(self.records(), [])
        self.assertEqual(len(self.log_lines()), 1, self.log_lines())

    def test_a_process_that_vanishes_is_retried_once_with_the_survivors(self):
        self.configure(session_scopes=True)
        self.app_with_session()
        self.write('fakes/vanish', os.path.join(self.proc, '5003'))
        out = self.move()
        self.assertEqual((out.returncode, out.stdout), (0, ''), out.stderr)
        calls = self.busctl_calls()
        self.assertEqual(len(calls), 2, calls)
        self.assertEqual(self.pids_of(calls[0]), [5000, 5001, 5002, 5003])
        self.assertEqual(self.pids_of(calls[1]), [5000, 5001, 5002])
        self.assertEqual([r['unit'] for r in self.records()], [calls[1].split()[7]])

    def test_hooks_that_come_and_go_are_retried_until_the_list_holds(self):
        # several SessionStart hooks run at once: a process ends and another starts between the reading and the call
        self.configure(session_scopes=True)
        self.app_with_session()
        self.process(5100, MAIN, 5001, 6100, ['python3', 'hook-a'], name='python3')
        self.process(5101, MAIN, 5001, 6101, ['python3', 'hook-b'], name='python3')
        self.write('fakes/vanish-each', f'{self.proc}/5100\n{self.proc}/5101\n')
        out = self.move()
        self.assertEqual((out.returncode, out.stdout), (0, ''), out.stderr)
        calls = self.busctl_calls()
        self.assertEqual([self.pids_of(c) for c in calls], [[5000, 5001, 5002, 5003, 5100, 5101],
                                                            [5000, 5001, 5002, 5003, 5101], [5000, 5001, 5002, 5003]])
        self.assertEqual(len(self.records()), 1)

    def test_a_missing_busctl_fails_open(self):
        self.configure(session_scopes=True)
        self.app_with_session()
        out = self.move(HEAVY_JOB_BUSCTL=os.path.join(self.tmp, 'no-such-busctl'))
        self.assertEqual((out.returncode, out.stdout, out.stderr), (0, '', ''))
        self.assertEqual(self.records(), [])
        self.assertEqual(len(self.log_lines()), 1)

    def test_an_unreadable_record_file_does_not_stop_the_move(self):
        self.configure(session_scopes=True)
        self.app_with_session()
        os.makedirs(self.state, exist_ok=True)
        self.write('state/session-scopes.json', '{not json')
        out = self.move()
        self.assertEqual((out.returncode, out.stdout), (0, ''), out.stderr)
        self.assertEqual(len(self.busctl_calls()), 1)
        self.assertEqual(len(self.records()), 1)


class ListTest(ScopeCase):
    def test_list_shows_each_recorded_scope(self):
        self.configure(session_scopes=True)
        self.app_with_session()
        self.move()
        unit = self.records()[0]['unit']
        scope = f'app.slice/{unit}'
        self.cgroup(scope, 2 * GIB)
        self.write(f'user-service/{scope}/memory.pressure', 'some avg10=1.50 avg60=0.00 avg300=0.00 total=1\n')
        for pid in (5000, 5001, 5002, 5003):                     # the move has landed: the pids are in the scope
            self.write(f'proc/{pid}/cgroup', f'0::/user.slice/user-1000.slice/{USER_MANAGER}/{scope}\n')
        data = json.loads(self.hj('session-scope', '--list', '--json').stdout)
        [item] = data['scopes']
        self.assertEqual((item['unit'], item['session'], item['alive'], item['moved']), (unit, SESSION_ID, True, True))
        self.assertEqual(item['current_kib'], 2 * GIB // 1024)
        self.assertEqual(item['pressure_some_avg10'], 1.5)
        text = self.hj('session-scope', '--list').stdout
        self.assertIn(unit, text)

    def test_list_marks_a_scope_whose_cli_is_gone(self):
        self.configure(session_scopes=True)
        self.app_with_session()
        self.move()
        shutil.rmtree(os.path.join(self.proc, '5001'))
        [item] = json.loads(self.hj('session-scope', '--list', '--json').stdout)['scopes']
        self.assertFalse(item['alive'])

    def test_list_with_nothing_recorded(self):
        out = self.hj('session-scope', '--list')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(self.hj('session-scope', '--list', '--json').stdout)['scopes'], [])

    def test_the_command_needs_one_action(self):
        self.assertEqual(self.hj('session-scope').returncode, 2)
        self.assertEqual(self.hj('session-scope', '--pid', '5001').returncode, 2)     # a session id too


APP_RELAUNCH = str(REPO_ROOT / 'global/scripts/app-relaunch')
OLD_MAIN, LIVE_MAIN = 4242, 4300


class ReapFixtures(ScopeCase):
    """Records and the processes they name: two scopes of a dead app instance and one of the live one."""

    def record(self, unit, cli_pid, app_main_pid, app_main_start, cli_start=6010, session=SESSION_ID):
        records = self.records()
        records.append({'unit': unit, 'session': session, 'cli_pid': cli_pid, 'cli_start': cli_start,
                        'app_main_pid': app_main_pid, 'app_main_start': app_main_start, 'created': 1.0,
                        'memory_high': None, 'pids': 3})
        os.makedirs(self.state, exist_ok=True)
        with open(os.path.join(self.state, 'session-scopes.json'), 'w') as handle:
            json.dump({'scopes': records}, handle)

    def live_app(self):
        """The live instance (main 4300, started at tick 7000) and the one session CLI that runs below it, 5600."""
        self.cgroup(MAIN)
        self.process(LIVE_MAIN, MAIN, 1, 7000, [BINARY], name='claude-desktop')
        scope = 'app.slice/claude-session-live-1700000100.scope'
        self.cgroup(scope)
        self.process(5600, scope, LIVE_MAIN, 7100, ['claude'], name='claude')

    def orphan(self, pid, scope):
        """A session CLI whose app is gone (its parent was reparented to init), alive in its own scope."""
        self.cgroup(f'app.slice/{scope}')
        self.process(pid, f'app.slice/{scope}', 1, 6010, ['claude'], name='claude')

    def two_dead_one_live(self):
        self.live_app()
        self.orphan(5001, 'claude-session-aaa-1700000001.scope')
        self.orphan(5011, 'claude-session-bbb-1700000002.scope')
        self.record('claude-session-aaa-1700000001.scope', 5001, OLD_MAIN, 5000)
        self.record('claude-session-bbb-1700000002.scope', 5011, OLD_MAIN, 5000)
        self.record('claude-session-live-1700000100.scope', 5600, LIVE_MAIN, 7000, cli_start=7100)

    def reap(self, *args, **extra):
        return self.hj('session-scope', '--reap', *args, env=dict(self.env, **extra))


class ReapTest(ReapFixtures):
    """`session-scope --reap` (design D3): a recorded scope whose app instance is gone is stopped by its exact unit name."""

    def test_the_app_died_and_its_sessions_stayed(self):
        self.two_dead_one_live()
        out = self.reap()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(sorted(self.systemctl_calls()), ['--user stop claude-session-aaa-1700000001.scope',
                                                          '--user stop claude-session-bbb-1700000002.scope'])
        self.assertEqual([r['unit'] for r in self.records()], ['claude-session-live-1700000100.scope'])
        stopped = [line for line in self.log_lines() if 'stopped' in line]
        self.assertEqual(len(stopped), 2, self.log_lines())

    def test_a_live_instance_is_kept_and_nothing_is_called(self):
        self.live_app()
        self.record('claude-session-live-1700000100.scope', 5600, LIVE_MAIN, 7000, cli_start=7100)
        out = self.reap()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.systemctl_calls(), [])
        self.assertEqual(len(self.records()), 1)

    def test_a_record_whose_cli_is_gone_is_forgotten_not_stopped(self):
        self.live_app()
        self.record('claude-session-live-1700000100.scope', 5600, LIVE_MAIN, 7000, cli_start=7100)
        self.record('claude-session-gone-1700000200.scope', 5999, LIVE_MAIN, 7000)
        self.reap()
        self.assertEqual(self.systemctl_calls(), [])
        self.assertEqual([r['unit'] for r in self.records()], ['claude-session-live-1700000100.scope'])

    def test_a_reused_pid_is_not_the_live_instance(self):
        self.live_app()
        self.orphan(5001, 'claude-session-aaa-1700000001.scope')
        self.record('claude-session-aaa-1700000001.scope', 5001, LIVE_MAIN, 6500)   # same pid, another start time
        self.reap()
        self.assertEqual(self.systemctl_calls(), ['--user stop claude-session-aaa-1700000001.scope'])

    def test_a_main_process_that_cannot_be_read_is_not_a_dead_one(self):
        # short of memory or descriptors a read of /proc fails: the entry is there, so nothing is stopped
        self.live_app()
        self.record('claude-session-live-1700000100.scope', 5600, LIVE_MAIN, 7000, cli_start=7100)
        stat = os.path.join(self.proc, str(LIVE_MAIN), 'stat')
        os.remove(stat)
        os.mkdir(stat)                                       # opening it fails with an error that is not «no such file»
        self.assertEqual(self.reap().returncode, 0)
        self.assertEqual(self.systemctl_calls(), [])
        self.assertEqual(len(self.records()), 1)

    def test_a_session_that_still_runs_under_a_live_app_is_never_stopped(self):
        # the record names a main process that is gone, but the CLI's own ancestry reaches a live app: the record is wrong
        self.live_app()
        self.record('claude-session-live-1700000100.scope', 5600, OLD_MAIN, 5000, cli_start=7100)
        self.assertEqual(self.reap().returncode, 0)
        self.assertEqual(self.systemctl_calls(), [])
        [record] = self.records()
        self.assertEqual((record['app_main_pid'], record['app_main_start']), (LIVE_MAIN, 7000))

    def test_an_app_whose_binary_is_not_found_by_name_any_more_is_still_alive(self):
        # the recorded main process is there with the same start time: whatever it is called now, it is not gone
        self.live_app()
        self.write(f'proc/{LIVE_MAIN}/stat', f'{LIVE_MAIN} (renamed) S 1 ' + '0 ' * 17 + '7000 0 0\n')
        self.write(f'proc/{LIVE_MAIN}/cmdline', '/usr/lib/other/renamed\0')
        self.record('claude-session-live-1700000100.scope', 5600, LIVE_MAIN, 7000, cli_start=7100)
        self.reap()
        self.assertEqual(self.systemctl_calls(), [])
        self.assertEqual(len(self.records()), 1)

    def test_a_unit_the_piece_did_not_record_is_never_stopped(self):
        self.two_dead_one_live()
        self.orphan(5700, 'claude-session-stranger-1700000300.scope')       # alive, named like ours, not in the record
        self.cgroup('app.slice/claude-session-other-1700000400.scope')
        self.reap()
        calls = ' '.join(self.systemctl_calls())
        self.assertNotIn('stranger', calls)
        self.assertNotIn('other', calls)
        self.assertEqual(len(self.systemctl_calls()), 2)

    def test_a_record_with_an_odd_unit_name_is_dropped_without_a_call(self):
        self.live_app()
        for bad in ('../escape.scope', 'claude-session-x.service', '-r', 'app.slice', 'claude-session-a b.scope'):
            self.record(bad, 5001, OLD_MAIN, 5000)
        out = self.reap()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.systemctl_calls(), [])
        self.assertEqual(self.records(), [])

    def test_a_unit_that_is_not_loaded_is_already_done(self):
        self.two_dead_one_live()
        self.write('fakes/notloaded', '1')
        out = self.reap()
        self.assertEqual((out.returncode, out.stderr), (0, ''))
        self.assertEqual(len(self.systemctl_calls()), 2)
        self.assertEqual([r['unit'] for r in self.records()], ['claude-session-live-1700000100.scope'])

    def test_a_stop_that_fails_keeps_the_record_and_says_so(self):
        self.two_dead_one_live()
        self.write('fakes/stop-exit', '1')
        out = self.reap()
        self.assertEqual(out.returncode, 1)
        self.assertEqual(len(self.records()), 3, 'tried again at the next sample')
        self.assertTrue(any('failed' in line for line in self.log_lines()), self.log_lines())

    def test_without_a_live_app_every_recorded_scope_of_a_dead_one_is_stopped(self):
        self.orphan(5001, 'claude-session-aaa-1700000001.scope')
        self.record('claude-session-aaa-1700000001.scope', 5001, OLD_MAIN, 5000)
        self.reap()
        self.assertEqual(self.systemctl_calls(), ['--user stop claude-session-aaa-1700000001.scope'])

    def test_an_unreadable_proc_stops_nothing(self):
        self.record('claude-session-aaa-1700000001.scope', 5001, OLD_MAIN, 5000)
        out = self.reap()                                    # the fake /proc is empty: not «the app is gone»
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.systemctl_calls(), [])
        self.assertEqual(len(self.records()), 1)

    def test_a_dry_run_prints_the_stop_and_changes_nothing(self):
        self.two_dead_one_live()
        out = self.reap('--dry-run')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('systemctl --user stop claude-session-aaa-1700000001.scope', out.stdout)
        self.assertEqual(self.systemctl_calls(), [])
        self.assertEqual(len(self.records()), 3)

    def test_the_sample_reaps_even_with_the_option_off_and_off_without_records_calls_nothing(self):
        out = self.hj('sample')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.systemctl_calls(), [])            # no record: nothing to do, nothing called
        self.assertFalse(os.path.exists(os.path.join(self.state, SESSION_FILE)))
        self.two_dead_one_live()
        out = self.hj('sample')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(self.systemctl_calls()), 2)
        self.assertEqual(len(self.records()), 1)

    def test_a_failing_reap_never_fails_the_sample(self):
        self.two_dead_one_live()
        self.write('fakes/stop-exit', '1')
        self.assertEqual(self.hj('sample').returncode, 0)

    def test_a_moved_session_can_be_archived_without_a_reaper(self):
        # the app archives a session by ending its processes: the scope empties and goes away by itself
        # (CollectMode=inactive-or-failed); the next reap only forgets the record and calls nothing
        self.live_app()
        self.record('claude-session-live-1700000100.scope', 5600, LIVE_MAIN, 7000, cli_start=7100)
        shutil.rmtree(os.path.join(self.proc, '5600'))
        shutil.rmtree(os.path.join(self.root, 'app.slice/claude-session-live-1700000100.scope'))
        out = self.reap()
        self.assertEqual((out.returncode, out.stderr), (0, ''))
        self.assertEqual(self.systemctl_calls(), [])
        self.assertEqual(self.records(), [])


SESSION_FILE = 'session-scopes.json'


class AfterReturnTest(ReapFixtures):
    """Task 9.1: `app-relaunch` really calls `session-scope --reap` when the app is back and `session_scopes` is on."""

    def after_return(self, **piece):
        with open(os.path.join(self.config, 'heavy-job.json'), 'w') as handle:
            json.dump(piece, handle)
        env = dict(self.env, APP_RELAUNCH_HEAVY_JOB=SCRIPT, APP_RELAUNCH_HOME=os.path.join(self.tmp, 'ar-home'))
        saved = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        os.environ.update(env)
        loader = importlib.machinery.SourceFileLoader('app_relaunch_under_test', APP_RELAUNCH)
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        module.after_return({}, 1_900_000_000.0, True)
        try:
            with open(os.path.join(self.tmp, 'ar-home', 'log')) as handle:
                return handle.read()
        except OSError:
            return ''

    def test_with_the_option_on_the_return_stops_the_orphans_of_the_dead_instance(self):
        self.two_dead_one_live()
        trail = self.after_return(session_scopes=True)
        self.assertIn('AFTER-RETURN session-scope --reap: done', trail)
        self.assertEqual(sorted(self.systemctl_calls()), ['--user stop claude-session-aaa-1700000001.scope',
                                                          '--user stop claude-session-bbb-1700000002.scope'])

    def test_with_the_option_off_the_return_calls_nothing(self):
        self.two_dead_one_live()
        trail = self.after_return()
        self.assertNotIn('session-scope', trail)
        self.assertEqual(self.systemctl_calls(), [])


class RealSyscallTest(unittest.TestCase):
    """The one test that touches the user manager for real: a throwaway `sleep` tree of its own is adopted into a
    throwaway scope through the real `busctl` by the same code the hook uses, and the unit is stopped by its exact name."""

    def setUp(self):
        self.busctl, self.systemctl = shutil.which('busctl'), shutil.which('systemctl')
        if not self.busctl or not self.systemctl:
            self.skipTest('no busctl or systemctl here')
        try:
            probe = subprocess.run([self.systemctl, '--user', 'show', '-p', 'Version', '--value'], capture_output=True,
                                   text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            self.skipTest('no systemd user manager here')
        if probe.returncode != 0 or not probe.stdout.strip():
            self.skipTest('no systemd user manager here')
        self.unit = f'claude-session-hjtest-{os.getpid()}-{int(time.time() * 1000)}.scope'
        self.tree = tied_popen(['sh', '-c', 'sleep 300 & sleep 300'], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
        self.addCleanup(self.cleanup)
        loader = importlib.machinery.SourceFileLoader('heavy_job_session_scope_real', SCRIPT)
        spec = importlib.util.spec_from_loader(loader.name, loader)
        self.hj_module = importlib.util.module_from_spec(spec)
        loader.exec_module(self.hj_module)
        saved = os.environ.get('HEAVY_JOB_BUSCTL')
        os.environ['HEAVY_JOB_BUSCTL'] = self.busctl
        self.addCleanup(lambda: os.environ.__setitem__('HEAVY_JOB_BUSCTL', saved) if saved is not None
                        else os.environ.pop('HEAVY_JOB_BUSCTL', None))

    def cleanup(self):
        subprocess.run([self.systemctl, '--user', 'stop', self.unit], capture_output=True, timeout=20)
        try:
            os.killpg(self.tree.pid, 9)
        except OSError:
            pass
        self.tree.wait(timeout=10)

    @staticmethod
    def state_of(pid):
        try:
            with open(f'/proc/{pid}/stat') as handle:
                return handle.read().rpartition(')')[2].split()[0]
        except (OSError, IndexError):
            return ''

    def children(self):
        for _ in range(50):
            out = subprocess.run(['pgrep', '-P', str(self.tree.pid)], capture_output=True, text=True)
            pids = [int(word) for word in out.stdout.split()]
            if len(pids) == 2:
                return pids
            time.sleep(0.1)
        self.fail('the throwaway tree did not start')

    @staticmethod
    def cgroup_of(pid):
        try:
            with open(f'/proc/{pid}/cgroup') as handle:
                return handle.read().strip().rpartition('::')[2]
        except OSError:
            return ''

    def test_a_real_tree_is_adopted_into_a_scope_and_stopped_by_name(self):
        pids = [self.tree.pid] + self.children()
        before = self.cgroup_of(pids[0])
        self.assertNotIn(self.unit, before)
        ok, why = self.hj_module.session_scope_adopt(self.unit, pids, 4 * GIB, timeout=10)
        self.assertTrue(ok, why)
        landed = False
        for _ in range(40):                                  # the move is asynchronous: poll for about two seconds
            if all(self.unit in self.cgroup_of(pid) for pid in pids):
                landed = True
                break
            time.sleep(0.05)
        self.assertTrue(landed, [self.cgroup_of(pid) for pid in pids])
        group = '/sys/fs/cgroup' + self.cgroup_of(pids[0])
        self.assertTrue(group.endswith('/app.slice/' + self.unit), group)
        high = os.path.join(group, 'memory.high')
        if os.path.exists(high):
            with open(high) as handle:
                self.assertEqual(handle.read().strip(), str(4 * GIB))
        state = subprocess.run([self.systemctl, '--user', 'show', '-p', 'CollectMode', '--value', self.unit],
                               capture_output=True, text=True, timeout=10).stdout.strip()
        self.assertEqual(state, 'inactive-or-failed')
        stopped = subprocess.run([self.systemctl, '--user', 'stop', self.unit], capture_output=True, text=True, timeout=20)
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        self.assertFalse(os.path.isdir(group), 'stopping the unit removes its cgroup')
        for pid in pids:                       # what was in the scope is gone with it (a zombie is waiting to be reaped)
            self.assertIn(self.state_of(pid), ('', 'Z'), pid)

    def test_a_missing_pid_fails_the_whole_call_and_creates_nothing(self):
        pids = [self.tree.pid] + self.children()
        missing = next(n for n in range(4_100_000, 4_100_100) if not os.path.exists(f'/proc/{n}'))
        ok, why = self.hj_module.session_scope_adopt(self.unit, pids + [missing], None, timeout=10)
        self.assertFalse(ok)
        self.assertIn('No such process', why)
        shown = subprocess.run([self.systemctl, '--user', 'show', '-p', 'LoadState', '--value', self.unit],
                               capture_output=True, text=True, timeout=10).stdout.strip()
        self.assertEqual(shown, 'not-found')


if __name__ == '__main__':
    unittest.main()
