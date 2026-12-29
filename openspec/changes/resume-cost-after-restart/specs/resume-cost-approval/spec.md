## ADDED Requirements

### Requirement: A cleared session is estimated as a fresh start
A session whose app record has no conversation, and whose clear is dated by its recycling marker or by that record, SHALL be
estimated with the size of a fresh first call: the largest of its last three earlier conversations, else the 90th percentile of
the main sessions of the last seven days when there are five or more. The output and the log SHALL say so and where the figure
comes from.

#### Scenario: Recycled supervisor after a restart
- **GIVEN** a supervisor cleared by a recycle, with two earlier conversations whose first calls were 150 000 and 140 000 tokens
- **WHEN** its cost is estimated
- **THEN** the first call is 150 000 tokens, cold, from its own earlier conversations

#### Scenario: Big fresh start
- **GIVEN** a cleared session whose fresh first call reaches `ask_from_tokens`
- **WHEN** a waker asks to resume it
- **THEN** it waits for approval

#### Scenario: No evidence
- **GIVEN** a session whose transcript is missing, and nothing says that it was cleared
- **WHEN** its cost is estimated
- **THEN** it is `unknown`

#### Scenario: Nothing to take the figure from
- **GIVEN** a cleared session and no recorded first calls
- **WHEN** its cost is estimated
- **THEN** it is `unknown`

### Requirement: The digest of the records changes no answer
The estimate, the calibration and the verdict SHALL be the same with the digests, without them, and as read from the record
files. A digest SHALL be private (0600), written whole or not at all, and read again from its file when its version, its
checksum or the file it was made from does not match. A digest that cannot be written SHALL change nothing.

#### Scenario: Today's file grows
- **GIVEN** a digest of a day file
- **WHEN** calls are appended to the file
- **THEN** only the new lines are parsed, and the answers are those of the whole file

#### Scenario: The file was rewritten
- **GIVEN** a digest of a day file that was rewritten since, with the same size or longer
- **WHEN** a cost is estimated
- **THEN** the whole file is read again

#### Scenario: Several processes at once
- **WHEN** several processes write the digests at the same time
- **THEN** all of them give the same answer, and no partial file is left

### Requirement: A slow target does not keep the others without an answer
A caller SHALL ask about a target that timed out on its own after the others, for a day. An answer that was written whole before
the limit SHALL count. A target without an answer SHALL still not be resumed.

#### Scenario: The first one is slow
- **GIVEN** three stopped targets, the first of which uses up the limit
- **WHEN** the next pass asks about them
- **THEN** the other two get their answer and the first one waits

#### Scenario: Stopped after answering
- **GIVEN** a command that wrote its whole answer and is still filing the waiting targets when the limit passes
- **WHEN** the caller stops it
- **THEN** the caller uses the answer

### Requirement: What the app's closing stopped may resume without asking
With `app_close_grace_min` above 0, an expensive wake SHALL be granted, with its cost and the closing in the log, when the
session last ran within that many minutes before the app closed and has not run since the app came back. The closures are the
ones `app-relaunch` recorded with their end, and the start of the app that runs now. When the closing or the last run cannot be
established, or with the key at 0 (the default), it SHALL ask as before.

#### Scenario: In use when the app closed
- **GIVEN** the key at 30 and a session that ran a minute before the app closed
- **WHEN** a waker asks to resume it
- **THEN** it is granted, and the same question later waits

#### Scenario: Idle before the closing
- **GIVEN** the key at 30 and a session that last ran 31 minutes before the app closed
- **WHEN** a waker asks to resume it
- **THEN** it waits for approval

#### Scenario: Default
- **GIVEN** the shipped configuration with the piece on
- **WHEN** a waker asks to resume a session the closing stopped
- **THEN** it waits for approval

### Requirement: The app-closing grant keeps the other rules
It SHALL be granted once per closure, and a look SHALL NOT spend it. A refusal SHALL still refuse, an unknown cost SHALL still
ask, and the tokens granted SHALL count in the burst.

#### Scenario: Refused before
- **GIVEN** the key at 30 and a session in use when the app closed, whose wake was refused
- **WHEN** a waker asks to resume it
- **THEN** it is denied
