# watcher-told-memory Specification

## ADDED Requirements

### Requirement: Told means printed
The watcher SHALL save that something was told only after its line has left the process. A stop in between SHALL mean that
the next watcher tells it. This SHALL hold for every line that `wait` and `wait-closer` print, including the ones that end
a wait before its first poll.

#### Scenario: The output is closed
- **GIVEN** a signal that is due and an output that nobody reads any more
- **WHEN** the watcher tries to print it
- **THEN** nothing is saved as told, the exit code is 1, the journal does not hold the line, and the next watcher prints it

#### Scenario: Printed
- **GIVEN** the same signal and a working output
- **WHEN** the watcher prints it and is re-armed
- **THEN** the signal is not printed again before its repetition is due

#### Scenario: A reserve run that ended
- **GIVEN** a finished reserve run to announce and an output that nobody reads any more
- **WHEN** the watcher tries to print it
- **THEN** the run is not saved as delivered

#### Scenario: The watcher of the closing session
- **GIVEN** a session to close and a `wait-closer` whose output nobody reads any more
- **WHEN** it tries to print it
- **THEN** nothing is saved as told, and the next `wait-closer` prints it

### Requirement: What may be saved without a line is named
Nothing SHALL be saved or spent when its line does not come out, except: the reviews of background work, which another
change rewrites; a line of the reserve mode that the prompt gate would hold; a wake or an approval already spent by
the program that grants it, which cannot be given back; and the attempt of `APIERR`, because counting it is what decides
whether there is a line.

#### Scenario: A line that the gate would hold
- **GIVEN** a finished reserve run whose line the prompt gate would hold for this supervisor
- **WHEN** the watcher polls
- **THEN** the run is saved as delivered, nothing is printed, and the wait goes on

### Requirement: An observation is not an announcement
What a detector has to remember to recognise a change later SHALL be saved in the poll that saw it, printed or not. Only the
mark of "told" waits for the line.

#### Scenario: The first sight of the questions session
- **GIVEN** a questions session never seen before
- **WHEN** a watcher polls and ends without a line about it, and the developer then answers there
- **THEN** the next watcher prints `ANSWERED`

#### Scenario: A quiet project
- **GIVEN** a project that has just become quiet
- **WHEN** the watcher is re-armed twice before the threshold
- **THEN** `ALLIDLE` comes when the threshold counted from the first poll is reached

#### Scenario: A thread that worked and stopped
- **GIVEN** a thread seen at work by one watcher
- **WHEN** it stops during the next one
- **THEN** it is told as stopped

### Requirement: What was not printed is not told
A line that the watcher discards because the supervisor is on guard SHALL NOT be saved as told.

#### Scenario: A line filtered on guard
- **GIVEN** a supervisor on guard and a due line that does not wake a guard
- **WHEN** the watcher polls, and the supervisor later waits without guard
- **THEN** the line is printed then

### Requirement: A memory that cannot be written does not cause a loop
When what was told cannot be saved, the watcher SHALL still print, SHALL try to write the failure down, and SHALL exit as
usual, also when the whole state folder is unwritable. A wait that finds it so when it starts SHALL make its first poll
after 600 seconds or at its timeout, whichever comes first, and always before it says `TIMEOUT`.

#### Scenario: Read-only memory
- **GIVEN** a state folder that cannot be written and a condition that holds
- **WHEN** a wait of 900 seconds starts
- **THEN** its first line comes no earlier than 600 seconds after the start

#### Scenario: The timeout is shorter than the delay
- **GIVEN** the same folder and condition
- **WHEN** a wait of 600 seconds or less ends
- **THEN** it has printed the condition, not `TIMEOUT`

#### Scenario: A finished session without its cache
- **GIVEN** a state folder that cannot be written and a session cut by the usage limit that can go on
- **WHEN** the watcher polls
- **THEN** `CUT` is printed for it

#### Scenario: The save fails after printing
- **GIVEN** a memory that stops being writable between the start and the print
- **WHEN** the watcher prints a due line
- **THEN** the line is out, the exit code is 0 and the failure is in `wait-errors.log`
