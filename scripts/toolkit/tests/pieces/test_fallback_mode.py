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
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT

SCRIPT = str(REPO_ROOT / 'global/scripts/fallback-mode')
LIB = str(REPO_ROOT / 'global/scripts/lib')
CONFIG_FILE = REPO_ROOT / 'global/config/fallback-mode.json'
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from fallback_mode import config as C  # noqa: E402
from fallback_mode import decide as D  # noqa: E402
from fallback_mode import notify as N  # noqa: E402
from fallback_mode import provider as P  # noqa: E402
from fallback_mode import reader as R  # noqa: E402
from fallback_mode import state as S  # noqa: E402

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


def slurp(path):
    with open(path) as fh:
        return fh.read()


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


# A stand-in for the account-switch script, with the helpers the module uses. Its behaviour comes from stub.json next
# to it, and every helper appends its name to calls.log, so a test can say which ones ran (and how often).
ACCOUNT_SWITCH_STUB = """
import json, os
HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, 'account-state.json')
USAGE_FRESH = 60
def _conf():
    with open(os.path.join(HERE, 'stub.json')) as fh:
        return json.load(fh)
def _log(*what):
    with open(os.path.join(HERE, 'calls.log'), 'a') as fh:
        fh.write(' '.join(str(w) for w in what) + chr(10))
def load(path, default):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default
def cli_token():
    return _conf().get('token', 'synthetic-token-1')
def cli_org():
    _log('cli_org')
    return _conf().get('cli_org')
def usage():
    _log('usage', 'fresh=%s' % USAGE_FRESH)
    return _conf().get('usage')
def usage_limit(data):
    return None
def transcript_limit(since):
    _log('transcript_limit', int(since))
    return _conf().get('refusal')
"""


class AccountBase(Base):
    """Base plus a stub account-switch the module loads through FALLBACK_MODE_ACCOUNT_SWITCH."""

    def setUp(self):
        super().setUp()
        self.acct_dir = os.path.join(self.tmp, 'acct')
        os.makedirs(self.acct_dir)
        self.acct_path = os.path.join(self.acct_dir, 'account-switch')
        with open(self.acct_path, 'w') as fh:
            fh.write(ACCOUNT_SWITCH_STUB)
        patch = mock.patch.dict(os.environ, {'FALLBACK_MODE_ACCOUNT_SWITCH': self.acct_path})
        patch.start()
        self.addCleanup(patch.stop)
        self.account(app_org='org-a', cli_org='org-a')

    def account(self, app_org='org-a', cli_org='org-a', usage=None, refusal=None, token='synthetic-token-1'):
        with open(os.path.join(self.acct_dir, 'stub.json'), 'w') as fh:
            json.dump({'cli_org': cli_org, 'usage': usage, 'refusal': refusal, 'token': token}, fh)
        with open(os.path.join(self.acct_dir, 'account-state.json'), 'w') as fh:
            json.dump({'org': app_org} if app_org else {}, fh)

    def calls(self):
        try:
            with open(os.path.join(self.acct_dir, 'calls.log')) as fh:
                return fh.read().split('\n')[:-1]
        except OSError:
            return []


class ReaderTests(AccountBase):
    def test_reader_trusted_reading_for_the_apps_account(self):
        self.account(usage=usage_answer(five=40))
        got = R.read(cfg_of(), NOW)
        self.assertTrue(got['trusted'])
        self.assertEqual((got['usage']['five_hour']['utilization'], got['problem'], got['at']), (40, None, NOW))
        self.assertRegex(got['key'], r'^[0-9a-f]{16}$')
        self.assertNotIn('synthetic-token-1', json.dumps(got))   # a hash of the token, never the token

    def test_reader_organisation_mismatch_is_not_trusted_and_asks_no_usage(self):
        self.account(app_org='org-a', cli_org='org-b', usage=usage_answer(five=99))
        got = R.read(cfg_of(), NOW)
        self.assertEqual((got['trusted'], got['usage'], got['problem']), (False, None, 'org-mismatch'))
        self.assertNotIn('usage', [c.split()[0] for c in self.calls()])
        self.assertIn('not measurable below 100 %', R.PROBLEMS['org-mismatch'])

    def test_reader_unknown_app_organisation_is_not_trusted(self):
        self.account(app_org=None, cli_org='org-a', usage=usage_answer(five=99))
        self.assertEqual(R.read(cfg_of(), NOW)['problem'], 'org-mismatch')

    def test_reader_refusal_is_read_even_when_organisations_differ(self):
        self.account(app_org='org-a', cli_org='org-b', refusal={'until': NOW + H, 'what': 'seven_day'})
        got = R.read(cfg_of(), NOW)
        self.assertEqual(got['refusal'], {'until': NOW + H, 'what': 'seven_day'})
        self.assertIn(f'transcript_limit {int(NOW - cfg_of()["refusal_lookback_s"])}', self.calls())

    def test_reader_refusal_whose_reset_has_passed_is_dropped(self):
        self.account(refusal={'until': NOW - 5, 'what': 'five_hour'}, usage=usage_answer(five=1))
        self.assertIsNone(R.read(cfg_of(), NOW)['refusal'])

    def test_reader_absent_accounts_module(self):
        os.unlink(self.acct_path)
        got = R.read(cfg_of(), NOW)
        self.assertEqual((got['trusted'], got['usage'], got['refusal'], got['problem']),
                         (False, None, None, 'accounts-missing'))

    def test_reader_broken_accounts_module_never_raises(self):
        with open(self.acct_path, 'w') as fh:
            fh.write('def (:\n')
        self.assertEqual(R.read(cfg_of(), NOW)['problem'], 'accounts-error')
        with open(self.acct_path, 'w') as fh:
            fh.write('raise RuntimeError("boom")\n')
        self.assertEqual(R.read(cfg_of(), NOW)['problem'], 'accounts-error')

    def test_reader_endpoint_without_an_answer(self):
        self.account(usage=None)
        got = R.read(cfg_of(), NOW)
        self.assertEqual((got['trusted'], got['problem']), (False, 'no-reading'))

    def test_reader_fresh_ignores_the_cache_age_and_restores_it(self):
        self.account(usage=usage_answer(five=10))
        R.read(cfg_of(), NOW)
        R.read(cfg_of(), NOW, fresh=True)
        R.read(cfg_of(), NOW)
        self.assertEqual([c for c in self.calls() if c.startswith('usage')],
                         ['usage fresh=60', 'usage fresh=0', 'usage fresh=60'])

    def test_reader_organisation_is_cached_per_account_and_asked_again_after_a_switch(self):
        self.account(usage=usage_answer(five=10))
        for _ in range(3):
            R.read(cfg_of(), NOW)
        self.assertEqual(self.calls().count('cli_org'), 1)
        self.account(usage=usage_answer(five=10), token='synthetic-token-2')   # the CLI logged into another account
        R.read(cfg_of(), NOW + 10)
        self.assertEqual(self.calls().count('cli_org'), 2)
        R.read(cfg_of(), NOW + 10 + R.ORG_CACHE_TTL_S + 1)
        self.assertEqual(self.calls().count('cli_org'), 3)
        with open(os.path.join(self.state_dir, 'org-cache.json')) as fh:
            self.assertNotIn('synthetic-token', fh.read())


class StateTests(Base):
    def test_state_write_is_atomic_and_complete(self):
        S.write({'mode': 'fallback', 'episode': 2, 'since': NOW, 'reason': {'kind': 'refusal'}, 'extra': 'dropped'}, NOW + 5)
        self.assertEqual(sorted(os.listdir(self.state_dir)), ['state.json'])   # no temporary file left behind
        data = json.loads(slurp(S.state_file()))
        self.assertEqual((data['mode'], data['episode'], data['written_at']), ('fallback', 2, NOW + 5))
        self.assertNotIn('extra', data)
        self.assertEqual(stat.S_IMODE(os.stat(S.state_file()).st_mode), 0o600)

    def test_state_failed_write_leaves_the_old_file_and_no_temporary(self):
        S.write({'mode': 'fallback', 'episode': 1}, NOW)
        with mock.patch('os.replace', side_effect=OSError('disk')):
            with self.assertRaises(OSError):
                S.write({'mode': 'anthropic', 'episode': 9}, NOW + 1)
        self.assertEqual(json.loads(slurp(S.state_file()))['episode'], 1)
        self.assertEqual(os.listdir(self.state_dir), ['state.json'])

    def test_state_fresh_file_is_used(self):
        S.write({'mode': 'fallback', 'episode': 3}, NOW)
        got = S.read(NOW + 599, 600)
        self.assertEqual((got['mode'], got['episode'], got['unusable']), ('fallback', 3, None))

    def test_state_stale_reads_as_anthropic(self):
        S.write({'mode': 'fallback', 'episode': 3}, NOW)
        got = S.read(NOW + 20 * 60, 600)
        self.assertEqual((got['mode'], got['unusable'], got['stored_mode']), ('anthropic', 'stale', 'fallback'))

    def test_state_missing_and_corrupt_read_as_anthropic(self):
        self.assertEqual(S.read(NOW, 600)['unusable'], 'missing')
        os.makedirs(self.state_dir)
        for raw in ('{broken', '[]', '"x"', ''):
            with open(S.state_file(), 'w') as fh:
                fh.write(raw)
            got = S.read(NOW, 600)
            self.assertEqual((got['mode'], got['unusable']), ('anthropic', 'corrupt'), raw)

    def test_state_unknown_mode_or_no_timestamp_is_not_trusted(self):
        os.makedirs(self.state_dir)
        for data in ({'mode': 'weird', 'written_at': NOW}, {'mode': 'fallback'}):
            with open(S.state_file(), 'w') as fh:
                json.dump(data, fh)
            self.assertEqual(S.read(NOW, 600)['mode'], 'anthropic', data)

    def test_state_flag_exists_exactly_while_in_fallback_or_forced(self):
        flag = S.flag_file()
        self.assertTrue(S.sync_flag({'mode': 'fallback'}, NOW))
        self.assertTrue(os.path.exists(flag))
        self.assertFalse(S.sync_flag({'mode': 'anthropic'}, NOW))
        self.assertFalse(os.path.exists(flag))
        forced = {'mode': 'anthropic', 'forced': {'until': NOW + 60, 'session': 'S'}}
        self.assertTrue(S.sync_flag(forced, NOW))
        self.assertTrue(os.path.exists(flag))
        self.assertFalse(S.sync_flag(forced, NOW + 61))   # expired
        self.assertFalse(os.path.exists(flag))
        self.assertFalse(S.sync_flag({'mode': 'anthropic'}, NOW))   # nothing to remove is fine

    def test_state_forced_scope_applies_only_to_its_session(self):
        scoped = {'mode': 'anthropic', 'forced': {'until': NOW + 60, 'session': 'S'}}
        self.assertTrue(S.in_fallback(scoped, NOW, 'S'))
        self.assertFalse(S.in_fallback(scoped, NOW, 'T'))
        self.assertFalse(S.in_fallback(scoped, NOW), 'the machine-level callers ignore a session-scoped force')
        everyone = {'mode': 'anthropic', 'forced': {'until': NOW + 60}}
        self.assertTrue(S.in_fallback(everyone, NOW) and S.in_fallback(everyone, NOW, 'T'))
        self.assertFalse(S.in_fallback(everyone, NOW + 60))
        self.assertTrue(S.in_fallback({'mode': 'fallback'}, NOW, 'T'))

    def test_state_flips_log_appends_one_line_per_flip(self):
        S.log_flip(NOW, 'enter', 1, 'five_hour at 86 %')
        S.log_flip(NOW + 60, 'exit', 1, 'usage recovered')
        lines = slurp(S.flips_log()).splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn('enter episode=1 five_hour at 86 %', lines[0])
        self.assertTrue(lines[0].endswith('five_hour at 86 %') and lines[0][:4].isdigit())


class NoticeTests(Base):
    def routines_stub(self, code=0):
        return self.stub('routines', f'printf "%s|%s|%s\\n" "$1" "$2" "$3" >> "{self.tmp}/routines.log"; exit {code}')

    def notify_send_stub(self):
        return self.stub('notify-send', f'printf "%s\\n" "$*" >> "{self.tmp}/notify-send.log"')

    def logged(self, name):
        try:
            return slurp(os.path.join(self.tmp, name)).splitlines()
        except OSError:
            return []

    def only_stubs_on_path(self):
        patch = mock.patch.dict(os.environ, {'PATH': self.bin, 'FALLBACK_MODE_ROUTINES': ''})
        patch.start()
        self.addCleanup(patch.stop)

    def test_notice_goes_through_routines_when_it_exists(self):
        self.routines_stub()
        self.notify_send_stub()
        self.only_stubs_on_path()
        reason = {'kind': 'window', 'window': 'five_hour', 'utilization': 86, 'resets_at': 'T'}
        self.assertEqual(N.announce('enter', NOW, 1, reason), 'routines')
        self.assertEqual(len(self.logged('routines.log')), 1)
        self.assertTrue(self.logged('routines.log')[0].startswith('notify|Automatic work moved'))
        self.assertEqual(self.logged('notify-send.log'), [])

    def test_notice_falls_back_to_notify_send(self):
        self.notify_send_stub()
        self.only_stubs_on_path()
        self.assertEqual(N.announce('exit', NOW, 1, {'kind': 'recovered'}), 'notify-send')
        self.assertIn('Back on the plan', self.logged('notify-send.log')[0])

    def test_notice_a_failing_routines_falls_back_to_notify_send(self):
        self.routines_stub(code=1)
        self.notify_send_stub()
        self.only_stubs_on_path()
        self.assertEqual(N.announce('exit', NOW, 1, {'kind': 'recovered'}), 'notify-send')

    def test_notice_no_notifier_still_logs_the_flip(self):
        self.only_stubs_on_path()
        self.assertIsNone(N.announce('enter', NOW, 2, {'kind': 'refusal', 'window': 'five_hour', 'resets_at': 1}))
        self.assertIn('enter episode=2', slurp(S.flips_log()))

    def test_notice_enter_text_says_what_moved_what_stays_and_asks_nothing(self):
        title, text = N.texts('enter', {'kind': 'window', 'window': 'seven_day', 'utilization': 90, 'resets_at': 'T'})
        self.assertIn('fallback model', title)
        for needle in ('Automatic work', 'stays on the plan', 'desktop app', 'claude-desktop-provider', 'seven_day'):
            self.assertIn(needle, text)
        self.assertNotIn('?', text)

    def test_notice_texts_name_no_provider_or_model(self):
        for kind in ('enter', 'exit', 'provider-down', 'provider-up'):
            self.assertNotRegex(' '.join(N.texts(kind, {'kind': 'recovered'})).lower(), r'kimi|ollama|moonshot')


class HealthServer:
    """A stub provider on 127.0.0.1 with an OS-chosen port: it answers 200 while the file `up` exists, else 503, and
    counts the requests it got. Nothing but the health path is ever answered."""

    def __init__(self, up_file):
        outer = self
        self.requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                outer.requests.append(self.path)
                code = 200 if os.path.exists(up_file) else 503
                self.send_response(code)
                self.end_headers()
                self.wfile.write(b'{}')

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self):
        return f'http://127.0.0.1:{self.server.server_address[1]}/api/version'

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)


class ProviderTests(Base):
    def server(self):
        self.up_file = os.path.join(self.tmp, 'up')
        server = HealthServer(self.up_file)
        self.addCleanup(server.close)
        return server

    def provider_cfg(self, url, wait=1):
        return cfg_of(provider=dict(C.load()['provider'], model='m:cloud', health_url=url, service='stub.service',
                                    start_wait_s=wait))

    def systemctl_stub(self, touch_up=False):
        body = f'echo "$*" >> "{self.tmp}/systemctl.log"' + (f'; : > "{self.tmp}/up"' if touch_up else '')
        self.stub('systemctl', body)

    def systemctl_calls(self):
        try:
            return slurp(os.path.join(self.tmp, 'systemctl.log')).splitlines()
        except OSError:
            return []

    def test_provider_answering_is_ok_and_nothing_is_started(self):
        server = self.server()
        open(self.up_file, 'w').close()
        self.systemctl_stub()
        with mock.patch.dict(os.environ, {'PATH': self.bin}):
            self.assertEqual(P.check(self.provider_cfg(server.url)), {'ok': True, 'started': False})
        self.assertEqual(self.systemctl_calls(), [])
        self.assertEqual(server.requests, ['/api/version'])   # a metadata GET only

    def test_provider_down_starts_the_service_once_and_probes_again(self):
        server = self.server()
        self.systemctl_stub(touch_up=True)   # starting the service makes the stub answer
        with mock.patch.dict(os.environ, {'PATH': self.bin}):
            got = P.check(self.provider_cfg(server.url))
        self.assertEqual(got, {'ok': True, 'started': True})
        self.assertEqual(self.systemctl_calls(), ['--user start stub.service'])

    def test_provider_that_stays_down_is_not_ok_and_the_service_is_started_only_once(self):
        server = self.server()
        self.systemctl_stub()
        with mock.patch.dict(os.environ, {'PATH': self.bin}):
            got = P.check(self.provider_cfg(server.url, wait=1))
        self.assertEqual(got, {'ok': False, 'started': True})
        self.assertEqual(self.systemctl_calls(), ['--user start stub.service'])

    def test_provider_refusing_connections_is_not_ok(self):
        server = self.server()
        url = server.url
        server.close()   # the port now refuses connections
        self.systemctl_stub()
        with mock.patch.dict(os.environ, {'PATH': self.bin}):
            self.assertFalse(P.check(self.provider_cfg(url, wait=1))['ok'])

    def test_provider_without_systemctl_is_not_ok_and_does_not_raise(self):
        server = self.server()
        with mock.patch.dict(os.environ, {'PATH': self.bin}):   # no systemctl stub on this PATH
            self.assertEqual(P.check(self.provider_cfg(server.url)), {'ok': False, 'started': False})

    def test_provider_check_without_start_never_touches_systemctl(self):
        server = self.server()
        self.systemctl_stub(touch_up=True)
        with mock.patch.dict(os.environ, {'PATH': self.bin}):
            self.assertEqual(P.check(self.provider_cfg(server.url), start=False), {'ok': False, 'started': False})
        self.assertEqual(self.systemctl_calls(), [])

    def test_provider_a_change_to_false_notices_once_per_episode(self):
        self.assertEqual(P.change(True, False, 3, None), 'down')
        self.assertEqual(P.change(None, False, 3, None), 'down')
        self.assertIsNone(P.change(False, False, 3, 3))
        self.assertIsNone(P.change(True, False, 3, 3), 'already told in this episode')
        self.assertEqual(P.change(True, False, 4, 3), 'down', 'a new episode tells again')
        self.assertEqual(P.change(False, True, 4, 4), 'up')
        self.assertIsNone(P.change(True, True, 4, 4))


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
