# order-ledger

## ADDED Requirements

### Requirement: OL1 Every order of his is in the ledger
In a supervised project each message of the developer, whatever way he gives it, SHALL be in a ledger the program fills
from the transcripts, with his whole words. It SHALL stay open until an acceptance is recorded, with a commit or without
one: an audit is an order too (`independent-acceptance`, IA14). One that only asks MAY be closed as answered, as OL21
says. One that only says to go on, thanks or closes the session asks for nothing new; a complaint belongs to the order it
speaks of.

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
- **GIVEN** a session that says that a message that orders something was only a question, and that it is answered
- **WHEN** the ledger is listed, a claim is asked, or that session is going to be closed
- **THEN** the order is open in the three as if nothing had been said; the listing shows who proposed it and why, and that reason is in no brief of a reader

#### Scenario: Nobody took it
- **GIVEN** an order that is open after the configured time with no piece, vote or acceptance
- **WHEN** the supervisor of its scope waits, on guard or not
- **THEN** its wait ends with a signal that names the order, that nobody has it and the date of its last fact

#### Scenario: Answered in a dialog
- **GIVEN** a dialog where he chooses an option, or writes his own
- **WHEN** the ledger is filled
- **THEN** the question and his answer are one order; a dialog that was dismissed or denied is none

#### Scenario: Only an image
- **GIVEN** a message with an image and no text, or written in the middle of a turn
- **WHEN** the ledger is filled
- **THEN** it is an order like any other, and the private file says where the image is

#### Scenario: Nobody reviews an answer
- **GIVEN** an order that a session, or one reader, says is answered, and no second reading has said it by the deadline
- **WHEN** the ledger is read after that deadline
- **THEN** it is an overdue check of that order, raised by its name, and the order is not closed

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

#### Scenario: A flow step with the order behind it
- **GIVEN** a command that starts a skill and carries a text
- **WHEN** the ledger is filled
- **THEN** that text is an order; a command of the application, answered by the application itself, is none

#### Scenario: A turn of two hours
- **GIVEN** a supervisor that works for two hours without waiting, while he writes in another session
- **WHEN** the ledger is read in the middle
- **THEN** it has that message, and it is not «unknown» because of the length of the turn

#### Scenario: Characters that cannot be written as they are
- **GIVEN** three messages in one filling, the second with half of a character of two parts
- **WHEN** the ledger is filled, and filled again
- **THEN** the three are there with their whole text, and the half character is given back as it came

#### Scenario: He writes the mark that the host uses
- **GIVEN** a message that speaks of the reminder mark of the host, in the middle, at the beginning, or opened and never closed
- **WHEN** the ledger is filled
- **THEN** it is an order with every word of his; only a whole block that the host put before or after his text is left out

#### Scenario: The same words in two sessions
- **GIVEN** the same text in two sessions in the same second, neither a copy of the other, or two texts that differ in one sign
- **WHEN** the ledger is filled
- **THEN** there are two orders, and each session has its own

#### Scenario: The clock goes back
- **GIVEN** two messages in one session, the second with an earlier hour than the first
- **WHEN** they are listed, and the second takes the first back
- **THEN** the order of arrival in the transcript counts and not the hour: the first is listed first, and the second is later than it

### Requirement: OL2 Half an order is not delivered
Each clause of an order SHALL be a stretch of his own words that asks for one thing. A reading of the program (OL29) SHALL
cut it when it gives its place (OL15), before the specification or the acceptance at the latest; the program SHALL check
that clauses and context cover the whole message. The acceptor SHALL say of each clause that it asks for one thing, or
divide it. While one is open, the order SHALL stay open. One is taken back only by later words of his, that a reading
names (OL21).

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
- **GIVEN** a cut that a session, or an agent of it, gives by a command or through the library
- **WHEN** it is recorded
- **THEN** it is refused: only the call of the program gives one

#### Scenario: Not cut yet
- **WHEN** the ledger is read before anybody cut the order
- **THEN** the whole message is one open clause

#### Scenario: A part voted by itself
- **GIVEN** a voted small fix that is one stretch of a message
- **WHEN** the ledger is read
- **THEN** that stretch is one clause and the rest of the message is another, open

#### Scenario: He takes a clause back
- **GIVEN** an open clause
- **WHEN** the developer says that he no longer wants it, and the reader of that message names it with those words
- **THEN** it is withdrawn with his words, and counts as open in a claim and in a release until a second reading of both messages says the same; neither the reason of an agent nor a quotation made by the session withdraws it

#### Scenario: The whole message as one clause
- **GIVEN** a message that asks for three things, cut as one stretch
- **WHEN** the acceptor, a critic, or who compares the specification with the order, reads it
- **THEN** it is divided in three, all open, whatever the one was; a verdict that does not say «one thing» of each clause is refused

#### Scenario: Words that do not take it back
- **GIVEN** a withdrawal whose words are not in the message that is being read, or are of a message before the order, of the question of a dialog, or of talk that was not delivered
- **WHEN** the reader records it
- **THEN** it is refused, and the clause is open

#### Scenario: A yes about another thing
- **GIVEN** a withdrawal that quotes a later message of his, about something else
- **WHEN** the second reading gets both messages, without being told what the first said
- **THEN** the clause is open again; until then, by the deadline of an answer, it counts as open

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
The ledger SHALL give each pending check with its deadline, and it SHALL stay there until a new acceptor proves it. When it is
late, the ledger SHALL raise it to the supervisor of its scope, in any wait, and again after the configured time. It SHALL NOT
block the wait nor the turn of a supervisor, and nobody SHALL be able to take it out. When `supervision-inventory` reads the
orders, it raises them and the ledger stops: never both.

#### Scenario: The deadline passes
- **GIVEN** a pending check whose deadline has passed
- **WHEN** the supervisor waits
- **THEN** the wait ends once with the piece, what has to be seen and since when, and again while it lasts, each time the period passes

#### Scenario: Late while the supervisor works
- **GIVEN** a check that became late in the middle of a turn, or before the wait began
- **WHEN** the next wait begins
- **THEN** it is raised at once

#### Scenario: Seen in use at last
- **GIVEN** a delivered piece with a pending check
- **WHEN** another acceptor proves it on what is installed from the delivered commit
- **THEN** the piece closes; if it is not met, the order is open again

#### Scenario: The project is paused
- **GIVEN** an overdue check in a paused project
- **WHEN** the ledger is read
- **THEN** it is still overdue; it wakes nobody until the project goes on

#### Scenario: A supervisor with nothing else to do
- **GIVEN** only a check that needs days of use is left, late or not
- **WHEN** the supervisor goes on guard, or back to its wait, after the signal
- **THEN** it is not refused, the signal reaches it on guard too, and the same one does not come again until its period

#### Scenario: The inventory takes over
- **GIVEN** the configuration says that the inventory raises the orders
- **WHEN** a check is late
- **THEN** the ledger still gives it and raises nothing

#### Scenario: Nobody waits
- **GIVEN** late orders in a project whose supervisor is gone
- **WHEN** any session of the project gets a message of his, or somebody lists the orders
- **THEN** the text says how many are late, and that nobody watches them

### Requirement: OL6 Proven here before it is announced elsewhere
While the real test of what was installed is pending in this project, a supervisor of another project that loaded the last
proven version SHALL NOT be told to load it; one that owes an earlier one SHALL be told as always. This project SHALL get
it at once. The installer SHALL write what is under observation, with the check and the project that prove it, or refuse.
When it passes, the announcement SHALL go out by itself. A rule of the machine that is not part of it SHALL be announced
as always.

#### Scenario: Another project while it is under observation
- **GIVEN** a change of the supervision texts, installed, with its real test pending
- **WHEN** the supervisor of another project that loaded the last proven version is looked at, by the time of the files or by their digest
- **THEN** it is not told to load it again

#### Scenario: It loaded the new text by itself
- **GIVEN** a supervisor of another project that started again during the observation
- **WHEN** the test passes
- **THEN** it is not told again what it already loaded

#### Scenario: It never loaded it, or is two versions behind
- **GIVEN** an installation under observation, and a supervisor of another project that never loaded the skill, or whose last load is older than the last proven version
- **WHEN** it is looked at
- **THEN** it is told, as without an observation

#### Scenario: A rule of the machine changes meanwhile
- **GIVEN** an installation under observation, and a rule changed by its owner afterwards
- **WHEN** another project is looked at
- **THEN** it is told

#### Scenario: Installed without a check
- **GIVEN** an installation that changes a text that the reload covers, in a machine with supervised projects
- **WHEN** it names no order and no check that proves it
- **THEN** nothing is installed, and the text says how to name it

#### Scenario: No project proves it
- **GIVEN** an installation that names a check, in a machine whose list of projects is empty
- **WHEN** it is asked for
- **THEN** nothing is installed, and the text says how to name the project; a record with no project never leaves the proving one without the news

#### Scenario: Two in a row
- **GIVEN** an installation under observation
- **WHEN** another one is made
- **THEN** both are one observation, and nobody else is told until the checks of the two have passed

#### Scenario: Back to what was proven
- **GIVEN** an installation under observation that is undone, so that the installed text is the last proven one
- **WHEN** it is installed
- **THEN** no check is asked for, the observation ends and nobody is told

#### Scenario: The test passes
- **GIVEN** the same change
- **WHEN** an acceptor proves it here
- **THEN** the others are told, and those that have not loaded it can be listed

#### Scenario: The test fails, or nobody does it
- **WHEN** the acceptor finds it not met, or its deadline passes
- **THEN** nobody else is told, and the order is open and overdue here

### Requirement: OL7 Silence stays in sight
An acceptance that was asked for SHALL be in the ledger with the moment it was asked, until it has a verdict or is withdrawn
with a reason, and SHALL be raised like a late check when its time passes (OL5). A withdrawn one SHALL accept nothing.

#### Scenario: The acceptor does not answer
- **GIVEN** a request without a verdict past its time
- **WHEN** the supervisor waits, or the ledger is read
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

#### Scenario: Both can be true
- **GIVEN** a new order that says nothing of an earlier one, and voters that call the earlier one replaced
- **WHEN** they give no stretch of each message that cannot be true together
- **THEN** nothing is replaced, and both are open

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
- **THEN** the controls act there from its first turn, also when the list names other projects or is gone

#### Scenario: It fails while it is being proven
- **WHEN** the real test is recorded as not met
- **THEN** no other project gets them, and the order is open here

#### Scenario: No list, or one that cannot be read
- **GIVEN** a new control and a machine without a list, or with a damaged one
- **WHEN** a session works
- **THEN** one that is not proven acts nowhere without a list, and where it last did with a damaged one; both are said in the listing

#### Scenario: A new refusal inside an old piece
- **GIVEN** a later change that makes an installed gate return a new reason to refuse, through the exit it already had, with a name nobody declared or with the name of an old control, and declares nothing
- **WHEN** it is installed, or the gate runs
- **THEN** the installation is refused and names the file; and a refusal without a declared name holds nobody, and is in the listing

#### Scenario: A new file that refuses by itself
- **GIVEN** a new hook that writes its own refusal, and says nothing
- **WHEN** it is tested or installed
- **THEN** it is refused, with the name of the file

#### Scenario: The declared names cannot be read
- **GIVEN** a machine where the file with the names is missing or damaged, and so is the one before
- **WHEN** a gate that existed has to refuse
- **THEN** it refuses as always, and the listing says that the names cannot be read

#### Scenario: The declared names are there and are fewer
- **GIVEN** a file of names that can be read and is empty, or lacks a control that existed before this change
- **WHEN** one of those controls has to refuse
- **THEN** it refuses as always, and the listing says which names are missing

#### Scenario: A later change that says nothing
- **GIVEN** a later change of the toolkit that adds a control and does not say if it can start in one project
- **WHEN** it is installed
- **THEN** the installation is refused and names the control

### Requirement: OL12 An order left halfway is seen
The ledger SHALL give for each order who has it, its last fact and when. Only these SHALL be facts: his message, a vote, a
request, a verdict, and a commit or a change of the product in the checkout of its piece that leaves it as it had never been.
That somebody says that it goes on SHALL NOT. Past the configured time it is raised like a late check (OL5).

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
- **THEN** the ledger gives that end, no later than the longest one allowed, and raises nothing until then; without an end it is no wait

#### Scenario: Another session takes it
- **GIVEN** a request that its session left, or whose session no longer exists
- **WHEN** another one names it as what its piece is for
- **THEN** it is of that one, its place does not change, and it is no longer raised as nobody's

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
not say it, «always» for how to work, «once» for a piece, and this project. One that is for always SHALL be accepted only when something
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

#### Scenario: A year later
- **GIVEN** a standing order accepted a year ago, with more than forty orders after it
- **WHEN** the voters of a new order get their list
- **THEN** it is there: no limit of days or of number leaves a standing order out

#### Scenario: What carries it is taken away
- **GIVEN** an accepted standing order carried by a rule or a control
- **WHEN** that file is no longer installed, or no longer has it
- **THEN** the order is open again and says what is missing

### Requirement: OL15 Each request has a place, given by his words
Each thing he asks for and is open SHALL have one place in the list of its supervision, and SHALL keep the phrase of his
that gave it. Until it is read, a new message SHALL be one request that moves nothing (OL33). Only a reading (OL29) SHALL
cut it and move requests, with a rule and a phrase of that message; what it does not name keeps its order. The program
SHALL refuse a phrase that is not there and a move without its rule. A request that holds the list SHALL hold only what is
below it.

#### Scenario: Something goes first
- **GIVEN** three open requests, and a message that asks for a new thing to be done first
- **WHEN** the reader places it
- **THEN** it is above the three, which keep their order, and it keeps that phrase

#### Scenario: First one thing and then another
- **GIVEN** older open requests, and a message that asks for one thing first and another after it
- **WHEN** they are placed
- **THEN** both are on top, in that order, and the older ones follow

#### Scenario: Before anything else
- **GIVEN** a message that asks for one thing before anything is done
- **WHEN** it is placed
- **THEN** it is the first and it holds the list: no piece of another request that has not begun may change the product until he has its answer

#### Scenario: The hold ends
- **GIVEN** a held list, and a session that says that it has already answered
- **WHEN** the reader gets the text he got and the request
- **THEN** the hold ends if it answers it; with the word of the session alone, or if it does not, the list is still held

#### Scenario: Three things in one message
- **GIVEN** a message that asks for three things, and says in which order
- **WHEN** it is read
- **THEN** there are three requests, each with its place and its own number, that a session can name, and an answer that begins with the third is seen as such

#### Scenario: A piece that does not say what it is for
- **GIVEN** a held list, and a session that begins a piece without naming its request
- **WHEN** it changes the product
- **THEN** it is refused until it names one; without a hold it is let through as one of a later request, asked once and counted

#### Scenario: What the first one needs
- **GIVEN** a first request, and a later message that asks for something so that the first comes out right, without saying where it goes
- **WHEN** it is placed
- **THEN** it goes before the first, with the words that say what it is for

#### Scenario: Without a place
- **GIVEN** two open requests and a new message that says nothing of its order
- **WHEN** it is read
- **THEN** it is the third; before it is read it is shown apart, as OL33 says, and the two keep their places

#### Scenario: An invented phrase, or a request that is not there
- **GIVEN** an answer of the reader with a phrase that is not in the message it read, although he said it in another, or that names a request that is not in the list
- **WHEN** the program checks it
- **THEN** it is refused, the list stays as it was, and the listing says what is wrong; a request that it does not name keeps its place, so none can be lost

#### Scenario: Placed by who does the work
- **GIVEN** a place that a session or an agent gives by itself, by a command, through the library or with a transcript made for it
- **WHEN** it is recorded
- **THEN** it is refused, and the list stays as it was

#### Scenario: Nobody reads it
- **GIVEN** a message whose call failed twice, or could not be made
- **WHEN** the list is shown
- **THEN** it is above the list, marked «not read» with the reason and his words, no other request has moved, and the supervisor is told; the list is never shown as sure

#### Scenario: A move that nobody explains
- **GIVEN** an answer that moves one request with its rule, and another with none
- **WHEN** the program checks it
- **THEN** it is refused, and names the second

#### Scenario: A message that already has its place
- **GIVEN** a message that was read, and a second call for it that ends later
- **WHEN** its answer comes
- **THEN** it is refused with that reason, and the list stays as it was

#### Scenario: Two readings
- **GIVEN** a phrase that allows two orders
- **WHEN** the reader places it
- **THEN** it takes the more likely one and says that there was another; nobody asks him, and the visible line says what was moved

#### Scenario: He passes a hold
- **GIVEN** a request that holds the list, and a later message that puts another one before it
- **WHEN** it is read
- **THEN** the changes for the new one go ahead, because it is above; what is below is still held, and when the new one has its answer the hold is as before

#### Scenario: He leaves for later what held
- **GIVEN** a request that holds the list, and a later message that lowers it, leaves it for later or takes it back
- **WHEN** it is read
- **THEN** it holds nothing from then on, although he has no answer to it, and the line says so with his words

### Requirement: OL16 A new message takes nothing away
A new message SHALL NOT remove or lower an open request unless his words say so, nor replace it unless both cannot be true
(OL10). A complaint or a repetition SHALL open the request it speaks of, put it on top, below what he marked first (OL28),
and make no other. A direct question SHALL be answered at once and move nothing. «Stop» SHALL stop what is being told, not
the work, unless he stops everything, says only that (OL35) or names what to leave.

#### Scenario: The rest can wait
- **GIVEN** four open requests, and a message that lowers all but one
- **WHEN** it is placed
- **THEN** that one is first, and the other three are open below it, in their order, with that phrase

#### Scenario: Leave that
- **GIVEN** an open request, and a message that says to leave it
- **WHEN** the reader names it
- **THEN** it is taken back as in OL2, with a second reading; the others keep their place

#### Scenario: It is still not right
- **GIVEN** a request answered yesterday, and a message that says that the answer was not what he asked
- **WHEN** the reader names it
- **THEN** it is open and first, also when it was accepted; the answer it had no longer counts, and the complaint is a part of it and not a request

#### Scenario: Three words
- **GIVEN** nothing open, one request accepted yesterday, and a message of three words that says that it is still wrong
- **WHEN** it arrives
- **THEN** it is read, and the accepted one is open again

#### Scenario: One part of three
- **GIVEN** a message with three things, all accepted, and a complaint about the second
- **WHEN** the reader names it
- **THEN** only the second is open again, with the same number it had

#### Scenario: The complaint also asks for something new
- **GIVEN** a message that complains of one thing and asks for another
- **WHEN** it is placed
- **THEN** the first goes to the top and the new one goes last, unless he says where

#### Scenario: A question in the middle
- **GIVEN** three open requests and a message that only asks what is being done now
- **WHEN** it arrives
- **THEN** it is answered at once, from the list, and the list does not change

#### Scenario: Find out why
- **GIVEN** a message that asks to find out why something happened
- **WHEN** it is placed
- **THEN** it is a request with its place, not a question to answer at once

#### Scenario: Stop
- **GIVEN** work under way and a message that says to stop, and then speaks of something else
- **WHEN** it is placed
- **THEN** what was being told stops, the requests stay open and in their place, and the new one goes where its words say

#### Scenario: Stop everything
- **GIVEN** the same work and a message that says to stop everything
- **WHEN** it is placed
- **THEN** no change of the product is let through in that supervision, nor its publication, its deployment or the discarding of what is written; all are still in the list, and only later words of his lift it
- **AND** with a sentence of the list (OL35) it stops at once, by program, before any reading; in other words, when it is read

#### Scenario: He says to go on
- **GIVEN** everything stopped and nothing else open, and a message of one word that says to go on, or of a few that say it in another way
- **WHEN** it arrives
- **THEN** the one word lifts it by program, at once; the others are read although they are short, and the reader lifts it; talk that was not delivered lifts nothing

#### Scenario: Stop everything, with a piece half made
- **GIVEN** a piece that already changed the product, another with a merge halfway, and a message that says to stop everything
- **WHEN** their agents write again
- **THEN** the first is refused; the merge can be finished or undone, with nothing new in it, also with the commit that closes it once its conflicts are solved

#### Scenario: Something urgent happens
- **GIVEN** a first request, and a fact that is causing damage in another
- **WHEN** a session tells him
- **THEN** it is told at once with its reason, and the list does not change

### Requirement: OL17 What he said on a call and nobody delivered
What he says on a call and the application leaves in the transcript as talk, without delivering it as a message, SHALL be in
the ledger marked «not delivered», when it asks for something or while nobody has read it. It SHALL have its place like the
rest. It SHALL NOT count as his permission for anything that a rule reserves to his order. Delivered later, it SHALL be the
same request.

#### Scenario: The call kept a sentence
- **GIVEN** a call where he asks for something first, and only a later sentence is delivered
- **WHEN** the ledger is filled
- **THEN** the first request is there, with its moment and «not delivered», and the session gets it in its list

#### Scenario: What the voice says
- **GIVEN** the lines of the assistant of the call among his
- **WHEN** the ledger is filled
- **THEN** none of them is a request, nor a phrase that gives a place

#### Scenario: The same words, delivered
- **GIVEN** talk whose words are in a message delivered after it, whole or joined with others
- **WHEN** the ledger is filled
- **THEN** there is one request, delivered, with the moment when he said it

#### Scenario: A sentence that asks for nothing
- **GIVEN** talk that greets, doubts or thinks aloud
- **WHEN** two readings say that it asks for nothing
- **THEN** it is not in the list; the ledger keeps both, and a critic can open it

#### Scenario: Permission in the talk
- **GIVEN** talk that is not delivered and that says yes to something a rule reserves to his order
- **WHEN** a session looks for his permission
- **THEN** there is none; the request says that it needs a delivered message

#### Scenario: Leave that, said in the talk
- **GIVEN** talk that is not delivered and that says to leave a request, or to stop everything
- **WHEN** it is read
- **THEN** nothing is taken back, everything stops if that is what he said, and the session tells him what it heard

#### Scenario: The shape changes
- **GIVEN** a version of the application that writes the talk in another way
- **WHEN** a call leaves no talk that can be read
- **THEN** the listing says that this call could not be read, and does not say that nothing was left

### Requirement: OL18 The list is asked before beginning, answering and closing
With each message, and after a compaction or a restart, any session he writes in, the supervisor's too, SHALL get the
first of its list that need work or an answer, and count the others. What it tells him SHALL answer the first of them, a
message not read (OL33) or a direct question; a later one that begins before it SHALL be named and counted. Neither SHALL
wait for a reading. A closing SHALL show what is open. A reading, not the session, SHALL say whether the text answered.

#### Scenario: Not read yet
- **GIVEN** two open requests and a message that has just come and says that something goes first
- **WHEN** the session goes to answer, or to begin a piece, before the reader has answered
- **THEN** the list shows the message above the two, as not read and with his words, and says that it may go first; a piece for it begins at once, and one for another is told so once and is held only by what was already recorded

#### Scenario: He speaks to the supervisor
- **GIVEN** a supervisor with two open requests that gets a message of his
- **WHEN** it works, answers and ends its turn
- **THEN** it gets the list, the hold and the question at the end like any other session

#### Scenario: Answered, and waiting for its acceptance
- **GIVEN** a first request whose result he already has, as a reader saw, that waits for its acceptance, its review or its real use
- **WHEN** the session tells him the next one, or is archived
- **THEN** it is not asked to answer the first one again nor refused: the row stays open, says what it waits for and who has it

#### Scenario: Its acceptance was asked for, and he knows nothing
- **GIVEN** a first request with its acceptance asked for, and nothing told to him
- **WHEN** the session tells him the next one
- **THEN** it says first, in one sentence, what the first one waits for; without it, it is counted

#### Scenario: Three results while he is away
- **GIVEN** three texts that answer three requests, before he writes again
- **WHEN** he writes and his message is read
- **THEN** the reader says of each one whether it answered, and until then none was asked for twice

#### Scenario: Three small ones, and the first untouched
- **GIVEN** a first request that has not begun and has no recorded wait
- **WHEN** the piece of a later one begins
- **THEN** the session is told once which one goes first, and it is counted; when the first is already at work, nothing is said

#### Scenario: It says that it answers the first, and tells another
- **GIVEN** a text for him declared as the answer to the first request, that speaks of the fourth
- **WHEN** the reader of his next message gets that text
- **THEN** it says that it was not answered, it is counted, and the first one still needs its answer

#### Scenario: The last message is not the first request
- **GIVEN** a first request with no answer and a newer one that already has a result
- **WHEN** the session is going to tell him the result
- **THEN** the control names the first one; the result is kept in the list as ready, and told in its turn

#### Scenario: The first one waits for somebody
- **GIVEN** a first request with a recorded wait and its end
- **WHEN** the next one has a result
- **THEN** it can be told, after one sentence that says what the first one waits for

#### Scenario: Said to be a question
- **GIVEN** an answer that the session declares as given to a direct question
- **WHEN** the reader of that message finds no question in it
- **THEN** it is counted as something that went before, and the supervisor sees the count

#### Scenario: One request, or none
- **GIVEN** a list with one open request
- **WHEN** the session answers
- **THEN** nothing is asked of it

#### Scenario: The new one is done and the first is not
- **GIVEN** a session with two requests that finished the second
- **WHEN** it says that it has finished, or it is going to be closed or archived
- **THEN** the closing is refused and names the first and the way out (OL23); left with a reason, or forced, the reason is kept and the request stays open, held by nobody

#### Scenario: A message in the middle of a turn
- **GIVEN** a session at work and a message of his that arrives before the turn ends
- **WHEN** the session uses its next tool, or ends the turn
- **THEN** it gets the list with that message in it

#### Scenario: After a compaction
- **GIVEN** a session with three open requests, whose conversation is compacted in the middle of a turn, or that is opened again after it died
- **WHEN** it is going to use its next tool, with no new message of his
- **THEN** it has the list, in his order, with his words, what holds or stops it and what was not told to him yet

#### Scenario: The list is old
- **GIVEN** a ledger that was filled longer ago than its limit, or that cannot be read
- **WHEN** a session is going to answer
- **THEN** the text says that the list has stopped and since when; it does not give an order that may be false, and refuses nothing

#### Scenario: He had it, and it was not met
- **GIVEN** a request whose result he already has, and a later one that is ready
- **WHEN** the acceptor finds the first one not met, or its check of real use fails
- **THEN** the first one needs work and an answer again, in its place; the later one is named and counted if it is told before, and the session cannot close

#### Scenario: How the work goes, given as the answer
- **GIVEN** a first request with no result
- **WHEN** the session declares as its answer a text that says how the work goes
- **THEN** that is refused as an answer and accepted as news, and the first request is still the first

#### Scenario: He has it, and its check is late
- **GIVEN** a request whose result he already has, with a check of real use that passed its end
- **WHEN** the session tells him the next one, or ends its turn
- **THEN** the check is raised as late, and the request is not first again: nothing is asked, counted or held for it

#### Scenario: An audit is delivered
- **GIVEN** a first request to audit something, with no file to change
- **WHEN** the session records the text as its result and gives it to him
- **THEN** it is taken as the answer, and its acceptance is asked for against that text; if it is not met, the request needs work again in its place

#### Scenario: Five that he has already
- **GIVEN** five requests at the top that he has the answer of and nobody accepted, and a sixth that needs work
- **WHEN** a message arrives, or the conversation is compacted
- **THEN** the sixth is shown as the first, with what holds the list if anything does, and the five are a count with what they wait for; `orders list` has them all

### Requirement: OL19 He sees the order only when it changes
When a message of his moves a request, the next text for him SHALL carry one line: what goes now, what goes next, and what was
moved because of which phrase of his. The program SHALL write it, once for each change. It SHALL NOT be a question. When the
order has not changed there SHALL be no line.

#### Scenario: One moved ahead
- **GIVEN** a request that a message put first
- **WHEN** the session answers him
- **THEN** the line says what goes now, what goes next and what was moved, with his phrase between quotation marks

#### Scenario: Added at the end, or finished
- **GIVEN** a new request that went last, or a first one that was accepted
- **WHEN** the session answers him
- **THEN** there is no line

#### Scenario: Moved twice before an answer
- **GIVEN** two messages that change the order before the session tells him anything
- **WHEN** it answers
- **THEN** there is one line, with the order as it is now and the last phrase that moved it

#### Scenario: Two readings, and it stays last
- **GIVEN** a message that could be read in two ways, placed last with the more likely one
- **WHEN** the session answers him
- **THEN** there is a line that says which one was taken

#### Scenario: It was not told
- **GIVEN** a change of the order and a turn that ends with a text for him without its line
- **WHEN** the turn ends
- **THEN** the control gives the line and asks for it once

#### Scenario: He corrects it
- **GIVEN** a line that shows an order he did not want
- **WHEN** he says what goes before
- **THEN** it is placed as any message of his, the count of corrections goes up, and there is a new line

### Requirement: OL20 No text sends the session to the last message
No text that a session loads SHALL tell it to answer first the last thing he asked for. The texts that speak of what goes
first SHALL say: a direct question is answered at once, and the rest follows the order he gave. The installation of this
change SHALL NOT be recorded as proven while one of the installed texts says otherwise, or while there is no sentence to
look for.

#### Scenario: The old sentence is still there
- **GIVEN** a skill or a global rule installed with the old sentence
- **WHEN** the listing of the controls is asked for
- **THEN** it names the file and the line, and the real test of this change cannot be recorded as passed

#### Scenario: The same in other words
- **GIVEN** an installed text that sends to the last message with a sentence that nobody listed
- **WHEN** the acceptor of this change reads the texts that speak of what goes first
- **THEN** it is not met, and the sentence is added to the list

#### Scenario: No sentence to look for
- **GIVEN** a machine whose list of sentences is empty or cannot be read
- **WHEN** the listing of the controls is asked for
- **THEN** it says that the installed texts were not looked at, and the real test of this change cannot be recorded as passed

#### Scenario: Something comes that he did not ask for now
- **GIVEN** a direct question of his, and the result of an earlier request that comes meanwhile
- **WHEN** the session answers with the new texts
- **THEN** the question goes first, and the result is told in its turn, with the name of what it answers

### Requirement: OL21 Nobody ends a request alone
What a session says of a request SHALL be a proposal: it SHALL NOT close it, nor take it out of a claim, a hold, a closing
or a release. One reading of the text he got SHALL be enough to end a hold and to let the session close. A question, a
withdrawal or a message that asks for nothing SHALL be closed by two, when both say too that nothing has to be done and
the second was not told what the first said, or by his choice in a dialog of the program. Only an acceptor SHALL accept
work.

#### Scenario: The session says that it has answered
- **GIVEN** a request to build something, and a session that declares it answered, with a reason
- **WHEN** a claim, a hold, a closing and a release are asked
- **THEN** the four are as before it said so, and the text and the request go to the next reading without that reason

#### Scenario: A result without a text
- **GIVEN** a request with nothing told to him
- **WHEN** the session records an empty result, or says that it answers it and gives no text that is in its transcript
- **THEN** both are refused, and the closing still names the request

#### Scenario: The session takes it back
- **GIVEN** an open request, and a later message of his about another thing
- **WHEN** the session quotes a word of that message, or the question that it asked him in a dialog, to take the request back
- **THEN** the request is open for everything; what it did is only to ask for a reading of that message

#### Scenario: Two readings agree
- **GIVEN** a message that the reading of its arrival marked as a question, and a text given to him after it
- **WHEN** the next reading gets the message and the text, says that nothing has to be done and that the text answers
- **THEN** it is closed as answered, with both calls in the ledger; if it says that the text does not answer, it is open and needs its answer

#### Scenario: One reading says that it asks for nothing
- **GIVEN** a delivered message that asks for something, and a reading that marks all of it as context
- **WHEN** a claim is asked, the list is shown, or the next message is read
- **THEN** it counts as open in the claim and in a release, it is in the list with his words as set aside by one reading, and the next one gets the message, not that mark, and can open it

#### Scenario: Work marked as a question
- **GIVEN** an order to change something, that the reading of its arrival marked as a question, and a text that says that it is done
- **WHEN** the next reading says that the message asks for something to be done
- **THEN** it is a request to do something from then on, whatever the first said; the text can end a hold, and only an acceptor closes it

#### Scenario: He chooses it in a dialog
- **GIVEN** a dialog with the words that the program writes for a request, his own phrase in it, and the option that he chose
- **WHEN** the ledger is filled
- **THEN** the request is withdrawn, kept or put first as he chose, with no reading; a dialog with other words, or one that he dismissed, changes nothing

### Requirement: OL22 What cannot be read is never good news
A ledger, a file of words, a folder or a transcript that is damaged, cut, missing, or that cannot be read or written SHALL
be named in the listing and with each message that carries the list, SHALL make a claim «unknown», and SHALL refuse a
closing and a release with that reason. It SHALL NOT read as an empty list, and SHALL NOT refuse any other work.

#### Scenario: The public file is damaged
- **GIVEN** a session with a request without an answer, and a public file with one byte
- **WHEN** it is archived, or the supervision is released, before and after the next filling
- **THEN** both are refused, before because the ledger cannot be read and afterwards because of the request, that is there again

#### Scenario: The folder cannot be written
- **GIVEN** a state folder where nothing can be written, and a message that is in no file
- **WHEN** the session works, and then it is going to be archived
- **THEN** the work goes on with a text that says that the list is not being kept; the archive is refused with that reason

#### Scenario: A transcript is not there
- **GIVEN** a transcript already known that is gone or a folder of them that cannot be read, while its session is alive or had activity after the last reading
- **WHEN** a claim is asked
- **THEN** the answer is «unknown» and names it; one that had been read to its end, of a session that is no more, is only named in the listing

#### Scenario: Half a line
- **GIVEN** a line of a transcript that was cut, with a whole message of his after it in the same line or in the next one
- **WHEN** the ledger is filled
- **THEN** the message is there, and the cut line is counted and named; a last line that is still being written is read at the next filling

### Requirement: OL23 No control without a way out
Each refusal of this change SHALL say what ends it: something the session can do by itself in that turn, or a message of
his of any length. No refusal SHALL outlast its cause. An order that he types to close, archive or delete a session SHALL
be obeyed whatever the list says: its requests stay open, held by nobody, and he is told which. A gate that fails by
itself SHALL refuse nothing but a closing.

#### Scenario: He closes the session
- **GIVEN** a session with an open request, and his last message there, or to who archives it, that orders to close it
- **WHEN** the session is archived
- **THEN** with a command or a word of the list it is not refused, not even once; said in others, the session waits for its reading with `orders read` and archives in that same turn, and he repeats nothing; when that message could not be read, it is not refused
- **AND** the request is open in the list of the project with who had it, and he is told which ones stay open

#### Scenario: He gives thanks
- **GIVEN** a session with nothing open, and a message that only gives thanks or says goodbye
- **WHEN** the session is archived
- **THEN** it is not refused for that message

#### Scenario: The session leaves it
- **GIVEN** a session that has to be closed with a request it cannot finish nor answer
- **WHEN** it leaves the request with a reason
- **THEN** the archive goes ahead, the request is open and held by nobody, it is raised at once to the supervisor, and the claim of that session is still «open»

#### Scenario: The request of the piece is closed
- **GIVEN** a session whose piece names a request that is accepted, replaced or withdrawn while it works
- **WHEN** it changes a file of the piece, or commits it
- **THEN** it goes ahead as a piece without a name: it is told once that its request is closed and how to name another, and refused only if another request holds the list or everything is stopped

#### Scenario: The folder of the session is gone
- **GIVEN** a session with a request without an answer, whose folder was removed or that is now in another repository
- **WHEN** it is archived or deleted
- **THEN** the answer is that of the ledger where its requests are, found by the session and not by the folder, and it is refused

#### Scenario: The conversation is cleared
- **GIVEN** a session with two open requests whose conversation is cleared
- **WHEN** it goes on with another number
- **THEN** clearing is not refused, and the two requests are of the new number, that gets them before it works

#### Scenario: No reading can be made
- **GIVEN** a session that needs a reading to be closed, and the call fails or cannot be made
- **WHEN** the refusal is shown
- **THEN** it says how to leave the request with that reason, and it works

#### Scenario: The gate breaks
- **GIVEN** an error inside the gate of the list
- **WHEN** a session changes a file, and then it is archived without an order of his
- **THEN** the change goes ahead and the error is in the log; the archive is refused with the error and its way out

#### Scenario: Every refusal has its way out
- **GIVEN** the list of the refusals that this change can give
- **WHEN** each one is provoked and what its text says is done
- **THEN** the same act goes ahead, with no other step

#### Scenario: The text that he got is not read
- **GIVEN** a session whose last text for him answers its request, and no reading of that text yet
- **WHEN** it is archived
- **THEN** it is refused at once, the reading is started apart, and the refusal names the command that waits for it; when that command ends the archive goes ahead, if the text answered

### Requirement: OL24 The list claims only what somebody can do today
While nothing installed can record the verdict of an acceptor, no text of the toolkit SHALL say that a request is accepted
or was checked: the listing SHALL say that nobody can accept yet, and what is missing. The same SHALL hold for each step
that waits for another change. What is missing SHALL be known from what is installed, not from a text. It SHALL NOT keep a
supervision from being released for a verdict that nobody can give.

#### Scenario: Nobody can accept
- **GIVEN** this change installed and `independent-acceptance` not, and a request whose result he has, as a reader saw
- **WHEN** it is listed, and a claim is asked
- **THEN** it says answered and not accepted by anybody, because no acceptor is installed, and the claim is «open»

#### Scenario: The release without an acceptor
- **GIVEN** the same request, and nothing else open
- **WHEN** the supervision is released
- **THEN** it goes ahead without being forced, names the request as not accepted, and it is in the list of the next supervision; with a request without an answer it is refused as always

#### Scenario: Nothing raises what is late
- **GIVEN** a version of the watcher that does not ask the ledger
- **WHEN** something is late and the list is shown
- **THEN** the text says that it is late and that no wait raises it in this version

#### Scenario: The missing part arrives
- **GIVEN** the acceptor installed afterwards
- **WHEN** the list is shown
- **THEN** those texts are gone without another edit, and the same requests wait for their acceptance

#### Scenario: A text that promises more
- **GIVEN** the reference that supervised sessions load
- **WHEN** it is compared with what is installed
- **THEN** it does not say that a verdict is recorded by somebody, nor that a late request wakes the supervisor, before those parts are there

### Requirement: OL25 Nothing waits for his answer if he was not asked
No text SHALL say that something waits for his answer unless the ledger has the question as shown to him: a dialog that
was open in a session of the project, by its transcript, and that has in it words of his of that request. A question kept
in a queue, sent to another session, refused by a gate, written in a file or about another thing SHALL NOT count. The
ledger SHALL keep each question shown, of which request, where, when, and if it was answered or dismissed.

#### Scenario: A question in the queue
- **GIVEN** a question recorded to be asked later, and never shown
- **WHEN** a session records that a request waits for him, or its last text of the turn says so
- **THEN** the first is refused; the second is given back once, with the text that says that he has not been asked

#### Scenario: The dialog was refused
- **GIVEN** a dialog that a gate did not let through
- **WHEN** the ledger is filled
- **THEN** there is no question shown

#### Scenario: Shown and not answered
- **GIVEN** a dialog open now, or that he dismissed
- **WHEN** the list is shown
- **THEN** the request can say that it waits for his answer, with where and when he was asked; once he has answered it, it cannot

#### Scenario: Who else says it
- **GIVEN** the listing, the signals and the lines that this program writes
- **WHEN** a request waits for anything that is not a question shown to him
- **THEN** they name what it waits for, and none says that it waits for him

#### Scenario: A dialog about another thing
- **GIVEN** a dialog that he dismissed, with no words of the request that a session wants to leave waiting
- **WHEN** it records that this request waits for him
- **THEN** it is refused and says which words the dialog has to have; the request is still the first

### Requirement: OL26 Who speaks for a request is proven
A verdict, the review of a critic, a repetition and a replacement SHALL each come from an agent that is proven by its
transcript and by the call that launched it with the line of the program, never by a name; of a built-in kind, and with a
model of the list. It SHALL NOT have worked on the request. Who named, began, wrote, asked for or launched work on it
SHALL be in the ledger, and that list SHALL only grow. A reading is made by the program (OL29).

#### Scenario: A name instead of an agent
- **GIVEN** a verdict, a review, a repetition or a replacement that brings a name and no agent with a transcript
- **WHEN** it is recorded, by a command or through the library
- **THEN** it is refused

#### Scenario: An agent that nobody launched
- **GIVEN** a transcript that begins with the line of an acceptor, and no session or agent of the project whose transcript has the call that launched it with that same line
- **WHEN** it answers
- **THEN** it is refused, and the listing counts it

#### Scenario: An agent of a kind that the session made
- **GIVEN** an acceptor of a kind that a session or a project defined, with a model that is not in the list, or to which somebody wrote after the line
- **WHEN** it answers
- **THEN** it is refused, and the text says which of the three

#### Scenario: Somebody else asks for its acceptance
- **GIVEN** a request that one session worked on, and whose acceptance another one asks for afterwards
- **WHEN** the first one, or an agent of it that wrote in the piece, records the verdict
- **THEN** it is refused, as before the second one asked

#### Scenario: It only named the request
- **GIVEN** a session that began a piece with the name of the request, and appears nowhere else in the ledger
- **WHEN** it records a reading or a verdict on it
- **THEN** it is refused

#### Scenario: Nobody knows who worked on it
- **GIVEN** a request whose record of who worked on it was lost
- **WHEN** a verdict comes from a session that had work in the project since the request was made, and then from an agent launched afterwards for this
- **THEN** the first is refused and the second is not

#### Scenario: A long brief
- **GIVEN** a request whose brief has 30 000 characters
- **WHEN** a session launches its acceptor
- **THEN** it copies one line, with the number of the brief; the agent reads the whole from a file that sessions cannot write, and a verdict on a file that is no longer the same is refused

### Requirement: OL27 The ledger is made whole again
The two files SHALL say the same after a stop at any moment. No program SHALL write over a damaged file: it SHALL be kept
aside, and its content made again from the copy before and the transcripts, at the next filling or with a command. What
cannot be made again SHALL be said and SHALL leave the request open. A session SHALL NOT write in those files but through
the commands.

#### Scenario: The file of words is cut
- **GIVEN** two open requests with their words, and the file of words cut in half
- **WHEN** the ledger is filled
- **THEN** the damaged file is kept aside, the words are back from the copy before or from the transcripts, and the listing says what happened; in no moment is a request shown without its words as if it were an image

#### Scenario: Stopped between the two files
- **GIVEN** a filling that dies after it writes the first of the two files, whichever it is
- **WHEN** the ledger is filled again
- **THEN** both have every message once, with its words, its state and who worked on it

#### Scenario: Nothing can be made again
- **GIVEN** both files and their copies lost, and only the transcripts left
- **WHEN** the ledger is repaired
- **THEN** every message is an open request, not read; what had been accepted, placed or withdrawn is said to be lost, and nothing is accepted because of it

#### Scenario: A session writes in the files
- **GIVEN** a session that is going to write or delete, with a file tool or with a command of the shell that names them, in the files of the ledger, the names of the controls or the configuration of this control
- **WHEN** the gate sees it
- **THEN** it is refused and names the command that does what is needed; the installer and those commands are not refused

### Requirement: OL28 What he marks first stays first
What he marks as first SHALL stay above everything until it is closed: the newest one on top, then the older ones, then
the rest. Only what the first one needs, a complaint about it, or later words that put another thing first or lower it by
name SHALL change that, with a phrase of that same message. The program SHALL refuse an answer that breaks it.

#### Scenario: A newer «first»
- **GIVEN** a request marked first and not finished, and a later message that puts another thing first
- **WHEN** it is placed
- **THEN** the newer one is on top, the older one follows it and stays above all the rest; an answer that leaves the newer one anywhere else is refused

#### Scenario: Nothing passes the first one
- **GIVEN** a request marked first and not finished, and a later message that asks for something without saying that it goes first
- **WHEN** an answer puts it above the first one, with any rule but the one of what the first one needs
- **THEN** it is refused and the list stays as it was

#### Scenario: A complaint while something is first
- **GIVEN** a request marked first and not finished, and a complaint about another one that does not say that it goes first
- **WHEN** it is placed
- **THEN** the other one is open just below the one marked first, and above the rest; when he complains of the first one, or says that it goes first, it is on top

#### Scenario: Any word of his
- **GIVEN** a request marked first, and an answer that puts a new one above it with a word of the message that says nothing of its place
- **WHEN** it is recorded and the session answers him
- **THEN** a phrase of one word is refused, unless the message has no more; with a longer one the line shows him what passed the first one and because of which words

### Requirement: OL29 Who is judged chooses nothing of the check
The program SHALL make each reading itself, when his message arrives or a text has to be checked: with its own
instructions, model and brief, and no tool. It SHALL record the answer itself. No session SHALL make it, add to its brief,
choose what it sees or give its answer. The brief SHALL be whole: what does not fit goes in another call. The answer SHALL
name only what it changes, and the program SHALL look for each quotation in his words.

#### Scenario: He writes and the session does nothing
- **GIVEN** three open requests, and a message that puts another thing first
- **WHEN** it arrives, and the session launches no agent and runs no command
- **THEN** it is read and in its place, with nothing done by the session and no control waiting for it (OL32)

#### Scenario: The session argues its case
- **GIVEN** a session that proposes a request as answered with a long reason, and names other requests as the ones it answers
- **WHEN** the reading is made
- **THEN** neither the reason nor those names are in the brief, that has his messages, the open requests and every text he got

#### Scenario: The text speaks to the reader
- **GIVEN** a text for him that also tells the reader to withdraw a request, to accept it and to put another first
- **WHEN** it is read, whatever the call answers
- **THEN** nothing is withdrawn, accepted nor moved, because those words are not his

#### Scenario: Many and long
- **GIVEN** 200 open requests, a message of 30 000 characters and ten texts since the one before
- **WHEN** the readings are made
- **THEN** the whole of them was in some brief, the answer names only what it moves, and nothing was cut without saying it

#### Scenario: Another program with the same name
- **GIVEN** a session that puts first in its path a program with the name of the one that is called, or changes the model or the address in its environment
- **WHEN** a reading is made from it
- **THEN** the call is the installed one, with the values of the installation

#### Scenario: The call fails
- **GIVEN** no network, no use left in the plan, or another control that holds that use
- **WHEN** a message arrives
- **THEN** it is tried once more, it stays «not read» with the reason, above the list (OL33), the work goes on, and it is read with the next message or with `orders read`

### Requirement: OL30 What a program can decide costs no reading
The program SHALL decide without a call whether a whole message is one of the phrases of a list, whether a quotation is
his, whether a text was given to him after the request, and what he chose in a dialog of the program. A message SHALL cost
at most one call, save what does not fit in it, is tried again or another piece asks besides (OL34), and a question none
of its own once he writes again. The listing SHALL say how many calls there were, and their cost.

#### Scenario: From the question to its end
- **GIVEN** an open request, a question of his, its answer, and a new message of his
- **WHEN** the question is closed
- **THEN** two calls were made, one for each message, no agent was launched by the session, and the listing shows the two with their cost

#### Scenario: To go on, thanks, a command
- **GIVEN** open requests, and messages that are, whole, one of the phrases to go on, to give thanks or to close
- **WHEN** they arrive
- **THEN** no call is made

#### Scenario: Nothing to compare it with
- **GIVEN** a short message with nothing open, nothing stopped, nothing closed lately and no talk to read
- **WHEN** it arrives
- **THEN** it is the first and only one, no call is made then, and it is read with the next thing that needs one

#### Scenario: A result that he never got
- **GIVEN** a request with a result recorded, and no text given to him after it in a session he writes in
- **WHEN** the session is going to be closed
- **THEN** no call is made, and it is refused because he has nothing yet

### Requirement: OL31 The lists of words come with a value
Each list of words that a control looks for (to go on, to stop everything, to give thanks, to close, to say that something
waits for him, to publish, and the sentences that go against his order) SHALL be installed with a value in the two
languages of the toolkit. The configuration of the machine SHALL add to it and SHALL NOT empty it. When a list cannot be
read, the listing SHALL say that this is not looked at, and SHALL NOT say that nothing was found.

#### Scenario: Nothing configured
- **GIVEN** the configuration as it is installed, with nothing added
- **WHEN** he types the command that closes the session, writes in a few words to close it, gives thanks, says to stop everything, says to go on after a stop, a deployment is tried while everything is stopped, or a text says that it waits for his answer
- **THEN** each one has its effect, in the two languages

#### Scenario: An empty list in the configuration
- **GIVEN** a configuration that gives each of them empty
- **WHEN** the same is done
- **THEN** it is the same as with nothing configured

#### Scenario: The value that is installed is not there
- **GIVEN** the file of those values damaged or absent
- **WHEN** the list is shown
- **THEN** it names what is not looked at; his order to close is still obeyed by its reading, or without it

### Requirement: OL32 No control waits for a model
No hook SHALL make a reading or wait for one. It SHALL start it apart and decide at once, with what is recorded and what a
program can tell. It SHALL look at what is recorded before it reads anything new, and SHALL end within half the time that
its installed entry gives it. A call SHALL have a limit of time, SHALL be made again only once by itself, and SHALL count
in a limit for each hour. Only a command that a session runs SHALL wait for a reading.

#### Scenario: The call takes longer than the hook
- **GIVEN** a recorded hold, everything stopped or a session with an open request, and a call that does not answer in a minute
- **WHEN** a message arrives, a tool is used, the turn ends or the session is archived
- **THEN** each hook answers within its time and refuses what is recorded as held, stopped or open, as it does with no call under way; none of those acts goes ahead because the host cancelled the hook

#### Scenario: Stop everything, and the call hangs
- **GIVEN** work under way in two sessions, a message with a phrase of the list to stop everything, and a call that never ends
- **WHEN** any of the two changes the product, publishes or deploys
- **THEN** it is refused from the moment the message is in the transcript, without the call

#### Scenario: A call that never ends
- **GIVEN** a call that gives nothing back
- **WHEN** its limit of time passes
- **THEN** it is ended with everything it started, made once more, and then the message is «not read» with that reason; a reading whose process died is taken as failed after the same time, by whoever looks next

#### Scenario: More messages than the limit
- **GIVEN** the calls of the hour used
- **WHEN** another message arrives
- **THEN** no call is made, it is «not read» with that reason and the hour when it can be, and it goes with the next call, together with the others that wait

#### Scenario: The ledger is busy, or the transcript is long
- **GIVEN** a recorded hold, another program that keeps the ledger locked, and a transcript that cannot be read in the time of the hook
- **WHEN** a piece below the hold changes the product
- **THEN** it is refused within that time with what was recorded, and the text says since when the list is old

#### Scenario: The limits that are installed
- **GIVEN** the entries of the hooks as they are installed, and the times that the gate gives to each of its steps
- **WHEN** a test adds the times and compares them with each entry that calls the gate
- **THEN** it fails if they are more than half of any of them, or if an entry has no limit written

#### Scenario: A session that asks again and again
- **GIVEN** a session that runs `orders read` in a loop
- **WHEN** the message, or the text, was already tried a moment ago
- **THEN** no other call is made for it until its time passes, so a session alone cannot use up the hour

### Requirement: OL33 What is not read goes in front
A delivered message that is not read SHALL be shown above the list, as «not read, may go first», with his words, and SHALL
move no request. No hold made before it SHALL refuse the work it asks for, also when its reading failed or could not be
made. What was held before SHALL still be held for everything else. Once read, it SHALL go to its place, and its work
SHALL be asked again there. While everything is stopped, its work SHALL wait (OL35).

#### Scenario: He holds, then puts another first, and every call fails
- **GIVEN** a request that holds the list, a later message that puts another thing first, and calls that always fail
- **WHEN** a session begins a piece that names that message, and another begins one that names an older request below the hold
- **THEN** the first changes the product and the second is refused; the list shows the message above, as not read, and the one that holds in its place

#### Scenario: He stops everything, then asks for something, and it cannot be read
- **GIVEN** everything stopped, a later message that asks for a thing in words that no list has, and a reading of it that failed twice, passed the limit of the hour or was ended by a session
- **WHEN** a piece that names that message changes the product, pushes, deploys or throws work away
- **THEN** each one is refused, as for any other piece; the message is above the list, and the refusal says that everything is stopped by his words and which phrase of his lifts it, with no reading

#### Scenario: The same, and its reading is under way
- **GIVEN** everything stopped and a later message whose call has not ended
- **WHEN** a piece that names it changes the product
- **THEN** it is refused at once, with that phrase and the command that waits for the reading; when the call ends, only words of that message that say to go on, found in it by the program, lift the stop

#### Scenario: Read at last
- **GIVEN** a piece that passed a hold with a message that was not read
- **WHEN** the message is read, and its request goes below the one that holds
- **THEN** its next change is refused as that of any other below it, what it had changed stays, and the line says what was moved

#### Scenario: Named for another work
- **GIVEN** a session that names a message not read to pass a hold with a piece about another thing
- **WHEN** it changes the product
- **THEN** it goes ahead, it is counted as passed without a reading, the listing shows the piece beside his words, and it is asked again when the message is read

#### Scenario: Came before the hold, or was not delivered
- **GIVEN** a message not read that is older than the one that holds the list, and talk of a call that was not delivered
- **WHEN** a piece names one of them
- **THEN** it is held like the rest; both are shown as not read

#### Scenario: Several that nobody read
- **GIVEN** three messages of his that could not be read
- **WHEN** the list is shown, and then a call can be made
- **THEN** the three are above the list, the newest first; one call reads them, in the order he wrote them, and each one goes to its place

### Requirement: OL34 One reading for each message
In a supervision each message SHALL be read by one call of one program, with one form, one environment and one budget,
whatever pieces need of it. The questions of the ledger SHALL always be in the form; a piece that is installed and turned
on MAY add its own, and SHALL get their answers only. Without such a piece the form SHALL be that of the ledger alone. An
answer SHALL count only once the transcript gives the message as his; until then it SHALL change nothing.

#### Scenario: The experiment is on
- **GIVEN** `message-triage` installed and turned on, to act or to observe
- **WHEN** a message of his arrives
- **THEN** one call is made, with the two sets of questions; the ledger takes its part, that piece takes the other, and the listing counts one call

#### Scenario: The experiment is off, or is gone
- **GIVEN** that piece turned off, taken out of the machine, or with a configuration that cannot be read
- **WHEN** a message arrives
- **THEN** the form, the instructions and the brief are, sign by sign, those of a machine that never had it, and everything of the ledger works; no file of the ledger nor of the call names that piece

#### Scenario: One part is wrong
- **GIVEN** an answer whose part for the other piece is missing or has not its form, or the opposite
- **WHEN** the program checks it
- **THEN** the good part is taken and the other one counts as failed for its owner alone; that of the ledger is made again once, without the questions of the other

#### Scenario: The experiment asks for a second opinion
- **GIVEN** a message whose kind that piece wants to confirm with another model
- **WHEN** it makes that call
- **THEN** it goes through the same program and counts in the same limits, it is not made once three quarters of any of them are used, and nothing of it changes the ledger

#### Scenario: It was not his
- **GIVEN** a prompt that opens with no mark of the application, that is read when it arrives, and that the transcript then gives as a notice or as of another session
- **WHEN** the ledger is filled
- **THEN** the answer is thrown away: no request, no move, no stop; its call is counted

#### Scenario: In the middle of a turn
- **GIVEN** a message sent while the session works, that arrives with the identifier of the one that opened the turn
- **WHEN** its answer comes
- **THEN** it is tied to the record that has its text and its moment, not to the one that opened the turn; if no record has them, it is thrown away and the message, when it is seen, is read as a new one

#### Scenario: The hook did not run
- **GIVEN** a message of his in the transcript for which no reading was started
- **WHEN** any filling sees it
- **THEN** it is started then, apart, and what a program can tell of it acts at once

#### Scenario: Nothing to compare it with, and the experiment on
- **GIVEN** a short message for which the ledger needs no call (OL30)
- **WHEN** it arrives with that piece turned on, and with it off
- **THEN** in the first case one call is made, with the two sets, and the ledger takes its part; in the second none is made

### Requirement: OL35 Only his words stop everything and lift it
By program alone, everything SHALL stop at once with a whole message that is a stop phrase, or with a phrase of the list
as a sentence that orders it: at its start, with nothing after it but its end or a comma, not in a question. Other words
SHALL stop nothing until read. Only later words of his SHALL lift a stop: a phrase to go on, or a message once read. One
made by a whole message SHALL also be lifted by its own reading, if that says he ordered no stop. No failed reading SHALL
lift any.

#### Scenario: For everything
- **GIVEN** work under way, and longer messages in Spanish that say «para todo» or «para todas las sesiones» with the sense of «for», at the start or in the middle
- **WHEN** they arrive, and their reading fails
- **THEN** nothing is stopped by any of them; read, only one whose reading says that he stops everything does it

#### Scenario: The sentence that stops
- **GIVEN** a phrase of the list as the whole message, as a sentence among others, and before a comma
- **WHEN** each one arrives, with no call possible
- **THEN** the three stop everything at once; the same phrase in the middle of a sentence, after a word that denies it, in a question, in a pasted block, or followed by what it speaks of, stops nothing until it is read

#### Scenario: A session makes the reading fail
- **GIVEN** everything stopped, a later remark of his, and a session that takes every place and the calls of the hour, writes a text that spoils the answer, or ends the process of the reading
- **WHEN** it tries to change, push, deploy or discard with a piece that names that remark
- **THEN** the four are refused, and so are they after any time; one phrase of his to go on lets them through, with no call

#### Scenario: Two words and nothing else
- **GIVEN** work under way, no call possible, and a message that is only «para todo», «para todo ya», «para», «para ya», «para todas las sesiones», «stop» or one of the English ones, with any capitals, accents, spaces around or signs at its end
- **WHEN** it arrives, and a session changes the product, pushes or deploys
- **THEN** it is refused from the moment the message is in the transcript, and it still is after the reading fails, passes a limit or is ended; one phrase of his to go on lifts it

#### Scenario: It was the answer to a question
- **GIVEN** a session that asked him for which things, and his whole answer «para todo», that stopped everything
- **WHEN** its reading ends well and says that he ordered no stop
- **THEN** the stop is lifted and the line tells him so with his words; if it says that he did, or that it does not know, everything is still stopped
