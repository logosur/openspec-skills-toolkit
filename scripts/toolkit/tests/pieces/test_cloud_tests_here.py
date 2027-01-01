"""Tests of the suites that `cloud-tests` runs on this machine (change route-by-capacity): when the cloud does not take a
run now, its recipe says how it runs here (`here`) and heavy-job admits it at once.

The jobs are real: the repository's own heavy-job, detached with plain setsid, over throwaway state directories and a
throwaway repository. The cloud is a run written in the ledger (the runner is busy with it) and a fake `claude`. The suite is
a script that obeys files of a control directory outside the checkout: `hold` keeps it running, `exit` is its exit code,
`extra` is sourced.
"""
import contextlib
import fcntl
import io
import json
import os
import signal
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.tests.pieces.test_cloud_tests import HEAVY_JOB, SCRIPT, BuildBase
from scripts.toolkit.tests.pieces._tied import tied_popen

UNIT = 'bash unit.sh'
SUITE = '''#!/bin/bash
echo "$HEAVY_JOB_ID $PWD" >> "%(ctl)s/starts"
env > "%(ctl)s/env"
echo "suite says hello"
while [ -e "%(ctl)s/hold" ]; do sleep 0.05; done
[ -e "%(ctl)s/extra" ] && . "%(ctl)s/extra"
echo "3 passed"
exit "$(cat "%(ctl)s/exit" 2>/dev/null || echo 0)"
'''


class HereBase(BuildBase):
    RECIPE = {'suites': {'unit': {'command': UNIT, 'here': UNIT, 'timeout_min': 5}, 'plain': {'command': 'make plain'}}}

    def setUp(self):
        super().setUp()
        self.ctl = self.mkdir('ctl')
        none = os.path.join(self.tmp, 'none')
        self.env.update(HEAVY_JOB_DETACH_LAUNCHER='setsid', HEAVY_JOB_DETACHED_DIR=self.mkdir('detached'),
                        HEAVY_JOB_HISTORY=os.path.join(self.tmp, 'history.jsonl'), HEAVY_JOB_SHORT_SLOTS='0',
                        HEAVY_JOB_IO_PRESSURE=none, HEAVY_JOB_CPU_PRESSURE=none, HEAVY_JOB_DISK_FAKE=none,
                        CLOUD_TESTS_HERE_START_S='20')
        os.environ.update(self.env)
        self.write_config({'here': 'when-queued'})
        with open(os.path.join(self.proj, 'unit.sh'), 'w') as f:
            f.write(SUITE % {'ctl': self.ctl})
        self.push_recipe(self.RECIPE)
        self.addCleanup(self.stop_everything)
        self.held = []

    def stop_everything(self):
        self.release()
        for child in self.held:
            child.terminate()
            child.wait(timeout=20)
        for job in os.listdir(self.env['HEAVY_JOB_DETACHED_DIR']):
            if self.job_state(job) in ('queued', 'running'):
                subprocess.run([sys.executable, HEAVY_JOB, 'stop', job], env=self.env, capture_output=True, timeout=30)
        self.until(lambda: not [j for j in os.listdir(self.env['HEAVY_JOB_DETACHED_DIR'])
                                if self.job_state(j) in ('queued', 'running')], 'the jobs to end')

    # ---- the control directory of the suite
    def put(self, name, text=''):
        with open(os.path.join(self.ctl, name), 'w') as f:
            f.write(text)

    def hold(self):
        self.put('hold')

    def release(self):
        with contextlib.suppress(OSError):
            os.unlink(os.path.join(self.ctl, 'hold'))

    def starts(self):
        try:
            with open(os.path.join(self.ctl, 'starts')) as f:
                return f.read().splitlines()
        except OSError:
            return []

    def suite_env(self):
        with open(os.path.join(self.ctl, 'env')) as f:
            return dict(line.rstrip('\n').split('=', 1) for line in f if '=' in line)

    # ---- heavy-job
    def job_state(self, job):
        return self.module().heavy_job_module().detached_state(job)[0]

    def jobs(self):
        return sorted(os.listdir(self.env['HEAVY_JOB_DETACHED_DIR']))

    def hj_status(self):
        p = subprocess.run([sys.executable, HEAVY_JOB, 'status', '--json'], env=self.env, capture_output=True, text=True,
                           timeout=60, cwd=self.tmp)
        return json.loads(p.stdout)

    def take_slot(self):
        """A heavy job of somebody else that holds a slot (or waits for one) until the test ends it."""
        child = subprocess.Popen([sys.executable, HEAVY_JOB, 'run', '--kind', 'test', '--label', 'other', '--', 'sleep', '120'],
                                 env=self.env, cwd=self.tmp, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.held.append(child)
        return child

    def set_slots(self, n):
        self.env['HEAVY_JOB_SLOTS'] = os.environ['HEAVY_JOB_SLOTS'] = str(n)

    def slots_held(self):
        return sum(1 for s in self.hj_status()['slots'] if s['held'])

    # ---- cloud-tests
    def until(self, condition, what, timeout=20):
        end = time.time() + timeout
        while time.time() < end:
            value = condition()
            if value:
                return value
            time.sleep(0.05)
        self.fail(f'timed out waiting for {what}')

    def busy_runner(self, rid='20270101-000000-c10d'):
        """A run of another suite in the cloud: the runner takes nothing else until it ends."""
        now = time.time()
        self.put_run(rid, state='sent', session='session_R1', suite='plain', command='make plain', kind=None, target=None,
                     platform=None, artifacts=None, max_mb=None, result=None, finished=None, created=now, queued_at=now,
                     dispatched=now, deadline=now + 3600, local_match=['make plain'])
        data = self.read_ledger()
        data['runner'] = {'session': 'session_R1', 'created': now, 'runs': 1, 'last_used': now}
        self.write(data)
        return rid

    def write(self, data):
        with open(self.ledger_path(), 'w') as f:
            json.dump(data, f)

    def change_run(self, rid, **fields):
        """Edits a run under the ledger's own lock."""
        mod = self.module()
        with mod.ledger(mod.Project(self.proj)) as data:
            data['runs'][rid].update(fields)

    def change_ledger(self, edit):
        mod = self.module()
        with mod.ledger(mod.Project(self.proj)) as data:
            edit(data)

    def entry(self, rid):
        return self.read_ledger()['runs'][rid]

    def request(self, *args, suite='unit', **kw):
        return self.cli('request', *(['--suite', suite] if suite else []), *args, cwd=kw.pop('cwd', self.proj), **kw)

    def run_of(self, p, word):
        for line in p.stdout.splitlines():
            if line.startswith(word + ' '):
                return line.split()[1]
        self.fail(f'no {word} line (exit {p.returncode}):\n{p.stdout}\n{p.stderr}')

    def here(self, *args, **kw):
        """A request that starts on this machine."""
        p = self.request(*args, **kw)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return self.run_of(p, 'HERE')

    def queued(self, *args, **kw):
        p = self.request(*args, **kw)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return self.run_of(p, 'QUEUED'), p.stdout

    def wait(self, *rids, timeout='30'):
        return self.cli('wait', *rids, '--timeout', timeout, '--interval', '1', cwd=self.proj)

    def settle(self, **env):
        mod = self.module(**env)
        proj = mod.Project(self.proj)
        with mod.ledger(proj) as data:
            mod.settle(proj, data, time.time(), limit=mod.account_limit(time.time()))

    def pump_pass(self, **env):
        """One pass of the pump: what it starts here, or None."""
        mod = self.module(**env)
        return mod.start_oldest_here(mod.Project(self.proj))

    def ended(self, rid):
        return self.until(lambda: self.entry(rid)['state'] != 'sent' and self.entry(rid), f'{rid} to leave this machine')

    def assertNothingStarted(self):
        self.assertEqual(self.starts(), [])
        self.assertEqual(self.jobs(), [])


class RecipeTest(HereBase):
    """LR1, LR14: what the recipe may say, and what a wrong one does."""

    def test_no_key_no_change(self):
        self.push_recipe({'suites': {'unit': {'command': UNIT}}})
        self.busy_runner()
        _, out = self.queued()
        self.assertIn('the recipe has no `here` for `unit`', out)
        self.assertNothingStarted()

    def test_a_command_that_is_not_the_suite(self):
        self.push_recipe({'suites': {'unit': {'command': UNIT, 'here': 'make other'}}})
        self.busy_runner()
        _, out = self.queued()
        line = [l for l in out.splitlines() if l.startswith('HERE_IGNORED ')]
        self.assertEqual(len(line), 1, out)
        self.assertIn('unit', line[0])
        self.assertIn('not one of the commands', line[0])
        self.assertNothingStarted()

    def test_wrong_shapes_say_what_is_wrong(self):
        mod = self.module()
        good = {'command': UNIT, 'here': {'command': UNIT, 'timeout_min': 3, 'need_memory': 20}}
        spec, wrong = mod.here_declared(good)
        self.assertEqual((spec['commands'], spec['timeout_min'], spec['need_memory'], wrong), ([UNIT], 3, 20, ''))
        for here, part in ((True, 'must be a command'), ('', 'must be a command'), ([UNIT], 'must be a command'),
                           ({'timeout_min': 3}, 'must be a command'), ({'command': UNIT, 'first': True}, 'unknown key(s) in `here`: first'),
                           ({'command': UNIT, 'timeout_min': 0}, '`here.timeout_min`'),
                           ({'command': UNIT, 'timeout_min': True}, '`here.timeout_min`'),
                           ({'command': UNIT, 'timeout_min': 2.5}, '`here.timeout_min`'),
                           ({'command': UNIT, 'need_memory': 100}, '`here.need_memory`'),
                           ({'command': UNIT, 'need_memory': '20'}, '`here.need_memory`')):
            with self.subTest(here=here):
                spec, wrong = mod.here_declared({'command': UNIT, 'here': here})
                self.assertIsNone(spec)
                self.assertIn(part, wrong)

    def test_here_may_be_a_local_command(self):
        self.push_recipe({'suites': {'unit': {'command': 'make cloud-unit', 'local_commands': [UNIT], 'here': UNIT}}})
        self.busy_runner()
        self.ended(self.here())
        self.assertEqual(len(self.starts()), 1)

    def test_an_app_build_an_emulator_or_a_render_never_runs_here(self):
        for command, why in (('./gradlew assembleRelease', 'builds an app'), ('emulator -avd x', 'starts an emulator'),
                             ('npx remotion render Main out.mp4', 'renders video'),
                             ('heavy-job run -- ./gradlew assembleRelease', 'builds an app')):
            with self.subTest(command=command):
                kind, never = self.module().judge_here([command], self.proj)
                self.assertIsNone(kind)
                self.assertIn(why, never)
        self.assertIn('builds an app', self.module().judge_here([UNIT, './gradlew assembleRelease'], self.proj)[1])   # one step is enough
        self.push_recipe({'suites': {'unit': {'command': './gradlew assembleRelease', 'here': './gradlew assembleRelease'}}})
        self.busy_runner()
        _, out = self.queued()
        self.assertIn('builds an app', out)
        self.assertNothingStarted()

    def test_the_job_has_the_kind_of_the_classifier(self):
        mod = self.module()
        self.assertEqual(mod.judge_here(['pytest'], self.proj), ('tests', ''))
        self.assertEqual(mod.judge_here([UNIT], self.proj), ('test', ''))
        self.assertEqual(mod.judge_here(['pytest', 'whisper a.wav'], self.proj), ('ml', ''))


class RequestTest(HereBase):
    """LR2, LR15, LR16: the same request starts it."""

    def test_busy_runner_and_a_free_machine(self):
        self.busy_runner()
        p = self.request()
        rid = self.run_of(p, 'HERE')
        self.assertEqual(p.returncode, 0)
        self.assertIn(f'checkout={self.proj} ', p.stdout)
        self.assertIn('the result is void', p.stdout)
        w = self.wait(rid)
        self.assertEqual(w.returncode, 0, w.stdout + w.stderr)
        self.assertIn(f'DONE {rid} exit=0 source=local', w.stdout)
        self.assertEqual([line.split(' ', 1)[1] for line in self.starts()], [self.proj])
        e = self.entry(rid)
        self.assertEqual((e['state'], e['where'], e['result']['source'], e['result']['where']), ('local', 'here', 'local', 'here'))
        self.assertEqual(e['result']['summary'], '3 passed')
        self.assertNotIn('env', e['here'])
        self.assertEqual(self.requests(), [])

    def test_account_out_of_usage(self):
        rid = self.here(env={'CLOUD_TESTS_LIMIT': str(int(time.time()) + 7200)})
        self.assertEqual(self.ended(rid)['state'], 'local')
        self.assertEqual(self.requests(), [])

    def test_the_cloud_cannot_start(self):
        fail = {'FAKE_CLAUDE_MODE': 'launch-fail'}
        self.assertEqual(self.ended(self.here(env=fail))['state'], 'local')
        p = self.request(suite='plain', env=fail)
        self.assertEqual(p.returncode, 5, p.stdout)
        self.assertIn('LAUNCH_FAILED', p.stdout)

    def test_the_cloud_cannot_start_and_there_is_no_room(self):
        self.take_slot()
        self.until(lambda: self.slots_held() == 1, 'the slot to be taken')
        p = self.request(env={'FAKE_CLAUDE_MODE': 'launch-fail'})
        self.assertEqual(p.returncode, 5, p.stdout)
        self.assertIn('LAUNCH_FAILED', p.stdout)
        self.assertEqual(self.read_ledger()['runs'], {})
        self.assertNothingStarted()

    def test_free_runner_goes_to_the_cloud(self):
        p = self.request()
        rid = self.run_of(p, 'SENT')
        self.assertEqual([r['run'] for r in self.requests()], [rid])
        self.assertNothingStarted()

    def test_the_checkout_has_other_code(self):
        self.busy_runner()
        with open(os.path.join(self.proj, 'a.txt'), 'a') as f:
            f.write('not committed\n')
        _, out = self.queued()
        self.assertIn('the checkout is not at the requested commit: a.txt', out)
        self.assertNothingStarted()

    def test_a_red_is_told_and_not_reused(self):
        self.busy_runner()
        self.put('exit', '1')
        rid = self.here()
        w = self.wait(rid)
        self.assertEqual(w.returncode, 0, w.stdout)
        line = [l for l in w.stdout.splitlines() if l.startswith(f'DONE {rid} ')][0]
        self.assertIn('exit=1 source=local', line)
        log = line.rsplit('log=', 1)[1].split()[0]
        with open(log) as f:
            self.assertIn('suite says hello', f.read())
        self.assertEqual(self.requests(), [])
        again, out = self.queued()
        self.assertNotEqual(again, rid)
        self.assertIn('this code was red on this machine', out)
        self.assertIsNone(self.pump_pass())
        self.assertEqual(len(self.starts()), 1)

    def test_newer_code_replaces_the_run_here(self):
        self.busy_runner()
        self.hold()
        first = self.here()
        job = self.entry(first)['job']
        self.until(lambda: len(self.starts()) == 1, 'the first suite to start')
        self.new_commit('newer')
        second = self.here()
        self.assertEqual((self.entry(first)['state'], self.entry(first)['superseded_by']), ('superseded', second))
        self.assertIn(self.job_state(job), ('finished', 'dead'))
        self.release()
        w = self.wait(first)
        self.assertEqual(w.returncode, 0, w.stdout)
        self.assertIn(f'DONE {second} exit=0', w.stdout)

    def test_an_affected_run_runs_its_steps_without_the_setup(self):
        setup = os.path.join(self.ctl, 'setup-ran')
        self.push_recipe({'suites': {'full': {'command': 'make full'}}, 'affected': {
            'here': True, 'setup': f'touch {setup}', 'tests': ['*_case.sh'], 'run': 'bash unit.sh {tests}',
            'map': [{'paths': ['a.txt'], 'tests': ['one_case.sh']}]}})
        self.git('checkout', '-qb', 'work', cwd=self.proj)
        with open(os.path.join(self.proj, 'one_case.sh'), 'w') as f:
            f.write('true\n')
        self.git('add', '-A', cwd=self.proj)
        self.git('commit', '-qm', 'case', cwd=self.proj)
        self.new_commit('b', push=False)
        self.git('push', '-q', 'origin', 'work', cwd=self.proj)
        self.busy_runner()
        rid = self.here('--affected', '--base', 'main', suite=None)
        self.assertEqual(self.ended(rid)['state'], 'local')
        self.assertEqual(self.entry(rid)['suite'], 'affected')
        self.assertEqual(len(self.starts()), 1)
        self.assertFalse(os.path.exists(setup))

    def copy_by_hand(self):
        """The same suite, started by somebody in that checkout, without the cloud knowing."""
        job = subprocess.Popen([sys.executable, HEAVY_JOB, 'run', '--kind', 'test', '--label', 'by hand', '--', 'bash', 'unit.sh'],
                               env=self.env, cwd=self.proj, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.held.append(job)
        self.until(self.starts, 'the copy to start')
        return job

    def test_a_copy_started_by_hand_gives_its_place(self):
        self.set_slots(3)
        self.busy_runner()
        self.hold()
        copy = self.copy_by_hand()
        mod = self.module()
        start = mod.start_here

        def start_when_it_ended(proj, rids):
            self.assertEqual(copy.wait(timeout=20), 76)
            return start(proj, rids)
        with mock.patch.object(mod, 'start_here', start_when_it_ended):
            code, out = self.in_process(mod)
        self.assertEqual(code, 0, out)
        rid = [line.split()[1] for line in out.splitlines() if line.startswith('HERE ')][0]
        self.release()
        self.assertEqual(self.ended(rid)['state'], 'local')

    def test_with_no_cloud_a_copy_started_by_hand_stays(self):
        self.set_slots(3)
        self.hold()
        copy = self.copy_by_hand()
        p = self.request(env={'FAKE_CLAUDE_MODE': 'launch-fail'})
        self.assertEqual(p.returncode, 5, p.stdout)
        self.assertIsNone(copy.poll(), 'the only run of that code was stopped')
        self.release()
        self.assertEqual(copy.wait(timeout=20), 0)
        self.assertEqual(len(self.starts()), 1)

    def in_process(self, mod, *args):
        """A request inside this process, to look at it in the middle: (exit code, output)."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), mock.patch.object(
                sys, 'argv', [SCRIPT, 'request', '--suite', 'unit', *args]), contextlib.chdir(self.proj):
            try:
                mod.main()
                code = 0
            except SystemExit as end:
                code = end.code or 0
        return code, out.getvalue()

    def test_another_request_waits_for_one_that_cannot_start_anywhere(self):
        mod = self.module(FAKE_CLAUDE_MODE='launch-fail')
        other = []

        def asked_again_meanwhile(_proj, _rids):
            other.append(self.request(env={'FAKE_CLAUDE_MODE': 'launch-fail'}).stdout)
            return None
        self.take_slot()
        self.until(lambda: self.slots_held() == 1, 'the slot to be taken')
        with mock.patch.dict(os.environ, {'FAKE_CLAUDE_MODE': 'launch-fail'}), \
                mock.patch.object(mod, 'start_here', asked_again_meanwhile):
            code, out = self.in_process(mod)
        self.assertEqual(code, 5, out)
        rid = other[0].split()[1]
        self.assertTrue(other[0].startswith(f'WAIT {rid} '), other)
        w = self.wait(rid, timeout='5')
        self.assertEqual(w.returncode, 5, w.stdout)
        self.assertRegex(w.stdout, f'EXPIRED {rid} .*reason=launch_failed')

    def test_nobody_takes_or_expires_a_run_that_is_being_tried_here(self):
        mod = self.module(FAKE_CLAUDE_MODE='launch-fail')
        order, start = [], mod.start_here

        def start_while_others_look(proj, rids):
            order.append('start')
            self.change_ledger(lambda data: data.pop('launch_backoff_until', None))
            self.settle(FAKE_CLAUDE_MODE='launch-fail')
            self.assertEqual(self.entry(rids[0])['state'], 'queued')
            self.assertIsNone(self.pump_pass())
            return start(proj, rids)
        with mock.patch.dict(os.environ, {'FAKE_CLAUDE_MODE': 'launch-fail'}), \
                mock.patch.object(mod, 'start_here', start_while_others_look), \
                mock.patch.object(mod, 'ensure_pump', lambda *a, **kw: order.append('pump')):
            code, out = self.in_process(mod)
        self.assertEqual(code, 0, out)
        rid = [line.split()[1] for line in out.splitlines() if line.startswith('HERE ')][0]
        self.assertEqual(order[:2], ['pump', 'start'])
        self.assertNotIn('trying_here_until', self.entry(rid))
        self.assertEqual(self.ended(rid)['state'], 'local')

    def test_who_asked_died_while_it_was_tried(self):
        self.busy_runner()
        self.write_config({'here': 'off'})
        rid, _ = self.queued()
        self.write_config({'here': 'when-queued'})
        plan = {'commands': [UNIT], 'timeout_min': 5, 'kind': 'test', 'checkout': self.proj, 'env': {'PATH': self.env['PATH']}}
        self.change_run(rid, here=plan, trying_here_until=time.time() + 60)
        self.assertIsNone(self.pump_pass())
        self.change_run(rid, trying_here_until=time.time() - 1)
        self.assertEqual(self.pump_pass(), rid)

    def test_given_back_before_it_started_is_not_here(self):
        self.busy_runner()
        mod = self.module()
        reserve = mod.reserve_here

        def reserve_and_lose(data, rid, now):
            got = reserve(data, rid, now)
            mod.leave_here(data, rid, now)
            return got
        with mock.patch.object(mod, 'reserve_here', reserve_and_lose):
            code, out = self.in_process(mod)
        self.assertEqual(code, 0, out)
        self.assertNotIn('HERE ', out)
        self.assertIn('not_here="it was given back before it started"', out)
        self.assertEqual(self.starts(), [])

    def test_a_request_that_cannot_start_gives_back_what_it_replaced(self):
        self.busy_runner()
        self.hold()
        old = self.here()
        self.until(self.starts, 'the first suite to start')
        self.change_ledger(lambda data: data['runs'].pop('20270101-000000-c10d'))
        self.push_recipe({'suites': {'unit': {'command': UNIT, 'here': {'command': UNIT, 'need_memory': 99}}}})
        p = self.request(env={'FAKE_CLAUDE_MODE': 'launch-fail'})
        self.assertEqual(p.returncode, 5, p.stdout)
        runs = self.read_ledger()['runs']
        self.assertEqual(list(runs), [old])
        self.assertEqual(runs[old]['state'], 'queued')
        self.assertIn('stopped for a newer request', runs[old]['here_returned'])
        for key in ('superseded_by', 'finished', 'token', 'job'):
            self.assertNotIn(key, runs[old])


class RoomTest(HereBase):
    """LR3: room means now, and heavy-job says it."""

    def test_no_free_slot(self):
        self.busy_runner()
        self.take_slot()
        self.until(lambda: self.slots_held() == 1, 'the slot to be taken')
        rid, out = self.queued()
        self.assertIn('not_here=', out)
        self.assertEqual(self.hj_status()['queue'], [])
        self.assertNothingStarted()
        self.assertEqual(self.entry(rid)['state'], 'queued')

    def test_somebody_waits(self):
        self.set_slots(2)
        self.busy_runner()
        self.take_slot()
        self.until(lambda: self.slots_held() == 1, 'the slot to be taken')
        waiter = subprocess.Popen([sys.executable, HEAVY_JOB, 'run', '--kind', 'test', '--weight', '2', '--label', 'two', '--',
                                   'sleep', '120'], env=self.env, cwd=self.tmp, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        self.held.append(waiter)
        self.until(lambda: self.hj_status()['queue'], 'the waiter in the queue')
        self.queued()
        self.assertNothingStarted()

    def test_more_memory_than_there_is(self):
        self.push_recipe({'suites': {'unit': {'command': UNIT, 'here': {'command': UNIT, 'need_memory': 70}}}})
        self.busy_runner()
        mod = self.module()
        spec = {'kind': 'test', 'need_memory': 70, 'checkout': self.proj}
        with mock.patch.object(mod, 'run', return_value=subprocess.CompletedProcess(
                [], 1, '{"verdict": "WAIT", "text": "not enough free memory"}', '')):
            self.assertEqual(mod.here_fits({'free': 1, 'hj': mod.heavy_job_module()}, spec), 'not enough free memory')

    def test_an_ml_suite_needs_two_slots(self):
        mod = self.module()
        room = {'free': 1, 'hj': mod.heavy_job_module()}
        self.assertIn('needs 2 slots', mod.here_fits(room, {'kind': 'ml', 'checkout': self.proj}))
        self.assertEqual(mod.here_fits(room, {'kind': 'test', 'checkout': self.proj}), '')

    def test_a_heavy_job_that_does_not_answer_is_no_room(self):
        self.busy_runner()
        broken = os.path.join(self.tmp, 'broken-heavy-job')
        with open(broken, 'w') as f:
            f.write('#!/bin/sh\nexit 3\n')
        os.chmod(broken, 0o755)
        mod = self.module(HEAVY_JOB_BIN=broken)
        room, why = mod.here_room(self.proj)
        self.assertIsNone(room)
        self.assertIn('does not say', why)


class PumpTest(HereBase):
    """LR4, LR12: a queued run is looked at again, with the environment of who asked."""

    def test_a_slot_frees_later(self):
        self.busy_runner()
        other = self.take_slot()
        self.until(lambda: self.slots_held() == 1, 'the slot to be taken')
        rid, _ = self.queued()
        self.assertIsNone(self.pump_pass())
        self.assertEqual(self.jobs(), [], 'a pass without room created a job')
        other.terminate()
        other.wait(timeout=20)
        self.assertEqual(self.pump_pass(), rid)
        self.assertEqual(self.ended(rid)['state'], 'local')

    def test_the_real_pump_starts_it_and_lives_while_it_runs(self):
        self.busy_runner()
        other = self.take_slot()
        self.until(lambda: self.slots_held() == 1, 'the slot to be taken')
        rid, _ = self.queued()
        pump = subprocess.Popen([sys.executable, SCRIPT, '--repo', self.proj, 'pump'], cwd=self.proj, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, env=dict(self.env, CLOUD_TESTS_PUMP_INTERVAL='1'))
        self.addCleanup(pump.stdout.close)
        self.addCleanup(pump.wait)
        self.addCleanup(pump.terminate)
        self.hold()
        other.terminate()
        other.wait(timeout=20)
        self.until(lambda: self.starts(), 'the pump to start the suite')
        data = self.read_ledger()   # nothing else is pending: only the run here keeps it alive
        self.change_run('20270101-000000-c10d', state='done', finished=time.time(), result={'exit': 0})
        self.assertEqual(data['runs'][rid]['where'], 'here')
        time.sleep(2.5)
        self.assertIsNone(pump.poll(), 'the pump left with a run here')
        self.release()
        self.assertEqual(self.ended(rid)['state'], 'local')
        self.until(lambda: pump.poll() is not None, 'the pump to leave')

    def test_the_oldest_first_and_one_per_pass(self):
        self.set_slots(3)
        recipe = {'suites': {n: {'command': f'{UNIT} {n}', 'here': f'{UNIT} {n}'} for n in ('one', 'two')}}
        self.push_recipe(recipe)
        self.busy_runner()
        self.write_config({'here': 'off'})
        first, _ = self.queued(suite='one')
        second, _ = self.queued(suite='two')
        self.write_config({'here': 'when-queued'})
        plan = {'commands': [UNIT], 'timeout_min': 5, 'kind': 'test', 'checkout': self.proj, 'env': {'PATH': self.env['PATH']}}
        for rid in (first, second):
            self.change_run(rid, here=plan)
        self.hold()
        self.assertEqual(self.pump_pass(), first)
        self.assertEqual(self.entry(second)['state'], 'queued')
        self.until(self.starts, 'the first suite to start')
        self.assertIsNone(self.pump_pass(), 'two suites in one checkout')
        self.assertIn('is running in that checkout', self.entry(second)['not_here'])

    def test_the_path_of_who_asked(self):
        tools = self.mkdir('tools')
        with open(os.path.join(tools, 'only-here'), 'w') as f:
            f.write('#!/bin/sh\necho tool found\n')
        os.chmod(os.path.join(tools, 'only-here'), 0o755)
        self.put('extra', 'only-here || exit 1\n')
        self.busy_runner()
        other = self.take_slot()
        self.until(lambda: self.slots_held() == 1, 'the slot to be taken')
        rid, _ = self.queued(env={'PATH': tools + os.pathsep + self.env['PATH'], 'MY_SECRET': 'x'})
        other.terminate()
        other.wait(timeout=20)
        self.assertNotIn('MY_SECRET', self.entry(rid)['here']['env'])
        self.assertEqual(self.pump_pass(MY_SECRET='x'), rid)
        e = self.ended(rid)
        self.assertEqual((e['state'], e['result']['exit']), ('local', 0))
        self.assertNotIn('MY_SECRET', self.suite_env())


class HereRunTest(HereBase):
    """LR5, LR12, LR15: only a real result counts."""

    def start(self):
        """A request that starts here; a suite that ends in no time may already be back in the queue when it answers."""
        self.busy_runner()
        p = self.request()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return self.run_of(p, 'HERE' if 'HERE ' in p.stdout else 'QUEUED')

    def assertGivenBack(self, rid, *parts):
        e = self.ended(rid)
        self.assertEqual(e['state'], 'queued', e)
        self.assertNotIn('result', e)
        for part in parts:
            self.assertIn(part, e.get('here_returned', ''), e)
        for key in ('where', 'token', 'job', 'dispatched', 'deadline', 'started'):
            self.assertNotIn(key, e)
        self.assertIsNone(self.pump_pass(), 'tried here twice')
        return e

    def test_the_code_changes_meanwhile(self):
        self.hold()
        rid = self.start()
        created = self.entry(rid)['created']
        self.until(self.starts, 'the suite to start')
        with open(os.path.join(self.proj, 'a.txt'), 'a') as f:
            f.write('edited\n')
        self.release()
        e = self.assertGivenBack(rid, 'the code changed while it ran: a.txt')
        self.assertEqual(e['created'], created)
        self.assertGreater(e['queued_at'], created)
        out = self.cli('poll', cwd=self.proj).stdout
        self.assertIn('a.txt', [l for l in out.splitlines() if rid in l][0])

    def test_the_suite_leaves_a_file(self):
        self.put('extra', 'echo x > left-behind.txt\n')
        self.assertGivenBack(self.start(), 'left-behind.txt')

    def test_a_file_written_and_put_back(self):
        self.put('extra', 'cp a.txt ../kept; echo broken >> a.txt; cat ../kept > a.txt\n')
        self.assertGivenBack(self.start(), 'these files were written while it ran and then put back: a.txt')

    def test_a_file_git_ignores(self):
        """The usual leftovers of a suite, also in the root of the checkout, void nothing."""
        with open(os.path.join(self.proj, '.gitignore'), 'w') as f:
            f.write('.coverage\ncache/\n')
        self.git('add', '.gitignore', cwd=self.proj)
        self.new_commit('ignored')
        self.put('extra', 'echo x > .coverage; mkdir -p cache; echo x > cache/a\n')
        e = self.ended(self.start())
        self.assertEqual((e['state'], e.get('here_returned')), ('local', None))

    def test_what_counts_as_a_file_of_the_code(self):
        mod, sub = self.module(), self.repo('sub')
        self.git('-c', 'protocol.file.allow=always', 'submodule', 'add', '-q', sub, 'lib', cwd=self.proj)
        with open(os.path.join(os.fsencode(self.proj), b'caf\xe9.txt'), 'w'):
            pass
        self.git('add', '-A', cwd=self.proj)
        before = mod.tracked_stamps(self.proj)
        self.assertEqual({'', 'lib'} & set(before), set())
        self.assertIn('caf\\xe9.txt', before)
        for place in ('cache', os.path.join('lib', 'cache')):
            with open(os.path.join(self.proj, place), 'w'):
                pass
        self.assertEqual(mod.tracked_stamps(self.proj), before)

    def test_a_stop_waits_for_the_clean_up_of_a_step(self):
        mod = self.module()

        def stopped(*_):
            raise mod.HereStopped('stopped')
        self.addCleanup(signal.signal, signal.SIGTERM, signal.signal(signal.SIGTERM, stopped))
        end_group = mod.end_group

        def stop_then_clean(child):
            os.kill(os.getpid(), signal.SIGTERM)
            end_group(child)
        with mock.patch.object(mod, 'end_group', stop_then_clean), mock.patch.object(mod, 'STOP_GRACE_S', 0.5):
            with self.assertRaises(mod.HereStopped):
                mod.run_step(f'(trap "" TERM; echo $BASHPID > {self.ctl}/child; while :; do sleep 0.1; done) & '
                             f'while [ ! -s {self.ctl}/child ]; do sleep 0.05; done', self.proj, time.time() + 20)
        self.assertTrue(self.gone(self.child()))

    def test_nothing_private_in_the_summary(self):
        self.put('extra', 'echo "failed for dev@example.com"; exit 1\n')
        e = self.ended(self.start())
        self.assertEqual((e['state'], e['result']['summary']), ('local', 'failed for <email>'))

    def test_what_it_leaves_in_the_background_ends_with_it(self):
        mod = self.module()
        self.assertEqual(mod.run_step(f'sleep 300 & echo $! > {self.ctl}/child; exit 3', self.proj, time.time() + 20), 3)
        self.assertTrue(self.gone(self.child()))

    def test_a_cut_step_also_ends_what_it_started_in_a_container(self):
        mod = self.module()
        inside = tied_popen(['sleep', '300'])
        self.addCleanup(inside.wait)
        self.addCleanup(inside.kill)
        with mock.patch.object(mod, 'container_execs', return_value=([inside.pid], [])) as found:
            self.assertIsNone(mod.run_step('sleep 300', self.proj, time.time() + 0.2))
        self.assertTrue(found.called)
        self.assertEqual(inside.wait(timeout=5), -signal.SIGTERM)

    def child(self):
        with open(os.path.join(self.ctl, 'child')) as f:
            return int(f.read())

    def gone(self, pid):
        try:
            with open(f'/proc/{pid}/stat') as f:
                return f.read().rsplit(')', 1)[1].split()[0] == 'Z'
        except OSError:
            return True

    def test_exits_that_are_not_a_result(self):
        for code in ('75', '97', '124', '126', '127', '130'):
            with self.subTest(code=code):
                self.put('exit', code)
                rid = self.start()
                e = self.ended(rid)
                self.assertEqual(e['state'], 'queued')
                self.assertIn(f'exit {code}', e['here_returned'])
                self.new_commit('after ' + code)

    def test_time_limit_stops_the_whole_group(self):
        self.put('extra', f'sleep 300 & echo $! > {self.ctl}/child; wait\n')
        self.push_recipe({'suites': {'unit': {'command': UNIT, 'here': {'command': UNIT, 'timeout_min': 2}}}})
        self.busy_runner()
        rid = self.here(env={'CLOUD_TESTS_HERE_MINUTE_S': '1'})
        self.assertGivenBack(rid, 'passed its limit of 2 min')
        child = self.child()
        self.until(lambda: self.gone(child), 'the child of the suite to die')

    def test_a_step_that_does_not_exist(self):
        mod = self.module()
        e = {'tree': mod.worktree_tree(self.proj), 'here': {
            'commands': ['no-such-tool --all', 'true'], 'checkout': self.proj, 'timeout_min': 1}}
        code, reason = mod.run_suite_here(e)
        self.assertIsNone(code)
        self.assertIn("'no-such-tool --all' did not run to its end (exit 127)", reason)

    def test_steps_run_one_after_another_and_one_red_is_a_red(self):
        mod = self.module()
        log = os.path.join(self.ctl, 'steps')
        e = {'tree': mod.worktree_tree(self.proj), 'here': {
            'commands': [f'echo one >> {log}; exit 3', f'echo two >> {log}'], 'checkout': self.proj, 'timeout_min': 1}}
        self.assertEqual(mod.run_suite_here(e), (1, ''))
        with open(log) as f:
            self.assertEqual(f.read().split(), ['one', 'two'])

    def test_a_request_inside_a_heavy_job_takes_its_own_slot(self):
        self.set_slots(2)
        self.busy_runner()
        self.hold()
        cloud, heavy = f'{sys.executable} {SCRIPT}', f'{sys.executable} {HEAVY_JOB}'
        # the outer job outlives the suite: without systemd, what it leaves behind is stopped with it
        p = subprocess.run([sys.executable, HEAVY_JOB, 'run', '--kind', 'test', '--label', 'outer', '--', 'bash', '-c',
                            f'echo "outer=$HEAVY_JOB_ID"; said=$({cloud} request --suite unit); echo "$said"; '
                            f'{heavy} status --json > {self.ctl}/status; rm {self.ctl}/hold; '
                            f'{cloud} wait "$(echo "$said" | awk \'$1 == "HERE" {{print $2}}\')" --timeout 40 --interval 1'],
                           env=self.env, cwd=self.proj, capture_output=True, text=True, timeout=90)
        rid = self.run_of(p, 'HERE')
        self.assertIn(f'DONE {rid} exit=0 source=local', p.stdout)
        outer = [l for l in p.stdout.splitlines() if l.startswith('outer=')][0][6:]
        with open(os.path.join(self.ctl, 'status')) as f:
            self.assertEqual(sum(1 for s in json.load(f)['slots'] if s['held']), 2)
        self.assertNotEqual(self.suite_env()['HEAVY_JOB_ID'], outer)
        self.assertEqual(self.suite_env()['HEAVY_JOB_DIR'], self.env['HEAVY_JOB_DIR'])

    def test_the_stopped_job_gives_the_run_back(self):
        self.hold()
        rid = self.start()
        self.until(self.starts, 'the suite to start')
        subprocess.run([sys.executable, HEAVY_JOB, 'stop', self.entry(rid)['job']], env=self.env, capture_output=True, timeout=30)
        self.assertGivenBack(rid, 'its job was stopped (SIGTERM)')


class ReturnTest(HereBase):
    """LR5, LR8, LR16: what nobody runs goes back."""

    def kill_here_run(self, rid):
        mod = self.module()
        path = mod.here_lock_path(mod.Project(self.proj), rid)
        for pid in filter(str.isdigit, os.listdir('/proc')):
            with contextlib.suppress(OSError):
                with open(f'/proc/{pid}/cmdline', 'rb') as f:
                    argv = f.read().split(b'\0')
                if argv[1:2] == [SCRIPT.encode()] and b'here-run' in argv and rid.encode() in argv:
                    os.kill(int(pid), signal.SIGKILL)
        self.until(lambda: not mod.here_alive(mod.Project(self.proj), rid), 'here-run to die')
        return path

    def test_killed_also_with_the_account_at_its_limit(self):
        self.busy_runner()
        self.hold()
        rid = self.here()
        self.until(self.starts, 'the suite to start')
        self.settle()
        self.assertEqual(self.entry(rid)['state'], 'sent', 'a live run was given back')
        lock = self.kill_here_run(rid)
        self.settle(CLOUD_TESTS_LIMIT=str(int(time.time()) + 7200))
        e = self.entry(rid)
        self.assertEqual((e['state'], e['here_returned']), ('queued', 'its job here died before the end'))
        self.assertFalse(os.path.exists(lock))
        self.assertIsNone(self.pump_pass())

    def reserved(self, **fields):
        now = time.time()
        rid = '20270101-010000-4e4e'
        plan = {'commands': [UNIT], 'timeout_min': 5, 'kind': 'test', 'checkout': self.proj, 'env': {'PATH': self.env['PATH']}}
        entry = dict(state='sent', where='here', token='t1', suite='unit', command=UNIT, kind=None, target=None, platform=None,
                     artifacts=None, max_mb=None, result=None, finished=None, created=now - 600, queued_at=now - 600,
                     dispatched=now, deadline=now + 90, here=plan, local_match=[UNIT])
        entry.update(fields)
        self.put_run(rid, **entry)
        return rid

    def test_a_reservation_nobody_fulfils(self):
        self.busy_runner()
        now = time.time()
        rid = self.reserved(dispatched=now - 100, deadline=now - 10)
        before = self.entry(rid)
        self.settle(CLOUD_TESTS_LIMIT=str(int(now) + 7200))
        e = self.entry(rid)
        self.assertEqual((e['state'], e['created'], e['queued_at']), ('queued', before['created'], before['queued_at']))
        self.assertNotIn('here_returned', e)

    def test_a_run_that_had_waited_almost_three_hours(self):
        self.busy_runner()
        now = time.time()
        rid = self.reserved(created=now - 11400, queued_at=now - 11400, started=now - 1200, deadline=now + 600)
        self.settle()   # its job is dead
        self.settle()
        self.assertEqual(self.entry(rid)['state'], 'queued')

    def test_a_late_result_writes_nothing(self):
        self.busy_runner()
        self.hold()
        rid = self.here()
        self.until(self.starts, 'the suite to start')
        job = self.entry(rid)['job']
        mod = self.module()
        with mod.ledger(mod.Project(self.proj)) as data:
            mod.leave_here(data, rid, time.time(), 'given back by hand')
        self.release()
        self.until(lambda: self.job_state(job) == 'finished', 'the job to end')
        e = self.entry(rid)
        self.assertEqual((e['state'], e['here_returned']), ('queued', 'given back by hand'))

    def test_a_newer_run_makes_it_superseded(self):
        self.busy_runner()
        now = time.time()
        rid = self.reserved(dispatched=now - 100, deadline=now - 10)
        self.put_run('20270101-020000-5e5e', suite='unit', kind=None, target=None, state='sent', session='session_R1', created=now,
                     dispatched=now, deadline=now + 3600, result=None, finished=None)
        self.settle()
        e = self.entry(rid)
        self.assertEqual((e['state'], e['superseded_by']), ('superseded', '20270101-020000-5e5e'))


class ReadersTest(HereBase):
    """LR6: in flight for everybody."""

    def test_wait_poll_and_a_second_request(self):
        self.busy_runner()
        self.hold()
        rid = self.here()
        w = self.wait(rid, timeout='1')
        self.assertEqual((w.returncode, 'TIMEOUT' in w.stdout), (75, True), w.stdout)
        self.assertIn(f'PENDING {rid} where=here', self.cli('poll', cwd=self.proj).stdout)
        self.assertIn(f'PENDING {rid} where=here', self.cli('status', cwd=self.proj).stdout)
        p = self.request()
        self.assertEqual(self.run_of(p, 'WAIT'), rid)
        self.assertNotIn('session=None', p.stdout)
        self.assertNotIn('"env"', self.cli('result', rid, cwd=self.proj).stdout)
        self.release()
        self.assertEqual(self.wait(rid).returncode, 0)
        self.assertEqual(len(self.starts()), 1)

    def test_an_unknown_state_is_not_green(self):
        self.busy_runner()
        self.change_run('20270101-000000-c10d', state='teleported')
        w = self.wait('20270101-000000-c10d', timeout='1')
        self.assertEqual(w.returncode, 75, w.stdout + w.stderr)

    def test_one_an_older_version_sent_to_the_cloud(self):
        mod = self.module()
        e = {'state': 'sent', 'where': 'here', 'session': 'session_R1', 'result': {'exit': 1}}
        self.assertFalse(mod.on_this_machine(e))
        self.assertFalse(mod.running_here(e))
        self.assertFalse(mod.red_here(dict(e, state='local')))

    def test_a_cloud_result_that_arrives_late_counts(self):
        self.busy_runner()
        mod = self.module()
        e = {'state': 'sent', 'where': 'here', 'token': 't', 'deadline': time.time() + 60, 'dispatched': time.time(), 'key': 'k',
             'tree': self.tree(), 'suite': 'unit', 'sha': self.head(), 'created': time.time(), 'timeout_min': 5}
        data = {'runs': {'20270101-030000-6e6e': e}, 'results_seen': None}
        res = {'run': '20270101-030000-6e6e', 'tree': self.tree(), 'exit': 0, 'duration_s': 1, 'summary': 'ok'}
        with mock.patch.object(mod, 'fetch_results', return_value={'20270101-030000-6e6e': res}):
            mod.apply_results(mod.Project(self.proj), data, time.time())
        self.assertEqual(e['state'], 'done')
        self.assertNotIn('where', e)
        self.assertNotIn('token', e)

    def test_a_job_in_a_slot_that_a_lowered_setting_closed_is_still_listed(self):
        self.set_slots(2)
        for n in (1, 2):
            self.take_slot()
            self.until(lambda: self.slots_held() == n, f'{n} slots to be held')
        self.set_slots(1)
        mod = self.module()
        self.assertEqual(len([job for job in mod.local_jobs(mod.heavy_job_module()) if job['state'] == 'running']), 2)

    def test_a_cloud_result_that_arrives_late_stops_the_job_here(self):
        self.busy_runner()
        self.hold()
        rid = self.here()
        self.until(self.starts, 'the suite to start')
        job = self.entry(rid)['job']
        self.publish_result(rid, self.tree())
        self.settle()
        self.assertEqual(self.entry(rid)['state'], 'done')
        self.until(lambda: self.job_state(job) in ('finished', 'dead'), 'the job here to stop')


class GuardTest(HereBase):
    """LR7: the controls do not stop their own run, and stop a copy."""

    def test_a_copy_by_hand_is_refused_and_the_run_goes_on(self):
        self.set_slots(3)
        self.busy_runner()
        self.hold()
        rid = self.here()
        self.until(self.starts, 'the suite to start')
        self.wait(rid, timeout='1')
        p = subprocess.run([sys.executable, HEAVY_JOB, 'run', '--kind', 'test', '--label', 'copy', '--', 'bash', 'unit.sh'],
                           env=self.env, cwd=self.proj, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 76, p.stdout + p.stderr)
        self.assertIn('en esta máquina', p.stdout + p.stderr)
        self.assertNotIn('en la nube para este mismo código', p.stdout + p.stderr)
        self.release()
        self.assertEqual(self.ended(rid)['state'], 'local')
        self.assertEqual(len(self.starts()), 1)

    def test_a_suite_that_wraps_itself(self):
        command = f'{sys.executable} {HEAVY_JOB} run --kind test --label inner -- {UNIT}'
        self.push_recipe({'suites': {'unit': {'command': UNIT, 'local_commands': [command], 'here': command}}})
        self.busy_runner()
        rid = self.here()
        e = self.ended(rid)
        self.assertEqual((e['state'], (e.get('result') or {}).get('exit')), ('local', 0), e)
        self.assertEqual(len(self.starts()), 1)
        self.assertEqual(self.suite_env()['HEAVY_JOB_ID'], e['job'])

    def test_the_mark_of_another_run_opens_nothing(self):
        self.busy_runner()
        self.hold()
        rid = self.here()
        guard = lambda **env: self.cli('local-guard', '--cwd', self.proj, '--', 'bash', 'unit.sh', cwd=self.proj, env=env)
        self.assertEqual(guard().returncode, 3)
        self.assertEqual(guard(CLOUD_TESTS_HERE_RUN='20270101-000000-dead').returncode, 3)
        self.assertEqual(guard(CLOUD_TESTS_HERE_RUN=rid).returncode, 0)
        other = self.queued('--cloud')[0]   # the same code, asked for in the cloud: what runs here goes on
        self.assertEqual(guard(CLOUD_TESTS_HERE_RUN=rid).returncode, 0)
        self.assertIn(other, guard().stdout)


class ReservationTest(HereBase):
    """LR8: it starts once, and who lost the run does not write."""

    def test_two_at_the_same_time(self):
        self.set_slots(3)
        self.busy_runner()
        self.write_config({'here': 'off'})
        rid, _ = self.queued()
        self.write_config({'here': 'when-queued'})
        plan = {'commands': [UNIT], 'timeout_min': 5, 'kind': 'test', 'checkout': self.proj, 'env': {'PATH': self.env['PATH']}}
        self.change_run(rid, here=plan)
        mods = [self.module() for _ in range(3)]
        got = []
        threads = [threading.Thread(target=lambda m=m: got.append(m.start_oldest_here(m.Project(self.proj)))) for m in mods]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(got, key=str), sorted([rid, None, None], key=str))
        self.assertEqual(self.ended(rid)['state'], 'local')
        self.assertEqual(len(self.starts()), 1)

    def test_here_run_without_the_token_does_nothing(self):
        self.busy_runner()
        self.hold()
        rid = self.here()
        before = self.entry(rid)
        p = self.cli('here-run', rid, 'not-the-token', cwd=self.proj)
        self.assertEqual(p.returncode, 75)
        self.assertEqual(self.cli('here-run', '20270101-000000-c10d', 'not-the-token', cwd=self.proj).returncode, 75)
        self.assertEqual([name for name in os.listdir(self.state) if name.endswith('.here.lock') and rid not in name], [])
        self.release()
        self.ended(rid)
        self.put_run('20270101-040000-7e7e', state='queued', suite='unit', kind=None, result=None, finished=None, here=before['here'])
        p = self.cli('here-run', '20270101-040000-7e7e', 'x', cwd=self.proj)
        self.assertEqual(p.returncode, 75, p.stdout)
        self.assertEqual(self.entry('20270101-040000-7e7e')['state'], 'queued')
        self.assertEqual(len(self.starts()), 1)

    def test_the_ledger_is_free_while_a_job_starts(self):
        """The lock is not held while heavy-job is asked, the checkout is read or the job starts."""
        self.busy_runner()
        mod = self.module()
        proj = mod.Project(self.proj)
        seen = []

        def free(name, real):
            def call(*args, **kw):
                with open(os.path.join(self.state, f'{proj.key}.json.lock'), 'a+') as f:
                    try:
                        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        seen.append((name, True))
                    except OSError:
                        seen.append((name, False))
                return real(*args, **kw)
            return call
        self.write_config({'here': 'off'})
        rid, _ = self.queued()
        self.write_config({'here': 'when-queued'})
        plan = {'commands': [UNIT], 'timeout_min': 5, 'kind': 'test', 'checkout': self.proj, 'env': {'PATH': self.env['PATH']}}
        self.change_run(rid, here=plan)
        names = ('here_room', 'here_fits', 'here_checkout', 'launch_here')
        with contextlib.ExitStack() as stack:
            for name in names:
                stack.enter_context(mock.patch.object(mod, name, free(name, getattr(mod, name))))
            self.assertEqual(mod.start_oldest_here(proj), rid)
        self.assertEqual(seen, [(name, True) for name in names])


class CloudOnlyTest(HereBase):
    """LR9: a green from here is not a proof to publish."""

    def test_forced_to_the_cloud(self):
        self.busy_runner()
        first = self.here()
        self.ended(first)
        p = self.request()
        self.assertEqual(self.run_of(p, 'REUSE'), first)
        self.assertIn('source=local', p.stdout)
        rid, out = self.queued('--cloud')
        self.assertNotEqual(rid, first)
        self.assertIn('--cloud', out)
        self.assertIsNone(self.pump_pass())
        self.assertEqual(len(self.starts()), 1)

    def test_forced_while_it_runs_here(self):
        self.busy_runner()
        self.hold()
        first = self.here()
        second, _ = self.queued('--cloud')
        self.assertNotEqual(first, second)
        self.assertEqual(self.entry(first)['state'], 'sent')
        self.release()
        self.assertEqual(self.ended(first)['state'], 'local')
        self.assertEqual(self.entry(second)['state'], 'queued')

    def test_a_queued_run_is_kept_for_the_cloud(self):
        self.busy_runner()
        other = self.take_slot()
        self.until(lambda: self.slots_held() == 1, 'the slot to be taken')
        rid, _ = self.queued()
        p = self.request('--cloud')
        self.assertEqual(self.run_of(p, 'WAIT'), rid)
        other.terminate()
        other.wait(timeout=20)
        self.assertIsNone(self.pump_pass())
        self.assertNothingStarted()


class ModeTest(HereBase):
    """LR10: each machine decides."""

    def mode(self, slots=3, **config):
        if config:
            self.write_config(config)
        mod = self.module()
        hj = mock.Mock(auto_slot_count=lambda: slots)
        with mock.patch.object(mod, 'heavy_job_module', return_value=hj):
            return mod.here_mode()

    def test_auto_follows_the_machine(self):
        self.write_config({})
        self.assertEqual(self.mode(slots=3), ('when-queued', ''))
        self.assertEqual(self.mode(slots=1), ('off', ''))
        self.assertEqual(self.mode(slots=1, here='auto'), ('off', ''))

    def test_the_word_of_the_config_wins(self):
        self.assertEqual(self.mode(slots=3, here='off'), ('off', ''))
        self.assertEqual(self.mode(slots=1, here='when-queued'), ('when-queued', ''))

    def test_a_wrong_value_is_auto_and_says_so(self):
        for value in ('always', True, 3, ['off']):
            with self.subTest(value=value):
                mode, wrong = self.mode(slots=3, here=value)
                self.assertEqual(mode, 'when-queued')
                self.assertIn('counts as `auto`', wrong)

    def test_a_small_machine(self):
        mod = self.module().heavy_job_module()
        with mock.patch.object(mod.os, 'cpu_count', return_value=8), \
                mock.patch.object(mod, 'read_meminfo', return_value={'MemTotal': 15.3 * 1048576}):
            self.assertEqual(mod.auto_slot_count(), 1)

    def test_few_threads_with_memory_for_two(self):
        mod = self.module()
        hj = mod.heavy_job_module()
        self.write_config({})
        with mock.patch.object(hj.os, 'cpu_count', return_value=4), mock.patch.object(hj, 'read_meminfo', return_value={'MemTotal': 24 * 1048576}), \
                mock.patch.object(mod, 'heavy_job_module', return_value=hj):
            self.assertEqual(mod.here_mode(), ('when-queued', ''))

    def test_off_starts_nothing(self):
        self.write_config({'here': 'off'})
        self.busy_runner()
        _, out = self.queued()
        self.assertIn('this machine is set not to run suites', out)
        self.assertIsNone(self.pump_pass())
        self.assertNothingStarted()

    def test_the_shipped_default_is_auto(self):
        from scripts.toolkit.paths import REPO_ROOT
        with open(REPO_ROOT / 'global/config/cloud-tests.json') as f:
            self.assertEqual(json.load(f)['here'], 'auto')


class MeasureTest(HereBase):
    """LR11: «the wait went down» is a number."""

    def test_both_places(self):
        now = time.time()
        cloud = dict(suite='plain', kind=None, state='done')
        self.put_run('20270101-000001-aaaa', created=now - 6000, dispatched=now - 5400, finished=now - 4800, **cloud)
        self.put_run('20270101-000002-aaaa', created=now - 6000, dispatched=now - 4200, finished=now - 3600, **cloud)
        self.put_run('20270101-000003-aaaa', created=now - 900000, dispatched=now - 800000, finished=now - 700000, **cloud)
        self.put_run('20270101-000004-aaaa', suite='unit', kind=None, state='local', where='here', created=now - 1000,
                     dispatched=now - 1000, started=now - 940, finished=now - 700)
        self.put_run('20270101-000005-aaaa', suite='unit', kind=None, state='local', created=now - 1000, finished=now - 700)
        out = self.cli('status', cwd=self.proj).stdout
        self.assertIn('last_7_days: cloud runs=2 median_wait_min=20 median_result_min=30 | '
                      'here runs=1 median_wait_min=1 median_result_min=5', out)

    def test_nothing_yet(self):
        mod = self.module()
        self.assertEqual(mod.measures({'runs': {}}, time.time()),
                         'last_7_days: cloud runs=0 median_wait_min=- median_result_min=- | '
                         'here runs=0 median_wait_min=- median_result_min=-')

    def test_check_names_the_suites(self):
        self.push_recipe({'suites': {'unit': {'command': UNIT, 'here': UNIT}, 'plain': {'command': 'make plain'},
                                     'bad': {'command': 'make bad', 'here': 'make other'}},
                          'affected': {'here': True}})
        p = self.cli('check', cwd=self.proj)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        line = [l for l in p.stdout.splitlines() if l.startswith('HERE ')][0]
        self.assertEqual(line, 'HERE mode=when-queued with=unit,affected without=plain,bad (wrong)')


if __name__ == '__main__':
    unittest.main()
