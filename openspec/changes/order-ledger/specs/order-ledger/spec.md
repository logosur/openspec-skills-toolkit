# order-ledger

## ADDED Requirements

### Requirement: OL1 Every order of his is in the ledger
In a supervised project each message of the developer, whatever way he gives it, SHALL be in a ledger the program fills from
the transcripts. It SHALL stay open until an acceptance is recorded, with a commit or without one: an audit or an explanation
is an order too (`independent-acceptance`, IA14). One that only asks MAY be closed as answered, which an outside checker SHALL
review by a deadline. One that only says to go on, or complains, belongs to the order it speaks of.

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

#### Scenario: A flow step with the order behind it
- **GIVEN** a command that starts a skill and carries a text
- **WHEN** the ledger is filled
- **THEN** that text is an order; a command of the application, answered by the application itself, is none

#### Scenario: A turn of two hours
- **GIVEN** a supervisor that works for two hours without waiting, while he writes in another session
- **WHEN** the ledger is read in the middle
- **THEN** it has that message, and it is not «unknown» because of the length of the turn

### Requirement: OL2 Half an order is not delivered
Each clause of an order SHALL be a stretch of his own words that asks for one thing. A reader with no part in the piece SHALL
cut it when it gives its place (OL15), and before the specification or the acceptance at the latest; the program SHALL check
that clauses and context cover the whole message. The acceptor SHALL say of each clause that it asks for one thing, or divide it. While one is
open, the order SHALL stay open. One is taken back only with later words of his, and that is reviewed.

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

#### Scenario: The whole message as one clause
- **GIVEN** a message that asks for three things, cut as one stretch
- **WHEN** the acceptor, a critic, or who compares the specification with the order, reads it
- **THEN** it is divided in three, all open, whatever the one was; a verdict that does not say «one thing» of each clause is refused

#### Scenario: Words that do not take it back
- **GIVEN** a withdrawal that quotes words he did not say, or said before the order
- **WHEN** it is recorded
- **THEN** it is refused, and the clause is open

#### Scenario: A yes about another thing
- **GIVEN** a withdrawal that quotes a later message of his, about something else
- **WHEN** somebody who took no part reads both messages
- **THEN** the clause is open again; until that review, by the deadline of an answer, it counts as open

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
proven version SHALL NOT be told to load it; one that owes an earlier one SHALL be told as always. This project SHALL get it at
once. The installer SHALL write what is under observation and the check that proves it, or refuse. When it passes, the
announcement SHALL go out by itself. A rule of the machine that is not part of it SHALL be announced as always.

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
- **GIVEN** a later change that makes an installed gate return a new reason to refuse, through the exit it already had, and declares nothing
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
Each thing he asks for and is open SHALL have one place in the list of its supervision, and SHALL keep the phrase of his that
gave it. The program SHALL put a new message last, as one, until it is read. Only a reader that does no work of the list SHALL
cut it and move requests, with a rule and a phrase of his. The program SHALL refuse a phrase he did not say, and an answer that
loses, adds or repeats a request, save those it opens again by their number.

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
- **WHEN** a reader that did no work reads the text he got and the request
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
- **WHEN** the ledger is filled
- **THEN** it is the third, before and after it is read

#### Scenario: An invented phrase, or a request lost on the way
- **GIVEN** an answer of the reader with a phrase that is in no message of his, or without one of the open requests
- **WHEN** it is recorded
- **THEN** it is refused, the list stays as it was, and the text names what is wrong

#### Scenario: Placed by who does the work
- **GIVEN** an answer recorded by an agent that wrote in a piece of the list, or that launched its author
- **WHEN** it is recorded
- **THEN** it is refused

#### Scenario: Nobody reads it
- **GIVEN** a message whose reader has not answered in its time, twice
- **WHEN** the list is shown
- **THEN** its request is last, marked «not read» with his words in sight, and the supervisor is told; the list is never shown as sure

#### Scenario: Two readings
- **GIVEN** a phrase that allows two orders
- **WHEN** the reader places it
- **THEN** it takes the more likely one and says that there was another; nobody asks him, and the visible line says what was moved

### Requirement: OL16 A new message takes nothing away
A new message SHALL NOT remove or lower an open request unless his words say so, nor replace it unless both cannot be true
(OL10). A complaint or a repetition SHALL open the request it speaks of, put it on top, and make no other. A direct question SHALL be answered at once and move
nothing. «Stop» SHALL stop what is being told, not the work, unless he stops everything or names what to leave.

#### Scenario: The rest can wait
- **GIVEN** four open requests, and a message that lowers all but one
- **WHEN** it is placed
- **THEN** that one is first, and the other three are open below it, in their order, with that phrase

#### Scenario: Leave that
- **GIVEN** an open request, and a message that says to leave it
- **WHEN** the reader names it
- **THEN** it is taken back as in OL2, with its review; the others keep their place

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
- **THEN** no change of the product is let through in that supervision, all are still in the list, and only later words of his lift it

#### Scenario: Stop everything, with a piece half made
- **GIVEN** a piece that already changed the product, another with a merge halfway, and a message that says to stop everything
- **WHEN** their agents write again
- **THEN** the first is refused; the merge can be finished or undone, with nothing new in it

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
- **WHEN** the reader says that it asks for nothing
- **THEN** it is not in the list; the ledger keeps who read it, and a critic can open it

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
With each message, any session he writes in, the supervisor's included, SHALL get the first requests of its list. The first is
the first that needs work or an answer. What it tells him SHALL answer that one or a direct question; a later one that begins
before it SHALL be named and counted. While a message is not read, both SHALL wait for its reader, within its time. A closing
SHALL show what is open. A reader, not the session, SHALL say whether the text answered.

#### Scenario: Not read yet
- **GIVEN** two open requests and a message that has just come and says that something goes first
- **WHEN** the session goes to answer, or to begin a piece, before the reader has answered
- **THEN** the list shows the message as not read, with his words, and asks for no order; the piece waits for the reader, and a direct question does not

#### Scenario: He speaks to the supervisor
- **GIVEN** a supervisor with two open requests that gets a message of his
- **WHEN** it works, answers and ends its turn
- **THEN** it gets the list, the hold and the question at the end like any other session

#### Scenario: Answered, and waiting for its acceptance
- **GIVEN** a first request whose result he already has, that waits for its acceptance, its review or its real use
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
- **THEN** the closing is refused and names the first; forced, it keeps the reason and the request stays open, held by nobody

#### Scenario: A message in the middle of a turn
- **GIVEN** a session at work and a message of his that arrives before the turn ends
- **WHEN** the session uses its next tool, or ends the turn
- **THEN** it gets the list with that message in it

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
No text that a session loads SHALL tell it to answer first the last thing he asked for. The texts that speak of what goes first
SHALL say: a direct question is answered at once, and the rest follows the order he gave. The installation of this change SHALL
NOT be recorded as proven while one of the installed texts says otherwise.

#### Scenario: The old sentence is still there
- **GIVEN** a skill or a global rule installed with the old sentence
- **WHEN** the listing of the controls is asked for
- **THEN** it names the file and the line, and the real test of this change cannot be recorded as passed

#### Scenario: The same in other words
- **GIVEN** an installed text that sends to the last message with a sentence that nobody listed
- **WHEN** the acceptor of this change reads the texts that speak of what goes first
- **THEN** it is not met, and the sentence is added to the list

#### Scenario: Something comes that he did not ask for now
- **GIVEN** a direct question of his, and the result of an earlier request that comes meanwhile
- **WHEN** the session answers with the new texts
- **THEN** the question goes first, and the result is told in its turn, with the name of what it answers
