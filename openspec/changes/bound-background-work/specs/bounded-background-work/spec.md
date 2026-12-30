## ADDED Requirements

### Requirement: No background work goes on for long without a checked justification

Every live command, helper, canonical wait, cloud run and detached job of a session SHALL have deadlines computed from the
moment its goal was first asked for. Past a deadline the default SHALL be "not allowed": only a decision that is specific,
limited in time and verified by the tool lets the work go on without a signal. "Still queued" and "still running" SHALL NOT
be accepted as one.

#### Scenario: The night of the queue

- **GIVEN** a job queued behind another project for 210 minutes, whose idle session answers every review with "queued,
  position 1"
- **WHEN** the clock of that night is replayed minute by minute
- **THEN** the session is told at 15, the second equal answer is refused, the supervisor is told at 20 and again every 15
  minutes, and the owner once at 60 if nobody decided

#### Scenario: Requeued at minute 14

- **GIVEN** a queued job that its session cancels and queues again at minute 14 under another number
- **WHEN** minute 15 comes
- **THEN** its check is due and the age shown is 15 minutes

#### Scenario: A test run again after a fix

- **GIVEN** a session that runs its tests ten times in an hour, two minutes each, with edits in between
- **WHEN** each run starts
- **THEN** each one is a new goal and nobody is told anything

#### Scenario: Requeued after some other work

- **GIVEN** a queued job that its session cancelled, and half an hour of other work
- **WHEN** the same job is queued again
- **THEN** its age counts from the first request, because its goal was never met

### Requirement: Activity is not progress

The tool SHALL measure progress as in design D3 and SHALL say `advanced`, `none` or `unknown`. A better queue position, CPU
time and repeated text SHALL NOT be progress. `unknown` SHALL be treated as due and shown as unknown.

#### Scenario: A command that prints the same for ever

- **GIVEN** a command whose output grows every few seconds with the same line and another number
- **WHEN** its check at minute 15 is answered `correcto`
- **THEN** it is refused with the hint of a loop

#### Scenario: The queue moves

- **GIVEN** a job that went from position 9 to 4 between two checks
- **WHEN** the second one is answered without an action
- **THEN** it is refused

### Requirement: Only a test or build that executes now has the longer limit

Work SHALL have the test limit only while a test runner or a compiler executes in its process tree, or while its cloud run
is confirmed as working. A name, a label, `--kind` or a wait SHALL NOT give it.

#### Scenario: Named like a test

- **GIVEN** a command called `run_all_tests` that only sleeps
- **WHEN** its age is 15
- **THEN** its check is due

### Requirement: A running test or build is audited

The audit SHALL be due after `test_review_min` minutes of execution, or after `task_review_min` when that is already
`test_overrun_factor` times its usual duration, and again every `test_review_min`. A test that shows no new output and uses
no CPU for `task_review_min` minutes SHALL lose the longer limit.

#### Scenario: A suite that advances

- **GIVEN** a suite of 25 minutes that completes tests, within its usual duration
- **WHEN** the watchers look at every minute
- **THEN** nobody is told anything

#### Scenario: Audited, still compiling

- **GIVEN** a build that produces new output
- **WHEN** it is audited at 30 and is still running at 55
- **THEN** there is no other signal before 60

#### Scenario: Three minutes become fifteen

- **GIVEN** a suite whose finished runs took about 3 minutes
- **WHEN** it has been running for 15
- **THEN** its audit is due

#### Scenario: The build ended and the job went on

- **GIVEN** a job that compiled for 12 minutes and now takes screenshots
- **WHEN** its age is 16
- **THEN** its check is due

#### Scenario: Queued, then started

- **GIVEN** a test that was queued for 14 minutes and started
- **WHEN** its age is 16
- **THEN** nothing is asked, and the age shown is 16

#### Scenario: A documented duration

- **GIVEN** a committed file of the project that says how long that suite takes
- **WHEN** the audit names that file and the number
- **THEN** the next audit moves to that duration, at most `test_review_cap_min`; without the file it is refused

### Requirement: A review is compared with the machine

`supervisor-lock review --task` SHALL refuse `correcto` when the task is dead, finished, repeating itself, or running with
neither output nor CPU; and, from the second check on, when no progress was measured since the last one. Any other verdict
and every second check without progress SHALL need an action of design D5. The tool SHALL verify that the action was carried
out; one that was not SHALL be void and leave the review due. The same reason SHALL NOT be accepted twice for one goal.

#### Scenario: Says running, is dead

- **GIVEN** a command whose process has no child left
- **WHEN** the review says `correcto`
- **THEN** it is refused, naming what the machine says

#### Scenario: Stuck, and nothing done

- **GIVEN** a review that says `atascada`
- **WHEN** it carries no action
- **THEN** it is refused and stays due

#### Scenario: Stopped only on paper

- **GIVEN** a review with the action `stopped`
- **WHEN** the task is still alive five minutes later
- **THEN** the action is void and the review is due

#### Scenario: The cut-off passes

- **GIVEN** a queued job with `wait` until a written minute
- **WHEN** that minute passes and the job has not started
- **THEN** the review is due, and a second `wait` for the same goal is refused

#### Scenario: Approved again and again

- **GIVEN** a task without any new result, whose session writes another concrete sentence and `correcto` at each review
- **WHEN** the second one arrives
- **THEN** it is refused whatever it says, and the supervisor is told at 30 although a review was recorded

#### Scenario: A command inside a helper

- **GIVEN** a helper that advanced and was reviewed, and that then launches a command that hangs
- **WHEN** that command is 15 minutes old
- **THEN** the helper is due and the text names the command

#### Scenario: Several at once

- **GIVEN** ten tasks that reach their limit together, or one that hangs among others that end regularly
- **WHEN** the check is asked for
- **THEN** each one has its own clock and its own line, and a record for one leaves the others due

### Requirement: "Other work" is checked

`other-work`, of a session or of a supervisor in `queue-exit`, SHALL stop counting when the session has ended its turn with
no live helper nor other running task, or when no work was done in it for `other_work_idle_min` minutes.

#### Scenario: Nobody works

- **GIVEN** a queued job answered with `other-work` by a session that ended its turn
- **WHEN** five minutes pass
- **THEN** the answer is void and the supervisor is told

#### Scenario: Real work goes on

- **GIVEN** the same answer in a session with a helper that writes files
- **WHEN** the watchers look until the cut-off
- **THEN** there is no signal, and the age stays visible in the listing

### Requirement: The supervisor audits by total age

The watcher of the supervision SHALL emit `REVIEWLATE` when a check was not done, `IDLEWAIT` when from
`task_idle_signal_min` on a session only waits, with who holds the slot and since when, and `TASKOVERDUE` when there is
neither progress nor a decision in force at `task_supervisor_after_min`, or at `task_max_age_min` whatever was answered.

#### Scenario: One step, one alert

- **GIVEN** a task that several of these rules reach at the same minute
- **WHEN** the watcher polls
- **THEN** the supervisor gets one line for it, and not another for `task_signal_repeat_min` minutes

#### Scenario: The child never checks

- **GIVEN** a hung command whose session does not answer
- **WHEN** minute 30 comes
- **THEN** the supervisor gets one line, and another every 15 minutes

#### Scenario: Answered all along

- **GIVEN** a task that advances and was reviewed every 15 minutes
- **WHEN** its age is 120 minutes
- **THEN** the supervisor is told once per interval until it records an action

#### Scenario: Approved by the supervisor without progress

- **GIVEN** a supervisor that answers a queue with work that nobody does
- **WHEN** the answer turns out void
- **THEN** the signal comes back and the listing shows the missed step under the supervisor's name

#### Scenario: The queue itself is broken

- **GIVEN** a queued job whose slot is held by a process that no longer exists
- **WHEN** it is told
- **THEN** the line says that the queue is broken, and does not offer to wait

### Requirement: The supervisor answers with an action

A signal SHALL be repeated until an action is recorded with `supervisor-lock task-action` and verified, or the task ends,
and the Stop hook SHALL hold the turn of a supervisor that owes one, a bounded number of times.

#### Scenario: A turn that ends with an answer owed

- **GIVEN** a supervisor with a signal without action
- **WHEN** it ends its turn three times
- **THEN** it is held twice, and let go the third time

### Requirement: A check that depends on no session

The machine's watchdog SHALL look at the background work of every live session. When the supervisor's step is
`owner_notice_after_min` minutes old, the task does not advance and no action is in force, it SHALL send one desktop notice
in plain Spanish with the project, the title of the session, what is running and since when; once per task and renewal.

#### Scenario: Nothing to interrupt for

- **GIVEN** a paused project, a fallback episode, a session the owner drives, a standby machine, or an error in the look
- **WHEN** the timer runs
- **THEN** no notice is sent and the rest of the watchdog runs; and never more than three notices in one pass

#### Scenario: The supervisor is dead

- **GIVEN** a queued job of a child, no supervisor alive and no watcher
- **WHEN** the timer runs at minutes 50, 60 and 70
- **THEN** there is one notice, at 60

#### Scenario: Solved in time

- **GIVEN** a task that somebody stopped at minute 35
- **WHEN** the timer runs
- **THEN** the owner is told nothing

### Requirement: A broken watcher is visible

A crash, an unknown exit code or a timeout of the hooks SHALL leave a mark that the supervisor's watcher tells as
`REVIEWFAIL`, and so SHALL a session whose turn ended `watcher_silent_min` minutes ago with live work and no watcher. A
healthy run SHALL remove the mark. The hooks SHALL NOT hold a turn or wake a session because of an error. A session whose
folder is not a repository SHALL be watched like any other.

#### Scenario: The watcher crashes

- **GIVEN** a watcher that ends with an unexpected error
- **WHEN** the supervisor's watcher polls
- **THEN** it says `REVIEWFAIL` with the session and the error, and the hook ended with 0

#### Scenario: Outside a repository

- **GIVEN** a session in a plain folder with a command that asks `cloud-tests status`
- **WHEN** its watcher looks
- **THEN** it does not crash

### Requirement: Ended, lost and orphan work is not forgotten

A task that is no longer alive SHALL stay due when its session wrote nothing after it ended, `task_review_min` minutes after
the end. A known command that outlived its session SHALL be told to the supervisor. The records of the tasks that lasted
longer than `task_review_min` SHALL be kept for two days.

#### Scenario: Nobody was woken

- **GIVEN** a task that ended while its session slept
- **WHEN** 15 minutes pass without a new record in that session
- **THEN** a check is due that says it ended

### Requirement: Every task can be listed with what was done about it

`supervisor-lock tasks` SHALL list the tasks of the project, and with `--all` of every session of the machine, changing
nothing: age, state, last progress, who checked it and when, what had advanced, what was done, and the ones that ended.
`waits --agents` SHALL also show the live commands of a session.

#### Scenario: A queued command of a child

- **GIVEN** a child whose only live work is a queued command
- **WHEN** `waits --agents` and `tasks` run
- **THEN** both show it, and no file changed

### Requirement: Quiet when there is nothing to say

Work that ends in less than `task_review_min` minutes, a service that stays up by design, the watchers of the supervision
and the work of other projects SHALL NOT be asked about. A paused project, a fallback episode and `task_review_min: 0` SHALL
keep everything silent. Nothing in this change SHALL stop a process or change the order of the queue.

#### Scenario: Checked with progress

- **GIVEN** a task checked at 15 that advances
- **WHEN** minutes 16 to 29 pass
- **THEN** it is not asked about again until 30

#### Scenario: A session the owner drives

- **GIVEN** a task past every limit in a session where the owner wrote a few minutes ago
- **WHEN** the parties look
- **THEN** that session is asked, the supervisor and the owner are told nothing, and the listing shows the task
