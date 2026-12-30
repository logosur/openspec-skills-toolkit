# READY TO APPLY — bound-background-work

> **Date:** 2026-12-30

## Verdict

**READY TO APPLY.** The specification covers every requirement of the brief or declares where it is weaker, and the tests
that must fail first exist and fail. Its only reader so far is its author: another agent checks the result before it is
accepted.

## Gates

| Gate | Result |
|------|--------|
| `openspec validate bound-background-work --strict` | valid |
| `GAPS.md` | 14 found, 0 pending, 7 weaker points declared |
| Failing tests before the code | replays 11 of 11; matrix 9 of 9 groups |
| Product code already written | none |
| `python3 scripts/privacy-check.py` | 0 findings |

## Order

1. The individual cases (`tasks.md`, 2) and their commit.
2. Groups 3 to 9, each until its tests are green.
3. `VERIFY.md`, with what is not proven.

## Not included

The full suite, integration, installation, the prose of the skill and the rules, and the observation of real sessions:
whoever integrates.
