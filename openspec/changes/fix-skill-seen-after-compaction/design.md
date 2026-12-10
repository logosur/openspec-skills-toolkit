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
and the byte cap are unchanged and still bound the worst case. A record stamped inside the window resets the run, so an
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
own change.
