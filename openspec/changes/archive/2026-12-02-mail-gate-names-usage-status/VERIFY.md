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

## Independent confirmation (after apply)

Run locally, one at a time, on synthetic data. All passed: `test_mail_send_gate`, `test_usage_watch`,
`test_installer`, `validate-toolkit.py`, `test_validate_toolkit.py`, `openspec validate --strict`,
`examples/override-full/try.sh` and `privacy-check.py --require-private`.
`try.sh` ran before the last edit, which only changed the hook's docstring, one test name list and these texts.

- No send name that the rule of the spec covers was found passing. The hyphenated form was declared (G-10).
- `status`: no record file opened and no process started; the aggregate is written through a temporary file and a
  rename; a missing or damaged one gives `null` figures, an old one is marked `stale`.
- The merge of `origin/main` keeps both sides of `README.md`.
- Not checked: the full suite (CI runs it), an installed override, and real usage data.

