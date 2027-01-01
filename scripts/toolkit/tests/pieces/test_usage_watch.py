"""Tests for global/scripts/usage-watch (module `usage`): configuration, counting, attribution, the nine rules, the
findings store, the status line, the page, show and list, the timer and the write scope; and the sub-supervision role
(part B): the usage role in supervisor-lock, ask, decide, apply, measure, the ticket gate hook, the watcher and the
backlog hand-off.

Run from the repository root:  python3 -m unittest scripts.toolkit.tests.pieces.test_usage_watch

Every test works in a temporary HOME with CLAUDE_TOOLKIT_CONFIG_DIR, SUPERVISOR_LOCK_HOME, ASK_QUEUE_DIR and
CLAUDE_TOOLKIT_OVERRIDE inside it, synthetic transcripts (usage_watch.fixtures) and a simulated clock
(USAGE_WATCH_NOW). The real home is never read: the script runs as a subprocess with that environment, and in-process
checks run inside selftest.Sandbox, which points os.environ at the temporary HOME.
"""
import builtins
import contextlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_ask_queue import sign_stored

SCRIPT = str(REPO_ROOT / 'global/scripts/usage-watch')
LIB = str(REPO_ROOT / 'global/scripts/lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from usage_watch import aggregate, attribution  # noqa: E402
from usage_watch import collect as collect_mod  # noqa: E402
from usage_watch import config as C  # noqa: E402
from usage_watch import data as data_mod  # noqa: E402
from usage_watch import flow, report, role, rules, scenarios, store  # noqa: E402
from usage_watch.data import Data  # noqa: E402
from usage_watch.selftest import NOW, Sandbox  # noqa: E402

H = 3600
ROLE_MODULES = {'role.py', 'flow.py', 'watcher.py', 'gate.py', 'selftest.py', 'cli.py'}
REAL_HOME = os.path.realpath(os.path.expanduser('~'))


def read(path):
    with open(path, encoding='utf-8') as fh:
        return fh.read()


def read_json_file(path):
    return json.loads(read(path))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='usage-watch-test-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.sandbox = Sandbox(self.tmp)
        self.home = self.sandbox.home

    def run_cli(self, *args, now=NOW, env=None):
        e = self.home.env(now=now)
        e.update(env or {})
        self.assertNotEqual(os.path.realpath(e['HOME']), REAL_HOME)
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, env=e, timeout=120)

    def in_home(self):
        return self.sandbox

    def detect(self, **overrides):
        with self.sandbox:
            if overrides:
                self.home.config(**overrides)
            cfg = C.load()
            collect_mod.collect(cfg, NOW)
            return rules.detect(cfg, NOW)

    def data(self, **overrides):
        with self.sandbox:
            if overrides:
                self.home.config(**overrides)
            cfg = C.load()
            collect_mod.collect(cfg, NOW)
            return Data(cfg, NOW), cfg

    def status(self, **overrides):
        if overrides:
            self.home.config(**overrides)
        self.assertEqual(self.run_cli('collect').returncode, 0)
        r = self.run_cli('status', '--json')
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)


# ---------------------------------------------------------------------------------------------------- 1. skeleton
class SkeletonTest(Base):
    def test_help_lists_every_subcommand(self):
        r = self.run_cli('--help')
        self.assertEqual(r.returncode, 0)
        for cmd in ('collect', 'detect', 'status', 'page', 'tick', 'show', 'list', 'timer', 'self-test', 'ask',
                    'decide', 'apply', 'measure', 'wait'):
            self.assertRegex(r.stdout, rf'\n\s+{re.escape(cmd)}\s')

    def test_role_commands_without_supervision(self):
        for args in (('ask', 'x'), ('decide', 'x'), ('wait', '--session', 'x')):
            r = self.run_cli(*args)
            self.assertEqual(r.returncode, 6, args)
            self.assertIn('supervision module is needed', r.stderr)
        for args in (('apply', 'x'), ('measure', 'x')):
            self.assertEqual(self.run_cli(*args).returncode, 2, args)

    def test_shipped_config_equals_code_defaults(self):
        shipped = json.loads((REPO_ROOT / 'global/config/usage-watch.json').read_text())
        self.assertEqual(shipped, C.DEFAULTS)
        self.assertEqual(shipped['order_text'], '')
        self.assertEqual(shipped['weekly_budget_units'], 0)
        self.assertEqual(list(shipped['prices']), ['.'])

    def test_corrupt_config_gives_defaults(self):
        os.makedirs(self.home.config_dir, exist_ok=True)
        with open(os.path.join(self.home.config_dir, 'usage-watch.json'), 'w') as fh:
            fh.write('{not json')
        with self.sandbox:
            self.assertEqual(C.load()['expensive_subagents_min'], C.DEFAULTS['expensive_subagents_min'])
        r = self.run_cli('status')
        self.assertEqual(r.returncode, 0)
        self.assertIn('pace unknown', r.stdout)

    def test_wrong_shape_keeps_the_default(self):
        self.home.config(expensive_subagents_min='many', week_start_hour=30, panel_pattern='(', cheap_roles='usage',
                         proposals={'loop': {'proposal': 7}}, labels={'title': ''})
        with self.sandbox:
            cfg = C.load()
        self.assertEqual(cfg['expensive_subagents_min'], 2)
        self.assertEqual(cfg['week_start_hour'], 0)
        self.assertEqual(cfg['panel_pattern'], '^Panel')
        self.assertEqual(cfg['cheap_roles'], C.DEFAULTS['cheap_roles'])
        self.assertEqual(cfg['proposals']['loop'], C.DEFAULT_PROPOSALS['loop'])
        self.assertEqual(cfg['labels']['title'], C.DEFAULT_LABELS['title'])

    def test_wrong_shape_threshold_is_not_used_by_the_rule(self):
        # expensive_subagents_min "many" -> the default threshold (2): three unmarked expensive subagents still fire
        scenarios.subagents_fire(self.home, NOW)
        found = [c for c in self.detect(expensive_subagents_min='many') if c['rule'] == 'expensive-subagents']
        self.assertEqual(len(found), 1)

    def test_the_retired_advisor_key_in_an_old_config_is_ignored_without_an_error(self):
        self.home.config(advisor_max_per_day=1, week_start_hour=5)
        with self.sandbox:
            cfg = C.load()
        self.assertNotIn('advisor_max_per_day', cfg)
        self.assertNotIn('advisor_max_per_day', C.DEFAULTS)
        self.assertEqual(cfg['week_start_hour'], 5)   # the rest of that old file still counts

    def test_bad_price_entry(self):
        tr = self.home.transcript('s-price')
        tr.user(NOW - 100, 'x')
        tr.assistant(NOW - 90, model='alpha-1', inp=1000000)
        tr.assistant(NOW - 80, model='beta-1', inp=1000000)
        d, cfg = self.data(prices={'^beta': [1, 2, 3], '^alpha': [2, 0, 0, 0, 0]})
        self.assertEqual(list(cfg['prices']), ['^alpha'])
        self.assertIn('beta-1', d.unpriced)
        self.assertEqual({c['model']: c['units'] for c in d.calls}['alpha-1'], 2.0)

    def test_no_valid_price_entry_uses_the_default_table(self):
        with self.sandbox:
            self.home.config(prices={'(': [1, 1, 1, 1, 1]})
            self.assertEqual(list(C.load()['prices']), ['.'])


class FixtureSmokeTest(Base):
    def test_each_fixture_kind_builds_under_the_temporary_home(self):
        repo = self.home.git_repo('proj')
        tree = self.home.worktree(repo, 'proj-wt')
        paths = [self.home.transcript('s1', cwd=repo).user(NOW, 'x').path,
                 self.home.subagent('s1', 'a1', ts=NOW).path,
                 self.home.app_record('local_a', 's1', repo),
                 self.home.lock('proj', repo, 'local_a', mailbox='local_b'),
                 self.home.usage_role('local_u'), tree]
        for path in paths:
            self.assertTrue(os.path.exists(path), path)
            self.assertTrue(os.path.realpath(path).startswith(self.home.root), path)
        env = self.home.env()
        for key in ('HOME', 'CLAUDE_TOOLKIT_CONFIG_DIR', 'SUPERVISOR_LOCK_HOME', 'ASK_QUEUE_DIR', 'CLAUDE_TOOLKIT_OVERRIDE'):
            self.assertTrue(os.path.realpath(env[key]).startswith(self.home.root), key)
        with self.sandbox:
            self.assertEqual(os.path.realpath(os.path.expanduser('~')), self.home.root)
        self.assertEqual(os.path.realpath(os.path.expanduser('~')), REAL_HOME)


# ---------------------------------------------------------------------------------------------------- 2. counting
class CountingTest(Base):
    def test_main_and_subagent_usage_are_both_counted(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 300, 'go')
        tr.assistant(NOW - 290, inp=1, cw5=2, cw1h=3, cr=4, out=5)
        tr.assistant(NOW - 280, inp=10, cw5=20, cw1h=30, cr=40, out=50)
        self.home.subagent('s1', 'a1', ts=NOW - 200)   # one response: inp 10, out 20
        s = self.status()
        self.assertEqual(s['calls'], {'main': 2, 'subagent': 1, 'advisor': 0, 'total': 3})
        self.assertEqual(s['tokens'], {'in': 21, 'cw5': 22, 'cw1h': 33, 'cr': 44, 'out': 75})

    def test_synthetic_and_usage_less_lines_are_skipped(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 300, 'go')
        tr.assistant(NOW - 290, model='<synthetic>')
        tr.raw(json.dumps({'type': 'assistant', 'timestamp': C.iso(NOW - 280),
                           'message': {'id': 'm-nousage', 'model': 'model-small', 'content': []}}))
        s = self.status()
        self.assertEqual(s['calls']['total'], 0)
        self.assertEqual(s['skipped_lines'], 0)

    def test_cache_split_and_total_only(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 300, 'go')
        tr.assistant(NOW - 290, msg_id='split', cw5=50, cw1h=100)
        tr.assistant(NOW - 280, msg_id='total', cw5=80, split=False)
        d, _ = self.data()
        by = {c['id']: c for c in d.calls}
        self.assertEqual((by['split']['cw1h'], by['split']['cw5']), (100, 50))
        self.assertEqual((by['total']['cw5'], by['total']['cw1h']), (80, 0))

    def test_context_size(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 300, 'go')
        tr.assistant(NOW - 290, msg_id='c', inp=10, cw5=30, cw1h=20, cr=940)
        d, _ = self.data()
        self.assertEqual(d.calls[0]['ctx'], 1000)

    def test_advisor_iteration_is_a_separate_call(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 300, 'go')
        tr.assistant(NOW - 290, msg_id='m', model='model-main', iterations=[
            {'type': 'message', 'input_tokens': 7, 'output_tokens': 1},
            {'type': 'advisor_message', 'model': 'model-adv', 'input_tokens': 40, 'output_tokens': 4}])
        d, _ = self.data()
        kinds = {c['kind']: c for c in d.calls}
        self.assertEqual(set(kinds), {'main', 'advisor'})
        self.assertEqual((kinds['main']['in'], kinds['main']['model']), (7, 'model-main'))
        self.assertEqual((kinds['advisor']['in'], kinds['advisor']['model'], kinds['advisor']['session']),
                         (40, 'model-adv', 's1'))

    def test_only_advisor_iterations_main_uses_top_level_usage(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 300, 'go')
        tr.assistant(NOW - 290, msg_id='m', usage={'input_tokens': 3, 'output_tokens': 2, 'iterations': [
            {'type': 'advisor_message', 'input_tokens': 40, 'output_tokens': 4}]})
        d, _ = self.data()
        kinds = {c['kind']: c for c in d.calls}
        self.assertEqual((kinds['main']['in'], kinds['advisor']['in']), (3, 40))

    def test_broken_line_in_the_middle(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 300, 'go')
        tr.assistant(NOW - 290)
        tr.raw('this is not json')
        tr.assistant(NOW - 280)
        s = self.status()
        self.assertEqual((s['calls']['total'], s['skipped_lines']), (2, 1))

    def test_wrong_types_and_missing_timestamp_are_skipped(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 300, 'go')
        tr.assistant(NOW - 290, usage={'input_tokens': 'many', 'output_tokens': 1})
        tr.raw(json.dumps({'type': 'assistant', 'message': {'id': 'nots', 'model': 'm', 'usage': {'input_tokens': 1}}}))
        r = self.run_cli('collect')
        self.assertEqual(r.returncode, 0)
        s = json.loads(self.run_cli('status', '--json').stdout)
        self.assertEqual((s['calls']['total'], s['skipped_lines']), (0, 2))

    def test_unreadable_file_is_skipped_and_counted(self):
        tr = self.home.transcript('s1').user(NOW - 300, 'go')
        os.chmod(tr.path, 0)
        self.addCleanup(os.chmod, tr.path, stat.S_IRUSR | stat.S_IWUSR)
        if os.access(tr.path, os.R_OK):
            self.skipTest('running as a user that can read any file')
        s = self.status()
        self.assertEqual(s['skipped_lines'], 1)

    def test_incremental_equals_full(self):
        def write(tr, lines):
            for kind, i in lines:
                if kind == 'u':
                    tr.user(NOW - 1000 + i, f'q{i}')
                else:
                    tr.assistant(NOW - 1000 + i, msg_id=f'm{i}', inp=i, out=2 * i)
        lines = [('u', 1), ('a', 2), ('a', 3), ('u', 4), ('a', 5), ('a', 6)]
        tr = self.home.transcript('s1')
        write(tr, lines[:3])
        self.assertEqual(self.run_cli('collect').returncode, 0)
        write(tr, lines[3:])
        incremental = self.status()
        full_home = Sandbox(os.path.join(self.tmp, 'full')).home
        write(full_home.transcript('s1'), lines)
        e = full_home.env(now=NOW)
        subprocess.run([sys.executable, SCRIPT, 'collect'], env=e, capture_output=True, check=True)
        full = json.loads(subprocess.run([sys.executable, SCRIPT, 'status', '--json'], env=e, capture_output=True,
                                         text=True, check=True).stdout)
        self.assertEqual((incremental['tokens'], incremental['calls']), (full['tokens'], full['calls']))

    def test_three_lines_of_one_response(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 300, 'go')
        for out in (1, 2, 3):
            tr.assistant(NOW - 290, msg_id='same', out=out)
        d, _ = self.data()
        self.assertEqual([(c['id'], c['out']) for c in d.calls], [('same', 3)])

    def test_tools_of_every_line_of_one_response_are_kept(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 300, 'go')
        tr.assistant(NOW - 290, msg_id='same', tools=[('Read', {'p': 1})])
        tr.assistant(NOW - 290, msg_id='same', text='done')
        d, _ = self.data()
        self.assertEqual(len(d.calls[0]['tools']), 1)
        self.assertIsNotNone(d.calls[0]['text'])

    def test_same_response_in_two_transcripts(self):
        self.home.transcript('s1').user(NOW - 300, 'go').assistant(NOW - 290, msg_id='shared')
        self.home.transcript('s1-resumed').user(NOW - 200, 'go').assistant(NOW - 290, msg_id='shared')
        d, _ = self.data()
        self.assertEqual(len([c for c in d.calls if c['id'] == 'shared']), 1)

    def test_replaced_or_truncated_file(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 300, 'go')
        for i in range(4):
            tr.assistant(NOW - 290 + i, msg_id=f'm{i}', out=10)
        self.assertEqual(self.run_cli('collect').returncode, 0)
        os.remove(tr.path)                      # replaced by a shorter file with another inode
        tr.user(NOW - 300, 'go')
        tr.assistant(NOW - 290, msg_id='m0', out=10)
        tr.assistant(NOW - 280, msg_id='m9', out=10)
        s = self.status()
        self.assertEqual(s['calls']['total'], 5)   # m0..m3 from the first file, m9 new, m0 not duplicated
        self.assertEqual(s['tokens']['out'], 50)
        with open(tr.path, 'w') as fh:          # truncated in place (same inode)
            fh.write('')
        tr.user(NOW - 100, 'again').assistant(NOW - 90, msg_id='m10', out=10)
        s = self.status()
        self.assertEqual((s['calls']['total'], s['tokens']['out']), (6, 60))

    def test_records_after_now_are_ignored(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 300, 'go')
        tr.assistant(NOW - 290, msg_id='past')
        tr.assistant(NOW + 3600, msg_id='future')
        d, _ = self.data()
        self.assertEqual([c['id'] for c in d.calls], ['past'])


class BoundedReadTest(Base):
    """D-09: the transcripts are read in bounded chunks, a run counts at most a capped number of bytes per file, and
    the state files are not rewritten when nothing changed."""

    def big_transcript(self, lines, pad=2000):
        tr = self.home.transcript('big')
        tr.user(NOW - 5000, 'go')
        filler = 'x' * pad
        with open(tr.path, 'a', encoding='utf-8') as fh:
            for i in range(lines):
                fh.write(json.dumps({'type': 'assistant', 'uuid': f'a{i}', 'timestamp': C.iso(NOW - 4000 + i % 1000),
                                     'message': {'id': f'big_{i}', 'model': 'model-small', 'content': [],
                                                 'usage': {'input_tokens': 1, 'output_tokens': 2},
                                                 'pad': filler}}) + '\n')
        return tr

    def test_a_50_mb_transcript_is_read_in_bounded_memory(self):
        import tracemalloc
        tr = self.big_transcript(5000, pad=10000)     # about 50 MB, lines of the size of real assistant turns
        size = os.path.getsize(tr.path)
        self.assertGreater(size, 48 * 1024 * 1024)
        self.home.config(read_chunk_bytes=1024 * 1024, max_bytes_per_file_tick=0)
        with self.sandbox:
            cfg = C.load()
            calls, turns, cursor = [], [], {}
            tracemalloc.start()
            try:
                collect_mod.process_file(tr.path, 'big', None, cursor, {}, cfg, calls, turns)
                peak = tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()
        self.assertEqual(len(calls), 5000)
        self.assertEqual((cursor['offset'], cursor['line']), (size, 5001))
        # the old single read() held the file and its split lines at once: more than twice its size
        self.assertLess(peak, size // 4, f'peak {peak} bytes for a {size} byte transcript')

    def test_the_cap_makes_a_first_run_catch_up_over_several_ticks(self):
        tr = self.big_transcript(600)
        size = os.path.getsize(tr.path)
        self.home.config(read_chunk_bytes=100000, max_bytes_per_file_tick=400000)
        totals = []
        for _ in range(6):
            totals.append(self.status()['calls']['total'])
            if totals[-1] == 600:
                break
        self.assertLess(totals[0], 600)
        self.assertEqual(totals[-1], 600)
        self.assertEqual(sorted(set(totals)), sorted(totals))      # grew every tick, never counted twice
        cursor = read_json_file(os.path.join(self.home.state, 'cursors.json'))[tr.path]
        self.assertEqual(cursor['offset'], size)
        self.assertEqual(cursor['line'], 601)

    def test_a_partial_last_line_waits_for_its_newline(self):
        tr = self.big_transcript(3, pad=10)
        with open(tr.path, 'a', encoding='utf-8') as fh:
            fh.write('{"type": "assistant", "message": {"id": "partial", ')
        self.home.config(read_chunk_bytes=64)
        self.assertEqual(self.status()['calls']['total'], 3)
        with open(tr.path, 'a', encoding='utf-8') as fh:
            fh.write('"model": "model-small", "usage": {"input_tokens": 1}}, "timestamp": "%s"}\n' % C.iso(NOW - 10))
        s = self.status()
        self.assertEqual((s['calls']['total'], s['skipped_lines']), (4, 0))

    def test_cursors_of_vanished_files_are_pruned_but_unlisted_ones_kept(self):
        gone = self.big_transcript(2, pad=10)
        self.home.transcript('keep').user(NOW - 300, 'go').assistant(NOW - 290, msg_id='k1')
        self.assertEqual(self.run_cli('collect').returncode, 0)
        path = os.path.join(self.home.state, 'cursors.json')
        self.assertIn(gone.path, read_json_file(path))
        os.remove(gone.path)
        self.assertEqual(self.run_cli('collect').returncode, 0)
        cursors = read_json_file(path)
        self.assertNotIn(gone.path, cursors)
        self.assertEqual(len(cursors), 1)
        # a cursor whose file still exists survives a run that did not list it
        from usage_watch import collect as c
        kept = {'/nowhere/else.jsonl': {'offset': 5}, self.home.transcript('keep').path: {'offset': 1}}
        self.assertEqual(c._drop_orphan_cursors(kept, set()), 1)
        self.assertIn(self.home.transcript('keep').path, kept)

    def test_state_files_are_not_rewritten_when_nothing_changed(self):
        self.home.transcript('s1').turn(NOW - 300)
        self.assertEqual(self.run_cli('collect').returncode, 0)
        paths = [os.path.join(self.home.state, n) for n in ('cursors.json', 'sessions.json')]
        for p in paths:
            os.utime(p, (1000, 1000))
        self.assertEqual(self.run_cli('collect').returncode, 0)
        self.assertEqual([os.stat(p).st_mtime for p in paths], [1000, 1000])
        self.home.transcript('s1').assistant(NOW - 200, msg_id='more')
        self.assertEqual(self.run_cli('collect').returncode, 0)
        self.assertGreater(os.stat(paths[0]).st_mtime, 1000)

    def test_defaults_are_checked(self):
        self.home.config(read_chunk_bytes=0, max_bytes_per_file_tick='lots', service_memory_high='lots')
        with self.sandbox:
            cfg = C.load()
        for key in ('read_chunk_bytes', 'max_bytes_per_file_tick', 'service_memory_high'):
            self.assertEqual(cfg[key], C.DEFAULTS[key], key)


def advisor_calls(tr, ts, n):
    """Old transcripts hold advisor iterations next to the main call: the records stay readable and counted."""
    its = [{'type': 'message', 'input_tokens': 5, 'output_tokens': 5}]
    its += [{'type': 'advisor_message', 'model': scenarios.EXPENSIVE, 'input_tokens': 50, 'output_tokens': 10}
            for _ in range(n)]
    tr.assistant(ts, iterations=its)


class RetiredAdvisorTest(Base):
    """The advisor tool was retired: no rule watches its calls any more, and its old records still parse."""

    def test_many_old_advisor_calls_are_not_a_finding_whatever_the_gate_says(self):
        tr = self.home.transcript('s-adv')
        tr.user(NOW - 2 * H, 'x')
        for i in range(12):
            advisor_calls(tr, NOW - 2 * H + i * 60, 1)
        self.home.piece('agent-model-gate', {'enabled': False, 'austerity': True, 'advisor_max_per_day': 1})
        self.assertEqual([c for c in self.detect() if 'advisor' in c['rule']], [])
        self.assertNotIn('advisor-excess', rules.ALL_RULES)
        self.assertNotIn('advisor-excess', C.DEFAULT_PROPOSALS)

    def test_old_advisor_records_are_still_counted_in_the_totals(self):
        tr = self.home.transcript('s-adv')
        tr.user(NOW - 2 * H, 'x')
        for i in range(3):
            advisor_calls(tr, NOW - 2 * H + i * 60, 1)
        with self.sandbox:
            cfg = C.load()
            collect_mod.collect(cfg, NOW)
            d = Data(cfg, NOW)
        self.assertEqual(len([c for c in d.calls if c['kind'] == 'advisor']), 3)
        self.assertEqual(len([c for c in d.calls if c['kind'] == 'main']), 3)


class FirstPromptTest(Base):
    """A subagent's first prompt is recorded, sidechain lines included, and backfilled once (design D7)."""

    def prompts(self, **overrides):
        with self.sandbox:
            if overrides:
                self.home.config(**overrides)
            cfg = C.load()
            collect_mod.collect(cfg, NOW)
            meta = read_json_file(os.path.join(C.path(cfg, 'state_dir'), 'sessions.json'))
        return {a: i.get('first_prompt') for s in meta.values() for a, i in (s.get('agents') or {}).items()}, cfg

    def test_sidechain_first_line_is_recorded(self):
        self.home.transcript('s1').turn(NOW - 3 * H)
        self.home.subagent('s1', 'a1', first_prompt='Look at the cache layer', ts=NOW - H)
        got, _ = self.prompts()
        self.assertEqual(got, {'a1': 'Look at the cache layer'})

    def test_prompt_is_truncated_and_text_blocks_count(self):
        self.home.transcript('s1').turn(NOW - 3 * H)
        self.home.subagent('s1', 'long', first_prompt='x' * 2500, ts=NOW - H)
        tr = self.home.subagent('s1', 'blocks')
        tr.raw(json.dumps({'type': 'user', 'isSidechain': True, 'timestamp': C.iso(NOW - H), 'message': {
            'role': 'user', 'content': [{'type': 'tool_result', 'content': 'ok'}, {'type': 'text', 'text': 'from a block'}]}}))
        tr.assistant(NOW - H + 1)
        got, _ = self.prompts()
        self.assertEqual((len(got['long']), got['blocks']), (2000, 'from a block'))

    def test_a_line_without_text_is_not_the_prompt(self):
        self.home.transcript('s1').turn(NOW - 3 * H)
        tr = self.home.subagent('s1', 'a1')
        tr.tool_result(NOW - H)
        tr.user(NOW - H + 1, 'the real prompt', sidechain=True)
        tr.assistant(NOW - H + 2)
        got, _ = self.prompts()
        self.assertEqual(got, {'a1': 'the real prompt'})

    def test_main_transcripts_keep_their_turn_start_rule(self):
        self.assertFalse(collect_mod.is_turn_start({'type': 'user', 'isSidechain': True, 'message': {'content': 'x'}}))
        self.assertTrue(collect_mod.is_turn_start({'type': 'user', 'message': {'content': 'x'}}))

    def test_backfill_reads_the_head_once_and_counts_nothing_twice(self):
        self.home.transcript('s1').turn(NOW - 3 * H)
        tr = self.home.subagent('s1', 'a1', first_prompt='Original brief', ts=NOW - H)
        with self.sandbox:
            cfg = C.load()
            collect_mod.collect(cfg, NOW)
            path = os.path.join(C.path(cfg, 'state_dir'), 'sessions.json')
            meta = read_json_file(path)
            del meta['s1']['agents']['a1']['first_prompt']      # the store as an older version left it
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(meta, fh)
            tr.assistant(NOW - H + 50, msg_id='later')           # the cursor is now past line 1
            with mock.patch.object(collect_mod, 'head_prompt', wraps=collect_mod.head_prompt) as head:
                collect_mod.collect(cfg, NOW)
                self.assertEqual(head.call_count, 1)
                collect_mod.collect(cfg, NOW)
                self.assertEqual(head.call_count, 1)
            meta = read_json_file(path)
            calls = [c for c in Data(cfg, NOW).calls if c['kind'] == 'subagent']
        self.assertEqual(meta['s1']['agents']['a1']['first_prompt'], 'Original brief')
        self.assertEqual(len(calls), 2)

    def test_backfill_stops_after_the_head_window(self):
        self.home.transcript('s1').turn(NOW - 3 * H)
        tr = self.home.subagent('s1', 'a1')
        for i in range(collect_mod.HEAD_LINES):
            tr.tool_result(NOW - H + i)
        tr.user(NOW - H + 500, 'too late', sidechain=True)
        self.assertIsNone(collect_mod.head_prompt(tr.path))

    def test_the_mark_written_only_in_the_prompt_is_seen(self):
        self.home.transcript('s-mark').turn(NOW - 2 * H)
        for i in range(2):
            self.home.subagent('s-mark', f'agent-{i}', description=f'Hard piece {i}',
                               first_prompt='[opus: cross-module refactor of the store] go', ts=NOW - H + i * 60,
                               model=scenarios.EXPENSIVE)
        found = [c for c in self.detect(expensive_subagents_min=2) if c['rule'] in ('expensive-subagents',)]
        self.assertEqual(found, [])
        self.home.subagent('s-mark', 'agent-x', description='Plain', first_prompt='go', ts=NOW - H + 200,
                           model=scenarios.EXPENSIVE)
        self.home.subagent('s-mark', 'agent-y', description='Plain too', first_prompt='go', ts=NOW - H + 260,
                           model=scenarios.EXPENSIVE)
        self.assertEqual(len([c for c in self.detect(expensive_subagents_min=2)
                              if c['rule'] == 'expensive-subagents']), 1)


class OrchestrationConfigTest(Base):
    """The keys of design D8: generic defaults, range checks, the inverted gaps."""

    KEYS = {'short_agent_max_tools': 5, 'relaunch_similarity': 0.6, 'relaunch_min_gap_s': 300,
            'relaunch_max_gap_s': 21600, 'churn_relaunch_min': 3, 'churn_short_min': 3}

    def load(self, **values):
        if values:
            self.home.config(**values)
        with self.sandbox:
            return C.load()

    def test_defaults(self):
        cfg = self.load()
        self.assertEqual({k: cfg[k] for k in self.KEYS}, self.KEYS)
        for name in ('subagent-churn', 'subagent-churn-group'):
            self.assertIn(name, cfg['proposals'])

    def test_bad_similarity(self):
        for bad in (1.5, 0, -0.2, 'high', True):
            self.assertEqual(self.load(relaunch_similarity=bad)['relaunch_similarity'], 0.6, bad)
        self.assertEqual(self.load(relaunch_similarity=1)['relaunch_similarity'], 1)

    def test_inverted_gaps(self):
        cfg = self.load(relaunch_min_gap_s=600, relaunch_max_gap_s=300)
        self.assertEqual((cfg['relaunch_min_gap_s'], cfg['relaunch_max_gap_s']), (300, 21600))
        cfg = self.load(relaunch_min_gap_s=300, relaunch_max_gap_s=300)
        self.assertEqual((cfg['relaunch_min_gap_s'], cfg['relaunch_max_gap_s']), (300, 21600))
        cfg = self.load(relaunch_min_gap_s=60, relaunch_max_gap_s=7200)
        self.assertEqual((cfg['relaunch_min_gap_s'], cfg['relaunch_max_gap_s']), (60, 7200))

    def test_non_integers_and_low_values_keep_the_default(self):
        cfg = self.load(short_agent_max_tools=2.5, churn_relaunch_min=0, churn_short_min='3', relaunch_min_gap_s=1.5)
        self.assertEqual((cfg['short_agent_max_tools'], cfg['churn_relaunch_min'], cfg['churn_short_min'],
                          cfg['relaunch_min_gap_s']), (5, 3, 3, 300))
        self.assertEqual(self.load(short_agent_max_tools=0)['short_agent_max_tools'], 0)


BRIEF = 'Check whether the cache layer handles key expiry correctly in the storage module and report the files read'
BRIEF_AGAIN = BRIEF + ' again'


class AgentsReportTest(Base):
    """`usage-watch agents` (design D4): every field and every scenario of the requirement."""

    FIELDS = ('window', 'subagents', 'panel_members', 'nonpanel', 'sessions_with_subagents', 'active_session_days',
              'launches_per_session_day', 'short', 'short_share', 'relaunch', 'relaunch_share', 'relaunch_unknown',
              'first_call_ctx_median', 'first_call_units', 'first_call_share', 'units')

    def rep(self, days=7, now=NOW, project=None, start=None, **overrides):
        from usage_watch import agents
        with self.sandbox:
            if overrides:
                self.home.config(**overrides)
            cfg = C.load()
            collect_mod.collect(cfg, now)
            return agents.report(cfg, now, start if start is not None else now - days * 86400 * 1.0, project)

    def launch(self, agent, ts, prompt=BRIEF, desc='Explore', session='s1', **kw):
        self.home.subagent(session, agent, description=desc, first_prompt=prompt, ts=ts, **kw)

    def test_every_field_is_present_and_zero_on_an_empty_store(self):
        r = self.rep()
        for key in self.FIELDS:
            self.assertIn(key, r)
        self.assertEqual((r['subagents'], r['nonpanel'], r['launches_per_session_day'], r['short_share'],
                          r['first_call_ctx_median']), (0, 0, 0, 0, 0))
        self.assertEqual(set(r['units']), {'main', 'subagent', 'subagent_share'})
        self.assertNotIn('advisor', r)

    def test_panel_members_are_apart(self):
        self.home.transcript('s1').turn(NOW - 5 * H)
        for i in range(3):
            self.launch(f'p{i}', NOW - 3 * H + i * 700, prompt=BRIEF, desc=f'Panel member {i}')
        self.launch('n1', NOW - 2 * H, prompt='alpha beta gamma', desc='Explore one')
        self.launch('n2', NOW - H, prompt='delta epsilon zeta', desc='Explore two')
        r = self.rep()
        self.assertEqual((r['subagents'], r['panel_members'], r['nonpanel']), (5, 3, 2))
        self.assertEqual((r['short'], r['relaunch']), (2, 0))   # the panel members (same prompt, 5 tool calls or fewer) count in neither

    def test_short_agent_is_at_most_the_configured_tool_calls(self):
        self.launch('a1', NOW - 4 * H, prompt='one two three', tools=5)
        self.launch('a2', NOW - 3 * H, prompt='four five six', tools=6)
        r = self.rep(short_agent_max_tools=5)
        self.assertEqual((r['nonpanel'], r['short'], r['short_share']), (2, 1, 0.5))

    def test_relaunch_inside_the_gap_bounds(self):
        self.launch('a1', NOW - 4 * H, tools=9)
        self.launch('a2', NOW - 4 * H + 600, prompt=BRIEF_AGAIN, tools=9)
        r = self.rep()
        self.assertEqual((r['relaunch'], r['relaunch_share']), (1, 0.5))

    def test_templated_parallel_work_is_not_a_relaunch(self):
        self.launch('a1', NOW - 10 * H, tools=9)
        self.launch('a2', NOW - 10 * H + 120, prompt=BRIEF_AGAIN, tools=9)
        self.launch('b1', NOW - 20 * H, tools=9, session='s2')
        self.launch('b2', NOW - 20 * H + 7 * H, prompt=BRIEF_AGAIN, tools=9, session='s2')
        self.assertEqual(self.rep()['relaunch'], 0)

    def test_gap_and_similarity_boundaries(self):
        self.launch('a1', NOW - 10 * H, tools=9)
        self.launch('a2', NOW - 10 * H + 300, prompt=BRIEF_AGAIN, tools=9)           # exactly the minimum gap: not a re-launch
        self.launch('b1', NOW - 20 * H, tools=9, session='s2')
        self.launch('b2', NOW - 20 * H + 21600, prompt=BRIEF_AGAIN, tools=9, session='s2')   # exactly the maximum: is one
        self.launch('c1', NOW - 30 * H, tools=9, session='s3')
        self.launch('c2', NOW - 30 * H + 900, prompt='something else entirely different', tools=9, session='s3')
        self.assertEqual(self.rep(days=3)['relaunch'], 1)

    def test_relaunches_are_per_session(self):
        self.launch('a1', NOW - 4 * H, tools=9)
        self.launch('a2', NOW - 4 * H + 600, prompt=BRIEF_AGAIN, tools=9, session='other')
        self.assertEqual(self.rep()['relaunch'], 0)

    def test_unknown_prompt_is_neither_a_relaunch_nor_a_reference(self):
        self.launch('a1', NOW - 4 * H, prompt='', tools=9)
        self.launch('a2', NOW - 4 * H + 600, tools=9)
        self.launch('a3', NOW - 4 * H + 1200, prompt=BRIEF_AGAIN, tools=9)
        r = self.rep()
        self.assertEqual((r['relaunch_unknown'], r['relaunch']), (1, 1))   # a3 repeats a2; a1 is no reference

    def test_session_days_are_local_calendar_days(self):
        from datetime import datetime, timezone
        old = os.environ.get('TZ')
        os.environ['TZ'] = 'Etc/GMT-2'   # local time is UTC+2
        time.tzset()

        def restore():
            if old is None:
                os.environ.pop('TZ', None)
            else:
                os.environ['TZ'] = old
            time.tzset()
        self.addCleanup(restore)
        base = datetime(2026, 1, 14, 21, 50, tzinfo=timezone.utc).timestamp()   # 23:50 local on the 14th
        self.launch('a1', base, prompt='alpha beta gamma', tools=9)
        self.launch('a2', base + 1200, prompt='delta epsilon zeta', tools=9)    # 00:10 local on the 15th
        self.launch('a3', base + 1800, prompt='eta theta iota', tools=9)        # the same local day as a2
        self.assertEqual(self.rep()['active_session_days'], 2)

    def test_old_advisor_records_do_not_make_a_section_and_still_weigh_in_the_total(self):
        tr = self.home.transcript('s-adv')
        tr.user(NOW - 5 * H, 'work')
        for i in range(6):
            advisor_calls(tr, NOW - 5 * H + i * 60, 1)
        r = self.rep()
        self.assertNotIn('advisor', r)
        self.assertEqual(r['units']['subagent_share'], 0)

    def test_a_past_window_ignores_later_records(self):
        self.launch('old', NOW - 13 * 86400, prompt='alpha beta gamma', tools=9)
        self.launch('in', NOW - 8 * 86400, prompt='delta epsilon zeta', tools=9)
        self.launch('late', NOW - 3 * 86400, prompt='eta theta iota', tools=9)
        r = self.rep(now=NOW - 5 * 86400, days=7)
        self.assertEqual((r['subagents'], r['nonpanel']), (1, 1))   # only the one that started inside the window
        self.assertEqual(r['window']['end'], C.iso(NOW - 5 * 86400))

    def test_since_and_project_restrict_the_window(self):
        for i, slug in enumerate(('-work-alpha', '-work-beta')):
            self.home.transcript(f's{i}', slug=slug, cwd=f'/work/{slug[6:]}').turn(NOW - 5 * H)
            self.home.subagent(f's{i}', 'x', slug=slug, first_prompt='one two three', ts=NOW - 3 * H)
        with self.sandbox:
            cfg = C.load()
            collect_mod.collect(cfg, NOW)
            projects = sorted(Data(cfg, NOW).session(f's{i}')['project'] for i in range(2))
        self.assertEqual(len(set(projects)), 2)
        self.assertEqual(self.rep(project=projects[0])['subagents'], 1)
        self.assertEqual(self.rep(start=NOW - H)['subagents'], 0)

    def test_first_calls_and_units(self):
        self.home.transcript('s1').turn(NOW - 5 * H, calls=1)
        self.launch('a1', NOW - 3 * H, tools=9, calls=2, cr=1000)
        self.launch('a2', NOW - 2 * H, prompt='alpha beta gamma', tools=9, cr=3000)
        r = self.rep(prices={'.': [1e6, 1e6, 1e6, 1e6, 0]})   # one unit per input-side token, none for output
        self.assertEqual(r['first_call_ctx_median'], 2010)       # median of 1010 and 3010
        self.assertEqual(r['first_call_units'], 4020)
        self.assertEqual(r['units']['subagent'], 4020 + 10)      # the second call of a1 loads 10 input tokens
        self.assertGreater(r['units']['main'], 0)
        self.assertAlmostEqual(r['first_call_share'], 4020 / 4030, places=4)


class MachineRoleStandbyTest(Base):
    """On a machine whose role is standby (config piece machine-role) usage-watch keeps measuring; only the claim of the
    usage role, which `supervisor-lock usage-role --claim` takes, is held."""

    SUPERVISOR_LOCK = str(REPO_ROOT / 'global/scripts/supervisor-lock')
    HOST = {'MACHINE_ROLE_HOST': 'this-host'}

    def setUp(self):
        super().setUp()
        self.home.piece('machine-role', {'hosts': {'this-host': 'standby'}, 'default': 'active'})
        self.home.transcript('s1').turn(NOW - 5 * H)

    def claim(self):
        e = self.home.env(now=NOW)
        e.update(self.HOST)
        return subprocess.run([sys.executable, self.SUPERVISOR_LOCK, 'usage-role', '--claim', '--session', 'local_usage',
                               '--dir', self.tmp], capture_output=True, text=True, env=e, timeout=120)

    def test_measurement_stays_on(self):
        self.assertEqual(self.run_cli('tick', env=self.HOST).returncode, 0)
        r = self.run_cli('status', '--json', env=self.HOST)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertGreaterEqual(json.loads(r.stdout)['calls']['total'], 1)
        self.assertEqual(self.run_cli('agents', '--json', env=self.HOST).returncode, 0)
        self.assertTrue(os.path.isdir(os.path.join(self.home.state)))

    def test_the_claim_is_held_and_says_why(self):
        r = self.claim()
        self.assertEqual(r.returncode, 11, r.stdout)
        self.assertIn('Esta máquina está en reserva', r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.home.supervisor, 'usage-role.json')))

    def test_the_same_claim_works_when_the_host_is_active(self):
        self.home.piece('machine-role', {'hosts': {'this-host': 'active'}, 'default': 'standby'})
        r = self.claim()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('CLAIMED', r.stdout)


class AgentsCommandTest(Base):
    """The `agents` subcommand: arguments, output and the read-only guarantee."""

    def launch(self, agent, ts, prompt=BRIEF, desc='Explore', session='s1', **kw):
        self.home.subagent(session, agent, description=desc, first_prompt=prompt, ts=ts, **kw)

    def populate(self):
        self.home.transcript('s1').turn(NOW - 5 * H)
        self.launch('a1', NOW - 4 * H, tools=9)
        self.launch('a2', NOW - 4 * H + 600, prompt=BRIEF_AGAIN, tools=9)
        self.assertEqual(self.run_cli('tick').returncode, 0)   # collect, detect and the page: the store is populated

    @staticmethod
    def tree(root):
        out = {}
        for base, _, files in os.walk(root):
            for name in files:
                path = os.path.join(base, name)
                with open(path, 'rb') as fh:
                    out[path] = (os.stat(path).st_mtime_ns, fh.read())
        return out

    def test_json_and_text_output(self):
        self.populate()
        r = self.run_cli('agents', '--days', '7', '--json')
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual((data['nonpanel'], data['relaunch'], data['short']), (2, 1, 0))
        text = self.run_cli('agents', '--since', C.iso(NOW - 6 * H)).stdout
        self.assertIn('relaunch: 1\n', text)
        self.assertNotIn('advisor', text)
        self.assertNotIn('{', text)

    def test_read_only(self):
        self.populate()
        before = self.tree(self.home.root)
        self.assertIn(os.path.join(self.home.state, 'usage.html'), before)
        for args in (('agents',), ('agents', '--json'), ('agents', '--days', '1', '--project', 'nowhere')):
            self.assertEqual(self.run_cli(*args).returncode, 0, args)
        self.assertEqual(self.tree(self.home.root), before)

    def test_bad_arguments_exit_two(self):
        for args in (('--days', '0'), ('--days', '-3'), ('--days', 'many'), ('--since', 'yesterday'),
                     ('--days', '1', '--since', C.iso(NOW - H)), ('--since', C.iso(NOW + H))):
            r = self.run_cli('agents', *args)
            self.assertEqual((r.returncode, r.stdout), (2, ''), args)

    def test_help_lists_the_options(self):
        r = self.run_cli('agents', '--help')
        self.assertEqual(r.returncode, 0)
        for option in ('--days', '--since', '--project', '--json'):
            self.assertIn(option, r.stdout)
        self.assertRegex(self.run_cli('--help').stdout, r'\n\s+agents\s')

    def test_fractional_days_and_the_clock(self):
        self.populate()
        r = self.run_cli('agents', '--days', '0.1', '--json')   # 2.4 hours: the agents started 4 hours ago are out
        self.assertEqual(json.loads(r.stdout)['subagents'], 0)
        past = self.run_cli('--now', C.iso(NOW - 3 * H), 'agents', '--days', '1', '--json', now=NOW)
        self.assertEqual(json.loads(past.stdout)['subagents'], 2)


class TurnTest(Base):
    def origins(self):
        d, _ = self.data()
        return sorted(t['origin'] for t in d.turns.values()), d

    def test_one_origin_per_kind(self):
        tr = self.home.transcript('s1')
        for i, kind in enumerate(('task-notification', 'peer', 'child', 'app', 'unheard-of')):
            tr.user(NOW - 1000 + i, 'x', origin=kind)
        tr.user(NOW - 900, 'typed by the developer')
        tr.user(NOW - 890, 'summary', compact=True)
        tr.user(NOW - 880, '<task-notification> done')
        tr.tool_result(NOW - 870)
        tr.user(NOW - 860, 'meta', meta=True)
        origins, d = self.origins()
        self.assertEqual(origins, sorted(['task', 'peer', 'child', 'app', 'other', 'human', 'compact', 'task']))
        self.assertTrue(Data.is_automatic('task') and not Data.is_automatic('human')
                        and not Data.is_automatic('compact') and not Data.is_automatic('subagent'))

    def test_routine_from_the_app_record(self):
        self.home.app_record('local_r', 's-rout', self.home.root, scheduled='task-1')
        self.home.transcript('s-rout').user(NOW - 100, 'typed prompt').assistant(NOW - 90)
        d, _ = self.data()
        self.assertEqual([t['origin'] for t in d.turns.values()], ['routine'])
        self.assertEqual(d.calls[0]['origin'], 'routine')

    def test_each_main_call_belongs_to_its_turn(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 100, 'first', uuid='t1').assistant(NOW - 99).tool_result(NOW - 98).assistant(NOW - 97)
        tr.user(NOW - 50, 'second', origin='task-notification', uuid='t2').assistant(NOW - 49)
        d, _ = self.data()
        self.assertEqual([c['turn'] for c in d.calls], ['t1', 't1', 't2'])
        self.assertEqual([c['origin'] for c in d.calls], ['human', 'human', 'task'])


class WeightTest(Base):
    def test_configured_weights(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 100, 'x')
        tr.assistant(NOW - 90, model='model-w', inp=1000, cw5=2000, cw1h=3000, cr=4000, out=5000)
        d, _ = self.data(prices={'^model-w$': [1, 2, 3, 0.5, 10]})
        expected = (1000 * 1 + 2000 * 2 + 3000 * 3 + 4000 * 0.5 + 5000 * 10) / 1e6
        self.assertAlmostEqual(d.calls[0]['units'], expected)

    def test_unpriced_model(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 100, 'x')
        tr.assistant(NOW - 90, model='model-free', inp=7, out=3)
        s = self.status(prices={'^other$': [1, 1, 1, 1, 1]})
        self.assertEqual(s['unpriced_models'], {'model-free': 10})


class AttributionTest(Base):
    def test_worktree_of_a_project(self):
        repo = self.home.git_repo('main-repo')
        tree = self.home.worktree(repo, 'feature-tree')
        self.home.transcript('s-wt', cwd=tree).user(NOW - 100, 'x').assistant(NOW - 90)
        d, _ = self.data()
        self.assertEqual(d.session('s-wt')['project'], 'main-repo')

    def test_not_git_and_unknown(self):
        self.home.transcript('s-plain', cwd=os.path.join(self.home.root, 'gone', 'plain-dir')).user(NOW - 100, 'x')
        self.home.transcript('s-none').user(NOW - 100, 'x')
        d, _ = self.data()
        self.assertEqual((d.session('s-plain')['project'], d.session('s-none')['project']), ('plain-dir', 'unknown'))

    def test_questions_session_of_a_lock(self):
        repo = self.home.git_repo('proj')
        self.home.lock('proj', repo, 'local_sup', mailbox='local_box', closer='local_close')
        self.home.app_record('local_box', 'cli-box', repo)
        self.home.app_record('local_sup', 'cli-sup', repo)
        self.home.app_record('local_close', 'cli-close', repo)
        for cli in ('cli-box', 'cli-sup', 'cli-close', 'cli-other'):
            self.home.transcript(cli, cwd=repo).user(NOW - 100, 'x').assistant(NOW - 90)
        d, _ = self.data()
        self.assertEqual({k: d.session(k)['role'] for k in ('cli-box', 'cli-sup', 'cli-close', 'cli-other')},
                         {'cli-box': 'questions', 'cli-sup': 'supervisor', 'cli-close': 'closer', 'cli-other': 'worker'})
        self.assertEqual(d.session('cli-box')['app_id'], 'local_box')

    def test_usage_role_holder(self):
        self.home.app_record('local_u', 'cli-u', self.home.root)
        self.home.usage_role('local_u')
        self.home.transcript('cli-u').user(NOW - 100, 'x')
        d, _ = self.data()
        self.assertEqual(d.session('cli-u')['role'], 'usage')

    def test_released_lock(self):
        repo = self.home.git_repo('proj')
        self.home.lock('proj', repo, 'local_sup', mailbox='local_box', released=True)
        self.home.app_record('local_box', 'cli-box', repo)
        self.home.transcript('cli-box', cwd=repo).user(NOW - 100, 'x')
        d, _ = self.data()
        self.assertEqual(d.session('cli-box')['role'], 'worker')

    def test_without_supervision(self):
        self.home.app_record('local_r', 's-rout', self.home.root, scheduled='t')
        self.home.transcript('s-rout').user(NOW - 100, 'x').assistant(NOW - 90)
        self.home.transcript('s-w').user(NOW - 100, 'x').assistant(NOW - 90)
        self.home.subagent('s-w', 'p1', description='Panel member', ts=NOW - 50)
        self.assertFalse(os.path.exists(self.home.supervisor))
        self.assertEqual(self.run_cli('collect').returncode, 0)
        d, _ = self.data()
        self.assertLessEqual({d.session(s)['role'] for s in d.info}, {'routine', 'panel', 'subagent', 'worker'})

    def _copy(self, account, app_id, mtime, **rec):
        folder = os.path.join(self.home.app, account, 'org')
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f'{app_id}.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(dict({'sessionId': app_id}, **rec), fh)
        os.utime(path, (mtime, mtime))
        return path

    def test_one_record_per_session_the_newest_copy_with_only_the_read_fields(self):
        """The app keeps a copy per account; the newest wins, and the heavy fields nobody reads are not kept."""
        self._copy('acct-a', 'local_x', NOW - 300, cliSessionId='cli-x', title='old', cwd=self.home.root)
        self._copy('acct-b', 'local_x', NOW - 100, cliSessionId='cli-x', title='new', cwd=self.home.root,
                   remoteMcpServersConfig={'big': 'x' * 1000})
        with self.sandbox:
            recs = attribution.app_records(C.load())
        self.assertEqual([(r['sessionId'], r['title']) for r in recs], [('local_x', 'new')])
        self.assertNotIn('remoteMcpServersConfig', recs[0])

    def test_a_newest_copy_that_does_not_parse_falls_back_to_an_older_one(self):
        self._copy('acct-a', 'local_y', NOW - 300, cliSessionId='cli-y', title='good')
        broken = self._copy('acct-b', 'local_y', NOW - 100)
        with open(broken, 'w', encoding='utf-8') as fh:
            fh.write('{"sessionId": "local_y", "tit')
        os.utime(broken, (NOW - 100, NOW - 100))
        with self.sandbox:
            recs = attribution.app_records(C.load())
        self.assertEqual([r['title'] for r in recs], ['good'])

    def test_an_unchanged_record_is_not_parsed_again(self):
        """Same path, mtime and size: the cached fields; a rewrite (new mtime): parsed again."""
        path = self._copy('acct-a', 'local_z', NOW - 300, cliSessionId='cli-z', title='aaaa')
        with self.sandbox:
            cfg = C.load()
            self.assertEqual(attribution.app_records(cfg)[0]['title'], 'aaaa')
            self.assertTrue(os.path.isfile(os.path.join(self.home.state, attribution.APP_CACHE)))
            with open(path, 'w', encoding='utf-8') as fh:   # same size, same mtime: not read
                json.dump({'sessionId': 'local_z', 'cliSessionId': 'cli-z', 'title': 'bbbb'}, fh)
            os.utime(path, (NOW - 300, NOW - 300))
            self.assertEqual(attribution.app_records(cfg)[0]['title'], 'aaaa')
            os.utime(path, (NOW - 200, NOW - 200))
            self.assertEqual(attribution.app_records(cfg)[0]['title'], 'bbbb')

    def test_a_tick_builds_the_data_once(self):
        self.home.transcript('s-1').user(NOW - 100, 'x').assistant(NOW - 90)
        built = []
        real = data_mod.Data.__init__

        def counting(obj, *a, **k):
            built.append(1)
            real(obj, *a, **k)
        from usage_watch import cli as cli_mod
        with self.sandbox, mock.patch.object(data_mod.Data, '__init__', counting):
            self.assertEqual(cli_mod.cmd_tick(None, C.load(), NOW), 0)
        self.assertEqual(len(built), 1)

    def test_no_supervision_code_and_no_machine_names(self):
        pkg = REPO_ROOT / 'global/scripts/lib/usage_watch'
        text = ''.join(p.read_text() for p in sorted(pkg.glob('*.py')))
        # part B runs ask-queue and supervisor-lock as subprocesses from role.py only; nothing imports supervision code
        self.assertNotRegex(text, r'from \.\.supervisor|import supervisor|lib/supervisor')
        measuring = ''.join(p.read_text() for p in sorted(pkg.glob('*.py')) if p.name not in ROLE_MODULES)
        self.assertNotRegex(measuring, r'supervisor-lock|ask-queue')
        for name in ROLE_MODULES - {'role.py'}:
            self.assertNotRegex((pkg / name).read_text(), r"'~/\.claude/scripts/")
        defaults = (REPO_ROOT / 'global/config/usage-watch.json').read_text()
        for blob in (text, defaults, (REPO_ROOT / 'global/scripts/usage-watch').read_text()):
            self.assertNotRegex(blob, r'/home/|/Users/')


class RetentionTest(Base):
    def test_old_records_are_pruned_and_findings_stay(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 20 * 86400, 'old').assistant(NOW - 20 * 86400 + 1, msg_id='old')
        with self.sandbox:
            self.home.config(retention_days=30)
            cfg = C.load()
            collect_mod.collect(cfg, NOW)
            store.write(cfg, {'x-1': {'id': 'x-1', 'state': 'asked'}})
            before = read(store.store_path(cfg))
            self.home.config(retention_days=15)
            cfg = C.load()
            collect_mod.collect(cfg, NOW)
            self.assertEqual(Data(cfg, NOW).calls, [])
            self.assertEqual(read(store.store_path(cfg)), before)


# ---------------------------------------------------------------------------------------------------- 3. rules
class RuleCasesTest(Base):
    """The firing and the healthy case of every rule (the same cases as `self-test`)."""

    def check(self, rule, builder, overrides, fire):
        sub = Sandbox(os.path.join(self.tmp, f'{rule}-{fire}'))
        with sub as home:
            home.config(**overrides)
            builder(home, NOW)
            cfg = C.load()
            collect_mod.collect(cfg, NOW)
            found = [c for c in rules.detect(cfg, NOW) if c['rule'] == rule]
        if rule == 'pace':   # the burst is one session's, so its project fires too; the spec names the project
            found = [c for c in found if c['scope']['kind'] == 'project']
        self.assertEqual(len(found), 1 if fire else 0, f'{rule} fire={fire}: {found}')
        return found

    def test_every_rule(self):
        for rule, fire, healthy, overrides in scenarios.CASES:
            with self.subTest(rule=rule):
                found = self.check(rule, fire, overrides, True)
                self.check(rule, healthy, overrides, False)
                f = found[0]
                for key in ('id', 'rule', 'scope', 'evidence', 'saving_units_per_day', 'proposal', 'applier', 'undo'):
                    self.assertIn(key, f)
                self.assertRegex(f['id'], r'^[a-z-]+-[0-9a-f]{10}$')

    def test_pace_finding_is_for_the_project(self):
        with Sandbox(os.path.join(self.tmp, 'pace-scope')) as home:
            home.config(**scenarios.case_overrides('pace'))
            scenarios.pace_fire(home, NOW)
            cfg = C.load()
            collect_mod.collect(cfg, NOW)
            found = [c for c in rules.detect(cfg, NOW) if c['rule'] == 'pace']
        self.assertEqual(len([c for c in found if c['scope']['kind'] == 'project']), 1)

    def test_pace_no_history(self):
        self.home.transcript('s-new').user(NOW - 1800, 'x').assistant(NOW - 1700, inp=500)
        found = [c for c in self.detect(prices=scenarios.UNIT_PER_INPUT_TOKEN) if c['rule'] == 'pace']
        self.assertEqual(found, [])

    def test_pace_above_the_sustainable_pace(self):
        tr = self.home.transcript('s-sus', cwd=self.home.root)
        tr.user(NOW - 5 * H, 'x')
        for i in range(3):
            tr.assistant(NOW - 5 * H + i * H, inp=5)
        found = [c for c in self.detect(prices=scenarios.UNIT_PER_INPUT_TOKEN, weekly_budget_units=168,
                                        pace_sustainable_window_h=6, pace_sustainable_share=2, pace_min_units=1000)
                 if c['rule'] == 'pace' and c['scope']['kind'] == 'project']
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['evidence']['limit'], 12)

    def test_role_model_proposes_a_session_model(self):
        f = self.check('role-model', scenarios.role_fire, {}, True)[0]
        self.assertEqual((f['proposal']['kind'], f['applier'], f['target_app_id']),
                         ('session-model', 'usage-role', 'local_box'))

    def test_expensive_automation_without_app_record_is_a_note(self):
        f = self.check('expensive-automation', scenarios.automation_fire, {'automation_min_share': 0.6}, True)[0]
        self.assertEqual((f['proposal']['kind'], f['applier']), ('note', 'project-supervisor'))

    def test_loop_same_tool_call(self):
        self.home.live('s-call')
        tr = self.home.transcript('s-call')
        tr.user(NOW - 3 * H, 'x')
        for i in range(7):
            tr.assistant(NOW - 3 * H + i * 120, tools=[('Bash', {'command': 'ls'})], text=f'try {i} {"abcdefg"[i]}')
        found = [c for c in self.detect() if c['rule'] == 'loop']
        self.assertEqual([f['evidence']['kind'] for f in found], ['same-call'])


class StoreTest(Base):
    def config_trigger_sessions(self, home, n=3):
        for s in range(n):
            home.transcript(f's{s}').turn(NOW - 3 * H)
            for i in range(3):
                home.subagent(f's{s}', f'a{s}{i}', description='Explore', ts=NOW - H + i, model=scenarios.EXPENSIVE)

    def test_detect_twice(self):
        scenarios.large_fire(self.home, NOW)
        self.assertEqual(self.run_cli('tick').returncode, 0)
        first = self.run_cli('list', '--json')
        r = self.run_cli('detect', now=NOW + 60)
        self.assertIn('0 new finding(s), 1 refreshed', r.stdout)
        findings = json.loads(self.run_cli('list', '--json').stdout)
        self.assertEqual(len(findings), 1)
        self.assertNotEqual(json.loads(first.stdout)[0]['last_seen'], findings[0]['last_seen'])

    def test_one_config_proposal_from_many_sessions(self):
        self.config_trigger_sessions(self.home)
        found = [c for c in self.detect() if c['proposal']['kind'] == 'config']
        self.assertEqual(len(found), 1)
        f = found[0]
        self.assertEqual((f['scope']['kind'], f['proposal']['piece'], f['proposal']['key'], f['proposal']['value']),
                         ('machine', 'agent-model-gate', 'enabled', True))
        self.assertEqual(f['evidence']['sessions'], ['s0', 's1', 's2'])
        self.assertEqual(f['evidence']['rules'], ['expensive-subagents'])
        self.assertTrue(f['id'].startswith('config-'))

    def test_value_already_in_effect(self):
        self.config_trigger_sessions(self.home, 1)
        self.home.piece('agent-model-gate', {'enabled': True})
        self.assertEqual([c for c in self.detect() if c['proposal']['kind'] == 'config'], [])

    def test_asked_and_rejected_are_untouched(self):
        scenarios.large_fire(self.home, NOW)
        scenarios.idle_fire(self.home, NOW)
        self.assertEqual(self.run_cli('tick').returncode, 0)
        with self.sandbox:
            cfg = C.load()
            findings = store.read(cfg)
            for f, state in zip(sorted(findings.values(), key=lambda f: f['rule']), ('asked', 'rejected')):
                f['state'] = state
            store.write(cfg, findings)
            before = json.dumps(store.read(cfg), sort_keys=True)
        self.assertEqual(self.run_cli('detect', now=NOW + 60).returncode, 0)
        with self.sandbox:
            self.assertEqual(json.dumps(store.read(C.load()), sort_keys=True), before)

    def test_corrupt_store_is_moved_aside(self):
        os.makedirs(self.home.state, exist_ok=True)
        with open(os.path.join(self.home.state, 'findings.json'), 'w') as fh:
            fh.write('{broken')
        scenarios.large_fire(self.home, NOW)
        r = self.run_cli('tick')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.home.state, 'findings.json.corrupt-1')))
        self.assertEqual(len(json.loads(self.run_cli('list', '--json').stdout)), 1)

    def test_id_is_stable_and_scoped(self):
        self.assertEqual(store.finding_id('loop', 'session', 's1', 'x'), store.finding_id('loop', 'session', 's1', 'x'))
        self.assertNotEqual(store.finding_id('loop', 'session', 's1', 'x'), store.finding_id('loop', 'session', 's2', 'x'))


# ---------------------------------------------------------------------------------------------------- 4. reporting
class StatusTest(Base):
    def test_red_pace(self):
        # NOW is a Thursday 12:00 UTC; a week starting Tuesday 18:00 is 42 of 168 hours in: a quarter of the week
        tr = self.home.transcript('s1')
        tr.user(NOW - H, 'x').assistant(NOW - 600, inp=40)
        s = self.status(prices=scenarios.UNIT_PER_INPUT_TOKEN, weekly_budget_units=100, week_start_weekday=1,
                        week_start_hour=18)
        self.assertEqual((s['week_elapsed_share'], s['pace']), (0.25, 'red'))

    def test_no_budget(self):
        self.home.transcript('s1').user(NOW - H, 'x').assistant(NOW - 600)
        s = self.status()
        self.assertEqual(s['pace'], 'unknown')
        self.assertIn('pace unknown', self.run_cli('status').stdout)

    def test_empty_home(self):
        s = self.status()
        self.assertEqual((s['calls']['total'], s['week_units'], s['pace']), (0, 0, 'unknown'))
        line = self.run_cli('status').stdout
        self.assertIn('pace unknown', line)
        self.assertIn('findings new 0, minor 0, asked 0, authorized 0', line)

    def test_home_project_without_questions_session_warns(self):
        repo = self.home.git_repo('home-proj')
        self.home.usage_role('local_u', home_project=repo)
        self.assertIn('warning', self.run_cli('status').stdout)
        self.home.lock('home-proj', repo, 'local_sup', mailbox='local_box')
        self.assertNotIn('warning', self.run_cli('status').stdout)


# ------------------------------------------------------------------------------------------------ 4b. the aggregate
def record(state, day, call_id, ts, model='model-small', kind='main', **tokens):
    """One call record appended to <state>/calls/<day>.jsonl, in the collector's shape."""
    folder = os.path.join(state, 'calls')
    os.makedirs(folder, exist_ok=True)
    rec = {'id': call_id, 'ts': ts, 'model': model, 'kind': kind, 'session': 's1', 'in': 0, 'cw5': 0, 'cw1h': 0,
           'cr': 0, 'out': 0, **tokens}
    with open(os.path.join(folder, day + '.jsonl'), 'a', encoding='utf-8') as fh:
        fh.write(json.dumps(rec) + '\n')


class AggregateTest(Base):
    def test_a_whole_hour_belongs_to_the_bucket_before_it(self):
        h = int(NOW // H)
        self.assertEqual(NOW, h * H)
        self.assertEqual([aggregate.hour_of(t) for t in (NOW - H + 1, NOW - 0.5, NOW, NOW + 0.5, NOW + 1)],
                         [h - 1, h - 1, h - 1, h, h])

    def test_build_sums_per_hour_model_and_kind_without_duplicates(self):
        state, h = self.home.state, int(NOW // H)
        record(state, '2026-01-14', 'a', NOW - 600, **{'in': 1, 'out': 2})
        record(state, '2026-01-14', 'b', NOW, **{'in': 10, 'cr': 5})
        record(state, '2026-01-14', 'c', NOW + 1, **{'in': 100})
        record(state, '2026-01-15', 'a', NOW - 600, **{'in': 3, 'out': 4})   # the same id again: the last one wins
        record(state, '2026-01-15', 'd', NOW - 60, kind='subagent', cw5=7)
        record(state, '2026-01-15', 'e', NOW - 60, model='model-other', cw1h=9)
        built = aggregate.build(state, NOW, 3)
        self.assertEqual((built['version'], built['collected_at'], built['skipped_lines']), (1, NOW, 3))
        sizes = [[name, os.path.getsize(os.path.join(state, 'calls', name))]
                 for name in ('2026-01-14.jsonl', '2026-01-15.jsonl')]
        self.assertEqual(built['sources'], sizes)
        rows = {(r['hour'], r['model'], r['kind']): (r['calls'], r['in'], r['cw5'], r['cw1h'], r['cr'], r['out'])
                for r in built['buckets']}
        self.assertEqual(rows, {(h - 1, 'model-small', 'main'): (2, 13, 0, 0, 5, 4),
                                (h - 1, 'model-small', 'subagent'): (1, 0, 7, 0, 0, 0),
                                (h - 1, 'model-other', 'main'): (1, 0, 0, 9, 0, 0),
                                (h, 'model-small', 'main'): (1, 100, 0, 0, 0, 0)})

    def test_written_and_read_back(self):
        state = self.home.state
        self.assertIsNone(aggregate.read(state))
        record(state, '2026-01-15', 'a', NOW - 60, out=1)
        built = aggregate.build(state, NOW, 0)
        aggregate.write(state, built)
        self.assertEqual(aggregate.read(state), built)

    def test_invalid_shapes_are_not_read_and_the_file_is_left_alone(self):
        state = self.home.state
        record(state, '2026-01-15', 'a', NOW - 60, out=1)
        good = aggregate.build(state, NOW, 0)
        row = good['buckets'][0]
        bad = [[], 'text', None, {}, dict(good, version=2), dict(good, version=True), dict(good, collected_at='now'),
               dict(good, collected_at=float('nan')), dict(good, collected_at=1e300), dict(good, skipped_lines=-1),
               dict(good, sources={}), dict(good, sources=[['x']]), dict(good, sources=[['x', 'big']]),
               dict(good, buckets={}), dict(good, buckets=[1]), dict(good, buckets=[dict(row, hour=1.5)]),
               dict(good, buckets=[dict(row, model=None)]), dict(good, buckets=[dict(row, out='1')]),
               dict(good, buckets=[{k: v for k, v in row.items() if k != 'calls'}])]
        texts = [json.dumps(value) for value in bad] + ['{not json', '']
        for text in texts:
            with self.subTest(text=text[:80]):
                with open(aggregate.path(state), 'w', encoding='utf-8') as fh:
                    fh.write(text)
                self.assertIsNone(aggregate.read(state))
                self.assertEqual(read(aggregate.path(state)), text)
        self.assertEqual(sorted(os.listdir(state)), ['aggregate.json', 'calls'])


class AggregateCollectTest(Base):
    def setUp(self):
        super().setUp()
        self.tr = self.home.transcript('s1')
        self.tr.user(NOW - 600, 'go').assistant(NOW - 500, msg_id='m1', inp=5, out=7)

    def collect(self, now=NOW):
        with self.sandbox:
            return collect_mod.collect(C.load(), now)

    def stored(self):
        return aggregate.read(self.home.state)

    def totals(self):
        rows = self.stored()['buckets']
        return sum(r['calls'] for r in rows), sum(r['in'] for r in rows), sum(r['out'] for r in rows)

    def test_collect_writes_the_aggregate_of_the_records(self):
        self.tr.raw('{not json')
        self.collect()
        data = self.stored()
        self.assertEqual((data['collected_at'], data['skipped_lines']), (NOW, 1))
        self.assertEqual(data['sources'], aggregate.sources(self.home.state))
        self.assertEqual(self.totals(), (1, 5, 7))

    def test_nothing_new_refreshes_only_the_time_and_the_skipped_count(self):
        self.collect()
        before = self.stored()
        self.tr.raw('{not json')
        with mock.patch.object(aggregate, 'read_calls', side_effect=AssertionError('records read')):
            self.collect(NOW + 60)
        self.assertEqual(self.stored(), dict(before, collected_at=NOW + 60, skipped_lines=1))

    def test_a_damaged_aggregate_is_rebuilt_with_nothing_new(self):
        self.collect()
        good = self.stored()
        file = aggregate.path(self.home.state)
        for label, damage in (('deleted', None), ('not JSON', '{not json'),
                              ('other version', json.dumps(dict(good, version=99, buckets=[])))):
            with self.subTest(case=label):
                if damage is None:
                    os.remove(file)
                else:
                    with open(file, 'w', encoding='utf-8') as fh:
                        fh.write(damage)
                self.assertEqual(self.collect()['calls'], 0)
                self.assertEqual(self.stored(), good)

    def test_a_run_that_died_before_writing_is_repaired(self):
        self.collect()
        self.tr.assistant(NOW - 400, msg_id='m2', inp=1, out=1)
        with mock.patch.object(aggregate, 'refresh', side_effect=RuntimeError('died')), self.assertRaises(RuntimeError):
            self.collect()
        self.assertNotEqual(self.stored()['sources'], aggregate.sources(self.home.state))
        self.assertEqual(self.collect()['calls'], 0)
        self.assertEqual(self.totals(), (2, 6, 8))

    def test_pruned_records_leave_the_sums(self):
        self.home.transcript('s-old').user(NOW - 20 * 86400, 'old').assistant(NOW - 20 * 86400 + 1, inp=100, out=100)
        self.home.config(retention_days=30)
        self.collect()
        self.assertEqual(self.totals(), (2, 105, 107))
        self.home.config(retention_days=15)
        self.assertEqual(self.collect()['pruned_files'], 2)
        self.assertEqual(self.totals(), (1, 5, 7))


class StatusAggregateTest(Base):
    PRICES = {'^model-small$': [1, 2, 3, 0.1, 5], '^model-adv$': [3, 0, 0, 0, 7]}

    def json_status(self, now=NOW):
        r = self.run_cli('status', '--json', now=now)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def line(self, now=NOW):
        r = self.run_cli('status', now=now)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def collect(self, now=NOW):
        r = self.run_cli('collect', now=now)
        self.assertEqual(r.returncode, 0, r.stderr)

    def one_call(self):
        tr = self.home.transcript('s1')
        tr.user(NOW - 600, 'go').assistant(NOW - 500, msg_id='m1', inp=1000000, out=0)
        return tr

    def state_files(self):
        out = {}
        for folder, _, names in os.walk(self.home.state):
            for name in names:
                file = os.path.join(folder, name)
                with open(file, 'rb') as fh:
                    out[os.path.relpath(file, self.home.state)] = (fh.read(), os.stat(file).st_mtime_ns)
        return out

    def assert_same_as_the_records(self):
        shown = self.json_status()
        with self.sandbox:
            cfg = C.load()
            d = Data(cfg, NOW)
            week = d.since(report.week_start(cfg, NOW))
            skipped = collect_mod.skipped_lines(cfg)
        calls = {k: len([c for c in d.calls if c['kind'] == k]) for k in ('main', 'subagent', 'advisor')}
        tokens = {k: sum(c[k] for c in d.calls) for k in ('in', 'cw5', 'cw1h', 'cr', 'out')}
        self.assertEqual(shown['calls'], dict(calls, total=len(d.calls)))
        self.assertEqual(shown['tokens'], tokens)
        self.assertEqual(shown['unpriced_models'], d.unpriced)
        self.assertEqual(shown['skipped_lines'], skipped)
        self.assertAlmostEqual(shown['week_units'], sum(c['units'] for c in week), delta=0.001)
        self.assertAlmostEqual(shown['total_units'], sum(c['units'] for c in d.calls), delta=0.001)
        self.assertEqual(shown['aggregate'], 'ok')
        return shown, d, week

    def test_same_figures_as_the_records_in_one_run_or_several(self):
        self.home.config(prices=self.PRICES)
        with self.sandbox:
            start = report.week_start(C.load(), NOW)
        tr = self.home.transcript('s1')
        tr.user(start - 7200, 'go')
        tr.assistant(start - 3600, msg_id='before', inp=1000)
        tr.assistant(start, msg_id='at-start', inp=500000)          # not in the week
        tr.assistant(start + 1, msg_id='after-start', out=300000)
        tr.assistant(start + 3600, msg_id='dup', inp=111, cw5=22, cw1h=33, cr=44, out=55)
        tr.raw('{not json')
        self.collect()
        self.assert_same_as_the_records()
        again = self.home.transcript('s1-resumed')
        again.user(NOW - 7200, 'go')
        again.assistant(start + 90000, msg_id='dup', inp=222, out=66)   # the same id, in another day file
        again.assistant(NOW - 3600, msg_id='adv', iterations=[
            {'type': 'message', 'input_tokens': 7000, 'output_tokens': 100},
            {'type': 'advisor_message', 'model': 'model-adv', 'input_tokens': 40000, 'output_tokens': 4000}])
        again.assistant(NOW - 10, msg_id='other', model='model-unpriced', inp=9, out=1)
        self.home.subagent('s1', 'a1', ts=NOW - 5000)
        self.collect()
        shown, d, week = self.assert_same_as_the_records()
        self.assertEqual(len([c for c in d.calls if c['id'] == 'dup']), 1)
        self.assertNotIn('at-start', [c['id'] for c in week])
        self.assertEqual((shown['calls']['advisor'], shown['calls']['subagent']), (1, 1))
        self.assertEqual(list(shown['unpriced_models']), ['model-unpriced'])
        self.assertEqual(shown['collected_at'], C.iso(NOW))

    def test_damaged_or_outdated_aggregate_is_ok_after_a_collect(self):
        self.one_call()
        self.collect()
        file = aggregate.path(self.home.state)
        good = json.loads(read(file))
        for label, damage in (('deleted', None), ('not JSON', '{not json'),
                              ('other version', json.dumps(dict(good, version=99))), ('records appended', '')):
            with self.subTest(case=label):
                if damage is None:
                    os.remove(file)
                elif damage:
                    with open(file, 'w', encoding='utf-8') as fh:
                        fh.write(damage)
                else:
                    record(self.home.state, '2026-01-15', 'late', NOW - 60, out=1)
                self.collect()
                self.assertEqual(self.json_status()['aggregate'], 'ok')
        self.assertEqual(self.json_status()['calls']['total'], 2)

    def test_pruned_records_leave_the_figures(self):
        self.one_call()
        self.home.transcript('s-old').user(NOW - 20 * 86400, 'old').assistant(NOW - 20 * 86400 + 1, inp=100)
        self.home.config(retention_days=30)
        self.collect()
        self.assertEqual(self.json_status()['calls']['total'], 2)
        self.home.config(retention_days=15)
        self.collect()
        s = self.json_status()
        self.assertEqual((s['calls']['total'], s['tokens']['in'], s['aggregate']), (1, 1000000, 'ok'))

    def test_new_prices_show_without_a_new_collect(self):
        self.one_call()
        self.home.config(prices={'^model-small$': [2, 0, 0, 0, 0]})
        self.collect()
        s = self.json_status()
        self.assertEqual((s['week_units'], s['total_units'], s['unpriced_models']), (2, 2, {}))
        self.home.config(prices={'^model-small$': [7, 0, 0, 0, 0]})
        self.assertEqual(self.json_status()['week_units'], 7)
        self.home.config(prices={'^other$': [7, 0, 0, 0, 0]})
        s = self.json_status()
        self.assertEqual((s['week_units'], s['unpriced_models']), (0, {'model-small': 1000000}))

    def test_missing_aggregate(self):
        self.one_call()
        self.collect()
        with self.sandbox:
            store.write(C.load(), {'x-1': {'id': 'x-1', 'state': 'new'}})
        file = aggregate.path(self.home.state)
        for text in (None, '{not json'):
            with self.subTest(content=text):
                if text is None:
                    os.remove(file)
                else:
                    with open(file, 'w', encoding='utf-8') as fh:
                        fh.write(text)
                before = self.state_files()
                s = self.json_status()
                line = self.line()
                self.assertEqual(self.state_files(), before)
                self.assertEqual((s['aggregate'], s['pace'], s['collected_at']), ('missing', 'unknown', None))
                for key in ('week_units', 'week_budget_share', 'projected_ratio', 'calls', 'tokens', 'total_units',
                            'unpriced_models', 'skipped_lines'):
                    self.assertIsNone(s[key], key)
                self.assertEqual(s['findings']['new'], 1)
                self.assertIn('usage not aggregated yet (run usage-watch collect)', line)
                self.assertIn('pace unknown', line)
                self.assertIn('findings new 1,', line)

    def test_empty_home_prints_zeros_and_no_note(self):
        s = self.json_status()
        self.assertEqual((s['aggregate'], s['collected_at'], s['calls']['total'], s['week_units'], s['tokens'],
                          s['skipped_lines']), ('ok', None, 0, 0, {}, 0))
        line = self.line()
        self.assertIn(' 0 units, pace unknown', line)
        for note in ('stale', 'not aggregated'):
            self.assertNotIn(note, line)

    def test_old_aggregate_is_stale(self):
        self.one_call()
        self.collect()
        fresh = self.json_status(now=NOW + 30 * 60)      # exactly twice the interval is not older than it
        self.assertEqual(fresh['aggregate'], 'ok')
        old = self.json_status(now=NOW + 30 * 60 + 1)
        self.assertEqual((old['aggregate'], old['collected_at']), ('stale', C.iso(NOW)))
        for key in ('week_units', 'total_units', 'calls', 'tokens', 'skipped_lines'):
            self.assertEqual(old[key], fresh[key], key)
        self.assertTrue(self.line(now=NOW + 31 * 60).endswith(
            f'stale: figures as of {C.iso(NOW)} (run usage-watch collect)'))
        self.home.config(timer_interval_min=60)
        self.assertEqual(self.json_status(now=NOW + 31 * 60)['aggregate'], 'ok')

    def test_records_newer_than_the_aggregate_are_stale(self):
        self.one_call()
        self.collect()
        record(self.home.state, '2026-01-15', 'late', NOW - 60, out=1)
        s = self.json_status()
        self.assertEqual((s['aggregate'], s['calls']['total']), ('stale', 1))
        self.assertIn('stale', self.line())

    def test_the_page_does_not_depend_on_the_file(self):
        self.one_call()
        self.collect()
        line = self.line()
        os.remove(aggregate.path(self.home.state))
        r = self.run_cli('page', now=NOW)
        self.assertEqual(r.returncode, 0, r.stderr)
        page = read(os.path.join(self.home.state, 'usage.html'))
        self.assertIn(f'<p class="status">{line}</p>', page)
        for note in ('stale', 'not aggregated'):
            self.assertNotIn(note, page)
        self.assertFalse(os.path.exists(aggregate.path(self.home.state)))


class StatusSpeedTest(Base):
    """Design D6: what `status` touches, and its CPU time against rebuilding from the records in the same process. No
    limit in seconds, so the result does not depend on how loaded the machine is."""

    def test_status_reads_no_record_and_runs_nothing(self):
        repo = self.home.git_repo('proj')
        self.home.lock('proj', repo, 'local_sup', mailbox='local_box')
        self.home.usage_role('local_u', home_project=repo)
        self.home.app_record('local_s1', 's1', repo)
        self.home.transcript('s1', cwd=repo).user(NOW - 600, 'go').assistant(NOW - 500, inp=1000000, out=0)
        forbidden = AssertionError('status must not do this')
        with self.sandbox:
            self.home.config(prices={'.': [1, 0, 0, 0, 0]})
            cfg = C.load()
            collect_mod.collect(cfg, NOW)
            store.write(cfg, {})
            opened = []

            def recording(real):
                def wrapper(file, *args, **kwargs):
                    opened.append(os.path.realpath(os.fsdecode(file)))
                    return real(file, *args, **kwargs)
                return wrapper

            with mock.patch.object(subprocess, 'run', side_effect=forbidden), \
                    mock.patch.object(subprocess, 'Popen', side_effect=forbidden), \
                    mock.patch.object(attribution, 'sessions_info', side_effect=forbidden), \
                    mock.patch.object(data_mod, '_records', side_effect=forbidden), \
                    mock.patch.object(builtins, 'open', recording(builtins.open)), \
                    mock.patch.object(io, 'open', recording(io.open)), \
                    mock.patch.object(os, 'open', recording(os.open)):
                s = report.status_data(cfg, NOW)
        self.assertEqual((s['aggregate'], s['calls']['total'], s['week_units'], s['warning']), ('ok', 1, 1, None))
        allowed = {aggregate.path(self.home.state), os.path.join(self.home.state, 'findings.json'),
                   os.path.join(self.home.supervisor, 'usage-role.json'),
                   os.path.join(self.home.supervisor, 'locks', 'proj.json')}
        self.assertIn(aggregate.path(self.home.state), opened)   # the recording sees the reads
        self.assertEqual(set(opened) - allowed, set())
        for name in ('sessions.json', 'cursors.json'):
            self.assertTrue(os.path.exists(os.path.join(self.home.state, name)), name)

    def test_status_costs_a_fraction_of_rebuilding_from_the_records(self):
        calls = os.path.join(self.home.state, 'calls')
        os.makedirs(calls)
        total, per_day = 0, 15000
        for day in range(3):
            with open(os.path.join(calls, f'2026-01-{12 + day}.jsonl'), 'w', encoding='utf-8') as fh:
                for i in range(per_day):
                    fh.write(json.dumps({
                        'id': f'm{total}', 'ts': NOW - 3 * 86400 + total * 5, 'session': f's{i % 20}',
                        'model': ('model-small', 'model-other')[i % 2], 'kind': ('main', 'subagent')[i % 7 == 0],
                        'in': 10, 'cw5': 1, 'cw1h': 1, 'cr': 100, 'out': 20}) + '\n')
                    total += 1

        def best(runs, work):
            spent = []
            for _ in range(runs):
                begin = time.process_time()
                work()
                spent.append(time.process_time() - begin)
            return min(spent)

        with self.sandbox:
            cfg = C.load()
            aggregate.refresh(self.home.state, NOW, 0)
            self.assertEqual(report.status_data(cfg, NOW)['calls']['total'], total)
            status = best(5, lambda: report.status_data(cfg, NOW))
            rebuild = best(3, lambda: Data(cfg, NOW))
        self.assertLessEqual(status, rebuild / 5, f'status {status:.4f}, rebuild {rebuild:.4f} (CPU seconds)')


class PageTest(Base):
    def test_page_content(self):
        scenarios.large_fire(self.home, NOW)
        self.assertEqual(self.run_cli('tick').returncode, 0)
        finding = json.loads(self.run_cli('list', '--json').stdout)[0]
        page = read(os.path.join(self.home.state, 'usage.html'))
        self.assertRegex(page, r'<meta http-equiv="refresh" content="300">')
        self.assertIn(finding['id'], page)
        self.assertIn('>new<', page)
        self.assertIn('prefers-color-scheme: dark', page)
        self.assertIn('name="viewport"', page)
        self.assertNotRegex(page, r'https?://')

    def test_labels_come_from_config(self):
        self.home.config(labels={'title': 'Consumo'})
        self.assertEqual(self.run_cli('page').returncode, 0)
        self.assertIn('<title>Consumo</title>', read(os.path.join(self.home.state, 'usage.html')))


class ShowListTest(Base):
    def test_show_and_list(self):
        scenarios.large_fire(self.home, NOW)
        self.assertEqual(self.run_cli('tick').returncode, 0)
        found = json.loads(self.run_cli('list', '--json').stdout)
        fid = found[0]['id']
        r = self.run_cli('show', fid)
        self.assertEqual(r.returncode, 0)
        self.assertIn('transcript locations:', r.stdout)
        self.assertRegex(r.stdout, r's-ctx\.jsonl:\d+')
        self.assertEqual(json.loads(self.run_cli('list', '--state', 'new', '--applier', 'project-supervisor',
                                                 '--json').stdout)[0]['id'], fid)
        self.assertEqual(json.loads(self.run_cli('list', '--state', 'asked', '--json').stdout), [])
        self.assertEqual(json.loads(self.run_cli('list', '--project', 'nope', '--json').stdout), [])
        self.assertIn(fid, self.run_cli('list').stdout)

    def test_unknown_id(self):
        r = self.run_cli('show', 'loop-0000000000')
        self.assertEqual((r.returncode, r.stdout), (2, ''))


# ---------------------------------------------------------------------------------------------------- 5. timer, scope
class TimerTest(Base):
    def snapshot(self):
        out = {}
        for root, _, files in os.walk(self.home.root):
            for name in files:
                path = os.path.join(root, name)
                with open(path, 'rb') as fh:
                    out[os.path.relpath(path, self.home.root)] = fh.read()
        return out

    def test_print_touches_nothing(self):
        self.home.config(timer_interval_min=7)
        before = self.snapshot()
        r = self.run_cli('timer', 'print')
        self.assertEqual(r.returncode, 0)
        self.assertIn('Type=oneshot', r.stdout)
        self.assertIn(f'{os.path.realpath(SCRIPT)} tick', r.stdout)
        self.assertIn('OnUnitActiveSec=7min', r.stdout)
        self.assertIn('Nice=10', r.stdout)
        self.assertIn('IOSchedulingClass=idle', r.stdout)
        self.assertIn('MemoryHigh=1G', r.stdout)
        self.assertNotIn('MemoryMax', r.stdout)
        self.assertEqual(self.snapshot(), before)

    def test_install_and_uninstall_with_a_fake_systemctl(self):
        bindir = os.path.join(self.tmp, 'fakebin')
        os.makedirs(bindir)
        log = os.path.join(self.tmp, 'systemctl.log')
        fake = os.path.join(bindir, 'systemctl')
        with open(fake, 'w') as fh:
            fh.write(f'#!/bin/sh\necho "$@" >> {log}\n')
        os.chmod(fake, 0o755)
        env = {'PATH': bindir + os.pathsep + os.environ.get('PATH', '')}
        self.assertEqual(self.run_cli('timer', 'install', env=env).returncode, 0)
        units = os.path.join(self.home.root, '.config', 'systemd', 'user')
        self.assertTrue(os.path.isfile(os.path.join(units, 'usage-watch.service')))
        self.assertTrue(os.path.isfile(os.path.join(units, 'usage-watch.timer')))
        self.assertIn('installed', self.run_cli('timer', 'status', env=env).stdout)
        calls = read(log)
        self.assertIn('--user daemon-reload', calls)
        self.assertIn('--user enable --now usage-watch.timer', calls)
        self.assertEqual(self.run_cli('timer', 'uninstall', env=env).returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(units, 'usage-watch.timer')))
        self.assertIn('--user disable --now usage-watch.timer', read(log))


class WriteScopeTest(TimerTest):
    def test_a_full_tick_changes_only_the_state_dir_and_the_page(self):
        repo = self.home.git_repo('proj')
        self.home.lock('proj', repo, 'local_sup', mailbox='local_box')
        self.home.app_record('local_box', 'cli-box', repo)
        os.makedirs(os.path.join(self.home.queue), exist_ok=True)
        os.makedirs(os.path.join(self.home.override, 'config'), exist_ok=True)
        self.home.piece('agent-model-gate', {'enabled': False})
        for rule, fire, _, _ in scenarios.CASES:
            if rule not in ('role-model',):
                fire(self.home, NOW)
        before = self.snapshot()
        for cmd in (('tick',), ('status',), ('status', '--json'), ('list',), ('page',)):
            self.assertEqual(self.run_cli(*cmd).returncode, 0, cmd)
        after = self.snapshot()
        changed = {p for p in set(before) | set(after) if before.get(p) != after.get(p)}
        state = os.path.relpath(self.home.state, self.home.root)
        self.assertTrue(changed)
        self.assertEqual({p for p in changed if not p.startswith(state + os.sep)}, set())

    def test_self_test_writes_nothing_in_the_home(self):
        before = self.snapshot()
        r = self.run_cli('self-test')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('0 failure(s)', r.stdout)
        self.assertEqual(self.snapshot(), before)


class ContractTest(Base):
    def test_contract_probes_pass_in_a_temporary_home(self):
        from scripts.toolkit import contracts
        target = os.path.join(self.home.root, '.claude')
        os.makedirs(os.path.join(target, 'scripts', 'lib'), exist_ok=True)
        shutil.copy(SCRIPT, os.path.join(target, 'scripts', 'usage-watch'))
        shutil.copytree(os.path.join(LIB, 'usage_watch'), os.path.join(target, 'scripts', 'lib', 'usage_watch'),
                        ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copy(os.path.join(LIB, 'toolkit_config.py'), os.path.join(target, 'scripts', 'lib'))
        keys = ('HOME', 'CLAUDE_TOOLKIT_CONFIG_DIR', 'USAGE_WATCH_NOW', 'SUPERVISOR_LOCK_HOME', 'ASK_QUEUE_DIR',
                'CLAUDE_TOOLKIT_OVERRIDE')
        old = {k: os.environ.get(k) for k in keys}
        for k in keys:
            os.environ.pop(k, None)
        os.environ['HOME'] = self.home.root
        try:
            ran, failures = contracts.run_probes(contracts.Path(target))
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.assertGreaterEqual(ran, 7)
        self.assertEqual([f.render() for f in failures], [])


# ==================================================================================================== part B: the role
SUPERVISION_SCRIPTS = ('ask-queue', 'supervisor-lock')
DEV = 'local_dev'          # the questions session that records the developer's answers
ROLE_APP, ROLE_CLI = 'local_role', 'cli-role'
ROLE_ENV = {'CLAUDE_CODE_SESSION_ID': ROLE_CLI, 'CLAUDE_CODE_HOST_SESSION_ID': ROLE_APP}


class RoleBase(Base):
    """A temporary HOME with the supervision scripts installed (symlinks to the repository copies)."""

    def setUp(self):
        super().setUp()
        self.scripts = os.path.join(self.home.root, '.claude', 'scripts')
        os.makedirs(self.scripts, exist_ok=True)
        for name in SUPERVISION_SCRIPTS:
            os.symlink(str(REPO_ROOT / 'global/scripts' / name), os.path.join(self.scripts, name))
        self.home_repo = self.home.git_repo('home-proj')
        self.home.usage_role(ROLE_APP, ROLE_CLI, home_project=self.home_repo)
        self.home.config(min_saving_share=0)   # these tests walk the question flow, not the materiality floor

    def tool(self, name, *args, env=None, now=NOW):
        e = self.home.env(now=now)
        e.update(env or {})
        return subprocess.run([sys.executable, str(REPO_ROOT / 'global/scripts' / name), *args], capture_output=True,
                              text=True, env=e, timeout=120)

    def role(self, *args, now=NOW, env=None):
        return self.run_cli(*args, now=now, env=dict(ROLE_ENV, **(env or {})))

    def queue(self, project):
        r = self.tool('ask-queue', 'list', '--project', project, '--json')
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def answer(self, qid, text, by=DEV):
        r = self.home.answer(str(REPO_ROOT / 'global/scripts/ask-queue'), qid, text, by, ROLE_CLI)
        self.assertEqual(r.returncode, 0, r.stderr)

    def findings(self):
        with self.sandbox:
            return store.read(C.load())

    def finding(self, fid):
        return self.findings()[fid]

    def set_state(self, fid, state, **extra):
        with self.sandbox:
            cfg = C.load()
            found = store.read(cfg)
            found[fid].update(state=state, **extra)
            store.write(cfg, found)

    def tick(self, now=NOW):
        r = self.run_cli('tick', now=now)
        self.assertEqual(r.returncode, 0, r.stderr)

    def only(self, rule=None, kind=None):
        found = [f for f in self.findings().values() if (rule is None or f['rule'] == rule)
                 and (kind is None or f['proposal']['kind'] == kind)]
        self.assertEqual(len(found), 1, found)
        return found[0]['id']

    # -------------------------------------------------------------------- fixtures for each proposal kind
    def seed_model(self):
        """A session-model finding in a supervised project with a questions session (role-model on `cli-box`)."""
        scenarios.role_fire(self.home, NOW)
        self.tick()
        return self.only('role-model', 'session-model')

    def seed_note(self, cwd=None):
        self.home.live('s-ctx', cwd=cwd)
        tr = self.home.transcript('s-ctx', cwd=cwd)
        tr.user(NOW - 3 * H, 'go')
        for i in range(25):
            tr.assistant(NOW - 3 * H + i * 60, cr=200000)
        self.tick()
        return self.only('large-context', 'note')

    def seed_config(self):
        StoreTest.config_trigger_sessions(self, self.home)
        self.home.piece('agent-model-gate', {'enabled': False})
        self.tick()
        return self.only(kind='config')

    def ask(self, fid, question='Should this change be made?'):
        r = self.role('ask', fid, '--question', question)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.finding(fid)['queue']['id']

    def authorize(self, fid, text='Apply.'):
        qid = self.ask(fid)
        self.answer(qid, text)
        r = self.role('decide', fid)
        self.assertEqual(r.returncode, 0, r.stderr)
        return qid

    def tree(self, skip_state=True):
        out = {}
        state = os.path.relpath(self.home.state, self.home.root) + os.sep
        for root, _, files in os.walk(self.home.root):
            for name in files:
                path = os.path.join(root, name)
                rel = os.path.relpath(path, self.home.root)
                if skip_state and rel.startswith(state):
                    continue
                if os.path.islink(path):
                    continue
                with open(path, 'rb') as fh:
                    out[rel] = fh.read()
        return out

    def tickets(self):
        with self.sandbox:
            return flow.read_tickets(C.load())


# ---------------------------------------------------------------------------------------------------- 6. usage role
class UsageRoleTest(RoleBase):
    def lock(self, *args, env=None):
        return self.tool('supervisor-lock', *args, env=env)

    def record(self):
        return json.loads(read(os.path.join(self.home.supervisor, 'usage-role.json')))

    def setUp(self):
        super().setUp()
        os.remove(os.path.join(self.home.supervisor, 'usage-role.json'))

    def test_claim_resume_held_and_listing(self):
        r = self.lock('usage-role', '--claim', '--session', 'local_a', '--dir', self.home_repo,
                      env={'CLAUDE_CODE_SESSION_ID': 'cli-a'})
        self.assertEqual((r.returncode, r.stdout.split()[0]), (0, 'CLAIMED'), r.stderr)
        rec = self.record()
        self.assertEqual((rec['session_id'], rec['cli_session_id'], rec['home_project']),
                         ('local_a', 'cli-a', self.home_repo))
        self.assertEqual(self.lock('usage-role', '--claim', '--session', 'local_a').stdout.split()[0], 'RESUMED')
        r = self.lock('usage-role', '--claim', '--session', 'local_b')
        self.assertEqual((r.returncode, r.stdout.split()[0]), (3, 'HELD'))
        self.assertEqual(self.record()['session_id'], 'local_a')
        listed = json.loads(self.lock('list', '--json').stdout)['usage_role']
        self.assertEqual((listed['session_id'], listed['home_project'], listed['status']),
                         ('local_a', self.home_repo, 'HELD'))

    def test_stale_holder_and_takeover(self):
        self.lock('usage-role', '--claim', '--session', 'local_a', '--dir', self.home_repo)
        rec = self.record()
        rec['heartbeat'] = '2000-01-01T00:00:00+00:00'
        with open(os.path.join(self.home.supervisor, 'usage-role.json'), 'w') as fh:
            json.dump(rec, fh)
        r = self.lock('usage-role', '--claim', '--session', 'local_b')
        self.assertEqual((r.returncode, r.stdout.split()[0]), (4, 'STALE'))
        r = self.lock('usage-role', '--claim', '--session', 'local_b', '--from', 'local_a', '--dir', self.home_repo)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.record()['session_id'], 'local_b')

    def test_beat_and_release_by_the_holder_only(self):
        self.lock('usage-role', '--claim', '--session', 'local_a', '--dir', self.home_repo)
        self.assertEqual(self.lock('usage-role', '--beat', '--session', 'local_b').returncode, 3)
        self.assertEqual(self.lock('usage-role', '--beat', '--session', 'local_a').returncode, 0)
        self.assertEqual(self.lock('usage-role', '--release', '--session', 'local_b').returncode, 3)
        self.assertEqual(self.record()['session_id'], 'local_a')
        self.assertEqual(self.lock('usage-role', '--release', '--session', 'local_a').returncode, 0)
        self.assertIsNone(json.loads(self.lock('list', '--json').stdout)['usage_role'])

    def test_the_holder_is_never_a_project_session(self):
        repo = self.home.git_repo('proj')
        self.lock('acquire', '--dir', repo, '--session', 'local_sup')
        for sid, cli in (('local_a', 'cli-a'), ('local_w', 'cli-w')):
            self.home.app_record(sid, cli, repo, title=sid)
        self.lock('usage-role', '--claim', '--session', 'local_a', '--dir', repo)
        listed = json.loads(self.lock('open', '--dir', repo, '--json').stdout)
        self.assertEqual([r['id'] for r in listed['open']], ['local_w'])
        closable = self.lock('closable', '--dir', repo).stdout
        self.assertNotIn('local_a', closable)


# ---------------------------------------------------------------------------------------------------- 7. ask, decide
class AskTest(RoleBase):
    def test_supervised_project_and_empty_order(self):
        fid = self.seed_model()
        repo = self.finding(fid)['project_root']
        self.assertTrue(repo.endswith('proj-q'))
        qid = self.ask(fid)
        items = self.queue(repo)
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual((item['id'], item['key'], item['status'], item['default']),
                         (qid, f'usage-watch:{fid}', 'open', C.DEFAULTS['no_default']))
        self.assertTrue(item['question'].endswith(C.DEFAULTS['authorize_hint']))
        f = self.finding(fid)
        self.assertIn(f'session {f["target_app_id"]} model = {f["proposal"]["value"]}', item['question'])
        self.assertNotIn('order', item)
        self.assertEqual(item['blocks'], 'nothing')
        f = self.finding(fid)
        self.assertEqual((f['state'], f['queue']['id'], f['asked_by']), ('asked', qid,
                                                                         {'session': ROLE_CLI, 'host_session': ROLE_APP}))
        self.assertEqual(self.queue(self.home_repo), [])

    def test_asking_twice(self):
        fid = self.seed_model()
        self.ask(fid)
        r = self.role('ask', fid, '--question', 'again')
        self.assertEqual(r.returncode, 3)
        self.assertEqual(len(self.queue(self.finding(fid)['project_root'])), 1)

    def test_unsupervised_and_machine_wide_go_to_the_home_project(self):
        fid = self.seed_note(cwd=self.home.git_repo('lonely'))
        self.ask(fid)
        self.assertEqual([i['key'] for i in self.queue(self.home_repo)], [f'usage-watch:{fid}'])
        cid = self.seed_config()
        self.ask(cid)
        self.assertEqual(len(self.queue(self.home_repo)), 2)

    def test_order_text_from_config(self):
        self.home.config(order_text='as ordered')
        fid = self.seed_model()
        self.ask(fid)
        self.assertEqual(self.queue(self.finding(fid)['project_root'])[0]['order'], 'as ordered')

    def test_the_question_gives_its_reason_and_the_rule_that_reserves_the_change(self):
        """Without an admitted reason no dialog may show it, and the finding would wait for an answer nobody is asked."""
        fid, cid = self.seed_model(), self.seed_config()
        self.ask(fid)
        self.ask(cid)
        items = self.queue(self.finding(fid)['project_root']) + self.queue(self.home_repo)
        self.assertEqual({i['key'] for i in items}, {f'usage-watch:{fid}', f'usage-watch:{cid}'})
        for item in items:
            self.assertEqual((item.get('reason'), item.get('admitted')), ('authorization', 'authorization'), item)
            self.assertTrue(os.path.samefile(
                item['rule']['file'], REPO_ROOT / 'global/skills/supervisa-sesiones/reference/subsupervision-consumo.md'))

    def test_without_the_rule_the_finding_is_not_taken_for_asked(self):
        fid = self.seed_model()
        os.makedirs(os.path.join(self.scripts, 'lib'))
        alone = shutil.copy(SCRIPT, os.path.join(self.scripts, 'usage-watch'))
        shutil.copytree(os.path.join(LIB, 'usage_watch'), os.path.join(self.scripts, 'lib', 'usage_watch'),
                        ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copy(os.path.join(LIB, 'toolkit_config.py'), os.path.join(self.scripts, 'lib'))
        r = subprocess.run([sys.executable, alone, 'ask', fid, '--question', 'Should it change?'], capture_output=True,
                           text=True, env=dict(self.home.env(now=NOW), **ROLE_ENV), timeout=120)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn('esa frase no está en el fichero de --rule', r.stderr)
        self.assertEqual(self.finding(fid)['state'], 'new')
        self.ask(fid)   # with the rule in place the same finding is asked, in the same item
        items = self.queue(self.finding(fid)['project_root'])
        self.assertEqual([i.get('admitted') for i in items], ['authorization'])

    def test_unknown_id(self):
        self.assertEqual(self.role('ask', 'loop-0000000000').returncode, 2)


class DecideTest(RoleBase):
    def setUp(self):
        super().setUp()
        self.fid = self.seed_model()
        self.qid = self.ask(self.fid)

    def decide(self):
        return self.role('decide', self.fid)

    def test_queue_item_still_open_or_asked(self):
        self.assertEqual(self.decide().returncode, 3)
        sign_stored(self.home.queue)                # only a signed item may be marked as asked (I19)
        self.assertEqual(self.tool('ask-queue', 'asked', self.qid).returncode, 0)
        r = self.decide()
        self.assertEqual(r.returncode, 3)
        self.assertIn('not answered', r.stderr)
        self.assertEqual(self.finding(self.fid)['state'], 'asked')

    def test_authorising_answer_from_the_questions_session(self):
        self.answer(self.qid, ' Apply. ')
        self.assertEqual(self.decide().returncode, 0)
        f = self.finding(self.fid)
        self.assertEqual(f['state'], 'authorized')
        last = f['history'][-1]
        self.assertEqual((last['state'], last['answer'], last['answered_by']), ('authorized', 'Apply.', DEV))      # the blanks around a message he typed are dropped

    def test_any_other_answer_rejects(self):
        self.answer(self.qid, C.DEFAULTS['no_default'])
        self.assertEqual(self.decide().returncode, 0)
        self.assertEqual(self.finding(self.fid)['state'], 'rejected')

    def test_closed_without_an_answer_rejects(self):
        self.assertEqual(self.tool('ask-queue', 'close', self.qid).returncode, 0)
        self.assertEqual(self.decide().returncode, 0)
        self.assertEqual(self.finding(self.fid)['state'], 'rejected')

    def untrusted(self, by):
        self.answer(self.qid, 'apply', by=by)
        r = self.decide()
        self.assertEqual(r.returncode, 3, by)
        self.assertIn('not trusted', r.stderr)
        self.assertEqual(self.finding(self.fid)['state'], 'asked')

    def test_the_role_holder_answering_is_not_trusted(self):
        self.untrusted(ROLE_APP)

    def test_the_asker_answering_is_not_trusted(self):
        self.untrusted(ROLE_CLI)

    def test_answer_recorded_by_nobody_is_not_trusted(self):
        self.answer(self.qid, 'apply', by=None)
        self.assertEqual(self.decide().returncode, 3)
        self.assertEqual(self.finding(self.fid)['state'], 'asked')


class NoSupervisionTest(Base):
    def test_measuring_works_and_role_commands_exit_6(self):
        scenarios.large_fire(self.home, NOW)
        self.assertEqual(self.run_cli('tick').returncode, 0)
        r = self.run_cli('wait', '--session', 'X')
        self.assertEqual(r.returncode, 6)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1)


# ---------------------------------------------------------------------------------------------------- 8. apply
class ApplyRefusalTest(RoleBase):
    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.home.override, 'config'), exist_ok=True)
        self.config_id = self.seed_config()

    def both(self):
        scenarios.role_fire(self.home, NOW)
        self.tick()
        return self.config_id, self.only('role-model', 'session-model')

    def assert_refused(self, fid, before):
        r = self.role('apply', fid)
        self.assertEqual(r.returncode, 3, (fid, r.stderr))
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.tickets(), [])

    def test_every_other_state_is_refused_for_both_kinds(self):
        for fid in self.both():
            for state in ('new', 'asked', 'rejected', 'applied', 'measured'):
                self.set_state(fid, state)
                self.assert_refused(fid, self.tree())

    def test_a_store_edited_by_hand(self):
        for fid in self.both():
            self.ask(fid)
            self.set_state(fid, 'authorized', answer={'text': 'apply', 'by': DEV})
            before = self.tree()
            self.assert_refused(fid, before)
        self.assertFalse(os.path.exists(os.path.join(self.home.override, 'config', 'agent-model-gate.json')))
        self.assertEqual(json.loads(read(os.path.join(self.home.config_dir, 'agent-model-gate.json'))),
                         {'enabled': False})

    def test_an_answer_changed_after_decide_is_refused(self):
        fid = self.config_id
        qid = self.authorize(fid)
        self.set_state(fid, 'authorized', answer={'text': 'something else', 'by': DEV})
        self.assert_refused(fid, self.tree())
        self.assertTrue(qid)

    def test_a_change_edited_after_the_answer_is_refused(self):
        """G-16: the answer authorises the change written in the question, not whatever the store holds later."""
        config_id, model_id = self.both()
        self.authorize(config_id)
        self.authorize(model_id)
        found = self.findings()
        self.set_state(config_id, 'authorized', proposal=dict(found[config_id]['proposal'], key='other_key'))
        self.set_state(model_id, 'authorized', target_app_id='local_someone_else')
        for fid in (config_id, model_id):
            self.assert_refused(fid, self.tree())
            self.assertEqual(self.finding(fid)['state'], 'authorized')
        self.assertFalse(os.path.exists(os.path.join(self.home.override, 'config', 'agent-model-gate.json')))

    def test_note_without_how(self):
        fid = self.seed_note()
        self.authorize(fid)
        r = self.role('apply', fid)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.finding(fid)['state'], 'authorized')
        r = self.role('apply', fid, '--how', 'compacted the session')
        self.assertEqual(r.returncode, 0, r.stderr)
        f = self.finding(fid)
        self.assertEqual((f['state'], f['applied']['how']), ('applied', 'compacted the session'))


class ConfigApplyTest(RoleBase):
    def install(self):
        os.makedirs(os.path.join(self.home.override, 'config'), exist_ok=True)
        with open(os.path.join(self.home.override, 'config', 'agent-model-gate.json'), 'w') as fh:
            json.dump({'panel_pattern': '^Board'}, fh)
        r = subprocess.run([sys.executable, '-m', 'scripts.toolkit', 'install', '--modules', 'core,usage',
                            '--override', self.home.override, '--target', os.path.join(self.home.root, '.claude')],
                           capture_output=True, text=True, env=self.home.env(), cwd=str(REPO_ROOT), timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])

    def drift(self):
        return subprocess.run([sys.executable, '-m', 'scripts.toolkit', 'drift', '--modules', 'core,usage',
                               '--override', self.home.override, '--target', os.path.join(self.home.root, '.claude')],
                              capture_output=True, text=True, env=self.home.env(), cwd=str(REPO_ROOT), timeout=300)

    def test_authorised_config_change_and_drift(self):
        self.install()
        piece = os.path.join(self.home.config_dir, 'agent-model-gate.json')
        installed_before = json.loads(read(piece))
        self.assertFalse(installed_before['enabled'])
        StoreTest.config_trigger_sessions(self, self.home)
        self.tick()
        fid = self.only(kind='config')
        self.authorize(fid)
        r = self.role('apply', fid)
        self.assertEqual(r.returncode, 0, r.stderr)
        override = json.loads(read(os.path.join(self.home.override, 'config', 'agent-model-gate.json')))
        self.assertEqual(override, {'panel_pattern': '^Board', 'enabled': True})
        self.assertTrue(json.loads(read(piece))['enabled'])
        from scripts.toolkit import config as toolkit_config
        expected = toolkit_config.render(toolkit_config.resolve(['agent-model-gate'], {'agent-model-gate': override})
                                         ['agent-model-gate'])
        with open(piece, 'rb') as fh:
            self.assertEqual(fh.read(), expected)
        f = self.finding(fid)
        self.assertEqual(f['state'], 'applied')
        self.assertEqual(f['applied']['previous'], {'override': {'present': False, 'value': None},
                                                    'installed': {'present': True, 'value': False}})
        d = self.drift()
        self.assertNotIn('agent-model-gate.json', d.stdout, d.stdout)

    def test_no_override(self):
        fid = self.seed_config()
        self.authorize(fid)
        piece = os.path.join(self.home.config_dir, 'agent-model-gate.json')
        before = read(piece)
        r = self.role('apply', fid)
        self.assertEqual(r.returncode, 3)
        self.assertIn('no override', r.stderr)
        self.assertEqual(read(piece), before)
        self.assertEqual(self.finding(fid)['state'], 'authorized')


class TicketApplyTest(RoleBase):
    def test_session_model_ticket(self):
        fid = self.seed_model()
        self.authorize(fid)
        r = self.role('apply', fid)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.finding(fid)['state'], 'applied')
        (ticket,) = self.tickets()
        self.assertEqual((ticket['session'], ticket['field'], ticket['value'], ticket['used']),
                         ('local_box', 'model', C.DEFAULTS['cheap_model'], False))
        self.assertEqual(ticket['expires_at'], NOW + C.DEFAULTS['ticket_ttl_s'])

    def test_no_target_id(self):
        fid = self.seed_model()
        self.authorize(fid)
        self.set_state(fid, 'authorized', target_app_id=None)
        self.assertEqual(self.role('apply', fid).returncode, 3)
        self.assertEqual(self.tickets(), [])


# ---------------------------------------------------------------------------------------------------- 8.4 the gate
HOOK = str(REPO_ROOT / 'global/hooks/usage-apply-gate')
SET_MODEL = 'mcp__ccd_session_mgmt__set_session_model'
SET_EFFORT = 'mcp__ccd_session_mgmt__set_session_effort'


class TicketGateTest(RoleBase):
    def hook(self, payload, now=NOW, raw=None):
        r = subprocess.run([sys.executable, HOOK], input=raw if raw is not None else json.dumps(payload),
                           capture_output=True, text=True, env=self.home.env(now=now), timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def call(self, session='local_box', model='m-cheap', caller=ROLE_CLI, tool=SET_MODEL, now=NOW):
        field = 'model' if tool == SET_MODEL else 'effort'
        return self.hook({'hook_event_name': 'PreToolUse', 'tool_name': tool, 'session_id': caller,
                          'tool_input': {'session_id': session, field: model}}, now=now)

    def put_ticket(self, **extra):
        ticket = dict({'id': 't1', 'finding': 'f', 'session': 'local_box', 'field': 'model', 'value': 'm-cheap',
                       'issued_at': C.iso(NOW), 'expires_at': NOW + 900, 'used': False}, **extra)
        os.makedirs(self.home.state, exist_ok=True)
        with open(os.path.join(self.home.state, 'tickets.json'), 'w') as fh:
            json.dump({'tickets': [ticket]}, fh)

    def denied(self, out):
        return json.loads(out)['hookSpecificOutput']['permissionDecision'] == 'deny' if out.strip() else False

    def test_no_ticket(self):
        out = self.call()
        self.assertTrue(self.denied(out))
        self.assertIn('usage-watch apply', out)

    def test_one_ticket_one_call(self):
        self.put_ticket()
        self.assertEqual(self.call(), '')
        self.assertTrue(self.tickets()[0]['used'])
        self.assertTrue(self.denied(self.call()))

    def test_expired_or_mismatched(self):
        for extra, call in (({'expires_at': NOW - 1}, {}), ({}, {'session': 'local_other'}),
                            ({}, {'model': 'm-other'}), ({}, {'tool': SET_EFFORT})):
            self.put_ticket(**extra)
            self.assertTrue(self.denied(self.call(**call)), (extra, call))
            self.assertFalse(self.tickets()[0]['used'])

    def test_the_holder_by_its_app_id_from_the_environment(self):
        self.put_ticket()
        r = subprocess.run([sys.executable, HOOK], input=json.dumps(
            {'tool_name': SET_MODEL, 'session_id': 'cli-unknown', 'tool_input': {'session_id': 'local_box', 'model': 'x'}}),
            capture_output=True, text=True, env=dict(self.home.env(now=NOW), CLAUDE_CODE_HOST_SESSION_ID=ROLE_APP))
        self.assertTrue(self.denied(r.stdout))

    def test_another_session_is_left_alone(self):
        before = self.tree(skip_state=False)
        self.assertEqual(self.call(caller='cli-other'), '')
        self.assertEqual(self.tree(skip_state=False), before)

    def test_no_role_record(self):
        os.remove(os.path.join(self.home.supervisor, 'usage-role.json'))
        self.assertEqual(self.call(), '')

    def test_unparseable_input(self):
        self.assertEqual(self.hook(None, raw='{not json'), '')

    def test_an_internal_error_fails_open_and_is_logged(self):
        os.makedirs(self.home.state, exist_ok=True)
        os.makedirs(os.path.join(self.home.state, 'tickets.json.lock'))   # the flock file cannot be opened
        self.assertEqual(self.call(), '')
        self.assertIn('Traceback', read(os.path.join(self.home.state, 'gate-errors.log')))

    def test_an_issued_ticket_opens_the_gate_once(self):
        fid = self.seed_model()
        self.authorize(fid)
        self.assertEqual(self.role('apply', fid).returncode, 0)
        cheap = C.DEFAULTS['cheap_model']
        self.assertEqual(self.call(model=cheap), '')
        self.assertTrue(self.denied(self.call(model=cheap)))

def snapshot(root):
    out = {}
    for base, _, files in os.walk(root):
        for name in files:
            path = os.path.join(base, name)
            with open(path, 'rb') as fh:
                out[os.path.relpath(path, root)] = fh.read()
    return out


class GateContractTest(Base):
    """The contract's safe probes in a temporary HOME with only the gate installed (no usage role record)."""

    def test_contract_probes(self):
        from scripts.toolkit import contracts
        target = os.path.join(self.home.root, '.claude')
        os.makedirs(os.path.join(target, 'hooks'), exist_ok=True)
        os.makedirs(os.path.join(target, 'scripts', 'lib'), exist_ok=True)
        shutil.copy(HOOK, os.path.join(target, 'hooks', 'usage-apply-gate'))
        shutil.copytree(os.path.join(LIB, 'usage_watch'), os.path.join(target, 'scripts', 'lib', 'usage_watch'),
                        ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copy(os.path.join(LIB, 'toolkit_config.py'), os.path.join(target, 'scripts', 'lib'))
        keys = ('HOME', 'CLAUDE_TOOLKIT_CONFIG_DIR', 'USAGE_WATCH_NOW', 'SUPERVISOR_LOCK_HOME', 'ASK_QUEUE_DIR',
                'CLAUDE_TOOLKIT_OVERRIDE', 'CLAUDE_CODE_HOST_SESSION_ID')
        old = {k: os.environ.get(k) for k in keys}
        for k in keys:
            os.environ.pop(k, None)
        os.environ['HOME'] = self.home.root
        before = snapshot(self.home.root)
        try:
            ran, failures = contracts.run_probes(contracts.Path(target))
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.assertEqual([f.render() for f in failures], [])
        self.assertGreaterEqual(ran, 5)
        after = snapshot(self.home.root)
        self.assertEqual({k for k in set(after) ^ set(before) if '__pycache__' not in k}, set())


# ---------------------------------------------------------------------------------------------------- 8.5, 8.6
class MeasureTest(RoleBase):
    APPLIED = NOW - 25 * H

    def seed_applied(self):
        self.home.config(prices=scenarios.UNIT_PER_INPUT_TOKEN, measure_window_h=24)
        tr = self.home.transcript('s-m')
        tr.user(self.APPLIED - 23 * H, 'go')
        for i in range(10):
            tr.assistant(self.APPLIED - 20 * H + i * 60, inp=100)
        for i in range(5):
            tr.assistant(self.APPLIED + 2 * H + i * 60, inp=100)
        self.tick()
        fid = 'large-context-0000000001'
        with self.sandbox:
            cfg = C.load()
            found = store.read(cfg)
            found[fid] = {'id': fid, 'rule': 'large-context', 'scope': {'kind': 'session', 'id': 's-m'},
                          'state': 'applied', 'proposal': {'kind': 'note', 'text': 'x'}, 'applier': 'project-supervisor',
                          'applied': {'kind': 'note', 'how': 'x', 'ts': self.APPLIED, 'at': C.iso(self.APPLIED)},
                          'history': []}
            store.write(cfg, found)
        return fid

    def test_too_early(self):
        fid = self.seed_applied()
        r = self.run_cli('measure', fid, now=self.APPLIED + H)
        self.assertEqual(r.returncode, 4)
        self.assertEqual(self.finding(fid)['state'], 'applied')

    def test_measured(self):
        fid = self.seed_applied()
        r = self.run_cli('measure', fid, now=self.APPLIED + 24 * H)
        self.assertEqual(r.returncode, 0, r.stderr)
        f = self.finding(fid)
        self.assertEqual(f['state'], 'measured')
        self.assertEqual((f['measure']['before'], f['measure']['after']), (1000, 500))

    def test_effective_at_moves_the_windows(self):
        # applied just now, but the change took effect 25 hours ago: the windows are the ones around that moment
        fid = self.seed_applied()
        with self.sandbox:
            cfg = C.load()
            found = store.read(cfg)
            found[fid]['applied'].update(ts=NOW, at=C.iso(NOW))
            store.write(cfg, found)
        r = self.run_cli('measure', fid, now=NOW)
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertEqual(self.finding(fid)['state'], 'applied')
        with self.sandbox:
            cfg = C.load()
            found = store.read(cfg)
            found[fid]['applied'].update(effective_at=self.APPLIED)
            store.write(cfg, found)
        r = self.run_cli('measure', fid, now=NOW)
        self.assertEqual(r.returncode, 0, r.stderr)
        f = self.finding(fid)
        self.assertEqual(f['state'], 'measured')
        self.assertEqual((f['measure']['before'], f['measure']['after']), (1000, 500))


class WalkTest(RoleBase):
    def test_walk_and_redetect(self):
        fid = self.seed_model()
        nid = self.seed_note()
        clock = [NOW]

        def step(*args):
            clock[0] += 60
            r = self.role(*args, now=clock[0])
            self.assertEqual(r.returncode, 0, (args, r.stderr))
            self.tick(now=clock[0])
            self.assertEqual(len([k for k in self.findings() if k == fid]), 1)

        self.ask(fid)
        self.tick()
        self.answer(self.finding(fid)['queue']['id'], 'apply')
        step('decide', fid)
        step('apply', fid)
        clock[0] = NOW + 25 * H
        step('measure', fid)
        self.ask(nid)
        self.answer(self.finding(nid)['queue']['id'], 'no')
        step('decide', nid)
        states = [h['state'] for h in self.finding(fid)['history']]
        self.assertEqual(states, ['new', 'asked', 'authorized', 'applied', 'measured'])
        self.assertEqual(self.finding(nid)['state'], 'rejected')
        keys = [i['key'] for p in (self.finding(fid)['project_root'], self.home_repo) for i in self.queue(p)]
        self.assertEqual(sorted(keys), sorted([f'usage-watch:{fid}', f'usage-watch:{nid}']))


# ---------------------------------------------------------------------------------------------------- 9. watcher
class WaitTest(RoleBase):
    def setUp(self):
        super().setUp()
        os.remove(os.path.join(self.home.supervisor, 'usage-role.json'))
        r = self.tool('supervisor-lock', 'usage-role', '--claim', '--session', ROLE_APP, '--dir', self.home_repo,
                      env={'CLAUDE_CODE_SESSION_ID': ROLE_CLI})
        self.assertEqual(r.returncode, 0, r.stderr)

    def wait(self, timeout='2'):
        return self.role('wait', '--session', ROLE_APP, '--timeout', timeout, '--interval', '0.2')

    def background(self):
        e = self.home.env(now=NOW)
        e.update(ROLE_ENV)
        return subprocess.Popen([sys.executable, SCRIPT, 'wait', '--session', ROLE_APP, '--timeout', '60',
                                 '--interval', '0.2'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=e)

    def test_nothing_new(self):
        r = self.wait()
        self.assertEqual((r.returncode, r.stdout), (0, 'TIMEOUT 2s\n'))

    def test_new_finding_once(self):
        proc = self.background()
        scenarios.large_fire(self.home, NOW)
        self.tick()
        out, _ = proc.communicate(timeout=90)
        self.assertEqual(proc.returncode, 0)
        fid = self.only('large-context')
        self.assertEqual(out, f'FINDING {fid} large-context session:s-ctx\n')
        self.assertEqual(self.wait().stdout, 'TIMEOUT 2s\n')

    def test_answer_once(self):
        fid = self.seed_note()
        self.wait()                       # announces the finding
        qid = self.ask(fid)
        self.assertEqual(self.wait().stdout, 'TIMEOUT 2s\n')
        proc = self.background()
        self.answer(qid, 'apply')
        out, _ = proc.communicate(timeout=90)
        self.assertEqual((proc.returncode, out), (0, f'ANSWER {fid}\n'))
        self.assertEqual(self.wait().stdout, 'TIMEOUT 2s\n')

    def test_not_the_holder(self):
        r = self.role('wait', '--session', 'local_other', '--timeout', '2')
        self.assertEqual(r.returncode, 5)
        self.assertIn('NOT HOLDER', r.stderr)


class BacklogTest(RoleBase):
    def backlog(self, repo):
        return self.tool('supervisor-lock', 'backlog', '--dir', repo)

    def test_script_missing_changes_nothing(self):
        repo = self.home.git_repo('proj')
        r = self.backlog(repo)
        self.assertEqual((r.returncode, r.stdout), (0, 'BACKLOG work=0 parked=0\n'))

    def test_backlog_line_until_applied(self):
        os.symlink(SCRIPT, os.path.join(self.scripts, 'usage-watch'))
        repo = self.home.git_repo('proj')
        self.home.lock('proj', repo, 'local_sup', mailbox='local_box')
        fid = self.seed_note(cwd=repo)
        self.assertEqual(self.backlog(repo).returncode, 0)
        self.authorize(fid)
        r = self.backlog(repo)
        self.assertEqual(r.returncode, 7)
        self.assertIn(f'USAGE {fid} large-context: ', r.stdout)
        self.assertEqual(self.role('apply', fid, '--how', 'compacted').returncode, 0)
        r = self.backlog(repo)
        self.assertEqual((r.returncode, r.stdout), (0, 'BACKLOG work=0 parked=0\n'))

# ---------------------------------------------------------------------------------------------------- 10. what reaches the developer
def watcher_events(cfg):
    from usage_watch import watcher
    return watcher.events(cfg)[0]


class Planned(Base):
    """Detection plus the store, in process, inside the temporary HOME."""

    def plan(self, **overrides):
        with self.sandbox:
            if overrides:
                self.home.config(**overrides)
            cfg = C.load()
            collect_mod.collect(cfg, NOW)
            return cfg, rules.plan(cfg, NOW)

    def merge(self, cfg, plan, floor=None, now=NOW):
        with self.sandbox:
            return store.merge(cfg, plan['candidates'], now, floor=plan['floor'] if floor is None else floor,
                               retire=plan['retire'])

    def stored(self, cfg):
        with self.sandbox:
            return store.read(cfg)


class MaterialityFloorTest(Planned):
    """Point 1: a finding under the floor is `minor` and never reaches the developer."""

    def test_floor_is_the_larger_of_the_absolute_and_the_relative_floor(self):
        scenarios.large_fire(self.home, NOW)
        cfg, plan = self.plan(min_saving_units_per_day=0, min_saving_share=1.0)
        with self.sandbox:
            day_units = sum(c['units'] for c in Data(cfg, NOW).calls)   # every call is inside one day: the mean daily units
        self.assertAlmostEqual(plan['floor'], day_units)
        self.assertEqual(self.plan(min_saving_units_per_day=day_units * 5, min_saving_share=1.0)[1]['floor'],
                         day_units * 5)
        self.assertEqual(self.plan(min_saving_units_per_day=0, min_saving_share=0)[1]['floor'], 0)

    def test_exactly_at_the_floor_stays_new_and_just_under_is_minor(self):
        scenarios.large_fire(self.home, NOW)
        cfg, plan = self.plan()
        saving = plan['candidates'][0]['saving_units_per_day']
        self.assertGreater(saving, 0)
        added, _ = self.merge(cfg, plan, floor=saving)
        self.assertEqual((len(added), self.stored(cfg)[added[0]]['state']), (1, 'new'))
        other = Sandbox(os.path.join(self.tmp, 'under'))
        with other as home:
            scenarios.large_fire(home, NOW)
            cfg2 = C.load()
            collect_mod.collect(cfg2, NOW)
            plan2 = rules.plan(cfg2, NOW)
            added2, _ = store.merge(cfg2, plan2['candidates'], NOW, floor=saving + 0.0001, retire=plan2['retire'])
            found = list(store.read(cfg2).values())
        self.assertEqual((added2, [f['state'] for f in found]), ([], ['minor']))
        self.assertEqual(found[0]['history'][0]['state'], 'minor')

    def test_the_floor_is_reevaluated_on_every_detect(self):
        scenarios.large_fire(self.home, NOW)
        cfg, plan = self.plan()
        fid = plan['candidates'][0]['id']
        saving = plan['candidates'][0]['saving_units_per_day']
        self.merge(cfg, plan, floor=saving + 1)
        self.assertEqual(self.stored(cfg)[fid]['state'], 'minor')
        added, _ = self.merge(cfg, plan, floor=0)                  # rises above the floor: new
        self.assertEqual((added, self.stored(cfg)[fid]['state']), ([fid], 'new'))
        self.merge(cfg, plan, floor=saving + 1)                    # falls below it, never asked: minor again
        self.assertEqual(self.stored(cfg)[fid]['state'], 'minor')
        self.assertEqual([h['state'] for h in self.stored(cfg)[fid]['history']], ['minor', 'new', 'minor'])

    def test_other_states_are_never_touched_by_the_floor(self):
        scenarios.large_fire(self.home, NOW)
        cfg, plan = self.plan()
        fid = plan['candidates'][0]['id']
        self.merge(cfg, plan, floor=0)
        for state in ('asked', 'authorized', 'rejected', 'applied', 'measured'):
            with self.sandbox:
                found = store.read(cfg)
                found[fid]['state'] = state
                store.write(cfg, found)
                before = json.dumps(found[fid], sort_keys=True)
            for floor in (10 ** 9, 0):
                self.merge(cfg, plan, floor=floor)
                self.assertEqual(json.dumps(self.stored(cfg)[fid], sort_keys=True), before, state)

    def test_a_minor_finding_is_never_announced_or_asked(self):
        scenarios.large_fire(self.home, NOW)
        self.home.config(min_saving_units_per_day=10 ** 9)
        self.assertEqual(self.run_cli('tick').returncode, 0)
        found = json.loads(self.run_cli('list', '--json').stdout)
        self.assertEqual([f['state'] for f in found], ['minor'])
        self.assertEqual(json.loads(self.run_cli('list', '--state', 'new', '--json').stdout), [])
        with self.sandbox:
            cfg = C.load()
            self.assertEqual(watcher_events(cfg), [])
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(flow.ask(cfg, found[0]['id'], 'q', None, NOW), 3)

    def test_status_and_page_show_minor_in_one_collapsed_block(self):
        scenarios.large_fire(self.home, NOW)
        scenarios.idle_fire(self.home, NOW)
        self.home.config(min_saving_units_per_day=10 ** 9)
        self.assertEqual(self.run_cli('tick').returncode, 0)
        s = json.loads(self.run_cli('status', '--json').stdout)
        self.assertEqual((s['findings']['new'], s['findings']['minor']), (0, 2))
        self.assertIn('new 0, minor 2,', self.run_cli('status').stdout)
        page = read(os.path.join(self.home.state, 'usage.html'))
        self.assertEqual(page.count('<details class="minor">'), 1)
        self.assertIn('Minor findings, below the materiality floor: 2 (', page)
        for f in json.loads(self.run_cli('list', '--json').stdout):
            self.assertNotIn(f['id'], page)

    def test_list_new_is_sorted_by_saving_largest_first(self):
        scenarios.large_fire(self.home, NOW)
        scenarios.idle_fire(self.home, NOW)
        scenarios.loop_fire(self.home, NOW)
        self.home.config(min_saving_share=0)
        self.assertEqual(self.run_cli('tick').returncode, 0)
        found = json.loads(self.run_cli('list', '--state', 'new', '--json').stdout)
        savings = [f['saving_units_per_day'] for f in found]
        self.assertGreater(len(found), 2)
        self.assertEqual(savings, sorted(savings, reverse=True))


class GroupingTest(Planned):
    """Points 2 and 3: session findings fold into one note for the project's supervisor; a session-model proposal
    needs a live session."""

    def found(self, rule, **overrides):
        cfg, plan = self.plan(**overrides)
        return [c for c in plan['candidates'] if c['rule'] == rule], cfg, plan

    def per_session(self, rule):
        """The per-session candidates the same data gives when no session may be folded."""
        with self.sandbox:
            det = rules.Detector(dict(C.load(), group_min_sessions=10 ** 6), NOW)
            det.group = lambda found: found
            return [c for c in det.run() if c['rule'] == rule]

    def test_fifty_one_run_routine_sessions_give_one_grouped_finding(self):
        scenarios.routines_fire(self.home, NOW)
        found, cfg, plan = self.found('role-model')
        self.assertEqual(len(found), 1)
        g = found[0]
        self.assertEqual((g['scope']['kind'], g['applier'], g['proposal']['kind'], g['target_app_id']),
                         ('project', 'project-supervisor', 'note', None))
        self.assertEqual(g['id'], store.finding_id('role-model', 'project', g['project'], 'group'))
        self.assertEqual(g['evidence']['sessions'], 50)
        top = g['evidence']['top_sessions']
        self.assertEqual(len(top), 5)
        savings = [t['saving_units_per_day'] for t in top]
        self.assertEqual(savings, sorted(savings, reverse=True))
        self.assertEqual(g['saving_units_per_day'],
                         round(sum(c['saving_units_per_day'] for c in self.per_session('role-model')), 4))
        self.assertEqual(g['proposal']['text'], C.DEFAULTS['proposals']['role-model-group']['proposal'])
        self.assertEqual(g['undo'], C.DEFAULTS['proposals']['role-model-group']['undo'])
        self.assertTrue(g['evidence']['locations'])
        # through the store: one finding, never fifty, and stable across runs
        self.merge(cfg, plan)
        self.merge(cfg, plan, now=NOW + 60)
        self.assertEqual([f['id'] for f in self.stored(cfg).values() if f['rule'] == 'role-model'], [g['id']])

    def test_healthy_routines_raise_nothing(self):
        scenarios.routines_healthy(self.home, NOW)
        self.assertEqual(self.found('role-model')[0], [])

    def test_a_closed_session_never_gets_a_session_model_proposal(self):
        scenarios.automation_session(self.home, NOW, archived=True)
        found = self.found('expensive-automation')[0]
        self.assertEqual([(f['scope']['kind'], f['proposal']['kind'], f['applier']) for f in found],
                         [('project', 'note', 'project-supervisor')])

    def test_an_open_session_without_recent_calls_goes_through_grouping(self):
        scenarios.automation_session(self.home, NOW, last=NOW - 10 * H)
        found = self.found('expensive-automation', session_active_window_h=6)[0]
        self.assertEqual([(f['scope']['kind'], f['proposal']['kind']) for f in found], [('project', 'note')])

    def test_an_open_active_session_keeps_its_own_session_model_proposal(self):
        scenarios.automation_session(self.home, NOW)
        found = self.found('expensive-automation')[0]
        self.assertEqual([(f['scope']['kind'], f['proposal']['kind'], f['applier'], f['target_app_id'])
                          for f in found], [('session', 'session-model', 'usage-role', 'local_auto')])

    def test_three_live_sessions_of_one_rule_and_project_fold_and_two_do_not(self):
        scenarios.large_sessions(self.home, NOW, 3)
        found = self.found('large-context')[0]
        self.assertEqual([(f['scope']['kind'], f['evidence']['sessions']) for f in found], [('project', 3)])
        other = Sandbox(os.path.join(self.tmp, 'two'))
        with other as home:
            scenarios.large_sessions(home, NOW, 2)
            cfg = C.load()
            collect_mod.collect(cfg, NOW)
            two = [c for c in rules.detect(cfg, NOW) if c['rule'] == 'large-context']
            home.config(group_min_sessions=2)
            collect_mod.collect(C.load(), NOW)
            three = [c for c in rules.detect(C.load(), NOW) if c['rule'] == 'large-context']
        self.assertEqual([c['scope']['kind'] for c in two], ['session', 'session'])
        self.assertEqual([c['scope']['kind'] for c in three], ['project'])

    def test_the_floor_applies_to_the_grouped_finding_after_grouping(self):
        scenarios.routines_fire(self.home, NOW)
        found, cfg, plan = self.found('role-model')
        group = found[0]
        biggest = max(c['saving_units_per_day'] for c in self.per_session('role-model'))
        self.assertGreater(group['saving_units_per_day'], biggest)
        self.merge(cfg, plan, floor=(biggest + group['saving_units_per_day']) / 2)
        self.assertEqual(self.stored(cfg)[group['id']]['state'], 'new')


class SubagentChurnTest(Planned):
    """Rule `subagent-churn` (design D5): re-launches or short lookups launched as agents."""

    def churn(self, build, **overrides):
        with self.sandbox:
            build(self.home, NOW)
        cfg, plan = self.plan(**overrides)
        return [c for c in plan['candidates'] if c['rule'] == 'subagent-churn'], cfg, plan

    def test_relaunches_fire_for_the_session(self):
        found, _, _ = self.churn(scenarios.churn_fire)
        self.assertEqual(len(found), 1)
        f = found[0]
        self.assertEqual((f['scope'], f['applier'], f['proposal']['kind']),
                         ({'kind': 'session', 'id': 's-churn'}, 'project-supervisor', 'note'))
        self.assertEqual((f['evidence']['relaunch'], f['evidence']['short']), (3, 0))
        self.assertGreater(f['saving_units_per_day'], 0)

    def test_the_saving_is_the_flagged_agents_units(self):
        found, cfg, _ = self.churn(scenarios.churn_fire, prices=scenarios.UNIT_PER_INPUT_TOKEN)
        self.assertEqual(found[0]['saving_units_per_day'], 30)   # three flagged agents, one response of 10 input tokens each

    def test_one_below_the_threshold_does_not_fire(self):
        found, _, _ = self.churn(scenarios.churn_fire, churn_relaunch_min=4)
        self.assertEqual(found, [])

    def test_healthy_session(self):
        found, _, _ = self.churn(scenarios.churn_healthy)
        self.assertEqual(found, [])

    def test_short_lookups_fire(self):
        def build(home, now):
            home.live('s-short')
            home.transcript('s-short').turn(now - 4 * H)
            for i, piece in enumerate(scenarios.PIECES[:3]):
                home.subagent('s-short', f'a{i}', description=f'Look {i}', first_prompt=piece, ts=now - 3 * H + i * 700,
                              tools=2)
        found, _, _ = self.churn(build)
        self.assertEqual([(f['evidence']['relaunch'], f['evidence']['short']) for f in found], [(0, 3)])

    def test_panel_members_never_count(self):
        def build(home, now):
            home.live('s-panel')
            home.transcript('s-panel').turn(now - 4 * H)
            for i in range(5):
                home.subagent('s-panel', f'p{i}', description=f'Panel member {i}', first_prompt=scenarios.BRIEF,
                              ts=now - 3 * H + i * 600, tools=1)
        self.assertEqual(self.churn(build)[0], [])

    def test_only_the_last_24_hours_count(self):
        def build(home, now):
            home.live('s-old')
            home.transcript('s-old').turn(now - 40 * H)
            for i in range(4):
                home.subagent('s-old', f'a{i}', description=f'Check {i}', first_prompt=scenarios.BRIEF,
                              ts=now - 30 * H + i * 600, tools=9)
        self.assertEqual(self.churn(build)[0], [])

    def test_prompts_stay_out_of_the_finding(self):
        self.assertEqual(self.run_cli('tick').returncode, 0)   # nothing yet: build first
        with self.sandbox:
            scenarios.churn_fire(self.home, NOW)
        self.assertEqual(self.run_cli('tick').returncode, 0)
        listed = json.loads(self.run_cli('list', '--json').stdout)
        mine = [f for f in listed if f['rule'] == 'subagent-churn']
        self.assertEqual(len(mine), 1)
        shown = self.run_cli('show', mine[0]['id']).stdout + self.run_cli('show', mine[0]['id'], '--json').stdout
        self.assertIn('Check the cache, attempt 1', shown)       # a description
        self.assertIn(':', json.dumps(mine[0]['evidence']['locations'][0]))
        for text in (shown, json.dumps(mine[0])):
            self.assertNotIn('key expiry', text)                # a first prompt's words
            self.assertNotIn('storage module', text)
        self.assertEqual(sorted(mine[0]['evidence']['agents'][0]), ['description', 'location', 'why'])

    def test_sessions_of_one_project_fold_into_a_group(self):
        found, _, _ = self.churn(lambda h, n: scenarios.churn_sessions(h, n, 3))
        self.assertEqual(len(found), 1)
        g = found[0]
        self.assertEqual((g['scope']['kind'], g['applier'], g['evidence']['sessions']), ('project', 'project-supervisor', 3))
        self.assertEqual(g['proposal']['text'], C.DEFAULT_PROPOSALS['subagent-churn-group']['proposal'])
        self.assertTrue(all('agents' not in t for t in g['evidence']['top_sessions']))
        self.assertEqual(g['id'], store.finding_id('subagent-churn', 'project', g['project'], 'group'))

    def test_two_sessions_of_one_project_stay_apart(self):
        found, _, _ = self.churn(lambda h, n: scenarios.churn_sessions(h, n, 2))
        self.assertEqual([f['scope']['kind'] for f in found], ['session', 'session'])

    def test_the_materiality_floor_applies(self):
        found, cfg, plan = self.churn(scenarios.churn_fire, min_saving_units_per_day=10 ** 6)
        self.assertEqual(len(found), 1)
        self.merge(cfg, plan)
        self.assertEqual([f['state'] for f in self.stored(cfg).values() if f['rule'] == 'subagent-churn'], ['minor'])


class PaceDedupeTest(Planned):
    """Point 4: one pace finding where a session accounts for most of its project's."""

    def pace(self, **overrides):
        cfg, plan = self.plan(**dict(scenarios.case_overrides('pace'), **overrides))
        return [c['scope']['kind'] for c in plan['candidates'] if c['rule'] == 'pace']

    def test_the_project_one_is_kept_when_the_session_is_not_live(self):
        scenarios.pace_fire(self.home, NOW)
        self.assertEqual(self.pace(), ['project'])

    def test_the_session_one_is_kept_when_the_session_is_live(self):
        scenarios.pace_fire(self.home, NOW)
        self.home.live('s-pace')
        self.assertEqual(self.pace(), ['session'])

    def test_both_stay_when_the_share_is_out_of_reach(self):
        scenarios.pace_fire(self.home, NOW)
        self.home.live('s-pace')
        self.assertEqual(sorted(self.pace(pace_dedupe_share=10 ** 6)), ['project', 'session'])


class OpenQuestionsCapTest(RoleBase):
    """Point 5: `wait` holds FINDING back while `max_open_questions` findings wait for an answer."""

    def setUp(self):
        super().setUp()
        os.remove(os.path.join(self.home.supervisor, 'usage-role.json'))
        r = self.tool('supervisor-lock', 'usage-role', '--claim', '--session', ROLE_APP, '--dir', self.home_repo,
                      env={'CLAUDE_CODE_SESSION_ID': ROLE_CLI})
        self.assertEqual(r.returncode, 0, r.stderr)

    def seed(self, savings):
        """One `new` note finding per saving, in the store as a previous run would have left them."""
        ids = [f'large-context-{i:010d}' for i in range(len(savings))]
        with self.sandbox:
            cfg = C.load()
            found = store.read(cfg)
            for i, (fid, saving) in enumerate(zip(ids, savings)):
                found[fid] = {'id': fid, 'rule': 'large-context', 'scope': {'kind': 'session', 'id': f's{i}'},
                              'project': 'p', 'project_root': None, 'role': 'worker', 'evidence': {'locations': []},
                              'saving_units_per_day': saving, 'proposal': {'kind': 'note', 'text': 't'},
                              'applier': 'project-supervisor', 'undo': 'u', 'target_app_id': None, 'state': 'new',
                              'first_seen': 'x', 'last_seen': 'x', 'history': []}
            store.write(cfg, found)
        return ids

    def wait(self):
        return self.role('wait', '--session', ROLE_APP, '--timeout', '2', '--interval', '0.2').stdout

    def test_four_unanswered_hold_back_every_finding_and_one_answer_frees_one_slot(self):
        ids = self.seed([5, 1, 9, 2, 8, 3, 7])
        qids = [self.ask(fid) for fid in ids[:4]]     # four asked, none answered; 8, 3 and 7 are still new
        self.assertEqual(self.wait(), 'TIMEOUT 2s\n')
        self.answer(qids[0], 'no')
        out = self.wait()
        self.assertEqual(out.splitlines(), [f'FINDING {ids[4]} large-context session:s4', f'ANSWER {ids[0]}'])
        self.ask(ids[4])                                  # the role asks it: the slot is taken again
        self.assertEqual(self.wait(), 'TIMEOUT 2s\n')

    def test_free_slots_go_to_the_largest_savings_first(self):
        ids = self.seed([5, 1, 9, 2, 8, 3, 7])
        lines = self.wait().splitlines()
        self.assertEqual([line.split()[1] for line in lines], [ids[2], ids[4], ids[6], ids[0]])

    def test_an_answer_is_never_held_back(self):
        ids = self.seed([5, 1, 9, 2, 8])
        qids = [self.ask(fid) for fid in ids[:4]]
        self.wait()
        for qid in qids:
            self.answer(qid, 'no')
        out = self.wait().splitlines()
        self.assertEqual(sorted(line for line in out if line.startswith('ANSWER')),
                         sorted(f'ANSWER {fid}' for fid in ids[:4]))


class OldStateTest(RoleBase):
    """Point 6: a findings file written by the previous version loads and is re-evaluated; asked ones are untouched."""

    def test_an_old_file_is_migrated_without_touching_asked_findings(self):
        scenarios.routines_fire(self.home, NOW)
        self.tick()
        group = [f for f in self.findings().values() if f['rule'] == 'role-model'][0]
        os.remove(os.path.join(self.home.state, 'findings.json'))
        repo = group['project_root']
        old = {}
        for i in range(3):    # per-run findings as the previous version stored them (no `minor`, no grouping)
            fid = f'role-model-{i:010d}'
            old[fid] = {'id': fid, 'rule': 'role-model', 'scope': {'kind': 'session', 'id': f's-run-{i:02d}'},
                        'project': group['project'], 'project_root': repo, 'role': 'routine',
                        'evidence': {'locations': []}, 'saving_units_per_day': 5.0,
                        'proposal': {'kind': 'session-model', 'field': 'model', 'value': 'sonnet'},
                        'applier': 'usage-role', 'undo': 'u', 'target_app_id': f'local_s-run-{i:02d}', 'state': 'new',
                        'first_seen': 'x', 'last_seen': 'x',
                        'history': [{'state': 'new', 'at': 'x', 'by': 'detect', 'ref': None}]}
        old['role-model-0000000000'].update(state='asked', queue={'project': repo, 'id': 'q-old'})
        with self.sandbox:
            store.write(C.load(), old)
        before = json.dumps(old['role-model-0000000000'], sort_keys=True)
        self.tick(now=NOW + 60)
        after = self.findings()
        self.assertEqual(json.dumps(after['role-model-0000000000'], sort_keys=True), before)
        for fid in ('role-model-0000000001', 'role-model-0000000002'):
            self.assertEqual((after[fid]['state'], after[fid]['folded_into']), ('minor', group['id']))
        self.assertEqual(after[group['id']]['state'], 'new')
        self.assertEqual([h['state'] for h in after['role-model-0000000001']['history']], ['new', 'minor'])


class ConcurrentPageTest(Base):
    """Two passes at once (the timer and a manual one) both write the page: neither fails and the page is whole."""

    def test_two_concurrent_writes_neither_fails_and_the_page_is_whole(self):
        contents = {name: name * 400000 for name in ('A', 'B')}   # large, so the two writes overlap
        errors = []
        with self.sandbox:
            cfg = C.load()
            path = C.path(cfg, 'page_path')
            for _ in range(15):
                barrier = threading.Barrier(2)

                def render(_cfg, _now, _data=None):
                    barrier.wait()
                    return contents[threading.current_thread().name]

                def write():
                    try:
                        report.write_page(cfg, NOW)
                    except Exception as exc:   # noqa: BLE001 - any failure of either writer fails the test
                        errors.append(repr(exc))

                with mock.patch.object(report, 'render_page', render):
                    threads = [threading.Thread(target=write, name=name) for name in contents]
                    for t in threads:
                        t.start()
                    for t in threads:
                        t.join(60)
                self.assertEqual(errors, [])
                self.assertIn(read(path), contents.values())
            self.assertEqual([n for n in os.listdir(os.path.dirname(path)) if 'tmp' in n], [])


class SessionTitleTest(Base):
    """The page names a session by the app's title next to its role; without a record, by the start of its id."""

    def page_rows(self):
        with self.sandbox:
            cfg = C.load()
            collect_mod.collect(cfg, NOW)
            d = Data(cfg, NOW)
            return [k for k, _ in report.ranking(d, d.calls)['session']], report.render_page(cfg, NOW)

    def test_title_is_shown_and_escaped(self):
        self.home.live('s-titled', title='Fix <script>alert(1)</script> & tidy')
        self.home.transcript('s-titled').user(NOW - H, 'x').assistant(NOW - 600)
        labels, page = self.page_rows()
        self.assertEqual(labels, ['Fix <script>alert(1)</script> & tidy (worker)'])
        self.assertIn('Fix &lt;script&gt;alert(1)&lt;/script&gt; &amp; tidy (worker)', page)
        self.assertNotIn('<script>', page)
        self.assertNotIn('s-titled', page)

    def test_without_a_record_or_a_title_the_id_start_stays(self):
        self.home.live('s-untitled-1')
        for sid in ('s-norecord-1', 's-untitled-1'):
            self.home.transcript(sid).user(NOW - H, 'x').assistant(NOW - 600)
        labels, page = self.page_rows()
        self.assertEqual(sorted(labels), ['s-noreco (worker)', 's-untitl (worker)'])
        self.assertIn('s-noreco (worker)', page)


class ProposalTextRefreshTest(Planned):
    """A stored finding follows the configured texts while `new` or `minor`; once asked, it keeps what was asked."""

    TEXTS = {'large-context': {'proposal': 'Edited proposal text.', 'undo': 'Edited undo text.'}}

    def test_new_and_minor_take_the_edited_texts(self):
        scenarios.large_fire(self.home, NOW)
        cfg, plan = self.plan()
        added, _ = self.merge(cfg, plan, floor=0)
        fid = added[0]
        self.assertNotEqual(self.stored(cfg)[fid]['proposal']['text'], 'Edited proposal text.')
        cfg, plan = self.plan(proposals=self.TEXTS)
        self.merge(cfg, plan, floor=0, now=NOW + 60)
        f = self.stored(cfg)[fid]
        self.assertEqual((f['state'], f['proposal']['text'], f['undo']), ('new', 'Edited proposal text.', 'Edited undo text.'))
        cfg, plan = self.plan(proposals={'large-context': {'proposal': 'Minor text.', 'undo': 'Minor undo.'}})
        self.merge(cfg, plan, floor=10 ** 9, now=NOW + 120)   # under the floor: the finding becomes minor
        f = self.stored(cfg)[fid]
        self.assertEqual((f['state'], f['proposal']['text'], f['undo']), ('minor', 'Minor text.', 'Minor undo.'))
        cfg, plan = self.plan(proposals=self.TEXTS)
        self.merge(cfg, plan, floor=10 ** 9, now=NOW + 180)
        f = self.stored(cfg)[fid]
        self.assertEqual((f['state'], f['proposal']['text'], f['undo']), ('minor', 'Edited proposal text.', 'Edited undo text.'))

    def test_asked_and_later_states_keep_their_texts(self):
        scenarios.large_fire(self.home, NOW)
        cfg, plan = self.plan()
        fid = self.merge(cfg, plan, floor=0)[0][0]
        for state in ('asked', 'authorized', 'rejected', 'applied', 'measured'):
            with self.sandbox:
                findings = store.read(cfg)
                findings[fid]['state'] = state
                store.write(cfg, findings)
                before = json.dumps(store.read(cfg)[fid], sort_keys=True)
            cfg2, plan2 = self.plan(proposals=self.TEXTS)
            self.merge(cfg2, plan2, floor=0, now=NOW + 60)
            self.assertEqual(json.dumps(self.stored(cfg2)[fid], sort_keys=True), before, state)


ANSWER_CFG = {'authorize_answers': ['apply', 'aplicarla']}
LONG_NOTE = 'but also reduce how the subagents are orchestrated, for example by condensing queries into one agent'


class AnswerRuleTest(RoleBase):
    """An answer authorises when it is the authorise word, or starts with it and then a separator."""

    ACCEPTED = [
        ('Apply', ''), ('apply.', ''), ('  APPLY!  ', ''), ('\u00a1Aplicarla!', ''), ('APL\u00cdCARLA', ''),
        ('Aplicarla, ' + LONG_NOTE, LONG_NOTE), ('apply: ok', 'ok'), ('Apply - then watch it', 'then watch it'),
        ('Apply.\nAlso tidy the queue', 'Also tidy the queue'), ('apply;do it', 'do it'),
        ('Aplicarla, pero no antes del lunes', 'pero no antes del lunes'),
    ]
    REJECTED = [
        'No', 'No apply', 'Apply, not now', 'Aplicarla, no', 'Apply - NEVER', 'Apply, nunca', 'Apply, jam\u00e1s',
        'Apply; tampoco', 'Aplicarla. Ni hablar', 'Applying it later', 'Aplicarlas', 'apply2', 'Applyit',
        'Leave it as it is', '', None, 'please apply', '   ',
    ]

    def test_accepted_variants_keep_the_rest_as_a_note(self):
        for text, note in self.ACCEPTED:
            with self.subTest(text=text):
                self.assertEqual(role.authorization(ANSWER_CFG, text), (True, note))

    def test_rejected_variants(self):
        for text in self.REJECTED:
            with self.subTest(text=text):
                self.assertFalse(role.authorization(ANSWER_CFG, text)[0])

    def test_the_default_hint_word_is_the_only_default(self):
        self.assertTrue(role.authorization(C.DEFAULTS, 'Apply, and more')[0])
        self.assertFalse(role.authorization(C.DEFAULTS, C.DEFAULTS['no_default'])[0])

    def decided(self, text):
        fid = self.seed_model()
        qid = self.ask(fid)
        self.answer(qid, text)
        r = self.role('decide', fid)
        self.assertEqual(r.returncode, 0, r.stderr)
        return fid

    def test_decide_authorises_and_keeps_the_note_in_the_finding_history_and_show(self):
        text = 'Apply, ' + LONG_NOTE
        fid = self.decided(text)
        f = self.finding(fid)
        self.assertEqual(f['state'], 'authorized')
        self.assertEqual((f['answer']['text'], f['answer']['note']), (text, LONG_NOTE))
        last = f['history'][-1]
        self.assertEqual((last['state'], last['note'], last['answer']), ('authorized', LONG_NOTE, text))
        shown = self.run_cli('show', fid).stdout
        self.assertIn(LONG_NOTE, shown)
        self.assertIn("developer's note", shown)

    def test_a_bare_word_has_no_note(self):
        fid = self.decided('Apply.')
        f = self.finding(fid)
        self.assertEqual(f['state'], 'authorized')
        self.assertNotIn('note', f['answer'])
        self.assertNotIn('note', f['history'][-1])

    def test_decide_still_rejects_a_negated_answer(self):
        fid = self.decided('Apply, not now')
        f = self.finding(fid)
        self.assertEqual(f['state'], 'rejected')
        self.assertEqual(f['history'][-1]['answer'], 'Apply, not now')

    def test_decide_still_rejects_the_default_answer(self):
        self.assertEqual(self.finding(self.decided(C.DEFAULTS['no_default']))['state'], 'rejected')


class RedecideTest(RoleBase):
    """`decide` on a rejected finding reads its queue answer again."""

    def rejected(self, text, by=DEV):
        fid = self.seed_model()
        qid = self.ask(fid)
        self.answer(qid, text, by=by)
        self.set_state(fid, 'rejected', answer={'text': text, 'by': by})   # what an older rule stored
        return fid, qid

    def test_now_authorising_answer_moves_to_authorized(self):
        text = 'Apply, ' + LONG_NOTE
        fid, qid = self.rejected(text)
        r = self.role('decide', fid)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('decided again', r.stdout)
        f = self.finding(fid)
        self.assertEqual(f['state'], 'authorized')
        self.assertEqual(f['answer']['note'], LONG_NOTE)
        last = f['history'][-1]
        self.assertEqual((last['state'], last['redecided'], last['ref'], last['answered_by']), ('authorized', 'rejected', qid, DEV))
        self.assertIn('(decided again)', self.run_cli('show', fid).stdout)
        self.assertEqual(self.role('apply', fid).returncode, 0)   # and it can be applied

    def test_still_rejected_changes_nothing(self):
        fid, _ = self.rejected('No apply')
        before = json.dumps(self.finding(fid), sort_keys=True)
        r = self.role('decide', fid)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('unchanged', r.stdout)
        self.assertEqual(json.dumps(self.finding(fid), sort_keys=True), before)

    def test_closed_item_changes_nothing(self):
        fid, qid = self.rejected('x')
        self.assertEqual(self.tool('ask-queue', 'close', qid).returncode, 0)
        before = json.dumps(self.finding(fid), sort_keys=True)
        self.assertEqual(self.role('decide', fid).returncode, 0)
        self.assertEqual(json.dumps(self.finding(fid), sort_keys=True), before)

    def untrusted(self, by):
        fid, _ = self.rejected('Apply, ok', by=by)
        r = self.role('decide', fid)
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn('not trusted', r.stderr)
        self.assertEqual(self.finding(fid)['state'], 'rejected')

    def test_an_answer_recorded_by_the_role_is_not_decided(self):
        self.untrusted(ROLE_APP)

    def test_an_answer_recorded_by_nobody_is_not_decided(self):
        self.untrusted(None)

    def test_pending_item_is_refused(self):
        fid = self.seed_model()
        self.ask(fid)
        self.set_state(fid, 'rejected')
        r = self.role('decide', fid)
        self.assertEqual(r.returncode, 3)
        self.assertEqual(self.finding(fid)['state'], 'rejected')

    def test_other_states_are_still_refused(self):
        fid = self.seed_model()
        for state in ('new', 'authorized', 'applied', 'measured', 'in-effect'):
            with self.subTest(state=state):
                self.set_state(fid, state)
                r = self.role('decide', fid)
                self.assertEqual(r.returncode, 3)
                self.assertEqual(self.finding(fid)['state'], state)


class InEffectTest(RoleBase):
    """A config change already in the installed piece is not asked and applying it writes nothing."""

    MTIME = NOW - 30 * H

    def set_piece(self, values, mtime=None):
        path = self.home.piece('agent-model-gate', values)
        if mtime is not None:
            os.utime(path, (mtime, mtime))
        return path

    def test_ask_closes_a_change_already_in_effect_without_a_question(self):
        fid = self.seed_config()
        self.set_piece({'enabled': True}, self.MTIME)
        r = self.role('ask', fid, '--question', 'Turn it on?')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('IN-EFFECT', r.stdout)
        self.assertEqual(self.queue(self.home_repo), [])
        f = self.finding(fid)
        self.assertEqual(f['state'], 'in-effect')
        self.assertNotIn('queue', f)
        self.assertEqual(f['in_effect']['effective_at'], self.MTIME)
        self.assertIn('already in effect', f['in_effect']['reason'])
        last = f['history'][-1]
        self.assertEqual((last['state'], last['effective_at']), ('in-effect', self.MTIME))
        self.assertIn(fid, self.role('list', '--state', 'in-effect').stdout)
        self.assertEqual(self.role('ask', fid).returncode, 3)   # closed: not asked afterwards either
        status = json.loads(self.run_cli('status', '--json').stdout)
        self.assertEqual(status['findings']['in-effect'], 1)
        self.assertIn('already in effect', self.run_cli('show', fid).stdout)

    def test_a_change_not_in_effect_is_asked_as_before(self):
        fid = self.seed_config()   # the installed piece holds enabled false
        r = self.role('ask', fid, '--question', 'Turn it on?')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('ASKED', r.stdout)
        self.assertEqual(self.finding(fid)['state'], 'asked')
        self.assertEqual(len(self.queue(self.home_repo)), 1)

    def test_a_missing_piece_is_asked_as_before(self):
        fid = self.seed_config()
        os.remove(os.path.join(self.home.config_dir, 'agent-model-gate.json'))
        self.assertEqual(self.role('ask', fid, '--question', 'Turn it on?').returncode, 0)
        self.assertEqual(self.finding(fid)['state'], 'asked')

    def test_config_in_effect_shapes(self):
        base = {'proposal': {'kind': 'config', 'piece': 'agent-model-gate', 'key': 'enabled', 'value': True}}
        with self.sandbox:
            self.assertIsNone(flow.config_in_effect(base))                       # no piece
            self.set_piece({'enabled': False}, self.MTIME)
            self.assertIsNone(flow.config_in_effect(base))
            self.set_piece({'enabled': 1}, self.MTIME)
            self.assertIsNone(flow.config_in_effect(base))                       # 1 is not true
            self.set_piece({'x': 1}, self.MTIME)
            self.assertIsNone(flow.config_in_effect(base))
            with open(os.path.join(self.home.config_dir, 'agent-model-gate.json'), 'w') as fh:
                fh.write('{broken')
            self.assertIsNone(flow.config_in_effect(base))
            self.set_piece({'enabled': True}, self.MTIME)
            self.assertEqual(flow.config_in_effect(base), self.MTIME)
            self.assertIsNone(flow.config_in_effect({'proposal': {'kind': 'note', 'text': 'x'}}))

    def test_apply_of_a_change_already_in_effect_writes_nothing(self):
        fid = self.seed_config()
        self.authorize(fid)
        path = self.set_piece({'enabled': True}, self.MTIME)
        self.assertFalse(os.path.isdir(self.home.override))   # no override: a real apply would exit 3
        before = self.tree()
        r = self.role('apply', fid)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('already in effect', r.stdout)
        self.assertEqual(self.tree(), before)
        self.assertEqual(os.stat(path).st_mtime, self.MTIME)
        f = self.finding(fid)
        self.assertEqual(f['state'], 'applied')
        self.assertTrue(f['applied']['already_in_effect'])
        self.assertEqual(f['applied']['effective_at'], self.MTIME)
        self.assertNotIn('previous', f['applied'])
        self.assertEqual(f['applied']['files'], [])
        self.assertEqual(self.tickets(), [])

    def test_apply_still_needs_the_answer(self):
        fid = self.seed_config()
        self.ask(fid)
        self.set_piece({'enabled': True}, self.MTIME)
        self.set_state(fid, 'authorized', answer={'text': 'apply', 'by': DEV})   # a store edited by hand
        before = self.tree()
        self.assertEqual(self.role('apply', fid).returncode, 3)
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.finding(fid)['state'], 'authorized')


class RoleSelfTestTest(RoleBase):
    def test_self_test_covers_the_role(self):
        r = self.run_cli('self-test')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for word in ('walk', 'untrusted', 'hand-edited', 'ticket gate', 'wait'):
            self.assertIn(word, r.stdout)


if __name__ == '__main__':
    unittest.main()
