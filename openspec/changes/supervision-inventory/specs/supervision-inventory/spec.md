## ADDED Requirements

### Requirement: Everything live or owed is a row

Each pass SHALL list every session, helper, background command, process without a session, container, job, cloud run,
cloud session and open order of the owner, of every project of the machine, whoever opened it and supervised or not. A row
SHALL have an identity that survives between passes, a kind, a project, what it was asked to do, its parent, exactly one
owner, its last measured result, a deadline and a state.

#### Scenario: One of each

- **GIVEN** one thing of every kind, none of them known to any supervisor
- **WHEN** one pass runs
- **THEN** there is one row for each, with its project, what it was asked to do, its parent and its owner

#### Scenario: A helper of a helper

- **GIVEN** a session that launched a helper that launched another, and a command of the second
- **WHEN** the listing is printed
- **THEN** each one names its parent up to the session, and the session is the owner of the three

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

#### Scenario: Cut while the machine was off

- **GIVEN** a machine that was off for three days, and a helper that was in the middle of its work in the last pass before
- **WHEN** the first pass after the start runs
- **THEN** that helper is in alarm as `dead`

#### Scenario: A process of a session outside its folder

- **GIVEN** a process that carries the identifier of a session in its environment and runs in a folder of no project
- **WHEN** one pass runs
- **THEN** it has a row that names that session

#### Scenario: The folder is gone

- **GIVEN** a process whose folder was removed
- **WHEN** one pass runs
- **THEN** it has a row in alarm that says the folder no longer exists

### Requirement: What is owed has the clock of its facts

The orders SHALL come from the ledger of orders and from nowhere else, with the dates of their facts: said, voted, worked on,
sent to be accepted, to be checked by. An order SHALL be in time only while the last of them is within its limit, and its
row SHALL close only when the ledger gives it as accepted, answered or withdrawn. No other piece SHALL raise it.

#### Scenario: Nobody took it

- **GIVEN** an open order without a vote, a piece of work or an acceptance, and every session of the project at rest
- **WHEN** its limit passes
- **THEN** its row is in alarm with the reason `untaken`, and the supervisor is told

#### Scenario: Left halfway

- **GIVEN** an order that was voted, whose session says that it goes on, and without a file, a commit, a request or a
  verdict since
- **WHEN** its limit passes
- **THEN** its row is in alarm, with the time since its last fact and the session that had it

#### Scenario: Its session no longer exists

- **GIVEN** an open order whose session was archived
- **WHEN** one pass runs
- **THEN** its owner is the supervisor, and its age has not changed

#### Scenario: The acceptor does not answer, and the check is late

- **GIVEN** an acceptance that was asked for and has no verdict, and a delivered order whose check is past its date
- **WHEN** one pass runs after their limits
- **THEN** both are in alarm, and are told again until the ledger closes them

#### Scenario: The ledger cannot be read

- **GIVEN** a ledger that is damaged or of a format this version does not know
- **WHEN** one pass runs
- **THEN** the source counts as failed, and no order is shown as in time

### Requirement: What is left out is counted

A thing that a source sees and does not list SHALL be counted under a named reason, in the file and in the listing. A
process SHALL be left out only when it is in no project, carries no session and descends from none, or when it belongs to a
class of the list `ignored`.

#### Scenario: Processes of the desktop

- **GIVEN** 500 processes of the user that belong to no project and no session
- **WHEN** the listing is printed
- **THEN** it says that 500 were left out and why

#### Scenario: A program nobody foresaw

- **GIVEN** a process of an unknown program in the folder of a project, below no session and no terminal
- **WHEN** one pass runs
- **THEN** it has a row in alarm and is not in the count of what was left out

### Requirement: Only the owner exempts

`standing`, which exempts one thing without a term, and `ignored`, which leaves out a class, SHALL be read only from the
machine's own configuration, and the listing SHALL show each entry with its reason. What the toolkit itself ships in
`ignored` SHALL be limited to the support processes of the application and of the toolkit, one by one.

#### Scenario: A service of the owner

- **GIVEN** a container that the owner declared in `standing`
- **WHEN** one pass runs
- **THEN** it is listed as standing, with the reason, and is not in alarm

#### Scenario: A project declares its own exemption

- **GIVEN** a `standing` or an `ignored` list written in the folder of a project by a session
- **WHEN** one pass runs
- **THEN** it has no effect

### Requirement: A source that fails is an alarm

A source that raises an error, exceeds its time, answers something that cannot be read or older than its maximum age, or
stops being there after it had worked SHALL give a row of its own in alarm, with the error. Its earlier rows SHALL stay,
marked as not refreshed, and SHALL NOT be closed. The other sources SHALL go on.

#### Scenario: The container engine does not answer

- **GIVEN** a pass that listed two containers, and an engine that now fails
- **WHEN** the next pass runs
- **THEN** there is an alarm that names the source and its error, the two rows stay open, and the other kinds are listed

#### Scenario: A source hangs

- **GIVEN** a source that never returns
- **WHEN** its time is over
- **THEN** it counts as failed and the pass goes on

#### Scenario: An old list of the cloud

- **GIVEN** a list of cloud sessions that could not be renewed for longer than `cloud_list_max_min`
- **WHEN** one pass runs
- **THEN** the source counts as failed, and its rows are not shown as in time

#### Scenario: One record cannot be read

- **GIVEN** a source with ten records of which one is corrupt
- **WHEN** one pass runs
- **THEN** nine rows are listed and one alarm names the corrupt record

#### Scenario: Never installed

- **GIVEN** a machine without a container engine, where that source never worked
- **WHEN** one pass runs
- **THEN** there is no alarm, and the listing says that the source is not present

### Requirement: A look that fails says nothing about the thing

A source SHALL report facts and no judgement. The look at each thing and the judgement of each row SHALL have their own time
limit, `row_budget_s`, and their own error. A thing that could not be looked at SHALL keep its last known row, marked as not
refreshed, and SHALL NOT be taken as dead, as gone or as in time; when the next pass cannot either, that SHALL be its
alarm, `unread`. A new look SHALL NOT renew any of its dates.

#### Scenario: One transcript that cannot be read

- **GIVEN** 20 sessions, one of them with a transcript that never finishes being read and another whose row makes a rule fail
- **WHEN** two passes run
- **THEN** the other 18 are judged as always, and those two are in alarm with `unread` and the error

#### Scenario: The process cannot be asked

- **GIVEN** a job whose process cannot be asked whether it lives
- **WHEN** one pass runs
- **THEN** its row does not say `dead`, and its deadline is the one it had

### Requirement: Many deaths at once are one alarm

When one pass finds dead, or gone without an end of their own, at least `outage_min` things and more than half of those of
their source, there SHALL be one alarm, `outage`, that names them all, and none for each. It SHALL close when each of them is
back, replaced or accounted for, and SHALL close none of them by itself.

#### Scenario: The application closed

- **GIVEN** eight sessions at work whose processes disappear between two passes
- **WHEN** the next two passes run
- **THEN** there is one alarm that names the eight, told once to each party

#### Scenario: Only some come back

- **GIVEN** the same outage, and seven sessions that give a new step afterwards
- **WHEN** one pass runs
- **THEN** the alarm stays open, with its first age, for the one that is missing

#### Scenario: Two that end together

- **GIVEN** two helpers of six that die in the same pass
- **WHEN** one pass runs
- **THEN** each has its own alarm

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

### Requirement: The owner is who launched it

The owner of a row SHALL be the live session or helper that launched it. The supervisor of the project SHALL answer for its
sessions, for a job or cloud run whose launcher is gone, and for what the supervisor before it launched. Working in the same
folder SHALL NOT make an owner. Any other process or container launched by nobody alive SHALL be in alarm with the reason
`no-owner`, addressed to the supervisor.

#### Scenario: The one that launched it is gone

- **GIVEN** a process whose session has no process any more
- **WHEN** one pass runs
- **THEN** its row is in alarm with `no-owner` and names who launched it

#### Scenario: A leftover where somebody works

- **GIVEN** a process and a container stack in the main folder of a project, launched by nobody known, and a session that
  works in that folder and advances
- **WHEN** one pass runs
- **THEN** both are in alarm with `no-owner`

#### Scenario: Something of another live session

- **GIVEN** a process that a live session of the same project launched, and another session that asks about it
- **WHEN** the listing is printed
- **THEN** the row names the session it belongs to, and it is not in alarm for lack of owner

#### Scenario: The supervisor is relayed

- **GIVEN** a row in alarm for 40 minutes, and a command the supervisor launched, when another session takes over
- **WHEN** the next pass runs
- **THEN** the new supervisor is the owner of both and the alarm is 50 minutes old

### Requirement: What the owner of the machine started by hand is not a leftover

A process below an interactive terminal and below no session SHALL belong to the owner of the machine. Its row SHALL give no
command to remove it, and nobody but the owner SHALL be told about it.

#### Scenario: A server started in a terminal

- **GIVEN** a development server the owner started in a terminal, in the folder of a supervised project
- **WHEN** the passes of a day run
- **THEN** it is listed as the owner's and the supervisor is not told

### Requirement: A vacant post is an alarm

A supervision whose recorded supervisor is gone SHALL be a row in alarm with the reason `vacant`, from which the supervisor
is skipped as a party.

#### Scenario: The supervisor was closed

- **GIVEN** a supervision whose session was archived without a relay, with two sessions of the project at work
- **WHEN** two passes run
- **THEN** the task that wakes supervisors has it in its list, and the owner is told at the last step

### Requirement: Progress is measured on the thing itself

The last progress SHALL be a time the tool measured on the thing. A step (an order that is not a wait and was not seen
before) or activity (processor time, output that grows) SHALL renew only the quiet limit of its kind. The total limit SHALL
be renewed only by a product: a commit, the first change of a file since the last commit, or launched work that ended by
itself with an output not seen before.

#### Scenario: Busy for ever

- **GIVEN** a process that uses the processor and writes the same line without end
- **WHEN** it reaches the total limit of its kind
- **THEN** it is in alarm, although it was active in every pass

#### Scenario: A session that repeats itself

- **GIVEN** a session with an open turn that has run the same three orders again and again for 20 minutes
- **WHEN** one pass runs
- **THEN** its row is in alarm and says that it repeats itself

#### Scenario: A session in a loop with new text

- **GIVEN** a session that for two hours runs orders that are always different, or that ends a turn and starts another by
  itself every few minutes, and leaves no product
- **WHEN** it reaches the total limit
- **THEN** its row is in alarm with the reason `no-product`, and the text asks to look at it and not to stop it

#### Scenario: The same file again and again

- **GIVEN** a session that for an hour rewrites the same file, each time with another text, and whose test fails each time
  in the same way
- **WHEN** it reaches the total limit
- **THEN** its row is in alarm with the reason `no-product`

#### Scenario: Long work that advances

- **GIVEN** a session that for three hours changes one file after another, and whose tests end each time with another result
- **WHEN** every pass of those hours runs
- **THEN** it is never in alarm

#### Scenario: A session that only reads

- **GIVEN** a session with an open turn that for 40 minutes has read one new file after another and has written nothing
- **WHEN** one pass runs
- **THEN** it is not in alarm

#### Scenario: A helper works and its session does not

- **GIVEN** a session with an open turn, without a step for 20 minutes and with nothing of its own running, while one of
  its helpers advances
- **WHEN** one pass runs
- **THEN** the row of the session is in alarm and that of the helper is not

### Requirement: What is said is never progress

An answer, a review, a notice, a message received, a restart of the pass and the progress of a helper of the same session
SHALL NOT be progress of a row, and neither SHALL anything the watched party states about itself. Nobody SHALL write a proof
of life for another or for itself: a watcher SHALL write its own time only, and the sign of life of a supervisor SHALL be
its last own step.

#### Scenario: A false answer

- **GIVEN** a session that answers twice that everything goes well, with no new step in its transcript
- **WHEN** its deadline passes
- **THEN** its row is in alarm, with the time of its last real step

#### Scenario: The watcher keeps the sign of life

- **GIVEN** a supervisor whose watcher polls every minute, and whose own turn has given no step for 20 minutes
- **WHEN** one pass runs
- **THEN** the row of the supervisor is in alarm, and its lock shows the time of that last step

#### Scenario: At rest behind its watcher

- **GIVEN** a supervisor that ended its turn three hours ago, with its process alive and a watcher that polls
- **WHEN** one pass runs, and another session asks for the post
- **THEN** the supervisor is in time, and the post is not given away

### Requirement: What stays up by design is judged by its use

A container and a service SHALL be in time while the session that launched or used it has a recent step, and at most until
the total limit since it was last started or used. Looking at its state or its log SHALL NOT be use.

#### Scenario: Containers whose owner went silent

- **GIVEN** a container stack that a live session started, and that session without a step for longer than the quiet limit
  of a container
- **WHEN** one pass runs
- **THEN** its row is in alarm, although the containers answer

#### Scenario: Started and forgotten

- **GIVEN** a container stack whose session works on something else and last used it longer ago than its total limit
- **WHEN** one pass runs
- **THEN** its row is in alarm with the reason `unused`

### Requirement: Every row can reach an alarm

Each kind and state SHALL have in the configuration a limit in minutes, computed from its last progress and written in the
row as a time, so that a late pass, a sleep of the machine, a change of account or a new supervisor does not move it. A
missing limit, or one that is not a positive number, SHALL be `unknown-kind`. The age of an alarm SHALL count from the
deadline that passed, or from the first sight when it does not come from one.

#### Scenario: A table with a hole

- **GIVEN** a kind whose limit in the configuration is empty, zero or a word
- **WHEN** one pass runs
- **THEN** its rows are in alarm with `unknown-kind`

#### Scenario: A session in the middle of its turn

- **GIVEN** a session with an open turn, nothing of its own running and no dialog open
- **WHEN** the quiet limit passes without a new step
- **THEN** its row is in alarm

#### Scenario: An approval nobody sees

- **GIVEN** a session, or a helper, whose last order is open, has no process and is of the kind that ends at once
- **WHEN** the quiet limit passes
- **THEN** its row is in alarm with the reason `approval`

#### Scenario: Finished and never closed

- **GIVEN** a session of a supervised project that ended its turn 70 minutes ago and has nothing running
- **WHEN** one pass runs
- **THEN** its row is in alarm and says that it has to be closed or given work

#### Scenario: At rest in a project nobody supervises

- **GIVEN** a session that ended its turn in a project without a supervisor and has nothing running
- **WHEN** 23 hours pass, and then 25
- **THEN** it is in time in the first case, and in the second it is part of the owner's grouped notice

#### Scenario: Cut in the middle

- **GIVEN** a session that is not archived, whose turn never ended and whose process is gone
- **WHEN** 15 minutes pass
- **THEN** its row is in alarm

#### Scenario: Recorded as running, and dead

- **GIVEN** a job that its record gives as running and whose process does not exist
- **WHEN** one pass runs
- **THEN** its row is in alarm with the reason `dead`

#### Scenario: A legitimate long test

- **GIVEN** a test of 50 minutes that uses the processor, and another next to it that does not
- **WHEN** every pass of those 50 minutes runs
- **THEN** the first is never in alarm and the second is from its limit on

### Requirement: A new try keeps the age of the work

A thing that does again a work that was cut, stopped or left without its turn SHALL inherit the first start of that work for
its total limit and, when there was an alarm, its age. A try that ended by itself SHALL start the count again. What is the
same work SHALL be decided by the definition of `bounded-background-work`, and by no other.

#### Scenario: Cut and launched again

- **GIVEN** a command that is stopped and launched again every 13 minutes
- **WHEN** its first start is as old as its total limit
- **THEN** its row is in alarm, although no try reached its quiet limit

#### Scenario: A session that was woken

- **GIVEN** a session in alarm for 30 minutes that is started again and gives no step
- **WHEN** one pass runs
- **THEN** the alarm is still open and older than 30 minutes

### Requirement: A wait comes from a closed list and has an end

A row SHALL be excused only by a wait of a closed list, each with its end written as a time: another row that is in time, the
queue, a dialog, the usage limit while the time of its renewal is known, a question registered for the owner, a dated check.
Past that end, or with any other reason, it SHALL be judged alone. When the awaited row is in alarm there SHALL be one alarm,
on it. Things that wait for each other SHALL be in alarm with the reason `wait-cycle`.

#### Scenario: Waiting for something listed

- **GIVEN** a session whose open turn waits for a command that has its own row
- **WHEN** that row is in time, and later in alarm
- **THEN** the session is in time in the first case, and in the second the only alarm is that of the command

#### Scenario: Two that wait for each other

- **GIVEN** a session that waits for a helper, and that helper that waits for an order of the session
- **WHEN** one pass runs
- **THEN** there is one alarm that names the two

#### Scenario: The usage limit

- **GIVEN** two sessions cut by the usage limit, one whose record says when it is renewed and one without that time
- **WHEN** 20 minutes pass, and then 15 more after the renewal
- **THEN** the first is in time until then and in alarm afterwards if it gave no step, and the second was in alarm from its
  quiet limit

#### Scenario: A reason nobody foresaw

- **GIVEN** a thing that says it waits for something that is not in the list
- **WHEN** its limit passes
- **THEN** its row is in alarm like any other

### Requirement: A watcher is watched

A watcher SHALL have its own row, whose progress is the time of its last poll and whose end is the limit it was launched
with. That time SHALL NOT be progress of its supervisor.

#### Scenario: Alive and stuck

- **GIVEN** the watcher of a supervisor whose process lives and that has not polled for longer than its quiet limit
- **WHEN** one pass runs
- **THEN** its row is in alarm, and the watcher is not counted on to tell the supervisor

#### Scenario: Beyond its own end

- **GIVEN** a watcher launched for 30 minutes that is still there after 40
- **WHEN** one pass runs
- **THEN** its row is in alarm

### Requirement: One signal climbs with the age of the alarm

An alarm SHALL be told with the single signal `UNACCOUNTED`, to one party at a time, decided only by the age of the alarm and
by who is able to act: the session that owns it, at the end of its turn; the supervisor of the project, through its watcher;
the task that wakes supervisors; the owner of the machine, with one grouped notice in plain Spanish. No answer of any party
SHALL stop or delay the next step.

#### Scenario: Nobody solved it

- **GIVEN** an alarm open for `owner_after_min` minutes
- **WHEN** one pass runs
- **THEN** the owner gets one notice with everything that reached that step

#### Scenario: The supervisor does not act

- **GIVEN** an alarm told to a live supervisor at its first step
- **WHEN** the step of the task that wakes supervisors comes and the alarm is still open
- **THEN** that task has it in its list, although the supervisor answered every notice

#### Scenario: Already true when the watcher starts

- **GIVEN** an alarm that was open before the supervisor armed its watcher
- **WHEN** the watcher polls for the first time
- **THEN** it tells it

#### Scenario: One line for many

- **GIVEN** 30 rows of one project in alarm at once
- **WHEN** the watcher polls
- **THEN** it gives one signal with the count and the oldest ones, and the listing has all of them

#### Scenario: Nothing new

- **GIVEN** an alarm already told to a supervisor, and no new row in alarm
- **WHEN** the watcher polls again
- **THEN** it does not wake the supervisor for it before `repeat_min` minutes

### Requirement: The owner is told until they acknowledge it

The last step SHALL be repeated every `owner_repeat_min` minutes, grouped, with no maximum, until the owner acknowledges it.
Only words the owner wrote in the session that records them SHALL acknowledge a row. An acknowledged row SHALL stay listed
and in alarm, and SHALL be told again after `ack_h` hours if it is still open.

#### Scenario: Nobody answers

- **GIVEN** an alarm at the step of the owner that nobody acknowledges
- **WHEN** three days pass
- **THEN** the notice was repeated until the last hour, always with the first age of the alarm

#### Scenario: An agent acknowledges it

- **GIVEN** a session in which the owner has not written lately
- **WHEN** it records an acknowledgement
- **THEN** it is refused, and the notices go on

### Requirement: A brake that trips is an alarm

When a cap on tries, notices, wake-ups or signals is reached, whoever set it, there SHALL be an alarm with the reason `brake`
that says what was stopped and since when, and it SHALL go to the party after the one that was being told. No cap SHALL end a
climb.

#### Scenario: Waking was given up

- **GIVEN** a supervisor that the waking task tried to wake as many times as it may, without a new step
- **WHEN** one pass runs
- **THEN** the owner is told, with the tries and their times

### Requirement: The waking task looks with fresh eyes, and little

The task that wakes supervisors SHALL get only the rows that are at its step, each with its evidence, in a conversation of its
own that starts empty. For each it SHALL do one thing of a closed list and record it: wake the supervisor, hand it to the
recovery, tell the session that owns it, or pass it to the owner. What it concludes SHALL NOT close a row. After `triage_max`
times for one row, that row SHALL pass to the owner.

#### Scenario: Nothing is due

- **GIVEN** 40 rows in time and two that the supervisor is still in time to solve
- **WHEN** the task runs
- **THEN** its list is empty

#### Scenario: It finds that all is well

- **GIVEN** a row at its step that it judges to be fine three times
- **WHEN** the next pass runs
- **THEN** the row is still in alarm and the owner is told

### Requirement: A hung supervisor leaves what its recovery needs

The row of a supervisor in alarm SHALL give, in a documented format, its project, the identifiers of its session, its process
with its start time, the reason, its last own step and when, the order that is open, the state of its watcher, a known usage
limit, the age of the alarm and what was tried. The inventory SHALL NOT recover it. The row SHALL close only with an own step
later than the alarm, or with a new supervisor.

#### Scenario: The recovery reads it

- **GIVEN** a supervisor in the middle of a turn whose last step was 20 minutes ago
- **WHEN** the row is asked for with `--hung --json`
- **THEN** it has all of the above, and nothing else had to be read to know which process it is

#### Scenario: Said to be recovered

- **GIVEN** a recovery that reports success, and no step since
- **WHEN** one pass runs
- **THEN** the row is still in alarm, with the age it had

### Requirement: Every alarm reaches somebody who can act

A party that is itself in alarm, has no process, does not exist, is the only one that could answer a dialog of its own or,
being a session, has already ended its turn SHALL be skipped in the same pass. The last step, the owner, SHALL NOT be
skipped for any alarm.

#### Scenario: The one that launched it hangs too

- **GIVEN** a hung process of a session that is itself in alarm
- **WHEN** the pass that sees both runs
- **THEN** the supervisor is told in that pass, and the session is not waited for

#### Scenario: The one that launched it already ended its turn

- **GIVEN** a process without progress whose session ended its turn and is at rest
- **WHEN** its alarm starts
- **THEN** the supervisor is told in that pass, because nobody is there to read the end of a turn

#### Scenario: The supervisor looks alive and is hung

- **GIVEN** a supervisor in alarm and another alarm in its project
- **WHEN** one pass runs
- **THEN** both are in the list of the task that wakes supervisors in that same pass

#### Scenario: A dialog nobody answers

- **GIVEN** a dialog open longer than its limit in a session of a project without a supervisor, and another in a supervisor
- **WHEN** one pass runs
- **THEN** both are in one grouped notice to the owner, in that pass

#### Scenario: A dialog with a supervisor

- **GIVEN** a dialog open longer than its limit in a session of a supervised project
- **WHEN** one pass runs
- **THEN** the supervisor is told first, and the owner at the last step if it is still open

#### Scenario: The notice cannot be shown

- **GIVEN** an alarm at the step of the owner and a desktop that refuses the notice
- **WHEN** the next pass runs
- **THEN** it is sent again, and the listing says that it was not delivered

### Requirement: The first notice does not wait for the timer

While any supervisor has a watcher, a deadline or a step of the ladder that comes due SHALL be measured again and told
within one minute, without waiting for the timer. For everything that is not a running test or build, does not stay up by
design and is not in a queue, the first notice SHALL leave at 15 minutes without progress at the latest.

#### Scenario: Due between two passes

- **GIVEN** a session that stopped advancing just after a pass, and a supervisor with its watcher
- **WHEN** 15 minutes have passed since its last step
- **THEN** the supervisor has been told, although the timer has not run again

#### Scenario: It advanced in between

- **GIVEN** a row whose deadline passed after the last pass and that advanced meanwhile
- **WHEN** the watcher polls
- **THEN** it is measured again and nobody is told

#### Scenario: Many watchers at once

- **GIVEN** ten watchers that see the same deadline pass
- **WHEN** they poll
- **THEN** one of them makes the pass and the others read it

#### Scenario: The one that makes the pass hangs

- **GIVEN** a watcher that took the turn to make the pass and never ended it
- **WHEN** another watcher polls after twice the time a pass may take
- **THEN** that one makes it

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

### Requirement: What does not come from a deadline waits one pass

An alarm for lack of owner, for something unknown or dead, or for a source that fails SHALL be told from the second pass that
sees it, and SHALL be listed from the first.

#### Scenario: Seen for a moment

- **GIVEN** a process without an owner that one pass sees and the next does not
- **WHEN** both passes have run
- **THEN** nobody was told

### Requirement: Nobody is told twice for one thing

The session and the supervisor SHALL NOT be told here about background work or a wait that another piece has already told
them about. These SHALL come from here only: a session or an order without progress, and every notice of the waking task and
of the owner about any row. An alarm caused by another alarm SHALL NOT be told on its own.

#### Scenario: The review did its work

- **GIVEN** a hung command of a session that its review stopped at minute 25, and its work done again
- **WHEN** the passes of that hour run
- **THEN** the inventory told nobody

#### Scenario: The review failed

- **GIVEN** a hung command of a session, and a review that never said anything
- **WHEN** `backstop_min` minutes pass after its deadline
- **THEN** the supervisor is told by the inventory

### Requirement: Stopping something does not resolve it

A thing that was in alarm and is gone SHALL stay as `ended` until its source shows that it finished by itself, a
replacement is seen, or it is recorded why none is needed. A replacement SHALL be a new thing of the same project with the
same work, or one that `supervisor-lock inventory outcome` names and the tool finds. Without any of them, `outcome_min`
minutes later the row SHALL be in alarm again.

#### Scenario: Stopped, and its work was needed

- **GIVEN** a hung command that its session stopped before anybody else was told
- **WHEN** 30 minutes pass without a replacement
- **THEN** there is an alarm that names the work

#### Scenario: Launched again

- **GIVEN** the same command, launched again after it was stopped
- **WHEN** one pass runs
- **THEN** the old row closes and names the new one, which keeps the age of the work

#### Scenario: It ended by itself

- **GIVEN** a command in alarm that then ends, and whose record says so
- **WHEN** one pass runs
- **THEN** its row closes and nothing is asked

#### Scenario: A replacement that does not exist

- **GIVEN** an outcome that names a commit, a run or a row that the tool does not find, or that is older than the alarm
- **WHEN** it is recorded
- **THEN** it is refused and the row stays

### Requirement: Closing without a replacement needs an account

An outcome that says no replacement is needed SHALL carry what it was for, why it was left over and what was saved of it.
It SHALL be refused from the session that owned the thing, and shown as said by who recorded it, never as proven.

#### Scenario: Cleaned by hand

- **GIVEN** 12 processes in alarm that somebody stopped all at once
- **WHEN** the listing is printed
- **THEN** it still has the 12, with what each one was, who launched it and since when, until each has its account

#### Scenario: The one that stopped it says it was nothing

- **GIVEN** a session that stopped its own hung command
- **WHEN** it records that no replacement is needed
- **THEN** it is refused, and the text says who can record it

### Requirement: Work that fails again and again is told differently

The inventory SHALL count, for 24 hours, how many alarms the same work of a project gave, and how many the things launched
by the same owner gave whatever their name. From the third one of either it SHALL go to the supervisor at once, and the text
SHALL say how many times it happened and ask for the cause instead of another try.

#### Scenario: Third time

- **GIVEN** a command that hung and was launched again twice
- **WHEN** it hangs for the third time
- **THEN** the supervisor is told in that pass, with the three times

#### Scenario: Third time under another name

- **GIVEN** a session whose hung command was launched again twice, each time written in another way
- **WHEN** the third one hangs
- **THEN** the supervisor is told in that pass, with the three

### Requirement: Those who watch, watch each other

A pass SHALL leave the time it ended. The watcher of every supervisor, the end of a supervisor's turn and the task that
wakes supervisors SHALL tell when the last complete pass is older than `stale_after_min` minutes or ended with an error. The
pass SHALL give an alarm when that task has not run for `wake_task_max_min` minutes while the application is open. These
notices SHALL be given in every mode but `off`.

#### Scenario: The timer died

- **GIVEN** a machine whose timer no longer runs
- **WHEN** the watcher of any supervisor polls 30 minutes after the last pass
- **THEN** it says that the inventory is stopped and since when

#### Scenario: The timer died and nobody supervises

- **GIVEN** a machine whose timer no longer runs, without a supervisor or with a hung one
- **WHEN** the task that wakes supervisors runs
- **THEN** the owner gets one notice that says so

#### Scenario: The task that wakes supervisors died

- **GIVEN** an open application whose task has not run for longer than its limit
- **WHEN** one pass runs
- **THEN** there is an alarm, and the supervisors and the owner are its parties

#### Scenario: A pass that fails half way

- **GIVEN** a pass that cannot write its file
- **WHEN** the next watcher polls
- **THEN** it tells the failure, and does not read the old file as good

#### Scenario: One breaks the other

- **GIVEN** an error in the rest of the work of the timer, or in the pass
- **WHEN** the timer runs
- **THEN** the other one is done all the same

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

### Requirement: The trial has an end and somebody who answers for it

With `mode` in `shadow`, the default of the toolkit, a pass SHALL write down each notice it would have sent, with its party and
time, and SHALL tell nobody except as "Those who watch, watch each other" says. The trial SHALL have a date on which it ends,
`trial_h` hours after its first pass, and a session that answers for it. Past that date, a trial still in `shadow` SHALL be an
alarm of that session and of the owner. `on` SHALL be given to the machine or to a list of projects.

#### Scenario: Measuring the noise

- **GIVEN** the shadow mode and an alarm that reaches the owner's step
- **WHEN** the passes run
- **THEN** no notice, signal or block is given, and `supervisor-lock inventory --would` lists what would have been told

#### Scenario: Forgotten in shadow

- **GIVEN** a trial that began 49 hours ago
- **WHEN** one pass runs
- **THEN** whoever answers for it and the owner are told that the trial is over and the decision is missing

#### Scenario: One project first

- **GIVEN** the shadow mode and one project in the list of those that are on
- **WHEN** the same alarm exists in that project and in another
- **THEN** only the first one is told

### Requirement: An old signal goes on a written date

Each signal this change covers SHALL have in the configuration the date on which it is retired. From that date it SHALL NOT be
given in the projects where the inventory is `on`, and SHALL go on in the others. A covered signal that has no date, or whose
date passes while its project is still in `shadow`, SHALL be an alarm of whoever answers for the trial.

#### Scenario: The date comes

- **GIVEN** a signal whose date is today, a project that is `on` and another in `shadow`, with the same hung session in each
- **WHEN** the watchers poll
- **THEN** the first gives only `UNACCOUNTED`, the second gives the old signal, and there is an alarm for the second

### Requirement: Quiet only where the owner ordered it

A paused project and a standby machine SHALL be listed and SHALL tell nobody. In a fallback episode the steps that open a
turn of the plan SHALL be skipped and the owner's kept, except in a project that stays on the plan, where nothing changes.
The session in which the owner wrote in the last `presence_min` minutes SHALL NOT be in alarm for its own turn; what it
launched keeps its clock.

#### Scenario: A paused project

- **GIVEN** an alarm in a paused project
- **WHEN** the passes run
- **THEN** it is in the listing, nobody is woken, and its age counts from its deadline when the project goes on

#### Scenario: A fallback episode

- **GIVEN** a fallback episode, an alarm in a project that stays on the plan and another in one that does not
- **WHEN** both reach their steps
- **THEN** the first climbs as always, and of the second only the owner is told

#### Scenario: The owner opened it and left

- **GIVEN** a session the owner wrote in 25 minutes ago, with an open turn and no step since
- **WHEN** one pass runs
- **THEN** it is in alarm like any other

### Requirement: The listing answers what is going on

`supervisor-lock inventory` SHALL print, for one project or with `--all` for the machine, each row with what it is, what it
was asked to do, who answers for it, since when, its last progress and of which kind, its deadline, who was told and when;
the count of what was left out; the sources that were not read; and the time of the pass. `--json` SHALL give the same. It
SHALL change nothing.

#### Scenario: A surprise question

- **GIVEN** a project with two sessions, a helper, a queued job and a container
- **WHEN** the listing is printed
- **THEN** it has the five, and the time at which that was true

### Requirement: One place decides each thing

The reading of each type of source, the rules, the memory between passes, the texts and the pass SHALL be separate modules.
A source SHALL know neither another source nor the rules; the rules SHALL know no source, no clock and no file. Each limit
SHALL have one reader and one value, in the configuration.

#### Scenario: A new source

- **GIVEN** a new module that reports things
- **WHEN** it is added to the list of sources
- **THEN** its things have rows and alarms without changing any other module

#### Scenario: Somebody mixes them later

- **GIVEN** a source that imports another source, or a rule that imports a source
- **WHEN** the tests run
- **THEN** one fails and names the import
