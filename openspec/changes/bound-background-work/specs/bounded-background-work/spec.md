## ADDED Requirements

### Requirement: R0 What counts as background work

The tasks of a session SHALL be its helpers, at any depth of its folder of helpers; every command that it or a helper of it runs; its waits;
its loose processes (R0d); and the detached jobs and cloud runs whose record names it, with or without a wait.

#### Scenario: R0.1 A detached job nobody waits for

- **GIVEN** a detached job that its session launched and never waited for
- **WHEN** 15 minutes pass in the queue
- **THEN** its review is due like that of a command

#### Scenario: R0.4 A helper of a workflow

- **GIVEN** a helper whose record is two folders below those of the others, and that hangs
- **WHEN** 15 and 30 minutes pass, and its session answers
- **THEN** its session is told and then its supervisor, as with any other

### Requirement: R0b What is left out

Only an order under which all that runs is one watcher of the supervision SHALL be left out: a real `supervisor-lock wait` or `wait-closer` of this machine whose
owner is the session itself, below nothing but shells and the programs that only start others (`timeout`, `env`, `nohup`…). Its processes SHALL say it and never the
text of the order: one that names a watcher and runs something else, one with another program beside it, and the watcher of another session are tasks.

#### Scenario: R0.3 A watcher with company

- **GIVEN** a command that runs `supervisor-lock wait` and another program, once for each way of joining them
- **WHEN** the watchers look
- **THEN** every one is a task, and so is the watcher of another session; the watcher alone is not, whatever goes in front: `timeout 22000`, `cd …; exec env … nohup`

### Requirement: R0c The commands of a helper

A command that a helper runs, in its own turn or in the background, SHALL be a task of its own, with its clock, its limit, its answers and its
notices, asked of the session that launched the helper. What the helper produces meanwhile SHALL NOT count for it. When it ends while its
helper lives, it SHALL leave no case.

#### Scenario: R0.5 It hangs below a helper that writes

- **GIVEN** a helper that goes on writing files, approved every time, while a command in its own turn hangs
- **WHEN** that command is 15, 20 and 30 minutes old
- **THEN** the session is told of the command at 15 and 20, and the supervisor at 30

#### Scenario: R0.6 Moved to the background

- **GIVEN** a command that a helper began in its turn and that the application moved to the background after 10 minutes
- **WHEN** 20 more minutes pass and its session answers
- **THEN** the supervisor is told, with 30 minutes

### Requirement: R0d Loose processes

A process that a command of a live session started and that no longer hangs from that session (`nohup`, `setsid`, `&`) SHALL be a task of it, as
old as the process, once for each tree. A tree SHALL be left out only when its top, or what started it, is a program of `window_programs` or the
application; when it is a helper that `git` leaves; or when it only looks after a detached job or a cloud run, which is a task itself.

#### Scenario: R0.7 A loop left behind

- **GIVEN** a loop launched with `nohup` whose parent is now the first process of the machine
- **WHEN** 15 and 30 minutes pass, and its session answers
- **THEN** its session is told and then its supervisor

#### Scenario: R0.8 A window for the owner

- **GIVEN** a browser that a session opened for the owner
- **WHEN** two hours pass
- **THEN** nobody is told anything

#### Scenario: R0.10 What is not work of anybody

- **GIVEN** two helpers of a browser, one below it and one already on its own; a server of the application; the monitor that `git` leaves; and the poller of a cloud run
- **WHEN** 16 hours pass
- **THEN** nobody is told of any of the five, and the cloud run has its own clock

#### Scenario: R0.11 What a job covers

- **GIVEN** a detached job whose processes hang for 40 minutes, and a loop that the same command left outside the job
- **WHEN** its session answers and the watchers look
- **THEN** the supervisor is told of two tasks, the job and the loop, and not of the processes of the job

### Requirement: R0e A helper leaves when its end is seen

A helper SHALL leave the list only when its end is seen: the notice of its end, or the mark of end in its record; a last turn closed with a text;
its hand-back, with its result; or, in a workflow, its result in the journal of the run. One whose record is missing, cut, unreadable or silent, for
however long, SHALL stay with its age, unmeasured, and the text SHALL say that it cannot be read.

A helper is its session and its id, and not the place of its record: when a session goes to another folder and its records go with it, each helper SHALL keep its start,
its clocks, what was answered of it and the commands that it launched, and nothing of it SHALL be told again. A helper whose end had been counted SHALL NOT come back
to the list, and one that came back in a state already written SHALL leave it at the next look without a notice, a case or an end of its own.

#### Scenario: R0.2 Silent for two days

- **GIVEN** a helper without a record for 49 hours and without an end
- **WHEN** the watchers look
- **THEN** it is on the list, past its limit, and its supervisor goes on being told

#### Scenario: R0.9 Its record is lost

- **GIVEN** three helpers of 10 minutes whose record is deleted, overwritten with half a line, or made unreadable
- **WHEN** 20 more minutes pass and their session answers
- **THEN** the session was told of the three, and the supervisor hears of them at 30

#### Scenario: R0.12 Every way to finish

- **GIVEN** four helpers with records of the real shape: one closed with a text, one whose last call is its hand-back, one of a workflow whose last call gives its result and has it in the journal, and one of a workflow with a last call and nothing in the journal
- **WHEN** 60 minutes pass
- **THEN** the first three left without a case, and the supervisor was told of the fourth

#### Scenario: R0.13 The session goes to another folder

- **GIVEN** a helper that had ended, one that goes on, a command and a wait that a helper launched
- **WHEN** their session goes to another folder, or to two others and back
- **THEN** each party is told the same and at the same minutes as without the change, and each end is recorded once

#### Scenario: R0.14 One of the records does not arrive

- **GIVEN** two helpers, one that ended and one whose record is lost on the way
- **WHEN** their session goes to another folder
- **THEN** only the lost one is told, at the minutes of R0.9

#### Scenario: R0.15 The state was already written

- **GIVEN** a state where two helpers that ended, one well and one not, are kept under both folders and as live work
- **WHEN** the next look comes
- **THEN** both are out of the list, and there is no notice, case or end that was not there before

### Requirement: R1 The clock belongs to the work

The age of a task SHALL count from the first time its goal was asked for, adding every try that was cut: stopped, killed, timed out or
left without its turn. A try that ended by itself SHALL start the clock again. No review, queue, wait, signal, other session or edit
in between SHALL.

#### Scenario: R1.2 Another session goes on with it

- **GIVEN** a command approved at 15 that was killed at 20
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

A try SHALL count as cut, whatever its exit code, when its end left no notice and no record; or when, without a test in it, it failed
with the same error as the try before. It SHALL count as cut too when it ended while its review was owed without news since then,
except a command seen to end with exit code 0 that has no pipe: that one is an end, recorded as the record mode does. A command
with a pipe stays cut, whatever it printed, because the exit code of a pipe hides what died inside it.

An end that was written SHALL be read wherever the CLI writes it: the notice, by the name of the task or of its call; the result of the call, in the
thread of whoever launched it, also when the call was written after the command began or waited for its turn; and the answer to the order of stopping
it. Only what was asked and answered is the conversation: a line of any other kind, known or not, SHALL NOT hide an end. A turn that went on without a
result that can be read saw the end. A command whose process is there has not ended, whatever it turned into, and the copy of itself that a shell makes
is not another command: the clock of the machine going back does not change that.

An end SHALL count for a command only when it is that of its own call. The result of a call in the background names its task: it is its call when
both names are the same, and no other is. A command of a turn has no such name: of several equal calls, one whose result was written while the
command was still there is not its own. When more than one end may still be its own, or a thread cannot be read, it ended and it is not known how,
and that SHALL never be a good end; while one of those calls is in the background and its name cannot be read, it is an end nobody saw.

#### Scenario: R1.6 Killed inside a pipe

- **GIVEN** a command `x | tail` past its review whose inner process is killed, so that it ends with 0 and prints nothing
- **WHEN** the watchers look
- **THEN** it is an open case

#### Scenario: R1.8 The same failure again and again

- **GIVEN** a program that fails after 14 minutes with the same error, and is launched again every time
- **WHEN** the fourth try begins and gets to 30 minutes of age
- **THEN** the supervisor is told then, at the latest

#### Scenario: R1.9 Nobody saw the end

- **GIVEN** a command past its review whose process is gone, without a notice nor a result
- **WHEN** the watchers look
- **THEN** it is an open case, and no result is recorded

#### Scenario: R1.14 The end is written

- **GIVEN** a command of a turn seen once; its result; and after it a copy of its call, in a line of a kind that is known and in one that is not
- **WHEN** the watchers look for as long as the turn goes on
- **THEN** it ended with its code and nobody is told, and so with a call written after its command began, one that waited for an equal one, and one
  that its session stopped

#### Scenario: R1.15 It is there and out of the list

- **GIVEN** an order that prepares something and stays as the watcher of its session, and the copy that a shell makes of itself for a pipe
- **WHEN** the first leaves the list and the second ends
- **THEN** neither is an end, and nobody is told

#### Scenario: R1.16 Nobody saw it, with words that look like an end

- **GIVEN** a background command that dies unseen, after which its call is copied, or another command prints that it was stopped; and one moved to the
  background by its time limit that dies
- **WHEN** 40 minutes pass
- **THEN** its session and its supervisor are told, also while the change only records

#### Scenario: R1.17 Equal orders

- **GIVEN** two equal background orders of one answer, or of two helpers, or of a helper while the main thread runs the same one in its turn
- **WHEN** one of them ends well and the other dies unseen
- **THEN** the one that died is an end nobody saw, and so when its process number is used again, when its turn goes on with other calls, and when it had
  become a wait for a job

#### Scenario: R1.18 It ends well past its review

- **GIVEN** a command with no pipe, as `x; echo done`, past its review without news, that ends with exit code 0
- **WHEN** the watchers look
- **THEN** it is not announced again and it is no open case

#### Scenario: R1.19 Killed inside a pipe that prints part

- **GIVEN** a command `echo start; x | tail` past its review whose inner process is killed, so that it prints only that first
  line, which is no news, and ends with 0
- **WHEN** the watchers look
- **THEN** it is an open case

### Requirement: R1d It ended and said nothing

A try without a test that ends well and brings no news (R4c) SHALL be neither a result nor, R1c apart, a cut try. Its time SHALL be added to
the next command of the same session or helper that begins within `task_review_min` minutes and is the same goal, runs the same program, or waits
as it did (design D13); each minute once. A wait whose condition was its only way out SHALL end with a result.

#### Scenario: R1.7 Waits in pieces

- **GIVEN** a helper that chains waits of five minutes, each with other words
- **WHEN** 15 minutes pass, and then 15 more with its session answering
- **THEN** its review is due, and then its supervisor is told

#### Scenario: R1.10 It ends well and says nothing new

- **GIVEN** three sessions, each launching one of these again every 14 minutes: `sleep` and a file that is not there, `sleep` and `echo not yet`, and a loop that ends by its limit of time
- **WHEN** 30 minutes pass, and each session answers
- **THEN** each session was told at 15, and the supervisor hears of the three at 30

#### Scenario: R1.11 A server that starts

- **GIVEN** a loop that ends when a server answers, two minutes each time, ten times in an hour
- **WHEN** the watchers look
- **THEN** nobody is told anything

#### Scenario: R1.13 Waits of other kinds

- **GIVEN** three sessions, each launching one of these again every 14 minutes: `timeout 840 tail -f x || true`, `inotifywait -t 840` on another file each time, and an interpreter that sleeps 840 seconds
- **WHEN** 30 minutes pass, and each session answers
- **THEN** each session was told at 15, and the supervisor hears of the three at 30

### Requirement: R1e The clock of the machine goes back

When the clock of the machine goes back, every time kept SHALL go back with it: no age SHALL become smaller, and no notice SHALL wait for the
clock to reach its old value.

#### Scenario: R1.12 Three hours back

- **GIVEN** a command that hangs, told to its session and its supervisor, and a clock that goes back three hours at minute 46
- **WHEN** 60 more minutes pass
- **THEN** both go on being told every 15 minutes, with the age that has really passed

### Requirement: R2 Everything has a limit

Work SHALL be past its limit at `task_hard_limit_min` minutes of age, and each accepted approval with measured progress SHALL move that
limit to the same minutes from then, up to `task_max_min` of age. The time spent executing a test within its own limit SHALL NOT count
in either.

#### Scenario: R2.6 A healthy helper

- **GIVEN** a helper that advances and is approved every 15 minutes
- **WHEN** 120 minutes pass, and then 10 more
- **THEN** its supervisor is told at 60, 90 and 120, once for each hour that passed (R16d), its session is told of the limit at 120, and the supervisor hears of its age at 130

#### Scenario: R2.7 A test, then work

- **GIVEN** a helper that wrote for 10 minutes and ran a healthy test for 25
- **WHEN** the test ends
- **THEN** it is not past its limit

### Requirement: R2b A running test has its own limit

While a test runner or a compiler executes, or a cloud run is `sent`, the limit SHALL count only the time executed, over all the tries that
were cut. It SHALL be twice the usual duration, between `task_review_min` and `task_max_min`, or `task_hard_limit_min` when fewer than
three good runs are known.

#### Scenario: R2.1 A long good test beside a hung one

- **GIVEN** a suite that usually takes 40 minutes and has run for 50, and another that usually takes 5 and has hung for 25
- **WHEN** the watchers look
- **THEN** only the second one is told to the supervisor

#### Scenario: R2.2 A test nobody knows

- **GIVEN** a test without earlier runs
- **WHEN** it executes for 40 minutes
- **THEN** its session is told at 30 and its supervisor at 40, and nobody before

#### Scenario: R2.8 A long queue first

- **GIVEN** a test that waited 100 minutes in the queue, was parked, and has executed for 20
- **WHEN** the watchers look
- **THEN** nothing is asked

#### Scenario: R2.9 Hung again

- **GIVEN** a test killed after hanging for 29 minutes and launched again
- **WHEN** 11 more minutes pass
- **THEN** the supervisor is told then

#### Scenario: R2.12 The longest one

- **GIVEN** a suite that usually takes 100 minutes
- **WHEN** it executes for 130
- **THEN** its session is told at 120 and its supervisor at 130

### Requirement: R2c Only what executes makes a test

A runner or a compiler SHALL be told by the program that a process executes, or by the script or module that its interpreter runs, among those
of design D12 and of `test_runners`, below whatever launched it. Any other argument, a name, a label, a file or a declared kind SHALL give
nothing. What waits in a queue, here or in the cloud, SHALL be queued work.

#### Scenario: R2.3 Called a test

- **GIVEN** a detached job with the kind `test`, an `npm test` whose processes only sleep, `python3 wait_forever.py jest` and `node poll.js tsc`
- **WHEN** each is 15 minutes old
- **THEN** its review is due

#### Scenario: R2.4 Queued first

- **GIVEN** a test that waited 14 minutes in the queue and has executed for 25
- **WHEN** the watchers look
- **THEN** nothing is asked, and the age shown is 39 minutes

#### Scenario: R2.10 Queued in the cloud

- **GIVEN** a cloud run that has been queued for 30 minutes, whose session answers
- **WHEN** the watchers look
- **THEN** the supervisor is told

#### Scenario: R2.13 A runner that says nothing

- **GIVEN** a `behat` run by its interpreter, and a `bats` below `make`, both silent and healthy for 29 minutes
- **WHEN** the watchers look
- **THEN** nobody was asked anything

### Requirement: R2d Services and held slots

A held slot of the queue, and a program that listens on a port while no test executes, SHALL have the limit that is declared for them, at most
`service_max_min`, and the common one without a declaration. Its reviews SHALL go on being due, and `correcto` SHALL need only that it still
listens or holds. Anything else that is declared as a service SHALL need the supervisor.

#### Scenario: R2.5 A server and a held slot

- **GIVEN** a server and a `heavy-job hold`, one of each declared for 90 minutes and one of each not, whose session answers
- **WHEN** 100 minutes pass
- **THEN** it is asked for all of them every 15 minutes; the supervisor hears of the two without a declaration at 40, and of the others at 100

#### Scenario: R2.11 A service in name only

- **GIVEN** a command that listens nowhere
- **WHEN** its own session declares it as a service
- **THEN** it is refused

#### Scenario: R2.14 Too long

- **GIVEN** a server
- **WHEN** its session declares 241 minutes
- **THEN** it is refused

### Requirement: R2e A wait takes the state of its job

A command that only waits for a job of the queue or a cloud run (design D13) SHALL be one task with that job, told once, and take its age, its
limit and its state from the record of the job: queued, executing or finished. The declared limit of the wait SHALL give nothing. When the job
is not in the record, or finished `task_review_min` minutes ago, the wait SHALL be a command like any other.

#### Scenario: R2.15 Waiting for a long good test

- **GIVEN** a session that waits with a limit of two hours for a cloud run that usually takes 40 minutes
- **WHEN** it executes for 50
- **THEN** nobody is told anything

#### Scenario: R2.16 Waiting for nothing

- **GIVEN** a wait for a job that finished, and another for a number that does not exist, whose session answers
- **WHEN** 30 minutes pass
- **THEN** the supervisor is told of the two

#### Scenario: R2.17 One job, told once

- **GIVEN** a queued job with two waits for it, from its session and from a helper
- **WHEN** it reaches its limit
- **THEN** one task is told, not three

### Requirement: R3 Who launched it answers first

A review SHALL be due `task_review_min` minutes after the goal was asked for and after each accepted answer, whether or not the work advanced;
`task_recheck_min` after an approval without progress; and at once at the limit. Only a running test within its own limit SHALL be exempt,
unless it repeats itself.

#### Scenario: R3.2 Approved with nothing to show

- **GIVEN** a command that hangs, approved at 15
- **WHEN** 5 more minutes pass
- **THEN** the session is told again, before the limit

#### Scenario: R3.6 It advances

- **GIVEN** a helper that advances, approved at 15
- **WHEN** 15 more minutes pass
- **THEN** its review is due again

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

It SHALL give the age, the tries, the last measured progress or that nothing could be measured, what the task does now, and the answers that are
accepted. Before anything is stopped it SHALL ask to look for a usage limit, an open dialog, a long tool, a merge or a deploy in progress, and
to save what only exists in the task.

#### Scenario: R3.4 A helper and its command

- **GIVEN** a helper and a command in its turn, both with their review due
- **WHEN** the session is told
- **THEN** one text names the two, each with its own age

#### Scenario: R3.5 Before stopping

- **GIVEN** a task past its limit
- **WHEN** its session is told
- **THEN** the text has those checks and asks to save the work first

### Requirement: R4 Progress is what the program measured

Progress SHALL be only: a counter of finished work that changes, in the output or in a file the processes hold open for writing; the
result of another test, while a runner executes; and, for a helper or a session, a line written or read that is new for its thread once cleaned as
in R4c, or an order that brought news. What never gave any of them SHALL be said to be unmeasured.

The counters SHALL be kept for each file, and each look compared with the one before. What a file that is not the output of the task said at the first look SHALL
only be where its counters begin. A counter SHALL be its label and its number: what its line says around it, with its total, and the number. It SHALL be progress when the
same label shows another number than at the last look, or two different ones in the new text; a label that is new, when its number is not one that the last look read,
since the same counter with other words is not progress (R4b). So each pass of a batch, which counts each item from zero, is progress, however many there are; a loop or a
figure that only trembles is too, and it is for the total of its time (R16f), which reads no text. Of a file that was written again from its beginning only its last
counters SHALL be compared.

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

#### Scenario: R4.7 Nothing to measure

- **GIVEN** a command that never printed anything
- **WHEN** its session is told
- **THEN** the text says that nothing could be measured, and not that it did not advance

#### Scenario: R4.13 One byte a minute

- **GIVEN** two helpers that write the same file every minute, one with the time in it and one with another number, and a third that reads each minute a log that only gains lines with the time
- **WHEN** their session answers `correcto` at 15 and at 20
- **THEN** the three are refused at 20, and the supervisor is told at 30

#### Scenario: R4.14 A part never read

- **GIVEN** a helper that reads the same long file in parts, each for the first time
- **WHEN** it is approved every 15 minutes for an hour
- **THEN** every one is accepted

#### Scenario: R4.17 What a file had before

- **GIVEN** a command that holds open a file written 30 days ago, in which there is a counter
- **WHEN** it is looked at
- **THEN** no progress is measured: what was written before the work began is not of the work

#### Scenario: R4.18 What a counter of a held file may do

- **GIVEN** a command that appends `1/1000`, `2/1000`… to a log; the same with a log that already held `900/1000`; a counter that begins again, in a second pass or in
  another phase with another total; one that goes round from 1 to 5 for ever; a log in which something else writes `950/1000` once; and a log written again with the
  same counter
- **WHEN** it is looked at each minute
- **THEN** the first two have the same answers and notices; the second pass and the other phase are progress from their first number; the round one is
  progress at each turn, as a batch of many files is, and its total ends it; `cpu 12%` and `memory 45%` repeated are never progress after the first time; what something else wrote counts once at most and hides nothing that the work writes later; and the same counter again is never progress

### Requirement: R4b Activity is not progress

None of these SHALL be progress: words without a counter, a first line included; an exit code; lines about errors, retries, waiting, queues or
time; the same counter with other words; content already written; processor time; a place in a queue; a review, a note or an order of the
supervision.

#### Scenario: R4.1 A loop that writes

- **GIVEN** a command that prints a line with another time, or another attempt, every few seconds
- **WHEN** its progress is asked for
- **THEN** there is none

#### Scenario: R4.8 A line at the start

- **GIVEN** a command that prints `server starting` and hangs, approved at 15
- **WHEN** 15 more minutes pass
- **THEN** the next `correcto` was refused at 20, and the supervisor is told at 30

### Requirement: R4c What is news in the end of an order

An order SHALL bring news when it did not fail and its output has a line that no order of that thread gave before, once numbers, times and
identifiers are taken out; that is not written in the order itself; and that does not speak of an error or of waiting.

#### Scenario: R4.9 It asks and it has not come

- **GIVEN** a helper that does nothing but ask addresses that vary, and each one answers `pending`
- **WHEN** its session answers `correcto` at 15 and at 20
- **THEN** the second is refused, and the supervisor is told at 30

#### Scenario: R4.10 Orders that work

- **GIVEN** a helper whose orders end well, each with another result
- **WHEN** it is approved at 15 and 30
- **THEN** both are accepted and its supervisor hears nothing

### Requirement: R4d A repetition, and its end

The same error for the third time in whatever orders, or the same result of the same order three times running, SHALL be a loop, and nothing
SHALL be progress while it goes on. One of results SHALL end with a new line written or read, or an order with news. One of an error SHALL end when
the order that gave it ends well, or the error has not come back in `task_review_min` minutes. What was produced since it began SHALL count then.

#### Scenario: R4.3 A helper that repeats a failure

- **GIVEN** a helper that writes a file and gets the same error, again and again
- **WHEN** its progress is asked for
- **THEN** it dates from before the third time

#### Scenario: R4.6 Edit and test

- **GIVEN** a helper that edits and runs the same test six times, with other failures or a pass each time
- **WHEN** it is reviewed
- **THEN** it is not a loop and its progress counts

#### Scenario: R4.11 Three times, and then work

- **GIVEN** a helper that runs `git status` three times in its first minutes and then does other work
- **WHEN** an hour passes and its session answers
- **THEN** its four reviews are accepted and its supervisor hears nothing before its hour (R16d), at 60

#### Scenario: R4.15 Three times, and then it only reads

- **GIVEN** the same helper, which afterwards only reads files that it had not read
- **WHEN** an hour passes and its session answers
- **THEN** its four reviews are accepted and its supervisor hears nothing before its hour (R16d), at 60

#### Scenario: R4.16 An error left behind

- **GIVEN** a helper with the same error three times until minute 5, which goes on with other work and never repeats that order
- **WHEN** its session answers `correcto` at 15 and at 21
- **THEN** the first is refused, the second is accepted, and its supervisor hears nothing

#### Scenario: R4.12 The same error with other orders

- **GIVEN** a helper that gets the same missing module from an order written differently each minute
- **WHEN** its first review says `correcto`
- **THEN** it is refused as a loop, and the supervisor is told at 25, or at 30 when the session recorded `bucle`

### Requirement: R5 An answer is compared with the machine

`correcto` SHALL be refused when the task repeats itself, when its processes are gone, when nothing advanced since the review before (the
first one may have nothing to show), when its text was already used for that goal, past `task_max_min`, and past the limit unless something
advanced in the last `task_review_min` minutes. Any other verdict SHALL be recorded and SHALL leave the review owed.

#### Scenario: R5.1 Seventeen approvals

- **GIVEN** a task without progress whose session writes another concrete sentence and `correcto` every time
- **WHEN** the second one arrives
- **THEN** it is refused, and the supervisor is told at 30 although a review was recorded

#### Scenario: R5.2 Says it goes well

- **GIVEN** a helper that repeats the same order over and over
- **WHEN** its first review says `correcto`
- **THEN** it is refused with what was measured

#### Scenario: R5.3 Stuck, and nothing done

- **GIVEN** a review with the verdict `bucle` and no action
- **WHEN** the next look comes
- **THEN** the review is still owed, and the supervisor hears at 30

#### Scenario: R5.4 A loop with new words

- **GIVEN** a command that prints a different sentence every minute and no counter
- **WHEN** it is approved at 15 and answered again at 20
- **THEN** the second is refused, and the supervisor hears at 30

#### Scenario: R5.5 No process left

- **GIVEN** a task of which only the shell is alive
- **WHEN** its first review says `correcto`
- **THEN** it is refused

#### Scenario: R5.6 Two texts in turns

- **GIVEN** a helper that writes, whose session answers with two texts in turns
- **WHEN** the first text comes back
- **THEN** it is refused, and it is accepted with what was seen this time

#### Scenario: R5.7 A late answer

- **GIVEN** two helpers whose review at 15 nobody answers, one that advances and one that stopped at 20
- **WHEN** their session answers `correcto` for both at 42
- **THEN** the first is accepted, with its limit at 72, and the second is refused and goes on being told

### Requirement: R6 More time is given only for new progress

`--expect-min N` SHALL set the limit of a running test or of a service to N minutes in all, only when progress was measured in the last
`task_review_min` minutes and after the extension before. For a test it SHALL reach at most `task_max_min`, and SHALL end when nothing
advanced for `task_hard_limit_min`, or when the test ends. From nobody, a supervisor included, SHALL it be accepted for work past the most of its kind, nor SHALL
it reach beyond that most: there only an hour signed with a reason counts (R16d, R16e), and those have an end (R16f).

#### Scenario: R6.1 A build that advances

- **GIVEN** a build at 30 minutes whose counter grows
- **WHEN** its session declares 70
- **THEN** its session is told next at 70, where a second extension needs progress after the first, and its supervisor at 80

#### Scenario: R6.2 A test that hung

- **GIVEN** a test at its limit with output, none of it new
- **WHEN** its session, or its supervisor, declares more time
- **THEN** it is refused

#### Scenario: R6.4 It hangs after the extension

- **GIVEN** a build extended to 120 at minute 30 that stops at 35
- **WHEN** minutes 65 and 75 come
- **THEN** its session is told at the first, and its supervisor at the second

#### Scenario: R6.7 More than the most

- **GIVEN** a build that advances
- **WHEN** its session declares 121 minutes
- **THEN** it is refused

### Requirement: R6b What only another party can give

Past what the session itself can approve, only the supervisor of that session SHALL give time, `task_hard_limit_min` more each time, or
`service_max_min` to a service, and with this never past the most of its kind: to work that advanced in the last `task_review_min` minutes, to work that could never be measured, or, once for each
try, to a case of R15. Where no other session supervises it, the session itself SHALL be able to do it once for each goal (R16e).

#### Scenario: R6.3 Output nobody can read

- **GIVEN** a healthy test whose output is empty because it goes through `tail`
- **WHEN** its own session declares more time, and then its supervisor does
- **THEN** the first is refused and the second is recorded

#### Scenario: R6.5 A helper of 150 minutes

- **GIVEN** a helper that advances and reaches 130
- **WHEN** its supervisor gives it until 150 with `--expect-min`, and then with an hour and its reason
- **THEN** the first is refused and the second recorded; its session goes on being asked every 15 minutes, and its supervisor is told at 150, when that hour ends

#### Scenario: R6.6 Nobody above

- **GIVEN** a session without a supervisor, with a silent healthy test
- **WHEN** it declares more time twice
- **THEN** the first is recorded and the second refused

#### Scenario: R6.8 A server for longer

- **GIVEN** a server at its declared limit
- **WHEN** its session declares more time, and then its supervisor does
- **THEN** the first is refused and the second recorded

#### Scenario: R6.9 Nothing to show, and it had

- **GIVEN** a command that had a counter until minute 10 and is at 35
- **WHEN** its supervisor gives it time
- **THEN** it is refused, and it is told every 15 minutes until it advances, ends or is stopped

### Requirement: R7 A case ends with an action that is seen

A case SHALL be open while a review is owed after a refused answer, a bad verdict or a limit. While its task lives it SHALL close only when the
task ends by itself, is parked (R8), has a new limit (R6) or advances after that answer and has a review accepted.

#### Scenario: R7.5 Corrected

- **GIVEN** a helper reviewed as `bucle`, corrected by its session, that writes something new
- **WHEN** the next review says `correcto`
- **THEN** it is accepted and the case closes

### Requirement: R7b Stopping it is not the end

A task cut while its review was owed SHALL stay as an open case of its session, and of its supervisor, until the same goal is alive again, its
replacement is seen, or it is recorded why nobody needs it. Neither time, nor the end of its session, nor the loss of its files SHALL close it.
The record of that end SHALL be kept with the goal, as the only one.

#### Scenario: R7.1 Killed and not redone

- **GIVEN** a task told at 30 and killed at 31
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

#### Scenario: R7.10 Three days later

- **GIVEN** a session that ended with an open case, whose files of the supervision were cleaned
- **WHEN** three days pass
- **THEN** the supervisor is told at every step, and closing the case ends it

### Requirement: R7c What ended without a result

A task cut by the end of the process of its session SHALL be an open case whether or not a review was owed, except a service: owed when its
session is alive again, or `task_recheck_min` after the cut. So SHALL a helper that ended with an error of the provider, an interruption, an
empty text, or its own background work alive. A hand-back and a result in the journal SHALL NOT need a text.

#### Scenario: R7.7 The application restarts

- **GIVEN** a session with a test of 40 minutes and a wait, killed with their session
- **WHEN** it is alive again and ends its turn, or 15 minutes pass without it
- **THEN** it is held with both, or its supervisor is told

#### Scenario: R7.8 A helper that was cut

- **GIVEN** a helper whose last record is an error of the provider, and one that was interrupted
- **WHEN** the watchers look
- **THEN** both are open cases, and one that ended by explaining such an error is not

#### Scenario: R7.13 It left something running

- **GIVEN** a helper that closed with a text while a command that it launched in the background goes on
- **WHEN** the watchers look, and 30 minutes pass
- **THEN** the helper is an open case, and the command goes on with its own clock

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

#### Scenario: R7.11 A sentence for anything

- **GIVEN** an open case
- **WHEN** it is closed with a generic reason
- **THEN** it is refused

#### Scenario: R7.12 Nobody above

- **GIVEN** an open case of a session without a supervisor
- **WHEN** it says why nobody needs it
- **THEN** the case closes

### Requirement: R8 Other work counts while it is done

Parking (`--exit park`) SHALL be accepted only for queued work, once for each goal, and only when its session, or a helper of it, gave a product in
something else in the last `other_work_idle_min` minutes. While that is true, and for `queued_exit_renew_min` at most, the supervisor SHALL NOT be
told; the session SHALL still be asked, and its `correcto` SHALL be accepted.

#### Scenario: R8.1 Nobody works

- **GIVEN** a queued job whose session only answers reviews
- **WHEN** the supervisor records `other-work`
- **THEN** it is refused, nothing is recorded and the signals go on

#### Scenario: R8.2 The work stops

- **GIVEN** a task parked at 15 whose session works until minute 40 and answers
- **WHEN** 25 more minutes pass
- **THEN** the supervisor is told then, at 65, and parking it again is refused

#### Scenario: R8.3 Real work goes on

- **GIVEN** a task parked at 15, a helper that writes files, and a session that answers
- **WHEN** 130 more minutes pass
- **THEN** the session was asked every 15 minutes, and the supervisor hears at 145 and not before

#### Scenario: R8.4 A hung command

- **GIVEN** a command that executes and does not advance, in a session that works
- **WHEN** it is parked
- **THEN** it is refused

### Requirement: R8b A queue that moves is not a hung one

The supervisor SHALL be told of queued work once at its limit; and again every `task_review_min` minutes only while its queue has stood still
for `task_hard_limit_min`, with nothing begun or ended in it, or from `task_max_min` of age. All the queued work of one queue SHALL be one line for a
supervisor, with who holds the slot; one that gets
to its limit in the `task_hard_limit_min` after that line SHALL go in the next. The session SHALL go on being asked as in R3.

#### Scenario: R8.5 Six in a queue that moves

- **GIVEN** six jobs queued at once by three sessions that answer and have nothing else to do, behind a job that begins or ends every 10 minutes
- **WHEN** 90 minutes pass
- **THEN** their supervisor got one line, at 30, with the six

#### Scenario: R8.7 The signal of the queue goes on

- **GIVEN** a job whose session answers and has nothing else to do, in a queue that moves, with no way out recorded
- **WHEN** 130 minutes pass
- **THEN** `TASKOVERDUE` came at 30 and at 120, and `QUEUESTALL` at 60 as it does without this change

#### Scenario: R8.6 Its holder hangs

- **GIVEN** the same queue, and nothing begins nor ends in it from minute 40
- **WHEN** minutes 70 and 85 come
- **THEN** the supervisor gets a line in each, with who holds the slot and since when

### Requirement: R9 The supervisor hears in time, until something changes

The watcher of the supervision SHALL emit `TASKOVERDUE` in the first poll in which a review has been owed for `task_review_grace_min` minutes
and either the work is past its limit or no answer was recorded since it became due; and again every `task_review_min` (queued work, R8b), until the
program sees it answered below its limit or closed. The time owed SHALL follow from the age of the work. `REVIEWLATE` SHALL be retired.

#### Scenario: R9.1 The night of the queue

- **GIVEN** a job queued for 225 minutes whose session answers every review, and nothing else
- **WHEN** that night is replayed minute by minute, with a queue that stands still and with one that moves
- **THEN** the session is told at 15, 20 and every 15 minutes after, and only the review at 15 is accepted; the supervisor hears at 30 and every 15 minutes until the end in the first, and at 30, 120 and every 15 minutes until the end in the second

#### Scenario: R9.7 Nobody answers

- **GIVEN** a helper that advances and whose review at 15 is not answered until minute 42
- **WHEN** an hour passes
- **THEN** the supervisor hears at 25 and at 40, and nothing after the answer

### Requirement: R9a One line for a session

The tasks of one session that are due in one poll SHALL be told in one line, and a task SHALL NOT wait for the step of another.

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
when, and whether what launched it is gone. For a task that no longer lives, the line and what holds the end of the turn SHALL give
`--exit not-needed --reason` and `--exit replaced --by`, never `--decide`, which is refused for it.

#### Scenario: R9.4 Behind another project

- **GIVEN** a job at its limit in the queue, behind a job of another project
- **WHEN** the line is emitted
- **THEN** it says that it is queued, since when, and which project holds the slot

#### Scenario: R9.8 What launched it is gone

- **GIVEN** a detached job that queues, and whose session has ended
- **WHEN** the line is emitted
- **THEN** it says so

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

When the work of a session cannot be looked at in two polls in a row, for whatever error, a busy file included, the supervisor SHALL get a
`TASKOVERDUE` line with the error, under the same repetition. One task that cannot be read SHALL NOT stop the look at the others. A folder outside any
repository SHALL be looked at like any other. An error SHALL NOT hold a turn nor wake a session.

#### Scenario: R13.1 A record that cannot be read

- **GIVEN** a session whose look ends in an error twice
- **WHEN** the watcher polls
- **THEN** one line names the session and the error, and the other sessions are looked at

#### Scenario: R13.2 A plain folder

- **GIVEN** a session in a folder without a repository, with a wait for a cloud run
- **WHEN** its watcher looks
- **THEN** it works, and its limits apply

#### Scenario: R13.3 A busy file

- **GIVEN** a session whose review file stays locked for two polls
- **WHEN** the watcher polls
- **THEN** one line names the session

#### Scenario: R13.4 One unreadable among two

- **GIVEN** a session with a helper whose record cannot be read and a command that hangs
- **WHEN** its own watcher looks
- **THEN** it is told of both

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

### Requirement: R16 It records before it speaks

Until the check of R16b passes, what R16a and R16d do not name SHALL only be recorded: each notice and refusal, with its minute, in a file of its own,
with what was seen (counter, new lines, processes, state of the job) and how the task ended. For those it SHALL tell nobody, refuse nothing and
hold no turn. Every control that exists without this change SHALL work as before. A review it would ask for SHALL count as answered, and time as
given, wherever R5 and R6b would accept it.

#### Scenario: R16.1 A hung command, below the most

- **GIVEN** a command that hangs for 110 minutes, whose session approves it every time it is asked
- **WHEN** the check has not passed
- **THEN** the file has the refusal of minute 20 and the notice of minute 30 and those after it, with what was seen; and, until minute 29, the session and the supervisor get exactly what they get without the change

#### Scenario: R16.2 The file cannot be written

- **GIVEN** a disk that refuses the file
- **WHEN** the watchers look
- **THEN** the controls that existed and the notices of R16a work as before, and that day does not count as measured

### Requirement: R16a What is told from the first day

Each notice SHALL have one class. The certain ones, with what answers and closes them (R5 to R7e, R9 to R9c), SHALL work from installation, whatever
the check says.

| Notice | Class |
|---|---|
| an end nobody saw, a task cut with its session, a failed helper (R1c, R7c) | certain |
| a wait for a job that finished or does not exist (R2e) | certain |
| work older than `task_max_min`; a service, `service_max_min` | certain |
| a loose process (R0d) older than `service_max_min` with no hour given for it, or whose hour passed | certain |
| a look that fails (R13) | certain |
| an account that is missing, without an hour, late, or without product twice (R16d) | certain |
| work past its most that nobody decided in an hour, to the owner (R16e) | certain |
| any other | recorded |

A loose process older than `service_max_min` SHALL go on only until an hour, with a reason: from its session, or from its supervisor with
`justified`; 24 hours later at most, and then it is asked anew. Without one, its session SHALL be told once, and its supervisor once after the grace; the supervisor SHALL
be told at once when that session has ended, also when it is not in the list of sessions any more. There SHALL be one line for each process and each hour given, and those of one
session that are due together go in one. Once the check has passed, one without an hour follows the repeated notices of R9, and one with an hour
stays silent until it.

#### Scenario: R16.8 Ends without a result

- **GIVEN** a command whose process is gone without a notice nor a record, one cut with its session, and a helper that ended with an error of the provider
- **WHEN** the check has not passed
- **THEN** their session and their supervisor are told of the three, as with the check passed, and closing them asks for what R7b to R7e ask

#### Scenario: R16.9 A wait for nothing

- **GIVEN** the two waits of R2.16
- **WHEN** the check has not passed and 30 minutes pass
- **THEN** the supervisor is told of the two

#### Scenario: R16.10 Hours of approvals

- **GIVEN** a command that advances, a job in a queue that moves and a test, each for 225 minutes, and a server for 250; their session approves every review and accounts for them with the last hour that it can give
- **WHEN** the check has not passed
- **THEN** the supervisor hears of the job at 120, of the command and of the test at 130 and of the server at 250, and every 15 minutes after; its session cannot approve them any more

#### Scenario: R16.11 The look fails

- **GIVEN** a session that cannot be looked at in two polls
- **WHEN** the check has not passed
- **THEN** the supervisor gets the line with the error

#### Scenario: R16.12 What only looks old

- **GIVEN** a chain of waits that adds up to 150 minutes (R1d)
- **WHEN** the check has not passed
- **THEN** it is only recorded

#### Scenario: R16.23 A loose process that nobody answers for

- **GIVEN** two loose processes of one session, alive for 16 hours, and nobody gives an hour
- **WHEN** the check has not passed
- **THEN** nobody is told before 240; at 240 their session is told once, at 250 its supervisor, once, with both in one line; and nothing more

#### Scenario: R16.24 A loose process with its hour

- **GIVEN** a loose process for which its session, at 240, gives the hour of minute 600 with a reason, and answers no more
- **WHEN** it goes on for 16 hours
- **THEN** the supervisor hears nothing before 600, and then once, at 610; `correcto` without an hour, or without a reason, is refused, and so is giving more minutes

#### Scenario: R16.25 Its session has ended

- **GIVEN** a loose process whose session ended at 100, still in the list of sessions or not
- **WHEN** it gets to 240, and its supervisor justifies it until minute 500
- **THEN** the supervisor is told at 240, and then once at 500; and nobody is told of one of another project

### Requirement: R16e Past the most, a decision of somebody else, or the owner

From installation, whatever the check says, work past the most of its kind (`task_max_min`; a service, `service_max_min`) that no other session supervises,
that of a supervisor included, SHALL go on only until an hour signed by another agent, with a reason and within the hours of R16d. Who signs SHALL be taken
from the record of the call that the CLI keeps, never from what the answer says: an agent that is not the work, nor launched it or who
launched it, nor was launched below it, by the record that the CLI keeps of each helper; or another session. The main thread of its own session SHALL be refused; it can only say that the work was relieved or stopped. What R3 to R10 tell does not change.

When live work, or a loose process past its most, has gone 60 minutes past it, or past the last hour given, without a decision, whoever supervises it, the watchdog SHALL
give the owner of the machine a desktop notice, with the project, the work and its age, through the notice center: a key for each work, which the center groups in
one; without the center, one notice for all of them. It SHALL be withdrawn when the work is decided or gone, and SHALL NOT be while nobody could look. It SHALL say that the supervision
failed, and that he has nothing to decide about the work. Each piece of work SHALL be told to him once: from then on it SHALL be a line of the periodic report of
its project until it is closed. Work set aside, a paused project and a standby machine SHALL NOT be told. The 60 minutes
SHALL NOT begin before the first round of these limits on the machine (R16g): nobody could decide earlier. `relieved` or `stopped`
SHALL put the notice off once, by `task_review_min`. In the same way the owner SHALL be told of work that could not be looked at for 60 minutes, because of any
error of reading.

Work that was cut with its session SHALL reach the desktop of the owner only when nobody supervises the project, the work had been going on for more than
`task_review_min`, and that session died by itself 60 minutes ago: its process is gone and the record that the CLI removes when it ends is still there, of this boot,
and the session is not archived. It SHALL be told once, as news that asks for no decision, with the work, the session and the hour. Any other cut, closed, archived,
stopped or by an account switch, SHALL only be a line of the periodic report of its project, for a day.

Until an hour given by who can give it, no limit of that work is past: its session SHALL be asked as at any other time, `correcto` SHALL be accepted, also
without measured progress, unless it repeats itself or its processes are gone, and the notice SHALL name that hour and SHALL NOT say to cut the work. Its supervisor
SHALL NOT be told before that hour while the session answers.

#### Scenario: R16.26 Nobody approves its own

- **GIVEN** a helper past 120, of a supervisor or of a session without one
- **WHEN** its own session justifies it, or gives it more minutes; then the helper itself does; and then another agent of that session
- **THEN** the first three are refused and the fourth is recorded

#### Scenario: R16.44 The first hour of the rule

- **GIVEN** a command of 200 minutes that nobody decided, when the rule arrives at the machine
- **WHEN** nobody decides it, and when whoever supervises it gives an hour at 230
- **THEN** the owner is told at 260 and not at 200, and in the second case not at all

#### Scenario: R16.27 One notice and not forty-eight

- **GIVEN** a command that hangs, of the supervisor itself, of a session without one, of a session that ended, or of a supervisor that does not answer
- **WHEN** 28 hours pass and nobody decides
- **THEN** the owner gets one notice at 180, and no more; of a session that ended, at 60 minutes past the most of what it left going on

#### Scenario: R16.28 Decided

- **GIVEN** the command of R16.27, justified at 150 by who can until 300, that goes on
- **WHEN** nobody decides again
- **THEN** the owner hears nothing before 360, and is told then; and never, when it ends before

#### Scenario: R16.29 Several at once

- **GIVEN** two that hang, one of them a loose process whose session nobody saw
- **WHEN** both have gone an hour past their most
- **THEN** one notice names the two

#### Scenario: R16.30 The hours of a supervisor

- **GIVEN** a helper past its limit and a server
- **WHEN** the supervisor justifies each of them with a short reason until 5 hours later, and then until 3
- **THEN** only the 5 hours of the helper are refused, and the periodic report shows the reason and the hour of both

#### Scenario: R16.31 What cannot be read

- **GIVEN** the record of a helper, or that of the session itself, that cannot be read from minute 20, or a look that fails whole
- **WHEN** the watchers look
- **THEN** the other work of that session is told as always, and the owner hears at 80 of what could not be looked at

#### Scenario: R16.32 Justified and answering

- **GIVEN** a healthy command that its supervisor justifies for three hours
- **WHEN** its session answers each question, in both modes
- **THEN** every answer before that hour is accepted, and the supervisor hears nothing before it; when nobody answers, the supervisor hears after the grace

#### Scenario: R16.33 Cut and nobody left

- **GIVEN** a command of 30 minutes cut with its session, in a project without a supervisor; that session died by itself, or was closed, or was archived after it died; or the
  command was of 10 minutes; or somebody supervises the project
- **WHEN** a day passes
- **THEN** only the first is told to the owner, once, 60 minutes after the cut, and asks for no decision; each of them is a line of the periodic report

#### Scenario: R16.34 Withdrawn

- **GIVEN** two works that hang and were told to the owner, each under its own key
- **WHEN** one is decided, or ends, or the look fails
- **THEN** its notice is withdrawn in the two first, the other stays, and nothing is withdrawn when nobody could look

#### Scenario: R16.35 Helpers of helpers

- **GIVEN** a helper past 120, launched by another helper that launched one more, and with a helper of its own
- **WHEN** each of the three signs an hour for it
- **THEN** the one that launched it and the one below it are refused, and the one beside it is recorded

#### Scenario: R16.36 The name of what is told

- **GIVEN** a loose process that the shell of the command tool still holds, with what the CLI puts around the command
- **WHEN** the session, the supervisor or the owner is told of it
- **THEN** each text names the command and none the shell around it

### Requirement: R16f All the time of one piece of work, and then it is cut

The hours that agents give past the most of the work SHALL have one limit for the work, and not one for each signature: 4 hours past `task_max_min`, and 24 hours past
`service_max_min` for a service or a loose process, in `--decide`, in `--until` and in `--expect-min`, whoever signs and however often. With the defaults it ends at
hour 6, and a service or a loose process at hour 28. An hour beyond it SHALL be refused naming the latest one that is left; after it, every hour SHALL be refused.

From that minute the work is to be cut, and nobody is asked whether it goes on. Its supervisor SHALL be told at that minute, and every `task_review_min` while the
work goes on, in the line of its watcher and at the end of its turn, and a session without a supervisor in its own notice: stop it, keep first what it has done (its
commits, the list of what is left and the exact error), and split what is left or give it to another, new, with that and nothing more. The owner SHALL be told only
when nobody has cut it 60 minutes later, with the one notice of R16e.

The time SHALL be of the work and not of the process. The same work started again under another id, which is the same goal (R1b), SHALL go on with what its tries
before spent, and SHALL be told at once when that is all of it; this also holds when its case was closed as not needed, and for a loose process that begins when one
of the same goal that had spent its time is gone. It SHALL begin anew only when a try ends by itself, or after `goal_memory_min` without news.

The time of a helper SHALL count from the last message that whoever launched it wrote to it after it had finished, read in its record, and from its launch when there is
none. Nothing else SHALL move it: a message in the middle of a turn, what follows a cut, the notice of a command of its own, a message of its own helpers or of another
session, or what a look saw in between. A record that cannot be read, that lost its lines or whose message has no hour that can be true SHALL give its launch and never a
fresh time. The age of the helper since its launch SHALL be said as a datum and never as a fault. The commands that it launches have a clock of their own.

After that minute only an order of the owner of the machine SHALL give more: `--order` names one message of his by its id, typed by him in the session that signs or
in that of the work, and later than that minute. What it means SHALL NOT be judged by the program. It SHALL be kept whole with its hour and shown in the periodic
report, it SHALL give one hour within those of R16d, and it SHALL NOT be used twice, neither for the same work nor for another one. A message of another session, a
notice or the answer to a dialog is not one. A refusal SHALL show the latest ones that he wrote, with their ids.

The messages already used SHALL be in one table for the whole machine, written under its lock before the hour counts, and nothing SHALL clean it. While that table is
there and cannot be read, no message SHALL be accepted, and the refusal SHALL say why: the work does not go on. What he wrote SHALL be read before that lock is taken.
A table that another signer holds SHALL be answered with «try again», and never with stopping the work.

Before it is told to be cut, the work SHALL be in one of three states about a merge, a rebase or a deploy:

- **Proved**: git has one open in the folder in which it runs, begun in the last `task_max_min`; or what it runs is, whole, one of those orders of git, a program or an
  order called deploy, or a command that the machine already knows as a deploy (`deploy_patterns`). It SHALL never be told to be cut, whatever its hour: the line SHALL
  say to wait until it ends, and its notice to the owner, that it is not to be cut.
- **In doubt**: none of that, and its command, its name or a process of it mentions one. The line SHALL say what it mentions, to look whether one is under way, and, if
  not, to cut it keeping what it did.
- **Neither**: it is told to be cut, and, before stopping anything, to look that it is not in the middle of one that its command does not name.

The three have the same limit of hours, are told again every `task_review_min`, and reach the owner at the same minute.

#### Scenario: R16.37 Extended again and again

- **GIVEN** a command, a build, a test or a helper that always shows something new; or a service, or a loose process
- **WHEN** its supervisor gives all the time that is accepted each time that it is told of it, for 31 hours, or 55
- **THEN** no hour past 360 is accepted, or past 1680 for a service and a loose process; the supervisor is told at that minute, and every 15 after, to cut it; the
  owner is told once, 60 minutes after it; and with `--expect-min` no hour past 120 is accepted

#### Scenario: R16.38 After the total

- **GIVEN** a command that got to 360 with the hours that its supervisor gave
- **WHEN** the supervisor, or its session, gives another, and the supervisor ends its turn
- **THEN** both are refused, the end of the turn is held with what has to be done to cut it, and saying that it was stopped is accepted

#### Scenario: R16.39 Started again the same

- **GIVEN** the command of R16.38, cut at 380 and every 20 minutes after, and each time started again the same under another id; its case open or closed as not needed
- **WHEN** it gets to 480
- **THEN** each try is told to the supervisor at its first minute and no hour is accepted for it; the owner is told once; and the same for a loose process

#### Scenario: R16.40 The order of the owner

- **GIVEN** the command of R16.38, and messages of the owner before and after 360, and one of another session
- **WHEN** the supervisor justifies it until 500 with no `--order`, with each of those ids, and then again at 505 with the same one
- **THEN** only the one that he typed after 360 is accepted, once; the periodic report shows its words; the supervisor is told again at 500, and the owner at 560

#### Scenario: R16.41 A merge or a deploy under way

- **GIVEN** a command that runs a rebase or a deploy, or a helper whose folder has a merge begun a moment ago, past 360
- **WHEN** the watchers look and the supervisor ends its turn
- **THEN** nothing says to cut it; and a helper whose folder has a merge of hours ago is told to be cut

#### Scenario: R16.42 It only speaks of a merge or a deploy

- **GIVEN** a hung wait on `git merge-base`, a reader of `deploy.log`, or a test whose name speaks of a deploy, past 360
- **WHEN** the watchers look and the supervisor ends its turn
- **THEN** both texts say to look whether one is under way and, if not, to cut it; none says that it is not to be cut; it is told again every 15 minutes, and the owner at 420;
  and for a deploy that nothing names, the end of the turn says to look before stopping anything

#### Scenario: R16.43 One message is one yes

- **GIVEN** two commands past 360 and one message of the owner, used for the first
- **WHEN** it is given for the second; and again with the goals of the project gone or damaged, after nine days of quiet, or with the table of used messages damaged
- **THEN** it is refused each time; and with that table damaged a new message is refused too, with the reason
- **AND** of two signers at once with two messages both are accepted, however long it takes to read what he wrote; with one message, one of them

### Requirement: R16g What was running when the limits arrived

No work SHALL be judged by a total that did not exist when it began. The moment in which these limits first look at a machine SHALL be written once in its state, and
SHALL be kept over restarts, reinstallations and the cleaning of old records. For work that was already running then, the total of R16f SHALL count from that moment; what
begins later has the clock of its own. Nothing else SHALL wait: the account at the limit (R16d), the hour that somebody else signs (R16e) and the certain notices of R16a
work from the first round. When the mark cannot be read or written, or is missing where there are already records of these limits, every work SHALL have its own clock.

#### Scenario: R16.45 Asked and not cut

- **GIVEN** a helper, a command, a build, a service and a loose process that had gone on for 30 hours at the first round
- **WHEN** nobody decides about them
- **THEN** the supervisor is asked about each in the first 20 minutes, the owner is told at 60, and each is told to be cut 6 hours after that round, or 28 a service and a
  loose process; and the mark is the same at each look

#### Scenario: R16.46 What begins later

- **GIVEN** a command that begins 60 minutes after the first round
- **WHEN** it reaches its total
- **THEN** it is told to be cut at 360 minutes of its own

#### Scenario: R16.47 The mark is gone or damaged

- **GIVEN** a command of 22 hours at the first round, and a mark that somebody deletes, or damages, at each look
- **WHEN** the next round looks
- **THEN** it is told to be cut: no round gives the whole time anew
- **AND** when the mark could not be written at the first look, that look keeps nothing, and the next one is the first

#### Scenario: R16.48 A helper that is given one piece after another

- **GIVEN** a helper of 300 minutes that gives its answer and then gets another message of whoever launched it; one that gets it without having finished; one that is woken by
  the notice of its own command, and one that goes on after a cut; one of 25 hours that finished and got its last order ten minutes before the first look of all; one that
  answers «still waiting» each hour and that its own command, or the message of its own helper, wakes each time; and the first one with its record cut short or edited at 400
- **WHEN** nobody decides about them
- **THEN** the first is told to be cut at 660, which is the whole total of its last piece, and its age is said; the other three at 360; the one of 25 hours is not told to the
  owner in the first hour, while one of the same age that never finished is; the one that goes round is told as one that never stops; and the damaged one is told at 400
- **AND** one that ends its turn while its own commands work, and goes on, is asked as often as one that never stops

### Requirement: R16b The records switch it on

`supervisor-lock limits-check` SHALL exit 0 only when the records of this version of the rule cover `limits_days_min` measured days and
`limits_tasks_min` ended tasks, hold at its minute the notice of every hang provoked for it, and are under every ceiling of design D15. A record SHALL be
one that the watchers wrote, or one rebuilt by `limits-check --replay` from the transcripts, the history of the queue and the ledger of the cloud of
this machine. In a rebuilt record, whatever the replay could not measure SHALL count against the rule: a task without readable progress counts as
told, with every line it would have caused until it ended. The replay SHALL run the same rule as the watchers, SHALL use at each minute only what was
recorded by that minute, and SHALL cover the last `limits_days_min` days in a row, naming any that does not count. A rebuilt day SHALL count only when every transcript of that day could be read. The provoked hangs SHALL be live. Otherwise it
SHALL fail and say what is missing or over. Notices SHALL be on only after it passed for that version; a setting alone SHALL NOT switch them on, and
the check and the list of tasks SHALL say which are only recorded.

#### Scenario: R16.3 Too few records

- **GIVEN** no file; a file cut in half; one day less than needed; one task less than needed
- **WHEN** the check runs, once for each
- **THEN** it fails, says which and how much is missing, and nothing is switched on

#### Scenario: R16.4 Over a ceiling

- **GIVEN** enough records, with one task over the 5 % or one line over the 8
- **WHEN** the check runs
- **THEN** it fails with the figure, the ceiling and the tasks that count, nothing is switched on, the records are kept, and the notices of R16a go on

#### Scenario: R16.5 A setting alone

- **GIVEN** the setting that asks for notices, without a check that passed, or with one of another version of the rule
- **WHEN** the watchers look at a command that has hung for 40 minutes
- **THEN** it is only recorded, and the list of tasks says so

#### Scenario: R16.6 A rule that never speaks

- **GIVEN** enough records without one notice, and a hang that was provoked
- **WHEN** the check runs
- **THEN** it fails and names that hang

#### Scenario: R16.7 It passes

- **GIVEN** enough records, under every ceiling, with the notice of every provoked hang
- **WHEN** the check runs, and then a command hangs
- **THEN** it exits 0, and the session and the supervisor are told at their minutes

### Requirement: R16c A certain notice that proves false

A certain notice SHALL be recorded as the others are, with what was read. It SHALL be marked false when a later look, or the record of the task, shows
that what it said was not so: the end was seen, the job was alive, the age was less, or the look worked. A healthy task that is past the most SHALL
NOT make it false. Each false one is a defect of the program: `limits-check` SHALL count them, show both facts and fail, and the notices of R16a SHALL
go on.

#### Scenario: R16.13 The end was seen later

- **GIVEN** a command told as an end nobody saw, whose notice, dated before that, is read afterwards
- **WHEN** the check runs, with everything else in order
- **THEN** it fails, counts one false certain notice and shows what was read each time, and another end that nobody saw is still told

#### Scenario: R16.14 Healthy and very long

- **GIVEN** a build that advances and is told at 130
- **WHEN** it ends with 0 at 150
- **THEN** it is counted as a line about healthy work, and not as a false one

#### Scenario: R16.20 A replay that could not measure

- **GIVEN** seven rebuilt days with enough tasks, in which the tasks without readable progress are more than the ceiling
- **WHEN** the check runs
- **THEN** it fails with that figure, and says how many of them were not measured

### Requirement: R16d Long work gives an account

From installation, whatever the check says, work at its limit SHALL be asked for an account by who launched it: what it produced since the review
before, where its time goes and whom it waits for, and at what hour it ends. It is a question, not a claim that it hangs. `correcto` SHALL need the three
from its first limit on; work in a queue that moves may give its place instead of the hour, and for a service its hour is enough. The hour SHALL be later
than now and at most `task_hard_limit_min` minutes after the answer, and never later than the one in which R16a tells of its age; for a service only
this last limit applies. Giving a later hour than the one before is a fact that the supervisor SHALL be told, with the hours given. An hour given SHALL be
the limit of the work from then on: a later one is told when the earlier one comes. A test that runs
SHALL be asked at its own limit, and then at its hour.

The supervisor SHALL be told only of these facts: no account was accepted in the grace; its hour passed and it goes on; a later hour was given; or,
from its first limit on, two reviews in a row in which the program measured nothing (R4), tests that run, services and a queue that moves apart. It SHALL be told
again every `task_review_min` minutes while no account is accepted (queued work, as in R8b); with an accepted one, once for each hour given. The line
SHALL give the fact and the account, and SHALL NOT say that the work hangs.

Product SHALL be a commit, a ticked task, a test that now passes, or the requested result. Lines read or written are not: of a helper that gave only
those, the line SHALL say that it reads and writes and has no result yet.

The supervisor SHALL answer each line with one of three: justified until an hour, with its reason; relieved; or stopped. That hour SHALL be at most 4
hours later each time, 24 for a service; any reason is taken as written, and the periodic report of the project SHALL show it with its hour until
that hour comes. Until it answers, the case stays
open and R9c holds its turn. Work that goes on `task_review_min` minutes after it was called relieved or stopped SHALL be told again.

#### Scenario: R16.15 Product and hour

- **GIVEN** a helper that writes, whose session answers at 15 and accounts for it at 30 and 45 with the hour of minute 60
- **WHEN** it ends at 58
- **THEN** its supervisor heard nothing

#### Scenario: R16.16 Its hour passed

- **GIVEN** a helper that writes, accounted for at 30 with the hour of minute 50, which goes on
- **WHEN** minutes 50 and 65 come and nobody accounts for it again
- **THEN** its session and its supervisor are told at 50, and the supervisor again at 65

#### Scenario: R16.17 Twice with nothing

- **GIVEN** a command that prints nothing, whose session answers at 15 and accounts for it at 30 and at 45 with the hour of minute 60
- **WHEN** the check has not passed
- **THEN** the supervisor is told at 30, with the account, and then at 60, and not at 45

#### Scenario: R16.18 No account

- **GIVEN** a command that nobody answers for, and another that is answered `correcto` at 30 without an hour
- **WHEN** 55 minutes pass
- **THEN** the answer without an hour is refused, and the supervisor is told of both at 40 and at 55

#### Scenario: R16.19 In a queue that moves

- **GIVEN** two jobs in a queue that moves, accounted for at 30 and every 15 minutes after, one with its place and the other with nothing
- **WHEN** 60 minutes pass
- **THEN** the second answer is refused and the supervisor is told of that one at 40, and nothing of the first

#### Scenario: R16.21 It only reads

- **GIVEN** a helper that only reads new files, accounted for at 30 with the latest hour it can give, and again whenever that hour passes
- **WHEN** 60 minutes pass
- **THEN** the supervisor is told at 60, with the two hours, and that it has no result yet

#### Scenario: R16.22 The supervisor decides

- **GIVEN** the line of R16.21
- **WHEN** the supervisor ends its turn, answers that it is justified until minute 80 with a reason, and ends its turn again; and, another time, that it was stopped, and it goes on
- **THEN** the first turn is held and the second is not, and it is told again at 80; and, the other time, 15 minutes after the answer
