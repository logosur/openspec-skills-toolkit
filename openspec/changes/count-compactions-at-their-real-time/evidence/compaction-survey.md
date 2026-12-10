# Survey — what the app writes around a compaction (2026-12-11)

Run read-only on this machine with `python3 -I compaction_survey.py 40` (this folder): the 40 most recently modified
main transcripts under `~/.claude/projects/`, of which 18 hold compactions. The script prints aggregates only; the
output below is copied from it unchanged.

```json
{
 "transcripts_read": 40,
 "transcripts_with_compactions": 18,
 "boundaries": 814,
 "summaries": 814,
 "summary_without_boundary_before": 0,
 "boundary_without_summary_after": 0,
 "boundary_without_timestamp": 0,
 "summary_parent_is_its_boundary": 69,
 "sidechain_boundaries_or_summaries": 0,
 "summary_older_than_previous_summary": 0,
 "summary_older_than_previous_boundary": 0,
 "record_before_boundary_newer_than_it": 0,
 "summary_newer_than_its_boundary": 0,
 "assistant_between_boundary_and_summary": 0,
 "lines_from_boundary_to_summary": {"n": 814, "min": 1, "p50": 5, "p90": 5, "max": 10},
 "boundary_minus_summary_s": {"n": 814, "min": 0.0, "p50": 0.7, "p90": 289.5, "max": 24278.4},
 "boundary_minus_summary_buckets": {">0s": 814, ">60s": 93, ">300s": 79, ">3600s": 33}
}
```

## What it says

- Every summary follows its `compact_boundary` by 1 to 10 lines, and every boundary is followed by a summary before
  the next boundary. Neither appears in a sidechain.
- The summary is always stamped earlier than its boundary: by 0.7 s at the median, by more than 5 minutes in 79 of 814
  (9.7 %), by more than an hour in 33, and by 6 h 44 min at most.
- No stamped record before a boundary is newer than the boundary, so the boundary's stamp is the newest moment read
  at the compaction.
- No main-chain assistant record sits between a boundary and its summary, so the newest boundary or assistant stamp
  read before a summary is its own boundary's stamp.
- Within one transcript a summary is never older than the previous summary or the previous boundary.
- The summary's `parentUuid` is its boundary's `uuid` in only 69 of 814, so the pair cannot be matched by id.

## How it differs from `fix-skill-seen-after-compaction` D2

That design surveyed 39 compactions in 12 transcripts and reported summaries 8 minutes to over 6 hours older than the
boundary. This larger sample shows that the stale stamp is the tail of the distribution, not the rule: most summaries
are stamped within a second of the boundary. The direction is the same in every case (the summary is older), which is
all this change relies on.

## Limits

- One machine, one app version range, the 40 most recently modified transcripts. A future app could write the
  boundary after the summary or without a stamp; the design keeps a fallback for that (D1, D2).
- What the app copies into the summary's stamp is not known (design U1); the survey only bounds it.
