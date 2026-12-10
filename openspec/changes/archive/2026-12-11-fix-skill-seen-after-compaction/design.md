# Design — fix-skill-seen-after-compaction

## D1. The cause

`skill_load_after` reads the main transcript from its end and stops at the first record stamped before
`floor - LOAD_SCAN_SLACK_S` (300 s). The three presence scans stop the same way at `cutoff - 300` (`last_dialog_answer`
at `cutoff - 900`). The cut is an optimisation (the cost is only what was written since the window began) and assumes
that file order follows time order within the slack.

In a real failing case the file read, from its start to its end: the `Skill` call and its result (10:49:07 UTC); a
`compact_boundary` system record (10:49:08); attachments (10:49:07); the summary record, a user record flagged
`isCompactSummary` and `isVisibleInTranscriptOnly`, stamped **10:17:26**; more attachments and then ordinary records.
The floor was 10:48:43. Reading backwards the scan met the summary 233 lines before the end, 31 minutes older than the
floor, and stopped; the call, 25 lines further back, was never read. Calling the scan with the real file's tail
reproduced it: the cut fell on the summary and the result was None.

## D2. What the app writes around a compaction (observed, not documented)

Surveyed read-only in 12 transcripts of other sessions (39 compactions):

- `compact_boundary` (`type: system`) carries `compactMetadata` with `preservedSegment` / `preservedMessages`. The
  preserved messages stay where they were in the file, before the boundary; they are **not** written again.
- The summary is a `type: user` record, `isCompactSummary: true`, 4 to 9 records after the boundary, stamped with an
  older time (from 8 minutes to over 6 hours older than the boundary).
- In one transcript the summary was followed by seven attachments (deferred tools, agent listing, skill listing, MCP
  instructions, environment, model, hook message) stamped 570 to 600 s before the boundary: eight consecutive stale
  records. In the others the attachments around the summary carry the boundary's time.
- Records without a `timestamp` (`api-request-blob`, `last-prompt`, `mode`...) are interleaved everywhere.

The longest run of stale-stamped records after a boundary was therefore 8.

## D3. The choice

| Option | Reading | Verdict |
|---|---|---|
| (a) do not cut at the first old record; cut after N consecutive old ones | needs no marker, so it also covers unflagged attachments and future app versions | robust, a fixed extra cost |
| (b) treat `compact_boundary` as a frontier | the boundary is **earlier** in the file than the stale block, so a backwards scan meets the block first and cannot know a boundary lies ahead; it also does not cover the unflagged attachments | rejected as the only rule |

Chosen: (a), with one explicit exemption taken from the evidence: the record flagged `isCompactSummary` is stamped with
the time of what it summarizes, not with the time it was written, so it never counts toward the run (it is skipped, and
does not reset it either). Everything else works from the timestamps alone.

`STALE_RUN_STOP = 64`, eight times the longest run observed. The extra cost in the ordinary case is at most 63
timestamped lines past the point where the scan used to stop; the time budget (`LOAD_SCAN_BUDGET_S`, `ASK_GATE_BUDGET_S`)
and the byte cap of the whole scan are unchanged and still bound the worst case (but see D7: they are not enough on
their own). A record stamped inside the window resets the run, so an
isolated old record anywhere in the recent part never ends a scan.

## D4. Where it lives

`human_turns.Horizon(limit)` holds the run counter; `reads(line, ts)` answers `keep`, `skip` or `stop`. It sits next to
`iter_lines_reverse` because the four scans already import `human_turns` (`transcripts` and `answered` do). Each caller
keeps its own way of reading the stamp (`transcripts._line_ts` and `human_turns._RE_TS`), its limit and its budget, and
now skips the stale lines it does not stop at: a stale record cannot be a load after the floor, a message inside the
window, or an answer inside the window.

## D5. What does not change

Verdicts for transcripts without out-of-order records, windows, slacks, budgets, exit codes, refusal texts, config.
A load that failed, a load of another skill, a load by a subagent and a load older than the floor are refused exactly as
before, with or without a compaction in the file.

## D6. Related, not changed

`ctxread._take` appends the summary's timestamp to `compactions`, and `recycle` counts them with `compactions_since`.
That stamp is the stale one, so a compaction can be counted before the baseline it happened after. It is the same app
behaviour read by a counter instead of a scan; changing it would alter when sessions are recycled, so it is left for its
own change: `count-compactions-at-their-real-time` (2026-12-11).

## D7. Review follow-ups (2026-12-10)

**The run is bounded in bytes too.** `STALE_RUN_STOP` alone limits the lines, not their size. With old records of 1 or
2 MB (tool outputs) a scan read up to 64 of them, 64 to 128 MB, for what used to be a plain None at the first old record;
at 2 MB the presence scans passed their 96 MB cap and raised `TimeoutError`. `Horizon` now also stops after
`STALE_RUN_MAX_BYTES = 8 MB` of stale records in a row (the summary is exempt and not counted; a record inside the window
resets both counters). 8 MB is hundreds of times the stale block of the compactions surveyed (the summary is 15 to 26 KB), and a single stale
record of 8 MB or more degrades to the old behaviour. Measured on a synthetic transcript of 100 old records plus 3 fresh
ones (median of 7 runs, warm cache, this machine): 1 MB lines 154 ms before and 22 ms after (`last_human_input`), 141 and
21 ms (`skill_load_after`); 2 MB lines 220 ms and `TimeoutError` before, 26 ms and None after; 290 ms before and 23 ms after
for `skill_load_after`. The reviewer's 879 ms and 1.28 s were with a cold cache; the cap, not the cache, is what removes
the dependence on how fast the disk is.

**The summary test searches only the edges of the line.** `isCompactSummary` was looked for with a regex over the whole
line, for each of up to 64 lines. The flag follows the summary text and is about 0.5 KB from the end of the record in the
real ones (checked in three transcripts, by position only); `is_compact_summary` searches the last and the first 2 KB.
That is a cheap slice and a substring test, then the regex on the slice. On a warm cache this alone changed nothing
measurable (the time is in reading the lines, which the byte cap bounds); it removes a pass over each megabyte-long line.
Residual: a summary whose flag sits in the middle of a line longer than 4 KB would count as an ordinary stale record,
which only matters if 63 other stale records precede it.

**The message gate has the same cut and a copy of the rule.** `prior_dialog` stopped at the first record older than
`cutoff - PRIOR_SLACK_S`, so after a compaction a yes the developer gave to a dialog naming the recipient was not found
and the hook denied an authorised send (with `prior_approval_min` on). The hook is a single file with no import of the
supervisor library (its imports of that library are optional, with fallbacks), so sharing the code would need a fallback
that is itself a copy. It carries `_Horizon` and `_is_compact_summary`, with a comment that says where they come from, and
`HorizonParityTest` loads both, compares the constants and the summary test and drives both over 240 random scans (every
mix of fresh and stale, small, 1 MB and summary lines) asserting the same verdict at every step. Breaking either copy
(the count, the reset, the summary exemption, the byte cap, the head edge) fails it.

**Unstamped records count toward the byte cap once a stale record stands.** A record without a `timestamp` is never proof
that the scan left the window, so `Horizon` kept it and never stopped on it. A long stretch of unstamped records after a
stale one (the sparse 300 MB transcript of `BoundedReadTest`: a stale call record, then a hole of unstamped megabyte
lines) was therefore read to the end of the 96 MB or 1.2 s budget, which made `last_human_input` raise `TimeoutError` and
`recycle.developer_fresh` hold the recycle (B2), so `stop_block` returned ''. Before this change the stale call record
stopped the scan at once. Now, while a stale run stands (`run > 0`), the bytes of unstamped lines are added to `run_bytes`
and 8 MB of them ends the scan; their count is not added to the line count, because unstamped records are interleaved
everywhere. A record inside the window resets both. The hook's copy follows (`HorizonParityTest` covers it).

**What remains.** (1) An app that re-writes more than 64 stale records in a row after a compaction (the longest seen is
8) would hide what lies before them again; the constant is one number in two places and the parity test keeps them
together. (2) Stale records larger than 8 MB in a row end the scan early, as before this change. (3) The stale records
between the target and the end of the file are still read once each, up to 64 or 8 MB. (4) `ctxread` (D6).

