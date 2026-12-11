"""Compactions counted at the moment they happened (change `count-compactions-at-their-real-time`, tasks 1.1 to 1.4).

`ctxread.read_info` is driven on synthetic transcripts in a throwaway `SUPERVISOR_LOCK_HOME`; the detector classes drive
`supervisor-lock recycle --json` with recycling on, the same way the existing detector tests do. Every transcript is
synthetic: nothing here reads the machine's own sessions.
"""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces import test_session_recycling_detector as det
from scripts.toolkit.tests.pieces import test_session_recycling_review as rv
from scripts.toolkit.tests.pieces import test_session_recycling_signals as sg
from scripts.toolkit.tests.pieces import test_supervisor_lock as sl

LIB = str(sl.REPO_ROOT / 'global/scripts/lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from supervisor import ctxread  # noqa: E402


def iso(hour, minute, second=0):
    return '2026-12-05T%02d:%02d:%02dZ' % (hour, minute, second)


def at(hour, minute, second=0):
    return ctxread.util.parse_ts(iso(hour, minute, second))


def assistant(ctx, ts, sidechain=False):
    rec = {'type': 'assistant', 'timestamp': ts, 'message': {'model': 'claude-x', 'content': [], 'usage': {
        'input_tokens': 3, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': ctx - 3}}}
    if sidechain:
        rec['isSidechain'] = True
    return rec


def summary(ts=None):
    rec = {'type': 'user', 'isCompactSummary': True, 'message': {'content': 'summary'}}
    if ts is not None:
        rec['timestamp'] = ts
    return rec


def boundary(ts=None, sidechain=False):
    rec = {'type': 'system', 'subtype': 'compact_boundary', 'content': 'Conversation compacted'}
    if ts is not None:
        rec['timestamp'] = ts
    if sidechain:
        rec['isSidechain'] = True
    return rec


def filler(n):
    """`n` records that mention neither `usage` nor a compaction (about 1 KB each)."""
    return [{'type': 'user', 'timestamp': iso(10, 0, 1), 'message': {'content': 'x' * 1000}} for _ in range(n)]


TWO_IN_A_ROW = [boundary(iso(10, 0)), summary(iso(9, 10)), assistant(100000, iso(10, 0, 5)),
                boundary(iso(11, 0)), summary(iso(10, 20))]


class ReaderBase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 's.jsonl')
        patcher = mock.patch.dict(os.environ, {'SUPERVISOR_LOCK_HOME': os.path.join(self.dir, 'state')})
        patcher.start()
        self.addCleanup(patcher.stop)
        ctxread.forget()

    def write(self, *recs, mode='w'):
        with open(self.path, mode) as handle:
            for rec in recs:
                handle.write(json.dumps(rec) + '\n')

    def compactions(self):
        info = ctxread.read(self.path)
        return info['compactions']


class CompactionTimeTest(ReaderBase):
    """The time a compaction is counted at: the newest of its summary's stamp and what was read before it."""

    def test_a_summary_stamped_long_before_its_boundary_is_counted_at_the_boundary(self):
        self.write(assistant(90000, iso(9, 0)), boundary(iso(10, 0)), summary(iso(9, 10)), assistant(100000, iso(10, 0, 5)))
        self.assertEqual(self.compactions(), [at(10, 0)])

    def test_the_boundary_and_the_summary_in_two_reads(self):
        self.write(assistant(90000, iso(9, 0)), boundary(iso(10, 0)))
        self.assertEqual(self.compactions(), [])
        self.write(summary(iso(9, 10)), assistant(100000, iso(10, 0, 5)), mode='a')
        self.assertEqual(self.compactions(), [at(10, 0)])

    def test_the_boundary_and_the_summary_in_different_chunks_of_one_read(self):
        self.write(boundary(iso(10, 0)), *filler(1500), summary(iso(9, 10)))
        self.assertGreater(os.path.getsize(self.path), ctxread._CHUNK + (1 << 19))
        self.assertEqual(self.compactions(), [at(10, 0)])

    def test_a_summary_that_is_the_last_unfinished_line_is_counted_once_at_the_boundary(self):
        self.write(boundary(iso(10, 0)))
        with open(self.path, 'a') as handle:
            handle.write(json.dumps(summary(iso(9, 10))))   # no newline yet: read, but not kept by the cache
        self.assertEqual(self.compactions(), [at(10, 0)])
        with open(self.path, 'a') as handle:
            handle.write('\n' + json.dumps(assistant(100000, iso(10, 0, 5))) + '\n')
        self.assertEqual(self.compactions(), [at(10, 0)])

    def test_a_summary_with_no_stamp_is_counted_at_the_boundary(self):
        self.write(boundary(iso(10, 0)), summary())
        info = ctxread.read(self.path)
        self.assertEqual((info['compactions'], info['compaction_stamps']), ([at(10, 0)], [0.0]))


class CompactionTimeFallbackTest(ReaderBase):
    """What the time falls back to when the boundary is not read, and what never counts as a bound."""

    def test_a_window_that_starts_after_the_boundary_counts_the_summary_stamp(self):
        self.write(boundary(iso(10, 0)), *filler(5000), summary(iso(9, 10)), assistant(100000, iso(10, 0, 5)))
        self.assertGreater(os.path.getsize(self.path), 4 << 20)
        info = ctxread.read(self.path)
        self.assertEqual((info['compactions'], info['partial']), ([at(9, 10)], True))

    def test_without_a_boundary_the_newest_assistant_before_the_summary_is_the_bound(self):
        self.write(assistant(90000, iso(9, 59)), summary(iso(9, 10)))
        self.assertEqual(self.compactions(), [at(9, 59)])

    def test_what_does_not_count_as_a_boundary_or_a_bound(self):
        self.write(boundary(iso(10, 0), sidechain=True), assistant(100000, iso(10, 0, 1), sidechain=True), boundary(),
                   {'type': 'user', 'timestamp': iso(10, 0, 2), 'message': {'content': 'compact_boundary'}},
                   summary(iso(9, 10)))
        self.assertEqual(self.compactions(), [at(9, 10)])

    def test_a_summary_later_than_its_boundary_keeps_its_own_stamp(self):
        self.write(boundary(iso(10, 0)), summary(iso(10, 0, 3)))
        self.assertEqual(self.compactions(), [at(10, 0, 3)])

    def test_two_compactions_in_a_row_each_take_the_boundary_before_it(self):
        self.write(*TWO_IN_A_ROW)
        self.assertEqual(self.compactions(), [at(10, 0), at(11, 0)])


class BoundarySubtypeTest(ReaderBase):
    """Only a system record whose subtype is `compact_boundary` is a boundary."""

    def test_a_system_record_of_another_subtype_is_not_a_boundary(self):
        # its text reaches the reader's prefilter and its stamp is later than everything else: were it a boundary, the
        # compaction would be counted at 10:30
        other = {'type': 'system', 'subtype': 'informational', 'content': 'compact_boundary', 'timestamp': iso(10, 30)}
        self.write(assistant(90000, iso(9, 59)), other, summary(iso(9, 10)))
        self.assertEqual(self.compactions(), [at(9, 59)])


class CompactionStampsTest(ReaderBase):
    def test_both_lists(self):
        self.write(*TWO_IN_A_ROW)
        info = ctxread.read(self.path)
        self.assertEqual(info['compaction_stamps'], [at(9, 10), at(10, 20)])
        self.assertEqual(ctxread.compactions_since(info, at(9, 30)), 2)

    def test_compactions_since_counts_the_compaction_times_not_the_summary_stamps(self):
        self.write(*TWO_IN_A_ROW)
        info = ctxread.read(self.path)
        self.assertEqual(ctxread.compactions_since(info, at(10, 30)), 1)
        self.assertEqual(ctxread.compactions_since(info, at(11, 30)), 0)


class DetectorBase(det.Base):
    """Recycling on, no context ceiling, `after_compactions` 2 and `post_compact_tokens` 150000."""

    def setUp(self):
        super().setUp()
        # `self.env` isolates the subprocesses only; a test that calls `ctxread.read` in this process would otherwise
        # write its cache under the real `~/.claude/supervisor`
        patcher = mock.patch.dict(os.environ, {'SUPERVISOR_LOCK_HOME': os.path.join(self.tmp, 'ctx-state')})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.write_config(max_context_tokens=0, after_compactions=2, post_compact_tokens=150000)

    def baseline(self, stamp):
        """A recycle applied at `stamp` whose clear was declined: the transcript goes on, the baseline stays."""
        folder = self.mkdir(os.path.join('home', '.claude', 'supervisor', 'recycle'))
        with open(os.path.join(folder, 'local_sup.json'), 'w') as handle:
            json.dump({'applied_at': stamp, 'declined_at': stamp + 60}, handle)

    def serve(self, trigger, key):
        folder = self.mkdir(os.path.join('home', '.claude', 'supervisor'))
        with open(os.path.join(folder, 'recycle-state.json'), 'w') as handle:
            json.dump({'sessions': {'local_sup': {'served': {trigger: key}}}}, handle)

    def sup(self):
        return self.rows()['local_sup']


class EpisodeKeyTest(DetectorBase):
    """The T4 and T5 episode key is the summary's stamp, whatever time the compaction is counted at."""

    def two_compactions(self):
        self.transcript('cli-sup', self.call(280000, iso(7, 0)), boundary(iso(8, 0)), summary(iso(7, 50)),
                        self.call(120000, iso(8, 1)), boundary(iso(10, 0)), summary(iso(9, 10)),
                        self.call(120000, iso(10, 1)), self.call(160000, iso(10, 5)))

    def test_a_served_compaction_is_not_announced_again(self):
        self.two_compactions()
        self.serve('T4', 'compact:%d' % int(at(9, 10)))
        row = self.sup()
        self.assertNotIn('T4', row['triggers'])

    def test_the_key_of_a_new_episode_is_the_summary_stamp(self):
        self.two_compactions()
        row = self.sup()
        self.assertEqual((row['due'], row['trigger'], row['episodes'].get('T4')),
                         (True, 'T4', 'compact:%d' % int(at(9, 10))))

    def one_compaction(self):
        """One compaction (so only T5 can fire), its boundary an hour after its summary's stamp."""
        self.transcript('cli-sup', self.call(280000, iso(8, 0)), boundary(iso(10, 0)), summary(iso(9, 10)),
                        self.call(160000, iso(10, 1)))

    def test_a_served_t5_compaction_is_not_announced_again(self):
        self.one_compaction()
        self.serve('T5', 'compact:%d' % int(at(9, 10)))
        self.assertEqual(self.sup()['triggers'], [])

    def test_the_t5_key_of_a_new_episode_is_the_summary_stamp(self):
        self.one_compaction()
        row = self.sup()
        self.assertEqual((row['triggers'], row['episodes'].get('T5')), (['T5'], 'compact:%d' % int(at(9, 10))))


class AfterTheBaselineTest(DetectorBase):
    """A compaction counts when its boundary is at or after the baseline, whatever its summary is stamped."""

    def two_after_the_baseline(self):
        self.transcript('cli-sup', self.call(280000, iso(8, 0)), boundary(iso(10, 0)), summary(iso(9, 10)),
                        self.call(120000, iso(10, 1)), boundary(iso(11, 0)), summary(iso(10, 20)),
                        self.call(120000, iso(11, 1)), self.call(160000, iso(11, 5)))

    def test_the_same_transcript_after_a_declined_recycle_counts_both_compactions(self):
        self.baseline(at(9, 30))
        self.two_after_the_baseline()
        self.assertIn('T4', self.sup()['triggers'])

    def test_t5_after_the_baseline(self):
        self.baseline(at(9, 30))
        self.transcript('cli-sup', self.call(280000, iso(8, 0)), boundary(iso(10, 0)), summary(iso(9, 10)),
                        self.call(160000, iso(10, 1)))
        self.assertEqual(self.sup()['triggers'], ['T5'])

    def test_a_compaction_before_the_baseline_stays_out(self):
        self.baseline(at(10, 30))
        path = self.transcript('cli-sup', self.call(280000, iso(8, 0)), boundary(iso(10, 0)), summary(iso(9, 10)),
                               self.call(160000, iso(10, 1)))
        self.assertEqual(self.sup()['triggers'], [])
        info = ctxread.read(path)
        self.assertEqual(ctxread.compactions_since(info, at(10, 30)), 0)

    def test_never_recycled_counts_both_from_the_start(self):
        self.two_after_the_baseline()
        self.assertIn('T4', self.sup()['triggers'])


class OldCacheTest(ReaderBase):
    """A cache written before the format version holds summary stamps as compaction times: it is never used."""

    def old_cache(self, compactions):
        """The cache the code before this change wrote after reading the whole transcript."""
        st = os.stat(self.path)
        document = {'path': os.path.realpath(self.path), 'inode': st.st_ino, 'offset': st.st_size,
                    'sig': ctxread._signature(self.path, st.st_size), 'at': time.time(),
                    'state': {'ctx_now': 100000, 'ctx_ts': at(10, 0, 5), 'post_compact': 100000,
                              'compactions': compactions, 'await_post': False, 'partial': False}}
        os.makedirs(os.path.dirname(ctxread.cache_path(self.path)), exist_ok=True)
        with open(ctxread.cache_path(self.path), 'w') as handle:
            json.dump(document, handle)

    def cache(self):
        with open(ctxread.cache_path(self.path)) as handle:
            return json.load(handle)

    def test_old_cache(self):
        self.write(boundary(iso(10, 0)), summary(iso(9, 10)), assistant(100000, iso(10, 0, 5)))
        self.old_cache([at(9, 10)])
        info = ctxread.read(self.path)
        self.assertEqual(info['compactions'], [at(10, 0)])
        document = self.cache()
        self.assertEqual(document.get('v'), 2)
        for key in ('seen_ts', 'compaction_stamps'):
            self.assertIn(key, document['state'])

    def test_old_cache_of_a_big_transcript(self):
        head = [boundary(iso(8, 0)), summary(iso(7, 50)), assistant(100000, iso(8, 1))]
        middle = [boundary(iso(9, 0)), summary(iso(8, 50)), assistant(100000, iso(9, 1))]
        last = [boundary(iso(10, 0)), summary(iso(9, 10)), assistant(100000, iso(10, 1))]
        self.write(*head, *filler(5500), *middle, *filler(4700), *last)
        self.assertGreater(os.path.getsize(self.path), 10 << 20)
        self.old_cache([at(7, 50), at(8, 50), at(9, 10)])
        info = ctxread.read(self.path)
        self.assertEqual((info['compactions'], info['partial']), ([at(10, 0)], True))
        self.assertLessEqual(info['bytes_read'], 4 << 20)

    def test_a_cache_of_another_version_is_read_cold(self):
        self.write(boundary(iso(10, 0)), summary(iso(9, 10)), assistant(100000, iso(10, 0, 5)))
        size = os.path.getsize(self.path)
        self.assertEqual(ctxread.read(self.path)['bytes_read'], size)
        self.assertEqual(ctxread.read(self.path)['bytes_read'], 0)    # the version 2 cache is used
        document = self.cache()
        document['v'] = 1
        with open(ctxread.cache_path(self.path), 'w') as handle:
            json.dump(document, handle)
        info = ctxread.read(self.path)
        self.assertEqual((info['bytes_read'], info['compactions']), (size, [at(10, 0)]))
        self.assertEqual(self.cache().get('v'), 2)


class OffTest(sg.SignalBase):
    """Recycling off: no reader is called, so no transcript is read and no cache is written (they guard what must not
    change)."""

    def test_nothing_is_read_or_cached_with_the_option_off(self):
        self.write_config(enabled=False)
        self.transcript('cli-sup', self.call(280000, iso(8, 0)), boundary(iso(10, 0)), summary(iso(9, 10)),
                        self.call(260000, iso(10, 1)))
        self.beat()
        self.wait(timeout='1')
        self.stop(armed=True)
        self.assertFalse(os.path.exists(os.path.join(self.supervisor, 'ctxcache')))
        self.assertNotIn('RECYCLE', self.hook_log())


class CostTest(det.Base):
    """The read keeps its 4 MB window and its time bound when the last megabyte holds a boundary and a summary."""

    def measure(self):
        path = self.transcript('cli-sup')
        self.t_path = rv.big_transcript(path, [], [boundary(iso(10, 0)), summary(iso(9, 10)),
                                                    self.call(250000, iso(10, 1))])
        return json.loads(self.python(rv.MEASURE + '''
info = ctxread.read(os.environ['T_PATH'])
print(json.dumps({'ctx': info['ctx_now'], 'partial': info['partial'], 'compactions': info['compactions'],
                  'spent': time.monotonic() - start, 'read': rchar() - before}))
''', env={'T_PATH': self.t_path}))

    def test_a_cold_read_of_a_300_mb_transcript_with_a_compaction_takes_the_tail_only(self):
        out = self.measure()
        self.assertLess(out['read'], 8 << 20, out)
        self.assertLess(out['spent'], 0.5, out)
        self.assertEqual((out['ctx'], out['partial'], len(out['compactions'])), (250000, True, 1))   # it guards

    def test_that_compaction_is_counted_at_the_boundary_stamp(self):
        self.assertEqual(self.measure()['compactions'], [at(10, 0)])


if __name__ == '__main__':
    unittest.main()
