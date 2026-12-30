## ADDED Requirements

### Requirement: R0 What counts as background work

The tasks of a session SHALL be its helpers; its commands and those its live helpers left in the background; its waits; and the detached
jobs and cloud runs whose record names it, with or without a wait. A helper SHALL leave the list only when its end is seen. Only a
command that runs a watcher of the supervision and nothing else SHALL be left out.

#### Scenario: R0.1 A detached job nobody waits for

- **GIVEN** a detached job that its session launched and never waited for
- **WHEN** 15 minutes pass in the queue
- **THEN** its review is due like that of a command

#### Scenario: R0.2 A helper silent for four hours

- **GIVEN** a helper without a record for four hours and without an end
- **WHEN** the watchers look
- **THEN** it is on the list, past its limit

#### Scenario: R0.3 A watcher with company

- **GIVEN** a command that runs `supervisor-lock wait` and then another program
- **WHEN** the watchers look
- **THEN** it is a task

### Requirement: R1 The clock belongs to the work

The age of a task SHALL count from the first time its goal was asked for, adding every try that was cut: stopped, killed, timed out or
left without its turn. A try that ended by itself SHALL start the clock again. No review, queue, wait, signal, other session or edit
in between SHALL.

#### Scenario: R1.2 Another session goes on with it

- **GIVEN** a command that was killed after 20 minutes
- **WHEN** another session launches it in the same worktree, and 10 minutes pass
- **THEN** the supervisor is told, with 30 minutes and 2 tries

#### Scenario: R1.3 A test of every edit

- **GIVEN** a session that runs its tests ten times in an hour, each run ending by itself
- **WHEN** the watchers look
- **THEN** nobody is told anything

### Requirement: R1b What is the same work

A goal SHALL be, inside one worktree, the command without its wrappers, options, numbers, identifiers and redirections; the target of a
wait; or, for a helper, its title, or an order alike to that of one the same session lost in the last `task_review_min` minutes.

#### Scenario: R1.1 Requeued under another label

- **GIVEN** a queued command that its session cancels at minute 14 and queues again with another label and one more option
- **WHEN** one more minute passes
- **THEN** its review is due and the age shown is 15 minutes

#### Scenario: R1.5 Two worktrees

- **GIVEN** the same test order killed in one worktree and launched in another
- **WHEN** the watchers look
- **THEN** each has its own age, and the first case stays open

### Requirement: R1c What did not end

A try SHALL count as cut, whatever its exit code, when it ended while its review was owed without anything new in its output, or when it
only waited by the clock and what it waited for has not come.

#### Scenario: R1.6 Killed inside a pipe

- **GIVEN** a command `x | tail` past its review whose inner process is killed, so that it ends with 0 and prints nothing
- **WHEN** the watchers look
- **THEN** it is an open case

#### Scenario: R1.7 Waits in pieces

- **GIVEN** a helper that chains waits of five minutes for the same thing
- **WHEN** 15 minutes pass
- **THEN** its review is due, and at 30 its supervisor is told

### Requirement: R2 Everything has a limit

Work SHALL be past its limit at `task_hard_limit_min` minutes of age, and each accepted approval with measured progress SHALL move that
limit to the same minutes from then, up to `task_max_min` of age. The time spent executing a test within its own limit SHALL NOT count
in either.

#### Scenario: R2.6 A healthy helper

- **GIVEN** a helper that advances and is approved at 15, 30 and 45
- **WHEN** 50 minutes pass
- **THEN** its supervisor was told nothing; at 120 it is

#### Scenario: R2.7 A test, then work

- **GIVEN** a helper that wrote for 10 minutes and ran a healthy test for 25
- **WHEN** the test ends
- **THEN** it is not past its limit

### Requirement: R2b A running test has its own limit

While a test runner or a compiler executes, or a cloud run is `sent`, the limit SHALL count only the time executed, over all the tries that
were cut. It SHALL be twice the usual duration, between `task_review_min` and `task_max_min`, or `task_hard_limit_min` when fewer than
three good runs are known.

#### Scenario: R2.1 A long good test beside a hung one

- **GIVEN** a suite that usually takes 40 minutes and has run for 50, and another that usually takes 5 and has hung for 20
- **WHEN** the watchers look
- **THEN** only the second one is told

#### Scenario: R2.2 A test nobody knows

- **GIVEN** a test without earlier runs
- **WHEN** it has executed for 30 minutes, and then for 35
- **THEN** its session is told first and its supervisor after, and nobody was before

#### Scenario: R2.8 A long queue first

- **GIVEN** a test that waited 100 minutes in the queue, was parked, and has executed for 20
- **WHEN** the watchers look
- **THEN** nothing is asked

#### Scenario: R2.9 Hung again

- **GIVEN** a test killed after hanging for 29 minutes and launched again
- **WHEN** 6 more minutes pass
- **THEN** the supervisor is told

### Requirement: R2c Only what executes makes a test

A runner or a compiler SHALL be a process known as one, below whatever launched it. A name, a label, a file name or a declared kind SHALL
give nothing. What waits in a queue, here or in the cloud, SHALL be queued work.

#### Scenario: R2.3 Called a test

- **GIVEN** a detached job with the kind `test`, or an `npm test`, whose processes only sleep
- **WHEN** it is 15 minutes old
- **THEN** its review is due

#### Scenario: R2.4 Queued first

- **GIVEN** a test that waited 14 minutes in the queue and has executed for 25
- **WHEN** the watchers look
- **THEN** nothing is asked, and the age shown is 39 minutes

#### Scenario: R2.10 Queued in the cloud

- **GIVEN** a cloud run that has been queued for 30 minutes
- **WHEN** the watchers look
- **THEN** the supervisor is told

### Requirement: R2d Services and held slots

A held slot of the queue, and a program that listens on a port while no test executes, SHALL have the limit that is declared for them, at
most `service_max_min`, and the common one without a declaration. Anything else that is declared as a service SHALL need the
supervisor.

#### Scenario: R2.5 A server and a held slot

- **GIVEN** a server and a `heavy-job hold`, one of each declared for 90 minutes and one of each not declared
- **WHEN** 30 minutes pass
- **THEN** the two that were not declared are told to the supervisor, and the others at 90

#### Scenario: R2.11 A service in name only

- **GIVEN** a command that listens nowhere
- **WHEN** its own session declares it as a service
- **THEN** it is refused

### Requirement: R3 Who launched it answers first

A review SHALL be due `task_review_min` minutes after the goal was asked for and after each approval with progress, `task_recheck_min` after
an approval without it, and at once past the limit. A running test and a declared service SHALL only be due past their limit or when
they repeat themselves.

#### Scenario: R3.2 Approved with nothing to show

- **GIVEN** a command that hangs, approved at 15
- **WHEN** 10 more minutes pass
- **THEN** the session is told again, before the limit

### Requirement: R3b The session is told until it answers

The watcher of the session SHALL tell it a review that is due, and again every `task_review_min` while it is owed. The end of its turn SHALL
be held a bounded number of times, also when all that is left is a case whose task is no longer alive.

#### Scenario: R3.1 A command that hangs

- **GIVEN** a command that hangs from its start in a session whose turn is over
- **WHEN** 15 minutes pass
- **THEN** the session is woken with its age and the supervisor hears nothing yet

#### Scenario: R3.3 Nothing alive and a case open

- **GIVEN** a session whose only task was killed after its review was due
- **WHEN** it ends its turn
- **THEN** the turn is held with that case

### Requirement: R3c What the text says

It SHALL give the age, the tries, the last measured progress, what the task does now, the commands inside a helper that are past their own
limit, and the answers that are accepted. Before anything is stopped it SHALL ask to look for a usage limit, an open dialog, a long tool,
a merge or a deploy in progress, and to save what only exists in the task.

#### Scenario: R3.4 A hung command below a helper that writes

- **GIVEN** a helper that goes on writing while a command of its own hangs
- **WHEN** that command is 15 minutes old
- **THEN** the session is told of that command

#### Scenario: R3.5 Before stopping

- **GIVEN** a task past its limit
- **WHEN** its session is told
- **THEN** the text has those checks and asks to save the work first

### Requirement: R4 Progress is what the program measured

Progress SHALL be output with a line not seen before once its numbers are taken out, or with a counter higher than ever; and, for a helper or
a session, a product (new content written, or an order that did work and ended) or something read for the first time. The output of a
command SHALL include the files its processes hold open for writing. What never had a line SHALL be said to be unmeasured.

#### Scenario: R4.2 A counter

- **GIVEN** a command that prints `12/90` and later `40/90`
- **WHEN** its progress is asked for
- **THEN** there is, and there is none while it stays at `40/90`

#### Scenario: R4.4 A test that writes to a log

- **GIVEN** a test whose own output is empty and whose log grows with new results
- **WHEN** its progress is asked for
- **THEN** there is

#### Scenario: R4.5 A helper that only reads

- **GIVEN** a helper that reviews and reads new files for 40 minutes
- **WHEN** it is approved at 15 and 30
- **THEN** both are accepted and its supervisor hears nothing

### Requirement: R4b Activity is not progress

None of these SHALL be progress: lines about errors, retries, waiting or queues; the same counter with other words; content already written;
processor time; a place in a queue; a review, a note or an order of the supervision; and anything after the third time running that an
order gives the same error, or, with nothing written in between, the same result.

#### Scenario: R4.1 A loop that writes

- **GIVEN** a command that prints a line with another time, or another attempt, every few seconds
- **WHEN** its progress is asked for
- **THEN** there is none

#### Scenario: R4.3 A helper that repeats a failure

- **GIVEN** a helper that writes a file and gets the same error, again and again
- **WHEN** its progress is asked for
- **THEN** it dates from before the third time

#### Scenario: R4.6 Edit and test

- **GIVEN** a helper that edits and runs the same test six times, with other failures or a pass each time
- **WHEN** it is reviewed
- **THEN** it is not a loop and its progress counts

### Requirement: R5 An answer is compared with the machine

`correcto` SHALL be refused when the task is past its limit, when nothing advanced since the review before, when it repeats itself, when its
processes are gone, and when the only progress since two reviews is new words without a counter, a product or something read. Any other
verdict SHALL be recorded and SHALL leave the review owed.

#### Scenario: R5.1 Seventeen approvals

- **GIVEN** a task without progress whose session writes another concrete sentence and `correcto` every time
- **WHEN** the second one arrives
- **THEN** it is refused, and the supervisor is told at the limit although a review was recorded

#### Scenario: R5.2 Says it goes well

- **GIVEN** a helper that repeats the same order over and over
- **WHEN** its first review says `correcto`
- **THEN** it is refused with what was measured

#### Scenario: R5.3 Stuck, and nothing done

- **GIVEN** a review with the verdict `bucle` and no action
- **WHEN** the next look comes
- **THEN** the review is still owed, and the supervisor hears at the limit

#### Scenario: R5.4 A loop with new words

- **GIVEN** a command that prints a different sentence every minute and no counter
- **WHEN** it is approved at 15 and answered again at 30
- **THEN** the second is refused, and the supervisor hears at 45

### Requirement: R6 More time is given only for new progress

`--expect-min N` SHALL set the limit of a running test or of a service to N minutes in all, only when progress was measured in the last
`task_review_min` minutes and after the extension before. For a test it SHALL reach at most `task_max_min`, and SHALL end when nothing
advanced for `task_hard_limit_min`, or when the test ends.

#### Scenario: R6.1 A build that advances

- **GIVEN** a build at 30 minutes whose counter grows
- **WHEN** its session declares 70
- **THEN** nobody is told until 70, and there a second extension needs progress after the first

#### Scenario: R6.2 A test that hung

- **GIVEN** a test at its limit with output, none of it new
- **WHEN** its session, or its supervisor, declares more time
- **THEN** it is refused

#### Scenario: R6.4 It hangs after the extension

- **GIVEN** a build extended to 120 at minute 30 that stops at 35
- **WHEN** minute 65 comes
- **THEN** its session is told, and its supervisor after

### Requirement: R6b What only another party can give

Time for work whose progress is unmeasured, for work past `task_max_min` with measured progress, and for a service after its first limit
SHALL be given only by the supervisor of that session, `task_hard_limit_min` more each time, or `service_max_min` for a service. Where no other
session supervises it, the session itself SHALL be able to do it once for each goal.

#### Scenario: R6.3 Output nobody can read

- **GIVEN** a healthy test whose output is empty because it goes through `tail`
- **WHEN** its own session declares more time, and then its supervisor does
- **THEN** the first is refused and the second is recorded

#### Scenario: R6.5 A helper of 150 minutes

- **GIVEN** a helper that advances and reaches 120
- **WHEN** its supervisor gives it more time
- **THEN** it goes on, and is told again at 150

#### Scenario: R6.6 Nobody above

- **GIVEN** a session without a supervisor, with a silent healthy test
- **WHEN** it declares more time twice
- **THEN** the first is recorded and the second refused

### Requirement: R7 A case ends with an action that is seen

A case SHALL be open while a review is owed after a refused answer, a bad verdict or a limit. While its task lives it SHALL close only when the
task ends by itself, is parked (R8), has a new limit (R6) or advances after that answer and has a review accepted.

#### Scenario: R7.5 Corrected

- **GIVEN** a helper reviewed as `bucle`, corrected by its session, that writes something new
- **WHEN** the next review says `correcto`
- **THEN** it is accepted and the case closes

### Requirement: R7b Stopping it is not the end

A task cut while its review was owed SHALL stay as an open case of its session, and of its supervisor from the next step, until the same goal
is alive again, its replacement is seen, or it is recorded why nobody needs it. The record of that end SHALL be kept with the goal, as the
only one, for whoever asks.

#### Scenario: R7.1 Killed and not redone

- **GIVEN** a task killed at 31 minutes with its case open
- **WHEN** 14 and 29 more minutes pass
- **THEN** the supervisor is told both times

#### Scenario: R7.4 Killed before anybody asked

- **GIVEN** a command killed by its session at minute 10
- **WHEN** the watchers look
- **THEN** there is no case; its minutes count if it is launched again

#### Scenario: R7.6 The owner stopped it

- **GIVEN** a task that the owner stopped, by the record of the session and with no order of an agent
- **WHEN** the watchers look
- **THEN** the case closes by itself and says so

### Requirement: R7c What ended without a result

A task that was cut by the end of the process of its session SHALL be an open case whether or not a review was owed, except a service. So SHALL a
helper that ended with an error of the provider, with an interruption, without a final text, or with its own background work alive.

#### Scenario: R7.7 The application restarts

- **GIVEN** a session with a test of 40 minutes and a wait, killed with their session
- **WHEN** it is alive again and ends its turn, or 15 minutes pass without it
- **THEN** it is held with both, or its supervisor is told

#### Scenario: R7.8 A helper cut by the provider

- **GIVEN** a helper whose last record is an error of the provider
- **WHEN** the watchers look
- **THEN** it is an open case, and one that ended by explaining such an error is not

### Requirement: R7d What replaces it

`--exit replaced --by <id>` SHALL be accepted only for a cut task, and only when the other one started after it was cut, is alive or gave its
result since, and replaces no other. It SHALL inherit the age. A run requested in the cloud SHALL be one.

#### Scenario: R7.2 Replaced by nothing

- **GIVEN** an open case
- **WHEN** `--by` names something that does not exist, that ended last week or that already replaces another
- **THEN** it is refused

#### Scenario: R7.3 A replacement that hangs too

- **GIVEN** a case closed with a replacement
- **WHEN** the replacement does not advance
- **THEN** it is told with the age of the whole goal

### Requirement: R7e Not needed

`--exit not-needed --reason` SHALL be refused when generic. From the supervisor, or where no other session supervises, it SHALL close a case; from
the session of the task it SHALL only stop asking that session, and the supervisor SHALL be told the reason until it closes the case.

#### Scenario: R7.9 Said by the one that stopped it

- **GIVEN** an open case
- **WHEN** its session says why nobody needs it
- **THEN** the supervisor gets that reason, and the case closes when it confirms it

### Requirement: R8 Other work counts while it is done

Parking (`--exit park`) SHALL be accepted only for queued work, once for each goal, and only when the session that launched it, or a helper of it,
gave a product in something else in the last `other_work_idle_min` minutes. It SHALL stop counting as soon as that is no longer true, and in
any case after `queued_exit_renew_min`.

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
- **WHEN** two hours pass
- **THEN** nobody is told before

#### Scenario: R8.4 A hung command

- **GIVEN** a command that executes and does not advance, in a session that works
- **WHEN** it is parked
- **THEN** it is refused

### Requirement: R9 The supervisor hears at the limit, until something changes

The watcher of the supervision SHALL emit `TASKOVERDUE` for a session with work past its limit whose review has been owed for
`task_review_grace_min` minutes: in that poll the first time, and again every `task_review_min` until the program sees that the case closed. The
lines of one session in one poll SHALL be one. `REVIEWLATE` SHALL be retired.

#### Scenario: R9.1 The night of the queue

- **GIVEN** a job queued for 225 minutes whose session answers every review, and nothing else
- **WHEN** that night is replayed minute by minute
- **THEN** the session is told at 15, 25 and every 15 minutes after, only the review at 15 is accepted, and the supervisor hears at 30 and every 15 minutes until the end

#### Scenario: R9.2 One step, one line

- **GIVEN** a session with three tasks past their limit at once
- **WHEN** the watcher polls every minute for 15
- **THEN** there is one line, with the three

#### Scenario: R9.5 A second one

- **GIVEN** a session already told, and another task of it that passes its limit a minute later
- **WHEN** the watcher polls
- **THEN** the second is told then

### Requirement: R9b What the line says

The line SHALL name each task with its age, tries, state, last progress and count of notices; for queued work, who holds the slot, since
when, and whether what launched it is gone.

#### Scenario: R9.4 Behind another project

- **GIVEN** a job at its limit in the queue, behind a job of another project
- **WHEN** the line is emitted
- **THEN** it says that it is queued, since when, and which project holds the slot

### Requirement: R9c The turn of the supervisor is held

While a case that was told is open, the end of the supervisor's turn SHALL be held at most `waits_stop_blocks_max` times for each notice. The
sessions with such a case SHALL be looked at again at that moment.

#### Scenario: R9.3 The turn of the supervisor

- **GIVEN** an open case after a `TASKOVERDUE`
- **WHEN** the supervisor ends its turn three times, and again after the next step
- **THEN** it is held twice, let go, and held again

#### Scenario: R9.6 Just closed

- **GIVEN** a case that closed during that turn, 40 minutes after the last poll
- **WHEN** the turn ends
- **THEN** it is not held

### Requirement: R10 The tasks of a supervisor, and of a session without one

The background work of a supervisor SHALL have the same clocks, limits, refusals and ways out: its watcher SHALL wake it with `TASKREVIEW` and
the end of its turn SHALL be held. A session without a supervisor SHALL be told itself at every step.

#### Scenario: R10.1 It approves itself

- **GIVEN** a supervisor with a command that does not advance, approved at 15
- **WHEN** it answers `correcto` again
- **THEN** it is refused, and it is told again

#### Scenario: R10.2 A relay

- **GIVEN** a supervisor replaced by another session with a case open
- **WHEN** the new one polls
- **THEN** it is told with the same age and count

### Requirement: R12 Answering is not activity

Turns that only answer a review or a hook SHALL NOT count as activity of a session: its idle time SHALL go on from the last thing it did
otherwise, and the signals for idle sessions SHALL apply.

#### Scenario: R12.1 Four reviews in an hour

- **GIVEN** a session that did nothing in an hour but answer four reviews
- **WHEN** the sessions are listed
- **THEN** it has been idle for an hour

### Requirement: R13 A look that fails is told

When the work of a session cannot be looked at in two polls in a row, the supervisor SHALL get a `TASKOVERDUE` line that says so, with the
error, under the same repetition. A folder outside any repository SHALL be looked at like any other. An error SHALL NOT hold a turn nor
wake a session.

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
`task_review_min` minutes SHALL cause no text. A session the owner drives SHALL be asked itself and not reported. A project in pause, a
fallback episode and `task_review_min: 0` SHALL keep this piece silent without moving any clock.

#### Scenario: R14.1 Reviewed and advancing

- **GIVEN** a helper that advances, approved at 15 with measured progress
- **WHEN** minutes 16 to 29 pass
- **THEN** nobody is told anything

#### Scenario: R14.2 The owner drives

- **GIVEN** a task past its limit in a session where the owner wrote a few minutes ago
- **WHEN** the watchers look
- **THEN** that session is told and the supervisor is not

#### Scenario: R14.3 The pause or the episode ends

- **GIVEN** a task past its limit in a project in pause, or in a fallback episode
- **WHEN** it ends
- **THEN** the first poll tells it with its whole age

### Requirement: R15 The third time is for the supervisor

When `goal_tries_max` tries of a goal were cut, or a second one follows an error that no retry can heal (a credential, a permission, a model that
does not exist), its case SHALL be past its limit at once, whatever its age, until a try ends by itself or the supervisor gives it time or
closes it. The session of the task SHALL NOT be able to approve it.

#### Scenario: R1.4 It hangs again and again

- **GIVEN** a command that is killed and launched again every 5 minutes
- **WHEN** the third try is cut
- **THEN** the supervisor hears of one case, with its tries, and again at every step

#### Scenario: R15.1 A revoked credential

- **GIVEN** a helper that ended because its credential was rejected, launched again
- **WHEN** the watcher polls
- **THEN** the supervisor is told

### Requirement: R15b A cut of the environment is not a try

A cut by the end of the process of the session, a change of account, a usage limit or an error of the provider that a retry can heal SHALL keep
the age and SHALL NOT count as a try. A cause that is not known SHALL count.

#### Scenario: R15.2 Three restarts

- **GIVEN** a command cut three times because its application closed
- **WHEN** it is alive for the fourth time
- **THEN** its age is kept and it has one try
