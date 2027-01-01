## ADDED Requirements

### Requirement: Every session, helper and background process is a row

Each pass SHALL list, for every project of the machine and whoever opened them, the sessions, the helpers without an end, the
background commands of the sessions and the processes in a project below no session. A project SHALL be the main checkout of a
folder that has a session, a process or a lock. A row SHALL have an identity that survives between passes, kind, project, what
it was asked to do, parent, owner, last progress, deadline and state.

#### Scenario: One of each

- **GIVEN** a session, a helper of it, a helper of that helper, a background command and a process without a session, none known
  to any supervisor
- **WHEN** one pass runs
- **THEN** each has its row, with its project, its parent and its owner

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
- **WHEN** the first passes after the start run
- **THEN** it has a row in alarm

#### Scenario: A process whose folder is gone

- **GIVEN** a process that carries the identifier of a session in its environment, and whose folder was removed
- **WHEN** one pass runs
- **THEN** it has a row that names that session and says the folder no longer exists

### Requirement: What is left out is counted

A process that is seen and not listed SHALL be counted under a named reason, in the file and in the listing. It SHALL be left
out only when it is in no project, carries no session and descends from none, or when it belongs to a class of a list written in
the code, which holds only the support processes of the application and of the toolkit, each with its reason.

#### Scenario: Processes of the desktop

- **GIVEN** 500 processes of the user that belong to no project and no session
- **WHEN** the listing is printed
- **THEN** it says that 500 were left out and why

#### Scenario: A program nobody foresaw

- **GIVEN** a process of an unknown program in the folder of a project, started by an agent that is gone
- **WHEN** one pass runs
- **THEN** it has a row and is not in the count of what was left out

### Requirement: A helper that ended has not necessarily delivered

The end of a helper SHALL be one of three: `delivered`, when its last record is an answer of its own; `cut`, when that record is
an error of the API or an interruption; `empty`, when it ended with a background command of its own still alive or without any
text. Only the first SHALL close its row. The other two SHALL be in alarm, unless the same session launched another helper with
the same title afterwards.

#### Scenario: Cut by an error of the API

- **GIVEN** a helper whose last record is a message of the assistant without an order, marked as an error of the API
- **WHEN** two passes run
- **THEN** its row is in alarm with the reason `cut`

#### Scenario: It talks about an error

- **GIVEN** a helper whose last answer explains an error of the API that it studied
- **WHEN** one pass runs
- **THEN** it is `delivered`

#### Scenario: It ended waiting

- **GIVEN** a helper that ended saying that it waits for its tests, with that command still alive
- **WHEN** two passes run
- **THEN** its row is in alarm with the reason `empty`

### Requirement: What cannot be read is an alarm and not a death

A source SHALL report facts and no judgement. A source that raises, exceeds its time or answers nonsense SHALL be a row in alarm
with its error. A thing whose look fails SHALL keep its last row and its dates, marked as not refreshed, and SHALL NOT be taken
as dead, gone or in time; when the next pass cannot either, it SHALL be in alarm, `unread`. The rest of the pass SHALL go on.

#### Scenario: A source hangs or fails

- **GIVEN** a pass that listed three helpers, and a source of helpers that now never returns, or raises
- **WHEN** the next pass runs
- **THEN** there is an alarm that names the source, the three rows stay open, and sessions and processes are listed

#### Scenario: One transcript that cannot be read

- **GIVEN** 20 sessions, one with a transcript that never finishes being read and another whose row makes a rule fail
- **WHEN** two passes run
- **THEN** the other 18 are judged as always, and those two are in alarm with `unread` and the error

#### Scenario: The list of processes comes empty

- **GIVEN** a system whose list of processes cannot be read
- **WHEN** one pass runs
- **THEN** the source counts as failed, and no process is taken as ended

### Requirement: What is unknown is an alarm

A kind or state without a limit, a limit that is not a positive number or is above its maximum in the code, a thing whose
progress cannot be dated and a date later than the pass SHALL be in alarm with that reason. Nothing unknown SHALL be shown as in
time.

#### Scenario: A new type of source

- **GIVEN** a source that reports a kind the inventory has never seen, added only to the list of sources
- **WHEN** one pass runs
- **THEN** its row is in alarm with the reason `unknown-kind`

#### Scenario: A limit raised until nothing is late

- **GIVEN** a limit of 100000 minutes in the configuration
- **WHEN** one pass runs
- **THEN** the maximum of the code is used, and an alarm says so

### Requirement: The owner is who launched it

The owner of a row SHALL be the live session that launched it, directly or through its helpers; the owner of a session, the
supervisor of its project. Working in the same folder SHALL NOT make an owner. A process launched by nobody alive SHALL be in
alarm with the reason `no-owner`. A new supervisor SHALL inherit the rows of the one before, with their age.

#### Scenario: The one that launched it is gone

- **GIVEN** a process whose session has no process any more
- **WHEN** two passes run
- **THEN** its row is in alarm with `no-owner` and names who launched it

#### Scenario: A leftover where somebody works

- **GIVEN** a process launched by nobody known in the main folder of a project, and a session that works there and advances
- **WHEN** two passes run
- **THEN** the process is in alarm with `no-owner`

#### Scenario: The supervisor is relayed

- **GIVEN** a row in alarm for 40 minutes when another session takes over
- **WHEN** the next pass runs, 10 minutes later
- **THEN** the new supervisor is told, and the alarm is 50 minutes old

### Requirement: What the owner of the machine started by hand is theirs

A process below an interactive terminal or below the desktop, and below no session, SHALL belong to the owner of the machine:
listed, with no order to end it and told to nobody. One that carries the identifier of a session SHALL belong to that session,
terminal or not.

#### Scenario: A server in a terminal and an editor from the menu

- **GIVEN** both, in the folder of a supervised project
- **WHEN** the passes of a day run
- **THEN** they are listed as the owner's and nobody is told

### Requirement: Progress is measured on the thing itself

The last progress SHALL be a time measured on the thing. A step SHALL renew the quiet limit: for a session or helper, an order
that is not a wait and that it had not run before with the same arguments; for a process, output that grows or processor time
above a minimum. Only a product SHALL renew the total limit: a commit, a test or build that ended, a helper that delivered, or
the first change of a file since the last commit.

#### Scenario: A session that repeats itself

- **GIVEN** a session with an open turn that has run the same three orders again and again for 20 minutes
- **WHEN** one pass runs
- **THEN** its row is in alarm and says that it repeats itself

#### Scenario: A loop with new text

- **GIVEN** a session that runs orders that are always different, or that starts a turn by itself every few minutes, and leaves no
  product
- **WHEN** it reaches the total limit
- **THEN** its row is in alarm with the reason `no-product`, and the text asks to look at it and not to stop it

#### Scenario: Busy for ever

- **GIVEN** a background command that uses the processor and writes the same line without end
- **WHEN** it reaches the total limit of its kind
- **THEN** it is in alarm, although it was active in every pass

#### Scenario: Reading, and long work

- **GIVEN** a session that for 40 minutes reads one new file after another, and another that for three hours changes files and ends
  tests
- **WHEN** every pass of that time runs
- **THEN** neither is ever in alarm

### Requirement: What is said is never progress

An answer, a review, a notice, a message received, a sign of life that anybody writes, a restart of the pass and the progress of
a helper SHALL NOT be progress of a row.

#### Scenario: A false answer

- **GIVEN** a session that answers twice that everything goes well, with no new step in its transcript
- **WHEN** its deadline passes
- **THEN** its row is in alarm, with the time of its last real step

#### Scenario: The watcher keeps the lock

- **GIVEN** a supervisor whose lock is renewed every minute, and whose open turn has given no step for 20 minutes
- **WHEN** one pass runs
- **THEN** its row is in alarm

#### Scenario: A helper works and its session does not

- **GIVEN** a session with an open turn, without a step for 20 minutes and with nothing of its own running, while a helper that it
  does not wait for advances
- **WHEN** one pass runs
- **THEN** the row of the session is in alarm and that of the helper is not

### Requirement: Everything at work has a deadline

A session or helper with an open turn and a background process SHALL have a quiet and a total limit, in one table of the
configuration, written in the row as a time. A test or build that executes now SHALL have its own, whatever its name says. An
order of the kind that ends at once, open and without a process, SHALL be `approval`; a turn whose process is gone, `dead`.

#### Scenario: A hung session

- **GIVEN** a session with an open turn, nothing of its own running and no dialog open
- **WHEN** the quiet limit passes without a new step
- **THEN** its row is in alarm

#### Scenario: A legitimate long test beside a hung one

- **GIVEN** a test of 50 minutes that uses the processor, and another next to it that does not
- **WHEN** every pass of those 50 minutes runs
- **THEN** the first is never in alarm and the second is from its limit on

#### Scenario: Called a test

- **GIVEN** a background command with "test" in its name that only sleeps
- **WHEN** one pass runs
- **THEN** it has the limits of a command

#### Scenario: An approval nobody sees

- **GIVEN** a session or a helper whose last order is a reading, open for longer than the quiet limit and without a process
- **WHEN** one pass runs
- **THEN** its row is in alarm with the reason `approval`

#### Scenario: Cut in the middle

- **GIVEN** a session that is not archived, whose turn never ended and whose process is gone
- **WHEN** two passes run
- **THEN** its row is in alarm with the reason `dead`

### Requirement: A supervisor at rest has a live watcher

A supervisor with its turn over SHALL be in time only while its process and a watcher of it live, or while its project is paused.
Otherwise it SHALL be in alarm after the quiet limit with the reason `no-watcher`. A supervision whose session is gone SHALL be
in alarm with the reason `vacant`.

#### Scenario: Its watcher died

- **GIVEN** a supervisor that ended its turn 20 minutes ago and has no watcher alive
- **WHEN** one pass runs
- **THEN** its row is in alarm with the reason `no-watcher`

#### Scenario: On guard for hours

- **GIVEN** a supervisor that ended its turn three hours ago, with its process and its watcher alive
- **WHEN** one pass runs
- **THEN** it is in time

### Requirement: A wait comes from a closed list and has an end

Only these waits SHALL excuse a row: another row that is in time, which also stops the total limit; the queue of heavy work, while
whoever holds the slot has a row in time; a dialog, until its limit; the open dialog of a questions session, without limit,
because it waits for the owner by design; the usage limit, until 15 minutes after its known renewal.
Any other reason SHALL excuse nothing. When the awaited row is in alarm there SHALL be one alarm, on it. Things that wait for each
other SHALL be in alarm, `wait-cycle`.

#### Scenario: Waiting for a long test

- **GIVEN** a session that read for 15 minutes and then waits for its own test of 110 minutes, which advances
- **WHEN** every pass of that time runs
- **THEN** neither is in alarm

#### Scenario: What it waits for hangs

- **GIVEN** a session whose open turn waits for a command that passes its limit
- **WHEN** one pass runs
- **THEN** there is one alarm, that of the command

#### Scenario: Waiting for something that ended

- **GIVEN** a session that waits for a process that no longer exists
- **WHEN** the quiet limit passes
- **THEN** its row is in alarm

#### Scenario: The usage limit

- **GIVEN** two sessions cut by the usage limit, one whose record says when it is renewed and one without that time
- **WHEN** 20 minutes pass
- **THEN** the first is in time, and the second in alarm

#### Scenario: The questions session waits for the owner

- **GIVEN** a questions session with a dialog open for 90 minutes, and another session with the same dialog
- **WHEN** one pass runs
- **THEN** the first is in time and nobody is told of it, and the second is in alarm

#### Scenario: Ordered asleep

- **GIVEN** a hung session that the project declares asleep
- **WHEN** one pass runs
- **THEN** it has no row

#### Scenario: A question to the owner

- **GIVEN** a hung session that registers a question for the owner
- **WHEN** its limit passes
- **THEN** it is in alarm like any other

### Requirement: Many at once are one alarm

When at least `together_min` rows of a kind, and more than half of those alive (not at rest, or in alarm), die or pass their limit
within
`together_window_min` minutes, there SHALL be one alarm, `together`, that names them and asks for the common cause. It SHALL stay
open, with its first age, until each of them gave a new step or ended.

#### Scenario: The provider does not answer

- **GIVEN** eight sessions in the middle of a turn that get no answer for 15 minutes
- **WHEN** the passes run, and then seven of them go on
- **THEN** there is one alarm that names eight, and later the same one, with its first age, names one

#### Scenario: Two of six

- **GIVEN** two helpers of six that pass their limit in the same pass
- **WHEN** one pass runs
- **THEN** there are two alarms

### Requirement: An alarm climbs until somebody can act

An alarm SHALL be told with the single signal `UNACCOUNTED` to the supervisor of the project, and from `owner_after_min` minutes of
age to the owner of the machine, in one grouped notice repeated every `owner_repeat_min` minutes while it is open, with no maximum.
Its age SHALL count from the deadline that passed. No answer SHALL stop or delay it. The supervisor SHALL be told of a row once,
again when its reason changes and again every `repeat_min`. A row whose session another signal of its watcher named within
`repeat_min` SHALL count as told.

#### Scenario: A hung session of a supervised project

- **GIVEN** a session in alarm, and a supervisor with its watcher alive
- **WHEN** the watcher polls
- **THEN** it gives one signal that says what is hung, whose it is and since when

#### Scenario: Another signal said it

- **GIVEN** a hung session that the watcher has just named with another signal
- **WHEN** the watcher polls
- **THEN** it gives no `UNACCOUNTED` for it until `repeat_min` passes

#### Scenario: Many rows

- **GIVEN** 30 rows of one project in alarm, some of them from before the watcher was armed
- **WHEN** the watcher polls, and polls again
- **THEN** it gives one signal with the count and the oldest ones, and is silent until there is a new one or `repeat_min` passes

#### Scenario: The supervisor is in the middle of a turn

- **GIVEN** an alarm of a project whose supervisor works and therefore has no watcher
- **WHEN** its turn ends
- **THEN** the end of the turn gives it the rows, and the alarm did not count as told before that

#### Scenario: Nobody solves it, or nobody is there

- **GIVEN** an alarm that a supervisor answered three times, one of a hung supervisor and one of a project without any
- **WHEN** each is `owner_after_min` minutes old
- **THEN** the owner gets one notice with the three, and again while they are open

#### Scenario: The notice cannot be shown

- **GIVEN** an alarm at the step of the owner and a desktop that refuses the notice
- **WHEN** the next pass runs
- **THEN** it is sent again, and the listing says that it was not delivered

### Requirement: Nobody is told twice for one thing

The alarm of a background command or helper whose session lives and is not in alarm SHALL wait `backstop_min` minutes before its
first step, because the review of that session comes first, and its other step SHALL count from there. An alarm without a deadline
of its own (`no-owner`, `dead`, `cut`, `empty`, `vacant`, `unread`, a failed source) SHALL be told from the second pass that sees it.

#### Scenario: The review did its work

- **GIVEN** a hung command of a session that its review stopped 10 minutes after its deadline
- **WHEN** the passes of that hour run
- **THEN** the inventory told nobody

#### Scenario: The review failed

- **GIVEN** the same command, and a review that never said anything
- **WHEN** `backstop_min` minutes pass after its deadline
- **THEN** the supervisor is told

#### Scenario: Its session hangs too

- **GIVEN** a hung command of a session that is itself in alarm
- **WHEN** one pass runs
- **THEN** the supervisor is told of both without that delay

### Requirement: Coming back is not being late

After more than `gap_min` minutes without a complete pass (a sleep, a restart, a dead timer) or when a pause ends, what was in time
SHALL get one quiet limit from that moment. What was in alarm SHALL keep its age, and SHALL be told to its supervisor before the
owner.

#### Scenario: Eight hours asleep

- **GIVEN** a machine that wakes after eight hours, with one session that was in time and another in alarm
- **WHEN** the first pass runs, and another 15 minutes later without a new step
- **THEN** the first session is in alarm only in the second pass, the other keeps its age, and the supervisor hears before the owner

### Requirement: The pass survives

The timer SHALL run the pass as a process of its own, after its present work, ended at a hard limit. One lock SHALL order every
pass, and one that lost it SHALL write nothing. A pass SHALL leave when it ended, who made it and its error. When the timer has made
none for `stale_after_min` minutes, or the memory is missing or damaged after a first pass, that SHALL be an alarm. A damaged memory
SHALL be kept aside.

#### Scenario: It hangs

- **GIVEN** a pass that never ends
- **WHEN** the timer runs twice
- **THEN** the present work of the timer was done both times, and the second pass is made

#### Scenario: The timer died and the watchers hide it

- **GIVEN** a machine whose timer no longer runs, and a watcher that makes passes
- **WHEN** `stale_after_min` minutes have gone since the last pass of the timer
- **THEN** there is an alarm that says so

#### Scenario: A slow pass that lost its turn

- **GIVEN** a pass whose lock another one took over
- **WHEN** it ends
- **THEN** its result is discarded

#### Scenario: The memory is damaged

- **GIVEN** a memory with three alarms that is cut in half
- **WHEN** the next pass runs
- **THEN** the file is kept aside, there is an alarm `memory-lost`, and everything alive has its row again

### Requirement: The first notice does not wait for the timer

A watcher that sees a deadline or a step pass since the last pass SHALL have a pass made then, one for all the watchers and at most
once a minute. So, with a watcher alive, a session without a step in its open turn SHALL be told at 15 minutes at the latest.

#### Scenario: Due between two passes

- **GIVEN** a session that stopped advancing just after a pass, a supervisor with its watcher and nine watchers more
- **WHEN** 15 minutes have passed since its last step
- **THEN** its supervisor has been told, and only one pass was made for it

#### Scenario: It advanced in between

- **GIVEN** a row whose deadline passed after the last pass and that advanced meanwhile
- **WHEN** the watcher polls
- **THEN** it is measured again and nobody is told

### Requirement: It only looks, and it is cheap

A pass SHALL NOT stop, restart, message or change any thing it lists, nor use a model, and SHALL end within `pass_budget_s` seconds;
what it did not reach SHALL be marked as not refreshed. Of a command it SHALL keep only the program, the first words and the folder,
without secrets; of an environment, only the identifier of the session.

#### Scenario: Everything in alarm

- **GIVEN** a machine where every row is in alarm
- **WHEN** ten passes run
- **THEN** every process and session is as it was

#### Scenario: A secret in a command

- **GIVEN** a process launched with a token among its arguments
- **WHEN** one pass runs
- **THEN** neither the file nor the listing contains the token

### Requirement: A watcher at rest is cheap

A watcher SHALL list each folder of app records at most once per pass, whatever reads it, SHALL read again only a record whose
file changed (inode, size, time), and SHALL NOT read every record to find one whose identifier names its file. Its target at
rest is 5 % of one core or less, without announcing any line later than its source already allows.
It SHALL read a conversation that only grew from where its last look ended, and MAY look less often for what it found
nothing of, as long as no signal of a new fact comes more than one minute later for it.

#### Scenario: Nothing found and nothing changed

- **GIVEN** a session with nothing live or recorded that time alone can make due, and no result that nobody has shown
- **WHEN** its conversation does not change
- **THEN** its background work and the project's results are looked at every five minutes instead of every minute, and at
  once the minute after something changes or is found

#### Scenario: Passes over an unchanged state

- **GIVEN** app records, questions in the queue and nothing that changes
- **WHEN** more passes run
- **THEN** no record is read again and each folder is listed once more per added pass, with one question or with eight

### Requirement: It starts in shadow and by project

`mode` SHALL be `off`, as shipped, `shadow` or `on`, and a list SHALL name the projects that are `on` while the rest are in
`shadow`. In shadow a pass SHALL write each notice it would have sent, with its party and its time, and SHALL tell nobody. A paused
project, a standby machine and, for its own turn, a session in which the owner wrote in the last `presence_min` minutes SHALL be
listed and told to nobody.

#### Scenario: Measuring the noise

- **GIVEN** the shadow mode and an alarm that reaches the owner's step
- **WHEN** the passes run
- **THEN** no notice, signal or block is given, and `supervisor-lock inventory --would` lists what would have been told

#### Scenario: One project first

- **GIVEN** one project in the list and the same alarm in it and in another
- **WHEN** the watchers poll
- **THEN** only the supervisor of the first is told

#### Scenario: The owner opened it and left

- **GIVEN** a session the owner wrote in 25 minutes ago, with an open turn and no step since
- **WHEN** one pass runs
- **THEN** it is in alarm like any other

### Requirement: The listing answers what is going on

`supervisor-lock inventory` SHALL print, for one project or with `--all`, each row with what it is, what it was asked to do, its
parent, who answers for it, its last progress, its deadline, its alarm with the reason, who was told and when, and for a leftover
the exact order that ends that process and only that one; what was left out; what was not read; what this version does not look
at; and the time of the pass. `--json` SHALL give the same. It SHALL change nothing.

#### Scenario: A surprise question

- **GIVEN** a project with two sessions, one at rest, a helper and a background command
- **WHEN** the listing is printed
- **THEN** it has the four, the time at which that was true, and says that containers, the queue, the cloud and orders are not in it

#### Scenario: A hung supervisor

- **GIVEN** a supervisor in the middle of a turn whose last step was 20 minutes ago
- **WHEN** the listing is asked for with `--hung --json`
- **THEN** it gives, in the documented format, what its recovery needs to identify its process, its last step and what it had running

### Requirement: One place decides each thing

The reading of each type of source, the rules, the memory, the texts and the pass SHALL be separate modules. A source SHALL know
neither another source nor the rules; the rules SHALL know no source, no clock and no file.

#### Scenario: Somebody mixes them later

- **GIVEN** a source that imports another source, or a rule that imports a source
- **WHEN** the tests run
- **THEN** one fails and names the import
