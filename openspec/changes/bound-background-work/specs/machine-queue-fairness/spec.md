## MODIFIED Requirements

### Requirement: A stalled queue needs a recorded way out
For a job of the project queued for `queued_exit_after_min`, the watcher SHALL emit
`QUEUESTALL <pid> <waited> pos=<n> ahead=<n> holder=«<label>» of <project> streak=<s> vitals=<verdict>` once per
`(job, renewal)`, adding `holder paused` or `holder unsupervised` when that applies. `supervisor-lock queue-exit` SHALL
record a way out (`cloud`, `other-work` or `park`) valid for `queued_exit_renew_min` at most; once it expires, or is no longer
true, `QUEUESTALL` SHALL return.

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

### Requirement: A way out of the queue counts while it is true

A `queue-exit` record SHALL be written, and SHALL go on counting, only while the program sees it: `cloud` while its run is queued or
sent; `other-work` and `park` while the session that launched the job, or the one named with `--by`, gives other products
(`bounded-background-work`, R8). Otherwise it SHALL be refused with the reason. A valid record SHALL also park the task.

#### Scenario: Other work that nobody does
- **GIVEN** a job whose session only answers reviews
- **WHEN** `queue-exit --exit other-work` runs with a long reason
- **THEN** it exits 2 and records nothing, and the signals go on

#### Scenario: The other work stops
- **GIVEN** an `other-work` record of a session that worked, and stopped 15 minutes ago
- **WHEN** the watcher polls
- **THEN** the record no longer counts and the signal returns

#### Scenario: Another session works
- **GIVEN** a queued job and another session of the project that writes files
- **WHEN** `queue-exit --exit other-work --by <that session>` runs
- **THEN** it is recorded and counts while that session goes on

### Requirement: The signal of the queue is never silenced

`QUEUESTALL` SHALL be emitted and SHALL hold a turn for a queued job as if `TASKOVERDUE` did not exist. A line of `TASKOVERDUE`, an answer to a
review or time given to the task SHALL NOT silence it, delay it or count as a way out of the queue.

#### Scenario: Both ask, each at its minute
- **GIVEN** a job queued behind a queue that moves, whose session is alive, answers every review and has nothing else to do, and
  `queued_exit_after_min` 60
- **WHEN** the watcher polls every minute for 130 minutes and nobody records a way out
- **THEN** `TASKOVERDUE` names the job at 30 and at 120, and `QUEUESTALL` at 60, which holds the turn
