# READY TO APPLY — supervised-session-roles

## Verdict

**READY TO APPLY** (2026-12-29). Specification complete and reviewed once by an independent agent.
Groups 0 to 8 were implemented on 2026-12-30 (`VERIFY.md`); group 9 is open.

## Gates

| Gate | Result |
|------|--------|
| `openspec validate supervised-session-roles --strict` | valid |
| `GAPS.md` | 18 found, 0 pending |
| Every requirement has a proof and a task | SR1 to SR27, `VERIFY.md` |
| Acceptance scenarios | six, each with its test (`VERIFY.md`) |
| `python3 scripts/privacy-check.py` | 0 findings |

## Before writing code

- Group 0 of `tasks.md` first: three probes may change D4, D9 and D11.
- Task 8.5 (the flow writes `VERIFY.md`) ships with the control, never after it.
- The seven choices that no source settles are at the end of `design.md`. None blocks the start.

## Not included

Integration, installation, the private copies of the machine and the reload of open sessions: group 9, by whoever
integrates.
