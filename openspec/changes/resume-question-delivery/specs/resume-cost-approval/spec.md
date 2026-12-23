## ADDED Requirements

### Requirement: The question is delivered without the supervisor
`supervisor-lock revive` SHALL name, with the reason `resume-question`, every questions session that is owed a `[reanudación]`
wake: one target and one message per session, naming all its batches. The question SHALL NOT ask for an approval, and SHALL go
before the other targets when a cap cuts the list. It SHALL follow the attempts and the spacing of the other reasons.

#### Scenario: The supervisor waits for the answer
- **GIVEN** a stopped supervisor whose resume waits for approval, and its project's questions session
- **WHEN** `revive` runs
- **THEN** it names the questions session with the text of the batch, and not the supervisor

#### Scenario: Several batches for one session
- **WHEN** one questions session is owed three batches
- **THEN** it gets one message, starting with `[reanudación]`, that names the three

#### Scenario: The questions session is stopped too
- **GIVEN** a questions session without a process whose own resume is expensive and waits in its batch
- **WHEN** `revive` runs
- **THEN** it is named once, without an approval, and its dialog does not list it

### Requirement: Only a question that can be asked now is planned
A question SHALL NOT be planned for a paused project, in the reserve mode for a project it holds, for a questions session that
does not exist or is archived, that is in a turn or that has its dialog open, or for a batch with nothing left to decide once
the ledger has judged its sessions again. None of these SHALL spend an attempt.

#### Scenario: The sessions came back
- **GIVEN** a batch whose sessions are all in a turn again
- **WHEN** `revive` runs
- **THEN** no question is planned and the batch is closed

### Requirement: A question is settled only when it was delivered
`revive --sent` SHALL mark the wake of every batch the message named as delivered when the send was delivered or queued. Any
other result SHALL leave it owed.

#### Scenario: A failed send
- **WHEN** the send is recorded as `error`
- **THEN** the next pass after the spacing names the session again

### Requirement: A question lost with its process is asked again
A delivered question of a batch that is still open SHALL be planned again when the questions session has no process, or when its
process started after the delivery and neither the message nor its dialog appears in the conversation since that start. It SHALL
be one incident per lost process, under the same holds, spacing and attempts. It SHALL NOT be planned again in the process that
got it, whatever became of its dialog, nor when the start of the process is not known, which a note SHALL say. A dialog asked
before the current process started SHALL NOT count as open. The batch SHALL stay recorded as told until the new delivery.

#### Scenario: The app was reopened
- **GIVEN** a delivered question whose dialog nobody answered, and a questions session whose process started later
- **WHEN** `revive` runs
- **THEN** the question is planned again, and once delivered it is not planned again in that process

#### Scenario: The dialog was dismissed
- **GIVEN** a questions session whose process is the one that got the question, and whose dialog was dismissed
- **WHEN** `revive` runs
- **THEN** nothing is planned

#### Scenario: The start is not known
- **GIVEN** a delivered question and a live process whose record does not say when it started
- **WHEN** `revive` runs
- **THEN** nothing is planned and a note says why

### Requirement: The sender gate lets only the planned question cross projects
A `[reanudación]` text to a session of another project SHALL pass only from a configuration session, to the questions session of
a fresh `resume-question` plan, with the planned text, once per plan, and while its projects are neither paused nor held by the
reserve mode. Every other `[reanudación]` text SHALL keep the verdict it had.

#### Scenario: Another text
- **GIVEN** a planned question
- **WHEN** the task sends that session a different `[reanudación]` text
- **THEN** the cross-project rule applies

### Requirement: Each stopped session is asked about once
A project SHALL have one open batch. Other open batches of the project SHALL be merged into it and closed; their ids SHALL still
show and answer the batch that is left. A session that is running again SHALL NOT be in the dialog, nor the one that asks.

#### Scenario: Duplicated batches
- **GIVEN** three open batches of one project that repeat its sessions
- **WHEN** the batches are synchronised
- **THEN** one is left with each session once, and the other ids lead to it
