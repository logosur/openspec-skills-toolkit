# GAPS — bound-background-work

> **Date:** 2026-12-30
> **Mode:** A (the specification against the orders, their cases, the neighbouring changes and the code of `origin/main`)
> **Real status:** first round, 38 found and hydrated; second round, 39 findings classified and written into the specification, without an
> independent review

The reader took no part in writing the change. The draft under `global/` was neither judged nor used as evidence. The exclusions
the supervisor of this work had already settled were not reopened.

## Methodology

| Iter | Focus | Honest result |
|------|-------|---------------|
| 1 | Each case of O-01 to O-04 against a scenario; each shortcut the orders name | parking, silent output, exits, names, new words |
| 2 | Combinations: two tasks, test then work, queue then run, restart, relay, a task in a helper, no supervisor, the supervisor's own | restart, end of a test, helpers, who can extend |
| 3 | The cases sent to `supervision-inventory`, in its text | the claim of coverage is too wide |
| 4 | Requirements against each other, the design, `detect-stalled-child-agents` and `machine-queue-fairness` | contradictions in both directions |
| 5 | Claims about the code and the figures, checked and counted again | most are right; see "Checked, no gap" |
| 6 | Hydration, by the author of the change, with two later decisions: the hour without a product goes to the inventory; tries have a limit, and causes | 38 written into the specification. **No independent reader has seen the result**: a second pass was left out by order, for its cost |

## Consolidated matrix

Legend: **FACT** (pending) | **HYDRATED** | **ALREADY** | **INFERENCE** | **REJECTED** | **UNKNOWN**

Evidence: `spec` is `specs/bounded-background-work/spec.md`, `fairness delta` the other one of this change, `fairness base`
`openspec/specs/machine-queue-fairness/spec.md`; `inventory` is the change `supervision-inventory`, read in the
working copy of its own branch, where it was being rewritten during this review: its lines can move. Files of code
are those of `origin/main`; `reviews`, `waits` and `stalls.py` are in `global/scripts/lib/supervisor/`.

| ID | Sev | Gap | Evidence (FACT) | Status | Req |
|----|-----|-----|-----------------|--------|-----|
| G-01 | Critical | **Parking hides a hung task.** Any task, not only a queued one, can be parked while its session does something else. A hung command stays there up to 120 minutes and nobody is told; the case even counts as closed. O-01a wants it advancing or replaced within 30. The interested party gains time from progress that is not of that work, which the settled rule on deadlines forbids. Nothing says that it cannot be parked again after 120. | spec:199-201, 239-243, 257-261 (R8.3 "nobody is told"); design:51 | HYDRATED | R8 (R8.4) |
| G-02 | Critical | **A healthy long test with silent output has no way out.** With `… \| tail`, a redirection to a log, or a runner that prints at the end, the output of the task is readable and empty. Past the limit `correcto` is refused and nobody, the supervisor included, can give more time: what is left is to stop it, or be told every 15 minutes. That is what O-03b forbids. The proposal says the opposite of the design. | proposal:83 ("the supervisor can give it time") against design:113-114 ("cannot get more time from anybody") and spec:174-178 (R6.2, refused to the supervisor too). The shell keeps the task file as its output, whatever is inside the pipe: reviews:172-177 | HYDRATED | R4, R6b (R4.4, R6.3) |
| G-03 | Critical | **What a restart kills disappears.** When the process of a session ends, all it had alive is a cut, and a cut without an owed review is no case. A command of 10 minutes, or a good test of 40 (never due), dies with the application and nobody is told that its result will not come (O-02d). An open case has the same problem: the look skips sessions without a process, and no scenario covers a restart. | design:26-27; spec:203-207 (R7.4), 217-219; reviews:193-194, 474-475. The inventory lists helpers that were cut; of the rest it keeps as `ended` only what was already in alarm (inventory design:105, spec:728-733) | HYDRATED | R7c (R7.7) |
| G-04 | High | **`--exit cloud` has no limit.** The case is closed while the run is queued or sent. A queued cloud run may wait three hours before it expires, so the failure of the proposal (hours in a queue, nobody told) moves to the cloud. It also contradicts "everything has a limit" and R2c: in R2b a cloud run "in flight" is an executing test, and "in flight" includes queued. | spec:199-201, 38-42, 52-54, 70; design:50; `cloud-tests`:201 (`QUEUE_MAX_S = 3 * 3600`) | HYDRATED | R2c, D3 (R2.10) |
| G-05 | High | **A killed command can look finished.** How a try ended is read from its exit code. In `cmd \| tail`, `cmd; echo done`, `cmd \|\| true` or `timeout … \| tee`, killing the inner process ends the shell with 0. The case closes as "ended by itself", the clock starts again, and a false duration is kept. Waits in pieces (`sleep 600; tail log`) end with 0 too and restart the clock every time. | design:25-27; spec:5-7, 199-201 | HYDRATED | R1c (R1.6, R1.7); D9.3 declares what is left |
| G-06 | High | **Any live thing closes a case as its replacement.** `--by` accepts any live task of the project, any detached job "not dead" (one that finished last week is not dead) and any cloud run (failed or old). Only an id that does not exist is refused, so the work can stay undone (O-01a, X-14). | design:53; spec:217-219, 227-231 | HYDRATED | R7d (R7.2) |
| G-07 | High | **A detached job without a wait is not a task.** The scope includes detached jobs and cloud runs, but no requirement says what the list of tasks is, and the present list has only helpers and commands below the process of the session. D1 also takes a detached job for cut when its session process ends, and it survives that by design: an open case for work that is alive. | proposal:41; design:27, 90; reviews:189-217; `heavy-job`:6884 (its record already has the session); waits:604-619 | HYDRATED | R0 (R0.1) |
| G-08 | High | **A small edit restarts the clock.** One more option in the command, or another title for a helper, is a new goal. Stopped at 14 and launched again so, for hours, nobody is told. `--by` cannot link them: it is accepted only for a case, and before the review there is none. The settled rule is that the clock follows the work across labels and edits; D9.4 lists part of it as a weakness. | spec:29-30, 203-207; design:29-30, 53, 115 | HYDRATED | R1b (R1.1); D9.4 and D9.5 declare what is left |
| G-09 | High | **Two different pieces of work are one goal, and one closes the case of the other.** The folder is taken out of the command and the goal is of the project. A generic test order of another session in another worktree inherits the minutes of a killed one, and closes its case ("the same goal is alive again"), with the work of the first undone. The risk table says that the error "stops nothing"; it closes. | spec:29-30, 217-219; proposal:86; design:20-23 | HYDRATED | R1b (R1.5) |
| G-10 | High | **An extended test is not looked at again until its new limit.** A running test is due only past its limit or in a loop. A build that advances at 30 and declares 120 can hang at 35 and nobody is told for 85 minutes. For other work the review is refused, but the supervisor hears only at the new limit. | spec:84-88, 188-189, 191-195; design:36-40 | HYDRATED | R6 (R6.4) |
| G-11 | High | **The end of a test makes a healthy helper late.** While a runner executes, the limit counts its time; when it ends, the common limit of 30 minutes of age applies again. A helper that wrote for 10 minutes and tested for 25 is past its limit the moment its test passes, and `correcto` is refused. Today the tested minutes are subtracted. The same happens to an order that installs, builds and then tests. | spec:40-41, 52-54, 84-88, 146-148; reviews:232-235, 250 (`tested`) | HYDRATED | R2 (R2.7) |
| G-12 | High | **The limits were not measured on helpers, and they hit healthy ones.** The figures of D8 are jobs of the queue. Of 1,101 helpers of the last 10 days on one machine without a pause of 15 minutes, 269 lasted more than 30. Each needs an extension asked for in advance, or its supervisor is told in the same minute as its session. Past 120 no exit is left but ending it: the supervisor cannot extend either, and its turn is held at every step. | design:99-100; spec:40-41, 188, 263-267, 292-294; count made for this review over the transcripts | HYDRATED | R2, R6b, D8 (R2.6, R6.5) |
| G-13 | High | **Work that only reads never advances.** A review, a search or a check through a browser gives no file and no order "that did work". `correcto` is refused at 15 and its supervisor is told at 30. The inventory counts a new file read as a step and gives a helper 120, so the two changes give opposite answers on one helper. With the rule of today, 101 of those 269 helpers had a stretch of 15 minutes without progress. | spec:116-118, 319-323; `stalls.py`:76-94 (any other tool is `read`); inventory spec:283-286, 320-324, design:154 | HYDRATED | R4 (R4.5) |
| G-14 | High | **Normal work is refused as a loop.** `correcto` is refused when the task "repeats itself", whatever else advanced, and that has no definition. The present one is the same order four times or the same error three. A helper that edits and runs the same test does that: 96 of the 269 long helpers have the hint when their whole life is read, which is an upper bound. R4.3 also denies progress to who writes files while a test keeps failing. | spec:128-130, 138-142, 146-148; reviews:31, 270-279 | HYDRATED | R4b (R4.6) |
| G-15 | High | **A loop that changes its words passes for work.** Any new line without its numbers is progress, and any file written by a helper is too, the same one again included. Such a loop is approved at 15, extended by its own session and kept to 120. D9.1 declares it only for tests, and it is O-03a and X-08. | spec:116-118, 170-172; design:109-110 | HYDRATED | R4b, R5 (R5.4); D9.1 |
| G-16 | High | **A hung test launched again starts from zero.** R1 adds the cut tries to the age, but the limit of a running test counts "the time it has been executing", without saying whether earlier tries count. Read as this try, a test killed at 29 and launched again is told only at 120. | spec:5-7, 52-54; design:36-40 | HYDRATED | R2b (R2.9) |
| G-17 | High | **Nobody can extend in a session without a supervisor, nor the tasks of a supervisor.** Work that cannot be measured, and a service after its first limit, can be extended only by "the supervisor of that session", never by the session of the task. In those two cases that party does not exist, so a healthy task is told every 15 minutes until it is stopped. Nothing says either who hears at the limit without a supervisor. | spec:170-172, 188-189, 302-305; design:58-61 | HYDRATED | R6b, R10 (R6.6) |
| G-18 | High | **A test that waited in the queue is late when it is healthy.** The requirement counts executing time; the design adds a limit of 120 "in total age", and R2 says "whatever was declared". A test that waited 100 minutes and has run for 20 is past every limit, with no extension left. In the history of the queue 82 of 3,084 finished tests passed 120 with their wait, and none executed that long. | spec:40-41, 52-54, 188; design:40; history of `heavy-job`, counted again for this review | HYDRATED | R2b (R2.8) |
| G-19 | High | **A name still gives immunity (O-03d).** R2c says that it gives nothing, and the design reuses two readers that go by names. `tests_in` accepts `npm test`, `make build` or a file `test_x.py` whatever it does: no review at 15 and up to 120 with an extension. `own_watcher` drops from the list any command whose text has `supervisor-lock wait` or `review`, with whatever else it runs. | spec:70, 72-76; design:10; reviews:39-46, 108-120, 146-157 | HYDRATED | R0, R2c (R0.3, R2.3) |
| G-20 | High | **The other change does not take all that is sent to it.** Other machines: it does not see them. A paused project: it tells nobody. A process without a session: told, never removed, and without a supervisor only to the owner, while O-01c asks that it goes by itself. The supervisor that fails too: found there and recovered by a third change that the proposal does not name; until then the owner hears at 60. And it ships in shadow, telling nobody. The exclusions are settled; the words "covered by the inventory" are not true for these. | proposal:45-48, 54-72; inventory design:271-276, spec:851-853, 888-889 | HYDRATED | proposal, "Orders and where they are met" |
| G-21 | Medium | **Session and supervisor hear of a long test in the same minute.** Before its limit a running test is not due, and at the limit both are told. The one that launched it does not answer first (O-02a). | spec:62-66, 84-88; design:38; proposal:33 | HYDRATED | R9 with a grace of 5 (R2.2) |
| G-22 | Medium | **A hung command inside a helper is nobody's here.** It is part of its helper; if the helper goes on writing, the command is never judged. And a hung test below a helper gives the whole helper the limit of a test. The combination is not mentioned. | reviews:189-191 (a command of a live helper "is part of that agent"); no scenario for it. The inventory has a row for it, and tells 20 minutes later than its own steps (inventory design:189-191) | HYDRATED | R0, R3c (R3.4) |
| G-23 | Medium | **A case that was corrected cannot close below the limit.** After `bucle` the helper is corrected and advances. R5 accepts the next `correcto`; R7 lists the only four ways to close and that is not one. "Until the program sees a change" does not say which change. | spec:146-148, 199-201; design:47-54 | HYDRATED | R7 (R7.5) |
| G-24 | Medium | **One queued job, two signals and two records.** From 60 minutes `QUEUESTALL` and `TASKOVERDUE` ask the same supervisor about the same job, each holding its turn, and a valid `queue-exit` is not among the ways to close the case. 345 of 5,214 admitted jobs waited more than 30 minutes. | spec:199-201, 263-267, 292-294; fairness delta:4-8, 42-44; fairness base:98-101; history of `heavy-job` | HYDRATED | fairness delta, "One signal for one job" |
| G-25 | Medium | **The exit `other-work` refuses what its own text asks for.** The hook tells the supervisor to say which session or task it launches meanwhile. The new rule only looks at the session that launched the job, so real work in another session is refused; and a job whose session is closed has no exit left but the cloud. | fairness.py:185-191 (origin/main); fairness delta:42-44; tasks:15 does not name that text | HYDRATED | fairness delta, `--by` |
| G-26 | Medium | **`REVIEWLATE` can no longer appear where its scenario puts it.** With a grace of 15, a review due at 15 is late at 30, which is the limit, where `TASKOVERDUE` takes its place. The scenario "due for 15 minutes, one line names that session" contradicts R9. | spec:263-267; design:105; `detect-stalled-child-agents` spec:78-86 | HYDRATED | R9: `REVIEWLATE` retired |
| G-27 | Medium | **The turn of the supervisor is held from a file that may be old.** The watcher ends when it speaks, so during a turn of more than 15 minutes nothing refreshes the file and the turn is let go with a case open, against R9c. In a shorter turn it is held for a case already closed. | design:73-75; spec:292-294 | HYDRATED | R9c (R9.6) |
| G-28 | Medium | **A second task waits for the step of the first.** There is one line for each session every 15 minutes. A task that passes its limit a minute after the line reaches the supervisor at about 45, the edge of O-02b. | spec:263-267, 276-280 | HYDRATED | R9 (R9.5) |
| G-29 | Medium | **Nothing says what a service is.** It gets 240 minutes, no review and no need of progress for its first limit. If the session says it, anything hung is a service; if the name says it, R2c is broken, and the present list lacks common servers, which would then be told at 30 without a way to extend. | spec:40-42, 86-88, 189; design:101; `stalls.py`:37-39 | HYDRATED | R2d (R2.11) |
| G-30 | Medium | **A helper silent for three hours leaves the list.** The reused reader drops it, so it is taken for ended without a notice, that is, cut; a helper still hung could then be closed with a sentence. The inventory found the same in its own review. | `stalls.py`:22, 225-233; design:11, 26-27; inventory GAPS G-01 | HYDRATED | R0 (R0.2) |
| G-31 | Medium | **Clauses that no scenario can make fail.** No scenario for: 120 "whatever was declared"; the reach of an extension for other work and its second one for a service; the 120 of a parked task; the silence in a fallback episode; an exit to the cloud in R7; a restart; a relay of the supervisor with an open case (X-11). In VERIFY the share of refused healthy reviews has no threshold, and O-02c and the combined cases of the orders have no row. | spec:40-41, 188-189, 241-243, 364-365; VERIFY:31, 40-48 | HYDRATED | R6, R6b, R8.3, R14.3, R7.7, R10.2; VERIFY |
| G-32 | Medium | **The limit of a session has two homes.** The inventory says that this change takes its R11 out and that R5 asks the other package. Here R11, its key and its task are still written. This change is integrated first, so when it lands there is no package to ask. | spec:313-329; design:103; tasks:13; inventory design:149, 173-174, 291, proposal:74 | HYDRATED | R11 left for the inventory |
| G-33 | Medium | **The one that stopped the work can say that it was not needed.** A written reason is a settled exit; who writes it is not said. Here any session closes its own case with one sentence, and the inventory refuses it from the session that owned the thing. It is one of the shortcuts of the orders: to trust the one that is asked. | spec:217-219; design:111-112; inventory spec:761-774 | HYDRATED | R7e (R7.9) |
| G-34 | Low | **Told at 30 or not.** R9.1 tells the session at 15, 25 and then every 15 minutes; D2 and R3 tell it at 30 too. | spec:86-87, 273-274; design:36-39 | HYDRATED | D2, R9.1 |
| G-35 | Low | **Quick failures shorten the usual duration.** A run that fails in seconds counts, so after three of them a suite of 50 minutes has a limit of 15. Rare: 4 of 479 queue runs with three earlier ones of their label passed twice the median. | spec:52-54; design:21-22, 26 | HYDRATED | D1: only runs that ended with 0 |
| G-36 | Low | **"Ordered" for the 60 minutes of a session.** None of the four orders has that figure; the case O-01b uses 30. | design:103 | HYDRATED | left with R11 |
| G-37 | Low | **A dead holder does not always free its slot.** The slot stays held while any process of its tree lives, although the wrapper is dead. | proposal:69; `heavy-job`:13-16 | HYDRATED | R9b; proposal, O-03f |
| G-38 | Low | **A common piece without its row.** Taking wrappers, options and redirections out of a shell command is more than a few lines, and three readers of the package already do part of it. | design:7-16, 29-30; `stalls.LEAD`, `reviews.alike`, `waitparse` | HYDRATED | "Reuse" |
| G-39 | Low | Many repeated notices could teach a supervisor to skip them: a line every 15 minutes, with its turn held twice each time, has no end. | No record of it yet | INFERENCE | Measure in the observation |

## The cases of the orders

| Case | Result |
|---|---|
| O-01a | scenarios R3.1, R9.1; broken by G-01, G-05, G-06, G-08, G-10 |
| O-01b | R11 here at 60; the inventory at 15, once it is `on` (G-20) |
| O-01c, O-02c | not here; the inventory tells, and does not remove or recover (G-20) |
| O-01d, O-01e, O-04a, O-04d | by hand or by observation, as the proposal says |
| O-02a | R3.1; not for a running test (G-21) |
| O-02b | R9; edge in G-28 |
| O-02d | R3.1 while the process lives; not after a restart (G-03), nor for a detached job (G-07) |
| O-03a | R4.1, R5.2; G-15 |
| O-03b, O-03c | R2.1 for a known suite with readable output; G-02, G-10, G-11, G-16, G-18 |
| O-03d | R2.3; G-19 |
| O-03e | R5.1, R5.2; no gap of its own |
| O-03f | R2.4, R9.4; G-04, G-18, G-24 |
| O-04b | R7.5: the text asks for it, nothing checks it; accepted, because nothing here stops a process |
| O-04c | R14; G-09 is the exception |

## Checked, no gap

- Reviews, notices, relays and queues do not move the age of a goal that keeps its command (R1, R1.4).
- Killing at minute 31 keeps the case open, and the times of R7.1 agree with the steps.
- The table "Current behaviour" of the proposal agrees with `origin/main`: any verdict resets the clock, a wait is no task, the hook
  ends without live tasks, `queue-exit` asks for 20 characters.
- The durations of tests were counted again: 46 over 30 minutes, 12 over 60, none over 120.
- A useless wait for something that ended (X-07) is a task and reaches its limits; `DEADWAIT` sees it too.
- `heavy-job wait` that times out gives 124 and `cloud-tests wait` 75: both are cuts in D1.
- "Reuse": the other rows have their search and their reason; nothing comes from another repository.
- `openspec validate --strict` accepts this change and `detect-stalled-child-agents`.

## Second round: the first delivery, judged and attacked

The code was compared with this specification by somebody who wrote neither, and attacked by another. Both rejected it. The author of the
specification ran the attacks and probes again on the same tip, with the same result, and read the lines of the findings marked "read".
**S**: the specification was wrong or silent. **C**: it was right, and the code or a test was missing. **W**: left for later by design.
**X**: not a fault. Findings that both made are one row. The amendment has had **no independent review yet**.

| ID | Class | Finding | Seen | Where it is now, or why it is no fault |
|---|---|---|---|---|
| F-01 | S | Three equal orders at the start stop a helper's progress for ever | run | R4d, R4.11 |
| F-02 | S | Chains of waits that end with 0 and any line are "results" and start the clock again | run | R1d, R4c, R1.10 |
| F-03 | S | A loop left behind with `nohup` is on no list | run | R0d, R0.7 |
| F-04 | C | A program beside a watcher, joined with one `&`, is left out with it | run | R0b, R0.3 |
| F-05 | C | Helpers of a workflow, two folders below, are not seen | run | R0, R0.4 |
| F-06 | C | A helper silent for 48 hours leaves the list as a result | run | R0e, R0.2 |
| F-07 | C | So does one whose record is deleted or half overwritten | run | R0e, R0.9 |
| F-08 | S | The same error from orders written differently, and polls that answer `pending`, are progress until 120 | run | R4c, R4d, R4.9, R4.12 |
| F-09 | S | A clock that goes back three hours silences everything for three hours | run | R1e, R1.12 |
| F-10 | S | Silent `behat` and `bats` are not known as tests | run | R2c, D12, R2.13 |
| F-11 | X | A `pytest` that advances, without history, is told at its limit | run | the limit ordered for a test nobody knows. Its session gives it time with the progress measured (R6), and nothing is stopped |
| F-12 | X | What held: one new word a minute, a silent chain, the session that dies, approvals until 120, two supervisors, a silent `pytest` of 7 minutes | run | no fault. The first is now told at 30 instead of 45 |
| F-13 | S | One record that cannot be read breaks the whole look of the session | run | R13, R13.4 |
| F-14 | S | Two texts in turns are accepted without end | run | R5, R5.6. The verdict still rests on what was measured |
| F-15 | X | The queue may call a healthy silent test of 7 minutes "stalled" | read | it cannot: `vitals_verdict` says `unknown` until the job has run for 600 seconds, and also without a real window of processor time. Outside this change |
| F-16 | W | Errors of the provider and their causes | read | task 20. Nothing claimed them |
| F-17 | W | A helper that ended without a result is recorded as one | run | it did claim more than was true: `SV-WORK-CASE` says that what was cut stays open. Brought to the first delivery (R7c, R7.8) |
| F-18 | S | R2.5, R2.6 and R6.5 say one minute and R9 another | run | one rule, D2; every scenario with its minute |
| F-19 | S | A command that hangs below a helper that writes reaches the supervisor at 125; so does one moved to the background | run | R0c, R0.5, R0.6 |
| F-20 | C | The case of a session that ended goes silent when its file is cleaned after 48 hours | run | R7b, R7.10 |
| F-21 | C | An argument makes a test: `python3 wait_forever.py jest` | run | R2c, R2.3 |
| F-22 | C | A busy file (`TimeoutError`) is never counted as a look that failed | read | R13, R13.3 |
| F-23 | S | One line at the start is worth 15 minutes | run | R4, R4b, R4.8 |
| F-24 | C | R2b: the most that a test may last, without a test | read | R2.12 |
| F-25 | C | R2d: the most that a service may declare, without a test | read | R2.14 |
| F-26 | C | R4: "unmeasured", without a test | read | R4.7 |
| F-27 | C | R5: no processes left, without a test | read | R5.5 |
| F-28 | C | R6: the most that may be declared, without a test | read | R6.7 |
| F-29 | C | R6b: the supervisor gives time to a service, without a test | read | R6.8 |
| F-30 | C | R7e: a generic reason, and nobody above, without a test | read | R7.11, R7.12 |
| F-31 | C | R8: its end after `queued_exit_renew_min`, without a test | read | R8.3 |
| F-32 | C | R9b: what launched it is gone, without a test | read | R9.8 |
| F-33 | S | R1c leaves helpers out of "waited by the clock", and its test passes without the rule | read | R1d, R1.7 |
| F-34 | S | `SV-REVIEW-OWNER` lost its period, and declared services lost their review; parked work too | read | R2d, R3, R8, D14 |
| F-35 | S | `SV-REVIEW-BACKUP` lost the review that nobody attends below the limit | read | R9, R9.7, D14 |
| F-36 | X | `SV-REVIEW-EXEMPT` was reworded | read | it asks for more than before |
| F-37 | S | The proposal of `detect-stalled-child-agents` gives a grace that is not the default | read | corrected; its last requirement too |
| F-38 | C | Tasks 1, 9 and 12 ticked without their proof | read | unticked; tasks 1, 12 and 13 ask for the output |
| F-39 | W | Real records of a stop, real `/proc`, a hook that wakes a session, a real `Monitor`, limits of several hours | read | `VERIFY.md` had them as pending. Nobody claimed them |

| Class | Count |
|---|------:|
| S | 15 |
| C | 17 |
| W | 3 |
| X | 4 |

## Pending count

The first round. The rows of the second one are all in the specification, and none is in the code.

| Metric | Count |
|--------|------:|
| FACT pending hydrate (`/mejora-tarea`) | 0 |
| HYDRATED (spec OK; `/aplica-tarea` only) | 38 |
| of them Critical / High / Medium / Low | 3 / 17 / 13 / 5 |
| Non-blocking (INFERENCE / REJECTED / ALREADY / UNKNOWN) | 1 |

## Verification (this document)

- **Verified:** each row against the lines it cites; the figures of the queue from its own history, and those of helpers from the
  transcripts of one machine, with the progress and loop rules of `origin/main`.
- **Not verified:** nothing was run or provoked. How often each case happens is known only where a figure is given. The count of
  reviews in the proposal (1,170 of 1,215) was not repeated.

Gaps pending (mejora + apply): 0

## Third round — independent review

Text only, the amendment at `231f098f`, by somebody who wrote neither. No code was judged and no suite was run. Lines are of
`specs/bounded-background-work/spec.md` unless said. Figures are from the transcripts and processes of one machine, read only.
Verdict: **NOT READY**.

| ID | Where | Pending | Seen | What closes it |
|---|---|---|---|---|
| T-01 | R2 176, R5 432, R6 474, R6b 504; against R9.7 675 and R15 813 | A helper or command that advances and is first answered after 30 is past its limit: `correcto` is refused, `--expect-min` is for tests and services, and R6b lets the supervisor give time only when unmeasured, past 120 or to a service. No exit until it ends, told every 15. R9.7 expects the answer at 42 to silence it, and R15 expects the supervisor to give time | read | the supervisor may give time to any work past its limit; R9.7 rewritten, or R5 says when a late answer is accepted |
| T-02 | R0e 66, R7c 575, design D1 | All 56 helper records of workflows end in a `StructuredOutput` result, with no final text and no notice in the session's record: each is an open case, or never leaves. Their end is only in `subagents/workflows/<wf>/journal.jsonl` (`result`, `agentId`), which nothing names. 94 more, notified `completed`, ended with `SubagentHandback` and no text | run | name the three ends (notice `completed`, hand-back, journal `result`); a scenario with records of that shape |
| T-03 | R1 83, R1c 118, R1d 141 | Waits that are not `sleep` nor a loop still restart the clock: `timeout 840 tail -f x \|\| true`, `inotifywait -t 840 f \|\| true`, `python3 -c 'import time; time.sleep(840)'`, each launched again. Code 0, no review owed yet, so a result. Nobody is ever told | read | a try that is not a test and ends without news adds its time to the next one, whatever it waited with; a scenario |
| T-04 | R4d 402 | A loop of results ends only when something is written or an order brings news. A helper that ran `git status` three times and then only reads (a reviewer, as in R4.5) has no progress ever and is told at 30 | read | a first read ends it too; R4.11 also with a helper that only reads |
| T-05 | R4 337, R4b 367 | "New content written" and "read for the first time" are not defined. The easiest path keeps the hash of the arguments of a write, so one byte, or the time written each minute, is progress until 120 | read | the cleaning of R4c applied to what is written and read: progress only if a new line is left. It can be built from the records. With this, D9.2 is acceptable |
| T-06 | `VERIFY.md` 69, design D8 and D9.1 | "3 of 2,107" counts jobs of the queue, not background commands. In 14 days: about 7,600 commands besides watchers, 880 ended with 0 after more than 30 minutes (558 waits for the queue or the cloud, 87 `heavy-job run`, 81 `sleep` or loop, 154 others and servers, up to 35 a day; how many print a counter cannot be recovered). The 5 % check takes only tasks "inside their limit", which leaves all of these out: it cannot fail for them | run | measure every task that ended with 0, of any length, and set the most notices a day |
| T-07 | R0d 49, D13 | The mark exists in loose processes (checked). But of 14 marked trees alive now, 6 are helpers of a browser, of the application or of git outside `window_programs` (16 h old but one), and 5 are pollers of `cloud-tests`: tasks past their limit from the first minute, told every 15 | run | leave out what a window program or the application started and the toolkit's own pollers, or list only what matches a command the session ran; R0.8 with those processes |

Closed by the text: the five blocking items of the second round (helper commands R0c; the banner line R4b; the case of a dead session
R7b; `&` and the argument names R0b and R2c; the contracts D14, which still need the owner's yes), and of the attack: the `&`, the silent
helper, the lost record and the clock that goes back. Accepted as declared: telling at 30 of what never measured anything (the order
prefers to ask), a process that drops its environment (D9.8), a clock that jumps forward, and the four rows of class X.

Not pending, but without a scenario that can fail: the second end of an error loop (R4d), a helper with its own background work alive
(R7c), and what a detached job covers (R0d).

Pending of this round: 7.

### Where each one is now

Written by the author of the amendment. None is closed until somebody else has read it.

| ID | Requirement | Scenario that can fail | Left as a limit |
|---|---|---|---|
| T-01 | R5 (a late `correcto` with progress of the last 15 minutes, up to 120), R6b (the supervisor, any work that advanced or that could never be measured), design D2 | R5.7, R6.9, R9.7 | D9.11 |
| T-02 | R0e and R7c, with the fields of each kind in design D1 | R0.12, R7.13 | names of fields of the application: without them, the helper stays on the list |
| T-03 | R1d, for any try without a test and without news | R1.13 | D9.14 |
| T-04 | R4d | R4.15, R4.16 | — |
| T-05 | R4, with the cleaning of R4c on what is written and read; design D13 | R4.13, R4.14 | D9.2 |
| T-06 | R2e (a wait takes the state of its job), R8b (a queue that moves), design D15 | R2.15 to R2.17, R8.5, R8.6; `VERIFY.md`, four rows with a ceiling | D9.12, D9.13. By hand the share is 6.1 % at most, over the ceiling of 5 %: only the program, which sees the counters, can say |
| T-07 | R0d, with the table of design D13 | R0.8, R0.10, R0.11 | a poller that outlives its run is for the inventory |

R9.1 changed with T-06: behind a queue that moves, the supervisor hears at 30 and from 120, and not every 15 in between.

## Fourth round — independent review

Text only, `git diff 2d85f022 2407de2f -- openspec`. Verdict: **NOT READY**. T-01 to T-07 are closed by the text (R5.7 and R6.9; R0.12
and R7.13; R1.13; R4.15; R4.13; a check that can fail; the table of D13). The five blocking items of the second round stay closed.

Correction of T-07: the `cat`, `extension-host` and `chrome-native-host` seen then hang from a browser, not from `git`; its arguments
are one string and were misread. D13 excludes them; the program has to be read from the executable, not from the first argument.

| ID | Where | Pending | Seen | What closes it |
|---|---|---|---|---|
| U-01 | `VERIFY.md`, the first two ceilings; design D15; task 15 | What the recorded commands printed is gone, so a replay of those records sees no counter and gives the figures by hand: 6.1 % over 5 %, 18 lines over 8. Above a ceiling nothing is installed, so no record with outputs is ever made. The check cannot be passed as written | read | the program measures first in a mode that records what it would tell and sends nothing, over fresh records, and that is the gate; or the rule changes now. That counters alone take 18 lines to 8 is doubtful (inference) |
| U-02 | R8b; delta "One signal for one job" (second delivery) | With one `TASKOVERDUE` line at 30, "while it speaks of a queued job" silences `QUEUESTALL`, which today asks at 60 for a way out and holds the turn: nothing from 30 to 120. Its scenario "one signal names it" at 70 asks for that | read | behind a queue that moves, `QUEUESTALL` at `queued_exit_after_min` stays; the delta and its scenario say so |

Accepted: one line at 30 behind a queue that moves, with `QUEUESTALL` at 60 (U-02) and every 15 from 120 or once the queue stands still.
Words are never progress of a command; for a helper, new words count until they repeat, approvals end at 120 (D9.2). Not pending: a wait
repeated under 15 minutes that prints words never seen each time starts the clock again without that bound; real retry messages repeat.

Pending of this round: 2.

### Where the two are now

Written by the author of the amendment, and not closed until somebody else has read it.

| ID | Requirement | Scenario that can fail | Left as a limit |
|---|---|---|---|
| U-01 | R16 (it only records), R16b (the records switch it on), design D15, tasks 15, 17 and 18 | R16.1 to R16.7 | D9.15: nothing is protected by it until the check passes; notices for reviews that nobody answers are not measured before that |
| U-02 | delta of the queue, "The signal of the queue is never silenced", which replaces "One signal for one job" | R8.7, "Both ask, each at its minute" | — |

## Fifth round — independent review

Text only, `git diff bb77cabf cc7bb841 -- openspec`. Verdict: **NOT READY**. U-01 and U-02 are closed by the text: the check can be
passed or failed on new records and nothing switches on by itself (R16, R16b); `QUEUESTALL` is left alone (R8.7, "Both ask").

| ID | Where | Pending | Seen | What closes it |
|---|---|---|---|---|
| V-01 | R16, R16.1, design D9.15 and D15 | "It SHALL tell nobody" also holds back notices that need no measurement. For 7 days, and for good if a ceiling is not met (by hand, 18 lines against 8), the same hung work goes through as today | read | R16 lets the certain class below be told from installation, with a scenario of each while the change only records; R16.1 says so |

**Certain class**, true by what the program reads, whatever the work printed:

| Notice | Requirements |
|---|---|
| A try whose end left no notice and no record; one cut with the process of its session; a helper that ended with an error of the provider, an interruption or an empty text | R1c (that clause), R1.9, R7c, R7.7, R7.8, told by R9 |
| A wait for a job that does not exist, or that finished `task_review_min` minutes ago | R2e, R2.16 |
| Work older than `task_max_min` (a service, `service_max_min`), whatever was answered, a test included | R1, R2, R5 (past the most), R9 |
| A look that fails twice | R13 |

The third row is the backstop of the owner's case, work that sat for hours while every review was answered. It is rare: of 6,539
background commands that ended with 0 in 14 days, 53 passed 120 minutes, about 4 a day in all projects (9 passed 240). It is a true
notice also when the work is healthy: only the supervisor may let it go on. A helper that closed while its background command goes on
(R7.13) and what the owner stopped (R7.6) are not in this class: either may be meant.

**Waits for the check:** the limit of 30 on work without a counter (R2, R9), time passed on to the next command (R1d), a test past its
own limit below 120 (R2b), a service below its most (R2d), progress and loops with their refusals (R4 to R4d, R5), reviews and lines of
queued work (R3, R8, R8b), loose processes (R0d), the third try (R15). "No output, no processor time, no child" is no certain sign and
no requirement uses it: a healthy wait looks the same, and R4b gives processor time no weight.

Pending of this round: 1.

### Where it is now

Written by the author of the amendment, and not closed until somebody else has read it.

| ID | Requirement | Scenario that can fail | Left as a limit |
|---|---|---|---|
| V-01 | R16a (the table of classes), R16 (the rest is recorded), R16c (a certain one that proves false), design D9.15 and D15 | R16.1, R16.8 to R16.14 | below 120 minutes, what hangs with its process alive waits for the check. The yes of the owner to the contracts is needed before installing |

## Sixth round — independent review

Text only (`2525d365..fb607602`), by the judge of the third to the fifth rounds, against the order. Nothing was run on code.

**V-01: closed.** R16 records only what R16a does not name; each row of the certain class has its scenario with the check not passed (R16.8 to
R16.11), R16.12 keeps out what only looks old, and R16c makes a false certain notice fail the check without silencing the class. A wait for a
finished or unknown job stays certain although R2e calls it a command like any other: the table of R16a and R16.9 settle it.

**The choice of the author: accepted.** Queued work past the most is a fact of the record of the job, so 120 is sound. Time passed on (R1d) rests on
comparing orders, and a loose process may have been started to stay: neither is certain. The cost is that a `nohup` loop is told by nothing new
until the check passes. Below 120 no certain sign of a hang with a live process exists, so the 30 minutes of the order wait for the check.

**The specification as it stands:** the five blockers of the first delivery, T-01 to T-07, U-01, U-02 and V-01 are closed by text. Of the nine
cases of the refuter, the first installation covers the ends and the age of 5, 6, 7 and 9; 2, 3, 4 and 8 are covered only once the check passes.

**To tell the owner, none of it pending:** the check may fail (by hand 6.1 % against 5 % and 18 lines against 8), and then the 30 minutes do not
switch on until the specification changes; the three reworded statements of D14 describe the switched-on behaviour, so while it records, those of
the backup and of the exemption are not yet wholly true, and the yes should be asked saying so.

Pending of this round: 0.

## Decisions while coding

Taken by the author of the second code, with the specification as the source. None changes a requirement.

| ID | Decision | Why |
|---|---|---|
| W-01 | The three contracts of D14 have new ids (`SV-REVIEW-OWNER-LIMIT`, `SV-REVIEW-BACKUP-REPEATS`, `SV-REVIEW-EXEMPT-LIMIT`) and the old ones are retired | `behavior_check` refuses another statement under the same id and no waiver covers that; an id that disappears can be approved |
| W-02 | `SV-REVIEW-BACKUP-REPEATS` says "past that limit it is told again" and names the queue that moves | R8b tells that work once and then from 120, and while the change records what is below the most is told once, as today: "every 15 until attended" would be false in both cases |
| W-03 | `READY-TO-APPLY.md` said NOT READY after the sixth round closed everything | the sixth round and the last commit of the specification say that it can be coded |
| W-04 | R16b and D15 amended **after the sixth review**: the records may be rebuilt by a replay in which whatever could not be measured counts against the rule | decided by the coordinator; a figure that is the most is enough to pass. The ceilings and the live hangs stay. An independent reader has to check it |
| W-05 | R16d added **after the sixth review**: at the limit, from installation, the session accounts for the work (product, time, hour), and the supervisor hears four facts | decided by the coordinator from the order: long work is judged, not accused. R16, R16.1, R16.10 and the table of R16a follow it. An independent reader has to check it |
| W-06 | In R16d a running test is asked at its own limit, not at 15 | `SV-REVIEW-EXEMPT-LIMIT`; the global rule says 15 for tests too, and the coordinator was told of the difference |
| W-07 | The latest hour is the minute in which the supervisor hears of the age anyway (`task_max_min` and the grace) | otherwise an hour given in good faith would be told before the limit that it respects |
| W-08 | The changes of the independent reading of R16b and R16d are in: the same rule and only what was known at each minute; the hour at most 30 minutes away; a later hour is told; the supervisor decides | accepted by the coordinator. With them R2.6, R4.11, R4.15 and two rows of D2 change: long healthy work is told at 60, when its first hour passes |
| W-09 | "Two reviews with nothing" counts what R4 measures, also the review at 15; "product" in the strict sense only changes what the line says | a helper that reads has to be told at 60 and a silent command at 30: with the strict sense both would be told at 30 |
| W-10 | `--expect-min` (R6) is not an hour of R16d: a running test with measured progress keeps its 120 minutes | it needs a counter that grows and ends after 30 minutes without it |
| W-11 | Parked work (R8) is asked as R8 says and is not told by R16d while there is other work | R8 says that the supervisor is not told |
| W-12 | While the change records, the review that is installed today speaks with its own code and texts, and the new engine only adds the certain notices and the account; once the check passes, the engine speaks alone | it is the only way in which R16.1 can be compared text by text with the program without the change |
| W-13 | One wake-up of a session names everything that it owes at that minute, also what is due a few minutes later in the same look | R3.4 asks for one text with the two; waking it twice costs a turn each time |
| W-14 | A wait for a job that finished or does not exist is a class of its own only while the change records; once it speaks it is a command like any other | R2e, last sentence, and R16a |
| W-15 | `correcto` is accepted for a running test past its own limit when it advanced in the last 15 minutes, and its hour is its limit from then on; it ends before when 30 minutes pass without progress | R5 and R16d: "an hour given SHALL be the limit of the work from then on". The code refused it always |
| W-16 | What is new in the end of a command in the background is compared with what its thread saw before, and not with what its goal printed | R4c: "that no order of that thread gave before" |
| W-17 | The notice of an hour that passed does not move the minutes of the one rule: the age is told at 130 although an hour was told at 120 | R2.6, design D2 |
| W-18 | The time of a helper in a test of its own, in its turn, does not count as its age; all of it together at most the common limit of a test, so that one test after another does not hide a loop | R2 |
| W-19 | When what is owed stops being owed (moved to the cloud, its turn came), what is owed later begins with its own grace | R9: owed since it became due |
| W-20 | Work set aside that stops being so is owed from that minute, and the supervisor is told after the grace also above the most | R8.3: 145 and not before |
| W-21 | What nobody saw ending was cut after the last look that saw it alive, and by the next one: that minute starts the 15 of R7.7 | R7c |
| W-22 | Found by the tests of `main`: `REVIEWLATE` had been taken out of the events that wake a supervisor on guard, and was silent for work already named by the limits; the review of a session was silent in the same way. While the rule is only recorded the three are as before, and the account is asked beside them | R16: every control that exists works as before |
| W-23 | The record says of each loose process that a notice names whether nobody launched it as work, read below the shells that start it, where the list does not look | the list leaves out what it recognises at the top of the tree: with the same look the ceiling of D15 about trees could never fail. Without one notice about a loose process, `limits-check` says that it has no data for that ceiling |
| W-24 | Once the limits speak, each real `correcto` is recorded with what refused it. One that only lacks its words or its account (R16d) is written as `account` and does not count in the 5 % of refused answers | D15: a question about long work is not a claim that it hangs |
| W-25 | A look that fails is recorded as a certain notice with the kind of its error, without its text | R16c; the text of an error may have paths |
| W-26 | The simulated machine of the tests is prepared once in each process and restored from a copy for each test | three starts of the program for each test were two thirds of the processor time; what each test asks is the same |
| W-27 | `limits-check` gives apart the work of which nobody can say whether it advanced, with the percentage of the rest beside it; what lets the notices be switched on did not change | R16b and R16.20 count what could not be measured against the rule. Taking it out of the figure would loosen that lock: it needs the specification changed, and read by somebody else |
| W-28 | While the rule only records, `correcto` is refused only for facts: the age past the most, a wait for what ended or does not exist, an account without its data at the limit, and, as in `main`, the same text as the one before. Without progress, in a loop or past its limit, it is accepted, and what the program measured is kept beside it | R16, R16a. The replay refuses far more than the ceiling, so the other reasons cannot refuse yet |
| W-29 | In a replay, a helper that answers again after it closed is another time, also when what woke it was not kept | the hours between one and the other are nobody's work; the watchers see that helper as ended |
| W-30 | A helper session that waits with the order of the toolkit made for it is a watcher, also when that kind of session is switched off on the machine: it is not told | R0 leaves the watchers out and says nothing of a kind that is switched off. **Open**, to decide in the specification. One that waits in any other way is told at 40 (`RealCasesTest`) |
| W-31 | That a branch left behind the commit of a run is not detected as such: the wait and its run are told when they reach their limit, as any other | no requirement names it. Since today `cloud-tests` itself expires one that is still in its queue and that nobody waits for; one that somebody waits for is not. **Open** |
| W-33 | The job that executes on this machine a run of `cloud-tests` is not a piece of work beside its run | R0c; the text of the job has the key with which the run is written. `test_a_run_that_this_machine_executes_is_one_piece`, red first |
| W-34 | A run that `cloud-tests` itself left out (`expired_reason: outdated`: nobody waited for it and its branch had moved on) ended without a result and was not cut | R1d: it opens no case and counts no try. Any other expiry is a cut. `test_how_a_job_and_a_run_end` |
| W-35 | `reviews.sweep` removed everything older than two days, and a folder of the same place ended every watcher in silence. It leaves the folders; the ledger of a project stays while it has an open case, or 30 days; an error of the sweep, or of up to 29 looks in a row, does not end the watcher | R13, R7.10. `test_cleaning_keeps_folders_and_open_cases` and `test_an_error_does_not_end_the_watcher_in_silence`, red first |
| W-36 | A loose process older than `service_max_min` is certain: somebody gives an hour and a reason, or its supervisor is told, once for each hour (R16a, R16.23 to R16.25) | decided by the supervisor of this change from the order of the owner. Once the limits speak, one that nobody answers for follows the repeated notices of R9, because `SV-REVIEW-BACKUP-REPEATS` (D14) promises them; an hour given silences both modes |
| W-37 | Of a session that is in no list, the project is the one of its file, or else the one of the folder of the process | R16.25. A process that changed to a folder of another project, of a session that was never looked at, is told there; one in a folder outside any project, to nobody: it is for the inventory |
| W-38 | Who signs the hour of R16e is read in the record that the CLI writes of the call, not in the payload of a hook | the CLI writes that call before the command runs, the code already finds so who launched something, no hook has to run before every command, and without the record nothing is signed. It may come a moment late: it is looked for during two seconds |
| W-39 | The hour of the owner counts from the most of the age, not from who was told what | also a session that ended, and a project that nobody supervises, get to the same end |
| W-40 | Within the hour that somebody with the right to gave, no limit is past: `correcto` is accepted without measured progress too, never with a loop or without processes; the session is asked every 15 minutes | decided by the coordinator after the second attack: every answer was refused and the text said to cut the work. Who gave the hour answers for it, and it is in the periodic report |
| W-41 | The supervisor that gave an hour hears nothing before it **while the session answers**. A review that nobody attends reaches it after the grace also within the hour | `SV-REVIEW-BACKUP-REPEATS`: "A review left unattended for the grace reaches the supervisor". Its own decision attends the review that was owed then |
| W-42 | A session died by itself when its process is gone and the CLI left its record (`sessions/<pid>.json`) of this boot behind | read on this machine: after many closings, stops and two account switches in one boot no record was left of a process that is gone, and 32 of an earlier boot, where everything was killed, were. A session killed by hand with no time to end looks the same. A reboot is not told: the whole machine ended. A project that nobody supervises has no periodic report: the line is read when somebody supervises it within a day, and after that its supervisor is told of the case, as of any other (R7b) |
| W-43 | A record that cannot be read does not end the look at the rest; that task is told as one that cannot be looked at, and who launched a command is asked again | R13 |
| W-44 | The owner has a key for each work in the notice center, and only what could be looked at is withdrawn | the center groups, waits for him to be there and takes away what is over; a look that fails says nothing about what it did not see |
| W-45 | LIMIT: a project without a supervisor has no periodic report, so nobody reads the line of a cut unless somebody supervises it within the day | accepted as it is: no notice more for the owner; after that day its supervisor is told of the open case as always (R7b) |
| W-46 | The chain of who launched whom is read from `parentAgentId`, in the record that the CLI keeps of each helper | on this machine the 176 helpers launched by another have it, and the record of that other is there. A helper whose record has gone is not known to be below anybody |
| W-47 | A helper of the thread that launched a command may sign for it | R16e lets another agent of that session sign, also one that the main thread launches for it. No chain tells an honest one from another |
| W-48 | LIMIT: no daily cap for the notices of the owner | found by the attack: four hangs at different hours gave four notices the first day and four the next. The center shows them in one and pops up for each new one. Since R16f the next day has none: one for each piece (W-53) |
| W-49 | LIMIT: when the owner's own record (`reviews/owner.json`) cannot be read and nobody supervises the project, nobody hears | found by the attack. The other records that cannot be read are told (R16.31) |
| W-50 | LIMIT: the command cut with a session that was closed, in a project that nobody supervises, is told to nobody | the process is gone, so nothing hangs; same root as W-45 |
| W-51 | LIMIT: the session is asked every 15 minutes about work already justified | 11 wakes in the case of the attack. The frozen text asks for it; to be measured in the week of observation, and the text that would change it is below |
| W-52 | BLOCKER, closed: nothing ended a work that always showed something new and whose supervisor extended it each time. With `--expect-min`, without a reason, it was still accepted at minute 1780 and the owner never heard; with `--decide justified`, 4 hours each time, still after 60 hours | found by running the case, on `b5b31bae`. The limit belongs to the work and not to each signature: R16f, R16.37 to R16.41, `test_background_total`, red on `b5b31bae` |
| W-53 | After the total the work is cut: it is no question for the owner. He hears once for each piece of work, 60 minutes after it, that the supervision failed; the notice of each 24 hours is gone | decided by the coordinator of this change; he has complained of repeated notices. In a project that nobody supervises there is no periodic report (W-45): the notice itself stays in the center until the work is closed |
| W-59 | One notice for each piece, and the center brings back what he opened himself and left undecided for 24 hours | that is the rule of the center (`notice-center`), only after his own press, while the work still goes on, and «leave it as it is» ends it. The supervision sends it once. Sending it as informative would end it too, but then it leaves the screen by itself |
| W-54 | His order is named by the id of his message, and the program does not judge what it says | he writes all day about other things in those sessions, and a question about the delay would open the work again. LIMIT: an agent may name a message that speaks of something else. That is why it is kept whole and shown to him, and gives one hour, once. An answer to a dialog is not accepted: its record is a result of a tool, and not something that he typed |
| W-55 | The same work is the same goal (R1b): the command without what changes, or the title or the order of a helper, in one worktree | LIMIT: the same work with other words, or in another worktree, begins anew. It is what the cut asks for (split it, or give another what is left), and no rule of words tells one from the other. And a helper that gives its answer and is woken again begins anew with each order: that answer is a result |
| W-56 | Three states for a merge, a rebase or a deploy: proved, in doubt, neither (R16f). Proved asks for the whole order, for what git leaves open in the folder (no older than `task_max_min`), or for `deploy_patterns` of the piece `fallback-mode`, which is the list of deploys that the toolkit already has and to which each machine adds its own | the gate of unattended deploys is not in this repository, so nothing here depends on it. LIMIT: a deploy that no order nor name mentions (`vercel --prod`) is told to be cut, like any other work; the same text, in the line, at the end of the turn and to its session, says to look first that it is not in the middle of one. And one that is proved and hangs is never told to be cut: only the notice to the owner, an hour after its total, says it |
| W-60 | The messages already used are in one table that nobody cleans | it grows by one line for each yes of his after a total. LIMIT: whoever deletes that file makes them usable again, while the work that they name is later than its total. Two equal messages in less than 10 minutes are one: the CLI may write one twice, and a second yes with the same words has to wait or use others |
| W-61 | LIMIT: passes of the same command that end with an error code and the same last line, or one in which only the numbers differ («photo 45/260», «photo 50/260»), are one piece of work that never ended (R1c), so ten good passes of 50 minutes that exit with 1 are told to be cut at 360 | an exit that is not 0, with nothing new, is what R1c calls the same failure again; nothing that the machine sees tells that code from a real one. It is an expected failure in `test_background_refuted_total`. What ends it: that the command exits with 0, or that each pass says what it did |
| W-62 | R16g added: the total of what was already running counts from the first round of these limits, and the hour before the owner hears begins there too | seen on a copy of a real machine and in no test: the first round told to cut work of 22 hours, and told the owner that the supervision had failed, when nobody had been able to sign. Decided by the coordinator |
| W-63 | LIMIT: a mark that is lost or damaged gives no time, so old work is told to be cut at the next round | the other way round, a mark that nobody can keep would give the whole time at each round, and the total would not exist |
| W-64 | What a file had before the work began is not its progress (R4.17) | seen in the same replay on a real machine: a test runner holds open files of its browser, one of them weeks old, and its counter was told as the last progress, at an hour that had not come yet |
| W-65 | The counters are of each file and of their label, start from the last one, and are compared with the look before (R4.18) | another agent proved it: work that appended to a log with a higher counter of another day never advanced, and was told to be stopped. It replaces «higher than ever» |
| W-66 | LIMIT: a counter that begins again and goes on, and a figure that only trembles (`cpu 12%`, `cpu 13%`), are progress each time (R4.18). One line that something else writes in a held file may count once | a limit of passes told healthy batches, which count each item from zero, that they did not move. A counter cannot tell a batch from a loop: both are for the total of the time, which reads no text |
| W-67 | LIMIT: a mark of the first round with an hour that has not come gives no time until that hour comes, and one that somebody writes by hand is believed | the file is of the owner of the machine, and nothing that runs in it writes it twice |
| W-68 | The watcher of a closing session looks again after making its list | the full run went red once, and the same test fails in main too: an order that turned the session off while the list was being made put that very session in it. It is of `closing.py`, not of these limits |
| W-69 | The time of a helper is that of the last message that whoever launched it wrote after it had finished, or its launch (R16.48) | helpers of 11 and 25 hours on a new piece were told to the owner as late; and one that its own command, or its own helper, woke for ever was told to nobody, which another agent proved. LIMIT: a record that lost its beginning before the first look of all gives the oldest hour that is left in it |
| W-70 | LIMIT: when the mark of the first round alone cannot be written, and the rest of the folder can, each look is the first one and its messages are repeated | the case of another agent is there as an expected failure. What matters, that no round gives the time anew, holds |
| W-71 | LIMIT: a loop that opens a new log at each turn is progress at each one | a counter is of its file, and a new file begins at zero. The total of its time ends it |
| W-72 | LIMIT: what `ffmpeg` says as `time=` is not measured as progress | it is not a counter with its total. It asks for a review each time, and its session answers from what it read |
| W-73 | LIMIT: any message that its launcher writes to a helper after an answer starts the clock again, whatever it says | nothing reads whether it is another piece or «go on». It is a decision of the launcher, and its name is in the line. The age of the helper is said beside it |
| W-74 | LIMIT: rows whose labels differ only by a number or a path (`shard 1: 3/10`, `shard 2: 7/10`) are one label with two figures, so a command that repeats them is progress at every look, and only the total of its time stops it | the number of a label is taken out so that the same counter with another hour or another file beside it is not a new one. Another agent proved it, and its case is an expected failure in `test_background_refuted_rules` |
| W-75 | LIMIT: some honest batches look stopped: items that each print only `100%`, a second column that is the one that moves, and `file 3/10: 45%` when only the percentage moves | a line has one counter, the first of it. They are asked about, and their session answers from what it read |
| W-76 | A watcher of the supervision piped into another program (`supervisor-lock wait … | tail`) is work (R0b) | the other program runs beside it, and the processes say what an order is |
| W-77 | On the first afternoon installed every notice of an end nobody saw was false: the end was written and was not read (R1c) | five causes, each with its test in `test_background_written_ends`: a copy of the call in the line of the next request hid its result; whose a command is was decided before its call was written, and for ever; an order that turned into a watcher was taken for ended; the order of stopping a task leaves no notice; and the copy that a shell makes of itself was one more command |
| W-78 | LIMIT: of equal orders of a turn that end between the same two looks, which one a process was is not written | both are recorded as ended without a result, and nobody is told: each thread has its own. Otherwise the one that ended is found because its equal goes on, or has its end written before the last look that saw this one. A command in the background is never in this case: its result names its task |
| W-79 | LIMIT: a turn that went on without a result that can be read ends its command without a code | nobody is told. It is how a way of writing results that does not exist yet is read. A background command is not in this case: without its notice it is told, so a new way of writing notices would tell of ends that were seen |
| W-81 | An order that turned into the watcher of the supervision leaves the list without a record; one that is a wait for a job or a run keeps it | read: the heartbeat of the lock stops with that watcher, and `supervisor-lock watchdog` tells of a supervision without one (read for the supervisor; not for the closing session, which is the other one that has a watcher). No signal tells of a wait that died. LIMIT: a wait that was never in the list (R0c) has no record, so its death is told by nobody; the work it waited for keeps its own limit |
| W-80 | LIMIT: an order that the person types in the terminal of the session (`!`) is in its thread in another way, and is told when it ends unseen | there is none in the records of this machine to read its form from |
| W-82 | A session that changed its folder had every helper that had ended told as live, and the end of one that went on was never recorded (R0e) | the records were known by their path, which the change of folder leaves without a file. They are now looked for by their id. Looked at, for the same fault: the launcher kept for each command, the path and the launcher of each task, the minutes that a wait leaves to the next one of its thread, and the earlier review, corrected; the transcript of the session and its reading, the signature of an answer, the total and the files of an output are looked for again at each look and did not have it |
| W-83 | LIMIT: a helper that had ended and whose record is then deleted, and is in no folder, is told as one that cannot be read | as before this change: R0.9 does not ask whether its end had been seen |
| W-84 | LIMIT: of two equal commands that send their own output elsewhere (`exec >`), one that ended and was seen may be told as an end that nobody saw | accepted by the agent that attacked these limits: nothing that the machine keeps tells which of the two it was. Rare, and the notice only tells |
| W-85 | LIMIT: a command whose output file was deleted and that is then stopped with `TaskStop` may be told as an end that nobody saw | accepted by the same agent: that file was the trace of its end, and the stop leaves no notice. Rare, and the notice only tells |
| W-57 | `--expect-min` past the most of the work is refused to the supervisor too | it asked for no reason and had no total. Within the most it is as it was. «Once for each try» (`limits.py`) never gets to be reached: what the supervisor gave forgives the tries cut before it, and then only the most of the work stops it |
| W-58 | LIMIT: a command that waits for a run that ended counts, 15 minutes later, as an ordinary one with all its age, so its session and its supervisor may be told in the same minute, without the 10 of grace | it is early by minutes and only tells |
| W-32 | The replay is an order by hand, with a slot of its own, and its help says what it costs | 12.6 min and 4 GB on a real machine. It runs in no test and no watcher |

## To do after the answer of the owner

The contracts of D14 are approved as they are. What changes them goes in the next release, with the new wording of `SV-REVIEW-OWNER-LIMIT`, which needs his
approval again:

| What | The text that it needs |
|---|---|
| To the same launcher, a line every 30 minutes at most from the fourth on | `SV-REVIEW-OWNER-LIMIT`: "... has to review it at 15 minutes and every 15 after, every 30 from the third notice without an answer, ..." |
| A session whose work has an hour given by its supervisor is not asked before that hour | `SV-REVIEW-OWNER-LIMIT`: "... and not before an hour that its supervisor gave ..." |

Left open, without code: an account of the session that is plausible and says nothing (`--produced`, `--time-in`) is accepted until minute 105. No check of words can tell; the supervisor hears at 60 anyway, when the first hour passes.
