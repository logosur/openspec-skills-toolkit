# READY TO APPLY — recover-hung-supervisor

> **Date:** 2026-12-30

Verdict: **READY TO APPLY**, after the independent judge has read it and whoever coordinates gives the go-ahead. No product code exists.

- `openspec validate recover-hung-supervisor --strict` passes and `openspec status` is complete.
- `GAPS.md`: 26 found by an independent reader, 26 closed in the text by the author, 0 pending. There was no second review: the corrections are the
  first thing for the judge to read.
- `## Reuse` in `design.md` has the search of each common piece.
- `VERIFY.md`: every requirement has its proof, all pending.

## What the judge should look at first

1. D20: a `wait` of the gate of costs does not prevent the stop of a hung supervisor; the message obeys it afterwards.
2. D20, `relief.on_wait`: as shipped, and if the owner keeps his rule on costs, the relief does nothing for large conversations.
3. D6, the clock: before minute 60 it is certain that the owner knows, and only usual that it is recovered.
4. D7 and D14: three attempts a day and not one; the same session and not a successor. The reasons are there.
5. D9: `stop_session` enters the matcher of a hook. Every change to a hook refuses more, never less (P3).

## Not proven, and needed before turning it on

- That `stop_session` asks nobody when the waking task calls it (A10): task 6.2.
- What a turn of `claude -p` does with the hooks and helpers of a supervisor (B8): task 6.1, before 5.4.

## Order of integration

`supervision-inventory` before the first delivery; `order-ledger` and the change that makes `beat` write the machine of the lock before the second.

**Stop.** The next step is task 1.1, failing tests first, in a new message.
