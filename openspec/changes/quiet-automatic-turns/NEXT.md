# Next step — quiet-automatic-turns

Stopped on 2026-12-30 to leave the usage to other work. **Not accepted, nothing installed.** Delete this file when resumed work
has closed what it lists.

## State

- Specification: closed by its author after the independent review (G-18 to G-41). Not confirmed by that reader.
- Product code in the branch: only the first version (tasks 1 to 4). It does not follow the present spec: it still offers «one
  word», knows three exceptions, records a breach late and acts in every project.
- `test_quiet_turns.py`: the tests of tasks 6 to 9 are written against the present spec. They compile and have **not been run**.
  They fail by design until the code is written, so the branch cannot be integrated as it is.

## Exact next step

1. Independent recheck of G-18 to G-41 and of the three decisions, only against `GAPS.md`, `spec.md` and `design.md`.
2. Clarify in the spec: `repeated` does not apply to the text that answers him; an accepted order without `results`, together
   with an open one, is `unproven` and not `unaccepted` (QT7.5 before row 2 of the table of D10).
3. Finish task 5: `test_quiet_claims.py` (QT2.9, QT7), `test_desktop_notices.py` (QT8), `test_quiet_report.py` (QT9), and the new
   texts in `test_quiet_turns_texts.py`. Run them, save the red output, commit them alone.
4. Tasks 6 to 14, then coverage and injected faults.

## Decided for the code, not written yet

- `project_override.checkout_of` gives the main checkout, without running git.
- The Stop only records. The final text may reach the transcript late: read again for half a second at most.
- A turn that ends without text leaves no message: the time of the Stop closes it, or the next notice would get no order.
- `told.jsonl` needs two digests: the exact text, to compare with the ledger, and the text without its time of day, to see that it
  is repeated. D4 speaks of one.
- The bubble with «Visto» runs in a transient unit, as the login alert of `routines`.

## Not resolved

- `orders[].results` is in the format of `order-ledger` (its D3), as D10 here defines it; no code yet. The sentences are in a
  private file beside the ledger and a session asks for them with `supervisor-lock orders show <id>`: the order of QT2.9 has to
  name that command. The acceptor that writes them belongs to `independent-acceptance`, stopped for now: until it exists no order
  has `results`, and every claim becomes a breach on the day of D10. A state that is not known, `replaced` included as long as it
  is not handled, is read as unknown.
- `task-review` and the modules of the other change: the exact replacements are not written.
- On a machine where the reports session is on by the machine, QT9 needs `reports_sessions: "off"` besides the new option.
- The piece `quiet-turns` ships with no project: the override has to name them, with `notices: true`, or nothing changes.
- One test of the group of `ContextCost`, `test_quiet_turns_texts` and `test_reuse_and_brevity_texts` failed once and was not
  identified.
