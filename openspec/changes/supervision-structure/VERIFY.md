# VERIFY — supervision-structure

> **Date:** 2026-12-30. Written before the code of tasks 1.2 to 7. A row is `pending` until its proof has been run.

## Acceptance criteria

| # | Criterion | Rows |
|---|---|---|
| A1 | A change that adds a cycle, a second home, a silent handler, a long function or a module without its job is refused | V-01, V-02 |
| A2 | With any one detector broken, the others speak and the broken one is named | V-05 to V-08 |
| A3 | No signal is remembered as told unless it was printed | V-09 to V-11 |
| A4 | Whatever is stuck when the supervisor re-arms is told in the first poll | V-12 |
| A5 | Three re-arms without any change print nothing | V-13 |
| A6 | Undoing any of the fixes turns the suite red | V-15 |
| A7 | Changing a repetition touches one line | V-14 |

## Requirements

`structure` = `test_structure_check.py`; `contract` = `test_supervisor_watch_contract.py`.

| Id | Requirement | Proof | Task | State |
|---|---|---|---|---|
| V-01 | Measured against a saved baseline | structure: each violation alone, and a clean tree | 1.1 | done: 12 of 12 on 2026-12-30 |
| V-02 | Every module states one job | structure: no job, two jobs | 1.2 | pending |
| V-03 | An exception that no longer applies fails | structure | 1.1 | done, same run |
| V-04 | Recording never accepts worse by itself | structure | 1.1 | done, same run |
| V-05 | A detector that fails never silences the others | contract: each row of the table made to raise, one at a time; one session among two; one condition among two; `SystemExit` | 3.3 | pending |
| V-06 | A failure is written down and becomes a signal | contract: line, log, guard, re-arm, five sessions | 3.3 | pending |
| V-07 | A failed census invents no change | contract: at the start, in the middle | 3.3 | pending |
| V-08 | Every signal has one detector | contract: table against the list; an undeclared line | 3.3 | pending |
| V-09 | Told means printed | contract: closed output for a detector, a reserve run and `wait-closer`; working output | 3.4 | pending |
| V-10 | What was not printed is not told | contract: filtered on guard, then without guard | 3.4 | pending |
| V-11 | A memory that cannot be written does not cause a loop | contract: read-only folder; failure after printing | 3.4 | pending |
| V-12 | What already holds is announced | contract: each of the nine; another supervisor | 4 | pending |
| V-13 | Not told on every re-arm | contract: three re-arms, 121 minutes, new episode, mode lost again | 4 | pending |
| V-14 | One finished session is one line; one constant holds the repetitions | contract; reading of `conditions.py` | 4 | pending |
| V-15 | The fixes cannot be undone unnoticed | three undoings by hand, each with the test that turned red | 5 | pending |
| V-16 | Nothing earlier breaks | pins, self-test, `skill-lint`, `behavior_check`, `validate-toolkit`, `privacy-check` | 2 to 7 | pending |
| V-17 | The complete suite | cloud | 8 | pending |
| V-18 | It works in a real supervision | live | 9 | pending |

## Expected and observed

| Case | Expected | Observed |
|---|---|---|
| Structure before | entries (sum): cycle 378 (378), lines 41 (4517), branches 166 (4454), silent handlers 34 (107), second homes 47 (93) | the same, recorded in the baseline |
| Structure after | no measure higher; `wait_events` lower | pending |
