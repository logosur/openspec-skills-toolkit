# VERIFY — bound-background-work

State is `pending` until the proof exists and has been run on the code that is delivered. A simulated clock proves the logic; it does
not prove the orders: those need the last table.

## Requirements

| Req | Proof | State |
|---|---|---|
| R1 | `test_background_replays`: `AgeTest`; new cases R1.1 to R1.4 | pending |
| R2 | `RunningTestTest`, `AgeTest`; new R2.1 (two suites at once, usual duration) | pending |
| R3 | `December29Test`; new R3.2 (told at 25) and R3.3 (hook on its real payload, no live task) | pending |
| R4 | `ProgressTest` | pending |
| R5 | `December29Test`, `ActionTest`; new R5.2 | pending |
| R6 | `RunningTestTest`, `ProgressTest` | pending |
| R7 | `ActionTest` | pending |
| R8 | `OtherWorkTest`; `test_supervisor_fairness` | pending |
| R9 | `December5Test`, `December22Test`, `December29Test`; new R9.2 | pending |
| R10 | `SupervisorTest` | pending |
| R11 | `SixtyMinutesTest` | pending |
| R12 | `December29Test`; new: IDLE and NOWAKE on a session that only answers | pending |
| R13 | new R13.1, R13.2 | pending |
| R14 | quiet cases of every class; new R14.3 | pending |
| fairness | `test_supervisor_fairness`, `OtherWorkTest` | pending |

## The change as a whole

| Check | Proof | State |
|---|---|---|
| Red before the code | output of the replays on `origin/main` | pending |
| Healthy work is left in peace | share of recorded real reviews with progress that would be refused or told | pending |
| Tests notice faults | 95 % of changed lines and branches run, 95 % of injected faults noticed; survivors listed | pending |
| Nothing else broke | related suites, `validate-toolkit`, `privacy-check`, `behavior_check` | pending |
| Full suite | the cloud, by the supervisor | pending |

## The orders, on a real machine

Not by the author.

| Case | Proof | State |
|---|---|---|
| O-01a, O-02a, O-03a, e | a task that stops, one that loops and one that waits for ever, provoked in real sessions, without telling them | pending |
| O-02b | the same with a session that does not answer | pending |
| O-02d | tasks alive after the turn ended | pending |
| O-03b, c | a good test of 50 minutes and a hung one, at once | pending |
| O-03d, f | a false test; queued work, and a dead holder | pending |
| O-04b, c | a hung task with work that only exists in it; something that looks dead and belongs to another session | pending |
| O-01e | seven days, three projects with work, looked at without warning | pending |
