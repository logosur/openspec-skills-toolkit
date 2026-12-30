# account-switch-questions-resume Specification

## MODIFIED Requirements

### Requirement: A switch lists the questions session with unanswered questions

At a switch, `account-switch` SHALL list with kind `questions`, carrying the ids, the `mailbox` session of a
supervisor lock heard at most 24 hours ago (its heartbeat, or the record of its watcher) that has at least one ask-queue item in status `asked`
addressed to its local or CLI id, whatever its transcript shape and however old its last activity. Each such
session SHALL get one row with only its own ids. An item that was answered, or dismissed with `ask-queue close`, SHALL
give no row.

#### Scenario: Dialog open and quiet for hours

- **GIVEN** a lock with `mailbox` `local_box`, one item `asked` to `local_box`, a transcript ending in a question tool
  call with no result and a last activity older than 6 hours
- **WHEN** the stopped sessions are collected
- **THEN** `local_box` is listed with kind `questions` and that item's id

#### Scenario: Cut by the limit with unanswered questions

- **GIVEN** the same lock and item and a transcript whose last answer is the limit error
- **WHEN** the stopped sessions are collected
- **THEN** its kind is `questions`, not `hard`

#### Scenario: Nothing asked to it

- **GIVEN** a registered mailbox whose items are all `open` or `asked` to another session, or that has no item, and an
  idle transcript
- **WHEN** the stopped sessions are collected
- **THEN** it is not listed

#### Scenario: Answered or dismissed items

- **GIVEN** a registered mailbox whose only items were `asked` to it and are now `answered` or `closed`
- **WHEN** the stopped sessions are collected
- **THEN** it is not listed

#### Scenario: A supervisor on guard for more than a day

- **GIVEN** a lock with `mailbox` `local_box`, a heartbeat 30 hours old, a watcher of its owner heard a minute ago, and one
  item `asked` to `local_box`
- **WHEN** the stopped sessions are collected
- **THEN** `local_box` is listed with kind `questions`

#### Scenario: Several projects

- **GIVEN** two locks of different projects with different mailboxes, each with its own `asked` item
- **WHEN** the stopped sessions are collected
- **THEN** each mailbox has one row of kind `questions` with its own id only
