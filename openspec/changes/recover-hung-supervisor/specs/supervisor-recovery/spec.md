## ADDED Requirements

### Requirement: R1 A silent supervisor is examined before anything is done

The recovery SHALL act only on a row `quiet` of the inventory, and only after an examination whose first finding, in the order of
design D4, is `hung`. Silence alone SHALL NOT stop anybody. A fact that cannot be read SHALL be `unreadable`, with no stop. A step SHALL be the one of the
inventory: an order that the open turn had not given.

#### Scenario: Hung in the middle of a turn

- **GIVEN** a supervisor in a turn, its process alive, its last step 16 minutes ago, and none of the other findings
- **WHEN** the waking task runs
- **THEN** the finding is `hung` and there is one attempt for it

#### Scenario: Each thing that holds

- **GIVEN** a silent supervisor and one of: no usage; usage unknown; service without answer; open dialog; the owner wrote there 5 minutes
  ago; a recycle, a change of account or a relay in course; a test within its limit; a helper with a recent step; a merge, rebase, push or
  deploy running below its process; project in pause; reserve mode; machine on standby
- **WHEN** it is examined
- **THEN** it is not stopped, the finding names the reason, and its age in the inventory is not restarted

#### Scenario: A merge left open that nobody executes

- **GIVEN** a silent supervisor and a checkout of its project with a merge half done and no process below the session
- **WHEN** it is examined
- **THEN** the merge does not hold the recovery, its files are not touched, and the message names the checkout

#### Scenario: A merge of another session

- **GIVEN** a silent supervisor while another session of the project merges
- **WHEN** it is examined
- **THEN** that merge does not hold the recovery

#### Scenario: Rows that are not of silence

- **GIVEN** rows `no-product`, `approval`, `dead`, `vacant` and `no-watcher`
- **WHEN** the task runs
- **THEN** none is stopped nor written to by the recovery; what `revive` does today with a dead one does not change

#### Scenario: Going round in a circle

- **GIVEN** a supervisor that repeats the same two readings, with new records in its transcript all the time
- **WHEN** it is examined, and again just before the stop
- **THEN** those records are no step, and the finding is `hung`

#### Scenario: A push that never ends

- **GIVEN** a silent supervisor with a push below its process, for 10 minutes and for 31
- **WHEN** it is examined
- **THEN** the first is `working`; the second is `act-too-long`, it is not stopped and the owner is told with the command

#### Scenario: The list cannot be read

- **GIVEN** an inventory that does not answer, or answers another format
- **WHEN** the task runs
- **THEN** nothing is stopped and the reason is written

### Requirement: R2 The stop is tied to what was seen

Just before the stop the recovery SHALL read again the process, its start, the last step and the findings, and SHALL write the attempt before
the call. A difference SHALL end the attempt without a stop. The same attempt SHALL NOT stop twice.

#### Scenario: A step between the look and the stop

- **GIVEN** a planned attempt and a supervisor that gave a step since
- **WHEN** the task begins it
- **THEN** the answer is `went-on` and there is no order to stop

#### Scenario: The same number, another process

- **GIVEN** a planned attempt and a process with the same number and another start
- **WHEN** the task begins it
- **THEN** there is no order to stop

#### Scenario: A step while it was being stopped

- **GIVEN** a step written between the last look and the end of the turn
- **WHEN** the attempt is read
- **THEN** it is `false-stop`, the message says so and the owner is told

#### Scenario: A stop that nobody planned

- **GIVEN** the waking task, with no attempt in the step `stopping` for that session
- **WHEN** it calls the tool that stops sessions
- **THEN** the call is refused, also if the check itself fails

#### Scenario: The tool reaches the check

- **GIVEN** the settings that the installer writes
- **WHEN** the name of the tool that stops sessions is compared with the matchers
- **THEN** it reaches the hook of the check

#### Scenario: Wherever the task runs

- **GIVEN** a run of the waking task in the folder of the global configuration, in one of the application and in one of a project; known by the tag of its
  transcript, or only by the application's record
- **WHEN** it calls the tool that stops sessions without an attempt in step `stopping`
- **THEN** each one is refused

#### Scenario: Who is not the task

- **GIVEN** a session that is not a run of the task, in any folder, and a caller of which neither the transcript nor the record can be read
- **WHEN** each one calls the tool that stops sessions
- **THEN** the first goes on as today, also in the folder of the global configuration; the second is refused

### Requirement: R3 The end of the turn is proven, and the message is owed

The turn SHALL count as ended only by the state of the process. From then on the message SHALL be sent whatever happens to the run, the switch
or the budget. Only the closed list of design D5 SHALL hold it; it SHALL be tried again at each run, and the owner SHALL be told as
that list says. A result that is not known SHALL go to the owner and SHALL NOT be followed by another stop.

#### Scenario: The application says that it stopped it and it goes on

- **GIVEN** an answer of success and a process that is still in the same turn 60 seconds later
- **WHEN** the answer is recorded
- **THEN** the outcome is `not-executed`, no message is given and the owner is told

#### Scenario: Each answer of the application

- **GIVEN** each answer of design D2: at rest, archived, waits for a person, holds a typed message, asked to stop, stopped, an error, and one nobody
  knows
- **WHEN** it is recorded
- **THEN** the outcome is the one of design D6, and the unknown one is `unknown`

#### Scenario: The run dies after each step

- **GIVEN** a run that dies right after each of the six steps
- **WHEN** the next run begins, 15 minutes later or more
- **THEN** it goes on from that step, there was one stop at most and one message at most

#### Scenario: Turned off halfway

- **GIVEN** a stopped supervisor whose message has not gone, and the switch turned off
- **WHEN** the task runs
- **THEN** the message goes, and no new attempt begins

#### Scenario: Nothing else is sent to it

- **GIVEN** an open attempt and another reason to wake that supervisor
- **WHEN** the task asks whom to wake
- **THEN** the only text for it is the one of the attempt

#### Scenario: Each thing that holds the message

- **GIVEN** a stopped supervisor and one of: pause; standby; the gate of costs says wait, and says no; no usage; service down; no memory; no slot to wake;
  a change of account in course; the message gate refuses
- **WHEN** the task runs, and again when it has passed
- **THEN** the attempt is `held` with that cause, the owner is told in the time of the list, and the message goes at the first run in which it can

#### Scenario: Its process ended and something else wakes it

- **GIVEN** a held attempt whose supervisor has no process
- **WHEN** `revive` wakes it as dead
- **THEN** it gets one message, with the text of the attempt

#### Scenario: It was printed and never arrived

- **GIVEN** a run that died after printing the message, once before sending it and once after
- **WHEN** the next run looks for its digest in the transcript
- **THEN** in the first case it is sent; in the second it is not sent again

#### Scenario: The turn ends late

- **GIVEN** a `not-executed` attempt whose turn ends five minutes later, without a new step
- **WHEN** the next run looks
- **THEN** its message is owed and goes

### Requirement: R4 What was running is not lost

Before the stop the recovery SHALL save the open order, the background work, the helpers, the open operations of git and the changed files of
each checkout. The message SHALL name them, and SHALL say that the owner did not stop the turn.

#### Scenario: Work in progress

- **GIVEN** a hung supervisor with a background command, two helpers, changed files in two checkouts and a merge half done
- **WHEN** it is recovered
- **THEN** the message names the five, asks to look before launching anything again, and nothing of it was deleted or changed

#### Scenario: Too much for one message

- **GIVEN** more things than fit in 2,500 characters
- **WHEN** the message is written
- **THEN** it says how many are missing and the command that shows all of them

### Requirement: R5 Recovered means a new result

An attempt SHALL be `recovered` only with a product later than the message, or when nothing is left to do, both as design D6 defines them. What is not
known SHALL count as not fulfilled. A text, the answer of the application, the start of the turn or the orders of the supervision itself SHALL NOT be
enough. Any other end SHALL reach the owner at once, and again until he acknowledges it.

#### Scenario: Only words

- **GIVEN** a stopped supervisor that answers "I go on" and gives no order
- **WHEN** 8 minutes pass
- **THEN** the outcome is `still` and the owner is told in the next pass of the timer

#### Scenario: Words and a watcher

- **GIVEN** a supervisor that answers, sets its watcher, beats and ends its turn, and one of: a row of its project in alarm; an open order of the owner; a file
  of orders that is missing, old or of another format; a saved helper without an end nor a step; a merge that was open and still is
- **WHEN** 15 minutes pass
- **THEN** in each case the outcome is `no-result` and the owner is told

#### Scenario: Nothing left to do

- **GIVEN** the same supervisor with no row in alarm, a file of orders filled now with every order closed or waiting for the owner, and everything saved ended
- **WHEN** its turn ends and its watcher asks
- **THEN** it is `recovered`

#### Scenario: It moves and gives nothing

- **GIVEN** a supervisor that gives orders after the message without a product
- **WHEN** 15 minutes pass
- **THEN** the outcome is `no-result`, the owner is told and it is not stopped again; if a product comes later, the notice is closed

#### Scenario: On time

- **GIVEN** a supervisor whose last step is at minute 0, the timer every 10 minutes with a delay of up to one, the task every 15, with each possible offset between
  them, and a recovery that fails at any step, waits its turn or never begins
- **WHEN** minute 60 comes; and minute 67, if a whole pass of the timer was lost
- **THEN** it is `recovered`, or the owner has been told, with the reason

#### Scenario: Until he acknowledges it

- **GIVEN** a failed attempt whose row in the inventory is closed
- **WHEN** four hours pass; an agent acknowledges it with words he did not type; he acknowledges it
- **THEN** he is told again; the first is refused; after the second there are no more notices

#### Scenario: What the notice of today says

- **GIVEN** a supervisor hung in a turn for 50 minutes, with a `quiet` row or an open attempt
- **WHEN** the timer tells the owner
- **THEN** the text says that it is hung and being recovered, and does not ask him to type in it

### Requirement: R6 A budget that alarms

There SHALL be one attempt in course at a time in the machine, and a held one SHALL NOT count as in course. There SHALL be `gap_min` between two of
the same project and `day_max` in 24 hours. When there is no budget left nothing SHALL be stopped, the examination SHALL go on and the owner SHALL be
told until he acknowledges it.

#### Scenario: The second, the third and the fourth

- **GIVEN** a supervisor that hangs four times in a day
- **WHEN** each one is examined
- **THEN** the second acts and tells the owner, the third also asks for the cause, the fourth does not stop and is an alarm

#### Scenario: What does not count

- **GIVEN** a recycle, a change of account, a reload, a pause for usage and a stop that was not executed
- **WHEN** the attempts of the day are counted
- **THEN** none of them counts

#### Scenario: Several at once

- **GIVEN** three hung supervisors
- **WHEN** the task runs
- **THEN** one attempt begins and the others wait for its end, without losing their age

#### Scenario: One held and another hung

- **GIVEN** project A paused between its stop and its message, and the supervisor of project B hung
- **WHEN** the task runs
- **THEN** B is recovered, and the message of A goes when its pause ends

#### Scenario: Budget again

- **GIVEN** an exhausted budget
- **WHEN** the oldest attempt is 24 hours old, or the owner orders it in that session
- **THEN** there can be an attempt again; an order that he did not write is refused

### Requirement: R7 The stop is not taken for the owner

An interruption caused by an attempt SHALL NOT count as the owner being there. Any other one SHALL count as today.

#### Scenario: After a recovery

- **GIVEN** an interruption between the step `stopping` and the end of the turn of an attempt, and another one an hour later
- **WHEN** it is asked when the owner last wrote
- **THEN** the first does not count and the second does

#### Scenario: The run died after the stop

- **GIVEN** an attempt that never recorded the end of the turn, and an interruption two minutes after its step `stopping`
- **WHEN** it is asked when the owner last wrote
- **THEN** that interruption counts: the window ended after `stop_proof_s`

#### Scenario: No gate opens because of it

- **GIVEN** each gate that reads whether the owner is there
- **WHEN** it is asked with that interruption counted and left out
- **THEN** its answer is the same or stricter

### Requirement: R8 A switch of its own

`recovery.mode` SHALL be `off`, `look` or `on`, and `look` as shipped. `look` SHALL examine and write what it would do without giving the task
anything, except for the projects of `recovery.on`. `off` SHALL win over that list. A project SHALL act only where the inventory is `on` for it. What
the task has to do SHALL come in a field of its own.

#### Scenario: The three states

- **GIVEN** a hung supervisor
- **WHEN** the task runs in each of the three modes, with its project in the list and out of it, and with the inventory `on` and in shadow
- **THEN** there is an attempt only with the inventory `on`, and the mode `on`, or `look` with the project in the list; the other cases of `on` and `look` write what
  they would have done; `off` begins nothing, also with the project in the list

#### Scenario: The text of the task from before

- **GIVEN** a task installed before this change, that sends messages to `targets`
- **WHEN** there is an attempt
- **THEN** it is not among the `targets`

#### Scenario: An attempt that cannot be recorded

- **GIVEN** a file of attempts that cannot be written
- **WHEN** the task begins an attempt
- **THEN** nothing is stopped

### Requirement: R9 No expensive wake without the owner's yes

Before a stop the gate of costs SHALL be asked as if the process of that supervisor had ended. A refusal of the owner, or no answer, SHALL prevent the
stop; a `wait` SHALL NOT. The gate SHALL be asked again at each send. No sender SHALL wake a cold conversation over the threshold without his yes, and a
yes SHALL serve for one wake.

#### Scenario: Each answer before the stop

- **GIVEN** a hung supervisor and a gate that lets it, says wait, says no, and does not answer
- **WHEN** it is examined
- **THEN** the first two are stopped, and the last two are not and reach the owner

#### Scenario: Wait, warm and cold

- **GIVEN** a gate that said wait, and after the stop: the process alive and the last answer of the model 40 minutes old; alive and 90; alive and not known; gone
- **WHEN** the message is due
- **THEN** the first goes; the other three are held, he is asked at once, and each goes only with his yes

#### Scenario: It becomes cold while it is owed

- **GIVEN** a message held for memory with the last answer 50 minutes old
- **WHEN** it is tried again 20 minutes later
- **THEN** it is held for the gate of costs and he is asked

#### Scenario: The question is stricter and spends nothing

- **GIVEN** any session, with and without an approval of the owner
- **WHEN** the gate is asked as if it were stopped, only to look
- **THEN** the answer is never more permissive than today's, the approval is still there and no question was added to his batch

#### Scenario: Another session has to go on

- **GIVEN** a hung supervisor over the size from which the gate asks for a new session, warm and cold
- **WHEN** it is stopped, and in the cold one he says yes
- **THEN** the warm one gets its message; the cold one gets none, the new session takes the post, the attempt ends as `replaced` and what was kept is
  there for it

#### Scenario: Replaced in between

- **GIVEN** an open attempt, before the stop or with the message owed, and another session that takes the post
- **WHEN** the task runs
- **THEN** the old one is not stopped, nothing is sent to it, and it is refused the acts of the post

### Requirement: R10 What a stop writes is not activity

After a stop, and until the model answers again, whether that session is cold SHALL be read from the last answer of the model before the stop, by every
reader that asks if a session is stopped. An error of the service SHALL NOT count as an answer.

#### Scenario: Nobody else wakes it either

- **GIVEN** a supervisor hung for 90 minutes and stopped, with its process alive and a record written by the stop one minute ago
- **WHEN** `revive`, a change of account and a message of another session try to wake it
- **THEN** each one is answered as for a session stopped for 90 minutes; and once the model has answered in it, as today

#### Scenario: The file of attempts cannot be read

- **GIVEN** that file unreadable and a session at rest whose transcript was written a minute ago, with the last answer of the model 90 minutes old
- **WHEN** it is asked if it is stopped
- **THEN** it is

### Requirement: R11 A cold supervisor does not wake by itself

From before the stop until the model answers again, for a day at most, and while the conversation is cold, a prompt that is **recognised as automatic**
SHALL be blocked before it reaches the model, unless it is a wake that the gate of costs let go. A form that is not known SHALL pass and its shape,
never its words, SHALL be written down: a missed automatic phrase costs one repeated turn, a blocked message of the owner is not accepted. What it said SHALL be kept and SHALL go with the held message. If the hold cannot be
written, nothing SHALL be stopped. Cold SHALL be read from the figure of the gate of costs.

#### Scenario: The program that set the hold died

- **GIVEN** a hold written more than a day ago that nothing removed
- **WHEN** a notice arrives
- **THEN** it passes and the file is removed

#### Scenario: A command that ends after the stop

- **GIVEN** a supervisor hung for 90 minutes, stopped, with a gate that says wait and a background command that ends 10 minutes later
- **WHEN** its notice arrives
- **THEN** the model is not called; and with his yes one message goes, which says that the command ended, how, and where its output is

#### Scenario: What passes and what does not

- **GIVEN** a held session, and one by one: a text of the owner; a wake let go by the gate 1 minute ago; a second prompt after it; the notice of a
  command, of a monitor and of a helper; the same with a reminder of the system before; a notice when he has said yes and the message has not gone;
  a pasted block alone, the view of an artifact, an image alone that the event does not say it carries, a reminder and nothing else
- **WHEN** each one arrives
- **THEN** the first two pass, the first with the kept notices; the notices are blocked and kept; the last four pass and their shape is written

#### Scenario: A wake that the session set for itself

- **GIVEN** a held session that had scheduled a prompt of plain words and a `/command`, one of them after step 3 and before the stop
- **WHEN** each one arrives, also with a reminder before or with other spaces, and the command in its tag
- **THEN** all are blocked and kept; other words, and another command, pass as typed

#### Scenario: A notice does not use the yes

- **GIVEN** a held session, a decision of the gate 1 minute ago, and the notice of a command that arrives before the message
- **WHEN** both arrive
- **THEN** the notice is blocked and kept, and the message passes

#### Scenario: A program resumes the conversation

- **GIVEN** a held and cold session, and a run of the CLI that resumes it with free words: started inside another session of the application; inside
  one of a terminal, with the `entrypoint` `cli` inherited; by a timer, with that value set and no terminal; and by a person at a terminal
- **WHEN** its event comes
- **THEN** the first three are blocked, and the last one passes

#### Scenario: Plain words of the application

- **GIVEN** a held session and each fixed phrase of the list, such as that the application was closed or that a limit was hit
- **WHEN** it arrives
- **THEN** it is blocked and kept

#### Scenario: What was scheduled cannot be known

- **GIVEN** a hung supervisor whose transcript cannot be read whole, or that scheduled a mark which the application changes for another text
- **WHEN** the attempt reaches step 3
- **THEN** it is not stopped, the list says why and the owner is told

#### Scenario: Warm, or already answered

- **GIVEN** a stopped session whose last answer is 20 minutes old, one where the model has answered after the stop, and one that no attempt touched
- **WHEN** the notice of a command arrives
- **THEN** it passes as today

#### Scenario: More than can be kept, or nothing can

- **GIVEN** 25 notices, and a disk where they cannot be written
- **WHEN** they arrive at a held session
- **THEN** all are blocked; the message says how many are missing, or what step 2 saved with its state read again

#### Scenario: The hook is late or fails

- **GIVEN** a held session and one that is not, and a second part of the hook that takes more than its limit, fails or is missing
- **WHEN** a notice arrives at each one
- **THEN** in the held one it is blocked before the limit of the entry; in the other it passes as today

#### Scenario: The gate changes its figure

- **GIVEN** a held session whose last answer is 45 minutes old, and `stale_after_min` changed to 30 and to 90 after the stop, or not readable
- **WHEN** a notice arrives, and the message of the recovery is sent
- **THEN** the hook and the gate agree in the three cases; with 30 the notice is blocked and the message asks, with 90 and with the default both pass

#### Scenario: It became cold on the way

- **GIVEN** a message sent while warm that arrives when it is cold
- **WHEN** it is blocked and the task runs again
- **THEN** the gate is asked, and it goes as it says

#### Scenario: The switch is turned off meanwhile

- **GIVEN** a held session and `recovery.mode` changed to `off`
- **WHEN** a notice arrives
- **THEN** it is blocked, until the model answers with his yes or after what he types, or the hold is released

### Requirement: R12 Without a proven hold nothing is stopped

The recovery SHALL stop a supervisor only if the probe of design D22 has passed with the machine, the CLI, the application and the hook in use. A way
that any supervisor has and is not proven SHALL prevent every stop; the wake that a session sets for itself, only that of a supervisor with one
pending. An automatic turn of the records that would be taken for typed, or a cold one that wakes without his yes, SHALL void the result.

#### Scenario: Each result of the probe

- **GIVEN** a probe that passed; one with a way that skipped the hold; one with a way not proven; one of another
  machine, or of another version of the application; none; one that cannot be read
- **WHEN** the task runs with the mode `on` and a hung supervisor
- **THEN** only the first gives an attempt; the others act as `look`, the list says why and the owner is told of that supervisor

#### Scenario: A way not seen yet

- **GIVEN** a probe with all proven except the wake that a session sets for itself, or with a `/command` only, and three hung supervisors: one with
  that wake pending, one with it over, one that never set any
- **WHEN** the task runs
- **THEN** the first is not stopped, the list names the way and the owner is told; the other two are

#### Scenario: A phrase that the list does not have

- **GIVEN** a probe that passed, and an automatic turn, by its record, that the hook does not recognise and is more than a reminder: in a session of the
  application after an answer of the model; as the first prompt of a session; in a run without the application; in a session resumed from the CLI; a
  record with neither `turnOrigin` nor `origin`; one with a `turnOrigin` not known
- **WHEN** the timer checks the records
- **THEN** the first and the last void the result, he is told with its first words, and nothing is stopped until the list has it; the others do not
  count

#### Scenario: The check is old

- **GIVEN** a probe that passed and a check of the records two days old
- **WHEN** the task runs
- **THEN** nothing is stopped, and the list says why

#### Scenario: Two versions at once

- **GIVEN** two versions of the CLI on the machine, only one with its result, and a hung supervisor of each
- **WHEN** the task runs
- **THEN** only the one of the proven version is stopped, and only if the application would open it again with a proven one

#### Scenario: The hook is not the one that was proven

- **GIVEN** a probe that passed, and then one of: the hook changed; its entry removed, or changed; hooks turned off in the settings of that project; a
  supervisor whose process started before the entry was installed; the change made between the plan and `--begin`
- **WHEN** the attempt begins
- **THEN** there is no order to stop, and the list says why

#### Scenario: One that escapes

- **GIVEN** a held and cold session where the model answers without a text of the owner nor a wake let go; the same after plain words whose record is not
  of a person, or has no origin; and the same in one that was held before the application was updated
- **WHEN** the timer passes
- **THEN** the owner is told with what it cost, the probe is void and the next hung supervisor is not stopped

### Requirement: R13 The owner always gets in

What the owner types in a held session, told as design D22 says, SHALL reach the model whatever fails in the hold. There SHALL be a way to end the
hold that needs neither the hook nor an answer of the model, only by his order.

#### Scenario: Everything of the hold is broken

- **GIVEN** a held session, and one of: the second part missing, late or failing; the file of the hold unreadable; the configuration of the gate unreadable; no disk
- **WHEN** he types twice, once with a reminder of the system before
- **THEN** both pass, and a notice between them is blocked

#### Scenario: What he sends does not open with a word

- **GIVEN** a held session
- **WHEN** he sends a command, a pasted text, the view of an artifact, a comment of HTML and an image alone that the event carries as attached
- **THEN** all pass

#### Scenario: It cannot be told from a notice

- **GIVEN** a held session, and a text of his that opens with the tag of a notice, or that equals a prompt that the session scheduled
- **WHEN** he sends it, and then with a word before
- **THEN** the first is blocked and the reason says what to do; the second passes

#### Scenario: Release

- **GIVEN** a held session where the model cannot answer
- **WHEN** an agent releases it with words he did not type; he orders it from another session; a notice arrives
- **THEN** the first is refused; the second removes the hold; the notice passes as today
