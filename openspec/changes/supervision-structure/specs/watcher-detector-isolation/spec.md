# watcher-detector-isolation Specification

## ADDED Requirements

### Requirement: A detector that fails never silences the others
The watcher SHALL run each detector by itself, and the detectors of one session apart from those of the others. When one
fails, the lines of all the others SHALL be reported as if it did not exist. Nothing the failed detector had to say SHALL
be saved as told.

#### Scenario: One broken detector among working ones
- **GIVEN** a detector that raises, and a session that has just changed
- **WHEN** the watcher polls
- **THEN** it prints the line of the session and exits 0

#### Scenario: One session that cannot be read
- **GIVEN** two sessions with a dialog open, one of which makes its detector raise
- **WHEN** the watcher polls
- **THEN** the other one is reported as `WAITING`

#### Scenario: Two conditions of one session
- **GIVEN** a session with a dialog open, and a detector of model stalls that raises for it
- **WHEN** the watcher polls
- **THEN** the session is reported as `WAITING`

#### Scenario: A detector that tries to end the process
- **GIVEN** a detector that calls for the exit of the process
- **WHEN** the watcher polls
- **THEN** it is treated as any other failure

### Requirement: A failure is written down and becomes a signal
The watcher SHALL write the traceback of a failed detector to `wait-errors.log` and SHALL print
`WATCHFAIL <detector> <error class>`, also on guard. The line SHALL carry no text of the error, which may quote a
conversation. No detector SHALL turn its own failure into "nothing to say". An optional piece that is not installed is not
a failure and SHALL be silent. Writing the failure down SHALL never fail itself: without a log, it goes to standard error.

#### Scenario: The failure is told
- **GIVEN** a detector that raises `ValueError`
- **WHEN** the watcher polls, on guard or not
- **THEN** it prints `WATCHFAIL <that detector> ValueError`, and the traceback is in `wait-errors.log`

#### Scenario: Re-armed with the same failure
- **GIVEN** a failure already told
- **WHEN** the watcher is re-armed and the detector still fails with the same class
- **THEN** nothing is printed for it until its repetition is due, 120 minutes by default, and the others keep working

#### Scenario: Nothing optional is installed
- **GIVEN** a machine without the machine queue, the question queue, the cloud tests or the reserve mode
- **WHEN** the watcher polls
- **THEN** no `WATCHFAIL` is printed

#### Scenario: The same failure in many sessions
- **GIVEN** a detector that raises the same class for five sessions
- **WHEN** the watcher polls
- **THEN** one `WATCHFAIL` line is printed

#### Scenario: A secondary question that fails
- **GIVEN** a quiet project past its threshold and a machine queue whose answer raises
- **WHEN** the watcher polls
- **THEN** it prints `ALLIDLE`, as when nothing is queued, and `WATCHFAIL` for that question

### Requirement: A failed census invents no change
While the list of sessions cannot be read, the watcher SHALL report the failure, SHALL keep the detectors that do not need
it working, and SHALL report no session as new, gone or changed. Comparison SHALL resume against the last good list.

#### Scenario: The census fails at the start
- **GIVEN** a census that raises on the first snapshot and works later
- **WHEN** the wait goes on
- **THEN** the failure is reported, and no session is reported as `NEW` because the first snapshot was missing

#### Scenario: The census fails in the middle
- **GIVEN** a census that worked on the first snapshot and then raises
- **WHEN** the watcher polls
- **THEN** no session is reported as `GONE`

### Requirement: Every signal has one detector
The supervision code SHALL hold one table that names, for each signal that `wait` can print, the detector that decides it.
The signals of the other commands SHALL be a separate list. A signal of `wait` with no detector, or with two, SHALL fail
the suite.

#### Scenario: A signal added on the side
- **GIVEN** a new signal in the list of signals that no row of the table names
- **WHEN** the suite runs
- **THEN** it fails and names the signal

#### Scenario: A detector that says something else
- **GIVEN** a detector that returns a line whose first word belongs to another one
- **WHEN** the watcher polls
- **THEN** the line is printed, and the detector is reported as `WATCHFAIL <detector> Undeclared`
