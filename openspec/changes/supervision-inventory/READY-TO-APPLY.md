# READY TO APPLY — supervision-inventory

> **Date:** 2026-12-30

Verdict: **READY TO APPLY**

Said by its author. An independent reader judges the specification against the orders before the code is written.

| Gate | Result |
|------|--------|
| `openspec validate supervision-inventory --strict` | valid |
| `GAPS.md` | 18 found, 0 pending; 11 weaker points declared in design D12 |
| Product code already written | none |
| `python3 scripts/privacy-check.py` | 0 findings |

## Order

1. Failing tests (`tasks.md`, 2) and their commit.
2. Step 1, groups 3 to 6: the list, in shadow.
3. Step 2, groups 7 and 8: one signal that climbs, still in shadow.
4. `VERIFY.md`, with what is not proven.

## Not included

The full suite, integration, installation, the 48 hours in shadow and the decision to tell: whoever integrates. The three
changes of design D13.
