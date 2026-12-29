# Evidence — what a big context costs at a wake

Two measurements taken on one machine on 2026-12-05 before this change was written. No project, session or account is
named; the figures are what the defaults of `design.md` D4 are calibrated against. Prices are the machine's configured
weights for the usage module (same currency units throughout), not verified list prices.

## M1 — A supervisor right after a compaction (FACT, one session)

Read from the session's own context breakdown, right after a compaction, on a supervisor alive for eight days.

| Part | Tokens |
|---|---:|
| Conversation (compaction summary plus every skill it ever invoked, re-attached in full) | ~76 000 |
| Fixed base any fresh session also pays | ~90 000 |
| — instruction files | 35 500 |
| — built-in tools | 16 000 |
| — MCP tools | 15 000 |
| — system prompt | 11 700 |
| — skills list | 10 000 |
| **Total right after the compaction** | **~165 000** |

With the compaction window at 320 000 the session grows to about 288 000 before compacting again, so it oscillates between
about 165 000 and 288 000 for as long as it lives. A fresh context of the same session would start at the fixed base plus
what the pick-up loads (skill core, one phase reference, the baton, the state sections of the registry).

## M2 — The 40 minutes after the last account rotation (FACT, usage module, deduplicated call records)

- 36 sessions produced responses in the window. Their 36 first responses rewrote **5.31 M tokens** of existing context
  into an empty prompt cache: **23 %** of everything spent in the window.
- 22 of the 36 had been idle for 7 hours or more, so their cache would have been cold for any wake: the cost belongs to
  waking a big context. The rotation made all of them happen within the same ten minutes.
- Price of one wake = context × cache-write rate. Per 100 000 tokens of context: 0.40 on the default model, 0.80 on the
  mid model, 1.60 on the top model.
- Contexts at wake: 91 000 to 275 000. The largest single wake was 275 000 tokens on the top model (4.41 units).
- One point of the 5-hour plan window is about 5.8 units. That single wake is about three quarters of a point; a
  100 000-token wake on the default model is 0.07 of a point.
- **Helper sessions are the purest case.** Seven questions and closing sessions were woken only to receive a notice, with
  1 to 3 responses each. 98 % of their cost was the cold rewrite of 135 000 to 293 000 tokens of old conversation they
  did not need for that turn.
- Supervisors after the wake re-read 150 000 to 290 000 tokens of context on every call. Cache reads were 31 % of the
  window, cache writes 46 %.
- Earlier rotations: 10 to 16 points of the window in the 40 minutes after one is typical; two of the last seven reached
  25 to 31.

## M3 — What a fresh context carries after a real clear (FACT, 64 recycles)

Read on 2026-12-29 from the transcripts that follow a recycle's clear on the same machine: the `usage` of the first
assistant record (input, cache write and cache read together), which includes the message that woke the session.

| Role | Recycles | First call, median | Range |
|---|---:|---:|---:|
| Supervisor | 24 | 134 073 | 116 307–142 735 |
| Questions session | 15 | 128 986 | 117 431–163 957 |
| Closing session | 25 | 134 134 | 114 518–136 593 |
| **All** | **64** | **133 968** | **114 518–163 957** |

- None of the 64 had a skill re-attached before it invoked one.
- Loading the supervision skill once adds a median 7 867 tokens (9 calls where it could be isolated, 7 626–8 119: growth
  between the calls around the load, minus the output of the first).
- Of the three sessions that had at least two skills before the clear and loaded one of them again, two loaded fewer than
  before; nothing brought the others back.
- The fixed base of task 0.5's probe (about 96 800) no longer holds: see D16, which these figures agree with.

## Ruled out by the same numbers

- **Staggering the wakes.** The cost is the same whenever the wake happens.
- **Shortening the wake texts.** Below 1 % of the cost.
- **Lowering the compaction window.** The developer raised it on purpose, because the lower value compacted every three
  minutes. Recycling must work with the window as it is (`design.md` D11).

## What the numbers mean for the design (INFERENCE)

- The saving of one recycle is `(context at the next wake − fresh context) × write rate`, once, plus
  `(context − fresh context) × read rate` on every later call until the old context would have been compacted again.
- The saving exists only when the next wake would be cold anyway. A wake inside the cache lifetime reads the old context
  at the read rate, which is cheaper than writing a fresh context at the write rate. Hence the main trigger is a
  **foreseeable cold wake** (`design.md` D3), not a number of compactions.
- Helper sessions carry almost no state worth keeping, so they are the first and simplest case (`design.md` D6).
