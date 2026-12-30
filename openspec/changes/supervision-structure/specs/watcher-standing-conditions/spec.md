# watcher-standing-conditions Specification

## ADDED Requirements

### Requirement: A condition that already holds when the wait starts is announced
A standing condition lasts until somebody fixes it: `HUNG`, `WAITING`, `MODELSTALL`, `HANDOFF`, `NOWAKE`,
`SUBAGENT_SILENT`, `CLOSABLE`, `IDLE` and `MODE`. Each one SHALL be announced in the first poll, whether it began before or
during the wait. What was told to
one supervisor SHALL NOT count as told to the one that replaces it.

#### Scenario: Stuck before the supervisor re-armed
- **GIVEN** a session with a dialog open since before the wait started
- **WHEN** the watcher polls for the first time
- **THEN** it prints `WAITING` for it

#### Scenario: Each of the nine
- **GIVEN** each standing condition, true since before the wait and never told
- **WHEN** the watcher polls for the first time
- **THEN** its line is printed

#### Scenario: Another supervisor
- **GIVEN** a condition told to a supervisor that has been replaced
- **WHEN** the new one arms its watcher
- **THEN** it is printed for the new one

### Requirement: The same episode is not told on every re-arm
An episode SHALL be identified by what the machine recorded (the record a dialog stands on, the last activity, the last
write of a subagent, the mode), never by a figure rebuilt from the clock. While it lasts it SHALL be told again every
`queued_reannounce_min` minutes, 120 by default; `IDLE` and `MODE` SHALL be told again only after 48 hours.

#### Scenario: Re-armed without any change
- **GIVEN** the nine standing conditions, already told
- **WHEN** the watcher is re-armed three times
- **THEN** none is printed again before its repetition is due

#### Scenario: It lasts
- **GIVEN** the nine conditions, told 121 minutes ago and still true
- **WHEN** the watcher polls
- **THEN** seven are printed once more, and `IDLE` and `MODE` are not

#### Scenario: A new episode
- **GIVEN** a dialog that was told and answered
- **WHEN** another dialog opens in the same session
- **THEN** it is printed without waiting for the repetition

#### Scenario: The mode is fixed and lost again
- **GIVEN** a `MODE` that was told, and a watcher that then saw the session in a good mode
- **WHEN** the session goes back to the same bad mode
- **THEN** `MODE` is printed again

### Requirement: One finished session is one line
When a session is told as `CLOSABLE … cierre-ok`, the plain `CLOSABLE` of the same episode SHALL NOT be printed, in that poll
or in the next waits before its repetition is due.

#### Scenario: Both hold
- **GIVEN** a session on guard that said it can be closed and has been quiet for two hours
- **WHEN** the watcher polls and is re-armed
- **THEN** exactly one `CLOSABLE` line has been printed for it
