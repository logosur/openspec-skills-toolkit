# READY TO APPLY — quiet-automatic-turns

Verdict: **READY TO APPLY**

> **Date:** 2026-12-30. It says that the spec can be implemented, not that anything is accepted. An independent reader found
> what `GAPS.md` lists from G-18 on; the author closed those rows and **the reader has not confirmed it yet** (`NEXT.md`). The
> result has its own independent check, task 16.

## Order

1. Failing tests, their output saved, in a commit of their own.
2. Tasks 6 to 10, the turns; 11 and 12, the desktop; 13 and 14, the report and the texts.
3. Coverage, injected faults, existing tests of the files touched.
4. Independent check against the order. Publication and installation are not the author's.

## Depends on

- `order-ledger`, field `orders[].results`. Until it is there a claim is shown as unproven, and from 2027-01-31 it is a breach.
- The owner of `task-review` and of the modules of design D8, for the texts handed over.

## Rollback

`projects: []` and `notices: false` in the configuration stop the hook and the desktop part without a new version. Reverting the
commit and installing removes the rest. The state in `~/.claude/state/quiet-turns/` and `~/.claude/state/desktop-notices/` can be
deleted at any time.
