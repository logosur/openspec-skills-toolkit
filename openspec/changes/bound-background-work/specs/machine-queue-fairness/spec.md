## MODIFIED Requirements

### Requirement: A stalled queue needs a recorded way out
For a job of the project queued for `queued_exit_after_min`, the watcher SHALL emit
`QUEUESTALL <pid> <waited> pos=<n> ahead=<n> holder=«<label>» of <project> streak=<s> vitals=<verdict>` once per
`(job, renewal)`, adding `holder paused` or `holder unsupervised` when that applies. `supervisor-lock queue-exit` SHALL
record a way out (`cloud`, `other-work` or `park`; checks of design D11) valid for `queued_exit_renew_min`; once it
expires, `QUEUESTALL` SHALL return.

#### Scenario: A reason too short
- **WHEN** `queue-exit --exit park --reason "later"` runs
- **THEN** it exits 2 and records nothing

#### Scenario: One hour in the queue
- **GIVEN** a job of the project queued 61 min ago, `queued_exit_after_min` 60, no record
- **WHEN** the watcher polls the queue
- **THEN** it prints one `QUEUESTALL` line for that job

#### Scenario: Cloud way out without a run
- **WHEN** `queue-exit --exit cloud --reason "the suite has a cloud recipe"` runs without `--run`
- **THEN** it exits 2 and records nothing

#### Scenario: Cloud run of another project
- **GIVEN** a cloud run id that only the ledger of another project holds
- **WHEN** `queue-exit --exit cloud --run <that id>` (or `slot-decision --decision cloud`) runs
- **THEN** it exits 2 and records nothing: the run must be in the ledger of this project's repository

#### Scenario: Park, then expiry
- **GIVEN** a `park` record written 121 min ago with `queued_exit_renew_min` 120 and the job still queued
- **WHEN** the watcher polls the queue
- **THEN** it prints `QUEUESTALL` again

#### Scenario: Holder without a supervisor
- **GIVEN** the slots are held by a repository with no live lock
- **WHEN** `QUEUESTALL` is emitted
- **THEN** the line contains `holder unsupervised`

## ADDED Requirements

### Requirement: Other work is a way out only while it is done

An `other-work` record SHALL stop being valid as soon as the watcher sees that no other work is done in the session of the
job, as `bounded-background-work` defines it.

#### Scenario: Other work that nobody does
- **GIVEN** an `other-work` record written 10 min ago for a job whose session has ended its turn and has no other live work
- **WHEN** the watcher polls
- **THEN** the record is void and `QUEUESTALL` returns
