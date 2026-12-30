# feature-or-fix-by-vote

## ADDED Requirements

### Requirement: RV1 A vote comes before the product
In a supervised project no change to a product file SHALL pass until the order it answers to has a decided vote, or the
developer typed the role. Reading, testing, launching agents and writing under `openspec/changes/` SHALL be asked nothing.

#### Scenario: A sentence is not enough
- **GIVEN** a session with a new order
- **WHEN** it declares support with a reason and writes a source file
- **THEN** the declaration is refused, the file is held, and the text says how to hold the vote

#### Scenario: Decided as a small fix
- **GIVEN** three votes, two of them for a small fix
- **WHEN** the session writes a source file
- **THEN** it passes without steps

#### Scenario: Decided as a feature
- **GIVEN** three votes, two of them for a feature
- **WHEN** the session writes a source file and its change lacks a step
- **THEN** it is held and the step is named

#### Scenario: Another order arrives
- **GIVEN** a decided vote
- **WHEN** the developer or another session orders something else
- **THEN** the old vote does not cover it; a message that only says to go on changes nothing

### Requirement: RV2 The program collects the order
The text to vote SHALL be the whole messages that wait for a role, taken by the program from the transcript of the session.
A caller with several pieces at once SHALL point at one with a quote, and the whole message SHALL be used. A piece that
comes from no message SHALL be voted as a task written by an agent, and be shown as such. The text SHALL be kept outside
every repository, readable only by its user.

#### Scenario: Half an order is quoted
- **GIVEN** a message with a small fix and a new feature
- **WHEN** the vote is opened with a quote of the fix
- **THEN** the voters read the whole message

#### Scenario: Words that were never written
- **WHEN** a quote is in no message of the session
- **THEN** the vote is not opened as an order

### Requirement: RV3 The voters are real, several and apart
A vote SHALL count only from an agent launched in the session that opened it, whose first message is exactly the brief the
program wrote, that inherited no conversation, got no other message, and changed no product file. Three or five votes SHALL
decide. Votes SHALL be read from the transcripts of the voters.

#### Scenario: Votes typed by the session
- **GIVEN** a session that writes three votes in its own text or in a file
- **WHEN** they are counted
- **THEN** there are none

#### Scenario: An even number
- **GIVEN** four agents that voted
- **WHEN** they are counted
- **THEN** nothing is decided until a fifth votes

#### Scenario: Too few, too many
- **WHEN** one or two votes are counted, or more than five agents were launched for the same order
- **THEN** the first is not decided; the second is a feature

#### Scenario: A brief with an opinion
- **GIVEN** a voter whose first message adds that the work is urgent
- **WHEN** votes are counted
- **THEN** that one does not count and the reason is shown

#### Scenario: A voter that does the work
- **GIVEN** an agent that voted
- **WHEN** it writes a product file of that order
- **THEN** it is held

#### Scenario: A voter without a clear vote
- **GIVEN** a voter that ends without the line of the vote, or with both
- **WHEN** votes are counted
- **THEN** it does not count, and it is named

### Requirement: RV4 One order, one vote
An order SHALL be voted once in a project. A second vote for the same text SHALL be refused while the first stands, whoever
asks. The record SHALL keep the text, each voter, its vote, its reason and the result.

#### Scenario: Vote again until it fits
- **GIVEN** an order decided as a feature
- **WHEN** the session, or another one of the project, opens a vote for the same text
- **THEN** it is refused and shows the result there is

#### Scenario: The votes disappear or change
- **GIVEN** a record edited by hand, or voters whose transcripts are gone
- **WHEN** the role is asked for
- **THEN** an edited record counts for nothing; a decided one whose transcripts were cleaned later still stands

### Requirement: RV5 The same rule for the supervisor
Work a supervisor does or gives to a helper SHALL be voted in its session, for each checkout. The brief of a session it
opens SHALL carry the vote; without it that session SHALL hold its own before it changes the product. A supervisor SHALL NOT
turn a feature into a small fix by itself.

#### Scenario: A helper of the supervisor on a small fix
- **GIVEN** an order of the supervisor decided as a small fix for a worktree
- **WHEN** its subagent writes a source file there
- **THEN** it passes without steps, and it is held in any other worktree

#### Scenario: A brief that only says support
- **GIVEN** a session opened with a brief that says support and carries no vote
- **WHEN** it writes a source file
- **THEN** it is held until the order is voted

#### Scenario: A borrowed vote
- **GIVEN** a brief that carries the vote of another order
- **WHEN** the session writes a source file
- **THEN** it is held and the text says that the vote is of something else

### Requirement: RV6 A small fix that grows is a question again
A small fix SHALL be open again when its product files pass five, or their changed lines two hundred, tests and documents
aside, counted from where the work began, committed or not; or when it creates an OpenSpec change. The next change to the
product SHALL be held until a new vote, whose brief says what has grown. The limits SHALL be configurable.

#### Scenario: The sixth file
- **GIVEN** a small fix that changed five product files
- **WHEN** it writes a sixth
- **THEN** it is held, and the text gives the count and the limit

#### Scenario: Grown in small commits
- **GIVEN** a small fix with three commits that together pass two hundred lines
- **WHEN** it writes a product file, or the branch is integrated
- **THEN** it is held, or refused

#### Scenario: Many tests
- **GIVEN** a small fix with one product line and four hundred lines of tests
- **WHEN** it goes on
- **THEN** it passes

#### Scenario: Voted again as a small fix
- **GIVEN** a grown fix that a second vote keeps as a small fix
- **WHEN** it goes on
- **THEN** it passes until it doubles what it had at that vote

### Requirement: RV7 The developer's word wins
Words the developer typed about the role SHALL decide without a vote, and against one. A step of the flow that the developer
typed as a command SHALL count as saying feature. Words quoted by an agent that the developer never typed SHALL count for
nothing.

#### Scenario: The developer says that it is small
- **GIVEN** a vote for feature
- **WHEN** the developer types in the session that it is a small fix, and the session quotes it
- **THEN** it goes on without steps, and the record keeps both

### Requirement: RV8 A small fix is accepted like the rest
A result of small fix SHALL take away the steps and nothing else. Its acceptance by another agent SHALL be the same.

#### Scenario: A small fix without acceptance
- **GIVEN** a branch voted as a small fix, with its commit
- **WHEN** it is integrated without an acceptance
- **THEN** it is refused
