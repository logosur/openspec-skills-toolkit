# What the supervisors' wakes cost, and what a fixed rule would save: second record (task 6.5)

Run of `evidence/simulate.py` on 2026-11-29, on one developer machine, over the transcripts of every session that armed a supervisor watcher, on a window that starts after the watcher's back-off and after task 6.4 (the watcher's journal and the "no turn" rule). Supervisors are labelled S1 to S7 as the simulator prints them; the labels belong to this run and do not match those of `what-if.md`. Nothing here names a project, a session or a person. The cache weights are those of `cache-weights.md`: fresh input 1, cache read 0.02, cache write 1, output 1 (range: cache read 0 to 0.05, output 0 to 3).

## In short

| | Second record |
|---|---|
| Bounds (UTC), pinned | 2026-11-27 08:00 to 2026-11-29 15:16 (55.3 h of wall time) |
| Supervisor transcripts, hours observed | 7, 379.5 h |
| Wakes | 520 |
| Hard (guard / event / watcher stopped) | 271 (66 / 200 / 5) |
| Soft and classified (idle to busy / timeout) | 186 (9 / 177) |
| Unclassified (no turn / compaction in the turn / no output / turn not ended) | 63 (50 / 7 / 5 / 1) |
| Unclassified share of soft plus unclassified | 25.3 % (63 of 249) |
| Of which "no turn" alone | 20.1 % (50 of 249) |
| Unclassified share without the "no turn" wakes | 6.5 % (13 of 199) |
| Soft wakes where the supervisor turned out to be needed | 10, that is 5.38 per 100 |
| Wakes the fixed rule would have slept, at most | 172 (9 idle to busy, 163 timeout) |
| Needed wakes it would have slept, at most | 10, that is 5.81 per 100 slept |
| Its saving, raw tokens, at most | 200.7 M, 9.64 % of the flow |
| Its saving, central weights, at most | 3.91 % of the flow |
| Its saving, range of the weights | 1.13 % to 5.75 % of the flow |
| Row of the D15 table, as the simulator applies it | **1, open: too little data** |

- **The row is 1, because of the unclassified share, and the share cannot come down to one in ten as the threshold is written.** The wakes that started no turn alone are 50 of 249, one in five. Everything else that is unclassified is 13 wakes, 6.5 %. The share threshold of row 1 (at most one soft wake in ten unclassified) therefore cannot be met as written, and the developer sets that threshold.
- **The other half of row 1 is met.** The window holds 186 classified soft wakes, where 100 were asked for, and the journal and the "no turn" rule did what task 6.4 set out to do: wakes with no output at all fell from 89 of 941 (first record, seven days) to 5 of 520.
- **What the figures show whatever threshold is set:**
  - The fixed rule is **not safe** by the threshold of D15 (at most 1 needed wake in 100): it would have slept 10 needed wakes of 172, 5.81 per 100 slept. If every one of the 50 "no turn" wakes were counted as soft and not needed, the rate would still be 10 in 236, 4.2 per 100. So row 3, "the rule is enough", does not come out of this window.
  - The saving of the rule, an upper bound, **is under the 5 % line at the central weights (3.91 %)**, and was above it in the first record (5.64 %). It is above it only at the upper end of the range (cache reads 0.05 with output at 3: 5.75 %) or raw (9.64 %, a basis the weights show to be wrong by a factor of about 30 for one wake). So whether row 2, "too small", applies depends on the weights, as `design.md` D15 already said, and now the central weights fall on the "too small" side.
  - The soft wakes are concentrated: one supervisor holds 126 of the 172 wakes the rule would have slept, and 53 of the 63 unclassified wakes.

## The fixed rule's saving under each weighting

Each line is a run of the simulator with `--weights` (the raw line is the run without weights). Weights are `fresh, cache read, cache write, output`.

| Weights | Saving ÷ flow | One slept wake, in cache-write tokens |
|---|---|---|
| Raw: every token 1 | 9.64 % | 1,166,800 |
| Cache read free, output 0: `1, 0, 1, 0` | 1.13 % | 5,961 |
| **Central: `1, 0.02, 1, 1`** | **3.91 %** | **31,119** |
| Upper end of the range: `1, 0.05, 1, 3` | 5.75 % | 69,847 |
| Outer sensitivity: `1, 0.15, 1, 3` | 7.84 % | 185,733 |
| API prices: `1, 0.1, 1.25, 5` | 6.67 % | 133,239 |

These are upper bounds of the rule's saving: three of the five bounds of D8 are not in the history. The last column is the saving divided by the 172 wakes the rule would have slept (raw tokens in the first line).

## The row of D15, read both ways

The simulator applies D15 as written. The second reading leaves the "no turn" wakes out of the share, on the ground that a wake that started no turn cost nothing. It is a reading, not a decision.

| Reading | Unclassified share | Classified soft wakes | Row |
|---|---|---|---|
| As written (the "no turn" wakes are unclassified) | 63 of 249, 25.3 % | 186 | **1** |
| The "no turn" wakes left out of the share | 13 of 199, 6.5 % | 186 | Row 1 clears. Needed 5.38 per 100 (above 1), so row 3 does not apply. Saving 3.91 % at the central weights (under 5 %) gives **row 2**. At the upper end of the range (5.75 %) or raw (9.64 %) it would be **row 4** |

## The baseline task 7.4 will be compared with

This window is the watcher as it runs today (back-off, journal, "no turn" rule), and it is long enough: 186 classified soft wakes over 379.5 supervisor-hours. It replaces the thin baseline of `what-if.md`.

| Per supervisor-hour observed | This window (baseline) | Window B of the first record (for reference) |
|---|---|---|
| Wakes | 1.37 | 1.57 |
| Soft wakes, classified | 0.49 | 0.63 |
| Main-model tokens, raw | 5.49 M | 8.78 M |
| Main-model tokens, central weights, in cache-write tokens | 0.360 M | 0.387 M |
| Share of the flow spent in soft wakes, raw / central | 10.4 % / 4.2 % | 12.0 % / 6.8 % |

"Hours observed" runs from the first to the last record of each supervisor transcript inside the window, so it counts idle stretches. A soft wake of this window costs about 1.2 M raw tokens, nearly all of them from the cache, and about 31,000 cache-write tokens at the central weights (the first record's seven days gave about 1.4 M and 42,000).

## Limits

- "Needed" is read from what the supervisor did in the turn the wake started. A wake where it should have acted and did not counts as not needed; a wake where it acted on something that could have waited counts as needed. The rule bounds a sleep to four in a row and two hours, so a "needed" wake it sleeps is delayed, not lost; the report does not measure what a delay costs.
- Commands hidden inside quotes, scripts or wrappers are not seen by the detection of version-control writes and deploys.
- The rule's two figures are upper bounds, as said.
- The usage of a turn is the sum of its main-model messages; subagents and advisor sub-calls are not in it.
- Only 3 of the 520 wakes had their events read from the watcher's journal; the others were read from the transcript or from the temporary output file, which still existed for this window. The journal's value shows when a later run needs wakes whose temporary files are gone.
- The 50 "no turn" wakes are soft by their events; what the supervisor did for them cannot be told apart, so they count in no rate. Whether a different treatment would move the rate of needed wakes is not known; the bound above (10 in 236) assumes none was needed.
- The central weights decide the row (D15, G-101). The range of the weights moves the saving from 1.1 % to 5.8 %, which crosses the 5 % line.
- One machine, a little over two days. The window has a different mix of supervisors from the first record's.

## Reproduce

```
python3 evidence/simulate.py --since 2026-11-27T08:00:00Z --until 2026-11-29T15:16:00Z
python3 evidence/simulate.py --since 2026-11-27T08:00:00Z --until 2026-11-29T15:16:00Z --weights 1,0.02,1,1
python3 evidence/simulate.py --since 2026-11-27T08:00:00Z --until 2026-11-29T15:16:00Z --weights 1,0,1,0
python3 evidence/simulate.py --since 2026-11-27T08:00:00Z --until 2026-11-29T15:16:00Z --weights 1,0.05,1,3
python3 -m unittest evidence/test_simulate.py
```

A later run of the same window gives the same wakes only while the temporary output files of that boot still exist or the journal covers them.

---

## Appendix 1: the simulator's report at the central weights

### Supervisor wake simulation

The figures of rule B are UPPER BOUNDS: the deadline, the time the periodic report falls due and "something waits for the supervisor" are not in the history, so the saving can only be smaller and the needed wakes it would have slept can only be fewer.

#### Window

- Requested: since 2026-11-27T08:00:00, until 2026-11-29T15:16:00 (UTC).
- Observed records: 2026-11-27T08:00:16Z to 2026-11-29T15:15:54Z.
- Supervisor transcripts: 7, 379.48 hours observed in total.

| Supervisor | Hours observed | Wakes | Hard | Soft idle to busy | Soft timeout | Unclassified | Slept by rule B |
|---|---|---|---|---|---|---|---|
| S1 | 53.18 | 94 | 72 | 8 | 12 | 2 | 20 |
| S2 | 55.16 | 231 | 39 | 0 | 139 | 53 | 126 |
| S3 | 55.24 | 57 | 42 | 1 | 10 | 4 | 10 |
| S4 | 54.84 | 71 | 53 | 0 | 15 | 3 | 15 |
| S5 | 55.26 | 23 | 22 | 0 | 0 | 1 | 0 |
| S6 | 53.47 | 23 | 23 | 0 | 0 | 0 | 0 |
| S7 | 52.33 | 21 | 20 | 0 | 1 | 0 | 1 |

#### Wakes by kind

Total wakes: 520.

| Kind | Wakes |
|---|---|
| hard | 271 |
| soft, idle to busy | 9 |
| soft, timeout | 177 |
| unclassified | 63 |

Events are read from the transcript, else from the temporary output file, else from the durable watcher journal. A soft wake that started no turn of its own is unclassified (reason "no turn").

Wakes whose events were read from the journal: 3.

Hard, by reason: guard 66, event 200, watcher stopped 5.

Unclassified, by reason: compaction in turn 7, no output 5, no turn 50, turn not ended 1. They are left out of every rate.

#### Soft wakes: needed or not

Classified soft wakes: 186. Needed: 10. Not needed: 176.

Criterion that fired among the needed wakes (a wake can fire several): message 8, session-control 0, git-write 4, deploy 2, panel 0, question 2.

#### Cost of the wakes and the flow

Tokens of the main-model messages of each wake turn. The flow is every message of the supervisor transcripts in the window.

| Kind | Fresh input | Cache read | Cache write | Output | Raw total | Weighted |
|---|---|---|---|---|---|---|
| hard | 3,658 | 364,594,620 | 8,045,569 | 730,999 | 373,374,846 | 16,072,118 |
| soft, idle to busy | 116 | 11,913,840 | 39,181 | 18,377 | 11,971,514 | 295,951 |
| soft, timeout | 1,824 | 202,508,026 | 1,012,721 | 339,577 | 203,862,148 | 5,404,283 |
| unclassified | 98 | 8,757,287 | 209,449 | 14,387 | 8,981,221 | 399,080 |
| turns that are not wakes | 15,088 | 1,398,056,786 | 81,444,170 | 5,157,015 | 1,484,673,059 | 114,577,409 |
| **flow** | 20,784 | 1,985,830,559 | 90,751,090 | 6,260,355 | 2,082,862,788 | 136,748,840 |

Weights (fresh, cache read, cache write, output): 1, 0.02, 1, 1.

#### Rule B: sleep every soft wake within the two bounds (upper bounds)

Bounds: at most 4 sleeps in a row and less than 2 hours since the first sleep of the stretch.

- Wakes it would have slept: 172 (9 idle to busy, 163 timeout).
- Saving, at most: 5,352,511 weighted tokens, 3.91 % of the flow (weighted basis).
- Needed wakes it would have slept, at most: 10 (5.81 per 100 slept). By criterion: message 8, session-control 0, git-write 4, deploy 2, panel 0, question 2.

#### Rates and decision

- Unclassified share: 25.3 % of classified soft plus unclassified wakes.
- Needed wakes: 5.38 per 100 classified soft wakes.

**Decision, row 1: open: too little data** (63 unclassified of 249, more than one in ten).

#### Calibration: tools in the not-needed soft turns

| Tool | Calls |
|---|---|
| Bash | 543 |
| mcp__*__wrap_up | 92 |
| mcp__*__update_plan | 65 |
| Write | 9 |
| Agent | 6 |
| mcp__*__list_events | 3 |
| ToolSearch | 1 |
| mcp__*__get_usage | 1 |
| SendUserFile | 1 |

---

## Appendix 2: the simulator's report, raw tokens

> WARNING: weights not set. Every token figure below is raw (fresh input, cache read, cache write and output each count as 1) and so is every share of the flow; cache tokens weigh differently on the usage limit.

### Supervisor wake simulation

The figures of rule B are UPPER BOUNDS: the deadline, the time the periodic report falls due and "something waits for the supervisor" are not in the history, so the saving can only be smaller and the needed wakes it would have slept can only be fewer.

#### Window

- Requested: since 2026-11-27T08:00:00, until 2026-11-29T15:16:00 (UTC).
- Observed records: 2026-11-27T08:00:16Z to 2026-11-29T15:15:54Z.
- Supervisor transcripts: 7, 379.48 hours observed in total.

| Supervisor | Hours observed | Wakes | Hard | Soft idle to busy | Soft timeout | Unclassified | Slept by rule B |
|---|---|---|---|---|---|---|---|
| S1 | 53.18 | 94 | 72 | 8 | 12 | 2 | 20 |
| S2 | 55.16 | 231 | 39 | 0 | 139 | 53 | 126 |
| S3 | 55.24 | 57 | 42 | 1 | 10 | 4 | 10 |
| S4 | 54.84 | 71 | 53 | 0 | 15 | 3 | 15 |
| S5 | 55.26 | 23 | 22 | 0 | 0 | 1 | 0 |
| S6 | 53.47 | 23 | 23 | 0 | 0 | 0 | 0 |
| S7 | 52.33 | 21 | 20 | 0 | 1 | 0 | 1 |

#### Wakes by kind

Total wakes: 520.

| Kind | Wakes |
|---|---|
| hard | 271 |
| soft, idle to busy | 9 |
| soft, timeout | 177 |
| unclassified | 63 |

Events are read from the transcript, else from the temporary output file, else from the durable watcher journal. A soft wake that started no turn of its own is unclassified (reason "no turn").

Wakes whose events were read from the journal: 3.

Hard, by reason: guard 66, event 200, watcher stopped 5.

Unclassified, by reason: compaction in turn 7, no output 5, no turn 50, turn not ended 1. They are left out of every rate.

#### Soft wakes: needed or not

Classified soft wakes: 186. Needed: 10. Not needed: 176.

Criterion that fired among the needed wakes (a wake can fire several): message 8, session-control 0, git-write 4, deploy 2, panel 0, question 2.

#### Cost of the wakes and the flow

Tokens of the main-model messages of each wake turn. The flow is every message of the supervisor transcripts in the window.

| Kind | Fresh input | Cache read | Cache write | Output | Raw total | Weighted |
|---|---|---|---|---|---|---|
| hard | 3,658 | 364,594,620 | 8,045,569 | 730,999 | 373,374,846 | weights not set |
| soft, idle to busy | 116 | 11,913,840 | 39,181 | 18,377 | 11,971,514 | weights not set |
| soft, timeout | 1,824 | 202,508,026 | 1,012,721 | 339,577 | 203,862,148 | weights not set |
| unclassified | 98 | 8,757,287 | 209,449 | 14,387 | 8,981,221 | weights not set |
| turns that are not wakes | 15,088 | 1,398,056,786 | 81,444,170 | 5,157,015 | 1,484,673,059 | weights not set |
| **flow** | 20,784 | 1,985,830,559 | 90,751,090 | 6,260,355 | 2,082,862,788 | weights not set |

#### Rule B: sleep every soft wake within the two bounds (upper bounds)

Bounds: at most 4 sleeps in a row and less than 2 hours since the first sleep of the stretch.

- Wakes it would have slept: 172 (9 idle to busy, 163 timeout).
- Saving, at most: 200,689,767 raw tokens, 9.64 % of the flow (raw basis).
- Needed wakes it would have slept, at most: 10 (5.81 per 100 slept). By criterion: message 8, session-control 0, git-write 4, deploy 2, panel 0, question 2.

#### Rates and decision

- Unclassified share: 25.3 % of classified soft plus unclassified wakes.
- Needed wakes: 5.38 per 100 classified soft wakes.

**Decision, row 1: open: too little data** (63 unclassified of 249, more than one in ten).

#### Calibration: tools in the not-needed soft turns

| Tool | Calls |
|---|---|
| Bash | 543 |
| mcp__*__wrap_up | 92 |
| mcp__*__update_plan | 65 |
| Write | 9 |
| Agent | 6 |
| mcp__*__list_events | 3 |
| ToolSearch | 1 |
| mcp__*__get_usage | 1 |
| SendUserFile | 1 |
