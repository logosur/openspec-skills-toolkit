# GAPS — supervised-session-roles

- **Date:** 2026-12-29
- **Mode:** review of the specification against the code, before any implementation
- **Reviewer:** an independent agent with a fresh context, read-only; the author checked the evidence of the serious
  findings again before accepting them

Gaps pending (mejora + apply): 0

The line counts gaps of the specification. The implementation is pending and is counted by the open boxes of `tasks.md`.

## Matrix

| ID | Sev | Gap | Kind | Closed in |
|----|-----|-----|------|-----------|
| G-01 | high | `VERIFY.md` blocks and no text of the flow orders it; 134 of 242 real changes lack it; run-spec skips prepara-tarea when `proposal.md` exists | FACT | SR27, F12, D8, task 8.5 |
| G-02 | high | The installed command of the same name may not be the step; its repasa-spec writes neither file | FACT | SR27, F5, D13, tasks 5.4 and 9.2 |
| G-03 | high | A finished feature covered the next one told in the same session | INFERENCE | SR21, SR12, SR8, D8 |
| G-04 | high | Recognising automatic notices with the shared prefix list exempted every order of another session | FACT | SR20, D12, task 6.3 |
| G-05 | high | Updating a branch passed at the call and held the end of the turn | INFERENCE | SR14, D9, task 6.5 |
| G-06 | high | A parameter on `judge` does not reach old locks: the role lookup below it drops them too | FACT | D2, task 2.2 |
| G-07 | high | No way out when the change was already integrated or finished | INFERENCE | SR12, SR21, D5 |
| G-08 | med | One integration branch is not enough where the development branch is ahead | FACT | SR7, D5, task 1.1 |
| G-09 | med | Nested OpenSpec trees and projects without git were not considered | FACT | SR3, D3, tasks 1.1 and 4.1 |
| G-10 | med | Ways around: taking the lock, editing the record, a child declared support, a clone | FACT, INFERENCE | SR1, SR19, SR25, D7, D11; the clone is a stated limit |
| G-11 | med | The notice to sessions opened before the installation broke an existing test and had no requirement | FACT | SR2: they are told at their first change; task 9.3 for the reload |
| G-12 | med | The commit that ends a merge was judged by what the other branch brought | INFERENCE | SR5, D6, task 3.3 |
| G-13 | med | The ready verdict does not prove a review: another step writes that file too | FACT | SR10, SR11, F13, D8 |
| G-14 | med | An untouched `RUN-LOOP.md` template would read as finished | FACT | SR10, D8, task 1.4 |
| G-15 | med | A message that only says to go on counted as a new order | INFERENCE | SR20, D12. The supervisor's answers keep counting: they cannot be told from new work |
| G-16 | med | Opening the supervisor of a subproject was denied for lack of a marker | FACT | SR18, D11, task 6.2 |
| G-17 | low | The line of missing steps was lost after a held turn | FACT | SR15, D9, task 6.6 |
| G-18 | low | A registered behaviour says that a subagent is never held | FACT | task 8.6 |

No finding was rejected. G-15 was accepted in part, for the reason in its row.
