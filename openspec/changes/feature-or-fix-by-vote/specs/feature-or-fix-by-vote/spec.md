# feature-or-fix-by-vote

## ADDED Requirements

### Requirement: RV1 A vote comes before the product
In a supervised project no change to a product file SHALL pass until the order it answers to has a decided vote, or the
developer said the role. Reading, testing, launching agents and writing under `openspec/changes/` SHALL be asked nothing.
Calling a piece a feature SHALL need no vote, because it asks for more. An error of the control SHALL let the edit pass, be
noted as not looked at, and be looked at in the integration, that refuses.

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

#### Scenario: A detail of the piece in hand
- **GIVEN** a voted small fix, and a message that corrects how it looks
- **WHEN** the voters say that it belongs to that piece
- **THEN** the piece goes on with its role and its count; in a feature the session says it itself, and the new text enters the specification

#### Scenario: Only a question
- **GIVEN** a message that asks something in the middle of a piece
- **WHEN** it is answered and closed as such in the ledger (`order-ledger`, OL1)
- **THEN** no vote is asked for and the piece goes on

#### Scenario: While a feature is not finished
- **GIVEN** a feature in hand, or a supervisor at work
- **WHEN** another order arrives
- **THEN** it waits for its role like in any other session

### Requirement: RV2 The program collects the order
The text to vote SHALL be the messages that wait for a role, taken by the program from the transcript of the session, with
the message of the agent they answer when they answer one, marked as the agent's. A quote SHALL mark one piece in the
message; the whole message SHALL be shown. An answer to a dialog is a message, with its question. A task of an agent SHALL
be voted with the messages that wait in sight; when the voters say that it answers one of them, it is no task. The text
SHALL be kept outside every repository, readable only by its user.

#### Scenario: Half an order is quoted
- **GIVEN** a message with a small fix and a new feature
- **WHEN** the vote is opened with a quote of the fix
- **THEN** the voters read the whole message with the fix marked, and the feature is listed as not voted

#### Scenario: Words that were never written
- **WHEN** a quote is in no message of the session
- **THEN** the vote is not opened as an order

#### Scenario: A yes to a proposal
- **GIVEN** a small fix voted, and a message of the agent that ends by asking whether to add a report
- **WHEN** the developer answers only yes
- **THEN** it is a new order, and the voters read the question too

#### Scenario: An order with an image
- **WHEN** the message has an attachment
- **THEN** the brief says so, and that who cannot judge without it votes feature

#### Scenario: A task while an order waits
- **GIVEN** a message of the developer that waits for a role
- **WHEN** the vote is opened as a task that is the same work in other words
- **THEN** most voters say so and it is refused as a task; one that has nothing to do with the message is voted

#### Scenario: Only the text of an agent
- **GIVEN** a session that got its work in the words of another agent
- **WHEN** the vote is opened
- **THEN** the program looks for the message of his behind it and the voters read that one; if there is none, the brief and the record say that no order of his was found

#### Scenario: Said on a call
- **GIVEN** an order spoken on a voice call
- **WHEN** the vote is opened
- **THEN** the voters read it, with the note that speech recognition wrote it down

### Requirement: RV3 The voters are real, several and apart
The number of voters, three, four or five, SHALL be fixed when the vote is opened. The first ones launched decide by
majority; a tie is a feature; more than those are named and ignored. Each one has three minutes from its launch. A vote SHALL count only from an agent launched in
the session that opened it, whose first message is exactly the brief of the program, that inherited no conversation, got no
other message and changed no product file. One that does not count, or is late, SHALL be named and replaced once.

#### Scenario: Votes typed by the session
- **GIVEN** a session that writes three votes in its own text or in a file
- **WHEN** they are counted
- **THEN** there are none

#### Scenario: Too few, too many
- **GIVEN** a vote of three
- **WHEN** two have ended, or seven were launched
- **THEN** the first is not decided; in the second the first three launched decide and the rest are named

#### Scenario: Counted at a good moment
- **GIVEN** a vote of five where three have ended, all for a small fix
- **WHEN** they are counted
- **THEN** nothing is decided until the five have ended or run out of time

#### Scenario: More votes after a bad result
- **GIVEN** a vote of three, two of them for a feature
- **WHEN** two more agents vote small fix
- **THEN** it is a feature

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

#### Scenario: Two against two
- **GIVEN** a vote of four
- **WHEN** two say feature and two small fix
- **THEN** it is a feature

#### Scenario: Two or six voters
- **WHEN** a vote is opened with fewer than three voters or more than five
- **THEN** it is refused

#### Scenario: A voter that hangs
- **GIVEN** a vote of three with two votes and an agent that is silent for three minutes
- **WHEN** the votes are counted
- **THEN** it is named as late and another is asked for; if that one is late too, the work goes on as a feature marked «not decided»

#### Scenario: The machine failed, not the voters
- **GIVEN** a piece «not decided» because of a usage limit, a restart or late agents
- **WHEN** agents answer again
- **THEN** it can be voted once more, and that result stands; one that was decided cannot

#### Scenario: A voter that looks at the code
- **GIVEN** a voter that read or searched a file of the project
- **WHEN** the votes are counted
- **THEN** it does not count, and the reason is shown

### Requirement: RV4 One order, one vote
A piece SHALL be voted once: the same quote of the same message, whoever asks. The same words in another message SHALL be
another order. A checkout SHALL have one vote as a task at a time, whatever its words. Only the growth of the work (RV6) or
a vote that was not decided (RV3) SHALL open a second one. The record SHALL keep the text, the checkout, the branch, each voter, its vote, its reason and the
result.

#### Scenario: Vote again until it fits
- **GIVEN** an order decided as a feature
- **WHEN** the session, or another one that quotes the same message, opens a vote for it, or for a longer or shorter quote of
  the same piece
- **THEN** it is refused and shows the result there is

#### Scenario: The same words months later
- **GIVEN** an order voted as a small fix
- **WHEN** the developer writes the same words again
- **THEN** it is voted again

#### Scenario: A task written in other words
- **GIVEN** a task voted as a feature for a worktree
- **WHEN** it is opened again there with a word changed
- **THEN** it is refused

#### Scenario: The votes disappear or change
- **GIVEN** a record edited by hand, or voters whose transcripts are gone
- **WHEN** the role is asked for
- **THEN** an edited record counts for nothing, as if it had not been voted; a decided one whose transcripts were cleaned later still stands

#### Scenario: What the record shows
- **GIVEN** a decided vote
- **WHEN** it is listed
- **THEN** it shows each voter with its vote and its reason, those that did not count, and the result

### Requirement: RV5 The same rule for the supervisor
Work a supervisor does or gives to a helper SHALL be voted in its session, for each checkout. The brief of a session it
opens, or of a run without a conversation, SHALL carry the number of the vote and the voted text to the letter; without
them the work SHALL be held, or refused at the integration, until it is voted. A supervisor SHALL NOT turn a feature into a
small fix by itself.

#### Scenario: A helper of the supervisor on a small fix
- **GIVEN** an order of the supervisor decided as a small fix for a worktree
- **WHEN** its subagent writes a source file there
- **THEN** it passes without steps, and it is held in any other worktree

#### Scenario: A brief that only says support
- **GIVEN** a session opened with a brief that says support and carries no vote
- **WHEN** it writes a source file
- **THEN** it is held until the order is voted

#### Scenario: A borrowed vote
- **GIVEN** a brief that carries the number of a vote and not its text
- **WHEN** the session writes a source file
- **THEN** it is held and the text says that the vote is of another order

#### Scenario: A small fix made by a run
- **GIVEN** a brief voted as a small fix for a branch before the run was queued
- **WHEN** the branch is integrated
- **THEN** the vote is found by its branch and no step is asked

#### Scenario: More work after the voted text
- **GIVEN** a brief with the number of a vote, its text and another paragraph with other work
- **WHEN** the session writes a source file
- **THEN** it is held: the brief has to be the voted text, and after it only a part marked as context

#### Scenario: Context for the work
- **GIVEN** a brief with the voted text and a part marked as context, with paths and what was ruled out
- **WHEN** the session writes a source file
- **THEN** it passes, and the acceptor reads that part and says whether it carried other work

#### Scenario: One piece in two worktrees
- **GIVEN** a small fix voted in one worktree
- **WHEN** the session that opened the vote extends it to another one
- **THEN** the work passes in both and its size is added up; another session cannot extend it

### Requirement: RV6 A small fix that grows is a question again
A small fix SHALL be open again when its product files pass five, or their changed lines two hundred. When it creates an
OpenSpec change it SHALL be a feature, without another vote. Tests and documents for people SHALL NOT count; instructions for agents SHALL. The count SHALL start where
the work began and add every checkout of the vote, committed or not. The next change to the product SHALL be held until a
new vote, whose brief says what has grown. The limits SHALL be configurable.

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
- **THEN** it passes until it doubles what it had at that vote; then it is a feature, and there is no third vote

#### Scenario: Split between worktrees
- **GIVEN** a small fix with three files changed in each of two worktrees
- **WHEN** it writes another
- **THEN** it is held

#### Scenario: On a branch named like a feature
- **GIVEN** an order voted as a small fix and a branch `feature/x` without a change of its own
- **WHEN** it writes the product
- **THEN** it passes: the vote decides over the name, and a new OpenSpec change over the vote

### Requirement: RV7 The developer's word wins
Words of the developer, typed or spoken on a call, that state the role of the work SHALL decide without a vote, and against one. Words that only
contain the name of a role, or that deny it, SHALL NOT. A step of the flow that the developer typed as a command SHALL count
as saying feature. Words quoted by an agent that he never said SHALL count for nothing.

#### Scenario: The developer says that it is small
- **GIVEN** a vote for feature
- **WHEN** the developer types in the session that it is a small fix, and the session quotes it
- **THEN** it goes on without steps, and the record keeps both

#### Scenario: He says that it is a feature
- **GIVEN** a vote for a small fix
- **WHEN** he says that it is a new feature, typed or on a call
- **THEN** it owes the steps from that moment

#### Scenario: He said it and left
- **GIVEN** his words on the role, and hours without him
- **WHEN** the session quotes them for the piece of that message
- **THEN** they count: they do not expire, and they cover no later order

#### Scenario: A word that is not about the role
- **GIVEN** an order to repair the support form
- **WHEN** the session quotes it to be support
- **THEN** it is refused; so is «this is not support»

### Requirement: RV8 A small fix goes direct
The vote SHALL read only the order, not the code, and SHALL take minutes. A result of small fix SHALL take away the steps
and the figures, and SHALL NOT hold the commit nor the integration. It SHALL NOT take away the failing test first when
behaviour changes, nor the check by another agent (`independent-acceptance`, IA7): without them it is not done. One that came
back rejected, or that he had to ask for again, SHALL be checked before it is integrated.

#### Scenario: From the order to the branch
- **GIVEN** an order voted as a small fix
- **WHEN** it is written, committed and integrated
- **THEN** nothing holds it, and its order stays open until the check

#### Scenario: A fix without its failing test
- **GIVEN** a small fix that changes behaviour, integrated without a red run recorded before its code
- **WHEN** its outside check looks at it
- **THEN** it is not accepted, its order stays open, and what is missing is named

#### Scenario: Only a text or a value
- **GIVEN** a small fix that its voters say changes no behaviour (RV9)
- **WHEN** its outside check looks at it and finds the same
- **THEN** no test is asked for; if it finds that behaviour changed, the test is asked for

### Requirement: RV9 The voters say if behaviour changes and what is repeated
Each voter SHALL also say whether the piece changes behaviour, and which of the earlier orders in its brief it repeats, if
any. The brief SHALL carry the open orders of the project and those closed not long ago. The majority SHALL decide; a tie
on behaviour is yes. What the author says on either SHALL NOT count.

#### Scenario: The author says that nothing changes
- **GIVEN** a small fix that two of three voters say changes behaviour
- **WHEN** the author declares that it does not
- **THEN** its failing test is still asked for

#### Scenario: He said it already
- **GIVEN** an order closed last week and a new message that asks for the same in other words
- **WHEN** two of three voters name it
- **THEN** the earlier one is open again (`order-ledger`, OL9)

#### Scenario: Each names another one
- **GIVEN** three voters that name three different orders, or a number that is not in the list
- **WHEN** the votes are counted
- **THEN** nothing is repeated, and what each one said is in the record

### Requirement: RV10 The pieces of one message add up
The voters SHALL also say what the rest of the message orders, and that rest SHALL stay open in the ledger. The small fixes
that come from one message, or from tasks in one checkout for one order, SHALL share one count of size (RV6). Work of the
rest done under the vote of a small fix SHALL make its outside check reject it.

#### Scenario: A feature cut into small fixes
- **GIVEN** a message with one feature, voted as three quotes that are three small fixes
- **WHEN** together they pass five files or two hundred lines
- **THEN** the next change is held, and the new vote reads the whole message and what was already done

#### Scenario: The rest, slipped in
- **GIVEN** a message with a fix and a feature, and only the fix voted
- **WHEN** the branch of the fix also brings a part of the feature
- **THEN** its acceptor rejects it, and the feature is still open

### Requirement: RV11 What a feature and a small fix are is written
The brief SHALL carry these definitions. Small fix: it makes something that already exists do what it was meant to do, or
changes a text, a style or a value, and nobody has to learn, decide or obey anything new. Feature: it adds or changes what
the product or its agents can do, must do or are told to do, a rule, a control, a command, a screen or a format, whatever
its size. In doubt, feature. A change of these words SHALL be a feature.

#### Scenario: One line that is a new rule
- **GIVEN** an order to add one sentence that every agent has to obey
- **WHEN** it is voted
- **THEN** the definition makes it a feature

#### Scenario: A repair that is long to explain
- **GIVEN** a long message about a button that stopped working
- **WHEN** it is voted
- **THEN** the definition makes it a small fix

### Requirement: RV12 It starts where it is being proven
This control SHALL act only where `order-ledger` (OL11) says that it does. A piece SHALL be exempt from its vote only when a
fact with a date shows that it began before the control acted there. In a reserve episode, where no agent can be launched, a
run SHALL be queued only with a vote decided before, and any other piece SHALL wait or go as a feature.

#### Scenario: A support session on the day it starts
- **GIVEN** a session at work without a vote when the control begins to act
- **WHEN** it goes on with the piece it had, whose first commit is older
- **THEN** it passes; its next order is voted

#### Scenario: Without the other changes installed
- **GIVEN** a machine without the ledger or the acceptance
- **WHEN** a vote is held
- **THEN** it decides feature or small fix, and the record says that repetitions and the outside check were not looked at
