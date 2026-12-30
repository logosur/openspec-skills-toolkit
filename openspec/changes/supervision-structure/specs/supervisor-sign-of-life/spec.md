# supervisor-sign-of-life Specification

## ADDED Requirements

### Requirement: The watcher never writes the supervisor's sign of life
A running watcher SHALL NOT write the supervisor lock. It SHALL write its own record, with the session it watches for and
the time, in a file that only it writes. The `heartbeat` of the lock SHALL come only from commands the supervisor runs.

#### Scenario: A watcher runs
- **GIVEN** a lock whose `heartbeat` is 1000 seconds old
- **WHEN** its owner's watcher runs and renews its own record
- **THEN** the lock file has not changed by one byte

#### Scenario: A watcher of somebody who does not hold the lock
- **GIVEN** a lock held by one session and a watcher armed by another
- **WHEN** that watcher runs
- **THEN** the lock is as old as it was

### Requirement: The post is held while its supervisor or its watcher was heard
Whether the post is held SHALL be judged by the newest of the two times: the `heartbeat`, and the record of the watcher when
it names the owner of the lock. A lock without such a record SHALL be judged as before.

#### Scenario: At rest behind its watcher
- **GIVEN** a supervisor that has not run a command for two hours and whose watcher was heard a minute ago
- **WHEN** another session tries to take the post
- **THEN** the post is held

#### Scenario: A record of a former supervisor
- **GIVEN** a lock with an old `heartbeat` and a fresh watcher record that names another session
- **WHEN** the post is judged
- **THEN** it is stale

#### Scenario: Changing accounts
- **GIVEN** a supervisor at rest whose watcher was heard inside the window, with a `heartbeat` outside it
- **WHEN** the sessions to resume after a change of account are listed
- **THEN** that supervisor is among them

### Requirement: A live watcher does not hide a supervisor that stopped
Whether the supervisor works SHALL be judged by its own `heartbeat` and transcript. A supervisor that ended its turn and has
a watcher heard within 5 minutes is at rest and SHALL NOT be reported as stopped. One whose turn was cut SHALL be reported,
with or without a watcher.

#### Scenario: Cut by an error, with its watcher running
- **GIVEN** a supervisor whose newest record is an API error, quiet for longer than the limit, and a live watcher
- **WHEN** the check of stopped supervisors runs
- **THEN** it is reported with that reason

#### Scenario: At rest
- **GIVEN** a supervisor that ended its turn hours ago, and a live watcher
- **WHEN** the check runs
- **THEN** nothing is reported

#### Scenario: The watcher died
- **GIVEN** the same supervisor and a watcher last heard longer ago than the limit
- **WHEN** the check runs
- **THEN** it is reported as idle without a watcher
