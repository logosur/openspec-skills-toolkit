# watcher-told-memory Specification

## ADDED Requirements

### Requirement: Told means printed
The watcher SHALL save that something was told only after its line has left the process. A stop in between SHALL mean that
the next watcher tells it. This SHALL hold for every line that `wait` and `wait-closer` print, including the ones that end
a wait before its first poll.

#### Scenario: The output is closed
- **GIVEN** a signal that is due and an output that nobody reads any more
- **WHEN** the watcher tries to print it
- **THEN** nothing is saved as told, and the next watcher prints the signal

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

### Requirement: What was not printed is not told
A line that the watcher discards because the supervisor is on guard SHALL NOT be saved as told.

#### Scenario: A line filtered on guard
- **GIVEN** a supervisor on guard and a due line that does not wake a guard
- **WHEN** the watcher polls, and the supervisor later waits without guard
- **THEN** the line is printed then

### Requirement: A memory that cannot be written does not cause a loop
When what was told cannot be saved, the watcher SHALL still print, SHALL write the failure to `wait-errors.log`, and SHALL
exit as usual. A wait that finds the memory unwritable when it starts SHALL leave at least 600 seconds before its first
poll, so that a full disk does not wake the supervisor once per re-arm.

#### Scenario: Read-only memory
- **GIVEN** a memory folder that cannot be written and a condition that holds
- **WHEN** a wait of 900 seconds starts
- **THEN** its first line comes no earlier than 600 seconds after the start

#### Scenario: The save fails after printing
- **GIVEN** a memory that stops being writable between the start and the print
- **WHEN** the watcher prints a due line
- **THEN** the line is out, the exit code is 0 and the failure is in `wait-errors.log`
