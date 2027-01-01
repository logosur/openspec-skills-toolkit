"""Tests of the cloud queue of `cloud-tests` with several runners (change route-by-capacity): a busy runner does not hold
back the next run, and the queue forgets the runs nobody needs any more.

The cloud is a fake `claude` that records what reaches it and a local bare `origin`; nothing runs on this machine, because
no suite of the recipe says how.
"""
import fcntl
import json
import os
import subprocess
import sys
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.tests.pieces.test_cloud_tests import SCRIPT, BuildBase

MUTE = {'FAKE_CLAUDE_MODE': 'launch-fail'}


class CloudBase(BuildBase):
    SUITES = {'unit': {'command': 'make unit'}, 'plain': {'command': 'make plain'}, 'ci': {'command': 'make ci'}}
    BUILDS = {}

    def setUp(self):
        super().setUp()
        self.env.update(CLOUD_TESTS_RUNNERS_MAX='3', CLOUD_TESTS_API_FAKE=os.path.join(self.tmp, 'api.json'))
        os.environ.update(self.env)

    def ask(self, suite='unit', word='SENT', **kw):
        """The id of a request and its whole output; it must answer `word`."""
        p = self.cli('request', '--suite', suite, cwd=self.proj, **kw)
        got = [line.split()[1] for line in p.stdout.splitlines() if line.startswith(word + ' ')]
        self.assertTrue(got, f'no {word} line (exit {p.returncode}):\n{p.stdout}\n{p.stderr}')
        return got[0]

    def poll(self, **kw):
        return self.cli('poll', cwd=self.proj, **kw).stdout

    def entry(self, rid):
        return self.read_ledger()['runs'][rid]

    def change(self, edit):
        """Edits the ledger under its own lock."""
        mod = self.module()
        with mod.ledger(mod.Project(self.proj)) as data:
            edit(data)

    def change_run(self, rid, **fields):
        self.change(lambda data: data['runs'][rid].update(fields))

    def sessions(self):
        """The runners of the ledger, the last used first."""
        data = self.read_ledger()
        return [r['session'] for r in [data['runner']] + data['runners']]

    def launches(self):
        return sum(call[0] == '--cloud' for call in self.claude_calls())

    def finish(self, rid):
        self.publish_result(rid, self.entry(rid)['tree'])


class RunnersTest(CloudBase):
    """LR19: a busy runner does not hold back the next run."""

    def test_two_requests_at_once(self):
        first = self.ask()
        before = self.entry(first)
        second = self.ask('plain')
        self.assertEqual(self.launches(), 2)
        self.assertNotEqual(self.entry(second)['session'], before['session'])
        self.assertEqual(self.entry(first), before)
        out = self.cli('status', cwd=self.proj).stdout
        self.assertEqual(out.count('busy=yes'), 2, out)
        self.assertIn('runners_working=2 runners_max=3', out)

    def test_a_free_runner_is_used_again(self):
        first, second = self.ask(), self.ask('plain')
        free = self.entry(first)['session']
        self.finish(first)
        third = self.ask('ci')
        self.assertEqual(self.launches(), 2)
        self.assertEqual(self.entry(third)['session'], free)
        self.assertEqual(self.entry(second)['state'], 'sent')
        self.assertEqual(self.sessions(), [free, self.entry(second)['session']])

    def test_the_last_used_goes_first(self):
        first, second = self.ask(), self.ask('plain')
        last = self.entry(second)['session']
        self.finish(first)
        self.finish(second)
        self.assertEqual(self.entry(self.ask('ci'))['session'], last)

    def test_all_of_them_busy(self):
        for suite in ('unit', 'plain', 'ci'):
            self.ask(suite)
        self.new_commit()
        rid = self.ask(word='QUEUED')
        self.assertEqual(self.launches(), 3)
        self.finish(next(r for r, e in self.read_ledger()['runs'].items() if e['suite'] == 'plain'))
        self.poll()
        self.assertEqual(self.entry(rid)['state'], 'sent')
        self.assertEqual(self.launches(), 3)

    def test_one_of_them_goes_silent(self):
        mute, other = self.ask(), self.ask('plain')
        lost, alive = self.entry(mute)['session'], self.entry(other)['session']
        before = self.entry(other)
        self.change_run(mute, deadline=time.time() - 1)
        self.poll()
        self.assertEqual(self.entry(other), before)
        again = self.entry(mute)
        self.assertEqual((again['state'], again['redispatched']), ('sent', 1))
        self.assertNotIn(again['session'], (lost, alive))
        self.assertEqual(self.sessions(), [again['session'], alive])
        self.assertEqual([r['session'] for r in self.read_ledger()['retired']], [lost])

    def test_another_one_cannot_be_launched(self):
        first = self.ask()
        rid = self.ask('plain', word='QUEUED', env=MUTE)
        self.assertGreater(self.read_ledger()['launch_backoff_until'], time.time())
        self.poll(env=MUTE)
        self.assertEqual((self.entry(rid)['state'], self.launches()), ('queued', 2))
        self.finish(first)
        self.poll()
        self.assertEqual(self.entry(rid)['session'], self.entry(first)['session'])

    def test_none_can_be_launched(self):
        p = self.cli('request', '--suite', 'unit', cwd=self.proj, env=MUTE)
        self.assertEqual(p.returncode, 5, p.stdout)
        self.assertEqual(self.read_ledger()['runs'], {})

    def test_a_runner_that_refuses_gives_its_turn_to_the_next_one(self):
        first, second = self.ask(), self.ask('plain')
        self.finish(first)
        self.finish(second)
        rid = self.ask('ci', env={'FAKE_CLAUDE_MODE': 'send-fail'})
        self.assertEqual((self.launches(), self.sessions()), (3, [self.entry(rid)['session']]))
        self.assertEqual(len(self.read_ledger()['retired']), 2)

    def test_a_silent_runner_does_not_make_the_next_ones_wait(self):
        """Without an answer in time it is the network: one is asked, not all of them with the ledger locked."""
        first, second = self.ask(), self.ask('plain')
        self.finish(first)
        self.finish(second)
        self.poll()
        mod = self.module()
        proj, now, asked = mod.Project(self.proj), time.time(), []
        for limit, calls in ((0, 1), (60, 2)):
            with self.subTest(limit=limit), unittest.mock.patch.multiple(
                    mod, FOLLOWUP_TIMEOUT_S=limit, launch_runner=lambda *_: (None, 'no network'),
                    send_followup=lambda _proj, session, _line: (asked.append(session), (False, ''))[1]):
                data = self.read_ledger()
                data['runs'] = {'Q': dict(data['runs'][first], state='queued', created=now)}
                asked.clear()
                mod.dispatch(proj, data, now)
                self.assertEqual(len(asked), calls)
                self.assertEqual(sum(bool(r.get('dead')) for r in mod.runners(data)), calls)

    def test_the_most_is_a_setting_of_the_machine(self):
        del self.env['CLOUD_TESTS_RUNNERS_MAX']
        for written, most in ((2, 2), (1, 1), (0, 1), ('many', 3), (None, 3)):
            with self.subTest(written=written):
                self.write_config({} if written is None else {'runners_max': written})
                self.assertEqual(self.module().RUNNERS_MAX, most)
        self.write_config({'runners_max': 1})
        self.ask()
        self.ask('plain', word='QUEUED')

    def test_a_ledger_of_the_previous_version(self):
        first = self.ask()
        self.change(lambda data: data.pop('runners'))
        self.ask('plain')
        self.assertEqual(self.sessions()[1], self.entry(first)['session'])

    def test_forget_drops_all_of_them(self):
        self.ask()
        self.ask('plain')
        shown = self.cli('runner', cwd=self.proj).stdout.splitlines()
        self.assertEqual([json.loads(line)['session'] for line in shown], self.sessions())
        out = self.cli('runner', '--forget', cwd=self.proj).stdout
        self.assertEqual(out.splitlines(), [f'FORGOTTEN {sid}' for sid in self.sessions()])
        self.ask('ci')
        self.assertEqual(self.launches(), 3)

    def cloud_sessions(self, age_s):
        """The sessions API lists the two runners, both without work for `age_s`."""
        last = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - age_s))
        with open(self.env['CLOUD_TESTS_API_FAKE'], 'w') as f:
            json.dump({'sessions': [{'id': sid.replace('session_', 'cse_'), 'status': 'active', 'worker_status': 'idle',
                                     'status_bucket': 'completed', 'environment_kind': 'anthropic_cloud', 'last_event_at': last,
                                     'title': 'Cloud runner', 'config': {'sources': []}} for sid in self.sessions()]}, f)

    def test_nobody_needs_the_second_one_any_more(self):
        first, second = self.ask(), self.ask('plain')
        used, spare = self.entry(second)['session'], self.entry(first)['session']
        self.cloud_sessions(5 * 3600)
        self.assertNotIn('ARCHIVED', self.cli('sweep').stdout, 'both have a run')
        self.finish(first)
        self.finish(second)
        self.poll()
        self.cloud_sessions(600)
        self.assertNotIn('ARCHIVED', self.cli('sweep').stdout, 'both were used a moment ago')
        self.cloud_sessions(5 * 3600)
        out = self.cli('sweep').stdout
        self.assertIn(f"ARCHIVED {self.module().Project(self.proj).key} {spare.replace('session_', 'cse_')} ", out)
        self.assertEqual(out.count('ARCHIVED'), 1, out)
        self.assertEqual(self.entry(self.ask('ci'))['session'], used)
        self.assertEqual(self.sessions(), [used])

    def test_all_of_them_get_the_title_of_the_project(self):
        self.ask()
        self.ask('plain')
        self.cloud_sessions(60)
        self.assertEqual(self.cli('sweep').stdout.count('RENAMED'), 2)


class OutdatedTest(CloudBase):
    """LR20: the queue forgets what nobody needs."""

    def setUp(self):
        super().setUp()
        self.env['CLOUD_TESTS_RUNNERS_MAX'] = os.environ['CLOUD_TESTS_RUNNERS_MAX'] = '1'

    def waiting(self, **fields):
        """A run of the code of now, queued behind another one; then the branch gets other code."""
        self.first = self.ask('plain')
        rid = self.ask(word='QUEUED')
        self.new_commit()
        self.change_run(rid, **fields)
        return rid

    def its_turn(self, rid):
        self.finish(self.first)
        out = self.poll()
        return self.entry(rid), out

    def test_newer_code_was_already_asked_for(self):
        cut = self.ask()
        self.new_commit()
        newer = self.ask(word='QUEUED')
        self.change_run(cut, limit_cuts=1, deadline=time.time() - 1)
        self.poll()
        self.assertEqual((self.entry(cut)['state'], self.entry(cut).get('superseded_by')), ('superseded', newer))
        self.assertEqual(self.entry(newer)['state'], 'sent')
        self.finish(newer)
        w = self.cli('wait', cut, '--timeout', '20', '--interval', '1', cwd=self.proj)
        self.assertEqual(w.returncode, 0, w.stdout)
        self.assertIn(f'DONE {newer}', w.stdout)

    def test_another_suite_or_branch_replaces_nothing(self):
        cut = self.ask()
        self.ask('ci', word='QUEUED')
        self.change_run(cut, deadline=time.time() - 1)
        self.poll()
        self.assertEqual(self.entry(cut)['state'], 'sent')

    def test_the_branch_moved_on_and_nobody_waits(self):
        rid = self.waiting(redispatched=1)
        last = self.ask('ci', word='QUEUED')
        e, out = self.its_turn(rid)
        self.assertEqual((e['state'], e.get('expired_reason')), ('expired', 'outdated'))
        self.assertIn('reason=outdated', out)
        self.assertEqual(self.entry(last)['state'], 'sent')
        self.assertNotIn(rid, [r['run'] for r in self.requests()])

    def test_it_had_waited_for_long(self):
        long_ago = time.time() - 31 * 60
        self.assertEqual(self.its_turn(self.waiting(created=long_ago, queued_at=long_ago))[0]['state'], 'expired')

    def test_the_branch_is_gone(self):
        self.git('checkout', '-qb', 'work', cwd=self.proj)
        self.new_commit('w', push=False)
        self.git('push', '-q', 'origin', 'work', cwd=self.proj)
        self.first = self.ask('plain')
        rid = self.ask(word='QUEUED')
        self.git('push', '-q', 'origin', ':work', cwd=self.proj)
        self.change_run(rid, here_returned='its job here died before the end')
        self.assertEqual(self.its_turn(rid)[0]['state'], 'expired')

    def test_the_same_code_asked_again_with_another_commit(self):
        long_ago = time.time() - 31 * 60
        self.first = self.ask('plain')
        rid = self.ask(word='QUEUED')
        self.change_run(rid, created=long_ago, queued_at=long_ago)
        self.git('commit', '-q', '--amend', '-m', 'other words', cwd=self.proj)
        self.git('push', '-qf', 'origin', 'main', cwd=self.proj)
        self.assertEqual(self.ask(word='WAIT'), rid)
        e, _ = self.its_turn(rid)
        self.assertEqual((e['state'], e['sha']), ('sent', self.head()))
        self.assertEqual([r['sha'] for r in self.requests() if r['run'] == rid], [self.head()])

    def test_its_commit_is_now_in_another_branch(self):
        self.git('checkout', '-qb', 'work', cwd=self.proj)
        self.new_commit('w', push=False)
        self.git('push', '-q', 'origin', 'work', cwd=self.proj)
        self.first = self.ask('plain')
        rid = self.ask(word='QUEUED')
        self.change_run(rid, redispatched=1)
        self.git('push', '-q', 'origin', 'work:main', ':work', cwd=self.proj)
        self.assertEqual(self.its_turn(rid)[0]['state'], 'sent')

    def test_somebody_waits_for_the_one_it_replaced(self):
        mod = self.module()
        self.first = self.ask('plain')
        old = self.ask(word='QUEUED')
        self.new_commit('b')
        rid = self.ask(word='QUEUED')
        self.assertEqual(self.entry(old)['superseded_by'], rid)
        self.new_commit('c')
        self.change_run(rid, redispatched=1)
        with mod.wait_mark(old, fcntl.LOCK_SH):
            self.assertEqual(self.its_turn(rid)[0]['state'], 'sent')

    def test_somebody_waited_for_it_a_moment_ago(self):
        rid = self.waiting(redispatched=1)
        self.assertEqual(self.cli('wait', rid, '--timeout', '0', cwd=self.proj).returncode, 75)
        mod = self.module()
        data, now = self.read_ledger(), time.time()
        self.assertTrue(mod.wanted(data, rid, now))
        self.assertFalse(mod.wanted(data, rid, now + mod.WAIT_GRACE_S))
        self.assertEqual(self.its_turn(rid)[0]['state'], 'sent')

    def test_it_comes_back_and_the_newer_one_had_expired(self):
        cut = self.ask()
        self.new_commit()
        newer = self.ask(word='QUEUED')
        self.change_run(newer, state='expired', expired_reason='launch_failed', finished=time.time())
        self.change_run(cut, limit_cuts=1, deadline=time.time() - 1, waited_at=time.time())
        self.poll()
        self.assertEqual(self.entry(cut)['state'], 'sent')

    def test_it_allows_no_local_run_of_the_full_suite(self):
        rid = self.waiting(redispatched=1)
        mod = self.module()
        common, tree = mod.Project(self.proj).common, self.entry(rid)['tree']
        self.assertEqual(self.its_turn(rid)[0]['expired_reason'], 'outdated')
        self.assertFalse(mod.expired_full_run(common, tree, 'unit'))
        self.change_run(rid, expired_reason='launch_failed')
        self.assertTrue(mod.expired_full_run(common, tree, 'unit'))

    def test_somebody_waits_for_it(self):
        rid = self.waiting(redispatched=1)
        wait = subprocess.Popen([sys.executable, SCRIPT, 'wait', rid, '--timeout', '60', '--interval', '60'], env=self.env,
                                cwd=self.proj, stdout=subprocess.PIPE, text=True)
        self.addCleanup(wait.wait)
        self.addCleanup(wait.stdout.close)
        self.addCleanup(wait.kill)
        mod = self.module()
        end = time.time() + 20
        while not mod.waited_for(rid) and time.time() < end:
            time.sleep(0.05)
        self.assertEqual(self.its_turn(rid)[0]['state'], 'sent')
        wait.kill()
        wait.wait()
        self.assertFalse(mod.waited_for(rid), 'a dead wait still counts')
        self.assertEqual(os.listdir(os.path.join(self.state, 'waits')), [])

    def test_what_stays(self):
        """A run that did not wait for long, one of the code of now, one of an older version, a build, and no remote."""
        recent = self.waiting()
        self.assertEqual(self.its_turn(recent)[0]['state'], 'sent')
        self.finish(recent)
        self.first = self.ask('plain')
        rid = self.ask(word='QUEUED')
        mod = self.module()
        proj = mod.Project(self.proj)

        def left(heads=None, **fields):
            data = self.read_ledger()
            data['runs'][rid].update(redispatched=1, **fields)
            with unittest.mock.patch.object(mod, 'remote_heads', return_value=heads):
                mod.drop_outdated(proj, data, time.time(), None)
            return data['runs'][rid]['state']
        self.assertEqual(left({'main': '0' * 40}), 'expired')
        self.assertEqual(left({'main': self.head()}), 'queued')
        self.assertEqual(left({'main': '0' * 40}, marks_waits=False), 'queued')
        self.assertEqual(left({'main': '0' * 40}, kind='build'), 'queued')
        self.assertEqual(left(None), 'queued')
        self.git('remote', 'set-url', 'origin', os.path.join(self.tmp, 'nowhere.git'), cwd=self.proj)
        self.assertIsNone(mod.remote_heads(proj))
        with unittest.mock.patch.object(mod, 'run', side_effect=subprocess.TimeoutExpired('git', 30)):
            self.assertIsNone(mod.remote_heads(proj), 'a remote that hangs')

    def test_one_that_is_being_tried_here_is_left_alone(self):
        rid = self.waiting(redispatched=1, trying_here_until=time.time() + 60)
        self.assertEqual(self.its_turn(rid)[0]['state'], 'queued')

    def test_sweep_removes_the_marks_of_waits_that_were_killed(self):
        folder = os.path.join(self.state, 'waits')
        os.makedirs(folder)
        day = 86400
        for name, age in (('20261201-000000-dead', 2 * day), ('20261201-000000-live', 2 * day), ('20270101-000000-new0', 0)):
            path = os.path.join(folder, f'{name}.lock')
            open(path, 'w').close()
            os.utime(path, (time.time() - age,) * 2)
        with open(self.env['CLOUD_TESTS_API_FAKE'], 'w') as f:
            json.dump({'sessions': []}, f)
        with open(os.path.join(folder, '20261201-000000-live.lock')) as live:
            fcntl.flock(live, fcntl.LOCK_SH)
            p = self.cli('sweep')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(sorted(os.listdir(folder)), ['20261201-000000-live.lock', '20270101-000000-new0.lock'])


if __name__ == '__main__':
    unittest.main()
