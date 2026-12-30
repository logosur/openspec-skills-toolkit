# READY TO APPLY — quiet-automatic-turns

Verdict: **READY TO APPLY**

> **Date:** 2026-12-30. The spec was reviewed by its author only; the independent check comes with the result (task 6).

## Order

1. Failing tests, their output saved, in a commit of their own.
2. Library, hook and command; then the wiring; then the texts of design D8.
3. Coverage, injected faults, existing tests of the files touched.
4. Independent check against the order. Publication and installation are not the author's.

## Rollback

Revert the commit and install: the hook, its registration and the texts go together. The state in
`~/.claude/state/quiet-turns/` can be deleted at any time.
