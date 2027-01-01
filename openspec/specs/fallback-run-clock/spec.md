# fallback-run-clock Specification

## Purpose

TBD - created by archiving change fallback-run-clock. Update Purpose after archive.

## Requirements

### Requirement: R1. What a run records carries the hour at which it happened

The end of a run, the wait opened by a refusal for credit and the state written when it ends SHALL use the hour at which
the attempt ended, not the one at which the run started. The hour of a run SHALL never go back.

#### Scenario: A long run
- **GIVEN** a run that starts at T and whose model ends two hours later
- **WHEN** it finishes
- **THEN** its result has `started_at` T and `ended_at` T + 2 h

#### Scenario: A refusal at the end of a long run
- **GIVEN** a run refused for credit two hours after it started, and a state refreshed meanwhile by the tick
- **WHEN** it goes back to the queue
- **THEN** the latch of that provider has `since` T + 2 h and `until` T + 2 h plus the retry time, and the stored
  state is fresh at T + 2 h

#### Scenario: An answer at the end of a long run
- **GIVEN** a provider with a latch, a run served by it that ends two hours after it started, and a state refreshed
  meanwhile by the tick
- **WHEN** the run ends `done`
- **THEN** that latch is cleared

#### Scenario: The second provider of the chain
- **GIVEN** a first provider that refuses one hour after the start and a second one that answers one hour later
- **WHEN** the run ends
- **THEN** the latch of the first has `since` T + 1 h and the result has `ended_at` T + 2 h

#### Scenario: The machine's clock goes back
- **GIVEN** a clock that gives an hour earlier than the start when the model ends
- **WHEN** the run finishes
- **THEN** `ended_at` is not earlier than `started_at`
