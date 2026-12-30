# order-ledger

## ADDED Requirements

### Requirement: OL1 Every order of his is in the ledger
In a supervised project each message of the developer, whatever way he gives it, SHALL be in a ledger the program fills from
the transcripts. It SHALL stay open until an acceptance is recorded, with a commit or without one: an audit, an explanation
or a cleaning is an order too (`independent-acceptance`, IA14). One that only asks MAY be closed as answered, which an
outside checker SHALL review by a deadline. One that only says to go on belongs to the order before it.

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
- **THEN** it shows who closed it and with what reason, as not reviewed; the next outside checker of the project gets it, and opens it again when it ordered something

#### Scenario: Nobody took it
- **GIVEN** an order that is open after the configured time with no piece, vote or acceptance
- **WHEN** the inventory of the supervision reads the ledger
- **THEN** it finds the order without a holder and with the date of its last fact, and raises it

#### Scenario: Answered in a dialog
- **GIVEN** a dialog where he chooses an option, or writes his own
- **WHEN** the ledger is filled
- **THEN** the question and his answer are one order; a dialog that was dismissed or denied is none

#### Scenario: Only an image
- **GIVEN** a message with an image and no text, or written in the middle of a turn
- **WHEN** the ledger is filled
- **THEN** it is an order like any other, and the private file says where the image is

#### Scenario: Nobody reviews an answer
- **GIVEN** an order closed as answered, whose review has not come by its deadline
- **WHEN** the ledger is read
- **THEN** it is an overdue check of that order, and the order is not closed

#### Scenario: Two supervisors in one repository
- **GIVEN** a repository with two subprojects, each with its supervisor
- **WHEN** each one lists its orders
- **THEN** it sees those of its subproject, and those of none are seen by both

#### Scenario: Two programs write at once
- **WHEN** two commands fill the ledger at the same moment, or one dies in the middle
- **THEN** no order is lost nor repeated, and the file is whole

#### Scenario: A copy of a conversation
- **GIVEN** a fork that carries the messages of its parent
- **WHEN** the ledger is filled
- **THEN** each message is one order, of the session where he wrote it, and not a repetition

#### Scenario: The filling stops
- **GIVEN** a transcript that cannot be read, or a ledger filled for the last time longer ago than its limit
- **WHEN** somebody reads it
- **THEN** what is missing is named and the answer is «unknown»: no open orders is never shown as good news

### Requirement: OL2 Half an order is not delivered
Each clause of an order SHALL be a stretch of his own words. A reader with no part in the piece SHALL cut it, before the
specification of a feature and at the acceptance of the rest, and the program SHALL check that the clauses, with what is
marked as context, cover the whole message. Each clause SHALL be answered on its own. While one is open, not proven or not
met, the order SHALL stay open, although the rest is integrated.

#### Scenario: One of two pieces
- **GIVEN** a message with a fix and a feature, and only the fix accepted
- **WHEN** the ledger is listed
- **THEN** the order is open and names the feature

#### Scenario: Something is left out of the cut
- **GIVEN** a cut that skips a sentence of the message, or that tells it in other words
- **WHEN** it is recorded
- **THEN** it is refused, and the text shows the stretch that is missing or that is not his

#### Scenario: An order marked as context
- **GIVEN** a stretch marked as context that asks for something
- **WHEN** the acceptor, or a critic, finds it
- **THEN** it becomes a clause and is open; nobody can turn a clause into context afterwards

#### Scenario: Dictated without a full stop
- **GIVEN** a long spoken message without punctuation
- **WHEN** it is cut
- **THEN** each thing it asks is one stretch, wherever it begins and ends, and the whole message is covered

#### Scenario: The author cuts it
- **GIVEN** a cut made by an agent that wrote part of the piece or by the one that launched the author
- **WHEN** it is recorded
- **THEN** it is refused

#### Scenario: Not cut yet
- **WHEN** the ledger is read before anybody cut the order
- **THEN** the whole message is one open clause

#### Scenario: A part voted by itself
- **GIVEN** a voted small fix that is one stretch of a message
- **WHEN** the ledger is read
- **THEN** that stretch is one clause and the rest of the message is another, open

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

#### Scenario: One accepted and another open
- **GIVEN** a session that worked on two orders, one accepted and one open
- **WHEN** it says that it is finished without saying which
- **THEN** the ledger answers «open» and names it

#### Scenario: The supervisor tells it
- **GIVEN** the order of another session of the project, accepted
- **WHEN** the supervisor says so
- **THEN** the ledger answers «accepted»

#### Scenario: A damaged ledger
- **WHEN** the file is missing, cannot be read or has another format
- **THEN** the answer is «unknown» and nothing fails

#### Scenario: What was accepted is what is told
- **GIVEN** an accepted order, with the sentences its acceptor wrote to tell it
- **WHEN** the session tells him something else as finished
- **THEN** a reader of the ledger can see that the text is not the accepted one, without reading his words nor the sentences

### Requirement: OL4 A pending real-use check keeps its order open
An item that can only be proven after the delivery SHALL be recorded as pending, with the reason why it cannot be proven
now, what has to be seen and a deadline no longer than the configured one. The piece MAY then be integrated and SHALL stay
«installed, under observation»: not archived, and open in every listing. A supervision SHALL be released over it only
forced, with the reason kept, as in `independent-acceptance` (IA8). The supervisor's own pieces follow the same rule.

#### Scenario: Delivered and not yet seen in use
- **GIVEN** a piece accepted with one pending check
- **WHEN** its change is archived, or the supervisor releases the project
- **THEN** it is refused and names the check and its deadline; a forced release goes ahead and leaves the check to the next supervision

#### Scenario: A deadline is pushed away
- **GIVEN** a pending check
- **WHEN** a deadline beyond the limit is given, or none
- **THEN** the verdict is refused

### Requirement: OL5 A late check is raised until somebody proves it
The ledger SHALL give each pending check with its deadline, and it SHALL stay there until a new acceptor proves it. The
inventory of the supervision SHALL raise it (`supervision-inventory`), and nothing here SHALL raise it a second time. It
SHALL NOT block the wait nor the turn of a supervisor, and nobody SHALL be able to take it out of the ledger.

#### Scenario: The deadline passes
- **GIVEN** a pending check whose deadline has passed
- **WHEN** the ledger is read
- **THEN** it comes out as overdue, with the piece and what has to be seen, and it still does the next time

#### Scenario: Seen in use at last
- **GIVEN** a delivered piece with a pending check
- **WHEN** another acceptor proves it on what is installed from the delivered commit
- **THEN** the piece closes; if it is not met, the order is open again

#### Scenario: The project is paused
- **GIVEN** an overdue check in a paused project
- **WHEN** the ledger is read
- **THEN** it is still overdue; it wakes nobody until the project goes on

#### Scenario: A supervisor with nothing else to do
- **GIVEN** a check that needs days of use
- **WHEN** the supervisor goes back to its wait
- **THEN** it is not refused

### Requirement: OL6 Proven here before it is announced elsewhere
While the real test of what was installed is pending in this project, supervisors of other projects SHALL NOT be told to
load it. The sessions of this project SHALL get it at once. When the test is recorded as passed, the announcement SHALL go
out by itself. A change of the rules or the configuration of the machine that is not part of that installation SHALL be
announced as always.

#### Scenario: Another project while it is under observation
- **GIVEN** a change of the supervision texts, installed, with its real test pending
- **WHEN** the supervisor of another project is looked at, by the time of the files or by their digest
- **THEN** it is not told to load it again

#### Scenario: It loaded the new text by itself
- **GIVEN** a supervisor of another project that started again during the observation
- **WHEN** the test passes
- **THEN** it is not told again what it already loaded

#### Scenario: A rule of the machine changes meanwhile
- **GIVEN** an installation under observation, and a rule changed by its owner afterwards
- **WHEN** another project is looked at
- **THEN** it is told

#### Scenario: The test passes
- **GIVEN** the same change
- **WHEN** an acceptor proves it here
- **THEN** the others are told, and those that have not loaded it can be listed

#### Scenario: The test fails, or nobody does it
- **WHEN** the acceptor finds it not met, or its deadline passes
- **THEN** nobody else is told, and the order is open and overdue here

### Requirement: OL7 Silence stays in sight
An acceptance that was asked for SHALL be in the ledger with the moment it was asked, until it has a verdict or is withdrawn
with a reason; the inventory raises it by that moment. A withdrawn one SHALL accept nothing.

#### Scenario: The acceptor does not answer
- **GIVEN** a request without a verdict past its time
- **WHEN** the ledger is read
- **THEN** it gives the piece, since when, and how to launch another acceptor

#### Scenario: Withdrawn
- **GIVEN** a request withdrawn by the session that made it
- **WHEN** the ledger is read
- **THEN** the order is open, with the reason of who withdrew it

### Requirement: OL8 What is not watched is said
The listing SHALL name the projects without supervision, the work made on another machine and what was integrated before the
installation as not watched. The supervisor SHALL be reminded to tell the developer once, and the ledger SHALL keep when it
was told.

#### Scenario: Told once
- **GIVEN** a list of projects without supervision that was told
- **WHEN** the listing is asked for again
- **THEN** it still shows them and does not ask to tell them again, until another project appears

### Requirement: OL9 An order he gives again is a failure
When an order says again what an earlier one said, the earlier one SHALL be open again, with the count of times, and the
next acceptance SHALL need the two critics. The voters SHALL recognise it (`feature-or-fix-by-vote`, RV9), and the acceptor
when there is no vote. The session that does the work SHALL NOT decide it.

#### Scenario: Said again after it was accepted
- **GIVEN** an accepted order, and weeks later a message of his that complains that it is not so
- **WHEN** most of its voters say that it is the same
- **THEN** the first one is open again, says «given twice», and its first acceptance stays in sight

#### Scenario: Without a vote
- **GIVEN** a complaint of his that changes no product by itself
- **WHEN** its acceptor gets the list of earlier orders and gives no answer about it
- **THEN** the verdict is refused until it says which one it repeats, or none

#### Scenario: Where is it registered
- **WHEN** somebody asks for an order by some of its words
- **THEN** the ledger answers where and when he said it, its state, who accepted it and with what evidence

#### Scenario: Said again before it was accepted
- **GIVEN** an order still open, or under observation, or closed as answered, that he says again
- **WHEN** the voters name it
- **THEN** the count of times goes up and it stays open, or opens; within the same hour it is a reminder and is not counted as a failure

#### Scenario: In another session, and the session denies it
- **GIVEN** an order repeated in a session that never saw the first one
- **WHEN** that session says that it is another thing
- **THEN** its word changes nothing: the voters decide

### Requirement: OL10 The last order stands
Each voter SHALL also say which of the earlier orders the new one replaces, and the majority decides
(`feature-or-fix-by-vote`, RV9); the acceptor when there is no vote. The earlier one SHALL be «replaced», with the order
that does it, in the clauses that change and not in the rest. An acceptance SHALL be refused while what it made is still in
force somewhere the piece covers.

#### Scenario: Both live together
- **GIVEN** a new order that changes a rule, and one text that still says the old one
- **WHEN** the acceptor looks for the old rule and finds it
- **THEN** the piece is rejected and names the place

#### Scenario: Only a part changes
- **GIVEN** an order with two clauses and a later one that changes the second
- **WHEN** the ledger is listed
- **THEN** the first clause is still required

#### Scenario: He goes back to the first
- **GIVEN** an order replaced by a second one
- **WHEN** he asks for the first again
- **THEN** the first is open, the second is replaced, and it is not counted as an order given twice

### Requirement: OL11 A new control starts in one project
Each control of the toolkit that asks for something new SHALL ask by its name whether it acts in this project. While it is
being proven it SHALL act only in the projects the configuration of the machine names for it, and elsewhere as before; when
its real test is recorded as passed, everywhere, without another edit. A piece that cannot be limited SHALL be named before
it is installed, and tried first in a home of its own.

#### Scenario: A project outside the list
- **GIVEN** the controls installed and proven nowhere yet
- **WHEN** a session of another project works, votes or integrates
- **THEN** nothing new is asked of it, and what was asked before still is

#### Scenario: A piece that cannot be limited
- **GIVEN** a text of a skill that every session reads
- **WHEN** the installation is prepared
- **THEN** it says that this piece acts everywhere from that moment, and which ones start in one project

#### Scenario: Proven
- **GIVEN** the real test recorded as passed by somebody who did not write it
- **WHEN** a session is opened in a project that is seldom used
- **THEN** the controls act there from its first turn

#### Scenario: It fails while it is being proven
- **WHEN** the real test is recorded as not met
- **THEN** no other project gets them, and the order is open here

#### Scenario: No list, or one that cannot be read
- **GIVEN** a new control and a machine without a list, or with a damaged one
- **WHEN** a session works
- **THEN** without a list it acts nowhere; with a damaged one it acts where it last did; both are said in the listing

#### Scenario: A later change that says nothing
- **GIVEN** a later change of the toolkit that adds a control and does not say if it can start in one project
- **WHEN** it is installed
- **THEN** the installation is refused and names the control

### Requirement: OL12 An order left halfway is seen
The ledger SHALL give for each order who has it, its last fact and when. Only these SHALL be facts: his message, a vote, a
request, a verdict, and a commit or a change of the product in the checkout of its piece that leaves it as it had never been.
That somebody says that it goes on SHALL NOT. The inventory raises it by that time.

#### Scenario: Voted and left
- **GIVEN** an order voted hours ago, with no file changed since
- **WHEN** the ledger is read
- **THEN** its last fact is the vote, with the session that had it

#### Scenario: The session says that it goes on
- **GIVEN** the same order, and a session that answers that it is at it, or that makes and undoes the same edit
- **WHEN** the ledger is read
- **THEN** the last fact has not changed

#### Scenario: Work of another order in the same checkout
- **GIVEN** two orders and one checkout, where only the piece of the second changes
- **WHEN** the ledger is read
- **THEN** the first keeps its last fact

#### Scenario: Its session no longer exists
- **GIVEN** an order whose session was archived before its acceptance
- **WHEN** the ledger is read
- **THEN** the order is open and nobody has it

#### Scenario: A wait that is legitimate
- **GIVEN** an order that waits for a run in the cloud or for somebody outside
- **WHEN** the wait is recorded with what it waits for and its end
- **THEN** the ledger gives that end; without an end it is no wait

### Requirement: OL13 What was delivered before is reviewed once
The orders of this project delivered before the installation SHALL be listed and reviewed once against their result by an
agent that took no part, as a task with an owner and a deadline. Work under way SHALL be exempt from the new steps only when
a fact with a date shows that it began before the installation.

#### Scenario: The first review
- **GIVEN** the controls installed and the earlier orders in the list
- **WHEN** nobody has reviewed them by the deadline
- **THEN** the task is raised with its owner, until each order is accepted or open again

#### Scenario: Said to be from before
- **GIVEN** a piece declared as begun before the installation, whose first file or commit is later
- **WHEN** it is looked at
- **THEN** it is not exempt

#### Scenario: Its author reviews it
- **GIVEN** an earlier order reviewed by an agent that worked on it
- **WHEN** the review is recorded
- **THEN** it is refused, as any acceptance would be

#### Scenario: One was never met
- **GIVEN** an earlier order that the review finds not met
- **WHEN** it is recorded
- **THEN** it is open like a new one, with its first date

### Requirement: OL14 A standing order holds everywhere
An order SHALL have a reach: once or always, this project or all. The acceptor SHALL say it with his words, and when they do
not say it, «always» for how to work and «once» for a piece. One that is for always SHALL be accepted only when something
carries it to every new session it reaches, a rule or a control, and the ledger names it. The voters of any project SHALL
see the standing orders that reach it.

#### Scenario: For always, and only done once
- **GIVEN** an order about how to work, and a piece that obeyed it once
- **WHEN** the acceptor finds no rule nor control that carries it
- **THEN** it is not met

#### Scenario: Said again in another project
- **GIVEN** a standing order for all projects, accepted
- **WHEN** he says the same in another project
- **THEN** its voters see it, name it, and it is open again where it was first given
