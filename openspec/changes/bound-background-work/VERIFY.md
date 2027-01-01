# VERIFY — bound-background-work

State is `pending` until the proof exists and has been run on the code that is delivered. A simulated clock proves the logic; it does
not prove the orders: those need the last table. The ceilings of healthy work are never raised to pass: above them, back to the specification.
While the check has not passed only the certain notices are told (R16a), and the order of 30 minutes is not met.

## Requirements

R12, R15.1 and R7.6 belong to the second delivery (`tasks.md`).

The first delivery passed 73 of the 76 scenarios of its day and was rejected: the scenarios were too kind. Its results are not carried over: each
state below was set after running it against the amended text, on this branch with `main` a5c8c7c0 inside. `passed` means on the simulated machine.

Each scenario is one test, named after it, on a simulated clock over the real program; the scenarios that are replays keep the times of
the records. `test_background_attacks`, `test_background_replays` and `test_background_matrix` hold them. A minute is compared with `==`.

| Req | Scenarios | State |
|---|---|---|
| R0 | R0.1, R0.4 | passed |
| R0b | R0.3 | passed |
| R0c | R0.5, R0.6 | passed |
| R0d | R0.7, R0.8, R0.10, R0.11 | passed |
| R0e | R0.2, R0.9, R0.12 to R0.15 | passed; the last three in `test_background_moved_folder` |
| R1 | R1.2, R1.3 | passed |
| R1b | R1.1, R1.5 | passed |
| R1c | R1.6, R1.8, R1.9, R1.14, R1.15, R1.16, R1.17 | passed; the last four in `test_background_written_ends`, and R1.17 also in `test_refute_written_ends` |
| R1d | R1.7, R1.10, R1.11, R1.13 | passed |
| R1e | R1.12 | passed |
| R2 | R2.6, R2.7 | passed |
| R2b | R2.1, R2.2, R2.8, R2.9, R2.12 | passed |
| R2c | R2.3, R2.4, R2.10, R2.13 | passed |
| R2d | R2.5, R2.11, R2.14 | passed |
| R2e | R2.15, R2.16, R2.17 | passed |
| R3 | R3.2, R3.6 | passed |
| R3b | R3.1, R3.3 | passed |
| R3c | R3.4, R3.5 | passed |
| R4 | R4.2, R4.4, R4.5, R4.7, R4.13, R4.14, R4.17, R4.18: `ProgressTest` and, by another agent, `test_background_refuted_first`, `test_background_refuted_counters`, `test_background_refuted_clock` and `test_background_refuted_rules` (an expected failure, W-74) | passed |
| R4b | R4.1, R4.8 | passed |
| R4c | R4.9, R4.10 | passed |
| R4d | R4.3, R4.6, R4.11, R4.15, R4.16, R4.12 | passed |
| R5 | R5.1, R5.2, R5.3, R5.4, R5.5, R5.6, R5.7 | passed |
| R6 | R6.1, R6.2, R6.4, R6.7 | passed |
| R6b | R6.3, R6.5, R6.6, R6.8, R6.9 | passed |
| R7 | R7.5 | passed |
| R7b | R7.1, R7.4, R7.6, R7.10 | passed; R7.6 second delivery |
| R7c | R7.7, R7.8, R7.13 | passed |
| R7d | R7.2, R7.3 | passed |
| R7e | R7.9, R7.11, R7.12 | passed |
| R8 | R8.1, R8.2, R8.3, R8.4 | passed |
| R8b | R8.5, R8.7, R8.6 | passed |
| R9 | R9.1, R9.7 | passed |
| R9a | R9.2, R9.5 | passed |
| R9b | R9.4, R9.8 | passed |
| R9c | R9.3, R9.6 | passed |
| R10 | R10.1, R10.2 | passed |
| R12 | R12.1 | second delivery |
| R13 | R13.1, R13.2, R13.3, R13.4 | passed |
| R14 | R14.1, R14.2, R14.3 | passed |
| R15 | R1.4, R15.1 | passed; R15.1 second delivery |
| R15b | R15.2 | passed |
| R16 | R16.1, R16.2 | passed |
| R16a | R16.8 to R16.12, R16.23 to R16.25 | passed |
| R16b | R16.3, R16.4, R16.5, R16.6, R16.7 | passed |
| R16c | R16.13, R16.14 | passed |
| R16d | R16.15 to R16.19, R16.21, R16.22 | passed |
| R16e | R16.26 to R16.36: `OwnerTest`, `NobodyIsToldTest`, `HealthyWorkTest`, `RefutedSigningTest` | passed, in the simulated machine |
| R16f | R16.37 to R16.43: `test_background_total`, and the cases of another agent against it, `test_background_refuted_total` and `test_background_refuted_joined`; R16.48: `AssignmentTest` and, by another agent, `test_background_refuted_clock` | passed, in the simulated machine; the table is below |
| R16g | R16.45 to R16.47: `test_background_total.FirstRoundTest`; R16.44: `OwnerTest` | passed, in the simulated machine; and three rounds on a copy of the state of a real one |
| fairness | the scenarios of its delta, `test_supervisor_fairness` | passed |

Combinations, generated: kind of task × state × answers so far × below or above each limit × who it belongs to, with the rules of the
orders as the judge and not the code. Impossible ones are listed with the reason in the test.

## The change as a whole

| Check | Proof | State |
|---|---|---|
| Red before the code | output of the replays on `origin/main` | passed: the table of task 1, below. Of the first delivery only the counts were kept (78 run, 71 failed) |
| Nothing hides | the attacks of the second round, and new ones, by somebody else | pending |
| Certain notices are told, the rest only recorded | `test_background_share` (R16 to R16c), and on the machine: what sessions and supervisors get before and after installing it | passed on the simulated machine; on the real one, pending |
| No certain notice is false | output of `limits-check`: how many there were, and 0 false; each false one is a defect with its evidence | pending: no records yet |
| Healthy work is left in peace: tasks | output of `limits-check` on the records of 7 days of real use, 1,000 ended tasks or more: of those that ended with 0, **of any length**, at most 5 % told to a supervisor as hung | **does not pass**, by replay: 600 of 3,399, 17.7 %, see «The replay of a real machine» |
| Healthy work is left in peace: lines | the same output: lines about them for one project and day, at most 8 in nine days of ten | **does not pass**, by replay: the worst day, 322 |
| Healthy work is left in peace: answers | the same output: at most 5 % of the `correcto` of helpers that ended well refused | **does not pass**, by replay: 5,961 of 7,077, 84.2 %; 81.8 % once a fault of the replay was corrected |
| Healthy work is left in peace: loose processes | the same output: no line about a tree of the table of D13 | pending: a replay has none, only the watchers write them. By hand, 0 of 11 |
| Hung work is in the records | the same output: the three hangs provoked in a trial project, at their minutes | pending |
| Tests notice faults | 95 % of changed lines and branches run, 95 % of injected faults noticed; survivors listed | lines met, branches not: 95.3 % of the changed lines (2,620 of 2,750) and 84.9 % of the branches (3,323 of 3,916) on `b5b31bae`; what stays is below |
| Nothing else broke | related suites, `validate-toolkit`, `privacy-check`, `behavior_check` | passed, see «Run on the merged tree» |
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

## Extended again and again

A work that always shows something new, and a supervisor that gives all that is accepted each time that it is told. In minutes, in the simulated machine.

| Work | How | Before (`b5b31bae`) | Now: last hour accepted, told to cut, owner |
|---|---|---|---|
| command, build, test | `--expect-min` | accepted until the end of 30 hours, without a reason; the owner never told | 120, and after it only a signed hour |
| command, build, test, helper | `--decide justified`, 4 hours | accepted until the end of 60 hours; the owner never told | 360, 360 and every 15, 420 once |
| service, loose process | the same, 24 hours | accepted until the end of 52 hours; the owner never told | 1680, 1680 and every 15, 1740 once |

The 11 tests of `test_background_total` were run on the library of `b5b31bae` and none passes: hours accepted up to minute 2,159 (a service, 4,679) and no
notice to the owner; two of them because the section of the report did not exist.

One expected value changed in a test already written: `OwnerTest`, R16.27, the minutes at which the owner is told, `[180, 1620]` before and `[180]` now. R16e, one
notice for each piece of work.
Two starting data, and no expected value, in R16.34 (`OwnerTest`): the hour that the supervisor gives at 200, 400 before and 350 now, because R16f refuses it past 360.
`test_r6_5_a_helper_of_150_minutes` changed with its scenario: at 130 its supervisor gave until 150 with `--expect-min`, and now that is refused (R6) and it signs
that hour with a reason. So the session is asked at 135 too, and the supervisor hears at 150 and not at 160, as with every signed hour (R16d).

Another agent attacked it on `d1d5df7c` with 11 tests (`test_background_refuted_total`), with everything else only recorded, as installed. Run there first, five of them failed. With the code of today
ten pass and one is an expected failure; the 14 tests of `test_background_total` pass too:

| Case | Before | Now |
|---|---|---|
| one message of the owner for two pieces of work | both accepted | the second refused (R16.43) |
| the goals of the project gone, or damaged, and the same message again | accepted | refused (R16.43) |
| a hung wait on `git merge-base` | «it is not to be cut, whatever its hour», without end | look, and cut it if there is none (R16.42) |
| a reader of `deploy.log` | the same | the same (R16.42) |
| ten passes that exit with 1 and the same last line | told to be cut at 360 | the same: expected failure, W-61 |

It attacked the corrected tip `604e6765` again (`test_background_refuted_joined`, 12 tests, one of them an expected failure, W-56). Two failed there and pass now: a signer that
waited for the table while the records of another were read was refused and told to stop the work; and the end of the turn said only to cut a deploy that nothing names.

One expected value changed in `UnderWayTest`: a test whose name speaks of a deploy, and `node deployment_notes.js`, were told only to be cut; now to look first and then cut
(R16f, in doubt).

## What no test reaches

257 tests joined, with the library of `b5b31bae`; R16f has its own tests and is not in those figures. Nothing that signs is without a test. What decides something:

| Where | What | Why |
|---|---|---|
| `reviews.py` 508 and 509, `goals.has_case` | the end of a watcher, and a ledger with an open case when cleaning | `test_supervisor_reviews` runs them through the real hook, in another process that is not measured |
| `engine.py`, `test_began` and the loose process that ended | | tests added after the measure: `WaitingForTest`, `LeftTest` |
| `engine.py`, `outcome` of a helper | a helper that ends between the list and the second read | two reads of one file with an end between them |
| `worklist.py`, `origin_of` | the record of a helper that cannot be read while looking for who launched a command | asked again at the next look (W-43) |
| `fairness.py` | | `TrueExitTest` and `RefusedAnswerTest`, not in the measure |
| `owner.py` | nothing to send, or the center did not take a notice away | tried again at the next look |

The rest is input that cannot be read or is broken, words, and the tools of the replay and of the check. Injected faults that no test noticed: the days of records
that `limits-check` keeps, the comma of «N intentos», the length of a text that is kept, and the code of an end that the replay does not know.

## Not proved

- R16f was tried with simulated records. That the CLI gives an id and an origin to each message that a person types was read in the records of this machine.

- The notice to the owner has been seen only in the simulated machine: no desktop notice was sent, and no real watchdog ran this code.
- That another agent signs was tried with simulated records, and the record of a real call was looked for by hand, twice: the first time it was not there yet.
- The ceilings are not met, so nothing that depends on them is switched on. Whether the rule is wrong or the replay cannot see is known only in part (below).
- The three hangs provoked in real sessions, and what the watchers of a real machine write: nothing of this has been installed.
- It takes an end with 0 for a result: what an order printed is mostly gone, so an order that ended well and said nothing (R1d) is not seen as such.
- A rebuilt record has no loose processes and no certain notices: those two ceilings are measured only on what the watchers wrote.

## Loose processes: how many lines

Counted on one machine on 2027-01-01, for the amendment of R16a. The day before it was almost idle: 912 orders in all the sessions, one of which left a
process behind, so at most one line (two with its hour passed). Of the processes alive that morning that the list takes, one was past 240 minutes (a
server of six hours) and none was from the day before. The days with most work had 61 and 151 launches that leave something behind, in all the
projects together; how many of those lived for four hours cannot be known afterwards, because a process that is gone leaves no record.

## Run on the merged tree

`origin/main` of 2027-01-01 (`03cb5159`) inside. Every test alone in one process, with its simulated machine.

| What | Result |
|---|---|
| `test_background_replays` 75, `clauses` 12, `attacks` 44, `matrix` 1 (63 combinations), `share` 38 | 170 pass |
| `test_supervisor_reviews` 26, `waits_gates` 24, `fairness` 36, `stalls` 18, `test_task_watchdog_config` 15 | 119 pass, none with its expected value changed |
| `validate-toolkit` | 0 errors, 0 warnings |
| `privacy-check`, the commits of each push | 0 findings |
| `behavior_check check` against `origin/main` | fails with three findings and no other: the three statements of D14, each with a waiver that waits for the yes of the owner |

**What the suite gains in time**: 197 s of processor for the 160 tests that there were (before, about 400: each test prepared its machine with three
starts of the program, and now one process prepares it once). Split by cores in the cloud, about 50 s with four. The limit that was asked is two minutes.

**The four cases of the first day** (`RealCasesTest`), while the limits only record and with nobody answering: a cloud build that never starts, a job in a
queue with free slots, a run of a commit that was left behind and a helper session that only waits. The supervisor is told at 40, 55, 70, 85 and 100, and it goes on
every 15 minutes at 33 hours.

## The replay of a real machine

`limits-check --replay --json` on the seven whole days before 2027-01-01, read only and with its own place for what it writes. 19.8 GB in 4,395 transcripts:
12.6 min by the clock, 9 of processor, 4 GB of memory. It is an order by hand, with a slot of its own, and its help says so. 3,950 ended tasks, 3,399 ended well.

| Ceiling (D15) | Measured | Of what could be measured |
|---|---|---|
| told as hung, at most 5 % | 600 of 3,399, 17.7 % | 162 of 2,961, 5.5 %; of the other 438 nobody can say whether they advanced |
| lines about healthy work, at most 8 a day | over it in many projects, 322 in the worst day | — |
| `correcto` of helpers refused, at most 5 % | 5,961 of 7,077, 84.2 % | — |

It fails, and with only what could be measured it fails too. The ceilings are as they were, and what could not be measured goes on counting against the rule (R16b,
R16.20): the command gives it apart. What is only recorded stays so; nothing was switched on.

**The refused answers, looked at one helper at a time** (the 185 that had any; every other answer, 493, was accepted). It is mostly the replay and not the rule:

| How the time is counted | Refused | For the age (120 min or more) | For an estimate: no progress, a loop, past its limit |
|---|---|---|---|
| as the command did | 5,961 of 7,077, 84.2 % | 5,391 | 570, 8.1 % |
| corrected: a helper that answers again after it closed is another time (W-29, `test_r16b_a_helper_woken_the_next_day_is_another_time`, red first) | 4,585 of 5,608, 81.8 % | 4,128 | 457, 8.1 % |
| as a trial outside the command: besides, an hour or more without a record, and without an order that is waited for, is not work | 448 of 1,412, 31.7 % | 396 | 52, 3.7 % |

- With the second way, 70 helpers hold 4,497 of the 4,585. Sixty of them stopped at a message that nobody answered and were taken up again the next day, 18 hours later
  in the middle case. A transcript does not say whether its process lived in between, so the command does not take those hours out: only the watchers can know.
- What is left for the age is six helpers that waited 11 to 34 hours for one order, 337 of the 396: from 120 minutes the rule refuses on purpose (R16a).
- So the estimate would refuse 3.7 % of continuous work, under the ceiling, **if** the trial is right about those hours. That is a hypothesis, and the live records
  are what proves it. Until then the refusal for an estimate is only recorded (R16, W-28): the answer is accepted, and what the program measured is written beside it.

The other two ceilings were measured before that correction; the whole replay was not run again: the machine had a queue of half an hour for a heavy slot. The
correction takes time away from helpers and adds none, so they are expected to be lower, and it is not measured.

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

## Expected values that changed in tests already written

The minutes come from the amended text; none was changed to follow the code.

| Test | It said | It says | The requirement that gives it |
|---|---|---|---|
| `HealthyTest` R4.10, R4.11, R4.14, R4.15 | the supervisor hears nothing | it hears at 60, once | R16d: the hour given at 30 is at most 30 minutes away, and passing it is told once (design D2, "advances, approved every 15 minutes") |
| `HiddenWorkTest` R0.5 | the session hears of the hung command at `[15, 20]` | at `[15, 20, 30]`: at 30 the review of its helper wakes it, and the text names the command too | R3, R3.4: one text names everything that is owed |
| `HealthyTest` R2.15 (fixture) | the result of a cloud run as a number | as the ledger writes it, a record with `exit` and `duration_s` | the real form of the ledger |
| `NotProgressTest` R1.7 (fixture) | every wait of the helper ends with `ok` | it ends with the word that its order prints | R4c: what is written in the order is not news |
| `LostEndTest` R7.13 (fixture) | the command of the helper was also launched by the session | only the helper launches it | R0c |
| `AccountTest` R16.22 | `--decide justified` with the reason `ok` is refused | it is not among the refused ones | R16d: any reason of a supervisor is taken as written |

Of the second attack (`test_bounded_refuted_again`) these asked for something else, or needed what a machine has:

| Test | It said | It says | Why |
|---|---|---|---|
| the detached loop | somebody hears of it | its session at 240, and its supervisor | R16a; 240 is the decision of the one who ordered the change |
| the justified work | its session is woken twice at most in those three hours | it is asked every 15 minutes, every answer is accepted, the text names the hour and never says to cut | `SV-REVIEW-OWNER-LIMIT` promises the question; less often is in GAPS, for after the answer of the owner |
| the session that ended | it ends at 10 and its command is told to somebody | it dies by itself at 30 | R16e: the owner is interrupted only for that; any other cut is a line of the periodic report (R16.33) |
| the session that ended, the work of the supervisor | only the watchers ran | the watchdog runs too, every 10 minutes, as on a machine | the notice of R16e leaves from there |

`MachineRoleStandbyTest` (of `main`) has a table of processes of its own: with that of the real machine, its old loose processes gave a second notice. No expected
value of it changed.

The full run in the cloud, as root, failed in R16.2: a folder without permissions does not stop root. Now a file is where the folder goes, and a record that cannot be
read (R0.9, R13.4, R16.31) is refused by the simulated machine itself, `unreadable`. No expected value changed.

The older replays were written for a grace of 15 and a second look at 10. The amended text says 10 and 5 (D8), and that gives most of the rows:

| Replay (`test_background_replays`) | It said | It says | The requirement that gives it |
|---|---|---|---|
| nobody answers: R1.1, R1.5, R7.1, R9.2 to R9.6, R13.1, R13.2, the text of R7.2, R9.3 | the supervisor at 30, 45… | at 25, 40, 55… | R9: owed since 15, and the grace is 10 |
| R1.2 | 51 | 46, and the first session answers once | R9; the time of both sessions is one (R1) |
| R1.4 | `[20, 35, 50]` | `[25, 40]` | R9: the third cut owes the review at 15; a refused answer is not recorded |
| first `correcto` accepted, then nothing advances: both nights, R3.2, R8.1, R9.1, R5.1 | the session at 15, 25, 40… | at 15, 20, 35… | R3b: the second look is at 5 |
| R5.2 | answers at 15 and 30, supervisor at 45 | at 15 and 20, supervisor at 30 | R3b, R9 |
| R2.2, R2.9, R2.5 and R2.4 | supervisor at 5 after the limit | at 10 after it | R9 |
| R2.5, R2.11 (servers and held slots) | the session hears once | every 15 minutes, also with time given; the supervisor at 40, or 100 with time until 90 | R2d |
| R2.6 | the supervisor between 120 and 125 | the session every 15 to 120; the supervisor at 60, 90 and 120 (its hour passed) and at 130 (its age) | R16d, R2b |
| R2.8, R8.3 | parked work is asked about once | every 15 minutes, and the supervisor at 145 | R8 |
| R3.1 | nothing for the supervisor | at 25 | R9: nobody answered |
| R6.1, R6.4 | nothing at 70; supervisor at 70 | with progress, nothing; without it, 80, and 75 when it stops at 36 | R6, R9 |
| R6.5 | twice, in two ranges | the session every 15 to 120, then at 150; the supervisor at 60, 90, 120, 130 and 160 | R6b, R16d |
| R8.2 | 46 or 47 | 65 | R8: 15 without other work, then the grace |
| the night of the battery | it printed results that only a test runner gives; the supervisor at 45, 60… | its fixture prints a counter; the supervisor at 40, 55… | R4 (fixture); R16d: no account was accepted since 30 |
| the night of the short waits | the first `correcto` accepted; supervisor at 30, 45 | refused; supervisor at 25, 40, 55 | R4d, R5: the same order with the same result; R9 |
| R4.5 (fixture) | every file read has the same content | each has its own | R4: a line read that is new |
| R9.4 (fixture) | nobody answers | its session answers, and the line comes at the limit | R9 |
| R3.4 | the command of a helper named inside the line of its helper | in a line of its own | R3c |
| R0.1 | 30 | 25 | R9: nobody answered |

`test_background_matrix`: with the same two values. Nobody answers: supervisor at 25 and 40. A first `correcto` with nothing to show: the
session at 15, 20, 35 and 50, and the supervisor at 30 and 45. A test nobody knows: 30, and 40 for its supervisor.

The tests of the controls that existed (`test_supervisor_reviews`, `test_supervisor_waits_gates`) are those of `main`, with every expected value as it
was. They found three faults of the product: `REVIEWLATE` was missing from the events that wake a supervisor on guard; it was silenced for work that
the limits had already named; and the review of a session was silenced in the same way. The starting data of five of them changed, because their work
got to its limit inside the test, where R16d asks for an account from installation:

| | Test | It started with | It starts with | The requirement that asks there |
|---|---|---|---|---|
| 1 | `test_an_attended_review_never_reaches_the_supervisor_and_is_due_again` | a helper of 16 minutes, looked at again at 30 | of 15.5, looked at again at 29.5 | R16d: the account is asked at 30 |
| 2 | `test_an_agent_that_advances_is_reviewed_too_every_fifteen_minutes` | the same | the same | R16d |
| 3 | `test_a_real_test_of_forty_minutes_asks_nothing_of_anybody` | a test nobody knows, of 40 minutes | one that usually takes 40 | R2, R16d: a test is asked at its own limit, 30 when nobody knows it |
| 4 | `test_the_own_watchers_are_not_tasks_but_an_agent_that_chains_them_is` | waits of 33 minutes for a job and a run that do not exist | of 28, for a job of 10 minutes and a run that exist | R2e, R16a for the job; R16d for both, past 30 |
| 5 | `test_every_dead_wait_is_in_one_block_and_the_limits_do_not_grow` | waits of 40 and 50 minutes | of 31 and 32 | R16d, R9c: without an account in the grace, the turn is held from 40 |

With the data they started with, `main` and this branch were run one after the other. Every notice of `main` comes in this branch at the same look, with the
same words; what this branch adds beside them is this, word for word (`…` stands for the instructions that follow in every notice of its kind):

1. At 14 minutes of the test, where `main` says nothing: `- ayudante waits «pieza waits»: 30 min en marcha; último avance medido a las 07:54; 20 min en
   esperas; ahora «timeout 175 bash -c 'until curl -sf http://demo.test; do sleep 5; done'» desde hace 14 min; respuestas anteriores: correcto a las
   08:10. Pista: no escribe desde hace 14 min; mira si su orden sigue en marcha. Para revisarla, pregúntaselo con SendMessage a waits. … Las que pasan
   de su límite dan cuenta de sí, con datos del disco: añade --produced … --time-in … --until HH:MM …`. At 15.2 the notice of `main` comes in both.
2. At 14, where `main` says nothing: `- ayudante writes «pieza writes»: 30 min en marcha, LÍMITE de 30 min superado; el programa no puede medir su avance;
   0 min en esperas; ahora «Read» desde hace 14 min; respuestas anteriores: correcto a las 08:10. Pista: posible zombi: no escribe desde hace 14 min y
   no tiene ninguna orden en marcha. …`. At 15.2 the notice of `main` comes in both.
3. At 0, where `main` says nothing. To the session, one line for each test: `- orden 101:97600 «python3 -m pytest tests»: 40 min en marcha, LÍMITE de 30 min
   superado; el programa no puede medir su avance; no se ve cuándo escribió por última vez; ahora «python3 -m pytest tests». …`. To the supervisor:
   `TASKOVERDUE local_a 1 tarea(s) por encima de su límite: orden 101:97600 «python3 -m pytest tests»: 40 min de trabajo, aviso 1; ejecutando un test
   o una compilación; el programa no puede medir su avance; nadie ha dicho qué ha producido, en qué se le va el tiempo ni a qué hora acaba. …`
4. At 0, where `main` says nothing: `- orden 202:98000 «~/.claude/scripts/cloud-tests wait r --timeout 3000»: 33 min en marcha, LÍMITE de 30 min superado;
   el programa no puede medir su avance; 33 min en esperas; …` and `- orden 203:98000 «~/.claude/scripts/heavy-job wait 20261201-101500-a1b2c3 --timeout
   3000»: 33 min en marcha, LÍMITE de 30 min superado; … Pista: espera algo que ya terminó o que no existe. …`. The notice of the helper comes in both.
5. The `DEADWAIT` lines and the two blocks of `main` come in both. In the watcher, added: `TASKOVERDUE local_a 2 tarea(s) por encima de su límite: orden
   102:97600 «until [ -f /tmp/second-result ]; do sleep 5; done»: 40 min de trabajo, aviso 1; en marcha sin test ni compilación; el programa no puede
   medir su avance; nadie ha dicho qué ha producido, en qué se le va el tiempo ni a qué hora acaba. orden 103:97000 «until [ -f /tmp/third-result ]; do
   sleep 5; done»: 50 min de trabajo, aviso 1; …`. The third and the fourth end of the turn, where `main` lets go, are held with those two lines; the
   fifth is let go.

Two expected values of a test of the record changed (`RecordTest.test_r16_12_what_only_looks_old`), and its starting data once: the last order of the
chain ends at 150, so that only the loose process goes on. To be read apart:

| | Old value | New value | The requirement | What the old value gives now |
|---|---|---|---|---|
| the chain | some recorded notice of it has counted 120 minutes or more | nine notices, `try2` at 30 and then one every 15 minutes to `try10` at 150, each with the minutes that it counts | R1c and R1d: an order without a pipe that ends with 0 is not cut, also while its review is owed (R1.18), so its time is added to the next; R1.10 gives the 30 | it holds: the last notice counts 150 minutes |
| the loose process | its last notice says 15 whole hours | not in this test any more | R16a was amended: a loose process past 240 minutes is certain, in `LooseTest` (R16.23 to R16.25) | it fails: it is told, and not only recorded |

With the old test, as it was, the rest of it holds: no certain notice, and the supervisor is told nothing of the two. The value of the first row was for
a while five notices, from `try1` at 30 to `try9` at 142, while R1c still took such an order as a cut try; with R1.18 the chain gets to its 150 minutes
again, and once the limits speak it is told from 30 on.

`TrueExitTest.test_both_ask_each_at_its_minute` is new: a piece in a queue that moves, whose session gives an hour each time. Once the limits speak its
supervisor hears of it at 30 and 120 (R8b); while they only record, at 60 and 90, when the hours it gave pass (R16d), and at 120 (R16a). `QUEUESTALL`
comes at 60 in both, as in `main`.

`test_the_hook_stays_fast_with_two_thousand_processes`, in processor time, seven ends of a turn on each side in the same minute: median of 0.52 s here and
of 0.51 s in `main`. Its limit is 4 s by the clock, and it was passed once with a load of about 50.

The simulated session gives a new hour only when the one that it gave has passed (design D2); before, it gave a later one in each answer.

Three expected values of `ProgressTest` changed with R4.18 as amended, where a counter is progress when its label shows another number: one that goes round from 1 to 5
stopped by minute 25, and is progress at each minute; and the minute in which a pass begins again (30), and the one after a strange `950/1000` (21), are progress too.
Two starting data: the watchers of `HiddenWorkTest.test_r0_3` and of the cases of the other agent now really execute, because their processes say what they are and not the
text (R0b), below a `timeout` or an `env` of its own in the cases with a limit or variables in front; and in `HelperEndTest.test_one_woken_again_counts_from_then` the message that wakes the helper is in its record, as the CLI writes it (R16f).

The new cases were run against the library without the change. The helper that finished and got another piece was told at 360 and not at 660; the one that its own
command or helper wakes for ever was told to nobody in 24 hours; the three damaged records gave 660 and not 400; and the watcher with its limit in front was told to its
session, its supervisor and the owner. The case of work that only names a watcher passes in both.

The ends nobody saw (R1c, GAPS W-77). Each row that the first afternoon had recorded as `lost` was read again with the library of this change, on the real
threads cut at the minute of the notice, and with it every other command of that day:

| What was recorded | Commands | What is read now |
|---|---|---|
| an end nobody saw | 29 | 24 have their end in their thread: 19 a result, 5 an order of stopping them |
| | | 5 cannot be told from a thread, and are told by the processes: 3 were alive as watchers, 2 were the copy of a shell |
| a result, or an end that said nothing | 191 | the same, but for 3 that an order of stopping ended, which are cut; 6 have no answer in the replay, because their thread was written in the same second as the record or the replay took another order for theirs |

None of the 29 was real. Of the 13 tests, 10 fail with the library as it was, one of them in the other direction: a command that printed a lot, was moved to the
background and died was taken for a good end. The other three are of ends that were told and still are.

Another agent then attacked that reading and found four faults: an end taken from an equal order, in three forms, and a live process told as ended when the clock
went back. Ends are now matched by the name of the task (R1.17). Replayed again on the same day, longer by then: of 36 ends recorded as unseen, 31 have their end in
their thread and the same 5 are told by the processes; of 312 others, 7 have no answer in the replay, for the same two reasons. Of the 8 tests of R1.17 and of the
clock, 5 fail with the library as it was before this correction; the other three are cases that the attack had asked for and that already held.

A session that goes to another folder (R0e, GAPS W-82). The seven tests of `test_background_moved_folder` fail with the library as it was, and six of them compare the
same scenario without a change, with one, and with two and back. The state of a real session, copied after it had changed of folder, had 141 records of 73 helpers, and
68 helpers that had ended told as live, all past their review. Looked at again twice with this library: none of the 68 as live, 73 records, no notice, no new case, and no
end recorded of any of them. With the library as it was, the same two looks leave the 68. Joined with the ends nobody saw, the call kept for each command follows its
thread too, that of the session included; its test fails without it.
