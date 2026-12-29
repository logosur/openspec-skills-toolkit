"""Session recycling, configuration and transcript reading (tasks 1.1 and 1.2 of the change `session-recycling`).

Pure unit tests: the configuration validator and the transcript reader are called directly, on synthetic files.
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces import test_supervisor_lock as sl

LIB = str(sl.REPO_ROOT / 'global/scripts/lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from supervisor import ctxread, settings  # noqa: E402
from usage_watch import config as usage_config  # noqa: E402


class ConfigTest(unittest.TestCase):
    def test_the_option_is_off_by_default_and_the_shipped_file_matches_the_defaults(self):
        self.assertIs(settings.recycle_config({})['enabled'], False)
        with open(sl.REPO_ROOT / 'global/config/supervision.json') as handle:
            shipped = json.load(handle)['recycle']
        self.assertEqual(shipped, settings.DEFAULTS['recycle'])

    def test_the_estimate_of_a_fresh_context_is_the_measured_one(self):
        # design D16: supervisors reloaded at 194 240 and questions sessions at 156 364 (medians)
        c = settings.recycle_config({})
        fresh = {role: c['fresh_base_tokens'] + extra for role, extra in c['pickup_tokens'].items()}
        self.assertEqual(fresh, {'supervisor': 195000, 'questions': 155000, 'closer': 138000, 'child': 145000})

    def test_a_wrong_enabled_is_off(self):
        for bad in ('yes', 1, None, [], {}, 'true'):
            self.assertIs(settings.recycle_config({'enabled': bad})['enabled'], False, bad)
        self.assertIs(settings.recycle_config({'enabled': True})['enabled'], True)

    def test_a_wrong_type_keeps_the_default_of_each_key(self):
        defaults = settings.DEFAULTS['recycle']
        for key in ('fresh_base_tokens', 'cache_ttl_min', 'helper_idle_min', 'after_compactions', 'post_compact_tokens',
                    'declined_wait_min', 'pickup_deadline_min', 'stop_blocks_max', 'baton_max_bytes',
                    'baton_registry_max_age_min'):
            for bad in ('abc', -5, 0, None, True, [], {}, float('inf'), float('nan')):
                self.assertEqual(settings.recycle_config({key: bad})[key], defaults[key], (key, bad))
        for bad in ('x', 5, None, {}, [1]):
            self.assertEqual(settings.recycle_config({'roles': bad})['roles'], defaults['roles'])
        self.assertEqual(settings.recycle_config({'roles': []})['roles'], [])   # an empty list recycles no role
        self.assertEqual(settings.recycle_config({'roles': ['bogus']})['roles'], defaults['roles'])
        self.assertEqual(settings.recycle_config({'roles': ['closer']})['roles'], ['closer'])
        self.assertEqual(settings.recycle_config({'baton_path': 7})['baton_path'], '')
        self.assertIs(settings.recycle_config({'cycle_boundary': 'x'})['cycle_boundary'], True)

    def test_the_per_role_maps_are_checked_role_by_role(self):
        got = settings.recycle_config({'min_saving_tokens': {'supervisor': 10, 'child': 'many', 'closer': -1,
                                                              'ghost': 5}})['min_saving_tokens']
        self.assertEqual(got, {'supervisor': 10, 'questions': 30000, 'closer': 30000, 'child': 40000})
        self.assertEqual(settings.recycle_config({'pickup_tokens': 'x'})['pickup_tokens'],
                         settings.DEFAULTS['recycle']['pickup_tokens'])

    def test_the_context_ceiling_defaults_accepts_zero_and_refuses_the_rest(self):
        self.assertEqual(settings.recycle_config({})['max_context_tokens'], 200000)
        self.assertEqual(settings.recycle_config({'max_context_tokens': 0})['max_context_tokens'], 0)
        self.assertEqual(settings.recycle_config({'max_context_tokens': 120000})['max_context_tokens'], 120000)
        for bad in ('200k', -1, None, True, False, [], {}, float('inf'), float('nan')):
            self.assertEqual(settings.recycle_config({'max_context_tokens': bad})['max_context_tokens'], 200000, bad)

    def test_age_and_rotation_accept_zero(self):
        self.assertEqual(settings.recycle_config({'max_age_h': 0})['max_age_h'], 0)
        self.assertEqual(settings.recycle_config({'max_age_h': -2})['max_age_h'], 0)
        self.assertEqual(settings.recycle_config({'rotation_usage_pct': 80})['rotation_usage_pct'], 80)

    def test_a_missing_or_mistyped_object_gives_the_defaults(self):
        self.assertEqual(settings.recycle_config('nope'), settings.DEFAULTS['recycle'])
        self.assertEqual(settings.recycle_config(None), settings.recycle_config(settings.CONFIG.get('recycle')))


class UsageTextTest(unittest.TestCase):
    def test_the_large_context_proposals_point_to_recycling_and_name_no_command(self):
        for rule in ('large-context', 'large-context-group'):
            text = usage_config.DEFAULT_PROPOSALS[rule]['proposal']
            self.assertIn('Recycle', text, rule)
            self.assertIn('baton', text, rule)
            self.assertNotIn('supervisor-lock', text, rule)
            with open(sl.REPO_ROOT / 'global/config/usage-watch.json') as handle:
                shipped = json.load(handle)['proposals'][rule]['proposal']
            self.assertEqual(shipped, text, rule)


def _assistant(ctx, ts, sidechain=False, model='claude-x', **usage):
    usage = usage or {'input_tokens': 3, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': ctx - 3}
    rec = {'type': 'assistant', 'timestamp': ts, 'message': {'model': model, 'usage': usage, 'content': []}}
    if sidechain:
        rec['isSidechain'] = True
    return rec


def _compact(ts):
    return {'type': 'user', 'timestamp': ts, 'isCompactSummary': True, 'message': {'content': 'summary'}}


class ReaderTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 's.jsonl')
        # the reader keeps its scans on disk under the supervisor's state folder: a temporary one here
        patcher = mock.patch.dict(os.environ, {'SUPERVISOR_LOCK_HOME': os.path.join(self.dir, 'state')})
        patcher.start()
        self.addCleanup(patcher.stop)
        ctxread.forget()

    def write(self, *recs, mode='w'):
        with open(self.path, mode) as handle:
            for rec in recs:
                handle.write(json.dumps(rec) + '\n')

    def test_no_compaction(self):
        self.write(_assistant(90000, '2026-12-05T10:00:00Z'), _assistant(100000, '2026-12-05T10:05:00Z'))
        info = ctxread.read(self.path)
        self.assertEqual((info['ctx_now'], info['post_compact'], info['compactions']), (100000, None, []))

    def test_the_context_is_input_plus_cache_creation_plus_cache_read(self):
        self.write(_assistant(0, '2026-12-05T10:00:00Z', input_tokens=10, cache_creation_input_tokens=200,
                              cache_read_input_tokens=3000))
        self.assertEqual(ctxread.read(self.path)['ctx_now'], 3210)

    def test_one_compaction_gives_the_post_compaction_context(self):
        self.write(_assistant(287000, '2026-12-05T10:00:00Z'), _compact('2026-12-05T10:01:00Z'),
                   _assistant(165000, '2026-12-05T10:02:00Z'), _assistant(170000, '2026-12-05T10:03:00Z'))
        info = ctxread.read(self.path)
        self.assertEqual((info['ctx_now'], info['post_compact'], len(info['compactions'])), (170000, 165000, 1))

    def test_three_compactions_are_counted_and_the_latest_sets_the_post_context(self):
        self.write(_assistant(200000, '2026-12-05T08:00:00Z'), _compact('2026-12-05T08:01:00Z'),
                   _assistant(120000, '2026-12-05T08:02:00Z'), _compact('2026-12-05T09:01:00Z'),
                   _assistant(130000, '2026-12-05T09:02:00Z'), _compact('2026-12-05T10:01:00Z'),
                   _assistant(155000, '2026-12-05T10:02:00Z'))
        info = ctxread.read(self.path)
        self.assertEqual((len(info['compactions']), info['post_compact'], info['ctx_now']), (3, 155000, 155000))

    def test_compactions_since_a_moment_ignore_the_older_ones(self):
        self.write(_compact('2026-12-05T08:01:00Z'), _compact('2026-12-05T09:01:00Z'), _compact('2026-12-05T10:01:00Z'),
                   _assistant(100000, '2026-12-05T10:02:00Z'))
        info = ctxread.read(self.path)
        since = ctxread.util.parse_ts('2026-12-05T09:00:00Z')
        self.assertEqual(ctxread.compactions_since(info, since), 2)
        self.assertEqual(ctxread.compactions_since(info, None), 3)

    def test_a_sidechain_call_is_ignored(self):
        self.write(_assistant(100000, '2026-12-05T10:00:00Z'), _assistant(250000, '2026-12-05T10:01:00Z', sidechain=True))
        self.assertEqual(ctxread.read(self.path)['ctx_now'], 100000)

    def test_a_synthetic_or_empty_usage_record_is_not_a_reading(self):
        self.write(_assistant(100000, '2026-12-05T10:00:00Z'),
                   _assistant(0, '2026-12-05T10:01:00Z', model='<synthetic>', input_tokens=0),
                   _assistant(0, '2026-12-05T10:02:00Z', input_tokens=0, cache_creation_input_tokens=0,
                              cache_read_input_tokens=0))
        self.assertEqual(ctxread.read(self.path)['ctx_now'], 100000)

    def test_an_unreadable_file_is_none(self):
        self.assertIsNone(ctxread.read(os.path.join(self.dir, 'missing.jsonl')))
        self.assertIsNone(ctxread.read(None))

    def test_a_scan_over_budget_is_none(self):
        self.write(_assistant(100000, '2026-12-05T10:00:00Z'))
        self.assertIsNone(ctxread.read(self.path, budget_s=-1))

    def test_a_transcript_without_an_assistant_record_has_no_context(self):
        self.write({'type': 'user', 'timestamp': '2026-12-05T10:00:00Z', 'message': {'content': 'hi'}})
        self.assertIsNone(ctxread.read(self.path)['ctx_now'])

    def test_a_growing_file_is_read_incrementally_and_a_half_line_waits(self):
        self.write(_assistant(100000, '2026-12-05T10:00:00Z'))
        self.assertEqual(ctxread.read(self.path)['ctx_now'], 100000)
        line = json.dumps(_assistant(140000, '2026-12-05T10:05:00Z'))
        with open(self.path, 'a') as handle:
            handle.write(line[:30])
        self.assertEqual(ctxread.read(self.path)['ctx_now'], 100000)
        with open(self.path, 'a') as handle:
            handle.write(line[30:] + '\n')
        self.assertEqual(ctxread.read(self.path)['ctx_now'], 140000)

    def test_a_rewritten_shorter_file_is_scanned_again(self):
        self.write(_assistant(100000, '2026-12-05T10:00:00Z'), _assistant(150000, '2026-12-05T10:01:00Z'))
        self.assertEqual(ctxread.read(self.path)['ctx_now'], 150000)
        self.write(_assistant(90000, '2026-12-05T11:00:00Z'))
        self.assertEqual(ctxread.read(self.path)['ctx_now'], 90000)

    def test_garbage_lines_are_skipped(self):
        with open(self.path, 'w') as handle:
            handle.write('not json "usage"\n' + json.dumps(_assistant(100000, '2026-12-05T10:00:00Z')) + '\n{"usage"\n')
        self.assertEqual(ctxread.read(self.path)['ctx_now'], 100000)


if __name__ == '__main__':
    unittest.main()
