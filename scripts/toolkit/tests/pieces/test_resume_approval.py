"""Tests for the resume-cost-approval piece, part 1 (change resume-cost-approval, tasks 1.x to 3.x).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_resume_approval -v   (from the repository root)

Everything is synthetic: a throwaway HOME, a fake CLI registry (this very process is the live process, as the
session-nudge suite does), synthetic transcripts, synthetic usage-watch records and price tables, a fake account-switch
module and fake plan readings seeded with the design's F7 facts (five 5-hour windows that ended at about $33-50 list
price). No real session is read, asked or woken, and nothing reaches the network.
"""
import argparse
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone

from scripts.toolkit.paths import REPO_ROOT   # noqa: E402

LIB = os.path.join(REPO_ROOT, 'global', 'scripts', 'lib')
SCRIPT = os.path.join(REPO_ROOT, 'global', 'scripts', 'resume-approval')

for _path in (LIB,):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from supervisor import stopped as stopped_mod                     # noqa: E402
import resume_cost as cost                                        # noqa: E402
import resume_calibration as calibration                          # noqa: E402
import resume_ledger as ledger                                    # noqa: E402

NOW = datetime(2026, 12, 21, 5, 0, 0, tzinfo=timezone.utc).timestamp()
HOUR = 3600.0
# Synthetic price tables (per million tokens: in, cw5, cw1h, cr, out). A cold write of 130k is about 1.0 $ on Opus
# and 0.5 $ on Sonnet, as the design's D4b facts describe; nothing here is a real price.
PRICES_OPUS_COLD_1 = {'opus': [1, 1.25, 7.5, 0.75, 5], 'sonnet': [1, 1.25, 3.85, 0.385, 5]}
# An Opus cw1h weight of 13.3333 makes a cold write of 180 000 tokens cost $2.40, 6 % of a window at $0.40 per point.
PRICES_OPUS_6PCT = {'opus': [1, 1.25, 13.3333, 1.0, 5], 'sonnet': [1, 1.25, 3.85, 0.385, 5]}


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')


class Harness(unittest.TestCase):
    """One throwaway world per test: registry, transcripts, usage-watch records, account state, piece state."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='ra-')
        self.dirs = {}
        for name in ('home', 'sessions', 'projects', 'app', 'locks', 'uw-state', 'acct', 'piece', 'config', 'pause'):
            self.dirs[name] = os.path.join(self.tmp, name)
            os.makedirs(self.dirs[name])
        self.saved = {k: os.environ.get(k) for k in (
            'HOME', 'SUPERVISOR_SESSIONS_DIR', 'SUPERVISOR_APP_SESSIONS_GLOB', 'SUPERVISOR_PROJECTS_DIR',
            'SUPERVISOR_LOCK_HOME', 'SUPERVISOR_ACCOUNT_SWITCH', 'ACCOUNT_SWITCH_STATE', 'PROJECT_PAUSE_BIN',
            'FALLBACK_MODE_HOME', 'CLAUDE_TOOLKIT_CONFIG_DIR', 'RESUME_APPROVAL_STATE', 'RESUME_APPROVAL_NOW',
            'SUPERVISOR_NUDGE', 'SUPERVISOR_NOTIFY', 'CLAUDE_CODE_SESSION_ID', 'CLAUDE_SESSION_ID',
            'CLAUDE_CODE_HOST_SESSION_ID')}
        for name in ('CLAUDE_CODE_SESSION_ID', 'CLAUDE_SESSION_ID', 'CLAUDE_CODE_HOST_SESSION_ID'):
            os.environ.pop(name, None)       # the session that runs the tests is nobody in this world
        os.environ['HOME'] = self.dirs['home']
        os.environ['SUPERVISOR_SESSIONS_DIR'] = self.dirs['sessions']
        os.environ['SUPERVISOR_APP_SESSIONS_GLOB'] = os.path.join(self.dirs['app'], '*', '*', 'local_*.json')
        os.environ['SUPERVISOR_PROJECTS_DIR'] = self.dirs['projects']
        os.environ['SUPERVISOR_LOCK_HOME'] = self.dirs['locks']
        os.environ['ACCOUNT_SWITCH_STATE'] = self.dirs['acct']
        os.environ['PROJECT_PAUSE_BIN'] = self.fake_pause_bin()
        os.environ['FALLBACK_MODE_HOME'] = os.path.join(self.tmp, 'no-fallback-state')
        os.environ['CLAUDE_TOOLKIT_CONFIG_DIR'] = self.dirs['config']
        os.environ['RESUME_APPROVAL_STATE'] = self.dirs['piece']
        os.environ['RESUME_APPROVAL_NOW'] = str(NOW)
        os.environ['SUPERVISOR_NUDGE'] = ''
        os.environ['SUPERVISOR_NOTIFY'] = ''
        self.cli_id = 0
        os.environ['SUPERVISOR_ACCOUNT_SWITCH'] = self.fake_account_switch('org-seed')
        self.set_piece({'enabled': True})
        self.set_usage_watch(PRICES_OPUS_COLD_1)
        self.set_account({'account': 'acct-seed', 'org': 'org-seed'})
        self.cli_id = 0

    def tearDown(self):
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- configuration ------------------------------------------------------

    def set_piece(self, values):
        base = {'enabled': True, 'stale_after_min': 60, 'approval_valid_min': 60, 'reestimate_factor': 1.5,
                'turn_sample': 10, 'calibration_samples': 20, 'extra_usage_from_pct': 95, 'notify': True,
                'ask_from_tokens': 200000, 'ask_from_pct': 5, 'burst_tokens': 500000, 'burst_window_min': 15}
        base.update(values)
        with open(os.path.join(self.dirs['config'], 'resume-approval.json'), 'w') as fh:
            json.dump(base, fh)

    def set_usage_watch(self, prices):
        with open(os.path.join(self.dirs['config'], 'usage-watch.json'), 'w') as fh:
            json.dump({'state_dir': self.dirs['uw-state'], 'prices': prices, 'unit_label': 'units',
                       'supervisor_home': self.dirs['locks'], 'app_sessions_dir': self.dirs['app'],
                       'projects_dir': self.dirs['projects'], 'origin_text_prefixes': {}}, fh)

    def set_account(self, state):
        with open(os.path.join(self.dirs['acct'], 'state.json'), 'w') as fh:
            json.dump(state, fh)

    # -- the fake optional pieces -------------------------------------------

    def fake_pause_bin(self):
        path = os.path.join(self.dirs['pause'], 'fake-project-pause.py')
        with open(path, 'w') as fh:
            fh.write("def paused_marker(path):\n"
                    "    return {'by': 'test', 'paused_at': '2026-12-21T03:00:00Z'} "
                    "if str(path).endswith('paused-proj') else None\n")
        return path

    def fake_account_switch(self, org, usage=None):
        """A fake account-switch module: the registered account and its plan answer, no network."""
        self.cli_id += 1
        path = os.path.join(self.dirs['acct'], f'fake-account-switch-{self.cli_id}.py')
        answer = {'five_hour': {'utilization': 41, 'resets_at': iso(NOW + 2 * HOUR)},
                  'seven_day': {'utilization': 12, 'resets_at': iso(NOW + 40 * HOUR)}}
        if usage is not None:
            answer = usage
        with open(path, 'w') as fh:
            fh.write("import json\n"
                     "STATE = " + repr(os.path.join(os.environ['ACCOUNT_SWITCH_STATE'], 'state.json')) + "\n"
                     f"ORG = {org!r}\n"
                     f"USAGE = {answer!r}\n"
                     "def load(path, default):\n"
                     "    try:\n"
                     "        with open(path) as fh:\n"
                     "            return json.load(fh)\n"
                     "    except Exception:\n"
                     "        return default\n"
                     "def cli_org():\n"
                     "    return ORG\n"
                     "def usage():\n"
                     "    return USAGE\n"
                     "def usage_limit(data):\n"
                     "    return None\n")
        return path

    # -- synthetic sessions ---------------------------------------------------

    def registry(self, cli, host=None, status='idle', cwd='/tmp/ra/proj-a', pid=None):
        """A CLI registry record whose process is this very one (so it counts as alive)."""
        rec = {'sessionId': cli, 'hostSessionId': host or f'local_{cli}', 'pid': pid or os.getpid(),
               'status': status, 'cwd': cwd, 'name': f'session {cli}', 'updatedAt': NOW * 1000,
               'statusUpdatedAt': NOW * 1000}
        with open(os.path.join(self.dirs['sessions'], f'{cli}.json'), 'w') as fh:
            json.dump(rec, fh)
        return rec

    def transcript(self, cli, records, cwd='/tmp/ra/proj-a', mtime=None):
        """A synthetic transcript (one json object per line) at the place the supervision code looks for it."""
        slug = os.path.join(self.dirs['projects'], cwd.replace('/', '-').strip('-'))
        os.makedirs(slug, exist_ok=True)
        path = os.path.join(slug, cli + '.jsonl')
        with open(path, 'w') as fh:
            for rec in records:
                fh.write(json.dumps(rec) + '\n')
        os.utime(path, (mtime or NOW, mtime or NOW))
        return path

    def call(self, session, ts, ctx=130000, model='claude-sonnet-5-5', kind='main', turn=None, msg_id=None,
             out=0, in_tokens=0):
        return {'id': msg_id or f'msg-{session}-{ts}', 'ts': ts, 'model': model, 'kind': kind, 'session': session,
                'turn': turn, 'agent': None, 'in': in_tokens, 'cw5': 0, 'cw1h': 0, 'cr': 0, 'out': out, 'ctx': ctx}

    def calls_file(self, rows, day='2026-12-20'):
        os.makedirs(os.path.join(self.dirs['uw-state'], 'calls'), exist_ok=True)
        with open(os.path.join(self.dirs['uw-state'], 'calls', day + '.jsonl'), 'a') as fh:
            for row in rows:
                fh.write(json.dumps(row) + '\n')

    def backdate(self, path, epoch):
        os.utime(path, (epoch, epoch))

    # -- the F7 seed (design facts: five 5-hour windows that ended at about $33-50) ------

    def seed_windows(self, account='acct-seed', per_pair_units=(1.65, 1.9, 2.2, 2.35, 2.0), window_s=5 * HOUR,
                     start=NOW - 30 * HOUR):
        """Five consecutive 5-hour windows of `account`, each with 21 readings rising 0 -> 100 by 5 points every
        15 minutes, and one plan call between each pair of readings priced at `per_pair_units` dollars: the windows
        ended at about $33, $38, $44, $47 and $40 list price (the design's F7 facts). The newest window calibrates at
        $0.40 per point (each of its 20 pairs is $2.00 over a 5-point rise), the figure the percent scenarios are
        judged on."""
        os.makedirs(os.path.join(self.dirs['uw-state'], 'calls'), exist_ok=True)
        readings, calls = [], []
        at = start
        for index, units in enumerate(per_pair_units):
            resets_at = iso(start + (index + 1) * window_s)
            for step in range(21):
                readings.append({'at': at, 'account': account, 'window': 'five_hour', 'utilization': step * 5,
                                 'resets_at': resets_at, 'extra': None})
                if step < 20:
                    calls.append(self.call('seed-burn', at + 300, ctx=0, out=int(round(units * 1e6 / 5)),
                                           model='claude-opus-5-5', kind='main'))
                at += 900
        self.readings(readings)
        self.calls_file(calls)

    def readings(self, rows):
        os.makedirs(self.dirs['piece'], exist_ok=True)
        with open(os.path.join(self.dirs['piece'], 'readings.jsonl'), 'w') as fh:
            for row in rows:
                fh.write(json.dumps(row) + '\n')

    def read_readings(self):
        path = os.path.join(self.dirs['piece'], 'readings.jsonl')
        if not os.path.exists(path):
            return []
        with open(path) as fh:
            return [json.loads(line) for line in fh if line.strip()]

    # -- running the piece -------------------------------------------------

    def seed_stopped(self, cli, ctx, model='claude-sonnet-5-5', at=NOW - 3 * HOUR, host=None, cwd='/tmp/ra/proj-a'):
        """A stopped session (idle: its only call is three hours old) with a context of `ctx` tokens."""
        self.registry(cli, host=host, cwd=cwd)
        self.calls_file([self.call(cli, at, ctx=ctx, model=model)])
        return f'local_{cli}' if host is None else host

    def verdict_of(self, result, target):
        return next(r for r in result['results'] if r['target'] == target)

    def run_cli(self, *argv):
        env = dict(os.environ)
        proc = subprocess.run([sys.executable, SCRIPT, *argv], capture_output=True, text=True, env=env, timeout=120)
        return proc

    def admit(self, source, targets, at=NOW, text=None):
        return ledger.admit(source, targets, text=text, now=at)


# ------------------------------------------------------------------ D1: stopped

class StoppedTests(Harness):

    def test_a_session_in_a_turn_is_never_stopped(self):
        cli = 'cli-busy'
        self.registry(cli, status='busy')
        self.transcript(cli, [{'type': 'assistant', 'isApiErrorMessage': True, 'error': 'rate_limit',
                               'timestamp': iso(NOW - 3 * HOUR),
                               'message': {'model': 'claude-opus-5-5', 'usage': {}}}], mtime=NOW - 3 * HOUR)
        self.calls_file([self.call(cli, NOW - 3 * HOUR, ctx=400000)])
        self.set_account({'account': 'acct-seed', 'org': 'org-seed'})
        with open(os.path.join(self.dirs['acct'], 'event.json'), 'w') as fh:
            json.dump({'at': NOW - 60, 'from': ['a', 'b'], 'to': ['c', 'd']}, fh)
        is_stopped, reasons = stopped_mod.stopped(f'local_{cli}', now=NOW)
        self.assertFalse(is_stopped)
        self.assertEqual((), reasons)

    def test_a_recently_active_session_is_not_stopped(self):
        cli = 'cli-fresh'
        self.registry(cli)
        self.transcript(cli, [{'type': 'assistant', 'timestamp': iso(NOW - 600),
                                'message': {'model': 'claude-sonnet-5-5', 'usage': {'input_tokens': 100}}}])
        self.calls_file([self.call(cli, NOW - 600, ctx=130000)])
        is_stopped, reasons = stopped_mod.stopped(f'local_{cli}', now=NOW)
        self.assertFalse(is_stopped)
        self.assertEqual((), reasons)

    def test_a_live_session_idle_two_hours_is_stopped(self):
        cli = 'cli-idle'
        self.registry(cli)
        path = self.transcript(cli, [{'type': 'assistant', 'timestamp': iso(NOW - 2 * HOUR),
                                       'message': {'model': 'claude-sonnet-5-5', 'usage': {'input_tokens': 100}}}])
        self.backdate(path, NOW - 2 * HOUR)
        is_stopped, reasons = stopped_mod.stopped(f'local_{cli}', now=NOW)
        self.assertTrue(is_stopped)
        self.assertEqual(('idle',), reasons)

    def test_a_session_cut_by_the_limit_ten_minutes_ago_is_stopped(self):
        cli = 'cli-cut'
        self.registry(cli)
        self.transcript(cli, [{'type': 'assistant', 'isApiErrorMessage': True, 'error': 'rate_limit',
                                'timestamp': iso(NOW - 600),
                                'message': {'model': 'claude-sonnet-5-5', 'usage': {}}}])
        is_stopped, reasons = stopped_mod.stopped(f'local_{cli}', now=NOW)
        self.assertTrue(is_stopped)
        self.assertEqual(('limit-cut',), reasons)

    def test_a_session_after_an_account_switch_is_stopped(self):
        cli = 'cli-switched'
        self.registry(cli)
        self.calls_file([self.call(cli, NOW - 600, ctx=130000)])
        with open(os.path.join(self.dirs['acct'], 'event.json'), 'w') as fh:
            json.dump({'at': NOW - 300, 'from': ['a', 'b'], 'to': ['c', 'd']}, fh)
        is_stopped, reasons = stopped_mod.stopped(f'local_{cli}', now=NOW)
        self.assertTrue(is_stopped)
        self.assertEqual(('account-changed',), reasons)

    def test_a_session_of_a_paused_project_is_stopped(self):
        cli = 'cli-paused'
        self.registry(cli, cwd='/tmp/ra/paused-proj')
        self.transcript(cli, [{'type': 'assistant', 'timestamp': iso(NOW - 60),
                               'message': {'model': 'claude-sonnet-5-5', 'usage': {'input_tokens': 100}}}], cwd='/tmp/ra/paused-proj')
        is_stopped, reasons = stopped_mod.stopped(f'local_{cli}', now=NOW)
        self.assertTrue(is_stopped)
        self.assertEqual(('paused',), reasons)


# ------------------------------------------------------------------ D2: the estimate

class EstimateTests(Harness):

    def test_a_cold_opus_supervisor(self):
        cli = 'cli-opus'
        self.registry(cli)
        self.calls_file([self.call(cli, NOW - 3 * HOUR, ctx=400000, model='claude-opus-5-5')])
        self.backdate(os.path.join(self.dirs['sessions'], cli + '.json'), NOW)   # its record is not the activity
        est = cost.Estimator(now=NOW).estimate(f'local_{cli}')
        self.assertEqual('cold', est['cache'])
        self.assertEqual(400000, est['first_call']['tokens'])
        self.assertAlmostEqual(400000 * 7.5 / 1e6, est['first_call']['price'])
        self.assertEqual(400000, est['cold_tokens'])
        self.assertFalse(est['unknown'])

    def test_warm_resume_uses_the_cache_read_weight_and_never_the_output_weight(self):
        cli = 'cli-warm'
        self.registry(cli)
        self.calls_file([self.call(cli, NOW - 60, ctx=400000, model='claude-opus-5-5')])
        est = cost.Estimator(now=NOW).estimate(f'local_{cli}', info={'ids': [cli], 'reasons': []})
        self.assertEqual('warm', est['cache'])
        self.assertEqual(0, est['cold_tokens'])
        self.assertEqual(400000, est['first_call']['tokens'])
        self.assertAlmostEqual(400000 * 0.75 / 1e6, est['first_call']['price'])

    def test_the_sonnet_variant_prices_a_cold_write_whatever_the_cache_state(self):
        cli = 'cli-sonnetable'
        self.registry(cli)
        # stopped only by a limit cut ten minutes ago: the cache would be warm on its own model
        self.transcript(cli, [{'type': 'assistant', 'isApiErrorMessage': True, 'error': 'rate_limit',
                               'timestamp': iso(NOW - 600), 'message': {'model': 'claude-opus-5-5', 'usage': {}}}])
        self.calls_file([self.call(cli, NOW - 600, ctx=400000, model='claude-opus-5-5'),
                         # another session of this machine already runs on Sonnet: the word resolves to its id
                         self.call('cli-elsewhere', NOW - 3600, ctx=10000, model='claude-sonnet-5-5')])
        est = cost.Estimator(now=NOW).estimate(f'local_{cli}', model='sonnet')
        self.assertEqual('claude-sonnet-5-5', est['model'])
        self.assertEqual('cold', est['cache'])
        self.assertAlmostEqual(400000 * 3.85 / 1e6, est['first_call']['price'])

    def test_duplicated_records_count_once(self):
        cli = 'cli-dup'
        self.registry(cli)
        first = self.call(cli, NOW - 3 * HOUR, ctx=100000, model='claude-opus-5-5', msg_id='msg-dup')
        again = self.call(cli, NOW - 3 * HOUR + 60, ctx=400000, model='claude-opus-5-5', msg_id='msg-dup')
        self.calls_file([first, again])
        est = cost.Estimator(now=NOW).estimate(f'local_{cli}')
        self.assertEqual(400000, est['first_call']['tokens'])

    def test_no_records_estimate_unknown_never_zero(self):
        est = cost.Estimator(now=NOW).estimate('local_nowhere')
        self.assertTrue(est['unknown'])
        self.assertIsNone(est['first_call']['tokens'])
        self.assertIsNone(est['context'])

    def test_the_typical_turn_is_the_median_of_the_last_turns(self):
        cli = 'cli-turns'
        self.registry(cli)
        rows = []
        for index in range(12):
            turn = f'turn-{index}'
            ts = NOW - 3 * HOUR + index * 60
            rows.append(self.call(cli, ts, ctx=400000, model='claude-opus-5-5', turn=turn,
                                  msg_id=f'first-{index}', in_tokens=1000))
            rows.append(self.call(cli, ts + 30, ctx=0, model='claude-opus-5-5', turn=turn,
                                  msg_id=f'rest-{index}', in_tokens=2500, out=500))
        self.calls_file(rows)
        est = cost.Estimator(now=NOW).estimate(f'local_{cli}')
        # each turn without its first call is 2500 input + 500 output tokens; the median is the same for every turn
        self.assertEqual(3000, est['typical']['tokens'])
        self.assertAlmostEqual((2500 * 1 + 500 * 5) / 1e6, est['typical']['price'])

    def test_a_session_without_history_takes_the_median_of_its_role(self):
        # two questions sessions of the same supervision; the one asked about has no turns of its own
        os.makedirs(os.path.join(self.dirs['locks'], 'locks'), exist_ok=True)
        with open(os.path.join(self.dirs['locks'], 'locks', 'proj.json'), 'w') as fh:
            json.dump({'session_id': 'cli-sup', 'mailbox': 'cli-q-other', 'reports': None}, fh)
        with open(os.path.join(self.dirs['locks'], 'locks', 'proj2.json'), 'w') as fh:
            json.dump({'session_id': 'cli-sup2', 'mailbox': 'cli-q', 'reports': None}, fh)
        os.makedirs(self.dirs['uw-state'], exist_ok=True)
        with open(os.path.join(self.dirs['uw-state'], 'sessions.json'), 'w') as fh:
            json.dump({'cli-q': {'cwd': '/tmp/ra/proj-a'}, 'cli-q-other': {'cwd': '/tmp/ra/proj-a'}}, fh)
        rows = []
        for index in range(4):
            turn = f'qturn-{index}'
            ts = NOW - HOUR + index * 60
            rows.append(self.call('cli-q-other', ts, ctx=20000, model='claude-sonnet-5-5', turn=turn,
                                  msg_id=f'qfirst-{index}', in_tokens=100))
            rows.append(self.call('cli-q-other', ts + 30, ctx=0, model='claude-sonnet-5-5', turn=turn,
                                  msg_id=f'qrest-{index}', in_tokens=1500, out=500))
        self.calls_file(rows)
        self.registry('cli-q')
        est = cost.Estimator(now=NOW).estimate('local_cli-q')
        self.assertEqual(2000, est['typical']['tokens'])


# ------------------------------------------------------------------ D3: calibration

class CalibrationTests(Harness):

    def test_every_tick_stores_the_plan_reading_with_the_account(self):
        self.set_piece({'enabled': True})
        stored = calibration.record_reading(now=NOW)
        self.assertEqual(2, stored)
        rows = self.read_readings()
        self.assertEqual({'acct-seed'}, {r['account'] for r in rows})
        five = [r for r in rows if r['window'] == 'five_hour']
        self.assertEqual(1, len(five))
        self.assertEqual(41, five[0]['utilization'])
        self.assertEqual(iso(NOW + 2 * HOUR), five[0]['resets_at'])

    def test_nothing_is_stored_on_an_org_mismatch_or_with_the_piece_off(self):
        os.environ['SUPERVISOR_ACCOUNT_SWITCH'] = self.fake_account_switch('org-other')
        self.assertEqual(0, calibration.record_reading(now=NOW))
        self.assertEqual([], self.read_readings())
        os.environ['SUPERVISOR_ACCOUNT_SWITCH'] = self.fake_account_switch('org-seed')
        self.set_piece({'enabled': False})
        self.assertEqual(0, calibration.record_reading(now=NOW))
        self.assertEqual([], self.read_readings())

    def test_the_watchdog_tick_records_the_reading(self):
        self.set_piece({'enabled': True})
        from supervisor import watchdog
        args = argparse.Namespace(notify=False, nudge=False, dead_after=600.0, stalled_after=2700.0,
                                  stale_after=2700.0, realert_after=0.0)
        self.assertEqual(0, watchdog.cmd_watchdog_with_nudge(args))
        rows = self.read_readings()
        self.assertEqual({'acct-seed'}, {r['account'] for r in rows})
        self.assertTrue(any(r['window'] == 'five_hour' for r in rows))

    def test_a_calibrated_window_shows_the_percent(self):
        self.seed_windows()
        lines, _ = calibration.percent_lines(28.0, account='acct-seed',
                                            windows={'five_hour': {'utilization': 41, 'resets_at': iso(NOW + 2 * HOUR)}},
                                            now=NOW)
        self.assertEqual(1, len(lines))
        self.assertTrue(lines[0].startswith('5 h: ≈ 70 %'), lines[0])
        self.assertIn('ahora 41 %', lines[0])
        self.assertIn('se renueva', lines[0])

    def test_a_plan_without_a_five_hour_window_shows_only_the_weekly_one(self):
        usage = {'seven_day': {'utilization': 12, 'resets_at': iso(NOW + 40 * HOUR)}}
        os.environ['SUPERVISOR_ACCOUNT_SWITCH'] = self.fake_account_switch('org-seed', usage=usage)
        lines, _ = calibration.percent_lines(28.0, account='acct-seed', now=NOW)
        self.assertEqual(1, len(lines))
        self.assertIn('semanal', lines[0])
        self.assertNotIn('5 h', lines[0])

    def test_paid_extra_usage_near_the_limit(self):
        usage = {'seven_day': {'utilization': 98, 'resets_at': iso(NOW + 40 * HOUR)},
                 'five_hour': {'utilization': 41, 'resets_at': iso(NOW + 2 * HOUR)},
                 'extra_usage': {'is_enabled': True, 'current_spend_usd': 0.0, 'spend_limit_usd': 40.0}}
        os.environ['SUPERVISOR_ACCOUNT_SWITCH'] = self.fake_account_switch('org-seed', usage=usage)
        account, windows, extra = calibration.current_account()
        self.assertEqual('acct-seed', account)
        line = calibration.extra_usage_line(6.20, windows, extra)
        self.assertEqual('≈ 6,20 $ de uso extra; gastado 0,00 $ de 40,00 $ este mes', line)
        # and a batch under the extra-usage floor shows no such line
        usage['seven_day']['utilization'] = 60
        os.environ['SUPERVISOR_ACCOUNT_SWITCH'] = self.fake_account_switch('org-seed', usage=usage)
        _, windows, extra = calibration.current_account()
        self.assertIsNone(calibration.extra_usage_line(6.20, windows, extra))

    def test_without_enough_pairs_a_window_says_sin_calibrar(self):
        resets_at = iso(NOW + 2 * HOUR)
        self.readings([{'at': NOW - HOUR, 'account': 'acct-seed', 'window': 'five_hour', 'utilization': 41,
                        'resets_at': resets_at, 'extra': None}])
        lines, _ = calibration.percent_lines(28.0, account='acct-seed',
                                            windows={'five_hour': {'utilization': 41, 'resets_at': resets_at}},
                                            now=NOW)
        expected = '5 h: sin calibrar (ahora 41 %, se renueva ' \
            + time.strftime('%H:%M', time.localtime(NOW + 2 * HOUR)) + ')'
        self.assertEqual([expected], lines)
        # and a batch still asks: an expensive wake by tokens needs no calibration to wait for his yes
        target = self.seed_stopped('cli-uncalibrated', 240000, model='claude-opus-5-5')
        answer = self.admit('revive', [target])
        self.assertEqual('WAIT approval', self.verdict_of(answer, target)['verdict'])

    def test_calibrate_show_lists_units_per_point_with_the_sample_count(self):
        self.seed_windows()
        rows = calibration.calibrate_rows(now=NOW)
        five = [r for r in rows if r['window'] == 'five_hour']
        self.assertEqual(1, len(five))
        self.assertEqual(100, five[0]['pairs'])
        self.assertAlmostEqual(0.40, five[0]['units'], places=6)
        proc = self.run_cli('calibrate', '--show')
        self.assertEqual(0, proc.returncode)
        self.assertIn('cuenta acct-seed · 5 h: 0,40 $/punto (20 pares)', proc.stdout)

    def test_the_calibration_drops_calls_of_models_not_billed_to_the_plan(self):
        # one plan call between the readings, and one call of another provider's model that must not count
        self.readings([{'at': NOW - 3 * HOUR, 'account': 'acct-seed', 'window': 'five_hour', 'utilization': 0,
                        'resets_at': iso(NOW + 2 * HOUR), 'extra': None},
                       {'at': NOW - HOUR, 'account': 'acct-seed', 'window': 'five_hour', 'utilization': 40,
                        'resets_at': iso(NOW + 2 * HOUR), 'extra': None}])
        plan = self.call('seed-plan', NOW - 2 * HOUR, ctx=0, out=1_000_000, model='claude-opus-5-5')
        other = self.call('seed-other', NOW - 2 * HOUR + 60, ctx=0, out=1_000_000, model='glm-5.4')
        self.calls_file([plan, other])
        rows = calibration.calibrate_rows(now=NOW)
        # only the plan call counts: $5.0 over a 40-point rise is $0.125 per point (not enough pairs to calibrate,
        # but the pair itself is priced on the plan's usage only)
        five = [r for r in rows if r['window'] == 'five_hour'][0]
        self.assertEqual(1, five['pairs'])
        self.assertIsNone(five['units'])


# ------------------------------------------------------------------ D4 and D4b: the verdict

class LedgerTests(Harness):

    def test_off_grants_every_target_and_writes_nothing(self):
        self.set_piece({'enabled': False})
        target = self.seed_stopped('cli-off', 400000)
        answer = self.admit('revive', [target])
        self.assertFalse(answer['enabled'])
        self.assertEqual('GRANT', self.verdict_of(answer, target)['verdict'])
        self.assertEqual(0, ledger.exit_code(answer['results']))
        self.assertEqual([], os.listdir(self.dirs['piece']))

    def test_a_not_stopped_target_is_granted(self):
        cli = 'cli-live'
        self.registry(cli)
        self.transcript(cli, [{'type': 'assistant', 'timestamp': iso(NOW - 60),
                                'message': {'model': 'claude-sonnet-5-5', 'usage': {'input_tokens': 100}}}])
        answer = self.admit('revive', [f'local_{cli}'])
        self.assertEqual('GRANT', self.verdict_of(answer, f'local_{cli}')['verdict'])
        self.assertEqual(0, ledger.exit_code(answer['results']))
        self.assertEqual({}, ledger.pending())

    def test_a_fresh_session_after_the_limit_is_granted_below_threshold(self):
        target = self.seed_stopped('cli-fresh', 130000, model='claude-sonnet-5-5')
        answer = self.admit('nudge-limit', [target])
        row = self.verdict_of(answer, target)
        self.assertEqual('GRANT below threshold', row['verdict'])
        self.assertEqual(130000, row['tokens'])
        self.assertEqual(0, ledger.exit_code(answer['results']))
        self.assertEqual({}, ledger.pending())
        logged = ledger.log_rows()
        self.assertEqual(1, len(logged))
        self.assertEqual('GRANT below threshold', logged[0]['verdict'])
        self.assertEqual(130000, logged[0]['tokens'])
        self.assertEqual('nudge-limit', logged[0]['source'])

    def test_a_large_session_waits_for_his_approval(self):
        target = self.seed_stopped('cli-large', 240000, model='claude-opus-5-5')
        answer = self.admit('revive', [target], text='[reanimar supervisora] retoma lo que estabas haciendo')
        row = self.verdict_of(answer, target)
        self.assertEqual('WAIT approval', row['verdict'])
        self.assertEqual('tokens', row['rule'])
        self.assertEqual(75, ledger.exit_code(answer['results']))
        pending = ledger.pending()[target]
        self.assertEqual('revive', pending['source'])
        self.assertEqual(['idle'], pending['reasons'])
        self.assertIn('retoma', pending['text'])
        self.assertEqual(240000, pending['estimate']['tokens'])
        self.assertEqual('proj-a', pending['project'])

    def test_an_expensive_model_below_the_token_figure_waits(self):
        self.set_usage_watch(PRICES_OPUS_6PCT)
        self.seed_windows()
        target = self.seed_stopped('cli-pricey', 180000, model='claude-opus-5-5')
        answer = self.admit('revive', [target])
        row = self.verdict_of(answer, target)
        self.assertEqual('WAIT approval', row['verdict'])
        self.assertEqual('pct', row['rule'])
        self.assertAlmostEqual(6.0, row['pct'], places=4)

    def test_many_small_wakes_make_the_next_one_wait(self):
        targets = [self.seed_stopped(f'cli-small-{i}', 130000, model='claude-sonnet-5-5') for i in range(4)]
        for i, target in enumerate(targets[:3]):
            answer = self.admit('revive', [target], at=NOW - (10 - i) * 60)
            self.assertEqual('GRANT below threshold', self.verdict_of(answer, target)['verdict'])
        answer = self.admit('revive', [targets[3]], at=NOW)
        row = self.verdict_of(answer, targets[3])
        self.assertEqual('WAIT approval', row['verdict'])
        self.assertEqual('burst', row['rule'])
        self.assertIn('varias reanudaciones seguidas: 3 en 15 min', row['reason'])
        self.assertIn('390 000 tokens', row['reason'])
        pending = ledger.pending()[targets[3]]
        self.assertEqual({'tokens': 390000, 'count': 3}, pending['burst'])

    def test_a_warm_wake_never_reaches_the_token_figure_and_adds_nothing_to_the_sum(self):
        cli = 'cli-warm'
        self.registry(cli, cwd='/tmp/ra/paused-proj')
        self.transcript(cli, [{'type': 'assistant', 'timestamp': iso(NOW - 60),
                                'message': {'model': 'claude-opus-5-5', 'usage': {'input_tokens': 100}}}],
                        cwd='/tmp/ra/paused-proj')
        self.calls_file([self.call(cli, NOW - 60, ctx=400000, model='claude-opus-5-5')])
        target = f'local_{cli}'
        answer = self.admit('project-pause', [target])
        row = self.verdict_of(answer, target)
        self.assertEqual('GRANT below threshold', row['verdict'])
        self.assertEqual(0, row['cold_tokens'])
        # its 400 000 tokens of cache read add nothing: a cold wake right after still fits below the burst figure
        cold = self.seed_stopped('cli-after-warm', 130000, model='claude-sonnet-5-5')
        answer = self.admit('revive', [cold], at=NOW + 60)
        self.assertEqual('GRANT below threshold', self.verdict_of(answer, cold)['verdict'])

    def test_an_unknown_cost_asks(self):
        answer = self.admit('revive', ['local_unknown'])
        row = self.verdict_of(answer, 'local_unknown')
        self.assertEqual('WAIT approval', row['verdict'])
        self.assertEqual('unknown', row['rule'])
        self.assertEqual(75, ledger.exit_code(answer['results']))

    def test_ask_from_tokens_zero_asks_for_every_stopped_target(self):
        self.set_piece({'ask_from_tokens': 0})
        target = self.seed_stopped('cli-always', 130000, model='claude-sonnet-5-5')
        answer = self.admit('revive', [target])
        self.assertEqual('WAIT approval', self.verdict_of(answer, target)['verdict'])
        self.assertEqual('tokens', self.verdict_of(answer, target)['rule'])

    def test_an_approval_is_single_use(self):
        target = self.seed_stopped('cli-once', 240000, model='claude-opus-5-5')
        ledger.record_decision(target, 'approve', estimate={'tokens': 240000}, at=NOW)
        first = self.admit('revive', [target], at=NOW + 60)
        self.assertEqual('GRANT', self.verdict_of(first, target)['verdict'])
        self.assertEqual('approval', self.verdict_of(first, target)['reason'])
        second = self.admit('revive', [target], at=NOW + 300)
        self.assertEqual('WAIT approval', self.verdict_of(second, target)['verdict'])
        self.assertEqual(75, ledger.exit_code(second['results']))

    def test_the_context_grew_the_approval_is_rechecked(self):
        target = self.seed_stopped('cli-grew', 400000, model='claude-opus-5-5')
        ledger.record_decision(target, 'approve', estimate={'tokens': 200000}, at=NOW)
        answer = self.admit('revive', [target], at=NOW + 60)
        row = self.verdict_of(answer, target)
        self.assertEqual('WAIT approval', row['verdict'])
        self.assertEqual('reestimate', row['reason'])
        pending = ledger.pending()[target]
        self.assertEqual(400000, pending['estimate']['tokens'])

    def test_an_approval_within_the_factor_grants(self):
        target = self.seed_stopped('cli-within', 240000, model='claude-opus-5-5')
        ledger.record_decision(target, 'approve', estimate={'tokens': 200000}, at=NOW)
        answer = self.admit('revive', [target], at=NOW + 60)
        self.assertEqual('GRANT', self.verdict_of(answer, target)['verdict'])

    def test_an_expired_approval_waits_again(self):
        target = self.seed_stopped('cli-expired', 240000, model='claude-opus-5-5')
        ledger.record_decision(target, 'approve', estimate={'tokens': 240000}, at=NOW - 2 * HOUR)
        answer = self.admit('revive', [target], at=NOW)
        self.assertEqual('WAIT approval', self.verdict_of(answer, target)['verdict'])

    def test_a_denied_target_is_denied_until_a_newer_stopped_event(self):
        cli = 'cli-denied'
        cut = NOW - 600
        self.registry(cli)
        self.transcript(cli, [{'type': 'assistant', 'isApiErrorMessage': True, 'error': 'rate_limit',
                                'timestamp': iso(cut), 'message': {'model': 'claude-opus-5-5', 'usage': {}}}],
                        mtime=cut)
        target = f'local_{cli}'
        self.assertEqual(('limit-cut',), stopped_mod.stopped(target, now=NOW)[1])
        ledger.record_decision(target, 'deny', at=cut + 60)
        answer = self.admit('revive', [target])
        self.assertEqual('DENIED', self.verdict_of(answer, target)['verdict'])
        self.assertEqual({}, ledger.pending())
        # a new stop event (another limit cut, after his denial) asks again
        new_cut = NOW - 300
        self.transcript(cli, [{'type': 'assistant', 'isApiErrorMessage': True, 'error': 'rate_limit',
                                'timestamp': iso(new_cut), 'message': {'model': 'claude-opus-5-5', 'usage': {}}}],
                        mtime=new_cut)
        answer = self.admit('revive', [target])
        self.assertEqual('WAIT approval', self.verdict_of(answer, target)['verdict'])

    def test_a_sonnet_decision_counts_as_an_approval(self):
        target = self.seed_stopped('cli-tosonnet', 240000, model='claude-opus-5-5')
        ledger.record_decision(target, 'sonnet', estimate={'tokens': 240000}, at=NOW)
        answer = self.admit('revive', [target], at=NOW + 60)
        self.assertEqual('GRANT', self.verdict_of(answer, target)['verdict'])

    def test_the_log_lists_what_went_out_without_him(self):
        cheap = self.seed_stopped('cli-logged', 130000, model='claude-sonnet-5-5')
        self.admit('revive', [cheap])
        rows = ledger.log_rows()
        self.assertEqual(1, len(rows))
        self.assertEqual('GRANT below threshold', rows[0]['verdict'])
        proc = self.run_cli('log')
        self.assertEqual(0, proc.returncode)
        self.assertIn('GRANT below threshold local_cli-logged', proc.stdout)
        self.assertIn('130 000 tokens', proc.stdout)


# ------------------------------------------------------------------ the command line

class CommandTests(Harness):

    def test_estimate_json_and_text(self):
        cli = 'cli-cmd'
        self.registry(cli)
        self.calls_file([self.call(cli, NOW - 3 * HOUR, ctx=400000, model='claude-opus-5-5')])
        proc = self.run_cli('estimate', '--session', f'local_{cli}', '--json')
        self.assertEqual(0, proc.returncode)
        data = json.loads(proc.stdout)
        self.assertEqual(400000, data['sessions'][0]['first_call']['tokens'])
        self.assertAlmostEqual(400000 * 7.5 / 1e6, data['sessions'][0]['first_call']['price'])
        self.assertEqual('cold', data['sessions'][0]['cache'])
        proc = self.run_cli('estimate', '--session', f'local_{cli}')
        self.assertEqual(0, proc.returncode)
        self.assertIn('frío', proc.stdout)
        self.assertIn('al menos 400 000 tokens', proc.stdout)
        self.assertIn('≈ 3,00 $', proc.stdout)

    def test_admit_text_file_and_exit_codes(self):
        target = self.seed_stopped('cli-cmd-wait', 240000, model='claude-opus-5-5')
        text = os.path.join(self.tmp, 'wake.txt')
        with open(text, 'w') as fh:
            fh.write('retoma lo que estabas haciendo')
        proc = self.run_cli('admit', '--source', 'revive', '--target', target, '--text-file', text, '--json')
        self.assertEqual(75, proc.returncode)
        data = json.loads(proc.stdout)
        self.assertEqual('WAIT approval', data['results'][0]['verdict'])
        self.assertIn('retoma', ledger.pending()[target]['text'])
        cheap = self.seed_stopped('cli-cmd-cheap', 130000, model='claude-sonnet-5-5')
        proc = self.run_cli('admit', '--source', 'revive', '--target', cheap)
        self.assertEqual(0, proc.returncode)
        self.assertIn('GRANT below threshold', proc.stdout)

    def test_admit_off_grants_every_target(self):
        self.set_piece({'enabled': False})
        target = self.seed_stopped('cli-cmd-off', 240000, model='claude-opus-5-5')
        proc = self.run_cli('admit', '--source', 'revive', '--target', target, '--json')
        self.assertEqual(0, proc.returncode)
        self.assertIn('"verdict": "GRANT"', proc.stdout)
        self.assertEqual([], os.listdir(self.dirs['piece']))


if __name__ == '__main__':
    unittest.main()
