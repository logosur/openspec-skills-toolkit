# Spec Delta — supervisor-wake-economy

## ADDED Requirements

### Requirement: The watcher keeps the events of each wake
When `supervisor-lock wait` runs with `--owner`, it SHALL append one record per run to a journal beside the project's lock before it exits: the owner, the start and end times and the event lines it printed. The journal SHALL be owner-only and drop records older than 30 days. It SHALL NOT change what the watcher prints or how it ends, even when it cannot be written.

#### Scenario: A wait with an owner
- **WHEN** `wait --owner <id>` ends with events printed
- **THEN** one record with that owner, the start and end times and the printed lines is appended, and the output is the same as without the journal

#### Scenario: A wait without an owner
- **WHEN** `wait` runs without `--owner`
- **THEN** no journal is written

#### Scenario: The journal cannot be written
- **WHEN** the journal write fails
- **THEN** the watcher still prints the same lines and ends the same way

#### Scenario: Old records
- **WHEN** a record ended more than 30 days ago and a new wake is journalled
- **THEN** the old record is dropped and the new one is kept

#### Scenario: Privacy of the file
- **WHEN** the journal file is created
- **THEN** its mode is owner-only
