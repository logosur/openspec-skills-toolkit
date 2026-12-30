# READY TO APPLY — recover-hung-supervisor

> **Date:** 2026-12-30

Verdict: **READY** for the specification

Given by the sixth review of an independent reviewer, over `35cb80a7`: `gaps_pending: 0` in `GAPS.md`. It says that the text is ready, not that the
recovery works: no product code exists, and nothing in `VERIFY.md` has been run.

**No code yet.** Phase 3 starts when whoever coordinates sends the result of task 0.3.

## Order of work

| # | What | Tasks |
|---|------|-------|
| 1 | What the real event of `UserPromptSubmit` carries. Another agent does it, on a throwaway session | 0.3 |
| 2 | First delivery: failing tests, then rules, facts, record and texts, then the pieces that touch what exists | 1.1–1.6, 2.1–2.5, 3.1–3.6 |
| 3 | The probe on the machine. Until it passes, the mode stays in `look` | 6.2a |
| 4 | First delivery in `look`, then a hung supervisor provoked in a throwaway project | 6.2 |
| 5 | What a turn without the application does with hooks and helpers, before task 5.4 | 6.1 |
| 6 | Second delivery: failing tests, then code | 4.1, 5.1–5.7 |
| 7 | Its proof, and an agreed restart of the machine | 6.3, 6.4 |
| 8 | Suite in the cloud and check against `VERIFY.md`, for each delivery | 7.1, 7.2 |

**If the event of 0.3 names no origin,** the probe cannot pass and nothing would ever be stopped (D12.15). Then it comes back to the design before any code.

## What has to be integrated before

| Before | Change | Why |
|--------|--------|-----|
| the first delivery | `supervision-inventory` | it finds the hung supervisor; without its row there is nothing to act on |
| the second delivery | `order-ledger` | it says if there is an order that somebody can move; without its file the relief does nothing |
| the second delivery | the host of the lock written again on resume and heartbeat | already in `main`, `c8a744f0` |

This branch started before `c8a744f0`, which also changes files that this change reads or touches. `main` comes in before phase 3, and what the design says of
those files is read again.

## Declared limits of the hold

- **D12.12** A machine so loaded that a line of shell does not end in 120 seconds lets the prompt go on.
- **D12.13** Without an origin, some texts of the owner cannot be told from a notice and are blocked while the supervisor is held and cold. A word before them, and they pass.
- **D12.14** A supervisor already held when the application or the CLI is updated is covered only by what is seen afterwards, when the turn has been paid.
- **D12.15** If the real event has no origin, the recovery stays in `look`: the owner is told and nobody recovers.

The rest of D12 stays in force.

## Notes of the reviewer, not counted as gaps

- **Two failures together.** If the shell part cannot compare with what the session scheduled, and the origin has also been lost after a probe that required it, a wake of plain
  words passes. `unasked` sees it afterwards.
- **His text with an origin that is not `human`,** after an update. It is blocked, and a word before it does not help. Only `recover --release` does.
