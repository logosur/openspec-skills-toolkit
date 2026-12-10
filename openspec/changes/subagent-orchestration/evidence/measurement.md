# Measurement of subagent orchestration

Aggregated fields only, as task 7.1 asks. Taken on 2026-11-29, after the install of the change and one pass of
`usage-watch` on the installed store, with the reference time `--now 2026-11-29T17:05:24Z`.

## Window A: the 7 days before the change

`usage-watch --now 2026-11-29T17:05:24Z agents --days 7 --json`

```json
{
  "active_session_days": 55,
  "nonpanel": 573,
  "panel_members": 112,
  "relaunch": 29,
  "relaunch_unknown": 0,
  "relaunch_share": 0.0506,
  "launches_per_session_day": 10.4182,
  "first_call_share": 0.0602,
  "first_call_units": 177.4491,
  "first_call_ctx_median": 95825,
  "advisor": {
    "calls": 458,
    "cap": 8,
    "over_cap": 21,
    "per_session_day": 6.7353,
    "session_days": 68
  }
}
```

## A-post: since 2026-11-28 00:00

`usage-watch --now 2026-11-29T17:05:24Z agents --since 2026-11-28T00:00:00 --json`

```json
{
  "active_session_days": 15,
  "nonpanel": 117,
  "panel_members": 39,
  "relaunch": 6,
  "relaunch_unknown": 0,
  "relaunch_share": 0.0513,
  "launches_per_session_day": 7.8,
  "first_call_share": 0.0842,
  "first_call_units": 43.2652,
  "first_call_ctx_median": 97714.5,
  "advisor": {
    "calls": 89,
    "cap": 8,
    "over_cap": 2,
    "per_session_day": 5.2353,
    "session_days": 17
  }
}
```

## Check of 7.1

`relaunch_unknown` is 0 of 573 non-panel launches in window A and 0 of 117 in A-post: under 5 % in both.

## Window A recomputed on 2026-12-10

`usage-watch --now 2026-11-29T17:05:24Z agents --days 7 --json`, run again on 2026-12-10 against the store as it is
today:

```json
{
  "active_session_days": 37,
  "nonpanel": 451,
  "panel_members": 96,
  "relaunch": 24,
  "relaunch_unknown": 0,
  "relaunch_share": 0.0532,
  "short": 18,
  "short_share": 0.0399,
  "launches_per_session_day": 12.1892,
  "first_call_share": 0.0679,
  "first_call_units": 142.8715,
  "first_call_ctx_median": 95984,
  "advisor": {
    "calls": 325,
    "cap": 8,
    "over_cap": 12,
    "per_session_day": 6.9149,
    "session_days": 47
  }
}
```

The recomputed A is smaller than the stored one (non-panel 451 against 573, session-days 47 against 68), while A-post
recomputed with `--since 2026-11-28T00:00:00` is identical to the stored A-post (117 non-panel, 6 re-launches, 17
advisor session-days). INFERENCE: the transcript store keeps about 15 days (`design.md`, Success criteria), so on
2026-12-10 the first days of A (from 2026-11-22) are partly pruned and the recomputed A is not a clean baseline. The
stored A taken on 2026-11-29 is the baseline that the criteria use; the recomputed A is shown only to show that the
verdict does not depend on which one is taken.

The stored A has no `short` field (task 7.1 saved it before the field was read); the short-agent share of A is the
4.1 % of `proposal.md`, with 3.99 % on the recomputed A.

## Window B: 2026-11-30 00:00 to 2026-12-07 00:00 local time (CET)

Seven full local days after the install of 2026-11-29. `active_session_days` is 47, at least 20, so B is not extended
to 14 days.

`usage-watch --now 2026-12-06T23:00:00Z agents --days 7 --json` (window start 2026-11-29T23:00:00Z):

```json
{
  "active_session_days": 47,
  "nonpanel": 732,
  "panel_members": 57,
  "relaunch": 32,
  "relaunch_unknown": 0,
  "relaunch_share": 0.0437,
  "short": 17,
  "short_share": 0.0232,
  "launches_per_session_day": 15.5745,
  "first_call_share": 0.0676,
  "first_call_units": 196.2348,
  "first_call_ctx_median": 104972,
  "sessions_with_subagents": 16,
  "subagents": 789,
  "advisor": {
    "calls": 284,
    "cap": 8,
    "over_cap": 12,
    "per_session_day": 5.7959,
    "session_days": 49
  }
}
```

### Verdict per criterion

Pass when SC1 to SC3 hold against A (`design.md`); SC4 is reported against A and A-post.

| # | Metric | A stored | A recomputed | A-post | B | Pass threshold (A stored) | Verdict |
|---|--------|---------:|-------------:|-------:|--:|--------------------------:|---------|
| SC1 | Re-launch share of non-panel launches | 5.06 % | 5.32 % | 5.13 % | 4.37 % | at most 2.53 % | FAIL |
| SC2 | Short-agent share of non-panel launches | 4.1 % (`proposal.md`) | 3.99 % | 6.84 % | 2.32 % | at most 2.05 % | FAIL |
| SC3 | Non-panel launches per active session-day | 10.42 | 12.19 | 7.80 | 15.57 | at most 9.38 | FAIL |
| SC4 | Advisor session-days above the cap | 21 of 68 (30.9 %) | 12 of 47 (25.5 %) | 2 of 17 (11.8 %) | 12 of 49 (24.5 %) | at most 15.4 % (A-post: 5.9 %) | FAIL |

- SC1: B is below A (4.37 % against 5.06 %) but far from half of it. Against the recomputed A the limit is 2.66 %:
  fail.
- SC2: B is 2.32 % against a limit of 2.05 % (1.99 % with the recomputed A): fail by a small margin. Against A-post
  alone the limit would be 3.42 % and B would pass, but A-post is a 1.7-day window that the design does not use for
  SC2.
- SC3: launches per session-day went up by half (15.57 against 10.42), not down. Against the recomputed A the limit is
  10.97: fail.
- SC4: 24.5 % in B against 30.9 % in A: a drop of a fifth, not of a half. Against A-post the limit is 5.9 %: fail, so
  the model change of 2026-11-28 does not explain a pass here. Against the recomputed A the limit is 12.8 %: fail.

All four criteria fail against the stored A and against the recomputed A.

### `--project` figures of the three projects with most launches in B

Projects ranked by non-panel launches in B (names are in the private notes only). Same command with `--project`.

| Project | Non-panel launches | Share of B | Active session-days | Launches per session-day | Re-launch share | Short share | Advisor session-days above the cap |
|---------|-------------------:|-----------:|--------------------:|-------------------------:|----------------:|------------:|------------------------------------:|
| project 1 | 240 | 32.8 % | 8 | 30.00 | 3.75 % | 3.33 % | 4 of 14 |
| project 2 | 214 | 29.2 % | 13 | 16.46 | 4.21 % | 2.80 % | 3 of 12 |
| project 3 | 88 | 12.0 % | 6 | 14.67 | 1.14 % | 1.14 % | 2 of 6 |

The three hold 74 % of the non-panel launches of B (542 of 732). Project 3 is a working session without a project of its
own, not a supervised project. The hypothesis of `design.md` (most of the drop comes from the supervisors) cannot be
tested, because there is no drop: the launches per session-day grew, and the concentration of baseline A (the 5
sessions with most launches made 78 % of them) is still there.

Alongside, `usage-watch list` shows 7 `subagent-churn` findings, all in state `minor` (checked 2026-12-10). Whether the
supervisors acted on them is not recorded in the store.

## Check of 7.2

The figures above are the output of the commands quoted, run on 2026-12-10 on the installed store.
