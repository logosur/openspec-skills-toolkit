# questions-session-top-level Specification

## MODIFIED Requirements

### Requirement: ANSWERED is one guard event that sees past exclude
`ANSWERED` SHALL be a guard event, SHALL be computed even when the questions session is in `--exclude`, and SHALL be
one line per poll. It SHALL print nothing while the project is paused or when there is
no queue. When reading fails, no `ANSWERED` line SHALL be printed and the failure SHALL be told as `WATCHFAIL answered`.

#### Scenario: Both triggers in one poll
- **WHEN** an item becomes answered and the questions session ends its turn in the same poll
- **THEN** exactly one `ANSWERED` line is printed, carrying both the turn and the id

#### Scenario: Ordinary events still hidden
- **WHEN** the questions session is in `--exclude` and changes status or turns
- **THEN** no `TURN`, `STATUS` or `IDLE` line names it; only `ANSWERED` does

#### Scenario: Unreadable queue
- **WHEN** the queue file is missing or the ask-queue module is not installed
- **THEN** the watcher behaves as before for every other event and prints no `ANSWERED` line for the queue

#### Scenario: Reading the queue raises an error
- **WHEN** the queue exists and reading it raises an error
- **THEN** no `ANSWERED` line is printed, `WATCHFAIL answered` is, and every other event is reported
