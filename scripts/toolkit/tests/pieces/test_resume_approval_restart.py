"""Tests for the resume approval after the app or the machine restarts (change resume-cost-after-restart).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_resume_approval_restart -v   (from the repository root)

The digest of the call records answers what a reading of the files answers, whatever happened to either of them; a
cleared session is estimated as a fresh start and one that merely cannot be read stays unknown; a slow target does not
keep the others without an answer; and what the app's own closing stopped resumes without asking only when the machine
says so. Everything is synthetic and in a throwaway home: no real session, no network, no real process table.
"""
import json
import os
import random
import re
import statistics
import subprocess
import sys
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_resume_approval import HOUR, LIB, NOW, SCRIPT, Harness, iso
from scripts.toolkit.tests.pieces.test_resume_approval_app_record import DeadSessionHarness
from scripts.toolkit.tests.pieces.test_resume_approval_speed import SLOW

if LIB not in sys.path:
    sys.path.insert(0, LIB)
from supervisor import app_death, resume_admit   # noqa: E402
import resume_calibration as calibration         # noqa: E402
import resume_cost as cost                       # noqa: E402
import resume_digest as digest                   # noqa: E402
import resume_ledger as ledger                   # noqa: E402

MODELS = ['claude-opus-5-5', 'claude-sonnet-5-5', 'claude-sonnet-5-4', 'glm-5.4']


def set_env(case, **values):
    """Variables of one test, put back by the harness's own `tearDown`. A `mock.patch.dict` stopped by a cleanup would run
    after it and bring back the harness's HOME and config folder for the tests that follow in the same process."""
    for key, value in values.items():
        case.saved.setdefault(key, os.environ.get(key))
        os.environ[key] = value


# ------------------------------------------------------------------ the digest answers what the files answer

class DigestTests(Harness):

    def setUp(self):
        super().setUp()
        self.rng = random.Random(11)
        self.sessions = [f'cli-{n}' for n in range(8)]
        for session in self.sessions:
            self.registry(session)
        with open(os.path.join(self.dirs['uw-state'], 'sessions.json'), 'w') as fh:
            json.dump({s: {'cwd': '/tmp/ra/proj-a'} for s in self.sessions}, fh)
        self.two_accounts()
        for day in ('2026-12-18', '2026-12-19', '2026-12-20'):
            self.calls_file(self.rows(150), day=day)
        self.calls = os.path.join(self.dirs['uw-state'], 'calls')
        self.today = os.path.join(self.calls, '2026-12-20.jsonl')
        self.folder = os.path.join(self.dirs['piece'], digest.FOLDER)

    def two_accounts(self):
        rows = []
        for account, window in (('acct-seed', 'five_hour'), ('acct-seed', 'seven_day'), ('acct-two', 'five_hour')):
            rows += [{'at': NOW - 60000 + step * 1500, 'account': account, 'window': window, 'utilization': step * 2,
                      'resets_at': iso(NOW + HOUR), 'extra': None} for step in range(40)]
        self.readings(sorted(rows, key=lambda r: r['at']))
        self.set_piece({'calibration_samples': 5, 'required_sonnet': 'claude-sonnet-5-3', 'ask_from_pct': 1000})

    def rows(self, count):
        """Calls as the collector writes them and worse: an id written more than once, in several files, in several
        sessions, going back in time, after `now` (one session), with fields missing."""
        rng, rows = self.rng, []
        for _ in range(count):
            session = rng.choice(self.sessions)
            row = self.call(session, NOW - rng.randrange(-3000 if session == 'cli-0' else 4000, 60000) + rng.choice([0, 0.25, 0.5]),
                            ctx=rng.randrange(1000, 400000), model=rng.choice(MODELS), kind=rng.choice(['main'] * 3 + ['subagent']),
                            turn=rng.choice([None, f'{session}-t{rng.randrange(6)}']), msg_id=f'm{rng.randrange(300)}',
                            out=rng.randrange(0, 90000), in_tokens=rng.randrange(0, 5000))
            row.update(cw5=rng.randrange(0, 9000), cw1h=rng.randrange(0, 9000), cr=rng.randrange(0, 90000))
            for field in ('ctx', 'cr', 'turn'):
                if rng.random() < 0.1:
                    del row[field]
            rows.append(row)
        return rows

    # -- the same questions, answered three ways --------------------------------

    def answers(self, folder=True):
        """Everything a verdict is made of, from the digests (or, without `folder`, parsing every file)."""
        for name in ('decisions.log', 'pending.json', 'approvals.json'):
            if os.path.exists(os.path.join(self.dirs['piece'], name)):
                os.remove(os.path.join(self.dirs['piece'], name))
        with mock.patch.object(cost, '_digest_folder', cost._digest_folder if folder else lambda: None):
            with cost.records_scope():
                estimator = cost.Estimator(now=NOW)
                targets = [f'local_{s}' for s in self.sessions]
                return {'estimates': [estimator.estimate(t) for t in targets],
                        'on a model': [estimator.estimate(t, model='sonnet') for t in targets],
                        'required': estimator.required_sonnet,
                        'calibration': calibration.calibrate_rows(now=NOW),
                        'intervals': [cost.plan_units_between(NOW - 1700 * k, NOW - 1700 * k + 900 * (1 + k % 7))
                                      for k in range(1, 30)],
                        'last': [cost.last_call_ts([s]) for s in self.sessions],
                        'verdicts': ledger.admit('revive', targets, now=NOW, peek=True)}

    def by_the_files(self):
        """The figures of the same questions, read straight from the files the way usage-watch reads them."""
        from usage_watch import data as usage_data
        cfg, piece = cost.usage_config(), cost.load()
        data = usage_data.Data(cfg, NOW)

        def figures(session):
            turns = {}
            for call in data.calls:
                if call.get('session') == session and call.get('kind') == 'main' and call.get('turn'):
                    turns.setdefault(call['turn'], []).append(call)
            out = [(sum(c['tokens'] for c in group[1:]), sum(c['units'] for c in group[1:]), group[-1]['ts'])
                   for group in turns.values() if len(group) > 1]
            return sorted(out, key=lambda t: t[2])
        estimates = []
        for session in self.sessions:
            main = [c for c in data.calls if c.get('session') == session and c.get('kind') == 'main']
            context = main[-1].get('ctx') if main else None
            if main and context is None:
                context = sum(int(main[-1].get(k) or 0) for k in ('in', 'cw5', 'cw1h', 'cr'))
            found = figures(session)
            if not found and session in data.info:
                order = dict.fromkeys(c['session'] for c in data.calls if c.get('kind') == 'main' and c.get('turn'))
                found = [f for s in order if data.session(s)['role'] == data.info[session]['role'] for f in figures(s)]
            picked = found[-piece['turn_sample']:]
            estimates.append((context, main[-1]['model'] if main else None,
                              (statistics.median(t[0] for t in picked), statistics.median(t[1] for t in picked))
                              if picked else None))

        def interval(start, end):
            total, seen = 0.0, 0
            for call in usage_data.read_calls(cfg['state_dir'], end).values():
                if start < call['ts'] <= end and call['model'].startswith('claude-'):
                    weights = usage_data.price_of(call['model'], cfg['prices'])
                    total += sum(int(call.get(k) or 0) * w for k, w in zip(usage_data.TOKENS, weights)) / 1e6
                    seen += 1
            return total if seen else None
        newest = {}
        for call in data.calls:
            if 'sonnet' in call['model']:
                newest[call['model']] = max(newest.get(call['model'], 0), call['ts'])
        return {'estimates': estimates, 'sonnet': max(newest, key=newest.get),
                'intervals': [interval(NOW - 1700 * k, NOW - 1700 * k + 900 * (1 + k % 7)) for k in range(1, 30)],
                'last': [max((r['ts'] for r in usage_data._records(cfg['state_dir'], 'calls') if r['session'] == s),
                             default=None) for s in self.sessions]}

    def check(self, what):
        """The digest as it is on disk, the digest just written, no digest and the files themselves: one answer."""
        first, again, plain, files = self.answers(), self.answers(), self.answers(folder=False), self.by_the_files()
        self.assertEqual(plain, first, what)
        self.assertEqual(plain, again, what)
        got = [(e['context'], e['model'], (e['typical']['tokens'], e['typical']['price']) if e['typical'] else None)
               for e in first['estimates']]
        self.assertEqual(files['estimates'], got, what)
        self.assertEqual(files['intervals'], first['intervals'], what)
        self.assertEqual(files['last'], first['last'], what)
        self.assertEqual({files['sonnet']}, {e['model'] for e in first['on a model']}, what)
        return first

    def digests(self):
        return sorted(os.path.join(self.folder, name) for name in os.listdir(self.folder))

    # -- and what can happen to them ---------------------------------------------

    def test_generated_records_give_the_same_answers_with_and_without_digests(self):
        answers = self.check('first')
        self.assertTrue(any(e['typical'] for e in answers['estimates']))
        self.assertTrue(any(row['units'] for row in answers['calibration']), 'nothing was calibrated')
        self.assertEqual({'acct-seed', 'acct-two'}, {row['account'] for row in answers['calibration']})
        self.assertGreater(len({r['verdict'] for r in answers['verdicts']['results']}), 1)

    def test_a_session_without_history_takes_the_median_of_its_role(self):
        self.sessions.append('cli-new')
        self.registry('cli-new')
        with open(os.path.join(self.dirs['uw-state'], 'sessions.json'), 'w') as fh:
            json.dump({s: {'cwd': '/tmp/ra/proj-a'} for s in self.sessions}, fh)
        self.calls_file([{**self.call('cli-new', NOW - 9000, ctx=5000), 'turn': None}])
        self.assertIsNotNone(self.check('role')['estimates'][-1]['typical'])

    def test_a_file_that_grows_is_read_from_where_it_was_left(self):
        self.check('before')
        size = os.path.getsize(self.today)
        for n in range(4):
            self.calls_file(self.rows(20), day='2026-12-20')
            read, parse = [], digest.Day._add_lines
            with mock.patch.object(digest.Day, '_add_lines', lambda day, data: (read.append(len(data)), parse(day, data))[1]):
                self.answers()
            self.assertEqual(os.path.getsize(self.today) - size, sum(read), 'more than the new lines was parsed')
            size = os.path.getsize(self.today)
            self.check(f'growth {n}')

    def test_an_unfinished_last_line_counts_when_it_is_whole(self):
        whole = json.dumps(self.call('cli-1', NOW - 5, ctx=77777, msg_id='late'))
        self.check('before')
        with open(self.today, 'a') as fh:
            fh.write(whole[:40])
        self.check('half a line')
        with open(self.today, 'a') as fh:
            fh.write(whole[40:])
        self.assertEqual(77777, self.check('whole, without its newline')['estimates'][1]['context'])
        with open(self.today, 'a') as fh:
            fh.write('\n' + json.dumps(self.call('cli-1', NOW - 4, ctx=88888, msg_id='later')) + '\nnot json\n[1]\n')
        self.assertEqual(88888, self.check('more lines')['estimates'][1]['context'])

    def test_a_rewritten_file_is_read_whole_again(self):
        self.check('before')
        stat = os.stat(self.today)
        with open(self.today) as fh:
            text = fh.read()
        swapped = text.replace('claude-opus-5-5', 'claude-OPUS-5-5').replace('claude-sonnet-5-5', 'claude-opus-5-5   ')
        self.assertNotEqual(text, swapped)
        with open(self.today, 'w') as fh:                    # the same path and time, other content
            fh.write(re.sub(r'claude-OPUS-5-5', 'claude-sonnet-5-5', swapped).replace('claude-opus-5-5   ', 'claude-opus-5-5'))
        os.utime(self.today, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.check('rewritten')
        with open(self.today, 'w') as fh:                    # rewritten and longer: the old end is not a place to go on
            fh.write('\n'.join(reversed(text.splitlines())) + '\n' + text)
        self.check('rewritten and longer')
        with open(self.today, 'w') as fh:
            fh.write(text[:len(text) // 3])
        self.check('shorter')

    def test_a_digest_that_does_not_hold_is_ignored_and_rebuilt(self):
        self.check('before')
        for name, damage in (('a changed byte', lambda d: d[:-9] + bytes([d[-9] ^ 1]) + d[-8:]),
                             ('cut short', lambda d: d[:len(d) // 2]), ('empty', lambda d: b''),
                             ('noise', lambda d: b'\x00\xff' * 300),
                             ('another format', lambda d: d.replace(b'resume-digest 1 ', b'resume-digest 0 ', 1))):
            for path in self.digests():
                with open(path, 'rb') as fh:
                    data = fh.read()
                with open(path, 'wb') as fh:
                    fh.write(damage(data))
            self.check(name)
            with open(self.digests()[0], 'rb') as fh:
                self.assertIsNotNone(digest.Day.parse(fh.read(), os.path.join(self.calls, '2026-12-18.jsonl')), name)

    def test_a_digest_that_cannot_be_written_changes_nothing(self):
        with open(self.folder, 'w') as fh:
            fh.write('a file where the folder should be')
        self.check('no folder')

    def test_digests_are_private_and_go_with_their_file(self):
        self.check('before')
        self.assertEqual(0o700, os.stat(self.folder).st_mode & 0o777)
        self.assertEqual({0o600}, {os.stat(path).st_mode & 0o777 for path in self.digests()})
        self.assertEqual(3, len(self.digests()))
        os.remove(os.path.join(self.calls, '2026-12-18.jsonl'))
        self.check('a day is gone')
        self.assertEqual(2, len(self.digests()))

    def test_processes_that_write_them_at_once_answer_the_same(self):
        argv = [sys.executable, SCRIPT, 'estimate', '--json', '--session', *(f'local_{s}' for s in self.sessions)]
        running = [subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(4)]
        out = [process.communicate(timeout=100) for process in running]
        self.assertEqual([0] * 4, [process.returncode for process in running], out[0][1][-600:])
        self.assertEqual(1, len({stdout for stdout, _ in out}))
        self.assertEqual(3, len(self.digests()))            # and nothing half written left behind
        self.assertEqual(self.answers(folder=False)['estimates'],
                         [{k: tuple(v) if isinstance(v, tuple) else v for k, v in row.items()
                           if k not in ('pct_lines', 'extra_usage')} for row in json.loads(out[0][0])['sessions']])
        self.check('after')


# ------------------------------------------------------------------ a cleared session is a fresh start

class FreshStartTests(DeadSessionHarness):

    LOCAL = 'local_cleared'

    def cleared(self, record=None, marker=None, cli=None):
        """The app's record of a session without a conversation, and its recycling marker."""
        self.app_record(self.LOCAL, cli, self.repo('proj-a'))
        path = os.path.join(self.dirs['app'], 'acct0', 'org', self.LOCAL + '.json')
        with open(path) as fh:
            rec = json.load(fh)
        rec.update({'model': 'claude-sonnet-5-5'}, **(record or {}))
        if cli is None:
            del rec['cliSessionId']
        with open(path, 'w') as fh:
            json.dump(rec, fh)
        if marker is not None:
            os.makedirs(os.path.join(self.dirs['locks'], 'recycle'), exist_ok=True)
            with open(os.path.join(self.dirs['locks'], 'recycle', self.LOCAL + '.json'), 'w') as fh:
                json.dump(marker, fh)

    def history(self, *before):
        return {'clearHistory': {'current': {'id': 'b', 'parent': 'a', 'clearedAt': int((NOW - 2 * HOUR) * 1000)},
                                 'left': [{'id': 'a', 'cliSessionId': cli, 'folder': 'f'} for cli in before]},
                'priorCliSessionIds': list(before)}

    def others(self, sizes, at=NOW - 20 * HOUR):
        self.calls_file([row for n, size in enumerate(sizes) for row in (
            self.call(f'other-{n}', at + n, ctx=size), self.call(f'other-{n}', at + n + 500, ctx=size + 300000))])

    def estimate(self):
        return cost.Estimator(now=NOW).estimate(self.LOCAL)

    def test_the_marker_says_it_was_cleared_and_the_other_sessions_give_the_size(self):
        self.cleared(marker={'applied_at': NOW - 7300, 'cleared_at': NOW - 7200, 'role': 'supervisor'})
        self.others([100000 + 1000 * n for n in range(20)])
        est = self.estimate()
        self.assertFalse(est['unknown'])
        self.assertEqual((117000, 'fresh-start:sessions', 20), (est['context'], est['source'], est['samples']))   # p90
        self.assertEqual((117000, 'cold', 'claude-sonnet-5-5'), (est['cold_tokens'], est['cache'], est['model']))
        self.assertAlmostEqual(117000 * 3.85 / 1e6, est['first_call']['price'])
        self.assertEqual(ledger.BELOW, self.admit('revive', [self.LOCAL])['results'][0]['verdict'])

    def test_its_own_earlier_conversations_come_first(self):
        self.cleared(record=self.history('cli-old-1', 'cli-old-2'))
        self.others([100000] * 20)
        self.calls_file([self.call('cli-old-1', NOW - 30 * HOUR, ctx=150000), self.call('cli-old-1', NOW - 29 * HOUR, ctx=390000),
                         self.call('cli-old-2', NOW - 9 * HOUR, ctx=140000), self.call('cli-old-2', NOW - 8 * HOUR, ctx=380000)])
        est = self.estimate()
        self.assertEqual((150000, 'fresh-start:own', 2), (est['context'], est['source'], est['samples']))

    def test_a_big_fresh_start_still_asks(self):
        self.cleared(record=self.history('cli-old-1'))
        self.calls_file([self.call('cli-old-1', NOW - 30 * HOUR, ctx=230000)])
        row = self.admit('revive', [self.LOCAL])['results'][0]
        self.assertEqual(('WAIT approval', 'tokens', 230000), (row['verdict'], row['rule'], row['tokens']))

    def test_a_leftover_process_record_does_not_price_the_conversation_that_was_cleared(self):
        self.cleared(record=self.history('cli-old-1'))
        self.registry('cli-old-1', host=self.LOCAL, pid=2 ** 22 + 5)
        self.calls_file([self.call('cli-old-1', NOW - 30 * HOUR, ctx=120000), self.call('cli-old-1', NOW - 3 * HOUR, ctx=390000)])
        self.assertEqual(120000, self.estimate()['context'])

    def test_a_conversation_that_began_after_the_clear_is_priced_as_it_is(self):
        self.cleared(record=self.history('cli-old-1'))
        self.registry('cli-new', host=self.LOCAL)
        self.calls_file([self.call('cli-old-1', NOW - 30 * HOUR, ctx=120000), self.call('cli-new', NOW - HOUR, ctx=260000)])
        est = self.estimate()
        self.assertEqual((260000, 'calls'), (est['context'], est['source']))

    def test_nothing_to_take_the_size_from_stays_unknown(self):
        self.cleared(marker={'cleared_at': NOW - 7200})
        self.assertTrue(self.estimate()['unknown'])
        self.others([90000] * 3)                      # too few to have a high percentile
        self.assertTrue(self.estimate()['unknown'])
        self.others([90000] * 30, at=NOW - 9 * 24 * HOUR)     # too old
        self.assertTrue(self.estimate()['unknown'])
        self.assertEqual('unknown', self.admit('revive', [self.LOCAL])['results'][0]['rule'])

    def test_without_evidence_of_a_clear_it_stays_unknown(self):
        self.others([100000] * 20)
        for name, record, marker, cli in (
                ('never started', {'pendingFirstStart': True}, None, None),
                ('no evidence', {'priorCliSessionIds': ['cli-x']}, None, None),
                ('a history without a date', {'clearHistory': {'current': {}, 'left': []}}, None, None),
                ('refused', {}, {'cleared_at': NOW - 7200, 'declined_at': NOW - 7100}, None),
                ('failed', {}, {'cleared_at': NOW - 7200, 'error': 'x'}, None),
                ('only queued', {}, {'applied_at': NOW - 7200, 'queued_at': NOW - 7200}, None),
                ('picked up since', {}, {'cleared_at': NOW - 7200, 'picked_up_at': NOW - 7000}, None),
                ('a conversation that cannot be found', {}, {'cleared_at': NOW - 7200}, 'cli-lost')):
            with self.subTest(name):
                self.cleared(record=record, marker=marker or {}, cli=cli)
                self.assertTrue(self.estimate()['unknown'])
        with self.subTest('no record of it at all'):
            self.assertTrue(cost.Estimator(now=NOW).estimate('local_nobody')['unknown'])

    def test_the_output_says_it_is_a_fresh_start_and_where_the_figure_comes_from(self):
        self.cleared(record=self.history('cli-old-1'))
        self.calls_file([self.call('cli-old-1', NOW - 30 * HOUR, ctx=230000)])
        text = self.run_cli('estimate', '--session', self.LOCAL).stdout
        self.assertIn('arranque limpio', text)
        self.assertIn('de sus conversaciones anteriores (1)', text)
        self.assertNotIn('desconocido (sin registros', text)
        answer = json.loads(self.run_cli('admit', '--source', 'revive', '--peek', '--json', '--target', self.LOCAL).stdout)
        self.assertEqual('fresh-start:own', answer['results'][0]['figure_from'])
        self.assertEqual('fresh-start:own', ledger.log_rows(1)[0]['figure_from'])
        self.assertIn('arranque limpio', self.run_cli('admit', '--source', 'revive', '--peek', '--target', self.LOCAL).stdout)


# ------------------------------------------------------------------ what the app's own closing stopped

class AppCloseTests(Harness):

    CLOSED, BACK = NOW - 2 * HOUR, NOW - 2 * HOUR + 300

    def setUp(self):
        super().setUp()
        self.relaunch = os.path.join(self.tmp, 'app-relaunch')
        self.proc = os.path.join(self.tmp, 'proc')
        os.makedirs(self.relaunch)
        os.makedirs(self.proc)
        set_env(self, APP_RELAUNCH_HOME=self.relaunch, APP_RELAUNCH_PROC_ROOT=self.proc)
        self.death(self.CLOSED, self.BACK)
        self.set_piece({'app_close_grace_min': 30})

    def death(self, at, back):
        with open(os.path.join(self.relaunch, 'state.json'), 'w') as fh:
            json.dump({'deaths': [{'at': at, 'back_at': back, 'cause': 'unknown'}] if at else []}, fh)

    def running_app(self, started, pid=4242):
        """A process table with only the app's main process, started at `started`."""
        base = os.path.join(self.proc, str(pid))
        os.makedirs(base, exist_ok=True)
        from supervisor import app_death as module
        with open(os.path.join(self.relaunch_script()), encoding='utf-8') as fh:
            name = re.search(r"'process_name': '([^']+)'", fh.read()).group(1)
        with open(os.path.join(base, 'cmdline'), 'wb') as fh:
            fh.write(name.encode() + b'\0')
        with open(os.path.join(base, 'status'), 'w') as fh:
            fh.write(f'State:\tS (sleeping)\nUid:\t{os.getuid()}\t0\t0\t0\n')
        boot, tick = int(NOW - 90000), os.sysconf('SC_CLK_TCK')
        with open(os.path.join(self.proc, 'stat'), 'w') as fh:
            fh.write(f'btime {boot}\n')
        with open(os.path.join(base, 'stat'), 'w') as fh:
            fh.write(f'{pid} ({name}) S 1 {pid} ' + ' '.join(['0'] * 16) + f' {int((started - boot) * tick)} 0 0\n')
        self.assertAlmostEqual(started, module.app_started_at(), delta=1)

    @staticmethod
    def relaunch_script():
        return os.path.join(os.path.dirname(SCRIPT), 'app-relaunch')

    def session(self, cli, at, ctx=300000):
        return self.seed_stopped(cli, ctx, model='claude-opus-5-5', at=at)

    def ask(self, target, at=NOW, peek=False):
        return ledger.admit('revive', [target], now=at, peek=peek)['results'][0]

    def test_off_by_default_and_off_at_zero(self):
        self.assertEqual(0, cost.DEFAULTS['app_close_grace_min'])
        target = self.session('cli-a', self.CLOSED - 60)
        self.set_piece({'app_close_grace_min': 0})
        self.assertEqual('WAIT approval', self.ask(target)['verdict'])
        self.set_piece({})
        self.assertEqual('WAIT approval', self.ask(target)['verdict'])

    def test_it_resumes_what_was_in_use_with_its_cost_logged(self):
        target = self.session('cli-a', self.CLOSED - 60)
        row = self.ask(target)
        self.assertEqual(('GRANT', 'the app closed while it was in use', 300000), (row['verdict'], row['reason'], row['tokens']))
        logged = ledger.log_rows(1)[0]
        self.assertEqual((300000, self.CLOSED), (logged['cold_tokens'], logged['app_closed']))
        self.assertIsNotNone(logged['price'])
        self.assertEqual({}, ledger.pending())

    def test_what_was_not_in_use_or_has_run_since_asks(self):
        self.assertEqual('WAIT approval', self.ask(self.session('cli-before', self.CLOSED - 31 * 60))['verdict'])
        self.assertEqual('WAIT approval', self.ask(self.session('cli-after', self.BACK + 5))['verdict'])

    def test_what_the_app_writes_in_a_quiet_transcript_is_not_use(self):
        target = self.session('cli-a', self.CLOSED - 5 * HOUR)
        self.transcript('cli-a', [{'type': 'assistant', 'timestamp': iso(self.CLOSED - 5 * HOUR), 'message': {}},
                                  {'type': 'meta'}], mtime=self.CLOSED - 60)
        self.assertEqual('WAIT approval', self.ask(target)['verdict'])
        self.transcript('cli-a', [{'type': 'assistant', 'timestamp': iso(self.CLOSED - 60), 'message': {}}, {'type': 'meta'}],
                        mtime=self.BACK + 60)
        self.assertEqual('GRANT', self.ask(target)['verdict'])

    def test_once_per_closure_and_a_look_does_not_spend_it(self):
        target = self.session('cli-a', self.CLOSED - 60)
        self.assertEqual('GRANT', self.ask(target, peek=True)['verdict'])
        self.assertEqual('GRANT', self.ask(target)['verdict'])
        self.assertEqual('WAIT approval', self.ask(target)['verdict'])
        self.assertEqual('WAIT approval', self.ask(target, peek=True)['verdict'])

    def test_his_no_still_denies(self):
        target = self.session('cli-a', self.CLOSED - 60)
        ledger.record_decision(target, 'deny', at=NOW - 10)
        self.assertEqual('DENIED', self.ask(target)['verdict'])

    def test_its_tokens_count_in_the_burst(self):
        self.ask(self.session('cli-a', self.CLOSED - 60, ctx=450000))
        row = self.ask(self.session('cli-b', NOW - 90000, ctx=100000))
        self.assertEqual(('WAIT approval', 'burst'), (row['verdict'], row['rule']))

    def test_an_unknown_cost_still_asks(self):
        self.registry('cli-a')
        self.transcript('cli-a', [{'type': 'user', 'timestamp': iso(self.CLOSED - 60), 'message': {}}], mtime=self.CLOSED - 60)
        self.assertEqual('unknown', self.ask('local_cli-a')['rule'])

    def test_a_quick_restart_is_known_by_the_start_of_the_app(self):
        self.death(None, None)
        target = self.session('cli-a', NOW - 1.5 * HOUR)
        self.assertEqual('WAIT approval', self.ask(target)['verdict'])       # nothing says the app closed
        self.running_app(NOW - 1.5 * HOUR + 120)
        self.assertEqual('GRANT', self.ask(target)['verdict'])
        self.assertEqual('WAIT approval', self.ask(target)['verdict'])

    def test_a_closing_that_cannot_be_established_does_not_apply(self):
        target = self.session('cli-a', self.CLOSED - 60)
        self.death(self.CLOSED, None)                      # it closed, and nothing says it came back
        self.assertEqual('WAIT approval', self.ask(target)['verdict'])
        with open(os.path.join(self.relaunch, 'state.json'), 'w') as fh:
            fh.write('{')
        self.assertEqual('WAIT approval', self.ask(target)['verdict'])
        self.assertEqual([], app_death.closures(NOW))


# ------------------------------------------------------------------ the client: a slow target and the others

class SlowTargetTests(Harness):

    def setUp(self):
        super().setUp()
        self.log = os.path.join(self.tmp, 'asked.log')
        self.fake(SLOW.format(python=sys.executable, log=self.log))

    def fake(self, text, timeout='1.5'):
        path = os.path.join(self.tmp, 'fake-approval')
        with open(path, 'w') as fh:
            fh.write(text)
        os.chmod(path, 0o755)
        set_env(self, SUPERVISOR_RESUME_APPROVAL=path, SUPERVISOR_RESUME_APPROVAL_TIMEOUT=timeout,
                SUPERVISOR_RESUME_APPROVAL_BACKOFF='0.01')

    def test_a_slow_target_does_not_keep_the_ones_behind_it_waiting_for_ever(self):
        targets = ['slow-1', 'good-1', 'good-2']
        first = resume_admit.admit('revive', targets, peek=True)
        self.assertEqual({'WAIT'}, {v[0] for v in first.values()})     # the slow one spent the whole deadline
        second = resume_admit.admit('revive', targets, peek=True)      # the next pass: the backoff is over
        self.assertEqual([None, None], [second['good-1'], second['good-2']])
        self.assertEqual(('WAIT', 'resume-approval-error'), second['slow-1'])      # no answer is still no
        self.assertEqual(targets, list(second))

    def test_an_answer_written_before_the_timeout_counts(self):
        self.fake(f"#!{sys.executable}\nimport json, time\n"
                  "print(json.dumps({'enabled': True, 'results': [{'target': 'a', 'verdict': 'GRANT', 'reason': 'approval'},"
                  " {'target': 'b', 'verdict': 'WAIT approval', 'reason': 'r'}]}), flush=True)\ntime.sleep(30)\n")
        self.assertEqual({'a': None, 'b': ('WAIT', 'r')}, resume_admit.admit('nudge', ['a', 'b']))

    def test_half_an_answer_is_no_answer(self):
        self.fake(f"#!{sys.executable}\nimport time\nprint('{{\"enabled\": true, \"results\": [', flush=True)\ntime.sleep(30)\n")
        self.assertEqual({'a': ('WAIT', 'resume-approval-error')}, resume_admit.admit('nudge', ['a']))


if __name__ == '__main__':
    unittest.main()
