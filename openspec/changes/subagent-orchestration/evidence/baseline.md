# Baseline — subagent orchestration (window A)

Aggregated figures only: no session ids, paths, project names or people. Read-only pass over the local transcripts of
one machine (main transcripts and `subagents/*.jsonl` with their `.meta.json`), plus the advisor records of the
installed `usage-watch` store. Units are the machine's list-price units, as `usage-watch` weighs them.

- **Window A:** 2026-11-22T17:05:24Z to 2026-11-29T17:05:24Z (7 days).
- **Method:** each model response counted once by message id; a subagent belongs to A when its first prompt is inside
  the window; "panel" means a description matching `^Panel` (case-insensitive); tool calls are `tool_use` blocks; the
  prompt used for similarity is the first 2,000 characters of the agent's first user line, as `usage-watch` stores it.
- **Status:** these numbers come from a one-off reading of the transcripts. Task 7.1 recomputes A with
  `usage-watch agents`, and that output is the reference for the success criteria. Small differences are expected:
  `usage-watch` counts tool signatures rather than unique `tool_use` ids, and it tokenises words with `\w{3,}`.

## Volume and concentration

| Figure | Value |
|--------|------:|
| Subagents launched | 699 |
| of them decision-panel members | 112 (37 panels: 35 of 3 members, 1 of 1, 1 of 6) |
| Non-panel subagents | 587 |
| Sessions that launched subagents | 22 |
| Projects that launched subagents | 9 |
| Launches per launching session: median / p90 / max | 11 / 128 / 165 |
| Active session-days (session × local day with a non-panel launch) | 59 |
| Non-panel launches per active session-day | 9.95 |
| Launches per active session-day: median / p75 / p90 / max | 6 / 14 / 28 / 42 |
| Share of launches made by the 5 sessions with most launches | 78.3 % |
| Share of subagent cost spent by those 5 sessions | 85.7 % |

Of the 5 sessions with most launches, four are project supervisors (FACT: their transcripts are driven by the
supervision skill) and the fifth is a long working session that delegates to subagents. The four supervisors alone made
505 of the 699 launches (72 %).

Launches per local day: 20, 65, 55, 39, 82, 275, 108, 55 (the last day is partial). The peak day alone holds 39 % of the
window.

## Cost

| Figure | Units | Share |
|--------|------:|------:|
| Main sessions | 3,489 | 47.7 % |
| Subagents | 2,899 | 39.6 % |
| Advisor consultations | 927 | 12.7 % |
| Total | 7,315 | |

Subagent cost by model: Opus 1,734, Sonnet 1,103, Fable 63, others under 1. Non-panel Opus subagents: 162, of which 29
carried an escalation mark; none was unmarked after `agent-model-gate` was turned on (2026-11-28).

Cost per non-panel subagent: median 2.26 units (p25 0.99, p75 5.41, p90 12.27). Tool calls per subagent: median 45
(p25 15, p75 87).

## Fixed cost of a launch

| Figure | Value |
|--------|------:|
| Context of a subagent's first call: median / p10 / p90 | 95,818 / 84,340 / 106,432 tokens |
| Input-side cost of first calls, all subagents | 176.5 units (0.25 per launch, 6.1 % of subagent cost) |
| Subagents that edited files | 300 (51 % of non-panel) |
| Share of an editing agent's cost spent before its first edit | 29.2 % |

## Packing signals

| Signal (definition) | Count | Share of non-panel | Units |
|---------------------|------:|-------------------:|------:|
| Short agent: 5 tool calls or fewer | 24 | 4.1 % | 4.8 |
| Lookup-style: short and a final answer of 4,000 characters or fewer | 23 | 3.9 % | 4.5 (70 % of it is the first call) |
| of them launched within 15 minutes of another lookup of the same session | 13 | | |
| Re-launch: same session, earlier non-panel agent started more than 5 min and at most 6 h before, word Jaccard of the prompts ≥ 0.6 | 28 | 4.8 % | 278.4 |
| Fan-out twin: as above but started within 5 min (templated parallel work) | 20 | 3.4 % | 69.6 |
| Same description re-launched | 3 | | |
| Task-sliced: description names a numbered task, section, batch or part, with another such agent in the same session within 3 h | 36 | 6.1 % | 265.5 |
| Read-only parallel batches (2 or more non-panel agents in one message, none editing) | 10 batches, 23 agents | | 52.4 (merging would save 2.1 of first-call input) |
| Small agent: under 0.5 units | 80 | 13.6 % | first call is 47 % of their cost |

Parallel launches per message: 409 messages with 1 launch, 50 with 2, 43 with 3, 6 with 4, 2 with 5.

Session-days that would fire `subagent-churn` (design D5) at threshold 3: 4 by re-launches, 3 by short agents.

Files read with `Read` by a subagent that its parent had already read before the launch: 2.6 %; already read by an
earlier sibling: 9.1 %. Most reading goes through the shell, so this figure covers only part of the reading.

## Follow-ups versus fresh launches

`SendMessage` follow-ups to an existing agent: 456 (and 452 messages to other sessions, not counted here). For 449 of
them the agent's next call was found:

| Gap since the agent's last call | Follow-ups | Context of the next call (median) | Cache written (median) | Input cost of that call (median / p90) |
|---------------------------------|-----------:|----------------------------------:|-----------------------:|---------------------------------------:|
| 5 min or less | 266 | 186,378 | 2,200 | 0.037 / 0.077 |
| over 5 min | 183 | 215,115 | 203,126 | 0.641 / 1.353 |
| over 1 h | 81 | 225,180 | 223,057 | 0.710 / 1.376 |

A fresh launch's first call costs 0.25 units, plus the re-orientation of an editing agent (29 % of its cost). So a
follow-up is clearly cheaper within the cache window. After it expires, the follow-up costs about 0.4 units more than a
fresh start, and that is roughly what a fresh agent would spend on orientation (INFERENCE: the two are of the same
order; which one wins depends on how much of the old context the next step needs).

## Advisor consultations

| Figure | Value |
|--------|------:|
| Consultations | 458 (404 to Fable, 54 to Opus) |
| Units | 927.3 (2.0 per consultation) |
| Context forwarded per consultation (median) | 203,043 tokens |
| Session-days with a consultation | 68 |
| Consultations per such session-day | 6.74 |
| Session-days above 8 (the machine's gate cap) / above 4 (the generic default) | 21 / 35 |
| Since 2026-11-28 (gate on, advisor moved to Opus): session-days, consultations, above 8 | 17, 97, 2 |

`agent-model-gate` was enabled during the window but never ran for the advisor: it keeps no per-session counter file and
its decision log holds only `Agent` entries (FACT). Its `PreToolUse` matcher does list `advisor`
(`global/settings/hooks.core.json`, and the same on the measured machine), so the cause is the host not calling
`PreToolUse` for this server-side tool (INFERENCE from those two facts).

## Post-2026-11-28 subset (for the comparison)

Non-panel launches 124 over 15 active session-days (8.27 per session-day); short agents 8 (6.5 %); re-launches 7 (5.6 %).
The model change of that day lowered units and the advisor count but not the packing shares.

## Store defect found while measuring

`usage-watch`'s store holds 3,190 subagents: 2,799 with a description and none with a first prompt. The turn-start test
used to capture it rejects lines marked `isSidechain`, and every line of a subagent transcript is one.
