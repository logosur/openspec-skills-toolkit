## ADDED Requirements

### Requirement: I12 Somebody who did not write it checks it
Before the questions session shows an item, an agent that did not write it SHALL check that no answer, rule or order settles
or forbids it, that its target is neither paused nor asleep by order, and that its proof says what it claims. The hook SHALL
accept the verdict only from another agent than the one that added the item (H39). One agent SHALL serve a whole batch. An
item it rejects SHALL go back once to its session with what it lacks, and its default holds.

#### Scenario: A good question badly proved
- **GIVEN** an item of reason `datum` that the reader rejects because one place was not looked in
- **WHEN** its session adds that place and that the datum is not there
- **THEN** it is checked again, and it can be shown

#### Scenario: Already answered
- **GIVEN** an item that asks for something he answered a week ago
- **WHEN** the batch is checked
- **THEN** it is closed with that answer and its date, and it is not shown

#### Scenario: A target he put to sleep
- **WHEN** an item offers to wake a session asleep by his order
- **THEN** it is closed without being shown

#### Scenario: The limit of something he ordered here
- **GIVEN** he is present and a control needs his yes for what he has just ordered
- **WHEN** the session opens the dialog of its `authorization` item
- **THEN** no check by another agent is required

### Requirement: I15 A settled matter is not shown again
There SHALL be one open item for each matter. An item shown and dismissed SHALL keep its default, and come back only if its
cost, its target or what it blocks changed. An item that asks for something he already answered SHALL be closed with that
answer and its date.

#### Scenario: The same test, five times
- **GIVEN** an item about a paid test, dismissed yesterday
- **WHEN** another session adds the same matter with the same cost
- **THEN** it is not shown again, and the command answers with the item that exists

#### Scenario: Something changed
- **WHEN** the same matter comes back with another cost
- **THEN** it can be shown, and the item says what changed
