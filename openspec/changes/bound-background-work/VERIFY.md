# VERIFY — bound-background-work

State is `pending` until the proof exists and has been run on the code that is delivered. A simulated clock proves the logic; it does
not prove the orders: those need the last table.

## Requirements

R12, R15.1, R7.6, R7.8 and "One signal for one job" belong to the second delivery (`tasks.md`).

Each scenario is one test, named after it, on a simulated clock over the real program; the scenarios that are replays keep the times of
the records. `test_background_replays` and `test_background_matrix` hold them.

| Req | Scenarios | State |
|---|---|---|
| R0 | R0.1, R0.2, R0.3 | passed, simulated clock |
| R1 | R1.2, R1.3 | passed, simulated clock |
| R1b | R1.1, R1.5 | passed, simulated clock |
| R1c | R1.6, R1.7 | passed, simulated clock |
| R2 | R2.6, R2.7 | passed, simulated clock |
| R2b | R2.1, R2.2, R2.8, R2.9 | passed, simulated clock |
| R2c | R2.3, R2.4, R2.10 | passed, simulated clock |
| R2d | R2.5, R2.11 | passed, simulated clock |
| R3 | R3.2 | passed, simulated clock |
| R3b | R3.1, R3.3 | passed, simulated clock |
| R3c | R3.4, R3.5 | passed, simulated clock |
| R4 | R4.2, R4.4, R4.5 | passed, simulated clock |
| R4b | R4.1, R4.3, R4.6 | passed, simulated clock |
| R5 | R5.1, R5.2, R5.3, R5.4 | passed, simulated clock |
| R6 | R6.1, R6.2, R6.4 | passed, simulated clock |
| R6b | R6.3, R6.5, R6.6 | passed, simulated clock |
| R7 | R7.5 | passed, simulated clock |
| R7b | R7.1, R7.4, R7.6 | R7.1, R7.4 passed, simulated clock; R7.6 second delivery |
| R7c | R7.7, R7.8 | R7.7 passed, simulated clock; R7.8 second delivery |
| R7d | R7.2, R7.3 | passed, simulated clock |
| R7e | R7.9 | passed, simulated clock |
| R8 | R8.1, R8.2, R8.3, R8.4 | passed, simulated clock |
| R9 | R9.1, R9.2, R9.5 | passed, simulated clock |
| R9b | R9.4 | passed, simulated clock |
| R9c | R9.3, R9.6 | passed, simulated clock |
| R10 | R10.1, R10.2 | passed, simulated clock |
| R12 | R12.1 | second delivery |
| R13 | R13.1, R13.2 | passed, simulated clock |
| R14 | R14.1, R14.2, R14.3 | passed, simulated clock |
| R15 | R1.4, R15.1 | R1.4 passed, simulated clock; R15.1 second delivery |
| R15b | R15.2 | passed, simulated clock |
| fairness | its four scenarios, `test_supervisor_fairness` | passed, simulated clock; "Told once" second delivery |

Combinations, generated: kind of task × state × answers so far × below or above each limit × who it belongs to, with the rules of the
orders as the judge and not the code. Impossible ones are listed with the reason in the test.

## The change as a whole

| Check | Proof | State |
|---|---|---|
| Red before the code | output of the replays on `origin/main` | done: 78 run, 71 failed for their own reason, 7 passed |
| Healthy work is left in peace | recorded real tasks that ended with a result inside their limit: at most 5 % of their approvals refused, and at most 5 % of the tasks told to a supervisor | pending |
| Tests notice faults | 95 % of changed lines and branches run, 95 % of injected faults noticed; survivors listed | pending |
| Nothing else broke | related suites, `validate-toolkit`, `privacy-check`, `behavior_check` | done: related suites green (986 tests), catalog tests 125 green, `validate-toolkit` 0 errors, `privacy-check` 0 findings, `behavior_check check` green with no waiver |
| Full suite | the cloud, by the supervisor | pending |

## The orders, on a real machine

Not by the author.

| Case | Proof | State |
|---|---|---|
| O-01a, O-02a, O-03a, e | a task that stops, one that loops and one that waits for ever, provoked in real sessions, without telling them | pending |
| O-02b | the same with a session that does not answer | pending |
| O-02c | a supervisor that hangs with a task of its own: here only the task; the rest, with the inventory | pending |
| O-02d | tasks alive after the turn ended; the application restarted with a test in flight | pending |
| O-03b, c | a good test of 50 minutes and a hung one, at once | pending |
| O-03d, f | a false test; queued work, and a dead holder | pending |
| together | two sessions with a hung task each, one of them behind the job of the other; a relay with a case open; a false replacement | pending |
| O-04b, c | a hung task with work that only exists in it; something that looks dead and belongs to another session | pending |
| O-01e | seven days, three projects with work, looked at without warning | pending |
