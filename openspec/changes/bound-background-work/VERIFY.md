# VERIFY — bound-background-work

State is `pending` until the proof exists and has been run on the code that is delivered. A simulated clock proves the logic; it does
not prove the orders: those need the last table. The ceilings of healthy work are never raised to pass: above them, back to the specification.
While the check has not passed only the certain notices are told (R16a), and the order of 30 minutes is not met.

## Requirements

R12, R15.1 and R7.6 belong to the second delivery (`tasks.md`).

The first delivery passed 73 of the 76 scenarios of its day and was rejected: the scenarios were too kind. Its results are not carried over: everything
is `pending` until it has been run against the amended text.

Each scenario is one test, named after it, on a simulated clock over the real program; the scenarios that are replays keep the times of
the records. `test_background_attacks`, `test_background_replays` and `test_background_matrix` hold them. A minute is compared with `==`.

| Req | Scenarios | State |
|---|---|---|
| R0 | R0.1, R0.4 | pending |
| R0b | R0.3 | pending |
| R0c | R0.5, R0.6 | pending |
| R0d | R0.7, R0.8, R0.10, R0.11 | pending |
| R0e | R0.2, R0.9, R0.12 | pending |
| R1 | R1.2, R1.3 | pending |
| R1b | R1.1, R1.5 | pending |
| R1c | R1.6, R1.8, R1.9 | pending |
| R1d | R1.7, R1.10, R1.11, R1.13 | pending |
| R1e | R1.12 | pending |
| R2 | R2.6, R2.7 | pending |
| R2b | R2.1, R2.2, R2.8, R2.9, R2.12 | pending |
| R2c | R2.3, R2.4, R2.10, R2.13 | pending |
| R2d | R2.5, R2.11, R2.14 | pending |
| R2e | R2.15, R2.16, R2.17 | pending |
| R3 | R3.2, R3.6 | pending |
| R3b | R3.1, R3.3 | pending |
| R3c | R3.4, R3.5 | pending |
| R4 | R4.2, R4.4, R4.5, R4.7, R4.13, R4.14 | pending |
| R4b | R4.1, R4.8 | pending |
| R4c | R4.9, R4.10 | pending |
| R4d | R4.3, R4.6, R4.11, R4.15, R4.16, R4.12 | pending |
| R5 | R5.1, R5.2, R5.3, R5.4, R5.5, R5.6, R5.7 | pending |
| R6 | R6.1, R6.2, R6.4, R6.7 | pending |
| R6b | R6.3, R6.5, R6.6, R6.8, R6.9 | pending |
| R7 | R7.5 | pending |
| R7b | R7.1, R7.4, R7.6, R7.10 | pending; R7.6 second delivery |
| R7c | R7.7, R7.8, R7.13 | pending |
| R7d | R7.2, R7.3 | pending |
| R7e | R7.9, R7.11, R7.12 | pending |
| R8 | R8.1, R8.2, R8.3, R8.4 | pending |
| R8b | R8.5, R8.7, R8.6 | pending |
| R9 | R9.1, R9.7 | pending |
| R9a | R9.2, R9.5 | pending |
| R9b | R9.4, R9.8 | pending |
| R9c | R9.3, R9.6 | pending |
| R10 | R10.1, R10.2 | pending |
| R12 | R12.1 | second delivery |
| R13 | R13.1, R13.2, R13.3, R13.4 | pending |
| R14 | R14.1, R14.2, R14.3 | pending |
| R15 | R1.4, R15.1 | pending; R15.1 second delivery |
| R15b | R15.2 | pending |
| R16 | R16.1, R16.2 | pending |
| R16a | R16.8, R16.9, R16.10, R16.11, R16.12 | pending |
| R16b | R16.3, R16.4, R16.5, R16.6, R16.7 | pending |
| R16c | R16.13, R16.14 | pending |
| R16d | R16.15 to R16.19, R16.21, R16.22 | pending |
| fairness | the scenarios of its delta, `test_supervisor_fairness` | pending |

Combinations, generated: kind of task × state × answers so far × below or above each limit × who it belongs to, with the rules of the
orders as the judge and not the code. Impossible ones are listed with the reason in the test.

## The change as a whole

| Check | Proof | State |
|---|---|---|
| Red before the code | output of the replays on `origin/main` | pending: the output of task 1, test by test. Of the first delivery only the counts were kept (78 run, 71 failed) |
| Nothing hides | the attacks of the second round, and new ones, by somebody else | pending |
| Certain notices are told, the rest only recorded | `test_background_share` (R16 to R16c), and on the machine: what sessions and supervisors get before and after installing it | pending |
| No certain notice is false | output of `limits-check`: how many there were, and 0 false; each false one is a defect with its evidence | pending: no records yet |
| Healthy work is left in peace: tasks | output of `limits-check` on the records of 7 days of real use, 1,000 ended tasks or more: of those that ended with 0, **of any length**, at most 5 % told to a supervisor as hung | pending: no records yet. By hand, without the counters, at most 6.1 % |
| Healthy work is left in peace: lines | the same output: lines about them for one project and day, at most 8 in nine days of ten | pending: no records yet. By hand, 18 |
| Healthy work is left in peace: answers | the same output: at most 5 % of the `correcto` of helpers that ended well refused | pending: no records yet |
| Healthy work is left in peace: loose processes | the same output: no line about a tree of the table of D13 | pending: no records yet. By hand, 0 of 11 |
| Hung work is in the records | the same output: the three hangs provoked in a trial project, at their minutes | pending |
| Tests notice faults | 95 % of changed lines and branches run, 95 % of injected faults noticed; survivors listed | pending |
| Nothing else broke | related suites, `validate-toolkit`, `privacy-check`, `behavior_check` | pending: again, with its output here |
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

## The attacks, before the code (task 1)

`test_background_attacks`, each class alone, on the first code of this branch. Failures, not errors of the tests.

| Class | Ran | Fail | Already pass (they protect healthy work) |
|---|---|---|---|
| `ClockTest` | 1 | R1.12 | — |
| `FailingLookTest` | 2 | R13.3, R13.4 | — |
| `HealthyTest` | 11 | R2.13, R2.15, R2.17, R4.15, R4.16, R5.7, R8.5 | R1.11, R4.10, R4.11, R4.14 |
| `HiddenWorkTest` | 9 | R0.11, R0.3, R0.4, R0.5, R0.6, R0.7, R2.16 | R0.10, R0.8 |
| `LostEndTest` | 7 | R0.12, R0.2, R0.9, R1.9, R7.10, R7.13, R7.8 | — |
| `NotProgressTest` | 11 | R1.10, R1.13, R1.7, R1.8, R4.12, R4.13, R4.8, R4.9, R5.4, R5.6, R6.9 | — |
| `QueueTest` | 2 | R8.6, R9.1 | — |
| `RunnerTest` | 1 | R2.3 | — |
