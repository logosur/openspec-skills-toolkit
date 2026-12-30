## ADDED Requirements

### Requirement: R1 A silent supervisor is examined before anything is done

The recovery SHALL act only on a row `quiet` of the inventory, and only after an examination whose first finding, in the order of
design D4, is `hung`. Silence alone SHALL NOT stop anybody. A fact that cannot be read SHALL be `unreadable`, with no stop.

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

- **GIVEN** rows `no-product`, `approval`, `dead` and `vacant`
- **WHEN** the task runs
- **THEN** none is stopped: the first gets one question and, without a result, goes to the owner; the second and the fourth go to the owner; the
  third follows the path that exists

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

### Requirement: R3 The end of the turn is proven, and the message is owed

The turn SHALL count as ended only by the state of the process. From then on the message SHALL be sent whatever happens to the run, the switch
or the budget, except for a pause ordered by the owner. A result that is not known SHALL go to the owner and SHALL NOT be followed by another stop.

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

An attempt SHALL be `recovered` only with a finished order later than the message and, within `result_min`, a product or its own turn ended with
its new watcher asking. A text, or the answer of the application, SHALL NOT be enough. Any other end SHALL reach the owner at once.

#### Scenario: Only words

- **GIVEN** a stopped supervisor that answers "I go on" and gives no order
- **WHEN** 10 minutes pass
- **THEN** the outcome is `still` and the owner has been told

#### Scenario: It moves and gives nothing

- **GIVEN** a supervisor that gives orders after the message without a product
- **WHEN** 25 minutes pass
- **THEN** the outcome is `no-result`, the owner has been told and it is not stopped again

#### Scenario: On time

- **GIVEN** a supervisor whose last step is at minute 0, and a recovery that fails at any step
- **WHEN** minute 60 comes
- **THEN** the owner has already been told, with the reason

### Requirement: R6 A budget that alarms

There SHALL be one attempt at a time in the machine, `gap_min` between two of the same project and `day_max` in 24 hours. When there is no budget
left nothing SHALL be stopped, the examination SHALL go on and the owner SHALL be told until he acknowledges it.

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

### Requirement: R8 A switch of its own

`recovery.mode` SHALL be `off`, `look` or `on`, and `look` as shipped. `look` SHALL examine and write what it would do without giving the task
anything. `on` SHALL count only where the inventory is `on`. What the task has to do SHALL come in a field of its own.

#### Scenario: The three states

- **GIVEN** a hung supervisor
- **WHEN** the task runs in each of the three modes, and in `on` with the inventory in shadow
- **THEN** only `on` with the inventory `on` gives an attempt; `look` and the last one write what they would have done; `off` writes nothing

#### Scenario: The text of the task from before

- **GIVEN** a task installed before this change, that sends messages to `targets`
- **WHEN** there is an attempt
- **THEN** it is not among the `targets`

#### Scenario: An attempt that cannot be recorded

- **GIVEN** a file of attempts, or of the inventory, that cannot be written
- **WHEN** the task begins an attempt
- **THEN** nothing is stopped
