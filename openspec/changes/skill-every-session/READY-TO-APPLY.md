# READY TO APPLY — skill-every-session

> **Date:** 2026-12-30

Verdict: **READY TO APPLY**

It is permanent and does not wait for `message-triage`: it reads nothing of it, and nothing of it switches this off (SE4).

## Gates

| Gate | Result |
|------|--------|
| `openspec validate skill-every-session --strict` | valid |
| `GAPS.md`, by an independent agent, on commit c851fc2f | 0 pending. Its notes were taken into the text afterwards |
| Every requirement has a proof and a task | SE1 to SE5: `VERIFY.md`, `tasks.md` |
| `python3 scripts/privacy-check.py` | 0 findings |

## Before writing code

- Task 1 first: whether the app takes the matcher. If it does not, the matcher is every tool, and the requirements stay the same.
- Two existing tests change with SE1 (task 2). They keep their assertions; none is loosened.
- `order-ledger` also touches that hook. Whoever lands second rebases.
- The 24 hours are a value of the author, not of the owner.

## Rollback

`skill_without_lock: false` turns off SE2. For the rest, revert the commit: the list of before comes back.

## Not included

Integration, installation and task 8, the check over a day of real transcripts: whoever integrates.
