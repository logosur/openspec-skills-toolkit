"""What `supervisor-lock wait` and `wait-closer` promise at the command line: the lines, their order, the exit code and
the journal.

Every test runs the real command in its own process over a throwaway home, and nothing here looks inside `watch.py`, so
the watcher can be taken apart under these tests. `WatchBase` is the world they share: app records, CLI records and
transcripts written to files, and stand-ins for the optional commands.
"""
import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from unittest import mock
from datetime import datetime, timezone

from scripts.toolkit.tests.pieces import test_supervisor_lock as tsl

STRONG_MACHINE = {'TOOLKIT_MACHINE_RAM_GIB': '64', 'TOOLKIT_MACHINE_THREADS': '32'}   # closing sessions are on
HANDING_BACK = 'Ficha lista.\n\nCuando me confirmes sigo con el resto.'


def stamp(ago):
    return datetime.fromtimestamp(time.time() - ago, tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')


def moment(record):
    return datetime.strptime(record['timestamp'], '%Y-%m-%dT%H:%M:%S.%fZ').replace(tzinfo=timezone.utc).timestamp()


def message(kind, ago, content, **extra):
    return dict({'type': kind, 'timestamp': stamp(ago), 'message': {'role': kind, 'content': content}}, **extra)


def said(ago, text='Trabajando.', **extra):
    return message('assistant', ago, [{'type': 'text', 'text': text}], **extra)


def typed(ago, text='sigue'):
    return message('user', ago, text, origin={'kind': 'human'})


def called(ago, name='Bash', call='t'):
    return message('assistant', ago, [{'type': 'tool_use', 'name': name, 'id': call}])


def answered(ago, call='t'):
    return message('user', ago, [{'type': 'tool_result', 'tool_use_id': call}])


def limit_cut(ago):
    return said(ago, 'usage limit reached', isApiErrorMessage=True, error='rate_limit')


class WatchBase(tsl.TitlesBase):
    """A supervised project in files. `self.watch()` runs the watcher of the supervisor `local_sup`."""

    def setUp(self):
        super().setUp()
        self.cli_dir, self.transcripts = self.mkdir('cli'), self.mkdir('transcripts')
        self.heavy_text = os.path.join(self.tmp, 'heavy.txt')
        open(self.heavy_text, 'w').close()
        self.env.update(
            STRONG_MACHINE, SUPERVISOR_SESSIONS_DIR=self.cli_dir, SUPERVISOR_PROJECTS_DIR=self.transcripts,
            SUPERVISOR_CLOUD_TESTS='', SUPERVISOR_API_HOST='127.0.0.1', SUPERVISOR_API_PORT=self.listening_port(),
            SUPERVISOR_API_PROBE_GAP_S='0.05', SUPERVISOR_HEAVY_JOB=self.command('heavy', f'cat {self.heavy_text}'),
            SUPERVISOR_HANDOFF_GUARD=self.command(
                'handoff', 'grep -q "me confirmes" && printf "handoff\\tCuando me confirmes\\n" && exit 0; exit 1'))
        with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
            json.dump({'titles_sync': False}, fh)
        self.state = os.path.join(self.home, '.claude', 'supervisor')
        self.cli_process = subprocess.Popen(['sleep', '600'])   # the CLI of every session: alive and with nothing below it
        self.addCleanup(self.cli_process.wait)
        self.addCleanup(self.cli_process.kill)

    def command(self, name, body):
        path = os.path.join(self.tmp, 'fake-' + name)
        with open(path, 'w') as fh:
            fh.write(f'#!/bin/sh\n{body}\n')
        os.chmod(path, 0o755)
        return path

    def listening_port(self):
        """A local port that accepts: what the probe of the API finds, never the real one."""
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(('127.0.0.1', 0))
        listener.listen(16)
        self.addCleanup(listener.close)

        def drain():
            while True:
                try:
                    listener.accept()[0].close()
                except OSError:
                    return
        threading.Thread(target=drain, daemon=True).start()
        return str(listener.getsockname()[1])

    def session(self, sid, records=None, status='idle', age=None, live=True, **app):
        """A session of the project: its app record, its CLI record (when `live`) and its transcript, `age` s old (the
        age of its newest record by default)."""
        quiet_since = moment(records[-1]) if records else time.time()
        fields = dict({'permissionMode': 'bypassPermissions', 'completedTurns': 1,
                       'lastActivityAt': int(quiet_since * 1000)}, **app)
        self.record(sid, sid, **fields)
        path = os.path.join(self.cli_dir, sid + '.json')
        if live:
            with open(path, 'w') as fh:
                json.dump({'pid': self.cli_process.pid, 'cwd': self.repo_dir, 'hostSessionId': sid, 'sessionId': 'cli-' + sid,
                           'name': sid, 'status': status}, fh)
        elif os.path.exists(path):
            os.remove(path)
        if records is not None:
            self.transcript(self.folder(sid) + '.jsonl', records, age)

    def folder(self, sid):
        return os.path.join(self.transcripts, re.sub(r'[^A-Za-z0-9-]', '-', self.repo_dir), 'cli-' + sid)

    def subagent(self, sid, name, records, age=None):
        self.transcript(os.path.join(self.folder(sid), 'subagents', name + '.jsonl'), records, age)

    def transcript(self, path, records, age=None):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as fh:
            fh.writelines(json.dumps(r) + '\n' for r in records)
        when = moment(records[-1]) if age is None else time.time() - age
        os.utime(path, (when, when))

    def forget(self, sid):
        for path in glob.glob(os.path.join(self.app, '*', '*', sid + '.json')) + [os.path.join(self.cli_dir, sid + '.json')]:
            if os.path.exists(path):
                os.remove(path)

    def launcher(self):
        return [tsl.ENTRY]

    def start_wait(self, *extra, owner='local_sup', guard=False, timeout='1.5', hold=False):
        """The watcher, started; with `hold` it takes its first look and polls nothing until `self.release()`."""
        ready, self.held = os.path.join(self.tmp, 'ready'), os.path.join(self.tmp, 'hold')
        for path in (ready, self.held):
            if os.path.exists(path):
                os.remove(path)
        env = dict(self.env, SUPERVISOR_WAIT_READY=ready)
        if hold:
            open(self.held, 'w').close()
            env['SUPERVISOR_WAIT_HOLD'] = self.held
        args = ['wait', '--dir', self.repo_dir, '--interval', '0.2', '--timeout', timeout, '--all-idle-after', '0',
                *(['--owner', owner] if owner else []), *(['--guard'] if guard else []), *extra]
        proc = subprocess.Popen([sys.executable, *self.launcher(), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, env=env, cwd=self.tmp)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        limit = time.monotonic() + 40
        while hold and not os.path.exists(ready) and proc.poll() is None and time.monotonic() < limit:
            time.sleep(0.02)
        return proc

    def release(self):
        os.remove(self.held)

    def lines_of(self, proc, code=0):
        out, err = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, code, err)
        return out.splitlines()

    def watch(self, *extra, during=None, timeout=None, **how):
        """The lines of one wait. `during()` changes the world after its first look and before its first poll."""
        proc = self.start_wait(*extra, hold=during is not None, timeout=timeout or ('20' if during else '1.5'), **how)
        if during:
            during()
            self.release()
        return self.lines_of(proc)

    def journal(self):
        path = glob.glob(os.path.join(self.state, 'wakes', '*.jsonl'))
        if not path:
            return []
        with open(path[0]) as fh:
            return [json.loads(line) for line in fh]


class ChangesTest(WatchBase):
    """What happened to a session between the first look and a poll."""

    def test_every_change_of_one_poll_comes_in_one_wake_in_a_fixed_order(self):
        for name in ('crash', 'died', 'gone', 'person', 'state', 'still', 'turn'):
            self.session('local_' + name)

        def change():
            self.session('local_crash', queryCrashes=[{'at': 1}])
            self.session('local_died', live=False)
            self.forget('local_gone')
            self.session('local_new')
            self.session('local_other')
            self.session('local_person', interruptedAwaitingPerson=True)
            self.session('local_state', status='busy')
            self.session('local_turn', completedTurns=3)
        self.assertEqual(self.watch('--exclude', 'local_other', owner=None, during=change), [
            'NEW local_new', 'CRASH local_crash 0->1', 'GONE local_died', 'GONE local_gone', 'AWAITING local_person',
            'STATUS local_state idle->busy', 'TURN local_turn 1->3'])

    def test_a_guard_leaves_out_turns_and_states(self):
        self.session('local_a')
        self.assertEqual(self.watch(owner=None, guard=True, timeout='2', during=lambda: self.session(
            'local_a', status='busy', completedTurns=4)), ['TIMEOUT 2s'])

        def change():
            self.session('local_a', completedTurns=9)
            self.session('local_b')
        self.assertEqual(self.watch(owner=None, guard=True, during=change), ['NEW local_b'])

    def test_a_branch_that_moves_is_named(self):
        git = ['git', '-c', 'user.name=t', '-c', 'user.email=t@t']
        subprocess.run([*git, 'branch', 'work'], cwd=self.repo_dir, check=True, env=self.env)

        def move():
            subprocess.run([*git, 'commit', '-q', '--allow-empty', '-m', 'x'], cwd=self.repo_dir, check=True, env=self.env)
            subprocess.run([*git, 'branch', '-f', 'work'], cwd=self.repo_dir, check=True, env=self.env)
        got = self.watch('--refs', 'work', owner=None, during=move)
        self.assertEqual(len(got), 1)
        self.assertRegex(got[0], r'^REF work [0-9a-f]{8}->[0-9a-f]{8}$')

    def test_nothing_happens(self):
        self.session('local_a')
        self.assertEqual(self.watch(owner=None), ['TIMEOUT 1.5s'])

    def test_a_folder_that_is_no_repository_is_refused(self):
        r = self.run_cli('wait', '--dir', self.mkdir('plain'), '--timeout', '1')
        self.assertEqual((r.returncode, r.stdout), (2, ''))
        self.assertIn('NOT A GIT REPOSITORY', r.stderr)


class ConditionsTest(WatchBase):
    """A condition that begins while the watcher waits, for each of them."""

    def one(self, pattern, during, *extra, **how):
        got = self.watch(*extra, during=during, **how)
        self.assertEqual(len(got), 1, got)
        self.assertRegex(got[0], pattern)

    def test_a_dialog_nobody_answers(self):
        self.session('local_a', [typed(900), said(800)])
        self.session('local_b', [typed(900), said(800)])

        def ask():
            self.session('local_a', [typed(900), called(300, 'AskUserQuestion')])
            self.session('local_b', [typed(30), called(20, 'AskUserQuestion')])   # the developer is there
        self.one(r'^WAITING local_a AskUserQuestion \d+s$', ask, '--waiting-after', '10', '--away-after', '600', owner=None)

    def test_a_model_that_never_answers_a_result(self):
        for name in ('local_a', 'local_b'):
            self.session(name, [said(900)], status='busy')

        def stall():
            self.session('local_a', [called(900), answered(800)], status='busy')
            self.session('local_b', [called(900), answered(800)], status='busy')
            self.subagent('local_b', 'agent-1', [said(1)])   # its helper is alive
        self.one(r'^MODELSTALL local_a \d+s$', stall, owner=None)

    def test_a_mode_that_stops_at_every_permission(self):
        self.session('local_a')
        self.session('local_b')

        def change():
            self.session('local_a', permissionMode='acceptEdits')
            self.session('local_b', permissionMode='plan')
        self.one(r'^MODE local_a acceptEdits$', change, owner=None)

    def test_work_handed_back_in_prose(self):
        self.session('local_a', [typed(900), said(800)])
        self.one(r'^HANDOFF local_a «Cuando me confirmes»$',
                 lambda: self.session('local_a', [typed(900), said(5, HANDING_BACK)]), '--away-after', '600', owner=None)

    def test_a_session_that_stopped_is_idle_only_on_guard(self):
        self.session('local_a', [typed(900), said(5)])
        stop = lambda: self.session('local_a', [typed(900), said(700)])   # noqa: E731
        self.one(r'^IDLE local_a \d+s$', stop, '--away-after', '600', owner=None, guard=True)
        self.session('local_a', [typed(900), said(5)])
        self.assertEqual(self.watch('--away-after', '600', owner=None, during=stop, timeout='2'), ['TIMEOUT 2s'])

    def test_a_busy_session_that_writes_nothing(self):
        self.session('local_a', [said(1)], status='busy')
        self.one(r'^HUNG local_a idle_s=\d+$', lambda: self.session('local_a', [said(1300)], status='busy'), owner=None)

    def test_a_helper_of_the_supervisor_that_goes_quiet_in_the_middle(self):
        self.take_lock()
        self.session('local_sup', [said(10)])
        self.subagent('local_sup', 'agent-1', [said(2000)])
        self.one(r'^SUBAGENT_SILENT agent-1\.jsonl \d+s$',
                 lambda: self.subagent('local_sup', 'agent-1', [called(2000)]))

    def test_a_silent_session_is_told_once_also_when_it_was_silent_before(self):
        with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
            json.dump({'titles_sync': False, 'nowake_min': 10}, fh)
        self.session('local_a', [typed(1000), said(900)])
        got = self.watch(owner=None)
        self.assertEqual(len(got), 1, got)
        self.assertRegex(got[0], r'^NOWAKE local_a \d+s$')
        self.assertEqual(self.watch(owner=None), ['TIMEOUT 1.5s'])

    def test_a_quiet_project_is_told_once_per_threshold(self):
        self.session('local_a', [said(1)])
        got = self.watch('--all-idle-after', '1', owner=None, timeout='8')
        self.assertRegex('|'.join(got), r'^ALLIDLE \d+s$')
        self.session('local_a', [said(1)], status='busy')
        self.assertEqual(self.watch('--all-idle-after', '1', owner=None, timeout='2'), ['TIMEOUT 2s'])


class OwnerTest(WatchBase):
    """What only the watcher of the supervisor says."""

    def setUp(self):
        super().setUp()
        self.take_lock()
        self.session('local_sup', [said(10)])

    def guard(self, *extra, **how):
        return self.watch('--exclude', 'local_box', *extra, guard=True, **how)

    def test_sessions_cut_by_the_limit_before_the_wait_are_told_once_and_only_with_usage(self):
        self.session('local_a', [typed(900), limit_cut(300)])
        self.session('local_b', [typed(900), limit_cut(300)])
        self.env['SUPERVISOR_USAGE'] = 'no'
        self.assertEqual(self.guard(), ['TIMEOUT 1.5s'])
        self.env['SUPERVISOR_USAGE'] = 'yes'
        self.assertEqual([line.split(' ')[:2] for line in self.guard()], [['CUT', 'local_a'], ['CUT', 'local_b']])
        self.assertEqual(self.guard(), ['TIMEOUT 1.5s'])

    def test_a_session_that_said_it_can_be_closed_is_told_once(self):
        self.session('local_a', [typed(900), called(100), answered(90), said(60, 'Sí, puedes cerrar.')])
        self.assertEqual(self.watch('--exclude', 'local_box'), ['CLOSABLE local_a cierre-ok'])
        self.assertEqual(self.watch('--exclude', 'local_box'), ['TIMEOUT 1.5s'])

    def test_a_session_that_becomes_finished_wakes_a_guard_only(self):
        old = {'updatedAt': int((time.time() - 3 * 3600) * 1000)}
        records = [typed(4 * 3600), said(3 * 3600)]
        self.session('local_a', records, status='busy')
        finish = lambda: self.session('local_a', records, **old)   # noqa: E731
        self.assertIn('CLOSABLE local_a 3.0 h', self.guard('--hung-after', '99999', '--away-after', '0', during=finish))
        self.session('local_a', records, status='busy')
        got = self.watch('--exclude', 'local_box', '--hung-after', '99999', '--away-after', '0', during=finish, timeout='2')
        self.assertFalse([line for line in got if line.startswith('CLOSABLE')], got)

    def test_documented_work_wakes_a_guard_once(self):
        change = self.mkdir('demo/openspec/changes/next-thing')
        with open(os.path.join(change, 'tasks.md'), 'w') as fh:
            fh.write('# Tasks\n\n- [ ] 1. First thing to do\n')
        got = self.guard()
        self.assertEqual(len(got), 1, got)
        self.assertRegex(got[0], r'^BACKLOG \S*next-thing open=1 «')
        self.assertEqual(self.guard(), ['TIMEOUT 1.5s'])

    def test_a_big_registry_is_a_last_line_of_advice(self):
        registry = os.path.join(self.tmp, 'SUPERVISOR-demo.md')
        with open(registry, 'w') as fh:
            fh.write('x' * 500)
        self.run_cli('release', '--dir', self.repo_dir, '--session', 'local_sup')
        self.take_lock('--registry', registry)
        got = self.guard('--registry-max', '100')
        self.assertEqual((got[0], len(got)), ('TIMEOUT 1.5s', 2))
        self.assertTrue(got[1].startswith(f'REGISTRY_BIG {registry} 500 '), got)

    def test_the_journal_keeps_the_lines_of_each_wake(self):
        self.guard()
        self.session('local_a')
        self.guard(during=lambda: self.session('local_b'))
        self.assertEqual([(r['owner'], r['events']) for r in self.journal()],
                         [('local_sup', ['TIMEOUT 1.5s']), ('local_sup', ['NEW local_b'])])


class CloserTest(WatchBase):
    """`wait-closer`, the watcher of the closing session."""

    def wait_closer(self, session='local_closer', **env):
        r = self.run_cli('wait-closer', '--dir', self.repo_dir, '--session', session, '--timeout', '1', '--interval', '1',
                         env=env)
        return r.returncode, r.stdout.splitlines(), r.stderr

    def test_without_a_supervisor_there_is_nothing_to_wait_for(self):
        code, lines, _ = self.wait_closer()
        self.assertEqual((code, len(lines)), (0, 1))
        self.assertTrue(lines[0].startswith('NO LOCK'), lines)

    def test_only_the_registered_one_waits_and_only_where_there_are_closing_sessions(self):
        self.take_lock()
        code, lines, err = self.wait_closer('local_somebody')
        self.assertEqual((code, lines), (5, []))
        self.assertIn('NOT CLOSER', err)
        code, lines, _ = self.wait_closer(TOOLKIT_MACHINE_RAM_GIB='8')
        self.assertEqual(code, 0)
        self.assertTrue(lines[0].startswith('CLOSER OFF '), lines)

    def test_a_finished_session_is_told_once(self):
        self.take_lock()
        self.session('local_a', [typed(4 * 3600), said(3 * 3600)], lastActivityAt=int((time.time() - 3 * 3600) * 1000))
        code, lines, _ = self.wait_closer()
        self.assertEqual((code, len(lines)), (0, 1), lines)
        self.assertRegex(lines[0], r'^CLOSABLE local_a \S+ 3\.0 h \| local_a$')
        self.assertEqual(self.wait_closer()[:2], (0, ['TIMEOUT 1s']))


LIBRARY = os.path.join(os.path.dirname(tsl.ENTRY), 'lib')
BOOTSTRAP = """import runpy, sys
load = runpy.run_path({entry!r}, run_name='loaded')['_module']   # the package the command will run
census, conditions, machine_queue, providers = load('census'), load('conditions'), load('machine_queue'), load('providers')
detectors = load('detectors')
def break_detector(name, reached):
    real = detectors.Round.run
    def run(self, asked, detect, default=None):
        if asked == name:
            open(reached, 'w').close()
            detect = failing
        return real(self, asked, detect, default)
    detectors.Round.run = run
def failing(*args, **kwargs):
    raise {error}('words of a conversation')
calls = []
def failing_first(real):
    def census_of(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            failing()
        return real(*args, **kwargs)
    return census_of
def failing_later(real):
    def census_of(*args, **kwargs):
        calls.append(1)
        if len(calls) > 1:
            failing()
        return real(*args, **kwargs)
    return census_of
{patch}
sys.argv = [{entry!r}] + sys.argv[1:]
runpy.run_path({entry!r}, run_name='__main__')
"""


class FailureTest(WatchBase):
    """A detector that fails: the others are heard, and the failure is a line of its own."""

    patch, error = '', 'ValueError'

    def break_with(self, patch, error='ValueError'):
        self.patch, self.error = patch, error

    def launcher(self):
        if not self.patch:
            return [tsl.ENTRY]
        path = os.path.join(self.tmp, 'broken.py')
        with open(path, 'w') as fh:
            fh.write(BOOTSTRAP.format(entry=tsl.ENTRY, error=self.error, patch=self.patch))
        return [path]

    def log(self):
        with open(os.path.join(self.state, 'wait-errors.log')) as fh:
            return fh.read()

    def test_the_others_are_heard_and_the_failure_is_told_once(self):
        self.break_with('conditions.mode_line = failing')
        self.session('local_a')
        got = self.watch(owner=None, during=lambda: self.session('local_b'))
        self.assertEqual(got, ['NEW local_b', 'WATCHFAIL mode ValueError'])
        self.assertIn('Traceback', self.log())
        self.assertEqual(self.watch(owner=None), ['TIMEOUT 1.5s'])

    def test_a_call_to_exit_is_one_more_failure_also_on_guard(self):
        self.break_with('conditions.mode_line = failing', 'SystemExit')
        self.session('local_a')
        self.assertEqual(self.watch(owner=None, guard=True), ['WATCHFAIL mode SystemExit'])

    def test_one_condition_of_a_session_does_not_hide_another(self):
        self.break_with('conditions.stall_line = failing')
        self.session('local_a', [typed(900), said(800)])
        got = self.watch('--waiting-after', '10', '--away-after', '600', owner=None,
                         during=lambda: self.session('local_a', [typed(900), called(300, 'AskUserQuestion')]))
        self.assertTrue([line for line in got if line.startswith('WAITING local_a ')], got)
        self.assertIn('WATCHFAIL modelstall ValueError', got)

    def test_a_census_that_fails_first_invents_no_new_session(self):
        self.break_with('census.collect_sessions = failing_first(census.collect_sessions)')
        self.session('local_a')
        self.assertEqual(self.watch(owner=None, timeout='3'), ['WATCHFAIL census ValueError'])

    def test_a_census_that_fails_later_invents_no_missing_session(self):
        self.break_with('census.collect_sessions = failing_later(census.collect_sessions)')
        self.session('local_a')
        self.assertEqual(self.watch(owner=None, timeout='3'), ['WATCHFAIL census ValueError'])

    def test_a_line_of_another_detector_is_printed_and_named(self):
        self.break_with("conditions.mode_line = lambda sid, row: 'HUNG ' + sid if row['mode'] != 'bypassPermissions' else None")
        self.session('local_a')
        got = self.watch(owner=None, during=lambda: self.session('local_a', permissionMode='default'))
        self.assertEqual(got, ['HUNG local_a', 'WATCHFAIL mode Undeclared'])

    def test_a_secondary_question_that_fails_is_told_and_answers_nothing_queued(self):
        self.break_with('machine_queue.project_view = failing')
        with open(self.heavy_text, 'w') as fh:
            fh.write('{}')
        self.session('local_a', [said(1)])
        got = self.watch('--all-idle-after', '1', owner=None, timeout='8')
        self.assertRegex('|'.join(got), r'^ALLIDLE \d+s\|WATCHFAIL allidle ValueError$')


    def test_five_sessions_that_fail_the_same_way_are_one_line(self):
        self.break_with('conditions.mode_line = failing')
        for name in 'abcde':
            self.session('local_' + name)
        self.assertEqual(self.watch(owner=None, guard=True), ['WATCHFAIL mode ValueError'])

    def test_a_log_that_cannot_be_written_does_not_stop_the_line(self):
        self.break_with('conditions.mode_line = failing')
        self.session('local_a')
        os.makedirs(os.path.join(self.state, 'wait-errors.log'))
        self.assertEqual(self.watch(owner=None, guard=True), ['WATCHFAIL mode ValueError'])

    def test_a_questions_queue_that_raises_is_named_by_both_who_read_it(self):
        self.break_with('providers.ask_queue_module = failing')
        self.take_lock()
        self.session('local_sup', [said(10)])
        got = self.watch(guard=True)
        self.assertIn('WATCHFAIL askdue ValueError', got)
        self.assertIn('WATCHFAIL answered ValueError', got)

    def test_nothing_optional_installed_is_no_failure(self):
        nowhere = os.path.join(self.tmp, 'not-installed')
        self.env.update({name: nowhere for name in (
            'SUPERVISOR_HEAVY_JOB', 'SUPERVISOR_HANDOFF_GUARD', 'SUPERVISOR_CLOUD_TESTS', 'SUPERVISOR_ASK_QUEUE',
            'SUPERVISOR_FALLBACK_MODE', 'SUPERVISOR_PROJECT_PAUSE', 'SUPERVISOR_USAGE_WATCH')})
        self.take_lock()
        self.session('local_sup', [said(10)])
        self.session('local_a', [typed(900), said(800)])
        for guard in (False, True):
            got = self.watch(guard=guard)
            self.assertFalse([line for line in got if line.startswith('WATCHFAIL')], got)


class EveryDetectorTest(WatchBase):
    """Each row of the table broken in turn: the others are heard, and the broken one is named."""

    # `clock` writes TIMEOUT itself: there is nothing to run by itself
    NOT_REACHED = {'clock'}

    def launcher(self):
        path = os.path.join(self.tmp, 'broken.py')
        with open(path, 'w') as fh:
            fh.write(BOOTSTRAP.format(entry=tsl.ENTRY, error='ValueError',
                                      patch=f'break_detector({self.name!r}, {self.reached!r})'))
        return [path]

    def test_one_broken_detector_leaves_the_others_heard(self):
        sys.path.insert(0, LIBRARY)
        self.addCleanup(sys.path.remove, LIBRARY)
        from supervisor import signals
        self.take_lock()
        self.session('local_sup', [said(10)])
        self.session('local_w', [typed(900), called(800, 'AskUserQuestion')], permissionMode='default')
        self.session('local_h', [typed(900), said(800, HANDING_BACK)])
        self.session('local_i', [typed(900), said(800)])
        missed = set()
        for self.name in signals.DETECTORS:
            with self.subTest(self.name):
                shutil.rmtree(os.path.join(self.state, 'announced'), ignore_errors=True)
                self.reached = os.path.join(self.tmp, 'reached-' + self.name)
                got = self.watch('--waiting-after', '10', '--away-after', '600', '--beat-every', '0',
                                 guard=self.name in ('backlog', 'idle'))
                if not os.path.exists(self.reached):
                    missed.add(self.name)
                    continue
                self.assertIn(f'WATCHFAIL {self.name} ValueError', got)
                if self.name != 'census':
                    heard = 'WAITING local_w ' if self.name == 'mode' else 'MODE local_w'
                    self.assertTrue([line for line in got if line.startswith(heard)], got)
        self.assertEqual(missed, self.NOT_REACHED)


class NotPrintedTest(tsl.unittest.TestCase):
    def test_a_line_filtered_on_guard_is_not_told(self):
        sys.path.insert(0, LIBRARY)
        self.addCleanup(sys.path.remove, LIBRARY)
        from supervisor import detectors, signals, told
        saved = []

        def saying(line):
            def detect():
                told.after(lambda: saved.append(line))
                return [line]
            return detect
        woken, filtered = 'CUT local_a', 'TURN local_b'
        self.assertIn(woken.split()[0], signals.GUARD_EVENTS)
        self.assertNotIn(filtered.split()[0], signals.GUARD_EVENTS)
        with mock.patch.dict(signals.DETECTORS, {'made_up': ('TURN',)}), \
                mock.patch.object(told, 'standing_path', lambda key: os.devnull):
            rnd = detectors.Round('demo')
            rnd.add('cuts', saying(woken))
            rnd.add('made_up', saying(filtered))
            events = rnd.finish()
            rnd.printed([e for e in events if e.split()[0] in signals.GUARD_EVENTS])
        self.assertEqual(saved, [woken])


class QuietProjectTest(WatchBase):
    def test_two_re_arms_before_the_threshold_do_not_restart_the_quiet_time(self):
        self.session('local_a', [typed(1000), said(900)])
        started = time.monotonic()
        for _ in range(2):
            self.assertEqual(self.watch('--all-idle-after', '6', owner=None), ['TIMEOUT 1.5s'])
        got = self.watch('--all-idle-after', '6', owner=None, timeout='20')
        self.assertRegex('|'.join(got), r'^ALLIDLE \d+s$')
        self.assertLess(time.monotonic() - started, 12)


class SignalTableTest(tsl.unittest.TestCase):
    def test_every_signal_has_one_detector(self):
        sys.path.insert(0, LIBRARY)
        self.addCleanup(sys.path.remove, LIBRARY)
        from supervisor import signals
        decided = [signal for names in signals.DETECTORS.values() for signal in names]
        self.assertEqual(len(decided), len(set(decided)))
        self.assertEqual(set(signals.SIGNALS), set(decided) | set(signals.OTHER_SIGNALS))
        self.assertFalse(set(decided) & set(signals.OTHER_SIGNALS))
        self.assertLessEqual(set(signals.GUARD_EVENTS), set(decided))


class ToldTest(WatchBase):
    """Told means printed: what is remembered is saved after its line is out."""

    def setUp(self):
        super().setUp()
        self.session('local_a', [typed(1000), said(900)])
        with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
            json.dump({'titles_sync': False, 'nowake_min': 10}, fh)

    def told(self):
        return glob.glob(os.path.join(self.state, 'announced', '*.nowake.json'))

    def unread(self, proc):
        """Run a wait nobody reads."""
        proc.stdout.close()
        self.release()
        proc.wait(timeout=60)
        err = proc.stderr.read()
        proc.stderr.close()
        self.assertEqual(proc.returncode, 1, err)

    def test_a_line_that_nobody_reads_is_not_told_and_comes_again(self):
        self.unread(self.start_wait(owner=None, hold=True, timeout='20'))
        self.assertEqual(self.told(), [])
        self.assertRegex('|'.join(self.watch(owner=None)), r'^NOWAKE local_a \d+s$')
        self.assertEqual(len(self.told()), 1)

    def test_the_closing_watcher_tells_again_what_nobody_read(self):
        self.take_lock()
        self.session('local_done', [typed(4 * 3600), said(3 * 3600)], lastActivityAt=int((time.time() - 3 * 3600) * 1000))
        args = ['wait-closer', '--session', 'local_closer', '--dir', self.repo_dir, '--timeout', '5']
        proc = subprocess.Popen([sys.executable, tsl.ENTRY, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, env=self.env, cwd=self.tmp)
        proc.stdout.close()
        proc.wait(timeout=60)
        proc.stderr.close()
        self.assertEqual(proc.returncode, 1)
        again = self.run_cli(*args).stdout
        self.assertIn('local_done', again)

    def unwritable(self):
        announced = os.path.join(self.state, 'announced')
        os.makedirs(announced, exist_ok=True)
        os.chmod(announced, 0o500)
        self.addCleanup(os.chmod, announced, 0o700)

    def test_a_memory_that_cannot_be_written_puts_off_the_first_poll_and_still_prints(self):
        self.unwritable()
        self.env['SUPERVISOR_UNWRITABLE_DELAY_S'] = '3'
        started = time.monotonic()
        got = self.watch(owner=None, timeout='30')
        self.assertGreaterEqual(time.monotonic() - started, 3)
        self.assertTrue([line for line in got if line.startswith('NOWAKE local_a ')], got)
        self.assertIn('WATCHFAIL runner PermissionError', got)

    def test_with_a_shorter_timeout_it_prints_instead_of_timing_out(self):
        self.unwritable()
        got = self.watch(owner=None, timeout='1.5')
        self.assertTrue([line for line in got if line.startswith('NOWAKE local_a ')], got)
        self.assertNotIn('TIMEOUT 1.5s', got)


class GuardMemoryTest(tsl.unittest.TestCase):
    def test_a_detector_with_a_memory_does_not_mix_what_wakes_a_guard_with_what_does_not(self):
        sys.path.insert(0, LIBRARY)
        self.addCleanup(sys.path.remove, LIBRARY)
        from supervisor import signals
        for name in ('allidle', 'cloud', 'cuts', 'nowake', 'machine_queue', 'recycle', 'closable', 'stalls', 'rc',
                     'reportdue', 'waits', 'backlog', 'askdue', 'unshown', 'actions', 'answered', 'fallback'):
            woken = {signal in signals.GUARD_EVENTS for signal in signals.DETECTORS[name]}
            self.assertEqual(len(woken), 1, name)


class StandingTest(WatchBase):
    """A condition that lasts: told when first seen, also if it was there before the wait, and not at every re-arm."""

    def setUp(self):
        super().setUp()
        self.take_lock()
        self.session('local_sup', [said(10)])

    def guard(self, owner='local_sup'):
        got = self.watch('--exclude', 'local_box', '--exclude', 'local_sup', '--waiting-after', '10', '--away-after', '600',
                         '--hung-after', '99999', '--model-stall-after', '600', owner=owner, guard=True)
        return sorted(line.split(' ')[0] + ' ' + line.split(' ')[1] for line in got
                      if line.split(' ')[0] in ('WAITING', 'MODELSTALL', 'HANDOFF', 'IDLE', 'MODE'))

    def five(self):
        self.session('local_w', [typed(900), called(800, 'AskUserQuestion')])
        self.session('local_m', [called(900), answered(800)], status='busy')
        self.session('local_h', [typed(900), said(800, HANDING_BACK)])
        self.session('local_i', [typed(900), said(800)])
        self.session('local_o', [typed(100), said(90)], permissionMode='default')

    FIVE = ['HANDOFF local_h', 'IDLE local_i', 'MODE local_o', 'MODELSTALL local_m', 'WAITING local_w']

    def aged(self, minutes):
        """Every mark as if it had been made `minutes` ago."""
        path = glob.glob(os.path.join(self.state, 'announced', '*.standing.json'))[0]
        with open(path) as fh:
            marks = json.load(fh)
        with open(path, 'w') as fh:
            json.dump({mark: time.time() - minutes * 60 for mark in marks}, fh)

    def hold(self, sid):
        r = self.run_cli('hold', '--target', sid, '--dir', self.repo_dir, '--session', 'local_sup', '--reason', 'on purpose')
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_each_of_the_five_is_told_though_it_was_there_before_the_wait(self):
        self.five()
        self.assertEqual(self.guard(), self.FIVE)
        for _ in range(3):
            self.assertEqual(self.guard(), [])

    def test_another_supervisor_is_told_again(self):
        self.five()
        self.guard()
        self.assertEqual(self.guard(owner='local_next'), self.FIVE)

    def test_after_two_hours_the_three_that_are_faults_come_back_together(self):
        self.five()
        self.guard()
        self.aged(121)
        self.assertEqual(self.guard(), ['HANDOFF local_h', 'MODELSTALL local_m', 'WAITING local_w'])

    def test_a_new_episode_does_not_wait(self):
        self.session('local_w', [typed(900), called(800, 'AskUserQuestion')])
        self.assertEqual(self.guard(), ['WAITING local_w'])
        self.session('local_w', [typed(900), called(700, 'AskUserQuestion')])
        self.assertEqual(self.guard(), ['WAITING local_w'])

    def test_a_mode_seen_good_and_lost_again_is_told_again(self):
        records = [typed(100), said(90)]
        for mode, told in (('default', ['MODE local_o']), ('default', []), ('bypassPermissions', []),
                           ('default', ['MODE local_o'])):
            self.session('local_o', records, permissionMode=mode)
            self.assertEqual(self.guard(), told, mode)

    def test_a_record_without_a_time_is_one_episode(self):
        record = called(800, 'AskUserQuestion')
        del record['timestamp']
        self.session('local_w', age=800)
        self.transcript(self.folder('local_w') + '.jsonl', [record], age=800)
        self.assertEqual(self.guard(), ['WAITING local_w'])
        self.assertEqual(self.guard(), [])

    def test_what_is_held_is_told_once(self):
        for name in ('local_h', 'local_k'):
            self.session(name, [typed(900), said(800, HANDING_BACK)])
        self.hold('local_h')
        self.assertEqual(self.guard(), ['HANDOFF local_h', 'HANDOFF local_k'])
        for minutes in (121, 49 * 60):
            self.aged(minutes)
            self.assertEqual(self.guard(), ['HANDOFF local_k'], minutes)


class OneClockTest(tsl.unittest.TestCase):
    def test_conditions_told_at_different_minutes_share_the_wakes_of_their_repetitions(self):
        sys.path.insert(0, LIBRARY)
        self.addCleanup(sys.path.remove, LIBRARY)
        from supervisor import standing
        marks, began, wakes = {}, {'a': 0, 'b': 40, 'c': 80}, []
        for minute in range(6 * 60 + 1):
            items = [(name, standing.GROUP_S, False) for name, start in began.items() if minute >= start]
            chosen = standing.due(marks, items, minute * 60)
            if any(name in marks for name in chosen):
                wakes.append((minute, chosen))
            marks.update(dict.fromkeys(chosen, minute * 60))
        self.assertEqual(wakes, [(120, ['a', 'b', 'c']), (240, ['a', 'b', 'c']), (360, ['a', 'b', 'c'])])


class UnwritableTest(WatchBase):
    """The whole state folder refuses every write, as a disk mounted read-only does."""

    def setUp(self):
        super().setUp()
        self.take_lock()
        self.session('local_sup', [said(10)])

    def seal(self):
        paths = [self.state] + [os.path.join(top, name) for top, dirs, files in os.walk(self.state) for name in dirs + files]
        for path in paths:
            mode = os.stat(path).st_mode
            os.chmod(path, mode & ~0o222)
            self.addCleanup(os.chmod, path, mode)

    def guard(self, timeout='1.5'):
        return self.watch('--exclude', 'local_box', '--waiting-after', '10', '--away-after', '600', guard=True,
                          timeout=timeout)

    def test_a_timeout_over_the_delay_prints_after_the_delay_and_names_the_failure(self):
        self.session('local_w', [typed(900), called(800, 'AskUserQuestion')])
        self.seal()
        self.env['SUPERVISOR_UNWRITABLE_DELAY_S'] = '3'
        started = time.monotonic()
        got = self.guard(timeout='30')
        self.assertGreaterEqual(time.monotonic() - started, 3)
        self.assertLess(time.monotonic() - started, 25)
        self.assertTrue([line for line in got if line.startswith('WAITING local_w ')], got)
        self.assertIn('WATCHFAIL runner PermissionError', got)

    def test_a_timeout_under_the_delay_prints_instead_of_timing_out(self):
        self.session('local_w', [typed(900), called(800, 'AskUserQuestion')])
        self.seal()
        got = self.guard()
        self.assertTrue([line for line in got if line.startswith('WAITING local_w ')], got)
        self.assertNotIn('TIMEOUT 1.5s', got)

    def test_a_session_cut_by_the_limit_is_still_told(self):
        self.session('local_a', [typed(900), limit_cut(300)])
        self.env['SUPERVISOR_USAGE'] = 'yes'
        self.seal()
        got = self.guard()
        self.assertTrue([line for line in got if line.startswith('CUT local_a ')], got)


class FailedSaveTest(WatchBase):
    """The memory stops being writable between the start of the wait and the print."""

    def test_the_line_is_out_the_exit_is_clean_and_the_failure_is_written_down(self):
        self.take_lock()
        self.session('local_sup', [said(10)])
        self.session('local_w', [typed(900), said(800)])
        announced = os.path.join(self.state, 'announced')

        def seal():
            os.makedirs(announced, exist_ok=True)
            os.chmod(announced, 0o500)
            self.addCleanup(os.chmod, announced, 0o700)
            self.session('local_w', [typed(900), called(800, 'AskUserQuestion')])
        got = self.watch('--exclude', 'local_box', '--waiting-after', '10', '--away-after', '600', during=seal)
        self.assertTrue([line for line in got if line.startswith('WAITING local_w ')], got)
        with open(os.path.join(self.state, 'wait-errors.log')) as fh:
            self.assertIn('could not be saved', fh.read())


class ReserveRunTest(WatchBase):
    """A reserve run that ended during an episode: told only when its line is out, unless the gate would hold it."""

    patch = ''

    def launcher(self):
        if not self.patch:
            return [tsl.ENTRY]
        path = os.path.join(self.tmp, 'broken.py')
        with open(path, 'w') as fh:
            fh.write(BOOTSTRAP.format(entry=tsl.ENTRY, error='ValueError', patch=self.patch))
        return [path]

    def setUp(self):
        super().setUp()
        self.take_lock()
        self.session('local_sup', [said(10)])
        self.reserve = self.mkdir('fallback')
        self.env.update(SUPERVISOR_FALLBACK_MODE=self.command('fallback-mode', 'exit 0'), FALLBACK_MODE_HOME=self.reserve)
        self.write('state.json', {'mode': 'fallback', 'episode': 4, 'written_at': time.time()})
        self.assertTrue(self.watch()[0].startswith('FALLBACK 4 '))
        run = self.mkdir('fallback/runs/r1')
        self.write(os.path.join(run, 'run.json'), {'project': self.repo_dir, 'episode': 4, 'status': 'done',
                                                   'ended_at': time.time()})

    def write(self, name, data):
        with open(os.path.join(self.reserve, name), 'w') as fh:
            json.dump(data, fh)

    def delivered(self):
        path = glob.glob(os.path.join(self.state, 'fallback', '*.json'))[0]
        with open(path) as fh:
            return json.load(fh)['delivered']

    def test_a_run_that_nobody_reads_about_is_not_delivered_and_comes_again(self):
        journal = len(self.journal())
        proc = self.start_wait()
        proc.stdout.close()
        proc.wait(timeout=60)
        err = proc.stderr.read()
        proc.stderr.close()
        self.assertEqual(proc.returncode, 1, err)
        self.assertEqual(self.delivered(), {})
        self.assertEqual(len(self.journal()), journal)
        self.assertEqual(self.watch(), ['FALLBACK_RUN r1 done'])
        self.assertEqual(list(self.delivered()), ['r1'])

    def test_a_line_the_gate_would_hold_is_delivered_without_printing_and_the_wait_goes_on(self):
        self.patch = 'providers.gate_would_hold = lambda ids, episode, line, since=None: True'
        proc = self.start_wait()
        limit = time.monotonic() + 40
        while not self.delivered() and proc.poll() is None and time.monotonic() < limit:
            time.sleep(0.05)
        self.assertEqual(list(self.delivered()), ['r1'])
        self.assertIsNone(proc.poll())
        proc.kill()
        self.assertEqual(proc.communicate(timeout=60)[0], '')
