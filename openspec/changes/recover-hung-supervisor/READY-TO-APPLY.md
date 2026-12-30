# READY TO APPLY — recover-hung-supervisor

> **Date:** 2026-12-30

Verdict: **NOT READY** until G-35 is read

The seventh review found the parts written again after task 0.3 sound, but for one gap, G-35 (`GAPS.md`). The author has corrected it in the text.
Only the reviewer can give the verdict back.

**No code yet.** Phase 3 starts when whoever coordinates says so.

## Order of work

| # | What | Tasks |
|---|------|-------|
| 1 | Done: what the event carries. Left: what has not been seen yet, with the passive logger, and a program that resumes a conversation from the CLI, before the hook is written | 0.3, 0.4, 0.5 |
| 2 | First delivery: failing tests, then rules, facts, record and texts, then the pieces that touch what exists | 1.1–1.6, 2.1–2.5, 3.1–3.6 |
| 3 | The probe on the machine. Until it passes, the mode stays in `look` | 6.2a |
| 4 | First delivery in `look`, then a hung supervisor provoked in a throwaway project | 6.2 |
| 5 | What a turn without the application does with hooks and helpers, before task 5.4 | 6.1 |
| 6 | Second delivery: failing tests, then code | 4.1, 5.1–5.7 |
| 7 | Its proof, and an agreed restart of the machine | 6.3, 6.4 |
| 8 | Suite in the cloud and check against `VERIFY.md`, for each delivery | 7.1, 7.2 |

**What it can do today:** only tell the owner. A stop needs the ways that any supervisor has proven on the machine (D12.15).

## What has to be integrated before

| Before | Change | Why |
|--------|--------|-----|
| the first delivery | `supervision-inventory` | it finds the hung supervisor; without its row there is nothing to act on |
| the second delivery | `order-ledger` | it says if there is an order that somebody can move; without its file the relief does nothing |
| the second delivery | the host of the lock written again on resume and heartbeat | already in `main`, `c8a744f0` |

`c8a744f0` is in this branch, and what the design says of the files it changes was read again (A24, A25, D5, D9, D20, D21). `supervision-inventory`
and `order-ledger` are not in `main`.

## Declared limits of the hold

- **D12.12** A machine so loaded that a line of shell does not end in 120 seconds lets the prompt go on.
- **D12.13** The hook has only the text: some texts of the owner cannot be told from a notice and are blocked while the supervisor is held and cold. A
  word before them, or `recover --release`, and they get in.
- **D12.14** A supervisor already held when the application or the CLI is updated is covered only by what is seen afterwards, when the turn has been
  paid.
- **D12.15** He is only told, and nobody recovers: today, on the whole machine; once the common ways are proven, only for a supervisor with a wake of
  its own pending.
- **D12.16** An automatic text of plain words that nobody had seen, or a list of what was scheduled that cannot be read, wakes a cold supervisor once
  without his yes. It is found afterwards and stops every other attempt.

The rest of D12 stays in force.

## For the owner, in his final batch

- **D12.16, to be shown to him.** The application can wake a stopped supervisor with a text of its own that nobody had seen before and that looks like
  one of his. Then its whole conversation is read again without his yes, once. He is told what it cost, and nothing else is stopped until that text is
  known. It cannot be prevented without also blocking what he types. Today nothing blocks at that point, so it is no worse than now. By default:
  accepted, and the recovery stays as designed. The other choice: the recovery only tells him and never stops a supervisor.

## The two notes of the sixth review, now

- **A failed comparison** no longer needs a second failure to let a wake of plain words in: it is part of D12.16.
- **His text with an origin that is not `human`** cannot be blocked for that: the event has no origin.
