"""Tests for the cold-wake budget of `heavy-job` (`wake-admit`, `wakes`; change app-survives-memory-pressure, D6).

Everything is synthetic: meminfo is a temporary file, there is no pressure file (a kernel without PSI decides on RAM
alone), the clock is HEAVY_JOB_WAKE_NOW, the state of `app-relaunch` is a temporary directory, and HOME, the config
directory and the heavy-job state are throw-away. The real machine's memory is never read.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT

SCRIPT = str(REPO_ROOT / 'global/scripts/heavy-job')
GIB_KIB = 1048576
T0 = 1_800_000_000.0


class WakeBudgetCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='hjwake-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.config = os.path.join(self.tmp, 'config')
        self.state = os.path.join(self.tmp, 'state')
        self.relaunch = os.path.join(self.tmp, 'relaunch')
        os.makedirs(self.config)
        os.makedirs(self.relaunch)
        self.meminfo = os.path.join(self.tmp, 'meminfo')
        self.available(95)
        self.budget(enabled=True)
        self.env = dict(os.environ, HOME=os.path.join(self.tmp, 'home'), CLAUDE_TOOLKIT_CONFIG_DIR=self.config,
                        HEAVY_JOB_DIR=self.state, HEAVY_JOB_MEMINFO=self.meminfo,
                        HEAVY_JOB_PRESSURE=os.path.join(self.tmp, 'no-pressure'), HEAVY_JOB_SCAN='0',
                        APP_RELAUNCH_HOME=self.relaunch, HEAVY_JOB_WAKE_NOW=str(T0))

    def available(self, pct, total_gib=100):
        with open(self.meminfo, 'w') as handle:
            handle.write(f'MemTotal: {total_gib * GIB_KIB} kB\nMemAvailable: {int(total_gib * GIB_KIB * pct / 100)} kB\n')

    def budget(self, **values):
        path = os.path.join(self.config, 'heavy-job.json')
        try:
            with open(path) as handle:
                data = json.load(handle)
        except OSError:
            data = {}
        data.setdefault('wake_budget', {}).update(values)
        with open(path, 'w') as handle:
            json.dump(data, handle)

    def hj(self, *args, now=None, env=None):
        env = dict(env or self.env)
        if now is not None:
            env['HEAVY_JOB_WAKE_NOW'] = str(now)
        return subprocess.run([sys.executable, SCRIPT, *args], env=env, capture_output=True, text=True, timeout=60,
                              cwd=self.tmp)

    def admit(self, *targets, source='test', now=None):
        out = self.hj('wake-admit', '--source', source, '--target', *targets, '--json', now=now)
        self.assertIn(out.returncode, (0, 75), out.stderr)
        data = json.loads(out.stdout)
        return out.returncode, {r['target']: (r['verdict'], r['reason']) for r in data['results']}

    def ledger(self):
        with open(os.path.join(self.state, 'wakes.json')) as handle:
            return json.load(handle)

    def death(self, ago_s, cause='oomd'):
        with open(os.path.join(self.relaunch, 'state.json'), 'w') as handle:
            json.dump({'deaths': [{'at': T0 - ago_s, 'cause': cause}]}, handle)


class BudgetTest(WakeBudgetCase):
    def test_the_window_caps_a_burst(self):
        self.budget(per_window=2, window_min=2)
        code, got = self.admit('a', 'b', 'c', 'd', 'e')
        self.assertEqual(code, 75)
        self.assertEqual([got[t] for t in 'ab'], [('GRANT', 'ok')] * 2)
        self.assertEqual([got[t] for t in 'cde'], [('WAIT', 'budget')] * 3)
        self.assertEqual([g['target'] for g in self.ledger()['grants']], ['a', 'b'])

    def test_the_window_opens_again(self):
        self.budget(per_window=2, window_min=2)
        self.admit('a', 'b', 'c')
        code, got = self.admit('c', 'd', 'e', now=T0 + 121)
        self.assertEqual(code, 75)
        self.assertEqual([got[t] for t in 'cd'], [('GRANT', 'ok')] * 2)
        self.assertEqual(got['e'], ('WAIT', 'budget'))

    def test_every_granted_exits_zero(self):
        code, got = self.admit('a')
        self.assertEqual((code, got['a']), (0, ('GRANT', 'ok')))

    def test_wakes_still_warming_up_count_against_memory(self):
        # need_pct 3, reserve 15: GO only up to a need of 6 with 21 % available
        self.budget(per_window=5, window_min=2, need_pct=3, warmup_s=120)
        self.available(21)
        self.assertEqual(self.admit('a', now=T0 - 30)[1]['a'], ('GRANT', 'ok'))      # asks 3: GO
        self.assertEqual(self.admit('b', now=T0 - 30)[1]['b'], ('GRANT', 'ok'))      # asks 6: GO
        code, got = self.admit('c', now=T0)                                          # asks 9: WAIT
        self.assertEqual((code, got['c']), (75, ('WAIT', 'memory')))
        # once the two have warmed up the question is for 3 again
        self.assertEqual(self.admit('c', now=T0 + 200)[1]['c'], ('GRANT', 'ok'))

    def test_an_unreadable_memory_never_grants(self):
        os.unlink(self.meminfo)
        code, got = self.admit('a')
        self.assertEqual((code, got['a']), (75, ('WAIT', 'memory')))

    def test_memory_that_says_wait_does_not_grant(self):
        self.available(10)
        self.assertEqual(self.admit('a')[1]['a'], ('WAIT', 'memory'))
        self.assertEqual(self.ledger()['grants'], [])
        self.assertEqual(self.ledger()['refusals'][0]['reason'], 'memory')

    def test_a_target_after_a_stopped_one_waits_too(self):
        self.available(10)
        got = self.admit('a', 'b')[1]
        self.assertEqual(got, {'a': ('WAIT', 'memory'), 'b': ('WAIT', 'memory')})

    def test_a_retry_does_not_spend_twice(self):
        self.budget(per_window=1, window_min=10, grant_valid_min=10)
        self.assertEqual(self.admit('a', now=T0 - 180)[1]['a'], ('GRANT', 'ok'))
        self.assertEqual(self.admit('b', now=T0 - 100)[1]['b'], ('WAIT', 'budget'))   # the window is full
        code, got = self.admit('a', now=T0)
        self.assertEqual((code, got['a']), (0, ('GRANT', 'reused')))
        self.assertEqual([g['target'] for g in self.ledger()['grants']], ['a'])

    def test_a_reused_grant_goes_through_even_after_a_stop(self):
        self.budget(per_window=1, window_min=10)
        self.admit('a')
        got = self.admit('b', 'a')[1]
        self.assertEqual(got, {'b': ('WAIT', 'budget'), 'a': ('GRANT', 'reused')})

    def test_an_old_grant_is_spent_again(self):
        self.budget(per_window=1, window_min=1, grant_valid_min=2)
        self.admit('a', now=T0 - 300)
        self.assertEqual(self.admit('a', now=T0)[1]['a'], ('GRANT', 'ok'))
        self.assertEqual(len(self.ledger()['grants']), 2)

    def test_cool_down_after_the_app_was_killed(self):
        self.budget(per_window=2, cooldown_min=30, cooldown_per_window=1)
        self.death(600)
        code, got = self.admit('a', 'b')
        self.assertEqual(code, 75)
        self.assertEqual(got, {'a': ('GRANT', 'ok'), 'b': ('WAIT', 'cooldown')})

    def test_no_cool_down_when_the_kill_is_old_or_not_oomd(self):
        self.budget(per_window=2, cooldown_min=30, cooldown_per_window=1)
        self.death(31 * 60)
        self.assertEqual(self.admit('a', 'b')[0], 0)
        shutil.rmtree(self.state)
        self.death(60, cause='unknown')
        self.assertEqual(self.admit('a', 'b')[0], 0)

    def test_budget_wins_over_cool_down_when_both_are_full(self):
        self.budget(per_window=1, cooldown_per_window=1)
        self.death(60)
        got = self.admit('a', 'b')[1]
        self.assertEqual(got['b'], ('WAIT', 'budget'))


class OffTest(WakeBudgetCase):
    def test_off_grants_everything_and_writes_nothing(self):
        self.budget(enabled=False)
        self.available(1)
        code, got = self.admit(*[f's{i}' for i in range(9)])
        self.assertEqual(code, 0)
        self.assertEqual(set(got.values()), {('GRANT', 'off')})
        self.assertFalse(os.path.exists(self.state))

    def test_the_default_configuration_is_off(self):
        os.unlink(os.path.join(self.config, 'heavy-job.json'))
        code, got = self.admit('a', 'b', 'c')
        self.assertEqual((code, set(got.values())), (0, {('GRANT', 'off')}))
        self.assertFalse(os.path.exists(self.state))

    def test_wakes_off_says_so_and_writes_nothing(self):
        self.budget(enabled=False)
        out = self.hj('wakes')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('apagado', out.stdout)
        self.assertFalse(os.path.exists(self.state))

    def test_a_wrong_value_keeps_the_default_with_one_stderr_line(self):
        self.budget(per_window='lots', need_pct=500, window_min=-1)
        out = self.hj('wake-admit', '--source', 't', '--target', 'a', '--json')
        self.assertEqual(out.returncode, 0, out.stderr)
        for key in ('per_window', 'need_pct', 'window_min'):
            self.assertEqual(out.stderr.count(f'wake_budget.{key}='), 1, out.stderr)
        self.assertTrue(json.loads(out.stdout)['all_granted'])

    def test_a_config_that_is_not_an_object_is_all_defaults(self):
        with open(os.path.join(self.config, 'heavy-job.json'), 'w') as handle:
            json.dump({'wake_budget': 'yes'}, handle)
        out = self.hj('wake-admit', '--source', 't', '--target', 'a')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('is not an object', out.stderr)
        self.assertIn('off', out.stdout)


class ConcurrencyTest(WakeBudgetCase):
    def test_concurrent_callers_share_the_window(self):
        self.budget(per_window=2, window_min=2)
        procs = [subprocess.Popen([sys.executable, SCRIPT, 'wake-admit', '--source', f'p{i}', '--target',
                                   f't{i}a', f't{i}b', '--json'], env=self.env, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True, cwd=self.tmp) for i in range(3)]
        granted = 0
        for proc in procs:
            out, err = proc.communicate(timeout=60)
            self.assertIn(proc.returncode, (0, 75), err)
            granted += sum(1 for r in json.loads(out)['results'] if r['verdict'] == 'GRANT')
        self.assertEqual(granted, 2)
        self.assertEqual(len(self.ledger()['grants']), 2)


class WakesTest(WakeBudgetCase):
    def test_wakes_shows_the_window_the_grants_in_flight_and_the_refusals(self):
        self.budget(per_window=2, window_min=2, warmup_s=120)
        self.death(300)
        self.admit('a', 'b', 'c', source='account-switch')
        out = self.hj('wakes', '--json')
        self.assertEqual(out.returncode, 0, out.stderr)
        data = json.loads(out.stdout)
        self.assertEqual((data['per_window'], data['window_min'], data['used_in_window']), (2, 2, 1))
        self.assertEqual([g['target'] for g in data['in_flight']], ['a'])
        self.assertEqual([(r['target'], r['reason']) for r in data['refusals']], [('b', 'cooldown'), ('c', 'cooldown')])
        self.assertTrue(data['cooldown_until'])

    def test_wakes_text_names_what_waits_and_why(self):
        self.budget(per_window=1)
        self.admit('a', 'b', source='revive')
        out = self.hj('wakes')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('1 de 1', out.stdout)
        self.assertIn('en vuelo: a', out.stdout)
        self.assertIn('esperó: b (budget', out.stdout)


if __name__ == '__main__':
    unittest.main()
