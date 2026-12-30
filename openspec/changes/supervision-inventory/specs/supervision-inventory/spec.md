## ADDED Requirements

### Requirement: Every live or owed thing is a row

Each pass SHALL list every session, helper, background command, process without a session, container, job, cloud run and
cloud session of every project of the machine, whoever opened it and whether or not the project has a supervisor. Each row
SHALL have an identity that survives between passes, a kind, a project, an owner, the time it was first seen, the last
measured progress, a deadline and a state.

#### Scenario: One of each

- **GIVEN** one thing of every kind, none of them known to any supervisor
- **WHEN** one pass runs
- **THEN** there is one row for each

#### Scenario: A session opened by hand

- **GIVEN** a session the owner opened in the folder of a project, that no supervisor registered
- **WHEN** one pass runs
- **THEN** it has a row, and if the project has a live supervisor that supervisor is its owner

#### Scenario: A project without a supervisor

- **GIVEN** a helper without progress in a project nobody supervises
- **WHEN** its deadline passes
- **THEN** its row is in alarm like any other

#### Scenario: A helper that has been silent for many hours

- **GIVEN** a helper in the middle of its work whose transcript was last written 15 hours ago, in a live session
- **WHEN** one pass runs
- **THEN** it has a row in alarm, whatever its age

#### Scenario: A process of a session outside its folder

- **GIVEN** a process that carries the identifier of a session in its environment and runs in a folder of no project
- **WHEN** one pass runs
- **THEN** it has a row that names that session

#### Scenario: The folder is gone

- **GIVEN** a process whose folder was removed
- **WHEN** one pass runs
- **THEN** it has a row in alarm that says the folder no longer exists

### Requirement: What is left out is counted

A thing that a source sees and does not list SHALL be counted under a named reason, in the file and in the listing. A
process SHALL be left out only when it is in no project, carries no session and descends from none, or when it belongs to a
class written in the configuration with its reason.

#### Scenario: Processes of the desktop

- **GIVEN** 500 processes of the user that belong to no project and no session
- **WHEN** the listing is printed
- **THEN** it says that 500 were left out and why

#### Scenario: A program nobody foresaw

- **GIVEN** a process of an unknown program in the folder of a project, below no session
- **WHEN** one pass runs
- **THEN** it has a row in alarm and is not in the count of what was left out

### Requirement: A source that fails is an alarm

A source that raises an error, exceeds its time, answers something that cannot be read, or stops being there after it had
worked SHALL give a row of its own in alarm, with the error. Its earlier rows SHALL stay, marked as not refreshed, and SHALL
NOT be closed. The other sources SHALL go on.

#### Scenario: The container engine does not answer

- **GIVEN** a pass that listed two containers, and an engine that now fails
- **WHEN** the next pass runs
- **THEN** there is an alarm that names the source and its error, the two rows stay open, and the other kinds are listed

#### Scenario: A source hangs

- **GIVEN** a source that never returns
- **WHEN** its time is over
- **THEN** it counts as failed and the pass goes on

#### Scenario: One record cannot be read

- **GIVEN** a source with ten records of which one is corrupt
- **WHEN** one pass runs
- **THEN** nine rows are listed and one alarm names the corrupt record

#### Scenario: Never installed

- **GIVEN** a machine without a container engine, where that source never worked
- **WHEN** one pass runs
- **THEN** there is no alarm, and the listing says that the source is not present

### Requirement: What is unknown is an alarm

A kind without limits, a state that a source does not recognise and a thing whose progress cannot be dated SHALL be rows in
alarm with that reason. Nothing unknown SHALL be shown as in time.

#### Scenario: A new type of source

- **GIVEN** a source that reports a kind the inventory has never seen
- **WHEN** one pass runs
- **THEN** its row is in alarm with the reason `unknown-kind`

#### Scenario: A state from a newer version

- **GIVEN** a cloud run whose record has a state that did not exist when this was written
- **WHEN** one pass runs
- **THEN** its row is in alarm with the reason `unknown-state`

### Requirement: The owner is somebody alive

The owner of a row SHALL be a live session: the one that launched it, else one that works in its folder, else the live
supervisor of the project. A session that has ended, a helper that has ended and a record that names somebody gone SHALL NOT
be owners. A row of a process or container that only the project explains, launched by nobody alive, SHALL be in alarm with
the reason `no-owner`, addressed to the supervisor.

#### Scenario: The one that launched it is gone

- **GIVEN** a process whose session has no process any more
- **WHEN** one pass runs
- **THEN** its row is in alarm with `no-owner` and names who launched it

#### Scenario: Containers of a helper that ended

- **GIVEN** a container stack in the folder of a helper, and that helper has finished
- **WHEN** one pass runs
- **THEN** the stack is one row in alarm with `no-owner`

#### Scenario: Something of another live session

- **GIVEN** a process that a live session of the same project launched, and another session that asks about it
- **WHEN** the listing is printed
- **THEN** the row names the session it belongs to, and it is not in alarm for lack of owner

#### Scenario: The supervisor is relayed

- **GIVEN** a row in alarm for 40 minutes when another session takes over the supervision
- **WHEN** the next pass runs
- **THEN** the new supervisor is its owner and the alarm is 50 minutes old

### Requirement: Progress is measured on the thing itself

The last progress SHALL be a time the tool measured on the thing: a result that was not there before, or activity (processor
time, output that grows). Only a new result SHALL renew a deadline without limit; activity SHALL hold it no longer than the
total age of its kind.

#### Scenario: Busy for ever

- **GIVEN** a process that uses the processor and writes the same line without end
- **WHEN** it reaches the total age of its kind
- **THEN** it is in alarm, although it was active in every pass

#### Scenario: A session that repeats itself

- **GIVEN** a session with an open turn that has run the same three orders again and again for 20 minutes
- **WHEN** one pass runs
- **THEN** its row is in alarm and says that it repeats itself

#### Scenario: A session that only reads

- **GIVEN** a session with an open turn that for 40 minutes has read one new file after another and has written nothing
- **WHEN** one pass runs
- **THEN** it is not in alarm

#### Scenario: A helper works and its session does not

- **GIVEN** a session with an open turn, without a result for 20 minutes and with nothing of its own running, while one of
  its helpers advances
- **WHEN** one pass runs
- **THEN** the row of the session is in alarm and that of the helper is not

### Requirement: What is said is never progress

An answer, a review, a notice, a sign of life written by a watcher, a restart of the pass and the progress of a helper of
the same session SHALL NOT be progress of a row.

#### Scenario: A false answer

- **GIVEN** a session that answers twice that everything goes well, with no new result in its transcript
- **WHEN** its deadline passes
- **THEN** its row is in alarm, with the time of its last real result

#### Scenario: The watcher keeps the sign of life

- **GIVEN** a supervisor whose watcher renews its lock every minute, and whose own turn has given no result for 20 minutes
- **WHEN** one pass runs
- **THEN** the row of the supervisor is in alarm

### Requirement: What gives no result follows its owner

A container and a service that stays up by design SHALL take as their progress the last result of their owner.

#### Scenario: Containers whose owner went silent

- **GIVEN** a container stack that belongs to a live session with no result for longer than the limit of a container
- **WHEN** one pass runs
- **THEN** its row is in alarm, although the containers answer

### Requirement: Every row has a deadline nothing resets

A deadline SHALL be computed from the last progress and the limits of the kind in the configuration, and SHALL be a time, so
that a late pass, a sleep of the machine, a change of account or a new supervisor does not move it. The age of an alarm
SHALL count from the deadline that passed, or from the first sight when it does not come from a deadline. A kind without a
limit SHALL be written as such in the configuration, with its reason, and the listing SHALL show that reason.

#### Scenario: A session in the middle of its turn

- **GIVEN** a session with an open turn, nothing of its own running and no dialog open
- **WHEN** the limit of its kind passes without a new result
- **THEN** its row is in alarm

#### Scenario: Waiting for something listed

- **GIVEN** a session whose open turn waits for a command or a helper that has its own row
- **WHEN** that row is in time
- **THEN** the session is in time too; and when that row is in alarm there is one alarm, on the thing it waits for

#### Scenario: Finished and never closed

- **GIVEN** a session of a supervised project that ended its turn 70 minutes ago and has nothing running
- **WHEN** one pass runs
- **THEN** its row is in alarm and says that it has to be closed or given work

#### Scenario: Cut in the middle

- **GIVEN** a session that is not archived, whose turn never ended and whose process is gone
- **WHEN** 15 minutes pass
- **THEN** its row is in alarm

#### Scenario: Recorded as running, and dead

- **GIVEN** a job that its record gives as running and whose process does not exist
- **WHEN** one pass runs
- **THEN** its row is in alarm with the reason `dead`

#### Scenario: At rest in a project nobody supervises

- **GIVEN** a session that ended its turn in a project without a supervisor and has nothing running
- **WHEN** a day passes
- **THEN** it is listed as at rest, with the reason why it has no deadline, and is not in alarm

#### Scenario: A legitimate long test

- **GIVEN** a test of 50 minutes that uses the processor
- **WHEN** every pass of those 50 minutes runs
- **THEN** it is never in alarm

### Requirement: A reason extends a deadline twice at most

`supervisor-lock inventory keep` SHALL move the deadline of one row to a written time, with a specific reason, at most
`keep_max_min` minutes ahead and at most twice for the same thing. Only the supervisor of the project SHALL do it, or any
session where there is none. It SHALL be refused for a source that fails, for the inventory itself and, the second time, for
something that should give progress and gave none since the first.

#### Scenario: The third extension

- **GIVEN** a row extended twice
- **WHEN** a third extension is asked for
- **THEN** it is refused and nothing changes

#### Scenario: Extended, and still nothing

- **GIVEN** a silent process extended once, without progress since
- **WHEN** a second extension is asked for
- **THEN** it is refused

### Requirement: Only the owner exempts something without a term

The list `standing` of the machine's own configuration SHALL be the only way to exempt something without a term, and the
listing SHALL show it with its reason.

#### Scenario: A service of the owner

- **GIVEN** a container that the owner declared in `standing`
- **WHEN** one pass runs
- **THEN** it is listed as standing, with the reason, and is not in alarm

#### Scenario: A project declares its own exemption

- **GIVEN** a `standing` list written in the folder of a project by a session
- **WHEN** one pass runs
- **THEN** it has no effect

### Requirement: One signal climbs with the age of the alarm

An alarm SHALL be told with the single signal `UNACCOUNTED`, to one party at a time, decided only by the age of the alarm and
by who is able to act: the session that owns it, at the end of its turn; the supervisor of the project, through its watcher;
the task that wakes supervisors; the owner of the machine, with one grouped notice in plain Spanish. A party that is itself
in alarm, has no process, does not exist or, being a session, has already ended its turn SHALL be skipped.

#### Scenario: The one that launched it hangs too

- **GIVEN** a hung process of a session that is itself in alarm
- **WHEN** the pass that sees both runs
- **THEN** the supervisor is told in that pass, and the session is not waited for

#### Scenario: The one that launched it already ended its turn

- **GIVEN** a process without progress whose session ended its turn and is at rest
- **WHEN** its alarm starts
- **THEN** the supervisor is told in that pass, because nobody is there to read the end of a turn

#### Scenario: The notice cannot be shown

- **GIVEN** an alarm at the step of the owner and a desktop that refuses the notice
- **WHEN** the next pass runs
- **THEN** it is sent again, and the listing says that it was not delivered

#### Scenario: The supervisor looks alive and is hung

- **GIVEN** a supervisor in alarm and another alarm in its project
- **WHEN** one pass runs
- **THEN** both are in the list of the task that wakes supervisors in that same pass

#### Scenario: Nobody solved it

- **GIVEN** an alarm open for `owner_after_min` minutes
- **WHEN** one pass runs
- **THEN** the owner gets one notice with everything that reached that step, and not another for the same row in the next
  24 hours

#### Scenario: Already true when the watcher starts

- **GIVEN** an alarm that was open before the supervisor armed its watcher
- **WHEN** the watcher polls for the first time
- **THEN** it tells it

#### Scenario: One line for many

- **GIVEN** 30 rows of one project in alarm at once
- **WHEN** the watcher polls
- **THEN** it gives one signal with the count and the oldest ones, and the listing has all of them

### Requirement: The first notice does not wait for the timer

While any supervisor has a watcher, a deadline that passes SHALL be measured again and told within one minute, without
waiting for the next pass of the timer. For everything that is not a running test or build, and is not judged by its owner's
progress or by its place in a queue, the first notice SHALL leave at 15 minutes without progress at the latest.

#### Scenario: Due between two passes

- **GIVEN** a session that stopped advancing just after a pass, and a supervisor with its watcher
- **WHEN** 15 minutes have passed since its last result
- **THEN** the supervisor has been told, although the timer has not run again

#### Scenario: It advanced in between

- **GIVEN** a row whose deadline passed after the last pass and that advanced meanwhile
- **WHEN** the watcher polls
- **THEN** it is measured again and nobody is told

#### Scenario: Many watchers at once

- **GIVEN** ten watchers that see the same deadline pass
- **WHEN** they poll
- **THEN** one of them makes the pass and the others read it

### Requirement: The notice says how to end it

The notice of something to remove SHALL say what it is, who launched it, since when, and the exact command that removes it,
and SHALL ask to save its work and to check that nobody uses it before. It SHALL go to the session that owns it or, without
one, to the supervisor. The row SHALL stay open until its source no longer has the thing.

#### Scenario: A process nobody owns

- **GIVEN** a process without an owner in a supervised project
- **WHEN** the supervisor is told
- **THEN** the listing gives the command that ends that process and only that one

#### Scenario: Containers of a folder

- **GIVEN** a container stack without an owner
- **WHEN** the supervisor is told
- **THEN** the listing gives the command that stops that stack without removing its volumes

#### Scenario: Leftovers without a supervisor

- **GIVEN** three leftovers in two projects that nobody supervises
- **WHEN** they reach the step of the owner
- **THEN** the owner gets one notice with the three

### Requirement: Only the end of the alarm stops the climb

No answer of any party SHALL stop or delay the next step.

#### Scenario: The supervisor does not act

- **GIVEN** an alarm told to a live supervisor at its first step
- **WHEN** the step of the task that wakes supervisors comes and the alarm is still open
- **THEN** that task has it in its list, although the supervisor answered every notice

### Requirement: What does not come from a deadline waits one pass

An alarm for lack of owner, for something unknown or dead, or for a source that fails SHALL be told from the second pass that
sees it, and SHALL be listed from the first.

#### Scenario: Seen for a moment

- **GIVEN** a process without an owner that one pass sees and the next does not
- **WHEN** both passes have run
- **THEN** nobody was told

### Requirement: Nobody is told twice for one thing

A row that another piece already judges and tells about (the background work of a live session) SHALL be told here only
`backstop_min` minutes after the step at which that piece should have solved it. What is dead or has no owner SHALL NOT wait
for that. An alarm caused by another alarm SHALL NOT be told on its own.

#### Scenario: The review did its work

- **GIVEN** a hung command of a session that its review stopped at minute 25
- **WHEN** the passes of that hour run
- **THEN** the inventory told nobody

#### Scenario: The review failed

- **GIVEN** a hung command of a session, and a review that never said anything
- **WHEN** the backstop passes
- **THEN** the supervisor is told by the inventory

### Requirement: A row closes only when the thing is gone

A row SHALL leave the inventory only when its source, having answered, no longer has the thing. When it had been told to a
supervisor or above, it SHALL stay as `ended` until somebody records what became of the work with `supervisor-lock inventory
outcome`: `delivered`, `redone` or `not-needed`, with the evidence. An `ended` row without an outcome SHALL be in alarm after
`outcome_min` minutes. The outcome SHALL be shown as said by who wrote it, never as proven.

#### Scenario: Stopped, and its work was needed

- **GIVEN** a hung command told to the supervisor, that somebody stopped
- **WHEN** 30 minutes pass and nobody says what became of its work
- **THEN** there is an alarm that names the work

#### Scenario: Ended in time

- **GIVEN** a thing that was never told to a supervisor
- **WHEN** it ends
- **THEN** its row closes and nothing is asked

#### Scenario: Cleaned by hand

- **GIVEN** 12 processes in alarm told to a supervisor, that somebody stopped all at once
- **WHEN** the listing is printed
- **THEN** it still has the 12, with what each one was, who launched it and since when

### Requirement: The same work that fails again is told differently

The inventory SHALL count, for 24 hours, how many alarms the same work of the same project gave. From the third one it SHALL
go to the supervisor at once, and the text SHALL say how many times it happened and ask for the cause instead of another try.

#### Scenario: Third time

- **GIVEN** a command that hung and was launched again twice
- **WHEN** it hangs for the third time
- **THEN** the supervisor is told in that pass, with the three times

### Requirement: The inventory is watched too

A pass SHALL leave the time it ended. The watcher of every supervisor SHALL tell when the last complete pass is older than
`stale_after_min` minutes or ended with an error, and so SHALL the end of a supervisor's turn. An error of the rest of the
timer's work SHALL NOT prevent the pass, nor the opposite.

#### Scenario: The timer died

- **GIVEN** a machine whose timer no longer runs
- **WHEN** the watcher of any supervisor polls 30 minutes after the last pass
- **THEN** it says that the inventory is stopped and since when

#### Scenario: A pass that fails half way

- **GIVEN** a pass that cannot write its file
- **WHEN** the next watcher polls
- **THEN** it tells the failure, and does not read the old file as good

#### Scenario: Never run

- **GIVEN** a machine where the inventory is on and no file exists
- **WHEN** a watcher polls
- **THEN** it says so

### Requirement: It only looks, and it is cheap

A pass SHALL NOT stop, restart, message or change any thing it lists, nor use a model. It SHALL end within `pass_budget_s`
seconds, and what it did not reach SHALL be told as not refreshed. It SHALL keep no command line with a secret: only the
program, the first words and the folder. Of the environment of a process it SHALL read one variable, the session.

#### Scenario: Everything in alarm

- **GIVEN** a machine where every row is in alarm
- **WHEN** ten passes run
- **THEN** every process, container, session and queue entry is as it was

#### Scenario: A secret in a command

- **GIVEN** a process launched with a token among its arguments
- **WHEN** one pass runs
- **THEN** neither the file nor the listing contains the token

### Requirement: Shadow mode comes first

With `mode` in `shadow`, the default of the toolkit, a pass SHALL list and SHALL write down each notice it would have sent,
with its party and its time, and SHALL tell nobody. With `off` it SHALL do nothing. Only `on` SHALL tell.

#### Scenario: Measuring the noise

- **GIVEN** the shadow mode and an alarm that reaches the owner's step
- **WHEN** the passes run
- **THEN** no notice, signal or block is given, and `supervisor-lock inventory --would` lists what would have been told

### Requirement: Quiet where nobody has to act

A paused project, a fallback episode and a standby machine SHALL be listed and SHALL tell nobody. The session in which the
owner wrote in the last `presence_min` minutes SHALL NOT be in alarm for its own turn; what it launched keeps its clock. A
session that waits for the owner in an open dialog SHALL be shown as `asking` and never told to the owner here.

#### Scenario: A paused project

- **GIVEN** an alarm in a paused project
- **WHEN** the passes run
- **THEN** it is in the listing, nobody is woken, and its age counts from its deadline when the project goes on

#### Scenario: The owner opened it and left

- **GIVEN** a session the owner wrote in 25 minutes ago, with an open turn and no result since
- **WHEN** one pass runs
- **THEN** it is in alarm like any other

### Requirement: The listing answers what is going on

`supervisor-lock inventory` SHALL print, for one project or with `--all` for the machine, each row with what it is, who
answers for it, since when, its last progress and of which kind, its deadline, who was told and when; the count of what was
left out; the sources that were not read; and the time of the pass. `--json` SHALL give the same. It SHALL change nothing.

#### Scenario: A surprise question

- **GIVEN** a project with two sessions, a helper, a queued job and a container
- **WHEN** the listing is printed
- **THEN** it has the five, and the time at which that was true

### Requirement: One place decides each thing

Each source, the state of a row, the owner, the escalation, the memory between passes and the texts SHALL be separate
modules. A source SHALL know neither another source nor the rules; the rules SHALL know no source. Each limit SHALL have
one reader and one value, in the configuration.

#### Scenario: A broken source

- **GIVEN** one source made to fail on purpose
- **WHEN** the tests run
- **THEN** only the tests of that source and the one of failing sources notice, and the alarm names it

#### Scenario: A new source

- **GIVEN** a new module that reports things
- **WHEN** it is added to the list of sources
- **THEN** its things have rows and alarms without changing any other module

#### Scenario: Somebody mixes them later

- **GIVEN** a source that imports another source, or a rule that imports a source
- **WHEN** the tests run
- **THEN** one fails and names the import
