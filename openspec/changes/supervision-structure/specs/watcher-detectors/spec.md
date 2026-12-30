# watcher-detectors Specification

## ADDED Requirements

### Requirement: A detector that fails never silences the others
The watcher SHALL run each detector by itself, from its first snapshot on. When one fails, the lines of all the others SHALL be
reported as if it did not exist, its traceback SHALL be written to `wait-errors.log`, and the watcher SHALL report
`WATCHFAIL <detector> <error class>`, also on guard. The line SHALL carry no text of the error, which may quote a
conversation. The same detector with the same error SHALL be told again only after 120 minutes.

#### Scenario: One broken detector among working ones
- **GIVEN** a detector that raises, and a session that has just changed
- **WHEN** the watcher polls
- **THEN** it prints the line of the session and `WATCHFAIL` with the detector, and exits 0

#### Scenario: One session that cannot be read
- **GIVEN** two sessions with a dialog open, one of which makes the detector raise
- **WHEN** the watcher polls
- **THEN** the other one is reported as `WAITING` and the failure as `WATCHFAIL`

#### Scenario: The census fails at the start
- **GIVEN** a census that raises on the first snapshot and works later
- **WHEN** the wait goes on
- **THEN** the failure is reported, and no session is reported as new only because the first snapshot was missing

#### Scenario: Re-armed with the same failure
- **GIVEN** a failure already told
- **WHEN** the watcher is re-armed and it still fails
- **THEN** nothing is printed for it until 120 minutes have passed, and the other detectors keep working

### Requirement: Told means printed
The watcher SHALL save that something was told only after its line has left the process. A stop in between SHALL mean that the next
watcher tells it. A line that is not printed because the supervisor is on guard, or because its detector failed, SHALL NOT
be saved as told.

#### Scenario: Stopped while printing
- **GIVEN** a signal that is due and an output that is already closed
- **WHEN** the watcher tries to print it
- **THEN** nothing is saved as told, and the next watcher prints the signal

#### Scenario: Printed
- **GIVEN** the same signal and a working output
- **WHEN** the watcher prints it and is re-armed
- **THEN** the signal is not printed again before its repetition is due

### Requirement: A condition that already holds when the wait starts is announced
Every condition that lasts until somebody fixes it SHALL be announced in the first poll, whether it began before or during the
wait. What was told to one supervisor SHALL NOT count as told to the one that replaces it.

#### Scenario: Stuck before the supervisor re-armed
- **GIVEN** a session with a dialog open since before the wait started
- **WHEN** the watcher polls for the first time
- **THEN** it prints `WAITING` for it

#### Scenario: Another supervisor
- **GIVEN** a condition told to a supervisor that has been replaced
- **WHEN** the new one arms its watcher
- **THEN** it is printed for the new one

### Requirement: The same episode is not told on every re-arm
An episode SHALL be identified by what the machine recorded (the record a dialog stands on, the last activity, the last
write of a subagent, the mode), never by a figure rebuilt from the clock. While it lasts it SHALL be told again every 120
minutes, except `IDLE` and `MODE`, which SHALL be told once and remembered for 48 hours.

#### Scenario: Re-armed without any change
- **GIVEN** `WAITING`, `MODELSTALL`, `HANDOFF`, `HUNG`, `CLOSABLE`, `NOWAKE`, `SUBAGENT_SILENT`, `IDLE` and `MODE`,
  already told
- **WHEN** the watcher is re-armed several times
- **THEN** none is printed again before its repetition is due

#### Scenario: It lasts
- **GIVEN** a condition told 120 minutes ago that still holds
- **WHEN** the watcher polls
- **THEN** the ones that repeat are printed once more, and `IDLE` and `MODE` are not

#### Scenario: A new episode
- **GIVEN** a dialog that was told and answered
- **WHEN** another dialog opens in the same session
- **THEN** it is printed without waiting for the repetition
