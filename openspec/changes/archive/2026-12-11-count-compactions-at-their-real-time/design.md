# Design — count-compactions-at-their-real-time

## Context

Labels: **FACT** read in the code or measured, with its place; **INFERENCE** follows from facts; **UNKNOWN** nobody has
observed it. Line numbers are those of `origin/develop` at `dde25ec`.

| # | Statement | Label | Evidence |
|---|---|---|---|
| F1 | `_take` parses a line only if it contains `"isCompactSummary"` or `"usage"` | FACT | `ctxread.py:51-53` |
| F2 | A main-chain user record with `isCompactSummary` true appends its own `timestamp` to `compactions` (0.0 when it has none), sets `await_post` and clears `post_compact` | FACT | `ctxread.py:60-65` |
| F3 | A main-chain assistant record with usable `usage` sets `ctx_now` and `ctx_ts`, and `post_compact` when `await_post` is set; sidechain records and `<synthetic>` assistant records are skipped | FACT | `ctxread.py:58-59`, `:66-75` |
| F4 | The cached scan state is `_fresh()`'s keys; a cache is used when its path, inode, offset and the digest of the 256 bytes before the offset match; it carries no format version | FACT | `ctxread.py:29-31`, `:98-115`, `:118-123` |
| F5 | A cold read (no cache, or more than 4 MB appended since it) starts at `size - 4 MB`, drops the cut line and sets `partial` | FACT | `ctxread.py:138-146`, `:165-173` |
| F6 | An unfinished last line is folded into a copy of the state (`probe`) that is returned but not cached | FACT | `ctxread.py:179-184` |
| F7 | At an app clear the app record's `cliSessionId` becomes null, and gets a new value when a message arrives; the detector finds the transcript from that id | FACT | `openspec/changes/session-recycling/evidence/feasibility.md` lines 13 and 27; `recycle.py:480-484` |
| F8 | `compactions_since(info, since)` counts the entries of `compactions` at or after `since`; a missing baseline means 0 | FACT | `ctxread.py:200-203` |
| F9 | The baseline is the `applied_at` of the session's last recycle marker, whether or not the clear then happened | FACT | `recycle.py:195-198` |
| F10 | T4 fires when `since >= after_compactions`; T5 when `since >= 1` and `post_compact >= post_compact_tokens`; both carry the episode key `compact:<int(max(compactions))>` | FACT | `recycle.py:220-227` |
| F11 | A trigger whose key equals the one in `served` is not reported; the Stop gate counts its blocks per `session@trigger@key` | FACT | `recycle.py:235-236`, `:557-558`, `:614-634` |
| F12 | With `recycle.enabled` off, `runnable_rows`, `events`, `stop_block` and `cmd_recycle` return before `evaluate` runs; `--picked-up` refuses; `recycle --report` reads no compaction | FACT | `recycle.py:541`, `:565`, `:618`, `:726`; `recycle_apply.py:282`; `recycle_report.py:25-45` |
| F13 | In 814 compactions of 18 transcripts every summary has a `compact_boundary` 1 to 10 lines before it, stamped later than the summary (median 0.7 s, 79 cases over 300 s, at most 24 278 s); no stamped record before a boundary is newer than it; no main-chain assistant record lies between a boundary and its summary; summaries of one file never go back in time; the summary's `parentUuid` is the boundary's `uuid` in only 69 | FACT | `evidence/compaction-survey.md` |
| F14 | The installed default is `recycle.enabled: false` | FACT | `global/config/supervision.json` (`recycle.enabled`) |
| I1 | The boundary is written when the compaction happens, so its stamp is the compaction's moment; the summary's stamp and the stamps of records before it are lower bounds of that moment | INFERENCE | F13 (the boundary is never older than what precedes it; the summary is always older than the boundary) |
| I2 | After a clear the app performed, every compaction the detector reads lies after the baseline whichever stamp is used, because the new transcript only holds what was written after the clear | INFERENCE | F7, F9 |
| I3 | So the count differs only while one transcript goes on after a baseline: a recycle declined, failed or not cleared | INFERENCE | F8, F9, I2 |
| I4 | With recycling off on this machine no `ctxcache` file exists yet, so the migration of D5 only matters where the option was on | INFERENCE | F12 (nothing calls `read_info` with the option off; only `read_info` writes the cache) |
| U1 | What the app copies into the summary's `timestamp` (the first or the last record it summarizes, or something else) | UNKNOWN | not documented; F13 only bounds it |
| U2 | Whether a future app writes the boundary after the summary, or without a stamp | UNKNOWN | never seen in F13; D2 keeps a fallback |

## D1. Which time a compaction is counted at

The newest of three lower bounds of its moment (I1):

1. the summary's own `timestamp`;
2. the stamp of the newest main-chain `compact_boundary` record read before it;
3. the stamp of the newest main-chain assistant record with usable `usage` read before it (the records F3 already
   parses).

Items 2 and 3 are one running value, `seen_ts`: the newest stamp of a main-chain boundary or assistant record that
`_take` has parsed. A summary is counted at `max(summary stamp, seen_ts)`; a missing value is left out of the max; if
none is present the time is 0.0, as today. A summary never updates `seen_ts`.

In every compaction of F13 this gives the boundary's stamp. The result is never earlier than today's value (the
summary's stamp), so a compaction can only move later in time, never earlier.

*Rejected: the boundary only, paired by `uuid`.* The summary's `parentUuid` names the boundary in only 69 of 814
(F13), so pairing by id would fail most of the time.

*Rejected: the first assistant record after the summary.* It is later than the compaction by up to minutes, so a
compaction just before a baseline could be counted after it. A lower bound cannot.

*Rejected: keeping only the latest boundary until a summary consumes it.* Equivalent on F13, but it needs a rule for a
boundary without a summary and for an assistant between the two; the running maximum needs none, and every value in it
is still a lower bound.

## D2. What the reader parses

The prefilter of F1 also lets through lines containing `"compact_boundary"`. Such a line is a compaction boundary when
it parses to a dict with `type` `system` and `subtype` `compact_boundary`, is not a sidechain record, and has a
`timestamp` that `util.parse_ts` reads; any other such line changes nothing. A boundary without a readable stamp
changes nothing (U2), and the time of its summary falls back to the other two bounds.

Cost: one more substring test per line, and one more JSON parse per compaction. The 4 MB window, the 2 s budget and the
1 MB chunks are unchanged.

## D3. What the reader returns

`info['compactions']` keeps its name and meaning, «epoch of each compaction», now the time of D1. A new list
`info['compaction_stamps']`, of the same length and order, holds each summary's own stamp (0.0 when it has none).
`compactions_since` is unchanged and works on `compactions`.

## D4. The episode keys stay as they are

`recycle.fired_triggers` builds the T4 and T5 key from `max(info['compaction_stamps'])` instead of
`max(info['compactions'])`: `compact:<int(summary stamp of the latest compaction)>`, the same string as today for the
same transcript. Summaries never go back in time within a file (F13), so the maximum is the latest compaction.

Why: `served` and the Stop-block counts are keyed by that string (F11). If the key moved to the new time, a compaction a
recycle already answered would be announced again, and a held episode would get `stop_blocks_max` fresh Stop blocks,
once per session, at the upgrade.

*Rejected: accept one re-announcement at the upgrade.* It is avoidable at the cost of one list, and a re-announcement
reopens a turn of a big context, which is the cost recycling exists to save.

## D5. The cache format

The cached document gains `"v": 2`. `_cache_load` returns None for a cache without it or with another value, so a cache
written before this change is never merged with the new rule; the read that follows is a cold one (F5) and writes a
version 2 cache. `seen_ts` and `compaction_stamps` are part of the cached state, so a boundary read by one call and
its summary read by the next still pair (an offset can fall between them, F6 included: the probe copies `seen_ts`
like the other keys and is not cached).

What this costs at the upgrade: compactions before the last 4 MB of a transcript that had a cache become unknown
(`partial`), so its T4 count can drop until new compactions arrive. That only delays T4/T5, the side session-recycling
calls safe (its D15.22). By I4 there is no such cache on this machine today.

*Rejected: keep the old cache and convert its entries.* An old entry has only the summary stamp; converting it would
keep the error for exactly the compactions already read, and mix two rules in one list.

## D6. What changes in when sessions are recycled

| Situation | Before | After |
|---|---|---|
| `recycle.enabled` off | `ctxread` is never called (F12) | same: no reader added, no cache written |
| On, session never recycled (no baseline) | every compaction read counts (F8) | same |
| On, read from the transcript started by an app clear | compactions after the baseline counted | same (I2) |
| On, same transcript after a baseline (declined, failed, not cleared) | a compaction after the baseline whose summary is stamped before it is not counted | it is counted: T4 can fire sooner or at all; T5's `since >= 1` can hold sooner |
| On, first read after the upgrade of a session that had a cache | count from the cache | cold read: count from the last 4 MB, `partial` |
| On, any case | key `compact:<summary stamp>` | same key (D4) |

No case makes T4 or T5 fire later than today except the one-off cold read of D5.

## D7. Edge cases

| Case | Result |
|---|---|
| Boundary and summary in the same chunk, in different 1 MB chunks, or in two reads with the cache offset between them | counted at the boundary's stamp |
| Cold read starting between the boundary and the summary | counted at the newest assistant before the summary in the window, else at the summary's stamp; `partial` is already set |
| Summary is the last, unfinished line | counted at the boundary's stamp in the returned `info`; the cached state does not hold it (F6), so the next read counts it once |
| Boundary without `timestamp`, or with one `parse_ts` rejects | ignored; D1 falls back |
| Sidechain boundary or sidechain assistant | ignored (F3) |
| Two compactions in a row | each takes the boundary read just before it |
| A summary stamped later than its boundary (never seen) | counted at the summary's stamp |
| A line that only mentions `compact_boundary` in its text | parsed, not a system record with that subtype: ignored |
| Summary without a stamp | `compaction_stamps` holds 0.0 as today; `compactions` holds `seen_ts` if any, else 0.0 |
| Cache of version 1 or without `v` | ignored, cold read, rewritten as version 2 |

## D8. Test strategy

A new file `scripts/toolkit/tests/pieces/test_ctxread_compaction_time.py`, synthetic transcripts in a throwaway
`SUPERVISOR_LOCK_HOME`, the same helpers as `ReaderTest` in `test_session_recycling_config.py`. Each requirement's
scenarios are tests; the tests are written first and must fail on the current code where the behaviour changes (D1,
D2, D4 through the detector, D5) and pass where it must not (no boundary, recycling off). The existing recycling
test files that use compactions (`test_session_recycling_config.py`, `test_session_recycling_detector.py`,
`test_session_recycling_review.py`) must pass unchanged. No full suite locally: the cloud runs it.

Why they can pass unchanged (INFERENCE, read in the fixtures): their transcripts are stamped on 2026-12-05
(`test_session_recycling_detector.py:10`), while every recycle marker they write has `applied_at` relative to the
time the test runs (`test_session_recycling_detector.py:397-405`, `test_session_recycling_review.py:462`, `:504`), so a
baseline never falls between a summary's stamp and the newest record before it; with no marker the floor is 0. No
fixture asserts a compaction's time, and the T4/T5 keys keep the summary's stamp (D4). If one of them changes verdict
anyway, the implementer stops and records why here before touching it.
