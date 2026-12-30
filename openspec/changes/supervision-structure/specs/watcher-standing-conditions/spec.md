# watcher-standing-conditions Specification

## ADDED Requirements

### Requirement: A condition that already holds when the wait starts is announced
A standing condition lasts until somebody fixes it: `WAITING`, `MODELSTALL`, `HANDOFF`, `IDLE` and `MODE`. When what each one
needs is met, it SHALL be announced in the first poll, whether it began before or during the wait. What was told to one
supervisor SHALL NOT count as told to the one that replaces it.

#### Scenario: Stuck before the supervisor re-armed
- **GIVEN** a session with a dialog open since before the wait started
- **WHEN** the watcher polls for the first time
- **THEN** it prints `WAITING` for it

#### Scenario: Each of the five
- **GIVEN** five sessions, each with one of the conditions since before the wait, a supervisor on guard, and nothing told
- **WHEN** the watcher polls for the first time
- **THEN** the five lines are printed

#### Scenario: Another supervisor
- **GIVEN** a condition told to a supervisor that has been replaced
- **WHEN** the new one arms its watcher
- **THEN** it is printed for the new one

### Requirement: The same episode is not told on every re-arm
An episode SHALL be identified by what the machine recorded (the record a dialog stands on, the last activity, the mode),
never by a figure rebuilt from the clock; a session without any recorded activity SHALL have one fixed episode. While it
lasts, it SHALL be told again after 120 minutes, and `IDLE` and `MODE` only after 48 hours. A session under a hold SHALL be
told once per episode and SHALL NOT be repeated, by itself or with others, however long the hold lasts.

#### Scenario: Re-armed without any change
- **GIVEN** the five conditions, already told
- **WHEN** the watcher is re-armed three times
- **THEN** none is printed again before its repetition is due

#### Scenario: It lasts
- **GIVEN** the five conditions, told 121 minutes ago and still true
- **WHEN** the watcher polls
- **THEN** `WAITING`, `MODELSTALL` and `HANDOFF` are printed once more, and `IDLE` and `MODE` are not

#### Scenario: A new episode
- **GIVEN** a dialog that was told and answered
- **WHEN** another dialog opens in the same session
- **THEN** it is printed without waiting for the repetition

#### Scenario: The mode is fixed and lost again
- **GIVEN** a `MODE` that was told, and a watcher that then saw the session in a good mode
- **WHEN** the session goes back to the same bad mode
- **THEN** `MODE` is printed again

#### Scenario: A record without a time of its own
- **GIVEN** a session whose newest record carries no time, with a condition already told
- **WHEN** the watcher is re-armed and nothing was written
- **THEN** it is not printed again

#### Scenario: Under a hold
- **GIVEN** a session under a hold whose `HANDOFF` was told 121 minutes ago, and another one whose `HANDOFF` is due again
- **WHEN** the watcher polls
- **THEN** only the other one is printed

#### Scenario: Under a hold for days
- **GIVEN** a session whose `HANDOFF` was told 49 hours ago and still holds, under a renewed hold
- **WHEN** the watcher polls
- **THEN** it is not printed

### Requirement: Repetitions share one wake
When the repetition of one condition is due, the watcher SHALL print with it every other condition of the same supervisor
that repeats at 120 minutes, still holds and is not under a hold, and SHALL count all of them from then. So unchanged
conditions of that group SHALL cause at most one wake every 120 minutes, however many there are.

#### Scenario: Told at different minutes
- **GIVEN** three conditions that nobody fixes, told at minutes 0, 40 and 80
- **WHEN** the supervisor re-arms without pause for the next 6 hours
- **THEN** the repetitions cause at most three wakes
