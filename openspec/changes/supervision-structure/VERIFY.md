# VERIFY — supervision-structure

> **Date:** 2026-12-30. Written before the code of tasks 1.2 and 3 to 5. A row is `pending` until its proof has been run.

## Acceptance criteria

| # | Criterion | Rows |
|---|---|---|
| A1 | A change that adds a cycle, a second home, a silent handler, a long function, a module without its job, an observer that acts or a second writer is refused | V-01 to V-03 |
| A2 | With any one detector broken, the others speak and the broken one is named | V-06 to V-09 |
| A3 | No signal is remembered as told unless it was printed, save the three things named in the specification | V-10 to V-13 |
| A4 | A dialog, a stalled model, a hand-back, an idle session on guard or a wrong mode, already there when the supervisor re-arms, is told in the first poll. Not covered: the four conditions and the three changes excluded in the proposal | V-14 |
| A5 | Three re-arms without any change print nothing, and what nobody fixes costs one wake every 120 minutes | V-15, V-16 |
| A6 | A supervisor that stopped is found although its watcher runs, and one at rest keeps its post | V-17 to V-19 |
| A7 | Undoing any of the fixes turns the suite red | V-20 |

## Requirements

`structure` = `test_structure_check.py`; `contract` = `test_supervisor_watch_contract.py`.

| Id | Requirement | Proof | Task | State |
|---|---|---|---|---|
| V-01 | Measured against a saved baseline | structure: each violation alone, and a clean tree; the two disguised handlers; the affected suite selects it | 1.1, 1.2 | done: 25 of 25 on 2026-12-30; each rule switched off turned a test red |
| V-02 | Every module states one job | structure: no job, two jobs | 1.2 | done, same run |
| V-03 | An observer never acts; each state file has a single writer | structure: a signal, a lock write, a look; a second path, an only path | 1.2 | done, same run |
| V-04 | An exception that no longer applies fails | structure | 1.1 | done, same run |
| V-05 | Recording never accepts worse by itself | structure | 1.1 | done, same run |
| V-06 | A detector that fails never silences the others | contract: each row of the table made to raise, one at a time; one session among two; one condition among two; `SystemExit` | 3.3 | done: `python3 -m unittest scripts/toolkit/tests/pieces/test_supervisor_watch_contract.py`: 57 of 57 on 2026-12-30 (`EveryDetectorTest`, `FailureTest`); every row but `clock`, which writes `TIMEOUT` itself; it found the standing conditions silenced, fixed |
| V-07 | A failure is written down and becomes a signal | contract: line, log, guard, re-arm, five sessions, nothing optional installed, no log; questions queue that raises, in `ASKDUE` and `ANSWERED`; machine queue that raises, with `ALLIDLE` | 3.3 | done, same run (`FailureTest`) |
| V-08 | A failed census invents no change | contract: at the start, in the middle | 3.3 | done, same run (`FailureTest`) |
| V-09 | Every signal has one detector | contract: table against the list | 3.3 | done, same run (`SignalTableTest`) |
| V-10 | Told means printed | contract: closed output for a detector, a reserve run and `wait-closer`, with exit code and journal; working output; a line the gate would hold | 3.4 | done: same run (`ToldTest`, `ReserveRunTest`); `-k did_not_come_out -k nobody_reads` in `test_supervisor_lock.py`, `test_supervisor_stalls.py`, `test_remote_control_always.py` found three marks saved before their line, fixed: 4 of 4 |
| V-11 | An observation is not an announcement | contract: questions session, quiet project, thread | 3.4 | done: contract `QuietProjectTest`; `test_supervisor_stalls.py` (`seen_at_work`, 160 of 160 with four more modules); questions session in `test_supervisor_lock.py` (`-k test_queue_and_turn`, `-k did_not_come_out`) |
| V-12 | What was not printed is not told | contract: made-up detector on guard | 3.4 | done: contract `NotPrintedTest`, same run |
| V-13 | A memory that cannot be written does not cause a loop | contract: the whole folder read-only, timeout over and under the delay, `CUT`; failure after printing | 3.4 | done: contract `UnwritableTest`, `FailedSaveTest`, same run |
| V-14 | What already holds is announced | contract: each of the five; another supervisor | 4 | done: contract `StandingTest`, same run |
| V-15 | Not told on every re-arm | contract: three re-arms, 121 minutes, new episode, mode lost again, record without time, hold beside a due one, hold for days | 4 | done, same run |
| V-16 | Repetitions share one wake | contract: three conditions told at different minutes, six hours | 4 | done: contract `OneClockTest`, same run |
| V-17 | The watcher never writes the sign of life | contract: the bytes of the lock; a watcher of somebody else; a pause | 8 | pending |
| V-18 | The post is held while either was heard | contract: at rest, former supervisor, no record; change of account, with a questions session after 30 hours on guard | 8 | pending |
| V-19 | A live watcher does not hide a supervisor that stopped | contract: cut by an error, waiting for a person, at rest, watcher heard ten minutes ago, watcher dead; in both checks | 8 | pending |
| V-20 | The fixes cannot be undone unnoticed | undoings by hand (guard, save before printing, muting, sign of life), each with the test that turned red | 5 | done for three: with the guard removed `FailureTest` turned red (`test_a_call_to_exit_is_one_more_failure_also_on_guard`), saving before printing `ToldTest` and `NotPrintedTest` (`test_a_line_that_nobody_reads_is_not_told_and_comes_again`), muting at the start `StandingTest` (`test_each_of_the_five_is_told_though_it_was_there_before_the_wait`); the sign of life goes with task 8 |
| V-21 | Nothing earlier breaks | pins, self-test, `skill-lint`, `behavior_check`, `validate-toolkit`, `privacy-check` | 2 to 5 | done with one exception older than this change, 2026-12-30: self-test exit 0 (two quiet-clock checks, timed, failed once at load 17 to 24 and passed on the rerun); pins and module tests under `timeout`: 160 of 160, 292 of 292, 164 of 164 (contracts, Remote Control, structure), 52 of 52 (`test_supervisor_lock.py` `-k` subset; the whole file waits for V-22); `behavior_check check --base origin/main` GREEN, 0 findings; `validate-toolkit` 0 errors; `privacy-check` 0 findings; `skill-lint` on the skill of the branch fails with two `ANCHOR_MISSING` in `SKILL.md`, which this branch does not touch |
| V-22 | The complete suite | cloud | 6 | pending |
| V-23 | It works in a real supervision | live | 7 | pending |

## Expected and observed

| Case | Expected | Observed |
|---|---|---|
| Structure before | entries (sum): cycle 378 (378), lines 41 (4517), branches 166 (4454), silent handlers 34 (107), second homes 47 (93) | the same, recorded in the baseline |
| Structure after | no measure higher; the watcher out of the cycle; `wait_events` lower | at the end of task 5: cycle 337, lines 39 (4164), branches 162 (4256), silent handlers 34 (104), second homes 45 (89) |
