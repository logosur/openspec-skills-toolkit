# Spec Delta — supervisor-wake-economy

## Purpose

A job waiting in the machine queue no longer hides the «nothing moves» signal for ever: it hides `ALLIDLE` only while
its wait is young or the supervisor has recorded a way out for it (`machine-queue-fairness`).

## MODIFIED Requirements

### Requirement: ALLIDLE is silent while the project has a job in the machine queue
When the quiet-time threshold is reached, the watcher SHALL NOT report `ALLIDLE` if a job of the project holds a slot,
or if a job of the project waits in the machine queue and either has waited less than `queued_exit_after_min` or has a
`queue-exit` record that has not expired. A queued job that has waited at least `queued_exit_after_min` without a valid
record SHALL NOT block the report. A report blocked this way SHALL NOT advance the back-off.

#### Scenario: Job waiting in the queue
- **WHEN** the threshold is reached and a job of the project has waited 30 min in the machine queue, with
  `queued_exit_after_min` 60
- **THEN** no `ALLIDLE` is reported and the count does not change

#### Scenario: Job holding a slot
- **WHEN** the threshold is reached and a job of the project holds a slot
- **THEN** no `ALLIDLE` is reported and the count does not change

#### Scenario: A long wait without a way out no longer hides it
- **WHEN** the threshold is reached and the project's only job has waited 90 min in the queue with no `queue-exit`
  record
- **THEN** `ALLIDLE` is reported

#### Scenario: A recorded way out hides it until it expires
- **WHEN** the threshold is reached and the project's only queued job has a `park` record written 30 min ago, with
  `queued_exit_renew_min` 120
- **THEN** no `ALLIDLE` is reported

#### Scenario: The queue check cannot be read
- **WHEN** the machine queue's state cannot be read
- **THEN** the project is treated as not queued and `ALLIDLE` follows its normal rule
