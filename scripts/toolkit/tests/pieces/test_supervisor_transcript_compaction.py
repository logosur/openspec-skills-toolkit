"""Backwards transcript scans survive the records a compaction stamps out of order (change fix-skill-seen-after-compaction).

The supervisor reads a session's transcript from its end and stops at the first record older than the window it asks
about. When the app compacts a conversation it writes a summary record (`isCompactSummary`) right after the
`compact_boundary` record, stamped with the time of what it summarizes: tens of minutes to hours older than the records
around it. In some app versions the attachments re-sent with it are stamped minutes old as well. A scan that stopped at
that record never reached the newer records written before it, so `beat --skill-seen` refused a skill load made
seconds earlier, and the presence scans lost the developer's last message.

The transcripts here are synthetic and mimic only the shape of the real ones (record types, flags and stamps).
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone

from scripts.toolkit.paths import REPO_ROOT

LIB = str(REPO_ROOT / 'global/scripts/lib')
sys.path.insert(0, LIB)
from supervisor import answered, human_turns, transcripts  # noqa: E402

NOW = time.time()
SKILL = 'supervisa-sesiones'
ASK = 'AskUserQuestion'
QUESTION = 'Which option do you prefer?'


def stamp(ago):
    """ISO time `ago` seconds before NOW."""
    return datetime.fromtimestamp(NOW - ago, timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'


def skill_call(ago, tid):
    return {'type': 'assistant', 'timestamp': stamp(ago), 'message': {'role': 'assistant', 'content': [
        {'type': 'tool_use', 'name': 'Skill', 'id': tid, 'input': {'skill': SKILL}}]}}


def tool_result(ago, tid, error=False, extra=None):
    item = {'type': 'tool_result', 'tool_use_id': tid, 'content': 'denied' if error else 'ok'}
    if error:
        item['is_error'] = True
    rec = {'type': 'user', 'timestamp': stamp(ago), 'message': {'role': 'user', 'content': [item]}}
    rec.update(extra or {})
    return rec


def typed(ago, text='go on'):
    return {'type': 'user', 'timestamp': stamp(ago), 'origin': {'kind': 'human'},
            'message': {'role': 'user', 'content': [{'type': 'text', 'text': text}]}}


def dialog(asked_ago, answered_ago, tid='toolu_q1'):
    asked = {'type': 'assistant', 'timestamp': stamp(asked_ago), 'message': {'role': 'assistant', 'content': [
        {'type': 'tool_use', 'name': ASK, 'id': tid, 'input': {'questions': [{'question': QUESTION}]}}]}}
    result = tool_result(answered_ago, tid, extra={'toolUseResult': {'questions': [{'question': QUESTION}],
                                                               'answers': {QUESTION: 'The first one'}}})
    return [asked, result]


def old_work(ago, count):
    """`count` ordinary records ending `ago` seconds before NOW, one second apart."""
    return [{'type': 'assistant', 'timestamp': stamp(ago + count - n), 'message': {'role': 'assistant', 'content': [
        {'type': 'text', 'text': 'x'}]}} for n in range(count)]


def compaction(ago, summarized_ago, stale_attachments=0, stale_ago=None):
    """What the app appends when it compacts at `ago`: the boundary, fresh attachments, the summary stamped with the
    time of what it summarizes, then `stale_attachments` attachments re-sent with an older stamp (`stale_ago`)."""
    attachment = lambda when: {'type': 'attachment', 'timestamp': stamp(when), 'attachment': {'type': 'skill_listing'}}  # noqa: E731
    out = [{'type': 'system', 'subtype': 'compact_boundary', 'timestamp': stamp(ago),
            'compactMetadata': {'trigger': 'auto', 'preservedSegment': {'headUuid': 'a', 'tailUuid': 'b'}}},
           attachment(ago),
           {'type': 'user', 'timestamp': stamp(summarized_ago), 'isCompactSummary': True, 'isVisibleInTranscriptOnly': True,
            'message': {'role': 'user', 'content': 'This session is being continued from a previous conversation.'}}]
    out += [attachment(stale_ago if stale_ago is not None else ago) for _ in range(stale_attachments)]
    out.append(attachment(ago))
    return out


class LinesRead:
    """Counts the lines a scan takes from `human_turns.iter_lines_reverse` while it runs."""

    def __enter__(self):
        self.count = 0
        self.real = human_turns.iter_lines_reverse

        def counting(path, **kwargs):
            for line in self.real(path, **kwargs):
                self.count += 1
                yield line

        human_turns.iter_lines_reverse = counting
        return self

    def __exit__(self, *exc):
        human_turns.iter_lines_reverse = self.real


class TranscriptBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='compaction-scan-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.count = 0

    def transcript(self, records):
        self.count += 1
        path = os.path.join(self.tmp, f'transcript-{self.count}.jsonl')
        with open(path, 'w') as fh:
            for rec in records:
                fh.write(json.dumps(rec, separators=(',', ':')) + '\n')
        return path

    def assertFoundAgo(self, found, ago):
        """`found` is the epoch of a record written `ago` seconds before NOW (None means the scan missed it)."""
        self.assertIsNotNone(found, f'the scan did not reach the record written {ago} s ago')
        self.assertAlmostEqual(found, NOW - ago, delta=1)


class SkillLoadAfterCompactionTest(TranscriptBase):
    """`skill_load_after`: the proof `beat --skill-seen` needs, with the floor 5 minutes ago."""
    FLOOR = NOW - 300

    def load(self, records):
        return transcripts.skill_load_after(self.transcript(records), SKILL, self.FLOOR)

    def test_a_load_made_right_before_a_compaction_is_found(self):
        # The incident: the Skill call, then the compaction its own prompt caused, then work. The summary is stamped
        # half an hour before the floor, so the old cut ended the scan before the call.
        found = self.load(old_work(4000, 20) + [skill_call(100, 's1'), tool_result(99, 's1')]
                          + compaction(98, 1900) + old_work(60, 5))
        self.assertFoundAgo(found, 100)

    def test_a_block_of_stale_attachments_after_the_summary_does_not_hide_it(self):
        # Seen in a real transcript: the summary and seven attachments in a row, all stamped before the floor.
        found = self.load([skill_call(100, 's2'), tool_result(99, 's2')]
                          + compaction(98, 7200, stale_attachments=7, stale_ago=620) + old_work(40, 3))
        self.assertFoundAgo(found, 100)

    def test_the_slash_command_that_began_the_session_is_found_past_a_compaction(self):
        command = {'type': 'user', 'timestamp': stamp(100), 'message': {'role': 'user', 'content':
                   f'<command-message>{SKILL}</command-message>\n<command-name>/{SKILL}</command-name>'}}
        found = self.load([command] + compaction(98, 1900) + old_work(40, 3))
        self.assertFoundAgo(found, 100)

    def test_a_load_older_than_the_floor_is_still_refused_after_a_compaction(self):
        self.assertIsNone(self.load([skill_call(2000, 's3'), tool_result(1999, 's3')] + compaction(98, 2500) + old_work(40, 3)))

    def test_a_compaction_alone_never_counts_as_a_load(self):
        self.assertIsNone(self.load(old_work(4000, 20) + compaction(98, 1900) + old_work(40, 3)))

    def test_a_load_that_failed_is_not_found_past_a_compaction(self):
        records = [skill_call(100, 's4'), tool_result(99, 's4', error=True)]
        self.assertIsNone(self.load(records + compaction(98, 1900) + old_work(40, 3)))

    def test_a_load_made_after_the_compaction_is_found(self):
        found = self.load(compaction(500, 1900) + [skill_call(100, 's5'), tool_result(99, 's5')])
        self.assertFoundAgo(found, 100)

    def test_old_records_still_end_the_scan_soon(self):
        # The cost stays «what was written since the newest update»: a long old history is not read to its start.
        path = self.transcript([skill_call(5000, 's6'), tool_result(4999, 's6')] + old_work(4000, 3000))
        with LinesRead() as read:
            self.assertIsNone(transcripts.skill_load_after(path, SKILL, self.FLOOR))
        self.assertLess(read.count, 400, 'the scan read the old history instead of stopping near the floor')


class PresenceScansAfterCompactionTest(TranscriptBase):
    """The presence scans (`last_human_input`, `last_dialog_answer`, `answered_questions`) share the same cut: the
    window is 20 minutes, the developer wrote 2 minutes ago, and the session compacted a minute ago."""
    CUTOFF = NOW - 1200

    def after_compaction(self, *before):
        return list(before) + compaction(60, 4000) + old_work(30, 3)

    def test_the_last_message_before_a_compaction_still_counts_as_presence(self):
        path = self.transcript(self.after_compaction(typed(120)))
        self.assertFoundAgo(human_turns.last_human_input(path, self.CUTOFF), 120)
        found = human_turns.last_human_input(path, self.CUTOFF, with_text=True)
        self.assertEqual(found[1], 'go on')

    def test_no_message_in_the_window_is_still_absence_after_a_compaction(self):
        path = self.transcript([typed(5000)] + old_work(3000, 10) + compaction(60, 4000) + old_work(30, 3))
        self.assertIsNone(human_turns.last_human_input(path, self.CUTOFF))
        self.assertIsNone(human_turns.last_dialog_answer(path, self.CUTOFF))

    def test_a_dialog_answered_before_a_compaction_still_counts(self):
        path = self.transcript(self.after_compaction(*dialog(125, 120)))
        self.assertFoundAgo(human_turns.last_dialog_answer(path, self.CUTOFF), 120)
        self.assertFoundAgo(human_turns.last_human_input(path, self.CUTOFF), 120)

    def test_a_question_answered_before_a_compaction_is_still_remembered(self):
        path = self.transcript(self.after_compaction(*dialog(125, 120)))
        found = answered.answered_questions(path, self.CUTOFF)
        self.assertEqual([(question, answer) for _, question, answer in found], [(QUESTION, 'The first one')])

    def test_a_block_of_stale_attachments_does_not_hide_the_message_either(self):
        path = self.transcript([typed(120)] + compaction(60, 4000, stale_attachments=7, stale_ago=1700) + old_work(30, 3))
        self.assertFoundAgo(human_turns.last_human_input(path, self.CUTOFF), 120)

    def test_old_records_still_end_the_scan_soon(self):
        path = self.transcript([typed(5000, 'old')] + old_work(4000, 3000))
        with LinesRead() as read:
            self.assertIsNone(human_turns.last_human_input(path, self.CUTOFF))
        self.assertLess(read.count, 400, 'the scan read the old history instead of stopping near the window')


def summary_record(ago, text='This session is being continued from a previous conversation.'):
    """The summary as the app writes it: the text first, then the flags and the rest of the metadata, so the flag of a
    long summary sits near the end of the line (about 0.5 KB from it in the real ones)."""
    return {'type': 'user', 'message': {'role': 'user', 'content': text}, 'isVisibleInTranscriptOnly': True,
            'isCompactSummary': True, 'uuid': 'u' * 36, 'timestamp': stamp(ago), 'userType': 'external',
            'entrypoint': 'claude-desktop', 'cwd': '/work/project', 'sessionId': 's' * 36, 'version': '9.9.9',
            'gitBranch': 'main', 'slug': 'a-slug'}


def fat_record(ago, size):
    """A tool result of `size` bytes stamped `ago` seconds before NOW."""
    return tool_result(ago, 'toolu_fat', extra={'pad': 'x' * size})


class StaleRunTest(TranscriptBase):
    """The edges of `human_turns.Horizon`: how many stale records in a row end a scan, what restarts the count, what
    never counts, and the cap in bytes. `typed(120)` is the record every scan must find; the stale records are stamped
    more than an hour before it, so far outside every window; the last record is fresh."""
    CUTOFF = NOW - 1200
    FLOOR = NOW - 300

    def scans(self, records):
        """{scan name: found?} for the two kinds of scan, over the same records."""
        path = self.transcript(records)
        return {'human': human_turns.last_human_input(path, self.CUTOFF) is not None,
                'skill': transcripts.skill_load_after(path, SKILL, self.FLOOR) is not None}

    def target(self):
        """What the scans look for: a typed message and a loaded skill, both 2 minutes ago."""
        return [typed(120), skill_call(121, 'sx'), tool_result(120, 'sx')]

    def assertFound(self, records):
        self.assertEqual(self.scans(records), {'human': True, 'skill': True})

    def assertMissed(self, records):
        self.assertEqual(self.scans(records), {'human': False, 'skill': False})

    def test_63_stale_records_then_a_recent_one_are_read_past(self):
        self.assertFound(self.target() + old_work(4000, 63) + old_work(10, 1))

    def test_64_stale_records_in_a_row_end_the_scan(self):
        self.assertMissed(self.target() + old_work(4000, 64) + old_work(10, 1))

    def test_a_recent_record_restarts_the_count(self):
        # stale, recent, stale: 40 + 40 stale records are 80 in all but never 64 in a row
        self.assertFound(self.target() + old_work(4000, 40) + old_work(30, 1) + old_work(4000, 40) + old_work(10, 1))

    def test_the_summary_is_not_counted_as_a_stale_record(self):
        # 63 stale records and the summary: 64 stamped records, but the summary never counts, so the scan goes on
        self.assertFound(self.target() + old_work(4000, 63) + [summary_record(5000)] + old_work(10, 1))

    def test_the_summary_does_not_restart_the_count_either(self):
        # 64 stale records with the summary among them: the 64 ordinary ones still end the scan
        records = old_work(4000, 32) + [summary_record(5000)] + old_work(4100, 32)
        self.assertMissed(self.target() + records + old_work(10, 1))

    def test_a_summary_with_a_long_text_is_still_recognised(self):
        # the flag follows the text, so it sits at the end of a long record
        self.assertFound(self.target() + old_work(4000, 63) + [summary_record(5000, 'x' * (1 << 20))] + old_work(10, 1))

    def test_7_mb_of_stale_records_are_read_past(self):
        self.assertFound(self.target() + [fat_record(4000 + n, 1 << 20) for n in range(7)] + old_work(10, 1))

    def test_9_mb_of_stale_records_end_the_scan_without_reading_them_all(self):
        # 64 records of 1 MB would be 64 MB read for nothing: the byte cap ends the scan after 8 of them
        path = self.transcript(self.target() + [fat_record(4000 + n, 1 << 20) for n in range(20)] + old_work(10, 1))
        for name, scan in (('human', lambda: human_turns.last_human_input(path, self.CUTOFF)),
                           ('skill', lambda: transcripts.skill_load_after(path, SKILL, self.FLOOR))):
            with self.subTest(scan=name), LinesRead() as read:
                self.assertIsNone(scan())
                self.assertLessEqual(read.count, 10, 'the scan read stale records past the cap in bytes')

    def test_a_scan_does_not_raise_over_budget_on_huge_old_records(self):
        # 2 MB records, the shape that made the unbounded run raise TimeoutError (the 96 MB cap of the presence scans)
        path = self.transcript(self.target() + [fat_record(4000 + n, 2 << 20) for n in range(60)] + old_work(10, 1))
        self.assertIsNone(human_turns.last_human_input(path, self.CUTOFF))

    def test_unstamped_bytes_after_a_stale_record_count_toward_the_cap(self):
        # the shape of a transcript whose long stretch has no stamp (file snapshots, blobs): the stale record before it
        # starts the run, and 20 unstamped 1 MB records must not be read to the end of the budget
        blank = [{'type': 'file-history-snapshot', 'pad': 'x' * (1 << 20)} for _ in range(20)]
        path = self.transcript(self.target() + blank + old_work(4000, 1) + old_work(10, 1))
        for name, scan in (('human', lambda: human_turns.last_human_input(path, self.CUTOFF)),
                           ('skill', lambda: transcripts.skill_load_after(path, SKILL, self.FLOOR))):
            with self.subTest(scan=name), LinesRead() as read:
                self.assertIsNone(scan())
                self.assertLessEqual(read.count, 12, 'the scan read unstamped records past the cap in bytes')

    def test_a_few_unstamped_records_between_stale_ones_do_not_end_the_scan(self):
        blank = [{'type': 'mode', 'pad': 'x' * 100} for _ in range(40)]
        self.assertFound(self.target() + blank + old_work(4000, 10) + blank + old_work(10, 1))


if __name__ == '__main__':
    unittest.main()
