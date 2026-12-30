## ADDED Requirements

### Requirement: R1 The clock belongs to the work

The age of a background task SHALL count from the first time its goal was asked for in the project, adding every try that was
cut: stopped, killed, timed out or left without its turn. A try that ended by itself SHALL start the clock again. No review, queue,
wait, signal, other session or edit in between SHALL.

#### Scenario: R1.2 Another session goes on with it

- **GIVEN** a command that was killed after 20 minutes
- **WHEN** another session of the project launches it, and 10 minutes pass
- **THEN** the supervisor is told, with 30 minutes and 2 tries

#### Scenario: R1.3 A test of every edit

- **GIVEN** a session that runs its tests ten times in an hour, each run ending by itself
- **WHEN** the watchers look
- **THEN** nobody is told anything

#### Scenario: R1.4 It hangs again and again

- **GIVEN** a command that is killed and launched again every 12 minutes
- **WHEN** an hour passes
- **THEN** the supervisor hears of one case, whose count of tries and of notices grows

### Requirement: R1b What is the same work

A goal SHALL be, inside one project, the command without what changes from one try to the next (numbers, identifiers, folder, label,
queue options, redirections), the target of a wait, or the title of a helper.

#### Scenario: R1.1 Requeued under another label

- **GIVEN** a queued command that its session cancels at minute 14 and queues again under another label
- **WHEN** one more minute passes
- **THEN** its review is due and the age shown is 15 minutes

### Requirement: R2 Everything has a limit

Work SHALL be past its limit at `task_hard_limit_min` minutes of age, and at `task_max_min` whatever was declared. A program that
stays up by design and a held slot of the queue SHALL instead have the limit declared for them, at most `service_max_min`, and the
common one without a declaration.

#### Scenario: R2.5 A server and a held slot

- **GIVEN** a server and a `heavy-job hold`, one of each declared for 90 minutes and one of each not declared
- **WHEN** 30 minutes pass
- **THEN** the two that were not declared are told to the supervisor, and the others at 90

### Requirement: R2b A running test has its own limit

While a test runner or a compiler executes in its processes, or its cloud run is in flight, the limit SHALL count the time it has
been executing. It SHALL be twice its usual duration, between `task_review_min` and `task_max_min`, or `task_hard_limit_min` when fewer
than three finished runs are known.

#### Scenario: R2.1 A long good test beside a hung one

- **GIVEN** a suite that usually takes 40 minutes and has run for 50, and another that usually takes 5 and has hung for 16
- **WHEN** the watchers look
- **THEN** only the second one is told

#### Scenario: R2.2 A test nobody knows

- **GIVEN** a test without earlier runs that has executed for 30 minutes
- **WHEN** the watchers look
- **THEN** its session and the supervisor are told, and nobody was before

### Requirement: R2c Only what executes makes a test

A name, a label or a declared kind SHALL give nothing, and a test that waits in a queue SHALL be queued work.

#### Scenario: R2.3 Called a test

- **GIVEN** a detached job with the kind `test` whose processes only sleep
- **WHEN** it is 15 minutes old
- **THEN** its review is due

#### Scenario: R2.4 Queued first

- **GIVEN** a test that waited 20 minutes in the queue and has executed for 25
- **WHEN** the watchers look
- **THEN** nothing is asked, and the age shown is 45 minutes

### Requirement: R3 Who launched it answers first

A review SHALL be due `task_review_min` minutes after the goal was asked for and after each approval, `task_recheck_min` after an
approval of work whose progress was not measured, and at once past the limit. A running test and a declared service SHALL only be due
past their limit or in a loop.

#### Scenario: R3.2 Approved with nothing to show

- **GIVEN** that command, approved at 15
- **WHEN** 10 more minutes pass
- **THEN** the session is told again, before the limit

### Requirement: R3b The session is told until it answers

The watcher of the session SHALL tell it a review that is due, and again every `task_review_min` while it is owed. The end of its turn
SHALL be held a bounded number of times, also when all that is left is a case whose task is no longer alive. The text SHALL give the
age, the tries, the last measured progress, what the task does now and the answers that are accepted.

#### Scenario: R3.1 A command that hangs

- **GIVEN** a command that hangs from its start in a session whose turn is over
- **WHEN** 15 minutes pass
- **THEN** the session is woken with its age and the supervisor hears nothing yet

#### Scenario: R3.3 Nothing alive and a case open

- **GIVEN** a session whose only task was killed after its review was due
- **WHEN** it ends its turn
- **THEN** the turn is held with that case

### Requirement: R4 Progress is what the program measured

Progress SHALL be output with a line not seen before once its numbers are taken out, or with a counter or percentage higher than ever;
and, for a helper or a session, a file written or an order that did work and ended. What cannot be read SHALL be said to be
unmeasured and SHALL NOT be taken as progress.

#### Scenario: R4.2 A counter

- **GIVEN** a command that prints `12/90` and later `40/90`
- **WHEN** its progress is asked for
- **THEN** there is, and there is none while it stays at `40/90`

### Requirement: R4b Activity is not progress

None of these SHALL be progress: lines about errors, retries, waiting or queues; the same counter with other words; the same order
again; anything while the same error keeps coming back; processor time; a place in a queue; a review, a note or an order of the
supervision.

#### Scenario: R4.1 A loop that writes

- **GIVEN** a command that prints a line with another time, or another attempt, every few seconds
- **WHEN** its progress is asked for
- **THEN** there is none

#### Scenario: R4.3 A helper that repeats a failure

- **GIVEN** a helper that writes a file and gets the same error, again and again
- **WHEN** its progress is asked for
- **THEN** it dates from before the third time

### Requirement: R5 An answer is compared with the machine

`correcto` SHALL be refused when the task is past its limit, when nothing advanced since the review before, when its processes are
gone or it repeats itself, and when the session has gone `no_progress_min` without progress. Any other verdict SHALL be recorded and
SHALL leave the review due until the program sees a change.

#### Scenario: R5.1 Seventeen approvals

- **GIVEN** a task without progress whose session writes another concrete sentence and `correcto` every time
- **WHEN** the second one arrives
- **THEN** it is refused, and the supervisor is told at the limit although a review was recorded

#### Scenario: R5.2 Says it goes well

- **GIVEN** a command that repeats the same order over and over
- **WHEN** its first review says `correcto`
- **THEN** it is refused with what was measured

#### Scenario: R5.3 Stuck, and nothing done

- **GIVEN** a review with the verdict `bucle` and no action
- **WHEN** the next look comes
- **THEN** the review is still owed, and the supervisor hears at the limit

### Requirement: R6 More time is given only for new progress

`--expect-min N` SHALL set the limit to N minutes in all, only when progress was measured in the last `task_review_min` minutes and
after the extension before. When progress cannot be measured, only the supervisor of that session SHALL be able to give it. Time given
to a test SHALL end with the test.

#### Scenario: R6.2 A test that hung

- **GIVEN** a test at its limit without anything new in its output
- **WHEN** its session, or its supervisor, declares more time
- **THEN** it is refused

#### Scenario: R6.3 Output nobody can read

- **GIVEN** a command whose output goes to a pipe
- **WHEN** its own session declares more time, and then its supervisor does
- **THEN** the first is refused and the second is recorded

### Requirement: R6b How far an extension reaches

An extension SHALL reach at most `task_max_min` for a running test, and `task_hard_limit_min` more than its present age for other work.
The first limit of a service SHALL need no progress, and only the supervisor SHALL extend it.

#### Scenario: R6.1 A build that advances

- **GIVEN** a build at 30 minutes whose counter grows
- **WHEN** its session declares 70
- **THEN** nobody is told until 70, and there a second extension needs progress after the first

### Requirement: R7 A case ends with an action that is seen

A case SHALL be open while a review is owed after a bad verdict, a refused answer or a limit. It SHALL close only when the task ended by
itself, its cloud run is in flight, it is parked (R8) or it has a new limit (R6). The text SHALL ask to keep what only exists in the
task before stopping it.

#### Scenario: R7.4 Killed before anybody asked

- **GIVEN** a command killed at minute 10
- **WHEN** the watchers look
- **THEN** there is no case; its minutes count if it is launched again

#### Scenario: R7.5 A text with what to keep

- **GIVEN** a task past its limit
- **WHEN** its session is told
- **THEN** the text says to save what only exists in the task before stopping it

### Requirement: R7b Stopping it is not the end

A task that was cut while its review was owed SHALL stay as an open case of its session and of its supervisor until the same goal is
alive again, a named replacement exists (`--exit replaced --by`), or it is written why nobody needs it (`--exit not-needed --reason`,
refused when generic). A replacement SHALL inherit the age.

#### Scenario: R7.1 Killed and not redone

- **GIVEN** a task killed at 31 minutes with its case open
- **WHEN** 14 and 29 more minutes pass
- **THEN** the supervisor is told both times

#### Scenario: R7.2 Replaced by nothing

- **GIVEN** that case
- **WHEN** `--by` names something that does not exist, or the reason is generic
- **THEN** it is refused; with a live task, or a concrete reason, it closes

#### Scenario: R7.3 A replacement that hangs too

- **GIVEN** a case closed with a replacement
- **WHEN** the replacement does not advance
- **THEN** it is told with the age of the whole goal

### Requirement: R8 Other work counts while it is done

Parking a task (`--exit park`) and `queue-exit --exit other-work|park` SHALL be refused unless the session that launched it, or a
helper of it, made progress in something else in the last `other_work_idle_min` minutes, and SHALL stop counting as soon as that is no
longer true, and in any case after `queued_exit_renew_min`.

#### Scenario: R8.1 Nobody works

- **GIVEN** a queued job whose session only answers reviews
- **WHEN** the supervisor records `other-work`
- **THEN** it is refused, nothing is recorded and the signals go on

#### Scenario: R8.2 The work stops

- **GIVEN** a parked task whose session worked until minute 31
- **WHEN** 15 minutes pass
- **THEN** the supervisor is told, and parking it again is refused

#### Scenario: R8.3 Real work goes on

- **GIVEN** a parked task and a helper that writes files
- **WHEN** the watchers look
- **THEN** nobody is told

### Requirement: R9 The supervisor hears at the limit, until something changes

The watcher of the supervision SHALL emit one `TASKOVERDUE` line for each session with open work past its limit, and again every
`task_review_min` minutes until the program sees that the case closed. `REVIEWLATE` SHALL be left for a review that is late below the
limit.

#### Scenario: R9.1 The night of the queue

- **GIVEN** a job queued for 225 minutes whose session answers every review, and nothing else
- **WHEN** that night is replayed minute by minute
- **THEN** the session is told at 15 and 25 and then every 15 minutes, only the review at 15 is accepted, and the supervisor hears at
  30 and every 15 minutes until the end

#### Scenario: R9.2 One step, one line

- **GIVEN** a session with three tasks past their limit
- **WHEN** the watcher polls every minute for 15
- **THEN** there is one line, with the three

### Requirement: R9b What the line says

The line SHALL name each task with its age, tries, state, last progress and count of notices, and for queued work who holds the slot.

#### Scenario: R9.4 Behind another project

- **GIVEN** a job at its limit in the queue, behind a job of another project
- **WHEN** the line is emitted
- **THEN** it says that it is queued, since when, and which project holds the slot

### Requirement: R9c The turn of the supervisor is held

While a case is open, the end of the supervisor's turn SHALL be held at most `waits_stop_blocks_max` times for each notice.

#### Scenario: R9.3 The turn of the supervisor

- **GIVEN** an open case after a `TASKOVERDUE`
- **WHEN** the supervisor ends its turn three times, and again after the next step
- **THEN** it is held twice, let go, and held again

### Requirement: R10 The supervisor's own tasks

The background work of a supervisor SHALL have the same clocks, limits, refusals and ways out. Its watcher SHALL wake it with
`TASKREVIEW` and the end of its turn SHALL be held.

#### Scenario: R10.1 It approves itself

- **GIVEN** a supervisor with a command that does not advance, approved at 15
- **WHEN** it answers `correcto` again
- **THEN** it is refused, and it is told again

### Requirement: R11 A session with something in hand has to advance

A supervised session with live background work or an unfinished turn that goes `no_progress_min` minutes without progress, its own,
of a helper or of a task, SHALL be told to its supervisor as `TASKOVERDUE`, and again every `task_review_min` minutes. A running test
within its limit, a cloud run in flight, an open dialog and a session at rest with nothing alive SHALL NOT count as standing still.

#### Scenario: R11.1 Busy with nothing

- **GIVEN** a session that for an hour only reads, waits and answers reviews
- **WHEN** the watcher polls
- **THEN** the supervisor is told that nothing advanced, and `correcto` is refused there

#### Scenario: R11.2 It advances

- **GIVEN** a session that writes a file every ten minutes
- **WHEN** two hours pass
- **THEN** this rule says nothing

### Requirement: R12 Answering is not activity

Turns that only answer a review or a hook SHALL NOT count as activity of a session: its idle time SHALL go on from the last thing it
did otherwise, and the signals for idle sessions SHALL apply.

#### Scenario: R12.1 Four reviews in an hour

- **GIVEN** a session that did nothing in an hour but answer four reviews
- **WHEN** the sessions are listed
- **THEN** it has been idle for an hour

### Requirement: R13 A look that fails is told

When the work of a session cannot be looked at in two polls in a row, the supervisor SHALL get a `TASKOVERDUE` line that says so, with
the error, under the same repetition. A folder outside any repository SHALL be looked at like any other. An error SHALL NOT hold a turn
nor wake a session.

#### Scenario: R13.1 A record that cannot be read

- **GIVEN** a session whose look ends in an error twice
- **WHEN** the watcher polls
- **THEN** one line names the session and the error, and the other sessions are looked at

#### Scenario: R13.2 A plain folder

- **GIVEN** a session in a folder without a repository, with a wait for a cloud run
- **WHEN** its watcher looks
- **THEN** it works, and its limits apply

### Requirement: R14 Quiet when there is nothing to say

Nothing here SHALL stop a process, change a queue or name the work of another session as something to stop. Work that ends within
`task_review_min` minutes, the watchers of the supervision and a session that finished SHALL cause no text. A session the owner drives
SHALL be asked itself and not reported. A project in pause, a fallback episode and `task_review_min: 0` SHALL keep this piece silent
without moving any clock.

#### Scenario: R14.1 Reviewed and advancing

- **GIVEN** a helper that advances, approved at 15 with measured progress
- **WHEN** minutes 16 to 29 pass
- **THEN** nobody is told anything

#### Scenario: R14.2 The owner drives

- **GIVEN** a task past its limit in a session where the owner wrote a few minutes ago
- **WHEN** the watchers look
- **THEN** that session is told and the supervisor is not

#### Scenario: R14.3 The pause ends

- **GIVEN** a task past its limit in a project in pause
- **WHEN** the project goes on
- **THEN** the first poll tells it with its whole age
