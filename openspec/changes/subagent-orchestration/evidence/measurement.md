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

## Window B

Pending (task 7.2): the seven full local days after the install.
