# VERIFY — mail-gate-names-usage-status

## Verdict (before apply)

**READY TO APPLY.** Every requirement has a scenario and a task with its own check.

| Requirement | Tasks |
|---|---|
| Prefixed send names of a connector are denied | 1.1, 1.2 |
| The prefixed rule keeps every existing exemption | 1.3 |
| The reach of the prefixed rule is pinned by tests | 1.4, 1.5 |
| collect keeps an aggregate of the stored calls | 2.1, 2.2, 2.3 |
| status reads the aggregate and recomputes nothing | 2.4, 2.5, 2.6 |
| status says when its figures are missing | 2.4 |
| status says when its figures are old | 2.4 |
| The page does not depend on the aggregate file | 2.4 |

## Checked in this phase

- Current behaviour read from the hook, its config, `usage_watch/` and the two test files.
- The D1 pattern run over synthetic names only (D2).
- `openspec validate mail-gate-names-usage-status --strict`.

## Not checked

- No product code or test was written or run. No real state directory, transcript or configuration was read.
