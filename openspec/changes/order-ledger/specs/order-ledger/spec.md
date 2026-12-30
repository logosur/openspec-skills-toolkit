# order-ledger

## ADDED Requirements

### Requirement: OL1 Every order of his is in the ledger
In a supervised project each message of the developer, typed, spoken on a call or written in the middle of a turn, SHALL be
in a ledger the program fills from the transcripts. It SHALL stay open until an acceptance is recorded, a commit or none: an
audit, an explanation or a cleaning is an order too. A message that only asks MAY be closed as answered, and one that only
says to go on belongs to the order before it.

#### Scenario: An order without a commit
- **GIVEN** an order to audit something, answered in the chat
- **WHEN** the ledger is listed
- **THEN** it is open until another agent accepts the answer against the order

#### Scenario: Said on a call
- **GIVEN** a message with the shape the app gives to a voice call
- **WHEN** the ledger is filled
- **THEN** it is there like a typed one

#### Scenario: What is not his
- **WHEN** a notice, a message of another session, a summary of the conversation or the text of a hook arrives
- **THEN** it is not an order of his

#### Scenario: An order closed as a question
- **GIVEN** a session that closes as answered a message that orders something
- **WHEN** the ledger is listed
- **THEN** it shows who closed it and with what reason, and the supervisor can open it again

#### Scenario: Nobody took it
- **GIVEN** an order that is open after the configured time with no piece, vote or acceptance
- **WHEN** the watcher of the supervision looks
- **THEN** it is raised as pending work

### Requirement: OL2 Half an order is not delivered
The clauses of an order SHALL be answered one by one. While one is open, not proven or not met, the order SHALL stay open
and SHALL be listed with what is left, although the rest is integrated.

#### Scenario: One of two pieces
- **GIVEN** a message with a fix and a feature, and only the fix accepted
- **WHEN** the ledger is listed
- **THEN** the order is open and names the feature

#### Scenario: He takes a clause back
- **GIVEN** an open clause
- **WHEN** the developer says that he no longer wants it, and the session quotes him
- **THEN** it is withdrawn with his words; the reason of an agent does not withdraw it

### Requirement: OL3 Saying that it is done without an acceptance is found
The ledger SHALL answer whether an order of a session was accepted between two moments, in a documented format that needs no
library of the supervision. The control of `quiet-automatic-turns` SHALL read it and count as a fault a text that tells the
developer that a piece is finished when it was not accepted. What cannot be read SHALL be «unknown», never «accepted».

#### Scenario: Told as finished
- **GIVEN** a session with an open order and none accepted
- **WHEN** it tells him that the piece is finished
- **THEN** the ledger answers «open», and the fault is counted

#### Scenario: Installed and not yet seen
- **GIVEN** a piece integrated with its real test pending
- **WHEN** it is told as finished
- **THEN** the ledger answers «observing»: what can be said is that it is installed and under observation

#### Scenario: The supervisor tells it
- **GIVEN** the order of another session of the project, accepted
- **WHEN** the supervisor says so
- **THEN** the ledger answers «accepted»

#### Scenario: A damaged ledger
- **WHEN** the file is missing, cannot be read or has another format
- **THEN** the answer is «unknown» and nothing fails

### Requirement: OL4 A pending real-use check keeps its order open
An item that can only be proven after the delivery SHALL be recorded as pending, with the reason why it cannot be proven
now, what has to be seen and a deadline no longer than the configured one. The piece MAY then be integrated and SHALL stay
«installed, under observation»: it is not archived, a supervision is not released over it, and every listing calls it open. The supervisor's own
pieces follow the same rule.

#### Scenario: Delivered and not yet seen in use
- **GIVEN** a piece accepted with one pending check
- **WHEN** its change is archived, or the supervisor releases the project
- **THEN** it is refused and names the check and its deadline

#### Scenario: A deadline is pushed away
- **GIVEN** a pending check
- **WHEN** a deadline beyond the limit is given, or none
- **THEN** the verdict is refused

### Requirement: OL5 A late check is raised until somebody proves it
A pending check past its deadline SHALL be raised by the watcher of the supervision, and SHALL be raised again until a new
acceptor proves it. Nobody SHALL be able to park it.

#### Scenario: The deadline passes
- **GIVEN** a pending check whose deadline has passed
- **WHEN** the pending checks are listed
- **THEN** it comes out as overdue, with the piece and what has to be seen, and it still does the next time

#### Scenario: Seen in use at last
- **GIVEN** a delivered piece with a pending check
- **WHEN** another acceptor proves it on the delivered commit
- **THEN** the piece closes; if it is not met, the piece stays open and is raised at once

#### Scenario: The project is paused
- **GIVEN** an overdue check in a paused project
- **WHEN** the pending checks are listed
- **THEN** it is still overdue; it wakes nobody until the project goes on

### Requirement: OL6 Proven here before it is announced elsewhere
A change of what the toolkit installs SHALL NOT be announced to the supervisors of other projects while its real test in this
one is pending. The sessions of this project SHALL get it at once. When the test is recorded as passed, the announcement
SHALL go out by itself.

#### Scenario: Another project while it is under observation
- **GIVEN** a change of the supervision texts, installed, with its real test pending
- **WHEN** the supervisor of another project is looked at
- **THEN** it is not told to load it again

#### Scenario: The test passes
- **GIVEN** the same change
- **WHEN** an acceptor proves it here
- **THEN** the others are told, and those that have not loaded it can be listed

#### Scenario: The test fails
- **WHEN** the acceptor finds it not met
- **THEN** nobody else is told, and the order is raised here

#### Scenario: Nobody recorded a test
- **GIVEN** a change installed from a commit without an acceptance
- **WHEN** another project is looked at
- **THEN** it is not told, and the reason is in the pending work of this one

### Requirement: OL7 Silence is raised
An acceptance that was asked for and got no verdict in the configured time SHALL be raised to the supervisor as pending
work, until it is answered or withdrawn with a reason. A withdrawn one SHALL accept nothing.

#### Scenario: The acceptor does not answer
- **GIVEN** a request without a verdict past its time
- **WHEN** the pending work of the project is listed
- **THEN** it comes out with the piece and how to launch another acceptor

### Requirement: OL8 What is not watched is said
The listing SHALL name the projects without supervision, the work made on another machine and what was integrated before the
installation as not watched. The supervisor SHALL be reminded to tell the developer once, and the ledger SHALL keep when it
was told.

#### Scenario: Told once
- **GIVEN** a list of projects without supervision that was told
- **WHEN** the listing is asked for again
- **THEN** it still shows them and does not ask to tell them again, until another project appears
