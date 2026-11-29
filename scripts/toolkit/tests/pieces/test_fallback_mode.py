"""Tests for global/scripts/fallback-mode (module `provider-fallback`): configuration, the pure decision, the usage
reader, the state file, notices, the provider probe, the command line and the install of its timer.

Run from the repository root:  python3 -m unittest scripts.toolkit.tests.pieces.test_fallback_mode

Every test works in a temporary HOME. The state directory (FALLBACK_MODE_HOME), the config directory
(CLAUDE_TOOLKIT_CONFIG_DIR) and the account-switch module (FALLBACK_MODE_ACCOUNT_SWITCH, a stub) all live inside it,
and `systemctl`, `routines` and `notify-send` are stubs found through PATH. The real home, the real provider and the
real usage endpoint are never touched. All values are synthetic.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT

SCRIPT = str(REPO_ROOT / 'global/scripts/fallback-mode')
LIB = str(REPO_ROOT / 'global/scripts/lib')
CONFIG_FILE = REPO_ROOT / 'global/config/fallback-mode.json'
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from fallback_mode import config as C  # noqa: E402
from fallback_mode import decide as D  # noqa: E402

REAL_HOME = os.path.realpath(os.path.expanduser('~'))
H = 3600
NOW = 1_800_000_000.0   # a fixed clock: every test says 'now' explicitly


class Base(unittest.TestCase):
    """A temporary HOME with its own config directory; `set_config` writes the machine's override of the piece."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='fallback-mode-test-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, 'home')
        self.config_dir = os.path.join(self.tmp, 'config')
        self.state_dir = os.path.join(self.tmp, 'state')
        self.bin = os.path.join(self.tmp, 'bin')
        for d in (self.home, self.config_dir, self.bin):
            os.makedirs(d)
        patch = mock.patch.dict(os.environ, {'HOME': self.home, 'CLAUDE_TOOLKIT_CONFIG_DIR': self.config_dir,
                                             'FALLBACK_MODE_HOME': self.state_dir})
        patch.start()
        self.addCleanup(patch.stop)
        self.assertNotEqual(os.path.realpath(self.home), REAL_HOME)

    def set_config(self, data):
        with open(os.path.join(self.config_dir, 'fallback-mode.json'), 'w') as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data))

    def stub(self, name, body='exit 0'):
        """An executable stub in the first PATH directory; returns its path."""
        path = os.path.join(self.bin, name)
        with open(path, 'w') as fh:
            fh.write(f'#!/bin/sh\n{body}\n')
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        return path

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith(('FALLBACK_', 'CLAUDE_FALLBACK'))}
        env.update(HOME=self.home, CLAUDE_TOOLKIT_CONFIG_DIR=self.config_dir, FALLBACK_MODE_HOME=self.state_dir,
                   PATH=self.bin + os.pathsep + env.get('PATH', ''))
        env.update(extra)
        return env


def iso(epoch_s):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(epoch_s, timezone.utc).isoformat()


def usage_answer(five=0, seven=0, extra=None, scoped=None, five_resets=2 * H, seven_resets=3 * 24 * H, now=NOW):
    """A synthetic usage answer shaped like the endpoint's: two windows, optional extra usage and a model-scoped
    weekly entry in `limits`."""
    data = {'five_hour': {'utilization': five, 'resets_at': iso(now + five_resets)},
            'seven_day': {'utilization': seven, 'resets_at': iso(now + seven_resets)}}
    if extra is not None:
        data['extra_usage'] = extra
    if scoped is not None:
        data['limits'] = [{'type': 'weekly_scoped', 'scope': {'model': 'family-x'}, 'utilization': scoped,
                           'resets_at': iso(now + seven_resets)}]
    return data


def reading_of(usage, key='K1', trusted=True, at=NOW, problem=None):
    return {'usage': usage, 'trusted': trusted, 'key': key, 'at': at, 'problem': problem}


def capped(utilization, limit=100):
    return {'is_enabled': True, 'monthly_limit': limit, 'utilization': utilization, 'spend_limit_reached': False}


def cfg_of(**over):
    cfg = C.load()
    cfg.update(enabled=True)
    cfg['provider'] = dict(cfg['provider'], model='m:cloud')
    cfg.update(over)
    return cfg


def fallback_state(since=NOW - 3 * H, key='K1', **extra):
    return dict({'mode': 'fallback', 'episode': 4, 'since': since, 'entered_key': key,
                 'reason': {'kind': 'window', 'window': 'five_hour', 'utilization': 90}}, **extra)


class DecideTests(unittest.TestCase):
    def decide(self, reading, state=None, refusal=None, cfg=None, now=NOW):
        return D.decide(reading, refusal, state, cfg or cfg_of(), now)

    def test_decide_five_hour_crosses_the_threshold(self):
        out = self.decide(reading_of(usage_answer(five=86, seven=40)), {'mode': 'anthropic', 'episode': 2})
        self.assertEqual((out['mode'], out['event'], out['episode']), ('fallback', 'enter', 3))
        self.assertEqual((out['reason']['window'], out['reason']['utilization']), ('five_hour', 86))
        self.assertEqual(out['reason']['resets_at'], iso(NOW + 2 * H))
        self.assertEqual((out['since'], out['entered_key']), (NOW, 'K1'))

    def test_decide_below_the_threshold_stays(self):
        out = self.decide(reading_of(usage_answer(five=84, seven=84)))
        self.assertEqual((out['mode'], out['event']), ('anthropic', None))

    def test_decide_exactly_at_the_threshold_enters(self):
        self.assertEqual(self.decide(reading_of(usage_answer(seven=85)))['mode'], 'fallback')

    def test_decide_model_scoped_window_is_not_counted_by_default(self):
        out = self.decide(reading_of(usage_answer(five=30, seven=50, scoped=95)))
        self.assertEqual(out['mode'], 'anthropic')

    def test_decide_a_machine_can_count_a_model_scoped_window(self):
        out = self.decide(reading_of(usage_answer(five=30, seven=50, scoped=95)),
                          cfg=cfg_of(windows=['five_hour', 'seven_day', 'weekly_scoped']))
        self.assertEqual((out['mode'], out['reason']['window']), ('fallback', 'weekly_scoped'))

    def test_decide_a_window_that_already_reset_does_not_enter(self):
        out = self.decide(reading_of(usage_answer(five=99, five_resets=-60)))
        self.assertEqual(out['mode'], 'anthropic')

    def test_decide_capped_extra_usage_with_room_stays(self):
        out = self.decide(reading_of(usage_answer(five=100, extra=capped(40))))
        self.assertEqual(out['mode'], 'anthropic')

    def test_decide_capped_extra_usage_nearly_spent_enters(self):
        out = self.decide(reading_of(usage_answer(five=100, extra=capped(90))))
        self.assertEqual(out['mode'], 'fallback')

    def test_decide_disabled_extra_usage_is_ignored(self):
        extra = {'is_enabled': False, 'monthly_limit': 100, 'utilization': 95}
        self.assertEqual(self.decide(reading_of(usage_answer(seven=85, extra=extra)))['mode'], 'fallback')

    def test_decide_extra_usage_without_a_cap_is_ignored(self):
        for limit in (None, 0, 'x'):
            extra = {'is_enabled': True, 'monthly_limit': limit, 'utilization': 10, 'spend_limit_reached': False}
            self.assertEqual(self.decide(reading_of(usage_answer(five=100, extra=extra)))['mode'], 'fallback', limit)

    def test_decide_extra_usage_with_its_limit_reached_is_ignored(self):
        extra = dict(capped(10), spend_limit_reached=True)
        self.assertEqual(self.decide(reading_of(usage_answer(five=100, extra=extra)))['mode'], 'fallback')

    def test_decide_refused_turn_enters_at_once_whatever_the_reading(self):
        refusal = {'until': NOW + H, 'what': 'five_hour'}
        for reading in (reading_of(None, trusted=False, problem='org-mismatch'), reading_of(usage_answer(five=10))):
            out = self.decide(reading, refusal=refusal)
            self.assertEqual((out['mode'], out['reason']['kind']), ('fallback', 'refusal'), reading)

    def test_decide_a_refusal_whose_reset_has_passed_is_nothing(self):
        out = self.decide(reading_of(usage_answer(five=10)), refusal={'until': NOW - 1, 'what': 'five_hour'})
        self.assertEqual(out['mode'], 'anthropic')

    def test_decide_window_resets_and_the_mode_goes_back(self):
        out = self.decide(reading_of(usage_answer(five=2, seven=60)), fallback_state())
        self.assertEqual((out['mode'], out['event']), ('anthropic', 'exit'))

    def test_decide_noise_just_under_the_threshold_stays_in_fallback(self):
        out = self.decide(reading_of(usage_answer(five=80, seven=10)), fallback_state())
        self.assertEqual((out['mode'], out['event']), ('fallback', None))
        self.assertEqual(out['episode'], 4)   # same episode, nothing re-entered

    def test_decide_just_below_the_exit_margin_leaves(self):
        self.assertEqual(self.decide(reading_of(usage_answer(five=74)), fallback_state())['mode'], 'anthropic')
        self.assertEqual(self.decide(reading_of(usage_answer(five=75)), fallback_state())['mode'], 'fallback')

    def test_decide_too_soon_after_entering_stays(self):
        out = self.decide(reading_of(usage_answer(five=10, seven=10)), fallback_state(since=NOW - 300))
        self.assertEqual(out['mode'], 'fallback')

    def test_decide_unknown_reading_never_changes_the_mode(self):
        out = self.decide(reading_of(None, trusted=False, problem='no reading'), fallback_state())
        self.assertEqual((out['mode'], out['trusted'], out['problem']), ('fallback', False, 'no reading'))
        out = self.decide(reading_of(None, trusted=False, problem='no reading'), {'mode': 'anthropic'})
        self.assertEqual(out['mode'], 'anthropic')

    def test_decide_reading_since_is_kept_while_unknown(self):
        good = self.decide(reading_of(usage_answer(five=90)))
        out = self.decide(reading_of(None, trusted=False), good, now=NOW + 300)
        self.assertEqual(out['reading_at'], NOW)

    def test_decide_untrusted_reading_does_not_enter_or_leave(self):
        high = reading_of(usage_answer(five=99), trusted=False, problem='org-mismatch')
        self.assertEqual(self.decide(high)['mode'], 'anthropic')
        low = reading_of(usage_answer(five=1), trusted=False, problem='org-mismatch')
        self.assertEqual(self.decide(low, fallback_state())['mode'], 'fallback')

    def test_decide_stale_reading_is_no_reading(self):
        old = reading_of(usage_answer(five=99), at=NOW - 601)
        self.assertEqual(self.decide(old)['mode'], 'anthropic')
        self.assertEqual(self.decide(reading_of(usage_answer(five=99), at=NOW - 600))['mode'], 'fallback')

    def test_decide_still_refused_blocks_the_exit(self):
        refusal = {'until': NOW + H, 'what': 'five_hour'}
        out = self.decide(reading_of(usage_answer(five=1)), fallback_state(), refusal=refusal)
        self.assertEqual(out['mode'], 'fallback')

    def test_decide_account_switch_with_credit_leaves(self):
        out = self.decide(reading_of(usage_answer(five=5, seven=5), key='K2'), fallback_state())
        self.assertEqual(out['mode'], 'anthropic')

    def test_decide_a_new_account_skips_the_dwell(self):
        out = self.decide(reading_of(usage_answer(five=5, seven=5), key='K2'), fallback_state(since=NOW - 300))
        self.assertEqual((out['mode'], out['event']), ('anthropic', 'exit'))

    def test_decide_same_account_too_soon_stays(self):
        out = self.decide(reading_of(usage_answer(five=5, seven=5), key='K1'), fallback_state(since=NOW - 300))
        self.assertEqual(out['mode'], 'fallback')

    def test_decide_unknown_key_does_not_skip_the_dwell(self):
        out = self.decide(reading_of(usage_answer(five=5, seven=5), key=None), fallback_state(since=NOW - 300))
        self.assertEqual(out['mode'], 'fallback')

    def test_decide_disabled_module_stays_anthropic_with_its_reason(self):
        out = self.decide(reading_of(usage_answer(five=99)), cfg=C.load())   # shipped defaults
        self.assertEqual((out['mode'], out['event'], out['reason']), ('anthropic', None, {'kind': 'disabled'}))
        no_model = cfg_of(provider=dict(C.load()['provider'], model=''))
        self.assertEqual(self.decide(reading_of(usage_answer(five=99)), cfg=no_model)['mode'], 'anthropic')

    def test_decide_disabling_while_in_fallback_leaves_it(self):
        out = self.decide(reading_of(usage_answer(five=99)), fallback_state(), cfg=C.load())
        self.assertEqual((out['mode'], out['event']), ('anthropic', 'exit'))

    def test_decide_forced_mode_is_carried_until_it_expires_and_never_decides(self):
        forced = {'until': NOW + 300, 'session': 'S'}
        out = self.decide(reading_of(usage_answer(five=1)), {'mode': 'anthropic', 'forced': forced})
        self.assertEqual((out['mode'], out['forced']), ('anthropic', forced))
        out = self.decide(reading_of(usage_answer(five=1)), {'mode': 'anthropic', 'forced': forced}, now=NOW + 360)
        self.assertEqual((out['mode'], out['forced']), ('anthropic', None))

    def test_decide_corrupt_state_reads_as_anthropic(self):
        for state in (None, 'x', [], {'mode': 'weird', 'episode': 'many'}):
            out = self.decide(reading_of(usage_answer(five=90)), state)
            self.assertEqual((out['mode'], out['episode']), ('fallback', 1), state)

    def test_decide_is_pure(self):
        state = fallback_state()
        before = json.dumps(state, sort_keys=True)
        self.decide(reading_of(usage_answer(five=1)), state)
        self.assertEqual(json.dumps(state, sort_keys=True), before)


class ConfigTests(Base):
    def test_config_defaults_are_inert_and_complete(self):
        cfg = C.load()
        self.assertFalse(cfg['enabled'])
        self.assertEqual(cfg['provider']['model'], '')
        self.assertFalse(C.active(cfg))
        for key, value in {'threshold_pct': 85, 'exit_margin_pct': 10, 'min_dwell_s': 600, 'tick_interval_s': 120,
                           'state_max_age_s': 600, 'handoff_max_calls': 25}.items():
            self.assertEqual(cfg[key], value, key)
        self.assertEqual(cfg['windows'], ['five_hour', 'seven_day'])
        for key in ('provider', 'env_keep', 'deny_tools', 'secret_patterns', 'protected_branches', 'deploy_patterns',
                    'held_prompt_prefixes', 'deploy_lock_paths', 'runs', 'excluded_projects', 'bin_dir', 'bin_links',
                    'desktop'):
            self.assertIn(key, cfg)

    def test_config_shipped_file_matches_the_code_defaults(self):
        shipped = json.loads(CONFIG_FILE.read_text())
        self.assertEqual(shipped, C.DEFAULTS)
        self.assertIs(shipped['enabled'], False)
        self.assertEqual(shipped['provider']['model'], '')

    def test_config_shipped_file_passes_the_privacy_check(self):
        out = subprocess.run([sys.executable, str(REPO_ROOT / 'scripts/privacy-check.py'), '--root', str(REPO_ROOT)],
                             capture_output=True, text=True, timeout=120)
        self.assertIn(out.returncode, (0, 1), out.stderr)   # 2 would mean the checker itself could not run
        findings = [line for line in (out.stdout + out.stderr).splitlines() if 'fallback-mode.json' in line]
        self.assertEqual(findings, [], findings)

    def test_config_valid_values_replace_the_defaults(self):
        self.set_config({'enabled': True, 'threshold_pct': 90, 'windows': ['five_hour'], 'bin_links': ['a-link'],
                         'provider': {'model': 'm:cloud', 'service': 'x.service'}, 'runs': {'max_parallel': 3}})
        cfg = C.load()
        self.assertTrue(cfg['enabled'])
        self.assertEqual((cfg['threshold_pct'], cfg['windows'], cfg['bin_links']), (90, ['five_hour'], ['a-link']))
        self.assertEqual(cfg['provider']['model'], 'm:cloud')
        self.assertEqual(cfg['provider']['service'], 'x.service')
        self.assertEqual(cfg['provider']['base_url'], C.DEFAULTS['provider']['base_url'])   # untouched entry kept
        self.assertEqual(cfg['runs'], {'max_parallel': 3, 'timeout_min': 240})
        self.assertTrue(C.active(cfg))

    def test_config_wrong_type_keeps_the_default(self):
        self.set_config({'enabled': 'yes', 'threshold_pct': '85', 'tick_interval_s': -5, 'windows': 'five_hour',
                         'deny_tools': [1], 'provider': {'model': 3, 'credit_refusal_pattern': {'statuses': ['402']}},
                         'runs': {'max_parallel': True}, 'desktop': 'x', 'bin_dir': ''})
        cfg = C.load()
        defaults = C.DEFAULTS
        for key in ('enabled', 'threshold_pct', 'tick_interval_s', 'windows', 'deny_tools', 'desktop', 'runs'):
            self.assertEqual(cfg[key], defaults[key], key)
        self.assertEqual(cfg['provider'], defaults['provider'])
        self.assertEqual(cfg['bin_dir'], defaults['bin_dir'])

    def test_config_zero_where_it_would_disable_a_limit_keeps_the_default(self):
        self.set_config({'tick_interval_s': 0, 'handoff_max_calls': 0, 'windows': [], 'runs': {'max_parallel': 0}})
        cfg = C.load()
        self.assertEqual(cfg['tick_interval_s'], 120)
        self.assertEqual(cfg['handoff_max_calls'], 25)
        self.assertEqual(cfg['windows'], ['five_hour', 'seven_day'])
        self.assertEqual(cfg['runs']['max_parallel'], 2)

    def test_config_corrupt_or_missing_file_gives_the_defaults(self):
        self.assertEqual(C.load(), C.DEFAULTS)
        for raw in ('{broken', '[]', '', '{"unknown": 1}'):
            self.set_config(raw)
            self.assertEqual(C.load(), C.DEFAULTS, raw)

    def test_config_credit_refusal_pattern_is_a_status_list_plus_optional_body(self):
        self.set_config({'provider': {'credit_refusal_pattern': {'statuses': [402, 429], 'body_regex': 'credit'}}})
        self.assertEqual(C.load()['provider']['credit_refusal_pattern'], {'statuses': [402, 429], 'body_regex': 'credit'})
        self.assertEqual(C.DEFAULTS['provider']['credit_refusal_pattern'], {'statuses': [402], 'body_regex': ''})


if __name__ == '__main__':
    unittest.main()
